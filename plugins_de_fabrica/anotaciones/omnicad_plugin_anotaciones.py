"""Plugin de fábrica «Anotaciones»: pincel libre, resaltador, flecha y texto sobre la vista 3D (como el «3D Brush»
de Onshape), con color y grosor a elección. Los trazos se guardan dentro del archivo del diseño con
`plugin.datos` y vuelven al reabrirlo (SDK 1.81: ejemplo 24_anotar, del que esto parte)."""
import json
import logging
from dataclasses import dataclass, field
from weakref import WeakKeyDictionary

from omnicad import sdk, sdk_vista

_LOG = logging.getLogger(__name__)
plugin = sdk.Plugin(2, sdk_minimo="1.82", descripcion="Pincel, resaltador, flecha y texto sobre la vista.")
HERRAMIENTAS = {"pincel": "Pincel", "resaltador": "Resaltador", "flecha": "Flecha", "texto": "Texto"}
TOLERANCIA_PX = 1.5
TOPE_TRAZOS = sdk_vista.TOPE_DIBUJOS      # la capa admite hasta 1000 dibujos por llamada a `mostrar`
TOPE_PUNTOS_TOTAL = sdk_vista.TOPE_PUNTOS - 5000     # la capa admite TOPE_PUNTOS por llamada; se deja margen
AVISO_TOPE = "Tope de anotaciones: borrá alguna"
AVISO_FALLO = "No se pudo guardar el trazo"
TOPE_JSON = 1 << 20      # caracteres de JSON que el archivo admite por plugin (`TOPE_DATOS_PLUGIN` del documento)


@dataclass
class _Nota:
    """Lo que el plugin recuerda por documento: la herramienta elegida y los trazos ya hechos (los dicts que van
    al archivo) con su total de puntos a la vista. `cargado`: los trazos ya se leyeron de `plugin.datos`."""
    herramienta: str | None = None
    texto: str = "Nota"
    color: str = "#E53935"
    grosor: int = 3
    hechos: list = field(default_factory=list)
    trazo: list = field(default_factory=list)
    hondo: float = 200.0
    cargado: bool = False
    puntos: int = 0


_notas = WeakKeyDictionary()    # documento → _Nota


def _de(doc):
    nota = _notas.setdefault(doc, _Nota())
    _cargar(doc, nota)
    return nota


def _cargar(doc, nota, forzar=False):
    """Lee los trazos guardados en el archivo (una sola vez por documento, o al deshacer/rehacer). Lo que no
    pasa la validación canónica de dibujos se descarta: el archivo es de otro y puede venir roto o de otra versión."""
    if nota.cargado and not forzar:
        return
    nota.cargado = True
    guardados = plugin.datos(doc).get("trazos")
    hechos, puntos = [], 0
    if isinstance(guardados, list):
        for hecho in guardados:
            try:
                dibujo = _a_dibujo(hecho)
                if dibujo is None:
                    continue
                sdk_vista.validar((dibujo,))
            except Exception:
                continue
            if len(hechos) >= TOPE_TRAZOS or puntos + _puntos_de(hecho) > TOPE_PUNTOS_TOTAL:
                break
            hechos.append(hecho)
            puntos += _puntos_de(hecho)
    nota.hechos, nota.puntos = hechos, puntos


def _guardar(doc, nota, hechos=None):
    """Guarda los trazos en el archivo (`{}` los borra); `hechos` = la lista a guardar si no es `nota.hechos` (para que
    un trazo nuevo entre en memoria solo si el guardado anduvo). Acepta el documento, como `datos`: desde el evento de
    puntero no hay sesión (y la de una acción aislada vence al terminar esa llamada)."""
    hechos = nota.hechos if hechos is None else hechos
    plugin.guardar_datos(doc, {"trazos": hechos} if hechos else {})


def _puntos_de(hecho):
    """Puntos que un trazo suma a la capa «notas» (el rótulo no suma: no ocupa puntos de la capa)."""
    if hecho.get("tipo") in ("pincel", "resaltador"):
        return len(hecho.get("puntos") or ())
    return 2 if hecho.get("tipo") == "flecha" else 0


