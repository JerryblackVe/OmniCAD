# -*- coding: utf-8 -*-
"""B-1460: teclear un Radio máximo enorme («1e9», «1e400») en el análisis de radio mínimo desbordaba el deslizador de
32 bits y dejaba una excepción en el slot de Qt."""
import os
import sys

import pytest

from omnicad.timeline.documento import Documento
from omnicad.timeline.operaciones import OpPrimitiva


@pytest.fixture(scope="module", autouse=True)
def app_qt():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


@pytest.mark.parametrize("texto", ["1e9", "1e400", "9" * 40, "1000"])
def test_radio_maximo_enorme_no_revienta_el_slot(texto):
    from PySide6.QtTest import QTest

    from omnicad.ui.comando import ContextoComando, PanelComando
    from omnicad.ui.comandos.inspeccionar import RadioMinimo
    from omnicad.ui.visor3d import Visor3D

    doc = Documento()
    doc.agregar(OpPrimitiva(doc.nuevo_id(), forma="caja", ancho="10", largo="20", alto="30"))
    visor = Visor3D()
    visor.set_modelo(doc.estado_final)
    panel = PanelComando(RadioMinimo(), ContextoComando(doc), visor)
    panel.show()
    campo = panel.widgets["radio_max"]
    campo.clear()
    caidas = []
    previo, sys.excepthook = sys.excepthook, lambda *e: caidas.append(e[1])    # PySide manda las de un slot acá
    try:
        QTest.keyClicks(campo, texto)
    finally:
        sys.excepthook = previo
    assert not caidas, caidas
    desliz = panel.widgets["radio_min"].deslizador
    assert desliz.maximum() <= 2 ** 31 - 1
    caidas.clear()
    sys.excepthook = lambda *e: caidas.append(e[1])
    try:
        panel.widgets["radio_min"].numero.setValue(5e6)     # el número empuja al deslizador: tampoco desborda
    finally:
        sys.excepthook = previo
    assert not caidas, caidas
    panel.cancelar()
