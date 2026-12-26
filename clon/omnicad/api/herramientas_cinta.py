# -*- coding: utf-8 -*-
"""Cinta personalizable y catálogo de herramientas por MCP y CLI (P-164, P-394): lo mismo que Preferencias › Cinta."""
from .. import deshabilitado
from . import cinta_personal as cp
from .errores import error
from .herramientas_preferencias import _ajustes
from .nombres_simples import frase_simple, nombre_simple
from .registro import herramienta

CLAVE = "cinta/personal"
CLAVE_CATALOGO = "cinta/catalogo"


def _guardar(ajustes, personal, clave=CLAVE):
    ajustes.setValue(clave, cp.a_texto(personal))
    ajustes.sync()
    if ajustes.status() != ajustes.Status.NoError:
        raise error("FILE_ERROR", "No se pudieron guardar las preferencias.")


def _catalogo(ajustes):
    return cp.leer_catalogo(ajustes.value(CLAVE_CATALOGO, "{}", type=str))


def _herramienta(clave):
    if clave not in cp.COMANDOS or clave in cp.OCULTOS_DE_FABRICA:
        raise error("INVALID_ARGUMENTS", f"No existe la herramienta «{clave}».", "list_tool_catalog lista sus claves.")
    return clave


def _anotar(clave, dato, valor):
    """Guarda `dato` de la herramienta en `cinta/catalogo`; None lo devuelve a fábrica."""
    ajustes = _ajustes()
    catalogo = _catalogo(ajustes)
    propio = {k: v for k, v in catalogo.get(clave, {}).items() if k != dato}
    if valor is not None:
        propio[dato] = valor
    catalogo[clave] = propio
    _guardar(ajustes, {k: v for k, v in catalogo.items() if v}, CLAVE_CATALOGO)


def _fila(clave, catalogo, efectivas):
    seccion = cp.de_plugins().get(clave, (None, ()))[0]
    menu = next((m for m in cp.menus_de_plugins().values() if clave in m["herramientas"]), None)
    if menu is not None:
        seccion = menu["seccion"]
    return {"tool": clave, "title": cp.titulo(clave),
            "source": clave.split("__")[0].removeprefix("plugin_") if cp.de_plugin(clave) else "omnicad",
            "visible": clave not in cp.ocultas(catalogo),
            "ribbon": [s for s, claves in efectivas.items() if clave in claves], "menu": seccion, "submenu": menu["titulo"] if menu else None,
            "contexts": cp.contextos_de(clave, catalogo), "right_click": cp.lugares_de(clave),
            "disabled": deshabilitado.motivo(clave)}


@herramienta("list_tool_catalog", "documento", "Catálogo único de herramientas de la cinta, nativas y de plugins: ID "
             "estable, si se ven, en qué secciones tienen botón grande, a qué menú las suma su plugin y al elegir qué se "
             "sugieren y en qué lugares del clic derecho salen (right_click: paso, navegador, boceto, fondo). No modifica nada.")
def list_tool_catalog(sesion, query: str | None = None, source: str | None = None, hidden: bool = False):
    """
    query: texto a buscar en la clave o el título; omitido lista todas.
    source: «omnicad» (nativas) o el ID de un plugin.
    hidden: true lista solo las ocultas.
    """
    ajustes = _ajustes()
    catalogo = _catalogo(ajustes)
    efectivas = cp.efectivas(cp.leer(ajustes.value(CLAVE, "{}", type=str)))
    texto = (query or "").strip().lower()
    filas = [_fila(c, catalogo, efectivas) for c in sorted(cp.COMANDOS) if c not in cp.OCULTOS_DE_FABRICA
             if texto in c.lower() or texto in cp.titulo(c).lower()]
    filas = [f for f in filas if (source is None or f["source"] == source) and not (hidden and f["visible"])]
    return {"tools": filas, "contexts": list(cp.CONTEXTOS)}


@herramienta("set_tool_visibility", "documento", "Muestra u oculta herramientas en la cinta y en las sugerencias, sin "
             "desregistrarlas (siguen su atajo, la API y editar sus pasos). No entra en deshacer; la ventana lo toma al "
             "aplicar preferencias.", modifica=True, transaccion=False)
def set_tool_visibility(sesion, tools: list[str], visible: bool):
    """
    tools: claves de list_tool_catalog.
    visible: false las oculta; true las vuelve a mostrar.
    """
    for clave in tools:                     # todo validado antes de guardar: una clave mala no deja nada a medias
        _herramienta(clave)
        if not visible and clave in cp.NO_OCULTABLES:
            raise error("INVALID_ARGUMENTS", f"«{clave}» no se puede ocultar: sin ella no se sale del boceto.")
    for clave in tools:
        _anotar(clave, "visible", None if visible else False)
    return {"tools": list(tools), "visible": visible}


