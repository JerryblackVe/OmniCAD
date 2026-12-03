# -*- coding: utf-8 -*-
"""B-942: los botones de exportar de la ventana no sacan lo oculto y no pisan un `.mtl` sin preguntar."""
import time

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from omnicad import api
from omnicad.nucleo import malla
from omnicad.ui import guardar_malla
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal


@pytest.fixture
def ventana(tmp_path):
    """Ventana con dos cajas (volúmenes 1 y 8); la de 8, con el ojo cerrado."""
    app = QApplication.instance() or QApplication([])
    s = api.Sesion()
    for k, lado in enumerate((1, 2)):
        assert api.llamar(s, "create_box", {"length": lado, "width": lado, "height": lado, "x": 20 * k})["ok"]
    v = VentanaPrincipal(s.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v._ojo(list(s.doc.estado_final.cuerpos)[1])
    yield v
    v.doc.modificado = False
    v.close()
    v.deleteLater()
    app.processEvents()


def _elegir(monkeypatch, ruta):
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (str(ruta), ""))


@pytest.mark.parametrize("accion,extension", [("exportar", "stl"), ("exportar", "3mf"), ("exportar_stl", "stl"),
                                              ("exportar_obj", "obj"), ("impresion3d", "stl")])
def test_cada_boton_deja_afuera_lo_oculto(ventana, tmp_path, monkeypatch, accion, extension):
    ruta = tmp_path / f"m.{extension}"
    _elegir(monkeypatch, ruta)
    ventana.acciones[accion].trigger()
    assert malla.leer(ruta).volumen() == pytest.approx(1)


def test_con_todo_oculto_avisa_y_no_escribe(ventana, tmp_path, monkeypatch):
    avisos = []
    monkeypatch.setattr(QMessageBox, "information", lambda *a: avisos.append(a[2]))
    _elegir(monkeypatch, tmp_path / "m.stl")
    ventana._ojo("__cuerpos__")
    ventana.acciones["exportar_stl"].trigger()
    assert avisos == ["No hay cuerpos visibles para exportar."] and not (tmp_path / "m.stl").exists()


@pytest.mark.parametrize("accion", ["exportar_obj", "exportar_malla"])
@pytest.mark.parametrize("respuesta", [QMessageBox.No, QMessageBox.Yes], ids=["no", "si"])
def test_un_mtl_existente_no_se_pisa_sin_preguntar(ventana, tmp_path, monkeypatch, accion, respuesta):
    ruta, mtl = tmp_path / "m.obj", tmp_path / "m.mtl"
    mtl.write_text("ajeno")
    preguntas = []
    monkeypatch.setattr(QMessageBox, "question", lambda *a: preguntas.append(a[2]) or respuesta)
    _elegir(monkeypatch, ruta)

    def aceptar(caja):
        caja.formato.setCurrentIndex(caja.formato.findData("obj"))
        return 1
    monkeypatch.setattr(guardar_malla.DialogoGuardarMalla, "exec", aceptar)
    ventana.acciones[accion].trigger()
    fin = time.time() + 30
    while getattr(ventana, "_guardando_malla", False) and time.time() < fin:
        QApplication.processEvents()
    assert preguntas == ["Ya existe «m.mtl». ¿Reemplazar?"]
    assert ruta.exists() == (respuesta == QMessageBox.Yes)
    assert (mtl.read_text(encoding="utf-8") == "ajeno") == (respuesta == QMessageBox.No)
