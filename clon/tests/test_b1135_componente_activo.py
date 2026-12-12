# -*- coding: utf-8 -*-
"""ENSAMBLAR con un componente activo: lo creado sigue a sus uniones (B-1135), «Padre» pide la raíz (B-1139) y borrar
el componente avisa (B-1140)."""
import pytest
from test_ensamblar_asm import caja, centro, falla, llamar

from omnicad import api
from omnicad.timeline.documento import Documento


def _con_union():
    """«P» (una caja) con una unión deslizante contra una base fija, y activo."""
    s = api.Sesion()
    base = llamar(s, "create_box", length=10, width=10, height=10, x=100)["bodies_created"][0]["id"]
    b = llamar(s, "create_box", name="B", length=10, width=10, height=10)["bodies_created"][0]["id"]
    llamar(s, "create_component", name="Base", bodies=[base], grounded=True)
    llamar(s, "create_component", name="P", bodies=[b])
    llamar(s, "create_joint", name="J", origin1=">Z", body1=b, origin2=">Z", body2=base, joint_type="slider")
    llamar(s, "activate_component", component="P")
    return s, b


def _id(r):
    return r["bodies_created"][0]["id"]


def _movido(s, ids, antes):
    return [[a - b for a, b in zip(centro(s, c), antes[c], strict=True)] for c in ids]


def test_b1135_cuerpos_y_subcomponentes_nuevos_siguen_a_la_union():
    s, b = _con_union()
    n = _id(llamar(s, "create_box", name="N", length=4, width=4, height=4, x=20, z=20))
    q = _id(llamar(s, "create_box", name="Nq", length=4, width=4, height=4, x=30, z=20))
    llamar(s, "create_component", name="Q", bodies=[q])
    llamar(s, "create_sketch", name="T", plane="XY")
    llamar(s, "draw_circle", sketch="T", radius=2, center_x=40)
    c = _id(llamar(s, "extrude", sketch="T", distance=3, operation="new_component"))
    # geometría que nace de P: ya se mueve con él, no se corre dos veces
    sobre_cara = []                          # ">Z": la unión desliza de costado; ">X": sale de la cara
    for nombre, cara in (("S", ">Z"), ("R", ">X")):
        llamar(s, "create_sketch", name=nombre, plane=cara, body=b)
        llamar(s, "draw_circle", sketch=nombre, radius=1)
        sobre_cara.append(_id(llamar(s, "extrude", sketch=nombre, distance=3, operation="new_body")))
    espejo = _id(llamar(s, "mirror", bodies=[b], plane="XY"))
    ids = [b, n, q, c, *sobre_cara, espejo]
    antes = {k: centro(s, k) for k in ids}
    llamar(s, "drive_joint", joint="J", slide=25)
    movidos = _movido(s, ids, antes)
    assert max(map(abs, movidos[0])) == pytest.approx(25)
    for m in movidos[1:]:
        assert m == pytest.approx(movidos[0], abs=1e-3)
    doc = Documento.desde_dict(s.doc.a_dict())                      # y sigue igual al reabrir
    assert {k: caja(api.Sesion(doc), k) for k in ids} == {k: caja(s, k) for k in ids}


def test_b1139_padre_raiz_con_otro_activo():
    s, _b = _con_union()
    llamar(s, "create_component", name="Dentro")
    llamar(s, "create_component", name="Fuera", parent="/")
    padres = {c["nombre"]: c.get("padre") for c in s.doc.estado_final.componentes.values()}
    assert padres["Dentro"] == next(k for k, c in s.doc.estado_final.componentes.items() if c["nombre"] == "P")
    assert padres["Fuera"] == ""


@pytest.mark.parametrize("que", ["cuerpo", "componente"])
def test_b1140_borrar_el_componente_activo_en_el_que_se_creo_se_frena(que):
    s = api.Sesion()
    llamar(s, "create_component", name="P")
    llamar(s, "activate_component", component="P")
    if que == "cuerpo":
        llamar(s, "create_box", length=4, width=4, height=4)
    else:
        llamar(s, "create_component", name="Hijo")
    llamar(s, "activate_component", component="")
    falla(s, "delete_feature", "FEATURE_IN_USE", feature="P")


def _volumen(s, cuerpo):
    return api.llamar(s, "get_physical_properties", {"bodies": [cuerpo]})["result"]["bodies"][0]["volume"]


@pytest.mark.parametrize("operacion", ["cut", "join"])
def test_b1150_cortar_o_unir_sobre_el_cuerpo_del_componente_lo_sigue_al_moverlo(operacion):
    """Con coordenadas fijas (boceto en XY) el corte o la unión caen sobre el cuerpo de P aunque una unión lo mueva."""
    s, b = _con_union()
    llamar(s, "create_sketch", name="C", plane="XY")
    llamar(s, "draw_circle", sketch="C", radius=2, center_x=100, center_y=0)
    llamar(s, "extrude", sketch="C", distance=40 if operacion == "cut" else 15, operation=operacion, target=b)
    antes = _volumen(s, b)
    assert antes != pytest.approx(1000)                               # el paso hizo algo
    llamar(s, "drive_joint", joint="J", slide=25)
    assert _volumen(s, b) == pytest.approx(antes)
    doc = Documento.desde_dict(s.doc.a_dict())                        # y al reabrir
    assert _volumen(api.Sesion(doc), b) == pytest.approx(antes)
