# -*- coding: utf-8 -*-
"""P-226: un tubo largo y fino (la bobina `CuCoil` de un STEP: 1,29 M triángulos) se malla con una grilla propia, con
la deflexión y el ángulo pedidos; si la vía rápida no puede, el tubo se malla como antes (B-516)."""
import numpy as np
import pytest

from omnicad import api
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import motor, render_cpu


@pytest.fixture(autouse=True)
def opencascade():
    with motor.fijar_motor("opencascade"):
        yield


def _bobina():
    """Bobina Ø200 de sección 3 (5 vueltas: 3,1 m de tubo) ya movida y girada por un paso posterior (regla de B-453)."""
    s = api.Sesion()
    r = api.llamar(s, "create_coil", {"diameter": 200, "revolutions": 5, "height": 30, "section_size": 3})
    assert r["ok"], r
    cuerpo = r["result"]["bodies_created"][0]["id"]
    assert api.llamar(s, "move_body", {"body": cuerpo, "translate": [5, -7, 11], "rotate": [10, 20, 0]})["ok"]
    forma = s.cuerpo(cuerpo).forma
    assert geo.es_valida(forma)
    return forma


def _triangulos(forma):
    malladas = geo.teselar_por_cara(forma, 0.05, 0.3)
    assert [c.IsSame(m) for c, (m, _) in zip(geo.caras(forma), malladas, strict=True)] == [True] * 3
    return np.concatenate([t for _, t in malladas])


def _volumen(tris):
    return float(np.einsum("ij,ij->i", tris[:, 0], np.cross(tris[:, 1], tris[:, 2])).sum()) / 6


def test_bobina_movida_se_malla_con_la_grilla_propia():
    forma = _bobina()
    assert geo._mallar_tubo(forma, 0.05, 0.3) is not None          # la vía rápida la reconoce
    tris = _triangulos(forma)
    assert 10_000 < len(tris) < 80_000                              # BRepMesh: 305 mil
    # Sección de 21 lados (ángulo 0,3) inscripta: 1,5 % menos de volumen; en el lugar del cuerpo movido y girado.
    assert _volumen(tris) == pytest.approx(geo.volumen_exacto(forma), rel=0.03)
    mn, mx = geo.caja_envolvente(forma)
    np.testing.assert_allclose(tris.reshape(-1, 3).min(axis=0), mn, atol=0.1)
    np.testing.assert_allclose(tris.reshape(-1, 3).max(axis=0), mx, atol=0.1)
    # Normales exactas hacia afuera, del mismo lado que los triángulos.
    v, n = render_cpu.malla_suave(forma, 0.05, 0.3)
    t = v.reshape(-1, 3, 3)
    caras = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
    caras /= np.linalg.norm(caras, axis=1)[:, None]
    assert np.isfinite(n).all() and (np.einsum("tkj,tj->tk", n.reshape(-1, 3, 3), caras) > 0.8).all()


def test_si_la_grilla_falla_el_tubo_se_malla_como_antes(monkeypatch):
    forma = _bobina()
    geo._tubo_vista.cache_clear()

    def falla(*_):
        raise RuntimeError("falla simulada")

    monkeypatch.setattr(geo, "_estaciones", falla)
    assert geo._mallar_tubo(forma, 0.05, 0.3) is None
    tris = _triangulos(forma)                                       # la partición de B-516, sin error a la vista
    assert len(tris) > 0
    assert _volumen(tris) == pytest.approx(geo.volumen_exacto(forma), rel=0.03)


def test_lo_que_no_es_tubo_no_usa_la_grilla():
    s = api.Sesion()
    assert api.llamar(s, "create_cylinder", {"radius": 2, "height": 300})["ok"]
    forma = next(iter(s.doc.estado_final.cuerpos.values())).forma
    assert geo._mallar_tubo(forma, 0.05, 0.3) is None
