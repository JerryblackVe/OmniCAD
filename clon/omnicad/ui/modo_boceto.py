# -*- coding: utf-8 -*-
"""
Modo boceto dentro de la vista 3D (como el entorno de boceto de Fusion 360):
  - la capa de dibujo (Lienzo) sobre el visor, proyectada con su cámara;
  - la PALETA DE BOCETO a la derecha (Opciones: tipo de línea —construcción / línea central—, Mirar a,
    rejilla, forzar, corte, perfil, puntos, cotas, restricciones, geometrías proyectadas, construcción, Boceto 3D;
    estado del boceto y Terminar boceto);
  - la TARJETA de la herramienta activa al lado de la paleta: sus opciones propias y, en Proyectar e Intersecar, la
    selección, el resultado provisional, Aceptar y Cancelar;
  - la pestaña contextual BOCETO de la cinta (la arma la ventana con las acciones de acá);
  - el sombreado azul de los perfiles cerrados, recalculado al cambiar el boceto.
Al terminar se devuelve el boceto editado; la ventana lo guarda como paso del timeline.
"""
import base64
from html import escape
import re
import time

import numpy as np
from PySide6.QtCore import QObject, QSignalBlocker, Qt, QTimer, Signal
from PySide6.QtGui import QValidator, QAction, QActionGroup, QColor, QFont, QKeySequence, QPainter, QPen
from PySide6.QtWidgets import (QAbstractButton, QAbstractSpinBox, QCheckBox, QComboBox, QCompleter, QFormLayout, QFrame,
                               QDoubleSpinBox, QGridLayout, QHBoxLayout, QLabel, QLayout, QLineEdit, QMessageBox, QPushButton,
                               QScrollArea, QSpinBox, QToolButton, QToolTip, QVBoxLayout, QWidget)

from .. import NOMBRE_APP, deshabilitado
from .. import registro_uso as _ru
from .. import sdk
from ..nucleo import fuentes
from . import formato
from ..nucleo.geometria import ErrorGeometria
from ..nucleo.perfiles import detectar_boceto
from ..restricciones import TOPE_TERMINAR_AUTO, contar_entidades
from . import temas
from .campo_expresion import nombres_sugeridos
from .campo_medida import CampoMedida, NumeroLargo
from .editor_boceto_comun import gdl_a_la_vista, maneras
from .editor_boceto import (AYUDA_RESTRICCION, DETALLE_RESTRICCION, CAPA_PROYECCION, COMANDO_PROYECCION, HERRAMIENTAS, NOMBRES_RESTRICCION,
                            RESTRICCIONES_HERRAMIENTA, Lienzo, ajustes_inferencia)
from . import boceto_plugins, navegador_boceto
from .barra_boceto import BarraBoceto
from ..timeline.entidades import aviso_contorno_fuera
from ..timeline.parametros import ESCALAR, LONGITUD, ErrorExpresion
from .formulario import alto_justo, armar_ayuda, armar_cabecera, NumeroDecimal, Seccion, recordar_en_experto
from .iconos import icono
from .panel_patron import PanelPatron
from .panel_transformar import PanelTransformar
from .panel_simetria import PanelSimetria
from .superposiciones import CabeceraMovible
from .visor3d import perfiles_a_pintar

# B-697: primitivas de texto a partir de las cuales el relleno en vivo no se pinta (cada letra es un perfil: 400
# letras tardaban ~1,5 s y congelaban la ventana al aceptar; el boceto terminado ya tiene su tope en
# `tris_perfil_terminado`). Extruir calcula los perfiles igual.
RELLENO_TEXTO_TOPE = 2000
RELLENO_APARTE_CURVAS = 200     # B-881: desde acá el relleno en vivo se calcula en el proceso aparte

# acción → (texto del menú, herramienta, atajo, ícono). Atajos de Fusion: L, R, C, D, T, O, P, M, Mayús+V.
ACCIONES_BOCETO = [
    ("sk_linea", "Línea", "linea", "L", "linea"),
    ("sk_linea_medio", "Línea de punto medio", "linea_medio", None, "linea_punto_medio"),
    ("sk_rectangulo", "Rectángulo de 2 puntos", "rectangulo", "R", "rectangulo"),
    ("sk_rectangulo_3p", "Rectángulo de 3 puntos", "rectangulo_3p", None, "rectangulo_3p"),
    ("sk_rectangulo_centro", "Rectángulo central", "rectangulo_centro", None, "rectangulo_centro"),
    ("sk_circulo", "Círculo de centro y diámetro", "circulo", "C", "circulo"),
    ("sk_circulo_2p", "Círculo de 2 puntos", "circulo_2p", None, "circulo_2p"),
    ("sk_circulo_3p", "Círculo de 3 puntos", "circulo_3p", None, "circulo_3p"),
    ("sk_circulo_2t", "Círculo de 2 tangentes", "circulo_2t", None, "circulo"),
    ("sk_circulo_3t", "Círculo de 3 tangentes", "circulo_3t", None, "circulo"),
    ("sk_arco", "Arco de 3 puntos", "arco", None, "arco"),
    ("sk_arco_centro", "Arco de punto central", "arco_centro", None, "arco_centro"),
    ("sk_arco_tangente", "Arco tangente", "arco_tangente", None, "arco_tangente"),
    ("sk_poligono_circunscrito", "Polígono circunscrito", "poligono_circunscrito", None, "poligono_circunscrito"),
    ("sk_poligono_inscrito", "Polígono inscrito", "poligono_inscrito", None, "poligono_inscrito"),
    ("sk_poligono_arista", "Polígono de aristas", "poligono_arista", None, "poligono_arista"),
    ("sk_estrella", "Estrella", "estrella", None, "estrella"),
    ("sk_elipse", "Elipse", "elipse", None, "elipse"),
    ("sk_ranura_centro", "Ranura de centro a centro", "ranura_centro", None, "ranura"),
    ("sk_ranura_total", "Ranura total", "ranura_total", None, "ranura"),
    ("sk_ranura_punto", "Ranura de punto central", "ranura_punto", None, "ranura"),
    ("sk_ranura_arco_3p", "Ranura de arco de tres puntos", "ranura_arco_3p", None, "ranura"),
    ("sk_ranura_arco_centro", "Ranura de arco de punto central", "ranura_arco_centro", None, "ranura"),
    ("sk_spline_ajuste", "Spline de ajuste de puntos", "spline_ajuste", None, "spline"),
    ("sk_spline_control", "Spline de puntos de control", "spline_control", None, "spline"),
    ("sk_conica", "Curva cónica", "conica", None, "conica"),
    ("sk_punto", "Punto", "punto", None, "punto"),
    ("sk_texto", "Texto", "texto", None, "texto"),
    ("sk_desglosar_texto", "Desglosar texto", "desglosar_texto", None, "texto"),
    ("sk_espiral", "Espiral", "espiral", None, "helice"),
    ("sk_simetria", "Simetría", "simetria", None, "simetria_boceto"),
    ("sk_patron_circular", "Patrón circular", "patron_circular", None, "patron_circular"),
    ("sk_patron_rectangular", "Patrón rectangular", "patron_rectangular", None, "patron_rectangular"),
    ("sk_proyectar", "Proyectar", "proyectar", "P", "proyectar"),
    ("sk_intersecar", "Intersecar", "intersecar", None, "proyectar"),
    ("sk_incluir_3d", "Incluir geometría 3D", "incluir_3d", None, "proyectar"),
    ("sk_perfil_giratorio", "Perfil giratorio", "perfil_giratorio", None, "proyectar"),
    ("sk_isoparametrica", "Curva isoparamétrica", "isoparametrica", None, "proyectar"),
    ("sk_proyectar_eje", "Proyectar eje", "proyectar_eje", None, "proyectar"),
    ("sk_cota", "Cota de boceto", "cota", "D", "cota"),
    ("sk_empalme", "Empalme", "empalme", None, "empalme"),
    ("sk_chaflan", "Chaflán de distancias iguales", "chaflan", None, "chaflan_boceto"),
    ("sk_chaflan_dist_angulo", "Chaflán de distancia y ángulo", "chaflan_dist_angulo", None, "chaflan_boceto"),
    ("sk_chaflan_dos_dist", "Chaflán de dos distancias", "chaflan_dos_dist", None, "chaflan_boceto"),
    ("sk_curva_fusion", "Curva de fusión", "curva_fusion", None, "curva_fusion"),
    ("sk_desfase", "Desfase", "desfase", "O", "desfase"),
    ("sk_recortar", "Recortar", "recortar", "T", "recortar"),
    ("sk_alargar", "Alargar", "alargar", "Shift+V", "alargar"),
    ("sk_partir", "Partir", "partir", None, "partir"),
    ("sk_manija", "Manija de spline", "manija", None, "manija"),
    ("sk_escala", "Escala del boceto", "escala", None, "escala_boceto"),
    ("sk_mover", "Mover/copiar", "mover", "M", "mover"),
] + [(f"sk_{h}", NOMBRES_RESTRICCION[h], h, None, h) for h in RESTRICCIONES_HERRAMIENTA]
TARJETAS = {h: (texto, ico) for _clave, texto, h, _atajo, ico in ACCIONES_BOCETO}       # título e ícono de cada tarjeta
TIPOS_POR_FAMILIA = {
    "rectangulo": [("rectangulo", "2 puntos"), ("rectangulo_3p", "3 puntos"), ("rectangulo_centro", "Central")],
    "circulo": [("circulo", "Centro y diámetro"), ("circulo_2p", "2 puntos"), ("circulo_3p", "3 puntos"),
                ("circulo_2t", "2 tangentes"), ("circulo_3t", "3 tangentes")],
    "arco": [("arco", "3 puntos"), ("arco_centro", "Punto central"), ("arco_tangente", "Tangente")],
    "poligono": [("poligono_circunscrito", "Circunscrito"), ("poligono_inscrito", "Inscrito"),
                 ("poligono_arista", "De aristas")],
    "ranura": [("ranura_centro", "Centro a centro"), ("ranura_total", "Total"), ("ranura_punto", "Punto central"),
               ("ranura_arco_3p", "Arco de tres puntos"), ("ranura_arco_centro", "Arco de punto central")],
    "spline": [("spline_ajuste", "Ajuste de puntos"), ("spline_control", "Puntos de control")],
    "chaflan": [("chaflan", "Distancias iguales"), ("chaflan_dist_angulo", "Distancia y ángulo"),
                ("chaflan_dos_dist", "Dos distancias")],
    "proyectar": [("proyectar", "Proyectar"), ("intersecar", "Intersecar"), ("incluir_3d", "Incluir geometría 3D"),
                  ("perfil_giratorio", "Perfil giratorio"), ("isoparametrica", "Curva isoparamétrica")],
}
# Opciones de función (Feature Options de Fusion): herramienta → [(clave, etiqueta, [(valor, texto), ...])]
OPCIONES_HERRAMIENTA = {
    "spline_control": [("grado_spline", "Grado", [(5, "5"), (3, "3")])],
    "curva_fusion": [("continuidad", "Continuidad", [("G1", "Tangente"), ("G2", "Curvatura")])],
    "proyectar": [("filtro_proyectar", "Filtro", [("entidades", "Lo que elijas"), ("cuerpos", "Cuerpos")])],
    "intersecar": [("filtro_proyectar", "Filtro", [("entidades", "Lo que elijas"), ("cuerpos", "Cuerpos")])],
    "desfase": [("direccion_desfase", "Dirección", [("un", "Un lado"), ("dos", "Dos lados"), ("simetrico", "Simétrico")])],
    "perfil_giratorio": [("eje_giro", "Eje", [("X", "Eje X"), ("Y", "Eje Y"), ("Z", "Eje Z"),
                                              ("arista", "Arista recta o eje (primer clic)")])],
    "isoparametrica": [("iso_direccion", "Dirección", [("u", "Sentido 1"), ("v", "Sentido 2"), ("both", "Los dos")]),
                       ("iso_tipo", "Distribución", [("unica", "Una (por el punto)"), ("distancia", "Distribuidas por distancia"),
                                             ("cantidad", "Distribuidas por cantidad")])],
}
# Opciones numéricas: herramienta → [(clave, etiqueta, mínimo, máximo, paso, sufijo)]
NUMEROS_HERRAMIENTA = {"perfil_giratorio": [("tolerancia_giro", "Error permitido", 0.001, 10.0, 0.05, " mm")],
                       "estrella": [("interior_estrella", "Interior (0 = regular)", 0.0, 99.0, 1.0, " %"),
                                    ("redondeo_puntas", "Redondeo de puntas", 0.0, 10000.0, 0.5, " mm"),
                                    ("redondeo_valles", "Redondeo de valles", 0.0, 10000.0, 0.5, " mm")],
                       "isoparametrica": [("iso_distancia", "Distancia", 0.001, 100000.0, 1.0, " mm")]}
# Opciones enteras: herramienta → [(clave, etiqueta, mínimo, máximo)]
ENTEROS_HERRAMIENTA = {"isoparametrica": [("iso_cantidad", "Cantidad", 1, 200)],
                       "estrella": [("puntas_estrella", "Puntas", 3, 64), ("salto_estrella", "Salto (con Interior 0)", 2, 31)]}
# Casillas: herramienta → [(clave, etiqueta)]
_VINCULO = ("vinculo_proyeccion", "Vínculo de proyección")
TOPE_CURVAS_ENVUELTAS = 1000
COLOR_ENVUELTO, COLOR_FUERA, COLOR_HOJA = (0.2, 0.55, 1.0), (0.92, 0.22, 0.2), (0.62, 0.62, 0.62)   # P-76: dibujo, límite y borde
# H53 (UX-5): las opciones de poco uso de cada herramienta, bajo «Más opciones» de su tarjeta
MAS_HERRAMIENTA = {"perfil_giratorio": ("tolerancia_giro", "vinculo_proyeccion", "proyectar_eje"),
                   "isoparametrica": ("vinculo_proyeccion",), "estrella": ("circulos_estrella",)}
CASILLAS_HERRAMIENTA = {"proyectar": [_VINCULO], "intersecar": [_VINCULO],
                        "desfase": [("seleccion_cadena", "Selección de cadena"), ("match_topology", "Sin perder tramos")],
                        "perfil_giratorio": [("invertir_giro", "Invertir"), _VINCULO,
                                              ("contorno_exterior", "Solo contorno exterior"),
                                              ("proyectar_eje", "Proyectar eje")],
                        "isoparametrica": [_VINCULO], "estrella": [("circulos_estrella", "Círculos de construcción")]}
# Opciones del texto: viven en el panel «Carácter» (PanelCaracter), no en la paleta de boceto
ALINEACIONES_TEXTO = [("izq", "Izquierda"), ("centro", "Centro"), ("der", "Derecha")]
ANCLAJES_TEXTO = [("base", "Línea base"), ("arriba", "Arriba"), ("medio", "Medio"), ("abajo", "Abajo")]
PIVOTES_TEXTO = [(None, "Ancla del texto"), ("corner:tl", "Esquina: sup-izq"),
                 ("corner:tr", "Esquina: sup-der"), ("corner:bl", "Esquina: inf-izq"),
                 ("corner:br", "Esquina: inf-der"), ("corner:center", "Centro")]
COLOCACIONES_TEXTO = [("arriba", "Arriba"), ("abajo", "Abajo")]
LADOS_TEXTO = [("izq", "A favor de la curva"), ("der", "Al revés")]
# H61 (UX-13): lo que dice el «?» de cada tarjeta, cuando la ayuda de la herramienta usa palabras difíciles (H62)
AYUDAS_TARJETA = {
    "cota": "Clic en una línea o un círculo (o en dos cosas), clic para ubicar, escribí el número y Enter. "
            "Mayús + doble clic: la medida solo informa.",
    "curva_fusion": "Clic cerca de la punta de una curva y de la punta de otra: las une con una curva suave.",
    "isoparametrica": "Clic en una cara de la pieza: copia al boceto las líneas que la recorren.",
}
_FUENTES = []


def ayuda_de(herramienta):
    return AYUDAS_TARJETA.get(herramienta) or HERRAMIENTAS.get(herramienta, ("", ""))[1]


AYUDA_LIMPIAR = ("Para lo importado (SVG, DXF, imagen): en todo el boceto borra curvas repetidas, cierra huecos de "
                 "hasta {} y junta líneas alineadas. No toca lo que tiene restricciones o cotas.")


def resumen_conflicto(cotas, reglas):
    """Qué choca, en un renglón que dice qué hacer; el detalle va en el globo."""
    total = cotas + reglas
    if total == 1:
        return "Una cota choca: cambiala." if cotas else "Una regla choca: quitala."
    if not total:
        return "Algo choca: quitá lo último."
    return f"Chocan {total} {'cotas' if not reglas else 'reglas' if not cotas else 'cosas'}: quitá una."


def _fuentes():
    """Fuentes que entiende el Texto de boceto (se consultan una sola vez)."""
    if not _FUENTES:
        try:
            from ..nucleo.perfiles import fuentes_disponibles
            _FUENTES.extend(fuentes_disponibles())
        except Exception:  # noqa: BLE001 — sin lista de fuentes, igual se puede escribir con Arial
            pass
        if not _FUENTES:
            _FUENTES.append("Arial")
    return _FUENTES


def _familia(h):
    for fam, tipos in TIPOS_POR_FAMILIA.items():
        if any(h == t for t, _ in tipos):
            return fam
    return None


