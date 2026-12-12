# -*- coding: utf-8 -*-
"""B-1146 (Sin verificar → no es un bug): «Activar todos» vigila al hijo contra los cuerpos de su padre, y es lo útil:
un pistón dentro de un subensamblaje no puede atravesar la pared del mismo subensamblaje. Los pares que ya se
superponían antes de mover no bloquean (`contactos.bloqueo`)."""
import os


os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from omnicad import api


def _llamar(s, nombre, **args):
    return api.llamar(s, nombre, args)


def _montaje_en_subensamblaje():
    """Base fija; «Pared» (x 55..65) es el padre; «Piston» es su hijo y desliza sobre X desde x -5..5."""
    s = api.Sesion()
    base = _llamar(s, "create_box", length=100, width=100, height=10)["result"]["bodies_created"][0]["id"]
    pared = _llamar(s, "create_box", length=10, width=10, height=10, x=60, y=0, z=10)["result"]["bodies_created"][0]["id"]
    assert _llamar(s, "create_component", bodies=[base], name="Base", grounded=True)["ok"]
    assert _llamar(s, "create_component", bodies=[pared], name="Pared", grounded=True)["ok"]
    assert _llamar(s, "activate_component", component="Pared")["ok"]
    pist = _llamar(s, "create_box", length=10, width=10, height=10, x=300)["result"]["bodies_created"][0]["id"]
    comp = _llamar(s, "create_component", bodies=[pist], name="Piston")["result"]["component"]
    assert comp["parent"]
    assert _llamar(s, "activate_component")["ok"]
    assert _llamar(s, "create_joint", origin1="<Z", body1=pist, origin2=">Z", body2=base, joint_type="slider",
                   slide_axis="X", slide=0, name="J2")["ok"]
    return s


def test_todos_vigila_al_hijo_contra_los_cuerpos_de_su_padre():
    s = _montaje_en_subensamblaje()
    assert _llamar(s, "set_contact_mode", mode="all")["ok"]
    assert _llamar(s, "drive_joint", joint="J2", slide="50")["ok"]            # justo hasta tocar
    r = _llamar(s, "drive_joint", joint="J2", slide="60")
    assert r["ok"] is False and r["error_kind"] == "CONTACT_BLOCKED"


def test_sin_contactos_el_hijo_atraviesa_a_su_padre():
    s = _montaje_en_subensamblaje()
    assert _llamar(s, "drive_joint", joint="J2", slide="60")["ok"]
