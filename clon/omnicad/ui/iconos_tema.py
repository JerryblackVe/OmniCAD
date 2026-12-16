# -*- coding: utf-8 -*-
"""
Íconos sobre fondos oscuros.

Los íconos de `iconos.py` están dibujados con trazos gris oscuro (#4d4d4d, negro del marcador) pensados para la
cinta clara: sobre un tema oscuro casi no se ven. En vez de tocar el dibujo de cada ícono, acá se envuelve
`iconos.pixmap`: cuando el tema activo es oscuro, los píxeles gris oscuro sin color (ojo, flechas, reproducción,
marcador) pasan al color de texto del tema; los azules, naranjas y verdes quedan como están.

Los íconos son `iconos.IconoVivo`: se dibujan al pedirlos, con el tema de ese momento. Al cambiar de tema solo hay que
vaciar su caché (`instalar` se engancha a `temas.observar`) y repintar: no hace falta reiniciar.
"""
import numpy as np
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap

from . import colores_boceto as cb
from . import iconos, temas

SATURACION_MAX = 28     # un píxel «gris» tiene sus tres canales casi iguales
VALOR_MAX = 150         # y «oscuro» es menos que esto (los grises medios del dibujo se ven bien sobre el oscuro)
_original = None


def tema_oscuro(colores=None):
    """True si el fondo del tema (barras y cinta) es oscuro."""
    return temas.luminancia((colores or temas.activo())["fondo"]) < 0.2


def adaptar(pm, colores=None, *, familias=(), aclarar=True):
    """Copia de `pm` con los píxeles gris oscuro cambiados por el color de texto del tema."""
    img = pm.toImage().convertToFormat(QImage.Format_ARGB32)
    ancho, alto = img.width(), img.height()
    px = np.frombuffer(img.constBits(), np.uint8).reshape(alto, ancho, 4).copy()      # B, G, R, A
    b, g, r = (px[..., i].astype(np.int16) for i in range(3))
    mayor, menor = np.maximum(np.maximum(r, g), b), np.minimum(np.minimum(r, g), b)
    gris_oscuro = (mayor - menor < SATURACION_MAX) & (mayor < VALOR_MAX) & (px[..., 3] > 0)
    if aclarar:
        luz = temas.rgb_f((colores or temas.activo())["texto"])
        px[gris_oscuro, 0], px[gris_oscuro, 1], px[gris_oscuro, 2] = (round(c * 255) for c in reversed(luz))
    for grupo, originales in familias:
        nuevo = np.array(QColor(cb.hex(grupo)).getRgb()[:3])
        for color in originales:
            # Sólo la paleta del dibujo, sin confundirla con el color de un análisis o una pieza.
            mascara = ((abs(r - color.red()) <= 2) & (abs(g - color.green()) <= 2) & (abs(b - color.blue()) <= 2))
            if grupo == "icono_trazo":
                mascara = gris_oscuro
            tono = color.lightness() - originales[0].lightness()
            px[mascara, :3] = np.clip(nuevo[::-1] + tono, 0, 255)
    salida = QPixmap.fromImage(QImage(px.tobytes(), ancho, alto, ancho * 4, QImage.Format_ARGB32).copy())
    salida.setDevicePixelRatio(pm.devicePixelRatio())
    return salida


_forzada = None     # (colores, oscura) con que se adaptan los íconos que se dibujan ahora; None: los del tema


def _familias():
    from . import iconos_extra as extra
    paletas = {
        "icono_azul": (iconos.AZUL_FRENTE, iconos.AZUL_ARRIBA, iconos.AZUL_LADO, iconos.AZUL_BORDE),
        "icono_verde": (iconos.VERDE,), "icono_naranja": (iconos.NARANJA,),
        "icono_violeta": (extra.VIOLETA,), "icono_rojo": (iconos.ROJO, iconos.ROJO_REST),
        "icono_trazo": (iconos.GRIS_OSCURO,),
        "icono_sup": (extra.SUP[1], *extra.SUP[::2], extra.BORDE_SUP),
        "icono_malla": (extra.MALLA[1], *extra.MALLA[::2], extra.BORDE_MALLA),
    }
    return [(g, colores) for g, colores in paletas.items() if cb.propio(g)]


def _pixmap(nombre, tam=32, escala=2):
    pm = _original(nombre, tam, escala)
    colores, oscura = _forzada or (temas.activo(), tema_oscuro())
    familias = () if _forzada else _familias()
    return adaptar(pm, colores, familias=familias, aclarar=oscura) if oscura or familias else pm


def glifo(nombre, lado, tinta):
    """Símbolo de restricción. Sólo la silueta y su tinta, sin heredar el color de la cinta."""
    llave = ("glifo", nombre, lado, tinta)
    if llave not in iconos._PIXMAPS:
        pm = (_original or iconos.pixmap)(nombre, lado, 1)
        p = QPainter(pm)
        p.setCompositionMode(QPainter.CompositionMode_SourceIn)
        p.fillRect(pm.rect(), QColor(tinta))
        p.end()
        iconos._PIXMAPS[llave] = pm
    return iconos._PIXMAPS[llave]


def pixmap_en_paleta(clave, dibujar, lado, colores):
    """El pixmap de `lado` px que arma `dibujar(lado)`, adaptado a la paleta `colores` en vez de a la del tema.
    El Navegador pinta sobre el lienzo, que puede ser claro con un tema oscuro y al revés (B-756): sus filas toman la
    paleta del lienzo y sus íconos tienen que seguirla, o los grises quedan claro sobre claro. Cacheado en la caché de
    íconos (`vaciar_cache` lo borra al cambiar el tema)."""
    global _forzada
    oscura = temas.fila_oscura(colores)
    llave = (clave, lado, "paleta", oscura)
    pm = iconos._PIXMAPS.get(llave)
    if pm is None:
        _forzada = (colores, oscura)
        try:
            pm = iconos._PIXMAPS[llave] = dibujar(lado)
        finally:
            _forzada = None
    return pm


def instalar():
    """Envuelve `iconos.pixmap` (una sola vez) y vacía la caché de íconos cada vez que cambia el tema."""
    global _original
    if _original is None:
        _original = iconos.pixmap
        iconos.pixmap = _pixmap
        temas.observar(iconos.vaciar_cache)
