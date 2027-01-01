"""Las partes del panel del Asistente (ui/asistente.py): la barra de título (se arrastra la ventana desde ahí), la
elección de IA, modelo y «Cuánto piensa», y la tarjeta «Falta elegir una IA» con la clave (P-675…P-677).

La clave solo pasa del campo tapado a `llavero.guardar`: no va a preferencias, al chat ni a ningún mensaje.
"""
from PySide6.QtCore import QSize, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QBoxLayout, QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
                               QSizePolicy, QToolButton, QVBoxLayout, QWidget)

from .. import llavero
from ..asistente import config, modelos
from ..asistente.mensajes import detalle, para_mostrar
from ..asistente.proveedores import agente_local
from ..asistente.proveedores.anthropic import CON_ESFUERZO
from . import basura, iconos, temas

# Páginas oficiales de instalación (comprobadas el 2026-12-31). OmniCAD las abre; no instala nada.
PAGINAS = {"claude_code": "https://code.claude.com/docs/en/setup",
           "codex": "https://learn.chatgpt.com/docs/codex/cli",
           "opencode": "https://opencode.ai/docs/"}
CUENTA_DE = {"claude_code": "usa tu cuenta de Claude", "codex": "usa tu cuenta de ChatGPT",
             "opencode": "tiene modelos gratis"}
SERVICIOS = {"anthropic": "Claude", "openai": "OpenAI", "openrouter": "OpenRouter"}
ESFUERZOS = (("low", "Rápido", "Contesta antes; para pedidos simples."), ("medium", "Normal", "Lo de siempre."),
             ("high", "A fondo", "Piensa más: tarda y gasta más."))
NO_PIENSA = "No disponible: esta IA no lo tiene."


def texto_del_boton(boton, texto):
    boton.setText(texto)
    boton.setAccessibleName(texto)


def _combo():
    c = QComboBox()
    c.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
    c.setMinimumContentsLength(6)          # un nombre largo no ensancha el panel
    c.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
    return c


class BarraTitulo(QWidget):
    """«Asistente» · Nuevo · Historial · Pegar/Soltar · ✕. Lo que no es botón deja pasar el mouse al panel, que así
    se arrastra desde acá; también en Windows lleva el color de la app (no hay barra blanca del sistema)."""

    def __init__(self, aviso):
        super().__init__(objectName="barra_asistente")
        self.setAttribute(Qt.WA_StyledBackground, True)
        h = QHBoxLayout(self)
        h.setContentsMargins(10, 5, 5, 5)
        h.setSpacing(2)
        self.titulo = QLabel("Asistente", objectName="titulo_asistente", toolTip=aviso)
        temas.poner_rol(self.titulo, "titulo")
        h.addWidget(self.titulo)
        h.addStretch(1)

        def boton(nombre, texto, icono, ayuda):
            b = QToolButton(objectName=nombre, autoRaise=True, toolTip=ayuda, iconSize=QSize(18, 18))
            if icono:
                b.setIcon(iconos.icono(icono))
            texto_del_boton(b, texto)
            b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon if icono else Qt.ToolButtonTextOnly)
            h.addWidget(b)
            return b

        self.b_nuevo = boton("nuevo_asistente", "Nuevo", "chat_nuevo", "<b>Nuevo</b><br>Chat nuevo: empieza de cero.")
        self.b_chat = boton("historial_asistente", "Historial", "chat_historial",
                            "<b>Historial</b><br>Tus chats guardados, prompts e instrucciones.")
        self.b_chat.setPopupMode(QToolButton.InstantPopup)
        self.b_pegar = boton("pegar_asistente", "Pegar", "pegar_costado", "")
        self.b_cerrar = boton("cerrar_asistente", "✕", "",
                              "<b>Cerrar</b><br>Cierra el Asistente (Ctrl+Mayús+A lo vuelve a abrir).")
        self.suelta(True)

    def minimumSizeHint(self):          # el panel toma esto de la barra: con los textos ensancharía la ventana
        return QSize(120, super().minimumSizeHint().height())

    def suelta(self, si):
        texto_del_boton(self.b_pegar, "Pegar" if si else "Soltar")
        self.b_pegar.setIcon(iconos.icono("pegar_costado" if si else "soltar_ventana"))
        self.b_pegar.setToolTip("<b>Pegar</b><br>Lo pega al costado de la ventana." if si else
                                "<b>Soltar</b><br>Lo suelta como ventana para moverla.")
        self.ajustar()

    def ajustar(self):
        """En angosto quedan los íconos; «Pegar»/«Soltar» conserva el texto mientras entre."""
        botones = (self.b_nuevo, self.b_chat, self.b_pegar)
        for b in botones:
            b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        for b in botones:
            if self.layout().sizeHint().width() <= self.width():
                return
            b.setToolButtonStyle(Qt.ToolButtonIconOnly)
            self.layout().invalidate()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.ajustar()


