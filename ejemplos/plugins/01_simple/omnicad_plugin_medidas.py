"""Plugin de ejemplo «medidas»: suma volúmenes y muestra un resumen de los cuerpos (docs/plugins/README.md)."""
import logging

from omnicad.nucleo import geometria as geo
from omnicad.sdk import Plugin

_LOG = logging.getLogger(__name__)
plugin = Plugin(1, sdk_minimo="1.1", descripcion="Volumen total y resumen de los cuerpos.")
plugin.preferencia("decimales", "Decimales", 2, ayuda="Cifras después de la coma en el resumen.")


def _solidos(sesion):
    return [c for c in sesion.doc.estado_final.cuerpos.values() if c.tipo == "solido"]


@plugin.herramienta("volumen_total", "Suma el volumen de los cuerpos sólidos, en mm³.")
def volumen_total(sesion, cuerpo: str = ""):
    """cuerpo: id o nombre de un cuerpo; vacío = todos los sólidos."""
    cuerpos = [sesion.cuerpo(cuerpo)] if cuerpo else _solidos(sesion)
    return {"volume_mm3": sum(geo.volumen(c.forma) for c in cuerpos), "bodies": len(cuerpos)}


@plugin.panel("resumen", "Resumen de cuerpos", icono="lista_materiales", ayuda="Lista los cuerpos sólidos y su volumen.")
def resumen(sesion):
    decimales = plugin.preferencias["decimales"]
    cuerpos = _solidos(sesion)
    if not cuerpos:
        return "No hay cuerpos sólidos."
    lineas = [f"{c.nombre}: {geo.volumen(c.forma):.{decimales}f} mm³" for c in cuerpos]
    return "\n".join(lineas)


@plugin.evento("documento_guardado")
def al_guardar(doc, ruta):
    _LOG.info("medidas: se guardó %s con %d pasos", ruta, len(doc.operaciones))
