# -*- coding: utf-8 -*-
"""B-947: escribir un nombre sin extensión no puede pisar un archivo existente sin preguntar. El diálogo es el de Qt
de verdad (offscreen): se teclea el nombre y se hace clic en sus botones."""
import time

import pytest
from PySide6.QtCore import QSettings, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (QApplication, QDialog, QDialogButtonBox, QFileDialog, QLineEdit, QMessageBox)

from omnicad import api
from omnicad.ui import animacion, render
from omnicad.ui.dibujo import VentanaDibujo
from omnicad.ui.guardar_malla import DialogoGuardarMalla
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal


@pytest.fixture
def ventana(tmp_path):
    app = QApplication.instance() or QApplication([])
    s = api.Sesion()
    assert api.llamar(s, "create_box", {"length": 2, "width": 2, "height": 2})["ok"]
    v = VentanaPrincipal(s.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.show()
    yield v
    v.doc.modificado = False
    v.close()
    v.deleteLater()
    app.processEvents()


def _como_usuario(accion, nombre=None, respuesta=QMessageBox.No, carpeta=None):
    """Corre `accion` atendiendo lo que abra: en «Guardar como» va a `carpeta`, teclea `nombre` y hace clic en Guardar, contesta las preguntas
    con `respuesta` y, si el diálogo se vuelve a abrir (dijo que no), lo cancela. Devuelve las preguntas vistas."""
    preguntas, escrito, fin = [], [], time.time() + 20

    def clic(boton):
        QTest.mouseClick(boton, Qt.LeftButton)

    def atender():
        w = QApplication.activeModalWidget()
        if w is None:
            return
        if time.time() > fin:
            w.done(0)
        elif isinstance(w, QMessageBox):
            preguntas.append(w.text())
            clic(w.button(respuesta))
        elif isinstance(w, QFileDialog):
            botones = w.findChild(QDialogButtonBox)
            guardar = botones.button(QDialogButtonBox.Save)
            campo = w.findChild(QLineEdit, "fileNameEdit")
            if not escrito:
                w.setDirectory(str(carpeta))
                campo.selectAll()
                QTest.keyClicks(campo, str(nombre))
                escrito.append(w)
            elif escrito[0] is not w:
                clic(botones.button(QDialogButtonBox.Cancel))
            elif "Save" in guardar.text():      # un instante después de teclear el botón pasa de «Open» a «Save»
                clic(guardar)
        elif isinstance(w, DialogoGuardarMalla):
            clic(w.findChild(QDialogButtonBox).button(QDialogButtonBox.Ok)
                 or w.findChild(QDialogButtonBox).button(QDialogButtonBox.Save))

    reloj = QTimer()
    reloj.timeout.connect(atender)
    reloj.start(20)
    try:
        accion()
    finally:
        reloj.stop()
    return preguntas


def _fin_de_malla(v):
    fin = time.time() + 30
    while getattr(v, "_guardando_malla", False) and time.time() < fin:
        QApplication.processEvents()


@pytest.mark.parametrize("accion,archivo", [("guardar_como", "pieza.omnicad"), ("exportar_malla", "pieza.stl"),
                                            ("exportar", "pieza.step")])
@pytest.mark.parametrize("respuesta", [QMessageBox.No, QMessageBox.Yes], ids=["no", "si"])
def test_sin_extension_pregunta_antes_de_pisar(ventana, tmp_path, monkeypatch, accion, archivo, respuesta):
    destino = tmp_path / archivo
    destino.write_bytes(b"ajeno")
    if accion == "exportar":      # el filtro de partida del diálogo es el primer formato
        real = ventana.exportar
        monkeypatch.setattr(ventana, "exportar", lambda: real("step"))
    preguntas = _como_usuario(getattr(ventana, accion), "pieza", respuesta, tmp_path)
    _fin_de_malla(ventana)
    assert len(preguntas) == 1 and archivo in preguntas[0]
    assert (destino.read_bytes() == b"ajeno") == (respuesta == QMessageBox.No)


def test_un_punto_en_el_nombre_no_pisa_otro_proyecto(ventana, tmp_path):
    ajeno = tmp_path / "pieza v1.omnicad"
    ajeno.write_bytes(b"ajeno")
    assert _como_usuario(ventana.guardar_como, "pieza v1.2", carpeta=tmp_path) == []
    assert ajeno.read_bytes() == b"ajeno" and (tmp_path / "pieza v1.2.omnicad").is_file()


@pytest.mark.parametrize("respuesta", [QMessageBox.No, QMessageBox.Yes], ids=["no", "si"])
def test_dibujo_sin_extension_pregunta(ventana, tmp_path, respuesta):
    destino = tmp_path / "plano.pdf"
    destino.write_bytes(b"ajeno")
    hoja = VentanaDibujo(ventana.doc)
    rutas = []
    preguntas = _como_usuario(lambda: rutas.append(hoja._ruta_salida("PDF (*.pdf)", ".pdf")), "plano", respuesta, tmp_path)
    assert len(preguntas) == 1 and rutas == [destino.as_posix() if respuesta == QMessageBox.Yes else ""]
    hoja.deleteLater()


def _pulsar_aceptar(dialogo, respuesta):
    """Clic en el botón de aceptar del diálogo (Renderizar / Publicar); devuelve las preguntas que salieron."""
    boton = dialogo.findChild(QDialogButtonBox).button(QDialogButtonBox.Ok)
    return _como_usuario(lambda: QTest.mouseClick(boton, Qt.LeftButton), respuesta=respuesta)


@pytest.mark.parametrize("respuesta", [QMessageBox.No, QMessageBox.Yes], ids=["no", "si"])
@pytest.mark.parametrize("cual", ["render", "gif"])
def test_ruta_tecleada_en_render_y_video(ventana, tmp_path, cual, respuesta):
    destino = tmp_path / ("foto.png" if cual == "render" else "foto.gif")
    destino.write_bytes(b"ajeno")
    if cual == "render":
        d = render.DialogoRenderizar(ventana, (640, 480), tmp_path / "otra.png")
    else:
        d = animacion.DialogoPublicar(ventana, (640, 480), tmp_path / "otra.gif")
    d.show()
    d.ruta.selectAll()
    QTest.keyClicks(d.ruta, str(tmp_path / "foto"))
    preguntas = _pulsar_aceptar(d, respuesta)
    assert len(preguntas) == 1 and destino.name in preguntas[0]
    if respuesta == QMessageBox.Yes:
        assert d.result() == QDialog.Accepted and d.valores()["ruta"] == str(destino)
    else:
        assert d.isVisible()      # sigue abierto para cambiar el nombre
    d.close()


@pytest.mark.parametrize("respuesta", [QMessageBox.No, QMessageBox.Yes], ids=["no", "si"])
def test_secuencia_png_no_pisa_cuadros_sin_preguntar(ventana, tmp_path, respuesta):
    carpeta = tmp_path / "cuadros"
    carpeta.mkdir()
    (carpeta / "cuadro_0001.png").write_bytes(b"ajeno")
    d = animacion.DialogoPublicar(ventana, (640, 480), tmp_path / "v.gif")
    d.formato.setCurrentIndex(d.formato.findData("png"))
    d.ruta.setText(str(carpeta))
    d.show()
    preguntas = _pulsar_aceptar(d, respuesta)
    assert len(preguntas) == 1 and (d.result() == QDialog.Accepted) == (respuesta == QMessageBox.Yes)
    d.close()


def test_render_propone_un_nombre_libre(tmp_path, ventana):
    ventana.doc.ruta = str(tmp_path / "pieza.omnicad")
    espacio = render.VentanaRender(ventana.doc)
    primero = espacio._ruta_defecto("captura")
    primero.write_bytes(b"ajeno")
    assert espacio._ruta_defecto("captura") != primero and not espacio._ruta_defecto("captura").exists()
    espacio.deleteLater()
