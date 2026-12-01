# -*- coding: utf-8 -*-
"""Regresión visual del navegador sin cambiar el ojo ni el entorno (B-756)."""
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from omnicad.ui import temas
from omnicad.ui.navegador import Navegador


def _cerca(a, b, tolerancia=3):
    """El fondo es translúcido (50 %): al premultiplicar el color cambia 1 o 2 unidades por canal."""
    return all(abs(int(a[i:i + 2], 16) - int(b[i:i + 2], 16)) <= tolerancia for i in (1, 3, 5))


def _color_en(arbol, x, y):
    pm = arbol.viewport().grab()
    dpr = pm.devicePixelRatio()
    return pm.toImage().pixelColor(round(x * dpr), round(y * dpr)).name()


def test_navegador_fondo_continuo_y_seleccion_segun_tema_y_entorno():
    app = QApplication.instance() or QApplication([])
    anterior = temas.clave_activa()
    nav = Navegador()
    arbol = nav.arbol
    nav.actualizar("Pieza", [], [], set(),
                   {k: True for k in ("todo", "origen", "planos", "cuerpos", "bocetos")},
                   planos=[("p1", "Plano1"), ("p2", "Plano2")])
    nav.show()
    try:
        for clave in temas.INCLUIDOS:
            temas.activar(clave)
            temas.aplicar_a_app(app)
            for entorno in (None, False, True):
                arbol.entorno_oscuro = lambda entorno=entorno: entorno
                arbol.clearSelection()
                arbol.viewport().update()
                app.processEvents()
                item = nav.item("p2")
                rect = arbol.visualItemRect(item)
                assert rect.isValid()
                x = min(rect.right(), arbol.viewport().width() - 1) - 6
                assert x > rect.left() + 50
                c = temas.colores_navegador(entorno)

                # El hueco entre filas también tiene el fondo del entorno, no el del lienzo.
                assert _cerca(_color_en(arbol, x, rect.top() + 1), c["nav_fila"])
                # El ojo de la izquierda debe leerse también con paletas cruzadas.
                pm = arbol.viewport().grab()
                img, dpr = pm.toImage(), pm.devicePixelRatio()
                colores_ojo = (img.pixelColor(px, py).name()
                               for px in range(round((rect.left() + 5) * dpr), round((rect.left() + 21) * dpr))
                               for py in range(round((rect.center().y() - 8) * dpr), round((rect.center().y() + 8) * dpr)))
                assert any(temas.razon_contraste(color, c["nav_fila"]) >= 3 for color in colores_ojo)
                item.setSelected(True)
                assert _cerca(_color_en(arbol, x, rect.center().y()), c["seleccion"])
                assert temas.clave_activa() == clave
    finally:
        nav.close()
        temas.activar(anterior)
        temas.aplicar_a_app(app)


def test_navegador_ojo_sigue_a_la_izquierda():
    app = QApplication.instance() or QApplication([])
    nav = Navegador()
    try:
        nav.actualizar("Pieza", [], [], set(),
                       {k: True for k in ("todo", "origen", "planos", "cuerpos", "bocetos")},
                       planos=[("p1", "Plano1"), ("p2", "Plano2")])
        nav.show()
        app.processEvents()
        rect = nav.arbol.visualItemRect(nav.item("p1"))
        assert rect.isValid()
        senales = []
        nav.ojo.connect(senales.append)
        QTest.mouseClick(nav.arbol.viewport(), Qt.LeftButton,
                         pos=QPoint(rect.left() + 10, rect.center().y()))
        assert senales == ["p1"]
    finally:
        nav.close()
