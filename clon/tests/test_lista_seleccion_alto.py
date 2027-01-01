# -*- coding: utf-8 -*-
"""La lista ordenada de una tarjeta ocupa los renglones que tiene, hasta 3; después, barra adentro de la lista."""
import pytest


def test_la_lista_mide_lo_que_sus_renglones_hasta_3():
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtWidgets import QApplication
    from omnicad.ui.comando import ListaSeleccion, _FilaLista

    app = QApplication.instance() or QApplication([])
    fila = _FilaLista(ListaSeleccion("carriles", "Raíles", {"arista"}), None)
    fila.show()
    altos = []
    for n in (0, 1, 3, 6):
        fila.set_estado(n, False)
        app.processEvents()
        altos.append(fila.tabla.height())
    renglon = fila.tabla.rowHeight(0) * 1
    assert altos[0] == 32 and altos[1] == renglon + 2 * fila.tabla.frameWidth()
    assert altos[2] == altos[3] == 3 * renglon + 2 * fila.tabla.frameWidth()
    assert fila.tabla.verticalScrollBar().maximum() > 0          # los otros 3 se ven corriendo la lista
    fila.close()
