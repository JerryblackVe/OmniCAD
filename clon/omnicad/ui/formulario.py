# -*- coding: utf-8 -*-
"""
Piezas comunes de los formularios de herramientas: lo que comparten los paneles de comando (`ui/comando.py`) y los
paneles de boceto (patrón, simetría…). Sin lógica geométrica: solo cómo se presentan las cosas.

  - `ANCHOS`: ancho fijo del panel según su complejidad (no depende de la etiqueta más larga ni cambia al teclear).
  - `describir_ref` / `describir_seleccion`: qué se ve en una fila de selección («Cara +Z · Caja1», «3 aristas · Caja1»)
    sin tocar la referencia geométrica que se guarda.
  - `Seccion`: grupo plegable de opciones poco frecuentes, con resumen de lo que hay activo cuando está cerrada.
  - `TIPOS_MENSAJE`: los cinco estados que muestra el pie (instrucción, inválido, advertencia, calculando, error).
  - `armar_cabecera` / `fila_mensaje` / `poner_mensaje` / `armar_estado`: la cabecera movible (ícono, título, botones y ✕) y la línea de
    estado con símbolo que usan TODOS los paneles de herramienta (comando, patrón, simetría, escala/mover y carácter).
"""
import math

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QValidator
from PySide6.QtWidgets import QDoubleSpinBox, QGridLayout, QHBoxLayout, QLabel, QSpinBox, QSizePolicy, QToolButton, QVBoxLayout, QWidget

from . import temas
from .superposiciones import CabeceraMovible


class NumeroEntero(QSpinBox):
    """B-2092: queda lo que la persona teclea, aunque no valga (el QSpinBox de Qt descarta dígitos y vuelve al valor
    anterior); el valor no cambia y la tarjeta dice por qué (`motivo`). Flechas, rueda y `setValue` siguen como siempre."""
    _crudo = None      # lo tecleado que no es un entero dentro de los topes
    evaluar = None     # P-684: texto -> entero (ValueError con el motivo); con esto también se teclean cuentas y parámetros
    al_escribir = None   # P-684: (texto o entero) -> None; recibe lo tecleado cuando hay `evaluar`

    def __init__(self, **kw):
        super().__init__(**kw)
        self.lineEdit().textEdited.connect(self._tecleado)     # llega antes de que Qt mire el texto

    def _entero(self, texto):
        try:
            n = int(texto)
        except ValueError:
            return None
        return n if self.minimum() <= n <= self.maximum() else None

    def validate(self, texto, pos):
        return (QValidator.Intermediate if self._entero(texto) is None else QValidator.Acceptable), texto, pos

    def valueFromText(self, texto):
        n = self._entero(texto)
        return self.value() if n is None else n

    def textFromValue(self, valor):
        return super().textFromValue(valor) if self._crudo is None else self._crudo

    def setValue(self, valor):
        self._crudo = None
        super().setValue(valor)

    def poner(self, valor):
        """Un número o, con `evaluar`, la cuenta escrita («n», «2*3»): la cuenta queda a la vista tal cual."""
        if isinstance(valor, str) and self.evaluar is not None and self._entero(valor) is None:
            self._crudo = valor
            self.lineEdit().setText(valor)
        else:
            self.setValue(round(float(valor)))

    def dato(self):
        """Lo que guarda la tarjeta: la cuenta escrita o el entero que se ve."""
        return self.value() if self._crudo is None or self.evaluar is None else self._crudo

    def stepBy(self, pasos):
        if self._crudo is not None and self.evaluar is not None:      # las flechas siguen desde lo que da la cuenta
            try:
                super().setValue(self.evaluar(self._crudo))
            except ValueError:
                pass
        self._crudo = None
        super().stepBy(pasos)
        if self.al_escribir is not None:
            self.al_escribir(self.value())

    def motivo(self):
        if self._crudo is None:
            return None
        if self.evaluar is not None and self._crudo.strip():
            try:
                self.evaluar(self._crudo)
                return None
            except ValueError as exc:
                return str(exc)
        return f"un entero de {self.minimum()} a {self.maximum()}"

    def _tecleado(self, texto):
        self._crudo = None if self._entero(texto) is not None else texto
        if self.al_escribir is not None:
            self.al_escribir(texto if self._crudo is not None else int(texto))
        panel = self.parentWidget()
        while panel is not None and not hasattr(panel, "revisar_enteros"):
            panel = panel.parentWidget()
        if panel is not None:
            panel.revisar_enteros()


