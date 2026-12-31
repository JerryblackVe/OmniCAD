# -*- coding: utf-8 -*-
"""
Catálogo único de herramientas: cada herramienta se define UNA vez y de acá salen el MCP, la CLI y la
documentación.

Agregar una herramienta:

    @herramienta("set_parameter", "parametros", "Cambia la expresión de un parámetro.", modifica=True)
    def set_parameter(sesion, name: str, expression: Expr):
        '''
        name: nombre exacto del parámetro.
        expression: valor nuevo, número (mm o grados) o expresión de texto ("ancho / 2").
        '''
        ...
        return {"name": name, ...}

  - Primer argumento: la `Sesion`. El resto, con anotación de tipo; los que tienen valor por defecto son
    opcionales. Tipos soportados: str, int, float, bool, list[...], dict, dict[str, ...], Literal[...],
    `X | Y` y `X | None`. `Expr` (= float | str) es un número o una expresión con parámetros.
  - Descripción de cada parámetro: en el docstring, una línea `nombre: descripción` (las líneas siguientes
    más indentadas la continúan). El resto del docstring se ignora.
  - Nombres de herramientas, parámetros y claves del resultado en inglés snake_case; descripciones,
    mensajes y pistas en español. Unidades: mm y grados.
  - Devuelve datos JSON (dict, list, str, números, bool, None). Para fallar se lanza `ErrorAPI` (o una
    excepción del núcleo, que `errores.traducir` convierte). Avisos no fatales: `sesion.avisar(texto)`.
  - `modifica=True`: la llamada es UN paso de deshacer y es atómica (ver `Sesion.transaccion`).

Imágenes: una herramienta puede devolver `Imagen(png, ancho, alto)` dentro de su resultado (p. ej.
`{"image": Imagen(...)}`). `llamar` la deja tal cual; cada cara la convierte: el MCP en contenido de
imagen, la CLI en un archivo PNG o base64.

`llamar(sesion, nombre, args)` SIEMPRE devuelve un dict y nunca lanza:
    {"ok": True, "result": ..., "avisos": [...]}
    {"ok": False, "error_kind": "...", "mensaje": "...", "pistas": [...]}
"""
import inspect
import itertools
import math
import re
import reprlib
import types
import typing
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Union

from .. import deshabilitado
from .errores import ErrorAPI, error, traducir, cercanos
from ..registro_uso.ganchos import error as registrar_error
from ..sdk_codec import TOPE_MENSAJE
from ..timeline.documento import CalculoDiferido

# Una lista de 5 M de filas tardaba 10 s en validarse y sumaba 600 MB: un plugin con permiso de lectura no puede colgar la sesión.
TOPE_ELEMENTOS_ARGUMENTO = 2_000_000
TOPE_TEXTO_ARGUMENTO = TOPE_MENSAJE    # el del transporte: una receta con un STL de 400 000 triángulos pesa 20 MB y es válida
TOPE_HONDURA_ARGUMENTO = 100            # niveles de listas y dicts: un JSON de verdad no llega (una receta ronda los 15)
TOPE_MENSAJE_ERROR = 2000              # letras de un mensaje de error: ningún valor del usuario lo infla

_corto = reprlib.Repr()                 # lo que se muestra de un valor malo: unas letras, no los 60 MB
_corto.maxstring = _corto.maxother = 100
_corto.maxlist = _corto.maxdict = _corto.maxtuple = 5
_corto.maxlevel = 3

Expr = float | str   # número (mm o grados) o expresión de texto con parámetros y unidades


@dataclass(frozen=True)
class Imagen:
    png: bytes
    ancho: int
    alto: int


@dataclass
class Herramienta:
    nombre: str
    grupo: str
    descripcion: str
    modifica: bool
    transaccion: bool
    funcion: typing.Callable
    tipos: dict
    defectos: dict
    esquema: dict


_CATALOGO = {}


# ---------------------------------------------------------------- esquema JSON
def _esquema_tipo(t):
    if t is typing.Any or t is inspect.Parameter.empty:
        return {}
    if t is type(None):
        return {"type": "null"}
    simples = {str: "string", bool: "boolean", int: "integer", float: "number", list: "array", dict: "object"}
    if t in simples:
        return {"type": simples[t]}
    origen, args = typing.get_origin(t), typing.get_args(t)
    if origen is Literal:
        tipos = {simples[type(a)] for a in args}
        return {"type": tipos.pop() if len(tipos) == 1 else sorted(tipos), "enum": list(args)}
    if origen in (Union, types.UnionType):
        partes = [_esquema_tipo(a) for a in args]
        if all(set(p) == {"type"} and isinstance(p["type"], str) for p in partes):
            return {"type": [p["type"] for p in partes]}
        return {"anyOf": partes}
    if origen is list:
        return {"type": "array", "items": _esquema_tipo(args[0])} if args else {"type": "array"}
    if origen is dict:
        return {"type": "object", "additionalProperties": _esquema_tipo(args[1])} if args else {"type": "object"}
    raise TypeError(f"Tipo no soportado en el esquema: {t!r}")


