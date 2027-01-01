# -*- coding: utf-8 -*-
"""Fallas del espacio Render de la auditoría del 31/12 (B-2523 a B-2530)."""
import numpy as np
import pytest
from PIL import Image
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
