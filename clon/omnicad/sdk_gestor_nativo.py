"""P-268: gestor local de plugins nativos `.omplugin` (guía: docs/plugins/README.md). No ejecuta código del paquete.

Carpeta `<datos>/plugins_nativos/`:
- `<id>/<sha16>/`: contenido extraído y verificado una sola vez por versión.
- `<id>/registro.json`: la versión vigente (SHA-256, manifiesto, tamaño y fecha de cada archivo). Es la fuente de verdad.
- `<id>/config.json`: valores del usuario; sobreviven a las actualizaciones.
- `concesiones.json`: autorizaciones locales {id: identidad}. Solo las escribe la ventana (Archivo › Administrar plugins); ninguna
  herramienta del catálogo llama a `conceder`, y `OMNICAD_PLUGINS` no las toca (eso es solo para `.whl`).
"""
import hashlib
import json
import logging
import os
import shutil
import stat
import time
from pathlib import Path
from zipfile import ZipFile

from . import carpeta_datos  # `sdk` se importa dentro de cada función: arrastra numpy y el boceto (P-440)
from . import sdk_aislamiento_nativo as aislamiento
from . import sdk_almacen_nativo as almacen
from . import sdk_dependencias_nativas as dependencias
from . import sdk_firmas_nativas as firmas
from . import sdk_paquetes_nativos as paquetes
from . import sdk_python_nativo as python
from . import sdk_zip_nativo as zip_nativo
from .sdk_puertos_nativos import puertos

_LOG = logging.getLogger(__name__)
NO_DISPONIBLE = {"win-amd64": aislamiento.SIN_WINDOWS, "linux-x64": aislamiento.SIN_LINUX}.get(
    paquetes.plataforma_actual(), aislamiento.SIN_PLATAFORMA)
_REGISTRO = "registro.json"
_CONFIG = "config.json"
_CONCESIONES = "concesiones.json"
_TOPE_JSON = zip_nativo.TOPE_REGISTRO


def carpeta():
    return carpeta_datos() / "plugins_nativos"


def disponible():
    """Solo si el aislamiento y los límites pasan una prueba real."""
    return aislamiento.estado_aislamiento()["available"]


def motivo_no_disponible():
    return aislamiento.estado_aislamiento()["reason"] or NO_DISPONIBLE


def _larga(ruta):
    # Sin el prefijo \\?\ Windows corta en 260 caracteres, y la ruta interna del paquete ya admite 240.
    ruta = os.path.abspath(ruta)
    return Path("\\\\?\\" + ruta) if os.name == "nt" and not ruta.startswith("\\\\") else Path(ruta)


def _raiz(nombre):
    from . import sdk
    if not sdk._id_valido(nombre):
        raise ValueError(f"ID de plugin inválido: {nombre!r}")
    return _larga(carpeta() / nombre)


def _leer(ruta, defecto):
    """JSON propio del gestor; si falta o está dañado vale `defecto` (deniega por defecto)."""
    try:
        with open(ruta, encoding="utf-8") as archivo:
            contenido = archivo.read(_TOPE_JSON + 1)
            if len(contenido) > _TOPE_JSON:
                raise ValueError("Registro demasiado grande")
            return json.loads(contenido)
    except FileNotFoundError:
        return defecto
    except (OSError, ValueError):
        _LOG.exception("No se pudo leer %s", ruta)
        return defecto


def _registro(nombre):
    registro = _leer(_raiz(nombre) / _REGISTRO, None)
    return registro if isinstance(registro, dict) and registro.get("manifest", {}).get("id") == nombre else None


def _exigir_registro(nombre):
    registro = _registro(nombre)
    if registro is None:
        raise ValueError(f"El plugin nativo {nombre} no está instalado")
    return registro


def instalados():
    """{id: registro} de los plugins nativos instalados, sin abrir los paquetes."""
    from . import sdk
    base = carpeta()
    if not base.is_dir():
        return {}
    nombres = sorted(h.name for h in base.iterdir() if h.is_dir() and sdk._id_valido(h.name))
    return {n: r for n in nombres if (r := _registro(n)) is not None}


