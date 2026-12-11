"""SDK 1.14 · Comandos de boceto de un plugin, sin Qt. SDK 1.19: enganches (`Trazo.candidato` y `Trazo.enganchar`).

`funcion(trazo, puntos, valores)` crea geometría por `Trazo`, con el mismo núcleo y el mismo solver que las herramientas
nativas. La ventana la usa con el mouse (ui/boceto_plugins.py) y la CLI/MCP como herramienta `plugin_<id>__<nombre>`:
las dos son UNA transacción, y si algo falla el boceto queda como estaba."""
import math
import numbers
from copy import deepcopy
from dataclasses import dataclass, replace

from .restricciones.boceto import ErrorBoceto
from .restricciones.inferencia import Indice, candidatos, uniones

JUSTO_AHI = 1e-6     # mm: los clics llegan ya enganchados (ventana y `snap`), así que se pregunta qué hay en ese lugar

TIPOS_CAMPO_BOCETO = ("longitud", "angulo", "escalar", "entero", "casilla", "opciones")
TOPE_PUNTOS_BOCETO = 500
_EXTRAS = ("ayuda", "opciones", "minimo", "maximo", "decimales")
_EXPRESIONES = ("longitud", "angulo", "escalar")


@dataclass(frozen=True)
class AsaBoceto:
    """Un asa en el boceto de un comando con `asas=` (SDK 1.24): sale en `posicion(puntos, valores)` → (x, y) mm del
    boceto, y al arrastrarla `valor((x, y), puntos, valores)` → número escribe el campo `campo`. En la CLI/MCP no hace
    falta: se pasa ese valor en `values`."""
    campo: str
    posicion: object
    valor: object


def _numero(x):
    if isinstance(x, numbers.Real) and not isinstance(x, bool) and math.isfinite(x):
        return float(x)
    raise ValueError(f"se esperaba un número finito, no {x!r}")


def posicion_de_asa(asa, puntos, valores):
    """Dónde se dibuja el asa de boceto, validado."""
    x, y = asa.posicion(list(puntos), dict(valores))
    return _numero(x), _numero(y)


def valor_de_asa(declaracion, asa, xy, puntos, valores):
    """El valor que deja el asa llevada hasta `xy`, con los topes de su campo (entero redondeado)."""
    x = _numero(asa.valor(tuple(xy), list(puntos), dict(valores)))
    campo = next(c for c in declaracion.campos if c[0] == asa.campo)
    extras = campo[3] if len(campo) == 4 else {}
    x = max(extras.get("minimo", x), x)
    x = min(extras.get("maximo", x), x)
    return round(x) if campo[2] == "entero" else x


class ComandoBoceto:
    """Lo declarado con `Plugin.boceto`. `puntos`: cuántos clics pide (None: los que se quieran, se termina con Enter o
    doble clic; 0: no pide puntos, actúa sobre lo elegido)."""

    def __init__(self, titulo, funcion, campos, valores, puntos, icono, ayuda, asas=None):
        self.ETIQUETA, self.funcion, self.campos, self.puntos = titulo, funcion, campos, puntos
        self.asas = asas if asas is None else tuple(asas)     # None: confirma con el último clic (como siempre)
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
    if declaracion.asas is None:
        return
    if declaracion.puntos == 0:
        raise ValueError(f"{declaracion.__name__}: con «asas» el comando pide puntos (no puntos=0)")
    numericos = {c[0] for c in declaracion.campos if c[2] in (*_EXPRESIONES, "entero")}
    for asa in declaracion.asas:
        if not (isinstance(asa, AsaBoceto) and asa.campo in numericos and callable(asa.posicion)
                and callable(asa.valor)):
            raise ValueError(f"{declaracion.__name__}: cada asa es sdk.AsaBoceto(campo numérico, posicion, valor)")


class Trazo:
    """Lo único con lo que un plugin toca el boceto. Los puntos son (x, y) del boceto en mm o ids de puntos que ya
    existen; todo devuelve ids. `elegidos`: lo que estaba seleccionado al usar el comando."""

    def __init__(self, boceto, elegidos=(), *, referencia=None, indice=None, restringir=True):
        """`referencia`: el boceto contra el que se engancha, si no es el mismo en el que se dibuja (la vista previa
        dibuja en uno vacío). `restringir`: False si el usuario apagó las ayudas o las restricciones automáticas."""
        self._b = boceto
        self._ref = boceto if referencia is None else referencia
        self._indice, self._restringir = indice, restringir
        self._antes = (set(self._ref.puntos), set(self._ref.curvas))     # solo engancha con lo que ya había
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

    # ------------------------------------------------------------ enganches (SDK 1.19)
    def candidatos(self, xy, tolerancia=JUSTO_AHI, rejilla=None):
        """Lo que engancha en `xy`, la mejor primero: puntos, origen, punto medio, intersección, sobre la curva,
        alineaciones y (con `rejilla`, el paso en mm) la rejilla. Cada uno tiene `tipo`, `xy`, `etiqueta`, `punto`
        (id o None), `restriccion` y `persistente` (False: enganche solo visual)."""
        antes_puntos, antes_curvas = self._antes
        nuevos = () if self._ref is not self._b else (set(self._b.puntos) - antes_puntos
                                                      | set(self._b.curvas) - antes_curvas)
        if self._indice is None or self._ref is self._b or self._indice.b is not self._ref:
            self._indice = Indice(self._ref, self._indice)       # el de referencia, si no se dibuja en él, no cambia
        lista = candidatos(self._ref, tuple(map(float, xy)), tolerancia, excluir=nuevos, indice=self._indice,
                           rejilla=rejilla)
        if self._restringir:
            return lista
        # sin ataduras solo queda unido lo que se comparte (un punto que ya estaba) o el origen
        return [c if c.punto is not None else replace(c, restriccion=None) for c in lista]

    def candidato(self, xy, tolerancia=JUSTO_AHI, rejilla=None):
        """El primero de `candidatos`, o None."""
        lista = self.candidatos(xy, tolerancia, rejilla)
        return lista[0] if lista else None

    def enganchar(self, xy, tolerancia=JUSTO_AHI):
        """El id de un punto en lo que engancha cerca de `xy`: el punto que ya estaba (se comparte), o uno nuevo atado
        con la restricción persistente (punto medio, coincidente). Si el enganche es visual, o no hay, queda libre."""
        c = self.candidato(xy, tolerancia)
        if c is None:
            return self.punto(xy)
        propio = self._ref is self._b                       # en la vista previa los ids son de otro boceto
        if propio and c.punto is not None:
            return c.punto
        pid = self.punto(c.xy)
        if propio:
            for tipo, objetivo in uniones(c):
                self._b.agregar_restriccion(tipo, [pid, objetivo])
        return pid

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


