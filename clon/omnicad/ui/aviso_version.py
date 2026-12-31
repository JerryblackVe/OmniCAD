# -*- coding: utf-8 -*-
"""P-731 · La tarjeta «Hay una versión nueva», abajo a la izquierda: avisar, bajar (con barra y Cancelar) e instalar
cuando la persona quiere. La red y las comprobaciones viven en `omnicad/actualizaciones.py` (sin Qt); acá, la ventana.

Nada se instala sin un clic, y el instalador recién se abre cuando la ventana ya pasó su «¿Guardar los cambios?»."""
import logging
import subprocess
import sys
import threading
from datetime import date

from PySide6.QtCore import QEvent, QObject, QPoint, QRect, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QPainter, QPixmap
from PySide6.QtWidgets import QAbstractButton, QFrame, QHBoxLayout, QLabel, QMessageBox, QProgressBar, QPushButton, QVBoxLayout
from shiboken6 import isValid

from .. import actualizaciones as act
from . import temas

ANCHO = 400                     # al 100 % de letra, como la muestra aprobada
_log = logging.getLogger("omnicad.actualizaciones")

_ENLACE, _NORMAL, _PRIMARIO = "enlace_version", "", "boton_primario"


def _mirar(encontrada):
    try:
        act.limpiar()
        version = act.consultar()
        if version is not None:
            encontrada(version)
    except act.ErrorActualizacion:
        pass                    # sin internet o respuesta rara: silencio (queda en el log)
    except RuntimeError:
        pass                    # la ventana se cerró mientras se consultaba
    except Exception:           # nunca un cartel de error por el aviso
        _log.warning("Falló la consulta de versión nueva", exc_info=True)


def _bajar(version, numero, cancelar, avance, terminada):
    try:
        try:
            resultado = act.descargar(version, progreso=lambda p: avance(numero, p), cancelado=cancelar.is_set)
        except act.ErrorActualizacion as e:
            resultado = str(e)
        if not cancelar.is_set():
            terminada(numero, resultado)
    except RuntimeError:
        pass                    # la ventana ya no está


