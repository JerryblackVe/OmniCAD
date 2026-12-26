# -*- coding: utf-8 -*-
"""P-407 · Recargar un plugin con la app abierta: lo que la ventana pone al día (comandos, menús, cinta, íconos y los
diseños de todas las pestañas). La recarga del código es de `sdk_recarga`."""
import logging
import queue
import threading

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QApplication

from .. import sdk, sdk_recarga, sdk_vista
from ..api import catalogo_atajos, catalogo_cinta, cinta_personal
from . import boceto_plugins, iconos
from .comandos import CATALOGO, POR_TIPO, registrar
from .comandos.plugins import _icono_comando, crear_comando

_LOG = logging.getLogger(__name__)


def _ocupada(v):
    """Por qué no se puede recargar ahora mismo, o None."""
    if v.panel is not None or v.modo_boceto.activo or v._eleccion is not None:
        return "Cerrá el comando o el boceto abierto antes de recargar"
    if v.timeline.espera.isVisible():       # el cálculo de fondo usa el código y el trabajador de antes
        return "Esperá a que termine el cálculo antes de recargar"
    return None


def _botones_en_espera(v, pendientes):
    """Los botones de los plugins pendientes, en gris y en su lugar. {plugin: [claves]}."""
    grises = {}
    for nombre in pendientes:
        for clave, (titulo, icono) in sdk.poner_en_espera(nombre).items():
            a = v._accion(clave, titulo, lambda _=False: None, ico=_icono_comando(clave, icono))
            a.setEnabled(False)
            a.setToolTip("Preparando…")
            grises.setdefault(nombre, []).append(clave)
    if grises:
        sdk._publicar_comandos(catalogo_atajos.CATALOGO, catalogo_cinta.SECCIONES)
        _refrescar_cinta(v)
    return grises


def _avisar_abiertos(v, nombre):
    """El plugin llegó tarde para los diseños que ya estaban abiertos desde un archivo: se le avisa como al abrirlos."""
    for doc in {id(d): d for d in (v.doc, *(p.doc for p in v._pestanas))}.values():
        if doc.ruta:
            sdk.migrar_datos_del_documento(doc, solo=nombre)
            sdk.emitir("documento_abierto", doc, str(doc.ruta), solo=nombre)
    v._actualizar()


def cargar_pendientes(v):
    """B-2155: los plugins que la portada no esperó (`sdk.PENDIENTES_CARGA`) se preparan en un hilo, de a uno, y cada uno
    aparece en la ventana cuando está y la persona no tiene un comando abierto."""
    pendientes = dict(sdk.PENDIENTES_CARGA)
    if not pendientes:
        return
    grises = _botones_en_espera(v, pendientes)
    listos = queue.Queue()

    def preparar():
        sin_entregar, esperan = set(pendientes), {}
        for nombre, ruta in pendientes.items():
            try:
                esperan[nombre] = sdk.calentar(nombre, ruta)
            except Exception as exc:        # noqa: BLE001 - un plugin roto no frena a los demás
                _LOG.warning("No se pudo cargar el plugin %s: %s", nombre, exc, exc_info=True)
                sin_entregar.discard(nombre)
                listos.put((nombre, str(exc) or type(exc).__name__))
            # el que requiere a otro pendiente sale después: registrarlo antes lo dejaba «No disponible»
            while libre := next((n for n, r in esperan.items() if sin_entregar.isdisjoint(r)), None):
                del esperan[libre]
                sin_entregar.discard(libre)
                listos.put((libre, None))
        for nombre in esperan:              # un ciclo: que `recargar` diga por qué
            listos.put((nombre, None))

    def registrar_listos():
        # con un diálogo o un menú abierto no se le cambian los botones por debajo
        if _ocupada(v) or QApplication.activeModalWidget() or QApplication.activePopupWidget() or listos.empty():
            return
        nombre, motivo = listos.get()
        sdk.PENDIENTES_CARGA.pop(nombre, None)
        if not motivo and nombre in sdk.autorizados():       # destildado mientras se preparaba: queda como la dejó
            try:
                recargar(v, nombre)
                _avisar_abiertos(v, nombre)
            except ValueError as exc:
                motivo = str(exc)
        if motivo:
            sdk.ERRORES_CARGA[nombre] = motivo
            for clave in grises.get(nombre, ()):
                if accion := v.acciones.get(clave):
                    accion.setToolTip("No disponible: el plugin no cargó (Archivo › Administrar plugins)")
        if not sdk.PENDIENTES_CARGA:
            reloj.stop()
            v.avisar_plugins()

    reloj = QTimer(v)
    reloj.timeout.connect(registrar_listos)
    reloj.start(300)
    threading.Thread(target=preparar, daemon=True, name="plugins-primer-arranque").start()


