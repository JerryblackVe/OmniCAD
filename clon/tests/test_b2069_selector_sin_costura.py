# -*- coding: utf-8 -*-
"""B-2069: «paralelas a Z» no toma la costura de un agujero, y el agujero se puede suprimir después."""
from omnicad import api


def llamar(sesion, nombre, **args):
    r = api.llamar(sesion, nombre, args)
    assert r["ok"], r
    return r["result"]


def _placa_con_agujero():
    s = api.Sesion()
    llamar(s, "create_box", length=40, width=20, height=10)
    llamar(s, "create_hole", face=">Z", diameter=6, through_all=True)
    return s


def _cuantas(s, selector):
    return len(llamar(s, "find_edges", selector=selector)["edges"])


def test_paralelas_a_z_son_las_cuatro_de_afuera():
    s = _placa_con_agujero()
    total = _cuantas(s, "all")
    assert _cuantas(s, "|Z") == 4
    assert _cuantas(s, "%LINE and |Z") == 4
    assert _cuantas(s, "not |Z") == total - 5       # la costura no aparece por el `not`
    assert _cuantas(s, "not (|Z or |X)") == total - _cuantas(s, "|Z or |X") - 1
    assert _cuantas(s, "%LINE") == 13               # sigue estando: 12 de la caja y la costura


def test_empalmar_las_verticales_deja_suprimir_el_agujero():
    s = _placa_con_agujero()
    llamar(s, "fillet", edges="|Z", radius=2)
    agujero = s.doc.operaciones[1].id
    llamar(s, "suppress_feature", feature=agujero)
    assert [r.estado for r in s.doc.resultados] == ["ok", "suprimida", "ok"], [r.mensaje for r in s.doc.resultados]
