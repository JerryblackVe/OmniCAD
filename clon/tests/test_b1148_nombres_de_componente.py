# -*- coding: utf-8 -*-
"""B-1148: dos componentes no pueden llamarse igual: insertar un diseño dos veces numera el segundo («pieza:2») y
Nuevo componente rechaza el nombre de un componente que ya existe."""
from omnicad import api
from omnicad.timeline.documento import Documento
from omnicad.timeline.operaciones import OpPrimitiva
from omnicad.timeline.ops_ensamblar import OpInsertarDiseno

from test_ensamblar_asm import llamar


def _con_dos_insertados():
    s = api.Sesion()
    otro = Documento()
    otro.agregar(OpPrimitiva(otro.nuevo_id(), forma="cilindro", radio="3", alto="20"))
    for i in range(2):
        s.doc.agregar(OpInsertarDiseno(s.doc.nuevo_id(), f"Insertar {i}", archivo="pasador", receta=otro.a_dict()))
    return s


def test_insertar_dos_veces_el_mismo_diseno_numera_el_segundo_y_se_nombra_sin_ambiguedad():
    s = _con_dos_insertados()
    nombres = [d["nombre"] for d in s.doc.estado_final.componentes.values()]
    assert nombres == ["pasador", "pasador:2"]
    assert api.llamar(s, "ground_component", {"component": "pasador:2"})["ok"]
    assert api.llamar(s, "ground_component", {"component": "pasador"})["ok"]


def test_nuevo_componente_rechaza_el_nombre_de_un_componente_existente():
    s = _con_dos_insertados()
    a = llamar(s, "create_box", length=10, width=10, height=10)["bodies_created"][0]["id"]
    r = api.llamar(s, "create_component", {"bodies": [a], "name": "pasador"})
    assert r["ok"] is False and "Ya hay un componente" in r["mensaje"]
