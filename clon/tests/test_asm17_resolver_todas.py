"""ASM-17 › «Resolver todas las restricciones» (Solve All Constraints, `constrain_components(solve_all=True)`): al aplicar una
restricción nueva, las anteriores del timeline se vuelven a cumplir; si se contradicen, error que las nombra."""
import json

import pytest

from omnicad import api
from omnicad.nucleo import geometria as g


def _ll(s, nombre, **args):
    r = api.llamar(s, nombre, args)
    assert r["ok"], (nombre, args, r)
    return r["result"]


def _caja(s, cid):
    return [round(v, 4) + 0.0 for p in g.caja_envolvente(s.cuerpo(cid).forma) for v in p]


@pytest.fixture
def tres():
    """A 20×20×10 fija (x, y −10..10, z 0..10); B 10³ en (45..55, 25..35, 7..17); C 10³ en (75..85, 25..35, 7..17)."""
    s = api.Sesion()
    a = _ll(s, "create_box", length=20, width=20, height=10, name="A")["bodies_created"][0]["id"]
    b = _ll(s, "create_box", length=10, width=10, height=10, x=50, y=30, z=7, name="B")["bodies_created"][0]["id"]
    c = _ll(s, "create_box", length=10, width=10, height=10, x=80, y=30, z=7, name="C")["bodies_created"][0]["id"]
    _ll(s, "create_component", bodies=[a], name="CA", grounded=True)
    _ll(s, "create_component", bodies=[b], name="CB")
    _ll(s, "create_component", bodies=[c], name="CC")
    return s, a, b, c


def _atar_c_a_b(s, b, c):
    """C queda con su vértice [75, 25, 7] sobre el vértice [55, 35, 17] de B (C = 55..65, 35..45, 17..27)."""
    _ll(s, "constrain_components", geometry1=[75, 25, 7], geometry2=[55, 35, 17], body1=c, body2=b)
    assert _caja(s, c) == [55, 35, 17, 65, 45, 27]


def test_sin_resolver_todas_lo_atado_no_sigue_y_con_resolver_todas_si(tres):
    s, a, b, c = tres
    _atar_c_a_b(s, b, c)
    _ll(s, "constrain_components", geometry1=">Z", geometry2=">Z", body1=b, body2=a)         # B baja 7 mm
    assert _caja(s, b) == [45, 25, 0, 55, 35, 10] and _caja(s, c) == [55, 35, 17, 65, 45, 27]    # C se quedó
    _ll(s, "undo")
    r = _ll(s, "constrain_components", geometry1=">Z", geometry2=">Z", body1=b, body2=a, solve_all=True)
    assert _caja(s, b) == [45, 25, 0, 55, 35, 10] and _caja(s, c) == [55, 35, 10, 65, 45, 20]    # C baja con B
    assert sorted(m["name"] for m in r["moved_components"]) == ["CB", "CC"]
    assert _caja(s, a) == [-10, -10, 0, 10, 10, 10]


def test_si_las_anteriores_ya_se_cumplen_resolver_todas_no_cambia_nada(tres):
    s, a, b, c = tres
    _ll(s, "constrain_components", geometry1=">Z", geometry2=">Z", body1=b, body2=a)
    _ll(s, "constrain_components", geometry1="<X", geometry2=">X", body1=b, body2=a, offset=2, solve_all=True)
    assert _caja(s, b) == [12, 25, 0, 22, 35, 10] and _caja(s, c) == [75, 25, 7, 85, 35, 17]


def test_restricciones_que_se_contradicen_dan_error_que_las_nombra_y_el_documento_no_cambia(tres):
    s, a, b, c = tres
    _ll(s, "constrain_components", geometry1="<X", geometry2=">X", body1=b, body2=a, offset=2, name="Lado")
    receta = json.dumps(s.doc.a_dict(), sort_keys=True)
    r = api.llamar(s, "constrain_components", dict(geometry1=[12, 25, 7], geometry2=[10, 10, 10], body1=b, body2=a,
                                                   name="Vertice", solve_all=True))
    assert not r["ok"] and r["error_kind"] == "OPERATION_FAILED", r
    assert "se contradicen" in r["mensaje"] and "«Lado»" in r["mensaje"]
    assert json.dumps(s.doc.a_dict(), sort_keys=True) == receta
    ok = _ll(s, "constrain_components", geometry1=[12, 25, 7], geometry2=[10, 10, 10], body1=b, body2=a)   # sin resolver todas: pasa
    assert [m["name"] for m in ok["moved_components"]] == ["CB"] and _caja(s, b) == [10, 10, 10, 20, 20, 20]


def test_la_restriccion_con_resolver_todas_se_guarda_y_se_recalcula(tres):
    s, a, b, c = tres
    _atar_c_a_b(s, b, c)
    _ll(s, "constrain_components", geometry1=">Z", geometry2=">Z", body1=b, body2=a, solve_all=True)
    op = [o for o in s.doc.operaciones if o.TIPO == "restriccion"][-1]
    assert op.p["resolver_todas"] is True
    s.doc.recalcular()
    assert _caja(s, c) == [55, 35, 10, 65, 45, 20]
