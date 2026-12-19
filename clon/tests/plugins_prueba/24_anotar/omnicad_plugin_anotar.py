"""Plugin de ejemplo «anotar» (SDK 1.81): pincel libre, resaltador, flecha y texto sobre la vista, a la profundidad del
cuerpo que hay bajo el mouse (docs/plugins/README.md › «Anotaciones sobre la vista»)."""
from weakref import WeakKeyDictionary

from omnicad import sdk

plugin = sdk.Plugin(2, sdk_minimo="1.81", descripcion="Pincel, resaltador, flecha y texto sobre la vista.")
HERRAMIENTAS = {"pincel": "Pincel", "resaltador": "Resaltador", "flecha": "Flecha", "texto": "Texto"}
_notas = WeakKeyDictionary()    # documento → {"herramienta", "texto", "hechos": [dibujos], "trazo": [puntos 3D], "hondo": mm}
TOLERANCIA_PX = 1.5


def _de(doc):
    return _notas.setdefault(doc, {"herramienta": None, "texto": "Nota", "hechos": [], "trazo": [], "hondo": 200.0})


def _punto(doc, detalle):
    """El punto 3D bajo el mouse: sobre el cuerpo que toca el rayo o, si no toca ninguno, a la última profundidad."""
    nota, (origen, direccion) = _de(doc), detalle["rayo"]
    toque = sdk.rayo_contra_cuerpos(doc, detalle["rayo"])
    if toque is not None:
        nota["hondo"] = toque["distancia"]
        return tuple(toque["punto"])
    return tuple(o + d * nota["hondo"] for o, d in zip(origen, direccion, strict=True))


def _dibujo(nota, puntos, escala=1.0):
    """El dibujo de la herramienta activa con los puntos del trazo (`escala`: mm por píxel, para la tolerancia)."""
    herramienta = nota["herramienta"]
    if herramienta in ("pincel", "resaltador"):
        puntos = sdk.simplificar_trazo(puntos, TOLERANCIA_PX * escala) if len(puntos) > 2 else puntos
        if len(puntos) < 2:
            return None
        return (sdk.Polilinea(puntos, ancho=3, color="#E53935") if herramienta == "pincel"
                else sdk.Polilinea(puntos, ancho=18, alfa=0.35, color="#FFD400"))
    if herramienta == "flecha" and len(puntos) > 1:
        return sdk.Vector(puntos[0], puntos[-1], ancho=3, color="#1E88E5")
    if herramienta == "texto":
        return sdk.Rotulo(puntos[0], nota["texto"], letra=20, fondo="ninguno", color="#43A047")
    return None


def _pintar(doc, vivo=None):
    nota = _de(doc)
    plugin.mostrar(doc, "notas", tuple(nota["hechos"]), fija=True)      # fija: sigue aunque cambie el diseño
    plugin.mostrar(doc, "vivo", (vivo,) if vivo else (), fija=True)


@plugin.accion("anotar", "Anotar", [("herramienta", "Herramienta", "opciones", {"opciones": HERRAMIENTAS}),
                                    ("texto", "Texto", "texto")],
               ayuda="Elige la herramienta de anotación; después se dibuja con el mouse sobre la vista.",
               valores={"herramienta": "pincel", "texto": "Nota"})
def anotar(sesion, valores):
    nota = _de(sesion.doc)
    nota["herramienta"], nota["texto"] = valores["herramienta"], valores["texto"][:60]
    return {"tool": nota["herramienta"], "notes": len(nota["hechos"])}


@plugin.accion("borrar", "Borrar anotaciones", ayuda="Quita todas las anotaciones y apaga la herramienta.")
def borrar(sesion, valores):
    nota = _de(sesion.doc)
    quitadas = len(nota["hechos"])
    nota.update(hechos=[], trazo=[], herramienta=None)
    _pintar(sesion.doc)
    return {"removed": quitadas}


@plugin.evento("puntero")
def al_puntero(doc, detalle):
    """True: el gesto es de la anotación y OmniCAD no orbita ni elige."""
    nota, tipo = _de(doc), detalle["tipo"]
    if tipo == "presionar":
        if not (nota["herramienta"] and "rayo" in detalle and detalle["boton"] == "izquierdo" and detalle["donde"] == "vista"):
            return False
        nota["trazo"] = [_punto(doc, detalle)]
        return True
    if not nota["trazo"]:
        return False
    if tipo == "arrastrar":
        nota["trazo"].append(_punto(doc, detalle))      # shortcut: simplifica todo el trazo en cada paso, bien hasta unos miles de puntos
        _pintar(doc, _dibujo(nota, nota["trazo"], detalle["mm_por_pixel"]))
    elif tipo == "soltar":
        dibujo = _dibujo(nota, nota["trazo"], detalle["mm_por_pixel"])
        nota["trazo"] = []
        if dibujo is not None:
            nota["hechos"].append(dibujo)
        _pintar(doc)
    elif tipo == "cancelar":
        nota["trazo"] = []
        _pintar(doc)
    return True
