"""SDK 1.14 · Comandos de boceto de un plugin, sin Qt.

`funcion(trazo, puntos, valores)` crea geometría por `Trazo`, con el mismo núcleo y el mismo solver que las herramientas
nativas. La ventana la usa con el mouse (ui/boceto_plugins.py) y la CLI/MCP como herramienta `plugin_<id>__<nombre>`:
las dos son UNA transacción, y si algo falla el boceto queda como estaba."""
import math
from copy import deepcopy

from .restricciones.boceto import ErrorBoceto

TIPOS_CAMPO_BOCETO = ("longitud", "angulo", "escalar", "entero", "casilla", "opciones")
TOPE_PUNTOS_BOCETO = 500
_EXTRAS = ("ayuda", "opciones", "minimo", "maximo", "decimales")
_EXPRESIONES = ("longitud", "angulo", "escalar")


class ComandoBoceto:
    """Lo declarado con `Plugin.boceto`. `puntos`: cuántos clics pide (None: los que se quieran, se termina con Enter o
    doble clic; 0: no pide puntos, actúa sobre lo elegido)."""

    def __init__(self, titulo, funcion, campos, valores, puntos, icono, ayuda):
        self.ETIQUETA, self.funcion, self.campos, self.puntos = titulo, funcion, campos, puntos
        self.PARAMS, self.icono, self.ayuda = dict(valores), icono, ayuda
        self.EXPRESIONES = tuple(c[0] for c in campos if c[2] in _EXPRESIONES)
        self.__name__ = f"Boceto «{titulo}»"


def validar_campos(declaracion):
    """Los campos de un comando de boceto: solo los que la tarjeta de herramienta sabe mostrar."""
    from .sdk import _validar_campo
    claves = []
    for i, campo in enumerate(declaracion.campos):
        if len(campo) not in (3, 4) or campo[2] not in TIPOS_CAMPO_BOCETO:
            raise ValueError(f"{declaracion.__name__}: cada campo es (clave, etiqueta, tipo[, extras]); tipos: "
                             f"{', '.join(TIPOS_CAMPO_BOCETO)}")
        extras = campo[3] if len(campo) == 4 else {}
        if sobran := set(extras) - set(_EXTRAS):
            raise ValueError(f"{declaracion.__name__}, campo «{campo[0]}»: «{sorted(sobran)[0]}» no vale en un boceto")
        claves.append(_validar_campo(declaracion, campo, declaracion.campos[:i]))
        if campo[2] in _EXPRESIONES and not isinstance(declaracion.PARAMS[campo[0]], (int, float)):
            raise ValueError(f"{declaracion.__name__}, campo «{campo[0]}»: en un boceto el valor de fábrica es un número")
    if len(set(claves)) != len(claves):
        raise ValueError(f"{declaracion.__name__}: campo repetido")


class Trazo:
    """Lo único con lo que un plugin toca el boceto. Los puntos son (x, y) del boceto en mm o ids de puntos que ya
    existen; todo devuelve ids. `elegidos`: lo que estaba seleccionado al usar el comando."""

    def __init__(self, boceto, elegidos=()):
        self._b = boceto
        self.elegidos = tuple(elegidos)

    def punto(self, xy):
        x, y = xy
        return self._b.agregar_punto(float(x), float(y))

    def linea(self, a, b, construccion=False):
        return self._b.agregar_linea(a, b, construccion)

    def rectangulo(self, a, b, construccion=False):
        """Por dos esquinas opuestas (x, y): las 4 líneas, ya horizontales y verticales."""
        return self._b.agregar_rectangulo(a, b, construccion)

    def circulo(self, centro, radio, construccion=False):
        return self._b.agregar_circulo(centro, radio, construccion)

    def arco(self, inicio, medio, fin, construccion=False):
        """Arco que pasa por los tres puntos."""
        return self._b.agregar_arco_3_puntos(inicio, medio, fin, construccion)

    def spline(self, puntos, cerrada=False, construccion=False):
        """Spline que pasa por los puntos."""
        return self._b.agregar_spline(list(puntos), cerrada=cerrada, construccion=construccion)

    def restriccion(self, tipo, *entidades):
        """«horizontal», «vertical», «coincidente», «tangente», «igual»… sobre ids."""
        return self._b.agregar_restriccion(tipo, list(entidades))

    def cota(self, tipo, entidades, expresion):
        """«distancia», «distancia_h», «distancia_v», «radio», «diametro», «angulo»; expresion: número o texto."""
        return self._b.agregar_cota(tipo, list(entidades), str(expresion))

    # ------------------------------------------------------------ leer
    def coords(self, punto):
        return self._b.coords(punto)

    def tipo(self, ident):
        """«punto», «linea», «circulo», «arco», «spline»…"""
        return self._b.tipo_de(ident)

    def puntos(self, curva):
        """Ids de los puntos de una curva (extremos, centro…)."""
        return list(self._b.curvas[curva].puntos())


