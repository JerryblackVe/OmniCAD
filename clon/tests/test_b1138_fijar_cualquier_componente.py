# -*- coding: utf-8 -*-
"""B-1138: Fijar / liberar anda en un componente que no creó «Nuevo componente» (aquí, una extrusión «nuevo componente»)."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from test_prep_cmd_fijar_componente import _fijar, grounded, llamar

from omnicad import api
from omnicad.timeline.documento import Documento


def _con_extrusion():
    s = api.Sesion()
    base = llamar(s, "create_box", length=100, width=100, height=10)["bodies_created"][0]["id"]
    llamar(s, "create_component", bodies=[base], name="Base", grounded=True)
    llamar(s, "create_sketch", name="T", plane="XY")
    llamar(s, "draw_circle", sketch="T", radius=5, center_x=300)
    cuerpo = llamar(s, "extrude", sketch="T", distance=10, operation="new_component")["bodies_created"][0]["id"]
    return s, base, cuerpo


def _pasos_de_fijar(s):
    return [o for o in s.doc.operaciones if o.TIPO == "fijar_componente"]


def test_b1138_ground_component_fija_y_libera_una_extrusion():
    s, base, cuerpo = _con_extrusion()
    k = s.cuerpo(cuerpo).componente
    llamar(s, "ground_component", component=k, grounded=True)
    assert grounded(s, s.doc.estado_final.componentes[k]["nombre"]) is True
    r = api.llamar(s, "create_joint", {"origin1": "<Z", "body1": cuerpo, "origin2": ">Z", "body2": base})
    assert not r["ok"] and "fijo" in r["mensaje"]                      # una unión no lo mueve
    llamar(s, "ground_component", component=k, grounded=False)
    assert len(_pasos_de_fijar(s)) == 1                                # el mismo paso, no uno por cada vez
    llamar(s, "create_joint", origin1="<Z", body1=cuerpo, origin2=">Z", body2=base)
    doc = Documento.desde_dict(s.doc.a_dict())                         # y al reabrir
    assert not doc.estado_final.componentes[k].get("fijo")


def test_b1138_el_comando_de_la_cinta_alterna_el_componente_de_una_extrusion():
    s, _base, cuerpo = _con_extrusion()
    k = s.cuerpo(cuerpo).componente
    nombre = s.doc.estado_final.componentes[k]["nombre"]
    _fijar(s, cuerpo)
    assert grounded(s, nombre) is True and len(_pasos_de_fijar(s)) == 1
    _fijar(s, cuerpo)
    assert grounded(s, nombre) is False and len(_pasos_de_fijar(s)) == 1
