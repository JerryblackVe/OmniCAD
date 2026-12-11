"""SDK 1.14 · Lo que un plugin pone en la vista, como datos y sin Qt: dibujos encima del modelo y controles flotantes.

Un dibujo no es geometría: no se guarda, no se elige y no cuenta como paso. Coordenadas del modelo en mm. La ventana
los pinta con `Visor3D.set_capa` (ui/vista_plugins.py); sin ventana quedan igual en el documento y los lista
`get_plugin_overlays`."""
import math
from dataclasses import asdict, dataclass, field

COLORES = ("acento", "ok", "aviso", "error", "guia")     # tokens del tema, nunca códigos
TOPE_DIBUJOS = 200
TOPE_PUNTOS = 20000
TOPE_CONTROLES = 8
OYENTES = []          # `funcion(doc)` cuando cambian las capas de un documento (la ventana)


@dataclass(frozen=True)
class Dibujo:
    color: str = field(default="acento", kw_only=True)

    def a_dict(self):
        return {"tipo": type(self).__name__, **asdict(self)}


@dataclass(frozen=True)
class Polilinea(Dibujo):
    puntos: tuple
    cerrada: bool = False
    discontinua: bool = False
    ancho: float = 2.0


@dataclass(frozen=True)
class Marcas(Dibujo):
    """Puntos."""
    puntos: tuple
    tamano: float = 6.0


@dataclass(frozen=True)
class Relleno(Dibujo):
    """Polígono convexo semitransparente (un plano, una huella)."""
    vertices: tuple
    alfa: float = 0.25


@dataclass(frozen=True)
class Circunferencia(Dibujo):
    centro: tuple
    radio: float
    normal: tuple = (0.0, 0.0, 1.0)
    ancho: float = 2.0


@dataclass(frozen=True)
class Vector(Dibujo):
    """Flecha de `desde` a `hasta` (solo se ve: la que se arrastra es el asa `sdk.Flecha`)."""
    desde: tuple
    hasta: tuple
    ancho: float = 2.0


@dataclass(frozen=True)
class Medida(Dibujo):
    """Cota entre dos puntos; sin `texto`, escribe la distancia en mm."""
    desde: tuple
    hasta: tuple
    texto: str | None = None


@dataclass(frozen=True)
class Rotulo(Dibujo):
    punto: tuple
    texto: str


# ---------------------------------------------------------------- controles flotantes
@dataclass(frozen=True)
class EnVista:
    """Extra de un campo, {"visor": sdk.EnVista(ancla)}: el campo también se ve flotando en la vista, con el mismo
    valor que en la tarjeta (casilla → casilla, opciones → lista, número con «minimo» y «maximo» →
    deslizador, calculado → rótulo). `ancla`: la clave de un campo de selección (el centro de lo elegido) o un punto
    (x, y, z) en mm."""
    ancla: str | tuple


@dataclass(frozen=True)
class BotonVista:
    """Botón flotante: al apretarlo escribe `poner` = {clave de campo: valor} en la tarjeta (restablecer, un tamaño
    normalizado…)."""
    ancla: str | tuple
    texto: str
    poner: dict


def controles_de(campos):
    """(clave, etiqueta, tipo, extras, control) por cada `EnVista` o `BotonVista` de una tarjeta, en su orden."""
    for campo in campos:
        extras = campo[3] if len(campo) == 4 else {}
        visor = extras.get("visor", ())
        for control in visor if isinstance(visor, (tuple, list)) else (visor,):
            yield campo[0], campo[1], campo[2], extras, control


