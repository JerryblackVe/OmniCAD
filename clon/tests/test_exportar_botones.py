# -*- coding: utf-8 -*-
"""B-942: los botones de exportar de la ventana no sacan lo oculto y no pisan un `.mtl` sin preguntar."""
import time

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QFileDialog, QMenu, QMessageBox

from omnicad import api
from omnicad.nucleo import malla
from omnicad.ui import guardar_malla, navegador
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


def test_b946_guardar_como_malla_desde_el_menu_del_componente_tilda_solo_sus_cuerpos(ventana, tmp_path, monkeypatch):
    """B-946: clic derecho en un componente (ruta real `_menu`) › Guardar como malla: sus cuerpos y los de sus
    subcomponentes, no todo lo visible."""
    s = api.Sesion(ventana.doc)
    for k in (2, 3):            # volúmenes 27 (en el componente) y 64 (en su subcomponente)
        assert api.llamar(s, "create_box", {"length": k + 1, "width": k + 1, "height": k + 1, "x": 20 * k})["ok"]
    ids = list(s.doc.estado_final.cuerpos)
    padre = api.llamar(s, "create_component", {"bodies": [ids[2]], "name": "Taco"})["result"]["component"]["id"]
    assert api.llamar(s, "create_component", {"bodies": [ids[3]], "parent": padre})["ok"]
    ventana.set_documento(s.doc)
    ventana.show()
    ventana.navegador.arbol.expandAll()

    class MenuSinBloqueo(QMenu):
        def exec(self, *_):
            next(a for a in self.actions() if a.text() == "Guardar como malla").trigger()

    monkeypatch.setattr(navegador, "QMenu", MenuSinBloqueo)
    tildados = []

    def aceptar(caja):
        tildados.extend(c.id for c in caja.cuerpos_elegidos())
        return 1
    monkeypatch.setattr(guardar_malla.DialogoGuardarMalla, "exec", aceptar)
    _elegir(monkeypatch, tmp_path / "m.stl")
    ventana.navegador._menu(ventana.navegador.arbol.visualItemRect(ventana.navegador.item(padre)).center())
    fin = time.time() + 30
    while getattr(ventana, "_guardando_malla", False) and time.time() < fin:
        QApplication.processEvents()
    assert tildados == ids[2:]
    assert malla.leer(tmp_path / "m.stl").volumen() == pytest.approx(27 + 64)
