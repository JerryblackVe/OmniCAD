"""Plugin de ejemplo «arrastre» (SDK 1.22): una marca que se arrastra con el mouse en la vista y en el boceto; Esc la
devuelve a donde estaba (docs/plugins/README.md › «Puntero y teclado»)."""
import math
from weakref import WeakKeyDictionary

from omnicad import sdk

plugin = sdk.Plugin(1, sdk_minimo="1.22", descripcion="Una marca que se arrastra con el mouse; Esc la devuelve.")
_marcas = WeakKeyDictionary()    # documento → [x, y, z] de su marca
_gestos = WeakKeyDictionary()    # documento → (dónde estaba la marca, de dónde se la agarró)


def _pintar(doc):
    p = _marcas[doc]
    plugin.mostrar(doc, "marca", (sdk.Marcas([p], tamano=14), sdk.Rotulo(p, "Arrastrame")))


def _bajo_el_cursor(detalle, referencia):
    """El punto del rayo del mouse que queda a la altura de `referencia`, vista desde la cámara."""
    origen, direccion = detalle["rayo"]
    t = sum((r - o) * d for r, o, d in zip(referencia, origen, direccion, strict=True))
    return [o + d * t for o, d in zip(origen, direccion, strict=True)]


@plugin.accion("marca", "Marca arrastrable", ayuda="Pone una marca en el origen para arrastrarla; Esc la devuelve.")
def poner(sesion, valores):
    _marcas[sesion.doc] = [0.0, 0.0, 0.0]
    _pintar(sesion.doc)
    return {"position": _marcas[sesion.doc]}


@plugin.evento("puntero")
def al_puntero(doc, detalle):
    """True: el gesto es de la marca, y OmniCAD no orbita, no elige ni dibuja."""
    tipo, marca = detalle["tipo"], _marcas.get(doc)
    if tipo == "presionar":
        if marca is None or "rayo" not in detalle or detalle["boton"] != "izquierdo":
            return False
        agarre = _bajo_el_cursor(detalle, marca)
        if math.dist(agarre, marca) > 10 * detalle["mm_por_pixel"]:      # a más de 10 píxeles no es la marca
            return False
        _gestos[doc] = (marca, agarre)
        return True
    if doc not in _gestos:
        return False
    antes, agarre = _gestos[doc]
    if tipo == "arrastrar":
        ahora = _bajo_el_cursor(detalle, antes)
        _marcas[doc] = [m + a - g for m, a, g in zip(antes, ahora, agarre, strict=True)]
        _pintar(doc)
    elif tipo == "cancelar":
        _marcas[doc] = antes
        _pintar(doc)
        del _gestos[doc]
    elif tipo == "soltar":
        del _gestos[doc]
    return True
