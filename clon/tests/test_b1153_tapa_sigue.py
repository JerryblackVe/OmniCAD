# -*- coding: utf-8 -*-
"""B-1153 (reproducción): una pieza unida a un componente lo sigue al accionar otra unión de ese componente."""
import pytest
from test_ensamblar_asm import centro, llamar

from omnicad import api


def test_tapa_unida_a_un_componente_lo_sigue_cuando_se_acciona_otra_union():
    s = api.Sesion()
    ids = {}
    for n, x in (("Base", 100), ("A", 0), ("Tapa", 30)):
        ids[n] = llamar(s, "create_box", name=n, length=10, width=10, height=10, x=x)["bodies_created"][0]["id"]
    llamar(s, "create_component", name="CBase", bodies=[ids["Base"]], grounded=True)
    llamar(s, "create_component", name="CA", bodies=[ids["A"]])
    llamar(s, "create_component", name="CTapa", bodies=[ids["Tapa"]])
    llamar(s, "create_joint", name="UnionA", origin1=">Z", body1=ids["A"], origin2=">Z", body2=ids["Base"],
           joint_type="slider")
    llamar(s, "create_joint", name="Deslizar", origin1=">Z", body1=ids["Tapa"], origin2=">Z", body2=ids["A"],
           joint_type="slider")
    antes = {k: centro(s, v) for k, v in ids.items()}
    llamar(s, "drive_joint", joint="UnionA", slide=25)
    mov = {k: [a - b for a, b in zip(centro(s, v), antes[k], strict=True)] for k, v in ids.items()}
    assert max(map(abs, mov["A"])) == pytest.approx(25)
    assert mov["Tapa"] == pytest.approx(mov["A"], abs=1e-3)
