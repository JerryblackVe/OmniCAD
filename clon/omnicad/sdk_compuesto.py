"""P-403 · Herramienta compuesta: pasos que ya existen (extruir, empalme, agujero…) en UN paso editable del
timeline, sin programar geometría. Equivale a las Custom Features de Fusion. Sin Qt."""
from copy import deepcopy
import re

from .nucleo import geometria as geo
from .timeline import entidades as ent
from .timeline.operaciones import DICTS_ESTADO, ErrorOperacion, Operacion, clase_operacion
from .timeline.parametros import ErrorExpresion

_ID_CUERPO = re.compile(r"op\d+\.c\d+")
_FORMA_CORTA = {"faces", "edges", "body"}
_CUERPO_N = re.compile(r"\$cuerpo\[(-?\d+)\]")
# El estado guarda uno solo de cada cosa por paso (menos cuerpos y herramientas, que se acumulan).
_UNO_POR_PASO = tuple(d for d in DICTS_ESTADO if d not in ("cuerpos", "herramientas", "retoques"))


class Compuesta(Operacion):
    """Base de una herramienta compuesta (SDK 1.11). El plugin declara TIPO, ETIQUETA, ICONO, PARAMS y EXPRESIONES
    como en cualquier operación, la tarjeta con `plugin.comando` y `pasos(v, estado)`, que devuelve la lista de
    pasos a hacer: [{"tipo": <tipo de operación>, "params": {...}}]. `v` son los valores de la tarjeta y `estado`
    el modelo antes del paso (solo para mirarlo, p. ej. con `sdk.resolver_perfiles`).

    Los `params` son los de `describe_operation`. Para elegir algo que nace dentro del paso:
    {"faces": ">Z"} o {"edges": "|Z"} (los selectores de find_faces y find_edges, sobre los cuerpos que creó este
    paso; "body" elige otro cuerpo), "$cuerpo" (el último cuerpo creado), "$cuerpo[N]" (el N-ésimo en orden de
    creación: 0 el primero, -2 el penúltimo; SDK 1.52) y "$cuerpos" (todos). Los cuerpos que un paso unió a otro ya
    no cuentan. Se resuelven en cada recálculo, así que siguen a las medidas. No entran bocetos (se eligen en la
    tarjeta), pasos que leen otro archivo ni otra herramienta compuesta."""

    REVISA_AUTOINTERSECCIONES = True    # por si adentro hay un barrido o una solevación (B-358)

    def pasos(self, v, estado):
        raise ErrorOperacion("La herramienta compuesta no define pasos().")

    def dependencias(self):
        deps = super().dependencias()
        for valor in self.p.values():
            for x in valor if isinstance(valor, list) else [valor]:
                if isinstance(x, dict):
                    deps |= ent.dependencias(x)
                elif isinstance(x, str) and _ID_CUERPO.fullmatch(x):
                    deps.add(x.split(".c")[0])
        return deps - {self.id}

    def ejecutar(self, estado, ctx):
        from .api.errores import ErrorAPI
        self._usados = set()
        lista = self.pasos(deepcopy(self.p), estado)
        if not isinstance(lista, list) or not lista:
            raise ErrorOperacion("pasos() tiene que devolver una lista con al menos un paso.")
        previos = self._anotadas(estado)
        propios = []     # cuerpos creados por este paso, en orden (dict.keys: mirar los ids no cuenta como leerlos)
        for n, paso in enumerate(lista, 1):
            nombre = paso.get("tipo") if isinstance(paso, dict) else paso
            try:
                op = self._armar(paso, estado, propios)
                nombre = op.ETIQUETA
                op.reparar_curvas = self.reparar_curvas     # B-2517: un compuesto guardado se calcula igual
                antes = set(dict.keys(estado.cuerpos))
                op.calcular(estado, ctx)
                ahora = self._anotadas(estado)
                if any(ahora.get(k, v) is not v for k, v in previos.items()):
                    # shortcut: también frena que un paso de adentro cambie a propósito algo que no es un cuerpo (fijar
                    # el componente recién creado); abrirlo cuando haya una herramienta que lo pida.
                    raise ErrorOperacion("Pisa lo de un paso anterior: va uno de cada clase.")
                previos = ahora
            except (ErrorOperacion, geo.ErrorGeometria, ErrorExpresion, ent.ErrorReferencia, ErrorAPI) as e:
                raise ErrorOperacion(f"Paso {n} ({nombre}): {getattr(e, 'mensaje', e)}",
                                     campo=self._campo_de(paso)) from e
            propios = [c for c in propios if c in dict.keys(estado.cuerpos)]
            propios += [c for c in dict.keys(estado.cuerpos) if c not in antes]
            self._usados |= op.dependencias() - {self.id}

    def _campo_de(self, paso):
        """P-423: la clave de la tarjeta cuyo valor usa el paso que falló, para pintar ese campo. Si dos campos valen lo
        mismo y el paso los usa, no se marca ninguno (shortcut: se compara por valor; abrirlo si hace falta un `campo` explícito)."""
        usados = set()
        pila = [paso.get("params") if isinstance(paso, dict) else None]
        while pila:
            x = pila.pop()
            if isinstance(x, dict):
                pila += list(x.values())
            elif isinstance(x, (list, tuple)):
                pila += list(x)
            elif isinstance(x, str):
                usados.add(x)
        claves = [k for k in self.EXPRESIONES if self.p.get(k) and isinstance(self.p[k], str) and self.p[k] in usados]
        return claves[0] if len(claves) == 1 else ""

    def _anotadas(self, estado):
        """Lo que el modelo guarda con el id de este paso (planos, ejes, puntos, bocetos, componentes…); un SCU o un
        patrón de construcción le agregan un sufijo. Los cuerpos y las herramientas no: se acumulan sin pisarse."""
        return {(d, k): v for d in _UNO_POR_PASO for k, v in dict.items(getattr(estado, d))
                if k == self.id or str(k).startswith(self.id + "_")}

    def _armar(self, paso, estado, propios):
        """La operación nativa de un paso, con las formas cortas resueltas sobre el modelo de este momento."""
        if (not isinstance(paso, dict) or set(paso) - {"tipo", "params"} or not isinstance(paso.get("tipo"), str)
                or not isinstance(paso.get("params", {}), dict)):
            raise ErrorOperacion('cada paso es {"tipo": ..., "params": {...}}.')
        clase = clase_operacion(paso["tipo"])
        if clase is None:
            raise ErrorOperacion(f"Tipo de operación desconocido: {paso['tipo']}")
        if issubclass(clase, Compuesta) or clase.TIPO == "boceto" or not clase.MEMORIZABLE:
            raise ErrorOperacion(f"«{clase.ETIQUETA}» no puede ir dentro de una herramienta compuesta.")
        params = paso.get("params", {})
        from .sdk import paso_lee_archivo
        if paso_lee_archivo(clase.TIPO, params):       # B-1320: una derivación a mano o dentro de un insertar_diseno
            raise ErrorOperacion(f"«{clase.ETIQUETA}» lee un archivo: no puede ir dentro de una herramienta compuesta.")
        if sobran := set(params) - set(clase.PARAMS):
            raise ErrorOperacion(f"no tiene el parámetro «{sorted(sobran)[0]}»; tiene: {', '.join(clase.PARAMS)}.")
        resueltos = {}
        for clave, valor in params.items():
            lista = isinstance(clase.PARAMS[clave], list)
            resuelto = _resolver_cortas(valor, estado, propios, clase.PARAMS)
            if isinstance(resuelto, _Elegidos):
                resuelto = list(resuelto) if lista else resuelto.uno(clave)
            resueltos[clave] = resuelto
        # El mismo id: los cuerpos que cree son de este paso (así dependen de él y se borran con él).
        op = clase(self.id, **deepcopy(resueltos))
        op.ocultos, op.activo = self.ocultos, self.activo
        return op


