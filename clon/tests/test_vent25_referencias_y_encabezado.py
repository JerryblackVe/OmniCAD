# -*- coding: utf-8 -*-
"""VENT-25. B-1582: la referencia de arista no entraba en su botón. B-1583: encabezado sin ícono y bloque en el Navegador."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPainter, QPalette
from PySide6.QtWidgets import QApplication, QLabel, QStyle, QStyleOptionViewItem, QTreeWidgetItem, QWidget

from omnicad.ui.comando import _BotonElidido
from omnicad.ui.navegador import _Arbol
from omnicad.ui.objetos_vectoriales import PanelObjetos
from tests.test_objetos_vectoriales_ui import lienzo  # noqa: F401


def test_una_arista_larga_baja_el_cuerpo_a_un_segundo_renglon():
    QApplication.instance() or QApplication([])
    boton = _BotonElidido()
    completo = "Arista recta 40 mm · Cuerpo1"
    fm = boton.fontMetrics()
    vistos = []
    for ancho in range(fm.horizontalAdvance(completo) + 80, 90, -2):      # del más ancho al más angosto
        boton.resize(ancho, 26)
        boton.poner(completo, True)
        assert all(fm.horizontalAdvance(r) <= ancho - boton.iconSize().width() for r in boton.text().split("\n"))
        vistos.append(boton.text())
    assert vistos[0] == completo and "Arista recta 40 mm\nCuerpo1" in vistos
    assert vistos[-1].startswith("Aris") and "…" in vistos[-1]


def test_el_encabezado_de_objetos_vectoriales_tiene_icono(lienzo):  # noqa: F811
    lz, _oid = lienzo
    caja = QWidget()
    panel = PanelObjetos(lz.objetos, caja)
    insignia = panel.findChild(QLabel, "icono_cmd")
    assert not insignia.pixmap().isNull()


def test_la_fila_elegida_no_rellena_la_zona_de_la_flecha():
    QApplication.instance() or QApplication([])
    arbol = _Arbol()
    arbol.setHeaderHidden(True)
    it = QTreeWidgetItem(arbol, ["T"])
    hijo = QTreeWidgetItem(it, ["U"])
    it.setExpanded(True)
    hijo.setSelected(True)
    paleta = arbol.palette()
    paleta.setColor(QPalette.Highlight, Qt.red)
    arbol.setPalette(paleta)
    arbol.resize(200, 100)
    opcion = QStyleOptionViewItem()
    opcion.initFrom(arbol)
    opcion.rect = arbol.visualItemRect(hijo)
    opcion.rect.setLeft(0)
    opcion.state |= QStyle.State_Selected
    opcion.showDecorationSelected = True
    imagen = QImage(200, 100, QImage.Format_ARGB32)
    imagen.fill(Qt.white)
    p = QPainter(imagen)
    arbol.drawRow(p, opcion, arbol.indexFromItem(hijo))
    p.end()
    assert imagen.pixelColor(3, opcion.rect.center().y()).name() != "#ff0000"
