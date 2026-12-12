"""B-1163 · La Galería y Plugins no cortan sus botones: el ancho mínimo sale de lo que contienen, no solo del ancho de la letra."""
import pytest
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import QApplication

from omnicad.ui.dialogo_galeria import DialogoGaleria
from omnicad.ui.dialogo_plugins import DialogoPlugins


@pytest.fixture
def letra_angosta(monkeypatch):
    """El caso real de Windows: el ancho por letras queda corto frente a las tarjetas y el pie."""
    monkeypatch.setattr(QFontMetrics, "averageCharWidth", lambda self: 1)
    return QApplication.instance() or QApplication([])


def test_la_galeria_muestra_entero_cada_boton_instalar(letra_angosta):
    d = DialogoGaleria(None)
    d.show()
    letra_angosta.processEvents()
    vista = d._scroll.viewport()
    assert d.botones, "la galería no trajo tarjetas"
    for nombre, boton in d.botones.items():
        assert boton.mapTo(vista, boton.rect().topRight()).x() <= vista.width(), f"«Instalar» de {nombre} cortado"
    d.close()


def test_plugins_muestra_entero_su_pie(letra_angosta):
    d = DialogoPlugins(None)
    d.show()
    letra_angosta.processEvents()
    for boton in (d.boton_ayuda, d.galeria, d.pedir, d.instalar, d.boton_cancelar, d.boton_ok):
        g = boton.geometry()
        assert g.left() >= 0 and g.right() <= d.width(), f"«{boton.text()}» cortado"
    d.close()
