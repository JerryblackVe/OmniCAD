"""Gestor de instalación y activación de plugins; no ejecuta código de terceros."""
import logging
import os
import re
import tempfile
import threading
from pathlib import Path

from PySide6.QtCore import QSettings, QStandardPaths, Qt, QTimer
from PySide6.QtWidgets import (QCheckBox, QDialog, QDoubleSpinBox, QFileDialog, QGridLayout, QHBoxLayout, QLabel,
                               QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit, QPushButton,
                               QSpinBox, QToolButton, QVBoxLayout)

from .. import (NOMBRE_APP, sdk, sdk_aislamiento_nativo, sdk_diagnostico_nativo, sdk_galeria, sdk_gestor_nativo, sdk_paquetes,
                sdk_recarga)
from . import temas
from .formulario import ANCHO_ETIQUETA, NumeroDecimal, Seccion, recordar_en_experto

_LOG = logging.getLogger(__name__)
_CARPETA_PLUGIN = "plugins/ultima_carpeta"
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


def _decir(estado, texto, error=False, ok=False):
    """La línea de estado. Un error va en rojo, con ícono y en 60 letras (UX-9); entero, al pasar el mouse."""
    estado.setText(_motivo(f"⚠ {_PASO_DESHECHO.sub('', texto)}", 60) if error else f"✓ {texto}" if ok else texto)
    estado.setToolTip(texto if error else "")
    temas.poner_rol(estado, "error" if error else "ok" if ok else "tenue")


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
    confirmacion = DialogoInstalarPlugin(punto.name, sdk_galeria.permisos_paquete(Path(ruta)), avisos, dialogo)
    aceptado = confirmacion.exec() == QDialog.Accepted
    confirmacion.deleteLater()
    if not aceptado:
        return None
    return sdk.instalar_plugin(ruta, nombre)


