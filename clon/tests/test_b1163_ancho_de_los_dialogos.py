"""B-1163 · Plugins no corta sus botones: el ancho mínimo sale de lo que contiene, no solo del ancho de la letra."""
import pytest
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import QApplication

from omnicad.ui.dialogo_plugins import DialogoPlugins


@pytest.fixture
def letra_angosta(monkeypatch):
    """El caso real de Windows: el ancho por letras queda corto frente al pie."""
    monkeypatch.setattr(QFontMetrics, "averageCharWidth", lambda self: 1)
    return QApplication.instance() or QApplication([])


def test_plugins_muestra_entero_su_pie(letra_angosta):
    d = DialogoPlugins(None)
    d.show()
    letra_angosta.processEvents()
    for boton in (d.boton_ayuda, d.instalar, d.boton_cancelar, d.boton_ok):
        g = boton.geometry()
        assert g.left() >= 0 and g.right() <= d.width(), f"«{boton.text()}» cortado"
    d.close()
