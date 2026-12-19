# -*- coding: utf-8 -*-
"""Íconos que muestran el RESULTADO de una herramienta, no su símbolo (P-497, modo simple «Diseño C»), y el «antes» que
usa la tarjeta simple (P-496). Misma grilla 32×32 y misma paleta que `iconos.py`; se registran en `DIBUJOS`.

Qué ícono lleva cada comando (`ANTES` / `DESPUES`) está en `api/nombres_simples.py`: este módulo solo los dibuja y
`iconos.py` lo carga al final, así que nadie más lo importa.
"""
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QLinearGradient, QPainterPath, QPen, QPolygonF

from .iconos import AZUL_ARRIBA, AZUL_BORDE, AZUL_FRENTE, AZUL_LADO, TRAZO
from .iconos_extra import FANTASMA, _azules, _caja_c, _caja_en, _cuadro, _q


def _extruir(p):
    """Un bloque ya con altura."""
    _caja_c(p, 12, 12, 17)


def _antes_extruir(p):
    """El dibujo plano, antes de darle altura."""
    p.setPen(QPen(AZUL_BORDE, TRAZO, Qt.DashLine))
    p.setBrush(FANTASMA[0])
    p.drawPolygon(QPolygonF(_cuadro(_q(16, 9), 0, 0, 13, 13, 0)))


def _jarron(p, relleno=True):
    """Silueta de un sólido de revolución (un jarrón) alrededor del eje vertical x=16."""
    c = QPainterPath()
    c.moveTo(10, 6)
    c.cubicTo(10, 12, 6, 14, 6, 19)
    c.cubicTo(6, 25, 10, 26, 10, 26)
    c.lineTo(22, 26)
    c.cubicTo(22, 26, 26, 25, 26, 19)
    c.cubicTo(26, 14, 22, 12, 22, 6)
    c.closeSubpath()
    g = QLinearGradient(QPointF(6, 0), QPointF(26, 0))
    g.setColorAt(0, AZUL_LADO)
    g.setColorAt(0.35, AZUL_ARRIBA)
    g.setColorAt(1, AZUL_FRENTE)
    p.setPen(QPen(AZUL_BORDE, TRAZO))
    p.setBrush(QBrush(g))
    p.drawPath(c)
    p.setBrush(AZUL_ARRIBA)
    p.drawEllipse(QRectF(10, 3.5, 12, 5))                      # la boca


def _revolucion(p):
    _jarron(p)


def _antes_revolucion(p):
    """El perfil plano y el eje alrededor del que gira."""
    c = QPainterPath()
    c.moveTo(16, 6)
    c.lineTo(22, 6)
    c.cubicTo(22, 12, 26, 14, 26, 19)
    c.cubicTo(26, 25, 22, 26, 22, 26)
    c.lineTo(16, 26)
    c.closeSubpath()
    p.setPen(QPen(AZUL_BORDE, TRAZO))
    p.setBrush(AZUL_ARRIBA)
    p.drawPath(c)
    p.setPen(QPen(AZUL_LADO, 1.2, Qt.DashDotLine))
    p.drawLine(QPointF(16, 3), QPointF(16, 29))


def _combinar(p):
    """Dos piezas ya unidas en una sola (con un escalón, sin raya en el medio)."""
    q = _q(16.9, 15.5)
    _caja_en(p, q, 0, 0, 0, 12, 7, 7, _azules(), AZUL_BORDE)
    _caja_en(p, q, 0, 7, 0, 7, 7, 13, _azules(), AZUL_BORDE)


DIBUJOS_RESULTADO = {"res_extruir": _extruir, "res_antes_extruir": _antes_extruir, "res_revolucion": _revolucion,
                     "res_antes_revolucion": _antes_revolucion, "res_combinar": _combinar}
