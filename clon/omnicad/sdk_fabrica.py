"""Plugins de fábrica: vienen con OmniCAD, instalados y activados desde el primer arranque (P-570).

La fuente de cada uno vive en `plugins_de_fabrica/<id>/` (un plugin normal con su `pyproject.toml`). La rueda NO se
guarda en git: el armado del instalador la hace (`armar_ruedas`, desde `instalador/armar.py`) en `recursos/plugins_de_fabrica/`;
al correr desde el código, si no hay rueda armada, se arma sola desde la fuente. En el primer arranque se instala y se
autoriza como si la persona lo hubiera hecho; después es un plugin más: se actualiza, desactiva o elimina desde
Archivo › Administrar plugins y la decisión se respeta (no se vuelve a instalar: el id queda anotado en `plugins_de_fabrica.json`).

P-571: una app nueva reemplaza al arrancar la rueda que puso la fábrica (nunca una que la persona cambió o quitó) y sin
sumar permisos a los que ya tenía aprobados; si la nueva pide más, sigue la anterior y la persona decide.
"""
import hashlib
import json
import logging
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from . import RECURSOS, sdk_paquetes

_LOG = logging.getLogger(__name__)

# La lista central: sumar un plugin de fábrica es agregar acá su id, la versión exacta de su rueda (la misma de su
# `pyproject.toml`: un test lo comprueba), el sha256 de esa rueda (B-1330: es reproducible; un test lo recalcula y dice el
# nuevo cuando cambia la fuente) y el TOPE de permisos que se aprueba solo; su carpeta va en `plugins_de_fabrica/`.
# Si la rueda declara más que el tope queda instalada sin activar ni aprobar: la persona decide desde Archivo › Administrar plugins.
DE_FABRICA = {"patrones_pro": {"version": "1.18.0", "permisos": ("lee", "cambia", "eventos"),
                               "sha256": "6323a0c561a85bc94116c11993083e80c5724238be7e81c7abbadb0c089f2b62"},
              "anotaciones": {"version": "1.0.7", "permisos": ("lee", "cambia", "datos", "eventos"),
                              "sha256": "c69837fb1a372bf331848e36b79ab6e3e397ac1e9e219b163da41a7fae38ce16"},
              "cortar_unir": {"version": "2.1.8", "permisos": ("lee", "cambia"),
                              "sha256": "cf49ab85369f18017ff1fced3f5b2160dc1321af4f814648b07529857e13a016"},
              # «archivos» en Trazador y Organizador: lo aprobó Gerardo el 2026-12-24 (vienen prendidos)
              "trace_pro": {"version": "1.4.6", "permisos": ("lee", "cambia", "archivos"),
                            "sha256": "2581a5ca6c3438353fb67078e8317c7e1ab5915d7375d9f358e6764daecbe131"},
              "organizador_3d": {"version": "0.5.10", "permisos": ("lee", "cambia", "datos", "eventos", "archivos"),
                                 "sha256": "c3cf5ec098d7921cd4a54c937220a738fbf4a1d84831d3d836498e952ffdf11d"}}
IDS_DE_FABRICA = tuple(DE_FABRICA)
CARPETA_RUEDAS = RECURSOS / "plugins_de_fabrica"            # ruedas armadas (instalador); no van a git
CARPETA_FUENTES = RECURSOS.parents[2] / "plugins_de_fabrica"    # fuentes en el repo (al correr desde el código)
MARCA = "plugins_de_fabrica.json"
PUESTOS = "plugins_de_fabrica_puestos.json"      # P-571: id → sha256 de lo que puso la fábrica (dos mientras reemplaza)
# Ruedas de fábrica de antes de anotarlo en PUESTOS (solo compilaciones de desarrollo: ninguna versión publicada las trajo).
ANTERIORES = {
    "patrones_pro": ("3a7e9042a3f229b153e9dea27970866dd8e9de90c53a8661d475aad904ff2f75",
                     "b86e415bc9a2703d5c64ac15b0685c80679651ef75f0642a27c65d672098d262",
                     "2ded4098519a422243c58f37ccb24f636d0f3d88b6c29e972401aba516454aca"),
    "anotaciones": ("2d08248288d633588db9455d904e02799cbebd9b5b59cc72fe42e3eb7fc2cec6",
                    "c3a23496e94e4f29b359b9e600caf3559f8f54949bf37d895f94ca5d776e1221",
                    "c1ea1e5c5369843d29676db89719e09dfe0f90896e33cac074dd6683f8ccb927",
                    "748ce4adda3c30c11a3a9f1a7f61053e0006fb0a85c401bbc54799d911dc475e",
                    "2b3a2b07356d83f9d1381a2836171542da3e3cbeca98184d0db9dd6cc2c2b344",
                    "0e91a095ee5bc4795528a3968645ad9cbf0aaab4c50ffa8b38dad45dac3d478c",
                    "ad84dffdf1264e879fafd08a1b321de10a8486a56c0a29c1268db2edddf3f818",
                    "7d35b1524e1f8f0b546d8e9a5c7a6f6ef4367d9e7b26a41b3b173168c6af8a6f",
                    "c69837fb1a372bf331848e36b79ab6e3e397ac1e9e219b163da41a7fae38ce16"),
}
PENDIENTES = {}      # id → permisos que la versión nueva pide de más: no se puso sola


