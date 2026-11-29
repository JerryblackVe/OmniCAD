# -*- coding: utf-8 -*-
"""B-795: Ctrl+Z (teclado simulado) después de «Terminar con AutoConstrain». Un solo deshacer tiene que volver a las
restricciones de antes (0), con el boceto abierto o cerrado; Ctrl+Y las rehace. Eventos simulados; nunca el cursor real."""
import arnes as A
from omnicad import api
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

AR = "B-795"
s = api.Sesion()


def L(nombre, **a):
    r = api.llamar(s, nombre, a)
    assert r["ok"], (nombre, a, r)
    return r["result"]


L("create_sketch", plane="XY", name="T")
for a, b, c, d in ((-10, -10, 10, -10), (10, -10, 10, 10), (10, 10, -10, 10), (-10, 10, -10, -10)):
    L("draw_line", sketch="T", start_x=a, start_y=b, end_x=c, end_y=d)
L("draw_circle", sketch="T", center_x=0, center_y=0, radius=4)
ID = s.paso("T").id
app, v = A.iniciar(s.doc, 1280, 720)


def restr():
    return len(next(o for o in v.doc.operaciones if o.id == ID).boceto.restricciones)


def tecla(k, mod=Qt.ControlModifier):
    v.activateWindow()
    A.esperar(100)
    QTest.keyClick(v, k, mod)
    A.esperar(500)


def prueba():
    v.editar_operacion(ID)
    A.esperar(500)
    n0 = restr()
    v.modo_boceto.acciones["sk_terminar_auto"].trigger()
    A.esperar(600)
    n1 = restr()
    A.reg(AR, "AutoConstrain agregó restricciones y terminó el boceto", n1 > n0 and not v.modo_boceto.activo, (n0, n1, v.modo_boceto.activo))
    tecla(Qt.Key_Z)
    n2 = restr()
    abierto = v.modo_boceto.activo
    if abierto:
        n2 = len(v.modo_boceto.lienzo.b.restricciones)
    A.reg(AR, "Ctrl+Z (1 vez) vuelve a las restricciones de antes", n2 == n0, f"antes {n0}, tras AutoConstrain {n1}, tras Ctrl+Z {n2}, boceto abierto={abierto}")
    tecla(Qt.Key_Y)
    A.reg(AR, "Ctrl+Y rehace las restricciones", (restr() == n1), restr())


A.correr(AR, prueba)
A.guardar_registro("b795")
print("ERRORES", A.ERRORES)