def ids():
    """IDs ocupados por plugins nativos, también los que quedaron a medias."""
    base = carpeta()
    if not base.is_dir():
        return set()
    return {h.name for h in base.iterdir() if h.is_dir()}


def identidad(registro):
    """Lo que se autoriza: cambia con cada versión, así una actualización pide autorizar de nuevo."""
    manifiesto = registro["manifest"]
    return {"id": manifiesto["id"], "version": manifiesto["version"], "platform": manifiesto["platform"],
            "sha256": registro["sha256"], "permissions": sorted(manifiesto["permissions"]),
            **({"publisher_key": manifiesto["publisher"]["public_key"]} if manifiesto.get("format") == 6 else {})}


def _concesiones():
    datos = _leer(carpeta() / _CONCESIONES, {})
    return datos if isinstance(datos, dict) else {}


def concedido(nombre):
    """True solo si la persona autorizó ESTA versión exacta del paquete."""
    registro = _registro(nombre)
    return (registro is not None and firmas.estado_firma(registro["manifest"])["state"] in ("valid", "unsigned")
            and _concesiones().get(nombre) == identidad(registro))


def _quitar_concesion(nombre):
    from . import sdk
    concesiones = _concesiones()
    if concesiones.pop(nombre, None) is not None:
        sdk._escribir_json(carpeta() / _CONCESIONES, concesiones)


def conceder(nombre, *, sha_esperado=None):
    """Autoriza la versión instalada. Solo la llama la ventana tras mostrar permisos, licencias y límites."""
    from . import sdk
    with almacen._exclusion(carpeta()):
        registro = _exigir_registro(nombre)
        if sha_esperado is not None and registro["sha256"] != sha_esperado:
            raise ValueError("Cambió la versión: volvé a autorizar")
        if firmas.exigir_firma(registro["manifest"])["state"] == "valid":
            extraccion(nombre)
        concesiones = _concesiones()
        concesiones[nombre] = identidad(registro)
        sdk._escribir_json(carpeta() / _CONCESIONES, concesiones)


def revocar(nombre):
    with almacen._exclusion(carpeta()):
        _quitar_concesion(nombre)


def _extraer(paquete_zip, datos, destino):
    """Extrae solo los archivos del inventario, verificando tamaño y SHA-256 de cada uno."""
    destino.mkdir(parents=True)
    archivos = {}
    with ZipFile(paquete_zip) as paquete:
        if shutil.disk_usage(destino).free < sum(paquete.getinfo(n).file_size for n in datos["files"]):
            raise ValueError("Espacio insuficiente para extraer el paquete")
        for nombre, esperado in datos["files"].items():
            info = paquete.getinfo(nombre)
            archivo = destino.joinpath(*nombre.split("/"))
            archivo.parent.mkdir(parents=True, exist_ok=True)
            suma = hashlib.sha256()
            cantidad = 0
            with paquete.open(info) as origen, archivo.open("xb") as salida:
                while bloque := origen.read(paquetes.BLOQUE):
                    cantidad += len(bloque)
                    if cantidad > info.file_size:
                        raise ValueError("Contenido demasiado grande")
                    suma.update(bloque)
                    salida.write(bloque)
            if cantidad != info.file_size or suma.hexdigest() != esperado:
                raise ValueError("Integridad de archivo incorrecta")
            if os.name != "nt" and nombre in datos["engines"].values():
                archivo.chmod(0o755)    # el ZIP no guarda el bit de ejecución
            estado = archivo.stat()
            archivos[nombre] = [estado.st_size, estado.st_mtime_ns]
    return archivos


class HashDistinto(ValueError):
    """P-518: el paquete no es el que se revisó en seco (su hash cambió desde `check_plugin_package`)."""


def _exigir_hash(sha, esperado):
    """Compara contra la copia ya hecha (no contra el original): no hay hueco entre revisar e instalar."""
    if esperado is not None and sha != str(esperado).strip().lower():
        raise HashDistinto(f"El paquete no es el que revisaste: su sha256 es {sha[:12]}…, no {str(esperado)[:12]}…")


