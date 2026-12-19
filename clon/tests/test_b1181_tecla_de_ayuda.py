"""B-1181: al reasignar o quitar la tecla de «Ayuda del comando», los globos y el filtro de los menús usan la tecla
efectiva (no Ctrl+/ fijo)."""
import pytest
from PySide6.QtCore import QEvent, QSettings, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication, QMenu

from omnicad import api
from omnicad.ui.mas_comando import guardar_teclas
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal


@pytest.fixture
def ventana(tmp_path):
    app = QApplication.instance() or QApplication([])
    s = api.Sesion()
    v = VentanaPrincipal(s.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.show()
    app.processEvents()
    yield v
    v.doc.modificado = False
    v.close()
    v.deleteLater()
    app.processEvents()


def _tecla_en_menu(v, tecla, mods, monkeypatch):
    llamadas = []
    monkeypatch.setattr(v, "ayuda_comando", lambda accion=None: llamadas.append(accion))
    menu = QMenu(v)
    menu.addAction(v.acciones["boceto"])
    menu.setActiveAction(v.acciones["boceto"])
    manejado = v._filtro_ayuda.eventFilter(menu, QKeyEvent(QEvent.KeyPress, tecla, mods))
    return manejado, llamadas


def _reasignar(v, tecla):
    guardar_teclas(v.prefs, {"ayuda_comando": tecla})
    v.aplicar_teclas()


def test_de_fabrica_ctrl_barra_sigue_igual(ventana, monkeypatch):
    assert "Pulse Ctrl+/" in ventana.acciones["boceto"].toolTip()
    manejado, llamadas = _tecla_en_menu(ventana, Qt.Key_Slash, Qt.ControlModifier, monkeypatch)
    assert manejado and len(llamadas) == 1


def test_reasignada_globos_y_menu_usan_la_nueva(ventana, monkeypatch):
    _reasignar(ventana, "F1")
    tip = ventana.acciones["boceto"].toolTip()
    assert "Pulse F1 para obtener más ayuda" in tip and "Ctrl+/" not in tip
    assert not _tecla_en_menu(ventana, Qt.Key_Slash, Qt.ControlModifier, monkeypatch)[0]
    manejado, llamadas = _tecla_en_menu(ventana, Qt.Key_F1, Qt.NoModifier, monkeypatch)
    assert manejado and len(llamadas) == 1


def test_sin_tecla_no_se_promete_ninguna(ventana, monkeypatch):
    _reasignar(ventana, "")
    assert "más ayuda" not in ventana.acciones["boceto"].toolTip()
    manejado, llamadas = _tecla_en_menu(ventana, Qt.Key_Slash, Qt.ControlModifier, monkeypatch)
    assert not manejado and not llamadas
    _reasignar(ventana, "Ctrl+/")            # volver: los globos recuperan el pie
    assert "Pulse Ctrl+/" in ventana.acciones["boceto"].toolTip()
