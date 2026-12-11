# -*- coding: utf-8 -*-
"""Macros (P-447, SDK 1.31): grabar lo que se hace en el timeline y repetirlo con un botón propio. La lógica vive en
`sdk_macros`; cada macro guardada también es la herramienta `plugin_macros__<nombre>` (la crea el plugin interno)."""
from typing import Literal

from .. import sdk, sdk_macros as mac
from .errores import error
from .registro import herramienta


def _recargar(sesion):
    """Pone la macro nueva, cambiada o borrada a disposición (herramienta, cinta); el aviso dice si no se pudo."""
    from .. import sdk_recarga      # importa la API: por eso acá y no arriba
    try:
        sdk_recarga.recargar(mac.ID, {op.TIPO for op in sesion.doc.operaciones})
    except ValueError as e:
        sesion.avisar(f"Las macros quedaron guardadas, pero no se pudo cargar el botón: {e}")


def _resumen(nombre, macro):
    return {"name": nombre, "title": macro["titulo"], "icon": macro["icono"], "steps": len(macro["pasos"]),
            "step_types": [p["tipo"] for p in macro["pasos"]], "tool": f"plugin_{mac.ID}__{nombre}",
            "fields": [{"key": c["clave"], "label": c["etiqueta"], "type": c["tipo"], "default": c["defecto"]}
                       for c in macro["campos"]]}


def _validar_nombre(name):
    if not sdk._id_valido(name):
        raise error("INVALID_ARGUMENTS", f"Nombre de macro inválido «{name}».",
                    "Minúsculas, números y _; empieza con letra; hasta 24 caracteres; sin «__».")


@herramienta("record_macro", "avanzado", "Graba una macro: los pasos que se agregan al timeline quedan como un botón propio "
             "(UTILIDADES › COMPLEMENTOS) y como la herramienta plugin_macros__<name>, con las medidas como campos "
             "editables. action=start empieza a grabar en el diseño actual; stop guarda la macro `name` con lo hecho desde "
             "start; cancel descarta la grabación; from_steps arma la macro de pasos que ya existen (sin start; sirve en la "
             "CLI, donde cada llamada es aparte). Una macro es solo datos: repite pasos, no ejecuta código.",
             modifica=True, transaccion=False)
def record_macro(sesion, action: Literal["start", "stop", "cancel", "from_steps"], name: str = "", title: str = "",
                 icon: str = "caja", steps: list[str] | None = None):
    """
    action: start, stop, cancel o from_steps.
    name: con stop y from_steps, el nombre de la macro (minúsculas, números y _, hasta 24 letras); igual la reemplaza.
    title: texto del botón (hasta 60 letras); vacío usa el nombre.
    icon: nombre de un ícono nativo de la cinta (por defecto «caja»).
    steps: con from_steps, ids o nombres de los pasos del timeline, en orden.
    """
    doc = sesion.doc
    if action == "start":
        mac.iniciar(doc)
        return {"recording": True, "hint": "Hacé tus pasos y cerrá con record_macro action=stop name=..."}
    if action == "cancel":
        mac.cancelar(doc)
        return {"recording": False}
    _validar_nombre(name)
    try:
        if action == "stop":
            macro = mac.terminar(doc, name, title.strip() or name, icon)
        else:
            if not steps:
                raise error("INVALID_ARGUMENTS", "from_steps pide la lista `steps`.", "Ids de get_timeline.")
            ids = [sesion.paso(s).id for s in steps]
            macros = mac.leer()
            macros[name] = mac.desde_pasos(doc, ids, title.strip() or name, icon)
            mac.guardar(macros)
            macro = mac.validar(name, macros[name])
    except ValueError as e:
        raise error("INVALID_ARGUMENTS", str(e)) from e
    _recargar(sesion)
    return {"recording": False, "macro": _resumen(name, macro)}


@herramienta("manage_macros", "avanzado", "Administra las macros guardadas (record_macro las crea): list las muestra, get "
             "da una con sus campos, edit cambia el título, el ícono o los valores de fábrica de sus campos, delete la borra "
             "(el botón y la herramienta desaparecen). Se guardan en esta PC, no en el diseño.", modifica=True,
             transaccion=False)
def manage_macros(sesion, action: Literal["list", "get", "edit", "delete"], name: str = "", title: str = "", icon: str = "",
                  values: dict | None = None):
    """
    action: list, get, edit o delete.
    name: la macro (get, edit, delete).
    title: con edit, el texto nuevo del botón; vacío lo deja.
    icon: con edit, el ícono nativo nuevo; vacío lo deja.
    values: con edit, {clave de campo: valor de fábrica nuevo} (las claves salen de get).
    """
    macros = mac.leer()
    if action == "list":
        return {"macros": [_resumen(n, m) for n, m in macros.items()]}
    if name not in macros:
        raise error("FEATURE_NOT_FOUND", f"No hay una macro «{name}».", f"Macros: {', '.join(macros) or 'ninguna'}.")
    if action == "get":
        return _resumen(name, macros[name])
    if action == "delete":
        del macros[name]
        mac.guardar(macros)
        _recargar(sesion)
        return {"deleted": name}
    macro = macros[name]
    if title.strip():
        macro["titulo"] = title.strip()
    if icon.strip():
        macro["icono"] = icon.strip()
    por_clave = {c["clave"]: c for c in macro["campos"]}
    for clave, valor in (values or {}).items():
        if clave not in por_clave:
            raise error("INVALID_ARGUMENTS", f"La macro no tiene el campo «{clave}».", f"Campos: {', '.join(por_clave)}.")
        por_clave[clave]["defecto"] = valor
    try:
        mac.guardar(macros)
    except ValueError as e:
        raise error("INVALID_ARGUMENTS", str(e)) from e
    _recargar(sesion)
    return _resumen(name, mac.leer()[name])


@herramienta("run_macro", "avanzado", "Corre una macro guardada: agrega sus pasos al timeline (un solo paso de deshacer; si "
             "uno falla no queda nada). Es lo mismo que la herramienta plugin_macros__<name> y que su botón.", modifica=True)
def run_macro(sesion, name: str, values: dict | None = None):
    """
    name: la macro (list de manage_macros las muestra).
    values: {clave de campo: valor} para cambiar medidas de esta corrida; lo que no se pase usa su valor de fábrica.
    """
    macros = mac.leer()
    if name not in macros:
        raise error("FEATURE_NOT_FOUND", f"No hay una macro «{name}».", f"Macros: {', '.join(macros) or 'ninguna'}.")
    if mac.ID not in sdk.CARGADOS or f"plugin_{mac.ID}__{name}" not in sdk.COMANDOS_VISUALES:
        _recargar(sesion)
    return sdk.llamar(sesion, f"plugin_{mac.ID}__{name}", {"values": values or {}})
