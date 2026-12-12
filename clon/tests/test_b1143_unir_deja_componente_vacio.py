# -*- coding: utf-8 -*-
"""B-1143: unir el único cuerpo de un componente a otro avisa que ese componente quedó sin cuerpos (como ASM-7)."""
from omnicad import api
from test_ensamblar_asm import llamar


def _dos_componentes():
    s = api.Sesion()
    a = llamar(s, "create_box", length=10, width=10, height=10)["bodies_created"][0]["id"]
    b = llamar(s, "create_box", length=10, width=10, height=10, x=5)["bodies_created"][0]["id"]
    llamar(s, "create_component", bodies=[a], name="P", grounded=True)
    llamar(s, "create_component", bodies=[b], name="Q")
    return s, a, b


def test_unir_el_unico_cuerpo_de_q_avisa_que_q_quedo_vacio():
    s, a, b = _dos_componentes()
    r = api.llamar(s, "boolean_operation", {"target": a, "tools": [b], "operation": "join"})
    assert r["ok"] and any("«Q» quedó sin cuerpos" in x for x in r["avisos"]), r["avisos"]


def test_cortar_con_una_herramienta_que_se_consume_avisa_lo_mismo():
    s, a, b = _dos_componentes()
    r = api.llamar(s, "boolean_operation", {"target": a, "tools": [b], "operation": "cut"})
    assert r["ok"] and any("«Q» quedó sin cuerpos" in x for x in r["avisos"]), r["avisos"]