class NumeroDecimal(QDoubleSpinBox):
    """Campo de valor que acepta el punto y la coma decimal («45.5» y «45,5»), sea cual sea la configuración regional.
    `excedido(máximo)` avisa cuando se teclea un valor mayor que el máximo (el campo rechaza el dígito: B-728)."""
    excedido = Signal(float)
    insuficiente = Signal(float)    # se tecleó un valor menor que el mínimo (0 o negativo): Qt lo revertía en silencio (B-783)

    def fixup(self, texto):
        if self.valueFromText(texto) < self.minimum():
            self.insuficiente.emit(self.minimum())
        super().fixup(texto)

    def validate(self, texto, pos):
        estado, nuevo, pos = super().validate(texto, pos)
        if estado == QValidator.Invalid and self.valueFromText(texto) > self.maximum():
            self.excedido.emit(self.maximum())
        elif estado == QValidator.Invalid and "-" in texto and self.minimum() >= 0:      # el «-» se rechaza: avisar
            self.insuficiente.emit(self.minimum())
        if estado == QValidator.Invalid:        # el separador de la otra convención
            otro = texto.replace(",", ".") if "," in texto else texto.replace(".", ",")
            estado2, nuevo2, pos2 = super().validate(otro, pos)
            if estado2 != QValidator.Invalid:
                return estado2, nuevo2, pos2
        return estado, nuevo, pos

    def valueFromText(self, texto):
        limpio = texto.replace(self.suffix(), "").replace(self.prefix(), "").strip().replace(",", ".")
        try:
            return float(limpio)
        except ValueError:
            return super().valueFromText(texto)


# Ancho del panel (px) por complejidad: formulario corto, normal (la mayoría) y con tablas o filas anchas.
ANCHOS = {"simple": 320, "normal": 360, "ancho": 460}
# Etiqueta y columna de los campos: iguales en todos los paneles para que las filas se alineen entre herramientas.
ANCHO_ETIQUETA = 124

# tipo de mensaje → (símbolo, color del tema). El símbolo acompaña al color: no se depende solo de él.
TIPOS_MENSAJE = {"instruccion": ("➜", "enlace"), "invalido": ("✖", "error"), "aviso": ("⚠", "aviso"),
                 "calculando": ("⏳", "texto_tenue"), "error": ("✖", "error")}

_GEOM_CARA = {"plano": "plana", "cilindro": "cilíndrica", "cono": "cónica", "esfera": "esférica", "toro": "toroidal",
              "otra": "libre"}
_GEOM_ARISTA = {"linea": "recta", "circulo": "circular", "elipse": "elíptica", "otra": "curva"}
_PLURAL = {"cara": "caras", "arista": "aristas", "vertice": "vértices", "cuerpo": "cuerpos", "perfil": "perfiles",
           "curva_boceto": "curvas de boceto", "punto_boceto": "puntos de boceto", "plano": "planos", "eje": "ejes",
           "punto": "puntos", "boceto": "bocetos", "forzado": "puntos de forzado"}
_SINGULAR = {"cara": "cara", "arista": "arista", "vertice": "vértice", "cuerpo": "cuerpo", "perfil": "perfil",
             "curva_boceto": "curva de boceto", "punto_boceto": "punto de boceto", "plano": "plano", "eje": "eje",
             "punto": "punto", "boceto": "boceto", "forzado": "punto de forzado"}
_FORZADOS = {"centro_cara": "Centro", "tangencial": "Punto tangencial", "lugar_cara": "Punto", "centro_arista": "Centro",
             "en_arista": "Punto", "lugar_plano": "Punto",
             "centro_hueco": "Centro del hueco"}


def _nombre_op(ctx, op_id):
    """Nombre del paso del timeline con ese id (un plano, eje o boceto de construcción); el id si no está."""
    op = next((o for o in ctx.doc.operaciones if o.id == op_id), None)
    return op.nombre if op is not None else str(op_id)


def _nombre_cuerpo(ctx, cid):
    c = ctx.estado.cuerpos.get(cid)
    return c.nombre if c is not None else "falta el cuerpo"


