# -*- coding: utf-8 -*-
"""BOCETO · CREAR (PRUEBA-CMDS, tanda 1): cada herramienta de dibujo que solo estaba nombrada en un script, usada como una
persona: botón de la cinta (acción), clics en el lienzo, Enter/Esc, y se mira qué curvas quedan. Eventos simulados; nunca el cursor real."""
import math

import arnes as A
from omnicad import api
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QToolButton

AR = "CMDS·CREAR"
s = api.Sesion()


def L(nombre, **a):
    r = api.llamar(s, nombre, a)
    assert r["ok"], (nombre, a, r)
    return r["result"]


# una hoja por herramienta: los clics de una no se enganchan con lo dibujado por otra
HOJAS = ["conica", "espiral", "linea_medio", "arco_centro", "circulo_2p", "circulo_3p", "poligono_arista", "poligono_circunscrito",
         "ranura_arco_3p", "ranura_arco_centro", "ranura_centro", "ranura_punto", "ranura_total", "rectangulo_3p", "rectangulo_centro",
         "spline_ajuste", "arco_tangente", "circulo_2t", "circulo_3t"]
for h in HOJAS:
    L("create_sketch", name="H_" + h, plane="XY")
for h in ("arco_tangente",):
    L("draw_line", sketch="H_" + h, start_x=-40, start_y=0, end_x=0, end_y=0)
for h in ("circulo_2t", "circulo_3t"):
    L("draw_line", sketch="H_" + h, start_x=-40, start_y=-30, end_x=40, end_y=-30)
    L("draw_line", sketch="H_" + h, start_x=-40, start_y=-30, end_x=-40, end_y=40)
    L("draw_line", sketch="H_" + h, start_x=40, start_y=-30, end_x=40, end_y=40)
app, v = A.iniciar(s.doc)
lz = None


def entrar(nombre, centro=(0, 0), span=140):
    global lz
    v.editar_operacion(s.paso(nombre).id)
    A.esperar(500)
    lz = v.modo_boceto.lienzo
    lz.visor.objetivo = lz.plano.a_3d(*centro)
    lz.visor.distancia = span / 2 / math.sin(math.radians(lz.visor.fov) / 2) * 1.3
    lz.visor.update()
    lz.update()
    A.esperar(300)


def salir():
    if lz.entrada is not None:
        QTest.keyClick(lz, Qt.Key_Escape)
    lz.set_herramienta("seleccionar")
    lz.seleccion = []
    v.modo_boceto.terminar()
    A.esperar(400)


def clic(x, y):
    QTest.mouseClick(lz, Qt.LeftButton, Qt.NoModifier, lz.a_px(x, y).toPoint())
    A.esperar(80)


def boton(clave):
    accion = v.modo_boceto.acciones[clave]
    return next((b for b in v.cinta.findChildren(QToolButton) if b.defaultAction() is accion and b.isVisible()), None)


def nuevas(antes):
    return [c for k, c in lz.b.curvas.items() if k not in antes]


def probar(h, clics, final=None, tipos=None, minimo=1, nombre=None):
    """Dibuja con la herramienta `h` y comprueba lo que quedó. `tipos`: conjunto en el que debe caer lo nuevo."""
    entrar("H_" + h)
    antes = set(lz.b.curvas)
    b = boton("sk_" + h)
    if b is not None and b.isEnabled():
        QTest.mouseClick(b, Qt.LeftButton)
    else:
        v.modo_boceto.acciones["sk_" + h].trigger()        # variantes que solo viven en un menú de la cinta
    A.esperar(150)
    A.reg(AR, f"{h}: la herramienta se activa", lz.herramienta == h, lz.herramienta)
    for x, y in clics:
        clic(x, y)
    if final:
        QTest.keyClick(lz.entrada.campos[0] if lz.entrada is not None else lz, final)     # con la cajita abierta, Enter va a su campo
        A.esperar(150)
    nv = nuevas(antes)
    ts = sorted({c.tipo for c in nv})
    ok = len(nv) >= minimo and (tipos is None or set(ts) <= set(tipos))
    A.reg(AR, f"{nombre or h}: deja {minimo}+ curvas de {tipos or 'cualquier tipo'}", ok, f"{len(nv)} {ts}")
    A.foto(v, "cmds_crear_" + h)
    salir()
    return nv


def prueba():
    probar("linea_medio", [(0, 0), (20, 0)], tipos=("linea",))
    probar("rectangulo_centro", [(0, 0), (20, 10)], tipos=("linea",), minimo=4)
    probar("rectangulo_3p", [(-20, 0), (20, 0), (20, 15)], tipos=("linea",), minimo=4)
    probar("circulo_2p", [(-15, 0), (15, 0)], tipos=("circulo",))
    probar("circulo_3p", [(-15, 0), (0, 15), (15, 0)], tipos=("circulo",))
    probar("arco_centro", [(0, 0), (20, 0), (0, 20)], tipos=("arco",))
    probar("arco_tangente", [(0, 0), (20, 20)], tipos=("arco",))
    probar("poligono_arista", [(-10, 0), (10, 0), (0, 20)], tipos=("linea", "circulo"), minimo=5)
    probar("poligono_circunscrito", [(0, 0), (20, 0)], tipos=("linea", "circulo"), minimo=3)
    probar("circulo_2t", [(0, -30), (-40, 0), (0, 0)], tipos=("circulo",))
    probar("circulo_3t", [(0, -30), (-40, 0), (40, 0)], tipos=("circulo",))
    probar("ranura_centro", [(-20, 0), (20, 0), (0, 8)], tipos=("linea", "arco"), minimo=4)
    probar("ranura_total", [(-25, 0), (25, 0), (0, 8)], tipos=("linea", "arco"), minimo=4)
    probar("ranura_punto", [(0, 0), (20, 0), (0, 8)], tipos=("linea", "arco"), minimo=4)
    probar("ranura_arco_3p", [(-20, 0), (20, 0), (0, 20), (0, 8)], tipos=("linea", "arco"), minimo=4)
    probar("ranura_arco_centro", [(0, 0), (20, 0), (0, 20), (0, 8)], tipos=("linea", "arco"), minimo=4)
    probar("spline_ajuste", [(-30, 0), (-10, 15), (10, -15), (30, 0)], final=Qt.Key_Return, tipos=("spline",))
    probar("conica", [(-30, 0), (30, 0), (0, 25)], final=Qt.Key_Return, tipos=("conica",))
    probar("espiral", [(0, 0), (15, 0)], final=Qt.Key_Return, tipos=("espiral", "spline"))


A.correr(AR, prueba)
A.guardar_registro("cmds_crear")
print("ERRORES", A.ERRORES)
