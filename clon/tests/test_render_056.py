# -*- coding: utf-8 -*-
"""Fallas del espacio Render de la auditoría del 31/12 (B-2523 a B-2530)."""
import numpy as np
import pytest
from PIL import Image
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent, QWheelEvent
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from omnicad import api
from omnicad.ui import render as ur


def _llamar(s, nombre, **argumentos):
    r = api.llamar(s, nombre, argumentos)
    assert r["ok"], r
    return r["result"]


@pytest.fixture
def ventana(monkeypatch):
    QApplication.instance() or QApplication([])
    s = api.Sesion()
    _llamar(s, "create_box", length=20, width=20, height=10)
    v = ur.VentanaRender(s.doc)
    v.sesion, v.avisos = s, []
    monkeypatch.setattr(QMessageBox, "warning", lambda _p, _titulo, texto: v.avisos.append(texto))
    yield v
    s.doc.modificado = False
    v.close()


@pytest.mark.parametrize("desde", ["galeria", "visor"])
def test_guardar_como_pone_png_si_la_extension_no_es_de_una_imagen(ventana, monkeypatch, tmp_path, desde):
    """B-2525: «foto.xyz» quedaba con contenido PNG y sin extensión no se agregaba «.png»."""
    r = ventana.renderizar(64, 48, "cpu", 1)
    for nombre in ("sin_extension", "foto.xyz"):
        monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_a, n=nombre: (str(tmp_path / n), ""))
        if desde == "galeria":
            ventana.guardar_render(0)
        else:
            ur.VisorImagen(ventana, r)._guardar()
        assert (tmp_path / f"{nombre}.png").is_file() and not (tmp_path / nombre).exists()
        assert r["ruta"] == str(tmp_path / f"{nombre}.png")
    monkeypatch.setattr(ventana, "isVisible", lambda: True)
    (tmp_path / "carpeta").write_text("x")
    ventana.guardar_render(0, str(tmp_path / "carpeta" / "a.png"))
    assert len(ventana.avisos) == 1 and "Errno" not in ventana.avisos[0]


def _guardar_en(v):
    """Lo que hace la ventana principal al recibir `cambiado`."""
    v.cambiado.connect(lambda: v.doc.espacios.__setitem__("render", v.a_dict()))


def _arrastrar(lienzo, boton, dx):
    for tipo, x, botones in ((QEvent.MouseButtonPress, 60, boton), (QEvent.MouseMove, 60 + dx, boton),
                             (QEvent.MouseButtonRelease, 60 + dx, Qt.NoButton)):
        QApplication.sendEvent(lienzo, QMouseEvent(tipo, QPointF(x, 60), QPointF(x, 60), boton, botones, Qt.NoModifier))


def test_la_camara_se_guarda_con_solo_moverla(ventana):
    """B-2524: orbitar y «Terminar renderizar» no guardaba nada. Un clic sin mover no cambia el documento."""
    _guardar_en(ventana)
    ventana.show()
    accion = ventana.lienzo.accion_raton(Qt.MiddleButton, Qt.NoModifier)
    assert accion in ("orbita", "encuadre", "zoom")
    _arrastrar(ventana.lienzo, Qt.MiddleButton, 0)
    assert "render" not in ventana.doc.espacios
    _arrastrar(ventana.lienzo, Qt.MiddleButton, 80)
    assert ventana.doc.espacios["render"]["camara"] == ventana.lienzo.camara_dict()
    ventana.doc.espacios.clear()
    centro = QPointF(60, 60)
    QApplication.sendEvent(ventana.lienzo, QWheelEvent(centro, centro, QPoint(), QPoint(0, 120), Qt.NoButton,
                                                       Qt.NoModifier, Qt.NoScrollPhase, False))
    ventana.close()                     # antes de que venza la espera de la rueda
    assert ventana.doc.espacios["render"]["camara"] == ventana.lienzo.camara_dict()
