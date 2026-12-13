"""Ejemplo de los eventos del ciclo de vida (SDK 1.48): `arranque`, `antes_de_guardar`, `exportado`,
`recalculo_terminado` y `@plugin.temporizador(segundos)`. Anota cada aviso que recibe."""
from collections import deque

from omnicad import sdk

plugin = sdk.Plugin(sdk.VERSION_API, sdk_minimo="1.48", descripcion="Anota arranque, guardado, exportación y recálculo.")
HECHOS = deque(maxlen=50)


@plugin.evento("arranque")             # al cargarse el plugin: todavía no hay diseño (doc es None)
def al_arrancar(doc, _nada):
    HECHOS.append({"event": "arranque", "detail": "El plugin arrancó"})


@plugin.evento("antes_de_guardar")     # detail: la ruta que se va a escribir; el autoguardado no avisa
def antes_de_guardar(doc, ruta):
    HECHOS.append({"event": "antes_de_guardar", "detail": ruta})


@plugin.evento("exportado")            # detail: {"ruta", "formato", "cuerpos"}
def al_exportar(doc, datos):
    HECHOS.append({"event": "exportado", "detail": f"{datos['formato']}: {len(datos['cuerpos'])} cuerpo(s)"})


@plugin.evento("recalculo_terminado")  # detail: {"pasos", "errores"}
def al_recalcular(doc, datos):
    HECHOS.append({"event": "recalculo_terminado", "detail": f"{datos['pasos']} paso(s), {datos['errores']} con error"})


@plugin.temporizador(30)               # cada 30 segundos mientras OmniCAD está abierto
def latido(doc, _nada):
    HECHOS.append({"event": "temporizador", "detail": "30 s"})


@plugin.herramienta("ultimos", "Lo último que avisó OmniCAD a este plugin (hasta 50, el más nuevo al final).")
def ultimos(sesion):
    """
    """
    return {"events": list(HECHOS)}