class _Elegidos(list):
    """Lo que eligió una forma corta: se reparte en una lista o, en un campo de una sola cosa, tiene que ser uno."""

    def uno(self, clave):
        if len(self) != 1:
            raise ErrorOperacion(f"«{clave}» guarda una sola cosa y se eligieron {len(self)}.")
        return self[0]


def _resolver_cortas(valor, estado, propios, defectos):
    if isinstance(valor, str) and (n := _CUERPO_N.fullmatch(valor)):
        if not -len(propios) <= int(n[1]) < len(propios):
            raise ErrorOperacion(f"«{valor}»: este paso tiene {len(propios)} cuerpo(s) creados hasta ahora.")
        return _Elegidos([propios[int(n[1])]])
    if valor in ("$cuerpo", "$cuerpos"):
        if not propios:
            raise ErrorOperacion(f"«{valor}»: todavía no hay cuerpos creados dentro de este paso.")
        return _Elegidos(propios[-1:] if valor == "$cuerpo" else propios)
    if isinstance(valor, dict):
        if {"faces", "edges"} & set(valor) and set(valor) <= _FORMA_CORTA:
            return _seleccionar(valor, estado, propios, defectos)
        salida = {}
        for k, x in valor.items():
            x = _resolver_cortas(x, estado, propios, defectos)
            if isinstance(x, _Elegidos):     # {"cara": …} es una; {"aristas": …} de un conjunto, una lista
                x = list(x) if isinstance(defectos.get(k), list) else x.uno(k)
            salida[k] = x
        return salida
    if isinstance(valor, list):
        salida = []
        for x in valor:
            x = _resolver_cortas(x, estado, propios, defectos)
            salida.extend(x) if isinstance(x, _Elegidos) else salida.append(x)
        return salida
    return valor


def _seleccionar(corta, estado, propios, defectos):
    """{"faces": ">Z"} / {"edges": "|Z", "body": ...} → referencias persistentes sobre el modelo de este momento."""
    from .api import selectores as sl
    from .api.errores import ErrorAPI
    if "faces" in corta and "edges" in corta:
        raise ErrorOperacion("pasá faces o edges, no los dos.")
    clave, tipo = ("faces", "cara") if "faces" in corta else ("edges", "arista")
    cuerpos = propios
    if "body" in corta:
        cuerpo = _resolver_cortas(corta["body"], estado, propios, defectos)
        cuerpos = list(cuerpo) if isinstance(cuerpo, _Elegidos) else [cuerpo]
    if not cuerpos:
        raise ErrorOperacion(f"{corta}: todavía no hay cuerpos creados dentro de este paso; decí «body».")
    elegidos, fallo = _Elegidos(), None
    for cid in cuerpos:
        c = estado.cuerpo(cid)
        try:
            hallados = sl.evaluar(corta[clave], sl.listar(c.forma, tipo), tipo, c.nombre)
        except ErrorAPI as e:
            if e.error_kind != "NO_MATCH":
                raise
            fallo = e
            continue
        elegidos.extend(sl.referencia(c, x) for x in hallados)
    if not elegidos:
        raise fallo
    return elegidos