def _eje_cartesiano(v):
    """«+Z», «-X»… si el vector apunta a un eje; "" si está inclinado."""
    for i, nombre in enumerate("XYZ"):
        if abs(abs(v[i]) - 1) < 1e-6 and all(abs(v[j]) < 1e-6 for j in range(3) if j != i):
            return ("+" if v[i] > 0 else "-") + nombre
    return ""


def describir_ref(ref, ctx):
    """Texto corto y legible de una referencia: tipo, rasgo que la distingue y a qué pertenece."""
    t = ref.get("tipo")
    if t == "cuerpo":
        return _nombre_cuerpo(ctx, ref.get("cuerpo"))
    if t == "operacion":        # un paso elegido del historial
        return _nombre_op(ctx, ref.get("id"))
    if t in ("cara", "arista", "vertice"):
        firma, cuerpo = ref.get("firma") or {}, _nombre_cuerpo(ctx, ref.get("cuerpo"))
        geom = firma.get("geom")
        if t == "cara":
            eje = _eje_cartesiano(firma["normal"]) if geom == "plano" and "normal" in firma else ""
            if eje:     # B-282: el eje ya dice que es plana; corto, entra en el botón sin perder lo que la distingue
                return f"Cara {eje} · {cuerpo}"
            if geom == "plano" and "normal" in firma:
                x, y, z = firma["normal"]
                # P-132: ángulos de la normal respecto de +Z y en XY.
                inclinacion = math.degrees(math.atan2(math.hypot(x, y), z))
                rumbo = math.degrees(math.atan2(y, x))
                rasgo = f"Cara plana {inclinacion:.1f}°Z/{rumbo:.1f}°XY · "
                espacio = 45 - len(rasgo)
                return rasgo + (cuerpo if len(cuerpo) <= espacio else cuerpo[:espacio - 1] + "…")
            extra = f"Ø{2 * firma['radio']:.4g}" if "radio" in firma else ""
            return f"Cara {_GEOM_CARA.get(geom, '')} {extra}".replace("  ", " ").strip() + f" · {cuerpo}"
        if t == "arista":
            medida = f"Ø{2 * firma['radio']:.4g}" if geom == "circulo" and "radio" in firma else \
                (f"{firma['largo']:.4g} mm" if "largo" in firma else "")
            return f"Arista {_GEOM_ARISTA.get(geom, '')} {medida}".replace("  ", " ").strip() + f" · {cuerpo}"
        return f"Vértice · {cuerpo}"
    if t == "plano":
        i = ref.get("id")
        if i in ("XY", "XZ", "YZ"):
            return f"Plano {i}"
        nombre = _nombre_op(ctx, i)
        if nombre == str(i) and i not in getattr(ctx.estado, "planos", ()):     # borrado: sin código interno (B-2345)
            nombre = "que falta"
        return f"Plano {nombre}"
    if t == "eje":
        i = ref.get("id")
        return f"Eje {i}" if i in ("X", "Y", "Z") else f"Eje {_nombre_op(ctx, i)}"
    if t == "punto":
        i = ref.get("id")
        return "Origen" if i == "O" else f"Punto {_nombre_op(ctx, i)}"
    if t == "perfil":
        return f"Perfil · {_nombre_op(ctx, ref.get('boceto'))}"
    if t == "curva_boceto":
        return f"Curva {ref.get('curva')} · {_nombre_op(ctx, ref.get('boceto'))}"
    if t == "punto_boceto":
        return f"Punto {ref.get('punto')} · {_nombre_op(ctx, ref.get('boceto'))}"
    if t == "boceto":
        return f"Boceto {_nombre_op(ctx, ref.get('boceto'))}"
    if t == "forzado":
        base = ref.get('base') or {}
        nombre = _FORZADOS.get(ref.get('modo'), 'Punto')
        if ref.get('modo') == "centro_arista" and (base.get('firma') or {}).get('geom') not in (None, "circulo", "elipse"):
            nombre = "Punto medio"
        if nombre in ("Punto medio", "Centro del hueco") and base.get("cuerpo"):   # corto, como «Vértice · Cuerpo1»
            return f"{nombre} · {_nombre_cuerpo(ctx, base['cuerpo'])}"
        return f"{nombre} de {describir_ref(base, ctx)}"
    if t == "componente":
        return str(ctx.estado.componentes.get(ref.get("componente"), {}).get("nombre", ref.get("componente")))
    if t == "centro_masa":
        return str(ref.get("analisis"))
    return str(t or "?")