def _descripciones(funcion, nombres):
    """Líneas `nombre: descripción` del docstring (las más indentadas que siguen la continúan)."""
    resultado, actual, sangria = {}, None, 0
    for linea in (inspect.getdoc(funcion) or "").splitlines():
        m = re.match(r"^(\s*)(\w+):\s+(.+)$", linea)
        if m and m.group(2) in nombres:
            actual, sangria = m.group(2), len(m.group(1))
            resultado[actual] = m.group(3).strip()
        elif actual and linea.strip() and len(linea) - len(linea.lstrip()) > sangria:
            resultado[actual] += " " + linea.strip()
        else:
            actual = None
    return resultado


def herramienta(nombre, grupo, descripcion, modifica=False, transaccion=None):
    """Registra la función en el catálogo. `transaccion` (por defecto = `modifica`) envuelve la llamada en
    `Sesion.transaccion`; deshacer, rehacer, nuevo y abrir lo apagan porque manejan el documento ellos."""
    def registrar(funcion):
        if nombre in _CATALOGO:
            raise ValueError(f"Herramienta repetida: {nombre}")
        params = list(inspect.signature(funcion).parameters.values())[1:]   # el primero es la sesión
        tipos = typing.get_type_hints(funcion)
        textos = _descripciones(funcion, {p.name for p in params})
        propiedades, requeridos, defectos, anotados = {}, [], {}, {}
        for p in params:
            anotados[p.name] = tipos.get(p.name, typing.Any)
            prop = _esquema_tipo(anotados[p.name])
            if p.name in textos:
                prop["description"] = textos[p.name]
            if p.default is inspect.Parameter.empty:
                requeridos.append(p.name)
            else:
                prop["default"] = defectos[p.name] = p.default
            propiedades[p.name] = prop
        esquema = {"type": "object", "properties": propiedades, "required": requeridos, "additionalProperties": False}
        _CATALOGO[nombre] = Herramienta(nombre, grupo, descripcion, modifica,
                                        modifica if transaccion is None else transaccion,
                                        funcion, anotados, defectos, esquema)
        return funcion
    return registrar


def catalogo(grupos=None):
    """[{nombre, grupo, descripcion, modifica, transaccion, esquema}] en orden de registro. `grupos`: str o lista."""
    if isinstance(grupos, str):
        grupos = [grupos]
    return [{"nombre": h.nombre, "grupo": h.grupo, "descripcion": h.descripcion, "modifica": h.modifica,
             "transaccion": h.transaccion,
             "esquema": h.esquema} for h in _CATALOGO.values() if grupos is None or h.grupo in grupos]


# ---------------------------------------------------------------- validación de argumentos
class _NoCoincide(Exception):
    pass


def _sin_comillas(texto):
    """'"60 mm"' → '60 mm'. Algunos agentes mandan la expresión entre comillas dentro del JSON (visto en la prueba
    real con Claude Code del 2026-10-09: 12 create_parameter fallaron así). Unas comillas que envuelven TODA la
    expresión nunca son válidas, así que sacarlas no cambia el significado de nada."""
    t = texto.strip()
    if len(t) >= 2 and t[0] == t[-1] and t[0] in "\"'":
        return t[1:-1].strip()
    return texto


_ENTERO = re.compile(r"-?\d+")
_FLOTANTE = re.compile(r"-?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?")


def _numero_de_texto(valor, t):
    """B-57: algunos clientes mandan los números OPCIONALES como texto («set_marker {position: 1}» llegó como '1';
    `float | None`, `int | None`). Solo se aplica donde el texto NO es una alternativa válida del tipo (los Expr,
    `float | str`, quedan intactos). Si no es un número limpio, se devuelve igual y el error lo da la rama que
    corresponda."""
    texto = valor.strip()
    patron = _ENTERO if t is int else _FLOTANTE
    if patron.fullmatch(texto):
        return int(texto) if t is int else float(texto)
    return valor


