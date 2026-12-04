# -*- coding: utf-8 -*-
"""P-246: las caras «cinta» (dos aristas larguísimas de miles de polos, como los flancos y fondos de la varilla roscada
de `IMPRESORA 3D.step`, que BRepMesh tardaba 14,6 s en mallar) se cosen con una malla propia; si la vía rápida no
puede, el cuerpo se malla como antes. La varilla real no entra en el repo (55 MB): una bobina de sección cuadrada tiene
la misma forma (4 caras laterales en cinta) y se prueba bajando el umbral de polos."""
from collections import Counter

import numpy as np
import pytest

from omnicad import api
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import motor, render_cpu
from omnicad.timeline import calculo_aislado

DEFLEXION, ANGULAR = 0.1, 0.3


@pytest.fixture(autouse=True)
def opencascade(monkeypatch):
    monkeypatch.setattr(geo, "POLOS_CINTA", 100)     # las hélices de la bobina tienen 130 polos; la varilla, 72 mil
    geo._cinta_vista.cache_clear()
    with motor.fijar_motor("opencascade"):
        yield
    geo._cinta_vista.cache_clear()


def _bobina():
    """Bobina de sección cuadrada, 10 vueltas, ya movida y girada por un paso posterior (regla de B-453)."""
    s = api.Sesion()
    r = api.llamar(s, "create_coil", {"diameter": 20, "revolutions": 10, "height": 40, "section": "square",
                                       "section_size": 2})
    assert r["ok"], r
    cuerpo = r["result"]["bodies_created"][0]["id"]
    assert api.llamar(s, "move_body", {"body": cuerpo, "translate": [5, -7, 11], "rotate": [10, 20, 0]})["ok"]
    forma = s.cuerpo(cuerpo).forma
    assert geo.es_valida(forma) and len(geo.caras(forma)) == 6
    return forma


def _volumen(tris):
    tris = tris.astype(float)
    return float(np.einsum("ij,ij->i", tris[:, 0], np.cross(tris[:, 1], tris[:, 2])).sum()) / 6


def _malla(forma):
    v, n = render_cpu.malla_suave(forma, DEFLEXION, ANGULAR)
    return v.reshape(-1, 3, 3), n.reshape(-1, 3, 3)


def test_bobina_movida_se_cose_como_cinta():
    forma = _bobina()
    mallada = geo._mallar_cinta(forma, DEFLEXION, ANGULAR)
    assert mallada is not None                                      # la vía rápida la reconoce
    assert [o.IsSame(c) for o, (c, *_) in zip(geo.caras(forma), mallada, strict=True)] == [True] * 6
    tris, normales = _malla(forma)
    # Hélices inscriptas (ángulo 0,3): un poco menos de volumen; en el lugar del cuerpo movido y girado, sin caras al
    # revés (una cara invertida restaba su parte en vez de sumarla).
    assert _volumen(tris) == pytest.approx(geo.volumen_exacto(forma), rel=0.02)
    mn, mx = geo.caja_envolvente(forma)
    np.testing.assert_allclose(tris.reshape(-1, 3).min(axis=0), mn, atol=0.15)
    np.testing.assert_allclose(tris.reshape(-1, 3).max(axis=0), mx, atol=0.15)
    caras = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
    caras /= np.linalg.norm(caras, axis=1)[:, None]
    assert np.isfinite(normales).all() and (np.einsum("tkj,tj->tk", normales, caras) > 0.8).all()
    # La forma real queda sin malla: se cosió una copia (otros consumidores siguen con BRepMesh).
    assert all(geo.BRep_Tool.Triangulation_s(c, geo.TopLoc_Location()) is None for c in geo.caras(forma))


def test_si_el_cosido_falla_se_malla_como_antes(monkeypatch):
    forma = _bobina()
    referencia = _volumen(_malla(forma)[0])
    geo._cinta_vista.cache_clear()

    def falla(*_):
        raise RuntimeError("falla simulada")

    monkeypatch.setattr(geo, "_coser", falla)
    assert geo._mallar_cinta(forma, DEFLEXION, ANGULAR) is None
    tris, _ = _malla(forma)                                         # BRepMesh, sin error a la vista
    assert len(tris) > 0
    assert _volumen(tris) == pytest.approx(referencia, rel=0.02)


def test_una_cinta_que_se_aparta_de_la_superficie_cae_a_brepmesh():
    cintas = [geo.TopoDS.Face(c.Located(geo.TopLoc_Location())) for c in geo.caras(_bobina()) if geo._aristas_largas(c)]
    assert len(cintas) == 4 and all(geo._triangular_cinta(c, DEFLEXION, ANGULAR, {}) is not None for c in cintas)
    gruesa = {}
    for cara in cintas:
        geo._triangular_cinta(cara, 5.0, 1.5, gruesa)              # bordes de ~50 puntos para 10 vueltas
    # Con esos bordes los triángulos se apartan ~2,7 mm de la superficie: ninguna cara se cose.
    assert all(geo._triangular_cinta(c, DEFLEXION, ANGULAR, gruesa) is None for c in cintas)


def test_mallar_juntos_deja_la_cinta_para_su_malla_propia():
    forma = _bobina()
    calculo_aislado._mallar_juntos([forma], DEFLEXION, ANGULAR)
    assert all(geo.BRep_Tool.Triangulation_s(c, geo.TopLoc_Location()) is None for c in geo.caras(forma))


def test_lo_que_no_tiene_aristas_largas_no_usa_la_cinta(monkeypatch):
    monkeypatch.setattr(geo, "POLOS_CINTA", 2000)
    assert geo._mallar_cinta(_bobina(), DEFLEXION, ANGULAR) is None
    s = api.Sesion()
    assert api.llamar(s, "create_cylinder", {"radius": 2, "height": 300})["ok"]
    assert geo._mallar_cinta(next(iter(s.doc.estado_final.cuerpos.values())).forma, DEFLEXION, ANGULAR) is None


def test_la_cinta_no_deja_grietas_con_las_caras_vecinas_curvas():
    """Las puntas de la varilla son conos: si la cinta divide distinto que BRepMesh las aristas que comparten, la malla
    queda abierta (185 lados sueltos en la varilla, STL roto). Bobina recortada por una esfera: misma unión curva."""
    s = api.Sesion()
    r = api.llamar(s, "create_coil", {"diameter": 20, "revolutions": 10, "height": 40, "section": "square",
                                       "section_size": 2})
    assert r["ok"], r
    assert api.llamar(s, "create_sphere", {"radius": 21, "z": 20, "operation": "intersect"})["ok"]
    forma = next(iter(s.doc.estado_final.cuerpos.values())).forma
    assert geo._mallar_cinta(forma, DEFLEXION, ANGULAR) is not None
    lados = Counter()
    for _, tris in geo.teselar_por_cara(forma, DEFLEXION, ANGULAR):
        for a, b, c in np.round(tris, 5):
            lados.update(tuple(sorted((tuple(p), tuple(q)))) for p, q in ((a, b), (b, c), (c, a)))
    assert sum(1 for n in lados.values() if n != 2) == 0
