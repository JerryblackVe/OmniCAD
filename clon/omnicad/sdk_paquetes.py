"""Paquetes Python de confianza: conserva la rueda ZIP, sin pip ni extracción."""
import ast
import base64
import configparser
import hashlib
import logging
import os
import re
import sys
import time
import tomllib
from email.parser import Parser
from importlib.metadata import EntryPoint
from importlib.util import find_spec
from pathlib import Path
from tempfile import NamedTemporaryFile
from zipfile import ZIP_STORED, BadZipFile, ZipFile, ZipInfo

from . import sdk_firmas_whl

_LOG = logging.getLogger(__name__)
TOPE_ARCHIVO = 16 * 1024 * 1024
TOPE_CONTENIDO = 64 * 1024 * 1024
TOPE_MIEMBROS = 1024
_TOPE_CODIGO = 512 * 1024   # Leer el árbol consume más memoria que leer los bytes del ZIP.
_IMPORTACIONES_PESADAS = {"scipy", "trimesh", "torch", "sklearn", "pandas", "matplotlib"}


def _avisar_importaciones(zip_, miembros, avisar):
    restante = _TOPE_CODIGO
    for miembro in miembros:
        nombre = miembro.filename
        if not nombre.endswith(".py") or miembro.is_dir():
            continue
        if miembro.file_size > restante:
            avisar(("Código muy grande", nombre))
            continue
        restante -= miembro.file_size
        try:
            arbol = ast.parse(zip_.read(miembro), filename=nombre)
        except (SyntaxError, RecursionError):
            avisar(("Código sin revisar", nombre))
            continue
        pendientes = list(reversed(arbol.body))
        while pendientes:
            nodo = pendientes.pop()
            if isinstance(nodo, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            if isinstance(nodo, ast.Import):
                modulos = (alias.name for alias in nodo.names)
            elif isinstance(nodo, ast.ImportFrom) and not nodo.level:
                modulos = (nodo.module,)
            else:
                pendientes.extend(reversed([h for h in ast.iter_child_nodes(nodo)
                                            if isinstance(h, (ast.stmt, ast.ExceptHandler, ast.match_case))]))
                continue
            for modulo in modulos:
                raiz = modulo.split(".", 1)[0]
                if raiz in _IMPORTACIONES_PESADAS:
                    avisar((f"Arranque lento: {raiz}", f"{nombre}:{nodo.lineno}"))


def inspeccionar(ruta, grupo, id_valido, *, avisar=None):
    """Valida metadatos; si se piden avisos, devuelve pares (mensaje, ubicación) por esa vía sin importar código."""
    if ruta.stat().st_size > TOPE_ARCHIVO:
        raise ValueError("Paquete demasiado grande")
    try:
        paquete = ZipFile(ruta)
    except BadZipFile as exc:
        raise ValueError("no es un plugin válido") from exc
    with paquete as zip_:
        miembros = zip_.infolist()
        nombres = [m.filename for m in miembros]
        if (len(miembros) > TOPE_MIEMBROS or len(set(nombres)) != len(nombres)
                or sum(m.file_size for m in miembros) > TOPE_CONTENIDO):
            raise ValueError("Paquete demasiado grande o duplicado")
        if any("\\" in n or any(p in ("", ".", "..") for p in n.rstrip("/").split("/"))
               for n in nombres):
            raise ValueError("Ruta de paquete inválida")
        raices = {n.split("/", 1)[0] for n in nombres}
        infos = [n for n in raices if n.endswith(".dist-info")]
        if len(infos) != 1:
            raise ValueError("Metadatos de plugin inválidos")
        info = infos[0]
        rueda = Parser().parsestr(zip_.read(f"{info}/WHEEL").decode("utf-8"))
        if rueda.get("Root-Is-Purelib", "").lower() != "true" or rueda.get_all("Tag") != ["py3-none-any"]:
            raise ValueError("Solo paquetes Python puros")
        if not {f"{info}/METADATA", f"{info}/RECORD"}.issubset(nombres):
            raise ValueError("Metadatos de plugin incompletos")
        cfg = configparser.ConfigParser(interpolation=None)
        cfg.optionxform = str
        cfg.read_string(zip_.read(f"{info}/entry_points.txt").decode("utf-8"))
        if cfg.sections() != [grupo] or cfg.defaults() or len(cfg[grupo]) != 1:
            raise ValueError("Se requiere un solo plugin")
        nombre, valor = next(iter(cfg[grupo].items()))
        if not id_valido(nombre):
            raise ValueError("ID de plugin inválido")
        modulo = f"omnicad_plugin_{nombre}"
        if not re.fullmatch(rf"{modulo}(?:\.[a-zA-Z_]\w*)*:[a-zA-Z_]\w*", valor):
            raise ValueError("Nombre de módulo incompatible")
        if raices - {info} not in ({modulo}, {modulo + ".py"}):
            raise ValueError("Contenido de plugin incompatible")
        if not ({modulo + ".py", modulo + "/__init__.py"} & set(nombres)):
            raise ValueError("Falta el módulo del plugin")
        if avisar is not None:
            _avisar_importaciones(zip_, miembros, avisar)
    return EntryPoint(name=nombre, value=valor, group=grupo)


POR_BORRAR = ".por_borrar"       # nombres de ruedas que Windows no soltó: se borran al próximo arranque (B-1225)


def _por_borrar(carpeta):
    try:
        return {n for n in (carpeta / POR_BORRAR).read_text("utf-8").split("\n") if Path(n).name == n and n.endswith(".whl")}
    except OSError:
        return set()


def borrar_o_diferir(ruta):
    """Borra la rueda; si Windows la tiene en uso (WinError 32) reintenta un instante y, si sigue, la deja anotada para
    el próximo arranque y oculta. True si se borró; False si quedó pendiente."""
    for espera in (0, 0.1, 0.2, 0.4):
        time.sleep(espera)
        try:
            ruta.unlink()
            return True
        except PermissionError:
            pass
    with (ruta.parent / POR_BORRAR).open("a", encoding="utf-8") as lista:
        lista.write(ruta.name + "\n")
    return False


def purgar_pendientes(carpeta):
    """Al arrancar: borra las ruedas anotadas por `borrar_o_diferir`; las que sigan en uso quedan anotadas."""
    quedan = set()
    for nombre in _por_borrar(carpeta):
        try:
            (carpeta / nombre).unlink(missing_ok=True)
        except OSError:
            quedan.add(nombre)
    marca = carpeta / POR_BORRAR
    if quedan:
        marca.write_text("".join(n + "\n" for n in sorted(quedan)), encoding="utf-8")
    else:
        marca.unlink(missing_ok=True)


def entradas_locales(carpeta, grupo, id_valido):
    """Descubre ruedas guardadas sin añadirlas a sys.path (menos las que esperan su borrado)."""
    ocultas = _por_borrar(carpeta)
    for ruta in sorted(carpeta.glob("*.whl")):
        if ruta.name in ocultas:
            continue
        try:
            punto = inspeccionar(ruta, grupo, id_valido)
            if ruta.stem != punto.name:
                raise ValueError("ID de paquete distinto del archivo")
            yield punto, ruta
        except Exception:
            _LOG.exception("No se pudo leer un paquete local")


def instalar(ruta, carpeta, grupo, id_valido, instalados, *, actualizar=None):
    """Valida y copia; solo reemplaza al actualizar explícitamente el mismo ID."""
    ruta = Path(ruta)
    if not ruta.name.endswith("-py3-none-any.whl"):
        raise ValueError("Elegí un paquete Python .whl")
    carpeta.mkdir(parents=True, exist_ok=True)
    temporal = None
    try:
        with ruta.open("rb") as origen, NamedTemporaryFile(dir=carpeta, delete=False) as destino:
            temporal = Path(destino.name)
            datos = origen.read(TOPE_ARCHIVO + 1)
            if len(datos) > TOPE_ARCHIVO:
                raise ValueError("Paquete demasiado grande")
            destino.write(datos)
        firma = sdk_firmas_whl.leer_firma(sdk_firmas_whl.ruta_firma(ruta))
        sdk_firmas_whl.exigir_valida(datos, firma)     # P-516: una firma que no cierra frena; sin firma se instala igual
        punto = inspeccionar(temporal, grupo, id_valido)
        destino = carpeta / f"{punto.name}.whl"
        if actualizar is not None:
            if punto.name != actualizar:
                raise ValueError("El paquete es de otro plugin")
            if punto.name not in instalados() or not destino.is_file():
                raise ValueError("Plugin no disponible para actualizar")
            os.replace(temporal, destino)
        else:
            if punto.name in instalados():
                raise ValueError("Ya existe un plugin con ese ID")
            if destino.name in _por_borrar(carpeta):
                raise ValueError("Ese plugin se está eliminando: reiniciá OmniCAD")
            # Publicación atómica sin reemplazar un archivo de otra sesión.
            os.link(temporal, destino)
        sdk_firmas_whl.copiar_firma(destino, firma)
        return punto.name
    finally:
        if temporal is not None:
            temporal.unlink(missing_ok=True)


def cargar(punto, ruta):
    """Importa solo al autorizar; no deja la rueda en la búsqueda global."""
    if ruta is None:
        return punto.load()
    raiz = punto.module.split(".", 1)[0]
    if raiz in sys.modules or find_spec(raiz) is not None:
        raise ValueError("Módulo de plugin ya existente")
    sys.path.append(str(ruta))
    try:
        return punto.load()
    finally:
        sys.path.remove(str(ruta))


def empaquetar(carpeta, salida, grupo, id_valido):
    """Arma la rueda `py3-none-any` de un proyecto con `pyproject.toml`, sin pip ni red, y la valida como al instalar."""
    carpeta = Path(carpeta)
    try:
        with (carpeta / "pyproject.toml").open("rb") as archivo:
            proyecto = tomllib.load(archivo).get("project")
    except FileNotFoundError:
        raise ValueError(f"Falta pyproject.toml en {carpeta}") from None
    except tomllib.TOMLDecodeError as exc:
        raise ValueError(f"pyproject.toml inválido: {exc}") from None
    if not isinstance(proyecto, dict):
        raise ValueError("pyproject.toml: falta la tabla [project]")
    nombre, version = proyecto.get("name"), proyecto.get("version")
    if not isinstance(nombre, str) or not re.fullmatch(r"[A-Za-z0-9]([A-Za-z0-9._-]*[A-Za-z0-9])?", nombre):
        raise ValueError("pyproject.toml: falta [project] name (letras, números, «-», «_» o «.»)")
    if not isinstance(version, str) or not re.fullmatch(r"\d+(\.\d+)*((a|b|rc)\d+)?", version):
        raise ValueError("pyproject.toml: falta [project] version, como «1.0.0»")
    entradas = proyecto.get("entry-points", {})
    entradas = entradas.get(grupo, {}) if isinstance(entradas, dict) else None
    if not isinstance(entradas, dict) or len(entradas) != 1:
        raise ValueError(f'pyproject.toml: declará un solo plugin en [project.entry-points."{grupo}"]')
    (id_plugin, valor), = entradas.items()
    if not id_valido(id_plugin) or not isinstance(valor, str):
        raise ValueError(f"ID de plugin inválido: {id_plugin!r}")
    modulo = f"omnicad_plugin_{id_plugin}"
    if (carpeta / modulo).is_dir():
        # orden igual en todos los sistemas: `sorted` de rutas ignora mayúsculas solo en Windows y la rueda cambiaba
        archivos = [p for p in sorted((carpeta / modulo).rglob("*"), key=lambda p: (p.as_posix().lower(), p.as_posix()))
                    if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc"]
    elif (carpeta / f"{modulo}.py").is_file():
        archivos = [carpeta / f"{modulo}.py"]
    else:
        raise ValueError(f"Falta {modulo}.py o la carpeta {modulo}/ junto a pyproject.toml")
    distribucion = re.sub(r"[-_.]+", "_", nombre)
    info = f"{distribucion}-{version}.dist-info"
    resumen = " ".join(str(proyecto.get("description", "")).split())
    miembros = {p.relative_to(carpeta).as_posix(): p.read_bytes() for p in archivos}
    miembros[f"{info}/METADATA"] = (f"Metadata-Version: 2.1\nName: {nombre}\nVersion: {version}\n"
                                    f"Summary: {resumen}\n").encode("utf-8")
    miembros[f"{info}/WHEEL"] = b"Wheel-Version: 1.0\nGenerator: omnicad\nRoot-Is-Purelib: true\nTag: py3-none-any\n"
    miembros[f"{info}/entry_points.txt"] = f"[{grupo}]\n{id_plugin} = {valor}\n".encode("utf-8")
    registro = [f"{n},sha256={base64.urlsafe_b64encode(hashlib.sha256(d).digest()).rstrip(b'=').decode()},{len(d)}"
                for n, d in miembros.items()]
    miembros[f"{info}/RECORD"] = ("\n".join([*registro, f"{info}/RECORD,,"]) + "\n").encode("utf-8")
    salida = Path(salida)
    salida.mkdir(parents=True, exist_ok=True)
    destino = salida / f"{distribucion}-{version}-py3-none-any.whl"
    temporal = None
    try:
        with NamedTemporaryFile(dir=salida, suffix=".whl", delete=False) as destino_temporal:
            temporal = Path(destino_temporal.name)
            with ZipFile(destino_temporal, "w", ZIP_STORED) as zip_:
                for nombre_miembro, datos in miembros.items():
                    # B-1330: rueda reproducible (mismos archivos, mismos bytes): hora fija, sistema fijo y sin comprimir
                    # (la salida de zlib cambia de una versión a otra); así su sha256 se puede fijar en el código.
                    miembro = ZipInfo(nombre_miembro, (1980, 1, 1, 0, 0, 0))
                    miembro.create_system, miembro.external_attr = 3, 0o644 << 16
                    zip_.writestr(miembro, datos, ZIP_STORED)
        inspeccionar(temporal, grupo, id_valido)
        os.replace(temporal, destino)
    finally:
        if temporal is not None:
            temporal.unlink(missing_ok=True)
    return destino