@herramienta("set_tool_suggestions", "documento", "Elige al seleccionar qué cosa se sugiere una herramienta (la tira de "
             "comandos sugeridos y el clic derecho). No entra en deshacer; la ventana lo toma al aplicar preferencias.",
             modifica=True, transaccion=False)
def set_tool_suggestions(sesion, tool: str, contexts: list[str] | None = None):
    """
    tool: clave de list_tool_catalog.
    contexts: entre cara_plana, cara, arista, perfil y cuerpo; [] no se sugiere nunca; omitido vuelve a fábrica.
    """
    _herramienta(tool)
    malos = [c for c in contexts or [] if c not in cp.CONTEXTOS]
    if malos:
        raise error("INVALID_ARGUMENTS", f"No existe el contexto «{malos[0]}».", f"Valen: {', '.join(cp.CONTEXTOS)}.")
    _anotar(tool, "contextos", None if contexts is None else [c for c in cp.CONTEXTOS if c in contexts])
    return {"tool": tool, "contexts": cp.contextos_de(tool, _catalogo(_ajustes()))}


def _seccion(nombre):
    if nombre not in cp.SECCIONES:
        raise error("INVALID_ARGUMENTS", f"No existe la sección «{nombre}».", "get_ribbon lista las secciones de la cinta.")
    return nombre


@herramienta("get_ribbon", "documento", "Lista las secciones de la cinta (pestaña/grupo) con los botones grandes que llevan, "
             "en orden, y los de fábrica (Preferencias › Cinta). «SÓLIDO/FAVORITAS» es la sección que cada persona llena.")
def get_ribbon(sesion, tab: str | None = None):
    """
    tab: nombre de la pestaña (p. ej. 'SÓLIDO'); omitido lista todas.
    """
    efectivas = cp.efectivas(cp.leer(_ajustes().value(CLAVE, "{}", type=str)))
    filas = [{"section": s, "tools": [{"command": c, "title": cp.titulo(c), "simple_name": nombre_simple(c) or None,
                       "simple_description": frase_simple(c) or None} for c in efectivas[s]],
              "default": cp.SECCIONES[s], "changed": efectivas[s] != cp.SECCIONES[s]}
             for s in cp.SECCIONES if tab is None or s.split("/")[0] == tab]
    return {"sections": filas, "max_tools": cp.MAXIMO}


@herramienta("set_ribbon_section", "documento", "Elige los botones grandes de una sección de la cinta y su orden (Preferencias "
             "› Cinta). Con 'SÓLIDO/FAVORITAS' agrega tus herramientas preferidas a la sección principal. No modifica el "
             "documento ni entra en deshacer; la ventana lo toma al aplicar preferencias.", modifica=True, transaccion=False)
def set_ribbon_section(sesion, section: str, tools: list[str]):
    """
    section: «PESTAÑA/GRUPO» devuelto por get_ribbon, p. ej. 'SÓLIDO/CREAR'.
    tools: claves de comando (list_shortcuts las lista), en el orden en que se ven; como mucho 8 (14 en BOCETO) y sin repetir; [] deja la sección sin botones.
    """
    _seccion(section)
    motivo = cp.validar(section, tools)
    if motivo:
        raise error("INVALID_ARGUMENTS", motivo, "list_shortcuts lista las claves de comando.")
    ajustes = _ajustes()
    efectivas = cp.efectivas(cp.leer(ajustes.value(CLAVE, "{}", type=str)))
    efectivas[section] = list(tools)
    _guardar(ajustes, cp.diferencias(efectivas))
    return {"section": section, "tools": list(tools)}


@herramienta("reset_ribbon", "documento", "Devuelve una sección de la cinta a sus botones de fábrica; sin sección restaura "
             "todo: botones, herramientas ocultas y sugerencias. No modifica el documento ni entra en deshacer.",
             modifica=True, transaccion=False)
def reset_ribbon(sesion, section: str | None = None):
    """
    section: «PESTAÑA/GRUPO»; omitido restablece toda la cinta y el catálogo de herramientas.
    """
    ajustes = _ajustes()
    personal = cp.leer(ajustes.value(CLAVE, "{}", type=str))
    if section is not None:
        personal.pop(_seccion(section), None)
    else:
        personal = {}
        _guardar(ajustes, {}, CLAVE_CATALOGO)
    _guardar(ajustes, personal)
    return {"changed": len(personal)}