def _preparar(copia, datos, sha, actualizar, esperado=None):
    """Corre con el cerrojo tomado y antes de publicar el paquete: un error acá no cambia nada de lo instalado.
    Devuelve el paso que activa la versión, para después de publicar (B-1088)."""
    from . import sdk
    _exigir_hash(sha, esperado)
    nombre = datos["id"]
    raiz, previo = _raiz(nombre), _registro(nombre)
    if previo is None and actualizar:
        raise ValueError("Plugin distinto o ausente")
    if previo is not None and not actualizar:
        raise ValueError(f"El plugin {nombre} ya está instalado: usá Actualizar")
    if previo is not None:
        firmas.comprobar_actualizacion(previo["manifest"], datos)
    if previo is not None and previo["sha256"] == sha:
        raise ValueError("Esa versión ya está instalada")
    version = raiz / sha[:16]
    temporal = raiz / f"{sha[:16]}.tmp"
    for resto in (temporal, version):     # restos de una caída: nunca la versión vigente (otro SHA)
        shutil.rmtree(resto, ignore_errors=True)
    try:
        archivos = _extraer(copia, datos, temporal)
        os.replace(temporal, version)
    except BaseException:
        shutil.rmtree(temporal, ignore_errors=True)
        raise

    def confirmar():
        # Este reemplazo atómico es el que confirma la versión nueva; lo de abajo es limpieza.
        sdk._escribir_json(raiz / _REGISTRO, {"sha256": sha, "manifest": datos, "files": archivos})
        for hijo in raiz.iterdir():
            if hijo.is_dir() and hijo.name != version.name:
                shutil.rmtree(hijo, ignore_errors=True)
        _quitar_concesion(nombre)

    return confirmar


def instalar(ruta, sha256=None):
    """Instala sin autorizar: queda inactivo hasta que la persona lo autorice en Archivo › Administrar plugins. Con `sha256`
    (P-518), solo si el paquete es exactamente el que se revisó."""
    from . import sdk
    return almacen.guardar(ruta, carpeta(), sdk._id_valido, lambda: set(sdk.plugins_instalados()),
                           preparar=lambda copia, datos, sha: _preparar(copia, datos, sha, False, sha256))


class PluginOcupado(ValueError):
    """El plugin tiene trabajos en curso: no se reemplaza ni se borra con un motor corriendo (B-1093)."""


def _exigir_libre(nombre):
    from . import sdk_tareas_nativas as tareas   # import tardío: tareas importa este módulo
    with tareas._CANDADO:
        ocupado = any(t.plugin == nombre and t.estado in tareas.ACTIVOS for t in tareas._TRABAJOS.values())
    if ocupado:
        raise PluginOcupado(f"El plugin {nombre} tiene trabajos en curso: cancelalos o esperá a que terminen")


def actualizar(nombre, ruta, sha256=None):
    """Reemplaza la versión; si algo falla, queda la anterior entera. La concesión vieja deja de valer. Con `sha256`
    (P-518), solo si el paquete es exactamente el que se revisó."""
    from . import sdk
    _exigir_registro(nombre)
    _exigir_libre(nombre)
    return almacen.guardar(ruta, carpeta(), sdk._id_valido, lambda: set(sdk.plugins_instalados()),
                           actualizar=nombre, preparar=lambda copia, datos, sha: _preparar(copia, datos, sha, True, sha256))


