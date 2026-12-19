"""Plugins de fábrica: vienen con OmniCAD, instalados y activados desde el primer arranque (P-570).

La fuente de cada uno vive en `plugins_de_fabrica/<id>/` (un plugin normal con su `pyproject.toml`). La rueda NO se
guarda en git: el armado del instalador la hace (`armar_ruedas`, desde `instalador/armar.py`) en `recursos/plugins_de_fabrica/`;
al correr desde el código, si no hay rueda armada, se arma sola desde la fuente. En el primer arranque se instala y se
autoriza como si la persona lo hubiera hecho; después es un plugin más: se actualiza, desactiva o elimina desde
Archivo › Plugins y la decisión se respeta (no se vuelve a instalar: el id queda anotado en `plugins_de_fabrica.json`).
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
# Si la rueda declara más que el tope queda instalada sin activar ni aprobar: la persona decide desde Archivo › Plugins.
DE_FABRICA = {"patrones_pro": {"version": "1.15.0", "permisos": ("lee", "cambia", "eventos"),
                               "sha256": "2ded4098519a422243c58f37ccb24f636d0f3d88b6c29e972401aba516454aca"},
              "anotaciones": {"version": "1.0.0", "permisos": ("lee", "cambia", "datos", "eventos"),
                              "sha256": "c3a23496e94e4f29b359b9e600caf3559f8f54949bf37d895f94ca5d776e1221"}}
IDS_DE_FABRICA = tuple(DE_FABRICA)
CARPETA_RUEDAS = RECURSOS / "plugins_de_fabrica"            # ruedas armadas (instalador); no van a git
CARPETA_FUENTES = RECURSOS.parents[2] / "plugins_de_fabrica"    # fuentes en el repo (al correr desde el código)
MARCA = "plugins_de_fabrica.json"


_HASHES = {}      # (ruta, mtime, tamaño) -> sha256: la cinta pregunta seguido y la rueda no cambia


def instalada_es_de_fabrica(nombre):
    """B-1332 (N1): True si `nombre` es un plugin de fábrica Y lo instalado es su rueda (el hash de `DE_FABRICA`): una rueda
    ajena con el mismo id, o una que la persona actualizó, no figura como de fábrica ni ocupa su botón grande."""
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
    return _HASHES[clave] == DE_FABRICA[nombre]["sha256"]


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
    except Exception:
        sdk_paquetes.borrar_o_diferir(destino)      # el próximo arranque lo reintenta limpio
        sdk_aprobaciones.revocar(nombre)
        raise
    return True


def aprovisionar():
    """Primer arranque: instala y activa los plugins de fábrica que todavía no se anotaron. Nunca lanza (el arranque no
    depende de esto); con `OMNICAD_PLUGINS` (lista fijada a mano) u `OMNICAD_SIN_FABRICA` no hace nada. Devuelve los ids puestos."""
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
    for nombre in IDS_DE_FABRICA:
        if nombre in hechos:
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
