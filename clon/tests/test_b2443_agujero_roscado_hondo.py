"""B-2443: un agujero roscado modelado mucho más hondo que la pieza rosca solo donde hay material (antes: error)."""
import pytest

from omnicad import api
from omnicad.nucleo import geometria as geo


def _agujero(rosca, hondo):
    s = api.Sesion()
    assert api.llamar(s, "create_box", {"length": 40, "width": 40, "height": 20})["ok"]
    r = api.llamar(s, "create_hole", {"face": ">Z", "depth": hondo, "hole_tap": "modeled", "thread": rosca})
    return s, r


@pytest.mark.parametrize("rosca,hondo", [("M6", 50), ("M6", 100), ("M10", 100)])
def test_mas_hondo_que_la_pieza_rosca_todo_el_espesor(rosca, hondo):
    s, r = _agujero(rosca, hondo)
    assert r["ok"], r
    forma = next(iter(s.doc.estado_final.cuerpos.values())).forma
    s2, r2 = _agujero(rosca, 30)                  # el que ya andaba
    assert r2["ok"], r2
    assert geo.es_valida(forma)
    assert geo.volumen(forma) == pytest.approx(geo.volumen(next(iter(s2.doc.estado_final.cuerpos.values())).forma), rel=1e-4)