def validar_controles(donde, campos, tipos_seleccion):
    """Los «visor» de una tarjeta; `tipos_seleccion`: la de sdk.py (dice qué campo es de selección)."""
    tipos = {c[0]: c[2] for c in campos}
    controles = list(controles_de(campos))
    if len(controles) > TOPE_CONTROLES:
        raise ValueError(f"{donde}: hasta {TOPE_CONTROLES} controles en la vista")
    for clave, _etiqueta, tipo, _extras, control in controles:
        aca = f"{donde}, campo «{clave}»"
        if isinstance(control, EnVista):
            if tipo in ("archivo", "color") or tipos_seleccion(tipo):
                raise ValueError(f"{aca}: un campo «{tipo}» no se puede poner en la vista")
        elif isinstance(control, BotonVista):
            if not isinstance(control.texto, str) or not control.texto.strip() or len(control.texto) > 30:
                raise ValueError(f"{aca}: el botón pide un texto de hasta 30 letras")
            if not isinstance(control.poner, dict) or not control.poner or any(
                    k not in tipos or tipos[k] == "calculado" or tipos_seleccion(tipos[k]) for k in control.poner):
                raise ValueError(f"{aca}: «poner» es {{campo de la tarjeta que no sea de selección: valor}}")
        else:
            raise ValueError(f"{aca}: «visor» es sdk.EnVista o sdk.BotonVista")
        if isinstance(control.ancla, str):
            if control.ancla not in tipos or not tipos_seleccion(tipos[control.ancla]):
                raise ValueError(f"{aca}: el ancla {control.ancla!r} no es un campo de selección de la tarjeta")
        else:
            _punto(control.ancla)


def _punto(p):
    try:
        x, y, z = (float(c) for c in p)
    except (TypeError, ValueError) as e:
        raise ValueError(f"Un punto es (x, y, z) en mm: {p!r}") from e
    if not all(math.isfinite(c) and abs(c) <= 1e6 for c in (x, y, z)):
        raise ValueError(f"Punto fuera de rango: {p!r}")
    return x, y, z


def _puntos(lista, minimo):
    if iter(lista) is lista:                    # un generador se gasta al comprobarlo y no queda qué pintar
        raise ValueError("Los puntos van en una lista o una tupla")
    puntos = [_punto(p) for p in lista]
    if len(puntos) < minimo:
        raise ValueError(f"Faltan puntos: hacen falta al menos {minimo}")
    return puntos


def validar(dibujos):
    """La tupla de dibujos comprobada; ValueError si algo no se puede pintar."""
    if dibujos is None:
        return ()
    dibujos = tuple(dibujos)
    if len(dibujos) > TOPE_DIBUJOS:
        raise ValueError(f"Demasiados dibujos: hasta {TOPE_DIBUJOS}")
    total = 0
    for d in dibujos:
        if not isinstance(d, Dibujo) or type(d) is Dibujo:
            raise ValueError(f"No es un dibujo del SDK: {d!r}")
        if d.color not in COLORES:
            raise ValueError(f"Color desconocido {d.color!r}; colores: {', '.join(COLORES)}")
        for campo in ("ancho", "tamano", "alfa"):
            x = getattr(d, campo, 1)
            if not isinstance(x, (int, float)) or not 0 < x <= 100:
                raise ValueError(f"«{campo}» es un número mayor que 0, hasta 100: {x!r}")
        if isinstance(d, Rotulo) and not isinstance(d.texto, str):
            raise ValueError("sdk.Rotulo pide un texto")
        if isinstance(d, (Polilinea, Marcas)):
            total += len(_puntos(d.puntos, 1 if isinstance(d, Marcas) else 2))
        elif isinstance(d, Relleno):
            total += len(_puntos(d.vertices, 3))
        elif isinstance(d, (Vector, Medida)):
            total += len(_puntos((d.desde, d.hasta), 2))
        elif isinstance(d, Circunferencia):
            _punto(d.centro)
            if math.hypot(*_punto(d.normal)) < 1e-9 or not 0 < d.radio <= 1e6:
                raise ValueError("La circunferencia pide radio positivo y normal no nula")
            total += 64
        else:
            _punto(d.punto)
        texto = getattr(d, "texto", None)
        if texto is not None and (not isinstance(texto, str) or len(texto) > 60):
            raise ValueError("El texto de un dibujo es de hasta 60 letras")
    if total > TOPE_PUNTOS:
        raise ValueError(f"Demasiados puntos: hasta {TOPE_PUNTOS}")
    return dibujos


def _resta(a, b):
    return tuple(x - y for x, y in zip(a, b, strict=True))