class DialogoPlugins(QDialog):
    """Selecciona complementos de confianza y recarga los activos cuyo código cambió (P-407)."""

    def __init__(self, parent=None, marcar=None):
        super().__init__(parent)
        self.setWindowTitle("Plugins")
        self.setObjectName("dlg_plugins")
        self.ensurePolished()     # con la letra del tema: que un error de 60 letras entre en un renglón (UX-9, UX-17)
        self.setMinimumWidth(self.fontMetrics().averageCharWidth() * 84)  # el pie lleva 5 botones
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Activá solo plugins de confianza.", wordWrap=True))
        self.lista = QListWidget()
        self.lista.setMinimumHeight(self.fontMetrics().lineSpacing() * 4)
        layout.addWidget(self.lista, 1)
        # Se crean en orden de importancia; `_acomodar` muestra solo los que sirven para el elegido.
        self.recargar = QPushButton("Recargar", self)
        self.recargar.clicked.connect(lambda: self._recargar())     # `clicked` manda un bool: no es la ruta
        self.autorizar = QPushButton("Autorizar…", self)
        self.autorizar.clicked.connect(self._autorizar)
        self.correr = QPushButton("Correr tarea…", self)
        self.correr.clicked.connect(self._correr)
        self.diagnostico = QPushButton("Diagnosticar", self)
        self.diagnostico.setAutoDefault(False)
        self.diagnostico.clicked.connect(self._diagnosticar)
        self.actualizar = QPushButton("Actualizar…", self)
        self.actualizar.clicked.connect(self._actualizar)
        self.preferencias = QPushButton("Preferencias…", self)
        self.preferencias.clicked.connect(self._preferencias)
        self.eliminar = QPushButton("Eliminar…", self)
        self.eliminar.clicked.connect(self._eliminar)
        self.acciones = QGridLayout()
        layout.addLayout(self.acciones)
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
        self.instalar = QPushButton("Instalar plugin…")
        self.instalar.setToolTip("Elegir un plugin de tu computadora")
        self.instalar.clicked.connect(self._instalar)
        pie.insertWidget(1, self.instalar)
        self.galeria = QPushButton("Galería…")
        self.galeria.setToolTip("Plugins de ejemplo para instalar con un clic")
        self.galeria.clicked.connect(self._abrir_galeria)
        pie.insertWidget(1, self.galeria)
        self.pedir = QPushButton("Pedile a la IA…")
        self.pedir.setToolTip("Contá qué herramienta querés y se arma el pedido para tu IA")
        self.pedir.clicked.connect(self._pedir_a_la_ia)
        pie.insertWidget(2, self.pedir)
        self.setTabOrder(self.boton_ayuda, self.galeria)
        self.setTabOrder(self.galeria, self.pedir)
        self.setTabOrder(self.pedir, self.instalar)
        self.setTabOrder(self.instalar, self.boton_cancelar)
        # B-1163: el ancho mínimo por letras no alcanza con la letra grande o la pantalla escalada: el pie entero entra.
        margen = layout.contentsMargins()
        self.setMinimumWidth(max(self.minimumWidth(), pie.minimumSize().width() + margen.left() + margen.right()))
        # Alto de partida: al elegir otro plugin cambia la lista, no la ventana.
        self.resize(self.minimumWidth(), self.fontMetrics().lineSpacing() * 22)
        self._items = {}
        self._nativos = {}
        self._editables = set()
        self.tarea = None        # plugin cuya tarea abre la ventana al cerrar esta tarjeta (ver _correr)
        self.lista.currentItemChanged.connect(self._olvidar_resultado)     # antes: el nuevo puede decir lo suyo
        self.lista.currentItemChanged.connect(self._habilitar_edicion)
        self._listar(set(sdk.autorizados()) | ({marcar} if marcar else set()))   # P-450: tildado, se activa con Aceptar

    def _listar(self, seleccion):
        self._editables = set()
        self.lista.clear()
        self._items.clear()
        self._nativos.clear()
        self._habilitar_edicion()
        self.estado.clear()
        try:
            instalados = sdk.plugins_instalados()
            self._editables = sdk.plugins_editables()
            nativos = sdk_gestor_nativo.instalados()
        except Exception:
            _LOG.exception("No se pudieron descubrir plugins")
            _decir(self.estado, "No se pudieron listar los plugins", True)
            self.boton_ok.setEnabled(False)
            self.instalar.setEnabled(False)
            self.galeria.setEnabled(False)
            return False
        for nombre in sorted(set(instalados) | seleccion):
            cantidad = instalados.get(nombre, 0)
            texto = nombre if cantidad == 1 else f"{nombre} (no disponible)"
            item = QListWidgetItem(texto, self.lista)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked if nombre in seleccion and cantidad == 1 else Qt.Unchecked)
            if cantidad != 1:
                item.setFlags(item.flags() & ~Qt.ItemIsEnabled)
                item.setToolTip("No disponible: ausente o duplicado")
            else:
                self._items[nombre] = item
                if nombre in sdk.ERRORES_CARGA:
                    item.setText(f"{nombre} (no cargó)")
                    item.setToolTip(f"No disponible: {_motivo(sdk.ERRORES_CARGA[nombre], 300)}")
                elif nombre in sdk.CARGADOS:
                    item.setToolTip(sdk.CARGADOS[nombre].descripcion or "Activo")
        for nombre, registro in nativos.items():    # no se tildan: se autorizan con su ventana
            datos = sdk_gestor_nativo.resumen(registro)
            item = QListWidgetItem(f"{nombre} {datos['version']} "
                                   f"({'autorizado' if datos['granted'] else 'sin autorizar'})", self.lista)
            item.setFlags(item.flags() & ~Qt.ItemIsUserCheckable)
            item.setToolTip(datos["publisher"]["message"] + "\n" + (datos["unavailable_reason"]
                            or datos["isolation_notice"] or "Plugin nativo: corre fuera de OmniCAD"))
            self._nativos[nombre] = item
        self._habilitar_edicion()
        if nativos and (aviso := sdk_aislamiento_nativo.estado_aislamiento().get("notice")):
            _decir(self.estado, aviso)
        if not instalados and not nativos:
            _decir(self.estado, "No hay plugins instalados")
        if "OMNICAD_PLUGINS" in os.environ:
            self.instalar.setEnabled(False)
            self.galeria.setEnabled(False)
            self.lista.setEnabled(False)
            self.boton_ok.setEnabled(False)
            _decir(self.estado, "Controlado por OMNICAD_PLUGINS")
        return True

    def _nombre_elegido(self):
        return next((n for n, item in (*self._items.items(), *self._nativos.items())
                     if item is self.lista.currentItem()), None)

    def _rueda_activa(self, nombre):
        """Un .whl instalado por la persona y activado: se puede cambiar en caliente."""
        return nombre in sdk.autorizados() and "OMNICAD_PLUGINS" not in os.environ and self._tiene_rueda(nombre)

    def _tiene_rueda(self, nombre):
        """Instalado desde «Instalar plugin…»: uno externo (pip) no se actualiza ni se elimina acá."""
        return nombre in self._items and (sdk.carpeta_datos() / "plugins" / f"{nombre}.whl").is_file()

    def _a_recargar(self):
        """El elegido, si está activado; con OMNICAD_PLUGINS la lista está bloqueada: todos los de la variable."""
        activos = [n for n in sdk.autorizados() if n in self._items]
        if "OMNICAD_PLUGINS" in os.environ:
            return activos
        return [n for n in activos if n == self._nombre_elegido()]

    def _recargar(self, ruta=None):
        """P-407: recarga (con `ruta`, antes cambia el .whl) sin cerrar la ventana de Plugins."""
        nombres, ventana = self._a_recargar() if ruta is None else [self._nombre_elegido()], self.parent()
        marcados = {n for n, item in self._items.items() if item.checkState() == Qt.Checked}
        try:
            for nombre in nombres:
                if hasattr(ventana, "recargar_plugin"):
                    ventana.recargar_plugin(nombre, ruta)
                elif ruta is None:
                    sdk_recarga.recargar(nombre)
                else:
                    sdk_recarga.actualizar_activo(nombre, ruta)
        except Exception as exc:
            _LOG.exception("No se pudo recargar el plugin")
            _decir(self.estado, _motivo(exc), True)
            return
        if self._listar(marcados):
            if len(nombres) == 1:
                self.lista.setCurrentItem(self._items.get(nombres[0]))
            _decir(self.estado, "Actualizado" if ruta else "Recargado", ok=True)

    def _habilitar_edicion(self, *_):
        nombre = self._nombre_elegido()
        nativo = nombre in self._nativos
        habilitado = nombre in self._editables or nativo
        motivo = "No disponible: externo, activo o en uso"
        if nombre is None:
            motivo = "No disponible: elegí un plugin"
        elif "OMNICAD_PLUGINS" in os.environ:
            motivo = "No disponible: configuración externa"
        elif self._rueda_activa(nombre):                              # solo se ve en «Eliminar…»
            motivo = "No disponible: destildalo y reiniciá"
        for boton, texto, anda in ((self.actualizar, "Actualizar el plugin elegido",
                                    habilitado or self._rueda_activa(nombre)),
                                   (self.eliminar, "Eliminar el plugin elegido", habilitado)):
            boton.setEnabled(anda)
            boton.setToolTip(texto if anda else motivo)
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
        propio = nativo or self._tiene_rueda(nombre)
        botones = [(self.recargar, bool(recargables)), (self.autorizar, nativo), (self.correr, nativo),
                   (self.diagnostico, nativo), (self.actualizar, propio), (self.preferencias, con_preferencias),
                   (self.eliminar, propio)]
        if concedido:       # ya autorizado: primero la tarea; «Quitar autorización» va al final, junto a «Eliminar…»
            botones.insert(-1, botones.pop(1))
        self._acomodar(*botones)
        if nombre in sdk.ERRORES_CARGA:
            _decir(self.estado, f"No cargó: {_motivo(sdk.ERRORES_CARGA[nombre])}", True)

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
        self._controles_diagnostico = {control: control.isEnabled() for control in
            (self.lista, self.instalar, self.actualizar, self.eliminar, self.preferencias,
             self.autorizar, self.correr, self.boton_ok)}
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
        ruta = self._elegir_paquete("Actualizar plugin")
        pregunta = ("¿Usar el código nuevo? Solo si confiás en quien lo hizo." if activo
                    else "¿Reemplazar? No se puede deshacer.")
        if not ruta or QMessageBox.question(self, "Actualizar plugin", pregunta,
                                             QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        if activo:
            self._recargar(ruta=ruta)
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

    def _eliminar(self):
        nombre = self._nombre_elegido()
        if nombre not in self._editables and nombre not in self._nativos:
            return
        if QMessageBox.question(self, "Eliminar plugin", "¿Eliminar? Sus diseños necesitarán el plugin.",
                                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        seleccion = {n for n, item in self._items.items() if item.checkState() == Qt.Checked}
        try:
            if nombre in self._nativos:
                sdk_gestor_nativo.desinstalar(nombre)
            else:
                sdk.eliminar_plugin(nombre)
        except Exception as exc:
            _LOG.exception("No se pudo eliminar el plugin")
            _decir(self.estado, f"No se pudo eliminar: {_motivo(exc)}", True)
            return
        if self._listar(seleccion - {nombre}):
            _decir(self.estado, "Eliminado", ok=True)

    def _instalar(self):
        ruta = self._elegir_paquete("Instalar plugin")
        if not ruta:
            return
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

    def _pedir_a_la_ia(self):
        from .dialogo_pedido_ia import DialogoPedidoIA
        DialogoPedidoIA(self).exec()

    def _abrir_galeria(self):
        from .dialogo_galeria import DialogoGaleria
        seleccion = {n for n, item in self._items.items() if item.checkState() == Qt.Checked}
        DialogoGaleria(self).exec()
        self._listar(seleccion | set(sdk.autorizados()))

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

    def _guardar(self):
        if self._hilo_diagnostico is not None:
            return
        nombres = [n for n, item in self._items.items() if item.checkState() == Qt.Checked]
        try:
            sdk.guardar_autorizados(nombres)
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
                    raise ValueError("los .omplugin se instalan en Archivo › Plugins")
                if instalar_rueda(self, ruta, self.nombre, self.version) is None:
                    return
            except Exception as exc:
                _LOG.exception("No se pudo instalar el plugin que falta")
                _decir(self.estado, f"No se pudo instalar: {_motivo(exc)}", True)
                return
        self.instalado = self.nombre
        self.accept()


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
            self._guardar_en = sdk_gestor_nativo.guardar_config
        else:
            opciones, valores = sdk.CARGADOS[nombre]._preferencias, sdk.preferencias_de(nombre)
            self._guardar_en = sdk.guardar_preferencias
        mas, resumen = Seccion("Más opciones"), []
        principal = QGridLayout()      # como la grilla de «Más opciones», para que las dos columnas queden alineadas
        principal.setHorizontalSpacing(mas.grilla.horizontalSpacing())
        principal.setVerticalSpacing(mas.grilla.verticalSpacing())
        principal.setColumnStretch(1, 1)
        self.controles = {}
        for i, (clave, (etiqueta, defecto, ayuda)) in enumerate(opciones.items()):
            valor = valores[clave]
            if type(defecto) is bool:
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
                resumen.append(f"{etiqueta}: {valor}")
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