class PaletaBoceto(QFrame):
    """Panel flotante a la derecha del lienzo, con las opciones de la Paleta de boceto de Fusion."""
    terminar = Signal()
    mirar_a = Signal()
    opcion = Signal(str, bool)
    construccion = Signal()
    eje = Signal()
    dibujar3d = Signal(str, str, str, str)     # Boceto 3D: herramienta, bloqueo de la tríada, puntos, largo
    buscar_sub = Signal()                      # Find Under-Constrained: armar la lista de lo subrestringido
    calcular = Signal()                        # Compute Sketch: volver a analizar el boceto entero
    resaltar = Signal(int)                     # una fila de la lista: resaltar y acercar esa entidad
    borrar_sub = Signal(int)                   # la ✕ de una fila: borrar esa entidad

    OPCIONES = [("sobre_pieza", "Dibujar sobre la pieza", True, True),      # P-552: arriba, solo en un boceto sobre cara curva
                ("rejilla", "Rejilla del boceto", True, True), ("forzar", "Forzar", False, True),
                ("corte", "Corte", False, True), ("perfil", "Perfil", True, True), ("puntos", "Puntos", True, True),
                ("cotas", "Cotas", True, True), ("restricciones", "Restricciones", True, True),
                ("proyectadas", "Geometrías proyectadas", True, True),
                ("construccion", "Geometrías de construcción", True, True), ("boceto3d", "Boceto 3D", False, True)]
    AYUDAS = {"rejilla": "Muestra la cuadrícula del boceto.",       # H127 (UX-12): lo que hace cada casilla
              "forzar": "El mouse se engancha a la cuadrícula y a los puntos.",
              "corte": "Corta la pieza por el plano del boceto para ver adentro.",
              "perfil": "Pinta las zonas cerradas, las que se pueden extruir.",
              "puntos": "Muestra los puntos del dibujo.", "cotas": "Muestra las medidas.",
              "restricciones": "Muestra los símbolos de las reglas (horizontal, igual…).",
              "proyectadas": "Muestra lo copiado de la pieza.",
              "construccion": "Muestra las líneas de ayuda (construcción).",
              "boceto3d": "Dibuja también fuera del plano del boceto."}
    ANCHO = 234          # del cuerpo; con letra grande crece lo que haga falta
    # Bloqueos de la tríada del Boceto 3D (3D Sketch Manipulator de Fusion: eje o plano temporal)
    BLOQUEOS_3D = [("libre", "Libre (x, y, z)"), ("x", "Eje X: inicio + largo"),
                   ("y", "Eje Y: inicio + largo"), ("z", "Eje Z: inicio + largo"), ("xy", "Plano XY del inicio"),
                   ("yz", "Plano YZ del inicio"), ("zx", "Plano ZX del inicio")]

    def __init__(self, parent=None):
        super().__init__(parent)
        self.lienzo = None      # lo pone la ventana: evalúa y avisa los campos con expresión (B-815)
        self.setAttribute(Qt.WA_NoMousePropagation)    # B-469: un clic en el panel (o en un campo deshabilitado) no llega al lienzo
        self.setObjectName("paleta_boceto")
        v = QVBoxLayout(self)
        v.setSizeConstraint(QLayout.SetFixedSize)      # el panel mide siempre lo que su contenido
        v.setContentsMargins(8, 4, 8, 8)
        v.setSpacing(4)
        cab = QHBoxLayout()
        self.plegada_por_tarjeta = False       # B-1909: la plegó sola una tarjeta que no entraba al costado
        self.b_plegar = QToolButton(text="–", toolTip="Plegar o desplegar la paleta")
        self.b_plegar.clicked.connect(self._plegar)
        cab.addWidget(self.b_plegar)
        titulo = QLabel("PALETA DE BOCETO")
        temas.poner_rol(titulo, "encabezado")
        cab.addWidget(titulo)
        cab.addStretch(1)
        v.addLayout(cab)
        self.cuerpo = QWidget()
        self.cuerpo.setFixedWidth(self.ANCHO)
        externo = QVBoxLayout(self.cuerpo)
        externo.setContentsMargins(0, 0, 0, 0)
        self.b_opciones = QToolButton(text="▾ Opciones", toolButtonStyle=Qt.ToolButtonTextOnly, autoRaise=True)
        self.b_opciones.setStyleSheet("text-align: left; font-weight: 600;")
        self.b_opciones.setToolTip("Plegar o desplegar las opciones (en una ventana chica arrancan plegadas)")
        self.b_opciones.clicked.connect(self._alternar_opciones)
        externo.addWidget(self.b_opciones)
        self.opciones = QScrollArea(frameShape=QFrame.NoFrame, widgetResizable=True)   # en una ventana baja se desplaza
        self.opciones.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        lista = QWidget()
        self.opciones.setWidget(lista)
        externo.addWidget(self.opciones)
        c = QVBoxLayout(lista)
        c.setContentsMargins(0, 0, 0, 0)
        grilla = QGridLayout()
        grilla.setColumnStretch(0, 1)
        grilla.addWidget(QLabel("Tipo de línea"), 0, 0)
        self.b_construccion = QToolButton()
        self.b_construccion.setIcon(icono("rectangulo_centro"))
        self.b_construccion.setCheckable(True)
        self.b_construccion.setToolTip("<b>Construcción (X)</b><br>Alterna la geometría seleccionada (o la nueva) "
                                       "entre normal y construcción.")
        self.b_construccion.clicked.connect(self.construccion)
        self.b_eje = QToolButton()
        self.b_eje.setIcon(icono("simetria_boceto"))
        self.b_eje.setCheckable(True)
        self.b_eje.setToolTip("<b>Línea central</b><br>Alterna la geometría seleccionada (o la nueva) entre normal "
                              "y línea central (eje): forma perfiles y es el eje que propone Revolución.")
        self.b_eje.clicked.connect(self.eje)
        tipos = QHBoxLayout()
        tipos.setSpacing(2)
        tipos.addWidget(self.b_construccion)
        tipos.addWidget(self.b_eje)
        grilla.addLayout(tipos, 0, 1, Qt.AlignRight)
        grilla.addWidget(QLabel("Mirar a"), 1, 0)
        b = QToolButton()
        b.setIcon(icono("mirar_a"))
        b.setToolTip("<b>Mirar a</b><br>Gira la cámara para mirar de frente el plano del boceto.")
        b.clicked.connect(self.mirar_a)
        grilla.addWidget(b, 1, 1, Qt.AlignRight)
        self.checks, self.filas_opcion = {}, {}
        for fila, (clave, texto, inicial, activa) in enumerate(self.OPCIONES, start=2):
            etiqueta = QLabel(texto)
            etiqueta.setWordWrap(True)                 # B-573: con la barra vertical, la etiqueta parte; el ✔ no se corta
            grilla.addWidget(etiqueta, fila, 0)
            ch = QCheckBox()
            ch.setChecked(inicial)
            ch.setEnabled(activa)
            ch.toggled.connect(lambda valor, k=clave: self.opcion.emit(k, valor))
            for w in (etiqueta, ch):
                w.setToolTip(self.AYUDAS.get(clave, ""))
            grilla.addWidget(ch, fila, 1, Qt.AlignRight)
            self.checks[clave] = ch
            self.filas_opcion[clave] = (etiqueta, ch)
        for w in self.filas_opcion["sobre_pieza"]:     # P-552: la casilla aparece cuando el boceto está sobre una cara curva
            w.setVisible(False)
        self.checks["sobre_pieza"].setToolTip("<b>Dibujar sobre la pieza</b><br>El mouse dibuja directo sobre la cara curva. "
                                              "Apagada, se dibuja en la hoja plana y la pieza muestra el dibujo puesto encima.")
        c.addLayout(grilla)
        self.panel3d = QWidget()                       # Boceto 3D: se ve con la casilla «Boceto 3D»
        f3 = QFormLayout(self.panel3d)
        f3.setContentsMargins(0, 2, 0, 2)
        f3.setRowWrapPolicy(QFormLayout.WrapLongRows)      # H64: con letra grande el campo baja de renglón, no se sale
        self.h3d, self.bloqueo3d = QComboBox(), QComboBox()
        for clave, texto in (("linea", "Línea"), ("spline", "Spline"), ("punto", "Punto"),
                             ("seleccionar", "Seleccionar"), ("arco", "Arco"),
                             ("circulo", "Círculo"), ("rectangulo", "Rectángulo"),
                             ("elipse", "Elipse"), ("conica", "Cónica"), ("texto", "Texto"),
                             ("cota", "Cota")):
            self.h3d.addItem(texto, clave)
        self.texto3d, self.altura3d = QLineEdit("Texto"), NumeroLargo()
        self.altura3d.setRange(0.1, 1000.0)
        self.altura3d.setValue(5.0)
        for clave, texto in self.BLOQUEOS_3D:
            self.bloqueo3d.addItem(texto, clave)
        for combo in (self.h3d, self.bloqueo3d):      # B-573: el texto más largo no ensancha la paleta (cortaba la derecha)
            combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            combo.setMinimumContentsLength(8)
        self.puntos3d, self.largo3d = QLineEdit(), CampoMedida()
        self.puntos3d.setPlaceholderText("0, 0, 0; 0, 0, 20")
        self.h3d.setToolTip("Qué figura dibujar, o seleccionar y arrastrar.")
        self.h3d.setItemData(self.h3d.findData("seleccionar"), "Seleccionar y arrastrar", Qt.ToolTipRole)
        self.bloqueo3d.setToolTip("Por dónde se mueve el dibujo: libre, un eje o un plano.")
        self.largo3d.setToolTip("Largo de la línea, con un eje elegido.")
        self.poner_unidad()
        self.texto3d.setToolTip("Lo que va a decir el texto.")
        self.altura3d.setToolTip("Alto de las letras.")
        self.b3d = b3d = QPushButton("Agregar")
        agregar = lambda: self.dibujar3d.emit(self.h3d.currentData(), self.bloqueo3d.currentData(),     # noqa: E731
                                              self.puntos3d.text(), self.largo3d.text())
        b3d.clicked.connect(agregar)
        f3.addRow("Herramienta", self.h3d)
        f3.addRow("Tríada", self.bloqueo3d)
        f3.addRow("Puntos", self.puntos3d)
        f3.addRow("Largo", self.largo3d)
        f3.addRow("Texto", self.texto3d)
        f3.addRow("Altura", self.altura3d)
        self.ayuda3d = ayuda = QLabel("🖱 Dibujá en el plano de la tríada.")   # B-573: 1 renglón; el resto, al pasar el ratón
        ayuda.setToolTip("Con la casilla activa, el botón izquierdo dibuja en la vista sobre el plano activo de la "
                         "tríada: clic en un plano lo activa (Alt los recorre), arrastrar un eje la mueve y un asa "
                         "redonda la gira. Esc corta, Intro termina la spline.")
        ayuda.setWordWrap(True)
        temas.poner_rol(ayuda, "ayuda")
        f3.addRow(ayuda)
        f3.addRow("", b3d)
        for combo in (self.h3d, self.bloqueo3d):
            combo.currentIndexChanged.connect(self._estado_agregar)
        for campo in (self.puntos3d, self.largo3d):     # B-572: Intro en el campo = «Agregar»; al corregir se va el rojo
            campo.returnPressed.connect(agregar)        # con «Agregar» en gris, Intro igual dice por qué
            campo.textEdited.connect(lambda _t, c=campo: c.setStyleSheet(""))
        self.b_triada = QPushButton("Restablecer tríada")         # B-573: el texto largo ensanchaba la paleta
        self.b_triada.setToolTip("Restablecer orientación de la tríada: vuelve a los ejes del boceto.")
        f3.addRow(self.b_triada)
        self.panel3d.setVisible(False)
        c.addWidget(self.panel3d)
        self._estado_agregar()
        c.addStretch(1)
        self.b_buscar_sub = QPushButton("Ver qué falta fijar")
        self.b_buscar_sub.setToolTip("<b>Ver qué falta fijar</b><br>Lista lo que todavía se puede mover. "
                                     "Un clic en la lista lo resalta y lo acerca; su ✕ lo "
                                     "borra. La lista y el estado se actualizan mientras seguís trabajando.")
        self.b_buscar_sub.clicked.connect(self.buscar_sub)
        externo.addWidget(self.b_buscar_sub)
        self.b_calcular = QPushButton("Calcular boceto")
        self.b_calcular.setToolTip("<b>Calcular boceto</b><br>Vuelve a revisar el boceto entero y dice qué está "
                                   "fijo y qué se puede mover.")
        self.b_calcular.clicked.connect(self.calcular)
        externo.addWidget(self.b_calcular)
        self.lista_sub = QWidget()                     # las filas de «Ver qué falta fijar»
        self.lista_sub.setVisible(False)
        self._filas_sub = QVBoxLayout(self.lista_sub)
        self._filas_sub.setContentsMargins(0, 0, 0, 0)
        self._filas_sub.setSpacing(1)
        externo.addWidget(self.lista_sub)
        self.estado = QLabel()
        self.estado.setWordWrap(True)
        externo.addWidget(self.estado)
        fila = QHBoxLayout()
        fila.addStretch(1)
        self.b_terminar = QPushButton("Terminar boceto", toolTip="Guarda el boceto y sale.")
        self.b_terminar.clicked.connect(self.terminar)
        fila.addWidget(self.b_terminar)
        externo.addLayout(fila)
        v.addWidget(self.cuerpo)
        self._alto_maximo, self.solo_3d = 100000, False
        self.ajustar()

    def _estado_agregar(self, *_):
        """H25: «Agregar» queda en gris, con el motivo en un renglón, si la herramienta no puede salir de lo tecleado."""
        h, bloqueo = self.h3d.currentData(), self.bloqueo3d.currentData()
        motivo = ("«Seleccionar» no agrega nada." if h == "seleccionar" else
                  "Clic en una línea, dos puntos o dos líneas." if h == "cota" else
                  "Con un eje de tríada: solo Línea." if bloqueo in ("x", "y", "z") and h != "linea" else "")
        self.b3d.setEnabled(not motivo)
        self.b3d.setToolTip(motivo or "Agrega la figura con lo escrito.")
        self.ayuda3d.setText(motivo or "🖱 Dibujá en el plano de la tríada.")

    def ajustar(self, alto_maximo=None):
        """Tamaño justo para el contenido (Boceto 3D y el estado del boceto cambian su alto). Con `alto_maximo` (lo que da
        la vista) las opciones se desplazan: el estado y Terminar boceto siempre se ven."""
        if alto_maximo is not None:
            self._alto_maximo = alto_maximo
        lista = self.opciones.widget()
        barra = self.opciones.verticalScrollBar().sizeHint().width()
        aviso = max(self.estado.fontMetrics().horizontalAdvance(f"⚠ {resumen_conflicto(*n)}")   # los más largos
                    for n in ((0, 0), (0, 88), (44, 44)))
        self.cuerpo.setFixedWidth(max(self.ANCHO, lista.minimumSizeHint().width() + barra, aviso + 4))
        alto = lista.sizeHint().height()
        self.opciones.setFixedHeight(alto)
        sobra = self._alto_medido() - self._alto_maximo
        if sobra > 0:
            self.opciones.setFixedHeight(max(60, alto - sobra))
            self._alto_medido()
        self.adjustSize()

    def _alto_medido(self):
        """Alto con lo que hay ahora (sin esperar al bucle de eventos: la paleta se ubica enseguida)."""
        for layout in (self.cuerpo.layout(), self.layout()):
            layout.invalidate()
            layout.activate()
        return self.sizeHint().height()

    def _plegar(self):
        self.plegada_por_tarjeta = False       # lo que abre o pliega la persona manda
        self._ver_cuerpo(self.cuerpo.isHidden())

    def _ver_cuerpo(self, ver):
        self.cuerpo.setVisible(ver)
        self.b_plegar.setText("–" if ver else "+")
        self.ajustar()

    def plegar_por_tarjeta(self, plegar):
        """B-1909: deja la paleta en su título mientras una tarjeta necesita el lugar; solo vuelve a abrir lo que plegó así.
        Devuelve True si cambió algo."""
        if self.cuerpo.isHidden() if plegar else not self.plegada_por_tarjeta:
            return False
        self._ver_cuerpo(not plegar)
        self.plegada_por_tarjeta = plegar
        return True

    def _alternar_opciones(self):
        self.opciones.setVisible(self.opciones.isHidden())
        self.b_opciones.setText(("▸ " if self.opciones.isHidden() else "▾ ") + "Opciones")
        self.ajustar()

    def plegar_por_ventana(self, plegar):
        """B-666: en una ventana chica se pliegan las opciones (el estado y Terminar boceto siguen a la vista).
        Devuelve True si cambió algo."""
        if self.opciones.isHidden() == plegar:
            return False
        self._alternar_opciones()
        return True

    def poner_unidad(self):
        """B-1688: la unidad del documento en los campos del Boceto 3D."""
        u = formato.unidad_longitud()
        self.altura3d.refrescar_unidad()
        self.largo3d.setPlaceholderText(f"{u}, con signo")
        self.puntos3d.setToolTip(f"Puntos en coordenadas del boceto ({u}): x, y sobre el plano y z sobre la normal, "
                                 "separados por «;».")

    def mostrar_subrestringidos(self, filas, sin_curvas=False):
        """Llena la lista de «Ver qué falta fijar» con [(id, texto)]; sin filas, el boceto está totalmente
        restringido. `filas` None: hay un conflicto y no se puede saber."""
        while self._filas_sub.count():
            w = self._filas_sub.takeAt(0).widget()
            if w is not None:
                w.deleteLater()
        if not filas:
            vacio = QLabel("Todavía no dibujaste nada." if sin_curvas      # P-472: con 0 curvas no hay nada restringido
                           else "Hay dibujo en 3D." if self.solo_3d
                           else "Primero resolvé el conflicto." if filas is None
                           else "Todo está fijo: no falta nada.")
            vacio.setWordWrap(True)
            temas.poner_rol(vacio, "ayuda")
            self._filas_sub.addWidget(vacio)
        for ident, texto in filas or ():
            fila = QWidget()
            h = QHBoxLayout(fila)
            h.setContentsMargins(0, 0, 0, 0)
            h.setSpacing(2)
            b = QPushButton(texto)
            b.setFlat(True)
            b.setToolTip("Resaltar y acercar en el boceto")
            b.clicked.connect(lambda _=False, i=ident: self.resaltar.emit(i))
            h.addWidget(b, 1)
            x = QToolButton(text="✕", autoRaise=True)
            x.setToolTip("Borrar esta geometría")
            x.clicked.connect(lambda _=False, i=ident: self.borrar_sub.emit(i))
            h.addWidget(x)
            self._filas_sub.addWidget(fila)
        self.lista_sub.setVisible(True)
        self.ajustar()

    def set_estado(self, resultado, conflictos="", sin_curvas=False, chocan=(0, 0), solo_3d=False, con_herramienta=False,
                   gdl=None):
        """`conflictos`: qué restricciones o cotas chocan, en palabras (BOC-7); `chocan`: cuántas (cotas, restricciones).
        `sin_curvas`: boceto vacío (P-472). `solo_3d`: nada en el plano, así que no hay qué contar (H91).
        `gdl`: las maneras que se ven, si no son las del resultado (spline cortada, B-1672)."""
        self.solo_3d = solo_3d
        self.estado.setToolTip("")
        if sin_curvas:
            self.estado.setText("Todavía no dibujaste nada." if con_herramienta else "Elegí una herramienta para empezar.")
            temas.poner_rol(self.estado, "tenue")
        elif resultado is None:
            self.estado.setText("")
        elif not resultado.ok:
            # H54: un renglón; lo entero (cuánto falla y qué quitar), en el globo, que parte renglones solo (<qt>)
            self.estado.setText(f"⚠ {resumen_conflicto(*chocan)}")
            self.estado.setToolTip(f"<qt>{escape(f'{resultado.descripcion()} {conflictos}'.strip())}</qt>")
            temas.poner_rol(self.estado, "error")
        elif solo_3d:
            self.estado.setText("Hay dibujo en 3D.")
            temas.poner_rol(self.estado, "tenue")
        elif resultado.gdl == 0:
            self.estado.setText("Todo está fijo.")
            temas.poner_rol(self.estado, "ok")
        else:
            self.estado.setText(f"Todavía se puede mover de {maneras(resultado.gdl if gdl is None else gdl)}.")
            temas.poner_rol(self.estado, "tenue")
        self.ajustar()