def _suma(a, b, k=1.0):
    return tuple(x + k * y for x, y in zip(a, b, strict=True))


def _unitario(v):
    largo = math.hypot(*v)
    return tuple(c / largo for c in v) if largo > 1e-12 else (0.0, 0.0, 0.0)


def _cruz(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _perpendiculares(eje):
    n = _unitario(eje)
    u = _unitario(_cruz(n, (1.0, 0.0, 0.0) if abs(n[0]) < 0.9 else (0.0, 1.0, 0.0)))
    return u, _cruz(n, u)


def _segmentos(puntos, cerrada=False, discontinua=False):
    pares = list(zip(puntos, puntos[1:] + puntos[:1] if cerrada else puntos[1:], strict=False))
    if discontinua:     # tres trazos por tramo
        pares = [(_suma(a, _resta(b, a), i / 5), _suma(a, _resta(b, a), (i + 1) / 5)) for a, b in pares for i in (0, 2, 4)]
    return [p for par in pares for p in par]


def _flecha(desde, hasta):
    v = _resta(hasta, desde)
    largo = math.hypot(*v)
    u, _v = _perpendiculares(v)
    base = _suma(hasta, _unitario(v), -0.12 * largo)
    return [desde, hasta, hasta, _suma(base, u, 0.05 * largo), hasta, _suma(base, u, -0.05 * largo)]


def primitivas(dibujos):
    """(capas, rótulos) de `validar(dibujos)`: capas = ("lineas" | "puntos" | "tris", puntos, color, ancho/tamaño/alfa);
    rótulos = (punto, texto)."""
    capas, rotulos = [], []
    for d in validar(dibujos):
        if isinstance(d, Polilinea):
            capas.append(("lineas", _segmentos(_puntos(d.puntos, 2), d.cerrada, d.discontinua), d.color, d.ancho))
        elif isinstance(d, Marcas):
            capas.append(("puntos", _puntos(d.puntos, 1), d.color, d.tamano))
        elif isinstance(d, Relleno):
            v = _puntos(d.vertices, 3)
            capas.append(("tris", [p for i in range(1, len(v) - 1) for p in (v[0], v[i], v[i + 1])], d.color, d.alfa))
        elif isinstance(d, Circunferencia):
            centro, (u, v) = _punto(d.centro), _perpendiculares(_punto(d.normal))
            aro = [_suma(_suma(centro, u, d.radio * math.cos(t)), v, d.radio * math.sin(t))
                   for t in (2 * math.pi * i / 64 for i in range(64))]
            capas.append(("lineas", _segmentos(aro, cerrada=True), d.color, d.ancho))
        elif isinstance(d, Vector):
            capas.append(("lineas", _flecha(_punto(d.desde), _punto(d.hasta)), d.color, d.ancho))
        elif isinstance(d, Medida):
            a, b = _punto(d.desde), _punto(d.hasta)
            capas.append(("lineas", [a, b], d.color, 1.4))
            capas.append(("puntos", [a, b], d.color, 5.0))
            rotulos.append((_suma(a, _resta(b, a), 0.5), d.texto or f"{math.dist(a, b):.2f} mm"))
        else:
            rotulos.append((_punto(d.punto), d.texto))
    return capas, rotulos


def poner_capa(doc, nombre, dibujos):
    """Deja (o quita, con una lista vacía) la capa `nombre` en `doc` y avisa a la ventana. No se guarda en el archivo."""
    dibujos = validar(dibujos)
    actuales = doc.__dict__.setdefault("capas_plugin", {})
    if dibujos:
        actuales[nombre] = dibujos
    elif actuales.pop(nombre, None) is None:
        return
    for oyente in list(OYENTES):
        oyente(doc)


def capas(doc):
    return dict(getattr(doc, "capas_plugin", {}))


def quitar_capas(doc, prefijo=""):
    """Quita las capas cuyo nombre empieza con `prefijo` (todas sin él). Devuelve cuántas quitó."""
    nombres = [n for n in capas(doc) if n.startswith(prefijo)]
    for nombre in nombres:
        poner_capa(doc, nombre, ())
    return len(nombres)
