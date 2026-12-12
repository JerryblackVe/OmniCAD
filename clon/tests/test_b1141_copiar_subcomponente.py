# -*- coding: utf-8 -*-
"""B-1141: copiar un subcomponente deja la copia bajo el mismo padre y con `base` (no suelta en la raíz)."""
import numpy as np

from omnicad.timeline.ops_ensamblar import copiar_componente


class _Estado:
    def __init__(self):
        self.componentes = {"P": {"nombre": "P", "padre": "", "fijo": False, "matriz": np.identity(4).tolist()},
                            "Q": {"nombre": "Q", "padre": "P", "fijo": False, "matriz": np.identity(4).tolist(),
                                  "base": np.identity(4).tolist()}}
        self.cuerpos = {}

    def nombre_de_copia(self, n):
        return n + " (copia)"


def test_b1141_la_copia_de_un_subcomponente_cuelga_del_mismo_padre_y_lleva_base():
    e = _Estado()
    copiar_componente(e, "Q", "op9", "op9", lambda c: c)
    assert e.componentes["op9"]["padre"] == "P"
    assert e.componentes["op9"]["base"] == np.identity(4).tolist()


def test_b1141_la_copia_de_un_componente_raiz_sigue_en_la_raiz_y_los_hijos_cuelgan_de_la_copia():
    e = _Estado()
    copiar_componente(e, "P", "op9", "op9", lambda c: c)
    assert e.componentes["op9"]["padre"] == "" and "base" in e.componentes["op9"]
    assert e.componentes["op9.s1"]["padre"] == "op9"