def _punto(doc, detalle):
    """El punto 3D bajo el mouse: sobre el cuerpo que toca el rayo o, si no toca ninguno, a la última profundidad."""
    nota, (origen, direccion) = _de(doc), detalle["rayo"]
    toque = sdk.rayo_contra_cuerpos(doc, detalle["rayo"])
    if toque is not None:
        nota.hondo = toque["distancia"]
        return tuple(toque["punto"])
    return tuple(o + d * nota.hondo for o, d in zip(origen, direccion, strict=True))


def _ancho(nota):
    """Ancho de pantalla del trazo: el grosor elegido (1-40); el resaltador va 6 veces más ancho y semitransparente."""
    return min(nota.grosor * 6, 100) if nota.herramienta == "resaltador" else nota.grosor


def _hecho(nota, puntos, escala=1.0):
    """El trazo como dict guardable (JSON), ya simplificado; None si no llega a dibujo."""
    herramienta = nota.herramienta
    if herramienta in ("pincel", "resaltador"):
        puntos = sdk.simplificar_trazo(puntos, TOLERANCIA_PX * escala) if len(puntos) > 2 else puntos
        if len(puntos) < 2:
            return None
        hecho = {"tipo": herramienta, "puntos": [list(p) for p in puntos], "ancho": _ancho(nota),
                 "color": nota.color}
        if herramienta == "resaltador":
            hecho["alfa"] = 0.35
        return hecho
    if herramienta == "flecha" and len(puntos) > 1:
        return {"tipo": "flecha", "desde": list(puntos[0]), "hasta": list(puntos[-1]), "ancho": nota.grosor,
                "color": nota.color}
    if herramienta == "texto":
        return {"tipo": "texto", "punto": list(puntos[0]), "texto": nota.texto,
                "letra": max(8, min(96, nota.grosor * 7)), "color": nota.color}
    return None


def _a_dibujo(hecho):
    """El dibujo del SDK de un trazo guardado (o del que se está dibujando); KeyError si no sirve. Los rangos los
    exige `sdk_vista.validar` al cargar, no acá."""
    tipo = hecho.get("tipo")
    if tipo in ("pincel", "resaltador"):
        puntos = [tuple(p) for p in hecho["puntos"]]
        if len(puntos) < 2:
            return None
        return sdk.Polilinea(puntos, ancho=hecho["ancho"], alfa=hecho.get("alfa", 1.0), color=hecho["color"])
    if tipo == "flecha":
        return sdk.Vector(tuple(hecho["desde"]), tuple(hecho["hasta"]), ancho=hecho["ancho"], color=hecho["color"])
    if tipo == "texto":
        return sdk.Rotulo(tuple(hecho["punto"]), hecho["texto"], letra=hecho["letra"], fondo="ninguno",
                          color=hecho["color"])
    return None


def _pintar(doc, vivo=None):
    nota = _de(doc)
    plugin.mostrar(doc, "notas", tuple(d for d in (_a_dibujo(h) for h in nota.hechos) if d is not None),
                   fija=True)      # fija: sigue aunque cambie el diseño
    plugin.mostrar(doc, "vivo", (vivo,) if vivo else (), fija=True)


@plugin.accion("anotar", "Anotar", [
    ("herramienta", "Herramienta", "opciones", {"opciones": HERRAMIENTAS,
                                                 "ayuda": "Pincel y resaltador se dibujan arrastrando; la flecha, de un punto a otro; el texto se pone donde hacés clic."}),
    ("texto", "Texto", "texto", {"ayuda": "El texto de la herramienta Texto (hasta 60 letras)."}),
    ("color", "Color", "color", {"ayuda": "El color del trazo."}),
    ("grosor", "Grosor", "entero", {"minimo": 1, "maximo": 40,
                                    "ayuda": "Ancho del pincel, la flecha y el resaltador (x6); en el texto, el tamaño de la letra."}),
], icono="texto",
    ayuda="Elegí la herramienta, el color y el grosor; después se dibuja con el mouse sobre la vista. Los trazos quedan guardados en el archivo.",
    valores={"herramienta": "pincel", "texto": "Nota", "color": "#E53935", "grosor": 3})
def anotar(sesion, valores):
    """La tarjeta y el registro ya validaron los campos (opciones, color `#RRGGBB`, entero 1-40); acá solo se
    normaliza el texto (recorte y 60 letras, el tope del rótulo)."""
    nota = _de(sesion.doc)
    nota.herramienta = valores["herramienta"]
    nota.texto = str(valores["texto"]).strip()[:60] or "Nota"
    nota.color = valores["color"]
    nota.grosor = int(valores["grosor"])
    _pintar(sesion.doc)
    return {"tool": nota.herramienta, "notes": len(nota.hechos), "color": nota.color,
            "thickness": nota.grosor}


