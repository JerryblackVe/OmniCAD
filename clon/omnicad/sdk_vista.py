"""SDK 1.14 · Lo que un plugin pone en la vista, como datos y sin Qt: dibujos encima del modelo y controles flotantes.

Un dibujo no es geometría: no se guarda, no se elige y no cuenta como paso. Coordenadas del modelo en mm; desde SDK 1.24
también del plano (`en_plano`) o de la pantalla (`pantalla=True`: píxeles del visor, y negativos contando desde la
derecha o desde abajo; el texto arranca en su punto, y con negativos termina ahí). La ventana los pinta (ui/vista_plugins.py); sin ventana quedan igual en el documento y los lista
`get_plugin_overlays`."""
import math
from dataclasses import asdict, dataclass, field, fields, replace

import numpy as np

COLORES = ("acento", "ok", "aviso", "error", "guia")     # tokens del tema, nunca códigos
TOPE_DIBUJOS = 1000
TOPE_PUNTOS = 20000
TOPE_CONTROLES = 16
TOPE_BOTONES_DINAMICOS = 200   # SDK 1.77: los `BotonVista` que devuelve la `vista` de un comando (uno por copia, por ejemplo)
TOPE_VERTICES = 300000     # de fantasmas y siluetas juntos (100 000 triángulos)
TOPE_TRIANGULOS_CAMPO = 300000    # SDK 1.79: los de una malla de campo (`MallaDeCampo`), todas las de una lista juntas
OYENTES = []          # `funcion(doc)` cuando cambian las capas de un documento (la ventana)


@dataclass(frozen=True)
class Dibujo:
    color: str = field(default="acento", kw_only=True)
    pantalla: bool = field(default=False, kw_only=True)     # SDK 1.24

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


