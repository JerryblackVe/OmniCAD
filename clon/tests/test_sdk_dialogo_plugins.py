"""Activación de plugins instalados desde una tarjeta de OmniCAD."""
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QSettings, QStandardPaths, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QLabel, QMessageBox
from test_sdk_paquetes import rueda

from omnicad import sdk
from omnicad.ui import dialogo_plugins
from omnicad.ui.dialogo_plugins import DialogoPlugins


@pytest.fixture
def app_plugins(monkeypatch, tmp_path):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(dialogo_plugins, "QSettings", lambda *_: QSettings(str(tmp_path / "prefs.ini"), QSettings.IniFormat))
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
    QTest.mouseClick(dlg.boton_cancelar, Qt.LeftButton)
    assert sdk.autorizados() == ()
    dlg.close()

    dlg = DialogoPlugins()
    dlg.show()
    dlg.lista.setCurrentRow(0)
    QTest.keyClick(dlg.lista, Qt.Key_Space)
    QTest.mouseClick(dlg.boton_ok, Qt.LeftButton)
    assert sdk.autorizados() == ("prueba",)
    dlg.close()


def test_variable_bloquea_edicion(app_plugins, monkeypatch):
    monkeypatch.setenv("OMNICAD_PLUGINS", "prueba")
    dlg = DialogoPlugins()
    assert dlg.lista.item(0).checkState() == Qt.Checked
    assert not dlg.lista.isEnabled()
    assert not dlg.instalar.isEnabled()
    assert not dlg.boton_ok.isEnabled()
    dlg.close()


def test_instalar_avisa_antes_de_confirmar_y_no_activa(app_plugins, monkeypatch, tmp_path):
    dlg = DialogoPlugins()
    dlg.show()
    dlg.lista.setCurrentRow(0)
    QTest.keyClick(dlg.lista, Qt.Key_Space)
    ruta = str(rueda(tmp_path, codigo_calculo="import scipy\n"))
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a: (ruta, ""))
    confirmaciones = []
    llamados = []

    def confirmar(caja):
        assert caja.defaultButton() is caja.button(QMessageBox.No)
        assert "calculo.py:1" in caja.detailedText()
        confirmaciones.append(caja.informativeText())
        return QMessageBox.No if len(confirmaciones) == 1 else QMessageBox.Yes

    def instalar(ruta):
        llamados.append(ruta)
        monkeypatch.setattr(sdk, "entry_points", lambda **_: [SimpleNamespace(name="prueba"),
                                                               SimpleNamespace(name="otro")])
        return "otro"

    monkeypatch.setattr(QMessageBox, "exec", confirmar)
    monkeypatch.setattr(sdk, "instalar_plugin", instalar)
    QTest.mouseClick(dlg.instalar, Qt.LeftButton)
    assert llamados == []
    assert len(confirmaciones) == 1 and "scipy" in confirmaciones[0]
    assert len(confirmaciones[0]) <= 60 and "\n" not in confirmaciones[0]
    QTest.mouseClick(dlg.instalar, Qt.LeftButton)
    assert llamados == [ruta]
    assert dlg._items["otro"].checkState() == Qt.Unchecked
    assert dlg._items["prueba"].checkState() == Qt.Checked
    assert sdk.autorizados() == ()
    QTest.mouseClick(dlg.boton_ok, Qt.LeftButton)
    assert sdk.autorizados() == ("prueba",)
    dlg.close()


@pytest.mark.parametrize("hay_descargas", [True, False])
def test_selector_recuerda_carpeta_y_confirma_en_un_renglon(app_plugins, monkeypatch, tmp_path, hay_descargas):
    descargas = tmp_path / "Descargas"
    if hay_descargas:
        descargas.mkdir()
    monkeypatch.setattr(QStandardPaths, "writableLocation", lambda _: str(descargas))
    elegida = tmp_path / "Mis plugins"
    elegida.mkdir()
    ruta = rueda(elegida)
    carpetas = []

    def elegir(_padre, titulo, carpeta, _filtro):
        carpetas.append(carpeta)
        return (str(ruta), "") if titulo == "Instalar plugin" else ("", "")

    def confirmar(caja):
        assert "tus permisos" in caja.text() and "\n" not in caja.text()
        caja.show()
        etiqueta = next(l for l in caja.findChildren(QLabel) if l.text() == caja.text())
        assert 0 < etiqueta.fontMetrics().horizontalAdvance(caja.text()) <= etiqueta.contentsRect().width()
        caja.hide()
        return QMessageBox.No

    monkeypatch.setattr(QFileDialog, "getOpenFileName", elegir)
    monkeypatch.setattr(QMessageBox, "exec", confirmar)
    dialogo = DialogoPlugins()
    QTest.mouseClick(dialogo.instalar, Qt.LeftButton)
    dialogo.close()
    monkeypatch.setattr(sdk, "plugins_editables", lambda: {"prueba"})
    dialogo = DialogoPlugins()
    dialogo.lista.setCurrentRow(0)
    QTest.mouseClick(dialogo.actualizar, Qt.LeftButton)
    dialogo.close()
    assert carpetas == [str(descargas if hay_descargas else Path.home()), str(elegida)]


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
