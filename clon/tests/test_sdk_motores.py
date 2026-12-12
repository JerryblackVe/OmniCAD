# -*- coding: utf-8 -*-
"""Ejemplo 19_motores (P-397, parte B): un plugin usa la revisión de impresión, el render y el estudio de movimiento
de la app con `sdk.llamar`, sin motor propio y sin cambiar el documento."""
import json

from omnicad import api

import test_sdk_ejemplos

activar = test_sdk_ejemplos.activar      # fixture: empaqueta, instala y carga el ejemplo


def _llamar(sesion, nombre, **argumentos):
    respuesta = api.llamar(sesion, nombre, argumentos)
    assert respuesta["ok"], respuesta
    return respuesta["result"]


def _receta(doc):
    return json.loads(json.dumps(doc.a_dict()))


def test_la_ficha_revisa_y_guarda_la_imagen_sin_tocar_el_documento(activar, tmp_path):
    activar("19_motores")
    sesion = api.Sesion()
    _llamar(sesion, "create_box", length=20, width=20, height=10)
    antes = _receta(sesion.doc)
    png = tmp_path / "ficha.png"
    ficha = _llamar(sesion, "plugin_motores__ficha_de_fabricacion", imagen=str(png))
    assert ficha == {"printable": True, "bodies": 1, "image": str(png)}
    assert png.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    assert _receta(sesion.doc) == antes
    # una pared más fina que el mínimo pedido no se puede imprimir
    delgada = _llamar(sesion, "plugin_motores__ficha_de_fabricacion", espesor_minimo=50)
    assert delgada["printable"] is False and "image" not in delgada


def test_la_ficha_dice_el_motivo_si_el_cuerpo_no_existe(activar):
    activar("19_motores")
    respuesta = api.llamar(api.Sesion(), "plugin_motores__ficha_de_fabricacion", {"cuerpo": "nada"})
    assert not respuesta["ok"] and respuesta["error_kind"] == "BODY_NOT_FOUND"


def test_recorrer_una_union_cuenta_los_pasos_y_no_cambia_nada(activar):
    activar("19_motores")
    sesion = api.Sesion()
    boceto = _llamar(sesion, "create_sketch", plane="XY")["sketch"]["id"]
    for x1, x2 in ((0, 40), (42, 82)):
        _llamar(sesion, "draw_rectangle", sketch=boceto, x1=x1, y1=0, x2=x2, y2=20)
    fija, movil = [c["id"] for c in _llamar(sesion, "extrude", sketch=boceto, profile=[0, 1],
                                            distance="5 mm")["bodies_created"]]
    _llamar(sesion, "create_component", bodies=[fija, movil], from_bodies=True, name="Ala")
    canto = _llamar(sesion, "find_edges", selector=">X and >Z", body=fija)["edges"][0]["id"]
    union = _llamar(sesion, "create_as_built_joint", origin=canto, body=fija, component2=movil,
                    joint_type="revolute")["feature"]["id"]
    antes = _receta(sesion.doc)
    hecho = _llamar(sesion, "plugin_motores__recorrer_union", union=union, pasos=4)
    assert hecho == {"steps": 4}
    assert _receta(sesion.doc) == antes
