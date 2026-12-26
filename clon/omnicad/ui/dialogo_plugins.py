"""Gestor de instalación y activación de plugins; no ejecuta código de terceros."""
import html
import logging
import os
import re
import shutil
import tempfile
import threading
from pathlib import Path
from zipfile import BadZipFile

from PySide6.QtCore import QRectF, QSettings, QSize, QStandardPaths, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QPainter, QPixmap
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout,
                               QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit,
                               QPushButton, QSpinBox, QStyledItemDelegate, QToolButton, QVBoxLayout, QWidget)

from .. import (NOMBRE_APP, sdk, sdk_aislamiento_nativo, sdk_descarga, sdk_diagnostico_nativo, sdk_fabrica, sdk_firmas_whl,
                sdk_gestor_nativo, sdk_aprobaciones, sdk_paquetes, sdk_permisos, sdk_proceso, sdk_recarga)
from . import iconos, temas
from .formulario import ANCHO_ETIQUETA, NumeroDecimal, Seccion, recordar_en_experto

_LOG = logging.getLogger(__name__)
_CARPETA_PLUGIN = "plugins/ultima_carpeta"
_LADO_ICONO = 32          # el ícono de cada tarjeta de plugin
_TOPE_AVISO = 20000      # letras de cada aviso de licencia en la ventana
_PERMISOS = {"motores": "Correr sus programas, fuera de OmniCAD", "solidos": "Leer y escribir sólidos (STEP)",
             "mallas": "Leer y escribir mallas (STL)", "aplicar_resultados": "Cambiar tu diseño con el resultado",
             "datos": "Leer y escribir datos (JSON, CSV, G-code, VTK y VTU)", "parametros": "Cambiar parámetros existentes",
             "gpu": "Usar GPU CUDA si está disponible; si no, CPU"}


def _motivo(exc, tope=300):
    """El error en un renglón."""
    texto = " ".join(str(exc).split()) or type(exc).__name__
    return texto if len(texto) <= tope else texto[:tope - 1] + "…"


def _tiempo(segundos):
    """3600 → «1 hora», 90 → «90 s»: un tope que se entiende sin hacer cuentas (UX, P-268)."""
    if segundos % 3600 == 0:
        return f"{segundos // 3600} hora" + ("s" if segundos > 3600 else "")
    return f"{segundos // 60} min" if segundos % 60 == 0 else f"{segundos} s"


def _megas(mb):
    """4096 → «4 GB», 256 → «256 MB»."""
    return f"{mb // 1024} GB" if mb >= 1024 and mb % 1024 == 0 else f"{mb} MB"


def _detalle_tarea(tarea):
    limites = tarea["limits"]
    texto = (f"• {tarea['title']}: hasta {_tiempo(limites['seconds'])}, "
             f"{_megas(limites['memory_mb'])} de memoria y {_megas(limites['disk_mb'])} de disco")
    if tarea.get("python"):
        texto += f"\n  Python incluido {tarea['python']['version']} · fuera de OmniCAD"
    if tarea.get("dependencies"):
        componentes = tarea["dependencies"]["components"]
        texto += "\n  Dependencias: " + ", ".join(componentes[:2])
        if len(componentes) > 2:
            texto += f" y {len(componentes) - 2} más"
    if tarea.get("gpu"):
        texto += "\n  GPU CUDA opcional (CPU si no está disponible)"
    for direccion, verbo in (("inputs", "Lee"), ("outputs", "Escribe")):
        puertos = tarea[direccion]
        if puertos:
            texto += "\n  " + verbo + ": " + ", ".join(f"{p['label']} ({p['format'].upper()})" for p in puertos.values())
    return texto


# El prefijo de `Sesion.transaccion` tapaba la causa en las 60 letras (B-1079): se dice la causa, el resto va al mouse.
_PASO_DESHECHO = re.compile(r"(?:No se pudo aplicar: )?El paso «.*?»(?: \(\w+\))? falló y se deshizo "
                            r"\(el documento quedó como estaba\): ")


def _sin_html(texto):
    """B-1751: un tooltip con `<b>` o `<img>` de un plugin (su descripción, su nombre) se dibuja como HTML; así se ve tal cual."""
    return f"<p style='white-space:pre-wrap'>{html.escape(texto)}</p>" if texto else ""


def _decir(estado, texto, error=False, ok=False, cartel=True):
    """La línea de estado. Un error va en rojo, con ícono y en 60 letras (UX-9); entero, al pasar el mouse (salvo `cartel=False`:
    un aviso que ya entra entero no repite su texto en un cartel que tapa los botones, B-1225)."""
    estado.setText(_motivo(f"⚠ {_PASO_DESHECHO.sub('', texto)}", 60) if error else f"✓ {texto}" if ok else texto)
    estado.setToolTip(texto if error and cartel else "")
    temas.poner_rol(estado, "error" if error else "ok" if ok else "tenue")


def _vinetas(permisos):
    return "\n".join(f"• {sdk_permisos.PERMISOS.get(p, p)}" for p in permisos)


def _aviso_suelto(corre_suelto):
    """B-1751: el renglón de más cuando esta máquina no va a confinar el plugin (o lo corre suelto por lo que pide)."""
    aisla = sdk_proceso.estado_de_plugins()["isolated"]
    if aisla is False:
        return "\nEsta máquina no aísla plugins: podrá usar la red, otros programas y tus archivos aunque no lo apruebes."
    if aisla and corre_suelto:
        return "\nEn Linux, con red o programas corre sin confinar: tendrá acceso a tus archivos."
    return ""


def _mensaje_alta(accion, resultado):
    """Aviso de instalar/actualizar un nativo: el texto de siempre y, si está firmado, el aviso del publicador."""
    publicador = resultado["publisher"]
    if publicador["state"] == "unsigned":
        return f"{accion}. Autorizalo para usarlo."
    return f"{accion}. {publicador['message']}"


def _pie(dialogo, layout, ayuda, al_aceptar):
    """«?» a la izquierda (UX-13); Cancelar y Aceptar abajo a la derecha, igual en todos los sistemas (UX-6)."""
    dialogo.texto_ayuda = QLabel(ayuda, wordWrap=True)
    dialogo.texto_ayuda.hide()
    temas.poner_rol(dialogo.texto_ayuda, "tenue")
    layout.addWidget(dialogo.texto_ayuda)
    dialogo.boton_ayuda = QToolButton(text="?", checkable=True, toolTip="Qué hace esta ventana")
    dialogo.boton_ayuda.toggled.connect(dialogo.texto_ayuda.setVisible)
    dialogo.boton_cancelar = QPushButton("Cancelar", toolTip="Cancelar (Esc)")
    dialogo.boton_cancelar.setAutoDefault(False)
    dialogo.boton_cancelar.clicked.connect(dialogo.reject)
    dialogo.boton_ok = QPushButton("Aceptar", toolTip="Aceptar (Enter)")
    dialogo.boton_ok.setDefault(True)
    dialogo.boton_ok.clicked.connect(al_aceptar)
    fila = QHBoxLayout()
    fila.addWidget(dialogo.boton_ayuda)
    fila.addStretch(1)
    fila.addWidget(dialogo.boton_cancelar)
    fila.addWidget(dialogo.boton_ok)
    layout.addLayout(fila)
    return fila


def elegir_paquete(dialogo, titulo):
    """El archivo de plugin que elige la persona, empezando por la última carpeta usada (o Descargas)."""
    prefs = getattr(dialogo.parent(), "prefs", None)
    ajustes = prefs.q if prefs is not None else QSettings(NOMBRE_APP, NOMBRE_APP)
    carpeta = ajustes.value(_CARPETA_PLUGIN, "", type=str)
    # Una carpeta temporal (de una descarga o de las pruebas) no es «la última que usaste»: se borra sola.
    if not os.path.isdir(carpeta) or Path(carpeta).resolve().is_relative_to(Path(tempfile.gettempdir()).resolve()):
        descargas = QStandardPaths.writableLocation(QStandardPaths.DownloadLocation)
        carpeta = descargas if os.path.isdir(descargas) else str(Path.home())
    ruta, _ = QFileDialog.getOpenFileName(dialogo, titulo, carpeta, "Plugins (*.whl *.omplugin)")
    if ruta:
        ajustes.setValue(_CARPETA_PLUGIN, str(Path(ruta).absolute().parent))
    return ruta


def instalar_rueda(dialogo, ruta, nombre=None, version=None):
    """Revisa un .whl sin importarlo, pide confirmación y lo guarda SIN activarlo. Devuelve su id, o None si la persona
    dijo que no. `nombre`/`version`: el plugin que le falta a un diseño (P-450); otro archivo se rechaza."""
    avisos = []
    punto = sdk_paquetes.inspeccionar(Path(ruta), sdk.GRUPO_ENTRADA, sdk._id_valido, avisar=avisos.append)
    if nombre is not None and punto.name != nombre:
        raise ValueError(f"Ese archivo es el plugin «{punto.name}», no «{nombre}»")
    esta = sdk._version_de_paquete(None, Path(ruta))
    if version and esta and esta != version:
        avisos.insert(0, (f"El diseño usa la versión {version}; este archivo es la {esta}.", ""))
    from .dialogo_instalar_plugin import DialogoInstalarPlugin     # perezoso: importa la galería, que importa este módulo
    confirmacion = DialogoInstalarPlugin(punto.name, sdk_permisos.permisos_paquete(Path(ruta)), avisos, dialogo)
    aceptado = confirmacion.exec() == QDialog.Accepted
    confirmacion.deleteLater()
    if not aceptado:
        return None
    return sdk.instalar_plugin(ruta, nombre)