@plugin.accion("deshacer", "Deshacer trazo", ayuda="Quita el último trazo (y lo borra del archivo).")
def deshacer(sesion, valores):
    nota = _de(sesion.doc)
    quitado = nota.hechos[-1] if nota.hechos else None
    if quitado is not None:
        _guardar(sesion.doc, nota, nota.hechos[:-1])      # primero el archivo: si falla, la memoria sigue igual que él
        nota.hechos.pop()
        nota.puntos -= _puntos_de(quitado)
    _pintar(sesion.doc)
    return {"removed": 1 if quitado is not None else 0, "notes": len(nota.hechos)}


@plugin.accion("borrar", "Borrar anotaciones", ayuda="Quita todas las anotaciones y apaga la herramienta.")
def borrar(sesion, valores):
    nota = _de(sesion.doc)
    quitadas = len(nota.hechos)
    _guardar(sesion.doc, nota, [])
    nota.hechos, nota.puntos, nota.trazo, nota.herramienta = [], 0, [], None
    _pintar(sesion.doc)
    return {"removed": quitadas}


@plugin.evento("documento_abierto")
def al_abrir(doc, detalle):
    _pintar(doc)      # _de ya leyó los trazos guardados en el archivo


@plugin.evento("cambio_deshecho")
@plugin.evento("cambio_rehecho")
def al_deshacer(doc, detalle):
    # Ctrl+Z también deshace el guardado de un trazo: se relee el archivo y se repinta
    _cargar(doc, _de(doc), forzar=True)
    _pintar(doc)


@plugin.evento("puntero")
def al_puntero(doc, detalle):
    """True: el gesto es de la anotación y OmniCAD no orbita ni elige."""
    nota, tipo = _de(doc), detalle["tipo"]
    if tipo == "presionar":
        if not (nota.herramienta and "rayo" in detalle and detalle["boton"] == "izquierdo" and detalle["donde"] == "vista"):
            return False
        nota.trazo = [_punto(doc, detalle)]
        return True
    if not nota.trazo:
        return False
    if tipo == "arrastrar":
        if len(nota.trazo) > 9000:      # shortcut: simplificar_trazo topa en 10 000 puntos; se achica en marcha
            nota.trazo = sdk.simplificar_trazo(nota.trazo, TOLERANCIA_PX * detalle["mm_por_pixel"])
        nota.trazo.append(_punto(doc, detalle))
        hecho = _hecho(nota, nota.trazo, detalle["mm_por_pixel"])
        _pintar(doc, _a_dibujo(hecho) if hecho else None)
    elif tipo == "soltar":
        hecho = _hecho(nota, nota.trazo, detalle["mm_por_pixel"])
        nota.trazo = []
        puntos = _puntos_de(hecho) if hecho else 0
        guardado = (hecho is not None and len(nota.hechos) < TOPE_TRAZOS
                    and nota.puntos + puntos <= TOPE_PUNTOS_TOTAL
                    and len(json.dumps({"trazos": [*nota.hechos, hecho]})) <= TOPE_JSON)   # si no, guardar_datos falla
        if guardado:
            try:
                _guardar(doc, nota, [*nota.hechos, hecho])      # primero el archivo: si falla, la memoria no queda con un trazo que no se guardó
            except Exception:       # se anota en el log y se avisa en la vista
                _LOG.exception("Anotaciones: no se pudo guardar el trazo")
                _pintar(doc, sdk.Rotulo((12, 12), AVISO_FALLO, pantalla=True))      # y el trazo no queda dibujado como si estuviera
                return True
            nota.hechos.append(hecho)
            nota.puntos += puntos
        # al tope el trazo no entra: un renglón en la vista (queda hasta el próximo gesto) en vez de perderlo callado
        lleno = sdk.Rotulo((12, 12), AVISO_TOPE, pantalla=True) if hecho is not None and not guardado else None
        _pintar(doc, lleno)
    elif tipo == "cancelar":
        nota.trazo = []
        _pintar(doc)
    return True
