"""Plugin de ejemplo «enganches» (SDK 1.19): una herramienta de boceto que engancha como las nativas y muestra si va a
quedar unida, y una acción que deja a la vista los candidatos de un punto (docs/plugins/README.md › «Enganches»)."""
from omnicad import sdk

plugin = sdk.Plugin(1, sdk_minimo="1.19", descripcion="Postes que se enganchan a lo que ya está dibujado.")


@plugin.boceto("poste", "Poste enganchado", [("radio", "Radio", "longitud", {"minimo": 0.5, "maximo": 200})],
               puntos=1, icono="circulo", ayuda="Dibuja un poste redondo unido a lo que toques.",
               valores={"radio": 5.0})
def poste(trazo, puntos, valores):
    toque = trazo.candidato(puntos[0])
    centro = trazo.enganchar(puntos[0])
    trazo.circulo(centro, valores["radio"])
    if toque and toque.persistente:          # aro de construcción: antes del clic se ve que va a quedar unido
        trazo.circulo(centro, 1.4 * valores["radio"], construccion=True)


@plugin.accion("ver_enganches", "Ver enganches",
               [("x", "Posición X", "longitud"), ("y", "Posición Y", "longitud"),
                ("radio", "Radio de búsqueda", "longitud")],
               icono="circulo", ayuda="Muestra a qué se puede enganchar cerca de un punto del boceto.",
               valores={"x": "0 mm", "y": "0 mm", "radio": "5 mm"})
def ver_enganches(sesion, valores):
    evaluar = sesion.doc.parametros.evaluar
    return sdk.llamar(sesion, "infer_sketch_snap", {"x": evaluar(valores["x"]), "y": evaluar(valores["y"]),
                                                    "tolerance": evaluar(valores["radio"]), "show": True})
