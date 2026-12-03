# -*- coding: utf-8 -*-
"""REN-06: el mallado calcula los índices de cada cara UNA vez (antes dos: una para los triángulos y otra para las
normales), sin cambiar la malla. Cubre también un cuerpo ya modificado por pasos anteriores (movido, rotado, empalmado)."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np
import pytest

from omnicad.nucleo import analisis
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import referencias as refs
from omnicad.nucleo import render_cpu as rc
from omnicad.nucleo import solidos_modificar as sm

DEFL, ANG = 0.05, 0.3


def _modificado():
    """Caja con empalme, movida y rotada: cada paso previo deja la ubicación de sus caras distinta de la identidad."""
    caja = geo.caja(20, 30, 10)
    caja = sm.empalme(caja, [{"aristas": [refs.subformas(caja, "arista")[0]], "tipo": "constante", "radio": 2}],
                      cadena_tangente=False)
    return geo.rotar(geo.trasladar(caja, (15, -7, 3)), (0, 0, 0), (0, 0, 1), 35)


CASOS = {"caja": lambda: geo.caja(20, 30, 10), "cilindro": lambda: geo.cilindro(8, 25, (3, 4, 5)), "modificado": _modificado}


@pytest.fixture(autouse=True)
def cache_vacia():
    rc._vaciar_cache_caras()
    yield
    rc._vaciar_cache_caras()


def _contar(monkeypatch):
    llamadas = []
    original = geo._indices_cara
    monkeypatch.setattr(geo, "_indices_cara", lambda cara, tri, loc, *resto: llamadas.append(cara) or original(cara, tri, loc, *resto))
    return llamadas


def _referencia(forma):
    """La malla de antes: triángulos con una llamada a `_indices_cara` y las normales con otra."""
    from OCP.BRep import BRep_Tool
    partes = []
    for cara, tri, loc in geo._triangulaciones(forma, DEFL, ANG, True):
        ubic, local = cara.Location(), cara
        if not ubic.IsIdentity():
            local = cara.Located(geo.TopLoc_Location())
            tri = BRep_Tool.Triangulation_s(local, loc)
        tris = geo._nodos_mundo(tri, loc)[geo._indices_cara(local, tri, loc)]
        idx = geo._indices_cara(local, tri, loc)
        partes.append((tris, idx))
    return partes


@pytest.mark.parametrize("caso", CASOS)
def test_malla_cara_igual_a_la_de_antes(caso):
    forma = CASOS[caso]()
    for cara, tri, loc in geo._triangulaciones(forma, DEFL, ANG, True):
        tris, idx = geo._malla_cara(cara, tri, loc)
        assert np.array_equal(idx, geo._indices_cara(cara, tri, loc))
        assert np.array_equal(tris, geo._nodos_mundo(tri, loc)[idx])
        assert np.array_equal(tris, geo._triangulos_cara(cara, tri, loc))


@pytest.mark.parametrize("caso", CASOS)
def test_con_indices_trae_lo_mismo_que_teselar_por_cara(caso):
    forma = CASOS[caso]()
    simple = geo.teselar_por_cara(forma, DEFL, ANG, True)
    con = geo.teselar_por_cara_con_indices(forma, DEFL, ANG, True)
    assert len(simple) == len(con) > 0
    for (c1, t1), (c2, t2, idx, tri, loc) in zip(simple, con, strict=True):
        assert c1.IsSame(c2) and np.array_equal(t1, t2)
        assert np.array_equal(idx, geo._indices_cara(c2, tri, loc))


@pytest.mark.parametrize("caso", CASOS)
def test_mallas_por_cara_una_llamada_por_cara(caso, monkeypatch):
    forma = CASOS[caso]()
    caras = len(list(geo._triangulaciones(forma, DEFL, ANG, True)))
    llamadas = _contar(monkeypatch)
    partes = rc._mallas_por_cara(forma, DEFL, ANG, True)
    assert len(partes) == caras > 0
    assert len(llamadas) == caras, f"{len(llamadas)} llamadas a _indices_cara para {caras} caras"
    for (_c, vert, _n), (tris, _i) in zip(partes, _referencia(forma), strict=True):
        assert np.allclose(vert, tris.reshape(-1, 3), atol=1e-9)


@pytest.mark.parametrize("caso", CASOS)
def test_analisis_una_llamada_por_cara(caso, monkeypatch):
    forma = CASOS[caso]()
    caras = len(geo.teselar_por_cara(forma, DEFL, ANG, True))
    llamadas = _contar(monkeypatch)
    verts, norms, _curv, bloques = analisis._malla(forma, DEFL, ANG, False)
    assert len(llamadas) == caras, f"{len(llamadas)} llamadas a _indices_cara para {caras} caras"
    assert len(verts) == len(norms) > 0 and bloques
