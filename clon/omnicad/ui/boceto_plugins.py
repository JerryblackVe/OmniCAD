"""Comandos de boceto de plugins (SDK 1.14) en la ventana: un solo modo genérico del Lienzo para todos.

Se usan como las herramientas nativas (clics con enganche, vista previa, opciones en la tarjeta, Esc). El plugin solo
aporta `funcion(trazo, puntos, valores)`: acá no hay ramas por plugin. Con `asas=` (SDK 1.24) el comando espera con la
vista previa puesta: los puntos y las asas se arrastran y se confirma con Enter o doble clic, por la misma transacción."""
import math

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QColor, QKeySequence, QPen

from .. import sdk_boceto
from ..restricciones.boceto import Boceto, ErrorBoceto
from ..sdk import BOCETOS
from .iconos import DIBUJOS, icono

_TOL = 10     # px para agarrar un punto puesto o un asa


def declaracion(h):
    """El comando de plugin que es la herramienta `h`, o None."""
    return BOCETOS.get(h)


def opciones_de(h):
    """{clave en `Lienzo.opciones`: valor de fábrica}; la clave lleva la herramienta para no chocar con las nativas."""
    return {f"{h}:{k}": v for k, v in BOCETOS[h].PARAMS.items()}


def preparar(lienzo, h):
    """Al elegir la herramienta: sus valores de fábrica, si todavía no los tiene."""
    for clave, valor in opciones_de(h).items():
        lienzo.opciones.setdefault(clave, valor)


def ayuda(h):
    d = BOCETOS[h]
    como = {None: "Hacé clic en cada punto y terminá con Enter o doble clic.",
            0: "Elegí lo dibujado y apretá el botón.", 1: "Hacé un clic."}.get(d.puntos, f"Hacé {d.puntos} clics.")
    if d.asas is not None:
        como += " Arrastrá los puntos o las asas; Enter o doble clic confirma."
    return f"{d.ayuda.strip().rstrip('.')}. {como}"


def _valores(lienzo, h):
    d = BOCETOS[h]
    return sdk_boceto.valores_validos(d, {k: lienzo.opciones.get(f"{h}:{k}", v) for k, v in d.PARAMS.items()},
                                      None)


def aplicar(lienzo, h, puntos):
    """El comando sobre el boceto, con la misma transacción que las herramientas nativas (solver y vuelta atrás)."""
    d = BOCETOS[h]
    try:
        valores = _valores(lienzo, h)
    except ValueError as e:
        lienzo.mensaje.emit(str(e))
        return False
    elegidos = list(lienzo.seleccion)
    return lienzo.aplicar_cambio(lambda: sdk_boceto.correr(d, lienzo.b, puntos, valores, elegidos,
                                                           restringir=_restringe(lienzo)))


def _restringe(lienzo):
    """Lo mismo que apaga las uniones en las herramientas nativas (`_ajustar`): ayudas, ataduras automáticas o Ctrl."""
    return (lienzo.ajustes_inf["inferencias"] and lienzo.ajustes_inf["restricciones_auto"]
            and not lienzo._modificadores_raton & Qt.ControlModifier)


def terminar(lienzo, h):
    """Enter o doble clic: confirma un comando de puntos libres o uno con asas que está esperando. False si no se pudo."""
    if not lienzo.clics:
        return True
    ok = aplicar(lienzo, h, [xy for _pid, xy in lienzo.clics])
    # con asas, lo que no se pudo (conflicto o valor inválido) queda puesto para corregirlo
    if ok or BOCETOS[h].asas is None:
        lienzo.clics = []
    lienzo.update()
    return ok


def _completo(lienzo, d):
    return d.puntos is not None and len(lienzo.clics) == d.puntos


def confirmable(lienzo):
    """¿Enter y doble clic confirman el comando de plugin activo?"""
    d = BOCETOS.get(lienzo.herramienta)
    return d is not None and (d.puntos is None or d.asas is not None and _completo(lienzo, d))


def _avisar(lienzo, exc):
    aviso = f"⚠ Asa del plugin: {exc}"       # un renglón (UX-9), como en la tarjeta 3D
    lienzo.mensaje.emit(aviso if len(aviso) <= 60 else aviso[:59] + "…")


