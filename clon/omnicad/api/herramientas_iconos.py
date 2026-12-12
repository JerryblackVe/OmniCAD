# -*- coding: utf-8 -*-
"""Paquetes de íconos de la cinta por MCP y CLI (P-397, SDK 1.39): lo mismo que Preferencias › Cinta › Íconos.

Un paquete lo trae un plugin y cambia los íconos de los botones de fábrica; los de fábrica vuelven con paquete vacío.
"""
from .errores import error
from .herramientas_preferencias import _ajustes
from .registro import herramienta

CLAVE = "cinta/iconos"


def _actual(ajustes):
    return str(ajustes.value(CLAVE, "", type=str) or "")


@herramienta("list_icon_packs", "documento", "Lista los paquetes de íconos de la cinta que agregan los plugins (Preferencias "
             "› Cinta › Íconos), con los botones que cambian, y cuál está elegido; vacío = los de fábrica.")
def list_icon_packs(sesion):
    from .. import sdk          # perezoso: sdk importa la API
    actual = _actual(_ajustes())
    filas = [{"pack": "", "name": "De fábrica", "plugin": None, "icons": [], "current": actual == ""}]
    filas += [{"pack": clave, "name": p["titulo"], "plugin": p["plugin"], "icons": sorted(p["iconos"]),
               "current": actual == clave} for clave, p in sdk.ICONOS.items()]
    return {"packs": filas, "current": actual}


@herramienta("set_icon_pack", "documento", "Elige el paquete de íconos de la cinta (uno de list_icon_packs; '' vuelve a los de "
             "fábrica). No modifica el documento ni entra en deshacer; la ventana lo toma al aplicar preferencias.",
             modifica=True, transaccion=False)
def set_icon_pack(sesion, pack: str):
    """
    pack: clave de list_icon_packs ('plugin_<id>__<nombre>'), o '' para los íconos de fábrica.
    """
    from .. import sdk
    if pack and pack not in sdk.ICONOS:
        raise error("INVALID_ARGUMENTS", f"No existe el paquete de íconos «{pack}».", "list_icon_packs lista los paquetes.")
    ajustes = _ajustes()
    ajustes.setValue(CLAVE, pack)
    ajustes.sync()
    if ajustes.status() != ajustes.Status.NoError:
        raise error("FILE_ERROR", "No se pudieron guardar las preferencias.")
    return {"pack": pack}