class TarjetaVersion(QFrame):
    """El dibujo de la tarjeta; qué hace cada botón lo decide `AvisoVersion`."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName("tarjeta_version")
        self.setAttribute(Qt.WA_StyledBackground, True)
        col = QVBoxLayout(self)
        col.setContentsMargins(temas.ESPACIO_4 + 4, temas.ESPACIO_4, temas.ESPACIO_4 + 4, temas.ESPACIO_4)
        col.setSpacing(temas.ESPACIO_3)
        cabeza = QHBoxLayout()
        cabeza.setSpacing(temas.ESPACIO_3)
        self.signo = QLabel()
        self.titulo = QLabel(objectName="titulo_version", wordWrap=True)
        cabeza.addWidget(self.signo)
        cabeza.addWidget(self.titulo, 1)
        col.addLayout(cabeza)
        self.texto = QLabel(objectName="texto_version", wordWrap=True)
        self.texto.setTextFormat(Qt.PlainText)          # las novedades vienen de afuera
        col.addWidget(self.texto)
        self.barra = QProgressBar(textVisible=False, maximum=100)
        self.barra.setFixedHeight(temas.ESPACIO_3)
        col.addWidget(self.barra)
        self.pie = QHBoxLayout()
        self.pie.setSpacing(temas.ESPACIO_3)
        col.addLayout(self.pie)
        self.botones = {}
        self.hide()

    def armar(self, signo, titulo, texto, botones, barra=False):
        lado = round(self.titulo.fontMetrics().height() * 1.6)
        self.signo.setPixmap(self._circulo(signo, lado))
        self.titulo.setText(titulo)
        self.texto.setText(texto)
        self.barra.setVisible(barra)
        while self.pie.count():
            w = self.pie.takeAt(0).widget()
            if w is not None:
                w.hide()
                w.deleteLater()
        self.botones = {}
        if not (botones and botones[0][2] == _ENLACE):
            self.pie.addStretch(1)                      # sin enlace, todo a la derecha
        for rotulo, funcion, rol in botones:
            b = QPushButton(rotulo, objectName=rol)
            b.setFocusPolicy(Qt.TabFocus)               # el clic no le saca el foco a lo que se estaba haciendo
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(funcion)
            self.pie.addWidget(b)
            b.show()            # ya, no en la próxima vuelta: la altura de la tarjeta se mide enseguida
            if rol == _ENLACE:
                self.pie.addStretch(1)                  # el enlace a la izquierda; el resto, a la derecha
            self.botones[rotulo] = b

    def _circulo(self, signo, lado):
        escala = self.devicePixelRatioF()
        pm = QPixmap(round(lado * escala), round(lado * escala))
        pm.setDevicePixelRatio(escala)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        colores = temas.activo()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(colores["boton_primario"]))
        p.drawEllipse(0, 0, lado, lado)
        p.setPen(QColor(colores["boton_primario_texto"]))
        f = p.font()
        f.setBold(True)
        f.setPixelSize(round(lado * 0.6))
        p.setFont(f)
        p.drawText(QRect(0, 0, lado, lado), Qt.AlignCenter, signo)
        p.end()
        return pm


class AvisoVersion(QObject):
    """Consulta, muestra la tarjeta, baja e instala. Lo que llega de los hilos entra por señales."""

    encontrada = Signal(object)
    avance = Signal(int, int)           # (descarga, porcentaje)
    terminada = Signal(int, object)     # (descarga, ruta o mensaje de error)

    def __init__(self, ventana):
        super().__init__(ventana)
        self.ventana = ventana
        self.version = None
        self.ruta = None                # instalador ya comprobado
        self.instalar_al_salir = False
        self._descarga = 0              # la vigente: un hilo cancelado no toca la tarjeta
        self._cancelar = threading.Event()
        # el instalador solo sirve para la app instalada de Windows; desde el código o en Linux se abre la página
        self.instalable = sys.platform == "win32" and bool(getattr(sys, "frozen", False))
        self.tarjeta = TarjetaVersion(ventana.paginas)
        self.encontrada.connect(self.mostrar)
        self.avance.connect(self._avanzar)
        self.terminada.connect(self._terminar)
        ventana.paginas.currentChanged.connect(lambda _i: QTimer.singleShot(0, self.tarjeta, self.ubicar))
        area = ventana.area
        for w in (ventana.paginas, area, area.barra, *area.abajo_izq, *area.arriba_izq):
            w.installEventFilter(self)

    # ------------------------------------------------------------------ consultar
    def buscar(self):
        """Como mucho una vez por día, en otro hilo. No hace nada con la preferencia apagada."""
        prefs = self.ventana.prefs
        hoy = date.today().isoformat()
        if not prefs["general/avisar_versiones"] or prefs.q.value("actualizaciones/ultima", "", type=str) == hoy:
            return None
        prefs.q.setValue("actualizaciones/ultima", hoy)

        # los hilos reciben solo datos y la señal ya tomada: nunca la ventana (B-1591)
        hilo = threading.Thread(target=_mirar, args=(self.encontrada.emit,), daemon=True, name="version-nueva")
        hilo.start()
        return hilo

    # ------------------------------------------------------------------ estados de la tarjeta
    def mostrar(self, version):
        self.version = version
        novedad = f" · {version.novedad}" if version.novedad else ""
        self._poner("↓", "Hay una versión nueva", f"OmniCAD {version.numero}{novedad}",
                    [("Ver qué trae", self.ver, _ENLACE), ("Después", self.despues, _NORMAL),
                     ("Actualizar", self.actualizar, _PRIMARIO)])

    def ver(self):
        QDesktopServices.openUrl(QUrl(self.version.pagina))

    def despues(self):
        self.tarjeta.hide()             # la consulta de hoy ya está hecha: vuelve a avisar mañana

    def actualizar(self):
        if not (self.instalable and self.version.url):
            self.ver()
            self.tarjeta.hide()
            return
        self._descarga += 1
        self._cancelar = threading.Event()
        numero, version, cancelar = self._descarga, self.version, self._cancelar
        self._poner("↓", "Bajando… 0 %", "Podés seguir trabajando.", [("Cancelar", self.cancelar, _NORMAL)],
                    barra=True)
        self.tarjeta.barra.setValue(0)

        threading.Thread(target=_bajar, args=(version, numero, cancelar, self.avance.emit, self.terminada.emit),
                         daemon=True, name="bajar-version").start()

    def cancelar(self):
        self._cancelar.set()
        self._descarga += 1
        self.mostrar(self.version)

    def _avanzar(self, numero, porcentaje):
        if numero == self._descarga:
            self.tarjeta.titulo.setText(f"Bajando… {porcentaje} %")
            self.tarjeta.barra.setValue(porcentaje)

    def _terminar(self, numero, resultado):
        if numero != self._descarga:
            return
        if isinstance(resultado, str):
            self._poner("!", "No se pudo actualizar", resultado,
                        [("Después", self.despues, _NORMAL), ("Reintentar", self.actualizar, _PRIMARIO)])
        elif resultado is not None:
            self.ruta = resultado
            self._poner("✓", "Lista para instalar", "Primero guardás tu trabajo. Se cierra y vuelve a abrir.",
                        [("Al cerrar", self.al_cerrar_instalar, _NORMAL),
                         ("Instalar ahora", self.instalar_ahora, _PRIMARIO)])

    def al_cerrar_instalar(self):
        self.instalar_al_salir = True
        self.tarjeta.hide()

    def instalar_ahora(self):
        antes, self.instalar_al_salir = self.instalar_al_salir, True
        if not self.ventana.close():        # canceló en «¿Guardar los cambios?»: no se instala
            self.instalar_al_salir = antes

    def cerrando(self):
        """Lo llama la ventana cuando ya se decidió cerrar (guardado o descartado)."""
        self._cancelar.set()
        if not (self.instalar_al_salir and self.ruta is not None):
            return
        self.instalar_al_salir = False
        if not act.comprobar(self.ruta, self.version):       # pudo cambiar desde que se bajó
            try:
                self.ruta.unlink(missing_ok=True)
            except OSError:
                pass        # la tiene tomada otro programa: se borra en la próxima limpieza o descarga
            self._avisar("La descarga no coincide. No se instaló nada.")
            return
        try:
            subprocess.Popen([str(self.ruta)], close_fds=True)       # sin shell
        except OSError as e:
            _log.warning("No se pudo abrir el instalador: %s", e)
            self._avisar("No se pudo abrir el instalador. No se instaló nada.")

    def _avisar(self, texto):
        QMessageBox.warning(self.ventana, "OmniCAD", texto)

    # ------------------------------------------------------------------ dónde va
    def _poner(self, signo, titulo, texto, botones, barra=False):
        self.tarjeta.ensurePolished()
        self.tarjeta.armar(signo, titulo, texto, botones, barra)
        self.tarjeta.show()
        self.ubicar()

    def eventFilter(self, objeto, evento):
        if (evento.type() in (QEvent.Resize, QEvent.Move, QEvent.Show, QEvent.Hide, QEvent.ChildAdded)
                and isValid(self.tarjeta)
                and not self.tarjeta.isHidden()):
            QTimer.singleShot(0, self.tarjeta, self.ubicar)
        return False

    def ubicar(self):
        """Abajo a la izquierda de lo que se ve, arriba de Comentarios y de las barras, y al costado del navegador si
        no entra debajo: nunca encima de otra tarjeta."""
        t = self.tarjeta
        if t.isHidden():
            return
        v = self.ventana
        paginas, area = v.paginas, v.area

        def rect(w):
            return QRect(w.mapTo(paginas, QPoint(0, 0)), w.size())

        en_diseno = paginas.currentWidget() is v.trabajo
        base = rect(area.visor) if en_diseno else paginas.rect()
        ancho = min(round(ANCHO * v.prefs["interfaz/tamano_pct"] / 100), base.width() - 16)
        t.setFixedWidth(ancho)
        t.layout().activate()
        alto = t.layout().totalHeightForWidth(ancho)
        t.setFixedHeight(alto if alto > 0 else t.sizeHint().height())
        donde = QRect(base.left() + temas.ESPACIO_4, base.bottom() - t.height() - temas.ESPACIO_2,
                      ancho, t.height())
        if en_diseno:
            barra = area.barra_boceto
            abajo = [*area.abajo_izq, area.barra, barra, getattr(barra, "solapa", None)]
            arriba = area.arriba_izq
        else:                                   # Inicio: arriba de los enlaces del pie (Preferencias, Atajos…)
            abajo = v.inicio.findChildren(QAbstractButton) if v.inicio is not None else []
            arriba = []
        abajo = [w for w in abajo if w is not None]
        for w in abajo:
            w.installEventFilter(self)          # las barras del boceto nacen después: se siguen desde acá
        abajo = [w for w in abajo if w.isVisible()]
        abajo.sort(key=lambda w: -rect(w).top())            # de abajo hacia arriba
        for _vuelta in range(2):                # al correrse al costado puede toparse con otra barra
            for w in abajo:
                if rect(w).intersects(donde):
                    donde.moveBottom(rect(w).top() - temas.ESPACIO_2)
            for w in arriba:
                if w.isVisible() and rect(w).intersects(donde):
                    donde.moveLeft(rect(w).right() + temas.ESPACIO_2)
        t.move(donde.topLeft())
        t.raise_()