def _asas_puestas(lienzo):
    """[(asa, (x, y))] de las asas que se ven ahora; el error del plugin, en el renglón de avisos."""
    d = BOCETOS.get(lienzo.herramienta)
    if d is None or not d.asas or not lienzo.clics or not (d.puntos is None or _completo(lienzo, d)):
        return []
    puntos = [xy for _pid, xy in lienzo.clics]
    try:
        valores = _valores(lienzo, lienzo.herramienta)
        return [(a, sdk_boceto.posicion_de_asa(a, puntos, valores)) for a in d.asas]
    except Exception as exc:
        _avisar(lienzo, exc)
        return []


def empezar_arrastre(lienzo, pos):
    """Si `pos` cae sobre un asa o un punto ya puesto de un comando con asas, empieza a arrastrarlo."""
    d = BOCETOS.get(lienzo.herramienta)
    if d is None or d.asas is None or not lienzo.clics:
        return False
    cerca = lambda xy: math.dist((pos.x(), pos.y()), lienzo.a_px(*xy).toTuple()) <= _TOL
    for asa, xy in _asas_puestas(lienzo):
        if cerca(xy):
            lienzo._arrastre_plugin = asa
            return True
    for i, (_pid, xy) in enumerate(lienzo.clics):
        if cerca(xy):
            lienzo._arrastre_plugin = i
            return True
    return False


def arrastrar(lienzo, pos):
    que, h = lienzo._arrastre_plugin, lienzo.herramienta
    d = BOCETOS.get(h)
    if d is None or not lienzo.clics:          # Esc en pleno arrastre
        lienzo._arrastre_plugin = None
        return
    if isinstance(que, int):                    # un punto puesto: engancha como un clic
        pid, xy = lienzo._ajustar(pos)
        lienzo.clics[que] = (pid, xy)
        lienzo.cursor = xy
    else:
        try:
            puntos = [xy for _pid, xy in lienzo.clics]
            valor = sdk_boceto.valor_de_asa(d, que, lienzo.a_mm(pos), puntos, _valores(lienzo, h))
        except Exception as exc:
            _avisar(lienzo, exc)
            return
        lienzo.opciones[f"{h}:{que.campo}"] = valor
        lienzo.opcion_movida.emit(f"{h}:{que.campo}", valor)
    lienzo.update()


def dibujar_asas(lienzo, pintor, color):
    """Los puntos puestos (cuadrados) y las asas (discos) de un comando que se puede arrastrar."""
    d = BOCETOS.get(lienzo.herramienta)
    if d is None or d.asas is None or not lienzo.clics:
        return
    pintor.setPen(QPen(color, 2.0))
    pintor.setBrush(lienzo._color_fondo())
    for _pid, xy in lienzo.clics:
        c = lienzo.a_px(*xy)
        pintor.drawRect(int(c.x()) - 4, int(c.y()) - 4, 8, 8)
    pintor.setBrush(QColor(color))
    for _asa, xy in _asas_puestas(lienzo):
        pintor.drawEllipse(lienzo.a_px(*xy), 6.0, 6.0)
    pintor.setBrush(Qt.NoBrush)


def previa(lienzo, pintor, color, h, cursor):
    """Lo que quedaría con los clics puestos y el cursor: se corre el comando sobre un boceto vacío."""
    d = BOCETOS[h]
    esperando = d.asas is not None and (_completo(lienzo, d) or lienzo._arrastre_plugin is not None)
    puntos = [xy for _pid, xy in lienzo.clics] + ([cursor] if cursor is not None and not esperando else [])
    if not puntos or d.puntos == 0 or d.puntos is not None and len(puntos) != d.puntos:
        return
    from ..restricciones.boceto_geometria import puntos_primitiva
    tmp = Boceto()
    try:
        # se dibuja en un boceto vacío, pero engancha contra el de verdad: así el plugin ve qué hay bajo el cursor
        indice = lienzo._indice_inf if lienzo._indice_clave == lienzo._clave_geometria() else None
        sdk_boceto.correr(d, tmp, puntos, _valores(lienzo, h), referencia=lienzo.b, indice=indice,
                          restringir=_restringe(lienzo))
        primitivas = list(tmp.geometria(incluir_construccion=True))
    except (ErrorBoceto, ValueError):
        return                  # todavía no alcanza (o el plugin necesita geometría que acá no está)
    pintor.setPen(QPen(color, 2.0))
    for prim in primitivas:
        lienzo._dibujar_polilinea(pintor, puntos_primitiva(prim))


