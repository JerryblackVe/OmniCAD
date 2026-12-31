# -*- coding: utf-8 -*-
"""¿Hay una versión nueva de OmniCAD? (P-731). Solo consulta: bajar e instalar quedan para la persona, en la ventana."""
from .. import VERSION, actualizaciones
from .errores import error
from .registro import herramienta


@herramienta("check_for_update", "documento", "Consulta en las Releases de GitHub si hay una versión nueva de OmniCAD "
             "(usa internet; no manda datos; no baja ni instala nada).")
def check_for_update(sesion):
    try:
        nueva = actualizaciones.consultar()
    except actualizaciones.ErrorActualizacion as e:
        raise error("UPDATE_CHECK_FAILED", str(e)) from e
    if nueva is None:
        return {"current": VERSION, "update_available": False}
    return {"current": VERSION, "update_available": True, "latest": nueva.numero, "news": nueva.novedad,
            "page": nueva.pagina}