def _origen(hit):
    """Marca de cómo entró la referencia: elegida a mano (nada), preseleccionada antes del comando o automática."""
    return {"previa": " · preelegida", "auto": " · automática"}.get(hit.get("origen"), "")


def describir_seleccion(hits, ctx):
    """(texto del botón, detalle para el tooltip) de lo elegido en un campo. Vacío = ("", "")."""
    if not hits:
        return "", ""
    lineas = [describir_ref(h["ref"], ctx) + _origen(h) for h in hits]
    if len(hits) == 1:
        return lineas[0], lineas[0]
    tipos = {h["ref"].get("tipo") for h in hits}
    cuerpos = {h["ref"].get("cuerpo") for h in hits if h["ref"].get("cuerpo")}
    nombre = _PLURAL.get(tipos.pop(), "objetos") if len(tipos) == 1 else "objetos"
    de = f" · {_nombre_cuerpo(ctx, next(iter(cuerpos)))}" if len(cuerpos) == 1 else ""
    return f"{len(hits)} {nombre}{de}", "\n".join(lineas)


_NOMBRE_FILTRO = {"cara_plana": "cara plana", "arista_lineal": "arista recta", "arista_circular": "arista circular",
                  "curva_boceto": "curva", "punto_boceto": "punto de boceto"}


def texto_filtros(filtros, varios=False):
    """«Elegir perfil o cara plana»: lo que el campo espera, para la fila vacía (el filtro del visor ya impide elegir otra
    cosa). Si hay un tipo general (cara) no se repite su variante (cara plana). `varios` no cambia el texto: lo dice el tooltip."""
    if "punto_cara" in filtros:      # B-1197: se elige un punto, aunque se llegue tocando una cara o una arista
        return "Elegir punto"
    orden = ("perfil", "cara", "cara_plana", "arista", "arista_lineal", "arista_circular", "vertice", "cuerpo",
             "curva_boceto", "punto_boceto", "boceto", "plano", "eje", "punto")
    general = {"cara_plana": "cara", "arista_lineal": "arista", "arista_circular": "arista"}
    nombres = []
    for f in sorted(filtros - {"solo_cilindros"}, key=lambda f: orden.index(f) if f in orden else 99):
        if general.get(f) in filtros:
            continue
        n = _NOMBRE_FILTRO.get(f) or _SINGULAR.get(f, f)
        if n not in nombres:
            nombres.append(n)
    texto = ", ".join(nombres[:-1]) + " o " + nombres[-1] if len(nombres) > 1 else (nombres[0] if nombres else "objeto")
    return f"Elegir {texto}"


def nombre_tipo(hit):
    """«cara», «arista»… de una selección (para mensajes)."""
    return _SINGULAR.get(hit["ref"].get("tipo"), "objeto")


