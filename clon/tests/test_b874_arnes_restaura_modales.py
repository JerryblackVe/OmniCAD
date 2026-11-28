# -*- coding: utf-8 -*-
"""B-874: `arnes.iniciar` parcha `QDialog.exec` (vuelve enseguida) y la prueba siguiente del mismo proceso que abre un
diálogo de verdad (test_reportar_problema) no llegaba a aceptarlo. El conftest lo devuelve después de cada prueba."""
import sys
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QDialog

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts" / "prueba_ui"))
_excepthook = sys.excepthook
import arnes as A  # noqa: E402

sys.excepthook = _excepthook


def _exec_real():
    QApplication.instance() or QApplication([])
    d = QDialog()
    QTimer.singleShot(0, d.accept)
    return d.exec()


def test_restaurar_modales_devuelve_el_exec_real():
    A.parchar_modales()
    try:
        assert _exec_real() == 0                       # parchado: vuelve sin esperar al diálogo
    finally:
        A.restaurar_modales()
    assert _exec_real() == QDialog.Accepted            # restaurado: el diálogo corre y se acepta


def test_el_parche_de_la_prueba_anterior_no_llega_a_esta():
    A.parchar_modales()                                # lo que hace `iniciar`; el conftest lo deshace al terminar


def test_exec_es_el_real_en_la_prueba_siguiente():
    assert _exec_real() == QDialog.Accepted