def _convertir(valor, t):
    """Valida `valor` contra el tipo `t` y lo normaliza (int → float, 2.0 → 2, '1' → 1 cuando el texto no es
    una alternativa válida del tipo). Lanza _NoCoincide."""
    if t is typing.Any:
        return valor
    if t is type(None):
        if valor is None:
            return None
        raise _NoCoincide
    if t is bool:
        if isinstance(valor, bool):
            return valor
        raise _NoCoincide
    if t is int:
        if isinstance(valor, int) and not isinstance(valor, bool):
            return valor
        if isinstance(valor, float) and valor.is_integer():
            return int(valor)
        raise _NoCoincide
    if t is float:
        if isinstance(valor, (int, float)) and not isinstance(valor, bool):
            try:
                return float(valor)
            except OverflowError:       # B-1398: un entero de 400 cifras cae como «1e999» (infinito), no como falla interna
                return float("inf") if valor > 0 else float("-inf")
        raise _NoCoincide
    if t is str:
        if isinstance(valor, str):
            return valor
        raise _NoCoincide
    origen, args = typing.get_origin(t), typing.get_args(t)
    if origen is Literal:
        if any(valor == a and type(valor) is type(a) for a in args):
            return valor
        raise _NoCoincide
    if origen in (Union, types.UnionType):
        if isinstance(valor, str) and set(args) - {type(None)} == {float, str}:
            valor = _sin_comillas(valor)          # Expr (o Expr | None)
        elif isinstance(valor, str) and str not in args:
            valor = _numero_de_texto(valor, int if int in args else float)   # B-57: «position: '1'»
        for a in args:
            try:
                return _convertir(valor, a)
            except _NoCoincide:
                pass
        raise _NoCoincide
    if t is list or origen is list:
        if not isinstance(valor, (list, tuple)):
            raise _NoCoincide
        return [_convertir(v, args[0]) for v in valor] if args else list(valor)
    if t is dict or origen is dict:
        if not isinstance(valor, dict) or not all(isinstance(k, str) for k in valor):
            raise _NoCoincide
        return {k: _convertir(v, args[1]) for k, v in valor.items()} if args else dict(valor)
    raise _NoCoincide


def _elemento_malo(t, valor):
    """(posición, elemento, tipo esperado) del primer elemento de la lista `valor` que no cuadra con el tipo de lista
    de `t` (o de una alternativa de `t`); None si `valor` no es una lista o si todos cuadran."""
    if not isinstance(valor, (list, tuple)):
        return None
    for alternativa in typing.get_args(t) if typing.get_origin(t) in (Union, types.UnionType) else (t,):
        args = typing.get_args(alternativa)
        if typing.get_origin(alternativa) is list and args:
            for i, el in enumerate(valor):
                try:
                    _convertir(el, args[0])
                except _NoCoincide:
                    anidado = _elemento_malo(args[0], el)         # [[0, "a"]]: lo malo es "a", no la lista
                    if anidado:
                        return f"{i} › {anidado[0]}", anidado[1], anidado[2]
                    esperado = _esquema_tipo(args[0])
                    return i, el, esperado.get("enum") or esperado.get("type") or esperado.get("anyOf") or "otro tipo"
    return None


def _firma(h):
    partes = []
    for nombre, prop in h.esquema["properties"].items():
        tipo = prop.get("type") or "any"
        tipo = "|".join(tipo) if isinstance(tipo, list) else tipo
        partes.append(f"{nombre}: {tipo}" + ("" if nombre in h.esquema["required"] else f" = {prop['default']!r}"))
    return f"{h.nombre}(" + ", ".join(partes) + ")"