def desinstalar(nombre):
    """Borra solo su paquete, su carpeta y su concesión: ni proyectos ni archivos ajenos."""
    raiz = _raiz(nombre)
    base = carpeta()
    if raiz.exists():
        _exigir_libre(nombre)
    with almacen._exclusion(base):
        paquete = base / f"{nombre}.omplugin"     # copia que guardaban las versiones anteriores
        if not raiz.exists():
            raise ValueError(f"El plugin nativo {nombre} no está instalado")
        for espera in (0, 0.1, 0.2, 0.4):     # Windows suelta un archivo recién usado con un instante de demora (B-1225)
            time.sleep(espera)
            try:
                shutil.rmtree(raiz)
                break
            except PermissionError:
                pass
        else:
            raise PluginOcupado("en uso. Cerralo y probá de nuevo")
        paquete.unlink(missing_ok=True)
        _quitar_concesion(nombre)
        from . import sdk_contenedor_windows
        sdk_contenedor_windows.borrar_perfil(sdk_contenedor_windows.de_motor(nombre))      # B-1319: un id reusado no hereda el perfil


def extraccion(nombre):
    """Carpeta de la versión vigente, si sus archivos siguen como se extrajeron (tamaño y fecha)."""
    registro = _exigir_registro(nombre)
    version = _raiz(nombre) / registro["sha256"][:16]
    manifiesto = registro["manifest"]
    firmado = firmas.exigir_firma(manifiesto)["state"] == "valid"
    if firmado and set(registro["files"]) != set(manifiesto["files"]):
        raise ValueError("Inventario firmado modificado")
    esperados = {version}
    if firmado:
        info = version.lstat()
        if not stat.S_ISDIR(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
            raise ValueError("Versión firmada insegura")
    for ruta, (tamano, fecha) in registro["files"].items():
        try:
            estado = version.joinpath(*ruta.split("/")).stat()
        except OSError:
            estado = None
        if estado is None or (estado.st_size, estado.st_mtime_ns) != (tamano, fecha):
            raise ValueError(f"Los archivos del plugin {nombre} cambiaron: reinstalalo")
        if firmado:
            archivo = version
            for parte in ruta.split("/"):
                archivo /= parte
                esperados.add(archivo)
                info = archivo.lstat()
                if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
                    raise ValueError("Archivo firmado inseguro")
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise ValueError("Archivo firmado inseguro")
            with archivo.open("rb") as origen:
                suma = hashlib.sha256()
                cantidad = 0
                while bloque := origen.read(paquetes.BLOQUE):
                    cantidad += len(bloque)
                    if cantidad > tamano:
                        raise ValueError("Archivo firmado modificado")
                    suma.update(bloque)
            if cantidad != tamano or suma.hexdigest() != manifiesto["files"][ruta]:
                raise ValueError("Archivo firmado modificado")
    if firmado:
        for directorio in {p.parent for p in esperados if p != version} | {version}:
            with os.scandir(directorio) as miembros:
                if any(directorio / miembro.name not in esperados for miembro in miembros):
                    raise ValueError("Archivo ajeno al inventario firmado")
    return version


def _valor_config(defecto, valor):
    from . import sdk
    valor = sdk._valor_preferencia(defecto, valor)
    if type(valor) is str and paquetes._RUTA_ABSOLUTA.search(valor):
        raise ValueError
    return valor


def config(nombre):
    """{clave: valor}: lo guardado si sigue valiendo para esta versión, si no el valor por defecto del paquete."""
    defectos = _exigir_registro(nombre)["manifest"].get("config", {})
    guardada = _leer(_raiz(nombre) / _CONFIG, {})
    guardada = guardada if isinstance(guardada, dict) else {}
    resultado = {}
    for clave, defecto in defectos.items():
        try:
            resultado[clave] = _valor_config(defecto, guardada[clave])
        except (KeyError, ValueError):
            resultado[clave] = defecto
    return resultado


def guardar_config(nombre, valores):
    """Valida contra la configuración que declara el paquete y guarda; devuelve la configuración resultante."""
    from . import sdk
    if not isinstance(valores, dict):
        raise ValueError("La configuración va como {clave: valor}")
    with almacen._exclusion(carpeta()):
        nueva = config(nombre)
        defectos = _exigir_registro(nombre)["manifest"].get("config", {})
        for clave, valor in valores.items():
            if clave not in nueva:
                raise ValueError(f"El plugin {nombre} no tiene la opción «{clave}»; tiene: {', '.join(nueva) or 'ninguna'}")
            defecto = defectos[clave]
            try:
                nueva[clave] = _valor_config(defecto, valor)
            except ValueError:
                raise ValueError(f"«{clave}» espera {type(defecto).__name__} sin rutas absolutas, como {defecto!r}") from None
        sdk._escribir_json(_raiz(nombre) / _CONFIG, nueva)
        return nueva


def estado_publicador(nombre):
    return firmas.estado_firma(_exigir_registro(nombre)["manifest"])


def icono(registro):
    """P-494: ('png' | 'svg', bytes) del ícono que declara el manifiesto (`icon`), o None si no declara uno o no es válido."""
    from . import sdk_iconos     # importa `sdk`: acá adentro, como en el resto del módulo
    manifiesto = registro["manifest"]
    if "icon" not in manifiesto:
        return None
    return sdk_iconos.de_archivo(_raiz(manifiesto["id"]).joinpath(registro["sha256"][:16], *manifiesto["icon"].split("/")))


def resumen(registro):
    """Lo que ven la ventana y los agentes de un plugin nativo instalado."""
    from . import sdk_iconos
    manifiesto = registro["manifest"]
    tareas = []
    for clave, tarea in manifiesto.get("tasks", {}).items():
        entradas, salidas = puertos(tarea)
        tareas.append({"id": clave, "title": tarea["title"], "input": tarea.get("input"),
                       "output": tarea.get("output"), "inputs": entradas, "outputs": salidas,
                       "limits": paquetes.limites_efectivos(tarea), **python.metadatos(manifiesto, tarea["engine"]),
                       **dependencias.metadatos(manifiesto, tarea["engine"]),
                       **({"gpu": tarea["gpu"]} if "gpu" in tarea else {})})
    return {"id": manifiesto["id"], "kind": "native", "version": manifiesto["version"], "sha256": registro["sha256"],
            "permissions": sorted(manifiesto["permissions"]), "granted": concedido(manifiesto["id"]),
            "available": disponible(), "unavailable_reason": None if disponible() else motivo_no_disponible(),
            "isolation_notice": aislamiento.estado_aislamiento().get("notice"),
            "publisher": firmas.estado_firma(manifiesto),
            "tasks": tareas, "icon": sdk_iconos.resumen(icono(registro)),
            **({"dependencies": manifiesto["dependencies"]} if "dependencies" in manifiesto else {}),
            **({"python_engines": manifiesto["python_engines"]} if "python_engines" in manifiesto else {}),
            **({"self_tests": manifiesto["self_tests"]} if "self_tests" in manifiesto else {}),
            "licenses": [{"component": li["component"], "spdx": li["spdx"]} for li in manifiesto.get("licenses", [])]}


def limpiar():
    """Al arrancar: borra lo que dejó una instalación cortada. Si otro OmniCAD tiene el cerrojo, no toca nada."""
    from . import sdk
    base = carpeta()
    if not base.is_dir():
        return
    try:
        with almacen._exclusion(base):
            for hijo in base.iterdir():
                # Los temporales no llevan extensión: `tmpx.omplugin` es el paquete de un plugin (B-1089).
                if hijo.is_file() and hijo.name.startswith("tmp") and not hijo.suffix:
                    hijo.unlink()
                elif hijo.suffix == ".omplugin":      # copia de versiones anteriores: nadie la lee (B-1091)
                    hijo.unlink()
                elif hijo.is_dir() and sdk._id_valido(hijo.name):
                    raiz = _larga(hijo)
                    if not (raiz / _REGISTRO).exists():
                        shutil.rmtree(raiz)
                    elif (registro := _registro(hijo.name)) is not None:
                        for resto in raiz.iterdir():
                            if resto.is_dir() and resto.name != registro["sha256"][:16]:
                                shutil.rmtree(resto)
                            elif resto.is_file() and resto.name.startswith("tmp"):
                                resto.unlink()
    except OSError:
        _LOG.info("Limpieza de plugins nativos salteada: carpeta en uso", exc_info=True)