@dataclass(frozen=True, eq=False)
class _DeTriangulos(Dibujo):
    triangulos: object

    def a_dict(self):       # la malla no viaja a los agentes: cuántos triángulos y sus ajustes
        otros = {f.name: getattr(self, f.name) for f in fields(self) if f.name != "triangulos"}
        return {"tipo": type(self).__name__, "triangulos": len(self.triangulos) // 3, **otros}


@dataclass(frozen=True, eq=False)
class Fantasma(_DeTriangulos):
    """SDK 1.24 · Un cuerpo translúcido que no está en el diseño. `triangulos`: 3 puntos por triángulo
    (`sdk.fantasma(forma)` los saca de una forma)."""
    alfa: float = 0.2


@dataclass(frozen=True, eq=False)
class Silueta(_DeTriangulos):
    """SDK 1.24 · El borde de una forma visto desde la cámara, con sus aristas vivas (`sdk.silueta(forma)`)."""
    ancho: float = 2.0


@dataclass(frozen=True, eq=False)
class MallaDeCampo(Dibujo):
    """SDK 1.79 · Una malla de triángulos pintada con un campo escalar (tensiones, temperaturas…): cada vértice lleva su
    valor y el color pasa continuo de azul (`minimo`) a rojo (`maximo`) por dentro de cada triángulo. `vertices`: N
    puntos (x, y, z) en mm; `triangulos`: M tríos de índices a `vertices`; `campo`: N números. Sin `minimo` y `maximo`
    usa el menor y el mayor del campo. Con `titulo` y `unidad` la vista muestra una leyenda de un renglón. Si el campo
    es constante, toda la malla queda en el color del medio."""
    vertices: object
    triangulos: object
    campo: object
    minimo: float | None = None
    maximo: float | None = None
    titulo: str = ""
    unidad: str = ""
    alfa: float = 1.0

    def a_dict(self):       # la malla no viaja a los agentes: sus cantidades, su rango y su leyenda
        minimo, maximo = rango_de_campo(self)
        return {"tipo": "MallaDeCampo", "vertices": len(self.vertices), "triangulos": len(self.triangulos),
                "minimo": minimo, "maximo": maximo, "titulo": self.titulo, "unidad": self.unidad, "alfa": self.alfa}


def _malla_de_campo(d):
    """(vértices N×3, índices M×3, campo N) de una `MallaDeCampo`, comprobados; ValueError con el motivo si no valen."""
    try:
        v = np.asarray(d.vertices, float)
        t = np.asarray(d.triangulos)
        c = np.asarray(d.campo, float)
    except (TypeError, ValueError) as e:
        raise ValueError("MallaDeCampo: «vertices», «triangulos» y «campo» son listas de números") from e
    if v.ndim != 2 or v.shape[1] != 3 or not len(v):
        raise ValueError("MallaDeCampo: «vertices» son puntos (x, y, z)")
    if t.ndim != 2 or t.shape[1] != 3 or not len(t):
        raise ValueError("MallaDeCampo: la malla no tiene triángulos («triangulos» son tríos de índices)")
    if t.dtype.kind not in "iu":
        raise ValueError("MallaDeCampo: «triangulos» son índices enteros a «vertices»")
    if len(t) > TOPE_TRIANGULOS_CAMPO:
        raise ValueError(f"MallaDeCampo: hasta {TOPE_TRIANGULOS_CAMPO} triángulos")
    if len(v) > 3 * TOPE_TRIANGULOS_CAMPO:       # B-1312: una malla de N triángulos usa a lo sumo 3N vértices; más son vértices sueltos
        raise ValueError(f"MallaDeCampo: hasta {3 * TOPE_TRIANGULOS_CAMPO} vértices")
    if t.min() < 0 or t.max() >= len(v):
        raise ValueError(f"MallaDeCampo: un triángulo apunta a un vértice que no existe (hay {len(v)})")
    if c.shape != (len(v),):
        raise ValueError(f"MallaDeCampo: el campo trae {c.size} valores y la malla {len(v)} vértices: uno por vértice")
    if not np.isfinite(v).all() or np.abs(v).max() > 1e6:
        raise ValueError("MallaDeCampo: punto fuera de rango en «vertices»")
    if not np.isfinite(c).all():
        raise ValueError("MallaDeCampo: el campo tiene valores que no son números (NaN o infinito)")
    return v, t, c


def rango_de_campo(d):
    """(mínimo, máximo) con que se pinta una `MallaDeCampo`: los suyos, o el menor y el mayor del campo."""
    c = _malla_de_campo(d)[2]
    minimo = float(c.min()) if d.minimo is None else float(d.minimo)
    maximo = float(c.max()) if d.maximo is None else float(d.maximo)
    if minimo > maximo:
        raise ValueError(f"MallaDeCampo: el mínimo ({minimo:g}) pasa al máximo ({maximo:g})")
    return minimo, maximo


def colores_de_campo(campo, minimo, maximo):
    """RGB (N×3, 0..1) de cada valor del `campo` en la rampa azul → rojo; fuera del rango se queda en el extremo, y con
    `minimo` = `maximo` todo va al color del medio."""
    from .ui import temas
    campo = np.asarray(campo, float)
    t = np.full(campo.shape, 0.5) if maximo <= minimo else np.clip((campo - minimo) / (maximo - minimo), 0.0, 1.0)
    topes = [p for p, _c in temas.RAMPA_CAMPO]
    rgb = np.array([temas.rgb_f(c) for _p, c in temas.RAMPA_CAMPO])
    return np.stack([np.interp(t, topes, rgb[:, i]) for i in range(3)], axis=-1)


def fantasma(forma, deflexion=0.2, **kw):
    """`Fantasma` de una forma de la geometría (la que devuelve `sdk.geo.extruir`, el cuerpo de un estado…)."""
    from .nucleo import geometria as geo
    return Fantasma(geo.teselar(forma, deflexion)[0], **kw)


def silueta(forma, deflexion=0.2, **kw):
    """`Silueta` de una forma de la geometría."""
    from .nucleo import geometria as geo
    return Silueta(geo.teselar(forma, deflexion)[0], **kw)


def en_plano(plano, *dibujos):
    """SDK 1.24 · Los `dibujos`, escritos con puntos (x, y), puestos sobre `plano`: "XY", "XZ", "YZ" o un plano de la
    geometría (el de `sdk.como_plano` o el de una cara)."""
    from .nucleo import geometria as geo
    if isinstance(plano, str):
        plano = geo.Plano(plano)

    def en_3d(p):
        x, y = _punto2(p)
        return tuple(float(c) for c in plano.a_3d(x, y))

    salida = []
    for d in dibujos:
        cambios = {}
        for nombre in ("puntos", "vertices"):
            if hasattr(d, nombre):
                cambios[nombre] = tuple(en_3d(p) for p in getattr(d, nombre))
        for nombre in ("desde", "hasta", "punto", "centro"):
            if hasattr(d, nombre):
                cambios[nombre] = en_3d(getattr(d, nombre))
        if isinstance(d, Circunferencia):
            cambios["normal"] = tuple(float(c) for c in plano.normal)
        if not cambios:
            raise ValueError(f"sdk.en_plano no admite {type(d).__name__}")
        salida.append(replace(d, **cambios))
    return salida


# ---------------------------------------------------------------- controles flotantes
@dataclass(frozen=True)
class EnVista:
    """Extra de un campo, {"visor": sdk.EnVista(ancla)}: el campo también se ve flotando en la vista, con el mismo
    valor que en la tarjeta (casilla → casilla, opciones → lista, número con «minimo» y «maximo» →
    deslizador, calculado → rótulo). `ancla`: la clave de un campo de selección (el centro de lo elegido) o un punto
    (x, y, z) en mm. `grupo` (SDK 1.24): los controles con el mismo nombre de grupo van juntos en un panel con ese
    título, donde está el ancla del primero. `desplazamiento` (SDK 1.64): cuántos píxeles de pantalla corre la
    caja desde el ancla (por defecto `(16, 16)`; más grande la aleja del objeto para que no lo tape).
    `maximo` (SDK 1.65): tope del deslizador flotante cuando el campo admite más (el valor grande se escribe
    en la tarjeta; el deslizador solo llega hasta ahí)."""
    ancla: str | tuple
    grupo: str | None = None
    desplazamiento: tuple = (16, 16)
    maximo: float | None = None


@dataclass(frozen=True)
class BotonVista:
    """Botón flotante: al apretarlo escribe `poner` = {clave de campo: valor} en la tarjeta (restablecer, un tamaño
    normalizado…). `grupo` y `desplazamiento`: como en `EnVista`."""
    ancla: str | tuple
    texto: str
    poner: dict
    grupo: str | None = None
    desplazamiento: tuple = (16, 16)


@dataclass(frozen=True)
class MiniaturaVista:
    """Control flotante (SDK 1.29): una imagen chica, p. ej. cómo queda lo elegido. `imagen(valores, estado)` da la ruta
    de un PNG/JPG o los bytes de uno (None: no se muestra). `lado`: píxeles del lado mayor, de 24 a 160."""
    ancla: str | tuple
    imagen: object
    lado: int = 64
    grupo: str | None = None
    desplazamiento: tuple = (16, 16)


@dataclass(frozen=True)
class ProgresoVista:
    """Control flotante (SDK 1.29): una barra de avance. `avance(valores, estado)` da la fracción 0..1 (None: la barra
    «ocupada», sin porcentaje). Se relee mientras la tarjeta está abierta, así que sirve para el avance de una tarea.
    `texto`: rótulo fijo a su lado."""
    ancla: str | tuple
    avance: object
    texto: str = ""
    grupo: str | None = None
    desplazamiento: tuple = (16, 16)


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
        elif isinstance(control, MiniaturaVista):
            if not callable(control.imagen):
                raise ValueError(f"{aca}: la miniatura pide «imagen», una función (valores, estado)")
            if not isinstance(control.lado, int) or isinstance(control.lado, bool) or not 24 <= control.lado <= 160:
                raise ValueError(f"{aca}: el «lado» de la miniatura va de 24 a 160 píxeles")
        elif isinstance(control, ProgresoVista):
            if not callable(control.avance):
                raise ValueError(f"{aca}: la barra pide «avance», una función (valores, estado)")
            if not isinstance(control.texto, str) or len(control.texto) > 30:
                raise ValueError(f"{aca}: el «texto» de la barra es de hasta 30 letras")
        else:
            raise ValueError(f"{aca}: «visor» es sdk.EnVista, sdk.BotonVista, sdk.MiniaturaVista o sdk.ProgresoVista")
        grupo = control.grupo
        if grupo is not None and (not isinstance(grupo, str) or not grupo.strip() or len(grupo) > 30):
            raise ValueError(f"{aca}: «grupo» es un nombre de hasta 30 letras")
        try:
            _dx, _dy = (float(c) for c in control.desplazamiento)
            if not all(math.isfinite(c) and abs(c) <= 2000 for c in (_dx, _dy)):
                raise ValueError
        except (TypeError, ValueError):
            raise ValueError(f"{aca}: «desplazamiento» es (dx, dy) en píxeles de pantalla") from None
        if isinstance(control, EnVista) and control.maximo is not None:
            _min = _extras.get("minimo", 0)
            if isinstance(control.maximo, bool) or not isinstance(control.maximo, (int, float)) \
                    or not math.isfinite(control.maximo) or control.maximo < _min:
                raise ValueError(f"{aca}: «maximo» del deslizador es un número mayor o igual que el mínimo del campo")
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


def _punto2(p):
    """(x, y): del plano o de la pantalla."""
    try:
        x, y = (float(c) for c in p)
    except (TypeError, ValueError) as e:
        raise ValueError(f"Un punto de pantalla o de plano es (x, y): {p!r}") from e
    if not all(math.isfinite(c) and abs(c) <= 1e6 for c in (x, y)):
        raise ValueError(f"Punto fuera de rango: {p!r}")
    return x, y


def _en_pantalla(p):
    return (*_punto2(p), 0.0)


def _puntos(lista, minimo, uno=_punto):
    if iter(lista) is lista:                    # un generador se gasta al comprobarlo y no queda qué pintar
        raise ValueError("Los puntos van en una lista o una tupla")
    puntos = [uno(p) for p in lista]
    if len(puntos) < minimo:
        raise ValueError(f"Faltan puntos: hacen falta al menos {minimo}")
    return puntos


def _triangulos(d):
    try:
        v = np.asarray(d.triangulos, float)
    except (TypeError, ValueError) as e:
        raise ValueError("«triangulos» son puntos (x, y, z), 3 por triángulo") from e
    if v.ndim != 2 or v.shape[1:] != (3,) or not len(v) or len(v) % 3:
        raise ValueError("«triangulos» son puntos (x, y, z), 3 por triángulo")
    if not np.isfinite(v).all() or np.abs(v).max() > 1e6:
        raise ValueError("Punto fuera de rango en «triangulos»")
    return v


def validar(dibujos):
    """La tupla de dibujos comprobada; ValueError si algo no se puede pintar."""
    if dibujos is None:
        return ()
    dibujos = tuple(dibujos)
    if len(dibujos) > TOPE_DIBUJOS:
        raise ValueError(f"Demasiados dibujos: hasta {TOPE_DIBUJOS}")
    total = vertices = mallas = 0
    for d in dibujos:
        if not isinstance(d, Dibujo) or type(d) in (Dibujo, _DeTriangulos):
            raise ValueError(f"No es un dibujo del SDK: {d!r}")
        if d.color not in COLORES:
            raise ValueError(f"Color desconocido {d.color!r}; colores: {', '.join(COLORES)}")
        for campo in ("ancho", "tamano", "alfa"):
            x = getattr(d, campo, 1)
            if not isinstance(x, (int, float)) or not 0 < x <= 100:
                raise ValueError(f"«{campo}» es un número mayor que 0, hasta 100: {x!r}")
        if isinstance(d, Rotulo) and not isinstance(d.texto, str):
            raise ValueError("sdk.Rotulo pide un texto")
        if d.pantalla and isinstance(d, (_DeTriangulos, MallaDeCampo)):
            raise ValueError(f"{type(d).__name__} no va en la pantalla")
        if d.pantalla and isinstance(d, Medida) and d.texto is None:
            raise ValueError("Una medida de pantalla pide su «texto»")
        uno = _en_pantalla if d.pantalla else _punto
        if isinstance(d, (Polilinea, Marcas)):
            total += len(_puntos(d.puntos, 1 if isinstance(d, Marcas) else 2, uno))
        elif isinstance(d, Relleno):
            total += len(_puntos(d.vertices, 3, uno))
        elif isinstance(d, (Vector, Medida)):
            total += len(_puntos((d.desde, d.hasta), 2, uno))
        elif isinstance(d, Circunferencia):
            uno(d.centro)
            if math.hypot(*_punto(d.normal)) < 1e-9 or not 0 < d.radio <= 1e6:
                raise ValueError("La circunferencia pide radio positivo y normal no nula")
            total += 64
        elif isinstance(d, _DeTriangulos):
            vertices += len(_triangulos(d))
        elif isinstance(d, MallaDeCampo):
            rango_de_campo(d)
            if not isinstance(d.titulo, str) or not isinstance(d.unidad, str) or len(d.titulo) > 30 or len(d.unidad) > 12:
                raise ValueError("MallaDeCampo: el título es de hasta 30 letras y la unidad de hasta 12")
            if not 0 < d.alfa <= 1:
                raise ValueError(f"MallaDeCampo: «alfa» va de 0 (sin incluir) a 1: {d.alfa!r}")
            mallas += len(d.triangulos)
        else:
            uno(d.punto)
        texto = getattr(d, "texto", None)
        if texto is not None and (not isinstance(texto, str) or len(texto) > 60):
            raise ValueError("El texto de un dibujo es de hasta 60 letras")
    if total > TOPE_PUNTOS:
        raise ValueError(f"Demasiados puntos: hasta {TOPE_PUNTOS}")
    if mallas > TOPE_TRIANGULOS_CAMPO:
        raise ValueError(f"Mallas de campo demasiado grandes: hasta {TOPE_TRIANGULOS_CAMPO} triángulos entre todas")
    if vertices > TOPE_VERTICES:
        raise ValueError(f"Malla demasiado grande para un fantasma o una silueta: hasta {TOPE_VERTICES // 3} triángulos")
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


def _flecha(desde, hasta, plana=False):
    v = _resta(hasta, desde)
    largo = math.hypot(*v)
    u = _unitario(_cruz(v, (0.0, 0.0, 1.0))) if plana else _perpendiculares(v)[0]     # en la pantalla, sin salirse
    base = _suma(hasta, _unitario(v), -0.12 * largo)
    return [desde, hasta, hasta, _suma(base, u, 0.05 * largo), hasta, _suma(base, u, -0.05 * largo)]


def primitivas(dibujos, pantalla=False):
    """(capas, rótulos) de los dibujos del modelo (o de los de la `pantalla`, con z = 0) ya validados: capas = ("lineas" |
    "puntos" | "tris" | "silueta", puntos, color, ancho/tamaño/alfa; "malla_color": 3 puntos por triángulo, RGBA por
    punto y alfa); rótulos = (punto, texto)."""
    capas, rotulos = [], []
    uno = _en_pantalla if pantalla else _punto
    for d in validar(dibujos):
        if d.pantalla != pantalla:
            continue
        if isinstance(d, Polilinea):
            capas.append(("lineas", _segmentos(_puntos(d.puntos, 2, uno), d.cerrada, d.discontinua), d.color, d.ancho))
        elif isinstance(d, Marcas):
            capas.append(("puntos", _puntos(d.puntos, 1, uno), d.color, d.tamano))
        elif isinstance(d, Relleno):
            v = _puntos(d.vertices, 3, uno)
            capas.append(("tris", [p for i in range(1, len(v) - 1) for p in (v[0], v[i], v[i + 1])], d.color, d.alfa))
        elif isinstance(d, Circunferencia):
            u, v = _perpendiculares((0.0, 0.0, 1.0) if pantalla else _punto(d.normal))
            centro = uno(d.centro)
            aro = [_suma(_suma(centro, u, d.radio * math.cos(t)), v, d.radio * math.sin(t))
                   for t in (2 * math.pi * i / 64 for i in range(64))]
            capas.append(("lineas", _segmentos(aro, cerrada=True), d.color, d.ancho))
        elif isinstance(d, Vector):
            capas.append(("lineas", _flecha(uno(d.desde), uno(d.hasta), plana=pantalla), d.color, d.ancho))
        elif isinstance(d, Medida):
            a, b = uno(d.desde), uno(d.hasta)
            capas.append(("lineas", [a, b], d.color, 1.4))
            capas.append(("puntos", [a, b], d.color, 5.0))
            rotulos.append((_suma(a, _resta(b, a), 0.5), d.texto or f"{math.dist(a, b):.2f} mm"))
        elif isinstance(d, Fantasma):
            capas.append(("tris", _triangulos(d), d.color, d.alfa))
        elif isinstance(d, Silueta):
            capas.append(("silueta", _triangulos(d), d.color, d.ancho))
        elif isinstance(d, MallaDeCampo):
            v, t, c = _malla_de_campo(d)
            rgb = colores_de_campo(c, *rango_de_campo(d)).astype(np.float32)
            rgba = np.concatenate([rgb[t.ravel()], np.full((t.size, 1), d.alfa, np.float32)], axis=1)
            capas.append(("malla_color", v[t.ravel()].astype(np.float32), rgba, d.alfa))
        else:
            rotulos.append((uno(d.punto), d.texto))
    return capas, rotulos


def poner_capa(doc, nombre, dibujos):
    """Deja (o quita, con una lista vacía) la capa `nombre` en `doc` y avisa a la ventana. No se guarda en el archivo."""
    dibujos = validar(dibujos)
    actuales = doc.__dict__.setdefault("capas_plugin", {})
    firmas = doc.__dict__.setdefault("firmas_capas", {})
    if dibujos:
        actuales[nombre] = dibujos
        firmas[nombre] = _firma(doc)
    elif actuales.pop(nombre, None) is None:
        return
    else:
        firmas.pop(nombre, None)
    for oyente in list(OYENTES):
        oyente(doc)


def _firma(doc):
    huella = getattr(doc, "firma_diseno", None)
    return huella() if huella is not None else None


def capas(doc):
    """Las capas de los plugins en `doc`. P-431: una capa puesta con otro diseño ya no dice la verdad (son puntos fijos
    del modelo de entonces): se descarta acá, así la ventana, la API y el tope de capas la ven ya quitada."""
    actuales = getattr(doc, "capas_plugin", {})
    firmas = getattr(doc, "firmas_capas", {})
    if firmas:
        ahora = _firma(doc)
        for nombre in [n for n, f in firmas.items() if f != ahora]:
            del firmas[nombre]
            actuales.pop(nombre, None)
    return dict(actuales)


def quitar_capas(doc, prefijo=""):
    """Quita las capas cuyo nombre empieza con `prefijo` (todas sin él). Devuelve cuántas quitó."""
    nombres = [n for n in capas(doc) if n.startswith(prefijo)]
    for nombre in nombres:
        poner_capa(doc, nombre, ())
    return len(nombres)


# ---------------------------------------------------------------- pantalla y botones dinámicos (SDK 1.77)
def _camara(camara):
    """(matriz 4×4, ancho, alto) de `detalle["camara"]`, comprobada; ValueError si no es de una vista."""
    try:
        m = np.asarray(camara["mvp"], float)
        ancho, alto = float(camara["ancho"]), float(camara["alto"])
    except (KeyError, TypeError, ValueError):
        raise ValueError("«camara» es {\"mvp\": matriz 4×4, \"ancho\": px, \"alto\": px}, como la trae detalle[\"camara\"]") from None
    if m.shape != (4, 4) or not np.all(np.isfinite(m)) or not (ancho > 0 and alto > 0):
        raise ValueError("«camara» es {\"mvp\": matriz 4×4, \"ancho\": px, \"alto\": px}, como la trae detalle[\"camara\"]")
    return m, ancho, alto


def a_pantalla(puntos, camara):
    """SDK 1.77 · Dónde cae cada punto 3D (mm) en la vista, en píxeles `(x, y)` desde arriba a la izquierda, como los `pixel`
    de un evento; `None` si queda detrás de la cámara. `camara`: `detalle["camara"]` de un evento de puntero de la vista.
    Sirve para tocar lo que el plugin dibujó, sin que OmniCAD lo sepa elegir."""
    m, ancho, alto = _camara(camara)
    salida = []
    for p in puntos:
        c = m @ np.array([float(p[0]), float(p[1]), float(p[2]), 1.0])
        salida.append(None if c[3] <= 1e-9 else ((c[0] / c[3] + 1) / 2 * ancho, (1 - c[1] / c[3]) / 2 * alto))
    return salida


def en_ventana(puntos, camara, esquina_a, esquina_b):
    """SDK 1.77 · Los índices de los `puntos` 3D que caen dentro del rectángulo de pantalla de esquinas `esquina_a` y
    `esquina_b` (`(x, y)` en píxeles, en cualquier orden): la selección por ventana de lo que el plugin dibujó."""
    (xa, ya), (xb, yb) = esquina_a, esquina_b
    x0, x1, y0, y1 = min(xa, xb), max(xa, xb), min(ya, yb), max(ya, yb)
    return [i for i, q in enumerate(a_pantalla(puntos, camara)) if q is not None and x0 <= q[0] <= x1 and y0 <= q[1] <= y1]


def separar_botones(dibujos):
    """(botones, dibujos): de lo que devuelve la `vista` de un comando, los `BotonVista` (controles flotantes que el plugin crea
    cada vez que se recalcula, hasta 200) y lo demás. Un botón dinámico flota en un punto 3D, con un texto de hasta 30 letras, y
    escribe `poner` en la tarjeta. ValueError si alguno no sirve."""
    dibujos = tuple(dibujos or ())
    botones = tuple(d for d in dibujos if isinstance(d, BotonVista))
    if len(botones) > TOPE_BOTONES_DINAMICOS:
        raise ValueError(f"Demasiados botones: hasta {TOPE_BOTONES_DINAMICOS}")
    for b in botones:
        if not isinstance(b.texto, str) or not b.texto.strip() or len(b.texto) > 30:
            raise ValueError("Un botón de la vista pide un texto de hasta 30 letras")
        if isinstance(b.ancla, str):
            raise ValueError("Un botón creado por la vista flota en un punto (x, y, z), no en un campo")
        _punto(b.ancla)
        if not isinstance(b.poner, dict) or not b.poner:
            raise ValueError("Un botón de la vista pide «poner», {campo de la tarjeta: valor}")
    return botones, tuple(d for d in dibujos if not isinstance(d, BotonVista))
