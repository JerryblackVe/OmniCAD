"""Lote 28B de la cola de Boceto (carril Pantalla): B-2088, B-2089, B-2090 y B-1688."""
from PySide6.QtCore import QEvent, QPointF, QRectF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication, QToolTip

import test_boceto_rep_pantalla as rep
from test_boceto_rep_pantalla import _boceto, _procesar

app_qt, ventana_del_modulo, ventana = rep.app_qt, rep.ventana_del_modulo, rep.ventana


def test_b2088_con_una_herramienta_puesta_no_pide_elegir_una(ventana):
    lz = _boceto(ventana, "seleccionar")
    estado = ventana.modo_boceto.paleta.estado
    assert estado.text() == "Elegí una herramienta para empezar."
    lz.set_herramienta("linea")
    assert estado.text() == "Todavía no dibujaste nada."
    lz.set_herramienta("seleccionar")
    assert estado.text() == "Elegí una herramienta para empezar."


def test_b2089_el_texto_que_esquiva_la_paleta_queda_en_el_lienzo(ventana):
    ventana.resize(1280, 800)
    lz = _boceto(ventana, "seleccionar")
    _procesar()
    paleta = ventana.modo_boceto.paleta.geometry().translated(-lz.pos())
    x = paleta.left() - 12            # el lado derecho, justo antes de la Paleta: su cota cae debajo de ella
    q = [lz.b.agregar_punto(*lz.a_mm(QPointF(*c))) for c in
         ((x - 200, paleta.bottom() - 20), (x, paleta.bottom() - 20), (x, paleta.top() + 20), (x - 200, paleta.top() + 20))]
    lineas = [lz.b.agregar_linea(q[i], q[(i + 1) % 4]) for i in range(4)]
    cota = lz.b.agregar_cota("distancia", [lineas[1]], "25")
    lz.grab()
    texto = lz._fondos_cotas[cota]
    assert QRectF(lz.rect()).contains(texto), (texto, lz.rect())
    assert not texto.intersects(QRectF(paleta)), (texto, paleta)


def test_b2090_cada_cota_sin_nombre_muestra_su_propio_nombre(ventana, monkeypatch):
    dicho = []
    monkeypatch.setattr(QToolTip, "showText", staticmethod(lambda pos, texto, *a, **k: dicho.append(texto)))
    ids = []

    def preparar(b):
        q = [b.agregar_punto(*c) for c in ((0, 0), (40, 0), (40, 20), (0, 20))]
        lineas = [b.agregar_linea(q[i], q[(i + 1) % 4]) for i in range(4)]
        ids.extend([b.agregar_cota("distancia", [lineas[0]], "40"), b.agregar_cota("distancia", [lineas[1]], "20")])

    lz = _boceto(ventana, "seleccionar", preparar)
    lz.grab()

    def pasar(cid):
        p = QPointF(lz._zonas_cotas[cid].center())
        QApplication.sendEvent(lz, QMouseEvent(QEvent.MouseMove, p, p, Qt.NoButton, Qt.NoButton, Qt.NoModifier))

    for cid in ids:
        pasar(cid)
    assert dicho == ["d1 : 40 mm", "d2 : 20 mm"]
    assert lz._nombre_libre(lz.b.cotas[ids[1]]) == "d2"
    lz.b.cotas[ids[1]].nombre = "d2"                  # al citar la segunda se le queda el nombre que mostraba
    assert lz._nombre_libre(lz.b.cotas[ids[0]]) == "d1"