def correr(declaracion, boceto, puntos, valores, elegidos=(), **enganche):
    """Aplica el comando a `boceto`. Quien llama pone la transacción (copia, solver y vuelta atrás). `enganche`: los
    extras de `Trazo` (referencia, indice, restringir)."""
    try:
        declaracion.funcion(Trazo(boceto, elegidos, **enganche), list(puntos), dict(valores))
    except ErrorBoceto:
        raise
    except Exception as e:                      # un error del plugin no puede tirar el boceto
        raise ErrorBoceto(f"{declaracion.ETIQUETA}: {e}") from e


def _correr_enganchado(declaracion, boceto, puntos, valores, elegidos, radio):
    """`correr` como si cada punto fuera un clic con ese radio de enganche: el punto salta a lo que haya y, si es
    persistente, los puntos que el comando deje ahí quedan atados (lo mismo que hace la ventana). Devuelve qué enganchó."""
    hallados = []
    for p in puntos:
        lista = candidatos(boceto, p, radio)
        hallados.append(lista[0] if lista else None)
    antes = set(boceto.puntos)
    correr(declaracion, boceto, [p if c is None else c.xy for p, c in zip(puntos, hallados, strict=True)], valores,
           elegidos)
    nuevos = sorted(set(boceto.puntos) - antes)
    for c in filter(None, hallados):
        pid = next((i for i in nuevos if math.dist(boceto.coords(i), c.xy) < JUSTO_AHI), None)
        for tipo, objetivo in uniones(c) if pid is not None else ():
            if not any(r.tipo == tipo and set(r.entidades) == {pid, objetivo} for r in boceto.restricciones.values()):
                boceto.agregar_restriccion(tipo, [pid, objetivo])
    return hallados


def herramienta_de_boceto(declaracion):
    """La función que se registra en el catálogo MCP/CLI."""
    def boceto_plugin(sesion, sketch: str | None = None, points: list | None = None, values: dict | None = None,
                      selection: list | None = None, snap: float | None = None):
        """
        sketch: boceto donde dibujar (id o nombre; sin él, el último).
        points: puntos como [x, y] en mm del boceto, los que se marcarían con el mouse.
        values: valores de la tarjeta, {campo: valor}; lo que no se pase usa su valor de fábrica.
        selection: ids de entidades del boceto sobre las que actúa.
        snap: radio de enganche en mm; cada punto salta a lo que haya como al hacer clic en la ventana (extremo,
            centro, punto medio, cruce…) y queda atado si el enganche es persistente. Sin él, los puntos van tal cual.
        """
        from .api.errores import error
        from .api.herramientas_boceto import _dibujar
        from .api.herramientas_inferencia import _NOMBRE
        if snap is not None and not 0 < snap <= 1000:
            raise error("INVALID_ARGUMENTS", "snap es un radio en mm: mayor que 0 y hasta 1000.")
        try:
            puntos = puntos_validos(declaracion, points)
            valores = valores_validos(declaracion, values, sesion.doc.parametros)
        except ValueError as e:
            raise error("INVALID_ARGUMENTS", str(e)) from e
        if snap is None:
            return _dibujar(sesion, sketch, lambda b: correr(declaracion, b, puntos, valores, selection or ()),
                            anclar=True, desde_solver=True)          # engancha sobre lo resuelto, como la ventana
        hallados = []
        informe = _dibujar(sesion, sketch, lambda b: hallados.extend(_correr_enganchado(
            declaracion, b, puntos, valores, selection or (), snap)), anclar=True, desde_solver=True,
                            sin_conflicto="El enganche")
        informe["snaps"] = [None if c is None else {"type": _NOMBRE.get(c.tipo, c.tipo), "x": round(c.xy[0], 6),
                                                    "y": round(c.xy[1], 6), "persistent": c.persistente}
                            for c in hallados]
        return informe
    return boceto_plugin


def descripcion(declaracion):
    campos = [f"{c[0]} ({c[2]}, {declaracion.PARAMS[c[0]]!r})" for c in declaracion.campos]
    pide = {None: "los puntos que quieras", 0: "ningún punto (actúa sobre selection)"}.get(
        declaracion.puntos, f"{declaracion.puntos} punto(s)")
    texto = f"{declaracion.ayuda.strip().rstrip('.')}. Dibuja en un boceto; pide {pide}. Un solo paso de deshacer."
    return f"{texto} Campos de values: {'; '.join(campos)}." if campos else texto
