"""El motor, cargado sin pasar por el __init__ del plugin (que importa omnicad.sdk): solo necesita OCP y numpy."""
import importlib
import importlib.machinery
import importlib.util
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent


def cargar_motor():
    paquete = "omnicad_plugin_cortar_unir"
    if paquete not in sys.modules:
        spec = importlib.machinery.ModuleSpec(paquete, None, is_package=True)
        spec.submodule_search_locations = [str(RAIZ / paquete)]
        sys.modules[paquete] = importlib.util.module_from_spec(spec)
    return importlib.import_module(f"{paquete}.motor")


@pytest.fixture(scope="session")
def m():
    return cargar_motor()