class _Referencia(QFrame):
    """Una referencia elegida en la tarjeta: su nombre y una ✕, del ancho justo (sin campo alrededor)."""
    quitar = Signal()
    ANCHO_MAXIMO = 170

    def __init__(self, texto, parent=None):
        super().__init__(parent, objectName="referencia_cmd")
        h = QHBoxLayout(self)
        h.setContentsMargins(6, 1, 2, 1)
        h.setSpacing(2)
        nombre = QLabel()
        nombre.setText(nombre.fontMetrics().elidedText(texto, Qt.ElideRight, self.ANCHO_MAXIMO - 34))   # B-282: no cortar el rasgo
        nombre.setToolTip(texto)
        h.addWidget(nombre)
        b = QToolButton(text="✕", autoRaise=True)
        b.setToolTip("Sacar de la selección")
        b.setFocusPolicy(Qt.NoFocus)
        b.clicked.connect(self.quitar)
        h.addWidget(b)


class _NumeroExpresion(NumeroLargo):
    """Número de la tarjeta que además acepta una expresión («0,05*2», «5 mm»): B-815. Si no evalúa, `avisar` y no cambia."""

    def __init__(self, evaluar, avisar, etiqueta, **kw):
        super().__init__(**kw)
        self._evaluar, self._avisar, self._etiqueta = evaluar, avisar, etiqueta

    def _valor(self, texto):
        limpio = self._tecleado(texto)
        try:
            return self._mm(limpio) if self._otra() else float(limpio)
        except ValueError:
            pass
        try:
            return float(self._evaluar(limpio))
        except (ErrorExpresion, ValueError, TypeError):
            return None

    def valueFromText(self, texto):
        v = self._valor(texto)
        return self.value() if v is None else v

    def validate(self, texto, pos):
        limpio = texto.removesuffix(self.suffix()).strip()
        if re.fullmatch(r"[\w\s.,+\-*/^()%]+", limpio) and not re.fullmatch(r"[+-]?[\d.,]*", limpio):
            valor = self._valor(texto)
            entra = valor is not None and self.minimum() <= valor <= self.maximum()
            return (QValidator.Acceptable if entra else QValidator.Intermediate), texto, pos
        return super().validate(texto, pos)

    def fixup(self, texto):
        valor = self._valor(texto)
        if valor is None:
            if texto.removesuffix(self.suffix()).strip():
                self._avisar(f"{self._etiqueta}: expresión inválida.")
        elif valor > self.maximum():
            self.excedido.emit(self.maximum())
        elif valor < self.minimum():
            self.insuficiente.emit(self.minimum())


class TarjetaHerramienta(QFrame):
    """Tarjeta de la herramienta activa, al lado de la Paleta de boceto: sus opciones propias (las «Feature Options» de
    Fusion). En Proyectar e Intersecar suma la selección, el resultado provisional, Aceptar y Cancelar; las herramientas de
    dibujo continuo se siguen terminando como siempre. No guarda estado: los valores salen por señales y `mostrar` pinta lo
    que manda el Lienzo. Lo que no se escribe no toma el foco: Enter y Esc siguen siendo del Lienzo."""
    herramienta = Signal(str)
    lados = Signal(int)
    opcion_cota = Signal(str)
    ajuste = Signal(str, object)       # opción de la herramienta activa (clave, valor)
    quitar = Signal(int)               # posición de la referencia que se saca
    aceptado = Signal()
    cancelado = Signal()
    REFERENCIAS_A_LA_VISTA = 4         # con más, la lista se desplaza: la tarjeta no crece hasta salirse de la vista

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_NoMousePropagation)    # B-469: un clic en el panel (o en un campo deshabilitado) no llega al lienzo
        self.setObjectName("panel_comando")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.posicion_usuario = None   # dónde la dejó la persona (None: al lado de la paleta)
        self.prefs = None
        self.mas = None                # «Más opciones» de la herramienta activa, si tiene
        self._mas_abiertas = {}        # herramienta → como la dejó la persona en este boceto
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        v.setSizeConstraint(QLayout.SetFixedSize)
        cab = CabeceraMovible(self)
        hc = QHBoxLayout(cab)
        hc.setContentsMargins(8, 4, 8, 4)
        self.icono = QLabel()
        hc.addWidget(self.icono)
        self.titulo = QLabel(objectName="titulo_comando")
        hc.addWidget(self.titulo, 1)
        self.b_ayuda, self.ayuda = armar_ayuda(self)      # H61 (UX-13)
        hc.addWidget(self.b_ayuda)
        self.b_cerrar = QToolButton(text="✕")
        self.b_cerrar.setToolTip("Cancelar (Esc)")
        self.b_cerrar.setFocusPolicy(Qt.NoFocus)
        self.b_cerrar.clicked.connect(self.cancelado)
        hc.addWidget(self.b_cerrar)
        v.addWidget(cab)
        v.addWidget(self.ayuda)
        self.contexto = QWidget()
        self.form_contexto = QFormLayout(self.contexto)
        self.form_contexto.setContentsMargins(10, 8, 10, 6)
        v.addWidget(self.contexto)
        self.resultado = QLabel(objectName="pie_comando", wordWrap=True)
        self.resultado.setMaximumWidth(300)
        v.addWidget(self.resultado)
        self.mensaje = QLabel(objectName="mensaje_comando", wordWrap=True)
        self.mensaje.setContentsMargins(10, 0, 10, 4)
        self.mensaje.setMaximumWidth(300)
        v.addWidget(self.mensaje)
        self.pie = QWidget()
        h = QHBoxLayout(self.pie)
        h.setContentsMargins(10, 4, 10, 8)
        h.addStretch(1)
        self.boton_cancelar = QPushButton("Cancelar")
        self.boton_cancelar.clicked.connect(self.cancelado)
        h.addWidget(self.boton_cancelar)
        self.boton_ok = QPushButton("Aceptar", objectName="boton_primario")     # UX-6: Aceptar abajo a la derecha
        self.boton_ok.clicked.connect(self.aceptado)
        h.addWidget(self.boton_ok)
        v.addWidget(self.pie)
        for b in self.findChildren(QAbstractButton):
            b.setFocusPolicy(Qt.NoFocus)
        self.referencias = None        # lista de referencias: solo existe en Proyectar e Intersecar
        self._nombres = self._de_herramienta = None
        self._comando(False)

    def _comando(self, activo):
        """Muestra (o no) lo propio de un comando con selección: resultado, Aceptar, Cancelar y su ✕."""
        for w in (self.resultado, self.pie, self.b_cerrar):
            w.setVisible(activo)
        self.mensaje.setVisible(False)

    def _sin_foco(self, w):
        """Combos y casillas no le sacan el teclado al Lienzo (Enter acepta y Esc cancela también después de usarlos)."""
        w.setFocusPolicy(Qt.NoFocus)
        return w

    def _armar_referencias(self):
        self.referencias = QScrollArea(frameShape=QFrame.NoFrame, widgetResizable=True)
        self.referencias.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.referencias.setFocusPolicy(Qt.NoFocus)
        self._lista = QWidget()
        self._filas = QVBoxLayout(self._lista)
        self._filas.setContentsMargins(0, 0, 0, 0)
        self._filas.setSpacing(2)
        self.referencias.setWidget(self._lista)
        self._nombres = None
        return self.referencias

    def set_herramienta(self, h, lados=6, opcion_cota="auto", opciones=None):
        """Título y opciones de la herramienta `h`. Las claves son las del Lienzo; ninguna opción se guarda acá."""
        opciones = opciones or {}
        while self.form_contexto.rowCount():
            self.form_contexto.removeRow(0)
        self.referencias = self.mas = None
        por_clave = {}                  # clave de opción → (etiqueta, su control); las filas se agregan al final
        texto, ico = TARJETAS.get(h, (HERRAMIENTAS.get(h, (h,))[0], "seleccionar"))
        self.titulo.setText(texto.upper())
        self.icono.setPixmap(icono(ico).pixmap(18, 18))
        self.ayuda.setText(ayuda_de(h))
        if h != self._de_herramienta:               # otra herramienta: la ayuda arranca cerrada
            self.b_ayuda.setChecked(False)
            self._de_herramienta = h
        fam = _familia(h)
        if fam:
            combo = self._sin_foco(QComboBox())
            for clave, texto in TIPOS_POR_FAMILIA[fam]:
                combo.addItem(texto, clave)
            combo.setCurrentIndex(combo.findData(h))
            # diferido: cambiar de herramienta rearma este formulario, y el combo no se puede borrar en su propia señal
            combo.currentIndexChanged.connect(lambda _i, cb=combo: QTimer.singleShot(
                0, self, lambda clave=cb.currentData(): self.herramienta.emit(clave)))
            self.form_contexto.addRow("Tipo", combo)
        if h in COMANDO_PROYECCION:
            self.form_contexto.addRow("Geometría", self._armar_referencias())
        if fam == "poligono":
            sp = QSpinBox()
            sp.setRange(3, 64)
            sp.setValue(lados)
            sp.valueChanged.connect(self.lados)
            self.form_contexto.addRow("Lados", sp)
        if h == "cota":
            combo = self._sin_foco(QComboBox())
            combo.addItem("Automática (horizontal / vertical)", "auto")
            combo.addItem("Alineada", "alineada")
            combo.setCurrentIndex(combo.findData(opcion_cota))
            combo.currentIndexChanged.connect(lambda _i, cb=combo: self.opcion_cota.emit(cb.currentData()))
            self.form_contexto.addRow("Cota", combo)
        for clave, etiqueta, valores in OPCIONES_HERRAMIENTA.get(h, []):
            combo = self._sin_foco(QComboBox())
            for valor, texto in valores:
                combo.addItem(texto, valor)
            combo.setCurrentIndex(max(0, combo.findData(opciones.get(clave))))
            combo.currentIndexChanged.connect(lambda _i, cb=combo, k=clave: self.ajuste.emit(k, cb.currentData()))
            por_clave[clave] = etiqueta, combo
        for clave, etiqueta, minimo, maximo, paso, sufijo in NUMEROS_HERRAMIENTA.get(h, []):
            largo = sufijo == " mm"
            sp = _NumeroExpresion(lambda t, es=largo: self.lienzo.evaluar(t, LONGITUD if es else ESCALAR, True,
                                                                          formato.unidad_longitud() if es else None),
                                  lambda m: self.lienzo.mensaje.emit(m), etiqueta,
                                  decimals=3, minimum=minimo, maximum=maximo, singleStep=paso, suffix=sufijo)
            sp.largo = largo
            sp.refrescar_unidad()
            sp.setValue(float(opciones.get(clave, minimo)))
            sp.setObjectName(clave)
            sp.valueChanged.connect(lambda x, k=clave: self.ajuste.emit(k, float(x)))
            def aviso(limite, cual, e=etiqueta, caja=sp):
                visible = formato.longitud(limite) if caja.largo else limite
                self.mensaje.setText(f"⚠ {e}: {cual} {visible:g}{caja.suffix()}.")
                self.mensaje.setVisible(True)
                self.ajustar()
            sp.excedido.connect(lambda m, a=aviso: a(m, "máximo"))
            sp.insuficiente.connect(lambda m, a=aviso: a(m, "mínimo"))
            sp.valueChanged.connect(lambda _x: self.mensaje.setVisible(False))
            por_clave[clave] = etiqueta, sp
        for clave, etiqueta, minimo, maximo in ENTEROS_HERRAMIENTA.get(h, []):
            sp = QSpinBox(minimum=minimo, maximum=maximo)
            sp.setValue(int(opciones.get(clave, minimo)))
            sp.setObjectName(clave)
            sp.valueChanged.connect(lambda x, k=clave: self.ajuste.emit(k, int(x)))
            por_clave[clave] = etiqueta, sp
        for clave, etiqueta in CASILLAS_HERRAMIENTA.get(h, []):
            ch = self._sin_foco(QCheckBox())
            ch.setChecked(bool(opciones.get(clave, clave in ("contorno_exterior", "circulos_estrella"))))
            ch.toggled.connect(lambda valor, k=clave: self.ajuste.emit(k, valor))
            por_clave[clave] = etiqueta, ch
        self._agregar_filas(h, opciones, por_clave)
        self.sin_tapar = h in COMANDO_PROYECCION          # H52: estas piden elegir del modelo
        self._comando(h in COMANDO_PROYECCION)
        self.ajustar()

    def _agregar_filas(self, h, opciones, por_clave):
        """Las filas de la herramienta; las de poco uso, al final y bajo «Más opciones» (H53, UX-5). La sección se abre
        sola si alguna no está de fábrica."""
        extra = list(MAS_HERRAMIENTA.get(h, ()))
        de_otro_modo = []
        if h == "isoparametrica":       # la distancia y la cantidad, a la vista solo cuando cuentan
            de_otro_modo = [f"iso_{t}" for t in ("distancia", "cantidad") if opciones.get("iso_tipo") != t]
            extra += de_otro_modo
        for clave, (etiqueta, control) in por_clave.items():
            if clave not in extra:
                self.form_contexto.addRow(etiqueta, control)
        if not extra:
            return
        fabrica = getattr(getattr(self, "lienzo", None), "opciones_fabrica", {})
        self.mas = Seccion("Más opciones")
        self.mas.boton.setFocusPolicy(Qt.NoFocus)
        self.form_contexto.addRow(self.mas)
        controles = []
        for clave, (etiqueta, control) in por_clave.items():
            if clave in extra:
                self.form_contexto.addRow(etiqueta, control)
                controles.append(control)

        def cambiadas():
            ahora = getattr(getattr(self, "lienzo", None), "opciones", opciones)
            return [por_clave[c][0] for c in por_clave if c in extra and c not in de_otro_modo and c in fabrica
                    and ahora.get(c, fabrica[c]) != fabrica[c]]

        def ver(abierta):
            resumen = cambiadas()
            self.mas.set_resumen(f"Cambiado: {', '.join(resumen)}" if resumen else "")
            for control in controles:
                self.form_contexto.setRowVisible(control, abierta)
            self.ajustar()
        recordada = recordar_en_experto(self.mas, self.prefs, f"boceto_{h}")
        with QSignalBlocker(self.mas):
            self.mas.boton.setChecked(bool(cambiadas()) or self._mas_abiertas.get(h, recordada))

        def alternada(abierta, h=h):
            self._mas_abiertas[h] = abierta
            ver(abierta)
        self.mas.plegada.connect(alternada)
        ver(self.mas.abierta)

    def mostrar(self, e):
        """Pinta lo que manda el Lienzo (`estado_proyeccion`): referencias, resultado provisional y si se puede aceptar."""
        if self.referencias is None:
            return
        if e["elegidos"] != self._nombres:
            self._nombres = list(e["elegidos"])
            while self._filas.count():
                w = self._filas.takeAt(0).widget()
                w.hide()
                w.deleteLater()
            filas = []
            for i, texto in enumerate(e["elegidos"]):
                r = _Referencia(texto, self._lista)
                r.quitar.connect(lambda i=i: self.quitar.emit(i))
                filas.append(r)
            filas = filas or [QLabel("Sin elegir", self._lista)]
            for w in filas:
                self._filas.addWidget(w, 0, Qt.AlignLeft)
            altos = [w.sizeHint().height() + self._filas.spacing() for w in filas]   # el layout aún no las ve: se miden acá
            self.referencias.setFixedHeight(sum(altos[:self.REFERENCIAS_A_LA_VISTA]))
            self.referencias.setFixedWidth(_Referencia.ANCHO_MAXIMO + 14)
        texto = " ".join(x for x in (e["resultado"], e["nota"]) if x)
        self.resultado.setText(texto)
        self.resultado.setVisible(bool(texto))
        self.mensaje.setText(e["error"])
        self.mensaje.setVisible(bool(e["error"]))
        self.boton_ok.setEnabled(e["valido"])
        self.ajustar()

    def ajustar(self):
        alto_justo(self, self.resultado, self.mensaje)
        for layout in (self.form_contexto, self.layout()):       # la lista de referencias acaba de cambiar de alto
            layout.invalidate()
            layout.activate()
        self.adjustSize()

    def resizeEvent(self, e):
        """Cambió de ancho o de alto: se vuelve a ubicar para no meterse debajo de la paleta."""
        super().resizeEvent(e)
        area = self.parentWidget()
        if self.isVisible() and hasattr(area, "reubicar"):
            area.reubicar()


FILTROS_FUENTE =[("todo", "Todo"), ("variables", "Variables"), ("negrita", "Con negrita"),
                  ("cursiva", "Con cursiva")]
ESTILOS_TEXTO = [("regular", "Regular"), ("negrita", "Negrita"), ("cursiva", "Cursiva"),
                 ("negrita_cursiva", "Negrita cursiva")]
_ESTILO_BC = {"regular": (False, False), "negrita": (True, False), "cursiva": (False, True),
              "negrita_cursiva": (True, True)}
DECORACIONES_TEXTO = [("ninguno", "Ninguno"), ("simple", "Simple"), ("doble", "Doble")]
CAPITALIZACIONES_TEXTO = [("ninguno", "Ninguno"), ("mayusculas", "MAYÚSCULAS"), ("minusculas", "minúsculas"),
                          ("titulo", "Título"), ("versalitas", "Versalitas")]


def familias_filtradas(filtro):
    """Nombres de familia que muestra la lista de fuentes según el filtro (todo, variables, negrita, cursiva)."""
    nombres = _fuentes()
    if filtro == "todo":
        return nombres
    try:
        from ..nucleo import fuentes as catalogo
        registros = catalogo.catalogo()
    except Exception:  # noqa: BLE001 — sin catálogo no se puede filtrar: queda la lista completa
        return nombres
    buenas = {r["familia"] for r in registros
              if (filtro == "variables" and "wght" in r["ejes"]) or (filtro == "negrita" and r["peso"] >= 600)
              or (filtro == "cursiva" and r["cursiva"])}
    return [n for n in nombres if n in buenas]


