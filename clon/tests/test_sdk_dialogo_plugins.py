"""Activación de plugins instalados desde una tarjeta de OmniCAD."""
from types import SimpleNamespace

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialogButtonBox, QFileDialog, QMessageBox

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
    assert not dlg.instalar.isEnabled()
    assert not dlg.botones.button(QDialogButtonBox.Ok).isEnabled()
    dlg.close()


def test_instalar_no_activa_y_conserva_seleccion(app_plugins, monkeypatch):
    dlg = DialogoPlugins()
    dlg.show()
    dlg.lista.setCurrentRow(0)
    QTest.keyClick(dlg.lista, Qt.Key_Space)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a: ("otro.whl", ""))
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.No)
    llamados = []

    def instalar(ruta):
        llamados.append(ruta)
        monkeypatch.setattr(sdk, "entry_points", lambda **_: [SimpleNamespace(name="prueba"),
                                                               SimpleNamespace(name="otro")])
        return "otro"

    monkeypatch.setattr(sdk, "instalar_plugin", instalar)
    QTest.mouseClick(dlg.instalar, Qt.LeftButton)
    assert llamados == []
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.Yes)
    QTest.mouseClick(dlg.instalar, Qt.LeftButton)
    assert llamados == ["otro.whl"]
    assert dlg._items["otro"].checkState() == Qt.Unchecked
    assert dlg._items["prueba"].checkState() == Qt.Checked
    assert sdk.autorizados() == ()
    QTest.mouseClick(dlg.botones.button(QDialogButtonBox.Ok), Qt.LeftButton)
    assert sdk.autorizados() == ("prueba",)
    dlg.close()


def test_actualizar_y_eliminar_piden_confirmacion(app_plugins, monkeypatch):
    editables = {"prueba"}
    monkeypatch.setattr(sdk, "plugins_editables", lambda: set(editables))
    monkeypatch.setattr(sdk, "plugins_instalados", lambda: dict.fromkeys(editables, 1))
    llamados = []
    monkeypatch.setattr(sdk, "actualizar_plugin", lambda n, r: llamados.append((n, r)))

    def eliminar(nombre):
        llamados.append(nombre)
        editables.remove(nombre)

    monkeypatch.setattr(sdk, "eliminar_plugin", eliminar)
    dlg = DialogoPlugins()
    dlg.show()
    dlg.lista.setCurrentRow(0)
    assert dlg.actualizar.isEnabled() and dlg.eliminar.isEnabled()
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a: ("nueva.whl", ""))
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.No)
    QTest.mouseClick(dlg.actualizar, Qt.LeftButton)
    QTest.mouseClick(dlg.eliminar, Qt.LeftButton)
    assert llamados == []
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.Yes)
    dlg._items["prueba"].setCheckState(Qt.Checked)  # tilde sin aceptar: no pasa al código nuevo
    QTest.mouseClick(dlg.actualizar, Qt.LeftButton)
    assert llamados == [("prueba", "nueva.whl")]
    dlg.lista.setCurrentRow(0)
    assert dlg._items["prueba"].checkState() == Qt.Unchecked
    QTest.mouseClick(dlg.eliminar, Qt.LeftButton)
    assert llamados == [("prueba", "nueva.whl"), "prueba"]
    assert dlg.lista.count() == 0
    assert not dlg.actualizar.isEnabled() and not dlg.eliminar.isEnabled()
    dlg.close()


def test_no_edita_plugin_externo_o_activo(app_plugins, monkeypatch):
    dlg = DialogoPlugins()
    dlg.lista.setCurrentRow(0)
    assert not dlg.actualizar.isEnabled() and not dlg.eliminar.isEnabled()
    dlg.close()
    monkeypatch.setenv("OMNICAD_PLUGINS", "prueba")
    dlg = DialogoPlugins()
    dlg.lista.setCurrentRow(0)
    assert not dlg.actualizar.isEnabled() and not dlg.eliminar.isEnabled()
    dlg.close()
