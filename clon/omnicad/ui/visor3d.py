# -*- coding: utf-8 -*-
"""
Visor 3D interactivo (QOpenGLWidget + PyOpenGL, perfil de compatibilidad).

Navegación como la de Fusion 360 (ver docs/investigacion_boceto_fusion.md):
  - Esquemas de ratón (Preferencias › General): OmniCAD (izquierdo = órbita), Fusion
    (medio = encuadre) y Tinkercad (derecho = órbita). En todos, Mayús + medio orbita, la rueda
    hace zoom hacia el cursor (invertible) y doble clic del medio ajusta la vista.
  - Órbita libre (gira sobre los ejes de la pantalla y puede inclinar la vista) o restringida
    (plato giratorio sobre el eje Z del mundo, la vista nunca se inclina).
  - Modos de la barra de navegación con el botón izquierdo: órbita, encuadre, zoom, ventana de zoom
    y "Mirar a" (clic en una cara o un plano). Esc sale del modo.
  - Cámara perspectiva, ortográfica o perspectiva con caras ortográficas (ortográfica solo al mirar
    de frente a una cara o a un plano).
  - Elección de planos de origen, planos de construcción y caras planas con el ratón
    ("Crear boceto" y "Mirar a").
Dibujo: 6 estilos visuales, fondo sólido, entornos de luz y efectos (plano del suelo, sombra y
reflejo en el suelo, anti-aliasing), visibilidad del origen y de los planos de construcción,
rejilla del diseño o del boceto activo, sombreado azul de perfiles y "Corte" por el plano del boceto.
Eje Z hacia arriba (como la opción "Z hacia arriba" de Fusion; práctico para impresión 3D).
"""
import base64
import ctypes
import io
import json
import logging
import math
import os
import tempfile
import threading
import time
import weakref
from contextvars import ContextVar
from functools import partial

import numpy as np
from OpenGL import GL
from PySide6.QtCore import QBuffer, QByteArray, QEvent, QIODevice, QPointF, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPen
from PySide6.QtOpenGLWidgets import QOpenGLWidget
from PySide6.QtWidgets import QApplication, QToolTip, QWidget

from .. import nativo
from ..nucleo import aislado
from ..nucleo import geometria as geo
from ..nucleo import holgura_rosca
from ..nucleo import referencias as refs
from ..nucleo.malla import caja_columnas
from ..nucleo.render_estilos import bordes_rayado, paso_rayado, rayado_diagonal
from ..nucleo.render_cpu import ACERO, COLOR_MALLA, COLOR_SUPERFICIE, ENTORNOS, es_malla  # noqa: F401 — se re-exportan
from ..nucleo.render_cpu import (DEFLEXION_MAX, DEFLEXION_MIN, FACTOR_DETALLE_AUTO,  # noqa: F401 — se re-exportan
                                deflexion_automatica)
from ..timeline.analisis_vista import cortes_de_cuerpo
from . import colores_boceto, estilo_asas, formato, temas

log = logging.getLogger("omnicad")


# bytes desde los que decodificar en el hilo de la ventana puede notarse (B-2365): una foto de 24 Mpx entra en 1 MB
IMAGEN_GRANDE = 512 << 10


LADO_TEXTURA = 4096          # lado máximo de la textura de una imagen (64 MB); la imagen guardada no cambia (B-2381)
_PIXELES_AL_VUELO = 4_000_000     # desde acá se decodifica en otro hilo aunque pese poco (un PNG liso enorme)
AVISO_IMAGEN = "No se puede mostrar una imagen: muy grande o dañada."


def _medidas(imagen_b64):
    """(ancho, alto) leyendo solo la cabecera; None si no entra en el primer tramo o Pillow no la abre, y () si pasa el
    tope de píxeles de Pillow (178 millones): decodificarla pediría gigas de memoria."""
    from PIL import Image
    try:
        with Image.open(io.BytesIO(base64.b64decode(imagen_b64[:1 << 18]))) as img:
            return img.size
    except Image.DecompressionBombError:
        return ()
    except Exception:
        return None


def _pixeles_textura(imagen_b64, lado=LADO_TEXTURA):
    """(ancho, alto, RGBA con la fila de abajo primero), de lado `lado` como mucho, con Pillow, que suelta el GIL (Qt
    no): apto para otro hilo."""
    from PIL import Image
    paso = 4 << 20      # por partes: `b64decode` no suelta el GIL (múltiplo de 4, cada parte se decodifica sola)
    datos = b"".join(base64.b64decode(imagen_b64[i:i + paso]) for i in range(0, len(imagen_b64), paso))
    with Image.open(io.BytesIO(datos)) as img:
        escala = min(1.0, lado / max(img.size))
        destino = (max(1, round(img.width * escala)), max(1, round(img.height * escala)))
        if escala < 1:
            img.draft(img.mode, destino)        # JPG: no decodifica los píxeles que se van a tirar
        if img.mode.startswith("I"):            # 16 bits
            img = img.convert("I").point(lambda i: i * (1 / 256)).convert("L")
        elif img.mode not in ("L", "RGB", "RGBA"):
            img = img.convert("RGB" if img.mode == "CMYK" else "RGBA")
        if img.size != destino:                 # se achica antes de sumar el canal alfa: menos memoria
            img = img.resize(destino, Image.Resampling.BILINEAR, reducing_gap=2.0)
        img = img.convert("RGBA").transpose(Image.Transpose.FLIP_TOP_BOTTOM)
        return img.width, img.height, img.tobytes()


