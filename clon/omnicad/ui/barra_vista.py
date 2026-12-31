# -*- coding: utf-8 -*-
"""
P-672: la barra de vista (abajo a la derecha): Girar, Mover, Zoom, Ver todo, Aspecto, Rejilla y Más, con su nombre
debajo, tres tarjetas de opciones y el cartel de la herramienta activa. La solapa «Vista» de arriba la repliega. Muestra aprobada:
docs/auditorias/barra_vista_2026-12-31_muestra.html. `AreaVisor` (superposiciones.py) la ubica y decide cuándo va sin nombres.
"""
from PySide6.QtCore import QPoint, QSize, Qt
from PySide6.QtGui import QAction, QActionGroup, QKeySequence, QRegion
from PySide6.QtWidgets import (QCheckBox, QFrame, QHBoxLayout, QLabel, QMenu, QPushButton, QSizePolicy, QToolButton,
                               QVBoxLayout, QWidget, QWidgetAction)

from . import temas
from .iconos import icono

# modo del visor, nombre del botón (o fila), ícono, ayuda y lo que dice el cartel
MODOS = (("orbita", "Girar", "vista_girar", "Gira la vista con el botón izquierdo (Esc para salir).", "Arrastrá para girar"),
         ("mirar", "Mirar una cara de frente", "vm_mirar", "Hacé clic en una cara plana o un plano para mirarlo de frente.",
          "Tocá una cara plana para verla de frente"),
         ("encuadre", "Mover", "vista_mover", "Desplaza la vista con el botón izquierdo (Esc para salir).",
          "Arrastrá para mover la vista"),
         ("zoom", "Zoom", "vista_zoom", "Acerca o aleja arrastrando con el botón izquierdo (Esc para salir).",
          "Arrastrá para acercar o alejar"),
         ("ventana", "Acercar una zona", "vm_zona", "Dibujá un rectángulo: lo que encierra llena la vista.",
          "Dibujá un rectángulo para acercarlo"))
ESTILOS_FICHA = (("sombreado", "Sólida", "vf_solida", "Superficies pintadas, sin líneas."),
                 ("sombreado_aristas", "Con bordes", "vf_bordes", "Superficies pintadas y las aristas que se ven."),
                 ("alambrico_ocultas", "Transparente", "vf_transparente",
                  "Solo aristas, con las tapadas en punteado."))
ESTILOS_MAS = (("sombreado_ocultas", "Superficies pintadas y las aristas tapadas en punteado."),
               ("alambrico", "Solo las aristas del modelo, sin superficies."),
               ("alambrico_visibles", "Solo las aristas que se ven, sin superficies."))
LUCES = (("tema", "Normal", "luz_normal", "La luz de siempre."),
         ("luz_suave", "Suave", "luz_suave", "Luz pareja, con sombras suaves."),
         ("luz_calida", "Cálida", "luz_calida", "Luz con tonos dorados."),
         ("luz_fria", "Fría", "luz_fria", "Luz con tonos azulados."),
         ("brillos_marcados", "Brillos", "luz_brillos", "Realza los brillos para ver empalmes y uniones."))
CAMARAS = (("perspectiva", "Con profundidad", "Como el ojo: lo lejano se ve más chico."),
           ("ortografica", "Plana", "Sin perspectiva: lo lejano no se achica."))
VISIBILIDAD = (("todas", "Todo"), ("planos_origen", "Planos de origen"), ("ejes_origen", "Ejes de origen"),
               ("punto_origen", "Puntos de origen"), ("planos_usuario", "Planos de trabajo de usuario"),
               ("nombres_planos_construccion", "Nombres de planos de construcción"),
               ("nombres_planos_origen", "Nombres de planos de origen"), ("bocetos", "Bocetos"))


def _ayuda(titulo, texto):
    return f"<b>{titulo}</b><br>{texto}"


