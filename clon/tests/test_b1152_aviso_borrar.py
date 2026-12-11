# -*- coding: utf-8 -*-
"""B-1152: el aviso de «No se puede eliminar» nombra el cuerpo con el nombre que se ve en el navegador, no el del paso."""
from test_ensamblar_asm import falla, llamar

from omnicad import api


def test_aviso_de_borrar_el_componente_activo_usa_el_nombre_del_cuerpo():
    s = api.Sesion()
    llamar(s, "create_component", name="P")
    llamar(s, "activate_component", component="P")
    caja = llamar(s, "create_box", length=4, width=4, height=4)["bodies_created"][0]["id"]
    llamar(s, "rename", target=caja, new_name="CajaC")
    llamar(s, "activate_component", component="")
    r = falla(s, "delete_feature", "FEATURE_IN_USE", feature="P")
    assert "CajaC" in r["mensaje"] and "Caja1" not in r["mensaje"], r