_HASHES = {}      # (ruta, mtime, tamaño) -> sha256: la cinta pregunta seguido y la rueda no cambia


def instalada_es_de_fabrica(nombre):
    """B-1332 (N1): True si `nombre` es un plugin de fábrica Y lo instalado es una rueda que puso la fábrica (la de
    `DE_FABRICA` o, P-571, la anterior que sigue puesta): una ajena con el mismo id, o una que la persona actualizó, no
    figura como de fábrica ni ocupa su botón grande."""
    if nombre not in DE_FABRICA:
        return False
    from . import sdk
    ruta = sdk.carpeta_datos() / "plugins" / f"{nombre}.whl"
    try:
        estado = ruta.stat()
        clave = (str(ruta), estado.st_mtime_ns, estado.st_size)
        if clave not in _HASHES:
            _HASHES[clave] = hashlib.sha256(ruta.read_bytes()).hexdigest()
    except OSError:
        return False
    return _HASHES[clave] == DE_FABRICA[nombre]["sha256"] or _HASHES[clave] in _de_fabrica(nombre)


def _puestos():
    from . import sdk
    try:
        datos = json.loads((sdk.carpeta_datos() / PUESTOS).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return datos if isinstance(datos, dict) else {}


def _de_fabrica(nombre):
    """Los sha256 que la fábrica pudo dejar instalados: los anotados o, sin anotación, los de antes de anotar."""
    anotados = _puestos().get(nombre)
    return anotados if isinstance(anotados, list) else ANTERIORES.get(nombre, ())


def _anotar(nombre, *hashes):
    from . import sdk
    datos = _puestos()
    if datos.get(nombre) != list(hashes):
        datos[nombre] = list(hashes)
        sdk._escribir_json(sdk.carpeta_datos() / PUESTOS, datos)


def _actualizar(nombre):
    """P-571: pone la rueda de esta app sobre la que dejó una anterior. Se puede cortar en cualquier punto: el reemplazo
    es atómico, los dos hashes quedan anotados antes y el arranque siguiente renueva la aprobación que faltó."""
    from . import sdk, sdk_aprobaciones, sdk_firmas_whl
    if sdk.plugins_instalados().get(nombre) != 1:
        return                                          # quitado (o duplicado a mano): no se toca
    destino = sdk.carpeta_datos() / "plugins" / f"{nombre}.whl"
    if not destino.is_file():
        return
    instalada, nueva = sdk_aprobaciones.huella(destino), DE_FABRICA[nombre]["sha256"]
    de_fabrica = _de_fabrica(nombre)
    if instalada != nueva and instalada not in de_fabrica:
        return                                          # la cambió la persona
    registro = sdk_aprobaciones.registro(nombre)
    aprobado = registro if registro and registro.get("sha256") in (instalada, *de_fabrica) else None
    if instalada != nueva:
        with TemporaryDirectory() as temporal:
            rueda = _rueda(nombre, Path(temporal))
            if rueda is None:
                return
            permitidos = set(aprobado["permisos"] if aprobado else DE_FABRICA[nombre]["permisos"])
            if de_mas := set(sdk_aprobaciones.declarados(rueda)) - (permitidos & set(DE_FABRICA[nombre]["permisos"])):
                PENDIENTES[nombre] = sorted(de_mas)
                return
            _anotar(nombre, instalada, nueva)
            sdk_paquetes.instalar(rueda, destino.parent, sdk.GRUPO_ENTRADA, sdk._id_valido, sdk.plugins_instalados,
                                  actualizar=nombre)
    elif aprobado and aprobado["sha256"] != nueva:      # corte entre reemplazar y aprobar: la firma también pudo faltar
        sdk_firmas_whl.copiar_firma(destino, sdk_firmas_whl.leer_firma(
            sdk_firmas_whl.ruta_firma(CARPETA_RUEDAS / nombre_rueda(nombre))))
    if aprobado and aprobado["sha256"] != nueva:
        sdk_aprobaciones.aprobar(nombre, destino, aprobado["permisos"])
    _anotar(nombre, nueva)


def pide_permisos(nombre):
    """Los permisos de más de la versión de fábrica que sigue sin ponerse; None si no hay (o ya se puso)."""
    from . import sdk, sdk_aprobaciones
    destino = sdk.carpeta_datos() / "plugins" / f"{nombre}.whl"
    if nombre not in PENDIENTES or not instalada_es_de_fabrica(nombre) \
            or sdk_aprobaciones.huella(destino) == DE_FABRICA[nombre]["sha256"]:
        return None
    return PENDIENTES[nombre]


def aceptados(nombre, puesta):
    """Los permisos de más que la persona acepta al poner con «Actualizar…» la versión pendiente (ya se los nombraron)."""
    from . import sdk_aprobaciones
    if nombre in PENDIENTES and sdk_aprobaciones.huella(puesta) == DE_FABRICA[nombre]["sha256"]:
        return PENDIENTES[nombre]
    return []


def rueda_pendiente(nombre, temporal):
    """La rueda de esta app que `nombre` todavía no tiene porque pide más permisos (para «Actualizar…»), o None."""
    return _rueda(nombre, Path(temporal)) if pide_permisos(nombre) else None


def es_de_fabrica(tipo):
    """True si `tipo` (la clave de un comando o un paso, `plugin_<id>__<nombre>`) es de un plugin de fábrica instalado tal cual."""
    return any(tipo.startswith(f"plugin_{nombre}__") and instalada_es_de_fabrica(nombre) for nombre in IDS_DE_FABRICA)


def armar_ruedas(salida=CARPETA_RUEDAS, clave_firma=None):
    """Arma la rueda de cada plugin de fábrica en `salida` (vacía antes: nunca queda una versión vieja). La llama el instalador.
    Con `clave_firma` (o la variable OMNICAD_CLAVE_FIRMA_FABRICA: un .pem Ed25519 que NO vive en el repo) las firma «OmniCAD» (P-516)."""
    from . import sdk, sdk_firmas_whl
    salida = Path(salida)
    for vieja in [*salida.glob("*.whl"), *salida.glob("*.whl.sig")]:
        vieja.unlink()
    ruedas = [_verificada(nombre, sdk_paquetes.empaquetar(CARPETA_FUENTES / nombre, salida, sdk.GRUPO_ENTRADA, sdk._id_valido))
              for nombre in IDS_DE_FABRICA]
    if clave_firma := clave_firma or os.environ.get("OMNICAD_CLAVE_FIRMA_FABRICA"):
        for rueda in ruedas:
            sdk_firmas_whl.firmar(rueda, clave_firma, "OmniCAD")
    return ruedas


def nombre_rueda(nombre):
    """Nombre exacto de la rueda de fábrica de `nombre` (el que arma `sdk_paquetes.empaquetar`)."""
    return f"omnicad_plugin_{nombre}-{DE_FABRICA[nombre]['version']}-py3-none-any.whl"


def _verificada(nombre, rueda):
    """B-1330: la rueda es la que esta versión de OmniCAD fijó (su sha256 está en `DE_FABRICA`); otra, no se instala."""
    visto = hashlib.sha256(Path(rueda).read_bytes()).hexdigest()
    if visto != DE_FABRICA[nombre]["sha256"]:
        raise ValueError(f"la rueda de fábrica {Path(rueda).name} no es la esperada (sha256 {visto[:12]}…)")
    return rueda


def _rueda(nombre, temporal):
    """La rueda armada del plugin con la versión exacta de la lista central o, sin ella y solo desde el código (nunca en
    la app congelada), la armada ahora desde su fuente; None si no hay ninguna. Otra versión u otro nombre no sirven."""
    exacta = CARPETA_RUEDAS / nombre_rueda(nombre)
    if exacta.is_file():
        try:
            return _verificada(nombre, exacta)
        except ValueError:
            if getattr(sys, "frozen", False):        # una rueda armada de otra fuente (o tocada) no se instala
                raise
            # desde el código sobra una rueda vieja en la carpeta del instalador: se arma otra desde la fuente
    if getattr(sys, "frozen", False) or not (CARPETA_FUENTES / nombre / "pyproject.toml").is_file():
        return None
    from . import sdk
    rueda = sdk_paquetes.empaquetar(CARPETA_FUENTES / nombre, temporal, sdk.GRUPO_ENTRADA, sdk._id_valido)
    return _verificada(nombre, rueda) if rueda.name == nombre_rueda(nombre) else None


def _hechos(ruta):
    """Ids ya anotados: [] si no hay marca (primer arranque); None si existe y no se puede leer (no se adivina)."""
    try:
        datos = json.loads(ruta.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    except (OSError, ValueError):
        return None
    return [n for n in datos if isinstance(n, str)] if isinstance(datos, list) else None


def _lista_legible():
    """B-1332 (N5): `sdk.autorizados()` da `()` si `plugins.json` está roto; escribirlo así borraría los plugins activos."""
    from . import sdk
    try:
        nombres = json.loads((sdk.carpeta_datos() / "plugins.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return True
    except (OSError, ValueError):
        return False
    return isinstance(nombres, list) and all(sdk._id_valido(n) for n in nombres)


def _poner(nombre):
    """Instala, aprueba y activa `nombre`; True si quedó activo, False si declara más que su tope (instalado, sin activar ni
    aprobar). Todo o nada: si algo falla no queda instalado, autorizado ni aprobado a medias. Toca solo a `nombre`: el resto
    de `plugins.json` y de las aprobaciones queda como está (nada de aprobar a otros plugins de paso, M1)."""
    from . import sdk, sdk_aprobaciones
    if not _lista_legible():
        raise ValueError("plugins.json existe y no se pudo leer: no se reescribe (se perdería la lista de plugins activos)")
    with TemporaryDirectory() as temporal:
        rueda = _rueda(nombre, Path(temporal))
        if rueda is None:
            raise ValueError(f"no hay rueda {nombre_rueda(nombre)} ni fuente")
        sdk.instalar_plugin(rueda, nombre, con_autorizados=False)       # un id tildado sin rueda no la frena (B-1329)
    destino = sdk.carpeta_datos() / "plugins" / f"{nombre}.whl"
    try:
        permisos = sdk_aprobaciones.declarados(destino)
        if not set(permisos) <= set(DE_FABRICA[nombre]["permisos"]):
            _LOG.warning("Plugin de fábrica %s: declara %s, más que su tope %s; no se activa solo", nombre, permisos,
                         list(DE_FABRICA[nombre]["permisos"]))
            return False
        sdk_aprobaciones.aprobar(nombre, destino, permisos)
        sdk._escribir_json(sdk.carpeta_datos() / "plugins.json", sorted({*sdk.autorizados(), nombre}))
        _anotar(nombre, DE_FABRICA[nombre]["sha256"])
    except Exception:
        sdk_paquetes.borrar_o_diferir(destino)      # el próximo arranque lo reintenta limpio
        sdk_aprobaciones.revocar(nombre)
        raise
    return True


def aprovisionar():
    """Primer arranque: instala y activa los plugins de fábrica que todavía no se anotaron; los ya anotados los pone al
    día (P-571). Nunca lanza (el arranque no depende de esto); con `OMNICAD_PLUGINS` (lista fijada a mano) u `OMNICAD_SIN_FABRICA` no hace nada. Devuelve los ids puestos."""
    if "OMNICAD_PLUGINS" in os.environ or "OMNICAD_SIN_FABRICA" in os.environ:
        return []
    from . import sdk
    marca = sdk.carpeta_datos() / MARCA      # por `sdk`: las pruebas cambian esa carpeta
    hechos = _hechos(marca)
    if hechos is None:      # marca ilegible (antivirus, disco): no es un primer arranque, no se reinstala lo que la persona quitó
        _LOG.warning("No se pudo leer %s: este arranque no se pone ningún plugin de fábrica", marca)
        return []
    anotados = len(hechos)
    puestos = []
    PENDIENTES.clear()
    for nombre in IDS_DE_FABRICA:
        if nombre in hechos:
            try:
                _actualizar(nombre)
            except Exception:
                _LOG.exception("No se pudo actualizar el plugin de fábrica %s", nombre)
            continue
        try:
            if nombre not in sdk.plugins_instalados() and _poner(nombre):     # ya instalado a mano: se respeta, solo se anota
                puestos.append(nombre)
            hechos.append(nombre)
        except Exception:
            _LOG.exception("No se pudo poner el plugin de fábrica %s", nombre)
    if len(hechos) != anotados:
        sdk._escribir_json(marca, sorted(hechos))
    return puestos
