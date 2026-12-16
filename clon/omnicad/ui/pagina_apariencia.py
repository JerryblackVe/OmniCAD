# -*- coding: utf-8 -*-
"""Apariencia: un lugar por ajuste. El dibujo y el buscador abren la misma fila del formulario."""
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from . import colores_boceto as cb
from . import temas


def _lienzo(*grupos):
    return [(cb.clave(g), cb.GRUPOS[g][0], "lienzo", g) for g in grupos]


def _ventana(**nombres):
    return [(f"interfaz/color_{k}", etiqueta, "color", None) for k, etiqueta in nombres.items()]


def _tamanos(maximo):
    return [(0, "Igual que la app")] + [(n, f"{n} %") for n in range(70, maximo + 1, 5)]


# La lista que se ve, el índice de búsqueda y la navegación por muestra salen de las mismas filas.
GRUPOS = {
    "letras": {
        "Toda la aplicación": [
            ("interfaz/perfil", "Lectura", "combo", [("personalizado", "Personalizada"), ("normal", "Normal"),
                                                     ("lectura_comoda", "Lectura cómoda")]),
            ("interfaz/fuente", "Tipo de letra", "fuente", None),
            ("interfaz/tamano_pct", "Tamaño", "porcentaje", (80, 150))],
        "Medidas y etiquetas del boceto": [
            ("boceto/fuente_cotas", "Tipo de letra", "fuente_cotas", None),
            ("boceto/tamano_cotas_pct", "Tamaño", "combo", _tamanos(200))],
        **{nombre: [(f"interfaz/fuente_{rol}", "Tipo de letra", "fuente_cotas", None),
                    (f"interfaz/tamano_{rol}", "Tamaño", "combo", _tamanos(150))]
           for rol, nombre in temas.LETRAS.items()},
    },
    "ventanas": {
        "Texto y enlaces": _ventana(texto="Color del texto", texto_tenue="Color del texto secundario",
                                    texto_inactivo="Texto desactivado", enlace="Enlaces"),
        "Fondos": _ventana(fondo="Barra superior", panel="Paneles", panel_cabecera="Cabeceras y cinta", tarjeta="Tarjetas"),
        "Ventanas sobre el dibujo": _ventana(flotante="Fondo", flotante_cabecera="Cabecera", entrada="Campos de texto"),
        "Botones": _ventana(boton="Botón normal", acento="Color destacado", hover="Al pasar el mouse", activo="Marcado"),
        "Botón Aceptar": _ventana(boton_primario="Fondo", boton_primario_texto="Texto", boton_primario_hover="Al pasar el mouse"),
        "Bordes": _ventana(borde="Borde normal", borde_suave="Separadores", hover_borde="Al pasar el mouse",
                           activo_borde="Botón marcado"),
        "Selección en listas": _ventana(seleccion="Fondo", seleccion_texto="Texto", seleccion_borde="Borde"),
        "Menús": _ventana(menu_fondo="Fondo", menu_borde="Borde", menu_hover="Fila destacada", menu_separador="Separador"),
        "Navegador": _ventana(nav_fila="Fondo de fila", nav_flecha="Flechas"),
        "Ayudas": _ventana(tooltip_fondo="Fondo", tooltip_texto="Texto"),
        "Mensajes": _ventana(error="Error", aviso="Aviso", ok="Confirmación", campo_error="Campo con error"),
        "Íconos de la cinta": _lienzo("icono_azul", "icono_naranja", "icono_verde", "icono_violeta"),
        "Otros colores de íconos": _lienzo("icono_sup", "icono_malla", "icono_rojo", "icono_trazo"),
    },
    "vista_3d": {
        "Fondo y cuadrícula": [(temas.FONDO_VISOR, "Fondo", "color_lienzo", None),
                               (temas.GRILLA_VISOR, "Cuadrícula", "color_lienzo", None)],
        "Piezas sin pintar": [("material/aspecto", "Color inicial", "combo",
                              [("acero", "Un color para todas"), ("paleta", "Un color por pieza")]),
                             *_lienzo("solido", "superficie", "malla")],
        "Bordes y relleno": _lienzo("aristas", "ocultas", "perfil"),
        "Iluminación": [("graficos/luces", "Luces", "combo", [("una", "Una luz"), ("tres", "Tres luces")]),
                        *_lienzo("luz", "ambiente")],
        "Suelo y sombras": [("vista/efecto_suelo", "Mostrar el suelo", "check", None),
                            ("vista/efecto_sombra_suelo", "Mostrar la sombra", "check", None),
                            ("vista/efecto_reflejo", "Mostrar el reflejo", "check", None)],
        "Colores del suelo": _lienzo("suelo", "sombra"),
        "Ejes de la vista": _lienzo("vista_x", "vista_y", "vista_z"),
        "Origen y construcción": _lienzo("origen", "plano"),
        "Cubo de orientación": [("general/tamano_viewcube", "Tamaño del cubo", "combo",
                                 [("automatico", "Automático"), ("grande", "Grande"), ("normal", "Normal"),
                                  ("pequeno", "Pequeño"), ("diminuto", "Diminuto")]),
                                *_lienzo("cubo_cara", "cubo_texto", "cubo_flechas")],
        "Ejes del cubo": _lienzo("cubo_x", "cubo_y", "cubo_z"),
        "Flechas para mover": _lienzo("triada_x", "triada_y", "triada_z"),
        "Medidas en 3D": _lienzo("etiqueta_fondo", "etiqueta_texto", "etiqueta_borde", "texto_vista"),
    },
    "colores_boceto": {
        "Medidas (cotas)": [*_lienzo("cota", "cota_linea", "cota_fondo", "cota_referencia"),
                            ("boceto/grosor_cotas_pct", "Grosor de la línea de medida", "porcentaje", (50, 300))],
        "Líneas y puntos": [*_lienzo("libre", "restringida", "fija", "proyectada"),
                            ("boceto/grosor_lineas_pct", "Grosor de las líneas", "porcentaje", (50, 300))],
        "Líneas de ayuda": _lienzo("construccion", "simetria", "direcciones", "guia_objetos"),
        "Restricciones": _lienzo("simbolo", "restriccion_fondo", "borde_simbolo", "candado"),
        "Reglas en conflicto": _lienzo("conflicto", "restriccion_conflicto_fondo"),
        "Escribir medidas": _lienzo("caja_activa", "caja_texto", "caja_fondo", "caja_borde"),
        "Copias y puntos de control": _lienzo("casilla_borde", "casilla_relleno", "marco_control"),
        "Mover y recortar": _lienzo("marco", "manija", "recorte", "transform_previa"),
        "Elegir con el mouse": _lienzo("hover", "ventana_relleno", "ventana_borde", "ventana_cruce"),
        "Fondo y cuadrícula 2D": _lienzo("fondo_lienzo", "rejilla", "eje_x_lienzo", "eje_y_lienzo"),
        "Guías del cursor": _lienzo("numeros", "coordenadas", "halo"),
        "Ayudas junto al cursor": _lienzo("rotulo_fondo", "rotulo_texto"),
        "Avisos del boceto": _lienzo("aviso_fondo", "aviso_texto", "aviso_error_fondo", "aviso_error_texto"),
    },
    "planos": {"Al editar el plano": _lienzo("fondo_dibujo", "previa_dibujo", "seleccion_dibujo"),
               "Líneas y texto en pantalla": _lienzo("tinta_dibujo", "texto_dibujo")},
}