def pixmap_plugin(icono):
    """P-494: el ícono propio del plugin ('png' | 'svg', bytes) dibujado en el lado de la tarjeta; el genérico si no
    hay uno o no se puede dibujar."""
    generico = iconos.pixmap("plugins", _LADO_ICONO)
    if icono is None:
        return generico
    formato, datos = icono
    escala = generico.devicePixelRatio()
    lado = int(_LADO_ICONO * escala)
    if formato == "png":
        origen = QPixmap()
        if not origen.loadFromData(datos, "PNG"):
            return generico
        resultado = origen.scaled(lado, lado, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    else:
        from PySide6.QtSvg import QSvgRenderer      # perezoso: solo si hay un ícono SVG
        dibujo = QSvgRenderer(datos)
        if not dibujo.isValid():
            return generico
        resultado = QPixmap(lado, lado)
        resultado.fill(Qt.transparent)
        pintor = QPainter(resultado)
        dibujo.render(pintor, QRectF(0, 0, lado, lado))
        pintor.end()
    resultado.setDevicePixelRatio(escala)
    return resultado


class TarjetaPlugin(QFrame):
    """P-492: un plugin de la lista: ícono, nombre, versión, etiqueta, descripción siempre a la vista, interruptor de
    activar, «Mostrar carpeta» y «Eliminar»; lo avanzado va plegado en «Más opciones». Solo se dibuja: lo que hace cada
    botón lo decide DialogoPlugins."""

    def __init__(self, nombre, version, descripcion, etiqueta, interruptor, icono=None):
        super().__init__()
        self.nombre, self.descripcion, self.item = nombre, descripcion, None
        self.setObjectName("tarjeta_plugin")
        self.setAttribute(Qt.WA_StyledBackground)
        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(*(temas.ESPACIO_3,) * 4)
        raiz.setSpacing(temas.ESPACIO_2)
        arriba = QHBoxLayout()
        arriba.setSpacing(temas.ESPACIO_3)
        self.icono = QLabel()
        self.icono.setPixmap(pixmap_plugin(icono))
        arriba.addWidget(self.icono, 0, Qt.AlignTop)
        textos = QVBoxLayout()
        textos.setSpacing(temas.ESPACIO_1)
        titulo = QHBoxLayout()
        titulo.setSpacing(temas.ESPACIO_2)
        self.titulo = QLabel(nombre)
        temas.poner_rol(self.titulo, "titulo")
        self.version = QLabel(f"versión {version}" if version else "")
        temas.poner_rol(self.version, "tenue")
        self.etiqueta = QLabel()
        titulo.addWidget(self.titulo)
        titulo.addWidget(self.version)
        titulo.addWidget(self.etiqueta)
        titulo.addStretch(1)
        textos.addLayout(titulo)
        self.texto = QLabel(descripcion or "Sin descripción", wordWrap=True)
        temas.poner_rol(self.texto, "tenue")
        textos.addWidget(self.texto)
        self.firma = QLabel()           # P-579: «Firma: …», solo si el plugin viene de un .whl
        self.firma.setTextFormat(Qt.PlainText)
        self.firma.hide()
        textos.addWidget(self.firma)
        self.aislamiento = QLabel()     # B-1630: «⚠ Sin aislamiento: …», solo si es un .whl y esta máquina no lo confina
        self.aislamiento.setTextFormat(Qt.PlainText)
        temas.poner_rol(self.aislamiento, "error")
        self.aislamiento.hide()
        textos.addWidget(self.aislamiento)
        arriba.addLayout(textos, 1)
        self.interruptor = QCheckBox("Activar", toolTip="Activarlo al tocar Aceptar")
        self.interruptor.setVisible(interruptor)
        arriba.addWidget(self.interruptor, 0, Qt.AlignTop)
        raiz.addLayout(arriba)
        abajo = QHBoxLayout()
        self.carpeta = QPushButton("Mostrar carpeta", toolTip="Abrir la carpeta de este plugin")
        self.eliminar = QPushButton("Eliminar", toolTip="Eliminar este plugin")
        self.mas = QToolButton(text="Más opciones", checkable=True, toolTip="Correr, actualizar, autorizar y más")
        self.mas.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.mas.setArrowType(Qt.RightArrow)
        self.mas.toggled.connect(lambda abierto: self.mas.setArrowType(Qt.DownArrow if abierto else Qt.RightArrow))
        abajo.addWidget(self.carpeta)
        abajo.addWidget(self.eliminar)
        abajo.addStretch(1)
        abajo.addWidget(self.mas)
        raiz.addLayout(abajo)
        self.zona = QWidget()           # acá se muestran las acciones del plugin elegido
        QVBoxLayout(self.zona).setContentsMargins(0, 0, 0, 0)
        self.zona.hide()
        raiz.addWidget(self.zona)
        self.poner_etiqueta(*(etiqueta or ("", "tenue")))

    def poner_etiqueta(self, texto, rol):
        self.etiqueta.setText(texto)
        self.etiqueta.setVisible(bool(texto))
        temas.poner_rol(self.etiqueta, rol)

    def poner_firma(self, firma):
        """`firma`: el dict de `sdk_firmas_whl.estado_de` o None (sin .whl: nada que mostrar)."""
        if firma is None:
            self.firma.hide()
            return
        estado, nombre = firma["state"], firma["name"]
        texto = {"trusted": f"Firma: de confianza ({nombre} · {(firma['fingerprint'] or '')[:8]})", "untrusted": "Firma: firmante desconocido",
                 "unsigned": "Sin firma", "invalid": "⚠ Firma inválida", "unavailable": "No disponible: falta cryptography"}[estado]
        self.firma.setText(texto)
        # el nombre de un firmante desconocido lo escribió él: no se muestra como si fuera verdad, solo como lo que dice ser
        quien = f"\nDice llamarse: {nombre}" if estado == "untrusted" else ""
        self.firma.setToolTip(_sin_html(firma["message"] + quien + (f"\nHuella SHA-256: {firma['fingerprint']}" if firma["fingerprint"] else "")))
        temas.poner_rol(self.firma, {"trusted": "ok", "invalid": "error"}.get(estado, "tenue"))
        self.firma.show()

    def poner_aislamiento(self, sistema, suelto=()):
        """`sistema`: el dict de `sdk_proceso.estado_de_plugins`. `suelto`: los permisos aprobados que lo dejan correr sin confinar
        aunque la máquina aísle (B-1751). Un renglón con ⚠ (UX-9); el resto, al pasar el mouse."""
        if sistema["blocked"]:
            texto, ayuda = f"No arranca: {sistema['blocked']}", "Revisá los permisos y el espacio de la carpeta de datos."
        elif sistema["isolated"] is False:
            texto = f"Sin aislamiento: {sistema['reason']}"
            ayuda = "Esta máquina no lo confina: puede usar la red y tus archivos aunque no se lo apruebes."
        elif suelto:
            texto = "Sin aislamiento: red o programas aprobados"
            ayuda = "En Linux, un plugin con red o programas aprobados corre sin confinar: también puede usar tus archivos."
        else:
            self.aislamiento.hide()
            return
        self.aislamiento.setText(f"⚠ {texto}" if len(texto) < 58 else f"⚠ {texto[:56]}…")
        self.aislamiento.setToolTip(_sin_html("\n".join(filter(None, (texto, ayuda, sistema["detail"])))))
        self.aislamiento.show()

    def plegar(self):
        self.mas.blockSignals(True)
        self.mas.setChecked(False)
        self.mas.setArrowType(Qt.RightArrow)
        self.mas.blockSignals(False)
        self.zona.hide()

    def elegida(self, si):
        self.setProperty("actual", si)
        estilo = self.style()
        estilo.unpolish(self)
        estilo.polish(self)


class _FilaTarjeta(QStyledItemDelegate):
    """La tarjeta dibuja todo: la fila no pinta su tilde ni su texto y la tarjeta ocupa la fila entera."""

    def paint(self, painter, option, index):
        pass

    def updateEditorGeometry(self, editor, option, index):
        editor.setGeometry(option.rect)


class _ListaTarjetas(QListWidget):
    """Avisa cuando cambia de ancho: cada tarjeta ocupa todo el ancho y su alto depende de él."""
    redimensionada = Signal()

    def resizeEvent(self, evento):
        super().resizeEvent(evento)
        self.redimensionada.emit()

    def keyPressEvent(self, evento):
        """Espacio activa o desactiva el plugin elegido: con un widget por fila, Qt ya no lo hace solo."""
        item = self.currentItem()
        if evento.key() == Qt.Key_Space and item is not None and item.flags() & Qt.ItemIsUserCheckable:
            if item.flags() & Qt.ItemIsEnabled:
                item.setCheckState(Qt.Unchecked if item.checkState() == Qt.Checked else Qt.Checked)
            return
        super().keyPressEvent(evento)


class DialogoPlugins(QDialog):
    """Selecciona complementos de confianza y recarga los activos cuyo código cambió (P-407)."""

    def __init__(self, parent=None, marcar=None):
        super().__init__(parent)
        self.setWindowTitle("Plugins")
        self.setWindowIcon(iconos.icono("plugins"))
        self.setObjectName("dlg_plugins")
        self.ensurePolished()     # con la letra del tema: que un error de 60 letras entre en un renglón (UX-9, UX-17)
        self.setMinimumWidth(self.fontMetrics().averageCharWidth() * 84)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Activá solo plugins de confianza.", wordWrap=True))
        arriba = QHBoxLayout()
        self.instalar = QPushButton("Instalar plugin…", toolTip="Elegir un plugin de tu computadora")
        self.instalar.clicked.connect(self._instalar)
        self.desde_url = QPushButton("Instalar desde URL…", toolTip="Bajar un plugin de una release de GitHub")
        self.desde_url.clicked.connect(self._instalar_url)
        self.firmantes = QPushButton("Firmantes…", toolTip="Quién firma los plugins en los que confiás")
        self.firmantes.clicked.connect(self._firmantes)
        self.buscar = QLineEdit(placeholderText="Buscar plugin", clearButtonEnabled=True,
                                toolTip="Buscar por nombre o descripción")
        self.buscar.textChanged.connect(self._filtrar)
        arriba.addWidget(self.instalar)
        arriba.addWidget(self.desde_url)
        arriba.addWidget(self.firmantes)
        arriba.addWidget(self.buscar, 1)
        layout.addLayout(arriba)
        self.lista = _ListaTarjetas()
        self.lista.setItemDelegate(_FilaTarjeta(self.lista))
        self.lista.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)     # la tarjeta se adapta al ancho
        self.lista.setSpacing(temas.ESPACIO_1)
        self.lista.setMinimumHeight(self.fontMetrics().lineSpacing() * 4)
        self.lista.redimensionada.connect(self._ajustar)
        layout.addWidget(self.lista, 1)
        # Las acciones del plugin elegido: una sola caja que se muestra dentro de su tarjeta («Más opciones»).
        # Se crean en orden de importancia; `_acomodar` muestra solo los que sirven para el elegido.
        self.opciones = QWidget(self)
        self.opciones.hide()
        self.aprobar = QPushButton("Aprobar…", self.opciones)
        self.aprobar.clicked.connect(self._aprobar_rueda)
        self.recargar = QPushButton("Recargar", self.opciones)
        self.recargar.clicked.connect(lambda: self._recargar())     # `clicked` manda un bool: no es la ruta
        self.autorizar = QPushButton("Autorizar…", self.opciones)
        self.autorizar.clicked.connect(self._autorizar)
        self.correr = QPushButton("Correr tarea…", self.opciones)
        self.correr.clicked.connect(self._correr)
        self.diagnostico = QPushButton("Diagnosticar", self.opciones)
        self.diagnostico.setAutoDefault(False)
        self.diagnostico.clicked.connect(self._diagnosticar)
        self.actualizar = QPushButton("Actualizar…", self.opciones)
        self.actualizar.clicked.connect(self._actualizar)
        self.preferencias = QPushButton("Preferencias…", self.opciones)
        self.preferencias.clicked.connect(self._preferencias)
        self.acciones = QGridLayout(self.opciones)
        self.acciones.setContentsMargins(0, 0, 0, 0)
        self.detalle_diagnostico = QPlainTextEdit(readOnly=True)
        self.detalle_diagnostico.setMaximumHeight(self.fontMetrics().lineSpacing() * 8)
        self.detalle_diagnostico.hide()
        layout.addWidget(self.detalle_diagnostico)
        self._hilo_diagnostico = None
        self._nombre_diagnostico = None
        self._cancelar_diagnostico = threading.Event()
        self._reloj_diagnostico = QTimer(self, interval=100)
        self._reloj_diagnostico.timeout.connect(self._fin_diagnostico)
        self.estado = QLabel()
        self.estado.setTextFormat(Qt.PlainText)
        self.estado.setWordWrap(True)
        layout.addWidget(self.estado)
        pie = _pie(self, layout, "Marcá los plugins que querés usar y tocá Aceptar.\n"
                   "Salen en UTILIDADES › COMPLEMENTOS.", self._guardar)
        # B-1163: el ancho mínimo por letras no alcanza con la letra grande o la pantalla escalada: el pie entero entra.
        margen = layout.contentsMargins()
        self.setMinimumWidth(max(self.minimumWidth(), pie.minimumSize().width() + margen.left() + margen.right()))
        # Alto de partida: al elegir otro plugin cambia la lista, no la ventana.
        self.resize(self.minimumWidth(), self.fontMetrics().lineSpacing() * 28)
        self._items = {}
        self._nativos = {}
        self._bajada = None      # (hilo, resultado, botones) mientras baja un plugin de una URL (P-493)
        self._reloj_bajada = QTimer(self, interval=150)
        self._reloj_bajada.timeout.connect(self._revisar_bajada)
        self._tarjetas = {}      # id → su TarjetaPlugin (todas: tildables, nativos y no disponibles)
        self._editables = set()
        self._cambiadas = {}     # id → permisos nuevos, de los plugins cuya rueda cambió desde que se aprobó (P-525)
        self.tarea = None        # plugin cuya tarea abre la ventana al cerrar esta tarjeta (ver _correr)
        self.lista.currentItemChanged.connect(self._olvidar_resultado)     # antes: el nuevo puede decir lo suyo
        self.lista.currentItemChanged.connect(self._plegar_otras)
        self.lista.currentItemChanged.connect(self._habilitar_edicion)
        self.lista.itemChanged.connect(self._sincronizar_interruptor)
        self._listar(set(sdk.autorizados()) | ({marcar} if marcar else set()))   # P-450: tildado, se activa con Aceptar

    def _listar(self, seleccion):
        abierta = next((n for n, tarjeta in self._tarjetas.items() if tarjeta.mas.isChecked()), None)
        self.opciones.hide()
        self.opciones.setParent(self)     # la caja de acciones no se borra con la tarjeta que la llevaba
        self._editables = set()
        self._cambiadas = {}
        self._tarjetas.clear()
        self.lista.clear()
        self._items.clear()
        self._nativos.clear()
        self._habilitar_edicion()
        self.estado.clear()
        try:
            instalados = sdk.plugins_instalados()
            self._editables = sdk.plugins_editables()
            nativos = sdk_gestor_nativo.instalados()
            detalles = sdk.detalles_plugins()
        except Exception:
            _LOG.exception("No se pudieron descubrir plugins")
            _decir(self.estado, "No se pudieron listar los plugins", True)
            self.boton_ok.setEnabled(False)
            self.instalar.setEnabled(False)
            self.desde_url.setEnabled(False)
            return False
        autorizados = set(sdk.autorizados())
        sistema = sdk_proceso.estado_de_plugins() if any((sdk.carpeta_datos() / "plugins" / f"{n}.whl").is_file() for n in instalados) else None
        self._cambiadas = {n: nuevos for n in instalados if (nuevos := self._rueda_cambio(n)) is not None}
        for nombre in sorted(set(instalados) | seleccion):
            cantidad = instalados.get(nombre, 0)
            texto = nombre if cantidad == 1 else f"{nombre} (no disponible)"
            item = QListWidgetItem(texto, self.lista)
            item.setData(Qt.UserRole, nombre)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked if nombre in seleccion and cantidad == 1 else Qt.Unchecked)
            detalle = detalles.get(nombre, {})
            descripcion = detalle.get("descripcion") or (sdk.CARGADOS[nombre].descripcion if nombre in sdk.CARGADOS else "")
            etiqueta = ("Autorizado", "ok") if nombre in autorizados and cantidad == 1 else None
            aviso = None
            if cantidad != 1:
                item.setFlags(item.flags() & ~Qt.ItemIsEnabled)
                aviso = "No disponible: ausente o duplicado"
                descripcion = descripcion or aviso
            else:
                self._items[nombre] = item
                if nombre in sdk.ERRORES_CARGA:
                    item.setText(f"{nombre} (no cargó)")
                    aviso = f"No disponible: {_motivo(sdk.ERRORES_CARGA[nombre], 300)}"
                    etiqueta = ("No cargó", "error")
                elif nombre in sdk.CARGADOS:
                    aviso = sdk.CARGADOS[nombre].descripcion or "Activo"
                if nombre in self._cambiadas:
                    etiqueta = ("Rueda cambió", "error")
                    aviso = "La rueda cambió: revisá sus permisos y aprobala"
            self._poner_tarjeta(nombre, item, detalle.get("version"), descripcion, etiqueta, cantidad == 1, aviso,
                               detalle.get("icono"))
            rueda = sdk.carpeta_datos() / "plugins" / f"{nombre}.whl"
            self._tarjetas[nombre].poner_firma(sdk_firmas_whl.estado_de(rueda) if cantidad == 1 and rueda.is_file() else None)
            if cantidad == 1 and rueda.is_file():
                self._tarjetas[nombre].poner_aislamiento(sistema, sdk_proceso.suelto_por_permisos(nombre, rueda))
        for nombre, registro in nativos.items():    # no se tildan: se autorizan con su ventana
            datos = sdk_gestor_nativo.resumen(registro)
            item = QListWidgetItem(f"{nombre} {datos['version']} "
                                   f"({'autorizado' if datos['granted'] else 'sin autorizar'})", self.lista)
            item.setData(Qt.UserRole, nombre)
            item.setFlags(item.flags() & ~Qt.ItemIsUserCheckable)
            aviso = datos["publisher"]["message"] + "\n" + (datos["unavailable_reason"]
                    or datos["isolation_notice"] or "Plugin nativo: corre fuera de OmniCAD")
            titulos = ", ".join(t["title"] for t in datos["tasks"])
            self._nativos[nombre] = item
            self._poner_tarjeta(nombre, item, datos["version"], f"Tareas: {titulos}" if titulos else "Plugin nativo",
                                ("Autorizado", "ok") if datos["granted"] else ("Sin autorizar", "tenue"), False, aviso,
                                sdk_gestor_nativo.icono(registro))
        self._habilitar_edicion()
        if nativos and (aviso := sdk_aislamiento_nativo.estado_aislamiento().get("notice")):
            _decir(self.estado, aviso)
        if not instalados and not nativos:
            _decir(self.estado, "No hay plugins instalados")
        if "OMNICAD_PLUGINS" in os.environ:
            self.instalar.setEnabled(False)
            self.desde_url.setEnabled(False)
            self.lista.setEnabled(False)
            self.boton_ok.setEnabled(False)
            _decir(self.estado, "Controlado por OMNICAD_PLUGINS")
        self._ajustar()
        self._filtrar()
        if abierta in self._tarjetas:     # una acción (autorizar, actualizar…) no cierra lo que la persona abrió
            self._tarjetas[abierta].mas.setChecked(True)
        return True

    def _poner_tarjeta(self, nombre, item, version, descripcion, etiqueta, interruptor, aviso, icono=None):
        tarjeta = TarjetaPlugin(nombre, version, descripcion, etiqueta, interruptor, icono)
        tarjeta.item = item
        tarjeta.setToolTip(_sin_html(aviso or ""))
        tarjeta.setEnabled(bool(item.flags() & Qt.ItemIsEnabled))
        tarjeta.interruptor.setChecked(item.checkState() == Qt.Checked)
        self.lista.setItemWidget(item, tarjeta)
        self._tarjetas[nombre] = tarjeta
        # Tocar algo de una tarjeta la elige: los botones de «Más opciones» actúan sobre la elegida.
        tarjeta.interruptor.toggled.connect(lambda marcado, i=item: (
            self.lista.setCurrentItem(i), i.setCheckState(Qt.Checked if marcado else Qt.Unchecked)))
        tarjeta.carpeta.clicked.connect(lambda _=False, n=nombre: self._mostrar_carpeta(n))
        tarjeta.eliminar.clicked.connect(lambda _=False, i=item: (self.lista.setCurrentItem(i), self._eliminar()))
        tarjeta.mas.toggled.connect(lambda abierto, n=nombre: self._abrir_opciones(n, abierto))

    def _sincronizar_interruptor(self, item):
        """El tilde de la lista (Espacio, o el interruptor de la tarjeta) y el interruptor muestran lo mismo."""
        tarjeta = self._tarjetas.get(item.data(Qt.UserRole))
        if tarjeta is not None and tarjeta.interruptor.isChecked() != (item.checkState() == Qt.Checked):
            tarjeta.interruptor.blockSignals(True)
            tarjeta.interruptor.setChecked(item.checkState() == Qt.Checked)
            tarjeta.interruptor.blockSignals(False)

    def _plegar_otras(self, actual, anterior):
        """«Más opciones» es de una sola tarjeta a la vez: la elegida. Con una prueba corriendo no se cambia de plugin."""
        if self._hilo_diagnostico is not None and anterior is not None and actual is not anterior:
            self.lista.setCurrentItem(anterior)
            return
        for tarjeta in self._tarjetas.values():
            tarjeta.elegida(tarjeta.item is actual)
            if tarjeta.item is not actual and tarjeta.mas.isChecked():
                tarjeta.plegar()
        self._ajustar()

    def _abrir_opciones(self, nombre, abierto):
        tarjeta = self._tarjetas[nombre]
        if abierto:
            self.lista.setCurrentItem(tarjeta.item)       # pliega las demás y deja las acciones para esta
            tarjeta.zona.layout().addWidget(self.opciones)
            self.opciones.show()
        tarjeta.zona.setVisible(abierto)
        self._ajustar()

    def _ajustar(self):
        """Cada tarjeta ocupa el ancho de la lista y el alto que su texto necesita con ese ancho."""
        ancho = self.lista.viewport().width() - 2 * self.lista.spacing()     # con su espacio a cada lado
        for tarjeta in self._tarjetas.values():
            tarjeta.layout().activate()
            tarjeta.item.setSizeHint(QSize(ancho, tarjeta.layout().totalHeightForWidth(ancho)))

    def _filtrar(self, *_):
        texto = self.buscar.text().strip().lower()
        for nombre, tarjeta in self._tarjetas.items():
            tarjeta.item.setHidden(texto not in f"{nombre} {tarjeta.descripcion}".lower())

    def _mostrar_carpeta(self, nombre):
        carpeta = sdk_gestor_nativo.carpeta() / nombre if nombre in self._nativos else sdk.carpeta_datos() / "plugins"
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(carpeta)))

    def _nombre_elegido(self):
        return next((n for n, item in (*self._items.items(), *self._nativos.items())
                     if item is self.lista.currentItem()), None)

    def _rueda_activa(self, nombre):
        """Un .whl instalado por la persona y activado: se puede cambiar en caliente."""
        return nombre in sdk.autorizados() and "OMNICAD_PLUGINS" not in os.environ and self._tiene_rueda(nombre)

    def _tiene_rueda(self, nombre):
        """Instalado desde «Instalar plugin…»: uno externo (pip) no se actualiza ni se elimina acá."""
        return nombre in self._items and (sdk.carpeta_datos() / "plugins" / f"{nombre}.whl").is_file()

    def _a_recargar(self, nombre=None):
        """`nombre` (por defecto el elegido), si está activado; con OMNICAD_PLUGINS la lista está bloqueada: todos los
        de la variable."""
        activos = [n for n in sdk.autorizados() if n in self._items]
        if "OMNICAD_PLUGINS" in os.environ:
            return activos
        return [n for n in activos if n == (nombre or self._nombre_elegido())]

    def _acciones_de(self, nombre):
        """(botón, ¿sirve?) de «Más opciones» para este plugin, en el orden en que se muestran."""
        nativo = nombre in self._nativos
        con_preferencias = (nombre in sdk.CARGADOS and bool(sdk.CARGADOS[nombre]._preferencias)
                            or nativo and bool(sdk_gestor_nativo.config(nombre)))
        botones = [(self.aprobar, nombre in self._cambiadas), (self.recargar, bool(self._a_recargar(nombre))),
                   (self.autorizar, nativo), (self.correr, nativo), (self.diagnostico, nativo),
                   (self.actualizar, nativo or self._tiene_rueda(nombre)), (self.preferencias, con_preferencias)]
        if nativo and sdk_gestor_nativo.concedido(nombre):   # ya autorizado: primero la tarea; «Quitar autorización» al final
            botones.append(botones.pop(2))
        return botones

    def _recargar(self, ruta=None, aceptados=()):
        """P-407: recarga (con `ruta`, antes cambia el .whl) sin cerrar la ventana de Plugins."""
        nombres, ventana = self._a_recargar() if ruta is None else [self._nombre_elegido()], self.parent()
        marcados = {n for n, item in self._items.items() if item.checkState() == Qt.Checked}
        try:
            for nombre in nombres:
                if hasattr(ventana, "recargar_plugin"):
                    ventana.recargar_plugin(nombre, ruta, aceptados)
                elif ruta is None:
                    sdk_recarga.recargar(nombre)
                else:
                    sdk_recarga.actualizar_activo(nombre, ruta, aceptados=aceptados)
        except Exception as exc:
            _LOG.exception("No se pudo recargar el plugin")
            _decir(self.estado, _motivo(exc), True)
            return
        if self._listar(marcados):
            if len(nombres) == 1:
                self.lista.setCurrentItem(self._items.get(nombres[0]))
            _decir(self.estado, "Actualizado" if ruta else "Recargado", ok=True)

    def _motivo_edicion(self, nombre):
        """Por qué «Actualizar…» o «Eliminar» de este plugin están en gris."""
        if "OMNICAD_PLUGINS" in os.environ:
            return "No disponible: configuración externa"
        if self._rueda_activa(nombre):
            return "No disponible: destildalo y reiniciá"
        return "No disponible: externo, activo o en uso"

    def _habilitar_edicion(self, *_):
        nombre = self._nombre_elegido()
        nativo = nombre in self._nativos
        habilitado = nombre in self._editables or nativo
        motivo = "No disponible: elegí un plugin" if nombre is None else self._motivo_edicion(nombre)
        self.actualizar.setEnabled(habilitado or self._rueda_activa(nombre))
        self.actualizar.setToolTip("Actualizar el plugin elegido" if self.actualizar.isEnabled() else motivo)
        for propio, tarjeta in self._tarjetas.items():      # «Eliminar» y «Mostrar carpeta» son de cada tarjeta
            es_nativo = propio in self._nativos
            local = es_nativo or self._tiene_rueda(propio)      # uno externo (pip) no se elimina ni se abre acá
            anda = propio in self._editables or es_nativo
            tarjeta.eliminar.setVisible(local)
            tarjeta.carpeta.setVisible(local)
            tarjeta.eliminar.setEnabled(anda)
            tarjeta.eliminar.setToolTip("Eliminar este plugin" if anda else self._motivo_edicion(propio))
            tarjeta.mas.setVisible(any(sirve for _, sirve in self._acciones_de(propio)))
        recargables = self._a_recargar()
        self.recargar.setEnabled(bool(recargables))
        self.recargar.setToolTip("Toma sus cambios sin reiniciar" if recargables else
                                 "No disponible: los nativos no lo necesitan" if nativo else
                                 "No disponible: marcá un plugin y aceptá" if nombre else "No disponible: elegí un plugin")
        con_preferencias = (nombre in sdk.CARGADOS and bool(sdk.CARGADOS[nombre]._preferencias)
                            or nativo and bool(sdk_gestor_nativo.config(nombre)))
        self.preferencias.setEnabled(con_preferencias)
        self.preferencias.setToolTip("Opciones del plugin elegido" if con_preferencias
                                     else "No disponible: el plugin no está activo o no tiene opciones")
        concedido = nativo and sdk_gestor_nativo.concedido(nombre)
        disponible = nativo and sdk_gestor_nativo.disponible()
        self.diagnostico.setEnabled(nativo)
        self.diagnostico.setToolTip("Comprobar archivos y autopruebas" if concedido and disponible else
                                    "Comprobar archivos sin ejecutar" if nativo else
                                    "No disponible: elegí un plugin nativo")
        if nombre != self._nombre_diagnostico:
            self.detalle_diagnostico.hide()
        self.autorizar.setEnabled(nativo)
        self.autorizar.setText("Quitar autorización" if concedido else "Autorizar…")
        self.autorizar.setToolTip("Que deje de correr hasta que lo autorices otra vez" if concedido
                                  else "Ver qué puede hacer y autorizarlo" if nativo
                                  else "No disponible: elegí un plugin nativo (.omplugin)")
        motivo = ("No disponible: elegí un plugin nativo" if not nativo
                   else sdk_gestor_nativo.motivo_no_disponible() if not disponible
                  else "No disponible: primero autorizalo" if not concedido
                  else "No disponible: no hay un diseño abierto" if getattr(self.parent(), "doc", None) is None
                  else "No disponible: el plugin no trae tareas"
                  if not sdk_gestor_nativo.instalados()[nombre]["manifest"].get("tasks") else None)
        self.correr.setEnabled(motivo is None)
        self.correr.setToolTip(motivo or "Correr una tarea del plugin sobre una copia de los cuerpos")
        self._acomodar(*self._acciones_de(nombre))
        if nombre in sdk.ERRORES_CARGA:
            _decir(self.estado, f"No cargó: {_motivo(sdk.ERRORES_CARGA[nombre])}", True)
        if nombre in self._cambiadas:
            _decir(self.estado, "La rueda cambió: aprobala en «Más opciones»", True)

    def _rueda_cambio(self, nombre):
        """P-525: None si la rueda es la que se aprobó (o no hay); si cambió, los permisos que todavía no aprobaste."""
        ruta = sdk.carpeta_datos() / "plugins" / f"{nombre}.whl"
        if not ruta.is_file():
            return None
        try:
            e = sdk_aprobaciones.estado(nombre, ruta)
            if not e["aprobado"] or e["vigente"]:
                return None
            return [p for p in sdk_aprobaciones.declarados(ruta) if p not in e["permisos"]]
        except (OSError, ValueError, BadZipFile):
            _LOG.exception("No se pudo revisar la rueda de %s", nombre)
            return None

    def _aprobar_rueda(self):
        nombre = self._nombre_elegido()
        if nombre not in self._cambiadas:
            return
        detalle = _vinetas(self._cambiadas[nombre]) or "Pide lo mismo que aprobaste."
        suelto = _aviso_suelto(self._correra_suelto(nombre))     # B-1751: la pregunta no se esquiva con una rueda cambiada
        if QMessageBox.question(self, "Aprobar plugin", f"La rueda de «{nombre}» cambió.\nPermisos nuevos:\n{detalle}{suelto}\n¿Aprobar?",
                                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        try:
            sdk_aprobaciones.aprobar(nombre, sdk.carpeta_datos() / "plugins" / f"{nombre}.whl")
        except (OSError, ValueError, BadZipFile) as exc:
            _LOG.exception("No se pudo aprobar la rueda")
            _decir(self.estado, f"No se pudo aprobar: {_motivo(exc)}", True)
            return
        marcados = {n for n, item in self._items.items() if item.checkState() == Qt.Checked}
        if self._listar(marcados):
            self.lista.setCurrentItem(self._items.get(nombre))
            _decir(self.estado, "Aprobado: tocá Recargar o Aceptar para usarlo", ok=True)

    def _olvidar_resultado(self, *_):
        """Un ✓ o un ⚠ es del plugin de antes; los avisos sin ícono quedan."""
        if self.estado.text().startswith(("✓", "⚠")):
            self.estado.clear()
            self.estado.setToolTip("")

    def _acomodar(self, *botones):
        """De a dos y solo los que sirven: el resto no ocupa lugar. Lo que sirve pero está trabado queda gris."""
        for boton, sirve in botones:
            self.acciones.removeWidget(boton)
            boton.setVisible(sirve)
        for i, boton in enumerate(boton for boton, sirve in botones if sirve):
            self.acciones.addWidget(boton, i // 2, i % 2)
        self.acciones.activate()    # B-1161: sin esto, hasta el próximo ciclo los botones nuevos quedan en la esquina

    def _correr(self):
        # Esta tarjeta es modal: si la tarea se abriera encima, el resultado quedaría tapado y Ctrl+Z no andaría
        # hasta cerrarla. Se guarda, se cierra y la ventana abre la tarea (gestionar_plugins).
        nombre = self._nombre_elegido()
        self._guardar()
        if self.result() == QDialog.Accepted:
            self.tarea = nombre

    def _firmantes(self):
        from .pagina_firmantes import DialogoFirmantes
        DialogoFirmantes(self).exec()
        self._listar({n for n, item in self._items.items() if item.checkState() == Qt.Checked})     # la firma de cada tarjeta

    def _preferencias(self):
        nombre = self._nombre_elegido()
        if nombre in sdk.CARGADOS or nombre in self._nativos:
            DialogoPreferenciasPlugin(nombre, self).exec()

    def _autorizar(self):
        nombre = self._nombre_elegido()
        if nombre not in self._nativos:
            return
        if not sdk_gestor_nativo.concedido(nombre):
            if not DialogoAutorizarNativo(nombre, self).exec():
                return
        elif QMessageBox.question(self, "Quitar autorización", "¿Quitar? No va a correr hasta autorizarlo otra vez.",
                                  QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        else:
            try:
                sdk_gestor_nativo.revocar(nombre)
            except (OSError, ValueError) as exc:
                _LOG.exception("No se pudo quitar la autorización")
                _decir(self.estado, f"No se pudo quitar: {_motivo(exc)}", True)
                return
        seleccion = {n for n, item in self._items.items() if item.checkState() == Qt.Checked}
        if self._listar(seleccion):
            self.lista.setCurrentItem(self._nativos.get(nombre))
            autorizado = sdk_gestor_nativo.concedido(nombre)
            _decir(self.estado, "Autorizado" if autorizado else "Autorización quitada", ok=True)
            registro = sdk_gestor_nativo.instalados().get(nombre)
            if autorizado and registro and registro["manifest"].get("self_tests") and sdk_gestor_nativo.disponible():
                self._iniciar_diagnostico(nombre, True)

    def _diagnosticar(self):
        if self._hilo_diagnostico is not None:
            self._cancelar_diagnostico.set()
            self.diagnostico.setEnabled(False)
            _decir(self.estado, "Cancelando diagnóstico…")
            return
        nombre = self._nombre_elegido()
        if nombre in self._nativos:
            self._iniciar_diagnostico(nombre, sdk_gestor_nativo.concedido(nombre) and sdk_gestor_nativo.disponible())

    def _iniciar_diagnostico(self, nombre, ejecutar):
        if self._hilo_diagnostico is not None:
            return
        self._nombre_diagnostico = nombre
        self.detalle_diagnostico.hide()
        self._cancelar_diagnostico.clear()
        buzon = {}
        cancelar = self._cancelar_diagnostico

        def correr():
            try:
                buzon["informe"] = sdk_diagnostico_nativo.diagnosticar(
                    nombre, ejecutar=ejecutar, cancelacion=cancelar)
            except Exception:
                _LOG.exception("No se pudo diagnosticar el plugin")

        self._buzon_diagnostico = buzon
        self._hilo_diagnostico = threading.Thread(target=correr, daemon=True)
        # La lista sigue activa (adentro está «Cancelar prueba»): `_plegar_otras` no deja cambiar de plugin.
        self._controles_diagnostico = {control: control.isEnabled() for control in
            (self.instalar, self.desde_url, self.actualizar, self.preferencias, self.autorizar, self.correr, self.boton_ok,
             *(c for t in self._tarjetas.values() for c in (t.interruptor, t.eliminar, t.mas)))}
        for control in self._controles_diagnostico:
            control.setEnabled(False)
        self.diagnostico.setText("Cancelar prueba")
        self.diagnostico.setToolTip("Cortar la prueba y no iniciar otra")
        self.diagnostico.setEnabled(True)
        _decir(self.estado, "Comprobando motor…" if ejecutar else "Comprobando archivos…")
        self._hilo_diagnostico.start()
        self._reloj_diagnostico.start()

    def _fin_diagnostico(self):
        if self._hilo_diagnostico is None or self._hilo_diagnostico.is_alive():
            return
        self._reloj_diagnostico.stop()
        self._hilo_diagnostico.join()
        self._hilo_diagnostico = None
        for control, habilitado in self._controles_diagnostico.items():
            control.setEnabled(habilitado)
        self.diagnostico.setText("Diagnosticar")
        self._habilitar_edicion()
        informe = self._buzon_diagnostico.get("informe")
        if informe is None:
            _decir(self.estado, "No se pudo comprobar el motor", True)
            return
        estados = [m["state"] for m in informe["motors"]]
        fallido = not informe["integrity"] or any(
            e not in ("passed", "not_declared", "not_run", "canceled") for e in estados)
        if "canceled" in estados or self._cancelar_diagnostico.is_set():
            mensaje = "Diagnóstico cancelado"
        elif fallido:
            mensaje = "Diagnóstico con fallas"
        elif "passed" in estados:
            mensaje = "Pruebas aprobadas"
        else:
            mensaje = "Archivos comprobados"
        _decir(self.estado, mensaje, fallido, ok=mensaje != "Diagnóstico cancelado")
        detalle = [f"Archivos: {'comprobados' if informe['integrity'] else 'no comprobados'}"]
        for motor in informe["motors"]:
            detalle.append(f"{motor['engine']}: {motor['message']}")
            if motor.get("device_message"):
                detalle.append(motor["device_message"])
            detalle.extend(f"  {'OK' if c['ok'] else 'Falla'}: {c['name']} — {c['message']}"
                           for c in motor["checks"])
            if motor["engine_output"]:
                detalle.append(motor["engine_output"])
        self.detalle_diagnostico.setPlainText("\n".join(detalle))
        self.detalle_diagnostico.show()

    def reject(self):
        if self._hilo_diagnostico is not None:
            self._diagnosticar()
            return
        super().reject()

    def _elegir_paquete(self, titulo):
        return elegir_paquete(self, titulo)

    def _actualizar(self):
        nombre = self._nombre_elegido()
        activo = self._rueda_activa(nombre)
        if nombre not in self._editables and nombre not in self._nativos and not activo:
            return
        if not sdk_fabrica.pide_permisos(nombre):
            return self._reemplazar(nombre, activo, None)
        with tempfile.TemporaryDirectory() as temporal:
            self._reemplazar(nombre, activo, sdk_fabrica.rueda_pendiente(nombre, temporal))

    def _reemplazar(self, nombre, activo, de_fabrica):
        """Con `de_fabrica` (P-571: la versión de esta app pide más permisos) no se elige archivo: la persona dice que sí."""
        ruta = de_fabrica or self._elegir_paquete("Actualizar plugin")
        # B-2125: la versión nueva de uno activo puede pedir más: se nombra antes, y sin un sí no se cambia nada.
        nuevos = self._permisos_de_mas(nombre, ruta) if ruta and activo and not de_fabrica else []
        pregunta = ("¿Usar el código nuevo? Solo si confiás en quien lo hizo." if activo
                    else "¿Reemplazar? No se puede deshacer.")
        if de_fabrica:
            pide = ", ".join(sdk_fabrica.pide_permisos(nombre))
            pregunta = f"¿Poner la versión que trae OmniCAD? Pide además: {pide}."
        elif nuevos:
            suelto = _aviso_suelto(sdk_proceso.sueltos_con(nuevos))
            pregunta = (f"La versión nueva pide permisos que antes no:\n{_vinetas(nuevos)}{suelto}\n"
                        "¿Aceptarlos y actualizar? Si no, sigue la versión de ahora.")
        if not ruta or QMessageBox.question(self, "Actualizar plugin", pregunta,
                                             QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        if activo:
            self._recargar(ruta=ruta, aceptados=nuevos)
            return
        # El código nuevo no hereda un tilde puesto sobre la versión anterior.
        seleccion = {n for n, item in self._items.items() if item.checkState() == Qt.Checked} - {nombre}
        try:
            if nombre in self._nativos:
                resultado = sdk_gestor_nativo.actualizar(nombre, ruta)    # la versión nueva pide autorización otra vez
            else:
                sdk.actualizar_plugin(nombre, ruta)
        except Exception as exc:
            _LOG.exception("No se pudo actualizar el plugin")
            _decir(self.estado, f"No se pudo actualizar: {_motivo(exc)}", True)
            return
        if self._listar(seleccion):
            if nombre in self._nativos:
                self.lista.setCurrentItem(self._nativos[nombre])
            _decir(self.estado, _mensaje_alta("Actualizado", resultado) if nombre in self._nativos
                   else "Actualizado. Marcalo para usarlo.", ok=True)

    def _permisos_de_mas(self, nombre, ruta):
        """Lo que la rueda `ruta` declara y la persona todavía no aprobó de `nombre`; vacío si no se puede leer (al
        actualizar se rechaza con su motivo)."""
        try:
            sdk_paquetes.inspeccionar(Path(ruta), sdk.GRUPO_ENTRADA, sdk._id_valido)
            aprobados = (sdk_aprobaciones.registro(nombre) or {}).get("permisos", [])
            return [p for p in sdk_aprobaciones.declarados(ruta) if p not in aprobados]
        except (OSError, ValueError, BadZipFile):
            return []

    def _eliminar(self):
        nombre = self._nombre_elegido()
        if nombre not in self._editables and nombre not in self._nativos:
            return
        if QMessageBox.question(self, "Eliminar plugin", "¿Eliminar? Sus diseños necesitarán el plugin.",
                                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        seleccion = {n for n, item in self._items.items() if item.checkState() == Qt.Checked}
        try:
            borrado = True
            if nombre in self._nativos:
                sdk_gestor_nativo.desinstalar(nombre)
            else:
                borrado = sdk.eliminar_plugin(nombre) is not False
        except Exception as exc:
            _LOG.exception("No se pudo eliminar el plugin")
            aviso = f"No se pudo eliminar: {_motivo(exc)}"
            _decir(self.estado, aviso, True, cartel=len(aviso) > 58)    # el cartel solo si el renglón queda cortado
            return
        if self._listar(seleccion - {nombre}):
            # Windows no soltó la rueda: ya no se ve en la lista y se borra sola al reiniciar (B-1225).
            _decir(self.estado, "Eliminado" if borrado else "No se pudo eliminar: en uso. Se borrará al reiniciar.",
                   error=not borrado, ok=borrado, cartel=False)

    def _instalar(self):
        ruta = self._elegir_paquete("Instalar plugin")
        if ruta:
            self._instalar_ruta(ruta)

    def _pedir_url(self):
        url, aceptado = QInputDialog.getText(self, "Instalar desde URL", "Enlace del archivo .whl o .omplugin en GitHub:")
        return url.strip() if aceptado else ""

    def _instalar_url(self):
        """P-493: baja el archivo en otro hilo (la ventana sigue viva) y lo pasa por el MISMO camino que uno elegido
        en la computadora: sus permisos y su firma se ven y se aceptan antes de instalar; activar es otro paso."""
        url = self._pedir_url()
        if not url or self._bajada is not None:
            return
        try:
            sdk_descarga.validar_url(url)
        except sdk_descarga.ErrorDescarga as exc:
            _decir(self.estado, str(exc), True)
            return
        _decir(self.estado, "Bajando…")
        previos = {boton: boton.isEnabled() for boton in (self.instalar, self.desde_url)}
        for boton in previos:
            boton.setEnabled(False)
        resultado = {"abandonado": False}

        def bajar():
            try:
                resultado["ruta"] = sdk_descarga.descargar(url)
            except sdk_descarga.ErrorDescarga as exc:
                resultado["error"] = str(exc)
            except Exception as exc:    # noqa: BLE001 — un renglón para la persona, el resto al registro
                _LOG.exception("No se pudo bajar el plugin")
                resultado["error"] = f"No se pudo bajar: {_motivo(exc)}"
            if resultado["abandonado"] and "ruta" in resultado:      # la ventana se cerró mientras bajaba
                shutil.rmtree(resultado["ruta"].parent, ignore_errors=True)

        hilo = threading.Thread(target=bajar, daemon=True)
        self._bajada = (hilo, resultado, previos)
        hilo.start()
        self._reloj_bajada.start()

    def _revisar_bajada(self):
        hilo, resultado, previos = self._bajada
        if hilo.is_alive():
            return
        self._reloj_bajada.stop()
        self._bajada = None
        for boton, estaba in previos.items():
            boton.setEnabled(estaba)
        ruta = resultado.get("ruta")
        if ruta is None:
            _decir(self.estado, resultado.get("error", "No se pudo bajar"), True)
            return
        try:
            self._instalar_ruta(str(ruta))
        finally:
            shutil.rmtree(ruta.parent, ignore_errors=True)

    def done(self, resultado):
        if self._bajada is not None:
            self._bajada[1]["abandonado"] = True
            self._reloj_bajada.stop()
        super().done(resultado)

    def _instalar_ruta(self, ruta):
        if Path(ruta).suffix.lower() == ".omplugin":
            self._instalar_nativo(ruta)
            return
        seleccion = {n for n, item in self._items.items() if item.checkState() == Qt.Checked}
        try:
            if instalar_rueda(self, ruta) is None:
                return
        except Exception as exc:
            _LOG.exception("No se pudo instalar el plugin")
            _decir(self.estado, f"No se pudo instalar: {_motivo(exc)}", True)
            return
        if self._listar(seleccion):
            _decir(self.estado, "Instalado. Marcalo para usarlo.", ok=True)

    def _instalar_nativo(self, ruta):
        """Instala sin autorizar: los permisos se ven y se aceptan en «Autorizar…»."""
        seleccion = {n for n, item in self._items.items() if item.checkState() == Qt.Checked}
        try:
            resultado = sdk_gestor_nativo.instalar(ruta)
            nombre = resultado["id"]
        except Exception as exc:
            _LOG.exception("No se pudo instalar el plugin nativo")
            _decir(self.estado, f"No se pudo instalar: {_motivo(exc)}", True)
            return
        if self._listar(seleccion):
            self.lista.setCurrentItem(self._nativos.get(nombre))
            _decir(self.estado, _mensaje_alta("Instalado", resultado), ok=True)

    def _correra_suelto(self, nombre):
        """B-1751: lo que se aprobaría de esta rueda (lo que declara su código) la deja correr sin confinar en Linux."""
        try:
            return bool(sdk_proceso.sueltos_con(sdk_aprobaciones.declarados(sdk.carpeta_datos() / "plugins" / f"{nombre}.whl")))
        except (OSError, ValueError, BadZipFile):
            return False                  # ilegible: no se sabe qué pediría; el arranque la rechaza si no coincide con lo aprobado

    def _confirmar_sin_aislamiento(self, nombres):
        """B-1630: activar un plugin nuevo en una máquina que no lo confina: nada le impide usar red, programas ni tus archivos."""
        # B-1751: se pregunta por TODA rueda nueva (el análisis de lo que declara no ve todo: una rueda ilegible o que esconde la red
        # también correría suelta); solo el paquete de pip, que no tiene rueda, queda afuera.
        nuevos = sorted(n for n in set(nombres) - set(sdk.autorizados()) if (sdk.carpeta_datos() / "plugins" / f"{n}.whl").is_file())
        if not nuevos:
            return True
        aisla = sdk_proceso.estado_de_plugins()["isolated"]
        if aisla is False:
            texto = (f"Esta máquina no aísla plugins: {', '.join(nuevos)} podrá usar la red, otros programas "
                     "y tus archivos aunque no lo apruebes.")
        elif aisla and (sueltos := [n for n in nuevos if self._correra_suelto(n)]):     # aísla, pero con red o programas corre suelto
            texto = f"En Linux, con red o programas un plugin corre sin confinar: {', '.join(sueltos)} tendrá acceso a tus archivos."
        else:
            return True
        return QMessageBox.question(self, "Sin aislamiento", f"{texto}\n¿Activar?", QMessageBox.Yes | QMessageBox.No,
                                    QMessageBox.No) == QMessageBox.Yes

    def _preguntar_permisos(self):
        """B-2156: cada plugin recién tildado sin aprobación vigente se pregunta como al instalarlo; al que se le dice que no
        se destilda. Devuelve {id: (rueda, sha mostrado, permisos mostrados)} de los aceptados (todavía sin aprobar)."""
        from .dialogo_instalar_plugin import DialogoInstalarPlugin     # perezoso: importa la galería, que importa este módulo
        aceptados = {}
        for nombre in sorted(n for n, i in self._items.items() if i.checkState() == Qt.Checked and n not in sdk.autorizados()):
            ruta = sdk.carpeta_datos() / "plugins" / f"{nombre}.whl"
            if not ruta.is_file():
                continue                                                  # paquete de pip: no hay rueda que aprobar
            try:
                sha, permisos = sdk_aprobaciones.huella(ruta), sdk_aprobaciones.declarados(ruta)
                previa = sdk_aprobaciones.registro(nombre)
                if previa and previa["sha256"] == sha and set(permisos) <= set(previa["permisos"]):
                    continue                                              # los de fábrica y los ya aprobados
                pregunta = DialogoInstalarPlugin(nombre, [{"key": p, "text": sdk_permisos.PERMISOS[p]} for p in permisos], [], self, activar=True)
                acepta = pregunta.exec() == QDialog.Accepted
                pregunta.deleteLater()
            except (OSError, ValueError, BadZipFile):
                _LOG.exception("No se pudo leer qué toca %s", nombre)
                _decir(self.estado, f"No se pudo leer «{nombre}»: queda apagado", True)
                acepta = False
            if acepta:
                aceptados[nombre] = (ruta, sha, permisos)
            else:
                self._items[nombre].setCheckState(Qt.Unchecked)
        return aceptados

    def _guardar(self):
        if self._hilo_diagnostico is not None:
            return
        aceptados = self._preguntar_permisos()
        nombres = [n for n, item in self._items.items() if item.checkState() == Qt.Checked]
        if not self._confirmar_sin_aislamiento(nombres):
            return
        try:
            sdk.guardar_autorizados(nombres)
            # después de guardar (que aprueba lo que haya): queda lo que se mostró, y si la rueda ya es otra, apagado y sin aprobar
            if cambiados := [n for n, (ruta, sha, permisos) in aceptados.items() if sdk_aprobaciones.aprobar(n, ruta, permisos)["sha256"] != sha]:
                for n in cambiados:
                    sdk_aprobaciones.revocar(n)
                    self._items[n].setCheckState(Qt.Unchecked)
                sdk.guardar_autorizados([n for n in nombres if n not in cambiados])
                _decir(self.estado, f"«{cambiados[0]}» cambió mientras preguntaba: probá de nuevo", True)
                return
        except Exception:
            _LOG.exception("No se pudo guardar la selección de plugins")
            _decir(self.estado, "No se pudo guardar la selección", True)
            return
        self.accept()


class DialogoPluginFaltante(QDialog):
    """P-450: al abrir un diseño que usa plugins que no están activos, ofrece instalarlos o activarlos en vez de dejar
    los pasos en rojo. Nunca descarga ni instala solo: la persona elige el archivo y confirma, y activarlo es otro paso."""

    def __init__(self, faltan, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Falta un plugin")
        self.setObjectName("dlg_plugin_faltante")
        self.ensurePolished()
        self.setMinimumWidth(self.fontMetrics().averageCharWidth() * 64)     # el texto cabe en 1 renglón (UX-9)
        self.nombre, self.version = faltan[0]
        self.instalado = None          # el plugin que quedó listo para activar, o None
        puesto = self.nombre in sdk.plugins_instalados() or self.nombre in sdk_gestor_nativo.ids()
        mas = f" (+{len(faltan) - 1})" if len(faltan) > 1 else ""
        quien = f"«{self.nombre}»" + (f" {self.version}" if self.version else "")
        layout = QVBoxLayout(self)
        self.texto = QLabel(f"Este diseño necesita {quien}{mas}. " + ("Está apagado." if puesto else "No está instalado."))
        self.texto.setWordWrap(True)
        layout.addWidget(self.texto)
        self.estado = QLabel()
        self.estado.setTextFormat(Qt.PlainText)
        layout.addWidget(self.estado)
        _pie(self, layout, "Elegí el archivo del plugin en tu computadora. OmniCAD no descarga nada: "
                         "instalá solo plugins de gente en la que confiás.", self._aceptar)
        self.boton_cancelar.setText("Ahora no")
        self.boton_ok.setText("Activar…" if puesto else "Instalar…")
        self.boton_ok.setToolTip("Elegir el archivo del plugin" if not puesto else "Abrir Plugins para activarlo")
        self.puesto = puesto
        if "OMNICAD_PLUGINS" in os.environ:
            self.boton_ok.setEnabled(False)
            _decir(self.estado, "No disponible: lo controla OMNICAD_PLUGINS", True)

    def _aceptar(self):
        if not self.puesto:
            ruta = elegir_paquete(self, "Plugin que falta")
            if not ruta:
                return
            try:
                if Path(ruta).suffix.lower() == ".omplugin":
                    raise ValueError("los .omplugin se instalan en Archivo › Administrar plugins")
                if instalar_rueda(self, ruta, self.nombre, self.version) is None:
                    return
            except Exception as exc:
                _LOG.exception("No se pudo instalar el plugin que falta")
                _decir(self.estado, f"No se pudo instalar: {_motivo(exc)}", True)
                return
        self.instalado = self.nombre
        self.accept()


class _CampoCarpeta(QWidget):
    """Preferencia «carpeta» (SDK 1.54): el camino escrito o elegido con «Examinar…»."""

    def __init__(self, valor, parent=None):
        super().__init__(parent)
        fila = QHBoxLayout(self)
        fila.setContentsMargins(0, 0, 0, 0)
        self.edit = QLineEdit(valor)
        self.edit.setMaxLength(1000)
        self.examinar = QPushButton("Examinar…")
        self.examinar.setToolTip("Elegir una carpeta")
        self.examinar.clicked.connect(self._elegir)
        fila.addWidget(self.edit, 1)
        fila.addWidget(self.examinar)

    def _elegir(self):
        carpeta = QFileDialog.getExistingDirectory(self, "Elegir carpeta", self.edit.text())
        if carpeta:
            self.edit.setText(carpeta)

    def text(self):
        return self.edit.text()


class DialogoPreferenciasPlugin(QDialog):
    """Opciones declaradas con `plugin.preferencia`: cinco a la vista y el resto en «Más opciones»."""

    def __init__(self, nombre, parent=None):
        super().__init__(parent)
        self.nombre = nombre
        self.setWindowTitle(f"Preferencias de {nombre}")
        self.setObjectName("dlg_preferencias_plugin")
        layout = QVBoxLayout(self)
        nativos = sdk_gestor_nativo.instalados()
        if nombre in nativos:     # nativo: las opciones que declara su manifiesto
            valores = sdk_gestor_nativo.config(nombre)
            opciones = {c: (c, d, "") for c, d in nativos[nombre]["manifest"].get("config", {}).items()}
            tipos = {}
            self._guardar_en = sdk_gestor_nativo.guardar_config
        else:
            opciones, valores = sdk.CARGADOS[nombre]._preferencias, sdk.preferencias_de(nombre)
            tipos = sdk.CARGADOS[nombre]._pref_tipos
            self._guardar_en = sdk.guardar_preferencias
        mas, resumen = Seccion("Más opciones"), []
        principal = QGridLayout()      # como la grilla de «Más opciones», para que las dos columnas queden alineadas
        principal.setHorizontalSpacing(mas.grilla.horizontalSpacing())
        principal.setVerticalSpacing(mas.grilla.verticalSpacing())
        principal.setColumnStretch(1, 1)
        self.controles = {}
        for i, (clave, (etiqueta, defecto, ayuda)) in enumerate(opciones.items()):
            valor = valores[clave]
            tipo = tipos.get(clave, {}).get("tipo")
            if tipo == "secreto":     # tapado; sin tocar, vuelve la máscara y el secreto guardado queda igual
                control = QLineEdit(sdk.MASCARA_SECRETO if valor else "")
                control.setEchoMode(QLineEdit.Password)
                control.setMaxLength(1000)
            elif tipo == "lista":
                control = QComboBox()
                control.addItems(tipos[clave]["opciones"])
                control.setCurrentText(valor)
            elif tipo == "carpeta":
                control = _CampoCarpeta(valor)
            elif type(defecto) is bool:
                control = QCheckBox()
                control.setChecked(valor)
            elif type(defecto) is int:
                control = QSpinBox()
                control.setRange(-10 ** 9, 10 ** 9)
                control.setValue(valor)
            elif type(defecto) is float:
                control = NumeroDecimal()
                control.setRange(-1e9, 1e9)
                control.setDecimals(4)
                control.setValue(valor)
            else:
                control = QLineEdit(valor)
                control.setMaxLength(1000)
            control.setObjectName(f"pref_{clave}")
            control.setToolTip(ayuda or etiqueta)
            grilla, fila = (principal, i) if i < 5 else (mas.grilla, i - 5)
            rotulo = QLabel(etiqueta, objectName="etiqueta_cmd", wordWrap=True)
            rotulo.setFixedWidth(ANCHO_ETIQUETA)
            grilla.addWidget(rotulo, fila, 0)
            grilla.addWidget(control, fila, 1)
            if i >= 5 and valor != defecto:
                resumen.append(f"{etiqueta}: {sdk.MASCARA_SECRETO if tipo == 'secreto' else valor}")
            self.controles[clave] = control
        layout.addLayout(principal)
        if len(self.controles) > 5:
            mas.set_resumen(", ".join(resumen))
            self.mas = mas.boton
            layout.addWidget(mas)
        self.estado = QLabel()
        self.estado.setWordWrap(True)
        layout.addWidget(self.estado)
        _pie(self, layout, "Opciones propias de este plugin. Quedan guardadas para la próxima vez.", self._guardar)
        recordar_en_experto(mas if len(self.controles) > 5 else None, getattr(parent and parent.parent(), "prefs", None),
                            f"preferencias_{nombre}")

    def valores(self):
        salida = {}
        for clave, control in self.controles.items():
            if isinstance(control, QCheckBox):
                salida[clave] = control.isChecked()
            elif isinstance(control, (QSpinBox, QDoubleSpinBox)):
                salida[clave] = control.value()
            elif isinstance(control, QComboBox):
                salida[clave] = control.currentText()
            else:
                salida[clave] = control.text()
        return salida

    def _guardar(self):
        try:
            self._guardar_en(self.nombre, self.valores())
        except (OSError, ValueError) as exc:
            _LOG.exception("No se pudieron guardar las preferencias del plugin")
            _decir(self.estado, f"No se pudo guardar: {_motivo(exc)}", True)
            return
        self.accept()


class DialogoAutorizarNativo(QDialog):
    """Qué puede hacer un plugin nativo antes de autorizarlo: permisos, tareas con sus topes y licencias."""

    def __init__(self, nombre, parent=None):
        super().__init__(parent)
        self.nombre = nombre
        self.setWindowTitle(f"Autorizar {nombre}")
        self.setObjectName("dlg_autorizar_nativo")
        self.ensurePolished()     # como la lista: un error de 60 letras entra en un renglón (UX-9)
        self.setMinimumWidth(self.fontMetrics().averageCharWidth() * 60)
        layout = QVBoxLayout(self)
        registro = sdk_gestor_nativo.instalados()[nombre]
        self._sha_mostrado = registro["sha256"]
        datos = sdk_gestor_nativo.resumen(registro)
        layout.addWidget(QLabel(f"{nombre} {datos['version']} va a poder:", wordWrap=True))
        firma = datos["publisher"]
        self.publicador = QLabel(firma["message"], wordWrap=True)
        self.publicador.setTextFormat(Qt.PlainText)
        self.publicador.setTextInteractionFlags(Qt.TextSelectableByMouse)
        if firma["fingerprint"]:
            self.publicador.setText(f"{firma['message']}\nNombre declarado: {firma['name']}\n"
                                    f"Huella SHA-256: {firma['fingerprint']}")
        layout.addWidget(self.publicador)
        self.confirmar_publicador = QCheckBox("Leí el aviso del publicador")
        self.confirmar_publicador.setToolTip("Compará la huella por un canal independiente antes de autorizar")
        layout.addWidget(self.confirmar_publicador)
        self._firma_admisible = firma["state"] in ("valid", "unsigned")
        self.permisos = QLabel("\n".join(f"• {_PERMISOS.get(p, p)}" for p in datos["permissions"]), wordWrap=True)
        if not datos["available"]:
            aviso = f"\n{datos['unavailable_reason']}"
        elif datos["isolation_notice"]:
            aviso = f"\n{datos['isolation_notice']}"
        else:
            aviso = "\nSolo versión, trabajo y bibliotecas del sistema; sin red."
        self.permisos.setText(self.permisos.text() + aviso)
        layout.addWidget(self.permisos)
        self.tareas = QLabel("\n".join(_detalle_tarea(t) for t in datos["tasks"]) or "Sin tareas", wordWrap=True)
        self.tareas.setTextFormat(Qt.PlainText)
        if datos["available"] and datos.get("self_tests"):
            self.tareas.setText(self.tareas.text() + "\nAl autorizar, corre su autoprueba.")
        rutas = ["Bibliotecas y módulos de " + t["title"] + ": " +
                 ", ".join(t["dependencies"]["libraries"] + t["dependencies"]["python_paths"])
                 for t in datos["tasks"] if t.get("dependencies")]
        self.tareas.setToolTip("\n".join(["Si una tarea pasa sus topes, OmniCAD la corta", *rutas]))
        layout.addWidget(self.tareas)
        mas = Seccion("Más opciones")
        self.licencias = QPlainTextEdit(readOnly=True)     # los avisos pueden ser largos: con su propia barra
        self.licencias.setToolTip("Avisos de licencia del paquete")
        mas.grilla.addWidget(self.licencias, 0, 0)
        mas.set_resumen(", ".join(f"{li['component']} ({li['spdx']})" for li in datos["licenses"]) or "Sin licencias")
        self.mas = mas.boton
        layout.addWidget(mas)
        self.estado = QLabel(wordWrap=True)
        layout.addWidget(self.estado)
        _pie(self, layout, "Autorizá solo si confiás en quien lo hizo. Cada versión nueva pide autorización otra vez.",
             self._guardar)
        self.boton_ok.setText("Autorizar")
        self.boton_ok.setToolTip("Autorizar esta versión (Enter)")
        self._avisos_validos = True
        try:
            avisos = self._avisos()
        except (OSError, ValueError) as exc:     # archivos tocados después de instalar: no se autoriza a ciegas
            _decir(self.estado, f"No disponible: {_motivo(exc)}", True)
            self._avisos_validos = False
            avisos = ""
        self.confirmar_publicador.toggled.connect(self._validar_publicador)
        self._validar_publicador()
        self.licencias.setPlainText(avisos)
        # alto justo para el aviso (un renglón de más de ~55 letras se parte); uno más largo, con su barra
        renglones = min(sum(max(1, -(-len(linea) // 55)) for linea in avisos.split("\n")), 12)
        margen = 2 * (self.licencias.frameWidth() + self.licencias.document().documentMargin())
        self.licencias.setFixedHeight(int(self.fontMetrics().lineSpacing() * renglones + margen))

    def _validar_publicador(self, *_):
        habilitado = self._firma_admisible and self._avisos_validos and self.confirmar_publicador.isChecked()
        self.boton_ok.setEnabled(habilitado)
        self.boton_ok.setToolTip("Autorizar esta versión (Enter)" if habilitado else
                                 "No disponible: firma no verificable" if not self._firma_admisible else
                                 "No disponible: archivos no verificados" if not self._avisos_validos else
                                 "No disponible: leé y marcá el aviso")

    def _avisos(self):
        carpeta = sdk_gestor_nativo.extraccion(self.nombre)
        licencias = sdk_gestor_nativo.instalados()[self.nombre]["manifest"].get("licenses", [])
        partes = []
        for licencia in licencias:
            with open(carpeta.joinpath(*licencia["notice"].split("/")), encoding="utf-8", errors="replace") as f:
                aviso = f.read(_TOPE_AVISO + 1)
            if len(aviso) > _TOPE_AVISO:
                aviso = aviso[:_TOPE_AVISO] + "…"
            # con una sola licencia, el resumen de «Más opciones» ya dice de qué es: no se repite (UX, P-268)
            partes.append(aviso.strip() if len(licencias) == 1
                          else f"{licencia['component']} ({licencia['spdx']})\n{aviso.strip()}")
        return "\n\n".join(partes) or "El paquete no declara licencias de terceros"

    def _guardar(self):
        try:
            if not self.boton_ok.isEnabled():
                return
            sdk_gestor_nativo.conceder(self.nombre, sha_esperado=self._sha_mostrado)
        except (OSError, ValueError) as exc:
            _LOG.exception("No se pudo autorizar el plugin nativo")
            _decir(self.estado, f"No se pudo autorizar: {_motivo(exc)}", True)
            return
        self.accept()
