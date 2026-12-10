"""Plugin de ejemplo «bisagra»: una acción (tarjeta sin paso propio) que usa las herramientas de la app
(docs/plugins/README.md › «Acciones»)."""
from omnicad import sdk

plugin = sdk.Plugin(1, sdk_minimo="1.7", descripcion="Arma una bisagra de muestra con las herramientas de la app.")


@plugin.accion("armar", "Armar bisagra", [
    ("espesor", "Espesor", "longitud"),
    ("color", "Color", "opciones", {"opciones": {"#d9534f": "Rojo", "#3b82f6": "Azul", "#22c55e": "Verde"}}),
], icono="union", ayuda="Dibuja dos alas, las une para que giren y pinta una.",
    valores={"espesor": "5 mm", "color": "#d9534f"})
def armar(sesion, valores):
    """Cada `sdk.llamar` es una herramienta del MCP/CLI; si una falla, no queda nada."""
    boceto = sdk.llamar(sesion, "create_sketch", {"plane": "XY"})["sketch"]["id"]
    for x1, x2 in ((0, 40), (42, 82)):
        sdk.llamar(sesion, "draw_rectangle", {"sketch": boceto, "x1": x1, "y1": 0, "x2": x2, "y2": 20})
    solido = sdk.llamar(sesion, "extrude", {"sketch": boceto, "profile": [0, 1], "distance": valores["espesor"]})
    fija, movil = [c["id"] for c in solido["bodies_created"]]
    sdk.llamar(sesion, "create_component", {"bodies": [fija, movil], "from_bodies": True, "name": "Ala"})
    canto = sdk.llamar(sesion, "find_edges", {"selector": ">X and >Z", "body": fija})["edges"][0]["id"]   # el de arriba
    sdk.llamar(sesion, "create_as_built_joint", {"origin": canto, "body": fija, "component2": movil,
                                                 "joint_type": "revolute"})
    sdk.llamar(sesion, "set_appearance", {"bodies": [movil], "color": valores["color"]})
    return {"bodies": [fija, movil]}