def recargar(v, nombre, ruta=None, aceptados=()):
    """Recarga `nombre` en la ventana `v`; con `ruta`, antes cambia su .whl por ese. ValueError si no se puede."""
    if motivo := _ocupada(v):
        raise ValueError(motivo)
    docs = {id(d): d for d in (v.doc, *(p.doc for p in v._pestanas))}.values()
    en_uso = {op.TIPO for d in docs for op in d.operaciones}
    QApplication.setOverrideCursor(Qt.WaitCursor)
    try:
        resultado = (sdk_recarga.actualizar_activo(nombre, ruta, en_uso, aceptados) if ruta
                     else sdk_recarga.recargar(nombre, en_uso))
        _comandos(v, f"plugin_{nombre}__")
        for doc in docs:
            sdk_vista.quitar_capas(doc, f"plugin_{nombre}__")      # eran de la versión anterior
            doc.recargar_plugin(nombre)
        for pestana in v._pestanas:
            pestana.seleccion = []                     # lo elegido puede ya no existir
        if v.seleccion:
            v._seleccionar([])
        v._actualizar()
    finally:
        QApplication.restoreOverrideCursor()
    return resultado


def _comandos(v, prefijo):
    """Cambia las acciones, tarjetas, íconos y botones de la cinta de los comandos del plugin."""
    from .ventana import filtro_de_plugins
    repetir = getattr(v._ultimo_comando, "CLAVE", "")
    for clave in [c for c in v.acciones if c.startswith(prefijo)]:
        accion = v.acciones.pop(clave)
        v.removeAction(accion)
        accion.deleteLater()
    for clave in [c for c in v.acciones if c.startswith(f"sk_{prefijo}")]:
        del v.acciones[clave]                              # las borra `sincronizar`, que arma las nuevas
    boceto_plugins.sincronizar(v.modo_boceto)
    v.acciones.update(v.modo_boceto.acciones)
    for registro in (CATALOGO, POR_TIPO):
        for clave in [c for c in registro if c.startswith(prefijo)]:
            del registro[clave]
    iconos.vaciar_cache()                              # el PNG del plugin pudo cambiar
    iconos._escala_de_margen.cache_clear()
    for tipo, declaracion in sdk.COMANDOS_VISUALES.items():
        if tipo.startswith(prefijo):
            clase = crear_comando(tipo, declaracion)
            registrar(clase)
            v._accion_de_comando(tipo, clase)
    if repetir.startswith(prefijo):
        v._ultimo_comando = CATALOGO.get(repetir)
    if filtro_de_plugins():                            # el primer formato que agrega un plugin: aparece en Archivo
        if "insertar_de_plugin" not in v.acciones:
            v.menu_archivo.insertAction(v.acciones["recuperados"], v._accion_de_formatos())
    elif accion := v.acciones.pop("insertar_de_plugin", None):
        v.removeAction(accion)
        accion.deleteLater()
    _refrescar_cinta(v)


def _refrescar_cinta(v):
    v.cinta.personalizar(cinta_personal.leer(v.prefs["cinta/personal"]), todas=True)
    v.aplicar_iconos()
    v.aplicar_teclas()
    v.refrescar_barra_fijados()
    v._actualizar_sugerencias()
    v._instalar_filtros_cinta()
