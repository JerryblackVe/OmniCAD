"""Plugins de fábrica: vienen con OmniCAD, instalados y activados desde el primer arranque (P-570).

La fuente de cada uno vive en `plugins_de_fabrica/<id>/` (un plugin normal con su `pyproject.toml`). La rueda NO se
guarda en git: el armado del instalador la hace (`armar_ruedas`, desde `instalador/armar.py`) en `recursos/plugins_de_fabrica/`;
al correr desde el código, si no hay rueda armada, se arma sola desde la fuente. En el primer arranque se instala y se
autoriza como si la persona lo hubiera hecho; después es un plugin más: se actualiza, desactiva o elimina desde
Archivo › Plugins y la decisión se respeta (no se vuelve a instalar: el id queda anotado en `plugins_de_fabrica.json`).
"""
import json
import logging
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from . import RECURSOS, sdk_paquetes

_LOG = logging.getLogger(__name__)

# La lista central: sumar un plugin de fábrica es agregar su id acá y su carpeta en `plugins_de_fabrica/`.
IDS_DE_FABRICA = ("patrones_pro",)
CARPETA_RUEDAS = RECURSOS / "plugins_de_fabrica"            # ruedas armadas (instalador); no van a git
CARPETA_FUENTES = RECURSOS.parents[2] / "plugins_de_fabrica"    # fuentes en el repo (al correr desde el código)
MARCA = "plugins_de_fabrica.json"


def es_de_fabrica(tipo):
    """True si `tipo` (la clave de un comando o un paso, `plugin_<id>__<nombre>`) es de un plugin de fábrica."""
    return any(tipo.startswith(f"plugin_{nombre}__") for nombre in IDS_DE_FABRICA)


def armar_ruedas(salida=CARPETA_RUEDAS):
    """Arma la rueda de cada plugin de fábrica en `salida` (vacía antes: nunca queda una versión vieja). La llama el instalador."""
    from . import sdk
    salida = Path(salida)
    for vieja in salida.glob("*.whl"):
        vieja.unlink()
    return [sdk_paquetes.empaquetar(CARPETA_FUENTES / nombre, salida, sdk.GRUPO_ENTRADA, sdk._id_valido)
            for nombre in IDS_DE_FABRICA]


def _rueda(nombre, temporal):
    """La rueda armada del plugin o, sin ella (desde el código), la armada ahora desde su fuente; None si no hay ninguna."""
    ruedas = sorted(CARPETA_RUEDAS.glob(f"omnicad_plugin_{nombre}-*.whl"))
    if ruedas:
        return ruedas[-1]
    from . import sdk
    if (CARPETA_FUENTES / nombre / "pyproject.toml").is_file():
        return sdk_paquetes.empaquetar(CARPETA_FUENTES / nombre, temporal, sdk.GRUPO_ENTRADA, sdk._id_valido)
    return None


def _hechos(ruta):
    try:
        datos = json.loads(ruta.read_text(encoding="utf-8"))
        return [n for n in datos if isinstance(n, str)] if isinstance(datos, list) else []
    except (OSError, ValueError):
        return []


def aprovisionar():
    """Primer arranque: instala y activa los plugins de fábrica que todavía no se anotaron. Nunca lanza (el arranque no
    depende de esto); con `OMNICAD_PLUGINS` (lista fijada a mano) u `OMNICAD_SIN_FABRICA` no hace nada. Devuelve los ids puestos."""
    if "OMNICAD_PLUGINS" in os.environ or "OMNICAD_SIN_FABRICA" in os.environ:
        return []
    from . import sdk
    marca = sdk.carpeta_datos() / MARCA      # por `sdk`: las pruebas cambian esa carpeta
    hechos = _hechos(marca)
    puestos = []
    for nombre in IDS_DE_FABRICA:
        if nombre in hechos:
            continue
        try:
            if nombre not in sdk.plugins_instalados():      # ya instalado a mano: se respeta su estado, solo se anota
                with TemporaryDirectory() as temporal:
                    rueda = _rueda(nombre, Path(temporal))
                    if rueda is None:
                        _LOG.warning("Plugin de fábrica %s: no hay rueda ni fuente", nombre)
                        continue
                    sdk.instalar_plugin(rueda, nombre)
                try:
                    sdk.guardar_autorizados((*sdk.autorizados(), nombre))
                except Exception:
                    sdk.eliminar_plugin(nombre)     # sin activar no se deja instalado: el próximo arranque lo reintenta limpio
                    raise
                puestos.append(nombre)
            hechos.append(nombre)
        except Exception:
            _LOG.exception("No se pudo poner el plugin de fábrica %s", nombre)
    if len(hechos) != len(_hechos(marca)):
        sdk._escribir_json(marca, sorted(hechos))
    return puestos
