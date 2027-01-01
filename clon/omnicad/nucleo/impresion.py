# -*- coding: utf-8 -*-
"""Avisos de impresión 3D de las herramientas de Modificar (P-732 a P-734). Sin equivalente en Fusion: son de OmniCAD.
Funciones puras: las usan la tarjeta y la herramienta de agentes."""
from . import geometria as geo

BOQUILLA = 0.4                      # mm, la de fábrica de casi todas
PASADAS = 2                         # el espesor que se ofrece: dos pasadas
CAMA = (256.0, 256.0, 256.0)        # la misma que usa `verify_design` sin `bed`


def _mm(valor):
    return f"{valor:.2f}".rstrip("0").rstrip(".").replace(".", ",")


def aviso_pared(espesor):
    """El aviso de una pared de `espesor` mm que la boquilla no imprime, o None."""
    if not 0 < espesor < BOQUILLA:
        return None
    return f"Pared de {_mm(espesor)} mm: la boquilla de {_mm(BOQUILLA)} no la imprime."


def apoya_en_la_cama(forma, aristas):
    """¿Alguna de las `aristas` de `forma` está entera en lo más bajo de la pieza (apoyada en la cama)?"""
    piso = geo.caja_envolvente(forma)[0][2]
    return any(geo.caja_envolvente(a)[1][2] <= piso + 0.01 for a in aristas)


def resumen_piezas(formas):
    """(cuántas son, medidas de la más grande, si todas entran en la cama acostándolas como convenga)."""
    medidas = [tuple(b - a for a, b in zip(*geo.caja_envolvente(f), strict=True)) for f in formas]
    entran = all(all(m <= c + 1e-6 for m, c in zip(sorted(x), sorted(CAMA), strict=True)) for x in medidas)
    return len(medidas), max(medidas, key=lambda x: x[0] * x[1] * x[2]), entran


def texto_medidas(medidas):
    return " × ".join(_mm(m) for m in medidas) + " mm"
