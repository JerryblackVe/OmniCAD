# -*- coding: utf-8 -*-
"""P-226: un tubo largo y fino (la bobina `CuCoil` de un STEP: 1,29 M triángulos) se malla con una grilla propia, con
la deflexión y el ángulo pedidos; si la vía rápida no puede, el tubo se malla como antes (B-516)."""
import numpy as np
import pytest
from OCP.BRep import BRep_Tool
from OCP.BRepGProp import BRepGProp_Face
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
from OCP.gp import gp_Pnt, gp_Vec
from OCP.TopAbs import TopAbs_REVERSED

from omnicad import api
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import render_cpu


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


def _malla_mira_como_el_solido(forma):
    """Fracción de triángulos de cada cara cuya normal (el sentido de sus vértices) coincide con la de la cara."""
    fracciones = []
    for cara, tris in geo.teselar_por_cara(forma, 0.05, 0.3):
        bien = muestra = 0
        for a, b, c in tris[::max(1, len(tris) // 20)]:
            proyeccion = GeomAPI_ProjectPointOnSurf(gp_Pnt(*((a + b + c) / 3)), BRep_Tool.Surface_s(cara))
            punto, normal = gp_Pnt(), gp_Vec()
            BRepGProp_Face(cara).Normal(*proyeccion.LowerDistanceParameters(), punto, normal)
            bien += float(np.dot(np.cross(b - a, c - a), normal.Coord())) > 0
            muestra += 1
        fracciones.append(bien / muestra)
    return fracciones


@pytest.mark.parametrize("con_grilla", (True, False))
def test_la_tapa_invertida_no_se_dibuja_al_reves(monkeypatch, con_grilla):
    """B-978: en la bobina una tapa es REVERSED; salía al revés con la grilla y con la partición de B-516."""
    forma = _bobina()
    assert TopAbs_REVERSED in [c.Orientation() for c in geo.caras(forma)]
    geo._tubo_vista.cache_clear()
    if not con_grilla:
        def falla(*_):
            raise RuntimeError("falla simulada")

        monkeypatch.setattr(geo, "_estaciones", falla)
        assert geo._mallar_tubo(forma, 0.05, 0.3) is None and geo._dividir_para_malla(forma) is not None
    assert _malla_mira_como_el_solido(forma) == [1.0, 1.0, 1.0]


def test_lo_que_no_es_tubo_no_usa_la_grilla():
    s = api.Sesion()
    assert api.llamar(s, "create_cylinder", {"radius": 2, "height": 300})["ok"]
    forma = next(iter(s.doc.estado_final.cuerpos.values())).forma
    assert geo._mallar_tubo(forma, 0.05, 0.3) is None