class _AgarreTamano(QWidget):
    """Esquina inferior izquierda de un panel flotante: arrastrarla lo agranda (a la izquierda y hacia abajo, porque
    el panel está pegado a la paleta por la derecha)."""

    def __init__(self, panel):
        super().__init__(panel)
        self.panel = panel
        self.setFixedSize(16, 16)
        self.setCursor(Qt.SizeBDiagCursor)
        self.setToolTip("Arrastrá para agrandar o achicar el panel")
        self._inicio = None

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setPen(QPen(QColor(temas.color("texto_tenue")), 1))
        for k in (5, 9, 13):
            p.drawLine(0, 16 - k, k, 16)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._inicio = (e.globalPosition().toPoint(), self.panel.width(), self.panel.height())

    def mouseMoveEvent(self, e):
        if self._inicio is not None:
            g0, w0, h0 = self._inicio
            d = e.globalPosition().toPoint() - g0
            self.panel.set_tamano_usuario(w0 - d.x(), h0 + d.y())

    def mouseReleaseEvent(self, _e):
        self._inicio = None


class PanelCaracter(QFrame):
    """Panel «Carácter» del texto del boceto, ordenado de lo más usado a lo avanzado: Fuente (familia con filtro y
    búsqueda, estilo, tamaño y kerning de la fuente), Espaciado (interletraje, kerning de un par e interlineado),
    Alineación y curva, y plegadas Decoraciones, Transformaciones y Avanzado. No guarda estado: `cargar` lo llena con
    las opciones del Lienzo y cada cambio sale por `cambio(clave, valor)`. Con un texto abierto, el Lienzo le avisa
    sus valores (`mostrar_valores`): tamaño, interletraje e interlineado son los mismos de la barra del texto."""
    cambio = Signal(str, object)
    aceptado = Signal()          # P-188: con un texto abierto, ✓ y ✕ viven acá (la barra flotante ya no se ve)
    cancelado = Signal()
    sin_tapar = True             # H52: en una ventana angosta no nace encima del texto
    ANCHO = 300                  # ancho mínimo; se puede agrandar arrastrando la esquina inferior izquierda

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_NoMousePropagation)    # B-469: un clic en el panel (o en un campo deshabilitado) no llega al lienzo
        self.setObjectName("paleta_boceto")
        self._tam_usuario = [0, 0]
        self._disponible = None          # alto que deja el lienzo (lo pasa `ajustar_alto`); sin él, el natural
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.b_plegar = QToolButton(text="–", toolTip="Plegar o desplegar el panel")
        self.b_plegar.setFocusPolicy(Qt.NoFocus)
        self.b_plegar.clicked.connect(self._plegar)
        self.b_ayuda = QToolButton(text="?", toolTip="Ayuda del texto")      # UX-13
        self.b_ayuda.setFocusPolicy(Qt.NoFocus)
        self.b_ayuda.clicked.connect(lambda: QToolTip.showText(
            self.b_ayuda.mapToGlobal(self.b_ayuda.rect().bottomLeft()),
            "Escribí en el cuadro: Mayús selecciona y Enter baja de línea. Ctrl+Enter o clic afuera aceptan; Esc cancela.",
            self.b_ayuda))
        cab, ico, titulo = armar_cabecera(self, None, [self.b_ayuda, self.b_plegar])      # la misma cabecera movible que los demás paneles
        ico.setPixmap(icono("texto").pixmap(18, 18))
        titulo.setText("CARÁCTER")
        v.addWidget(cab)
        self._cabecera = cab
        self.cuerpo = QWidget()
        self.cuerpo.setMinimumWidth(self.ANCHO + 16)
        c = QVBoxLayout(self.cuerpo)
        c.setContentsMargins(8, 6, 8, 8)
        c.setSpacing(6)
        self.parametro_texto = QLabel()
        self.valor_parametro_texto = QLineEdit()
        self.valor_parametro_texto.setEnabled(False)
        self.valor_parametro_texto.setToolTip("Lo que dice el texto: es lo mismo que el cuadro del visor. "
                                              "Si hay un parámetro ligado, editarlo cambia ese parámetro.")
        self._contenido = None           # B-665: el campo del cuadro del visor ligado a «Contenido» (o None)
        self._con_parametro = False
        self.valor_parametro_texto.textEdited.connect(lambda t: self.cambio.emit("contenido_texto", t))
        self.valor_parametro_texto.editingFinished.connect(
            lambda: self.cambio.emit("valor_parametro_texto", self.valor_parametro_texto.text()))
        parametro = QFormLayout()
        parametro.addRow("Parámetro de texto", self.parametro_texto)
        parametro.addRow("Contenido", self.valor_parametro_texto)
        c.addLayout(parametro)
        self.fila_aceptar = QWidget()
        fa = QHBoxLayout(self.fila_aceptar)
        fa.setContentsMargins(8, 4, 8, 8)
        fa.addStretch(1)
        b_ok, b_no = QPushButton("Aceptar"), QPushButton("Cancelar")
        b_ok.setToolTip("Termina el texto (Ctrl+Enter).")
        b_no.setToolTip("Descarta los cambios del texto (Esc).")
        b_ok.clicked.connect(self.aceptado.emit)
        b_no.clicked.connect(self.cancelado.emit)
        fa.addWidget(b_no)                 # UX-6: Aceptar abajo a la derecha, Cancelar a su izquierda
        fa.addWidget(b_ok)
        self.fila_aceptar.hide()
        # ---- Fuente: familia (filtro + búsqueda), estilo, tamaño y kerning de la fuente
        fila = QHBoxLayout()
        self.filtro = QComboBox()
        for clave, texto in FILTROS_FUENTE:
            self.filtro.addItem(texto, clave)
        self.filtro.setFixedWidth(88)
        self.filtro.setToolTip("<b>Filtro de fuentes</b><br>Limita las fuentes de la lista: todas, variables "
                               "(peso ajustable), con negrita real o con cursiva real.")
        self.filtro.currentIndexChanged.connect(lambda _i: self._poblar_fuentes(self.fuente.currentText()))
        self.fuente = QComboBox()
        self.fuente.setEditable(True)
        self.fuente.setInsertPolicy(QComboBox.NoInsert)
        self.fuente.setToolTip("<b>Familia tipográfica</b><br>Elegí la fuente de la lista o escribí parte del "
                               "nombre para buscarla. Cada nombre se ve con su propia tipografía.")
        self.fuente.currentIndexChanged.connect(self._fuente_elegida)
        fila.addWidget(self.filtro)
        fila.addWidget(self.fuente, 1)
        c.addLayout(fila)
        fila = QHBoxLayout()
        self.estilo = QComboBox()
        for clave, texto in ESTILOS_TEXTO:
            self.estilo.addItem(texto, clave)
        self.estilo.setToolTip("<b>Variante</b><br>Regular, negrita, cursiva o negrita cursiva (el peso y la "
                               "cursiva más cercanos que tenga la familia).")
        self.estilo.currentIndexChanged.connect(self._estilo_elegido)
        self.altura = self._spin("altura_texto", 0.1, 10000.0, 0.5, " mm", "<b>Tamaño</b><br>Altura de la letra "
                                 "(la misma que «Altura» de la barra del texto).")
        self.b_kerning = QToolButton(text="V/A")
        self.b_kerning.setCheckable(True)
        self.b_kerning.setToolTip("<b>Kerning de la fuente</b><br>Usa los pares de letras que trae la fuente "
                                  "(AV, To…). Apagado, todas las letras van con su avance normal.")
        self.b_kerning.toggled.connect(lambda x: self.cambio.emit("kerning", bool(x)))
        fila.addWidget(self.estilo, 1)
        fila.addWidget(self.altura)
        fila.addWidget(self.b_kerning)
        self.b_voltear_h = self._boton_voltear("↔", "voltear_h", "<b>Voltear horizontal</b><br>Espeja el texto "
                                               "de izquierda a derecha dentro de su bloque.")
        self.b_voltear_v = self._boton_voltear("↕", "voltear_v", "<b>Voltear vertical</b><br>Espeja el texto "
                                               "de arriba abajo dentro de su bloque.")
        fila.addWidget(self.b_voltear_h)
        fila.addWidget(self.b_voltear_v)
        c.addLayout(fila)
        # ---- Espaciado
        self._seccion(c, "Espaciado", False)       # P-188: a la vista, contenido, fuente, altura y alineación; el resto, plegado
        self.interletraje = self._spin(None, -1000.0, 1000.0, 1.0, " %", "<b>Espaciado de caracteres</b><br>"
                                       "Suma o resta distancia entre TODAS las letras, en % del ancho medio de la "
                                       "fuente (0 % = el de la fuente). Negativo las junta.")
        self.interletraje.valueChanged.connect(self._emitir_espaciado)
        self.altura.valueChanged.connect(self._emitir_espaciado)
        self._AYUDA_PAR = ("<b>Kerning de un par</b><br>Ajusta la distancia entre las dos letras que rodean al cursor."
                           " Con el texto abierto, Alt+← / Alt+→ lo ajustan sin salir del teclado.")
        self.par = self._spin("kerning_par", -1000.0, 1000.0, 0.05, " mm", self._AYUDA_PAR)
        self.par.setEnabled(False)
        self.interlineado = self._spin("interlineado", 0.1, 20.0, 0.05, " ×", "<b>Interlineado (leading)</b><br>"
                                       "Distancia vertical entre líneas, como factor del salto de la fuente "
                                       "(1 = el de la fuente).")
        f = QFormLayout()
        f.setContentsMargins(10, 0, 0, 0)
        f.addRow("Espaciado de caracteres", self.interletraje)
        f.addRow("Kerning (par)", self.par)
        f.addRow("Interlineado", self.interlineado)
        self._cuerpo_de["Espaciado"].setLayout(f)
        # ---- Alineación y curva
        self.alineacion = self._combo(ALINEACIONES_TEXTO, "alineacion", "<b>Alineación</b><br>De cada línea dentro "
                                      "de la caja; en un camino abierto nuevo: inicio, centro o fin del recorrido. "
                                      "Un texto anterior con posición manual conserva su ancla.")
        fila = QFormLayout()                    # UX-5: la alineación queda a la vista; Anclaje y curva, plegados
        fila.addRow("Alineación", self.alineacion)
        c.addLayout(fila)
        self._seccion(c, "Alineación y curva", False)
        self.ancla_v = self._combo(ANCLAJES_TEXTO, "ancla_v", "<b>Punto de anclaje</b><br>Qué parte del bloque "
                                   "de texto cae sobre el punto donde se hizo clic.")
        self.camino_colocacion = self._combo(COLOCACIONES_TEXTO, "camino_colocacion", "<b>Colocación</b><br>Las "
                                             "letras apoyadas sobre la curva o colgando de ella, con la misma lectura "
                                             "(solo para texto sobre una curva).")
        self.camino_lado = self._combo(LADOS_TEXTO, "camino_lado", "<b>Lado en curva</b><br>Recorre la curva a favor o "
                                       "al revés: las letras pasan al otro lado y se siguen leyendo derechas (solo para "
                                       "texto sobre una curva).")
        self.camino_desfase = self._spin("camino_desfase", -10000.0, 10000.0, 0.5, " mm", "<b>Desfase en curva</b><br>"
                                         "Separa (+) o acerca (−) las letras de la curva (solo texto sobre una curva).")
        self.camino_ajustar = QCheckBox("Ajustar a la curva")
        self.camino_ajustar.setToolTip("<b>Ajustar a la curva</b><br>Reparte el texto en todo el largo de la curva "
                                       "(solo texto sobre una curva).")
        self.camino_ajustar.toggled.connect(lambda x: self.cambio.emit("camino_ajustar", bool(x)))
        f = QFormLayout()
        f.setContentsMargins(10, 0, 0, 0)
        f.addRow("Anclaje", self.ancla_v)
        f.addRow("Colocación", self.camino_colocacion)
        f.addRow("Lado en curva", self.camino_lado)
        f.addRow("Desfase en curva", self.camino_desfase)
        f.addRow("", self.camino_ajustar)
        self._cuerpo_de["Alineación y curva"].setLayout(f)
        # ---- Decoraciones
        self._seccion(c, "Decoraciones", False)
        self.subrayado = self._combo(DECORACIONES_TEXTO, "subrayado", "<b>Subrayado</b><br>Barra bajo cada línea; "
                                     "forma perfiles que se pueden extruir con las letras.")
        self.tachado = self._combo(DECORACIONES_TEXTO, "tachado", "<b>Tachado</b><br>Barra a media altura de cada "
                                   "línea; forma perfiles que se pueden extruir.")
        self.grosor = self._spin("grosor_decoracion", 0.0, 1000.0, 0.1, " mm", "<b>Grosor</b><br>Grosor de las "
                                 "barras del subrayado y el tachado. «Auto» usa el que trae la fuente.")
        self.grosor.setSpecialValueText("Auto")
        f = QFormLayout()
        f.setContentsMargins(10, 0, 0, 0)
        f.addRow("Subrayado", self.subrayado)
        f.addRow("Tachado", self.tachado)
        f.addRow("Grosor", self.grosor)
        self._cuerpo_de["Decoraciones"].setLayout(f)
        # ---- Transformaciones
        self._seccion(c, "Transformaciones", False)
        self.pivote = self._combo(PIVOTES_TEXTO, "pivote_texto", "Punto fijo al cambiar el ángulo del texto. "
                                  "Las esquinas y el centro requieren un marco acotable.")
        self.angulo = self._spin("angulo_texto", -360.0, 360.0, 5.0, " °", "<b>Ángulo</b><br>Giro del texto, en grados.")
        self.base = self._spin("desfase_base", -100000.0, 100000.0, 0.5, " mm", "<b>Línea base</b><br>Sube (+) o "
                               "baja (−) todo el texto respecto de su ancla.")
        self.inclinacion = self._spin("inclinacion", -80.0, 80.0, 1.0, " °", "<b>Inclinación</b><br>Sesga las "
                                      "letras, como una cursiva falsa (no usa la cursiva de la fuente).")
        self.escala_h = self._spin("escala_h", 1.0, 1000.0, 5.0, " %", "<b>Ancho</b><br>Escala horizontal de las "
                                   "letras en % del normal.")
        self.escala_v = self._spin("escala_v", 1.0, 1000.0, 5.0, " %", "<b>Alto</b><br>Escala vertical de las "
                                   "letras en % del normal.")
        self.proporcional = QCheckBox("Mantener proporciones (ancho = alto)")
        self.proporcional.setToolTip("Si está activo, cambiar el ancho cambia también el alto, y al revés.")
        self.escala_h.valueChanged.connect(lambda x: self._proporcion(self.escala_v, x))
        self.escala_v.valueChanged.connect(lambda x: self._proporcion(self.escala_h, x))
        self.capitalizacion = self._combo(CAPITALIZACIONES_TEXTO, "capitalizacion", "<b>Mayúsculas y minúsculas"
                                          "</b><br>Cambia cómo se escribe el texto sin tocar lo escrito: "
                                          "MAYÚSCULAS, minúsculas, Título o Versalitas.")
        f = QFormLayout()
        f.setContentsMargins(10, 0, 0, 0)
        self.con_marco = QCheckBox("Con marco")
        self.con_marco.setToolTip("<b>Marco</b><br>Rodea el texto con un rectángulo que se puede acotar y girar "
                                  "desde una esquina o el centro (Pivote de giro).")
        self.con_marco.toggled.connect(lambda x: (self.cambio.emit("marco_texto", bool(x)), self._pivote_segun_marco()))
        f.addRow("", self.con_marco)
        f.addRow("Pivote de giro", self.pivote)
        f.addRow("Ángulo", self.angulo)
        f.addRow("Línea base", self.base)
        f.addRow("Inclinación", self.inclinacion)
        f.addRow("Ancho", self.escala_h)
        f.addRow("Alto", self.escala_v)
        f.addRow("", self.proporcional)
        f.addRow("Mayúsculas", self.capitalizacion)
        self._cuerpo_de["Transformaciones"].setLayout(f)
        # ---- Avanzado
        self._seccion(c, "Avanzado", False)
        self.sin_division = QCheckBox("Sin división")
        self.sin_division.setToolTip("<b>Sin división</b><br>Aunque el texto tenga una caja con ancho, no parte las "
                                     "líneas en palabras.")
        self.sin_division.toggled.connect(lambda x: self.cambio.emit("sin_division", bool(x)))
        f = QVBoxLayout()
        f.setContentsMargins(10, 0, 0, 0)
        f.addWidget(self.sin_division)
        self._cuerpo_de["Avanzado"].setLayout(f)
        c.addStretch(1)
        # UI-8: en una ventana baja el cuerpo se desplaza con una barra y la cabecera queda a la vista.
        self.desplazador = QScrollArea(widgetResizable=True, frameShape=QFrame.NoFrame)
        self.desplazador.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.desplazador.setWidget(self.cuerpo)
        v.addWidget(self.desplazador, 1)
        v.addWidget(self.fila_aceptar)          # fuera del scroll: siempre a la vista
        self.altura.valueChanged.connect(lambda _: self._reubicar())      # B-1039: un número más largo, otro ancho
        self._agarre = _AgarreTamano(self)
        self._agarre.raise_()
        self.ajustar()

    def showEvent(self, e):
        super().showEvent(e)
        QTimer.singleShot(0, self, self._reubicar)   # (con `self`: no corre si el panel ya no existe) los combos miden su texto en la primera vez que se ven: el panel se reajusta

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._agarre.move(0, self.height() - self._agarre.height())
        self._agarre.raise_()

    def set_tamano_usuario(self, ancho, alto):
        """Tamaño elegido arrastrando la esquina: los controles se estiran con él (el alto no baja de lo que
        hace falta para mostrar las secciones abiertas)."""
        self._tam_usuario = [max(int(ancho), 0), max(int(alto), 0)]
        self._reubicar()

    # ------------------------------------------------------------ armado
    def _seccion(self, layout, titulo, abierta):
        """Encabezado plegable «▾ Título» y el cuerpo que muestra u oculta (queda en `_cuerpo_de[titulo]`)."""
        if not hasattr(self, "_cuerpo_de"):
            self._cuerpo_de = {}
        boton = QToolButton()
        boton.setText(("▾ " if abierta else "▸ ") + titulo)
        boton.setToolButtonStyle(Qt.ToolButtonTextOnly)
        boton.setAutoRaise(True)
        boton.setStyleSheet("text-align: left; font-weight: 600;")
        cuerpo = QWidget()
        cuerpo.setVisible(abierta)
        layout.addWidget(boton)
        layout.addWidget(cuerpo)
        self._cuerpo_de[titulo] = cuerpo

        def alternar():
            visible = not cuerpo.isVisible()
            cuerpo.setVisible(visible)
            boton.setText(("▾ " if visible else "▸ ") + titulo)
            self._tam_usuario[1] = 0                  # abrir o plegar una sección: el alto vuelve a ser automático
            self._reubicar()
        boton.clicked.connect(alternar)

    def _combo(self, opciones, clave, ayuda):
        cb = QComboBox()
        for valor, texto in opciones:
            cb.addItem(texto, valor)
        cb.setToolTip(ayuda)
        cb.currentIndexChanged.connect(lambda _i, k=clave, w=cb: self.cambio.emit(k, w.currentData()))
        return cb

    def _spin(self, clave, minimo, maximo, paso, sufijo, ayuda):
        sp = NumeroLargo() if sufijo == " mm" else NumeroDecimal()
        sp.setDecimals(2)
        sp.setRange(minimo, maximo)
        sp.setSingleStep(paso)
        if sufijo == " mm":
            sp.refrescar_unidad()
        else:
            sp.setSuffix(sufijo)
        sp.setAlignment(Qt.AlignRight)
        sp.setMinimumHeight(24)
        sp.setToolTip(ayuda)
        if clave:
            sp.valueChanged.connect(lambda x, k=clave: self.cambio.emit(k, float(x)))
        return sp

    def _espaciado_cien(self, altura):
        negrita, cursiva = _ESTILO_BC[self.estilo.currentData()]
        return fuentes.espaciado_cien(self.fuente.currentText(), altura, negrita, cursiva)

    def _emitir_espaciado(self, _valor=None):
        """El boceto guarda `espaciado` en mm: el panel lo muestra en %, como Character Spacing de Fusion. Otra fuente o
        altura deja el % y cambia los mm."""
        self.cambio.emit("espaciado", self.interletraje.value() * self._espaciado_cien(self.altura.value()) / 100)

    def _proporcion(self, otro, valor):
        """Con «mantener proporciones», el otro lado de la escala copia el valor."""
        if self.proporcional.isChecked() and abs(otro.value() - valor) > 1e-9:
            otro.setValue(valor)

    # ------------------------------------------------------------ comportamiento
    def ajustar_alto(self, disponible):
        """`AreaVisor.reubicar` pasa el alto que deja el lienzo: el panel no lo supera (el cuerpo se desplaza)."""
        self._disponible = disponible
        self.ajustar()

    def _juntar_filas(self, juntas):
        c = self.cuerpo.layout()
        c.setSpacing(3 if juntas else 6)
        c.setContentsMargins(8, 4 if juntas else 6, 8, 4 if juntas else 8)
        for i in range(c.count()):          # las filas heredan la separación del padre: de costado no cambian
            if c.itemAt(i).layout() is not None:
                c.itemAt(i).layout().setSpacing(6)

    def ajustar(self):
        """Tamaño: el que hace falta para el contenido o el que eligió la persona si es mayor, sin pasar del alto
        disponible (UI-8: lo que sobra se desplaza con la barra del cuerpo)."""
        # B-1039: 96 px es el diseño a 100 %; con letra grande o un número largo, lo que pida el texto (si no, se corta)
        letra = self.altura.lineEdit().fontMetrics()
        texto = max(letra.horizontalAdvance("100.00 mm"), letra.horizontalAdvance(self.altura.lineEdit().text()))
        self.altura.setFixedWidth(max(96, texto + 26))
        plegado = not self.desplazador.isVisibleTo(self)
        cab = self._cabecera.sizeHint()
        pie = 0 if self.fila_aceptar.isHidden() else self.fila_aceptar.sizeHint().height()   # ✕ y Aceptar, fuera del scroll
        borde = self.height() - self.contentsRect().height()          # el marco del tema: sin él, el pie pisa 2 px
        fijo = cab.height() + pie + borde
        libre = None if self._disponible is None else max(80, self._disponible - fijo)
        self._juntar_filas(False)
        if libre is not None and self.cuerpo.sizeHint().height() > libre:
            self._juntar_filas(True)                            # B-1026: si falta poco, así entra sin barra
            if self.cuerpo.sizeHint().height() > libre:
                self._juntar_filas(False)                       # ni así: las filas de siempre y barra
        natural = self.cuerpo.sizeHint()
        tope = natural.height() if libre is None else libre
        alto_cuerpo = 0 if plegado else min(natural.height(), tope)
        barra = not plegado and alto_cuerpo < natural.height()
        self.desplazador.setMinimumHeight(alto_cuerpo)
        ancho = max(cab.width(), max(natural.width(), self.cuerpo.minimumWidth()) + (self.desplazador.verticalScrollBar().sizeHint().width() if barra else 0))
        alto = max(fijo + alto_cuerpo, self._tam_usuario[1])
        if self._disponible is not None:
            alto = min(alto, self._disponible)
        self.resize(max(ancho, self._tam_usuario[0]), alto)

    def _reubicar(self):
        self.ajustar()
        area = self.parentWidget()
        if area is not None and hasattr(area, "reubicar"):
            area.reubicar()

    def _plegar(self):
        self._tam_usuario[1] = 0
        self.desplazador.setVisible(not self.desplazador.isVisibleTo(self))
        self.b_plegar.setText("–" if self.desplazador.isVisibleTo(self) else "+")
        self._reubicar()

    def _poblar_fuentes(self, actual):
        """Llena la lista según el filtro; la fuente en uso queda en la lista aunque el filtro la excluya."""
        nombres = familias_filtradas(self.filtro.currentData())
        if actual and actual not in nombres:
            nombres = [actual] + nombres
        self.fuente.blockSignals(True)
        self.fuente.clear()
        self.fuente.addItems(nombres)
        for i, nombre in enumerate(nombres):          # cada nombre se ve con su propia tipografía
            self.fuente.setItemData(i, QFont(nombre), Qt.FontRole)
        self.fuente.setCurrentIndex(max(0, self.fuente.findText(actual)))
        if self.fuente.completer() is not None:
            self.fuente.completer().deleteLater()
        comp = QCompleter(nombres, self.fuente)
        comp.setCaseSensitivity(Qt.CaseInsensitive)
        comp.setFilterMode(Qt.MatchContains)
        comp.activated.connect(lambda t: self.fuente.setCurrentIndex(max(0, self.fuente.findText(t))))
        self.fuente.setCompleter(comp)
        self.fuente.blockSignals(False)

    def _fuente_elegida(self, indice):
        if indice >= 0:
            self.cambio.emit("fuente", self.fuente.itemText(indice))
            self._emitir_espaciado()

    def _boton_voltear(self, texto, clave, ayuda):
        b = QToolButton(text=texto)
        b.setCheckable(True)
        b.setToolTip(ayuda)
        b.toggled.connect(lambda x: self.cambio.emit(clave, bool(x)))
        return b

    def _estilo_elegido(self, _i):
        negrita, cursiva = _ESTILO_BC[self.estilo.currentData()]
        self.cambio.emit("negrita", negrita)
        self.cambio.emit("cursiva", cursiva)
        self._emitir_espaciado()

    def mostrar_valores(self, altura, interletraje, interlineado, par, hay_par=True):
        """Con un texto abierto: los valores de su barra y el kerning en el cursor (sin emitir cambios). Sin par
        (cursor al inicio) el campo queda en gris, B-701 / regla 16."""
        for sp, valor in ((self.altura, altura), (self.interletraje, 100 * float(interletraje) / max(self._espaciado_cien(altura), 1e-9)),
                          (self.interlineado, interlineado), (self.par, par)):
            sp.blockSignals(True)
            sp.setValue(float(valor))
            sp.blockSignals(False)
        self.par.setEnabled(bool(hay_par))
        self.par.setToolTip(self._AYUDA_PAR if hay_par else "No disponible: ponete entre dos letras.")
        self.ajustar()                                  # B-1039: el tamaño llegó sin señal: el campo se vuelve a medir

    def ligar_contenido(self, campo):
        """B-665: con el cuadro de texto abierto, «Contenido» muestra lo que se escribe en el visor y escribir acá
        lo cambia allá (el campo Text del diálogo de Fusion). Al cerrarse el cuadro, el campo se suelta."""
        self._contenido = campo
        self.fila_aceptar.show()
        self.valor_parametro_texto.setEnabled(True)
        self._copiar_contenido(campo.text())
        campo.textChanged.connect(self._copiar_contenido)
        campo.destroyed.connect(lambda *_: self._soltar_contenido(campo))
        QTimer.singleShot(0, self, self._reubicar)      # B-1026: aparecen el pie y la fila del parámetro: otro alto

    def _copiar_contenido(self, texto):
        if self.valor_parametro_texto.text() != texto:      # igual: no mover el cursor de quien escribe acá
            self.valor_parametro_texto.setText(texto)

    def _soltar_contenido(self, campo):
        if self._contenido is campo:     # el cuadro viejo se borra tarde (deleteLater): no soltar el nuevo
            self._contenido = None
            self.fila_aceptar.hide()
            self.valor_parametro_texto.setEnabled(self._con_parametro)
            QTimer.singleShot(0, self, self._reubicar)

    def _pivote_segun_marco(self):
        con = self.con_marco.isChecked()
        self.pivote.setEnabled(con)
        self.pivote.setToolTip("Punto fijo al cambiar el ángulo del texto." if con
                               else "No disponible: el texto no tiene marco (tildá «Con marco»).")
        if not con:
            self.pivote.setCurrentIndex(0)

    def _widgets(self):
        return (self.filtro, self.fuente, self.estilo, self.b_kerning, self.b_voltear_h, self.b_voltear_v, self.subrayado, self.tachado, self.grosor,
                self.base, self.inclinacion, self.escala_h, self.escala_v, self.capitalizacion, self.sin_division,
                self.alineacion, self.ancla_v, self.camino_colocacion, self.camino_lado, self.camino_desfase, self.camino_ajustar, self.altura,
                self.interletraje, self.interlineado, self.par, self.pivote, self.con_marco, self.valor_parametro_texto)

    def cargar(self, o):
        """Muestra las opciones `o` (las del Lienzo) sin emitir cambios."""
        widgets = self._widgets()
        for w in widgets:
            w.blockSignals(True)
        try:
            self.pivote.setCurrentIndex(max(0, self.pivote.findData(o.get("pivote_texto"))))
            self.con_marco.setChecked(bool(o.get("marco_texto")))
            self.con_marco.setEnabled(not o.get("marco_fijo"))
            self.con_marco.setText("Marco agregado" if o.get("marco_fijo") else "Con marco")
            self.con_marco.setToolTip("El texto ya tiene marco. Esta opción lo agrega, no lo quita."
                                      if o.get("marco_fijo") else "Agrega un marco alrededor del texto.")
            self._pivote_segun_marco()
            self.parametro_texto.setText(o.get("parametro_texto") or "Sin parámetro ligado")
            self.valor_parametro_texto.setText(self._contenido.text() if self._contenido is not None
                                               else o.get("valor_parametro_texto", "").replace("\n", "\\n"))
            self.valor_parametro_texto.setEnabled(bool(o.get("parametro_texto")) or self._contenido is not None)
            self._con_parametro = bool(o.get("parametro_texto"))
            self._poblar_fuentes(o.get("fuente", "Arial"))
            clave = {v: k for k, v in _ESTILO_BC.items()}[(bool(o.get("negrita")), bool(o.get("cursiva")))]
            self.estilo.setCurrentIndex(max(0, self.estilo.findData(clave)))
            self.b_kerning.setChecked(bool(o.get("kerning", True)))
            self.b_voltear_h.setChecked(bool(o.get("voltear_h")))
            self.b_voltear_v.setChecked(bool(o.get("voltear_v")))
            for cb, clave, defecto in ((self.subrayado, "subrayado", "ninguno"), (self.tachado, "tachado", "ninguno"),
                                       (self.capitalizacion, "capitalizacion", "ninguno"),
                                       (self.alineacion, "alineacion", "izq"), (self.ancla_v, "ancla_v", "base"),
                                       (self.camino_colocacion, "camino_colocacion", "arriba"),
                                       (self.camino_lado, "camino_lado", "izq")):
                cb.setCurrentIndex(max(0, cb.findData(o.get(clave, defecto))))
            self.camino_ajustar.setChecked(bool(o.get("camino_ajustar")))
            for sp, clave, defecto in ((self.grosor, "grosor_decoracion", 0.0), (self.base, "desfase_base", 0.0),
                                       (self.camino_desfase, "camino_desfase", 0.0),
                                       (self.inclinacion, "inclinacion", 0.0), (self.escala_h, "escala_h", 100.0),
                                       (self.angulo, "angulo_texto", 0.0),
                                       (self.escala_v, "escala_v", 100.0), (self.altura, "altura_texto", 5.0),
                                       (self.interlineado, "interlineado", 1.0)):
                sp.setValue(float(o.get(clave, defecto)))
            self.interletraje.setValue(100 * float(o.get("espaciado", 0.0)) / max(self._espaciado_cien(self.altura.value()), 1e-9))
            self.par.setValue(0.0)
            self.par.setEnabled(False)               # el kerning de un par se ajusta con un texto abierto
            self.par.setToolTip(self._AYUDA_PAR)
            self.sin_division.setChecked(bool(o.get("sin_division")))
        finally:
            for w in widgets:
                w.blockSignals(False)
        self.ajustar()                                  # B-1039: idem


