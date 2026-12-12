# -*- coding: utf-8 -*-
"""P-444: crear componentes con un documento «grande» no manda cada paso al proceso aparte (150 cuerpos: 16,9 s), y
`familia` recorre los componentes una sola vez."""
import pytest

from omnicad import api
from omnicad.nucleo import aislado
from omnicad.timeline import documento
from omnicad.timeline.ops_ensamblar import familia


@pytest.fixture
def pedidos(monkeypatch):
    """Documento «grande» (umbral 1) y la lista de cálculos que se pidieron aparte."""
    monkeypatch.setattr(aislado, "UMBRAL_PREVUELO_PARAMETROS", 1)
    lista, real = [], documento.Documento.calcular_aparte
    monkeypatch.setattr(documento.Documento, "calcular_aparte",
                        lambda doc, t, d, esperar=None: lista.append(t) or real(doc, t, d, esperar))
    return lista


def _cajas(n):
    s = api.Sesion()
    for i in range(n):
        assert api.llamar(s, "create_box", {"length": 10, "width": 10, "height": 10, "x": i * 15})["ok"]
    return s


def test_crear_componentes_de_cuerpos_no_va_aparte(pedidos):
    s = _cajas(6)
    pedidos.clear()
    ids = list(s.doc.estado_final.cuerpos)
    r = api.llamar(s, "create_component", {"bodies": ids, "from_bodies": True})
    assert r["ok"], r
    assert len(r["result"]["components"]) == 6 and pedidos == []
    estado = s.doc.estado_final
    assert len(estado.componentes) == 6 and all(c.componente for c in estado.cuerpos.values())


def test_componente_de_un_cuerpo_ya_movido_conserva_su_lugar(pedidos):
    """Regla de vías rápidas: sobre un cuerpo YA modificado por un paso anterior (movido), el componente lo deja donde está."""
    s = _cajas(3)
    cuerpo = list(s.doc.estado_final.cuerpos)[0]
    assert api.llamar(s, "move_body", {"body": [cuerpo], "translate": [0, 50, 0]})["ok"]
    antes = api.llamar(s, "get_physical_properties", {})["result"]
    pedidos.clear()
    assert api.llamar(s, "create_component", {"bodies": [cuerpo]})["ok"]
    despues = api.llamar(s, "get_physical_properties", {})["result"]
    assert pedidos == [] and despues == antes


def test_componente_con_padre_inexistente_falla_y_no_deja_pasos(pedidos):
    s = _cajas(3)
    pasos = len(s.doc.operaciones)
    r = api.llamar(s, "create_component", {"bodies": [list(s.doc.estado_final.cuerpos)[0]], "parent": "no_existe"})
    assert not r["ok"] and len(s.doc.operaciones) == pasos


def test_familia_cuenta_hijos_y_nietos_una_sola_pasada():
    class E:
        componentes = {"a": {"padre": ""}, "b": {"padre": "a"}, "c": {"padre": "b"}, "d": {"padre": "a"}, "x": {"padre": ""}}
    assert familia(E, "a") == {"a", "b", "c", "d"}
    assert familia(E, "x") == {"x"} and familia(E, "no_esta") == {"no_esta"}


def test_fijar_un_componente_entre_pasos_baratos_no_va_aparte(pedidos):
    s = _cajas(5)
    comp = api.llamar(s, "create_component", {"bodies": list(s.doc.estado_final.cuerpos), "from_bodies": True})["result"]
    pedidos.clear()
    k = comp["components"][0]["id"]
    assert api.llamar(s, "ground_component", {"component": k})["ok"]
    assert pedidos == [] and s.doc.estado_final.componentes[k]["fijo"] is True


def test_fijar_con_una_booleana_despues_sigue_yendo_aparte(pedidos):
    """Con un paso caro (una booleana) más adelante, el ensayo aparte se conserva."""
    s = _cajas(3)
    ids = list(s.doc.estado_final.cuerpos)
    c = api.llamar(s, "create_component", {"bodies": ids, "from_bodies": True})["result"]["components"]
    assert api.llamar(s, "boolean_operation", {"target": ids[0], "tools": [ids[1]], "operation": "join"})["ok"]
    pedidos.clear()
    assert api.llamar(s, "ground_component", {"component": c[2]["id"]})["ok"]
    assert pedidos
