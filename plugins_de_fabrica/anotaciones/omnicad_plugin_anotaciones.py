"""Plugin de fábrica «Anotaciones»: pincel libre, resaltador, flecha y texto sobre la vista 3D (como el «3D Brush»
de Onshape), con color y grosor a elección, y tres modos de dibujo (P-580): libre (sobre el cuerpo bajo el mouse o a
la última profundidad), en un plano XY/XZ/YZ desplazado en mm (el rayo se cruza con ese plano) y en una cara (al
presionar se toma la cara que toca el rayo, con su `normal` del SDK 1.85, y todo el trazo se proyecta en el plano de
esa cara). Los trazos se guardan dentro del archivo del diseño con `plugin.datos` y vuelven al reabrirlo (SDK 1.81:
ejemplo 24_anotar, del que esto parte)."""
import json
import logging
import math
from dataclasses import dataclass, field
from weakref import WeakKeyDictionary

from omnicad import sdk, sdk_vista

_LOG = logging.getLogger(__name__)
plugin = sdk.Plugin(2, sdk_minimo="1.85", descripcion="Pincel, resaltador, flecha y texto sobre la vista.")
HERRAMIENTAS = {"pincel": "Pincel", "resaltador": "Resaltador", "flecha": "Flecha", "texto": "Texto"}
OPCIONES_HERRAMIENTA = {**HERRAMIENTAS, "ninguna": "Salir"}
EJES_PLANO = {"xy": 2, "xz": 1, "yz": 0}     # modo de plano -> índice de su eje normal (x=0, y=1, z=2)
MODOS = {"libre": "Libre", "cara": "En una cara", **{m: f"En el plano {m.upper()}" for m in EJES_PLANO}}
BOTONES_MODO = {"libre": "Libre", "cara": "Cara", **{m: m.upper() for m in EJES_PLANO}}
QUITAR = {"nada": "Nada", "deshacer": "Deshacer", "borrar": "Borrar"}
MUESTRAS = ["#E53935", "#FFD60A", "#30D158", "#0A84FF", "#FFFFFF"]
RECORDADOS = ("herramienta", "dibujar_en", "color", "grosor")     # la tarjeta vuelve a abrir como se dejó
LADO_VACIO = 50.0        # medio lado del plano dibujado cuando el diseño no tiene cuerpos
AVISO_CARA = "Apuntá a una cara"
AVISO_PLANO = "El plano no se ve desde acá: girá la vista"
TOLERANCIA_PX = 1.5
TOPE_TRAZOS = sdk_vista.TOPE_DIBUJOS      # la capa admite hasta 1000 dibujos por llamada a `mostrar`
TOPE_PUNTOS_TOTAL = sdk_vista.TOPE_PUNTOS - 5000     # la capa admite TOPE_PUNTOS por llamada; se deja margen
AVISO_TOPE = "Tope de anotaciones: borrá alguna"
AVISO_FALLO = "No se pudo guardar el trazo"
TOPE_JSON = 1 << 20      # caracteres de JSON que el archivo admite por plugin (`TOPE_DATOS_PLUGIN` del documento)


@dataclass
class _Nota:
    """Lo que el plugin recuerda por documento: la herramienta y el modo de dibujo elegidos y los trazos ya hechos
    (los dicts que van al archivo) con su total de puntos a la vista. `cargado`: los trazos ya se leyeron de
    `plugin.datos`. `cara`: (punto, normal) de la cara del trazo en curso en modo «cara»."""
    herramienta: str | None = None
    texto: str = "Nota"
    color: str = "#E53935"
    grosor: int = 3
    dibujar_en: str = "libre"
    desplazamiento: float = 0.0
    cara: tuple | None = None
    hechos: list = field(default_factory=list)
    trazo: list = field(default_factory=list)
    hondo: float = 200.0
    cargado: bool = False
    caja: tuple | None = None      # (mínimo, máximo) de las piezas, para dibujar el plano a su medida
    letra: int = 21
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


def _en_plano(origen, direccion, punto_plano, normal):
    """El punto 3D donde el rayo `origen + t·direccion` cruza el plano de `punto_plano` y `normal` (solo matemática);
    None si el rayo va paralelo al plano, el cruce queda detrás del origen o tan lejos que la vista no lo admite."""
    denominador = sum(d * n for d, n in zip(direccion, normal, strict=True))
    if abs(denominador) < 1e-12:
        return None
    t = sum((p - o) * n for p, o, n in zip(punto_plano, origen, normal, strict=True)) / denominador
    if t < 0 or not math.isfinite(t):
        return None
    punto = tuple(o + d * t for o, d in zip(origen, direccion, strict=True))
    return punto if max(map(abs, punto)) <= 1e6 else None      # 1e6 mm: el tope de coordenadas de `mostrar`