def _argumentos(h, args):
    if args is None:
        args = {}
    if not isinstance(args, dict):
        raise error("INVALID_ARGUMENTS", "Los argumentos tienen que ser un objeto JSON (dict).", f"Firma: {_firma(h)}")
    validos = list(h.tipos)
    desconocidos = [str(k)[:60] for k in itertools.islice((k for k in args if k not in h.tipos), 10)]    # 2 M de claves: solo las 10 primeras
    if desconocidos:
        parecidos = [f"«{k}» → «{c[0]}»" for k in desconocidos if (c := cercanos(k, validos, 1, 0.5))]
        pistas = [f"¿Quisiste decir {', '.join(parecidos)}?"] if parecidos else []     # H-49: body frente a bodies
        raise error("INVALID_ARGUMENTS", f"Argumentos desconocidos para {h.nombre}: {', '.join(desconocidos)}.",
                    *pistas, f"Argumentos válidos: {', '.join(validos) or '(ninguno)'}.", f"Firma: {_firma(h)}")
    faltan = [k for k in h.esquema["required"] if k not in args]
    if faltan:
        raise error("INVALID_ARGUMENTS", f"Faltan argumentos obligatorios de {h.nombre}: {', '.join(faltan)}.",
                    f"Firma: {_firma(h)}")
    kwargs = {}
    for k, v in args.items():
        if exceso := _demasiado_grande(v):      # barato y antes de recorrerlo con _convertir
            raise error("INVALID_ARGUMENTS", f"'{k}' {exceso}.",
                        "Mandalo en tandas, o guardá con save_document y abrí con open_document (una malla: insert_file).",
                        f"Firma: {_firma(h)}")
        try:
            kwargs[k] = _convertir(v, h.tipos[k])
            if isinstance(kwargs[k], float) and not math.isfinite(kwargs[k]):      # T-23: nan o inf, antes de que llegue a una expresión
                raise error("INVALID_ARGUMENTS", f"'{k}' no es un número válido (recibió {kwargs[k]:g}): tiene que ser un "
                                                 "número finito.", f"Firma: {_firma(h)}")
        except _NoCoincide:
            esperado = h.esquema["properties"][k]
            esperado = esperado.get("enum") or esperado.get("type") or esperado.get("anyOf")
            malo = _elemento_malo(h.tipos[k], v)
            if malo:        # la lista sí es una lista: lo que no sirve es uno de sus elementos
                raise error("INVALID_ARGUMENTS", f"Tipo incorrecto en '{k}': el elemento {malo[0]} ({_corto.repr(malo[1])}) no es "
                            f"{malo[2]}.", f"Argumentos válidos: {', '.join(validos)}.", f"Firma: {_firma(h)}") from None
            raise error("INVALID_ARGUMENTS", f"Tipo incorrecto en '{k}': {_corto.repr(v)} no es {esperado}.",
                        f"Argumentos válidos: {', '.join(validos)}.", f"Firma: {_firma(h)}") from None
    return kwargs


def _demasiado_grande(v):
    """Por qué `v` no entra (texto para el mensaje) o "" si entra: pasa de TOPE_ELEMENTOS_ARGUMENTO (suma del largo de todas
    sus listas y dicts), trae un texto de más de TOPE_TEXTO_ARGUMENTO letras o anida más de TOPE_HONDURA_ARGUMENTO niveles.
    Corta apenas se pasa: no recorre una lista de millones de filas."""
    exceso_texto = f"pasa de {TOPE_TEXTO_ARGUMENTO} letras"
    if isinstance(v, str):
        return exceso_texto if len(v) > TOPE_TEXTO_ARGUMENTO else ""
    pendientes, total = [(v, 1)], 0
    while pendientes:
        x, nivel = pendientes.pop()
        if not isinstance(x, (list, tuple, dict)):
            continue
        total += len(x)
        if total > TOPE_ELEMENTOS_ARGUMENTO:            # lo barato primero: el largo, antes de mirar adentro
            return f"pasa de {TOPE_ELEMENTOS_ARGUMENTO} elementos"
        if nivel > TOPE_HONDURA_ARGUMENTO:
            return f"tiene más de {TOPE_HONDURA_ARGUMENTO} niveles de anidado"
        for y in (x.values() if isinstance(x, dict) else x):
            if isinstance(y, str):
                if len(y) > TOPE_TEXTO_ARGUMENTO:
                    return exceso_texto
            elif isinstance(y, (list, tuple, dict)):
                pendientes.append((y, nivel + 1))
    return ""