class _PanelPerezoso:
    """B-411: lo que ve el control de Patrón o de Transformar como su panel: el real se arma recién al usarlo."""

    def __init__(self, modo, nombre):
        self._modo, self._nombre = modo, nombre

    def __getattr__(self, clave):
        return getattr(self._modo._panel(self._nombre), clave)


def _panel_perezoso(nombre):
    """Propiedad de ModoBoceto: el panel se arma al pedirlo la primera vez (si hay boceto abierto)."""
    def leer(self):
        return self._panel(nombre) if self.activo else None

    def poner(self, panel):
        if panel is None:
            self._paneles.pop(nombre, None)
        else:
            self._paneles[nombre] = panel
    return property(leer, poner)


class ModoBoceto(QObject):
    terminado = Signal(object, object)       # boceto editado, datos de contexto (dict)
    # B-411: entrar al boceto armaba cuatro paneles que casi nunca se usan (~150 ms en la VPS, más en Windows)
    caracter = _panel_perezoso("caracter")
    simetria = _panel_perezoso("simetria")
    patron = _panel_perezoso("patron")
    transformar = _panel_perezoso("transformar")

    def __init__(self, ventana):
        super().__init__(ventana)
        self.v = ventana
        self._paneles = {}
        self.lienzo = None
        self.interaccion3d = None
        self._entrada = self._prestada = None      # B-2002: herramienta recién puesta / puesta por «Boceto 3D»
        self.paleta = None
        self.tarjeta = None
        self.datos = None
        self.plano = None
        self.boceto = None
        self._mapa, self._caja_hoja, self._aviso_fuera = None, None, False      # P-76: boceto sobre una cara curva
        self._espera_aviso = None          # H79: (documento, oyente) hasta que el boceto terminado entra
        self._doc_unidad = self._unidad = None      # B-1688: el documento del boceto abierto y la unidad de sus cajas
        self._t_perfiles = QTimer(self, singleShot=True, interval=60)
        self._t_perfiles.timeout.connect(self._actualizar_perfiles)
        self._marca_historial = (0, 0)      # SDK 1.14: «boceto_cambiado» sale una vez por cambio, no por movimiento
        self._t_aviso = QTimer(self, singleShot=True, interval=150)
        self._t_aviso.timeout.connect(self._avisar_cambio)
        self._t_relleno = QTimer(self, interval=30)      # B-881: sondea el relleno pedido al proceso aparte
        self._t_relleno.timeout.connect(self._recibir_relleno)
        self._relleno, self._relleno_de, self._relleno_local = None, None, False
        self._cambios, self._costo_relleno = 0, 0.0
        self._tapadas = []          # acciones de la ventana con el mismo atajo que una del boceto (p. ej. M)
        self.acciones = {}
        self._grises = {}           # P-588: acción en gris por el Boceto 3D → su globo de siempre
        self.grupo = QActionGroup(self)
        for clave, texto, herramienta, atajo, ico in ACCIONES_BOCETO:
            a = QAction(icono(ico), texto, ventana, checkable=herramienta != "proyectar_eje")
            a.setProperty("clave", clave)
            a.setProperty("titulo", texto)
            a.setProperty("atajo_defecto", atajo or "")          # P-187: el ⋮ de la cinta (anclar, cambiar teclas)
            ayuda = ayuda_de(herramienta) or DETALLE_RESTRICCION.get(herramienta) or AYUDA_RESTRICCION.get(herramienta, "")
            visible = (atajo or "").replace("Shift", "Mayúsculas")
            a.setToolTip(f"<b>{texto}</b><br>{ayuda}" + (f"<br>{visible}" if atajo else ""))
            a.setProperty("ayuda", ayuda)
            if atajo:
                a.setShortcut(QKeySequence(atajo))
                a.setText(f"{texto}\t{visible}")
            a.triggered.connect(lambda _=False, h=herramienta: self.herramienta(h))
            a.setEnabled(False)
            self.grupo.addAction(a)
            ventana.addAction(a)
            self.acciones[clave] = a
        for clave, texto, atajo, ico, funcion, ayuda in (
                ("sk_terminar", "Terminar boceto", None, "terminar", self.terminar,
                 "Sale del boceto y guarda los cambios en el timeline."),
                ("sk_construccion", "Normal / construcción", "X", "rectangulo_centro", self._construccion,
                 "Alterna la geometría seleccionada entre normal y construcción."),
                ("sk_eje", "Normal / línea central", None, "simetria_boceto", self._eje,
                 "Alterna la geometría seleccionada entre normal y línea central (eje)."),
                ("sk_autorestringir", "Restringir automáticamente", None, "r_autorestringir", self._autorestringir,
                 "Detecta coincidencias, concentricidad, horizontales, verticales, paralelas, "
                 "perpendiculares, tangencias, igualdades, puntos medios y simetrías, y agrega las cotas que faltan. "
                 "Muestra varios resultados para elegir."),
                ("sk_autorestringir_referencia", "Restricciones automáticas desde referencia", None, "r_autorestringir",
                 self._autorestringir_desde_referencia,
                 "Elegí primero el punto de partida con un clic en el dibujo: las medidas se toman desde ahí."),
                ("sk_terminar_auto", "Terminar y restringir", None, "terminar", self.terminar_con_autorestringir,
                 "Restringe el boceto automáticamente y lo termina. Si no se puede "
                 "(vacío o con más de 250 cosas dibujadas), lo termina igual."),
                ("sk_conflictos", "Qué choca", "F5", "boceto_conflicto", self._conflictos,
                 "Nombra las restricciones y cotas que chocan (quedan en rojo): quitando una se "
                 "resuelve. Sin conflicto, dice cuáles sobran (no fijan nada nuevo) y las deja elegidas."),
                ("sk_limpiar", "Limpiar geometría", None, "limpiar_malla", lambda: self._en_lienzo("limpiar_geometria"),
                 AYUDA_LIMPIAR.format("0.01 mm")),
                ("sk_soltar_desfase", "Soltar desfase", None, "desfase", lambda: self._en_lienzo("soltar_desfase"),
                 "Suelta la asociación del desfase de lo seleccionado: la copia deja de seguir a la original."),
                ("sk_editar_patron", "Editar patrón", None, "patron_rectangular",
                 lambda: self._en_lienzo("editar_patron"),
                 "Edita el patrón de lo seleccionado (también: doble clic en su glifo): cantidades, distancias, "
                 "direcciones y copias suprimidas."),
                ("sk_romper_vinculo", "Romper vínculo", None, "proyectar", lambda: self._en_lienzo("romper_vinculo"),
                 "Rompe el vínculo de la geometría proyectada seleccionada: queda como geometría normal, editable, "
                 "y no sigue más al modelo."),
                ("sk_proyecciones_perdidas", "Administrar proyecciones perdidas", None, "proyectar",
                 lambda: self._en_lienzo("administrar_perdidas"),
                 "Proyecciones que ya no coinciden con el modelo: re-vincular, romper vínculo o borrar.")):
            a = QAction(icono(ico), texto, ventana)
            a.setProperty("clave", clave)
            a.setProperty("titulo", texto)
            a.setProperty("atajo_defecto", atajo or "")
            a.setToolTip(f"<b>{texto}</b><br>{ayuda}")
            a.setProperty("ayuda", ayuda)
            if atajo:
                a.setShortcut(QKeySequence(atajo))
                a.setText(f"{texto}\t{atajo}")
            a.triggered.connect(funcion)
            a.setEnabled(False)
            ventana.addAction(a)
            self.acciones[clave] = a
        boceto_plugins.sincronizar(self)      # las herramientas de boceto que agregan los plugins

    @property
    def activo(self):
        return self.lienzo is not None

    # ------------------------------------------------------------ entrar / salir
    def iniciar(self, boceto, plano, datos, mirar=True):
        v = self.v
        self._olvidar_aviso()          # H79: se siguió editando (o volvió por un rechazo): el de antes ya no va
        self.boceto, self.plano, self.datos = boceto.copia(), plano, datos
        area, visor = v.area, v.visor
        area.set_vistas_multiples(False)
        # evaluar se busca en el documento en cada uso: "Cambiar parámetros" puede reemplazar la tabla
        self.lienzo = Lienzo(self.boceto, lambda *a: v.doc.parametros.evaluar(*a), area, visor=visor, plano=plano)
        self.lienzo.ajustes_inf = ajustes_inferencia(v.prefs)
        self.lienzo.estado_referencias = v._estado_visible      # al reeditar un boceto, lo que se ve y se elige es su paso
        self.lienzo.valores_parametros = lambda: v.doc.parametros.valores()
        self.lienzo.cierra_circulo = lambda b: v.doc.cierra_circulo(b, self.lienzo.op_boceto)
        self.lienzo.nombres_parametros = lambda: nombres_sugeridos(v.doc.parametros)
        self.lienzo.parametro = lambda n: v.doc.parametros.obtener(n) if n in v.doc.parametros else None
        self.lienzo.editar_parametro_texto = self._editar_parametro_texto
        self.lienzo.atajos_propios = lambda: [a.shortcut() for a in self.acciones.values() if not a.shortcut().isEmpty()]
        self.lienzo.perdidas = list(getattr((datos or {}).get("op"), "perdidas", []))
        self.lienzo.op_boceto = getattr((datos or {}).get("op"), "id", None)
        self.lienzo.mensaje.connect(lambda t: v.mensaje(t, 7000))
        self.lienzo.aviso_suave.connect(lambda t: v.mensaje_suave(t, 7000))
        self.lienzo.cambio.connect(self._cambio)
        self.lienzo.seleccion_cambiada.connect(lambda: navegador_boceto.seleccion_editor(self.v))
        self.lienzo.seleccion_cambiada.connect(self._gris_en_3d)
        self.lienzo.herramienta_cambiada.connect(self._sincronizar_herramienta)
        self.lienzo.opcion_movida.connect(self._opcion_movida)
        self.lienzo.texto_en_edicion.connect(self._opciones_de_texto)
        self.lienzo.info.connect(v.info_seleccion)               # "1 línea de boceto | Longitud: …"
        self.lienzo.aviso.connect(lambda t: v.aviso_flotante(t))
        self.lienzo.conflictos_nombrados.connect(lambda lista, entera: v.aviso_flotante(lista, "advertencia", entera))
        self.paleta = PaletaBoceto(area)
        self.paleta.terminar.connect(self.terminar)
        self.paleta.mirar_a.connect(lambda: visor.animar_vista(lambda: visor.mirar_a_plano(self.plano)))
        self.paleta.opcion.connect(self._opcion)
        self.paleta.construccion.connect(self._construccion)
        self.paleta.eje.connect(self._eje)
        self.paleta.dibujar3d.connect(self._dibujar3d)
        self.paleta.largo3d.evaluar = self.lienzo.evaluar       # H25: unidades, coma decimal y parámetros
        self.paleta.buscar_sub.connect(self._buscar_subrestringidos)
        self.paleta.calcular.connect(self._calcular_boceto)
        self.paleta.resaltar.connect(lambda i: self.lienzo.resaltar([i]))
        self.paleta.borrar_sub.connect(self._borrar_subrestringida)
        area.barra_boceto = BarraBoceto(self.acciones, TIPOS_POR_FAMILIA, v.prefs, area)     # B-2340
        self._sobrante = None                   # lo elegido antes de tomar la herramienta (barra de abajo)
        self.lienzo.seleccion_cambiada.connect(self._contexto_barra)
        self.tarjeta = TarjetaHerramienta(area)
        self.tarjeta.prefs = v.prefs
        self.tarjeta.lienzo = self.lienzo     # opciones de la herramienta activa; en Proyectar, también su selección
        self.tarjeta.herramienta.connect(self.herramienta)
        self.tarjeta.lados.connect(lambda n: self.lienzo.cambiar_lados(n))
        self.tarjeta.opcion_cota.connect(lambda o: setattr(self.lienzo, "opcion_cota", o))
        self.tarjeta.ajuste.connect(self._ajuste)
        self.tarjeta.quitar.connect(self.lienzo.quitar_proyeccion)
        self.tarjeta.aceptado.connect(self.lienzo.aceptar_proyeccion)
        self.tarjeta.cancelado.connect(self.lienzo.cancelar_proyeccion)
        self.lienzo.proyeccion_estado.connect(self.tarjeta.mostrar)
        self.tarjeta.hide()
        from .triada3d import Interaccion3D
        self.interaccion3d = Interaccion3D(self)        # tríada y ratón del Boceto 3D (filtra eventos del lienzo)
        self.lienzo.installEventFilter(self.interaccion3d)
        self.paleta.h3d.currentIndexChanged.connect(self._elegir_en_paleta_3d)
        self.lienzo.figura_3d = lambda: self.interaccion3d.activo and bool(self.interaccion3d.picks)
        self.lienzo.en_3d = lambda i=self.interaccion3d: i.activo
        v.installEventFilter(self.lienzo)          # H9: letras con el foco fuera del lienzo (ver `Lienzo.eventFilter`)
        v.entrada_plugins.vigilar(self.lienzo)          # después: Qt lo llama antes que a la tríada
        self.paleta.b_triada.clicked.connect(self.interaccion3d.reiniciar)
        self.paleta.checks["boceto3d"].setChecked(any(self.boceto.geo3d.values()))
        lz = self.lienzo
        lz.texto_valores.connect(lambda *a: self._panel("caracter").mostrar_valores(*a))
        lz.simetria_estado.connect(lambda e: self._panel("simetria").mostrar(e))
        lz.patron.panel = _PanelPerezoso(self, "patron")
        lz.transformar.panel = _PanelPerezoso(self, "transformar")
        self.objetos, self._objetos_suspendido = None, False
        lz.objetos.armar_panel = self._armar_objetos         # B-411: armarlo al entrar costaba 35-75 ms
        area.set_capa_boceto(self.lienzo, self.paleta, self.tarjeta)
        # P-195/B-778: dentro del boceto solo los Comentarios arrancan plegados; el Navegador queda con su árbol, como Fusion
        self._plegados_fijos = [w for w in (getattr(self.v, "comentarios", None),)
                                if w is not None and w.plegar_por_ventana(True)]
        visor.paso_boceto = None
        visor.set_plano_boceto(plano, self._opciones_visor())
        self._armar_envuelto()
        if mirar:
            visor.animar_vista(lambda: visor.mirar_a_plano(plano))
            if self.boceto.curvas:
                self.lienzo.encuadrar()
        for a in self.acciones.values():
            a.setEnabled(True)
        self._tapar_atajos()
        v.cinta.mostrar_contextual("BOCETO")
        self.lienzo.show()
        self.paleta.show()
        area.reubicar()
        self.lienzo.setFocus()
        self.herramienta("seleccionar")
        self._doc_unidad, self._unidad = v.doc, formato.unidad_longitud()
        v.doc.suscribir(self._al_cambiar_unidad)         # la ventana ya está suscrita: `formato` llega puesto
        self._unidad_en_ayudas()
        self._t_perfiles.start(60)      # FL-21: el primer relleno sin la espera que dejó el arrastre del boceto anterior
        self._cambio()
        self._marca_historial = self._marca()
        self._avisar_plugins("boceto_abierto")
        if self.lienzo.perdidas:
            v.mensaje(f"Proyecciones perdidas: {len(self.lienzo.perdidas)}. Mirá Administrar perdidas.", 9000)

    def _panel(self, nombre):
        """Devuelve el panel `nombre` («caracter», «simetria», «patron» o «transformar»); lo arma la primera vez."""
        panel = self._paneles.get(nombre)
        if panel is None and self.activo:
            panel = self._paneles[nombre] = getattr(self, "_armar_" + nombre)(self.v.area)
            panel.hide()
            self.v.area.agregar_lateral(panel)
            if nombre != "caracter":
                self.v.area.de_comando.append(panel)       # P-194: con él abierto la paleta se compacta
        return panel

    def _armar_caracter(self, area):            # fuente, decoraciones y transformación del texto
        panel = PanelCaracter(area)
        panel.cambio.connect(self._ajuste)
        panel.aceptado.connect(lambda: self.lienzo.entrada is not None and self.lienzo.entrada.aceptado.emit(
            [c.text().strip() for c in self.lienzo.entrada.campos]))
        panel.cancelado.connect(lambda: self.lienzo.entrada is not None and self.lienzo.cancelar())
        def limite(cual, mm):
            visible = f"{formato.longitud(mm):,.6g}".replace(",", ".")          # «10.000», como siempre
            self.v.mensaje(f"Tamaño: {cual} {visible} {formato.sufijo()}.", 5000)
        panel.altura.excedido.connect(lambda m: limite("máximo", m))
        panel.altura.insuficiente.connect(lambda m: limite("mínimo", m))
        return panel

    def _armar_simetria(self, area):            # Objetos, Eje de simetría, Vista previa, Aceptar y Cancelar
        lz, panel = self.lienzo, PanelSimetria(area)
        panel.campo.connect(lz.elegir_campo_simetria)
        panel.limpiar.connect(lz.limpiar_campo_simetria)
        panel.previa.connect(lz.set_previa_simetria)
        panel.aceptado.connect(lz.aceptar_simetria)
        panel.cancelado.connect(lz.cancelar_simetria)
        return panel

    def _armar_patron(self, area):              # Objetos, dirección o centro, cantidades, Vista previa, Aceptar y Cancelar
        control, panel = self.lienzo.patron, PanelPatron(area)
        panel.usar_medidas(self.lienzo.evaluar)
        panel.usar_preferencias(self.v.prefs)
        panel.campo.connect(control.elegir_campo)
        panel.limpiar.connect(control.limpiar_campo)
        panel.cambio.connect(control.recibir)
        panel.invertir.connect(control.invertir)
        panel.previa.connect(control.set_previa)
        panel.aceptado.connect(control.aceptar)
        panel.cancelado.connect(control.cancelar)
        return panel

    def _armar_transformar(self, area):         # Escala y Mover/copiar: Objetos, Punto base, valores, Vista previa
        control, panel = self.lienzo.transformar, PanelTransformar(area)
        panel.usar_medidas(self.lienzo.evaluar)
        panel.usar_preferencias(self.v.prefs)
        panel.campo.connect(control.elegir_campo)
        panel.limpiar.connect(control.limpiar_campo)
        panel.cambio.connect(control.recibir)
        panel.previa.connect(control.set_previa)
        panel.aceptado.connect(control.aceptar)
        panel.cancelado.connect(control.cancelar)
        return panel

    def _avisar_cuando_entre(self, doc, previo, curvas):
        """H79: el aviso sale cuando el boceto terminado llega al documento, con los perfiles que dejó ese recálculo (puede
        ir en otro proceso y llegar después: acá no se detecta nada). Una sola vez, y no si para entonces ya se siguió con
        otra cosa: otro boceto (ver `iniciar`), un comando abierto, o el rechazo que vuelve al editor."""
        def al_cambiar():
            br = doc.estado_final.bocetos.get(previo.op_id)
            if br is None or set(br.boceto.curvas) != curvas:
                return                                                 # todavía no entró
            self._olvidar_aviso()
            if self.v.panel is None and (aviso := aviso_contorno_fuera(doc.operaciones, previo, br)):
                self.v.aviso_flotante(aviso, "info")
        self._olvidar_aviso()
        doc.suscribir(al_cambiar)
        self._espera_aviso = (doc, al_cambiar)

    def _olvidar_aviso(self):
        if self._espera_aviso is not None:
            doc, oyente = self._espera_aviso
            self._espera_aviso = None
            doc.desuscribir(oyente)

    def terminar(self):
        """Guarda el boceto y cierra el editor. False si el editor queda abierto (el usuario no quiso, o H1: el
        documento lo rechazó; el motivo queda en `rechazo`)."""
        if not self.activo:
            return True
        self.rechazo = ""
        self.lienzo.confirmar_texto_pendiente()      # el texto que se está escribiendo entra en el boceto
        r = self.lienzo.resultado
        if r is not None and not r.ok:
            resp = QMessageBox.question(self.v, NOMBRE_APP, "El boceto tiene restricciones en conflicto. "
                                        "¿Terminar igual?")
            if resp != QMessageBox.Yes:
                return False
        nota = self.lienzo.descartar_proyeccion()    # Terminar boceto no es Aceptar Proyectar
        self._avisar_cambio()
        boceto, datos, entidades = self.boceto, self.datos, contar_entidades(self.boceto)
        op, doc = (datos or {}).get("op"), self.v.doc    # H79: el boceto de antes de esta edición
        previo = None if op is None else doc.estado_final.bocetos.get(op.id)
        if previo is not None and set(boceto.curvas) - set(previo.boceto.curvas):
            self._avisar_cuando_entre(doc, previo, set(boceto.curvas))    # antes de emitir: puede entrar al instante
        self.reabrir = self._para_reabrir()
        self._limpiar()
        self.terminado.emit(boceto, datos)
        if self.activo:          # H1: el documento lo rechazó y el editor volvió
            return False
        self._avisar_plugins("boceto_cerrado", resultado="aceptado")
        _ru.activo and _ru.activo.emitir("boceto_cerrado", {"resultado": "aceptado", "entidades": entidades})
        if nota:
            self.v.mensaje(nota, 7000)
        return True

    def _para_reabrir(self):
        """H1: cómo volver al editor, con su Deshacer, si el documento rechaza el boceto."""
        v, doc, lz, indice = self.v, self.v.doc, self.lienzo, self.v._indice_boceto
        foto, plano, datos = self.boceto.copia(), self.plano, self.datos
        historial, rehacer = list(lz.historial), list(lz.pila_rehacer)

        def reabrir():
            if v.doc is not doc or not v.isVisible() or self.activo:       # otro documento o la ventana cerrándose
                return False
            if v.panel is not None:          # un comando abierto mientras se calculaba aparte
                v.panel.cancelar()
            v._iniciar_boceto(foto, plano, datos, indice, mirar=False)
            self.lienzo.historial, self.lienzo.pila_rehacer = historial, rehacer
            self._marca_historial = self._marca()
            return True
        return reabrir

    def terminar_con_autorestringir(self):
        """Finish with AutoConstrain: restringe y termina. Si AutoConstrain no corre (boceto vacío o con más de
        TOPE_TERMINAR_AUTO entidades, o sin nada que agregar) el boceto termina igual. Devuelve (terminó, agregado)."""
        if not self.activo:
            return True, []
        lz = self.lienzo
        lz.confirmar_texto_pendiente()
        n = contar_entidades(lz.b)
        agregado = []
        if 0 < n <= TOPE_TERMINAR_AUTO:
            agregado = lz.auto_restringir()
        else:
            lz.mensaje.emit("Terminar y restringir: "
                            + ("el boceto está vacío" if n == 0 else f"el boceto tiene {n} cosas (el tope es "
                                                                     f"{TOPE_TERMINAR_AUTO})") + "; se termina sin restringir.")
        return self.terminar(), agregado

    def cancelar(self):
        """Sale del boceto SIN guardar (al cambiar de documento)."""
        if self.activo:
            _ru.activo and _ru.activo.emitir("boceto_cerrado", {"resultado": "cancelado",
                                                                "entidades": contar_entidades(self.boceto)})
            self._avisar_plugins("boceto_cerrado", resultado="cancelado")
            self._limpiar()
            self.v._indice_boceto = None
            self.v._refrescar_visibilidad()
            self.v._actualizar_sugerencias()

    def set_forzar(self, valor):
        if self.activo:
            self.lienzo.ajustar_grilla = valor
            ch = self.paleta.checks["forzar"]
            ch.blockSignals(True)
            ch.setChecked(valor)
            ch.blockSignals(False)

    def _tapar_atajos(self):
        """Dentro del boceto, sus atajos (M = Mover del boceto…) no deben chocar con los de la ventana
        (M = Mover/copiar 3D): con dos acciones habilitadas y el mismo atajo, Qt lo vuelve ambiguo y no
        hace nada. Se deshabilitan las de la ventana mientras dure el boceto."""
        propias = set(self.acciones.values())
        atajos = {a.shortcut().toString() for a in propias if not a.shortcut().isEmpty()}
        self._tapadas = [a for a in self.v.acciones.values()
                         if a not in propias and a.isEnabled() and not a.shortcut().isEmpty()
                         and a.shortcut().toString() in atajos]
        for a in self._tapadas:
            a.setEnabled(False)

    def _armar_objetos(self):
        from .objetos_vectoriales import PanelObjetos
        self.objetos = PanelObjetos(self.lienzo.objetos, self.v.area)
        self.objetos._suspendido = self._objetos_suspendido
        self.v.area.agregar_lateral(self.objetos)

    def suspender_objetos(self, activo):
        """Un diálogo de importación ocupa el contexto de Objetos hasta aceptar o cancelar (también si el panel no se armó)."""
        self._objetos_suspendido = activo
        if self.objetos is not None:
            self.objetos.set_suspendido(activo)

    def _avisar_plugins(self, evento, **detalle):
        op = (self.datos or {}).get("op")
        sdk.emitir(evento, self.v.doc, {"boceto": getattr(op, "id", None), **detalle})

    def _unidad_en_ayudas(self):
        """B-1688: la ayuda de «Limpiar» dice el hueco en la unidad del documento."""
        a = self.acciones["sk_limpiar"]
        antes, ahora = a.property("ayuda"), AYUDA_LIMPIAR.format(f"{formato.longitud(0.01):.2g} {formato.sufijo()}")
        a.setProperty("ayuda", ahora)
        a.setToolTip(a.toolTip().replace(antes, ahora))

    def _al_cambiar_unidad(self):
        """B-1688: las cajas ya armadas pasan a la unidad que se acaba de elegir."""
        if not self.activo or formato.unidad_longitud() == self._unidad:
            return
        self._unidad = formato.unidad_longitud()
        self.paleta.poner_unidad()
        self._unidad_en_ayudas()
        for panel in (self.tarjeta, *self._paneles.values()):
            for caja in panel.findChildren(QDoubleSpinBox):
                if isinstance(caja, NumeroLargo):
                    caja.refrescar_unidad()
        if "caracter" in self._paneles:
            self._paneles["caracter"].ajustar()          # otro texto, otro ancho de la caja de «Tamaño»

    def _marca(self):
        h = self.lienzo.historial
        return len(h), id(h[-1]) if h else 0

    def _avisar_cambio(self):
        if not self.activo:
            return
        if self.lienzo._arrastre is not None:       # a mitad de un arrastre: se avisa al soltar
            self._t_aviso.start()
            return
        if (marca := self._marca()) != self._marca_historial:
            self._marca_historial = marca
            self._avisar_plugins("boceto_cambiado")

    def _limpiar(self):
        if self._doc_unidad is not None:
            self._doc_unidad.desuscribir(self._al_cambiar_unidad)
            self._doc_unidad = None
        self._t_aviso.stop()
        self._t_relleno.stop()
        if self._relleno is not None:       # B-881: lo que el proceso aparte traiga ya no se muestra
            self._relleno.cancelar()
            self._relleno = None
        self.lienzo._cerrar_entrada()
        self.v.area.set_capa_boceto(None, None)
        if self.v.area.barra_boceto is not None:
            self.v.area.barra_boceto.quitar()
            self.v.area.barra_boceto = None
        for w in getattr(self, "_plegados_fijos", []):
            w.plegar_por_ventana(False)
        self._plegados_fijos = []
        for w in (self.lienzo, self.paleta, *self._paneles.values(), self.tarjeta, self.objetos):
            if w is None:
                continue
            w.hide()
            w.deleteLater()
        self.lienzo = self.paleta = self.tarjeta = None
        self._paneles.clear()
        self.objetos = None
        self.v.visor.set_capa("boceto3d", None)
        self.v.visor.set_etiquetas("cotas3d", [])
        self.v.visor.set_capa("envuelto", None)
        self.v.visor.set_capa("hoja_cara", None)
        self._mapa = self._caja_hoja = None
        self.v.visor.set_capa("triada3d", None)
        self.v.visor.set_capa("iso_previa", None)
        self.v.visor.set_capa(CAPA_PROYECCION, None)
        self.interaccion3d = None
        self.v.visor.set_plano_boceto(None)
        self.v.cinta.ocultar_contextual("BOCETO")
        self.v.info_seleccion("")
        while self._grises:
            clave, globo = self._grises.popitem()
            self.acciones[clave].setToolTip(globo)
        for a in self.acciones.values():
            a.setEnabled(False)
            a.setChecked(False)
        for a in self._tapadas:
            a.setEnabled(True)
        self._tapadas = []
        navegador_boceto.refrescar(self.v)   # fuera del boceto el navegador vuelve a su forma normal

    # ------------------------------------------------------------ herramientas y opciones
    def herramienta(self, h, foco=True):
        if not self.activo:
            return
        self._entrada = None
        if h == "proyectar_eje":
            self.lienzo.confirmar_texto_pendiente()
            self.lienzo.proyectar_eje()
        else:
            self._prestada = None
            self.lienzo.set_herramienta(h)
            self._salir_si_no_hay_en_3d(h)
        self._gris_en_3d()                      # P-588: una restricción gasta lo elegido
        if foco:                                # desde la paleta el foco se queda: se sigue con el teclado
            self.lienzo.setFocus()

    def _gris_en_3d(self):
        """P-588: con Boceto 3D, en gris con su motivo las herramientas que ahí no existen. Siguen activas las que actúan
        en el acto sobre lo 2D: «Proyectar eje», una restricción a la que lo elegido le alcance y un comando de plugin
        sin puntos con algo elegido."""
        from .triada3d import EN_3D
        if not self.activo:
            return
        en_3d = self.interaccion3d is not None and self.interaccion3d.activo
        herramientas = [(clave, h) for clave, _texto, h, _atajo, _ico in ACCIONES_BOCETO]
        herramientas += [(f"sk_{h}", h) for h in sdk.BOCETOS if f"sk_{h}" in self.acciones]   # B-2055: plugins
        for clave, h in herramientas:
            a = self.acciones[clave]
            if (en_3d and h not in EN_3D and h != "proyectar_eje"
                    and not (h in RESTRICCIONES_HERRAMIENTA and self.lienzo.entidades_para(h))
                    and not (h in sdk.BOCETOS and sdk.BOCETOS[h].puntos == 0 and self.lienzo.seleccion)):
                self._grises.setdefault(clave, a.toolTip())
                a.setToolTip(f"<b>{a.property('titulo')}</b><br>{deshabilitado.EN_BOCETO_3D}")
                a.setEnabled(False)
            elif clave in self._grises:
                a.setToolTip(self._grises.pop(clave))
                a.setEnabled(True)

    def atajo_en_gris(self, evento):
        """El atajo de algo en gris no queda mudo: dice por qué (lo llama el filtro de teclas del Boceto 3D)."""
        tecla = QKeySequence(evento.keyCombination())
        a = next((self.acciones[k] for k in self._grises if self.acciones[k].shortcut() == tecla), None)
        if a is not None:
            self.v.mensaje(f"⚠ Apagá Boceto 3D para «{a.property('titulo')}».", 7000)
        return a is not None

    def _salir_si_no_hay_en_3d(self, h):
        """B-2002: con el Boceto 3D, una herramienta que ahí no existe avisa y deja «Seleccionar»: no dibuja otra cosa."""
        from .triada3d import EN_3D
        if self.interaccion3d is None or not self.interaccion3d.activo or self.lienzo.herramienta in EN_3D:
            return
        if self._entrada != h:                    # una restricción que actuó en el acto sobre lo elegido: sin aviso
            self.lienzo.herramienta = "seleccionar"
            return
        self.lienzo.set_herramienta("seleccionar")
        accion = self.acciones.get(f"sk_{h}")
        self.v.mensaje(f"⚠ Apagá Boceto 3D para «{accion.property('titulo') if accion else 'eso'}».", 7000)

    def _elegir_en_paleta_3d(self):
        """La lista del Boceto 3D pone su herramienta en el boceto, y con ella queda marcado el botón de la cinta."""
        from .triada3d import A_2D, EN_3D
        h = self.paleta.h3d.currentData()
        if self.interaccion3d.activo and EN_3D.get(self.lienzo.herramienta) != h:
            self.herramienta(A_2D[h], foco=False)

    def _cambiar_modo_3d(self, activo):
        """B-2002: prender o apagar «Boceto 3D» no cambia la herramienta en la mano. Sin ninguna, al prender se toma la de
        la paleta (marcar la casilla y dibujar) y al apagar se suelta."""
        from .triada3d import A_2D
        h = self.lienzo.herramienta
        if not activo:
            if self._prestada == h:
                self.herramienta("seleccionar", foco=False)
            else:
                self._sincronizar_herramienta(h)          # vuelve la tarjeta 2D
            return
        de_la_paleta = A_2D[self.paleta.h3d.currentData()]
        if h == "seleccionar" and de_la_paleta != h:
            self.herramienta(de_la_paleta, foco=False)
            self._prestada = de_la_paleta
        else:
            self.herramienta(h, foco=False)               # la figura 2D a medias se descarta (H23)

    def _sincronizar_herramienta(self, h):
        self._entrada = h
        clave = f"sk_{h}"
        for k, a in self.acciones.items():
            if a.isCheckable():
                a.setChecked(k == clave)
        self._contexto_barra(reubicar=False, tomada=True)   # `_cambio` reubica al final
        if self.paleta is not None:
            self._mostrar_tarjeta(h)
            self._mostrar_caracter(h == "texto")
            for nombre, visible in (("simetria", h == "simetria"),
                                    ("patron", h in ("patron_rectangular", "patron_circular")),
                                    ("transformar", h in ("escala", "mover"))):
                panel = self._panel(nombre) if visible else self._paneles.get(nombre)
                if panel is not None:
                    panel.setVisible(visible)
            self._sincronizar_3d(h)
            self._cambio()                  # B-2088: el renglón de estado depende de la herramienta; reubica

    def _contexto_barra(self, reubicar=True, tomada=False):
        """La barra de abajo sigue lo que se toca: variantes de la herramienta en la mano o las 13 restricciones.
        `tomada`: se acaba de tomar una herramienta; lo que ya estaba elegido no cuenta mientras no cambie (cada
        repintado vuelve a avisar la misma selección)."""
        area = self.v.area
        elegido = list(self.lienzo.seleccion)
        if tomada:
            self._sobrante = elegido
        elif elegido != self._sobrante:
            self._sobrante = None
        if (area.barra_boceto is not None and area.barra_boceto.poner(
                self.lienzo.herramienta, bool(elegido) and elegido != self._sobrante) and reubicar):
            area.reubicar()

    def _sincronizar_3d(self, h):
        """La paleta del Boceto 3D muestra la herramienta del boceto; las tarjetas 2D no valen en 3D."""
        from .triada3d import EN_3D
        if self.interaccion3d is None:
            return
        if self.interaccion3d.activo and h in EN_3D:
            self.tarjeta.hide()
            self._mostrar_caracter(False)
            self.paleta.h3d.setCurrentIndex(self.paleta.h3d.findData(EN_3D[h]))
            if h == "cota":                  # en 3D no hay paso de «ubicarla»
                self.v.mensaje("Cota: línea, 2 puntos o 2 líneas, y valor.")
        self.interaccion3d.cambiar_herramienta()           # la figura a medias se descarta (H23)

    def _opcion_movida(self, clave, valor):
        """Un asa de plugin movió un valor: la tarjeta lo muestra sin volver a avisar."""
        for sp in self.tarjeta.findChildren(QAbstractSpinBox, clave):
            sp.blockSignals(True)
            sp.setValue(valor)
            sp.blockSignals(False)

    def _mostrar_tarjeta(self, h):
        """La tarjeta se ve solo si la herramienta tiene opciones propias; el «Tipo» solo no alcanza (P-192: ya está en la
        cinta, y una segunda tarjeta junto a la Paleta rompe «una tarjeta por tarea»)."""
        self.tarjeta.set_herramienta(h, self.lienzo.lados, self.lienzo.opcion_cota, self.lienzo.opciones)
        self.tarjeta.setVisible(self.tarjeta.form_contexto.rowCount() > (1 if _familia(h) else 0))

    def _rearmar_tarjeta(self):
        if self.activo:
            self._mostrar_tarjeta(self.lienzo.herramienta)
            self.lienzo._emitir_proyeccion()                 # la tarjeta nueva vuelve a listar lo elegido
            self.v.area.reubicar()

    def _mostrar_caracter(self, visible):
        """El panel «Carácter» se ve con la herramienta Texto (o al editar un texto) y arranca con sus opciones."""
        panel = self._panel("caracter") if visible else self._paneles.get("caracter")
        if panel is not None:
            if visible:
                panel.cargar(self.lienzo.opciones)
            panel.setVisible(visible)

    def _opciones_de_texto(self):
        """Doble clic sobre un texto: la paleta muestra sus opciones aunque la herramienta activa sea otra."""
        lz = self.lienzo
        nombre = lz.opciones.get("parametro_texto")
        if nombre and nombre in self.v.doc.parametros:
            valor = self.v.doc.parametros.obtener(nombre).expresion
            lz.opciones["valor_parametro_texto"] = valor
            lz.entrada.campos[0].setText(valor.replace("\n", "\\n"))
        if self.paleta is not None:
            self._mostrar_tarjeta("texto")
            self._mostrar_caracter(True)
            if lz.entrada is not None:
                self.caracter.ligar_contenido(lz.entrada.campos[0])
                pendiente = lz.opciones.get("angulo_texto")      # H82: un texto nuevo nace con el ángulo elegido antes
                if pendiente and (lz._previa_texto or {}).get("existente") is None:
                    lz.entrada.campos[2].setText(formato.numero(pendiente, True))
                try:
                    self.caracter.angulo.blockSignals(True)
                    self.caracter.angulo.setValue(float(lz.entrada.campos[2].text().replace(",", ".")))
                except ValueError:
                    pass
                finally:
                    self.caracter.angulo.blockSignals(False)
            self.v.area.reubicar()

    def _editar_parametro_texto(self, nombre, valor):
        """Cambia el parámetro de un texto. Devuelve cómo deshacerlo y rehacerlo (B-1664), o None si no cambió nada."""
        from .. import api
        from ..restricciones import ErrorBoceto
        doc = self.v.doc
        antes = doc.parametros.obtener(nombre).expresion if nombre in doc.parametros else None
        if antes == valor:
            return None

        # lo que esta sesión deja en Deshacer: al terminar, uno solo (sin `datos` no hay dónde juntarlo)
        pasos = [] if self.datos is None else self.datos.setdefault("pasos_texto", [])

        def poner(expresion):
            r = api.llamar(api.Sesion(doc), "set_parameter", {"name": nombre, "expression": expresion, "keep_errors": True})
            if not r["ok"]:
                raise ErrorBoceto(r.get("mensaje") or r.get("error") or "No se pudo cambiar el texto.")
            pasos.append(doc._deshacer[-1])
        poner(valor)
        self.lienzo.opciones["valor_parametro_texto"] = valor
        marcas = [doc._deshacer[-1], None]      # lo que este cambio deja arriba de Deshacer y de Rehacer

        def mover(atras):
            pila, i = (doc._deshacer, 0) if atras else (doc._rehacer, 1)
            if pila and pila[-1] is marcas[i]:     # sigue arriba: el Deshacer del documento, sin pasos de más
                doc.deshacer() if atras else doc.rehacer()
                marcas[1 - i] = (doc._rehacer if atras else doc._deshacer)[-1]
                if not atras:
                    pasos.append(doc._deshacer[-1])
                return
            try:                                   # hubo otro cambio afuera (Parámetros): solo se repone el texto
                poner(antes if atras else valor)
            except ErrorBoceto as e:
                self.v.mensaje(str(e), 7000)
        return mover

    def _tipo_de_linea(self):
        self.paleta.b_construccion.setChecked(self.lienzo.construccion)
        self.paleta.b_eje.setChecked(self.lienzo.eje)

    def _construccion(self):
        if self.activo:
            self.lienzo.alternar_construccion()
            self._tipo_de_linea()

    def _eje(self):
        if self.activo:
            self.lienzo.alternar_eje()
            self._tipo_de_linea()

    def _autorestringir(self):
        if self.activo:
            self.lienzo.auto_restringir_dialogo()

    def _autorestringir_desde_referencia(self):
        """AutoConstrain From Datum: el clic elige el punto datum y el diálogo abre con los resultados ya
        calculados desde él (Fusion: Restricciones automáticas desde referencia)."""
        if self.activo:
            pid = self.lienzo.elegir_punto_en_lienzo(
                "Desde referencia: clic en el punto de partida (Esc sale).")
            if pid is not None:
                self.lienzo.auto_restringir_dialogo(datum=pid)

    def _conflictos(self):
        if self.activo:
            self.v.area.toast.hide()    # lo pedido de nuevo no deja la lista vieja ni cuenta como otro aviso
            self.lienzo.mostrar_conflictos()

    def _buscar_subrestringidos(self):
        """Find Under-Constrained: la lista de lo que todavía se puede mover (y el estado, que ya está al día)."""
        if self.activo:
            self.paleta.mostrar_subrestringidos(self.lienzo.subrestringidas(), not self.boceto.curvas)

    def _calcular_boceto(self):
        """Compute Sketch: resuelve el boceto de nuevo y actualiza la lista y el estado."""
        if self.activo:
            self.lienzo.resolver()
            self._buscar_subrestringidos()

    def _borrar_subrestringida(self, ident):
        if self.activo:
            self.lienzo.borrar_ids([ident])
            self._buscar_subrestringidos()

    def _en_lienzo(self, metodo):
        if self.activo:
            self._entrada = None
            getattr(self.lienzo, metodo)()
            self._salir_si_no_hay_en_3d(self.lienzo.herramienta)     # «Editar patrón» deja una herramienta 2D

    def _ajuste(self, clave, valor):
        if self.activo:
            if clave == "contenido_texto":
                self.lienzo.escribir_contenido_texto(valor)
                return
            if clave == "valor_parametro_texto":
                from ..restricciones import ErrorBoceto
                nombre = self.lienzo.opciones.get("parametro_texto")
                if not nombre:
                    return
                try:
                    if mover := self._editar_parametro_texto(nombre, valor.replace("\\n", "\n")):
                        self.lienzo.anotar_cambio_de_documento(mover)
                except ErrorBoceto as e:
                    self.v.mensaje(str(e), 7000)
                    previo = self.lienzo.opciones["valor_parametro_texto"].replace("\n", "\\n")
                    self.caracter.valor_parametro_texto.setText(previo)
                    if self.lienzo.entrada is not None and self.lienzo._previa_texto is not None:
                        self.lienzo.entrada.campos[0].setText(previo)    # lo tecleado ya había llegado al cuadro
                    return
                if self.lienzo.entrada is not None and self.lienzo._previa_texto is not None:
                    self.lienzo.entrada.campos[0].setText(valor)
                self.lienzo.update()
            elif clave in ("altura_texto", "espaciado", "interlineado"):
                self.lienzo.aplicar_opcion_texto(clave, valor)       # van también a la barra del texto abierto
            elif clave == "angulo_texto":
                abierto = self.lienzo.entrada is not None and self.lienzo._previa_texto is not None
                if not abierto or self.lienzo._previa_texto.get("existente") is None:
                    self.lienzo.opciones[clave] = valor          # H82: es el del próximo texto nuevo
                if abierto:
                    self.lienzo.entrada.campos[2].setText(formato.numero(valor, True))      # la barra oculta es donde se lee al aceptar
                return
            elif clave == "kerning_par":
                self.lienzo.ajustar_kerning_par(valor)               # entre las dos letras del cursor
                return
            elif clave in ("direccion_desfase", "seleccion_cadena", "match_topology"):
                self.lienzo.cambiar_opcion_desfase(clave, valor)     # con el Desfase abierto se rearma al instante
                self.v.area.reubicar()
                return
            else:
                self.lienzo.opciones[clave] = valor
                if clave.startswith("iso_"):
                    self.lienzo.programar_previa_iso()       # la isoparamétrica se ve con el valor nuevo
                    if clave == "iso_tipo":                  # H53: cambia qué campo está a la vista (diferido: es su combo)
                        QTimer.singleShot(0, self.tarjeta, self._rearmar_tarjeta)
                elif clave.endswith("_estrella") or clave in ("redondeo_puntas", "redondeo_valles"):
                    self.lienzo.rehacer_figura()             # la previa o la estrella recién dibujada (P-154)
                elif clave in ("filtro_proyectar", "vinculo_proyeccion", "eje_giro"):
                    self.lienzo.cambiar_opcion_proyeccion()  # la tarjeta revisa la selección y el resultado
            self.lienzo.refrescar_previa_texto()          # fuente, estilo y alineación se ven en vivo

    def _opciones_visor(self):
        ch = self.paleta.checks
        return {"rejilla": ch["rejilla"].isChecked() and self.lienzo.mapa is None, "corte": ch["corte"].isChecked(),
                "perfil": ch["perfil"].isChecked()}

    def _opcion(self, clave, valor):
        lz = self.lienzo
        if clave == "forzar":
            self.v.cambiar_vista("forzar_rejilla", valor)     # misma opción que "Forzar objetos a rejilla"
        elif clave in ("puntos", "cotas", "restricciones", "construccion", "rejilla", "proyectadas"):
            lz.mostrar[clave] = valor
        elif clave == "boceto3d":
            self.paleta.panel3d.setVisible(valor)
            self.interaccion3d.activar(valor)
            self._cambiar_modo_3d(valor)
            self._gris_en_3d()
            self.paleta.ajustar()
            self.v.area.reubicar()
            self._capa3d()
        elif clave == "sobre_pieza":
            self._dibujar_sobre_pieza(valor)
        self.v.visor.set_plano_boceto(self.plano, self._opciones_visor())
        lz.update()

    def _dibujar_sobre_pieza(self, directo):
        """P-552: el mouse dibuja directo sobre la cara curva, o en la hoja plana con la pieza mostrando el dibujo puesto. La rejilla
        es de la hoja: sobre la cara no existe (la casilla queda en gris con su motivo)."""
        self.lienzo.poner_mapa(self._mapa if directo else None, self._caja_hoja)
        rejilla = self.paleta.checks["rejilla"]
        rejilla.setEnabled(not directo)
        rejilla.setToolTip("No hay rejilla sobre la cara curva: apagá «Dibujar sobre la pieza» para verla en la hoja plana."
                           if directo else "")
        self.v.visor.set_plano_boceto(self.plano, self._opciones_visor())

    def _capa3d(self):
        """Dibuja en la vista las curvas y puntos del Boceto 3D (el lienzo 2D no los ve)."""
        from ..restricciones import boceto3d
        from .visor3d import _segmentos
        g = self.boceto.geo3d
        self.v.visor.set_etiquetas("cotas3d", [])
        if not any(g.values()):
            self.v.visor.set_capa("boceto3d", None)
            return
        puntos = [boceto3d.a_mundo(self.plano, p) for p in g["puntos"].values()]
        self.v.visor.set_capa("boceto3d", [("lineas", _segmentos(boceto3d.polilineas(self.boceto, self.plano)),
                                            (0.2, 0.55, 1.0), 2.5),
                                           ("puntos", np.array(puntos, np.float32), (0.2, 0.55, 1.0), 6)])
        from .cotas3d import DibujoCotas3D
        from .triada3d import rotulos_cotas
        if rotulos := rotulos_cotas(self.boceto, self.plano):
            self.v.visor.set_etiquetas("cotas3d", rotulos, DibujoCotas3D(self.v.visor, self.boceto, self.plano))

    # ------------------------------------------------------------ boceto sobre una cara curva (P-76 F2)
    def _armar_envuelto(self):
        """Si el boceto está sobre una cara cilíndrica o cónica: su mapa (el del paso al editar; al crear, el de la cara tocada),
        el contorno de la cara desenrollado sobre la hoja y la caja donde el dibujo cabe."""
        self._mapa = self._caja_hoja = None
        self._aviso_fuera = False
        from ..nucleo.envolver import borde_en_hoja, caja_de_hoja, hoja_de_cara
        from ..timeline import entidades as ent
        d = self.datos or {}
        op = d.get("op")
        br = self.v.doc.estado_final.bocetos.get(op.id) if op is not None else None
        mapa = getattr(br, "mapa", None)
        cara = d.get("cara") or (op.p.get("cara") if op is not None else None)
        ancla = d.get("ancla") or (op.p.get("ancla") if op is not None else None)
        forma = None
        try:
            forma = ent.resolver(cara, self.v.doc.estado_final).forma if cara else None
            if mapa is None and ancla and forma is not None:
                mapa = hoja_de_cara(forma, ancla)
        except (ent.ErrorReferencia, ErrorGeometria):
            pass                  # la cara cambió después de este boceto: sigue el mapa del paso, sin borde ni límite en y
        if mapa is None:
            return
        borde = borde_en_hoja(mapa, forma) if forma is not None else []
        self._caja_hoja = caja_de_hoja(mapa, forma, borde)
        self._mapa = mapa
        ch = self.paleta.checks["sobre_pieza"]
        for w in self.paleta.filas_opcion["sobre_pieza"]:
            w.setVisible(True)
        self.paleta.ajustar()
        self._dibujar_sobre_pieza(ch.isChecked())
        from .visor3d import _segmentos
        self.v.visor.set_capa("hoja_cara", borde and [("lineas", _segmentos([self.plano.a_3d(b[:, :1], b[:, 1:]) for b in borde]),
                                                       COLOR_HOJA, 1.5)])

    def _capa_envuelta(self):
        """El dibujo puesto sobre la pieza, en vivo: azul lo que cabe y rojo lo que pasa de media vuelta o se sale de la cara
        (UX-9). Todo con numpy: sin OpenCascade por cuadro."""
        mapa = self._mapa
        if mapa is None or not self.activo:
            return
        if len(self.boceto.curvas) > TOPE_CURVAS_ENVUELTAS:       # shortcut: ~25 µs por curva en cada cambio; subir si se mide holgura
            self.v.visor.set_capa("envuelto", None)
            return
        from ..nucleo.envolver import fuera_de_caja, partir_segmentos
        from .visor3d import muestrear_primitiva
        desde, hasta = [], []
        for prim in self.boceto.geometria(incluir_construccion=False):
            uv = muestrear_primitiva(prim)
            if len(uv) >= 2:
                p = np.asarray(uv, float)
                desde.append(p[:-1])
                hasta.append(p[1:])
        if desde:                      # todos los tramos juntos: con cientos de curvas, un solo paso de numpy
            a, b = partir_segmentos(np.concatenate(desde), np.concatenate(hasta), max(mapa.radio * 0.08, 0.05))
            q = mapa.a_cara(np.concatenate([a, b])).astype(np.float32)
            tramos = np.stack([q[:len(a)], q[len(a):]], axis=1)
            fuera = fuera_de_caja(a, b, self._caja_hoja)
            bien, mal = tramos[~fuera].reshape(-1, 3), tramos[fuera].reshape(-1, 3)
        else:
            bien = mal = np.zeros((0, 3), np.float32)
        self.v.visor.set_capa("envuelto", [("lineas", bien, COLOR_ENVUELTO, 2.5), ("lineas", mal, COLOR_FUERA, 3.5)])
        if len(mal) and not self._aviso_fuera:
            self.v.mensaje("⚠ En rojo: sale de la cara o pasa de 180°.", 6000)
        self._aviso_fuera = bool(len(mal))

    def _dibujar3d(self, h, bloqueo, texto, largo):
        """«Agregar» del panel Boceto 3D: puntos x, y, z separados por «;»; con un eje de la tríada, el inicio y el
        largo; con un plano, los demás puntos quedan en el plano por el inicio."""
        from ..restricciones import ErrorBoceto
        from ..restricciones import boceto3d as b3
        from ..restricciones.boceto import MEDIDA_MAXIMA
        lz = self.lienzo
        lz._instantanea()                  # Ctrl+Z del boceto también deshace lo agregado en 3D
        campo = self.paleta.puntos3d
        try:
            try:
                pts = [[formato.a_mm(float(v)) for v in t.split(",")] for t in texto.split(";") if t.strip()]
            except ValueError:
                pts = [[]]
            if any(len(p) != 3 for p in pts):        # B-572: sin la jerga de Python («could not convert…»)
                raise ErrorBoceto("No entiendo los puntos: x, y, z con ';'.")
            if not pts:
                raise ErrorBoceto("Escribí al menos un punto: x, y, z.")
            if bloqueo in b3.EJES:
                if h != "linea" or len(pts) != 1:
                    raise ErrorBoceto("Con eje de tríada: Línea, inicio y largo.")
                try:
                    d = lz.evaluar(largo, LONGITUD, True)
                except (ErrorExpresion, ErrorBoceto) as e:
                    campo = self.paleta.largo3d
                    raise ErrorBoceto(f"Largo: {e}" if largo.strip() else "Falta el largo, con signo.") from None
                if abs(d) > MEDIDA_MAXIMA:         # B-702: el campo en rojo es el que se pasa
                    campo = self.paleta.largo3d
                    raise ErrorBoceto(f"Máximo {formato.longitud(MEDIDA_MAXIMA):,.0f} {formato.sufijo()} de largo.".replace(",", "."))
                pts.append([c + d * e for c, e in zip(pts[0], b3.EJES[bloqueo], strict=True)])
            elif bloqueo in ("xy", "yz", "zx"):
                k = {"xy": 2, "yz": 0, "zx": 1}[bloqueo]
                for p in pts[1:]:
                    p[k] = pts[0][k]
            if h == "punto":
                for p in pts:
                    b3.agregar_punto(self.boceto, p, unir=False)
            elif h == "spline":
                b3.agregar_spline(self.boceto, pts)
            elif h != "linea":
                self._figura3d(h, bloqueo, pts)
            else:
                if len(pts) < 2:
                    raise ErrorBoceto("Línea: dos puntos o eje de tríada y largo.")
                for p, q in zip(pts, pts[1:], strict=False):
                    cid = b3.agregar_linea(self.boceto, p, q)
                    if bloqueo in b3.EJES:
                        b3.agregar_restriccion(self.boceto, "eje", [cid], eje=bloqueo)
        except (ValueError, IndexError, ErrorBoceto) as e:
            lz._restaurar(lz.historial.pop())
            self.v.mensaje(f"⚠ Boceto 3D: {e}", 7000)
            campo.setStyleSheet(f"background: {temas.color('campo_error')};")
            return
        for c in (self.paleta.puntos3d, self.paleta.largo3d):   # salió bien: ningún campo queda en rojo
            c.setStyleSheet("")
        lz.pila_rehacer.clear()
        self._cambio()

    def _figura3d(self, h, bloqueo, pts):
        """H25: la figura de la herramienta elegida con los puntos tecleados, igual que con el ratón. Sobre el plano
        bloqueado; libre, sobre el activo de la tríada."""
        from ..restricciones import ErrorBoceto
        from .triada3d import PLANOS, PUNTOS_HERRAMIENTA
        nombre = self.paleta.h3d.currentText()
        if h not in PUNTOS_HERRAMIENTA:
            raise ErrorBoceto("«Seleccionar» no agrega nada.")
        if len(pts) != PUNTOS_HERRAMIENTA[h]:
            pide = {"arco": "3 puntos: inicio, fin y paso", "circulo": "2 puntos: centro y borde",
                    "rectangulo": "2 esquinas", "elipse": "3 puntos: centro, eje y menor",
                    "conica": "3 puntos: inicio, fin y vértice", "texto": "1 punto"}[h]
            raise ErrorBoceto(f"{nombre}: {pide}.")
        u, v, n = (np.identity(3)[list(PLANOS[bloqueo])] if bloqueo in PLANOS
                   else self.interaccion3d.triada.base())
        p = [np.array(q, float) for q in pts]
        if h in ("circulo", "rectangulo", "elipse") and any(abs(float((q - p[0]) @ n)) > 1e-6 for q in p):
            raise ErrorBoceto(f"{nombre}: los puntos van en un mismo plano.")     # si no, saldría otra cosa que lo pedido
        self.interaccion3d.figura(h, p, u, v, n)(self.boceto)

    def _cambio(self):
        if self.paleta is not None:
            b = self.boceto                    # H91: con puntos sueltos o solo 3D también hay dibujo (0 es el origen)
            en_3d = any(b.geo3d.values())
            vacio = not b.curvas and not b.puntos and not en_3d
            texto = self.lienzo.texto_conflictos()
            ids = self.lienzo.conflictos_sin_esperar() if texto else ()
            chocan = sum(i in b.cotas for i in ids), sum(i in b.restricciones for i in ids)
            r = self.lienzo.resultado
            gdl = gdl_a_la_vista(b, self.lienzo.valores_cotas, r.gdl) if r is not None and r.ok else None
            self.paleta.set_estado(r, texto, vacio, chocan, en_3d and not b.curvas and not b.puntos,
                                   self.lienzo.herramienta != "seleccionar", gdl)
            if self.paleta.lista_sub.isVisible():      # la lista de subrestringidos sigue el boceto en vivo
                self.paleta.mostrar_subrestringidos(self.lienzo.subrestringidas(), vacio)
            self.v.area.reubicar()
        op = (self.datos or {}).get("op")
        if op is not None:                   # BOC-7: candado o marca roja del boceto en el navegador, en vivo
            self.v.navegador.marcar_boceto(op.id, self.lienzo.resultado if self.boceto.curvas else None)
        navegador_boceto.refrescar(self.v)   # categorías, grupos y banderas del boceto en el navegador
        self._capa3d()
        self._capa_envuelta()
        self._cambios += 1
        self._t_aviso.start()
        if not self._t_perfiles.isActive():  # sin reiniciarlo: con un arrastre seguido nunca llegaría a dispararse
            self._t_perfiles.start()

    def _pedir_relleno(self, geometria):
        """B-881: en un boceto pesado (cientos de curvas, o un relleno que ya tardó), detectar sus perfiles y mallarlos
        trababa la ventana 0,3–2 s en cada cambio: va al proceso aparte y la ventana solo recibe los triángulos. True si
        quedó pedido o ya hay uno en curso (al llegar, si el boceto cambió, se vuelve a pedir)."""
        if self._relleno is not None:
            return True
        if self._relleno_local or (len(geometria) < RELLENO_APARTE_CURVAS and self._costo_relleno < 0.1):
            self._relleno_local = False
            return False
        from ..nucleo.aislado import CalculoPendiente, TareaAislada
        try:
            self._relleno = CalculoPendiente("relleno_boceto", tope=60, datos={
                "boceto": self.lienzo.b.a_dict(), "geometria": geometria,
                "plano": {k: getattr(self.plano, k) for k in ("origen", "u", "v", "normal")}})
        except TareaAislada:
            return False                    # vía rápida: si no arranca, el camino de siempre
        self._relleno_de = (self.lienzo, self._cambios)
        self._t_relleno.start()
        return True

    def _recibir_relleno(self):
        try:
            salida = self._relleno.sondear()
        except Exception:  # noqa: BLE001 — vía rápida: si falla, el camino de siempre, sin mostrar su error
            salida = False
        if salida is None:
            return
        self._t_relleno.stop()
        self._relleno = None
        lienzo, cambios = self._relleno_de
        if lienzo is not self.lienzo:
            return                          # ya salió de ese boceto
        if salida is False or cambios != self._cambios:
            self._relleno_local = salida is False       # falló: una vez en la ventana, como antes
            self._actualizar_perfiles()
            return
        if "aviso" in salida:
            self.v.mensaje(salida["aviso"], 7000)
        tris = np.frombuffer(base64.b64decode(salida.get("tris", "")), np.float32).reshape(-1, 3)
        self.v.visor.set_perfiles_tris(tris, self._mapa, self._caja_hoja)

    def _actualizar_perfiles(self):
        if not self.activo:
            return
        if self.lienzo.objetos.arrastre is not None or self.lienzo.objetos.previa is not None:
            self.v.visor.set_perfiles([])
            return
        inicio = time.perf_counter()
        try:
            geometria = self.lienzo.geometria_real()
            # B-697: cada letra de un texto es un perfil; con miles de primitivas el relleno tardaba >1 s y congelaba
            # la ventana al aceptar el texto. Como el boceto terminado (tope de `tris_perfil_terminado`), un texto
            # así no se rellena en vivo; Extruir calcula sus perfiles igual.
            textos = {c.id for c in self.lienzo.b.curvas.values() if c.tipo == "texto"}
            if textos and sum(1 for g in geometria if g[1] in textos) > RELLENO_TEXTO_TOPE:
                self.v.visor.set_perfiles([])
                if not getattr(self, "_aviso_relleno_texto", False):
                    self._aviso_relleno_texto = True
                    self.v.mensaje("Texto largo: sin relleno, pero se extruye.",
                                   7000)
                return
            self._aviso_relleno_texto = False
            if self._pedir_relleno(geometria):
                return
            perfiles = detectar_boceto(self.lienzo.b, self.plano, geometria)
            pintables = perfiles_a_pintar(perfiles, self.lienzo.b, self.v.mensaje)
            self.v.visor.set_perfiles([p.cara for p in pintables], self._mapa, self._caja_hoja)
        except ErrorGeometria as e:                 # el aviso del núcleo ya es corto y dice qué hacer (regla 14)
            self.v.visor.set_perfiles([])
            self.v.mensaje(f"⚠ {e}", 7000)
        except Exception as e:  # noqa: BLE001 — el temporizador también debe contener los fallos nativos al mallar
            self.v.visor.set_perfiles([])
            self.v.mensaje(f"No se pudo actualizar el relleno del boceto: {e}", 7000)
        costo = self._costo_relleno = time.perf_counter() - inicio
        self._t_perfiles.setInterval(0 if costo < 0.1 else int(3000 * costo))    # un boceto pesado no traba el arrastre