def _caja_de(estado):
    """(mínimo, máximo) de todos los cuerpos, o None sin piezas que medir."""
    cajas = []
    for cuerpo in estado.cuerpos.values():
        try:
            cajas.append(sdk.geo.caja_envolvente(cuerpo.forma))
        except Exception:      # una malla o una forma vacía no cuentan para el tamaño
            continue
    if not cajas:
        return None
    return (tuple(min(c[0][i] for c in cajas) for i in range(3)), tuple(max(c[1][i] for c in cajas) for i in range(3)))


def _plano(nota):
    """(punto, normal) del plano elegido: XY/XZ/YZ desplazado en mm a lo largo de su eje normal."""
    eje = EJES_PLANO[nota.dibujar_en]
    punto = [0.0, 0.0, 0.0]
    punto[eje] = float(nota.desplazamiento)
    normal = [0.0, 0.0, 0.0]
    normal[eje] = 1.0
    return tuple(punto), tuple(normal)


def _punto(doc, detalle):
    """El punto 3D bajo el mouse según el modo. En un plano o una cara, el cruce del rayo con ese plano (si no cruza, el
    último punto del trazo; None si el trazo todavía no empezó: nunca cae fuera del plano). Libre, sobre el cuerpo que
    toca el rayo o, si no toca ninguno, a la última profundidad."""
    nota, (origen, direccion) = _de(doc), detalle["rayo"]
    plano = _plano(nota) if nota.dibujar_en in EJES_PLANO else nota.cara if nota.dibujar_en == "cara" else None
    if plano is not None:
        punto = _en_plano(origen, direccion, plano[0], plano[1])
        return punto if punto is not None else nota.trazo[-1] if nota.trazo else None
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
                "letra": nota.letra, "color": nota.color}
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


def _dibujo_plano(nota):
    """El rectángulo del plano elegido, con borde y cruz (solo en un modo de plano con herramienta activa); () si no.
    Los vértices salen del mismo eje normal que usa `_plano`: centro desplazado ±LADO_PLANO sobre los otros dos ejes."""
    if nota.herramienta is None or nota.dibujar_en not in EJES_PLANO:
        return ()
    centro, _normal = _plano(nota)
    otros = [i for i in range(3) if i != EJES_PLANO[nota.dibujar_en]]
    lado, medio_caja = LADO_VACIO, (0.0, 0.0, 0.0)
    if nota.caja is not None:      # un poco más grande que la pieza y centrado en ella
        minimo, maximo = nota.caja
        lado = max(maximo[i] - minimo[i] for i in otros) * 0.75 + 5
        medio_caja = tuple((a + b) / 2 for a, b in zip(minimo, maximo, strict=True))
    vertices = []
    for sa, sb in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
        p = list(centro)
        p[otros[0]] = medio_caja[otros[0]] + sa * lado
        p[otros[1]] = medio_caja[otros[1]] + sb * lado
        vertices.append(tuple(p))
    medio = [tuple((a + b) / 2 for a, b in zip(vertices[i], vertices[(i + 1) % 4], strict=True)) for i in range(4)]
    return (sdk.Relleno(tuple(vertices), alfa=0.25, color="guia"),
            sdk.Polilinea([*vertices, vertices[0]], ancho=2, color="guia"),
            sdk.Polilinea([medio[0], medio[2]], ancho=1, color="guia"),
            sdk.Polilinea([medio[1], medio[3]], ancho=1, color="guia"))


def _rotulo_modo(nota):
    """El rótulo de 1 renglón con el modo activo (ej.: «Anotando: Pincel · En el plano XY»); None sin herramienta."""
    if nota.herramienta is None:
        return None
    return f"Anotando: {HERRAMIENTAS[nota.herramienta]} · {MODOS[nota.dibujar_en]}"


def _pintar(doc, vivo=None):
    nota = _de(doc)
    plugin.mostrar(doc, "notas", tuple(d for d in (_a_dibujo(h) for h in nota.hechos) if d is not None),
                   fija=True)      # fija: sigue aunque cambie el diseño
    plugin.mostrar(doc, "vivo", (vivo,) if vivo else (), fija=True)
    plano = _dibujo_plano(nota)            # las cuatro capas se re-mandan siempre: recordar qué se mandó dejaría
    plugin.mostrar(doc, "plano", plano, fija=True)      # el plano y el rótulo viejos si el
    modo = _rotulo_modo(nota)              # anfitrión quita las capas por fuera («Quitar dibujos»)
    plugin.mostrar(doc, "modo", (sdk.Rotulo((12, -28), modo, pantalla=True),) if modo else (), fija=True)


