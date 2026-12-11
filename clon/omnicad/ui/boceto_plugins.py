"""Comandos de boceto de plugins (SDK 1.14) en la ventana: un solo modo genérico del Lienzo para todos.

Se usan como las herramientas nativas (clics con enganche, vista previa, opciones en la tarjeta, Esc). El plugin solo
aporta `funcion(trazo, puntos, valores)`: acá no hay ramas por plugin."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QKeySequence, QPen

from .. import sdk_boceto
from ..restricciones.boceto import Boceto, ErrorBoceto
from ..sdk import BOCETOS
from .iconos import DIBUJOS, icono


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
            0: "Elegí las entidades y apretá el botón.", 1: "Hacé un clic."}.get(d.puntos, f"Hacé {d.puntos} clics.")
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
    """Enter o doble clic en un comando de puntos libres."""
    if not lienzo.clics:
        return
    aplicar(lienzo, h, [xy for _pid, xy in lienzo.clics])
    lienzo.clics = []
    lienzo.update()


def previa(lienzo, pintor, color, h, cursor):
    """Lo que quedaría con los clics puestos y el cursor: se corre el comando sobre un boceto vacío."""
    d = BOCETOS[h]
    puntos = [xy for _pid, xy in lienzo.clics] + ([cursor] if cursor is not None else [])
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
