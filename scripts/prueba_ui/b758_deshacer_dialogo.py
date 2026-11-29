# -*- coding: utf-8 -*-
"""B-758: Ctrl+Z (teclado simulado) con el diálogo de Prisma rectangular abierto. B-429 decide: sin foco en un campo,
el primer Ctrl+Z cancela el panel y no toca el timeline. Con el foco dentro de un campo de texto, lo esperable (Fusion y
cualquier app) es deshacer lo tecleado en ese campo sin cerrar el diálogo. Eventos simulados; nunca el cursor real."""
import arnes as A
from omnicad import api
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLineEdit

AR = "B-758"
s = api.Sesion()
api.llamar(s, "create_box", dict(length=10, width=10, height=10, name="Base"))
app, v = A.iniciar(s.doc, 1280, 720)


def ctrl_z(destino):
    v.activateWindow()
    A.esperar(100)
    QTest.keyClick(destino, Qt.Key_Z, Qt.ControlModifier)
    A.esperar(300)


def prueba():
    panel = A.abrir(v, "caja")
    campos = [(k, w) for k, w in panel.widgets.items() if isinstance(w, QLineEdit) and w.isVisible()]
    clave, w = campos[0]
    A.reg(AR, "Prisma rectangular abre con campos de texto", bool(campos), [k for k, _ in campos])
    n_ops = len(v.doc.operaciones)
    w.setFocus()
    A.esperar(100)
    w.selectAll()
    QTest.keyClicks(w, "77")
    A.esperar(150)
    antes = w.text()
    ctrl_z(w)
    abierto = v.panel is panel and not panel.cerrando
    A.reg(AR, "Ctrl+Z con el foco en un campo NO cierra el diálogo", abierto, f"panel abierto={abierto}, texto {antes!r} → {w.text()!r}")
    A.reg(AR, "Ctrl+Z con el foco en un campo deshace lo tecleado", w.text() != antes, f"{antes!r} → {w.text()!r}")
    A.reg(AR, "el timeline no cambió", len(v.doc.operaciones) == n_ops, len(v.doc.operaciones))
    # sin foco en un campo (visor): B-429, el primer Ctrl+Z cancela el panel y el timeline queda
    if v.panel is None:
        panel = A.abrir(v, "caja")
    v.visor.setFocus()
    A.esperar(100)
    ctrl_z(v.visor)
    A.reg(AR, "Ctrl+Z con el foco en el visor cancela el diálogo y no toca el timeline (B-429)",
          v.panel is None and len(v.doc.operaciones) == n_ops, f"panel={v.panel}, pasos={len(v.doc.operaciones)}")


A.correr(AR, prueba)
A.guardar_registro("b758")
print("ERRORES", A.ERRORES)
