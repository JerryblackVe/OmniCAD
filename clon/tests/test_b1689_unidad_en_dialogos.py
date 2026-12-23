# -*- coding: utf-8 -*-
"""B-1689: en un documento en pulgadas, un número pelado tecleado en un diálogo son pulgadas, como en el boceto."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from omnicad.timeline.documento import Documento  # noqa: E402
from omnicad.timeline.parametros import ANGULO, LONGITUD  # noqa: E402
from omnicad.ui import formato  # noqa: E402
from omnicad.ui.campo_expresion import CampoExpresion  # noqa: E402
from omnicad.ui.comando import ContextoComando  # noqa: E402


@pytest.fixture
def ctx():
    QApplication.instance() or QApplication([])
    formato.configurar_unidades("in")
    yield ContextoComando(Documento())
    formato.configurar_unidades("mm")


@pytest.mark.parametrize("tecleado, mm", [("2", 50.8), ("2 mm", 2), ("1 + 1", 50.8), ("10 mm + 1", 35.4)])
def test_lo_tecleado_sin_unidad_sale_en_la_del_documento(ctx, tecleado, mm):
    w = CampoExpresion("10 mm", ctx, LONGITUD)
    w.selectAll()
    w.insert(tecleado)
    assert ctx.evaluar(w.text()) == pytest.approx(mm)


def test_lo_guardado_no_cambia_si_no_se_toca(ctx):
    w = CampoExpresion("25.4", ctx, LONGITUD)              # un número pelado de la receta son mm
    assert (w.text(), ctx.evaluar(w.text())) == ("25.4", 25.4) and w.displayText() == "1 in"
    w.accion_fx.setChecked(True)                            # ver el valor no lo reescribe
    w.accion_fx.setChecked(False)
    assert w.text() == "25.4"


def test_los_angulos_no_cambian(ctx):
    w = CampoExpresion("0", ctx, ANGULO)
    w.selectAll()
    w.insert("45")
    assert w.text() == "45"


def test_en_extruir_el_panel_y_la_caja_del_visor_leen_pulgadas(ctx):
    from test_manipuladores import _doc_rectangulo, _panel, _perfil

    from omnicad.ui.comandos.solido import Extruir
    doc = _doc_rectangulo()
    panel, _, _ = _panel(Extruir(), doc, {"perfiles": [_perfil(doc)], "distancia": "25.4"})
    campo, caja = panel.widgets["distancia"], panel.manipuladores.cajas["distancia"]
    assert campo.displayText() == "1 in" and caja.text() == "1 in"
    assert panel.manipuladores.aplicar_caja(caja) and ctx.evaluar(panel.valores["distancia"]) == 25.4   # Enter sin tocar
    caja.selectAll()
    caja.insert("2")
    assert panel.manipuladores.aplicar_caja(caja) and panel.valores["distancia"] == "2 in"
    campo.selectAll()
    campo.insert("3")
    assert panel.valores["distancia"] == "3 in" and campo.displayText() == "3"
    panel.cancelar()