def _quitar_ultimo(doc, nota):
    """Quita el último trazo (primero el archivo: si falla, la memoria sigue igual que él). Devuelve 1 o 0."""
    if not nota.hechos:
        return 0
    quitado = nota.hechos[-1]
    _guardar(doc, nota, nota.hechos[:-1])
    nota.hechos.pop()
    nota.puntos -= _puntos_de(quitado)
    return 1


def _borrar_todos(doc, nota):
    """Borra todos los trazos (primero el archivo). Devuelve cuántos eran."""
    quitadas = len(nota.hechos)
    _guardar(doc, nota, [])
    nota.hechos, nota.puntos, nota.trazo, nota.cara = [], 0, [], None
    return quitadas


for _clave, _etiqueta, _defecto, _tipo, _opciones in (
        ("herramienta", "Herramienta", "pincel", "lista", list(OPCIONES_HERRAMIENTA)),
        ("dibujar_en", "Dibujar en", "libre", "lista", list(MODOS)),
        ("color", "Color", "#E53935", None, None),
        ("grosor", "Grosor", 3, None, None)):
    plugin.preferencia(_clave, _etiqueta, _defecto, tipo=_tipo, opciones=_opciones,
                       ayuda="Lo último que elegiste en «Anotar».")


def _previa(valores, estado):
    """Con la tarjeta abierta se ve el plano elegido (antes de aceptar)."""
    nota = _Nota(herramienta="pincel", dibujar_en=valores["dibujar_en"],
                 desplazamiento=float(valores["desplazamiento"]), caja=_caja_de(estado))
    return list(_dibujo_plano(nota))


# un solo botón en la cinta; 5 campos a la vista (Texto y Desplazamiento aparecen cuando hacen falta)
@plugin.accion("anotar", "Anotar", [
    ("herramienta", "Herramienta", "opciones", {"opciones": OPCIONES_HERRAMIENTA, "por_fila": 3, "etiqueta_arriba": True, "inicial_de": "herramienta",
        "ayuda": "Pincel y resaltador se dibujan arrastrando; la flecha, de un punto a otro; el texto, con un clic."}),
    ("dibujar_en", "Dibujar en", "opciones", {"opciones": BOTONES_MODO, "por_fila": 5, "etiqueta_arriba": True, "inicial_de": "dibujar_en",
        "ayuda": "Libre: sobre la pieza bajo el mouse. En una cara: en el plano de la cara que tocás (si es curva, "
                 "el plano que la roza en ese punto). En un plano: en el plano que se ve en la vista."}),
    ("texto", "Texto", "texto", {"visible_si": {"herramienta": "texto"}, "a_la_vista": True,
        "ayuda": "Lo que se escribe al hacer clic (hasta 60 letras)."}),
    ("color", "Color", "color", {"ayuda": "El color del trazo.", "muestras": MUESTRAS, "inicial_de": "color"}),
    ("grosor", "Grosor", "entero", {"minimo": 1, "maximo": 40, "inicial_de": "grosor",
        "visible_si": {"herramienta": ["pincel", "resaltador", "flecha", "ninguna"]},
        "ayuda": "Ancho del pincel, la flecha y el resaltador (x6)."}),
    ("quitar", "Quitar trazos", "opciones", {"opciones": QUITAR, "por_fila": 3,
        "ayuda": "Al aceptar: quita el último trazo o borra todos."}),
    ("desplazamiento", "Separación (mm)", "entero", {"minimo": -1000000, "maximo": 1000000,
        "visible_si": {"dibujar_en": list(EJES_PLANO)},
        "ayuda": "Cuánto se corre el plano a lo largo de su eje normal (0 = el plano del origen)."}),
    ("letra", "Tamaño de letra", "entero", {"minimo": 8, "maximo": 96, "visible_si": {"herramienta": "texto"},
        "ayuda": "Alto de la letra en píxeles de la herramienta Texto."}),
], icono="texto", vista=_previa,
    ayuda="Elegí la herramienta, dónde dibujar, el color y el grosor; después se dibuja con el mouse sobre la vista. "
          "Los trazos quedan guardados en el archivo.",
    valores={"herramienta": "pincel", "dibujar_en": "libre", "texto": "Nota", "color": "#E53935", "grosor": 3,
             "desplazamiento": 0, "quitar": "nada", "letra": 21})