class Seccion(QWidget):
    """Grupo plegable («Más opciones»): cerrado muestra una línea de resumen con lo que está activo dentro, para que una
    opción importante nunca quede escondida sin aviso. Plegar o desplegar no recalcula nada (solo cambia lo que se ve)."""
    plegada = Signal(bool)

    def __init__(self, titulo, abierta=False, parent=None):
        super().__init__(parent)
        self.titulo = titulo
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 2, 0, 0)
        v.setSpacing(2)
        self.boton = QToolButton(objectName="seccion_cmd", checkable=True, checked=abierta, text=titulo,
                                 toolButtonStyle=Qt.ToolButtonTextBesideIcon, arrowType=Qt.DownArrow if abierta else Qt.RightArrow)
        self.boton.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)        # el título no ensancha el panel
        self.boton.setToolTip("Mostrar u ocultar estas opciones")
        self.boton.toggled.connect(self._alternar)
        v.addWidget(self.boton)
        self.resumen = QLabel(objectName="resumen_seccion", wordWrap=True)
        self.resumen.hide()
        v.addWidget(self.resumen)
        self.cuerpo = QWidget()
        self.grilla = QGridLayout(self.cuerpo)
        self.grilla.setContentsMargins(0, 2, 0, 0)
        self.grilla.setHorizontalSpacing(10)
        self.grilla.setVerticalSpacing(5)
        self.grilla.setColumnMinimumWidth(0, ANCHO_ETIQUETA)
        self.grilla.setColumnStretch(1, 1)
        v.addWidget(self.cuerpo)
        self.cuerpo.setVisible(abierta)      # con padre: suelto se mostraría como ventana (B-136)
        self._texto_resumen = ""

    @property
    def abierta(self):
        return self.boton.isChecked()

    def _alternar(self, abierta):
        self.boton.setArrowType(Qt.DownArrow if abierta else Qt.RightArrow)
        self.cuerpo.setVisible(abierta)
        self.set_resumen(self._texto_resumen)
        self.plegada.emit(abierta)

    def set_resumen(self, texto):
        """Línea que se ve con la sección cerrada ("" = nada activo): qué opciones tiene en uso."""
        self._texto_resumen = texto
        self.resumen.setText(texto)
        self.resumen.setVisible(not self.abierta and bool(texto))
        self.boton.setText(f"{self.titulo} ●" if texto and not self.abierta else self.titulo)


def recordar_en_experto(seccion, prefs, clave):
    """UX-16: en modo experto «Más opciones» queda como la dejó la persona; en simple arranca plegada. Devuelve True si
    la había dejado abierta."""
    ajustes = getattr(prefs, "q", None)
    if seccion is None or ajustes is None or ajustes.value("interfaz/modo") != "experto":
        return False
    llave = f"plugins/mas_opciones/{clave}"       # el nombre viene de P-240; hoy valen todas las tarjetas
    abierta = ajustes.value(llave, False, type=bool)
    if abierta:
        seccion.boton.setChecked(True)
    seccion.plegada.connect(lambda abierta: ajustes.setValue(llave, abierta))
    return abierta


def armar_cabecera(tarjeta, cancelar, extras=(), tooltip_cerrar="Cancelar (Esc)"):
    """Cabecera movible de un panel de herramienta: ícono, título (el que ajusta el panel), los botones `extras` y ✕
    (Cancelar, Esc; sin `cancelar` no hay ✕). Arrastrarla mueve el panel (`tarjeta.posicion_usuario`); el doble clic lo devuelve a su lugar.
    Devuelve (cabecera, ícono, título). ✕ no toma el foco: Tab empieza en los campos y Esc ya cancela.
    El ícono va en una insignia fija de 26×26: el pixmap tiene que entrar ahí (hoy todos usan ≤18 px)."""
    tarjeta.posicion_usuario = None
    cab = CabeceraMovible(tarjeta)
    h = QHBoxLayout(cab)
    h.setContentsMargins(8, 4, 4, 4)
    h.setSpacing(temas.ESPACIO_2)   # aire entre insignia, título y extras, desde la escala de temas
    icono = QLabel(objectName="icono_cmd", alignment=Qt.AlignCenter)   # UX-TARJETAS: insignia redondeada tras el ícono
    icono.setFixedSize(26, 26)
    titulo = QLabel(objectName="titulo_comando", wordWrap=True)    # B-952: un título largo baja de renglón, no se corta
    titulo.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
    h.addWidget(icono)
    h.addWidget(titulo, 1)
    for b in extras:
        h.addWidget(b)
    if cancelar is not None:
        cerrar = QToolButton(text="✕", toolTip=tooltip_cerrar)
        cerrar.clicked.connect(cancelar)
        cerrar.setFocusPolicy(Qt.NoFocus)
        h.addWidget(cerrar)
    return cab, icono, titulo


def armar_ayuda(tarjeta):
    """H61 (UX-13): el «?» de una tarjeta de boceto y el renglón que abre. Devuelve (botón, texto): el que arma la tarjeta
    pone el botón en la cabecera, el texto debajo y le escribe lo que hace cada herramienta. No toma el foco (Enter y
    Esc siguen siendo del lienzo)."""
    boton = QToolButton(text="?", checkable=True, toolTip="Qué hace esta herramienta")
    boton.setFocusPolicy(Qt.NoFocus)
    boton.setAccessibleName("Ayuda")
    texto = QLabel(objectName="pie_comando", wordWrap=True)
    texto.setMaximumWidth(300)
    texto.hide()

    def alternar(abierta):
        texto.setVisible(abierta)
        alto_justo(tarjeta, texto)
        tarjeta.ajustar()
        if hasattr(tarjeta.parentWidget(), "reubicar"):
            tarjeta.parentWidget().reubicar()
    boton.toggled.connect(alternar)
    return boton, texto


