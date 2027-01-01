"""B-2448: una rosca cónica sin designación daba error sin decir que hay que pasar `thread`."""
import pytest

from omnicad import api
from omnicad.nucleo.solidos_crear import FAMILIAS_ROSCA


@pytest.mark.parametrize("familia", [k for k, v in api.herramientas_modificar._FAMILIA.items() if FAMILIAS_ROSCA[v]["conica"]])
@pytest.mark.parametrize("modelada", [False, True])
def test_el_error_nombra_thread_y_la_pista_sirve(familia, modelada):
    s = api.Sesion()
    assert api.llamar(s, "create_cylinder", {"radius": 10, "height": 30})["ok"]
    r = api.llamar(s, "create_thread", {"faces": "%CYLINDER", "family": familia, "modeled": modelada})
    assert not r["ok"] and "thread" in r["mensaje"] and len(s.doc.operaciones) == 1, r
    ejemplo = r["pistas"][0].split("thread='")[1].split("'")[0]
    assert api.llamar(s, "create_thread", {"faces": "%CYLINDER", "thread": ejemplo})["ok"]
