"""Galería de plugins (P-449): los ejemplos de `ejemplos/plugins` como tarjetas que se instalan con un clic.

Sin Qt y sin importar código de plugins: lee el texto de cada ejemplo (ast y pyproject.toml). La huella es el SHA-256 de
sus archivos; se compara con la de `galeria.json`, que se rehace con `python -m omnicad.sdk_galeria` (docs/plugins/README.md).
shortcut: los permisos salen del texto del ejemplo y dicen qué toca, no lo limitan (un plugin Python no está aislado);
subir a un sandbox cuando haya plugins de terceros en la galería."""
import ast
import hashlib
import json
import re
import sys
import tempfile
import textwrap
import tomllib
from pathlib import Path
from zipfile import ZipFile

from . import sdk, sdk_paquetes

# En la app instalada los ejemplos viajan en `ejemplos_plugins` (instalador/omnicad.spec).
CARPETA_EJEMPLOS = (Path(sys._MEIPASS) / "ejemplos_plugins" if getattr(sys, "frozen", False)
                    else Path(__file__).resolve().parents[2] / "ejemplos" / "plugins")
INDICE = "galeria.json"
CAPTURA = "captura.png"      # opcional: la tarjeta muestra la imagen si está; no entra en la huella
_IGNORAR = {"__pycache__", "dist", "build"}
_TOPE_DESCRIPCION = 90
_PREFIJO = re.compile(r"^Ejemplo[^:]*:\s*")
# método del plugin → permiso. «lee» no hace falta marcarlo aparte: todo plugin que tiene algo visible lee el diseño.
_METODO_PERMISO = {"herramienta": "lee", "panel": "lee", "mostrar": "lee", "barra": "lee",
                   "operacion": "cambia", "comando": "cambia", "accion": "cambia", "boceto": "cambia",
                   "formato": "archivos", "evento": "eventos", "datos": "datos", "guardar_datos": "datos"}
PERMISOS = {"lee": "Lee tu diseño", "cambia": "Cambia tu diseño", "archivos": "Abre o guarda archivos",
            "datos": "Anota dentro de tu archivo", "eventos": "Se entera de lo que hacés",
            "red": "Usa internet", "programas": "Corre otros programas"}
# Lo que un plugin de otra persona puede hacer sin pasar por `plugin.*`: por qué módulo entra o qué función de `os` usa.
_MODULO_PERMISO = {"socket": "red", "urllib": "red", "http": "red", "ftplib": "red", "smtplib": "red", "requests": "red",
                   "httpx": "red", "subprocess": "programas", "ctypes": "programas"}
_OS_PROGRAMAS = {"system", "popen", "startfile"}


def _archivos(carpeta):
    for ruta in sorted(carpeta.rglob("*")):
        relativa = ruta.relative_to(carpeta)
        if ruta.is_file() and not _IGNORAR & set(relativa.parts) and ruta.suffix != ".pyc" and ruta.name != CAPTURA:
            yield relativa, ruta


def huella(carpeta):
    """SHA-256 de rutas y contenido; los finales de línea no cuentan (CRLF o LF da lo mismo)."""
    suma = hashlib.sha256()
    for relativa, ruta in _archivos(Path(carpeta)):
        suma.update(relativa.as_posix().encode() + b"\0" + ruta.read_bytes().replace(b"\r\n", b"\n") + b"\0")
    return suma.hexdigest()


def _permisos_de(fuentes):
    """Lo que toca el código de `fuentes` (texto o bytes de archivos .py), leído con `ast`: sin importarlo ni correrlo.
    shortcut: es lo que el código dice, no un límite; un plugin que esconde lo que hace (getattr, exec) no sale acá."""
    encontrados = set()
    for fuente in fuentes:
        try:
            arbol = ast.parse(fuente)
        except (SyntaxError, RecursionError, ValueError):      # no se puede leer: `sdk_paquetes.inspeccionar` ya lo avisa
            continue
        for nodo in ast.walk(arbol):
            if (isinstance(nodo, ast.Call) and isinstance(nodo.func, ast.Attribute)
                    and isinstance(nodo.func.value, ast.Name) and nodo.func.value.id == "plugin"):
                encontrados.add(_METODO_PERMISO.get(nodo.func.attr))
            elif isinstance(nodo, ast.Constant) and nodo.value == "archivo":    # un campo de archivo en una tarjeta
                encontrados.add("archivos")
            elif isinstance(nodo, (ast.Import, ast.ImportFrom)):
                modulos = [a.name for a in nodo.names] if isinstance(nodo, ast.Import) else [nodo.module or ""]
                encontrados.update(_MODULO_PERMISO.get(m.split(".", 1)[0]) for m in modulos)
                if isinstance(nodo, ast.ImportFrom) and nodo.module == "os" and _OS_PROGRAMAS & {a.name for a in nodo.names}:
                    encontrados.add("programas")       # `from os import system`
            elif (isinstance(nodo, ast.Attribute) and isinstance(nodo.value, ast.Name) and nodo.value.id == "os"
                  and nodo.attr in _OS_PROGRAMAS):
                encontrados.add("programas")
    return [{"key": clave, "text": texto} for clave, texto in PERMISOS.items() if clave in encontrados]


