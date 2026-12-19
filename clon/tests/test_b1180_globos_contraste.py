"""B-1180: los globos de ayuda no fijan grises propios: el atajo y el pie heredan el texto del globo, que cada tema
asegura contra su fondo."""
import inspect

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QApplication

from omnicad import api
from omnicad.ui import modo_boceto, temas
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal


@pytest.fixture
def ventana(tmp_path):
    app = QApplication.instance() or QApplication([])
    v = VentanaPrincipal(api.Sesion().doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.show()
    app.processEvents()
    yield v
    v.doc.modificado = False
    v.close()
    v.deleteLater()
    app.processEvents()


def test_ningun_globo_de_comando_fija_un_color(ventana):
    globos = [a.toolTip() for a in ventana.findChildren(QAction) if "Pulse" in a.toolTip()]
    assert globos and all("color:" not in g for g in globos)
    assert any("<i>Pulse Ctrl+/" in g for g in globos)


def test_el_globo_del_boceto_no_fija_color():
    assert "color:#bbbbbb" not in inspect.getsource(modo_boceto)


@pytest.mark.parametrize("clave", sorted(temas.INCLUIDOS))
def test_el_texto_del_globo_se_lee_en_cada_tema(clave):
    c = temas.INCLUIDOS[clave]["colores"]
    assert temas.razon_contraste(c["tooltip_texto"], c["tooltip_fondo"]) >= 4.5
