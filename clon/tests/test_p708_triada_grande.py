# -*- coding: utf-8 -*-
"""P-708: la tríada de Mover es más grande, con un color por eje y un solo número al arrastrar."""
from types import SimpleNamespace
from omnicad.ui.manipuladores import Triada


def _triada():
    return Triada((0, 0, 0), compacta=True)


def test_mas_grande_y_un_solo_numero_al_arrastrar():
    t = _triada()
    assert t.largo >= 60 and t.r_esfera >= 6
    g = SimpleNamespace(valor=lambda k: {"dx": 12.0, "dy": 5.0}.get(k, 0.0), esc=lambda *a: 1.0, visor=SimpleNamespace(R=None),
                        _arrastre=None)
    t.esc = lambda g, p: 1.0
    t._dir = lambda g, i: t.ejes[i]
    t._eje_de_frente = lambda g: None
    assert [c for c, _ in t.cajas(g, None)] == ["dx", "dy", "dz"]       # quieto, los tres campos (P-489)
    assert [c for c, _ in t.cajas(g, ("eje", 0))] == ["dx"]
    assert t.etiqueta(g) is None
    g._arrastre = {"m": t, "sub": ("plano", 2)}
    assert t.etiqueta(g)[0] == "X 12 mm · Y 5 mm"
