# -*- coding: utf-8 -*-
"""P-452: la previa de Mover mueve la malla ya hecha del cuerpo (vía rápida) en vez de teselar; con un cuerpo ya
modificado por un paso anterior (empalme) coincide con el teselado normal, y si el original no está mallado cae solo."""
import numpy as np
import pytest
from PySide6.QtWidgets import QApplication
from omnicad import api
from omnicad.nucleo import geometria as geo
from omnicad.timeline.ops_solido import copia_rigida
from omnicad.ui import visor3d as vis


@pytest.fixture
def sesion():
    """Una caja con una arista redondeada: un cuerpo ya modificado por un paso anterior (regla de las vías rápidas)."""
    QApplication.instance() or QApplication([])
    s = api.Sesion()
    assert api.llamar(s, "create_box", {"length": 20, "width": 10, "height": 10})["ok"]
    aristas = api.llamar(s, "find_edges", {})["result"]["edges"]
    assert api.llamar(s, "fillet", {"edges": aristas[0]["id"], "radius": 2})["ok"]
    return s


def _movido(s, **kw):
    cid = next(iter(s.doc.estado_final.cuerpos))
    original = s.doc.estado_final.cuerpos[cid].forma
    r = api.llamar(s, "move_body", {"body": cid, **kw})
    assert r["ok"], r
    return original, s.doc.estado_final.cuerpos[cid].forma


def test_movido_queda_anotado_y_coincide_con_teselar(sesion):
    original, nueva = _movido(sesion, translate=["7", "-3", "0"], rotate=["0", "0", "30"])
    o = copia_rigida(nueva)
    assert o is not None and o[0] is original
    v = vis.Visor3D()
    base = v.datos_cuerpo(original)
    v._cache[id(original)] = base
    rapido = v._datos_de_copia(nueva, {})
    assert rapido is not None
    exacto = v.datos_cuerpo(nueva)
    assert np.allclose(vis.caja_columnas(rapido[1]), vis.caja_columnas(exacto[1]), atol=0.06)


def test_sin_original_mallado_cae_a_la_via_normal(sesion):
    _, nueva = _movido(sesion, translate=["5", "0", "0"])
    assert vis.Visor3D()._datos_de_copia(nueva, {}) is None


def test_con_escala_no_se_anota(sesion):
    from omnicad.nucleo.solidos_crear_patrones import _gp_trsf_rigida
    m = np.identity(4)
    m[0, 0] = 2
    assert _gp_trsf_rigida(m) is None
    assert geo.es_valida(sesion.doc.estado_final.cuerpos[next(iter(sesion.doc.estado_final.cuerpos))].forma)
