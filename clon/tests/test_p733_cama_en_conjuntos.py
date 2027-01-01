# -*- coding: utf-8 -*-
"""P-733: el aviso de borde en la cama también mira las aristas de los otros conjuntos del empalme."""
from omnicad import api


def _empalme(borde):
    s = api.Sesion()
    assert api.llamar(s, "create_box", {"length": 30, "width": 30, "height": 20})["ok"]
    r = api.llamar(s, "fillet", {"edges": "|Z and >X and >Y", "radius": 2, "sets": [{"edges": borde, "radius": 2}]})
    assert r["ok"], r
    return " ".join(r.get("warnings") or r.get("avisos") or r["result"].get("warnings") or [])


def test_avisa_por_un_borde_de_otro_conjunto():
    assert "apoya en la cama" in _empalme("<Z and <X")


def test_no_avisa_si_ningun_borde_apoya():
    assert "apoya en la cama" not in _empalme(">Z and <X")
