"""SDK 1.22 · El mouse y el teclado de la vista y del boceto, hacia los plugins (reparto: sdk_entrada.py).

Un solo filtro sobre el visor y el lienzo del boceto: lo que un plugin se queda no llega a OmniCAD; lo demás sigue igual.
Sin plugins que escuchen, no hace nada."""
from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import QApplication

from .. import sdk
from ..sdk_entrada import Entrada
from ..sdk_tarjeta import Tarjeta

_BOTONES = {Qt.LeftButton: "izquierdo", Qt.RightButton: "derecho", Qt.MiddleButton: "medio"}
_MODS = ((Qt.ControlModifier, "ctrl"), (Qt.ShiftModifier, "mayus"), (Qt.AltModifier, "alt"))
_TIPOS = {QEvent.MouseButtonPress, QEvent.MouseMove, QEvent.MouseButtonRelease, QEvent.MouseButtonDblClick,
          QEvent.Wheel, QEvent.ShortcutOverride, QEvent.KeyPress, QEvent.KeyRelease, QEvent.WindowDeactivate,
          QEvent.Hide}


class EntradaPlugins(QObject):
    def __init__(self, ventana):
        super().__init__(ventana)
        self.v = ventana
        self.entrada = Entrada(self._tarjeta)
        self._boton = Qt.NoButton   # el que empezó el gesto del plugin
        self._desde = None          # dónde se apretó, para saber si «soltar» fue un clic
        self._arrastro = False
        self._tragar = False        # gesto cancelado: lo que falta hasta soltar no es de nadie
        self._tecla = None          # (tecla, reclamada) ya repartida en ShortcutOverride
        self._cola = None           # B-2415: (widget, detalles) del clic que espera al cálculo de la tarjeta

    def _tarjeta(self):
        """SDK 1.42: la tarjeta de plugin que está abierta, para que un evento la escriba; None si no hay una."""
        panel = getattr(self.v, "panel", None)
        declarado = sdk.COMANDOS_VISUALES.get(getattr(getattr(panel, "comando", None), "CLAVE", None))
        if panel is None or declarado is None or not hasattr(panel.comando, "CAMPOS_SDK"):
            return None
        clase, campos = declarado[0], declarado[1]
        return Tarjeta(panel.comando.CLAVE, campos, getattr(clase, "PARAMS", {}), panel.valores, self.v.doc,
                       panel.set_valores, indice=panel.ctx.indice)

    def vigilar(self, widget):
        widget.installEventFilter(self)

    # ------------------------------------------------------------ el filtro
    def eventFilter(self, w, e):
        t = e.type()
        if t not in _TIPOS or not self.entrada.hay_oyentes():
            return False
        if t in (QEvent.WindowDeactivate, QEvent.Hide):
            self._tecla = None      # su «soltar la tecla» puede ir a parar a otra ventana
            self._cancelar()
            return False
        if t in (QEvent.ShortcutOverride, QEvent.KeyPress, QEvent.KeyRelease):
            return self._teclado(w, e, t)
        if t == QEvent.Wheel:
            return self.entrada.puntero(self.v.doc, self._detalle(w, e, "rueda", Qt.NoButton,
                                                                  pasos=e.angleDelta().y() / 120))
        return self._raton(w, e, t)

    def _raton(self, w, e, t):
        doc, pos = self.v.doc, e.position()
        if t == QEvent.MouseMove:
            if e.buttons() == Qt.NoButton:
                self._cancelar()            # se perdió el «soltar»
                self._tragar = False
                return self.entrada.puntero(doc, self._detalle(w, e, "mover", Qt.NoButton))
            if self._tragar:
                return True
            if self._desde is not None and (pos - self._desde).manhattanLength() >= QApplication.startDragDistance():
                self._arrastro = True
            boton = self._boton if self.entrada.duenio else next((b for b in _BOTONES if e.buttons() & b), Qt.NoButton)
            return self.entrada.puntero(doc, self._detalle(w, e, "arrastrar", boton))
        boton = e.button()
        if t == QEvent.MouseButtonRelease:
            if self._tragar:
                self._tragar = e.buttons() != Qt.NoButton
                return True
            if self.entrada.duenio and boton != self._boton:
                return True                 # otro botón en medio del gesto
            return self.entrada.puntero(doc, self._detalle(w, e, "soltar", boton, clic=not self._arrastro))
        if self.entrada.duenio:
            return True                     # otro botón en medio del gesto: ni a OmniCAD ni al plugin
        self._tragar = False
        self._desde, self._arrastro, self._boton = pos, False, boton
        if boton == Qt.LeftButton and not self._aplicar_tecleado(w, e):
            return True
        if self.entrada.puntero(doc, self._detalle(w, e, "presionar", boton)):
            w.setFocus(Qt.MouseFocusReason)     # para que Esc le llegue a este mismo filtro
            if t == QEvent.MouseButtonDblClick:
                self.entrada.puntero(doc, self._detalle(w, e, "doble_clic", boton))
            return True
        if t == QEvent.MouseButtonDblClick and self.entrada.puntero(doc, self._detalle(w, e, "doble_clic", boton)):
            self._tragar = True
            return True
        return False

    def _aplicar_tecleado(self, w, e):
        """B-2415: el clic no se adelanta a lo recién tecleado en una tarjeta viva. False si ese cálculo pasó a segundo
        plano: el gesto se guarda y llega al plugin cuando termina."""
        self._cola = None           # una espera cancelada no deja el clic viejo
        panel = getattr(self.v, "panel", None)
        if panel is None or not panel.comando.VIVA:
            return True
        detalle = self._detalle(w, e, "presionar", Qt.LeftButton)
        if panel.comando.confirmar(panel, self._repartir_cola):
            return True
        self._cola = (w, [detalle])   # shortcut: el clic queda tomado aunque después ningún plugin lo quiera
        return False

    def guardar_en_espera(self, e):
        """El filtro de la espera pregunta antes de tragarse un evento: True si es el resto del clic guardado."""
        if self._cola is None or self._cola[1][-1]["tipo"] == "soltar":
            return False
        t = e.type()
        if t == QEvent.MouseMove and e.buttons() & Qt.LeftButton:
            tipo, mas = "arrastrar", {}
        elif t == QEvent.MouseButtonRelease and e.button() == Qt.LeftButton:
            tipo, mas = "soltar", {}
        else:
            return False
        w, cola = self._cola
        pos = w.mapFromGlobal(e.globalPosition())       # llega primero a la QWindow: sus coordenadas no son las de `w`
        if (pos - self._desde).manhattanLength() >= QApplication.startDragDistance():
            self._arrastro = True
        if tipo == "soltar":
            mas["clic"] = not self._arrastro
        cola.append(self._detalle(w, e, tipo, Qt.LeftButton, pos, **mas))
        return True

    def _repartir_cola(self):
        cola, self._cola = self._cola, None
        if cola:
            cola[0].setFocus(Qt.MouseFocusReason)       # como el clic directo: que Esc le llegue a este filtro
            for detalle in cola[1]:
                self.entrada.puntero(self.v.doc, detalle)

    def _teclado(self, w, e, t):
        if t == QEvent.KeyRelease:
            self._tecla = None
            return False
        if self._tecla is not None and self._tecla[0] == e.key():
            # ya repartida: Qt puede ofrecer el ShortcutOverride otra vez y después llega el KeyPress
            reclamada = self._tecla[1]
            if t == QEvent.KeyPress:
                self._tecla = None
            elif reclamada:
                e.accept()
            return reclamada
        arrastrando = self.entrada.duenio is not None
        detalle = {"tecla": QKeySequence(e.key()).toString(), "texto": e.text(), "mods": _mods(e.modifiers()),
                   "repetida": e.isAutoRepeat(), "donde": _donde(w)}
        reclamada = self.entrada.tecla(self.v.doc, detalle)
        if arrastrando and self.entrada.duenio is None:
            self._tragar = True             # Esc a mitad del arrastre: el botón sigue apretado
        if t == QEvent.KeyPress:
            return reclamada
        self._tecla = (e.key(), reclamada)  # antes que los atajos de la ventana: si es del plugin, no se disparan
        if reclamada:
            e.accept()
        return reclamada

    def _cancelar(self):
        if self.entrada.cancelar(self.v.doc):
            self._tragar = True

    def _detalle(self, w, e, tipo, boton, pos=None, **mas):
        pos = e.position() if pos is None else pos
        boceto = _donde(w) == "boceto"
        visor = w.visor if boceto else w
        d = {"tipo": tipo, "donde": _donde(w), "boton": _BOTONES.get(boton),
             "mods": _mods(e.modifiers()), "pixel": [pos.x(), pos.y()],
             "mm_por_pixel": 1.0 / (w if boceto else visor).px_por_mm(), **mas}
        if visor is not None:
            origen, direccion = visor.rayo(pos)
            d["rayo"] = [[float(c) for c in origen], [float(c) for c in direccion]]
            d["camara"] = {"mvp": [[float(c) for c in fila] for fila in visor.matriz_mvp()],      # SDK 1.77: `sdk.a_pantalla`
                           "ancho": visor.width(), "alto": visor.height()}
        if boceto:
            x, y = (float(c) for c in w.a_mm(pos))
            d["xy"] = [x, y]
            if visor is not None:
                p = w.plano
                d["punto"] = [float(c) for c in p.origen + p.u * x + p.v * y]
        return d


def _donde(w):
    return "boceto" if hasattr(w, "a_mm") else "vista"      # el lienzo del boceto; si no, el visor


def _mods(modificadores):
    return [nombre for mascara, nombre in _MODS if modificadores & mascara]