TARJETAS = (("visualizacion", "barra_aspecto", "Aspecto", "Aspecto de la vista", "vista_aspecto",
             "Cómo se ve la pieza, la luz, el suelo y la cámara."),
            ("rejilla", "barra_rejilla", "Rejilla", "Opciones de la rejilla", "vista_rejilla",
             "La rejilla, el imán y los saltos de las flechas."),
            ("mas", "barra_mas", "Más", "Más opciones de la vista", "vista_mas",
             "Mirar de frente, acercar una zona, cuatro vistas y más."))
# modo del visor → su comando (con tecla editable en Preferencias › Atajos)
CLAVE_MODO = {"orbita": "girar_vista", "mirar": "mirar_cara", "encuadre": "mover_vista", "zoom": "zoom_vista",
              "ventana": "zoom_zona"}


def crear_acciones(v):
    """P-674: lo de la barra es un comando más de la ventana `v`: figura en Atajos y su globo dice la tecla. Las que no
    traían tecla salen sin ninguna."""
    nombres = {"orbita": "Girar la vista", "encuadre": "Mover la vista", "zoom": "Zoom de la vista"}
    for modo, nombre, ico, ayuda, _cartel in MODOS:
        a = v._accion(CLAVE_MODO[modo], nombres.get(modo, nombre), lambda _=False: None, None, ayuda, ico, True)
        a.setIconText(nombre)
    for clave, comando, _nombre, titulo, ico, ayuda in TARJETAS:
        v._accion(comando, titulo, lambda _=False, c=clave: v.barra_nav.abrir(c), None, ayuda, ico)
    v._accion("cuatro_vistas", "Cuatro vistas", lambda marcada=False: v.barra_nav.cuatro_vistas(marcada), "Shift+1",
              "Frente, arriba, derecha e isométrica a la vez; la misma tecla vuelve a una.", "vm_cuatro", True)
    v._accion("pantalla_completa", "Pantalla completa", lambda _=False: v.pantalla_completa(), "Ctrl+Shift+F",
              "La ventana ocupa toda la pantalla (mismo atajo para salir).", "vm_pantalla")


class FilaMenu(QPushButton):
    """Fila de la tarjeta «Más»: ícono, nombre y, a la derecha y en gris, su tecla o lo que abre."""

    def __init__(self, ico, texto, pista="", ayuda=""):
        super().__init__(objectName="fila_vista")
        self.texto = texto
        self.setAccessibleName(texto)
        self.setToolTip(_ayuda(texto, ayuda))
        lay = QHBoxLayout(self)
        lay.setContentsMargins(temas.ESPACIO_1, temas.ESPACIO_2, temas.ESPACIO_1, temas.ESPACIO_2)
        lay.setSpacing(temas.ESPACIO_2)
        dibujo = QLabel()
        dibujo.setPixmap(icono(ico).pixmap(temas.LADO_ICONO_FILA_VISTA, temas.LADO_ICONO_FILA_VISTA))
        nombre, self.pista = QLabel(texto), QLabel(pista, objectName="pista_fila")
        for w, estira in ((dibujo, 0), (nombre, 1), (self.pista, 0)):
            w.setAttribute(Qt.WA_TransparentForMouseEvents)
            lay.addWidget(w, estira)

    def sizeHint(self):
        return self.layout().sizeHint()

    def minimumSizeHint(self):
        return self.layout().minimumSize()


class CartelModo(QFrame):
    """«Arrastrá para girar · Esc para salir», arriba de la barra mientras hay una herramienta activa."""

    def __init__(self):
        super().__init__(objectName="cartel_vista")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(temas.ESPACIO_3, temas.ESPACIO_1, temas.ESPACIO_3, temas.ESPACIO_1)
        lay.setSpacing(temas.ESPACIO_1)
        self.texto = QLabel()
        for w in (self.texto, QLabel("Esc", objectName="tecla_cartel"), QLabel("para salir")):
            lay.addWidget(w)
        self.hide()


