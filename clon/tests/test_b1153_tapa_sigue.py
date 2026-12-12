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


def test_tapa_unida_antes_sigue_al_componente_cuando_este_se_une_despues():
    """Orden de E11: la unión de la Tapa a la Base se crea ANTES que la de la Base al Piso; la Tapa igual la sigue."""
    s = api.Sesion()
    ids = {}
    for n, x in (("Piso", 200), ("Base", 0), ("Tapa", 30)):
        ids[n] = llamar(s, "create_box", name=n, length=10, width=10, height=10, x=x)["bodies_created"][0]["id"]
    llamar(s, "create_component", name="CPiso", bodies=[ids["Piso"]], grounded=True)
    llamar(s, "create_component", name="CBase", bodies=[ids["Base"]])
    llamar(s, "create_component", name="CTapa", bodies=[ids["Tapa"]])
    llamar(s, "create_joint", name="DeslizarTapa", origin1=">Z", body1=ids["Tapa"], origin2=">Z", body2=ids["Base"],
           joint_type="slider")
    antes_union = {k: centro(s, v) for k, v in ids.items()}
    llamar(s, "create_joint", name="DeslizarBase", origin1=">Z", body1=ids["Base"], origin2=">Z", body2=ids["Piso"],
           joint_type="slider", slide_axis="Y")
    tras_union = {k: centro(s, v) for k, v in ids.items()}
    llamar(s, "drive_joint", joint="DeslizarBase", slide=60)
    mov = {k: [a - b for a, b in zip(centro(s, v), tras_union[k], strict=True)] for k, v in ids.items()}
    assert max(map(abs, mov["Base"])) == pytest.approx(60)
    assert mov["Tapa"] == pytest.approx(mov["Base"], abs=1e-3)
    # al crear la unión de la Base, la Tapa viajó con ella: la distancia Tapa-Base no cambió (movimiento rígido)
    dist = lambda c: sum((a - b) ** 2 for a, b in zip(c["Tapa"], c["Base"], strict=True)) ** 0.5  # noqa: E731
    assert dist(tras_union) == pytest.approx(dist(antes_union), abs=1e-3)
    assert tras_union["Tapa"] != pytest.approx(antes_union["Tapa"], abs=1)
