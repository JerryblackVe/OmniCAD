"""Ejemplo de `sdk.preguntar` (SDK 1.49): la acción «Caja» pregunta el tamaño (elegir una de 3) y, si ya hay cuerpos,
confirma (sí/no) antes de agregar otra. Sin persona (MCP, CLI) contesta el valor por defecto o lo que el agente dejó con
`answer_plugin_questions`."""
from omnicad import sdk

plugin = sdk.Plugin(sdk.VERSION_API, sdk_minimo="1.49", descripcion="Pregunta antes de agregar una caja.")
LADOS = {"Chica": 10, "Mediana": 20, "Grande": 40}


@plugin.accion("caja", "Caja con preguntas", [], ayuda="Agrega una caja; pregunta el tamaño y confirma si ya hay cuerpos.")
def caja(sesion, v):
    hay = len(sesion.doc.estado_final.cuerpos)
    if hay and sdk.preguntar(sesion, f"Ya hay {hay} cuerpo(s). ¿Agrego otra caja?", ["Sí", "No"], defecto="Sí") != "Sí":
        return {"hecho": False}                     # «No» o cerró el cuadro: no se toca el diseño
    tamano = sdk.preguntar(sesion, "¿Qué tamaño de caja?", list(LADOS), defecto="Mediana")
    if tamano is None:
        return {"hecho": False}
    lado = LADOS[tamano]
    sdk.llamar(sesion, "create_box", {"length": lado, "width": lado, "height": lado})
    return {"hecho": True, "size": tamano}