def sincronizar(modo):
    """Deja las acciones, tarjetas y opciones de la ventana iguales a los comandos de plugin cargados (al abrir y al
    recargar un plugin). Devuelve las claves de acción que quedan."""
    from .editor_boceto_comun import HERRAMIENTAS
    from .modo_boceto import (CASILLAS_HERRAMIENTA, ENTEROS_HERRAMIENTA, NUMEROS_HERRAMIENTA, OPCIONES_HERRAMIENTA,
                              TARJETAS)
    tablas = (HERRAMIENTAS, TARJETAS, OPCIONES_HERRAMIENTA, NUMEROS_HERRAMIENTA, ENTEROS_HERRAMIENTA,
              CASILLAS_HERRAMIENTA)
    for tabla in tablas:
        for h in [k for k in tabla if k.startswith("plugin_")]:
            del tabla[h]
    ventana = modo.v
    for clave in [c for c in modo.acciones if c.startswith("sk_plugin_")]:
        accion = modo.acciones.pop(clave)
        modo._grises.pop(clave, None)
        ventana.removeAction(accion)
        modo.grupo.removeAction(accion)
        accion.deleteLater()
    claves = []
    for h, d in BOCETOS.items():
        ico = _icono(h, d.icono)
        HERRAMIENTAS[h] = (d.ETIQUETA, ayuda(h))
        TARJETAS[h] = (d.ETIQUETA, ico)
        for campo in d.campos:
            _opcion_de_campo(h, campo, NUMEROS_HERRAMIENTA, ENTEROS_HERRAMIENTA, CASILLAS_HERRAMIENTA,
                             OPCIONES_HERRAMIENTA)
        clave = f"sk_{h}"
        a = QAction(icono(ico), d.ETIQUETA, ventana, checkable=True)
        for propiedad, valor in (("clave", clave), ("titulo", d.ETIQUETA), ("atajo_defecto", ""), ("ayuda", ayuda(h))):
            a.setProperty(propiedad, valor)
        a.setToolTip(f"<b>{d.ETIQUETA}</b><br>{ayuda(h)}")
        a.setShortcut(QKeySequence())
        a.triggered.connect(lambda _=False, h=h: modo.herramienta(h))
        a.setEnabled(modo.activo)
        modo.grupo.addAction(a)
        ventana.addAction(a)
        modo.acciones[clave] = a
        claves.append(clave)
    modo._gris_en_3d()                          # recargado con Boceto 3D puesto: las nuevas también van en gris
    return claves


def _opcion_de_campo(h, campo, numeros, enteros, casillas, opciones):
    clave, etiqueta, tipo = campo[:3]
    extras = campo[3] if len(campo) == 4 else {}
    k = f"{h}:{clave}"
    if tipo == "casilla":
        casillas.setdefault(h, []).append((k, etiqueta))
    elif tipo == "opciones":
        opciones.setdefault(h, []).append((k, etiqueta, list(extras["opciones"].items())))
    elif tipo == "entero":
        enteros.setdefault(h, []).append((k, etiqueta, extras.get("minimo", 0), extras.get("maximo", 100000)))
    else:
        sufijo = {"longitud": " mm", "angulo": "°"}.get(tipo, "")
        numeros.setdefault(h, []).append((k, etiqueta, extras.get("minimo", -1e6), extras.get("maximo", 1e6), 1.0,
                                          sufijo))


def _icono(h, valor):
    """El ícono nativo pedido, o el PNG del plugin registrado con el nombre de su herramienta."""
    if isinstance(valor, str):
        return valor if valor in DIBUJOS else "caja"
    from .comandos.plugins import _icono_comando
    return _icono_comando(h, valor)
