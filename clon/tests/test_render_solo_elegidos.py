# -*- coding: utf-8 -*-
"""P-663: «Solo estos cuerpos» en el diálogo de Renderizar, como `bodies` en la API."""
import numpy as np
import pytest
from PySide6.QtWidgets import QApplication, QDialog

from omnicad import api
from omnicad.ui import render as ur


@pytest.fixture
def ventana(monkeypatch):
    QApplication.instance() or QApplication([])
    s = api.Sesion()
    for x in (0, 40):
        assert api.llamar(s, "create_box", {"length": 20, "width": 20, "height": 10, "x": x})["ok"]
    v = ur.VentanaRender(s.doc)
    v.salieron = []

    def dibujar(ancho, alto, *_a):
        v.salieron.append(sorted(v.lienzo.objetos))
        v.lienzo.ultimo_motor, v.lienzo.ultimo_ss = "CPU", 1
        return np.zeros((alto, ancho, 4), np.uint8)
    monkeypatch.setattr(v.lienzo, "renderizar_imagen", dibujar)
    yield v
    s.doc.modificado = False
    v.close()


def _renderizar(ventana, monkeypatch, tmp_path, tildar):
    vistos = []

    def aceptar(d):
        vistos.append(d.solo.text() if d.solo.parent() is not None else None)
        d.solo.setChecked(tildar)
        d.ruta.setText(str(tmp_path / f"r{len(ventana.renders)}.png"))
        return QDialog.Accepted
    monkeypatch.setattr(ur.DialogoRenderizar, "exec", aceptar)
    ventana.dialogo_renderizar()
    return vistos[0]


def test_solo_los_cuerpos_elegidos_salen_en_el_render(ventana, monkeypatch, tmp_path):
    todos = sorted(ventana.lienzo.objetos)
    assert _renderizar(ventana, monkeypatch, tmp_path, False) is None      # sin elegir nada no aparece
    ventana.seleccionar([todos[1]])
    assert _renderizar(ventana, monkeypatch, tmp_path, False) == "Solo el cuerpo elegido"
    _renderizar(ventana, monkeypatch, tmp_path, True)
    assert ventana.salieron == [todos, todos, [todos[1]]]
    assert sorted(ventana.lienzo.objetos) == todos and ventana.seleccion == [todos[1]]
