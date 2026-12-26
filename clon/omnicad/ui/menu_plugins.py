# -*- coding: utf-8 -*-
"""P-614: el menú «Plugins ▾» de la cinta: cada plugin instalado, con su ícono y sus herramientas de donde estás. Se arma
al abrirlo, así instalar, sacar, prender o apagar un plugin se ve sin reiniciar."""
import logging

from PySide6.QtGui import QAction, QIcon
from PySide6.QtWidgets import QMenu

from .. import sdk, sdk_gestor_nativo
from .iconos import icono

_LOG = logging.getLogger(__name__)


def _instalados():
    """({id: ícono o None} de los Python y nativos instalados, {id: registro nativo})."""
    detalles, nativos = {}, {}
    try:
        detalles = {n: d["icono"] for n, d in sdk.detalles_plugins().items()}
        nativos = sdk_gestor_nativo.instalados()
        detalles.update({n: sdk_gestor_nativo.icono(r) for n, r in nativos.items()})
    except Exception:       # un paquete roto no deja la cinta sin menú
        _LOG.exception("No se pudieron listar los plugins")
    return detalles, nativos


def _herramientas(nombre, acciones, en_boceto):
    """Las acciones del plugin que sirven donde está la persona, y las que sirven solo del otro lado."""
    plugin = sdk.CARGADOS.get(nombre)
    sueltas = {f"plugin_{nombre}__{c}" for c in (plugin._acciones if plugin else ())}   # valen en todos lados
    modeladas = [c for c in acciones if c.startswith(f"plugin_{nombre}__")]
    dibujadas = [c for c in acciones if c.startswith(f"sk_plugin_{nombre}__")]
    aca = dibujadas + [c for c in modeladas if c in sueltas] if en_boceto else modeladas
    return [acciones[c] for c in aca], [acciones[c] for c in (modeladas if en_boceto else dibujadas) if c not in aca]


def _motivo(nombre, nativos, activos, aca, alla, en_boceto):
    """Por qué no se puede usar desde acá, en 1 renglón, o None."""
    if nombre in nativos:
        if not sdk_gestor_nativo.resumen(nativos[nombre])["granted"]:
            return "Apagado"
        return "Fuera del boceto" if en_boceto else None
    if nombre not in activos:
        return "Apagado"
    if nombre in sdk.ERRORES_CARGA:
        return "No cargó"
    if nombre in sdk.PENDIENTES_CARGA:
        return "Preparando…"
    if aca:
        return None
    if alla:
        return "Fuera del boceto" if en_boceto else "Dentro de un boceto"
    return "Sin herramientas"


def llenar(menu, acciones, en_boceto, abrir_nativo):
    """Rehace `menu`. `abrir_nativo(id)` abre las tareas de un plugin nativo."""
    from .dialogo_plugins import pixmap_plugin
    for viejo in menu.findChildren(QMenu):     # clear() no borra los submenús de la vez anterior
        viejo.deleteLater()
    menu.clear()
    menu.setToolTipsVisible(True)
    iconos, nativos = _instalados()
    activos = set(sdk.autorizados())
    for nombre in sorted(set(iconos) | set(sdk.CARGADOS)):
        dibujo = QIcon(pixmap_plugin(iconos.get(nombre)))
        aca, alla = _herramientas(nombre, acciones, en_boceto)
        aca = [a for a in aca if a.isEnabled()]
        motivo = _motivo(nombre, nativos, activos, aca, alla, en_boceto)
        legible = nombre.replace("_", " ").capitalize()
        if motivo is None and len(aca) > 1:
            sub = menu.addMenu(dibujo, legible)
            sub.setToolTipsVisible(True)
            sub.addActions(aca)
            continue
        a = QAction(dibujo, legible if motivo is None else f"{legible}\t{motivo}", menu)
        if motivo is not None:
            a.setEnabled(False)
            a.setToolTip(f"<b>{legible}</b><br>No disponible: {motivo.lower()}")
        elif aca:
            a.setToolTip(aca[0].toolTip())
            a.triggered.connect(lambda _=False, h=aca[0]: h.trigger())
        else:
            a.setToolTip(f"<b>{legible}</b><br>Abre sus tareas")
            a.triggered.connect(lambda _=False, n=nombre: abrir_nativo(n))
        menu.addAction(a)
    if not menu.isEmpty():
        menu.addSeparator()
    administrar = QAction(icono("plugins"), "Administrar plugins…", menu)
    administrar.triggered.connect(lambda _=False: acciones["plugins"].trigger())
    menu.addAction(administrar)
