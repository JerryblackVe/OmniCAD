"""Carga el motor sin ejecutar el __init__ del plugin (que importa omnicad.sdk)."""
import importlib
import importlib.util
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent


def cargar_motor():
    paquete = "omnicad_plugin_trace_pro"
    if paquete not in sys.modules:
        spec = importlib.machinery.ModuleSpec(paquete, None, is_package=True)
        spec.submodule_search_locations = [str(RAIZ / paquete)]
        modulo = importlib.util.module_from_spec(spec)
        sys.modules[paquete] = modulo
    return importlib.import_module(f"{paquete}.motor")
