# -*- coding: utf-8 -*-
"""P-227: la vista provisional al abrir (B-914) malla juntos los cuerpos guardados (B-337, en hilos) y deja la misma
malla que de a uno; si la vía rápida falla, cada cuerpo se malla por el camino de siempre, sin error."""
import numpy as np
import pytest

from omnicad import api
from omnicad.io_archivos import proyecto
from omnicad.nucleo import aislado
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import motor
from omnicad.timeline import calculo_aislado, documento

MALLAR = 0.05, 0.3


@pytest.fixture(autouse=True)
def opencascade():
    with motor.fijar_motor("opencascade"):
        yield


@pytest.fixture
def ruta(tmp_path, monkeypatch):
    """Una caja ya modificada por un empalme (paso anterior), otra caja y un cilindro (3 caras), de otra versión."""
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "datos"))
    s = api.Sesion()
    assert api.llamar(s, "create_box", {"length": 20, "width": 20, "height": 20, "name": "Caja"})["ok"]
    assert api.llamar(s, "fillet", {"edges": "|Z", "radius": 3, "body": "Caja"})["ok"]
    assert api.llamar(s, "create_box", {"length": 10, "width": 10, "height": 10, "x": 40})["ok"]
    assert api.llamar(s, "create_cylinder", {"height": 10, "radius": 4, "x": 80})["ok"]
    ruta = tmp_path / "pieza.omnicad"
    with monkeypatch.context() as m:
        m.setattr(proyecto, "VERSION", "0.0.0-otra")
        m.setattr(documento, "_SEGUNDOS_CACHE", 0)
        proyecto.guardar(s.doc, ruta)
    return ruta


def _de_a_uno(ruta):
    estado = proyecto.estado_guardado(ruta)
    return {cid: calculo_aislado._malla(c.forma, *MALLAR) for cid, c in estado.cuerpos.items()}


def _vista(ruta):
    salida = aislado._prevuelo_abrir(str(ruta), mallar=MALLAR, sin_verificar=True)
    datos = calculo_aislado._decodificar(salida["calculo"])
    assert all(geo.es_valida(c.forma) for c in datos["estado"].cuerpos.values())
    return datos["mallas"]


def _iguales(a, b):
    assert a.keys() == b.keys() and len(a) == 3
    for cid in a:
        for x, y in zip(a[cid], b[cid], strict=True):
            assert x.shape == y.shape and len(x) > 0
            np.testing.assert_allclose(x, y, atol=1e-6)


def test_la_vista_malla_juntos_y_deja_la_misma_malla(ruta, monkeypatch):
    solo = _de_a_uno(ruta)
    juntas, real = [], calculo_aislado._mallar_juntos

    def espia(formas, *args):
        formas = list(formas)
        real(formas, *args)
        juntas.extend(formas)

    monkeypatch.setattr(calculo_aislado, "_mallar_juntos", espia)
    _iguales(_vista(ruta), solo)
    assert len(juntas) == 3          # la vía rápida corrió con los 3, el empalmado incluido


def test_cuerpo_de_pocas_caras_sin_bspline_se_malla_junto():
    s = api.Sesion()
    for x in (0, 20):
        assert api.llamar(s, "create_cylinder", {"height": 10, "radius": 4, "x": x})["ok"]
    formas = [c.forma for c in s.doc.estado_final.cuerpos.values()]
    assert all(len(geo.caras(f)) == 3 for f in formas)
    calculo_aislado._mallar_juntos(formas, *MALLAR)
    from OCP.BRep import BRep_Tool
    from OCP.TopLoc import TopLoc_Location
    assert all(BRep_Tool.Triangulation_s(c, TopLoc_Location()) is not None for f in formas for c in geo.caras(f))


def test_si_la_via_rapida_falla_la_vista_malla_de_a_uno(ruta, monkeypatch):
    solo = _de_a_uno(ruta)

    def rota(*args):
        raise RuntimeError("falla simulada")

    monkeypatch.setattr(calculo_aislado, "_mallar_juntos", rota)
    _iguales(_vista(ruta), solo)
