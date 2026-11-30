"""FL-10t: el dibujo repite la malla de un documento sin volver al mallador de OCC."""

import numpy as np
import pytest

from omnicad import api
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import render_cpu as rc
from omnicad.ui.visor3d import teselar_cuerpo


def _paso(sesion, nombre, **args):
    r = api.llamar(sesion, nombre, args)
    assert r["ok"], r


@pytest.fixture
def llamadas(monkeypatch):
    formas, triangular = [], geo._triangulaciones

    def contar(forma, *args):
        formas.append(forma)
        return triangular(forma, *args)

    monkeypatch.setattr(geo, "_triangulaciones", contar)
    return formas


def _mallas(doc):
    return [teselar_cuerpo(c.forma, 0.05, 0.3, False) for c in doc.estado_final.cuerpos.values()]


def _iguales(primera, segunda):
    for a, b in zip(primera, segunda, strict=True):
        np.testing.assert_array_equal(a, b)


def test_segunda_malla_del_documento_no_triangula(llamadas):
    s = api.Sesion()
    _paso(s, "create_box", length=5, width=5, height=5)
    _paso(s, "create_box", length=5, width=5, height=5, x=20)
    primera = _mallas(s.doc)
    assert len(llamadas) == 2
    segunda = _mallas(s.doc)
    assert len(llamadas) == 2
    for a, b in zip(primera, segunda, strict=True):
        assert a[0].shape == (36, 3)
        _iguales(a, b)
    for cuerpo, (vertices, _) in zip(s.doc.estado_final.cuerpos.values(), segunda, strict=True):
        seleccion = geo.teselar_por_cara(cuerpo.forma, 0.05, 0.3)
        np.testing.assert_array_equal(np.concatenate([t.reshape(-1, 3) for _, t in seleccion]), vertices)
    assert len(llamadas) == 2


@pytest.mark.parametrize("fallo", ["malla_borrada", "lectura_rota"])
def test_cuerpo_ya_modificado_invalida_y_vuelve_al_camino_normal(llamadas, monkeypatch, fallo):
    s = api.Sesion()
    _paso(s, "create_box", length=5, width=5, height=5)
    _paso(s, "create_box", length=5, width=5, height=5, x=20)
    _paso(s, "create_box", length=3, width=3, height=9, operation="join")
    antes = _mallas(s.doc)
    assert antes[0][0][:, 2].max() == 9
    _paso(s, "create_box", length=3, width=3, height=11, operation="join")
    cambiada = s.doc.estado_final.cuerpos["op1.c1"].forma
    assert geo.es_valida(cambiada)
    assert geo.volumen_exacto(cambiada) == pytest.approx(179)
    llamadas.clear()
    despues = _mallas(s.doc)
    assert llamadas == [cambiada]
    assert despues[0][0][:, 2].max() == 11
    _iguales(antes[1], despues[1])

    if fallo == "malla_borrada":
        geo.BRepTools.Clean_s(cambiada)
    else:
        def romper(*_):
            raise RuntimeError("caché rota")

        monkeypatch.setattr(geo, "_triangulaciones_vigentes", romper)
    _iguales(teselar_cuerpo(cambiada, 0.05, 0.3, False), despues[0])
    assert llamadas == [cambiada, cambiada]


def test_cambiar_detalle_o_forzar_mallado_no_reusa_la_malla(llamadas):
    forma = geo.cilindro(5, 10)
    gruesa, _ = rc.malla_suave(forma, 0.5, 0.8)
    fina, _ = rc.malla_suave(forma, 0.02, 0.2)
    assert 0 < len(gruesa) < len(fina)
    assert llamadas == [forma, forma]
    _iguales(rc.malla_suave(forma, 0.5, 0.8, rehacer=True), rc.malla_suave(forma, 0.5, 0.8))
    assert llamadas == [forma, forma, forma]
