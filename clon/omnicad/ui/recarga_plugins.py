# -*- coding: utf-8 -*-
"""P-407 · Recargar un plugin con la app abierta: lo que la ventana pone al día (comandos, menús, cinta, íconos y los
diseños de todas las pestañas). La recarga del código es de `sdk_recarga`."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from .. import sdk, sdk_recarga, sdk_vista
from ..api import cinta_personal
from . import boceto_plugins, iconos
from .comandos import CATALOGO, POR_TIPO, registrar
from .comandos.plugins import crear_comando


def recargar(v, nombre, ruta=None, aceptados=()):
    """Recarga `nombre` en la ventana `v`; con `ruta`, antes cambia su .whl por ese. ValueError si no se puede."""
    if v.panel is not None or v.modo_boceto.activo or v._eleccion is not None:
        raise ValueError("Cerrá el comando o el boceto abierto antes de recargar")
    if v.timeline.espera.isVisible():       # el cálculo de fondo usa el código y el trabajador de antes
        raise ValueError("Esperá a que termine el cálculo antes de recargar")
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
    v.cinta.personalizar(cinta_personal.leer(v.prefs["cinta/personal"]), todas=True)
    v.aplicar_iconos()
    v.aplicar_teclas()
    v.refrescar_barra_fijados()
    v._actualizar_sugerencias()
    v._instalar_filtros_cinta()
