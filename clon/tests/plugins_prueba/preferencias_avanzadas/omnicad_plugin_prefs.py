"""Ejemplo de preferencias con `tipo` (SDK 1.52): un secreto (token), una lista (calidad) y una carpeta (de salida).
La herramienta devuelve lo que el plugin ve; el token nunca sale completo."""
from omnicad import sdk

plugin = sdk.Plugin(sdk.VERSION_API, sdk_minimo="1.52", descripcion="Preferencias: secreto, lista y carpeta.")
plugin.preferencia("token", "Token del servicio", "", ayuda="Se escribe tapado y no se muestra nunca.", tipo="secreto")
plugin.preferencia("calidad", "Calidad", "media", ayuda="Qué tan fino exporta.", tipo="lista",
                   opciones=["baja", "media", "alta"])
plugin.preferencia("salida", "Carpeta de salida", "", ayuda="Dónde deja los archivos; vacío = ninguna.", tipo="carpeta")


@plugin.herramienta("estado_prefs", "Dice si hay token, la calidad elegida y la carpeta de salida.")
def estado_prefs(sesion):
    p = plugin.preferencias
    return {"has_token": bool(p["token"]), "quality": p["calidad"], "folder": p["salida"]}