def alto_justo(tarjeta, *etiquetas):
    """Un texto en varios renglones y con tope de ancho declara menos alto del que ocupa en una tarjeta más ancha: sin
    fijarlo, el layout encima lo de abajo (se ve con letra grande)."""
    for e in etiquetas:
        if not e.isHidden():
            e.setFixedHeight(e.heightForWidth(min(e.maximumWidth(), tarjeta.width())))


def sin_cortar(filas):
    """H64: el botón de cada selección pide lo que mide su texto (con letra al 150 % se cortaba «1 seleccionado»)."""
    for fila in filas:
        fila.boton.setMinimumWidth(fila.boton.sizeHint().width())


def fila_mensaje(ancho, alto_min=0):
    """Línea de estado de un panel: símbolo y texto (oculta mientras no hay texto). Con `alto_min` la línea queda
    reservada para que el panel no salte al aparecer o desaparecer un mensaje. Devuelve (zona, símbolo, texto)."""
    zona = QWidget()
    zona.setMinimumHeight(alto_min)
    h = QHBoxLayout(zona)
    h.setContentsMargins(10, 2, 10, 2)
    h.setSpacing(6)
    simbolo = QLabel()
    simbolo.setAlignment(Qt.AlignTop)
    texto = QLabel(objectName="mensaje_comando", wordWrap=True)
    texto.setMaximumWidth(ancho - 44)
    if not alto_min:        # nunca setVisible(True): sin padre todavía, se mostraría como una ventana suelta (B-136)
        zona.hide()
    simbolo.hide()
    texto.hide()
    h.addWidget(simbolo)
    h.addWidget(texto, 1)
    h.addStretch()                        # B-1465: en un panel más ancho que el texto, el símbolo queda pegado a él
    return zona, simbolo, texto


def un_renglon(texto, tope=60):
    """UX-9: el mensaje en un renglón de `tope` letras como mucho; el resto va aparte (tooltip o «Más información»)."""
    texto = " ".join(str(texto).split())
    return texto if len(texto) <= tope else texto[:tope - 1] + "…"


def poner_mensaje(simbolo, texto, contenido, tipo):
    """Muestra `contenido` en una línea hecha con `fila_mensaje`; `tipo` (ver TIPOS_MENSAJE) elige símbolo y color."""
    marca, color = TIPOS_MENSAJE[tipo]
    texto.setObjectName("mensaje_comando" if tipo in ("invalido", "error") else "aviso_comando")
    texto.setProperty("tipo", tipo)
    texto.setStyleSheet(f"color: {temas.color(color)};")
    simbolo.setStyleSheet(f"color: {temas.color(color)};")
    simbolo.setText(marca)
    texto.setText(contenido)
    texto.setVisible(bool(contenido))
    simbolo.setVisible(bool(contenido))
    zona = texto.parentWidget()
    if zona.minimumHeight() == 0:                    # sin alto reservado: la línea no ocupa lugar mientras no hay texto
        zona.setVisible(bool(contenido))


def armar_estado(panel, layout, ancho):
    """Las dos líneas de estado de un panel de boceto, en `layout`: la instrucción (`panel.guia`, con su símbolo) y debajo
    lo que está mal (`panel.mensaje`). Se llenan con `poner_estado`."""
    zona, panel.icono_guia, panel.guia = fila_mensaje(ancho)
    layout.addWidget(zona)
    zona, panel.icono_mensaje, panel.mensaje = fila_mensaje(ancho)
    layout.addWidget(zona)


def poner_estado(panel, guia, error):
    """Muestra la instrucción (➜) y el error (✖) en un panel armado con `armar_estado`; vacío oculta la línea."""
    poner_mensaje(panel.icono_guia, panel.guia, guia, "instruccion")
    poner_mensaje(panel.icono_mensaje, panel.mensaje, error, "invalido")