def puntos_validos(declaracion, puntos):
    """Los puntos como tuplas (x, y); ValueError si faltan, sobran o no son números."""
    try:
        puntos = [(float(x), float(y)) for x, y in puntos or ()]
    except (TypeError, ValueError) as e:
        raise ValueError("points es una lista de [x, y] en mm") from e
    if len(puntos) > TOPE_PUNTOS_BOCETO or not all(math.isfinite(c) for p in puntos for c in p):
        raise ValueError(f"points: hasta {TOPE_PUNTOS_BOCETO} puntos finitos")
    pide = declaracion.puntos
    if pide is None and not puntos:
        raise ValueError("Este comando pide al menos un punto")
    if pide is not None and len(puntos) != pide:
        raise ValueError(f"Este comando pide {pide} punto(s) y llegaron {len(puntos)}")
    return puntos


def valores_validos(declaracion, pedidos, parametros=None):
    """Los de fábrica más los pedidos, comprobados. Un número puede venir como expresión («ancho/2») si se pasa la
    tabla de `parametros` del documento."""
    pedidos = pedidos or {}
    if sobran := set(pedidos) - set(declaracion.PARAMS):
        raise ValueError(f"No hay campo «{sorted(sobran)[0]}»; campos: {', '.join(declaracion.PARAMS)}")
    valores = {**deepcopy(declaracion.PARAMS), **pedidos}
    for campo in declaracion.campos:
        clave, etiqueta, tipo = campo[:3]
        extras = campo[3] if len(campo) == 4 else {}
        x = valores[clave]
        if tipo in _EXPRESIONES and isinstance(x, str) and parametros is not None:
            x = valores[clave] = parametros.evaluar(x, tipo)
        if tipo == "casilla":
            ok = type(x) is bool
        elif tipo == "opciones":
            ok = isinstance(x, str) and x in extras["opciones"]
        elif tipo == "entero":
            ok = type(x) is int and extras.get("minimo", 0) <= x <= extras.get("maximo", 100000)
        else:
            ok = (type(x) in (int, float) and math.isfinite(x)
                  and extras.get("minimo", -1e6) <= x <= extras.get("maximo", 1e6))
        if not ok:
            raise ValueError(f"Valor inválido en «{etiqueta}» ({clave}): {x!r}")
    return valores


def correr(declaracion, boceto, puntos, valores, elegidos=()):
    """Aplica el comando a `boceto`. Quien llama pone la transacción (copia, solver y vuelta atrás)."""
    try:
        declaracion.funcion(Trazo(boceto, elegidos), list(puntos), dict(valores))
    except ErrorBoceto:
        raise
    except Exception as e:                      # un error del plugin no puede tirar el boceto
        raise ErrorBoceto(f"{declaracion.ETIQUETA}: {e}") from e


def herramienta_de_boceto(declaracion):
    """La función que se registra en el catálogo MCP/CLI."""
    def boceto_plugin(sesion, sketch: str | None = None, points: list | None = None, values: dict | None = None,
                      selection: list | None = None):
        """
        sketch: boceto donde dibujar (id o nombre; sin él, el último).
        points: puntos como [x, y] en mm del boceto, los que se marcarían con el mouse.
        values: valores de la tarjeta, {campo: valor}; lo que no se pase usa su valor de fábrica.
        selection: ids de entidades del boceto sobre las que actúa.
        """
        from .api.errores import error
        from .api.herramientas_boceto import _dibujar
        try:
            puntos = puntos_validos(declaracion, points)
            valores = valores_validos(declaracion, values, sesion.doc.parametros)
        except ValueError as e:
            raise error("INVALID_ARGUMENTS", str(e)) from e
        return _dibujar(sesion, sketch, lambda b: correr(declaracion, b, puntos, valores, selection or ()),
                        anclar=True)
    return boceto_plugin


def descripcion(declaracion):
    campos = [f"{c[0]} ({c[2]}, {declaracion.PARAMS[c[0]]!r})" for c in declaracion.campos]
    pide = {None: "los puntos que quieras", 0: "ningún punto (actúa sobre selection)"}.get(
        declaracion.puntos, f"{declaracion.puntos} punto(s)")
    texto = f"{declaracion.ayuda.strip().rstrip('.')}. Dibuja en un boceto; pide {pide}. Un solo paso de deshacer."
    return f"{texto} Campos de values: {'; '.join(campos)}." if campos else texto
