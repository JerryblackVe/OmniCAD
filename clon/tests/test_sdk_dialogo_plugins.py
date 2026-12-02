"""Activación de plugins instalados desde una tarjeta de OmniCAD."""
from types import SimpleNamespace

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialogButtonBox

from omnicad import sdk
from omnicad.ui.dialogo_plugins import DialogoPlugins


@pytest.fixture
def app_plugins(monkeypatch, tmp_path):
    app = QApplication.instance() or QApplication([])
    monkeypatch.delenv("OMNICAD_PLUGINS", raising=False)
    monkeypatch.setattr(sdk, "carpeta_datos", lambda: tmp_path)

    def prohibido():
        pytest.fail("El gestor no debe importar el plugin")

    monkeypatch.setattr(sdk, "entry_points", lambda **_: [SimpleNamespace(name="prueba", load=prohibido)])
    return app


def test_aceptar_y_cancelar(app_plugins):
    dlg = DialogoPlugins()
    dlg.show()
    dlg.lista.setCurrentRow(0)
    QTest.keyClick(dlg.lista, Qt.Key_Space)
    assert dlg.lista.item(0).checkState() == Qt.Checked
    QTest.mouseClick(dlg.botones.button(QDialogButtonBox.Cancel), Qt.LeftButton)
    assert sdk.autorizados() == ()
    dlg.close()

    dlg = DialogoPlugins()
    dlg.show()
    dlg.lista.setCurrentRow(0)
    QTest.keyClick(dlg.lista, Qt.Key_Space)
    QTest.mouseClick(dlg.botones.button(QDialogButtonBox.Ok), Qt.LeftButton)
    assert sdk.autorizados() == ("prueba",)
    dlg.close()


def test_variable_bloquea_edicion(app_plugins, monkeypatch):
    monkeypatch.setenv("OMNICAD_PLUGINS", "prueba")
    dlg = DialogoPlugins()
    assert dlg.lista.item(0).checkState() == Qt.Checked
    assert not dlg.lista.isEnabled()
    assert not dlg.botones.button(QDialogButtonBox.Ok).isEnabled()
    dlg.close()
