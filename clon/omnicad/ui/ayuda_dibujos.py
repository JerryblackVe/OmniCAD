# -*- coding: utf-8 -*-
"""P-462 / UX-13: dibujitos de la ayuda «?» de Mover/copiar, uno por tipo de movimiento (sin texto: se entienden solos).

El cuerpo es una caja gris; su fantasma, de línea fina, muestra de dónde sale; la flecha de acento, hacia dónde va.
"""
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap, QPolygonF

from . import temas

ANCHO, ALTO = 240, 84


def _flecha(p, a, b):
    p.drawLine(a, b)
    d = b - a
    largo = (d.x() ** 2 + d.y() ** 2) ** 0.5 or 1.0
    u = QPointF(d.x() / largo, d.y() / largo)
    n = QPointF(-u.y(), u.x())
    p.setBrush(p.pen().color())
    p.drawPolygon(QPolygonF([b, b - u * 9 + n * 5, b - u * 9 - n * 5]))


def dibujo_movimiento(tipo, dpr=1.0):
    """QPixmap del movimiento `tipo` (libre, traslacion, rotacion, punto_a_punto o punto_a_posicion)."""
    pm = QPixmap(int(ANCHO * dpr), int(ALTO * dpr))
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    texto, acento = QColor(temas.color("texto_inactivo")), QColor(temas.color("acento"))
    cuerpo = QColor(temas.color("texto"))
    fino, grueso = QPen(texto, 1, Qt.DashLine), QPen(acento, 2.2)
    caja = QRectF(24, 28, 40, 28)

    def fantasma(r):
        p.setPen(fino)
        p.setBrush(Qt.NoBrush)
        p.drawRect(r)

    def solido(r):
        p.setPen(QPen(cuerpo, 1.6))
        p.setBrush(QColor(cuerpo.red(), cuerpo.green(), cuerpo.blue(), 50))
        p.drawRect(r)

    if tipo == "rotacion":
        c = QPointF(ANCHO / 2, ALTO / 2)
        base = QRectF(c.x() - 20, c.y() - 14, 40, 28)
        fantasma(base)
        p.save()
        p.translate(c)
        p.rotate(-30)
        p.translate(-c)
        solido(base)
        p.restore()
        p.setPen(grueso)
        p.setBrush(Qt.NoBrush)
        p.drawArc(QRectF(c.x() - 38, c.y() - 38, 76, 76), 20 * 16, 70 * 16)
        p.setBrush(acento)
        p.drawEllipse(c, 3, 3)
    elif tipo in ("punto_a_punto", "punto_a_posicion"):
        a, b = QPointF(64, 42), QPointF(176, 42)
        fantasma(caja)
        solido(QRectF(caja.x() + 112, caja.y(), caja.width(), caja.height()))
        p.setPen(grueso)
        _flecha(p, a, b - QPointF(4, 0))
        p.setBrush(acento)
        p.drawEllipse(a, 3.5, 3.5)
        if tipo == "punto_a_posicion":                      # destino: una cruz en un lugar del espacio
            p.setPen(grueso)
            p.drawLine(b + QPointF(-6, -6), b + QPointF(6, 6))
            p.drawLine(b + QPointF(-6, 6), b + QPointF(6, -6))
        else:
            p.drawEllipse(b, 3.5, 3.5)
    else:                                                   # traslacion y libre: la caja se corre
        fantasma(caja)
        dest = QRectF(caja.x() + 110, caja.y() + (-14 if tipo == "libre" else 0), caja.width(), caja.height())
        solido(dest)
        p.setPen(grueso)
        ini = QPointF(caja.right() + 4, caja.center().y())
        _flecha(p, ini, QPointF(dest.left() - 4, dest.center().y()))
    p.end()
    return pm