def anotar(sesion, valores):
    """La tarjeta y el registro ya validaron los campos y completan los que no se ven con su valor de fábrica; acá
    solo se normaliza el texto y se aplica «Quitar trazos» (primero el archivo)."""
    nota = _de(sesion.doc)
    quitados = 0
    if valores["quitar"] == "deshacer":
        quitados = _quitar_ultimo(sesion.doc, nota)
    elif valores["quitar"] == "borrar":
        quitados = _borrar_todos(sesion.doc, nota)
    nota.herramienta = None if valores["herramienta"] == "ninguna" else valores["herramienta"]
    nota.texto = str(valores["texto"]).strip()[:60] or "Nota"
    nota.color = valores["color"]
    nota.grosor = int(valores["grosor"])
    nota.letra = int(valores["letra"])
    nota.caja = _caja_de(sesion.doc.estado_final)
    nota.dibujar_en = valores["dibujar_en"]
    nota.desplazamiento = float(valores["desplazamiento"])
    nota.trazo, nota.cara = [], None
    try:
        plugin.guardar_preferencias({k: valores[k] for k in RECORDADOS      # ni «Salir» ni el grosor que no se vio
                                     if not (k == "herramienta" and valores[k] == "ninguna")
                                     and not (k == "grosor" and valores["herramienta"] == "texto")})
    except Exception:      # archivo de preferencias ilegible o lleno: se anota igual, solo no se recuerda
        _LOG.exception("Anotaciones: no se pudo recordar lo elegido")
    _pintar(sesion.doc)
    return {"tool": nota.herramienta, "notes": len(nota.hechos), "color": nota.color, "thickness": nota.grosor,
            "mode": nota.dibujar_en, "offset_mm": nota.desplazamiento, "removed": quitados}


@plugin.evento("documento_abierto")
def al_abrir(doc, detalle):
    _pintar(doc)      # _de ya leyó los trazos guardados en el archivo


@plugin.evento("tarjeta_abierta")
def al_abrir_tarjeta(doc, detalle):
    if detalle.get("comando") == "plugin_anotaciones__anotar":
        plugin.mostrar(doc, "plano", (), fija=True)      # queda solo la previa del plano que se está eligiendo


@plugin.evento("tarjeta_cancelada")
def al_cancelar_tarjeta(doc, detalle):
    if detalle.get("comando") == "plugin_anotaciones__anotar":
        _pintar(doc)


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
        nota.cara = None
        if nota.dibujar_en == "cara":
            toque = sdk.rayo_contra_cuerpos(doc, detalle["rayo"])
            if toque is None or not toque.get("normal"):
                _pintar(doc, sdk.Rotulo((12, -52), AVISO_CARA, pantalla=True))
                return True
            nota.cara = (tuple(toque["punto"]), tuple(toque["normal"]))
            nota.trazo = [tuple(toque["punto"])]
            return True
        nota.trazo = []
        punto = _punto(doc, detalle)
        if punto is None:
            _pintar(doc, sdk.Rotulo((12, -52), AVISO_PLANO, pantalla=True))
        else:
            nota.trazo = [punto]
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
        nota.trazo, nota.cara = [], None
        puntos = _puntos_de(hecho) if hecho else 0
        guardado = (hecho is not None and len(nota.hechos) < TOPE_TRAZOS
                    and nota.puntos + puntos <= TOPE_PUNTOS_TOTAL
                    and len(json.dumps({"trazos": [*nota.hechos, hecho]})) <= TOPE_JSON)   # si no, guardar_datos falla
        if guardado:
            try:
                _guardar(doc, nota, [*nota.hechos, hecho])      # primero el archivo: si falla, la memoria no queda con un trazo que no se guardó
            except Exception:       # se anota en el log y se avisa en la vista
                _LOG.exception("Anotaciones: no se pudo guardar el trazo")
                # el primer fallo del plugin aislado tarda cerca de 1 s: el aviso llega con la respuesta tardía
                _pintar(doc, sdk.Rotulo((12, -52), AVISO_FALLO, pantalla=True))
                return True
            nota.hechos.append(hecho)
            nota.puntos += puntos
        # al tope el trazo no entra: un renglón en la vista (queda hasta el próximo gesto) en vez de perderlo callado
        lleno = sdk.Rotulo((12, -52), AVISO_TOPE, pantalla=True) if hecho is not None and not guardado else None
        _pintar(doc, lleno)
    elif tipo == "cancelar":
        nota.trazo, nota.cara = [], None
        _pintar(doc)
    return True