def filas(pagina):
    return [fila for grupo in GRUPOS[pagina].values() for fila in grupo]


class PaginaApariencia(QWidget):
    """Una muestra, un selector de zona y solo las opciones de esa zona."""
    def __init__(self, pagina, dialogo):
        super().__init__()
        self.pagina, self.dialogo = pagina, dialogo
        self.grupos = GRUPOS[pagina]
        self.selector = QComboBox(accessibleName="Qué querés cambiar")
        self.selector.addItems(list(self.grupos))
        self.selector.setMaxVisibleItems(12)
        self.mini = Muestra(self)
        self.mini.elegido.connect(self.elegir)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(temas.ESPACIO_3)
        lay.addWidget(self.mini)
        barra = QHBoxLayout()
        barra.addWidget(self.selector, 1)
        self.ayuda = QPushButton("?", accessibleName="Ayuda de esta sección", autoDefault=False)
        self.ayuda.setMaximumWidth(40)
        self.ayuda.clicked.connect(self._ayuda)
        barra.addWidget(self.ayuda)
        lay.addLayout(barra)
        self.explicacion = QLabel(wordWrap=True)
        temas.poner_rol(self.explicacion, "tenue")
        lay.addWidget(self.explicacion)
        self.formularios = []
        for grupo in self.grupos.values():
            formulario = dialogo._pagina(grupo, "")
            formulario.layout().setContentsMargins(0, 0, 0, 0)
            formulario.layout().setRowWrapPolicy(formulario.layout().RowWrapPolicy.WrapLongRows)
            self.formularios.append(formulario)
            lay.addWidget(formulario)
        self.enlace = QPushButton(autoDefault=False)
        self.enlace.clicked.connect(self._ir_letra)
        lay.addWidget(self.enlace, 0, Qt.AlignLeft)
        lay.addStretch(1)
        self.selector.currentIndexChanged.connect(self.refrescar)
        self.refrescar()

    def _ayuda(self):
        from PySide6.QtWidgets import QToolTip
        QToolTip.showText(self.ayuda.mapToGlobal(self.ayuda.rect().bottomLeft()), self.ayuda.toolTip(), self.ayuda)

    def _ir_letra(self):
        self.dialogo.ir_a_ajuste("letras", self.destino)

    def elegir(self, clave, enfocar=True):
        for i, grupo in enumerate(self.grupos.values()):
            if any(k == clave for k, *_ in grupo):
                self.selector.setCurrentIndex(i)
                c = self.dialogo.controles[clave]
                control = getattr(c, "boton", getattr(c, "elegir", c))
                if enfocar:
                    control.setFocus(Qt.OtherFocusReason)
                self.layout().activate()
                self.dialogo.desplazador.ensureWidgetVisible(control)
                return

    def refrescar(self, *_):
        i = self.selector.currentIndex()
        for j, formulario in enumerate(self.formularios):
            formulario.setVisible(j == i)
        grupo = self.selector.currentText()
        primera = self.grupos[grupo][0][0]
        ayuda = {
            "Toda la aplicación": "Lectura cómoda agranda las letras y las medidas.",
            "Fondo y cuadrícula 2D": "Solo al dibujar sin el visor. En 3D se usa el fondo de la vista.",
            "Al editar el plano": "La hoja sigue blanca. Estos colores no se imprimen.",
            "Piezas sin pintar": "Las piezas que ya pintaste conservan sus colores.",
            "Iluminación": "Activá el suelo o la sombra en «Suelo y sombras» para verlos.",
            "Restricciones": "Los símbolos muestran qué líneas están unidas, paralelas o fijas.",
            "Medidas (cotas)": "La línea usa el color del número hasta que elijas otro.",
            "Fondo y cuadrícula": "La cuadrícula automática se adapta al color de fondo.",
        }.get(grupo, "Tocá una parte del ejemplo o elegí otra en la lista.")
        if self.pagina == "planos":
            ayuda = "La hoja sigue blanca. Estos colores no se imprimen."
        if self.pagina == "letras" and i:
            ayuda = "La letra general se usa hasta que elijas una propia."
        self.explicacion.setText(ayuda)
        self.ayuda.setToolTip(ayuda + " Pasá el mouse por cada nombre para ver su función.")
        self.destino = {"colores_boceto": "boceto/fuente_cotas", "vista_3d": "interfaz/fuente_cubo"
                        if "cubo" in grupo.lower() else "interfaz/fuente_vista"}.get(self.pagina)
        self.enlace.setVisible(self.destino is not None)
        self.enlace.setText("Cambiar letra y tamaño…")
        self.mini.clave = primera
        self.mini.update()


