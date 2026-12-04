# -*- coding: utf-8 -*-
"""Pestañas de documento de la ventana (P-255): listar, abrir, cambiar y cerrar. Solo en vivo: la ventana les da sus
funciones como atributos de la `Sesion` (`ui/puente.py`), el mismo camino de `get_selection`. Sin ventana, APP_NOT_RUNNING.
Ninguna cambia el documento: cambian cuál se ve y sobre cuál trabajan las herramientas siguientes."""
from pathlib import Path

from ..io_archivos import proyecto
from .errores import error
from .herramientas_vivo import _hook
from .registro import herramienta


def _libre(sesion, herramienta_):
    """Cambiar de documento con un boceto o un comando abierto tiraría lo que la persona está haciendo."""
    motivo = getattr(sesion, "motivo_ocupado", None)
    if motivo is not None and (texto := motivo()):
        raise error("APP_BUSY", f"{herramienta_}: OmniCAD está ocupado ({texto}).",
                    "Esperá a que la persona termine lo que está haciendo.")


def _indice(lista, tab):
    if isinstance(tab, bool) or not isinstance(tab, int) or not 0 <= tab < len(lista["tabs"]):
        raise error("NOT_FOUND", f"No hay una pestaña {tab!r}: hay {len(lista['tabs'])} (de 0 a {len(lista['tabs']) - 1}).",
                    "list_document_tabs dice cuáles hay.")
    return tab


@herramienta("list_document_tabs", "documento", "Lista las pestañas de documento abiertas en la ventana: nombre, archivo, "
             "si tiene cambios sin guardar, cuántos pasos tiene y cuál está a la vista (las demás herramientas trabajan sobre "
             "esa). Solo en vivo.")
def list_document_tabs(sesion):
    return _hook(sesion, "listar_pestanas", "list_document_tabs")()


@herramienta("open_document_tab", "documento", "Abre un proyecto .omnicad en una pestaña nueva (si ya está abierto, pasa a "
             "su pestaña) o, sin path, un diseño nuevo vacío. Las pestañas que ya estaban siguen abiertas con sus cambios. "
             "Solo en vivo; para archivos de otros programas usá open_document.")
def open_document_tab(sesion, path: str | None = None):
    """
    path: ruta del proyecto .omnicad (o .fclone). Vacío = un diseño nuevo en su pestaña.
    """
    abrir = _hook(sesion, "abrir_pestana", "open_document_tab")
    _libre(sesion, "open_document_tab")
    if path is not None:
        ruta = Path(path)
        if ruta.suffix.lower() not in proyecto.EXTENSIONES:
            raise error("UNSUPPORTED_FILE_TYPE", f"open_document_tab abre proyectos {', '.join(proyecto.EXTENSIONES)}.",
                        "Para STEP, STL u otros, usá open_document.")
        if not ruta.is_file():
            raise error("FILE_NOT_FOUND", f"No existe el archivo «{path}».")
    try:
        return abrir(path)
    except (proyecto.ErrorProyecto, ValueError, KeyError) as e:
        raise error("INVALID_PROJECT", f"No se pudo abrir «{path}»: {e}") from e
    except OSError as e:
        raise error("FILE_ERROR", f"No se pudo leer «{path}»: {e}") from e


@herramienta("switch_document_tab", "documento", "Pone a la vista otra pestaña de documento, con su deshacer, su cámara y su "
             "selección (no recalcula nada), o la pantalla Inicio con tab=\"home\". Solo en vivo.")
def switch_document_tab(sesion, tab: int | str):
    """
    tab: índice de la pestaña (0 = la primera, como en list_document_tabs) o "home" para la pantalla Inicio.
    """
    lista = _hook(sesion, "listar_pestanas", "switch_document_tab")()
    cambiar = _hook(sesion, "cambiar_pestana", "switch_document_tab")
    _libre(sesion, "switch_document_tab")
    if tab != "home" and not cambiar(_indice(lista, tab)):
        raise error("APP_BUSY", "No se pudo cambiar de pestaña: hay un boceto o un comando abierto que no se cerró.",
                    "Pedile a la persona que termine lo que está haciendo.")
    if tab == "home" and not _hook(sesion, "mostrar_inicio", "switch_document_tab")():
        raise error("FEATURE_DISABLED", "No disponible: la pantalla Inicio todavía no está.")
    return _hook(sesion, "listar_pestanas", "switch_document_tab")()


@herramienta("close_document_tab", "documento", "Cierra una pestaña de documento (vacío = la que está a la vista). Si tiene "
             "cambios sin guardar falla con UNSAVED_CHANGES, salvo discard=true, que los descarta junto con su autoguardado. "
             "Cerrar la última deja un diseño nuevo. Solo en vivo.")
def close_document_tab(sesion, tab: int | None = None, discard: bool = False):
    """
    tab: índice de la pestaña (como en list_document_tabs). Vacío = la que está a la vista.
    discard: true descarta los cambios sin guardar de esa pestaña (no se pueden recuperar).
    """
    lista = _hook(sesion, "listar_pestanas", "close_document_tab")()
    _libre(sesion, "close_document_tab")
    i = next(t["index"] for t in lista["tabs"] if t["active"]) if tab is None else _indice(lista, tab)
    if lista["tabs"][i]["modified"] and not discard:
        raise error("UNSAVED_CHANGES", f"«{lista['tabs'][i]['name']}» tiene cambios sin guardar.",
                    "Guardalo con save_document (después de switch_document_tab) o pasá discard=true.")
    if not _hook(sesion, "cerrar_pestana", "close_document_tab")(i, descartar=True):
        raise error("APP_BUSY", "No se pudo cerrar: hay un boceto o un comando abierto que no se cerró.",
                    "Pedile a la persona que termine lo que está haciendo.")
    return _hook(sesion, "listar_pestanas", "close_document_tab")()