def _pixeles_qt(imagen_b64, lado):
    """Como `_pixeles_textura`, con Qt, en el hilo de la ventana; None si no la puede leer (Qt corta en 256 MB)."""
    from PySide6.QtGui import QImage
    img = QImage.fromData(base64.b64decode(imagen_b64))
    if img.isNull():
        return None
    if max(img.width(), img.height()) > lado:
        img = img.scaled(lado, lado, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    img = img.convertToFormat(QImage.Format_RGBA8888).mirrored(False, True)
    return img.width(), img.height(), bytes(img.constBits())[: img.width() * img.height() * 4]


class BandaSeleccion(QWidget):
    """Rectángulo de la ventana de selección, con los colores de Fusion: de izquierda a derecha naranja con
    borde (elige lo que queda adentro); de derecha a izquierda amarillo (elige lo que toca)."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.cruce = False
        self.zoom = False
        self.hide()

    def paintEvent(self, _e):
        p = QPainter(self)
        if self.zoom:
            relleno = QColor(colores_boceto.hex("ventana_relleno"))
            relleno.setAlpha(50)
            p.fillRect(self.rect(), relleno)
            p.setPen(QPen(QColor(colores_boceto.hex("ventana_borde")), 1))
        elif self.cruce:
            relleno = QColor(colores_boceto.hex("ventana_cruce"))
            relleno.setAlpha(colores_boceto.alfa("ventana_cruce"))
            p.fillRect(self.rect(), relleno)
            p.setPen(Qt.NoPen)
        else:
            relleno = QColor(colores_boceto.hex("ventana_relleno"))
            relleno.setAlpha(colores_boceto.alfa("ventana_relleno"))
            p.fillRect(self.rect(), relleno)
            p.setPen(QPen(QColor(colores_boceto.hex("ventana_borde")), 1))
        p.drawRect(self.rect().adjusted(0, 0, -1, -1))


class EtiquetasPlanos(QWidget):
    """Nombres de los planos sobre el lienzo (Visibilidad del objeto › Nombres de planos). No toma el mouse."""

    def __init__(self, visor):
        super().__init__(visor)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.visor, self.etiquetas = visor, []
        self.hide()

    def actualizar(self):
        """Lo llama cada cuadro del visor: solo repinta si cambió algo."""
        etiquetas = [(t, self.visor.proyectar(p)) for t, p in self.visor.etiquetas_planos()]
        etiquetas = [(t, (round(q.x()), round(q.y()))) for t, q in etiquetas if q is not None]
        if etiquetas != self.etiquetas:
            self.etiquetas = etiquetas
            self.setGeometry(self.visor.rect())
            self.setVisible(bool(etiquetas))
            self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setFont(temas.letra("vista"))
        p.setPen(QColor(colores_boceto.hex("texto_vista", self.visor.config.fondo_oscuro())))
        for texto, (x, y) in self.etiquetas:
            p.drawText(x + 4, y - 4, texto)


class ReglaEscala(QWidget):
    """P-476: barra con un largo redondo («10 mm») que sigue al zoom. Solo en vista ortográfica: en perspectiva la
    escala cambia con la profundidad y una regla mentiría. No toma el mouse.
    B-1912: el largo es redondo en la unidad del documento («0.5 in»), como el paso de la rejilla."""

    ANCHO_IDEAL, ALTO, MARGEN, ENCIMA_COMENTARIOS = 110, 22, 14, 36      # abajo a la izquierda, sobre la barra COMENTARIOS

    def __init__(self, visor):
        super().__init__(visor)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.visor, self.mm, self.px, self._texto = visor, 0.0, 0, ""
        self.hide()

    def actualizar(self):
        """Lo llama cada cuadro del visor: solo repinta si cambió el largo o el ancho de la barra."""
        v = self.visor
        mm = px = 0
        if v.ortografica:
            u = 1.0 / formato.longitud(1.0)     # mm por unidad del documento
            mm = paso_lindo(self.ANCHO_IDEAL / v.px_por_mm() / u) * u
            px = round(mm * v.px_por_mm())
        if (mm, px, self.texto(mm)) != (self.mm, self.px, self._texto):     # mm→cm: mismo largo, otro rótulo
            self.mm, self.px, self._texto = mm, px, self.texto(mm)
            self.update()
        medidas = QFontMetrics(temas.letra("vista"))
        alto = max(self.ALTO, medidas.height() + 11)
        ancho = max(px, 40, medidas.horizontalAdvance(self.texto())) + 24 if px else 0
        self.setGeometry(self.MARGEN, v.height() - alto - self.MARGEN - self.ENCIMA_COMENTARIOS, ancho, alto)
        self.setVisible(bool(px))

    def texto(self, mm=None):
        return f"{formato.longitud(self.mm if mm is None else mm):g} {formato.sufijo()}"

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setFont(temas.letra("vista"))
        color = QColor(colores_boceto.hex("texto_vista", self.visor.config.fondo_oscuro()))
        p.setPen(QPen(color, 2))
        y = self.height() - 4
        p.drawLine(1, y, self.px, y)
        p.drawLine(1, y - 5, 1, y)
        p.drawLine(self.px, y - 5, self.px, y)
        p.setPen(color)
        p.drawText(1, 0, self.width(), y - 6, Qt.AlignLeft | Qt.AlignBottom, self.texto())


PALETA = [(0.62, 0.68, 0.76), (0.80, 0.62, 0.45), (0.55, 0.75, 0.58), (0.75, 0.58, 0.78),
          (0.85, 0.80, 0.50), (0.55, 0.72, 0.82)]
VISTAS = {"frente": (-90.0, 0.0), "atras": (90.0, 0.0), "derecha": (0.0, 0.0), "izquierda": (180.0, 0.0),
          "arriba": (-90.0, 89.9), "abajo": (-90.0, -89.9), "iso": (-45.0, 35.264)}
VISTAS_CARAS = {"frente", "atras", "derecha", "izquierda", "arriba", "abajo"}
ESTILOS = {"sombreado": "Sombreado", "sombreado_ocultas": "Sombreado con aristas ocultas",
           "sombreado_aristas": "Sombreado con solo aristas visibles", "alambrico": "Estructura alámbrica",
           "alambrico_ocultas": "Representación alámbrica con aristas ocultas",
           "alambrico_visibles": "Estructura alámbrica solo con aristas visibles"}
def _entorno_tema():
    """El entorno «Tema»: el fondo de la vista 3D del tema ACTIVO (ui/temas.py)."""
    c = temas.activo()
    return ("Tema (por defecto)", temas.rgb_f(c["visor_arriba"]), temas.rgb_f(c["visor_abajo"]), 0.26)


# Los entornos viven en nucleo/render_cpu.py (sin Qt); este actualiza el «tema» al cambiar de tema.
ENTORNOS["tema"] = _entorno_tema()
temas.observar(lambda: ENTORNOS.__setitem__("tema", _entorno_tema()))      # al cambiar de tema, cambia el fondo
# Con el tema oscuro Fusion ilumina con el entorno: los cuerpos se ven gris medio, con poco contraste entre
# caras y brillos marcados en las curvas (medido en el video: arriba #666, costados #393939–#5f5f5f).
# Ambiente RGB, tinte de la luz directa, fuerza del reflejo y dureza del brillo del material por defecto.
LUZ_VISOR_DEFECTO = ((0.30, 0.30, 0.30 * 1.04), (1.0, 1.0, 1.0), 1.0, 48.0)
LUZ_ENTORNO = {
    "tema": ((0.11, 0.11, 0.11 * 1.04), (1.0, 1.0, 1.0), 1.0, 20.0),
    "luz_suave": ((0.62, 0.62, 0.62), (1.0, 1.0, 1.0), 0.24, 16.0),
    "luz_calida": ((0.39, 0.33, 0.27), (1.0, 0.86, 0.70), 0.85, 38.0),
    "luz_fria": ((0.28, 0.34, 0.40), (0.73, 0.87, 1.0), 0.85, 38.0),
    "brillos_marcados": ((0.15, 0.15, 0.15), (1.0, 1.0, 1.0), 1.9, 65.0),
    "estudio_neutro": ((0.40, 0.40, 0.40), (1.0, 1.0, 1.0), 1.0, 36.0),
    "campo": ((0.30, 0.40, 0.29), (0.90, 0.96, 1.0), 0.55, 26.0),
    "plaza": ((0.40, 0.35, 0.29), (0.95, 0.98, 1.0), 1.18, 52.0),
}


def _material_aspecto(color, acabado):
    """Parámetros de dibujo por aspecto, preparados al cambiar la escena, no en cada cuadro."""
    if not acabado or color is None:
        return None
    metal = min(1.0, max(0.0, float(acabado.get("metalico", 0.0))))
    pulido = 1 - min(1.0, max(0.0, float(acabado.get("rugosidad", 0.4))))
    difuso = tuple(c * (1 - metal * (0.43 - 0.18 * pulido)) for c in color)
    especular = tuple((0.54 * (1 - metal) + math.sqrt(max(0, c)) * metal) * (0.035 + 0.965 * pulido) for c in color)
    return difuso, (6 + 54 * pulido**2, (*especular, 1.0)), metal * (0.28 + 0.72 * pulido)


# Luces del visor (Preferencias › Gráficos): (dirección hacia la luz en el marco de la cámara, factor difuso, factor
# especular). «una» es la de siempre; «tres» es la iluminación de tres puntos: principal, relleno del lado opuesto y
# contorno desde arriba y atrás (marca el borde superior de las piezas).
LUCES_VISOR = {
    "una": (((0.3, 0.6, 1.0), 1.0, 1.0),),
    "tres": (((0.55, 0.60, 0.90), 0.80, 1.0), ((-0.90, -0.10, 0.45), 0.40, 0.30), ((0.0, 0.70, -0.50), 0.60, 0.60)),
}
COLOR_EJE = ((0.86, 0.26, 0.26), (0.32, 0.72, 0.32), (0.30, 0.45, 0.95))
NARANJA_PLANO = (0.95, 0.66, 0.30)


def _color_eje(i):
    grupo = "vista_" + "xyz"[i]
    return colores_boceto.rgb(grupo) if colores_boceto.propio(grupo) else COLOR_EJE[i]


def _color_plano():
    return colores_boceto.rgb("plano") if colores_boceto.propio("plano") else NARANJA_PLANO


# B-775: Fusion acerca 1,111× (= 1/0,9) por muesca, fijo y sin aceleración (E11, mouse real: 3 muescas → 1,37×, 10 → 2,87×).
ZOOM_MUESCA = 1 / 0.9
PX_PLANO_VACIO = 140     # B-2396: lado en pantalla de los planos de origen en un diseño vacío
# El zoom arrastrando no cambia: 0,88 cada 30 px, expresado en muescas de ZOOM_MUESCA.
PX_ZOOM_ARRASTRE = 30 * math.log(ZOOM_MUESCA) / math.log(1 / 0.88)


# B-764: la rejilla del diseño es finita como la de Fusion: medio lado mínimo en mm y cuántas veces el tamaño del modelo.
REJILLA_MEDIO_LADO_MIN = 100.0
REJILLA_ALFA_3D = 0.75           # P-470: líneas mayores de la rejilla del diseño, más tenues que las del boceto (0,9)
REJILLA_POR_MODELO = 3.0
_REJILLA_RASANTE = 0.3
_PLANOS_REJILLA = {nombre: geo.Plano(nombre) for nombre in ("XY", "XZ", "YZ")}
# Etiqueta del valor de una cota guía (Medir): va sobre la vista 3D, así que lleva fondo y texto propios (se lee
# igual con cualquier tema y cualquier fondo del visor). Colores en colores_boceto "etiqueta_*".
def qss_etiqueta():
    """El QSS del rótulo de medida sobre el visor, con los colores elegidos en Preferencias."""
    fondo = QColor(colores_boceto.hex("etiqueta_fondo"))
    return (f"QLabel#etiqueta_cota {{ background: rgba({fondo.red()}, {fondo.green()}, {fondo.blue()}, "
            f"{colores_boceto.alfa('etiqueta_fondo')}); color: {colores_boceto.hex('etiqueta_texto')}; "
            f"padding: 2px 6px; border: 1px solid {colores_boceto.hex('etiqueta_borde')}; border-radius: 3px; }}")
TOL_PX_ARISTA, TOL_PX_VERTICE = 9.0, 11.0     # zonas de agarre generosas (antes 7 y 9)
ESCALA_EXTENDIDO = 2.5                        # Redimensionar › Extendido: cuánto más grande que el cuadro de la vista
# Filtros de selección que entiende `elegir_entidad` (los diálogos de comando piden uno o varios).
FILTROS = ("cara", "cara_plana", "arista", "arista_lineal", "arista_circular", "vertice", "cuerpo", "perfil",
           "curva_boceto", "punto_boceto", "boceto", "plano", "eje", "punto", "forzado", "centro_masa",
           "punto_cara", "sin_construccion", "solo_cilindros")


def es_curva_construccion(boceto, cid):
    if cid in boceto.curvas:
        return boceto.curvas[cid].construccion
    return boceto.geo3d.get("curvas", {}).get(cid, {}).get("construccion", False)


def _normalizar(v):
    n = np.linalg.norm(v)
    return v / n if n else v


def perspectiva(fov, aspecto, cerca, lejos):
    f = 1.0 / math.tan(math.radians(fov) / 2)
    m = np.zeros((4, 4))
    m[0, 0], m[1, 1] = f / aspecto, f
    m[2, 2] = (lejos + cerca) / (cerca - lejos)
    m[2, 3] = 2 * lejos * cerca / (cerca - lejos)
    m[3, 2] = -1
    return m


def ortografica(medio_ancho, medio_alto, cerca, lejos):
    m = np.identity(4)
    m[0, 0], m[1, 1] = 1 / medio_ancho, 1 / medio_alto
    m[2, 2] = -2 / (lejos - cerca)
    m[2, 3] = -(lejos + cerca) / (lejos - cerca)
    return m


def rotacion(eje, angulo):
    """Matriz de rotación (Rodrigues) alrededor de un eje unitario, ángulo en radianes."""
    x, y, z = _normalizar(np.asarray(eje, float))
    c, s = math.cos(angulo), math.sin(angulo)
    k = np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])
    return np.identity(3) + s * k + (1 - c) * (k @ k)


def paso_lindo(bruto):
    """Primer paso 1-2-5 × 10^k mayor o igual que `bruto`."""
    e = 10 ** math.floor(math.log10(max(bruto, 1e-9)))
    for m in (1, 2, 5, 10):
        if m * e >= bruto:
            return m * e
    return 10 * e


def rayo_triangulos(origen, direccion, tris):
    """Möller–Trumbore vectorizado: distancia t a cada triángulo (inf si no lo toca)."""
    v0, e1, e2 = tris[:, 0], tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0]
    p = np.cross(direccion, e2)
    det = np.einsum("ij,ij->i", e1, p)
    ok = np.abs(det) > 1e-12
    inv = 1.0 / np.where(ok, det, 1.0)
    tv = origen - v0
    u = np.einsum("ij,ij->i", tv, p) * inv
    q = np.cross(tv, e1)
    v = (q @ direccion) * inv
    t = np.einsum("ij,ij->i", e2, q) * inv
    toca = ok & (u >= -1e-9) & (v >= -1e-9) & (u + v <= 1 + 1e-9) & (t > 1e-9)
    return np.where(toca, t, np.inf)


# Claves de `_pick` hechas con el id de la forma de un cuerpo: ("bvh", id), ("caja", id), ("caja_tris", id), ("mapa", id, tipo).
# Sobreviven a `set_modelo` mientras el cuerpo siga vivo (REN-07: antes solo sobrevivían las claves que eran un id suelto).
_PICK_DE_FORMA = ("bvh", "caja", "caja_tris", "filete", "mapa")


def _forma_de_clave(clave):
    return clave[1] if isinstance(clave, tuple) and clave[0] in _PICK_DE_FORMA else clave


def primer_rayo_triangulos(origen, direccion, tris, cache, clave):
    """(t, i) del primer triángulo que corta el rayo, o (inf, −1): el mínimo y el argmin de `rayo_triangulos`. Con el
    módulo Rust usa un BVH que queda en `cache[clave]` (el dueño de `cache` lo tira cuando cambian los triángulos)."""
    rs = nativo.disponible()
    if hasattr(rs, "Bvh"):                            # un .pyd viejo no la trae: rige numpy
        bvh = cache.get(clave)
        if bvh is None:
            bvh = cache[clave] = rs.Bvh(np.ascontiguousarray(tris, float))
        t, i = bvh.primer_choque(np.reshape(origen, (1, 3)), np.reshape(direccion, (1, 3)), 1e-9, 1e-12, 0.0)
        return float(t[0]), int(i[0])
    ts = rayo_triangulos(origen, direccion, np.asarray(tris, float))
    i = int(np.argmin(ts))
    return (float(ts[i]), i) if np.isfinite(ts[i]) else (math.inf, -1)


def rayo_caja(origen, direccion, minimo, maximo):
    """Distancia a la que el rayo entra en la caja [minimo, maximo] (inf si no la toca). Sirve para descartar un
    cuerpo entero sin probar sus triángulos (el rayo contra todos costaba 49 ms con 400 k triángulos)."""
    holgura = 1e-6 * (1.0 + float(np.max(np.abs(maximo - minimo))))
    with np.errstate(divide="ignore", invalid="ignore"):
        t1 = (np.asarray(minimo, float) - holgura - origen) / direccion
        t2 = (np.asarray(maximo, float) + holgura - origen) / direccion
    lo, hi = np.fmin(t1, t2), np.fmax(t1, t2)    # fmin/fmax ignoran el NaN de un eje paralelo con 0/0
    entra, sale = float(np.nanmax(lo)), float(np.nanmin(hi))
    return max(entra, 0.0) if sale >= max(entra, 0.0) else np.inf


def _malla_hecha_valida(preparada):
    """(vértices, normales, aristas) hechos en el proceso aparte o en una previa, con las formas que espera el visor."""
    try:
        v, n, seg = preparada
        return np.shape(v)[1:] == (3,) and np.shape(n) == np.shape(v) and np.shape(seg)[1:] == (3,)
    except (TypeError, ValueError):
        return False


MALLA_CARA_S, MALLAS_GUARDADAS = 0.05, 8       # B-1610: qué mallas vale la pena guardar por huella, y cuántas


def teselar_cuerpo(forma, deflexion, angular=0.3, rehacer=True, *, _previa=False):
    """(vǸrtices, normales) de triǭngulos sueltos para dibujar un cuerpo B-rep o de malla."""
    from ..nucleo import render_cpu as rc
    if rc.es_malla(forma):
        v = np.asarray(forma.vertices, float)[np.asarray(forma.caras, int)]
        n = np.cross(v[:, 1] - v[:, 0], v[:, 2] - v[:, 0])
        largo = np.linalg.norm(n, axis=1, keepdims=True)
        n = n / np.where(largo == 0, 1.0, largo)
        return v.reshape(-1, 3).astype(np.float32), np.repeat(n, 3, axis=0).astype(np.float32)
    if _previa:
        return rc._malla_arrastre(forma, deflexion, angular)
    # Normales exactas en cada nodo: las promediadas dejaban franjas en las caras B-spline (B-13)
    # rehacer=False reusa la malla de las caras que no cambiaron (las de un cuerpo unido comparten forma con el de antes)
    return rc.malla_suave(forma, deflexion, angular, rehacer=rehacer)


# Detalle «Automático»: la deflexión sigue al tamaño de cada pieza (diagonal de su caja × factor), entre estos topes.
# Orden en que «Dinámico» apaga cosas al navegar (Fusion: «reduced or toggled off in priority order»).
DEGRADACION = (("reflejo",), ("suelo", "sombra_suelo"), ("aa",))


# Detalle a la distancia (paso 4 de rendimiento): una pieza que se ve chica se dibuja con una malla más gruesa.
# Por nivel: (factor de la deflexión, factor del ángulo, diámetro máximo en pantalla en px). El error de una malla es
# a lo sumo su deflexión: el nivel vale solo si esa deflexión en pantalla queda bajo ERROR_LOD_PX (no se nota).
NIVELES_LOD = ((4.0, 2.0, 96.0), (16.0, 4.0, 24.0))
ERROR_LOD_PX, ANGULO_LOD_MAX = 0.5, 1.0
TOPE_LOD_S = 300.0                 # B-335: plazo del proceso aparte que calcula las mallas gruesas


def _mallas_lod_aparte(pedidos, mallas):
    """En un hilo: las mallas gruesas de `pedidos` [(clave, forma, deflexión, ángulo)], hechas en un proceso aparte; deja
    `v<i>` y `n<i>` en `mallas`. El BREP va binario y de a una pieza: el texto de una pieza de 1900 caras retenía el GIL
    0,5 s. Si algo falla no deja nada y se sigue viendo la fina."""
    from ..nucleo import intercambio
    try:
        with tempfile.TemporaryDirectory(prefix="omnicad_lod_", ignore_cleanup_errors=True) as tmp:
            for i, (_clave, forma, _d, _a) in enumerate(pedidos):
                intercambio.escribir_brep_binario(forma, os.path.join(tmp, f"{i}.bin"))
            aislado._correr("mallas_lod", TOPE_LOD_S, {"carpeta": tmp, "pedidos": [p[2:] for p in pedidos],
                                                       "_cwd": os.getcwd()})
            with np.load(os.path.join(tmp, "lod.npz")) as z:
                mallas.update((k, z[k]) for k in z.files)
    except Exception:  # noqa: BLE001 — vía rápida: si falla, la fina (B-453)
        mallas.clear()


def nivel_lod(diametro_px, deflexion_px):
    """Nivel de detalle (0 = la malla de siempre) de piezas que en pantalla miden `diametro_px` y cuya malla fina
    tiene una deflexión de `deflexion_px`. Acepta números o arrays (una pieza por elemento)."""
    d, e = np.asarray(diametro_px, float), np.asarray(deflexion_px, float)
    nivel = np.zeros(d.shape, int)
    for k, (f_defl, _f_ang, max_px) in enumerate(NIVELES_LOD, 1):   # cada nivel pide más que el anterior
        nivel = np.where((d <= max_px) & (e * f_defl <= ERROR_LOD_PX), k, nivel)
    return nivel


def tramos_desvanecidos(extremos, centro_uv, radio, k=16):
    """Parte cada línea uv (Lx2x2: dos extremos) en `k` tramos para GL_LINES y da el factor de opacidad de cada vértice:
    1 cerca de `centro_uv` y 0 a `radio`, para que la rejilla se apague antes del horizonte en vez de cortarse (B-764)."""
    t = np.linspace(0.0, 1.0, k + 1)[None, :, None]
    p = extremos[:, :1] + (extremos[:, 1:] - extremos[:, :1]) * t           # L x (k+1) x 2
    pares = np.stack([p[:, :-1], p[:, 1:]], axis=2).reshape(-1, 2)        # (L·k·2) x 2
    r = np.hypot(pares[:, 0] - centro_uv[0], pares[:, 1] - centro_uv[1]) / radio
    return pares, np.clip((1.0 - r) / 0.4, 0.0, 1.0)


_grilla_en_dibujo = ContextVar("grilla_en_dibujo", default=None)


def lineas_rejilla(plano, paso, centro_uv, rgb, oscuro, n=40, cada=5, limite=None):
    """(vértices, colores RGBA) float32 para GL_LINES de la rejilla: hasta 2n+1 líneas por eje alrededor de `centro_uv`,
    más marcadas cada `cada` (las subdivisiones de la rejilla), que se desvanecen hacia el borde. Con `limite` la rejilla
    es finita como la de Fusion: solo |u|, |v| ≤ limite (medido desde el origen del plano)."""
    cu, cv = centro_uv
    ext = paso * n
    i = np.arange(-n, n + 1)
    u, v = cu + i * paso, cv + i * paso
    u0, u1, v0, v1 = cu - ext, cu + ext, cv - ext, cv + ext
    if limite is not None:
        tol = paso * 1e-6
        u, v = u[np.abs(u) <= limite + tol], v[np.abs(v) <= limite + tol]
        u0, u1, v0, v1 = max(u0, -limite), min(u1, limite), max(v0, -limite), min(v1, limite)
    if not len(u) or not len(v) or u0 >= u1 or v0 >= v1:
        return np.zeros((0, 3), np.float32), np.zeros((0, 4), np.float32)
    extremos = np.concatenate([np.stack([np.stack([u, np.full_like(u, v0)], 1), np.stack([u, np.full_like(u, v1)], 1)], 1),
                               np.stack([np.stack([np.full_like(v, u0), v], 1), np.stack([np.full_like(v, u1), v], 1)], 1)])
    mayor = np.concatenate([np.round(u / paso).astype(int) % cada == 0, np.round(v / paso).astype(int) % cada == 0])
    if estilo := _grilla_en_dibujo.get():
        rgb, oscuro, alfa_mayor = estilo      # P-470: 3D tenue, boceto marcado
        alfa = np.where(mayor, alfa_mayor, 0.16 if oscuro else 0.22)
    else:
        alfa = np.where(mayor, 0.40, 0.16) if oscuro else np.where(mayor, 0.45, 0.22)
    k = 16
    uv, desvanecer = tramos_desvanecidos(extremos, centro_uv, ext, k)
    vertices = plano.origen + np.outer(uv[:, 0], plano.u) + np.outer(uv[:, 1], plano.v)
    colores = np.empty((len(uv), 4))
    colores[:, :3] = rgb
    colores[:, 3] = np.repeat(alfa, 2 * k) * desvanecer
    return vertices.astype(np.float32), colores.astype(np.float32)


def _caja_hecha(m):
    """(mín, máx) que `datos_cuerpo` dejó en la malla `m` del visor, o None si no hay o ya no es la de sus vértices."""
    caja = m.get("caja")
    return caja[1:] if caja is not None and caja[0] is m["v"] else None


def _datos_movidos(forma, t, datos):
    """Datos de dibujo de `forma` a partir de los de otro cuerpo con la misma geometría movida por la gp_Trsf `t`: su
    malla, sus aristas y su caja movidas, sin teselar de nuevo (B-425: un patrón de 5000 copias teselaba 5000 veces)."""
    m = np.array([[t.Value(i, j) for j in range(1, 5)] for i in range(1, 4)])
    r, d = m[:, :3], m[:, 3]
    _forma, v, n, seg, centro, radio, defl = datos[:7]
    return (forma, (v @ r.T + d).astype(np.float32), (n @ r.T).astype(np.float32), (seg @ r.T + d).astype(np.float32),
            r @ centro + d, radio, defl)


def aristas_cuerpo(forma):
    if es_malla(forma):
        caras = np.asarray(forma.caras, int)
        if len(caras) > 30000:
            return np.zeros((0, 3), np.float32)
        v = np.asarray(forma.vertices, float)
        pares = np.sort(np.concatenate([caras[:, [0, 1]], caras[:, [1, 2]], caras[:, [2, 0]]]), axis=1)
        pares = np.unique(pares, axis=0)
        return v[pares].reshape(-1, 3).astype(np.float32)
    return _segmentos(geo.polilineas_aristas(forma, finas=True))


def _segmentos(polilineas):
    """Polilíneas → pares de vértices para GL_LINES."""
    pares = [np.repeat(p, 2, axis=0)[1:-1] for p in polilineas if len(p) >= 2]
    return np.concatenate(pares).astype(np.float32) if pares else np.zeros((0, 3), np.float32)


def contorno_de_triangulos(tris, angulo=30.0):
    """Pares de puntos (GL_LINES) del contorno de una malla de triángulos: las aristas de un solo triángulo y las que
    unen dos con un quiebre de más de `angulo` grados. Sirve para resaltar sin tapar el color de lo elegido."""
    v = np.asarray(tris, float).reshape(-1, 3, 3)
    if not len(v):
        return np.zeros((0, 3), np.float32)
    a, b, n, sueltas, pares, t1, t2 = _aristas_soldadas(v)
    quiebre = np.einsum("ij,ij->i", n[t1], n[t2]) < math.cos(math.radians(angulo))
    return _pares_de_puntos(a, b, np.concatenate([sueltas, pares[quiebre]]))


def silueta_de_triangulos(aristas, centros, hacia):
    """Pares de puntos (GL_LINES) de la silueta de una malla vista desde `hacia` (la dirección al ojo: un vector, o uno
    por triángulo con perspectiva): las aristas sueltas y las que separan una cara que mira al ojo de una que no."""
    a, b, n, sueltas, pares, t1, t2 = aristas
    frente = np.einsum("ij,ij->i", n, np.broadcast_to(hacia, n.shape)) > 0
    return _pares_de_puntos(a, b, np.concatenate([sueltas, pares[frente[t1] != frente[t2]]]))


def _pares_de_puntos(a, b, elegidas):
    seg = np.empty((2 * len(elegidas), 3), np.float32)
    seg[0::2], seg[1::2] = a[elegidas], b[elegidas]
    return seg


def _aristas_soldadas(v):
    """De una sopa de triángulos Nx3x3, soldando los vértices que coinciden: (extremos a y b de cada media arista,
    normales, medias aristas sueltas, medias aristas compartidas y los dos triángulos t1 y t2 de cada una)."""
    p = v.reshape(-1, 3)
    paso = max(0.01, float(np.ptp(p, axis=0).max()) / (1 << 20))      # suelda al centésimo de mm (más grueso si es enorme)
    q = np.round((p - p.min(axis=0)) / paso).astype(np.int64)
    _u, primero_p, ind = np.unique((q[:, 0] << 42) | (q[:, 1] << 21) | q[:, 2], return_index=True, return_inverse=True)
    puntos, ind = p[primero_p], ind.reshape(-1, 3)                    # un número por punto: mucho más rápido que filas
    n = np.cross(v[:, 1] - v[:, 0], v[:, 2] - v[:, 0])
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
    a, b = ind.ravel(), np.roll(ind, -1, axis=1).ravel()           # las 3 aristas de cada triángulo
    clave = np.minimum(a, b).astype(np.int64) * len(puntos) + np.maximum(a, b)
    orden = np.argsort(clave, kind="stable")
    _unicas, primero, cuenta = np.unique(clave[orden], return_index=True, return_counts=True)
    dos = primero[cuenta == 2]
    return (puntos[a], puntos[b], n, orden[primero[cuenta != 2]], orden[dos], orden[dos] // 3, orden[dos + 1] // 3)


def _muestrear_basico(prim, pasos_circulo=72):
    """Puntos (u, v) de una línea, círculo o arco del boceto."""
    if prim[0] == "linea":
        return [prim[2], prim[3]]
    if prim[0] not in ("circulo", "arco"):
        return []
    (cu, cv), r = prim[2], prim[3]
    a0, a1 = (0.0, 2 * math.pi) if prim[0] == "circulo" else (prim[4], prim[5])
    while a1 <= a0:
        a1 += 2 * math.pi
    n = max(8, int(pasos_circulo * (a1 - a0) / (2 * math.pi)))
    return [(cu + r * math.cos(a), cv + r * math.sin(a)) for a in np.linspace(a0, a1, n + 1)]


_MUESTRAS = {}           # B-891: primitiva → sus puntos; Terminar boceto ya no vuelve a muestrear 1360 splines (2 × 170 ms)
MUESTRAS_TOPE = 5_000          # una spline son ~240 puntos (~27 KB): 5000 curvas ≈ 135 MB como mucho


def muestrear_primitiva(prim):
    """Puntos (u, v) de cualquier primitiva de `Boceto.geometria()` (las nuevas las muestrea el boceto)."""
    try:
        return _MUESTRAS[prim]
    except KeyError:
        pass
    except TypeError:                   # vía rápida: una primitiva que no se puede usar de clave, el camino de siempre
        return _muestrear(prim)
    if len(_MUESTRAS) >= MUESTRAS_TOPE:
        _MUESTRAS.clear()
    uv = _MUESTRAS[prim] = tuple(_muestrear(prim))
    return uv


def _muestrear(prim):
    from ..restricciones import boceto as mod_boceto
    funcion = getattr(mod_boceto, "puntos_primitiva", None)
    return funcion(prim) if funcion is not None else _muestrear_basico(prim)


def _polilinea_en_plano(plano, uv, mapa=None):
    """La polilínea (u, v) de la hoja en 3D; con `mapa` (boceto sobre una cara curva, P-76) puesta sobre la cara."""
    if mapa is not None:
        from ..nucleo.envolver import densificar
        return mapa.a_cara(densificar(uv, max(mapa.radio * 0.08, 0.05))).astype(np.float32)
    u, v = np.asarray(uv).T
    return plano.a_3d(u[:, None], v[:, None]).astype(np.float32)


def polilineas_boceto(boceto_resuelto, proyectadas=True):
    """Curvas de un boceto resuelto en 3D (para dibujarlas sobre el modelo). Con `proyectadas` falso (P-23e2: «Ocultar las
    geometrías proyectadas»), no entran las curvas proyectadas."""
    pl = boceto_resuelto.plano
    auto = boceto_resuelto.boceto.ocultos_por_proyeccion_auto()[0]     # la proyección de la cara no se dibuja
    from ..restricciones import objetos as ob
    b = boceto_resuelto.boceto
    # B-452: lo oculto (una curva suelta, un objeto o lo que tapa un aislamiento) tampoco se ve fuera del boceto
    visibles = ob.curvas_visibles(b) if b.objetos or b.props_curvas else None
    prims = tuple(p for p in b.geometria(incluir_construccion=False)
                  if p[1] not in auto and (visibles is None or p[1] in visibles)
                  and (proyectadas or not b.curvas[p[1]].proyectada))
    # P-123: cada redibujo volvía a muestrear todas las splines (377 del texto de un SVG: ~65 ms por boceto). Las copias
    # del estado comparten el boceto resuelto: se guarda en él, con las primitivas y el plano como clave.
    mapa = getattr(boceto_resuelto, "mapa", None)
    caja = getattr(boceto_resuelto, "caja_hoja", None) if mapa is not None else None
    clave = (prims, tuple(pl.origen), tuple(pl.u), tuple(pl.normal), None if mapa is None else getattr(mapa, "firma", mapa.radio), caja)
    guardada = getattr(boceto_resuelto, "_polilineas", None)
    if guardada is not None and guardada[0] == clave:
        salida = list(guardada[1])
    else:
        salida = []
        for prim in prims:
            uv = muestrear_primitiva(prim)
            if len(uv) >= 2:
                # B-1521: lo que sale de la hoja de la cara no se dibuja (como el relleno), ni lo encuadra
                from ..nucleo.envolver import recortar_polilinea
                for tramo in (recortar_polilinea(uv, caja) if caja is not None else [uv]):
                    salida.append(_polilinea_en_plano(pl, tramo, mapa))
        boceto_resuelto._polilineas = (clave, tuple(salida))
    if any(boceto_resuelto.boceto.geo3d.values()):          # Boceto 3D
        from ..restricciones import boceto3d
        salida.extend(boceto3d.polilineas(boceto_resuelto.boceto, pl))
    return salida


def polilineas_construccion(boceto_resuelto):
    """Curvas de construcción de un boceto resuelto en 3D (Fusion las deja punteadas al terminar el boceto)."""
    b, pl, salida = boceto_resuelto.boceto, boceto_resuelto.plano, []
    auto = b.ocultos_por_proyeccion_auto()[0]
    for c in b.curvas.values():
        if c.construccion and c.id not in auto:
            for prim in b.primitivas(c.id):
                uv = muestrear_primitiva(prim)
                if len(uv) >= 2:
                    salida.append(_polilinea_en_plano(pl, uv))
    return salida


def perfiles_a_pintar(perfiles, boceto, avisar=None):
    """Relleno sin contraformas; si no puede clasificarse, conserva las curvas sin inventar regiones sólidas."""
    from ..nucleo.perfiles import sin_huecos
    try:
        return sin_huecos(perfiles, boceto)
    except geo.ErrorGeometria as e:
        if avisar is not None:
            avisar(f"No se pudo mostrar el relleno del boceto: {e}")
        return []


_ENVUELTOS = weakref.WeakKeyDictionary()      # perfil → (mapa, su relleno puesto sobre esa cara curva)


def _sobre_la_cara(tris, perfil, br):
    """Los triángulos de un perfil de un boceto sobre una cara curva (P-76, `br.mapa`) puestos sobre la cara; los de uno
    plano, tal cual."""
    mapa = getattr(br, "mapa", None)
    if mapa is None:
        return tris
    previo = _ENVUELTOS.get(perfil)
    # El mismo perfil llega con otra cara (`detectar` los cachea; `copy.copy(br)` los comparte): vale solo para su mapa
    if previo is None or previo[0] is not mapa:
        from ..nucleo.envolver import envolver_triangulos
        envuelto = envolver_triangulos(tris, mapa, caja=getattr(br, "caja_hoja", None)).astype(np.float32)
        previo = _ENVUELTOS[perfil] = mapa, envuelto
    return previo[1]


def tris_perfil_terminado(boceto_resuelto, tope=300):
    """Triángulos de los perfiles de un boceto terminado (relleno celeste). Se guardan en cada perfil: la vista previa
    de un comando refresca el modelo en cada cambio. shortcut: más de `tope` perfiles no se rellenan (miles de letras
    de un texto); subir el tope si hace falta."""
    b = boceto_resuelto.boceto
    propios = set(b.curvas) - b.ocultos_por_proyeccion_auto()[0]
    if not propios or len(boceto_resuelto.perfiles) > tope:
        return []                      # solo la proyección de una cara: la pieza no se marca (B-109)
    salida = []
    if getattr(boceto_resuelto, "_a_pintar", None) is None:
        avisos = []
        pintables = perfiles_a_pintar(boceto_resuelto.perfiles, b, avisos.append)
        if avisos:
            return []                  # el fallo es transitorio: no memorizar un relleno vacío
        boceto_resuelto._a_pintar = pintables
    for p in boceto_resuelto._a_pintar:
        if getattr(p, "_tris_visor", None) is None:
            try:
                p._tris_visor = geo.teselar(p.cara)[0]
            except Exception:  # noqa: BLE001 — un fallo del relleno no debe escapar al repintado de Qt
                continue
        salida.append(_sobre_la_cara(p._tris_visor, p, boceto_resuelto))
    return salida


class ConfigVista:
    """Opciones de visualización compartidas por todas las ventanas gráficas (vistas múltiples)."""

    def __init__(self):
        self.estilo_visual = "sombreado_aristas"
        self.entorno = "tema"
        self.aspecto = "acero"
        self.efectos = {"cupula": True, "suelo": False, "sombra_suelo": False, "reflejo": False, "aa": True}
        self.desfase_suelo = False
        self.rejilla = True                 # rejilla del espacio de diseño
        self.rejilla_bloqueada = False      # el paso deja de adaptarse al zoom
        self.paso_bloqueado = None
        self.rejilla_fija = None            # None = adaptativa; (espaciado mayor, subdivisiones)
        self.incremental = False            # P-202: las asas saltan de a un incremento fijo
        self.incrementos = (5.0, 5.0)       # (lineal en mm, angular en grados)
        self.visibilidad = {"planos_origen": True, "ejes_origen": True, "punto_origen": True,
                            "planos_usuario": True, "bocetos": True, "nombres_planos_construccion": True,
                            "nombres_planos_origen": True}
        self.origen = {}                    # "o", "x", "y", "z", "xy", "xz", "yz" → visible (navegador)
        self.planos_usuario = []            # [(id, nombre, geo.Plano)] visibles
        self.tamano_planos = "normal"
        self.medidas = {}                   # id de plano o eje → {"redimensionar", "limites"}: `EstadoModelo.medidas`
        self.lienzos = []                   # [(id, datos)] imágenes de INSERTAR › Lienzo / Calcomanía visibles
        self.esquema_raton = "fusion"
        self.invertir_zoom = False
        self.animar_vistas = False          # la ventana lo enciende según la preferencia; solo las órdenes del usuario animan
        self.tipo_orbita = "libre"
        self.camara = "perspectiva"         # perspectiva | ortografica | persp_orto_caras
        self.teselado = None                # deflexión en mm (más chica = más fina); None = automática por pieza
        self.angular = 0.3                  # ángulo del teselado en radianes (manda en las piezas redondas)
        # Preferencias › Gráficos, como Fusion: «Dinámico» baja efectos mientras se navega si un cuadro tarda más que
        # 1/fps_minimo; `limite_fps` (0 = sin límite) espacia los cuadros para ahorrar batería.
        self.dinamico = True
        self.fps_minimo = 30
        self.limite_fps = 0
        # Menos detalle a la distancia (NIVELES_LOD). Fusion lo hace por dentro, sin opción: acá tampoco se muestra;
        # el interruptor sirve para medir con y sin (bench).
        self.detalle_distancia = True
        self.luces = "una"                  # clave de LUCES_VISOR (Preferencias › Gráficos)
        self.indicador_giro = True          # cruz en el centro de giro mientras se orbita, como Fusion

    def colores_fondo(self):
        rgb = temas.rgb_f(temas.colores_lienzo()[0])
        return rgb, rgb

    def oscuro(self):
        """Compatibilidad con la paleta del navegador por entorno (B-756)."""
        fondo, _, oscuro = temas.colores_lienzo()
        if self.entorno != "tema" and fondo == temas.color("visor_arriba"):
            _, arriba, abajo, _ = ENTORNOS.get(self.entorno, ENTORNOS["tema"])
            return sum(arriba) + sum(abajo) < 6 * 0.45
        return oscuro

    def fondo_oscuro(self):
        return temas.colores_lienzo()[2]


def _refrescar_lienzo():
    if isinstance(app := QApplication.instance(), QApplication):
        for widget in app.allWidgets():
            if isinstance(widget, Visor3D):
                widget.update()


temas.observar_lienzo(_refrescar_lienzo)


class Visor3D(QOpenGLWidget):
    camara_cambiada = Signal()
    aviso = Signal(str)                 # algo que no se pudo dibujar: 1 renglón para la barra de abajo
    modo_cambiado = Signal(object)
    plano_elegido = Signal(object)      # {"ref", "plano", "marco", "cara_ref"} al elegir un plano o una cara
    cara_no_admitida = Signal()         # B-2201: clic en una cara curva sobre la que no se puede dibujar
    mirar_sin_cara = Signal()           # P-673: «Mirar a» tocó donde no hay cara plana
    eleccion_cancelada = Signal()
    entidad_elegida = Signal(object)    # clic con un filtro de selección activo: dict de `elegir_entidad`
    clic_vacio = Signal()               # clic sin nada debajo (deselecciona)
    menu_contextual = Signal(object, object)   # (entidad o None, posición global)
    seleccion_region = Signal(object, bool)    # (polígono en píxeles, por cruce): selección en ventana / libre
    entidad_pintada = Signal(object)           # selección de pintura: lo que hay bajo el cursor al arrastrar
    seleccion_otra = Signal(object, object)    # pulsación larga: (entidades bajo el cursor, posición global)
    gesto_radial = Signal(int)                 # clic derecho + arrastre: sector 0..7 del menú radial (N, NE, …)
    entidad_sobre = Signal(object)             # con un filtro activo: lo que quedó bajo el cursor (o None) al cambiar

    def __init__(self, parent=None, config=None):
        super().__init__(parent)
        self.setMinimumSize(160, 120)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMouseTracking(True)
        self.config = config or ConfigVista()
        self.objetivo = np.zeros(3)
        self.distancia = 250.0
        self.R = np.identity(3)            # filas: derecha, arriba, atrás (hacia el ojo)
        self._orto_cara = False
        self.home = None                   # vista Inicio elegida: {"R", "objetivo", "distancia", "modo"}; None = la isométrica
        self.vistas_cara = {}              # cara del ViewCube -> {"R": ...}: la vista que se eligió para esa cara
        self._animacion = None             # (cámara inicial, cámara final, _orto_cara final, instante) mientras una vista se anima
        self._t_animacion = QTimer(self, interval=8)
        self._t_animacion.timeout.connect(self._paso_animacion)
        self.forzar_orto = False           # vistas fijas de "Vistas múltiples" (superior, frontal, derecha)
        self.fov = 40.0
        self.modo = None   # None | orbita | encuadre | zoom | ventana | mirar | elegir_plano
        self.pide_plano = False   # B-2378: una tarjeta ofrece los planos de origen (diseño sin cuerpos)
        self._tecla_nav = None              # F2/F3/F4 mantenida: el preset de ratón «Inventor» navega con el izquierdo
        self._mallas = []                  # [dict(v, n, seg, indice, id, color, tipo)] de los cuerpos visibles
        self._sombras_rosca = {}          # H-114: id de cuerpo → (forma, registros, (puntos, fase) o None)
        self._tex_rosca = None
        self.caras_pintadas = []           # [(id de cuerpo, v, n, color)]: caras con aspecto propio, sobre su cuerpo
        self._alfa_caras_aspecto = {}
        self._mallas_partidas_aspecto = {}
        self._formas = {}                  # id_cuerpo → forma visible (para elegir caras)
        self._pick = {}                    # id(forma) → (caras, triángulos, índice de cara)
        self._pick_aristas = {}            # id(forma) → (aristas, polilíneas, vértices, puntos)
        self._pick_paquete = {}            # id(forma) → todas las aristas en un solo arreglo (ver _paquete_aristas)
        self._estado = None                # estado del modelo que se muestra (para elegir perfiles y bocetos)
        self._ocultos = frozenset()
        self._excluir_bocetos = ()
        self.filtro = None                 # conjunto de FILTROS activos o None (sin selección en la vista)
        self.cuerpos_de_previa = frozenset()  # cuerpos que solo existen en la vista previa del comando abierto
        self.formas_para_elegir = None        # B-543: {id: forma original} si la previa reemplaza lo que se elige
        self.formas_de_vertices = None        # {id: forma original} si de la previa no se eligen los vértices que crea
        self.texto_entero = False          # con un campo de perfiles activo: una letra resalta y elige todo su texto
        self._hover_ent = None             # entidad bajo el cursor con el filtro activo
        self._sobre_avisado = None         # lo último que se avisó por `entidad_sobre` (sobrevive al reinicio de `_hover_ent`)
        self._rayados = {}                 # id de los triángulos de una tapa → (paso, rayas, contorno, triángulos)
        self._capas = {}                   # nombre → [primitivas a dibujar encima: ("tris"|"lineas"|"puntos", …)]
        self._nombres_planos = EtiquetasPlanos(self)
        self._regla_escala = ReglaEscala(self)      # P-476
        self._marcas_forzado = None        # puntos de forzado de la cara bajo el cursor
        self.resalte_contorno = False      # lo elegido se resalta solo en el contorno: deja ver el color real (Aspecto)
        self._contornos = {}               # id(triángulos) → (triángulos, contorno): se calcula una vez por selección
        self._siluetas = {}                # id(triángulos) → (triángulos, aristas soldadas, centros)
        self._colores_vertice = {}         # id_cuerpo → colores por vértice (análisis: cebra, curvatura…)
        self.opacidad = {}                 # id_cuerpo → opacidad (navegador › Opacidad)
        self.mallas_analisis = {}          # id_cuerpo → (vértices, normales, colores) que reemplazan su sombreado
        self.centros_masa = []             # [(nombre del análisis, punto)]: se eligen con Medir (la ventana los mantiene al día)
        self.funcion_colores = None        # (normales, dirección de vista) → colores: cebra / mapa de entorno
        self.ids_colores = None            # cuerpos que pinta `funcion_colores` (None = todos)
        self._cache_dinamico = {}
        self.cortes = []                   # [(normal, punto)]: planos de recorte del análisis de sección
        self.cortes_de = []                # por cada uno, los cuerpos que recorta (None = todos, B-2344)
        self._recorte_gl = []              # lo mismo por plano de recorte de OpenGL, solo mientras se dibujan los cuerpos
        self.transformaciones = {}         # id_cuerpo → matriz 4x4 solo de dibujo (animar uniones)
        self._movidos = ()                 # G1: los que puso ahí `mover_dibujo`
        self.separado = False              # P-645: «Separar» encendido
        self.arrastre = None               # lo pone la ventana: arrastrar componentes (ui/arrastre_componente.py)
        self._arrastrando = False
        self._texturas = {}                # clave de imagen → id de textura OpenGL (lienzos)
        self._preparando = {}              # clave de imagen grande → (hilo, [píxeles]) que la decodifica aparte
        self._lado_textura = None          # lado máximo de textura que se usa; se le pregunta a la placa una vez
        self.capturando = False            # sacando una foto: las imágenes grandes se esperan
        self._presion = None               # posición del botón izquierdo al presionar (para detectar clic)
        self._lazo = None                  # puntos de la selección de forma libre mientras se arrastra
        self._bocetos = np.zeros((0, 3), np.float32)
        self._bocetos_de, self._ver_bocetos = (), None   # de qué bocetos y visibilidad salen los segmentos de arriba
        self._perfiles = np.zeros((0, 3), np.float32)
        self.bocetos_libres = frozenset()          # bocetos que ningún paso usa: la ventana los pone
        self.capas_bocetos = {}                    # P-23e2: {id de boceto: {capa: bool}} lo que se cambió en el navegador
        self._perfiles_hechos = np.zeros((0, 3), np.float32)      # relleno de esos bocetos ya terminados
        self._construccion = np.zeros((0, 3), np.float32)         # su construcción, punteada
        self._hover = None                 # ("plano", ref) | ("cara", triángulos)
        self._limpiar_malla = False        # True tras cambiar la calidad: la próxima vez se tesela desde cero
        self._cache = {}                   # id(forma) → (forma, v, n, aristas, centro, radio, deflexión)
        self._por_huella = {}              # B-1610: (huella, detalle) → lo mismo sin la forma, de las mallas caras
        self._por_usar = {}                # las de `precargar` que todavía no se dibujaron
        self.guardadas = {}                # VEL-22: como `_cache`, los dos modelos entre los que alterna editar un paso
        self._previa_gruesa = set()        # claves que tienen que recuperar la malla fina al terminar el arrastre
        self._modelo_por_refinar = None
        self._t_refinar_previa = QTimer(self, singleShot=True, interval=120)
        self._t_refinar_previa.timeout.connect(self._refinar_previa)
        self._buffers = {}                 # id(array) → (búfer en la placa de video, weakref al array): se sube 1 vez
        self._lod = {}                     # (id(forma), nivel) → (forma, v, n) o None: mallas gruesas para lejos
        self._lod_pendientes = {}          # (id(forma), nivel) → (forma, deflexión fina, nivel), a calcular
        self._lod_datos = (np.zeros((0, 3)), np.zeros(0), np.zeros(0))   # centros, radios y deflexiones de _mallas
        self._niveles = np.zeros(0, int)   # nivel de detalle de cada malla en el cuadro actual
        self._lod_lote = None              # (hilo, pedidos, mallas) del cálculo en curso en un proceso aparte
        self._t_lod = QTimer(self, singleShot=True, interval=50)
        self._t_lod.timeout.connect(self._calcular_lod)
        self._rejilla_cache = (None, None)  # (clave, geometría de la última rejilla y sus ejes)
        self._colores_lienzo = None
        self._caja_cache = (None, None, None)   # (_mallas, _bocetos, caja) de `_caja_escena`
        self._ultimo, self._boton, self._accion = None, None, None
        self._banda, self._banda_inicio = None, None
        self._banda_pendiente = None       # clic izquierdo en vacío: si se arrastra, ventana de selección
        self._gesto_inicio = None          # clic derecho: si se arrastra y se suelta, gesto del menú radial
        self._t_largo = QTimer(self, singleShot=True, interval=550)   # mantener apretado: "Seleccionar otro"
        self._t_largo.timeout.connect(self._pulsacion_larga)
        self._largo_hecho = False
        self._doble_clic = False           # B-200: el segundo clic de un doble clic no vuelve a elegir
        self._banda_libre = False          # ventana empezada arrastrando, sin elegir antes la herramienta
        self.ventana_libre = True          # la ventana pone False mientras hay un comando abierto
        self.cuerpo_primero = False        # B-2576: el campo activo admite cuerpos y caras, y el clic toma el cuerpo
        self.ventana_en_comando = False    # H-72: campo de varias caras o cuerpos activo: arrastrar hace la ventana
        self._stencil = False
        self.plano_boceto = None
        self.opciones_boceto = {"rejilla": True, "corte": False}
        self.paso_boceto = None            # paso de la rejilla del boceto (lo fija el modo boceto)
        self.info_gl = ""
        self._navegando = False            # orbitando, desplazando o haciendo zoom (para «Dinámico»)
        self._degradado = 0                # cuántos escalones de DEGRADACION están apagados ahora
        self._ms_cuadro = 0.0              # lo que tardó el último paintGL (CPU)
        self._cuadros_uso = None            # deque solo mientras el registro local está activo
        self._t_cuadro = 0.0               # cuándo empezó el último paintGL (para el límite de cuadros)
        self._t_fin_nav = QTimer(self, singleShot=True, interval=250)
        self._t_fin_nav.timeout.connect(self._fin_navegacion)
        self._t_limite = QTimer(self, singleShot=True)
        self._t_limite.timeout.connect(super().update)
        self._dibujos = {}                 # nombre → widget con las rayas de esos rótulos (cotas del Boceto 3D)
        self._etiquetas = {}               # nombre → [(punto 3D, QLabel)]: valores de las cotas guía de Medir
        self.camara_cambiada.connect(self._ubicar_etiquetas)
        self._fijar_direccion(*VISTAS["iso"])
        self._firma_aviso = self._firma_camara()

    # ------------------------------------------------------------ rendimiento (Preferencias › Gráficos)
    def update(self, *args):
        """Avisa el cambio de cámara ya (B-596), aunque el límite de cuadros demore el redibujo."""
        self._avisar_camara()
        limite = self.config.limite_fps
        if args or not limite:
            return super().update(*args)
        espera = self._t_cuadro + 1.0 / limite - time.perf_counter()
        if espera <= 0:
            super().update()
        elif not self._t_limite.isActive():
            self._t_limite.start(int(espera * 1000) + 1)

    def resizeEvent(self, evento):
        self._avisar_camara()
        super().resizeEvent(evento)

    def _navegar(self):
        self._cancelar_animacion()
        self._navegando = True
        self._t_fin_nav.start()

    def _fin_navegacion(self):
        """Al soltar (250 ms sin moverse): vuelve todo el detalle."""
        self._navegando = False
        if self._degradado:
            self._degradado = 0
            self.update()

    def _ajustar_degradado(self):
        cfg = self.config
        if not (self._navegando and cfg.dinamico):
            self._degradado = 0
            return
        presupuesto = 1000.0 / max(cfg.fps_minimo, 1)
        if self._ms_cuadro > presupuesto and self._degradado < len(DEGRADACION) + 1:
            self._degradado += 1           # el último escalón (len + 1) además saca las aristas
        elif self._ms_cuadro < presupuesto * 0.5 and self._degradado:
            self._degradado -= 1

    def efectos_visibles(self):
        """Los efectos de la configuración menos los que «Dinámico» apagó mientras se navega."""
        efectos = dict(self.config.efectos)
        for grupo in DEGRADACION[:self._degradado]:
            for k in grupo:
                efectos[k] = False
        return efectos

    # ------------------------------------------------------------ datos de la escena
    def mover_dibujo(self, bases, matriz):
        """G1: dibuja los cuerpos de `bases` ({id: `datos_cuerpo` del original}) movidos por `matriz` 4×4, sin teselar
        nada. Lo deshace la próxima `set_modelo`."""
        for m in self._mallas:
            datos = bases.get(m["id"])
            if datos is None:
                continue
            if m["v"] is not datos[1]:
                m.update(v=datos[1], n=datos[2], seg=datos[3], forma=None, caja=None)
                m.pop("bvh", None)
            self.transformaciones[m["id"]] = matriz
        self._movidos = tuple(bases)
        self.update()

    def set_modelo(self, estado, ocultos=frozenset(), excluir_bocetos=(), apariencias=None):
        """Muestra un estado del modelo. `apariencias`: id de cuerpo → color que pisa el del cuerpo
        (Aspecto y Material físico del documento)."""
        nuevas, cache, formas, lod = [], {}, {}, []
        for cid in self._movidos:
            self.transformaciones.pop(cid, None)
        self._movidos = ()
        self._caja_base_prisma = None
        apariencias = apariencias or {}
        propiedades, previa = self._propiedades_aspecto()
        arrastrando = self._arrastrando_previa()
        if not arrastrando:
            for clave in self._previa_gruesa:
                self._cache.pop(clave, None)
            self._previa_gruesa.clear()
            self._modelo_por_refinar = None
            self._t_refinar_previa.stop()
        bocetos = tuple(estado.bocetos.values())
        ver = (frozenset(ocultos), tuple(excluir_bocetos), frozenset(self.bocetos_libres),
               tuple(sorted((k, tuple(sorted(c.items()))) for k, c in self.capas_bocetos.items())))
        # Mientras se arrastra un asa (o llega la previa de un proceso aparte) los bocetos no cambian: no se vuelven a
        # muestrear (200 círculos ≈ 55 ms por cuadro).
        reusar_bocetos = ((arrastrando or hasattr(estado, "_origen_previa")) and ver == self._ver_bocetos and len(bocetos) == len(self._bocetos_de)
                          and all(a is b for a, b in zip(bocetos, self._bocetos_de, strict=True)))
        self._estado, self._ocultos, self._excluir_bocetos = estado, frozenset(ocultos), tuple(excluir_bocetos)
        mallas_de = {}       # B-425: (TShape, orientación) → (ubicación, datos) de un cuerpo ya teselado
        for i, c in enumerate(estado.cuerpos.values()):
            clave = id(c.forma)
            geometria = (c.forma.TShape(), c.forma.Orientation()) if hasattr(c.forma, "TShape") else None
            hechos = self._cache.get(clave) or self.guardadas.get(clave)
            preparada = None if hechos else (getattr(estado, "_mallas_previa", {}).get(c.id)
                                             or getattr(estado, "_mallas_hijo", {}).get(c.id))   # B-337
            if hechos:
                datos = hechos
            elif preparada is None and geometria in mallas_de:    # copia que solo cambia de lugar: su malla, movida
                ubicacion, base = mallas_de[geometria]
                datos = _datos_movidos(c.forma, c.forma.Location().Transformation().Multiplied(
                    ubicacion.Transformation().Inverted()), base)
            elif preparada is None and geometria is not None and (datos := self._datos_de_copia(c.forma, cache)) is not None:
                pass                                              # copia rígida de un patrón: la malla del original
            else:
                gruesa = preparada is None and arrastrando and not es_malla(c.forma) and len(geo.caras(c.forma)) >= 64
                datos = self.datos_cuerpo(c.forma, preparada, gruesa)
                if gruesa:
                    self._previa_gruesa.add(clave)
            if geometria is not None and clave not in self._previa_gruesa:
                mallas_de.setdefault(geometria, (c.forma.Location(), datos))
            cache[clave] = datos
            if c.id not in ocultos:
                tipo = getattr(c, "tipo", "solido")
                color = apariencias.get(c.id, getattr(c, "apariencia", None))
                sin_pintar = color is None
                if color is None:
                    color = COLOR_SUPERFICIE if tipo == "superficie" else COLOR_MALLA if tipo == "malla" else None
                nuevas.append({"v": datos[1], "n": datos[2], "seg": datos[3], "indice": i, "id": c.id,
                                "color": tuple(color) if color is not None else None, "tipo": tipo, "sin_pintar": sin_pintar,
                                "material_gl": self._material_cuerpo(c, color, propiedades, previa),
                                "forma": None if es_malla(c.forma) else c.forma,    # las mallas no tienen niveles
                                "caja": (datos[1], *datos[7]) if len(datos) > 7 else None})   # B-335: (v, mín, máx)
                lod.append(datos[4:7])
                formas[c.id] = c.forma
        vivas = cache.keys() | {id(f) for d in (self.formas_para_elegir, self.formas_de_vertices)
                                for f in (d or {}).values()}      # B-543: se eligen sin dibujarse
        self._pick = {k: v for k, v in self._pick.items() if _forma_de_clave(k) in vivas}
        self._pick_aristas = {k: v for k, v in self._pick_aristas.items() if k in vivas}
        self._pick_paquete = {k: v for k, v in self._pick_paquete.items() if k in vivas}
        self._lod = {k: v for k, v in self._lod.items() if k[0] in cache}
        self._lod_pendientes = {k: v for k, v in self._lod_pendientes.items() if k[0] in cache}
        self._lod_datos = (np.array([d[0] for d in lod], float).reshape(-1, 3), np.array([d[1] for d in lod], float),
                           np.array([d[2] for d in lod], float))
        # B-1045: un redibujado intermedio (la previa, con la tarjeta aún abierta) no tira lo precargado
        self._por_usar = {k: d for k, d in self._por_usar.items() if k not in cache}
        self._cache, self._mallas, self._formas = {**self._por_usar, **cache}, nuevas, formas
        vars(estado).pop("_mallas_hijo", None)      # B-337: se usan una vez; otro detalle (Preferencias) vuelve a mallar
        self._previa_gruesa.intersection_update(cache)
        if self._previa_gruesa:
            self._modelo_por_refinar = estado, ocultos, excluir_bocetos, apariencias
            self._t_refinar_previa.start()
        self._limpiar_malla = False
        self._hover_ent = None
        self._armar_sombras_rosca(estado, ocultos)
        if not reusar_bocetos:
            polis, rellenos, constr = [], [], []
            for br in bocetos:
                if br.op_id not in ocultos and br.op_id not in excluir_bocetos:
                    capas, libre = self.capas_bocetos.get(br.op_id, {}), br.op_id in self.bocetos_libres
                    polis.extend(polilineas_boceto(br, capas.get("proyectadas", True)))
                    if capas.get("perfil", libre):
                        rellenos.extend(tris_perfil_terminado(br))
                    if capas.get("construccion", libre):
                        constr.extend(polilineas_construccion(br))
            self._bocetos = _segmentos(polis)
            self._construccion = _segmentos(constr)
            self._perfiles_hechos = (np.concatenate(rellenos).astype(np.float32) if rellenos
                                     else np.zeros((0, 3), np.float32))
            self._bocetos_de, self._ver_bocetos = bocetos, ver
        self.update()

    def _armar_sombras_rosca(self, estado, ocultos):
        """H-114: por cada cuerpo visible con rosca cosmética, los triángulos de su sombra (se reusan si no cambió nada)."""
        nuevas = {}
        if registros := tuple(getattr(estado, "roscas", {}).values()):
            from ..nucleo.solidos_crear_roscas import sombra_rosca
            for c in estado.cuerpos.values():
                if c.id in ocultos or es_malla(c.forma):
                    continue
                anterior = self._sombras_rosca.get(c.id)
                if anterior is not None and anterior[0] is c.forma and anterior[1] == registros:
                    nuevas[c.id] = anterior
                    continue
                try:
                    datos = sombra_rosca(c.forma, registros, self._deflexion(c.forma), self.config.angular)
                except Exception:  # noqa: BLE001 — es solo un dibujo: si falla, la cara se ve lisa
                    log.debug("Sin sombra de rosca en %s", c.id, exc_info=True)
                    datos = None
                nuevas[c.id] = (c.forma, registros, datos)
        self._sombras_rosca = nuevas

    def _textura_rosca(self):
        """Un paso de rosca como textura 1D (flanco oscuro y flanco claro), con todos sus mipmaps: de lejos o con paso
        fino se promedia a un velo parejo en vez de parpadear."""
        if self._tex_rosca is None:
            onda = np.sin(2 * np.pi * (np.arange(64) + 0.5) / 64)
            oscuro, claro = (np.array(temas.rgb_f(c)) for c in temas.ROSCA_SOMBRA)
            pix = np.where((onda < 0)[:, None], np.append(oscuro, 0.0), np.append(claro, 0.0))
            pix[:, 3] = np.abs(onda) * np.where(onda < 0, 0.36, 0.26)
            self._tex_rosca = int(GL.glGenTextures(1))
            GL.glBindTexture(GL.GL_TEXTURE_1D, self._tex_rosca)
            GL.glPixelStorei(GL.GL_UNPACK_ALIGNMENT, 1)
            nivel = 0
            while True:
                GL.glTexImage1D(GL.GL_TEXTURE_1D, nivel, GL.GL_RGBA, len(pix), 0, GL.GL_RGBA, GL.GL_UNSIGNED_BYTE,
                                (pix * 255).round().astype(np.uint8))
                if len(pix) == 1:
                    break
                pix, nivel = (pix[0::2] + pix[1::2]) / 2, nivel + 1
            GL.glTexParameteri(GL.GL_TEXTURE_1D, GL.GL_TEXTURE_MIN_FILTER, GL.GL_LINEAR_MIPMAP_LINEAR)
            GL.glTexParameteri(GL.GL_TEXTURE_1D, GL.GL_TEXTURE_MAG_FILTER, GL.GL_LINEAR)
            GL.glTexParameteri(GL.GL_TEXTURE_1D, GL.GL_TEXTURE_WRAP_S, GL.GL_REPEAT)
        return self._tex_rosca

    def _dibujar_sombras_rosca(self):
        """H-114: la sombra va encima de la propia cara (con profundidad: lo de adelante la tapa). No se elige."""
        dibujar = [(cid, d[2], self.opacidad.get(cid, 1.0)) for cid, d in self._sombras_rosca.items() if d[2] is not None]
        if not dibujar:
            return
        luz = GL.glIsEnabled(GL.GL_LIGHTING)
        try:
            GL.glDisable(GL.GL_LIGHTING)
            GL.glBindTexture(GL.GL_TEXTURE_1D, self._textura_rosca())
            GL.glTexEnvi(GL.GL_TEXTURE_ENV, GL.GL_TEXTURE_ENV_MODE, GL.GL_MODULATE)
            GL.glEnable(GL.GL_TEXTURE_1D)
            GL.glEnableClientState(GL.GL_TEXTURE_COORD_ARRAY)
            GL.glEnable(GL.GL_POLYGON_OFFSET_FILL)
            GL.glPolygonOffset(-2.0, -2.0)
            GL.glDepthMask(GL.GL_FALSE)
            for cid, (puntos, fase), op in dibujar:
                GL.glColor4f(1.0, 1.0, 1.0, op)
                t = self.transformaciones.get(cid)
                if t is not None:
                    GL.glPushMatrix()
                    GL.glMultMatrixf(np.asarray(t, float).T.astype(np.float32))
                GL.glTexCoordPointer(1, GL.GL_FLOAT, 0, fase)
                GL.glVertexPointer(3, GL.GL_FLOAT, 0, puntos)
                GL.glDrawArrays(GL.GL_TRIANGLES, 0, len(puntos))
                if t is not None:
                    GL.glPopMatrix()
        except Exception:  # noqa: BLE001 — es solo un dibujo (B-453): un controlador que no pueda deja la cara lisa
            log.debug("Sin sombra de rosca", exc_info=True)
        finally:
            GL.glDepthMask(GL.GL_TRUE)
            GL.glDisableClientState(GL.GL_TEXTURE_COORD_ARRAY)
            GL.glDisable(GL.GL_TEXTURE_1D)
            GL.glDisable(GL.GL_POLYGON_OFFSET_FILL)
            if luz:
                GL.glEnable(GL.GL_LIGHTING)

    def set_colores_aspecto(self, colores):
        """Solo cambia los colores, sin reconstruir la escena ni su selección."""
        propiedades, previa = self._propiedades_aspecto()
        for m in self._mallas:
            cuerpo = self._estado.cuerpos.get(m["id"])
            if cuerpo is None:
                continue
            color = colores.get(cuerpo.id, getattr(cuerpo, "apariencia", None))
            m["sin_pintar"] = color is None
            if color is None:
                color = COLOR_SUPERFICIE if m["tipo"] == "superficie" else COLOR_MALLA if m["tipo"] == "malla" else None
            m["color"] = tuple(color) if color is not None else None
            m["material_gl"] = self._material_cuerpo(cuerpo, color, propiedades, previa)
        self.update()

    def _propiedades_aspecto(self):
        ventana = self.window()
        previa = getattr(ventana, "_previa_aspecto", {})
        return previa.get("propiedades", getattr(getattr(ventana, "doc", None), "propiedades", {})), previa

    @staticmethod
    def _material_cuerpo(cuerpo, color, propiedades, previa):
        if cuerpo.id in previa.get("cuerpos", {}):
            acabado = previa.get("acabados", {}).get(cuerpo.id)
        elif propiedades:
            from ..timeline.operaciones import propiedades_cuerpo
            acabado = propiedades_cuerpo(propiedades, cuerpo).get("acabado")
        else:
            return None
        return _material_aspecto(color, acabado)

    def datos_cuerpo(self, forma, preparada=None, gruesa=False):
        """Lo que el visor guarda de un cuerpo: malla, aristas, centro, radio y deflexión. Sin Qt ni OpenGL: al abrir un
        proyecto se calcula en otro hilo y entra en la caché con `precargar` (FL-3)."""
        defl = self._deflexion(forma)
        if preparada is not None and not _malla_hecha_valida(preparada):
            preparada = None            # B-337 (regla de B-453): una malla de afuera rota se ignora y se malla acá
        clave = None      # B-1610: rehacer tras Deshacer da otra forma con el mismo contenido: su malla cara se reusa
        if preparada is None and not gruesa and not es_malla(forma) and (huella := geo.huella_forma(forma)):
            clave = huella, defl, self.config.angular
            if guardada := self._por_huella.get(clave):
                return (forma, *guardada)
        inicio = time.perf_counter()
        v, n = (preparada[:2] if preparada is not None else
                teselar_cuerpo(forma, defl, self.config.angular, self._limpiar_malla, _previa=gruesa))
        mn, mx = caja_columnas(v) if len(v) else (np.zeros(3), np.zeros(3))
        datos = (forma, v, n, preparada[2] if preparada is not None else aristas_cuerpo(forma),
                 (mn + mx) / 2, float(np.linalg.norm(mx - mn)) / 2, defl, (mn, mx))
        if clave is not None and time.perf_counter() - inicio > MALLA_CARA_S:
            self._por_huella[clave] = datos[1:]
            while len(self._por_huella) > MALLAS_GUARDADAS:
                self._por_huella.pop(next(iter(self._por_huella)), None)      # la precarga también escribe (otro hilo)
        return datos

    def _datos_de_copia(self, forma, cache):
        """B-425: los datos de una copia rígida de patrón, movidos desde los de su original ya mallado en este cuadro o
        antes. None (y se tesela como siempre) si no lo es, si el original no está mallado o si algo falla."""
        try:
            from ..timeline.ops_solido import copia_rigida     # aquí: importarlo arriba rompe el orden de timeline
            origen = copia_rigida(forma)
            if origen is None or id(origen[0]) in self._previa_gruesa:
                return None
            base = cache.get(id(origen[0])) or self._cache.get(id(origen[0]))
            if base is None or base[0] is not origen[0]:
                return None
            return _datos_movidos(forma, origen[1], base)
        except Exception:  # noqa: BLE001 — vía rápida: si falla, se tesela como siempre
            return None

    def precargar(self, datos):
        """FL-3: suma a la caché las mallas que `datos_cuerpo` hizo en otro hilo ({id de la forma: datos}). Quedan hasta
        que su cuerpo se dibuje, aunque antes se redibuje otro estado; la tanda siguiente las reemplaza."""
        self._cache.update(datos)
        self._por_usar = dict(datos)

    def actualizar_prismas(self, estado, mallas):
        """Actualiza únicamente los arrays de la previa lineal; no reconstruye cuerpos ni bocetos."""
        estado._mallas_previa = mallas
        if self._caja_base_prisma is None:
            partes = [m["v"] for m in self._mallas if m["id"] not in mallas and len(m["v"])]
            if len(self._bocetos):
                partes.append(self._bocetos)
            if partes:
                puntos = np.concatenate(partes)
                self._caja_base_prisma = puntos.min(0), puntos.max(0)
            else:
                self._caja_base_prisma = ()
        cajas = [self._caja_base_prisma] if self._caja_base_prisma else []
        for i, m in enumerate(self._mallas):
            if m["id"] not in mallas:
                continue
            v, n, seg = mallas[m["id"]]
            c = estado.cuerpos[m["id"]]
            c.forma.vertices = v
            m.update(v=v, n=n, seg=seg)
            m.pop("bvh", None)                      # el BVH de rayos era de los vértices de antes
            mn, mx = estado._cajas_previa[m["id"]]
            cajas.append((mn, mx))
            self._lod_datos[0][i] = (mn + mx) / 2
            self._lod_datos[1][i] = np.linalg.norm(mx - mn) / 2
            self._cache[id(c.forma)] = (c.forma, v, n, seg, (mn + mx) / 2, float(np.linalg.norm(mx - mn)) / 2, 0.05)
            self._pick.pop(id(c.forma), None)
            self._pick.pop(("caja", id(c.forma)), None)
            self._pick.pop(("caja_tris", id(c.forma)), None)
            self._pick.pop(("bvh", id(c.forma)), None)
            self._pick_aristas.pop(id(c.forma), None)
            self._pick_paquete.pop(id(c.forma), None)
        self._mallas = list(self._mallas)  # invalida la caja de escena y la rejilla sin volver a teselar
        caja = (np.minimum.reduce([c[0] for c in cajas]), np.maximum.reduce([c[1] for c in cajas])) if cajas else None
        self._caja_cache = self._mallas, self._bocetos, caja
        self.update()

    def _arrastrando_previa(self):
        panel = getattr(self.window(), "panel", None)
        gestor = getattr(panel, "manipuladores", None)
        return bool(gestor is not None and gestor.arrastrando)

    def _refinar_previa(self):
        if self._arrastrando_previa():
            self._t_refinar_previa.start()
        elif self._modelo_por_refinar is not None:
            self.set_modelo(*self._modelo_por_refinar)

    def _deflexion(self, forma):
        """Deflexión del detalle elegido (Preferencias › Gráficos); con «Automático», según el tamaño de la pieza."""
        if self.config.teselado is not None or es_malla(forma):
            return self.config.teselado or 0.05
        return deflexion_automatica(forma)

    def invalidar_teselado(self):
        """Tras cambiar la calidad del teselado ("Valor predefinido de gráficos")."""
        self._limpiar_malla = True
        self._cache, self._pick, self._lod, self._lod_pendientes = {}, {}, {}, {}
        self._por_usar, self._por_huella = {}, {}
        self.guardadas = {}
        self._lod_lote = None              # lo que traiga el cálculo en curso es del detalle viejo

    # ------------------------------------------------------------ mallas en la placa de video y detalle a la distancia
    def _buffer_gl(self, arr):
        """Búfer de la placa de video con los datos de `arr`: se sube UNA vez y se reusa en cada cuadro mientras el
        array viva (antes se mandaba toda la malla en cada cuadro). Pide el contexto OpenGL activo."""
        clave = id(arr)
        entrada = self._buffers.get(clave)
        if entrada is not None and entrada[1]() is arr:
            return entrada[0]
        buf = entrada[0] if entrada is not None else int(GL.glGenBuffers(1))   # otro array con el mismo id: se pisa
        datos = np.ascontiguousarray(arr, np.float32)
        GL.glBindBuffer(GL.GL_ARRAY_BUFFER, buf)
        GL.glBufferData(GL.GL_ARRAY_BUFFER, datos.nbytes, datos, GL.GL_STATIC_DRAW)
        GL.glBindBuffer(GL.GL_ARRAY_BUFFER, 0)
        self._buffers[clave] = (buf, weakref.ref(arr))
        return buf

    def _barrer_buffers(self):
        """Libera en la placa los búferes de arrays que ya no existen (otro modelo, otro detalle, cuerpo borrado)."""
        muertos = [k for k, (_b, ref) in self._buffers.items() if ref() is None]
        if muertos:
            GL.glDeleteBuffers(len(muertos), [self._buffers.pop(k)[0] for k in muertos])

    def _apuntar(self, v, n=None):
        """Vértices (y normales) para el próximo glDrawArrays, desde su búfer en la placa. Lo que no es un array de
        numpy (raro) va como antes, desde la memoria."""
        if not isinstance(v, np.ndarray):
            GL.glVertexPointer(3, GL.GL_FLOAT, 0, np.asarray(v, np.float32))
            if n is not None:
                GL.glNormalPointer(GL.GL_FLOAT, 0, np.asarray(n, np.float32))
            return
        GL.glBindBuffer(GL.GL_ARRAY_BUFFER, self._buffer_gl(v))
        GL.glVertexPointer(3, GL.GL_FLOAT, 0, ctypes.c_void_p(0))
        if n is not None:
            GL.glBindBuffer(GL.GL_ARRAY_BUFFER, self._buffer_gl(n))
            GL.glNormalPointer(GL.GL_FLOAT, 0, ctypes.c_void_p(0))
        GL.glBindBuffer(GL.GL_ARRAY_BUFFER, 0)

    def _elegir_niveles(self):
        """Nivel de detalle de cada malla en este cuadro, según lo grande que se ve (en perspectiva, según su
        distancia a la cámara)."""
        n = len(self._mallas)
        centros, radios, defl = self._lod_datos
        if not n or not self.config.detalle_distancia or len(radios) != n:
            self._niveles = np.zeros(n, int)
            return
        k = max(self.height(), 1) * self.devicePixelRatioF() / (2 * math.tan(math.radians(self.fov) / 2))
        with np.errstate(divide="ignore", invalid="ignore"):
            if self.ortografica:
                px_mm = np.full(n, k / self.distancia)
            else:
                prof = (self.ojo() - centros) @ self.R[2]          # distancia de cada pieza a lo largo de la vista
                px_mm = np.where(prof > radios, k / np.maximum(prof, 1e-9), np.inf)   # cámara adentro: detalle total
            self._niveles = nivel_lod(2 * radios * px_mm, defl * px_mm)

    def _malla_dibujo(self, i, m):
        """(v, n) con que se dibuja la malla `m` (la i-ésima) en este cuadro: la de su nivel de detalle si ya está
        calculada; si no, la fina, y ese nivel queda pendiente para después del cuadro."""
        nivel = int(self._niveles[i]) if i < len(self._niveles) else 0
        forma = m.get("forma")
        # H-114: con sombra de rosca, la malla fina (la gruesa no coincide con la sombra)
        if not nivel or forma is None or m["id"] in self.transformaciones or self._sombras_rosca.get(m["id"], (None,) * 3)[2] is not None:
            return m["v"], m["n"]
        clave = (id(forma), nivel)
        if clave not in self._lod:
            if clave not in self._lod_pendientes:
                self._lod_pendientes[clave] = (forma, float(self._lod_datos[2][i]), nivel)
                if not self._t_lod.isActive():
                    self._t_lod.start()
            return m["v"], m["n"]
        datos = self._lod[clave]
        return (datos[1], datos[2]) if datos is not None else (m["v"], m["n"])

    def _calcular_lod(self):
        """B-335: las mallas gruesas pendientes se calculan en un proceso aparte (el mallador de OCC no suelta el GIL: en
        el hilo de la ventana o en otro hilo la trababa, 6 s con una bobina). Mientras tanto se dibuja la fina; si el
        proceso falla, la fina queda. Se repinta una vez por lote, al traerlo."""
        lote = self._lod_lote
        if lote is not None:
            hilo, pedidos, mallas = lote
            if hilo.is_alive():
                self._t_lod.start()
                return
            self._lod_lote = None
            for i, (clave, forma, _d, _a) in enumerate(pedidos):
                fina, v = self._cache.get(clave[0]), mallas.get(f"v{i}")
                if fina is None:
                    continue            # la pieza ya no está
                # Solo vale si ahorra triángulos (en una pieza de caras planas sale igual: no gasta memoria de la placa).
                self._lod[clave] = (forma, v, mallas[f"n{i}"]) if v is not None and 0 < len(v) < len(fina[1]) else None
            self.update()
        if self._lod_pendientes:
            pedidos = []
            for clave, (forma, defl, nivel) in self._lod_pendientes.items():
                f_defl, f_ang, _ = NIVELES_LOD[nivel - 1]
                pedidos.append((clave, forma, defl * f_defl, min(self.config.angular * f_ang, ANGULO_LOD_MAX)))
                self._lod[clave] = None         # mientras llega, la fina (y no se vuelve a pedir en cada cuadro)
            self._lod_pendientes = {}
            mallas = {}
            hilo = threading.Thread(target=_mallas_lod_aparte, args=(pedidos, mallas), daemon=True)
            self._lod_lote = (hilo, pedidos, mallas)
            hilo.start()
            self._t_lod.start()

    def triangulos_dibujados(self):
        """Triángulos de los cuerpos que se dibujan en el cuadro actual (con el detalle a la distancia)."""
        self._elegir_niveles()
        return sum(len(self._malla_dibujo(i, m)[0]) for i, m in enumerate(self._mallas)) // 3

    def set_perfiles(self, caras, mapa=None, caja=None):
        """Sombreado azul de los perfiles cerrados del boceto activo (como "Mostrar perfil" de Fusion).
        REN-10: todas las caras en un compuesto, una sola llamada al mallador, y sin normales (no se usan): GRANDE,
        1450 caras, 612 → 256 ms ya malladas."""
        caras = list(caras or [])
        tris = [t.reshape(-1, 3) for _, t in geo.teselar_por_cara(geo.compuesto(caras))] if caras else []
        self.set_perfiles_tris(np.concatenate(tris).astype(np.float32) if tris else np.zeros((0, 3), np.float32), mapa, caja)

    def set_perfiles_tris(self, tris, mapa=None, caja=None):
        """El mismo sombreado con los triángulos ya hechos (n × 3 float32; B-881: los malla el proceso aparte). Con `mapa` (boceto
        sobre una cara curva, P-76) se ponen sobre la cara y lo que sale de la `caja` de la hoja no se pinta (B-1423)."""
        if mapa is not None and len(tris):
            from ..nucleo.envolver import envolver_triangulos
            tris = envolver_triangulos(tris, mapa, caja=caja).astype(np.float32)
        self._perfiles = tris
        self.update()

    def set_plano_boceto(self, plano, opciones=None):
        self.plano_boceto = plano
        if opciones is not None:
            self.opciones_boceto = dict(opciones)
        if plano is None:
            self._perfiles = np.zeros((0, 3), np.float32)
        self.update()

    def _color(self, indice):
        if self.config.aspecto != "acero":
            return PALETA[indice % len(PALETA)]
        return colores_boceto.rgb("solido") if colores_boceto.propio("solido") else ACERO

    def _color_pieza(self, m):
        tipo = m["tipo"]
        if m.get("sin_pintar") and tipo in ("superficie", "malla") and colores_boceto.propio(tipo):
            return colores_boceto.rgb(tipo)
        return m["color"] or self._color(m["indice"])

    def _puntos_escena(self):
        """Los vértices que no traen su caja hecha: los bocetos y una malla cambiada después de `set_modelo`."""
        partes = [m["v"] for m in self._mallas if len(m["v"]) and _caja_hecha(m) is None]
        partes += [self._bocetos] if len(self._bocetos) else []
        return np.concatenate(partes) if partes else None

    def _caja_escena(self):
        """(mínimo, máximo) de lo que se muestra (cuerpos y bocetos), o None. Se calcula una vez por modelo: los
        efectos del suelo la piden en cada cuadro y recorrer todos los vértices costaba ~6 ms con 55 000 triángulos."""
        mallas, bocetos, caja = self._caja_cache
        if mallas is not self._mallas or bocetos is not self._bocetos:   # las dos listas se reemplazan, no se tocan
            # B-335: cada cuerpo trae su caja de `datos_cuerpo` (al abrir, hecha en otro hilo): recorrer acá los 1,9 M
            # de vértices de un STEP trababa la ventana 0,3 s antes del primer cuadro
            cajas = [c for m in self._mallas if len(m["v"]) and (c := _caja_hecha(m)) is not None]
            pts = self._puntos_escena()
            cajas += [] if pts is None else [(pts.min(axis=0), pts.max(axis=0))]
            caja = (np.min([c[0] for c in cajas], axis=0), np.max([c[1] for c in cajas], axis=0)) if cajas else None
            self._caja_cache = (self._mallas, self._bocetos, caja)
        return caja

    # ------------------------------------------------------------ cámara
    def _fijar_direccion(self, azimut, elevacion):
        a, e = math.radians(azimut), math.radians(elevacion)
        atras = np.array([math.cos(e) * math.cos(a), math.cos(e) * math.sin(a), math.sin(e)])
        derecha = np.cross((0.0, 0.0, 1.0), atras)
        if np.linalg.norm(derecha) < 1e-9:
            derecha = self.R[0]
        derecha = _normalizar(derecha)
        self.R = np.array([derecha, np.cross(atras, derecha), atras])

    @property
    def azimut(self):
        b = self.R[2]
        return math.degrees(math.atan2(b[1], b[0]))

    @azimut.setter
    def azimut(self, valor):
        self._fijar_direccion(valor, self.elevacion)

    @property
    def elevacion(self):
        return math.degrees(math.asin(max(-1.0, min(1.0, self.R[2][2]))))

    @elevacion.setter
    def elevacion(self, valor):
        self._fijar_direccion(self.azimut, valor)

    @property
    def ortografica(self):
        c = self.config.camara
        return self.forzar_orto or c == "ortografica" or (c == "persp_orto_caras" and self._orto_cara)

    def set_ortografica(self, valor):
        self.config.camara = "ortografica" if valor else "perspectiva"
        self.update()

    def set_camara(self, modo):
        self.config.camara = modo
        self.update()

    def vista(self, nombre, encuadrar=True):
        """Vista estándar. Con `encuadrar=False` (clic en el cubo) solo cambia la dirección: el punto mirado y la escala se conservan."""
        self._cancelar_animacion()
        propia = self.vistas_cara.get(nombre)
        if propia:
            self.R = np.array(propia["R"], float)
        else:
            self._fijar_direccion(*VISTAS[nombre])
        self._orto_cara = nombre in VISTAS_CARAS
        if encuadrar:
            self.encuadrar()
        else:
            self.update()

    def vista_inicio(self):
        """La casita del ViewCube: la vista Inicio elegida (ajustada a la escena o a distancia fija) o la isométrica."""
        h = self.home
        if not h:
            return self.vista("iso")
        self._cancelar_animacion()
        self.R = np.array(h["R"], float)
        self._orto_cara = False
        if h.get("modo") == "distancia_fija":
            self.objetivo, self.distancia = np.array(h["objetivo"], float), float(h["distancia"])
            self.update()
        else:
            self.encuadrar()

    def vista_actual(self, modo="ajustar"):
        """La cámara de ahora, para guardarla como Inicio."""
        return {"R": self.R.tolist(), "objetivo": self.objetivo.tolist(), "distancia": float(self.distancia), "modo": modo}

    def vista_direccion(self, direccion, encuadrar=True):
        """Vista desde una arista o un vértice del ViewCube: `direccion` = hacia dónde está el ojo, con Z arriba
        (p. ej. (1, -1, 1) es la isométrica). `encuadrar=False` conserva el punto mirado y la escala."""
        self._cancelar_animacion()
        x, y, z = (float(c) for c in direccion)
        self._fijar_direccion(math.degrees(math.atan2(y, x)), math.degrees(math.atan2(z, math.hypot(x, y))))
        self._orto_cara = False
        if encuadrar:
            self.encuadrar()
        else:
            self.update()

    def poner_rotacion(self, R):
        """Pone el marco de la cámara (filas: derecha, arriba, atrás) sin mover el encuadre: los giros de 90° del
        ViewCube. Queda mirando una cara, como una vista estándar."""
        self._cancelar_animacion()
        self.R = np.array(R, float)
        self._orto_cara = True
        self.update()

    # ------------------------------------------------------------ vistas animadas
    DURACION_VISTA_S = temas.DURACION_ANIM_MS / 1000

    def _camara(self):
        return {"R": self.R.tolist(), "objetivo": self.objetivo.tolist(), "distancia": float(self.distancia),
                "fov": float(self.fov), "ortografica": False}

    def _poner_camara(self, c):
        self.R, self.objetivo, self.distancia = np.array(c["R"], float), np.array(c["objetivo"], float), c["distancia"]

    def animar_vista(self, cambio):
        """Hace `cambio()` (una vista, «mirar a» o «ajustar», que mueve la cámara de golpe) como una transición de
        150 ms (`temas.DURACION_ANIM_MS`), como «Animate view transitions» de Fusion. Sin la preferencia, o en pruebas, es instantáneo; cualquier
        orbitar, desplazar, zoom o clic la corta donde está. Solo órdenes del usuario: las herramientas de la API no pasan por acá."""
        self._cancelar_animacion()
        if not (self.config.animar_vistas and self.isVisible()) or os.environ.get("OMNICAD_SIN_ANIMACION"):
            cambio()
            return
        c0, orto0 = self._camara(), self._orto_cara
        cambio()
        c1, orto1 = self._camara(), self._orto_cara
        if c0 == c1:
            return
        self._poner_camara(c0)
        self._orto_cara = orto0             # shortcut: el cambio de caras ortográficas ocurre al final, no a mitad del giro
        self._animacion = (c0, c1, orto1, time.perf_counter())
        self._t_animacion.start()
        self.update()

    def _paso_animacion(self):
        from ..nucleo.animacion import interpolar_camara, suavizado
        c0, c1, orto1, inicio = self._animacion
        f = (time.perf_counter() - inicio) / self.DURACION_VISTA_S
        if f >= 1.0:
            self._poner_camara(c1)
            self._orto_cara = orto1
            self._cancelar_animacion(final=True)
        else:
            self._poner_camara(interpolar_camara(c0, c1, suavizado(f)))
        self.update()

    def _cancelar_animacion(self, final=False):
        """Corta la transición donde está (sin saltos). Con `final` ya llegó al destino."""
        if self._animacion is None:
            return
        self._t_animacion.stop()
        self._animacion = None
        if not final:
            self._orto_cara = False         # a mitad de camino no se mira de frente a ninguna cara

    def terminar_animacion(self):
        """Llega al destino de inmediato (capturas de pantalla)."""
        if self._animacion is not None:
            c1, orto1 = self._animacion[1], self._animacion[2]
            self._poner_camara(c1)
            self._orto_cara = orto1
            self._cancelar_animacion(final=True)
            self.update()

    def mirar_a_plano(self, plano):
        """Cámara perpendicular al plano, con su eje u a la derecha y v hacia arriba ("Mirar a")."""
        self._cancelar_animacion()
        self.R = np.array([plano.u, plano.v, plano.normal], float)
        self.objetivo = self.objetivo - plano.normal * float((self.objetivo - plano.origen) @ plano.normal)
        self._orto_cara = True
        self.update()

    def set_modo(self, modo):
        if modo != self.modo:
            self.modo = modo
            self._hover = None
            cursores = {"encuadre": Qt.OpenHandCursor, "orbita": Qt.SizeAllCursor, "zoom": Qt.SizeVerCursor,
                        "ventana": Qt.CrossCursor, "mirar": Qt.PointingHandCursor, "elegir_plano": Qt.PointingHandCursor,
                        "sel_ventana": Qt.CrossCursor, "sel_libre": Qt.CrossCursor, "sel_pintura": Qt.PointingHandCursor}
            self.setCursor(cursores.get(modo, Qt.ArrowCursor))
            # P-468: al elegir plano se marca el origen (0, 0, 0), de donde parte el boceto
            self.set_capa("origen_plano", [("puntos", np.zeros((1, 3)), _color_plano(), 12)] if modo == "elegir_plano" else None)
            self.modo_cambiado.emit(modo)
            self.update()

    def encuadrar(self, puntos=None):
        self._cancelar_animacion()
        caja = self._caja_escena() if puntos is None else (np.min(puntos, axis=0), np.max(puntos, axis=0))
        if caja is None:
            self.objetivo, self.distancia = np.zeros(3), 250.0
        else:
            mn, mx = caja
            self.objetivo = (mn + mx) / 2
            esquinas = np.array([(x, y, z) for x in (mn[0], mx[0]) for y in (mn[1], mx[1])
                                 for z in (mn[2], mx[2])])
            ancho, alto, profundidad = np.max(np.abs((esquinas - self.objetivo) @ self.R.T), axis=0)
            aspecto = max(self.width(), 1) / max(self.height(), 1)
            angulo = math.radians(self.fov) / 2
            tangente = math.tan(angulo)
            self.distancia = max(max(ancho / (tangente * aspecto), alto / tangente) + profundidad,
                                 1.0 / math.sin(angulo)) * 1.1
        self.update()

    def orbitar(self, dx, dy):
        """Gira la cámara alrededor del centro de giro: ese punto no se mueve en la pantalla (B-398)."""
        self._cancelar_animacion()
        centro, R0 = self.centro_giro(), self.R.copy()
        desde_centro = R0 @ (self.objetivo - centro)          # el objetivo, visto desde el centro en el marco de la cámara
        self._girar(dx, dy)
        self.objetivo = centro + self.R.T @ desde_centro
        self.update()

    def _girar(self, dx, dy):
        k = math.radians(0.4)
        self._orto_cara = False
        if self.config.tipo_orbita == "restringida":
            self._fijar_direccion(self.azimut - dx * 0.4, max(-89.9, min(89.9, self.elevacion + dy * 0.4)))
        else:
            # Órbita libre: girar el marco de la cámara sobre sus propios ejes (arriba y derecha).
            q = rotacion(self.R[1], -dx * k) @ rotacion(self.R[0], -dy * k)
            self.R = self.R @ q.T
            u, b = self.R[1], _normalizar(self.R[2])
            d = _normalizar(np.cross(u, b))
            self.R = np.array([d, np.cross(b, d), b])

    def px_por_mm(self):
        return max(self.height(), 1) / (2 * self.distancia * math.tan(math.radians(self.fov) / 2))

    def desplazar(self, dx, dy):
        self._cancelar_animacion()
        escala = 1.0 / self.px_por_mm()
        self.objetivo = self.objetivo - self.R[0] * dx * escala + self.R[1] * dy * escala
        self.update()

    def acercar(self, pasos, pos=None):
        self._cancelar_animacion()
        if self.config.invertir_zoom:
            pasos = -pasos
        factor = ZOOM_MUESCA ** -pasos
        nueva = max(0.5, min(1e6, self.distancia * factor))
        if pos is not None:   # zoom hacia el cursor, como Fusion
            p = self.punto_focal(pos)
            if p is not None:
                self.objetivo = self.objetivo + (p - self.objetivo) * (1 - nueva / self.distancia)
        self.distancia = nueva
        self.update()

    def ojo(self):
        return self.objetivo + self.R[2] * self.distancia

    def matriz_vista(self):
        m = np.identity(4)
        m[:3, :3] = self.R
        m[:3, 3] = -self.R @ self.ojo()
        return m

    def _matrices(self):
        w, h = max(self.width(), 1), max(self.height(), 1)
        aspecto = w / h
        cerca, lejos = self.distancia * 0.01, self.distancia * 20 + 1000
        if self.ortografica:
            medio_alto = self.distancia * math.tan(math.radians(self.fov) / 2)
            proy = ortografica(medio_alto * aspecto, medio_alto, -lejos, lejos)
        else:
            proy = perspectiva(self.fov, aspecto, cerca, lejos)
        return proy, self.matriz_vista()

    def matriz_mvp(self):
        proy, vista = self._matrices()
        return proy @ vista

    # ------------------------------------------------------------ pantalla ↔ mundo
    def proyectar(self, p, mvp=None):
        """Punto 3D → posición en el widget (QPointF), o None si queda detrás de la cámara."""
        c = (mvp if mvp is not None else self.matriz_mvp()) @ np.array([p[0], p[1], p[2], 1.0])
        if c[3] <= 1e-9:
            return None
        return QPointF((c[0] / c[3] + 1) / 2 * self.width(), (1 - c[1] / c[3]) / 2 * self.height())

    def rayo(self, pos):
        inv = np.linalg.inv(self.matriz_mvp())
        x = 2 * pos.x() / max(self.width(), 1) - 1
        y = 1 - 2 * pos.y() / max(self.height(), 1)
        a, b = inv @ np.array([x, y, -1.0, 1.0]), inv @ np.array([x, y, 1.0, 1.0])
        a, b = a[:3] / a[3], b[:3] / b[3]
        return a, _normalizar(b - a)

    def interseccion_plano(self, pos, plano):
        o, d = self.rayo(pos)
        den = float(d @ plano.normal)
        if abs(den) < 1e-9:
            return None
        return o + d * float((plano.origen - o) @ plano.normal) / den

    def punto_focal(self, pos):
        """Punto bajo el cursor en el plano perpendicular a la vista que pasa por el objetivo."""
        return self.interseccion_plano(pos, geo.Plano.desde_marco(self.objetivo, self.R[2], self.R[0]))

    def paso_rejilla(self, minimo_px=14):
        cfg = self.config
        if cfg.rejilla_fija:
            mayor, sub = cfg.rejilla_fija
            return mayor / max(1, sub)
        u = 1.0 / formato.longitud(1.0)     # mm por unidad del documento: el paso es redondo en ella (en in, 0,5 y no 0,39)
        if cfg.rejilla_bloqueada:
            if not cfg.paso_bloqueado:      # P-197: bloqueada al abrir (preferencia): se fija en el paso del primer uso
                cfg.paso_bloqueado = paso_lindo(minimo_px / self.px_por_mm() / u) * u
            return cfg.paso_bloqueado
        return paso_lindo(minimo_px / self.px_por_mm() / u) * u

    def subdivisiones_rejilla(self):
        """Pasos entre dos líneas mayores: las subdivisiones de la rejilla fija (Parámetros de rejilla); si no, 5."""
        return max(1, int(self.config.rejilla_fija[1])) if self.config.rejilla_fija else 5

    # ------------------------------------------------------------ elegir planos y caras
    def _lado_planos(self):
        """Lado predeterminado en mm: proporción de origen de B-762 con el mínimo de B-931. Sin nada dibujado no hay
        con qué comparar: miden lo mismo en pantalla con cualquier zoom, para poder clicarlos (B-2396)."""
        caja = self._caja_escena()
        if caja is None:
            lado = PX_PLANO_VACIO / self.px_por_mm()
        else:
            lado = max(10.0, 0.4 * float(np.max(caja[1] - caja[0])))
        return lado * {"chico": 0.75, "normal": 1.0, "grande": 1.5}.get(
            self.config.tamano_planos, 1.0)

    def _tam_planos(self):
        """Escala de la vista para ejes y contornos extendidos, no para los planos predeterminados."""
        return self.distancia * 0.22

    def eligiendo_planos(self):
        """True solo al pedir un plano de boceto (Crear boceto / redefinir su plano). En Fusion los planos de
        origen son una opción más entre caras planas y planos de trabajo: no se agrandan ni tapan la pieza al
        abrir un comando cuyo campo solo acepta un plano entre otras referencias (B-626)."""
        return self.modo == "elegir_plano" or self.pide_plano

    def plano_visible(self, ref):
        cfg, vis = self.config, self.config.visibilidad
        if ref in ("XY", "XZ", "YZ"):
            return bool(vis["planos_origen"] and cfg.origen.get(ref.lower()))
        return bool(vis["planos_usuario"])

    def planos_elegibles(self):
        """Planos que se pueden elegir: (ref, plano, rectángulo en uv)."""
        lado = self._lado_planos()
        salida = [(n, geo.Plano(n), (0.0, 0.0, lado, lado)) for n in ("XY", "XZ", "YZ")]
        for ident, _nombre, pl in self.config.planos_usuario:
            limites, extendido = self._medida(ident)
            if limites is None:
                if extendido:
                    cu, cv = pl.a_uv(self.objetivo)
                    radio = self._tam_planos() * ESCALA_EXTENDIDO
                else:
                    caja = self._caja_escena()
                    cu, cv = pl.a_uv(pl.origen if caja is None else (caja[0] + caja[1]) / 2)
                    radio = lado / 2
                limites = (cu - radio, cv - radio, cu + radio, cv + radio)
            salida.append((ident, pl, limites))
        return salida

    def _medida(self, ident):
        """(límites, extendido) con que se dibuja un plano o eje de construcción: Extendido llena la vista."""
        m = self.config.medidas.get(ident) or {}
        extendido = m.get("redimensionar") == "extendido"
        return (None if extendido else m.get("limites")), extendido

    def segmento_eje(self, ident, p, d):
        """Extremos con que se dibuja un eje de construcción."""
        limites, extendido = self._medida(ident)
        L = self._tam_planos() * 1.4 * (ESCALA_EXTENDIDO if extendido else 1.0)
        t0, t1 = limites if limites is not None else (-L, L)
        return p + d * t0, p + d * t1

    def etiquetas_planos(self):
        """[(nombre, punto 3D)] de los planos visibles cuyo nombre va en el lienzo, en una esquina de su cuadro."""
        return [(nombre, pl.a_3d(r[2], r[3])) for _ref, nombre, pl, r in self._planos_con_nombre()]

    def _planos_con_nombre(self):
        """[(ref, nombre, plano, rectángulo en uv)] de los de `etiquetas_planos`; el nombre va en la esquina (u1, v1)."""
        cfg, vis = self.config, self.config.visibilidad
        nombres = {i: n for i, n, _pl in cfg.planos_usuario}
        salida = []
        for ref, pl, rect in self.planos_elegibles():
            origen = ref in ("XY", "XZ", "YZ")
            if (self.plano_visible(ref) and not self._plano_secundario(pl)
                    and vis.get("nombres_planos_origen" if origen else "nombres_planos_construccion")):
                salida.append((ref, ref if origen else nombres[ref], pl, rect))
        return salida

    def _plano_por_su_nombre(self, q, mvp, o, d):
        """B-934: el nombre se pinta encima de las piezas: clicarlo elige su plano aunque esté entero adentro de una.
        (ref, plano, rectángulo) del nombre bajo `q` (píxeles), o None; con dos encimados gana el más cercano."""
        fm = self._nombres_planos.fontMetrics()
        for ref, nombre, pl, (u0, v0, u1, v1) in sorted(self._planos_con_nombre(),
                                                       key=lambda f: float((f[2].a_3d(*f[3][2:]) - o) @ d)):
            s, ok = self._a_pantalla(pl.a_3d(u1, v1), mvp)
            x, y = round(s[0][0]) + 4, round(s[0][1]) - 4               # donde lo escribe EtiquetasPlanos
            if ok[0] and 0 <= q[0] - x <= fm.horizontalAdvance(nombre) and -fm.ascent() <= q[1] - y <= fm.descent():
                return ref, pl, (u0, v0, u1, v1)
        return None

    def _plano_secundario(self, plano):
        """En edición cuenta la coincidencia geométrica, no la identidad del marco del boceto."""
        activo = self.plano_boceto
        return activo is not None and (
            abs(activo.normal @ plano.u) > 1e-6 or abs(activo.normal @ plano.v) > 1e-6
            or abs(activo.normal @ (plano.origen - activo.origen)) > 1e-6
        )

    def _tooltip_plano(self, hover, e):
        """B-762: el plano bajo el cursor dice su nombre junto al cursor (Fusion); sobre una cara o fuera, sin cartel."""
        if hover is None or hover[0] != "plano":
            QToolTip.hideText()
            return
        nombres = {i: n for i, n, _pl in self.config.planos_usuario}
        QToolTip.showText(e.globalPosition().toPoint(), nombres.get(hover[1], f"Plano {hover[1]}"), self)

    def _elegir_separado(self, pos):
        choque = self.cuerpo_bajo_cursor(pos)
        if choque is None:
            return None
        cid, punto = choque
        o, d = self.rayo(pos)
        return {"tipo": "cuerpo", "ref": {"tipo": "cuerpo", "cuerpo": cid}, "cuerpo": cid, "forma": self._formas[cid],
                "punto": punto, "t": float((punto - o) @ d),
                "dibujo": [("tris", self.triangulos_cuerpo(cid), None, 0.35)]}   # F5: en su lugar real; se corre al pintar

    def _prims_hover(self):
        """El resalte bajo el cursor; con «Separar», donde se ve la pieza. El hit guarda su lugar real: si no, al apagar
        «Separar» o abrir un comando quedaba una copia azul donde estaba corrida."""
        prims = self._hover_ent["dibujo"]
        matriz = self.transformaciones.get(self._hover_ent.get("cuerpo")) if self.separado else None
        if matriz is None:
            return prims
        corrido = np.asarray(matriz, float)[:3, 3].astype(np.float32)
        return [(t, p + corrido, *resto) for t, p, *resto in prims]

    def _datos_pick(self, cid):
        forma = self._formas[cid]
        if id(forma) not in self._pick and es_malla(forma):
            # Las mallas se eligen enteras (cuerpo): no tienen caras B-rep para referenciar.
            tris = np.asarray(forma.vertices, float)[np.asarray(forma.caras, int)]
            self._pick[id(forma)] = ([], tris, np.zeros(len(tris), int))
        if id(forma) not in self._pick:
            caras = geo.teselar_por_cara(forma, self._deflexion(forma), self.config.angular, liso=True)   # la que se ve
            if caras:
                tris = np.concatenate([t for _, t in caras])
                indice = np.concatenate([np.full(len(t), i) for i, (_, t) in enumerate(caras)])
            else:
                tris, indice = np.zeros((0, 3, 3)), np.zeros(0, int)
            self._pick[id(forma)] = ([c for c, _ in caras], tris, indice)
        return self._pick[id(forma)]

    def _entra_en_caja(self, cid, o, d, limite):
        """¿El cuerpo tiene triángulos y el rayo entra en su caja antes de `limite`? (lo que ya tapa otra cosa no se
        prueba)."""
        _lista, tris, _indice = self._datos_pick(cid)
        if not len(tris):
            return False
        clave = ("caja_tris", id(self._formas[cid]))
        if clave not in self._pick:
            v = tris.reshape(-1, 3)
            self._pick[clave] = caja_columnas(v)
        return rayo_caja(o, d, *self._pick[clave]) < limite

    def _rayo_cuerpo(self, cid, o, d, limite=math.inf):
        """Distancias del rayo a cada triángulo del cuerpo, o None si no tiene triángulos o el rayo no entra en su
        caja antes de `limite`."""
        if not self._entra_en_caja(cid, o, d, limite):
            return None
        return rayo_triangulos(o, d, self._datos_pick(cid)[1])

    def _capas_en_orden(self):
        """Las capas en el orden en que se pintan: las tapas de los análisis van primero, porque son traslúcidas y
        pintadas después apagaban la flecha y el giro de la sección (B-2343)."""
        return sorted(self._capas.items(), key=lambda capa: capa[0] != "analisis")

    def _planos_corte(self, cid=None):
        """[(normal, punto)] que recortan los cuerpos al dibujarlos: el «Corte» del boceto y el análisis de sección.
        Queda lo de detrás del plano, normal·(x - punto) <= 0. Con `cid`, solo los que alcanzan a ese cuerpo."""
        planos = self.cortes[:4]
        planos = list(planos) if cid is None else cortes_de_cuerpo(planos, self.cortes_de, cid)
        if self.plano_boceto is not None and self.opciones_boceto.get("corte"):
            planos.insert(0, (self.plano_boceto.normal, self.plano_boceto.origen))
        return [(np.asarray(n, float), np.asarray(o, float)) for n, o in planos]

    def _recortar_gl(self, cid):
        """Antes de dibujar el cuerpo `cid`: apaga los planos de recorte que no lo alcanzan y prende los que sí."""
        for i, de in enumerate(self._recorte_gl):
            if de is not None:
                (GL.glEnable if cid in de else GL.glDisable)(GL.GL_CLIP_PLANE0 + i)

    def _primer_rayo_cuerpo(self, cid, o, d, limite=math.inf):
        """(t, índice del triángulo) del primero que corta el rayo en el cuerpo, o None si no entra en su caja antes
        de `limite`. Con Rust usa un BVH del cuerpo guardado en `_pick`."""
        if not self._entra_en_caja(cid, o, d, limite):
            return None
        return primer_rayo_triangulos(o, d, self._datos_pick(cid)[1], self._pick, ("bvh", id(self._formas[cid])))

    def _choque_dibujado(self, cid, o, d, limite, cortes, tol):
        """Como `_primer_rayo_cuerpo` pero solo en el tramo que el corte deja dibujado: lo de adelante del plano no
        tapa ni se elige (B-569, B-576). `cortes` de `_planos_corte()`."""
        t0, t1 = 0.0, limite
        for n, p0 in cortes:                    # se dibuja donde t·(n·d) <= n·(p0 - o)
            dn, s = float(n @ d), float(n @ (p0 - o))
            if abs(dn) < 1e-12:
                t1 = t1 if s >= 0 else -math.inf
            elif dn > 0:
                t1 = min(t1, s / dn)
            else:
                t0 = max(t0, s / dn)
        t0, t1 = max(0.0, t0 - tol), t1 + tol     # la cara sobre el plano del corte (boceto en una cara) sigue
        c = self._primer_rayo_cuerpo(cid, o + d * t0, d, t1 - t0) if t0 < t1 else None
        return None if c is None or c[0] + t0 > t1 else (c[0] + t0, c[1])

    @property
    def _sin_capturar(self):
        """Hay componentes dibujados fuera de su lugar: elegir y resaltar, que miran el modelo, quedan en pausa."""
        return self.arrastre is not None and self.arrastre.mostrado

    def cancelar_arrastre(self):
        self._arrastrando = False
        self.arrastre.cancelar()

    def _soltar_arrastre(self):
        self._arrastrando = False
        self.arrastre.soltar()
        self._presion, self._boton, self._accion = None, None, None

    def cuerpo_bajo_cursor(self, pos):
        """(id de cuerpo, punto 3D) del primero bajo el cursor tal como se dibuja, con `transformaciones`; o None."""
        o, d = self.rayo(pos)
        tol = max(self.distancia * 3e-3, 1e-3)
        mejor_t, mejor = math.inf, None
        for cid in self._formas:
            cortes = self._planos_corte(cid)
            m = self.transformaciones.get(cid)
            inv = None if m is None else np.linalg.inv(m)
            # los planos de corte son del mundo: al espacio del cuerpo para mirar su rayo (B-576)
            planos = cortes if inv is None else [(inv[:3, :3] @ n, inv[:3, :3] @ p0 + inv[:3, 3]) for n, p0 in cortes]
            choque = self._choque_dibujado(cid, *((o, d) if inv is None else (inv[:3, :3] @ o + inv[:3, 3],
                                              inv[:3, :3] @ d)), mejor_t, planos, tol)
            if choque is not None and choque[0] < mejor_t:
                mejor_t, mejor = choque[0], cid
        return None if mejor is None else (mejor, o + d * mejor_t)

    def elegir(self, pos, planos=True, caras=True):
        """Lo que hay bajo el cursor: {"ref", "plano", "marco", "tris"} (plano None = cara no plana); en una cara
        plana además "cara_ref", su referencia persistente (el boceto sobre la cara la sigue con ella)."""
        o, d = self.rayo(pos)
        mejor_t, mejor = np.inf, None
        if planos and self.eligiendo_planos():                 # P-224: el nombre del plano también lo elige
            con_nombre = self._plano_por_su_nombre(np.array([pos.x(), pos.y()], float), self.matriz_mvp(), o, d)
            if con_nombre is not None:
                return {"ref": con_nombre[0], "plano": con_nombre[1], "marco": None, "tris": None}
        if planos:
            # P-468: al pedir un plano, la zona de clic crece ~12 px a cada lado (solo el acierto; el dibujo no cambia)
            mar = 12.0 / self.px_por_mm() if self.eligiendo_planos() else 0.0
            for ref, pl, (u0, v0, u1, v1) in self.planos_elegibles():
                den = float(d @ pl.normal)
                if abs(den) < 1e-9:
                    continue
                t = float((pl.origen - o) @ pl.normal) / den
                u, v = pl.a_uv(o + d * t)
                if u0 - mar <= u <= u1 + mar and v0 - mar <= v <= v1 + mar and t < mejor_t:
                    mejor_t, mejor = t, {"ref": ref, "plano": pl, "marco": None, "tris": None}
        # B-762: al pedir un plano, el apuntado gana a las caras planas. B-2201: no a una cara curva que lo tape.
        apuntado, plana = mejor if self.eligiendo_planos() else None, False
        if caras:
            tol = max(self.distancia * 3e-3, 1e-3)
            for cid in self._formas:
                choque = self._choque_dibujado(cid, o, d, mejor_t, self._planos_corte(cid), tol)
                if choque is None:
                    continue
                t, i = choque
                lista, tris, indice = self._datos_pick(cid)
                if t < mejor_t - 1e-6:
                    cara = lista[indice[i]]
                    pl = geo.plano_de_cara(cara)
                    ancla, plana = None, pl is not None
                    if pl is None and self.eligiendo_planos():      # P-76: un cilindro o un cono sirve; su hoja nace donde se tocó
                        from ..nucleo.envolver import hoja_de_cara_curva
                        pl, ancla = hoja_de_cara_curva(cara, o + d * t)
                    mejor_t = t
                    mejor = {"ref": "cara" if pl is not None else None, "plano": pl,
                             "marco": pl.marco() if pl is not None else None,
                             "cara_ref": self._referencia(cid, cara) if pl is not None else None,
                             "tris": tris[indice == indice[i]].reshape(-1, 3).astype(np.float32), "cuerpo": cid}
                    if ancla is not None:
                        mejor["ancla"] = ancla
        return apuntado if apuntado is not None and plana else mejor

    # ------------------------------------------------------------ selección de entidades (diálogos de comando)
    def set_filtro(self, filtros):
        """Activa la selección en la vista con esos filtros (None la apaga). Con filtro, un clic emite
        `entidad_elegida` y lo que está bajo el cursor se resalta en celeste, como en Fusion."""
        self.filtro = set(filtros) if filtros else None
        # con perfiles elegibles, una letra resalta (y elige) todo su texto; el panel lo apaga en campos de uno solo
        self.texto_entero = bool(self.filtro and "perfil" in self.filtro)
        self.cuerpo_primero = False      # B-2576: lo vuelve a prender la tarjeta para su campo activo
        if self.filtro is None:
            self.cuerpos_de_previa = frozenset()
            self.formas_para_elegir = self.formas_de_vertices = None
        self._hover_ent = self._sobre_avisado = None
        self._marcas_forzado = None
        self._capas.pop("forzado", None)
        self.update()

    def _huecos_texto(self, br):
        """ids (de objeto) de los perfiles de `br` que son huecos de letras de sus textos (la «o», la «a»…)."""
        clave = ("huecos", id(br))
        if clave not in self._pick:
            textos = [c.id for c in br.boceto.curvas.values() if c.tipo == "texto"]
            huecos = set()
            if textos:
                from ..nucleo.perfiles import partes_de_texto
                huecos = {id(p) for p in partes_de_texto(br.perfiles, textos)[1]}
            self._pick[clave] = huecos
        return self._pick[clave]

    def es_hueco_texto(self, hit, estado=None):
        """True si `hit` es el hueco de una letra de un texto (la «o», la «a»…): eso no se elige. `estado`: donde
        buscar el boceto (por defecto, los bocetos visibles)."""
        ref = hit.get("ref") if hit else None
        if not ref or ref.get("tipo") != "perfil":
            return False
        bocetos = list(estado.bocetos.values()) if estado is not None else self._bocetos_visibles()
        br = next((b for b in bocetos if b.op_id == ref.get("boceto")), None)
        if br is None:
            return False
        huecos = self._huecos_texto(br)
        if not huecos:
            return False
        # el perfil de la referencia, como lo busca el timeline: misma firma y el centro más cercano
        firma = sorted(ref.get("firma") or [])
        c = np.asarray(ref.get("centroide") or (0.0, 0.0), float)
        mismos = [p for p in br.perfiles if sorted(p.firma) == firma]
        if not mismos:
            return False
        p = min(mismos, key=lambda x: float(np.linalg.norm(np.asarray(x.centroide_uv, float) - c)))
        return id(p) in huecos

    def hits_texto(self, hit):
        """Si `hit` es un perfil de una letra, los hits de TODAS las letras de ese texto (sin los huecos de la «o», la
        «a»…), como al elegir un texto en Fusion. None si no lo es."""
        ref = hit.get("ref") if hit else None
        if not ref or ref.get("tipo") != "perfil":
            return None
        br = next((b for b in self._bocetos_visibles() if b.op_id == ref.get("boceto")), None)
        firma = set(ref.get("firma") or [])
        if br is None or not firma:
            return None
        textos = sorted(c for c in firma if c in br.boceto.curvas and br.boceto.curvas[c].tipo == "texto")
        if not textos:
            return None
        clave = ("letras", id(br), tuple(textos))
        if clave not in self._pick:
            from ..nucleo.perfiles import letras_de_texto
            from ..timeline.operaciones import OpExtrusion
            self._pick[clave] = [({"tipo": "perfil", "boceto": br.op_id, **OpExtrusion.referencia_perfil(p, br)}, p.cara, p)
                                 for p in letras_de_texto(br.perfiles, textos)]
        letras = self._pick[clave]
        # por firma y centro: una referencia sin «texto» (H2) sigue siendo la de esa letra
        if all((r["firma"], r["centroide"]) != (ref["firma"], ref.get("centroide")) for r, _, _ in letras):
            return None
        return [{"tipo": "perfil", "ref": r, "dibujo": [("tris", (self._tris_perfil(cara) if getattr(br, "mapa", None) is None
                                                                 else self._tris_de_perfil(p, br)).reshape(-1, 3), None, 0.45)],
                 "t": hit.get("t"), "punto": hit.get("punto")} for r, cara, p in letras]

    def set_capa(self, nombre, primitivas):
        """Capas de dibujo encima del modelo: [("tris", Nx3, color, alfa) | ("lineas", segmentos Nx3, color,
        ancho) | ("puntos", Nx3, color, tamaño) | ("rayado", triángulos de una tapa, color, plano)]. Lista vacía o None
        borra la capa."""
        if nombre == "analisis":
            self._rayados = {}
        if primitivas:
            self._capas[nombre] = list(primitivas)
        else:
            self._capas.pop(nombre, None)
        self.update()

    def set_cotas_bocetos(self, bocetos):
        """P-23e2: las cotas de los bocetos terminados que se eligió mostrar: [BocetoResuelto]. Líneas de cota y su valor
        como rótulos anclados (la capa «cotas_bocetos»); lista vacía las borra."""
        from .cotas_visor import marcas
        lineas, rotulos = [], []
        for br in bocetos:
            for segmentos, ancla, texto in marcas(br.boceto):
                lineas.extend(_polilinea_en_plano(br.plano, [a, b]) for a, b in segmentos)
                rotulos.append((br.plano.a_3d(*ancla), texto))
        self.set_capa("cotas_bocetos", [("lineas", _segmentos(lineas), (0.95, 0.85, 0.3), 1.5)] if lineas else None)
        self.set_etiquetas("cotas_bocetos", rotulos)

    def set_resalte_contorno(self, activo):
        """Con `activo`, la selección y el cursor se resaltan solo con el contorno (sin el relleno translúcido que
        tapa el color): así se ve el color real mientras se lo elige."""
        activo = bool(activo)
        if activo != self.resalte_contorno:
            self.resalte_contorno = activo
            self.update()

    def _contorno(self, tris):
        if len(self._contornos) > 32:
            self._contornos.clear()
        if id(tris) not in self._contornos:
            self._contornos[id(tris)] = (tris, contorno_de_triangulos(tris))     # guarda `tris`: su id no se reutiliza
        return self._contornos[id(tris)][1]

    def _silueta(self, tris):
        """La silueta de una capa «silueta» desde la cámara actual; las aristas se sueldan una sola vez."""
        guardado = self._siluetas.get(id(tris))
        if guardado is None:
            if len(self._siluetas) > 32:
                self._siluetas.clear()
            v = np.asarray(tris, float).reshape(-1, 3, 3)
            guardado = self._siluetas[id(tris)] = (tris, _aristas_soldadas(v), v.mean(axis=1))
        _tris, aristas, centros = guardado
        return silueta_de_triangulos(aristas, centros, self.R[2] if self.ortografica else self.ojo() - centros)

    def set_etiquetas(self, nombre, etiquetas, dibujo=None):
        """Textos anclados a puntos 3D encima del modelo (el valor de una cota guía de Medir): [(punto, texto)].
        Siguen al punto al mover la cámara; lista vacía o None las borra. Cada una puede traer un tercer valor, un QSS
        que se suma al del tema (letra y fondo de un rótulo de plugin, SDK 1.81). Van en un QLabel hijo del visor, como las
        cajas de valor de los manipuladores, porque el dibujo OpenGL del visor no tiene texto. `dibujo` (P-624): el widget
        que pinta las rayas de estos rótulos y dice dónde va cada uno (`centro(i, ancho, alto)`)."""
        if viejo := self._dibujos.pop(nombre, None):
            viejo.hide()
            viejo.setParent(None)
            viejo.deleteLater()
        for _p, etiqueta in self._etiquetas.pop(nombre, []):
            etiqueta.hide()
            etiqueta.setParent(None)              # deja de ser hija ya mismo (no espera al bucle de eventos)
            etiqueta.deleteLater()
        if etiquetas:
            from PySide6.QtWidgets import QLabel
            lista = []
            if dibujo is not None:
                self._dibujos[nombre] = dibujo
            for i, (punto, texto, *extra) in enumerate(etiquetas):
                etiqueta = QLabel(str(texto), self, objectName="etiqueta_cota")
                etiqueta.setAttribute(Qt.WA_TransparentForMouseEvents)
                etiqueta.setProperty("qss_extra", extra[0] if extra else "")
                etiqueta.setStyleSheet(qss_etiqueta() + etiqueta.property("qss_extra"))
                etiqueta.adjustSize()
                etiqueta.lugar = partial(dibujo.centro, i) if dibujo is not None else None
                lista.append((np.asarray(punto, float).reshape(3), etiqueta))
            self._etiquetas[nombre] = lista
        self._ubicar_etiquetas()

    def textos_etiquetas(self, nombre):
        """Textos de las etiquetas de una capa (para las pruebas y la API en vivo)."""
        return [etiqueta.text() for _p, etiqueta in self._etiquetas.get(nombre, [])]

    def refrescar_apariencia(self):
        """Incluye los rótulos ya abiertos y las líneas almacenadas de la cuadrícula."""
        self._rejilla_cache = (None, None)
        for lista in self._etiquetas.values():
            for _, etiqueta in lista:
                etiqueta.setStyleSheet(qss_etiqueta() + (etiqueta.property("qss_extra") or ""))
        self._nombres_planos.update()
        self._regla_escala.update()
        self.update()

    def _ubicar_etiquetas(self):
        """Cada etiqueta, centrada sobre su punto proyectado; se oculta si el punto queda detrás o fuera. Si dos se
        pisan, la que viene después sube (o baja, contra el borde de arriba) hasta quedar libre."""
        filas = [(p, e) for lista in self._etiquetas.values() for p, e in lista]
        if not filas:
            return
        s, ok = self.puntos_pantalla(np.array([p for p, _e in filas], float))
        w, h = self.width(), self.height()
        for dibujo in self._dibujos.values():
            dibujo.cuadro()         # una vez por cuadro, para todos sus rótulos
        puestas = []
        for (_p, e), (x, y), visible in zip(filas, np.asarray(s, float), np.asarray(ok, bool), strict=True):
            e.adjustSize()      # el tamaño de la letra puede haber cambiado con la capa puesta (P-395)
            if e.lugar is not None:     # P-624: centrado junto a su raya (abajo se resta medio alto y la separación)
                if visible := (c := e.lugar(e.width(), e.height())) is not None:
                    x, y = c.x(), c.y() + e.height() / 2 + 8
            if not visible or not (-20 <= x <= w + 20 and -20 <= y <= h + 20):
                e.hide()
                continue
            sitio = QRect(int(min(max(2, x - e.width() / 2), max(2, w - e.width() - 2))),
                          int(min(max(2, y - e.height() - 8), max(2, h - e.height() - 2))), e.width(), e.height())
            paso = -1
            # con tope: alejando el zoom pueden juntarse cientos en un punto, y esto corre en cada giro de cámara
            for _ in range(10):
                otra = next((r for r in puestas if r.intersects(sitio)), None)
                if otra is None:
                    puestas.append(sitio)
                    e.move(sitio.topLeft())
                    e.show()
                    e.raise_()
                    break
                if paso < 0 and otra.top() - sitio.height() - 2 < 2:
                    paso = 1
                sitio.moveTop(otra.top() - sitio.height() - 2 if paso < 0 else otra.bottom() + 3)
            else:
                e.hide()                   # no queda lugar: se ve al acercarse

    def cajas_etiquetas(self):
        """Los rectángulos que ocupan las etiquetas a la vista, para no ponerles nada encima."""
        return [e.geometry() for lista in self._etiquetas.values() for _p, e in lista if not e.isHidden()]

    def set_colores_vertice(self, colores_por_cuerpo):
        """Colores por vértice para los análisis (cebra, curvatura, desmoldeo…). {} vuelve al aspecto normal."""
        self._colores_vertice = {k: np.asarray(v, np.float32) for k, v in (colores_por_cuerpo or {}).items()}
        self.update()

    def triangulos_cuerpo(self, cid):
        m = next((m for m in self._mallas if m["id"] == cid), None)
        return m["v"] if m else np.zeros((0, 3), np.float32)

    def _referencia(self, cid, sub):
        """Referencia persistente de una cara, arista o vértice del cuerpo `cid`, con su posición entre las del cuerpo
        (así sobrevive a cambios grandes de cotas: T-03). El mapa de subformas se arma una vez por forma."""
        forma = self._formas[cid]
        clave = ("mapa", id(forma), refs.tipo_topologico(sub))
        if clave not in self._pick:
            self._pick[clave] = None if es_malla(forma) else refs.mapa_de_subformas(forma, clave[2])
        return refs.referencia(cid, sub, None if self._pick[clave] is None else forma, self._caja(cid), self._pick[clave])

    def _caja(self, cid):
        forma = self._formas[cid]
        clave = ("caja", id(forma))
        if clave not in self._pick:
            self._pick[clave] = None if es_malla(forma) else geo.caja_envolvente(forma)
        return self._pick[clave]

    def _datos_aristas(self, cid):
        for _ in self.armar_aristas(cid):
            pass
        return self._pick_aristas[id(self._formas[cid])]

    def armar_aristas(self, cid):
        """Lo de `_datos_aristas`, cediendo cada tanto para quien lo prepara sin frenar la ventana (B-2645)."""
        forma = self._formas[cid]
        clave = id(forma)
        if clave not in self._pick_aristas:
            if es_malla(forma):
                self._pick_aristas[clave] = ([], [], [], np.zeros((0, 3)))
            else:
                aristas = refs.subformas(forma, "arista")
                polis = []
                for i in range(0, len(aristas), 200):
                    polis += [geo.polilinea_arista(a) for a in aristas[i:i + 200]]
                    yield
                vertices = refs.subformas(forma, "vertice")
                pts = np.array([refs.punto_de_vertice(v) for v in vertices]) if vertices else np.zeros((0, 3))
                self._pick_aristas[clave] = (aristas, polis, vertices, pts)

    @staticmethod
    def _empaquetar(polis):
        """Varias polilíneas 3D en un solo arreglo, para medir el cursor contra TODAS de una vez: (puntos, extremos
        A, extremos B, inicio de cada polilínea entre los segmentos, inicio entre los puntos, índice de origen).
        Con cientos de aristas o curvas (texto) recorrerlas una por una costaba ~55 ms por evento. None si no hay."""
        puntos, a_idx, b_idx, ini_seg, ini_pt, quien = [], [], [], [], [], []
        base = nseg = 0
        for k, poli in enumerate(polis):
            p = np.asarray(poli, float).reshape(-1, 3)
            if len(p) < 2:
                continue
            puntos.append(p)
            idx = np.arange(base, base + len(p) - 1)
            a_idx.append(idx)
            b_idx.append(idx + 1)
            ini_seg.append(nseg)
            ini_pt.append(base)
            quien.append(k)
            base += len(p)
            nseg += len(p) - 1
        if not puntos:
            return None
        return (np.concatenate(puntos), np.concatenate(a_idx), np.concatenate(b_idx), np.array(ini_seg),
                np.array(ini_pt), quien)

    def _aristas_de_filete(self, cid):
        forma = self._formas[cid]
        clave = ("filete", id(forma))
        if clave not in self._pick:
            try:
                self._pick[clave] = None if es_malla(forma) else holgura_rosca.aristas_de_filete(forma)
            except Exception:  # noqa: BLE001 — si no se puede saber, se elige como siempre
                self._pick[clave] = None
        return self._pick[clave]

    def _paquete_aristas(self, cid):
        clave = id(self._formas[cid])
        if clave not in self._pick_paquete:
            self._pick_paquete[clave] = self._empaquetar(self._datos_aristas(cid)[1])
        return self._pick_paquete[clave]

    def _distancias_paquete(self, paq, q, mvp):
        """Distancia en píxeles del cursor `q` a cada polilínea del paquete (inf si alguna parte queda detrás de la
        cámara) y la lista de índices de origen."""
        if paq is None:
            return np.zeros(0), []
        puntos, A, B, ini_seg, ini_pt, quien = paq
        s, ok = self._a_pantalla(puntos, mvp)
        a, ab = s[A], s[B] - s[A]
        L2 = np.einsum("ij,ij->i", ab, ab)
        t = np.clip(np.einsum("ij,ij->i", q - a, ab) / np.where(L2 > 0, L2, 1.0), 0.0, 1.0)
        d = np.hypot(*(a + ab * t[:, None] - q).T)
        por_poli = np.minimum.reduceat(d, ini_seg)
        todo_ok = np.minimum.reduceat(ok.astype(np.uint8), ini_pt).astype(bool)
        return np.where(todo_ok, por_poli, np.inf), quien

    def _a_pantalla(self, puntos, mvp):
        p = np.asarray(puntos, float).reshape(-1, 3)
        h = np.c_[p, np.ones(len(p))] @ mvp.T
        w = h[:, 3]
        ok = w > 1e-9
        w = np.where(ok, w, 1.0)
        return np.c_[(h[:, 0] / w + 1) / 2 * self.width(), (1 - h[:, 1] / w) / 2 * self.height()], ok

    def _clic_en_plano(self, o, d, tris, mvp):
        """(t, punto, tolerancia en mm) del rayo en el plano de un perfil: TOL_PX_ARISTA píxeles pasados a mm ahí."""
        v0, e = tris[0, 0], tris[0, 1] - tris[0, 0]
        n = np.cross(e, tris[0, 2] - v0)
        den = float(d @ n)
        if abs(den) < 1e-12 * max(float(n @ n), 1e-30):
            return None
        t = float((v0 - o) @ n) / den
        p = o + d * t
        (s0, s1), ok = self._a_pantalla(np.array([p, p + e / np.linalg.norm(e)]), mvp)
        px_mm = float(np.hypot(*(s1 - s0)))
        return (t, p, TOL_PX_ARISTA / px_mm) if t > 0 and ok.all() and px_mm > 1e-9 else None

    def _t_borde_perfil(self, plano, tris):
        """t del clic si cae a menos de la tolerancia de los triángulos del perfil; inf si no. La teselación corta las
        curvas con cuerdas: un clic sobre el círculo dibujado puede quedar afuera por poco (B-265)."""
        if plano is None:
            return math.inf
        t, p, tol = plano
        clave = ("caja_perfil", id(tris))
        if clave not in self._pick:
            self._pick[clave] = (tris.min(axis=(0, 1)), tris.max(axis=(0, 1)))
        lo, hi = self._pick[clave]
        if (p < lo - tol).any() or (p > hi + tol).any():
            return math.inf
        a = tris.reshape(-1, 3)
        ab = np.roll(tris, -1, axis=1).reshape(-1, 3) - a
        L2 = np.einsum("ij,ij->i", ab, ab)
        s = np.clip(np.einsum("ij,ij->i", p - a, ab) / np.where(L2 > 0, L2, 1.0), 0.0, 1.0)
        cerca = a + ab * s[:, None] - p
        return t if float(np.min(np.einsum("ij,ij->i", cerca, cerca))) <= tol * tol else math.inf

    def _dist_polilinea(self, q, poli, mvp, rayo=None):
        """Distancia en píxeles del cursor a una polilínea 3D y el punto 3D más cercano."""
        if len(poli) < 2:
            return math.inf, None
        s, ok = self._a_pantalla(poli, mvp)
        if not ok.all():
            return math.inf, None
        a, b = s[:-1], s[1:]
        ab = b - a
        L2 = np.einsum("ij,ij->i", ab, ab)
        t = np.clip(np.einsum("ij,ij->i", q - a, ab) / np.where(L2 > 0, L2, 1.0), 0.0, 1.0)
        cerca = a + ab * t[:, None]
        d = np.linalg.norm(cerca - q, axis=1)
        i = int(np.argmin(d))
        a3, b3 = np.asarray(poli[i], float), np.asarray(poli[i + 1], float)
        if rayo is None:
            return float(d[i]), a3 + (b3 - a3) * t[i]
        # Punto de la arista más cercano al rayo (en 3D: interpolar en pantalla falla con perspectiva).
        o, dr = rayo
        u = b3 - a3
        uu, ud = float(u @ u), float(u @ dr)
        w = a3 - o
        den = uu - ud * ud
        s = float(np.clip((ud * float(w @ dr) - float(w @ u)) / den, 0.0, 1.0)) if den > 1e-12 else 0.0
        return float(d[i]), a3 + u * s

    def _curvas_boceto(self, br):
        """[(id de curva, polilínea 3D, tipo)] de un boceto resuelto, 2D y 3D (cacheado por objeto)."""
        clave = ("curvas", id(br))
        if clave not in self._pick:
            salida = []
            for prim in br.boceto.geometria(incluir_construccion=True):
                uv = muestrear_primitiva(prim)
                if len(uv) >= 2:
                    salida.append((prim[1], np.array([br.plano.a_3d(u, v) for u, v in uv], float),
                                   br.boceto.tipo_de(prim[1])))
            from ..restricciones import boceto3d
            for cid, c in boceto3d.datos(br.boceto)["curvas"].items():
                try:
                    polis = boceto3d.polilineas_de(br.boceto, cid, br.plano)
                except boceto3d.ErrorBoceto:   # curva 3D que no se puede construir: no se elige
                    continue
                salida.extend((cid, np.asarray(poli, float), c["tipo"]) for poli in polis if len(poli) >= 2)
            self._pick[clave] = salida
        return self._pick[clave]

    def _tris_perfil(self, cara):
        clave = ("perfil", id(cara))
        if clave not in self._pick:
            self._pick[clave] = geo.teselar(cara)[0].reshape(-1, 3, 3).astype(float)
        return self._pick[clave]

    def _tris_de_perfil(self, perfil, br=None):
        """Los triángulos del perfil; con `br` (su boceto resuelto) sobre una cara curva, puestos sobre la cara (P-76)."""
        tris = getattr(perfil, "_tris_visor", None)
        envuelto = getattr(br, "mapa", None) is not None
        if tris is None and not envuelto:
            return self._tris_perfil(perfil.cara)
        clave = ("perfil_tris", id(perfil))
        if clave not in self._pick:
            if tris is None:
                tris = self._tris_perfil(perfil.cara)
            self._pick[clave] = _sobre_la_cara(tris, perfil, br).reshape(-1, 3, 3).astype(float)
        return self._pick[clave]

    def _bocetos_visibles(self):
        if self._estado is None or not self.config.visibilidad.get("bocetos", True):
            return []
        return [br for br in self._estado.bocetos.values() if br.op_id not in self._ocultos]

    def elegir_entidad(self, pos, filtros=None, a_traves=False):
        """B-543: con una previa que se come lo elegido (Chaflán, Empalme) se elige sobre los cuerpos originales, como
        Fusion con la previa a la vista; lo demás, en `_elegir_entidad`."""
        if self.separado:                  # P-645: con las piezas corridas solo se elige la pieza entera, donde se ve
            return self._elegir_separado(pos)
        originales = self.formas_para_elegir
        if not originales:
            return self._elegir_entidad(pos, filtros, a_traves)
        guardadas = self._formas
        self._formas = {k: originales.get(k, f) for k, f in guardadas.items()}
        try:
            return self._elegir_entidad(pos, filtros, a_traves)
        finally:
            self._formas = guardadas

    def _elegir_entidad(self, pos, filtros=None, a_traves=False):
        """Entidad bajo el cursor según los filtros (FILTROS). Devuelve un dict con "tipo", "ref"
        (referencia serializable de `timeline.entidades`), "dibujo" (primitivas para resaltar), "t"
        (profundidad), "punto" (punto 3D del clic) y, si corresponde, "cuerpo" y "forma" (subforma OCC).
        Prioridad como en Fusion: vértices y puntos, después aristas, ejes y curvas, después perfiles,
        caras y planos."""
        filtros = set(filtros if filtros is not None else (self.filtro or ()))
        if not filtros:
            return None
        o, d = self.rayo(pos)
        q = np.array([pos.x(), pos.y()], float)
        mvp = self.matriz_mvp()
        tol_t = max(self.distancia * 3e-3, 1e-3)

        # B-569: lo que el corte no dibuja no tapa ni se elige; el rayo se mira solo en el tramo que queda dibujado
        def recortado(p, cid):
            return any(float(n @ (np.asarray(p) - p0)) > tol_t for n, p0 in self._planos_corte(cid))

        def choque_cuerpo(cid, o, d, limite):
            return self._choque_dibujado(cid, o, d, limite, self._planos_corte(cid), tol_t)

        # 1) cara más cercana (oculta lo que esté detrás)
        t_cara, cara_hit = math.inf, None
        for cid in self._formas:
            if cid in self.cuerpos_de_previa:      # la vista previa no se elige: el clic sigue a lo que hay detrás
                continue
            choque = choque_cuerpo(cid, o, d, t_cara)
            if choque is None:
                continue
            t, i = choque
            lista, tris, indice = self._datos_pick(cid)
            if t < t_cara:
                t_cara = t
                cara_hit = (cid, lista[indice[i]] if lista else None, tris[indice == indice[i]].reshape(-1, 3))
        # B-554: en «Estructura alámbrica» el cuerpo no tapa nada (Fusion: Select Through); las caras siguen eligiéndose
        sin_tapar = self.config.estilo_visual == "alambrico"
        if a_traves:                        # "Seleccionar otro": también lo que está tapado por las caras
            t_cara = math.inf
        visible = lambda p: float((np.asarray(p) - o) @ d) <= t_cara + tol_t  # noqa: E731

        def a_la_vista(p):
            """B-544: un vértice de una cara inclinada queda «detrás» de lo que toca el cursor aunque se vea: si la
            prueba rápida lo descarta, un rayo hacia el propio punto dice si algo lo tapa."""
            if visible(p):
                return True
            px = self.proyectar(p, mvp)
            if px is None:
                return False
            o2, d2 = self.rayo(px)
            t_p = float((np.asarray(p) - o2) @ d2) - tol_t
            return not any((c := choque_cuerpo(cid, o2, d2, t_p)) is not None and c[0] < t_p
                           for cid in self._formas if cid not in self.cuerpos_de_previa)

        def _hit(tipo, ref, dibujo, t, punto, **extra):
            h = {"tipo": tipo, "ref": ref, "dibujo": dibujo, "t": t, "punto": punto}
            h.update(extra)
            return h

        # 2) vértices y puntos
        if filtros & {"vertice", "punto"}:
            mejor = (TOL_PX_VERTICE, None)
            for cid in self._formas:
                if cid in self.cuerpos_de_previa:      # B-1073: la vista previa no se elige, tampoco sus vértices
                    continue
                vista = self._formas[cid]
                antes = (self.formas_de_vertices or {}).get(cid, vista)
                self._formas[cid] = antes
                _, _, vertices, pts = self._datos_aristas(cid)
                self._formas[cid] = vista          # lo que tapa sigue siendo lo que se ve
                if not len(pts):
                    continue
                s, ok = self._a_pantalla(pts, mvp)
                dist = np.where(ok, np.linalg.norm(s - q, axis=1), np.inf)
                i = int(np.argmin(dist))
                if dist[i] < mejor[0] and not recortado(pts[i], cid) and a_la_vista(pts[i]):
                    v = vertices[i]
                    self._formas[cid] = antes
                    ref = self._referencia(cid, v)
                    self._formas[cid] = vista
                    mejor = (dist[i], _hit("vertice", ref, [("puntos", pts[i:i + 1], None, 9)],
                                          float((pts[i] - o) @ d), pts[i], cuerpo=cid, forma=v))
            if "punto" in filtros:
                candidatos = [("O", np.zeros(3), {"tipo": "punto", "id": "O"})] if self.config.origen.get("o") else []
                candidatos += [(i, np.asarray(p), {"tipo": "punto", "id": i}) for i, _n, p in
                               getattr(self.config, "puntos_usuario", [])]
                for br in self._bocetos_visibles():
                    from ..restricciones import objetos
                    internos = {p for cid in objetos.indice(br.boceto) for p in br.boceto.curvas[cid].puntos()}
                    for pid, pt in br.boceto.puntos.items():
                        if pid in internos:
                            continue
                        candidatos.append((pid, br.plano.a_3d(pt.x, pt.y),
                                           {"tipo": "punto_boceto", "boceto": br.op_id, "punto": pid}))
                candidatos += [(n, p, {"tipo": "centro_masa", "analisis": n}) for n, p in self.centros_masa if "centro_masa" in filtros]
                for _i, p, ref in candidatos:
                    s, ok = self._a_pantalla(p, mvp)
                    dist = float(np.linalg.norm(s[0] - q)) if ok[0] else math.inf
                    if dist < mejor[0] and (ref["tipo"] == "centro_masa" or a_la_vista(p)):     # el centro cae adentro del sólido
                        mejor = (dist, _hit(ref["tipo"], ref, [("puntos", np.array([p]), None, 9)],
                                            float((p - o) @ d), p))
            if mejor[1] is not None:
                return mejor[1]
        if "punto_cara" in filtros:
            h = self._elegir_punto(pos, q, mvp, cara_hit, a_la_vista, a_traves, _hit)
            if h is not None:
                return h
        elif "forzado" in filtros:
            h = self._elegir_forzado(pos, q, mvp, cara_hit, a_la_vista, a_traves, _hit)
            if h is not None:
                return h

        # 3) aristas, ejes y curvas de boceto
        filtros_arista = filtros & {"arista", "arista_lineal", "arista_circular", "eje"}
        if filtros_arista or "curva_boceto" in filtros:
            mejor = (TOL_PX_ARISTA, None)
            if filtros_arista:
                for cid in self._formas:
                    if cid in self.cuerpos_de_previa:      # B-1073: ni sus aristas (el riel «ya no existe» al aceptar)
                        continue
                    aristas, polis, _, _ = self._datos_aristas(cid)
                    dists, quien = self._distancias_paquete(self._paquete_aristas(cid), q, mvp)
                    # B-2468: donde también valen caras, sobre una rosca gana la cara y no la hélice de al lado
                    filete, tope = None, math.inf
                    if "cara" in filtros and cara_hit is not None and cara_hit[0] == cid:
                        roscas = self._aristas_de_filete(cid)
                        if roscas and roscas[1].Contains(cara_hit[1]):    # desde la rosca, el borde pide puntería
                            filete, tope = roscas[0], TOL_PX_ARISTA / 4
                    # solo las que quedan a menos de la tolerancia, de la más cerca a la más lejos
                    for j in np.argsort(dists):
                        if dists[j] >= mejor[0]:
                            break
                        arista, poli = aristas[quien[j]], polis[quien[j]]
                        if dists[j] >= tope or filete is not None and filete.Contains(arista):
                            continue
                        dist, p = self._dist_polilinea(q, poli, mvp, (o, d))
                        if dist >= mejor[0] or p is None or not visible(p) or recortado(p, cid):
                            continue
                        f = refs.firma_arista(arista)
                        if not ({"arista"} & filtros or ("arista_lineal" in filtros or "eje" in filtros)
                                and f["geom"] == "linea" or "arista_circular" in filtros and f["geom"] == "circulo"):
                            continue
                        mejor = (dist, _hit("arista", self._referencia(cid, arista), [("lineas", _segmentos([poli]),
                                            None, 3.5)], float((p - o) @ d), p, cuerpo=cid, forma=arista))
            if "eje" in filtros:
                L = self._tam_planos() * 1.4
                ejes = [(k, np.zeros(3), np.identity(3)[i]) for i, k in enumerate("XYZ")
                        if self.config.origen.get(k.lower())]
                ejes += [(i, np.asarray(p, float), np.asarray(dd, float)) for i, _n, (p, dd) in
                         getattr(self.config, "ejes_usuario", [])]
                for ident, p0, dd in ejes:
                    poli = np.array([p0, p0 + dd * L] if ident in "XYZ" else self.segmento_eje(ident, p0, dd))
                    dist, p = self._dist_polilinea(q, poli, mvp, (o, d))
                    # B-566: el eje tapado por un cuerpo no se ve (se dibuja con profundidad): no se elige
                    if dist < mejor[0] and p is not None and visible(p):
                        mejor = (dist, _hit("eje", {"tipo": "eje", "id": ident}, [("lineas", poli, None, 3.5)],
                                            float((p - o) @ d), p))
            if "curva_boceto" in filtros or "eje" in filtros:
                for br in self._bocetos_visibles():
                    curvas = self._curvas_boceto(br)
                    clave_paq = ("paq_curvas", id(br))
                    if clave_paq not in self._pick:
                        self._pick[clave_paq] = self._empaquetar([poli for _id, poli, _t in curvas])
                    dists, quien = self._distancias_paquete(self._pick[clave_paq], q, mvp)
                    for j in np.argsort(dists):
                        if dists[j] >= mejor[0]:
                            break
                        curva_id, poli, tipo_curva = curvas[quien[j]]
                        if "curva_boceto" not in filtros and tipo_curva != "linea":
                            continue
                        construccion = es_curva_construccion(br.boceto, curva_id)
                        if construccion and "sin_construccion" in filtros:
                            continue
                        from ..restricciones import objetos
                        if "perfil" in filtros and (tipo_curva == "texto" or curva_id in objetos.indice(br.boceto)):
                            continue
                        dist, p = self._dist_polilinea(q, poli, mvp, (o, d))
                        # B-542: la curva tapada por un cuerpo no se ve (se dibuja con profundidad): no se elige
                        if dist < mejor[0] and p is not None and visible(p):
                            mejor = (dist, _hit("curva_boceto", {"tipo": "curva_boceto", "boceto": br.op_id,
                                                                 "curva": curva_id},
                                                [("lineas", _segmentos([poli]), None, 3.5)], float((p - o) @ d), p,
                                                es_linea=tipo_curva == "linea", construccion=construccion))
                            break
            if mejor[1] is not None:
                return mejor[1]

        # 4) perfiles de boceto (están sobre el plano del boceto; ganan a la cara que tengan detrás)
        if filtros & {"perfil", "boceto"}:
            mejor_t, mejor, mejor_area, hueco_t = math.inf, None, math.inf, math.inf
            todos = [(br, h, p) for br in self._bocetos_visibles() for h in (self._huecos_texto(br),) for p in br.perfiles]
            fuera, planos = [], {}         # planos: el clic en el plano de cada boceto, una vez
            # B-265: el clic justo sobre un borde curvo cae en la cuerda de la teselación; esos bordes se miran solo si
            # el rayo no tocó ningún perfil (el hover pasa por acá en cada movimiento)
            for borde in (False, True):
                if borde and (mejor is not None or hueco_t < math.inf):
                    break
                for br, huecos, perfil in (fuera if borde else todos):
                    tris = self._tris_de_perfil(perfil, br)
                    if not len(tris):
                        continue
                    if borde:
                        if id(br) not in planos:
                            planos[id(br)] = self._clic_en_plano(o, d, tris, mvp)
                        t = self._t_borde_perfil(planos[id(br)], tris)
                    else:
                        t = float(rayo_triangulos(o, d, tris).min())
                    if not math.isfinite(t):       # P-138: sin tocarlo, inf <= inf lo elegía igual sin cuerpos
                        if not borde:
                            fuera.append((br, huecos, perfil))
                        continue
                    if id(perfil) in huecos:       # el hueco de la «o» de un texto no se elige: es aire
                        if t <= t_cara + tol_t:
                            hueco_t = min(hueco_t, t)
                        continue
                    # sobre un mismo plano gana el más chico: una letra se pisa con el disco que tiene debajo
                    if (sin_tapar or t <= t_cara + tol_t) and (t < mejor_t - tol_t or (t <= mejor_t + tol_t and perfil.area < mejor_area)):
                        from ..timeline.operaciones import OpExtrusion
                        ref = ({"tipo": "perfil", "boceto": br.op_id, **OpExtrusion.referencia_perfil(perfil, br)}
                               if "perfil" in filtros else {"tipo": "boceto", "boceto": br.op_id})
                        mejor_t, mejor_area = t, perfil.area
                        mejor = _hit(ref["tipo"], ref, [("tris", tris.reshape(-1, 3), None, 0.45)], t, o + d * t)
            if mejor is not None and mejor_t <= hueco_t + tol_t:
                return mejor
            if hueco_t < math.inf and "perfil" in filtros:
                return None                        # un clic en el hueco no atraviesa: no elige la cara de atrás

        # 5) caras, cuerpos y planos
        planos = []
        if "plano" in filtros:
            # B-934: el nombre se pinta encima de las piezas: clicarlo elige su plano aunque esté entero adentro de una
            con_nombre = self._plano_por_su_nombre(q, mvp, o, d)
            if con_nombre is not None:
                ref, pl, (u0, v0, u1, v1) = con_nombre
                e = [pl.a_3d(u, v) for u, v in ((u0, v0), (u1, v0), (u1, v1), (u0, v1))]
                tris = np.array([e[0], e[1], e[2], e[0], e[2], e[3]])
                borde = np.array([e[0], e[1], e[1], e[2], e[2], e[3], e[3], e[0]])    # "lineas": se ve a través
                p = pl.a_3d(u1, v1)
                return _hit("plano", {"tipo": "plano", "id": ref}, [("tris", tris, None, 0.40), ("lineas", borde, None, 2)],
                            float((p - o) @ d), p, plano=pl)
            todos = self.eligiendo_planos()
            # B-445: con una cara de cuerpo bajo el cursor gana la cara; el plano solo con su borde o su etiqueta
            cara_gana = cara_hit is not None and bool(filtros & {"cara", "cara_plana"}) and not a_traves and not todos   # B-762: al pedir plano, el plano gana
            etiquetas = [p for _n, p in self.etiquetas_planos()] if cara_gana else []
            cerca_etiqueta = False
            for p in etiquetas:
                s, ok = self._a_pantalla(p, mvp)
                cerca_etiqueta = cerca_etiqueta or bool(ok[0] and np.linalg.norm(s[0] - q) < 40)
            for ref, pl, (u0, v0, u1, v1) in self.planos_elegibles():
                if not (todos or self.plano_visible(ref)):
                    continue                       # un plano oculto no se elige con un clic suelto
                den = float(d @ pl.normal)
                if abs(den) < 1e-9:
                    continue
                t = float((pl.origen - o) @ pl.normal) / den
                u, v = pl.a_uv(o + d * t)
                if cara_gana and not cerca_etiqueta and min(u - u0, u1 - u, v - v0, v1 - v) > self.distancia * 0.02:
                    continue
                if u0 <= u <= u1 and v0 <= v <= v1 and 0 < t and (todos or t < t_cara - tol_t):   # B-762: se dibujan encima del cuerpo
                    esquinas = [pl.a_3d(u0, v0), pl.a_3d(u1, v0), pl.a_3d(u1, v1), pl.a_3d(u0, v1)]
                    tris = np.array([esquinas[0], esquinas[1], esquinas[2], esquinas[0], esquinas[2], esquinas[3]])
                    planos.append((t, _hit("plano", {"tipo": "plano", "id": ref}, [("tris", tris, None, 0.40)], t,
                                           o + d * t, plano=pl)))
        if planos:
            return min(planos, key=lambda x: x[0])[1]
        if cara_hit is not None:
            cid, cara, tris = cara_hit
            if "cuerpo" in filtros and (self.cuerpo_primero or not filtros & {"cara", "cara_plana"}):
                return _hit("cuerpo", {"tipo": "cuerpo", "cuerpo": cid},
                            [("tris", self.triangulos_cuerpo(cid), None, 0.35)], t_cara, o + d * t_cara, cuerpo=cid,
                            forma=self._formas[cid])
            if cara is None:
                return None
            plano = geo.plano_de_cara(cara)
            acepta = ("cara" in filtros or ("cara_plana" in filtros or "plano" in filtros) and plano is not None
                      or "eje" in filtros and "eje" in refs.firma_cara(cara))
            if acepta and not ("solo_cilindros" in filtros and refs.firma_cara(cara)["geom"] != "cilindro"):   # B-2445
                return _hit("cara", self._referencia(cid, cara), [("tris", tris, None, 0.45)], t_cara,
                            o + d * t_cara, cuerpo=cid, forma=cara, plano=plano)
            if "cuerpo" in filtros:
                return _hit("cuerpo", {"tipo": "cuerpo", "cuerpo": cid},
                            [("tris", self.triangulos_cuerpo(cid), None, 0.35)], t_cara, o + d * t_cara, cuerpo=cid,
                            forma=self._formas[cid])
        return None

    def _candidatos_forzado(self, cid, cara):
        """[(referencia, punto)] de los puntos de forzado de una cara; se calculan una vez por cara."""
        clave = ("forzado", cid, id(cara))
        if clave not in self._pick:
            from ..nucleo import construccion as cs
            base = self._referencia(cid, cara)
            try:
                self._pick[clave] = [({"tipo": "forzado", "modo": m, "base": base, **d}, np.asarray(p, float))
                                     for m, d, p in cs.puntos_forzado_cara(cara)]
            except geo.ErrorGeometria:          # una cara que no se puede evaluar no ofrece puntos
                self._pick[clave] = []
        return self._pick[clave]

    def _enganches(self, cid, sub, calcular):
        """Los puntos de enganche de una cara o arista, calculados una vez."""
        clave = ("enganche", cid, id(sub))
        if clave not in self._pick:
            try:
                self._pick[clave] = calcular()
            except Exception:  # noqa: BLE001 — una forma que no se puede evaluar no ofrece puntos
                self._pick[clave] = []
        return self._pick[clave]

    def _elegir_punto(self, pos, q, mvp, cara_hit, visible, a_traves, _hit):
        """B-1197 · Mover/copiar › Origen y Destino: un clic sobre una arista o una cara toma su punto con sentido más
        cercano (los vértices al alcance ya los tomó el paso anterior). Sobre un círculo, su centro; sobre el borde de un
        hueco, el centro del hueco salvo que se toque su punto medio."""
        from ..nucleo import construccion as cs
        a = self.elegir_entidad(pos, {"arista"}, a_traves)
        if a is not None:
            cid = a["cuerpo"]
            huecos = self._enganches(cid, self._formas[cid], lambda: list(cs.huecos_de(self._formas[cid])))
            puntos = [(m, s, {}, p) for m, s, p in self._enganches(
                cid, a["forma"], lambda: cs.puntos_enganche_arista(a["forma"], huecos))]
        elif cara_hit is not None and cara_hit[1] is not None:
            cid = cara_hit[0]
            puntos = self._enganches(cid, cara_hit[1], lambda: cs.puntos_enganche_cara(cara_hit[1]))
        else:
            puntos = []
        self._marcas_forzado = np.array([x[3] for x in puntos]) if puntos else None
        if not puntos:
            return None
        s, ok = self._a_pantalla(np.array([x[3] for x in puntos]), mvp)
        dist = np.where(ok, np.linalg.norm(s - q, axis=1), np.inf)
        if a is not None and any(x[0] == "centro_hueco" for x in puntos):
            medio = next(i for i, x in enumerate(puntos) if x[0] == "centro_arista")
            dist = np.where([x[0] == "centro_hueco" for x in puntos], TOL_PX_VERTICE, np.inf)
            s_medio = float(np.linalg.norm(s[medio] - q)) if ok[medio] else math.inf
            if s_medio < TOL_PX_VERTICE:
                dist[medio] = s_medio
        # de cerca a lejos hasta el primero a la vista: comprobar todos en cada movimiento es lento en caras de muchas aristas
        i = next((int(j) for j in np.argsort(dist) if math.isfinite(dist[j]) and visible(puntos[j][3])), None)
        if i is None:
            return None
        modo, sub, datos, p = puntos[i]
        ref = self._referencia(cid, sub)
        if modo != "vertice":
            ref = {"tipo": "forzado", "modo": modo, "base": ref, **datos}
        o, d = self.rayo(pos)
        return _hit(ref["tipo"], ref, [("puntos", np.asarray(p, float).reshape(1, 3), None, 11)],
                    float((p - o) @ d), p, cuerpo=cid)

    def _elegir_forzado(self, pos, q, mvp, cara_hit, visible, a_traves, _hit):
        """Punto de forzado bajo el cursor: el de la cara si está cerca (con Ctrl, el más cercano de la cara, esté donde
        esté); si no, sobre una arista su centro o el punto que se toca."""
        from ..nucleo import construccion as cs
        ctrl = bool(QApplication.keyboardModifiers() & Qt.ControlModifier)
        mejor, marcas = (math.inf if ctrl else TOL_PX_VERTICE, None), []
        if cara_hit is not None and cara_hit[1] is not None:
            for ref, p in self._candidatos_forzado(cara_hit[0], cara_hit[1]):
                if not visible(p):
                    continue
                marcas.append(p)
                s, ok = self._a_pantalla(p, mvp)
                dist = float(np.linalg.norm(s[0] - q)) if ok[0] else math.inf
                if dist < mejor[0]:
                    mejor = (dist, (ref, p))
        self._marcas_forzado = np.array(marcas) if marcas else None
        o, d = self.rayo(pos)
        if mejor[1] is not None:
            ref, p = mejor[1]
            return _hit("forzado", ref, [("puntos", p.reshape(1, 3), None, 9)], float((p - o) @ d), p)
        a = self.elegir_entidad(pos, {"arista"}, a_traves)
        if a is None:
            return None
        centro = cs.centro_arista(a["forma"])
        s, ok = self._a_pantalla(centro, mvp)
        if ok[0] and float(np.linalg.norm(s[0] - q)) < TOL_PX_VERTICE:
            ref, p = {"tipo": "forzado", "modo": "centro_arista", "base": a["ref"]}, centro
        else:
            f = cs.distancia_en_ruta(a["forma"], a["punto"]) / cs.largo_ruta(a["forma"])
            ref, p = {"tipo": "forzado", "modo": "en_arista", "base": a["ref"], "fraccion": f}, cs.punto_en_ruta(a["forma"], f)
        return _hit("forzado", ref, [("puntos", np.asarray(p, float).reshape(1, 3), None, 9)], float((p - o) @ d), p)

    def _rayado(self, tris, plano):
        """Las rayas de la tapa `tris` para la cámara de ahora (B-2346): al mover el zoom se rehacen solo ellas, no el
        corte. Se guardan mientras la separación no cambie un 1 %."""
        cam = {"R": self.R, "objetivo": self.objetivo, "distancia": self.distancia, "fov": self.fov,
               "ortografica": self.ortografica}
        paso = paso_rayado(tris, plano, cam, max(self.height(), 1))
        paso = paso and 2 ** (round(math.log2(paso) * 64) / 64)
        guardado = self._rayados.get(id(tris))
        if guardado is None or guardado[0] != paso:
            bordes = bordes_rayado(tris, plano) if guardado is None else guardado[2]
            seg = np.asarray(rayado_diagonal(tris, plano, paso, bordes), np.float32)
            guardado = self._rayados[id(tris)] = (paso, seg, bordes, tris)      # `tris`: que su id no se recicle
        return guardado[1]

    def _dibujar_primitivas(self, prims, color_defecto, alfa_defecto=None, opacidad=1.0):
        """`opacidad` (P-149) multiplica el alfa de todo; un color de 4 valores (r, g, b, a) lleva el suyo propio."""
        previo = ""
        for prim in prims:
            # P-651: las rayas de una sección y su contorno (que las sigue) no se ven a través de la pieza
            tapable, previo = "rayado" in (prim[0], previo), prim[0]
            if prim[0] == "malla_color":
                self._dibujar_malla_color(prim, opacidad)
                continue
            tipo, datos, color, extra = prim[0], prim[1], prim[2] or color_defecto, prim[3]
            alfa = opacidad * (color[3] if len(color) > 3 else 1.0)
            if tipo == "rayado":
                tipo, datos, extra = "lineas", self._rayado(datos, extra), 1.0
            if tipo == "silueta":
                datos, tipo = self._silueta(datos), "lineas"
            if tipo == "tris" and self.resalte_contorno:
                datos, extra = self._contorno(datos), 3.0          # solo el contorno, a la profundidad del modelo
                tipo = "contorno"
            datos = np.asarray(datos, np.float32)
            if not len(datos):
                continue
            GL.glVertexPointer(3, GL.GL_FLOAT, 0, datos)
            if tipo == "contorno":
                GL.glLineWidth(extra)
                GL.glColor4f(*color[:3], alfa)
                GL.glDrawArrays(GL.GL_LINES, 0, len(datos))
            elif tipo == "tris":
                GL.glEnable(GL.GL_POLYGON_OFFSET_FILL)
                GL.glPolygonOffset(-2.0, -2.0)
                GL.glDepthMask(GL.GL_FALSE)
                GL.glColor4f(*color[:3], (alfa_defecto if alfa_defecto is not None else extra) * alfa)
                GL.glDrawArrays(GL.GL_TRIANGLES, 0, len(datos))
                GL.glDepthMask(GL.GL_TRUE)
                GL.glDisable(GL.GL_POLYGON_OFFSET_FILL)
            elif tipo == "lineas":
                if tapable:
                    GL.glDepthRange(0.0, 1.0 - 2e-5)      # apenas adelante: al ras de la tapa no titilan
                else:
                    GL.glDisable(GL.GL_DEPTH_TEST)
                GL.glLineWidth(float(extra))
                GL.glColor4f(*color[:3], alfa)
                GL.glDrawArrays(GL.GL_LINES, 0, len(datos) - len(datos) % 2)
                GL.glDepthRange(0.0, 1.0)
                GL.glEnable(GL.GL_DEPTH_TEST)
            elif tipo == "puntos":
                GL.glDisable(GL.GL_DEPTH_TEST)
                GL.glPointSize(float(extra))
                GL.glColor4f(*color[:3], alfa)
                GL.glDrawArrays(GL.GL_POINTS, 0, len(datos))
                GL.glEnable(GL.GL_DEPTH_TEST)

    def _dibujar_malla_color(self, prim, opacidad):
        """P-563 · ("malla_color", 3 puntos por triángulo, RGBA por punto, alfa): una malla con el color de cada vértice,
        en una sola llamada. Si el color por vértice falla (un controlador viejo), cae a un solo color, el del medio."""
        _tipo, puntos, colores, alfa = prim
        datos = np.asarray(puntos, np.float32)
        if not len(datos):
            return
        colores = np.array(colores, np.float32)
        colores[:, 3] *= opacidad
        GL.glVertexPointer(3, GL.GL_FLOAT, 0, datos)
        GL.glEnable(GL.GL_POLYGON_OFFSET_FILL)
        GL.glPolygonOffset(-2.0, -2.0)
        GL.glDepthMask(GL.GL_TRUE if alfa >= 1 and opacidad >= 1 else GL.GL_FALSE)
        try:
            GL.glEnableClientState(GL.GL_COLOR_ARRAY)
            GL.glColorPointer(4, GL.GL_FLOAT, 0, colores)
            GL.glDrawArrays(GL.GL_TRIANGLES, 0, len(datos))
        except Exception:  # noqa: BLE001 — vía rápida: si falla, un solo color (el camino de siempre)
            GL.glDisableClientState(GL.GL_COLOR_ARRAY)
            GL.glColor4f(*colores[:, :3].mean(axis=0), float(colores[0, 3]))
            GL.glDrawArrays(GL.GL_TRIANGLES, 0, len(datos))
        finally:
            GL.glDisableClientState(GL.GL_COLOR_ARRAY)
            GL.glDepthMask(GL.GL_TRUE)
            GL.glDisable(GL.GL_POLYGON_OFFSET_FILL)

    @staticmethod
    def esquinas_lienzo(datos):
        """Las 4 esquinas 3D de un lienzo (en orden: abajo-izq, abajo-der, arriba-der, arriba-izq)."""
        pl, w, h = datos["plano"], datos["ancho"], datos["alto"]
        a = math.radians(datos.get("angulo", 0.0))
        c, s = math.cos(a), math.sin(a)
        salida = []
        for x, y in ((-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)):
            u, v = c * x - s * y + datos.get("dx", 0.0), s * x + c * y + datos.get("dy", 0.0)
            p = pl.a_3d(u, v)
            if datos.get("calcomania"):
                p = p + pl.normal * 0.02           # apenas por encima de la cara: no parpadea con ella
            salida.append(p)
        return salida

    def _textura(self, imagen_b64):
        clave = (len(imagen_b64), hash(imagen_b64))
        if clave not in self._texturas:
            if self._lado_textura is None:
                self._lado_textura = min(LADO_TEXTURA, int(GL.glGetIntegerv(GL.GL_MAX_TEXTURE_SIZE)))
            lado, pixeles = self._lado_textura, None
            medidas = _medidas(imagen_b64)
            total = medidas[0] * medidas[1] if medidas else 0
            grande = medidas != () and (len(imagen_b64) > IMAGEN_GRANDE * 4 // 3 or total > _PIXELES_AL_VUELO)
            if grande:
                if clave not in self._preparando:
                    self._preparar_textura(clave, imagen_b64, lado)
                hilo, salida = self._preparando[clave]
                if hilo.is_alive() and not self.capturando:
                    return None         # se dibuja cuando esté lista
                hilo.join()             # una captura sale con la imagen
                del self._preparando[clave]
                pixeles = salida[0] if salida else None
            if pixeles is None and medidas != () and total <= 10 * _PIXELES_AL_VUELO:      # chica, o Pillow no pudo: el camino de Qt
                pixeles = _pixeles_qt(imagen_b64, lado)
            self._texturas[clave] = None if pixeles is None else self._subir_textura(*pixeles)
            if self._texturas[clave] is None:       # no se reintenta en cada redibujo; el aviso, fuera del pintado
                QTimer.singleShot(0, self, lambda: self.aviso.emit(AVISO_IMAGEN))
        return self._texturas[clave]

    def imagen_fallida(self, imagen_b64):
        """True si ya se intentó dibujar esta imagen y no se pudo."""
        return self._texturas.get((len(imagen_b64), hash(imagen_b64)), 0) is None

    def _subir_textura(self, ancho, alto, datos):
        """La textura OpenGL ya cargada, o None si la placa no la admite."""
        tex = None
        try:
            tex = int(GL.glGenTextures(1))
            GL.glBindTexture(GL.GL_TEXTURE_2D, tex)
            GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MIN_FILTER, GL.GL_LINEAR)
            GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MAG_FILTER, GL.GL_LINEAR)
            GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_S, GL.GL_CLAMP_TO_BORDER)
            GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_T, GL.GL_CLAMP_TO_BORDER)
            GL.glTexParameterfv(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_BORDER_COLOR, [0, 0, 0, 0])
            GL.glTexImage2D(GL.GL_TEXTURE_2D, 0, GL.GL_RGBA, ancho, alto, 0, GL.GL_RGBA,
                            GL.GL_UNSIGNED_BYTE, datos)
        except (GL.GLError, MemoryError):
            if tex is not None:
                GL.glDeleteTextures([tex])
            return None
        return tex

    def _preparar_textura(self, clave, imagen_b64, lado):
        salida = []

        def preparar():
            try:
                salida.append(_pixeles_textura(imagen_b64, lado))
            except Exception:       # vía rápida: si falla, `_textura` sigue con Qt
                pass

        def esperar():
            if hilo.is_alive():
                QTimer.singleShot(30, self, esperar)
            else:
                self.update()

        hilo = threading.Thread(target=preparar, daemon=True)
        self._preparando[clave] = (hilo, salida)
        hilo.start()
        QTimer.singleShot(30, self, esperar)

    def grabFramebuffer(self):
        self.capturando = True
        try:
            return super().grabFramebuffer()
        finally:
            self.capturando = False

    def _dibujar_lienzos(self):
        GL.glDisableClientState(GL.GL_VERTEX_ARRAY)
        GL.glEnable(GL.GL_TEXTURE_2D)
        GL.glTexEnvi(GL.GL_TEXTURE_ENV, GL.GL_TEXTURE_ENV_MODE, GL.GL_MODULATE)
        for _ident, datos in self.config.lienzos:
            tex = self._textura(datos["imagen"])
            if tex is None:
                continue
            GL.glBindTexture(GL.GL_TEXTURE_2D, tex)
            GL.glColor4f(1, 1, 1, datos.get("opacidad", 0.5))
            malla = datos.get("malla")
            if malla is not None:
                GL.glDepthMask(GL.GL_FALSE)
                # B-2391: en arreglos; vértice por vértice, 100 copias sobre una cara curva congelaban cada cuadro
                GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
                GL.glEnableClientState(GL.GL_TEXTURE_COORD_ARRAY)
                self._apuntar(malla["vertices"])
                GL.glTexCoordPointer(2, GL.GL_FLOAT, 0, np.asarray(malla["uv"], np.float32))
                GL.glDrawArrays(GL.GL_TRIANGLES, 0, len(malla["vertices"]))
                GL.glDisableClientState(GL.GL_TEXTURE_COORD_ARRAY)
                GL.glDisableClientState(GL.GL_VERTEX_ARRAY)
                GL.glDepthMask(GL.GL_TRUE)
                continue
            if not datos.get("calcomania"):
                GL.glDepthMask(GL.GL_FALSE)
            a_traves = bool(datos.get("a_traves"))         # «Mostrar a través»: se ve aunque algo la tape
            if a_traves:
                GL.glDisable(GL.GL_DEPTH_TEST)
            uvs = [(0, 0), (1, 0), (1, 1), (0, 1)]
            if datos.get("voltear"):
                uvs = [(1, 0), (0, 0), (0, 1), (1, 1)]
            if datos.get("voltear_v"):
                uvs = [(u, 1 - v) for u, v in uvs]
            GL.glBegin(GL.GL_QUADS)
            for (tu, tv), p in zip(uvs, self.esquinas_lienzo(datos), strict=True):
                GL.glTexCoord2f(tu, tv)
                GL.glVertex3f(*map(float, p))
            GL.glEnd()
            if a_traves:
                GL.glEnable(GL.GL_DEPTH_TEST)
            GL.glDepthMask(GL.GL_TRUE)
        GL.glBindTexture(GL.GL_TEXTURE_2D, 0)
        GL.glDisable(GL.GL_TEXTURE_2D)
        GL.glEnableClientState(GL.GL_VERTEX_ARRAY)

    def _construccion_usuario(self):
        """Ejes y puntos de construcción del usuario (naranja, como Fusion)."""
        cfg = self.config
        if not cfg.visibilidad.get("planos_usuario", True):
            return
        ejes = getattr(cfg, "ejes_usuario", [])
        if ejes:
            GL.glLineWidth(2.0)
            GL.glColor4f(*_color_plano(), 0.95)
            GL.glBegin(GL.GL_LINES)
            for i, _n, (p, dd) in ejes:
                a, b = self.segmento_eje(i, np.asarray(p, float), np.asarray(dd, float))
                GL.glVertex3f(*a)
                GL.glVertex3f(*b)
            GL.glEnd()
        pts = getattr(cfg, "puntos_usuario", [])
        if pts:
            GL.glPointSize(8.0)
            GL.glColor4f(*_color_plano(), 1.0)
            GL.glBegin(GL.GL_POINTS)
            for _i, _n, p in pts:
                GL.glVertex3f(*map(float, p))
            GL.glEnd()

    # ------------------------------------------------------------ OpenGL
    def initializeGL(self):
        # Contexto nuevo (también al cambiar de ventana): los búferes y texturas del anterior ya no existen.
        self._buffers, self._texturas = {}, {}
        self._tex_rosca = None
        self._entorno_metal_gl = None
        self._reflejo_gl = None
        self._material_gl = None
        self.info_gl = f"OpenGL {GL.glGetString(GL.GL_VERSION).decode()} — {GL.glGetString(GL.GL_RENDERER).decode()}"
        self._stencil = int(GL.glGetIntegerv(GL.GL_STENCIL_BITS)) > 0
        GL.glEnable(GL.GL_DEPTH_TEST)
        GL.glEnable(GL.GL_NORMALIZE)
        GL.glEnable(GL.GL_LIGHT0)
        GL.glLightModeli(GL.GL_LIGHT_MODEL_TWO_SIDE, GL.GL_TRUE)
        GL.glEnable(GL.GL_COLOR_MATERIAL)
        GL.glColorMaterial(GL.GL_FRONT_AND_BACK, GL.GL_AMBIENT_AND_DIFFUSE)
        # Mezcla separada: el color se mezcla con transparencia pero el ALFA del framebuffer queda en 1.
        # Con glBlendFunc simple, la grilla semitransparente dejaba alfa < 1 y Qt, al componer el
        # widget, mostraba puntos amarillos en los cruces (visto en evidencias/capturas).
        GL.glEnable(GL.GL_BLEND)
        GL.glBlendFuncSeparate(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA, GL.GL_ONE, GL.GL_ONE_MINUS_SRC_ALPHA)

    def _fondo(self):
        colores = temas.colores_lienzo()
        if self._colores_lienzo != colores:
            self._colores_lienzo = colores
            self._rejilla_cache = (None, None)
        GL.glClearColor(*temas.rgb_f(colores[0]), 1.0)
        GL.glClear(GL.GL_COLOR_BUFFER_BIT | GL.GL_DEPTH_BUFFER_BIT | GL.GL_STENCIL_BUFFER_BIT)

    def _z_suelo(self):
        if self.config.desfase_suelo:
            caja = self._caja_escena()
            if caja is not None:
                return float(caja[0][2])
        return 0.0

    def limite_rejilla(self, paso):
        """B-764: medio lado de la rejilla finita del diseño (como Fusion): REJILLA_POR_MODELO veces el modelo, al menos
        REJILLA_MEDIO_LADO_MIN, redondeado a una línea mayor para que el borde sea una línea marcada."""
        caja = self._caja_escena()
        modelo = float(max(np.abs(caja[0]).max(), np.abs(caja[1]).max())) if caja is not None else 0.0
        mayor = paso * self.subdivisiones_rejilla()
        minimo = max(REJILLA_MEDIO_LADO_MIN, self._medio_lado_vista())   # B-930: como Fusion, llena la vista
        return math.ceil(paso_lindo(max(minimo, REJILLA_POR_MODELO * modelo)) / mayor) * mayor

    def _medio_lado_vista(self):
        """Media diagonal de la ventana del visor, en mm, si la rejilla se mira de frente (vistas Frontal, Superior…);
        en perspectiva oblicua 0: ahí sigue la rejilla finita de B-764."""
        if abs(float(self.R[2] @ self._plano_rejilla_diseno().normal)) < 0.98:
            return 0.0
        return math.hypot(self.width(), self.height()) / 2 / self.px_por_mm()

    def opacidad_rasante(self, plano):
        """B-764: mirada rasante, la rejilla es un moiré que se deforma al orbitar: se apaga bajo ~17° de elevación."""
        return min(1.0, abs(float(self.R[2] @ plano.normal)) / _REJILLA_RASANTE)

    def _plano_rejilla_diseno(self):
        # Con XY de canto, la normal más alineada con la cámara da la rejilla menos deformada.
        x, y, z = self.R[2]
        if abs(z) >= _REJILLA_RASANTE:
            return _PLANOS_REJILLA["XY"]
        return _PLANOS_REJILLA["YZ" if abs(x) >= abs(y) else "XZ"]

    @staticmethod
    def _ejes_rejilla(plano, cu, cv, ext, limite):
        a0, a1 = (-limite, limite) if limite is not None else (-np.inf, np.inf)
        for eje, ext_uv in ((plano.u, ((max(cu - ext, a0), 0), (min(cu + ext, a1), 0))),
                            (plano.v, ((0, max(cv - ext, a0)), (0, min(cv + ext, a1))))):
            if sum(ext_uv[0]) >= sum(ext_uv[1]):     # la ventana quedó fuera de la rejilla finita
                continue
            uv, desvanecer = tramos_desvanecidos(np.array([ext_uv], float), (cu, cv), ext)
            col = np.empty((len(uv), 4), np.float32)
            col[:, :3] = _color_eje(int(np.argmax(np.abs(eje))))
            col[:, 3] = 0.85 * desvanecer
            ver = (plano.origen + np.outer(uv[:, 0], plano.u) + np.outer(uv[:, 1], plano.v)).astype(np.float32)
            yield ver, col

    def _rejilla(self, plano, paso, color_ejes=True, limite=None):
        """Rejilla sobre un plano, centrada en la zona que se está mirando (líneas mayores cada `subdivisiones_rejilla`),
        desvanecida hacia el borde y al mirarla rasante (B-764); con `limite`, finita."""
        oscuro = self.config.oscuro()
        if self.config.entorno == "tema":           # el color de la rejilla lo da el tema; los otros entornos, el suyo
            rojo, verde, azul = temas.rgb_f(temas.color("rejilla"))
        else:
            rojo, verde, azul = (0.62, 0.66, 0.74) if oscuro else (0.35, 0.38, 0.45)
        n = max(40, math.ceil(self._medio_lado_vista() / paso) + 2 * self.subdivisiones_rejilla())  # B-930: el desvanecido empieza fuera de la vista
        ext = paso * n
        cu, cv = plano.a_uv(self.objetivo)
        cada = self.subdivisiones_rejilla()
        cu, cv = round(cu / (cada * paso)) * cada * paso, round(cv / (cada * paso)) * cada * paso
        clave = (tuple(plano.origen), tuple(plano.u), tuple(plano.v), paso, cu, cv, rojo, verde, azul, oscuro, cada,
                 limite, color_ejes)
        if self._rejilla_cache[0] != clave:     # cambia al desplazar o al cambiar el paso, no en cada cuadro
            lineas = lineas_rejilla(plano, paso, (cu, cv), (rojo, verde, azul), oscuro, n, cada, limite)
            ejes = tuple(self._ejes_rejilla(plano, cu, cv, ext, limite)) if color_ejes else ()
            self._rejilla_cache = (clave, (lineas, ejes))
        lineas, ejes = self._rejilla_cache[1]
        rasante = self.opacidad_rasante(plano)
        GL.glDepthMask(GL.GL_FALSE)        # sin escribir profundidad: una cara pegada al plano del boceto tapa la rejilla
        GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
        GL.glEnableClientState(GL.GL_COLOR_ARRAY)
        for i, (vertices, colores) in enumerate((lineas, *ejes)):
            if not len(vertices):
                continue
            if rasante < 1.0:
                colores = colores * np.array([1, 1, 1, rasante], np.float32)
            GL.glLineWidth((2.5 if self.plano_boceto is not None else 1.5) if i else 1.0)   # P-470: ejes del boceto reforzados
            GL.glColorPointer(4, GL.GL_FLOAT, 0, colores)
            GL.glVertexPointer(3, GL.GL_FLOAT, 0, vertices)
            GL.glDrawArrays(GL.GL_LINES, 0, len(vertices))
        GL.glDisableClientState(GL.GL_COLOR_ARRAY)
        GL.glDepthMask(GL.GL_TRUE)

    def _cuadro_plano(self, plano, rect, color, alfa, resaltado=False):
        u0, v0, u1, v1 = rect
        esquinas = [plano.a_3d(u0, v0), plano.a_3d(u1, v0), plano.a_3d(u1, v1), plano.a_3d(u0, v1)]
        GL.glDepthMask(GL.GL_FALSE)
        if resaltado:
            color = estilo_asas.rgb("resaltado")
        GL.glColor4f(*color, 0.30 if resaltado else alfa)
        GL.glBegin(GL.GL_QUADS)
        for p in esquinas:
            GL.glVertex3f(*p)
        GL.glEnd()
        GL.glColor4f(*color, 0.9 if resaltado else min(0.5, 5 * alfa))
        GL.glLineWidth(1.2)
        GL.glBegin(GL.GL_LINE_LOOP)
        for p in esquinas:
            GL.glVertex3f(*p)
        GL.glEnd()
        GL.glDepthMask(GL.GL_TRUE)

    def _origen_y_planos(self):
        cfg, vis, L = self.config, self.config.visibilidad, self._tam_planos()
        eligiendo = self.eligiendo_planos()
        if not eligiendo:                   # al pedir un plano se dibujan después, encima del cuerpo (`_planos_encima`)
            for ref, pl, rect in self.planos_elegibles():
                if self.plano_visible(ref):
                    self._cuadro_plano(pl, rect, _color_plano(), 0.02 if self._plano_secundario(pl) else 0.12)
        if vis["ejes_origen"]:
            GL.glLineWidth(1.0)      # B-761: finos, como Fusion
            GL.glBegin(GL.GL_LINES)
            for i, clave in enumerate("xyz"):
                if cfg.origen.get(clave):
                    GL.glColor3f(*_color_eje(i))
                    GL.glVertex3f(0, 0, 0)
                    GL.glVertex3f(*(np.identity(3)[i] * L))
            GL.glEnd()
        origen_rejilla = cfg.rejilla and self.plano_boceto is None
        if vis["punto_origen"] and self.plano_boceto is not None:     # P-470: origen del boceto bien visible
            GL.glPointSize(9.0)
            GL.glColor3f(*colores_boceto.rgb("origen"))
            GL.glBegin(GL.GL_POINTS)
            GL.glVertex3f(*self.plano_boceto.origen)
            GL.glEnd()
        if vis["punto_origen"] and (cfg.origen.get("o") or eligiendo or origen_rejilla):
            GL.glPointSize(7.0)
            GL.glColor3f(*colores_boceto.rgb("origen"))
            GL.glBegin(GL.GL_POINTS)
            GL.glVertex3f(0, 0, 0)
            GL.glEnd()

    def _planos_encima(self):
        """B-610: mientras un campo pide un plano, los planos de origen y de construcción se dibujan encima de los
        cuerpos (sin prueba de profundidad), semitransparentes."""
        hover = self._hover[1] if self._hover and self._hover[0] == "plano" else None
        planos = self.planos_elegibles()
        for ref, pl, rect in planos:                # B-764: la parte a la vista, con prueba de profundidad (un cuerpo la tapa)
            self._cuadro_plano(pl, rect, _color_plano(), 0.10, ref == hover)
        GL.glDepthFunc(GL.GL_GREATER)               # lo que queda detrás del cuerpo, apenas insinuado (se puede elegir igual)
        for ref, pl, rect in planos:
            self._cuadro_plano(pl, rect, _color_plano(), 0.03, ref == hover)
        GL.glDepthFunc(GL.GL_LESS)

    def _usar_material(self, material):
        estado = material[1] if material else self._material_base_gl
        if estado != self._material_gl:
            dureza, especular = estado
            GL.glMaterialf(GL.GL_FRONT_AND_BACK, GL.GL_SHININESS, dureza)
            GL.glMaterialfv(GL.GL_FRONT_AND_BACK, GL.GL_SPECULAR, especular)
            self._material_gl = estado
        reflejo = material[2] if material else 0
        if reflejo == self._reflejo_gl:
            return
        if reflejo:
            # shortcut: cielo/suelo en el marco de la cámara, sin entorno HDR hasta usar otro motor de dibujo.
            if self._entorno_metal_gl is None:
                self._entorno_metal_gl = int(GL.glGenTextures(1))
                GL.glTexGeni(GL.GL_T, GL.GL_TEXTURE_GEN_MODE, GL.GL_SPHERE_MAP)
                GL.glBindTexture(GL.GL_TEXTURE_2D, self._entorno_metal_gl)
                GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MIN_FILTER, GL.GL_LINEAR)
                GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MAG_FILTER, GL.GL_LINEAR)
                GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_T, GL.GL_CLAMP_TO_EDGE)
                cielo = np.clip(0.5 + np.linspace(-0.5, 0.5, 64) / 0.2, 0, 1)
                gris = (255 * (1 - 0.65 * (1 - cielo[:, None]) * np.linspace(0, 1, 4))).astype(np.uint8)
                GL.glTexImage2D(GL.GL_TEXTURE_2D, 0, GL.GL_RGB, 4, 64, 0, GL.GL_RGB, GL.GL_UNSIGNED_BYTE,
                                np.repeat(gris, 3, axis=1))
            if not self._reflejo_gl:
                GL.glBindTexture(GL.GL_TEXTURE_2D, self._entorno_metal_gl)
                GL.glEnable(GL.GL_TEXTURE_GEN_T)
                GL.glEnable(GL.GL_TEXTURE_2D)
            GL.glTexCoord2f(0.125 + 0.75 * reflejo, 0)
        else:
            self._apagar_reflejo()
        self._reflejo_gl = reflejo

    def _apagar_reflejo(self):
        if self._reflejo_gl:
            GL.glDisable(GL.GL_TEXTURE_2D)
            GL.glDisable(GL.GL_TEXTURE_GEN_T)
            self._reflejo_gl = 0

    def _dibujar_caras(self, alfa=1.0, transparentes=False):
        """Caras de los cuerpos: primero los opacos; los de opacidad < 1 en una segunda pasada."""
        GL.glEnableClientState(GL.GL_NORMAL_ARRAY)
        for i, m in enumerate(self._mallas):
            v, n = m["v"], m["n"]
            op = self.opacidad.get(m["id"], 1.0) * alfa
            if not len(v) or (op < 0.999 and alfa >= 0.999) != transparentes:
                continue
            self._recortar_gl(m["id"])
            colores = self._colores_vertice.get(m["id"])
            dinamico = self.funcion_colores is not None and (self.ids_colores is None or m["id"] in self.ids_colores)
            if m["id"] in self.mallas_analisis:
                v, n, colores = self.mallas_analisis[m["id"]]
                dinamico = dinamico and colores is None         # malla fina de «Calidad alta», con colores que siguen a la cámara
            if dinamico:
                ojo = None if self.ortografica else self.ojo()      # H-56: en perspectiva, la vista por vértice
                clave = (m["id"], id(v), self.R.tobytes(), None if ojo is None else ojo.tobytes())
                if clave not in self._cache_dinamico:
                    if len(self._cache_dinamico) > 64:
                        self._cache_dinamico.clear()
                    self._cache_dinamico[clave] = np.asarray(self.funcion_colores(n, self.R[2], puntos=v, ojo=ojo),
                                                             np.float32)
                colores = self._cache_dinamico[clave]
            elif colores is None:               # los colores por vértice (análisis) van con la malla fina
                partida = self._mallas_partidas_aspecto.get(m["id"]) if alfa >= 0.999 else None
                v, n = partida[1] if partida else self._malla_dibujo(i, m)
            if not len(v) or op <= 0.001:
                continue
            por_vertice = colores is not None and len(colores) == len(v)
            material = None if por_vertice else m.get("material_gl")
            self._usar_material(material)
            if por_vertice:
                GL.glEnableClientState(GL.GL_COLOR_ARRAY)
                GL.glColorPointer(3, GL.GL_FLOAT, 0, colores)
            else:
                GL.glColor4f(*(material[0] if material else self._color_pieza(m)), op)
            if transparentes:
                GL.glDepthMask(GL.GL_FALSE)
            t = self.transformaciones.get(m["id"])
            if t is not None:
                GL.glPushMatrix()
                GL.glMultMatrixf(np.asarray(t, float).T.astype(np.float32))
            self._apuntar(v, n)
            GL.glDrawArrays(GL.GL_TRIANGLES, 0, len(v))
            if t is not None:
                GL.glPopMatrix()
            if transparentes:
                GL.glDepthMask(GL.GL_TRUE)
            if por_vertice:
                GL.glDisableClientState(GL.GL_COLOR_ARRAY)
        GL.glDisableClientState(GL.GL_NORMAL_ARRAY)

    def set_caras_pintadas(self, caras):
        """Caras con un aspecto propio (Aspecto › Aplicar a: Caras): [(id de cuerpo, vértices, normales, color)]."""
        self.caras_pintadas = list(caras)
        self._material_caras_gl = {}
        self.update()

    def set_opacidad_caras_aspecto(self, opacidades, base):
        """Para ver a través de una cara, no se puede dejar debajo su triángulo opaco original."""
        from ..nucleo import render_cpu as rc
        from ..timeline import aspectos_doc as ad

        alfas, separar, partidas = {}, {}, {}
        propiedades, previa = self._propiedades_aspecto()
        nuevas = previa.get("opacidad_caras", {})
        acabados = previa.get("acabados_caras", {})
        guardadas = {}
        for cid, v, _n, rgb in self.caras_pintadas:
            info = opacidades.get(id(v))
            if info is None:
                continue
            ref, alfa = info
            if cid not in guardadas:
                guardadas[cid] = {json.dumps(r, sort_keys=True, default=str): c.get("acabado")
                                  for r, c in ad.caras_propias(propiedades.get(cid, {}))}
            clave_ref = json.dumps(ref, sort_keys=True, default=str)
            clave_previa = (cid, clave_ref)
            acabado = (acabados.get(clave_previa) if clave_previa in nuevas or clave_previa in acabados
                       else guardadas[cid].get(clave_ref))
            self._material_caras_gl[id(v)] = _material_aspecto(rgb, acabado)
            alfa *= base.get(cid, 1.0)
            alfas[id(v)] = alfa
            if alfa < 0.999 or self.opacidad.get(cid, 1.0) < 0.999:
                separar.setdefault(cid, []).append((ref, v))
        for cid, caras in separar.items():
            forma = self._formas.get(cid)
            if forma is None:
                continue
            clave = (id(forma), tuple(id(v) for _ref, v in caras))
            anterior = self._mallas_partidas_aspecto.get(cid)
            if anterior is not None and anterior[0] == clave:
                partidas[cid] = anterior
                continue
            formas = [f for ref, _v in caras if (f := ad.cara_de(self._estado, ref)) is not None]
            if formas:
                v, n, _ = rc.malla_suave_aparte(forma, formas, self._deflexion(forma), self.config.angular)
                partidas[cid] = (clave, (v, n))
        self._alfa_caras_aspecto, self._mallas_partidas_aspecto = alfas, partidas

    def _dibujar_caras_pintadas(self, transparentes=False):
        """Cada cara pintada se dibuja otra vez con su color, un pelo más cerca que la del cuerpo (offset de polígono)."""
        if not self.caras_pintadas:
            return
        GL.glEnableClientState(GL.GL_NORMAL_ARRAY)
        GL.glPolygonOffset(-1.0, -1.0)
        for cid, v, n, color in self.caras_pintadas:
            op = self._alfa_caras_aspecto.get(id(v), self.opacidad.get(cid, 1.0))
            if not len(v) or op <= 0.001 or (op < 0.999) != transparentes:
                continue
            self._recortar_gl(cid)
            material = self._material_caras_gl.get(id(v))
            self._usar_material(material)
            GL.glColor4f(*(material[0] if material else color), op)
            if op < 0.999:
                GL.glDepthMask(GL.GL_FALSE)
            t = self.transformaciones.get(cid)
            if t is not None:
                GL.glPushMatrix()
                GL.glMultMatrixf(np.asarray(t, float).T.astype(np.float32))
            self._apuntar(v, n)
            GL.glDrawArrays(GL.GL_TRIANGLES, 0, len(v))
            if t is not None:
                GL.glPopMatrix()
            if op < 0.999:
                GL.glDepthMask(GL.GL_TRUE)
        GL.glPolygonOffset(1.0, 1.0)
        GL.glDisableClientState(GL.GL_NORMAL_ARRAY)

    def _dibujar_aristas(self):
        for m in self._mallas:
            seg = m["seg"]
            if len(seg) and self.opacidad.get(m["id"], 1.0) > 0.05:
                self._recortar_gl(m["id"])
                t = self.transformaciones.get(m["id"])
                if t is not None:
                    GL.glPushMatrix()
                    GL.glMultMatrixf(np.asarray(t, float).T.astype(np.float32))
                self._apuntar(seg)
                GL.glDrawArrays(GL.GL_LINES, 0, len(seg))
                if t is not None:
                    GL.glPopMatrix()

    def _cuerpos(self):
        estilo = self.config.estilo_visual
        con_color = estilo.startswith("sombreado")
        solo_profundidad = estilo in ("alambrico_ocultas", "alambrico_visibles")
        oscuro = self.config.fondo_oscuro()
        if con_color or solo_profundidad:
            GL.glEnable(GL.GL_POLYGON_OFFSET_FILL)
            GL.glPolygonOffset(1.0, 1.0)
            GL.glEnable(GL.GL_LIGHTING)
            if solo_profundidad:
                GL.glColorMask(GL.GL_FALSE, GL.GL_FALSE, GL.GL_FALSE, GL.GL_FALSE)
            self._dibujar_caras()
            if not solo_profundidad:
                self._dibujar_caras_pintadas()
                self._dibujar_caras(transparentes=True)
                self._dibujar_caras_pintadas(transparentes=True)
            self._apagar_reflejo()
            GL.glColorMask(GL.GL_TRUE, GL.GL_TRUE, GL.GL_TRUE, GL.GL_TRUE)
            if con_color:
                self._dibujar_sombras_rosca()
            GL.glDisable(GL.GL_LIGHTING)
            GL.glDisable(GL.GL_POLYGON_OFFSET_FILL)
        claro = not con_color and oscuro
        if estilo != "sombreado" and not (estilo == "sombreado_aristas" and self._degradado > len(DEGRADACION)):
            GL.glLineWidth(1.4 if not con_color else 1.2)
            GL.glColor3f(*colores_boceto.rgb("aristas", claro))
            if estilo == "alambrico":
                GL.glDisable(GL.GL_DEPTH_TEST)
            self._dibujar_aristas()
            GL.glEnable(GL.GL_DEPTH_TEST)
        if estilo in ("sombreado_ocultas", "alambrico_ocultas"):
            GL.glDepthFunc(GL.GL_GREATER)
            GL.glEnable(GL.GL_LINE_STIPPLE)
            GL.glLineStipple(2, 0x3333)
            GL.glLineWidth(1.0)
            GL.glColor4f(*colores_boceto.rgb("ocultas", claro), 0.75)
            self._dibujar_aristas()
            GL.glDisable(GL.GL_LINE_STIPPLE)
            GL.glDepthFunc(GL.GL_LESS)

    def _efectos_suelo(self, z):
        ef, oscuro = self.config.efectos, self.config.fondo_oscuro()
        caja = self._caja_escena()
        radio = 50.0 if caja is None else max(float(np.linalg.norm(caja[1] - caja[0])), 10.0)
        c = self.objetivo
        if ef.get("reflejo") and self._mallas:
            GL.glPushMatrix()
            GL.glTranslatef(0, 0, 2 * z)
            GL.glScalef(1, 1, -1)
            GL.glEnable(GL.GL_LIGHTING)
            self._dibujar_caras(alfa=0.28)
            self._apagar_reflejo()
            GL.glDisable(GL.GL_LIGHTING)
            GL.glPopMatrix()
        if ef.get("suelo") or ef.get("reflejo"):
            ext = radio * 2.5
            GL.glDepthMask(GL.GL_FALSE)
            GL.glColor4f(*colores_boceto.rgb("suelo", oscuro), 0.75 if ef.get("reflejo") else 0.9)
            GL.glBegin(GL.GL_QUADS)
            for dx, dy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                GL.glVertex3f(c[0] + dx * ext, c[1] + dy * ext, z)
            GL.glEnd()
            GL.glDepthMask(GL.GL_TRUE)
        if ef.get("sombra_suelo") and self._mallas:
            luz = _normalizar(np.array([0.35, 0.45, 1.0]))
            m = np.identity(4)
            m[0, 2], m[1, 2], m[2, 2] = -luz[0] / luz[2], -luz[1] / luz[2], 0.0
            m[0, 3], m[1, 3], m[2, 3] = luz[0] / luz[2] * z, luz[1] / luz[2] * z, z + radio * 1e-3
            if self._stencil:   # cada píxel se oscurece una sola vez aunque se pisen triángulos
                GL.glClear(GL.GL_STENCIL_BUFFER_BIT)
                GL.glEnable(GL.GL_STENCIL_TEST)
                GL.glStencilFunc(GL.GL_EQUAL, 0, 0xFF)
                GL.glStencilOp(GL.GL_KEEP, GL.GL_KEEP, GL.GL_INCR)
            GL.glPushMatrix()
            GL.glMultMatrixf(m.T.astype(np.float32))
            GL.glDepthMask(GL.GL_FALSE)
            GL.glColor4f(*colores_boceto.rgb("sombra"), 0.30)
            for i, m in enumerate(self._mallas):
                v = self._malla_dibujo(i, m)[0]
                if len(v):
                    self._apuntar(v)
                    GL.glDrawArrays(GL.GL_TRIANGLES, 0, len(v))
            GL.glDepthMask(GL.GL_TRUE)
            GL.glPopMatrix()
            GL.glDisable(GL.GL_STENCIL_TEST)

    def _triangulos_planos(self, tris, color, alfa):
        if not len(tris):
            return
        GL.glEnable(GL.GL_POLYGON_OFFSET_FILL)
        GL.glPolygonOffset(-2.0, -2.0)
        GL.glDepthMask(GL.GL_FALSE)
        GL.glColor4f(*color, alfa)
        GL.glVertexPointer(3, GL.GL_FLOAT, 0, tris)
        GL.glDrawArrays(GL.GL_TRIANGLES, 0, len(tris))
        GL.glDepthMask(GL.GL_TRUE)
        GL.glDisable(GL.GL_POLYGON_OFFSET_FILL)

    def paintGL(self):
        inicio = self._t_cuadro = time.perf_counter()
        self._ajustar_degradado()
        cfg = self.config
        efectos_cfg, cfg.efectos = cfg.efectos, self.efectos_visibles()
        try:
            self._pintar_vista(cfg)
        finally:
            cfg.efectos = efectos_cfg
            self._ms_cuadro = (time.perf_counter() - inicio) * 1000
            if self._cuadros_uso is not None:
                self._cuadros_uso.append(self._ms_cuadro)
            self._nombres_planos.actualizar()
            self._regla_escala.actualizar()

    def _pintar_vista(self, cfg):
        # No se llama `_pintar`: LienzoRender (render.py) tiene su propio `_pintar` con otra firma, y sin GLSL cae acá.
        self._barrer_buffers()
        self._elegir_niveles()
        (GL.glEnable if cfg.efectos.get("aa", True) else GL.glDisable)(GL.GL_MULTISAMPLE)
        self._fondo()
        proy, vista = self._matrices()
        GL.glMatrixMode(GL.GL_PROJECTION)
        GL.glLoadMatrixf(proy.T.astype(np.float32))
        GL.glMatrixMode(GL.GL_MODELVIEW)
        GL.glLoadIdentity()
        luz = ENTORNOS.get(cfg.entorno, ENTORNOS["tema"])[3]
        ambiente, (rojo, verde, azul), reflejo, dureza = LUZ_ENTORNO.get(cfg.entorno, LUZ_VISOR_DEFECTO)
        if colores_boceto.propio("luz"):
            rojo, verde, azul = colores_boceto.rgb("luz")
        if colores_boceto.propio("ambiente"):
            ambiente = colores_boceto.rgb("ambiente")
        brillo = 1.0 if cfg.entorno == "tema" else 0.35
        self._material_base_gl = dureza, (0.35 * brillo, 0.35 * brillo, 0.35 * brillo, 1.0)
        luces = LUCES_VISOR.get(cfg.luces, LUCES_VISOR["una"])
        for i in range(len(LUCES_VISOR["tres"])):
            ident = GL.GL_LIGHT0 + i
            if i >= len(luces):
                GL.glDisable(ident)
                continue
            posicion, k_dif, k_esp = luces[i]
            difusa, especular = luz * k_dif, reflejo * k_esp
            GL.glEnable(ident)
            GL.glLightfv(ident, GL.GL_DIFFUSE, (difusa * rojo, difusa * verde, difusa * azul, 1))
            GL.glLightfv(ident, GL.GL_AMBIENT, (*ambiente, 1) if i == 0 else (0, 0, 0, 1))
            GL.glLightfv(ident, GL.GL_SPECULAR, (especular * rojo, especular * verde, especular * azul, 1))
            GL.glLightfv(ident, GL.GL_POSITION, (*posicion, 0.0))   # luces fijas respecto de la cámara
        GL.glLoadMatrixf(vista.T.astype(np.float32))
        GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
        GL.glDisable(GL.GL_LIGHTING)

        z = self._z_suelo()
        if any(cfg.efectos.get(k) for k in ("suelo", "sombra_suelo", "reflejo")):
            self._efectos_suelo(z)
        # El generador conserva su contrato fuera del dibujo; _rejilla pertenece a B-930.
        _, grilla, oscuro = self._colores_lienzo
        estilo = _grilla_en_dibujo.set((temas.rgb_f(grilla), oscuro, 0.90 if self.plano_boceto is not None else REJILLA_ALFA_3D))
        try:
            if self.plano_boceto is not None:
                if self.opciones_boceto.get("rejilla", True):
                    self._rejilla(self.plano_boceto, self.paso_boceto or self.paso_rejilla())
            elif cfg.rejilla:
                paso = self.paso_rejilla()
                self._rejilla(self._plano_rejilla_diseno(), paso, limite=self.limite_rejilla(paso))
        finally:
            _grilla_en_dibujo.reset(estilo)
        self._origen_y_planos()

        planos = self._planos_corte()
        for i, (n, o) in enumerate(planos):
            GL.glClipPlane(GL.GL_CLIP_PLANE0 + i, (-float(n[0]), -float(n[1]), -float(n[2]), float(n @ o)))
            GL.glEnable(GL.GL_CLIP_PLANE0 + i)
        de = [self.cortes_de[i] if i < len(self.cortes_de) else None for i in range(len(self.cortes[:4]))]
        self._recorte_gl = [None] * (len(planos) - len(de)) + de       # el «Corte» del boceto va primero y corta todo
        self._cuerpos()
        self._recorte_gl = []
        for i in range(5):
            GL.glDisable(GL.GL_CLIP_PLANE0 + i)
        if self.eligiendo_planos():
            self._planos_encima()
        if cfg.lienzos:
            self._dibujar_lienzos()

        if cfg.visibilidad.get("bocetos", True) and len(self._bocetos):
            GL.glLineWidth(2.0)
            GL.glColor3f(*colores_boceto.rgb("libre", cfg.fondo_oscuro()))
            self._apuntar(self._bocetos)
            GL.glDrawArrays(GL.GL_LINES, 0, len(self._bocetos))
        if cfg.visibilidad.get("bocetos", True):
            if len(self._construccion):
                GL.glEnable(GL.GL_LINE_STIPPLE)
                GL.glLineStipple(3, 0x5555)
                GL.glLineWidth(1.4)
                GL.glColor3f(*colores_boceto.rgb("construccion", cfg.fondo_oscuro()))
                self._apuntar(self._construccion)
                GL.glDrawArrays(GL.GL_LINES, 0, len(self._construccion))
                GL.glDisable(GL.GL_LINE_STIPPLE)
            self._triangulos_planos(self._perfiles_hechos, colores_boceto.rgb("perfil"), 0.30)
        if self.plano_boceto is not None and self.opciones_boceto.get("perfil", True):
            self._triangulos_planos(self._perfiles, colores_boceto.rgb("perfil"), 0.30)
        if self._hover and self._hover[0] == "cara":
            self._triangulos_planos(self._hover[1], estilo_asas.rgb("resaltado"), 0.45 * estilo_asas.opacidad("resaltado"))
        self._construccion_usuario()
        GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
        for nombre, prims in self._capas_en_orden():
            if nombre == "seleccion":
                self._dibujar_primitivas(prims, estilo_asas.rgb("seleccion"), opacidad=estilo_asas.opacidad("seleccion"))
            else:
                self._dibujar_primitivas(prims, NARANJA_PLANO)
        if self._hover_ent is not None:
            self._dibujar_primitivas(self._prims_hover(), estilo_asas.rgb("resaltado"),
                                     opacidad=estilo_asas.opacidad("resaltado"))
        if self.mostrando_centro_giro():
            self._dibujar_primitivas(self.primitivas_centro_giro(), NARANJA_PLANO)
        GL.glDisableClientState(GL.GL_VERTEX_ARRAY)
        self._avisar_camara()

    def _firma_camara(self):
        return self.matriz_mvp().tobytes(), self.width(), self.height()

    def _avisar_camara(self):
        """Deduplica avisos de cámara y tamaño entre actualizaciones y cuadros."""
        if not hasattr(self, "_firma_aviso"):
            return
        firma = self._firma_camara()
        if firma != self._firma_aviso:
            self._firma_aviso = firma
            self.camara_cambiada.emit()

    def mostrando_centro_giro(self):
        """El indicador del centro de giro se ve solo mientras el arrastre en curso es una órbita."""
        return self.config.indicador_giro and self._accion == "orbita"

    def centro_giro(self):
        """Alrededor de qué punto gira la órbita (B-398): el centro de la caja de lo que se ve, o el origen si no hay
        nada. No es el objetivo de la cámara: desplazar o acercar hacia el cursor lo corren, y la órbita giraba
        alrededor de un punto vacío."""
        caja = self._caja_escena()
        return np.zeros(3) if caja is None else (caja[0] + caja[1]) / 2

    def primitivas_centro_giro(self):
        """Cruz y punto en el centro de giro, de tamaño fijo en píxeles."""
        c = self.centro_giro()
        prof = self.distancia if self.ortografica else max(self.distancia + float((self.objetivo - c) @ self.R[2]), 1e-3)
        r = 9.0 * prof / self.distancia / self.px_por_mm()          # 9 px a la profundidad del centro, no a la del objetivo
        cruz = np.array([c - self.R[0] * r, c + self.R[0] * r, c - self.R[1] * r, c + self.R[1] * r], np.float32)
        return [("lineas", cruz, NARANJA_PLANO, 2.5), ("puntos", c.reshape(1, 3), (1.0, 1.0, 1.0), 6.0)]

    # ------------------------------------------------------------ ratón y teclado
    def accion_raton(self, boton, mods):
        """Qué hace un arrastre según el modo activo y el esquema de Preferencias: los de OmniCAD, Fusion y Tinkercad,
        y los presets de Fusion para Alias, Inventor, PowerMill y SolidWorks (fusion-preferences-reference)."""
        mayus = bool(mods & Qt.ShiftModifier)
        alt = bool(mods & Qt.AltModifier)
        ctrl = bool(mods & Qt.ControlModifier)
        if self.modo in ("orbita", "encuadre", "zoom") and boton == Qt.LeftButton:
            return self.modo
        esquema = self.config.esquema_raton
        if esquema == "alias":                  # Mayús+Alt: izquierdo órbita, medio encuadre, derecho zoom
            if mayus and alt:
                return {Qt.LeftButton: "orbita", Qt.MiddleButton: "encuadre", Qt.RightButton: "zoom"}.get(boton)
            return "encuadre" if boton == Qt.MiddleButton else None
        if esquema == "inventor":               # F2 encuadre, F3 zoom y F4 órbita, arrastrando con el izquierdo
            if boton == Qt.LeftButton:
                return {Qt.Key_F2: "encuadre", Qt.Key_F3: "zoom", Qt.Key_F4: "orbita"}.get(self._tecla_nav)
            if boton == Qt.MiddleButton:
                return "orbita" if mayus else "encuadre"
            return None
        if esquema == "powermill":              # medio órbita, Mayús+medio encuadre
            return (("encuadre" if mayus else "orbita") if boton == Qt.MiddleButton else None)
        if esquema == "solidworks":             # medio órbita, Ctrl+medio encuadre
            return (("encuadre" if ctrl else "orbita") if boton == Qt.MiddleButton else None)
        if boton == Qt.MiddleButton and mayus:
            return "orbita"
        if esquema == "fusion":
            return "encuadre" if boton == Qt.MiddleButton else None
        if esquema == "tinkercad":
            if boton == Qt.RightButton:
                return "encuadre" if mayus else "orbita"
            return "encuadre" if boton == Qt.MiddleButton else None
        if boton == Qt.LeftButton:
            return "encuadre" if mayus else "orbita"
        return "encuadre" if boton in (Qt.MiddleButton, Qt.RightButton) else None

    def mousePressEvent(self, e):
        self._cancelar_animacion()
        self._doble_clic = False           # Qt manda el press antes del doble clic: una marca vieja no sobrevive
        if self._arrastrando:              # otro botón durante el arrastre de un componente: lo cancela
            self.cancelar_arrastre()
            return
        pos = e.position()
        self._presion = (pos, e.button())
        if e.button() == Qt.LeftButton and self.modo in ("elegir_plano", "mirar"):
            hit = self.elegir(pos)
            if hit is not None and hit["plano"] is not None:
                if self.modo == "mirar":
                    self.mirar_a_plano(hit["plano"])
                    self.set_modo(None)
                else:
                    self.plano_elegido.emit(hit)
            elif hit is not None and self.modo == "elegir_plano":
                self.cara_no_admitida.emit()
            elif self.modo == "mirar":
                self.mirar_sin_cara.emit()
            return
        if e.button() == Qt.LeftButton and self.modo == "sel_libre":
            self._lazo = [pos]
            return
        if e.button() == Qt.LeftButton and self.modo == "sel_pintura":
            self._lazo = []
            hit = self.elegir_entidad(pos)
            if hit is not None:
                self.entidad_pintada.emit(hit)
            return
        if e.button() == Qt.LeftButton and self.modo in ("ventana", "sel_ventana"):
            self._empezar_banda(pos.toPoint())
            return
        self._ultimo, self._boton = pos, e.button()
        self._accion = self.accion_raton(e.button(), e.modifiers())
        if self._accion == "orbita":
            self.update()                   # aparece el indicador del centro de giro
        if e.button() == Qt.RightButton and self._accion is None:
            self._gesto_inicio = pos
        if e.button() == Qt.LeftButton and self._accion is None and self.modo is None and self.filtro:
            self._largo_hecho = False
            self._t_largo.start()
        if (e.button() == Qt.LeftButton and self._accion is None and self.modo is None and self.filtro
                and (self.ventana_libre or self.ventana_en_comando)):
            self._banda_pendiente = pos.toPoint()     # en Fusion, arrastrar en la vista hace la ventana

    def _empezar_banda(self, inicio):
        self._banda_inicio = inicio
        if self._banda is None:
            self._banda = BandaSeleccion(self)
        self._banda.zoom = self.modo == "ventana"
        self._banda.cruce = False
        self._banda.setGeometry(QRect(inicio, QSize()))
        self._banda.show()
        self._banda.raise_()

    def mouseReleaseEvent(self, e):
        if self._arrastrando:
            self._soltar_arrastre()
            return
        if self._banda_inicio is not None:
            inicio, fin = self._banda_inicio, e.position().toPoint()
            rect = QRect(inicio, fin).normalized()
            self._banda.hide()
            self._banda_inicio = None
            libre, self._banda_libre = self._banda_libre, False
            self._presion = None
            if (self.modo == "sel_ventana" or libre) and not (self._sin_capturar or self.separado):
                # De izquierda a derecha: lo que queda adentro; de derecha a izquierda: lo que toca (como Fusion).
                poli = [(rect.left(), rect.top()), (rect.right(), rect.top()), (rect.right(), rect.bottom()),
                        (rect.left(), rect.bottom())]
                if rect.width() > 3 and rect.height() > 3:
                    self.seleccion_region.emit(poli, fin.x() < inicio.x())
            else:
                self.zoom_ventana(rect)
            return
        if self._lazo is not None:
            puntos, self._lazo = self._lazo, None
            self._capas.pop("lazo", None)
            self.update()
            if self.modo == "sel_libre" and len(puntos) >= 3:
                self.seleccion_region.emit([(p.x(), p.y()) for p in puntos], False)
            return
        era_orbita = self._accion == "orbita"
        self._boton, self._accion = None, None
        if era_orbita:
            self.update()                   # se oculta el indicador del centro de giro
        self._banda_pendiente = None
        self._t_largo.stop()
        if self._largo_hecho and e.button() == Qt.LeftButton:
            self._largo_hecho, self._presion = False, None
            return
        gesto, self._gesto_inicio = self._gesto_inicio, None
        if e.button() == Qt.RightButton and gesto is not None:
            d = e.position() - gesto
            if math.hypot(d.x(), d.y()) > 40:          # gesto: clic derecho, arrastrar hacia el comando y soltar
                from .menu_radial import sector
                self._presion = None
                self.gesto_radial.emit(sector(d.x(), d.y()))
                return
        presion, self._presion = self._presion, None
        doble, self._doble_clic = self._doble_clic, False
        if presion is None or presion[1] != e.button() or doble:
            return
        movido = (e.position() - presion[0]).manhattanLength() > 4
        if movido or self.modo not in (None,):
            return
        if e.button() == Qt.LeftButton and self.filtro:
            from .. import registro_uso
            inicio_pick = time.perf_counter() if registro_uso.activo is not None else None
            hit = None if self._sin_capturar else self.elegir_entidad(e.position())
            if inicio_pick is not None:
                registro_uso.activo.emitir("seleccion", {"categoria": hit["tipo"] if hit else "vacia",
                    "cantidad": int(hit is not None), "duracion_ms": (time.perf_counter() - inicio_pick) * 1000})
            if hit is None:
                self.clic_vacio.emit()
            else:
                if (hit["tipo"] == "curva_boceto" and "perfil" in self.filtro
                        and self.elegir_entidad(e.position(), {"perfil"}) is not None):
                    hit["perfil_debajo"] = True     # TXT-9: el trazo ganó (como Fusion), pero había un relleno debajo
                self.entidad_elegida.emit(hit)
        elif e.button() == Qt.RightButton:
            filtros = self.filtro or {"cara", "arista", "cuerpo", "perfil", "boceto"}
            hit = None if self._sin_capturar else self.elegir_entidad(e.position(), filtros)
            self.menu_contextual.emit(hit, e.globalPosition().toPoint())

    def _pulsacion_larga(self):
        """Mantener apretado el botón izquierdo sin moverlo: lista de lo que hay bajo el cursor (incluido lo
        tapado), como el "Seleccionar otro" de Fusion."""
        if self._presion is None or self._presion[1] != Qt.LeftButton or self._sin_capturar or self.separado:
            return
        pos = self._presion[0]
        entidades = self.entidades_bajo_cursor(pos)
        if not entidades:
            return
        self._largo_hecho = True
        self._banda_pendiente = None
        self.seleccion_otra.emit(entidades, self.mapToGlobal(pos.toPoint()))

    def entidades_bajo_cursor(self, pos, filtros=None):
        """Todo lo elegible bajo el cursor, de adelante hacia atrás: vértices, aristas, curvas y perfiles de
        boceto, planos y ejes (aunque estén tapados), cada cara que atraviesa el rayo y los cuerpos."""
        filtros = set(filtros if filtros is not None else (self.filtro or ()))
        salida = []
        for f in ("vertice", "punto", "arista", "eje", "curva_boceto", "perfil", "plano"):
            if f in filtros:
                h = self.elegir_entidad(pos, {f} | (filtros & {"sin_construccion"}), a_traves=True)
                if h is not None and all(h["ref"] != x["ref"] for x in salida):
                    salida.append(h)
        if filtros & {"cara", "cuerpo"}:
            o, d = self.rayo(pos)
            for cid in self._formas:
                ts = self._rayo_cuerpo(cid, o, d)
                if ts is None:
                    continue
                lista, tris, indice = self._datos_pick(cid)
                vistas, t_min = set(), math.inf
                for i in np.argsort(ts):
                    t = float(ts[i])
                    if not math.isfinite(t):
                        break
                    t_min = min(t_min, t)
                    k = int(indice[i])
                    if k in vistas or "cara" not in filtros or not lista:
                        continue
                    vistas.add(k)
                    cara = lista[k]
                    salida.append({"tipo": "cara", "ref": self._referencia(cid, cara),
                                   "dibujo": [("tris", tris[indice == k].reshape(-1, 3), None, 0.45)], "t": t,
                                   "punto": o + d * t, "cuerpo": cid, "forma": cara, "plano": geo.plano_de_cara(cara)})
                if "cuerpo" in filtros and math.isfinite(t_min):
                    salida.append({"tipo": "cuerpo", "ref": {"tipo": "cuerpo", "cuerpo": cid},
                                   "dibujo": [("tris", self.triangulos_cuerpo(cid), None, 0.35)], "t": t_min,
                                   "punto": o + d * t_min, "cuerpo": cid, "forma": self._formas[cid]})
        salida.sort(key=lambda h: h["t"])
        return salida[:14]

    def zoom_ventana(self, rect):
        """Ventana de zoom: el rectángulo dibujado pasa a llenar la vista."""
        if rect.width() < 6 or rect.height() < 6:
            return
        p = self.punto_focal(QPointF(rect.center()))
        if p is not None:
            self.objetivo = p
        self.distancia *= max(rect.width() / max(self.width(), 1), rect.height() / max(self.height(), 1))
        self.update()

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.MiddleButton:
            self.encuadrar()
        elif e.button() == Qt.LeftButton:     # B-200: Qt manda otro press: elegía y soltaba lo mismo
            self._doble_clic = True

    def mouseMoveEvent(self, e):
        pos = e.position()
        if self._t_largo.isActive() and self._presion is not None and \
                (pos - self._presion[0]).manhattanLength() > 6:
            self._t_largo.stop()
        if self._arrastrando:
            if e.buttons() & Qt.LeftButton:
                self.arrastre.mover(pos)
            else:                          # el botón se soltó fuera de la ventana (Alt+Tab): el evento nunca llegó
                self._soltar_arrastre()
            return
        if self._banda_pendiente is not None and e.buttons() & Qt.LeftButton:
            if (pos.toPoint() - self._banda_pendiente).manhattanLength() > 6:
                if self.arrastre is not None and not self.separado and self.arrastre.empezar(QPointF(self._banda_pendiente), e.modifiers()):
                    self._banda_pendiente, self._arrastrando, self._hover_ent = None, True, None
                    self._sobre_avisado = None
                    self.entidad_sobre.emit(None)
                    self.arrastre.mover(pos)
                    return
                self._empezar_banda(self._banda_pendiente)
                self._banda_pendiente, self._banda_libre = None, True
            else:
                return
        if self._banda_inicio is not None:
            self._banda.cruce = pos.x() < self._banda_inicio.x()
            self._banda.setGeometry(QRect(self._banda_inicio, pos.toPoint()).normalized())
            self._banda.update()
            return
        if self._lazo is not None and e.buttons() & Qt.LeftButton:
            if self.modo == "sel_pintura":
                hit = self.elegir_entidad(pos)
                if hit is not None:
                    self.entidad_pintada.emit(hit)
            else:
                self._lazo.append(pos)
                self._dibujar_lazo()
            return
        if self.modo in ("elegir_plano", "mirar") and not e.buttons():
            hit = self.elegir(pos)
            nuevo = None
            if hit is not None and hit["plano"] is not None:
                nuevo = ("cara", hit["tris"]) if hit["tris"] is not None else ("plano", hit["ref"])
            if (nuevo is None) != (self._hover is None) or (nuevo and self._hover and
                                                            (nuevo[0] != self._hover[0] or nuevo[1] is not self._hover[1])):
                self._hover = nuevo
                self.update()
                self._tooltip_plano(nuevo, e)
            return
        if self.filtro and not e.buttons() and self.modo is None:
            hit = None if self._sin_capturar else self.elegir_entidad(pos)
            if "forzado" in self.filtro:
                m = self._marcas_forzado
                self.set_capa("forzado", None if m is None else [("puntos", m, NARANJA_PLANO, 6)])
            anterior, avisado = self._hover_ent, self._sobre_avisado
            if (hit is None) != (anterior is None) or (hit and anterior and hit["ref"] != anterior["ref"]):
                grupo = self.hits_texto(hit) if self.texto_entero else None
                if grupo:                          # una letra: se resalta el texto entero
                    hit = dict(hit, dibujo=[d for h in grupo for d in h["dibujo"]])
                self._hover_ent = hit
                self.update()
            # Se avisa contra lo último AVISADO, no contra el resaltado: una vista previa nueva reinicia `_hover_ent` sin avisar
            # y, comparando con él, salir del objeto no avisaba nunca (la previa del cursor quedaba pegada).
            if (hit is None) != (avisado is None) or (hit and avisado and hit["ref"] != avisado["ref"]):
                self._sobre_avisado = hit
                self.entidad_sobre.emit(hit)       # Medir: valor en vivo de lo que está bajo el cursor
            return
        if self._ultimo is None or self._accion is None:
            return
        d = pos - self._ultimo
        self._ultimo = pos
        self._navegar()
        if self._accion == "orbita":
            self.orbitar(d.x(), d.y())
        elif self._accion == "zoom":
            self.acercar(-d.y() / PX_ZOOM_ARRASTRE)
        else:
            self.desplazar(d.x(), d.y())

    def wheelEvent(self, e):
        self._navegar()
        self.acercar(e.angleDelta().y() / 120.0, e.position())

    def _dibujar_lazo(self):
        """El lazo de la selección libre se dibuja en 3D sobre el plano focal (sigue al cursor)."""
        pts = [self.punto_focal(p) for p in self._lazo]
        pts = [p for p in pts if p is not None]
        if len(pts) >= 2:
            segs = np.repeat(np.array(pts + [pts[0]], np.float32), 2, axis=0)[1:-1]
            self._capas["lazo"] = [("lineas", segs, (0.15, 0.55, 1.0), 1.5)]
            self.update()

    def puntos_pantalla(self, puntos):
        """Proyección de puntos 3D a píxeles del widget (Nx2) y máscara de los que están delante."""
        return self._a_pantalla(np.asarray(puntos, float), self.matriz_mvp())

    def leaveEvent(self, e):
        if self._hover_ent is not None or self._sobre_avisado is not None:
            self._hover_ent = self._sobre_avisado = None
            self.entidad_sobre.emit(None)
            self.update()
        super().leaveEvent(e)

    def _es_tecla_inventor(self, e):
        return self.config.esquema_raton == "inventor" and e.key() in (Qt.Key_F2, Qt.Key_F3, Qt.Key_F4)

    def event(self, e):
        if e.type() == QEvent.ShortcutOverride and self._es_tecla_inventor(e):
            e.accept()                         # con «Inventor», F2 navega en el visor y no dispara Renombrar
            return True
        return super().event(e)

    def keyPressEvent(self, e):
        if self._es_tecla_inventor(e):
            self._tecla_nav = e.key()          # preset «Inventor»: F2 encuadre, F3 zoom, F4 órbita
            return
        if e.key() == Qt.Key_Escape and self._arrastrando:
            self.cancelar_arrastre()
        elif e.key() == Qt.Key_Escape and (self.modo or self._banda_inicio is not None):
            if self._banda_inicio is not None:      # B-736: Esc a mitad del arrastre cancela la banda (soltar no hace nada)
                self._banda.hide()
                self._banda_inicio, self._banda_libre, self._presion = None, False, None
            if self.modo == "elegir_plano":
                self.eleccion_cancelada.emit()
            if self.modo:
                self.set_modo(None)
        else:
            super().keyPressEvent(e)

    def keyReleaseEvent(self, e):
        if self._es_tecla_inventor(e):
            if not e.isAutoRepeat():           # mantener la tecla repite apretar/soltar: solo vale el soltar real
                self._tecla_nav = None
            return
        super().keyReleaseEvent(e)

    def focusOutEvent(self, e):
        self._tecla_nav = None                 # sin foco no llega el «soltar»: una tecla quedaría apretada para siempre
        super().focusOutEvent(e)

    # ------------------------------------------------------------ captura
    def captura_png(self, ancho=320):
        img = self.grabFramebuffer()
        if img.isNull():
            return None
        img = img.scaledToWidth(ancho, Qt.SmoothTransformation)
        datos = QByteArray()
        buf = QBuffer(datos)
        buf.open(QIODevice.WriteOnly)
        img.save(buf, "PNG")
        return bytes(datos)