def _permisos(carpeta):
    return _permisos_de(ruta.read_bytes() for _relativa, ruta in _archivos(carpeta) if ruta.suffix == ".py")


def permisos_paquete(ruta):
    """P-465: lo que toca un `.whl` (una persona o una IA lo hizo), leído de su texto como las tarjetas de la galería.
    `ruta` ya pasó `sdk_paquetes.inspeccionar`; el código muy grande se lee hasta su tope y el resto se avisa ahí."""
    restante = sdk_paquetes._TOPE_CODIGO
    fuentes = []
    with ZipFile(ruta) as zip_:
        for miembro in zip_.infolist():
            if miembro.filename.endswith(".py") and not miembro.is_dir() and miembro.file_size <= restante:
                restante -= miembro.file_size
                with zip_.open(miembro) as f:
                    datos = f.read(miembro.file_size + 1)
                if len(datos) == miembro.file_size:      # si mide más de lo que declara, no se lee
                    fuentes.append(datos)
    return _permisos_de(fuentes)


def _indice(carpeta_ejemplos):
    try:
        return json.loads((carpeta_ejemplos / INDICE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _tarjeta(carpeta, indice, instalados, activos):
    proyecto = tomllib.loads((carpeta / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    id_plugin = next(iter(proyecto["entry-points"][sdk.GRUPO_ENTRADA]))
    descripcion = _PREFIJO.sub("", " ".join(proyecto.get("description", "").split()))
    descripcion = descripcion[:1].upper() + descripcion[1:]
    esperada, actual = indice.get(carpeta.name), huella(carpeta)
    return {"id": id_plugin, "folder": carpeta.name, "title": id_plugin.replace("_", " ").capitalize(),
            "description": textwrap.shorten(descripcion, _TOPE_DESCRIPCION, placeholder="…"), "permissions": _permisos(carpeta),
            "fingerprint": actual, "verified": None if esperada is None else esperada == actual,
            "screenshot": str(carpeta / CAPTURA) if (carpeta / CAPTURA).is_file() else None,
            "installed": id_plugin in instalados, "active": id_plugin in activos}


def listar(carpeta_ejemplos=None):
    """Una tarjeta por ejemplo instalable; `verified`: True coincide con su huella, False cambió, None sin huella."""
    base = Path(carpeta_ejemplos or CARPETA_EJEMPLOS)
    if not base.is_dir():
        return []
    indice, instalados, activos = _indice(base), sdk.plugins_instalados(), set(sdk.autorizados())
    return [_tarjeta(c, indice, instalados, activos) for c in sorted(base.iterdir()) if (c / "pyproject.toml").is_file()]


def instalar(id_plugin, activar=True, carpeta_ejemplos=None):
    """Arma el paquete del ejemplo, lo instala y, si `activar`, lo autoriza. Un ejemplo cambiado no se instala."""
    tarjeta = next((t for t in listar(carpeta_ejemplos) if t["id"] == id_plugin), None)
    if tarjeta is None:
        raise ValueError(f"No hay un ejemplo «{id_plugin}» en la galería")
    if tarjeta["verified"] is False:
        raise ValueError("El ejemplo cambió y no coincide con su huella: no se instala")
    if tarjeta["installed"]:
        raise ValueError("Ya está instalado")
    base = Path(carpeta_ejemplos or CARPETA_EJEMPLOS)
    with tempfile.TemporaryDirectory() as salida:
        paquete = sdk_paquetes.empaquetar(base / tarjeta["folder"], salida, sdk.GRUPO_ENTRADA, sdk._id_valido)
        sdk.instalar_plugin(paquete)
    if activar:
        sdk.guardar_autorizados([*sdk.autorizados(), id_plugin])
    return {"id": id_plugin, "installed": True, "active": bool(activar)}


def escribir_indice(carpeta_ejemplos=None):
    """Rehace `galeria.json` con la huella actual de cada ejemplo (una línea por ejemplo, para que git no choque)."""
    base = Path(carpeta_ejemplos or CARPETA_EJEMPLOS)
    huellas = {c.name: huella(c) for c in sorted(base.iterdir()) if (c / "pyproject.toml").is_file()}
    lineas = ",\n".join(f" {json.dumps(k)}: {json.dumps(v)}" for k, v in huellas.items())
    (base / INDICE).write_text("{\n" + lineas + "\n}\n", encoding="utf-8", newline="\n")
    return huellas


if __name__ == "__main__":
    print(f"{len(escribir_indice())} huellas escritas en {CARPETA_EJEMPLOS / INDICE}")
