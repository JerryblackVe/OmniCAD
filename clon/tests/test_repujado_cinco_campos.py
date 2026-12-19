# -*- coding: utf-8 -*-
"""UX (regla 14): el panel del Repujado muestra 5 campos y el resto va en «Más opciones» (P-76 F2, lista de control)."""
from omnicad.ui.comandos.crear import Repujado


def test_repujado_cinco_campos_a_la_vista_y_el_resto_en_mas_opciones():
    campos = Repujado().campos(None)
    visibles = [c.clave for c in campos if not c.avanzado]
    assert visibles == ["tipo", "perfiles", "caras", "profundidad", "envolver"]
    assert {c.clave for c in campos if c.avanzado} == {"invertir", "cadena_tangente", "desfase_h", "desfase_v", "giro"}
