# -*- coding: utf-8 -*-
"""P-179 · Menú de clic derecho de un lienzo en el navegador (Fusion): Crear conjunto de selección, Editar lienzo, Calibrar,
Reemplazar archivo de imagen, Suprimir, Cambiar nombre y Mostrar/ocultar."""
import pytest
from PIL import Image
from PySide6.QtTest import QTest
from test_p23_navegador import ventana  # noqa: F401  (fixture)

from omnicad import api
from omnicad.ui import acciones_navegador as an


@pytest.fixture
def v(ventana, tmp_path):  # noqa: F811
    s = api.Sesion()
    ruta = tmp_path / "foto.png"
    Image.new("RGB", (80, 40), "red").save(ruta)
    r = api.llamar(s, "insert_canvas", {"path": str(ruta), "plane": "XY", "width": 40})
    assert r["ok"], r
    ventana.set_documento(s.doc)
    ventana.sesion_lienzo, ventana.lienzo_id = s, r["result"]["feature"]["id"]
    QTest.qWait(30)
    return ventana


def _menu(v):
    return an.menu(v, v.navegador.item(v.lienzo_id))


def test_el_menu_del_lienzo_tiene_las_opciones_de_fusion(v):
    textos = [a.text().split("\t")[0] if not a.isSeparator() else "-" for a in _menu(v).actions()]
    assert textos == ["Crear conjunto de selección", "-", "Editar lienzo", "Calibrar", "Reemplazar archivo de imagen", "-",
                      "Suprimir", "Cambiar nombre", "Mostrar/ocultar"]


def test_calibrar_desde_el_menu_abre_el_panel_con_a_y_b(v):
    next(a for a in _menu(v).actions() if a.text() == "Calibrar").trigger()
    QTest.qWait(50)
    assert v.panel is not None and v.panel.comando.CLAVE == "lienzo"
    assert v.panel.valores["calibrar"] is True
    assert v.panel.valores["distancia_real"] == "" and v.panel.comando._capa is not None
    v.panel.cancelar()


def test_editar_lienzo_abre_el_panel_sin_calibrar(v):
    next(a for a in _menu(v).actions() if a.text() == "Editar lienzo").trigger()
    QTest.qWait(50)
    assert v.panel is not None and not v.panel.valores.get("calibrar")
    v.panel.cancelar()


def test_reemplazar_imagen_desde_el_menu(v, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QFileDialog
    nueva = tmp_path / "otra.png"
    Image.new("RGB", (4, 4), "blue").save(nueva)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", staticmethod(lambda *a, **k: (str(nueva), "")))
    next(a for a in _menu(v).actions() if a.text() == "Reemplazar archivo de imagen").trigger()
    assert v.doc.operacion(v.lienzo_id).p["archivo"] == "otra.png"


def test_el_conjunto_de_seleccion_acepta_el_lienzo(v):
    r = api.llamar(v.sesion_lienzo, "manage_browser", {"action": "create_set", "items": [v.lienzo_id], "name": "Fondo"})
    assert r["ok"], r