# ---------------------------------------------------------------- llamada
def _a_json(x):
    """Normaliza el resultado a tipos JSON (numpy, tuplas, Path, sets). Las `Imagen` quedan tal cual."""
    if isinstance(x, dict):
        return {str(k): _a_json(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_a_json(v) for v in x]
    if isinstance(x, (set, frozenset)):
        return sorted(_a_json(v) for v in x)
    if isinstance(x, Path):
        return str(x)
    if hasattr(x, "tolist") and not isinstance(x, Imagen):   # numpy: escalares y arreglos
        return _a_json(x.tolist())
    return x


_CITADO = re.compile(r"'([^']+)'|«([^»]+)»")


def _textos(valor):
    """Los textos de un argumento: él mismo y los de sus listas y dicts, a cualquier hondura (sin recursión)."""
    pendientes = [valor]
    while pendientes:
        x = pendientes.pop()
        if isinstance(x, str):
            yield x.strip()
        elif isinstance(x, dict):
            pendientes.extend(x.values())
        elif isinstance(x, (list, tuple)):
            pendientes.extend(x)


def _nombrar_argumento(e, kwargs):
    """B-304: «No existe el cuerpo 'Foo'» no decía de cuál argumento salió «Foo». Un error de «no existe» (o la
    referencia sin nombre de la construcción) que cita un texto que vino en un solo argumento de la llamada lo nombra.
    Lo hace acá, una vez, y no cada herramienta (`sesion.paso`, `sesion.cuerpo`, `_buscar` y `_referencia` no ven los
    argumentos)."""
    if len(e.mensaje) > TOPE_MENSAJE_ERROR:        # un valor enorme citado muchas veces: buscarlo en cada argumento cuelga la llamada
        return
    if not ((e.error_kind.endswith("_NOT_FOUND") and e.mensaje.startswith("No existe"))
            or (e.error_kind == "INVALID_ARGUMENTS" and "«referencia»" in e.mensaje)):
        return
    for citado in (a or b for a, b in _CITADO.findall(e.mensaje)[:5]):
        nombres = [k for k, v in kwargs.items() if citado in _textos(v)]
        if any(f"«{n}»" in e.mensaje for n in nombres):
            return
        if len(nombres) == 1:
            if "«referencia»" in e.mensaje:
                e.mensaje = e.mensaje.replace("«referencia»", f"«{nombres[0]}»", 1)
            else:
                e.mensaje = e.mensaje.rstrip(".") + f" (argumento «{nombres[0]}»)."
            e.args = (e.mensaje,)
            return


def llamar(sesion, nombre, args=None):
    """Ejecuta una herramienta del catálogo. Nunca lanza: los errores vuelven como dict con error_kind."""
    kwargs = {}
    try:
        h = _CATALOGO.get(nombre) if isinstance(nombre, str) else None
        if h is None:
            parecidas = cercanos(str(nombre), list(_CATALOGO), n=3)
            raise error("UNKNOWN_TOOL", f"No existe la herramienta '{nombre}'.",
                        *([f"¿Quisiste decir: {', '.join(parecidas)}?"] if parecidas else []))
        if (apagada := deshabilitado.entrada(nombre)) is not None:       # P-169: lo que no funciona se rechaza con el ID
            raise error("FEATURE_DISABLED", f"'{nombre}' está deshabilitada: {apagada[0]} ({apagada[1]}).")
        kwargs = _argumentos(h, args)
        # Solo la llamada de afuera empieza la lista de avisos: una anidada (llamar dentro de execute_code)
        # devuelve los suyos sin borrar los que ya juntaron las anteriores. Cada llamada devuelve sus avisos sin
        # repetir: la transacción de adentro y la de afuera informan el mismo paso nuevo.
        anidadas = getattr(sesion, "_llamadas", 0)
        if not anidadas:
            sesion.avisos = []
        desde = len(sesion.avisos)
        sesion._llamadas, fija = anidadas + 1, getattr(sesion, "_huella_fija", None)
        sesion._huella_fija = None if h.modifica else []      # FL-12: lo que no modifica calcula la huella una vez
        doc = sesion.doc
        de_otra = doc.calculado_con      # B-2470
        try:
            if h.transaccion:
                with sesion.transaccion():
                    resultado = h.funcion(sesion, **kwargs)
                if not anidadas:
                    sesion.autoguardar_si_toca()        # B-509: fuera de la transacción, como el temporizador de la ventana
            else:
                resultado = h.funcion(sesion, **kwargs)
        finally:
            sesion._llamadas, sesion._huella_fija = anidadas, fija
        if de_otra and doc is sesion.doc and doc.calculado_con is None and nombre != "recompute_all":
            sesion.avisar(f"El diseño venía calculado con OmniCAD {de_otra[0]}: se recalculó entero antes del cambio.")
        return {"ok": True, "result": _a_json(resultado), "avisos": list(dict.fromkeys(sesion.avisos[desde:]))}
    except CalculoDiferido:
        raise       # B-893: no es un error; la transacción ya volvió atrás y la ventana lo calcula aparte y repite
    except Exception as e:  # noqa: BLE001 — contrato: llamar nunca lanza
        # No se pasan args ni resultados: pueden ser chat, código o contenido de un archivo.
        registrar_error(e, origen="api", comando=nombre if isinstance(nombre, str) and nombre in _CATALOGO else "desconocido")
        if isinstance(e, ErrorAPI):
            _nombrar_argumento(e, kwargs)
        resultado = traducir(e).a_dict()
        if len(resultado["mensaje"]) > TOPE_MENSAJE_ERROR:        # un solo lugar para todos los ecos de un valor enorme
            resultado["mensaje"] = resultado["mensaje"][:TOPE_MENSAJE_ERROR] + "…"
        return resultado