class SeccionIA(QWidget):
    """«Con qué IA», «Modelo» y «Cuánto piensa». Lee y escribe las mismas preferencias que Preferencias › Asistente
    IA. La detección de programas y las listas de modelos van en un hilo."""
    cambiado = Signal()
    _detectado = Signal(object)
    _listados = Signal(object, object)

    def __init__(self, prefs):
        super().__init__(objectName="ia_asistente")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.prefs = prefs
        self.rutas = None             # {tipo: ruta o None}; None mientras no se miró la PC
        self._pedido = None
        self._refrescar = False
        self._rutas_pedidas = None
        self._lista = {"modelos": [], "variantes": {}, "motivo": ""}
        g = QGridLayout(self)
        g.setContentsMargins(0, 0, 0, 0)
        g.setVerticalSpacing(3)
        g.setHorizontalSpacing(8)
        self.ia, self.modelo = _combo(), _combo()
        self.ia.setObjectName("elegir_ia")
        self.modelo.setObjectName("elegir_modelo")
        for col, (texto, combo) in enumerate((("Con qué IA", self.ia), ("Modelo", self.modelo))):
            etiqueta = QLabel(texto)
            temas.poner_rol(etiqueta, "tenue")
            etiqueta.setBuddy(combo)
            g.addWidget(etiqueta, 0, col)
            g.addWidget(combo, 1, col)
            g.setColumnStretch(col, 2 + col)          # los nombres de modelo son más largos
        piensa = QLabel("Cuánto piensa")
        temas.poner_rol(piensa, "tenue")
        self.piensa = piensa
        fila = QHBoxLayout()
        fila.setSpacing(4)
        self.chips = {}
        for valor, texto, ayuda in ESFUERZOS:
            b = QPushButton(texto, objectName="chip_asistente", checkable=True, autoDefault=False)
            b.setProperty("ayuda", f"<b>{texto}</b><br>{ayuda}")
            b.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
            b.setMinimumWidth(40)
            b.clicked.connect(lambda _=False, v=valor: self._elegir_esfuerzo(v))
            fila.addWidget(b)
            self.chips[valor] = b
        fila.addStretch(1)
        self.pastillas = fila
        self._apilado = None
        self.caja_piensa = QGridLayout()
        self.caja_piensa.setSpacing(3)
        g.addLayout(self.caja_piensa, 2, 0, 2, 2)
        self._acomodar()
        self.nota = QLabel(wordWrap=True, objectName="nota_esfuerzo")
        temas.poner_rol(self.nota, "tenue")
        g.addWidget(self.nota, 4, 0, 1, 2)
        self.fila_clave = QWidget(objectName="fila_clave")
        h = QHBoxLayout(self.fila_clave)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(4)
        self.estado_clave = QLabel(wordWrap=True, objectName="estado_clave_asistente")
        temas.poner_rol(self.estado_clave, "tenue")
        self.b_cambiar = QPushButton("Cambiar", objectName="cambiar_clave", autoDefault=False,
                                     toolTip="<b>Cambiar</b><br>Pegar otra clave.")
        self.b_borrar = QPushButton("Borrar", objectName="borrar_clave", autoDefault=False,
                                    toolTip="<b>Borrar</b><br>Borra la clave guardada en OmniCAD.")
        h.addWidget(self.estado_clave, 1)
        h.addWidget(self.b_cambiar)
        h.addWidget(self.b_borrar)
        g.addWidget(self.fila_clave, 5, 0, 1, 2)
        self.ia.activated.connect(self._elegir_ia)
        self.modelo.activated.connect(self._elegir_modelo)
        self.b_borrar.clicked.connect(self._borrar_clave)
        self._detectado.connect(self._llego_deteccion)
        self._listados.connect(self._llegaron_modelos)

    def _acomodar(self):
        apilado = self.width() < 340 or self.fontMetrics().horizontalAdvance("Cuánto piensa A fondo Rápido Normal") + 90 > self.width()
        if apilado == self._apilado:
            return
        self._apilado = apilado
        self.caja_piensa.removeWidget(self.piensa)
        self.caja_piensa.removeItem(self.pastillas)
        self.caja_piensa.addWidget(self.piensa, 0, 0)
        self.caja_piensa.addLayout(self.pastillas, *((1, 0) if apilado else (0, 1)))
        self.caja_piensa.setColumnStretch(0 if apilado else 1, 1)
        self.caja_piensa.setColumnStretch(1 if apilado else 0, 0)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._acomodar()

    # ------------------------------------------------------------ estado
    @property
    def proveedor(self):
        p = self.prefs["asistente/proveedor"]
        return p if p in config.PROVEEDORES else config.DEFECTOS["proveedor"]

    def lista(self, proveedor):
        """True si ese proveedor está para usarse: programa instalado, o clave puesta (el local no pide)."""
        if proveedor in config.AGENTES_LOCALES:
            return self.rutas is None or bool(self.rutas.get(proveedor))
        return config.variable_clave(proveedor) is None or config.clave_definida(proveedor)

    def alguna(self):
        return any(self.rutas.values() if self.rutas else [True]) or any(map(config.clave_definida, SERVICIOS))

    def buscar(self, de_nuevo=False):
        """Mira qué programas de IA hay (y con `de_nuevo` vuelve a preguntar todo: clave, listas y versiones)."""
        if de_nuevo:
            agente_local.codex_de_la_store.cache_clear()
            agente_local.opencode_ayuda.cache_clear()
            llavero.olvidar()
            self._pedido, self._refrescar = None, True
        rutas = self._rutas_pedidas = self._rutas_escritas()

        def mirar():
            encontradas = modelos.detectar_clis(rutas)
            try:
                self._detectado.emit(encontradas)
            except RuntimeError:        # se cerró la ventana mientras buscaba
                pass

        basura.hilo(mirar, name="asistente-buscar").start()

    def _rutas_escritas(self):
        return {t: self.prefs[f"asistente/ruta_{t}"] for t in config.AGENTES_LOCALES}

    def _llego_deteccion(self, rutas):
        self.rutas = rutas
        self.mostrar()
        self.cambiado.emit()

    def mostrar(self):
        """Vuelve a armar lo que se ve según las preferencias."""
        if self._rutas_pedidas not in (None, self._rutas_escritas()):
            self.buscar()               # en Preferencias cambió dónde está un programa
        actual = self.proveedor
        self.ia.blockSignals(True)
        self.ia.clear()
        for clave in (*config.AGENTES_LOCALES, *(p for p in config.PROVEEDORES if p not in config.AGENTES_LOCALES)):
            datos = config.PROVEEDORES[clave]
            nombre = datos[0].split(" (tu ")[0].replace(" por API", " API")
            falta_programa = clave in config.AGENTES_LOCALES and not self.lista(clave)
            if falta_programa:
                nombre += " — no instalado"
            elif clave in SERVICIOS and not config.clave_definida(clave):
                nombre += " — sin clave"
            elif self.rutas is not None:
                nombre += " ✓" if clave == actual else ""
            self.ia.addItem(nombre, clave)
            if falta_programa:
                self.ia.model().item(self.ia.count() - 1).setEnabled(False)
        self.ia.setCurrentIndex(self.ia.findData(actual))
        self.ia.setToolTip(self.ia.currentText())
        self.ia.blockSignals(False)
        self._mostrar_modelos()
        origen = config.origen_clave(actual)
        self.fila_clave.setVisible(origen is not None)
        if origen:
            self.estado_clave.setText({"llavero": "Clave guardada en el llavero.",
                                       "sesion": "Clave solo hasta cerrar OmniCAD.",
                                       "entorno": f"Clave de la variable {config.variable_clave(actual)}."}[origen])
            self.b_borrar.setVisible(origen != "entorno")
        if self.isVisible():
            self._pedir_modelos()

    def _mostrar_modelos(self):
        elegido = (self.prefs["asistente/modelo"] or "").strip()
        nombres = list(self._lista["modelos"]) if self._pedido and self._pedido[0] == self.proveedor else []
        if elegido and elegido not in nombres:
            nombres.insert(0, elegido)
        self.modelo.blockSignals(True)
        self.modelo.clear()
        self.modelo.addItem("El de siempre", "")
        for n in nombres:
            self.modelo.addItem(n.removeprefix("opencode/"), n)       # P-654: el prefijo repetido cortaba el nombre
        poner_en_gris(self.modelo, self._lista.get("no_van") or [])
        self.modelo.setCurrentIndex(max(self.modelo.findData(elegido), 0))
        fabrica = config.PROVEEDORES[self.proveedor][2]
        motivo = self._lista["motivo"] if self._pedido and self._pedido[0] == self.proveedor else ""
        self.modelo.setToolTip("<br>".join(t for t in (
            elegido or (f"El de siempre: {fabrica}" if fabrica else "El que use el programa."),
            f"No pude traer la lista: {para_mostrar(motivo)}" if motivo else "", detalle(motivo)) if t))
        self.modelo.blockSignals(False)
        self._mostrar_chips()

    def _mostrar_chips(self):
        p, modelo = self.proveedor, (self.prefs["asistente/modelo"] or "").strip()
        valor = (self.prefs["asistente/variante"] or "").strip()
        if p == "claude_code":
            posibles = () if modelos.SIN_ESFUERZO.search(modelo) else ("low", "medium", "high")
        elif p == "anthropic":
            posibles = ("low", "medium", "high") if CON_ESFUERZO.match(modelo or config.PROVEEDORES[p][2]) else ()
        elif p in ("codex", "opencode"):
            variantes = self._lista["variantes"] if self._pedido and self._pedido[0] == p else {}
            posibles = variantes.get(modelo) or (("low", "medium", "high") if p == "codex" else ())
        else:
            posibles = ()
        puede = self.lista(p)
        self.modelo.setEnabled(puede)
        for clave, b in self.chips.items():
            hay = puede and clave in posibles
            b.setEnabled(hay)
            b.setChecked(hay and clave == (valor or "medium"))
            b.setToolTip(b.property("ayuda") if hay else NO_PIENSA)
        otro = valor and valor not in self.chips and posibles
        self.nota.setText(f"En Preferencias elegiste «{valor}»." if otro else
                          NO_PIENSA if puede and len(set(posibles) & set(self.chips)) < 3 else "")
        if p == "opencode" and self._lista["modelos"] and self._lista["modelos"] == self._lista.get("no_van"):
            self.nota.setText("OpenCode solo tiene modelos gratis y no los deja usar desde OmniCAD. Conectá una cuenta: "
                              "abrí una terminal, corré «opencode» y escribí /connect.")      # P-655: usuario nuevo
        self.nota.setVisible(bool(self.nota.text()))

    # ------------------------------------------------------------ elegir
    def _guardar(self, modelo=None, variante=None):
        p = self.proveedor
        if modelo is not None:
            self.prefs["asistente/modelo"] = self.prefs[f"asistente/modelo_{p}"] = modelo
        if variante is not None:
            self.prefs["asistente/variante"] = self.prefs[f"asistente/variante_{p}"] = variante

    def elegir(self, proveedor):
        """Pasa a otra IA: deja guardado el modelo y el esfuerzo de la de antes y pone los de esta (B-1049)."""
        if proveedor != self.proveedor:
            self._guardar(self.prefs["asistente/modelo"], self.prefs["asistente/variante"])
            modelo, variante = self.prefs[f"asistente/modelo_{proveedor}"], self.prefs[f"asistente/variante_{proveedor}"]
            anterior = self.proveedor                  # la dirección propia es de cada una: se guarda, no se pierde
            self.prefs[f"asistente/base_url_{anterior}"] = self.prefs["asistente/base_url"]
            self.prefs["asistente/base_url"] = self.prefs[f"asistente/base_url_{proveedor}"]
            self.prefs["asistente/modelo"], self.prefs["asistente/variante"] = modelo, variante
        self.prefs["asistente/proveedor"] = proveedor
        self.mostrar()
        self.cambiado.emit()

    def _elegir_ia(self, i):
        self.elegir(self.ia.itemData(i))

    def _elegir_modelo(self, i):
        self._guardar(modelo=self.modelo.itemData(i))
        self._mostrar_modelos()
        self.cambiado.emit()

    def _elegir_esfuerzo(self, valor):
        self._guardar(variante=valor)
        self._mostrar_chips()

    def _borrar_clave(self):
        ok = llavero.borrar(self.proveedor)
        self._pedido = None
        self.mostrar()
        if not ok:
            self.fila_clave.show()
            self.estado_clave.setText("⚠ No la pude borrar del llavero: borrala desde el sistema.")
        self.cambiado.emit()

    # ------------------------------------------------------------ lista de modelos
    def _pedir_modelos(self):
        p = self.proveedor
        ruta = self.prefs[f"asistente/ruta_{p}"] if p in config.AGENTES_LOCALES else ""
        pedido = (p, ruta, self.prefs["asistente/base_url"], config.origen_clave(p))
        # B-2618: una lista que falló se vuelve a pedir la próxima vez que se muestra el panel
        if (pedido == self._pedido and not self._lista["motivo"]) or not self.lista(p):
            return
        self._pedido, self._lista = pedido, {"modelos": [], "variantes": {}, "motivo": ""}

        refrescar, self._refrescar = self._refrescar, False

        def listar():
            resultado = modelos.modelos_disponibles(p, ruta, pedido[2], refrescar=refrescar)
            try:
                self._listados.emit(pedido, resultado)
            except RuntimeError:
                pass

        basura.hilo(listar, name="asistente-modelos").start()

    def _llegaron_modelos(self, pedido, resultado):
        if pedido == self._pedido:
            self._lista = resultado
            self._mostrar_modelos()

    def showEvent(self, e):
        super().showEvent(e)
        self.mostrar()