class BarraNavegacion(QWidget):
    """
    La barra de vista. `ctl` es la ventana: guarda las preferencias y aplica los cambios a todas las vistas.
    `menus` tiene las tarjetas ("visualizacion" = Aspecto, "rejilla", "mas"); cada opción es una QAction.
    """

    def __init__(self, visor, ctl, parent=None):
        super().__init__(parent)
        self.visor, self.ctl = visor, ctl
        columna = QVBoxLayout(self)
        columna.setContentsMargins(0, 0, 0, 0)
        columna.setSpacing(0)
        self.solapa = QToolButton(objectName="solapa_boceto")       # P-648: la misma que la de la barra de Boceto
        self.solapa.setFocusPolicy(Qt.TabFocus)
        self.solapa.setMinimumWidth(170)        # el ancho de la otra: fácil de tocar
        self.solapa.clicked.connect(self.alternar)
        columna.addWidget(self.solapa, 0, Qt.AlignHCenter)
        self.botonera = QFrame(objectName="barra_vista")
        columna.addWidget(self.botonera)
        self.menus = {}
        self.modo_activo = None
        self.cartel = CartelModo()
        self._propagando = False
        self._botones = []
        lay = QHBoxLayout(self.botonera)
        m = temas.MARGEN_BARRA_VISTA
        lay.setContentsMargins(m, m, m, m)
        lay.setSpacing(2)

        self.grupo_modos = QActionGroup(self)
        self.grupo_modos.setExclusionPolicy(QActionGroup.ExclusionPolicy.ExclusiveOptional)
        self.modos, self._textos = {}, {}
        for modo, _nombre, _ico, _ayuda_modo, cartel in MODOS:
            a = ctl.acciones[CLAVE_MODO[modo]]
            a.toggled.connect(lambda activo, m=modo: self._modo(m, activo))
            self.grupo_modos.addAction(a)
            self.modos[modo], self._textos[modo] = a, cartel
        self.ver_todo = QAction(icono("vista_ver_todo"), "Ver todo", self)
        self.ver_todo.triggered.connect(self._ver_todo)
        ajustar = ctl.acciones["ajustar"]
        ajustar.changed.connect(self._ayuda_ver_todo)        # su tecla se puede cambiar en Preferencias › Atajos
        self._ayuda_ver_todo()

        for accion in (self.modos["orbita"], self.modos["encuadre"], self.modos["zoom"], self.ver_todo):
            boton = self._boton()
            boton.setDefaultAction(accion)
            lay.addWidget(boton)
        lay.addSpacing(temas.ESPACIO_1)
        lay.addWidget(QFrame(objectName="separador_vista"))
        lay.addSpacing(temas.ESPACIO_1)
        armar = {"visualizacion": self._tarjeta_aspecto, "rejilla": self._tarjeta_rejilla, "mas": self._tarjeta_mas}
        self._de_tarjeta = {}
        for clave, comando, nombre, titulo, ico, _ayuda_tarjeta in TARJETAS:
            boton = self._de_tarjeta[clave] = self._boton()
            boton.setText(nombre)
            boton.setIcon(icono(ico))
            accion = ctl.acciones[comando]
            boton.setToolTip(accion.toolTip())
            accion.changed.connect(lambda a=accion, b=boton: b.setToolTip(a.toolTip()))     # cambió su tecla
            boton.setPopupMode(QToolButton.InstantPopup)
            boton.setMenu(self._menu_tarjeta(clave, nombre, armar[clave]))
            lay.addWidget(boton)
        visor.mirar_sin_cara.connect(self._sin_cara)
        visor.modo_cambiado.connect(lambda modo, v=visor: self._sincronizar_modo(v, modo))

        self.reflejar()

    # ------------------------------------------------------------ replegar
    @property
    def abierta(self):
        return bool(self.ctl.prefs["vista/barra_abierta"])

    def alternar(self):
        self.ctl.prefs["vista/barra_abierta"] = not self.abierta
        self.ctl.area.reubicar()

    def reflejar(self):
        """Abierta o replegada según la preferencia; `AreaVisor` la llama antes de ubicarla."""
        self.botonera.setVisible(self.abierta)
        self.solapa.setText(f"Vista {'▼' if self.abierta else '▲'}")
        self.solapa.setToolTip(f"<b>Vista</b><br>{'Esconder' if self.abierta else 'Mostrar'} la barra.")
        self.layout().activate()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.layout().activate()
        zona = QRegion(self.solapa.geometry())              # a los costados de la solapa el clic llega al dibujo
        self.setMask(zona.united(QRegion(self.botonera.geometry())) if self.abierta else zona)

    # ------------------------------------------------------------ armado
    def _boton(self):
        b = QToolButton()
        b.setIconSize(QSize(temas.LADO_ICONO_BARRA_VISTA, temas.LADO_ICONO_BARRA_VISTA))
        b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
        b.setMinimumWidth(temas.ANCHO_BOTON_VISTA)
        self._botones.append(b)
        return b

    def compactar(self, compacta):
        """Sin lugar, los botones quedan solo con su dibujo (el nombre sigue al pasar el mouse): ninguno se pierde."""
        estilo = Qt.ToolButtonIconOnly if compacta else Qt.ToolButtonTextUnderIcon
        if self._botones[0].toolButtonStyle() == estilo:
            return
        for b in self._botones:
            b.setToolButtonStyle(estilo)
            b.setMinimumWidth(0 if compacta else temas.ANCHO_BOTON_VISTA)
        self.botonera.layout().activate()
        self.layout().activate()

    def _menu_tarjeta(self, clave, titulo, armar):
        menu = QMenu(self)
        menu.setObjectName("menu_vista")
        menu.setToolTipsVisible(True)
        menu.setWindowFlag(Qt.FramelessWindowHint)
        menu.setWindowFlag(Qt.NoDropShadowWindowHint)
        menu.setAttribute(Qt.WA_TranslucentBackground)      # las esquinas redondeadas de la tarjeta
        tarjeta = QFrame(objectName="tarjeta_vista")
        tarjeta.setMinimumWidth(temas.ANCHO_TARJETA_VISTA)
        lay = QVBoxLayout(tarjeta)
        lay.setContentsMargins(*(temas.ESPACIO_3,) * 4)
        lay.setSpacing(temas.ESPACIO_2)
        lay.addWidget(QLabel(titulo, objectName="titulo_vista"))
        self.menus[clave] = menu
        armar(lay)
        accion = QWidgetAction(menu)
        accion.setDefaultWidget(tarjeta)
        menu.addAction(accion)
        return menu

    def _accion(self, menu, texto, ayuda, leer=None, hacer=None, grupo=None, ico=None):
        """QAction de una opción: `leer()` dice si está marcada (se consulta al abrir `menu`) y `hacer(marcada)` la aplica."""
        a = QAction(texto, self)
        if ico:
            a.setIcon(icono(ico))
        a.setToolTip(_ayuda(texto, ayuda))
        if leer is not None:
            a.setCheckable(True)
            if grupo is not None:
                grupo.addAction(a)
            menu.aboutToShow.connect(lambda: a.setChecked(bool(leer())))
        a.triggered.connect(lambda marcada=False: hacer(marcada))
        return a

    def _de_vista(self, menu, texto, ayuda, clave, valor=None, grupo=None, ico=None):
        """Opción que lee y escribe `clave` de la vista. Con `valor` es de opción única."""
        if valor is None:
            return self._accion(menu, texto, ayuda, lambda: self.ctl.valor_vista(clave),
                                lambda marcada: self.ctl.cambiar_vista(clave, marcada), grupo, ico)
        return self._accion(menu, texto, ayuda, lambda: self.ctl.valor_vista(clave) == valor,
                            lambda _m: self.ctl.cambiar_vista(clave, valor), grupo, ico)

    def _atajo(self, accion, tecla):
        accion.setShortcut(QKeySequence(tecla))
        accion.setToolTip(f"{accion.toolTip()} ({tecla.replace('Ctrl', 'Control').replace('Shift', 'Mayúsculas')})")
        self.ctl.addAction(accion)

    @staticmethod
    def _subtitulo(lay, texto):
        lay.addWidget(QLabel(texto, objectName="subtitulo_vista"))

    @staticmethod
    def _fila_de_botones(lay, acciones, nombre, estilo, lado=None, por_fila=3):
        fila = None
        for i, accion in enumerate(acciones):
            if i % por_fila == 0:
                fila = QHBoxLayout()
                fila.setSpacing(temas.ESPACIO_2)
                lay.addLayout(fila)
            b = QToolButton(objectName=nombre)
            b.setToolButtonStyle(estilo)
            if lado:
                b.setIconSize(QSize(lado, lado))      # la ficha: el dibujo entero
            b.setDefaultAction(accion)
            if nombre == "ficha_vista":
                b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)    # reparten el ancho de la tarjeta
            fila.addWidget(b, 1 if nombre == "ficha_vista" else 0)
            if nombre != "ficha_vista" and (i % por_fila == por_fila - 1 or i == len(acciones) - 1):
                fila.addStretch(1)

    @staticmethod
    def _casilla(lay, accion, texto):
        c = QCheckBox(texto)
        c.setToolTip(accion.toolTip())
        c.setChecked(accion.isChecked())
        c.clicked.connect(lambda _=False: accion.trigger())
        accion.toggled.connect(c.setChecked)
        lay.addWidget(c)
        return c

    def _tarjeta_aspecto(self, lay):
        from .visor3d import ESTILOS
        menu = self.menus["visualizacion"]
        grupo = QActionGroup(self)
        self.estilos = {}
        fichas = {c: (nombre, ico, ayuda) for c, nombre, ico, ayuda in ESTILOS_FICHA}
        mas = dict(ESTILOS_MAS)
        for i, (clave, largo) in enumerate(ESTILOS.items()):
            nombre, ico, ayuda = fichas.get(clave) or (largo, None, mas[clave])
            a = self._de_vista(menu, nombre, ayuda, "estilo_visual", clave, grupo, ico)
            self._atajo(a, f"Ctrl+{i + 4}")
            self.estilos[clave] = a
        self._subtitulo(lay, "Cómo se ve la pieza")
        self._fila_de_botones(lay, [self.estilos[c] for c in fichas], "ficha_vista", Qt.ToolButtonTextUnderIcon,
                              temas.LADO_FICHA_VISTA)

        self._subtitulo(lay, "Luz")
        grupo = QActionGroup(self)
        self.luces = {clave: self._de_vista(menu, nombre, ayuda, "entorno", clave, grupo, ico)
                      for clave, nombre, ico, ayuda in LUCES}
        self._fila_de_botones(lay, list(self.luces.values()), "chip_vista", Qt.ToolButtonTextBesideIcon,
                              temas.LADO_PUNTO_LUZ)

        self._subtitulo(lay, "Suelo")

        def suelo(marcada):
            self.ctl.cambiar_vista("efecto:suelo", marcada)
            self.ctl.cambiar_vista("efecto:sombra_suelo", marcada)
        self.suelo = self._accion(menu, "Suelo con sombra", "El plano que apoya a la pieza, con su sombra.",
                                  lambda: self.ctl.valor_vista("efecto:suelo"), suelo)
        self.reflejo = self._de_vista(menu, "Reflejo en el suelo", "La pieza se refleja en el suelo.", "efecto:reflejo")
        self._casilla(lay, self.suelo, self.suelo.text())
        self._casilla(lay, self.reflejo, self.reflejo.text())

        self._subtitulo(lay, "Cámara")
        grupo = QActionGroup(self)
        self.camaras = {clave: self._de_vista(menu, nombre, ayuda, "camara", clave, grupo)
                        for clave, nombre, ayuda in CAMARAS}
        self._fila_de_botones(lay, list(self.camaras.values()), "chip_vista", Qt.ToolButtonTextOnly)

    def _tarjeta_rejilla(self, lay):
        menu, ctl = self.menus["rejilla"], self.ctl
        r = self.rejilla = {}
        r["rejilla"] = self._de_vista(menu, "Mostrar la rejilla", "La cuadrícula del piso de la vista.", "rejilla")
        r["forzar_rejilla"] = self._de_vista(menu, "Imán: los clics se pegan a la rejilla",
                                             "Los clics y puntos se pegan a los pasos de la rejilla.", "forzar_rejilla")
        r["incremental"] = self._de_vista(menu, "Mover las flechas de a saltos",
                                          "Al arrastrar las flechas y anillos de un comando, avanzan a saltos fijos.",
                                          "incremental")
        self._casilla(lay, r["rejilla"], r["rejilla"].text())
        self._casilla(lay, r["forzar_rejilla"], r["forzar_rejilla"].text())

        def fija():
            return ctl.visor.config.rejilla_fija is not None
        grupo = QActionGroup(self)
        r["auto"] = self._accion(menu, "Automático", "Los cuadros cambian con el zoom.",
                                 lambda: not fija() and not ctl.valor_vista("rejilla_bloqueada"),
                                 lambda _m: self._tamano(ctl.rejilla_automatica), grupo)
        r["bloqueada"] = self._accion(menu, "Dejar el tamaño de ahora", "Los cuadros dejan de cambiar con el zoom.",
                                      lambda: not fija() and ctl.valor_vista("rejilla_bloqueada"),
                                      lambda _m: self._tamano(ctl.cambiar_vista, "rejilla_bloqueada", True), grupo)
        r["elegir"] = self._accion(menu, "Elegir un tamaño…", "Cuánto mide cada cuadro.", fija,
                                   lambda _m: (menu.close(), self._tamano(ctl.parametros_rejilla)), grupo)
        fila = QHBoxLayout()
        fila.addWidget(QLabel("Tamaño de los cuadros"), 1)
        self.b_tamano = QToolButton(objectName="valor_vista")
        self.b_tamano.setToolTip(_ayuda("Tamaño de los cuadros", "Automático o fijo."))
        self.b_tamano.setPopupMode(QToolButton.InstantPopup)
        sub = QMenu(self.b_tamano)
        sub.setToolTipsVisible(True)
        sub.addActions([r["auto"], r["bloqueada"], r["elegir"]])
        self.b_tamano.setMenu(sub)
        fila.addWidget(self.b_tamano)
        lay.addLayout(fila)

        fila = QHBoxLayout()
        self._casilla(fila, r["incremental"], r["incremental"].text())
        fila.addStretch(1)
        r["incrementos"] = self._accion(menu, "Cuánto salta", "Distancia y ángulo de cada salto.",
                                        hacer=lambda _m: (menu.close(), ctl.definir_incrementos(), self._valores_rejilla()))
        self.b_saltos = QToolButton(objectName="valor_vista")
        self.b_saltos.setToolTip(r["incrementos"].toolTip())
        self.b_saltos.clicked.connect(r["incrementos"].trigger)
        fila.addWidget(self.b_saltos)
        lay.addLayout(fila)
        menu.aboutToShow.connect(self._valores_rejilla)
        self._valores_rejilla()

    def _tamano(self, funcion, *args):
        funcion(*args)
        self._valores_rejilla()

    def _valores_rejilla(self):
        c = self.ctl.visor.config
        self.b_tamano.setText("Fijo ▾" if c.rejilla_fija or c.rejilla_bloqueada else "Automático ▾")
        lineal, angular = c.incrementos
        self.b_saltos.setText(f"{lineal:g} mm · {angular:g}°")

    def _tarjeta_mas(self, lay):
        menu, ctl = self.menus["mas"], self.ctl
        lay.setSpacing(0)
        self.filas = {}

        def fila(clave, ico, texto, ayuda, pista=""):
            f = self.filas[clave] = FilaMenu(ico, texto, pista, ayuda)
            lay.addWidget(f)
            return f

        def cerrar_y(funcion):
            menu.close()
            funcion()
        fila("mirar", "vm_mirar", "Mirar una cara de frente",
             "Hacé clic en una cara plana o un plano para mirarlo de frente.").clicked.connect(
            lambda: cerrar_y(lambda: self.modos["mirar"].setChecked(True)))
        fila("zona", "vm_zona", "Acercar una zona", "Dibujá un rectángulo: lo que encierra llena la vista.").clicked.connect(
            lambda: cerrar_y(lambda: self.modos["ventana"].setChecked(True)))

        self.cuatro = ctl.acciones["cuatro_vistas"]
        f = fila("cuatro", "vm_cuatro", "Cuatro vistas", "Frente, arriba, derecha e isométrica a la vez.")
        f.setCheckable(True)
        f.clicked.connect(lambda _=False: cerrar_y(self.cuatro.trigger))
        limpia = ctl.acciones["inspeccion_limpia"]
        f = fila("pieza", "vm_pieza", "Ver solo la pieza",
                 "Oculta la rejilla y los paneles. Esc deja todo como estaba.")
        f.setCheckable(True)
        f.clicked.connect(lambda _=False: cerrar_y(limpia.trigger))
        self.pantalla = ctl.acciones["pantalla_completa"]
        fila("pantalla", "vm_pantalla", "Pantalla completa",
             "La ventana ocupa toda la pantalla.").clicked.connect(lambda: cerrar_y(self.pantalla.trigger))

        sub = QMenu(menu)
        sub.setToolTipsVisible(True)
        self.visibilidad = {}
        for clave, texto in VISIBILIDAD:
            ayuda = ("Marcar o desmarcar todo lo de esta lista." if clave == "todas"
                     else "Mostrar u ocultar este tipo de elemento en la vista.")
            a = self._de_vista(sub, texto, ayuda, f"visibilidad:{clave}")
            sub.addAction(a)
            if clave == "todas":
                sub.addSeparator()
            self.visibilidad[clave] = a
        self._submenu(fila("visibilidad", "vm_ojo", "Mostrar u ocultar", "Planos, ejes, puntos y bocetos.",
                           "planos, ejes, bocetos ▸"), sub)
        sub = self._sub_estilos = QMenu(menu)
        sub.setToolTipsVisible(True)
        sub.addActions([self.estilos[c] for c, _ayuda_estilo in ESTILOS_MAS])
        for clave, _ayuda_estilo in ESTILOS_MAS:
            sub.aboutToShow.connect(
                lambda a=self.estilos[clave], c=clave: a.setChecked(ctl.valor_vista("estilo_visual") == c))
        self._estilos_plugin = []
        sub.aboutToShow.connect(self._rellenar_estilos_plugin)
        self._submenu(fila("estilos", "vm_estilos", "Más estilos", "Los otros estilos y los de tus plugins.",
                           "los otros 3 ▸"), sub)

        def refrescar():
            from .ventana import texto_atajo
            for clave, accion in (("cuatro", self.cuatro), ("pantalla", self.pantalla), ("mirar", self.modos["mirar"]),
                                  ("zona", self.modos["ventana"])):       # la tecla elegida en Preferencias › Atajos
                self.filas[clave].pista.setText(texto_atajo(accion.shortcut().toString())
                                             .replace("Mayúsculas", "Mayús").replace("Control", "Ctrl"))
            self.filas["cuatro"].setChecked(bool(ctl.valor_vista("vistas_multiples")))
            self.cuatro.setChecked(bool(ctl.valor_vista("vistas_multiples")))
            self.filas["pieza"].setChecked(limpia.isChecked())
        menu.aboutToShow.connect(refrescar)

    @staticmethod
    def _submenu(fila, sub):
        fila.clicked.connect(lambda: sub.popup(fila.mapToGlobal(QPoint(fila.width(), 0))))

    def abrir(self, clave):
        """La tecla de Aspecto, Rejilla o Más: abre su tarjeta arriba del botón."""
        menu, boton = self.menus[clave], self._de_tarjeta[clave] if self.abierta else self.solapa
        menu.popup(boton.mapToGlobal(QPoint(0, -menu.sizeHint().height())))

    def cuatro_vistas(self, marcada):
        self.ctl.cambiar_vista("vistas_multiples", marcada)
        self.cuatro.setChecked(bool(self.ctl.valor_vista("vistas_multiples")))      # en un boceto no se puede

    def _rellenar_estilos_plugin(self):
        """SDK 1.60: los estilos visuales que declaran los plugins van al final de «Más estilos»; se rearman al abrirlo
        porque un plugin puede cargarse o quitarse con la ventana abierta."""
        from .. import sdk
        for a in self._estilos_plugin:
            self._sub_estilos.removeAction(a)
            a.deleteLater()
        self._estilos_plugin = []
        if not sdk.ESTILOS_VISUALES:
            return
        from ..nucleo.render_estilos import ESTILOS as ESTILOS_API
        actual = ((self.ctl.doc.espacios.get("visor") or {}).get("estilo") or {}).get("plugin")
        self._estilos_plugin.append(self._sub_estilos.addSeparator())
        for clave, e in sdk.ESTILOS_VISUALES.items():
            a = self._sub_estilos.addAction(e["titulo"])
            a.setCheckable(True)
            p = e["params"]       # si la persona eligió después otro estilo o entorno a mano, ya no está en uso
            a.setChecked(clave == actual and ESTILOS_API.get(p.get("style"), self.ctl.valor_vista("estilo_visual"))
                         == self.ctl.valor_vista("estilo_visual")
                         and p.get("environment", self.ctl.valor_vista("entorno")) == self.ctl.valor_vista("entorno"))
            a.setToolTip(f"<b>{e['titulo']}</b><br>Estilo del plugin {e['plugin']}. Se guarda con el archivo.")
            a.triggered.connect(lambda _=False, c=clave: self.ctl.estilo_de_plugin(c))
            self._estilos_plugin.append(a)

    # ------------------------------------------------------------ acciones
    def _ayuda_ver_todo(self):
        tecla = self.ctl.acciones["ajustar"].shortcut().toString()
        self.ver_todo.setToolTip(_ayuda("Ver todo", "Encuadra toda la pieza (o el boceto abierto)."
                                        + (f" ({tecla})" if tecla else "")))

    def _ver_todo(self):
        self.ctl.acciones["ajustar"].trigger()
        if self.ctl.area.multiples:
            for v in self.ctl.area.extras:
                v.encuadrar()

    # ------------------------------------------------------------ modos de navegación
    def _modo(self, modo, activo):
        if modo == "mirar" and activo and self.ctl.mirar_a():
            self.modos["mirar"].setChecked(False)      # en un boceto, "Mirar a" mira el plano directamente
            return
        if activo:
            self.visor.set_modo(modo)
        elif self.visor.modo == modo:
            self.visor.set_modo(None)

    def vigilar(self, visor):
        """B-2532: una vista nueva (cuatro vistas) sigue a la herramienta activa y puede salir de ella."""
        visor.modo_cambiado.connect(lambda modo, v=visor: self._sincronizar_modo(v, modo))
        visor.mirar_sin_cara.connect(self._sin_cara)
        visor.set_modo(self.modo_activo)

    def _sin_cara(self):
        """P-673: «Mirar a» tocando donde no hay una cara plana: el cartel lo dice en vez de no hacer nada."""
        self.cartel.texto.setText("⚠ Ahí no hay una cara plana ·")
        self.ctl.area.reubicar()

    def _sincronizar_modo(self, origen, modo):
        if self._propagando:
            return
        activo = modo if modo in self.modos else None
        if activo or self.modo_activo:        # las demás vistas toman (o sueltan) la herramienta
            self._propagando = True
            try:
                for v in (self.visor, *self.ctl.area.extras):
                    if v is not origen:
                        v.set_modo(activo)
            finally:
                self._propagando = False
        cambio, self.modo_activo = activo != self.modo_activo, activo
        for clave, a in self.modos.items():
            if a.isChecked() != (clave == activo):
                a.setChecked(clave == activo)
        if cambio:            # elegir un plano o seleccionar (otros modos del visor) no mueve nada
            if activo:
                self.cartel.texto.setText(f"{self._textos[activo]} ·")
            self.ctl.area.reubicar()

    def set_estilo(self, clave):
        if clave in self.estilos:
            self.estilos[clave].setChecked(True)