class Muestra(QWidget):
    """Las zonas de clic se registran con los mismos rectángulos con que se pintan."""
    elegido = Signal(str)

    def __init__(self, panel):
        super().__init__()
        self.panel = panel
        self.zonas = []
        self.setAccessibleName("Ejemplo interactivo")
        self.setMinimumHeight(164 if panel.pagina != "letras" else 108)
        self.setMouseTracking(True)

    def _zona(self, evento):
        return next((k for rect, k in reversed(self.zonas) if rect.contains(evento.position())), None)

    def mouseMoveEvent(self, evento):
        clave = self._zona(evento)
        self.setCursor(Qt.PointingHandCursor if clave else Qt.ArrowCursor)
        self.setToolTip(next((n for k, n, *_ in filas(self.panel.pagina) if k == clave), ""))

    def mousePressEvent(self, evento):
        if evento.button() == Qt.LeftButton and (clave := self._zona(evento)):
            self.elegido.emit(clave)

    def paintEvent(self, _):
        p = QPainter(self)
        try:
            p.setRenderHint(QPainter.Antialiasing)
            self.zonas.clear()
            self._pintar(p)
        finally:
            p.end()

    def _pintar(self, p):
        pagina, prefs = self.panel.pagina, self.panel.dialogo.prefs
        w, h = self.width(), self.height()
        todo = QRectF(self.rect())
        tip = temas.tipografia_de(prefs)
        fondo, grilla, oscuro = self.panel.dialogo.fondo
        paleta = self.panel.dialogo.paleta
        if pagina == "colores_boceto" and self.panel.selector.currentText() == "Fondo y cuadrícula 2D":
            fondo, grilla = cb.hex("fondo_lienzo"), cb.hex("rejilla")
            oscuro = temas.luminancia(fondo) < 0.179

        def color(g):
            c = QColor(cb.hex(g, oscuro))
            c.setAlpha(cb.alfa(g))
            return c

        def caja(rect, clave, fondo, texto="", tinta=None):
            p.fillRect(rect, fondo)
            self.zonas.append((rect, clave))
            if texto:
                p.setPen(tinta)
                p.drawText(rect, Qt.AlignCenter, texto)

        if pagina == "letras":
            rol = self.clave.removeprefix("interfaz/fuente_") if self.clave.startswith("interfaz/fuente_") else (
                "cotas" if self.clave.startswith("boceto/") else "general")
            p.setFont(temas.letra(rol, 14 if rol == "titulos" else 9, tip))
            texto = {"cotas": "120 mm   ·   Ø 25 mm", "cubo": "FRONTAL", "vista": "Altura: 25 mm",
                     "menus": "Archivo     Editar     Ver", "ayudas": "Elegí una cara para dibujar."}.get(
                         rol, "OmniCAD   ·   Mi primera pieza")
            caja(todo, self.clave if rol != "general" else "interfaz/fuente",
                 QColor(paleta["entrada"]), texto, QColor(paleta["texto"]))
            return
        if pagina == "ventanas":
            c = lambda k: QColor(paleta[k])  # noqa: E731
            def zona(x, y, ancho, alto, token, texto="", tinta="texto"):
                caja(QRectF(x, y, ancho, alto), "interfaz/color_" + token, c(token), texto, c(tinta))
            zona(0, 0, w, h, "fondo")
            zona(10, 10, w - 20, 34, "panel_cabecera", "Mi proyecto")
            zona(10, 50, w * .38, 102, "panel")
            zona(16, 58, w * .38 - 12, 36, "seleccion", "Pieza 1", "seleccion_texto")
            zona(16, 101, w * .38 - 12, 36, "nav_fila", "Boceto")
            zona(w * .42, 50, w * .58 - 10, 102, "flotante")
            zona(w * .44, 55, w * .51, 36, "entrada", "Distancia")
            self.zonas.append((QRectF(w * .695 - 48, 55, 96, 36), "interfaz/color_texto"))
            zona(w * .44, 103, w * .24, 36, "boton", "Cancelar")
            zona(w * .70, 103, w * .25, 36, "boton_primario", "Aceptar", "boton_primario_texto")
            return
        if pagina == "planos":
            caja(todo, cb.clave("fondo_dibujo"), color("fondo_dibujo"))
            papel = QRectF(w * .26, 10, w * .48, h - 20)
            p.fillRect(papel, Qt.white)
            p.setPen(color("tinta_dibujo"))
            p.drawRect(papel.adjusted(7, 7, -7, -7))
            self.zonas.append((papel, cb.clave("tinta_dibujo")))
            pie = papel.adjusted(10, papel.height() - 32, -10, -8)
            p.setPen(color("texto_dibujo"))
            p.drawText(pie, Qt.AlignCenter, "Pieza 1")
            self.zonas.append((pie, cb.clave("texto_dibujo")))
            pieza = papel.adjusted(35, 26, -35, -38)
            p.setPen(QPen(color("previa_dibujo"), 3))
            p.drawRect(pieza)
            p.drawEllipse(pieza.center(), 25, 25)
            self.zonas.append((pieza, cb.clave("previa_dibujo")))
            return
        caja(todo, temas.FONDO_VISOR if pagina == "vista_3d" else cb.clave("fondo_lienzo"), QColor(fondo))
        p.setPen(QPen(QColor(grilla), 1))
        for x in range(0, w, 24):
            p.drawLine(x, 0, x, h)
        for y in range(0, h, 24):
            p.drawLine(0, y, w, y)
        if pagina == "vista_3d":
            x = w * .46
            if prefs["vista/efecto_suelo"]:
                caja(QRectF(0, 112, w, h - 112), cb.clave("suelo"), color("suelo"))
            if prefs["vista/efecto_sombra_suelo"]:
                p.setPen(Qt.NoPen)
                p.setBrush(color("sombra"))
                p.drawEllipse(QPointF(x + 30, 132), 114, 16)
            p.setPen(QPen(color("aristas"), 2))
            for puntos, tono in [([(-95, 50), (-15, 18), (95, 48), (15, 80)], 110),
                                  ([(-95, 50), (15, 80), (15, 145), (-95, 115)], 94),
                                  ([(15, 80), (95, 48), (95, 113), (15, 145)], 72)]:
                pieza = color("solido")
                luz = color("luz")
                p.setBrush(QColor(*(min(255, a * b * tono // 25500)
                                     for a, b in zip(pieza.getRgb()[:3], luz.getRgb()[:3], strict=True))))
                p.drawPolygon(QPolygonF([QPointF(x + dx, y) for dx, y in puntos]))
            self.zonas.append((QRectF(x - 95, 18, 190, 127), cb.clave("solido")))
            p.setFont(temas.letra("cubo", 9, tip))
            caja(QRectF(w - 102, 12, 90, 56), cb.clave("cubo_cara"), color("cubo_cara"), "Frente", color("cubo_texto"))
            for letra, dx, dy in (("x", 50, 0), ("y", 26, -25), ("z", 0, -50)):
                p.setPen(QPen(color("vista_" + letra), 3))
                p.drawLine(32, 132, 32 + dx, 132 + dy)
                p.drawText(30 + dx, 125 + dy, letra.upper())
                self.zonas.append((QRectF(20 + dx, 110 + dy, 30, 30), cb.clave("vista_" + letra)))
            return
        # Boceto: se usa el mismo fondo y la misma letra que en el editor.
        grosor_lineas = prefs["boceto/grosor_lineas_pct"] / 100
        grosor_cotas = prefs["boceto/grosor_cotas_pct"] / 100
        rect = QRectF(w * .18, 30, w * .52, 68)
        p.setPen(QPen(color("libre"), 3 * grosor_lineas))
        p.drawRect(rect)
        self.zonas.append((rect.adjusted(-6, -6, 6, 6), cb.clave("libre")))
        p.setPen(QPen(color("restringida"), 3 * grosor_lineas))
        p.drawLine(rect.topLeft(), rect.topRight())
        self.zonas.append((QRectF(rect.x(), 22, rect.width(), 16), cb.clave("restringida")))
        p.setPen(QPen(color("construccion"), 2 * grosor_lineas, Qt.DashLine))
        p.drawEllipse(rect.center(), 25, 25)
        self.zonas.append((QRectF(rect.center().x() - 26, 38, 52, 52), cb.clave("construccion")))
        p.setPen(QPen(color("proyectada"), 3 * grosor_lineas))
        p.drawLine(QPointF(w * .78, 34), QPointF(w * .88, 101))
        self.zonas.append((QRectF(w * .76, 30, w * .14, 80), cb.clave("proyectada")))
        r = QRectF(w * .57, 16, 28, 28)
        p.setPen(QPen(color("borde_simbolo"), 1.5))
        p.setBrush(color("restriccion_fondo"))
        p.drawRoundedRect(r, 3, 3)
        p.setPen(QPen(QColor(cb.tinta_simbolo(color("restriccion_fondo").name())), 2))
        p.drawLine(r.center() - QPointF(8, 0), r.center() + QPointF(8, 0))
        self.zonas.append((r, cb.clave("simbolo")))
        # Como en el lienzo: auxiliares con 3 px de hueco desde la geometría y 4 px de exceso, y flechas llenas.
        p.setPen(QPen(color("cota_linea"), 1.5 * grosor_cotas))
        for x in (rect.left(), rect.right()):
            p.drawLine(QPointF(x, rect.bottom() + 3), QPointF(x, 134))
        p.drawLine(QPointF(rect.left(), 130), QPointF(rect.right(), 130))
        p.setBrush(color("cota_linea"))
        p.setPen(Qt.NoPen)
        p.drawPolygon(QPolygonF([QPointF(rect.left(), 130), QPointF(rect.left() + 7, 126), QPointF(rect.left() + 7, 134)]))
        p.drawPolygon(QPolygonF([QPointF(rect.right(), 130), QPointF(rect.right() - 7, 126),
                                 QPointF(rect.right() - 7, 134)]))
        self.zonas.append((QRectF(rect.left(), 108, rect.width(), 40), cb.clave("cota_linea")))
        p.setFont(temas.letra("cotas", 9, tip))
        ancho = p.fontMetrics().horizontalAdvance("120 mm") + 16
        base = cb.fondo_cota(fondo, color("cota").name())
        caja(QRectF(rect.center().x() - ancho / 2, 108, ancho, 44), cb.clave("cota"), QColor(base), "120 mm", color("cota"))