def poner_en_gris(combo, no_van):
    """P-655: los modelos que esa IA rechaza desde OmniCAD se ven, pero no se pueden elegir. P-746: un renglón
    antes del primero dice por qué y qué hacer, sin tener que pasar el mouse."""
    grises = sorted(i for i in map(combo.findData, no_van) if i >= 0)
    for i in grises:
        combo.model().item(i).setEnabled(False)
        combo.setItemData(i, "No disponible: OpenCode no lo deja usar desde OmniCAD.", Qt.ToolTipRole)
    if grises:
        hay_otro = any(combo.itemData(i) and combo.itemData(i) not in no_van for i in range(combo.count()))
        # empieza con «↓»: la lista escribible de Preferencias no lo autocompleta al teclear
        combo.insertItem(grises[0], "↓ En gris no andan acá: " + ("elegí uno de arriba" if hay_otro else
                                                                  "conectá una cuenta"))
        combo.model().item(grises[0]).setEnabled(False)
        combo.view().setMinimumWidth(combo.view().sizeHintForColumn(0) + 24)


class TarjetaFaltaIA(QFrame):
    """Primera vez, o la IA elegida no está lista: qué falta y cómo resolverlo ahí mismo (P-677)."""
    buscar = Signal()
    guardada = Signal(str, bool)     # (servicio, quedó en el llavero)
    abrio_formulario = Signal()

    def __init__(self):
        super().__init__(objectName="tarjeta_ia")
        self.setMinimumWidth(90)         # en angosto los botones bajan (resizeEvent) en vez de cortarse
        self._con_boton = []             # (fila, lo que mide su texto) de cada «texto · botón»
        v = QVBoxLayout(self)
        v.setContentsMargins(10, 8, 10, 8)
        v.setSpacing(5)
        titulo = QLabel("Falta elegir una IA")
        temas.poner_rol(titulo, "titulo")
        v.addWidget(titulo)
        self.frase = QLabel(wordWrap=True)
        v.addWidget(self.frase)
        self.filas = {}
        for tipo in config.AGENTES_LOCALES:
            nombre = config.PROVEEDORES[tipo][0].split(" (tu ")[0]
            self.filas[tipo] = self._fila(v, nombre, f"No instalado · {CUENTA_DE[tipo]}", "Cómo se instala",
                                          f"como_{tipo}", "Abre la página oficial; OmniCAD no instala nada.")
            self.filas[tipo].boton.clicked.connect(
                lambda _=False, url=PAGINAS[tipo]: QDesktopServices.openUrl(QUrl(url)))
        self.fila_clave = self._fila(v, "Tengo una clave", "De Claude, OpenAI u OpenRouter", "Pegar la clave",
                                     "pegar_clave", "Se guarda en el llavero del sistema.")
        self.fila_clave.boton.clicked.connect(lambda: self.pedir_clave())
        self.formulario = QWidget(objectName="formulario_clave")
        f = QVBoxLayout(self.formulario)
        f.setContentsMargins(0, 0, 0, 0)
        f.setSpacing(4)
        self.servicio = _combo()
        for clave, nombre in SERVICIOS.items():
            self.servicio.addItem(nombre, clave)
        self.servicio.setAccessibleName("Servicio de la clave")
        self.clave = QLineEdit(objectName="campo_clave", echoMode=QLineEdit.Password,
                               placeholderText="Pegá la clave acá")
        self.clave.setAccessibleName("Clave")
        self.b_guardar = QPushButton("Guardar", objectName="guardar_clave", autoDefault=False)
        for w in (self.servicio, self.clave):
            f.addWidget(w)
        f.addWidget(self.b_guardar, 0, Qt.AlignRight)
        v.addWidget(self.formulario)
        self.error = QLabel(wordWrap=True, objectName="error_clave")
        temas.poner_rol(self.error, "error")
        v.addWidget(self.error)
        self.b_guardar.clicked.connect(self._guardar)
        self.clave.returnPressed.connect(self._guardar)
        pie = QLabel("Después de instalar, tocá «Buscar de nuevo».", wordWrap=True)
        temas.poner_rol(pie, "tenue")
        pie.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.b_buscar = QPushButton("Buscar de nuevo", objectName="boton_primario", autoDefault=False,
                                    toolTip="<b>Buscar de nuevo</b><br>Vuelve a mirar qué IA hay en esta PC.")
        self.b_buscar.clicked.connect(self.buscar.emit)
        abajo = QBoxLayout(QBoxLayout.LeftToRight)
        abajo.addWidget(pie, 1)
        abajo.addWidget(self.b_buscar, 0, Qt.AlignRight)
        v.addLayout(abajo)
        self._con_boton.append((abajo, self.b_buscar, 110))
        self.cerrar_formulario()

    def _fila(self, v, titulo, detalle, texto, nombre, ayuda):
        fila = QWidget(objectName="fila_ia")
        fila.setAttribute(Qt.WA_StyledBackground, True)
        h = QBoxLayout(QBoxLayout.LeftToRight, fila)
        h.setContentsMargins(0, 0, 0, 0)
        textos = QVBoxLayout()
        textos.setSpacing(0)
        for texto_fila, rol in ((titulo, None), (detalle, "tenue")):
            etiqueta = QLabel(texto_fila, wordWrap=True)
            etiqueta.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            etiqueta.ensurePolished()
            etiqueta.setMinimumWidth(etiqueta.fontMetrics().horizontalAdvance("Claude Code") + 12)   # el nombre, entero
            if rol:
                temas.poner_rol(etiqueta, rol)
            textos.addWidget(etiqueta)
        fila.boton = QPushButton(texto, objectName=nombre, autoDefault=False, toolTip=ayuda)
        h.addLayout(textos, 1)
        h.addWidget(fila.boton, 0, Qt.AlignVCenter | Qt.AlignLeft)
        v.addWidget(fila)
        self._con_boton.append((h, fila.boton, 110))
        return fila

    def resizeEvent(self, e):
        super().resizeEvent(e)
        for fila, boton, texto in self._con_boton:
            entra = self.width() >= texto * self.fontMetrics().height() // 15 + boton.sizeHint().width() + 30
            fila.setDirection(QBoxLayout.LeftToRight if entra else QBoxLayout.TopToBottom)

    def mostrar(self, rutas, alguna):
        self.frase.setText("La que elegiste no está lista. Elegí otra arriba o:" if alguna else
                           "En esta PC no encontré ninguna. Elegí una:")
        for tipo, fila in self.filas.items():
            fila.setVisible(rutas is not None and not rutas.get(tipo))

    def pedir_clave(self, servicio=""):
        if servicio:
            self.servicio.setCurrentIndex(self.servicio.findData(servicio))
        self.formulario.show()
        self.fila_clave.hide()
        self.clave.setFocus()
        self.abrio_formulario.emit()

    def cerrar_formulario(self):
        self.clave.clear()
        self.error.hide()
        self.formulario.hide()
        self.fila_clave.show()

    def _guardar(self):
        servicio = self.servicio.currentData()
        try:
            en_llavero = llavero.guardar(servicio, self.clave.text())
        except ValueError as e:
            self.error.setText(f"✖ {e}")
            self.error.show()
            return
        self.cerrar_formulario()
        self.guardada.emit(servicio, en_llavero)
