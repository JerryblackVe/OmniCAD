# -*- coding: utf-8 -*-
"""B-337: el proceso aparte malla de una vez los cuerpos con la misma deflexión (BRepMesh reparte las caras en hilos) y
deja la misma malla que cuerpo por cuerpo; si la vía rápida falla, cada cuerpo se malla por el camino de siempre."""
import numpy as np
import pytest

from omnicad import api
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import motor
from omnicad.timeline import calculo_aislado


@pytest.fixture(autouse=True)
def opencascade():
    with motor.fijar_motor("opencascade"):
        yield


def _formas():
    """Una caja ya modificada por un empalme (paso anterior) y dos cajas más: la misma deflexión fija."""
    s = api.Sesion()
    assert api.llamar(s, "create_box", {"length": 20, "width": 20, "height": 20, "name": "Caja"})["ok"]
    assert api.llamar(s, "fillet", {"edges": "|Z", "radius": 3, "body": "Caja"})["ok"]
    for x in (40, 80):
        assert api.llamar(s, "create_box", {"length": 10, "width": 10, "height": 10, "x": x})["ok"]
    return [c.forma for c in s.doc.estado_final.cuerpos.values()]


def _malladas(formas):
    from OCP.BRep import BRep_Tool
    from OCP.TopLoc import TopLoc_Location
    return [BRep_Tool.Triangulation_s(c, TopLoc_Location()) is not None for f in formas for c in geo.caras(f)]


def _mallas(formas):
    return [calculo_aislado._malla(f, 0.05, 0.3) for f in formas]


def _iguales(a, b):
    assert len(a) == len(b)
    for (va, na, aa), (vb, nb, ab) in zip(a, b, strict=True):
        assert va.shape == vb.shape and aa.shape == ab.shape
        np.testing.assert_allclose(va, vb, atol=1e-6)
        np.testing.assert_allclose(na, nb, atol=1e-6)


def test_mallar_juntos_deja_la_misma_malla_que_cuerpo_por_cuerpo():
    solo = _mallas(_formas())
    formas = _formas()
    assert len(formas) == 3 and all(geo.es_valida(f) for f in formas)
    calculo_aislado._mallar_juntos(formas, 0.05, 0.3)
    assert all(_malladas(formas))       # la vía rápida corrió de verdad
    _iguales(_mallas(formas), solo)
    assert all(len(v) > 0 for v, _, _ in solo)


def test_si_mallar_juntos_falla_cada_cuerpo_se_malla_como_siempre(monkeypatch):
    solo = _mallas(_formas())
    formas = _formas()

    def rota(_formas):
        raise RuntimeError("falla simulada")

    monkeypatch.setattr(calculo_aislado.geo, "compuesto", rota)
    calculo_aislado._mallar_juntos(formas, 0.05, 0.3)
    monkeypatch.undo()
    assert not any(_malladas(formas))
    _iguales(_mallas(formas), solo)
