"""B-2465: Ctrl+Z dentro de la tarjeta de Rosca deshace el arrastre del Tamaño (un valor de texto) y Rehacer lo repone."""
import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QComboBox

from test_b2453_flecha_tamano_rosca import _arrastrar, abrir  # noqa: F401  (fixture)


def _valores(panel):
    return {k: v for k, v in panel.valores.items() if k.startswith(("tam_", "des_"))}


@pytest.mark.parametrize("foco", ["visor", "tarjeta"])
@pytest.mark.parametrize("rehacer", [(Qt.Key_Y, Qt.ControlModifier), (Qt.Key_Z, Qt.ControlModifier | Qt.ShiftModifier)])
def test_ctrl_z_vuelve_al_tamano_anterior_en_un_paso(abrir, foco, rehacer):  # noqa: F811
    v, panel = abrir("eje")
    antes, pasos = _valores(panel), len(v.doc.operaciones)
    _arrastrar(v, panel, 4.0)
    despues = _valores(panel)
    assert despues != antes
    donde = v.visor if foco == "visor" else next(c for c in panel.findChildren(QComboBox) if c.isVisible())
    donde.setFocus()
    QTest.keyClick(donde, Qt.Key_Z, Qt.ControlModifier)
    QApplication.processEvents()
    assert _valores(panel) == antes and len(v.doc.operaciones) == pasos and v.panel is panel
    QTest.keyClick(donde, *rehacer)
    QApplication.processEvents()
    assert _valores(panel) == despues and len(v.doc.operaciones) == pasos and v.panel is panel
    QTest.keyClick(donde, Qt.Key_Z, Qt.ControlModifier)
    assert _valores(panel) == antes
