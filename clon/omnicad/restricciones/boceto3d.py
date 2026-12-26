# -*- coding: utf-8 -*-
"""
Boceto 3D de Fusion («3D Sketch» de la paleta de boceto [SKT-3D-SKETCH, SKT-CREATE-3D-SKETCH,
SKT-REF-3D-SKETCH-SUPPORTED-CMD, SKT-REF-3D-SKETCH-SUPPORTED-CONSTRAINT]): curvas fuera del plano del boceto, para
rutas de barrido, solevaciones y tuberías. Vive DENTRO del boceto 2D (`Boceto.geo3d`), como en Fusion, y comparte su
numeración de ids.

Coordenadas del boceto (mm): x, y sobre el plano y z a lo largo de su normal; en un boceto sobre XY son las del mundo.
`Boceto.geo3d` es un dict JSON (vacío si el boceto no tiene nada en 3D):
  puntos {id: [x, y, z]},
  curvas {id: {"tipo", "puntos": [ids], "construccion": bool, ...}} con tipo
    linea [inicio, fin] · spline [puntos de paso] (+ "cerrada"), o [polos] + "nudos", "grado", "pesos" (B-619b: la
    B-spline exacta de Include 3D Geometry o Isoparametric Curve) · arco [inicio, paso, fin] ·
    circulo [centro] + "radio", "normal" · elipse [centro] + "eje_mayor" (vector), "radio_menor", "normal" ·
    conica [inicio, vértice, fin] + "rho" · texto [origen] + "texto", "altura", "fuente", "u", "v" (ejes del texto);
    "origen" (opcional) anota de qué selección salió una curva de Intersection Curve / Project To Surface,
  restricciones {id: {"tipo", "entidades", "eje"?}}, cotas {id: {"entidades", "expresion", "tipo"?: "angulo", "al_reves"?: true}} (`medir_angulo`).
Las herramientas de Fusion en 3D son Línea, Arco, Spline, Rectángulo, Círculo, Elipse, Punto, Texto y Cónica; las
restricciones, Horizontal/Vertical (acá «eje»), Coincidente, Tangente, Igual, Paralela, Perpendicular, Fijo, Punto medio,
Concéntrica y Colineal. Cotas: distancia 3D entre dos puntos, largo de una línea y ángulo entre dos líneas. El solver es
propio (mínimos cuadrados de scipy), aparte del solver 2D: mueve PUNTOS; radios, normales y ejes de círculos, elipses y
textos son datos (los cambian mover/rotar/escalar). Un punto sobre una curva y dos curvas tangentes sin extremo común
suman parámetros auxiliares de contacto, que se estiman en cada resolución (`Curva`, `_contacto`), como en el solver 2D.
"""
import math
from dataclasses import dataclass

import numpy as np

from ..nucleo import curvas3d
from ..nucleo import geometria as geo
from .boceto import MEDIDA_MAXIMA, ErrorBoceto, puntos_primitiva
from .boceto_entidades import largo_de_aviso

EJES = {"x": (1.0, 0.0, 0.0), "y": (0.0, 1.0, 0.0), "z": (0.0, 0.0, 1.0)}
TIPOS_RESTRICCION = ("coincidente", "eje", "paralela", "perpendicular", "tangente", "igual", "punto_medio", "fijo",
                     "concentrica", "colineal")
CON_CENTRO = ("arco", "circulo", "elipse")
_CON_EXTREMOS = ("linea", "arco", "conica", "spline")
_TOL = 1e-6
_YA_CUMPLE = 1e-10           # mm: un grupo con residuos así no se vuelve a resolver (BOC-82)
_ESCALA_TANGENTE = 10.0     # mm: convierte el seno del ángulo en un residuo comparable a una distancia


def datos(b):
    """El `geo3d` del boceto con sus cuatro tablas (las crea al primer uso)."""
    for clave in ("puntos", "curvas", "restricciones", "cotas"):
        b.geo3d.setdefault(clave, {})
    return b.geo3d


def _xyz(p):
    try:
        x, y, z = (float(v) for v in p)
    except (TypeError, ValueError) as e:
        raise ErrorBoceto(f"Un punto 3D es [x, y, z]: llegó {p!r}.") from e
    if not all(math.isfinite(v) for v in (x, y, z)):
        raise ErrorBoceto(f"Coordenadas finitas: llegó {p!r}.")
    if any(abs(v) > MEDIDA_MAXIMA for v in (x, y, z)):     # B-702: el mismo tope que las cotas, 1 km
        raise ErrorBoceto(f"Máximo {largo_de_aviso(MEDIDA_MAXIMA, f'{MEDIDA_MAXIMA:,.0f}')} de coordenada.".replace(",", "."))
    return [x, y, z]


def _unitario(v, nombre):
    v = np.array(_xyz(v))
    n = float(np.linalg.norm(v))
    if n < 1e-12:
        raise ErrorBoceto(f"{nombre} no puede ser el vector nulo.")
    return v / n


def _positivo(v, nombre):
    try:
        v = float(v)
    except (TypeError, ValueError) as e:
        raise ErrorBoceto(f"{nombre} tiene que ser un número.") from e
    if not (math.isfinite(v) and v > 0):
        raise ErrorBoceto(f"{nombre} debe ser > 0 (llegó {v:g}).")
    if v > MEDIDA_MAXIMA:                                   # B-1921: el mismo tope que las cotas y las coordenadas
        raise ErrorBoceto(f"{nombre}: máximo 1 km.")
    return v


def _lista(v):
    return [float(c) + 0.0 for c in v]


def tipo_de(b, ident):
    """'punto' o el tipo de la curva; ErrorBoceto si el id no es de la geometría 3D."""
    g = datos(b)
    if ident in g["puntos"]:
        return "punto"
    if ident in g["curvas"]:
        return g["curvas"][ident]["tipo"]
    raise ErrorBoceto(f"No existe la entidad 3D {ident}.")


# ---------------------------------------------------------------- creación
def agregar_punto(b, p, unir=True):
    """Punto 3D; con `unir`, si ya hay uno en ese lugar se reusa (así las curvas dibujadas seguidas se encadenan)."""
    p = _xyz(p)
    g = datos(b)
    if unir:
        for pid, q in g["puntos"].items():
            if math.dist(p, q) < _TOL:
                return pid
    pid = b._nuevo_id()
    g["puntos"][pid] = p
    return pid


def _curva(b, tipo, pts, construccion, solo_extremos=False, **extra):
    """Con `solo_extremos`, los puntos del medio no se unen a los que ya hay (polos de una spline de control)."""
    g = datos(b)
    pts = [_xyz(p) for p in pts]              # B-702: se validan todos antes de crear alguno
    ids = [agregar_punto(b, p, not solo_extremos or i in (0, len(pts) - 1)) for i, p in enumerate(pts)]
    if any(a == c for a, c in zip(ids, ids[1:], strict=False)):
        raise ErrorBoceto("Dos puntos seguidos de la curva coinciden.")
    cid = b._nuevo_id()
    g["curvas"][cid] = {"tipo": tipo, "puntos": ids, "construccion": bool(construccion), **extra}
    return cid


def agregar_linea(b, p, q, construccion=False):
    return _curva(b, "linea", [p, q], construccion)


def agregar_spline(b, pts, construccion=False, cerrada=False):
    """Spline de ajuste 3D: pasa por todos los puntos (al menos dos); `cerrada` la cierra suave sobre el primero."""
    pts = list(pts)
    if len(pts) < (3 if cerrada else 2):
        raise ErrorBoceto("Spline cerrada: 3 puntos; abierta: 2.")
    return _curva(b, "spline", pts, construccion, **({"cerrada": True} if cerrada else {}))


def agregar_arco(b, inicio, paso, fin, construccion=False):
    """Arco de 3 puntos (3D Sketch › Arco): de `inicio` a `fin` pasando por `paso`."""
    a, m, c = (np.array(_xyz(p)) for p in (inicio, paso, fin))
    if np.linalg.norm(_cruz(m - a, c - a)) < _TOL * max(1.0, np.linalg.norm(c - a)) ** 2:
        raise ErrorBoceto("Puntos del arco alineados: no hay círculo.")
    return _curva(b, "arco", [a, m, c], construccion)


def agregar_circulo(b, centro, radio, normal=(0, 0, 1), construccion=False):
    """Círculo 3D (3D Sketch › Círculo) de centro y radio, en el plano perpendicular a `normal`."""
    return _curva(b, "circulo", [centro], construccion, radio=_positivo(radio, "El radio"),
                  normal=_lista(_unitario(normal, "La normal")))


def agregar_elipse(b, centro, eje_mayor, radio_menor, normal=(0, 0, 1), construccion=False):
    """Elipse 3D: `eje_mayor` es el vector del centro al extremo del eje mayor (perpendicular a `normal`)."""
    n, e = _unitario(normal, "La normal"), np.array(_xyz(eje_mayor))
    if np.linalg.norm(e) < _TOL:
        raise ErrorBoceto("El eje mayor de la elipse no puede medir 0.")
    if abs(float(e @ n)) > 1e-9 * np.linalg.norm(e):
        raise ErrorBoceto("Elipse: eje mayor perpendicular a su normal.")
    return _curva(b, "elipse", [centro], construccion, eje_mayor=_lista(e),
                  radio_menor=_positivo(radio_menor, "El radio menor"), normal=_lista(n))


def agregar_conica(b, inicio, vertice, fin, rho=0.5, construccion=False):
    """Curva cónica 3D: extremos, vértice (cruce de las tangentes) y rho (0 < rho < 1; 0,5 = parábola)."""
    try:
        rho = float(rho)
    except (TypeError, ValueError) as e:
        raise ErrorBoceto("rho tiene que ser un número entre 0 y 1.") from e
    if not 0 < rho < 1:
        raise ErrorBoceto(f"rho debe estar entre 0 y 1 (llegó {rho:g}).")
    a, v, c = (np.array(_xyz(p)) for p in (inicio, vertice, fin))
    if np.linalg.norm(_cruz(v - a, c - a)) < _TOL:
        raise ErrorBoceto("Vértice de la cónica alineado con extremos.")
    return _curva(b, "conica", [a, v, c], construccion, rho=rho)


def _base(u, v):
    """(u, v) ortonormales del plano de la tríada (v se endereza perpendicular a u)."""
    u = _unitario(u, "El eje x del plano")
    v = np.array(_xyz(v)) - np.dot(_xyz(v), u) * u
    return u, _unitario(v, "El eje y del plano (paralelo al x)")


def agregar_rectangulo(b, esquina, opuesta, u=(1, 0, 0), v=(0, 1, 0), construccion=False):
    """Rectángulo de 2 puntos en el plano (u, v) que pasa por `esquina` (la opuesta se proyecta a ese plano): cuatro
    líneas encadenadas con perpendicular y dos paralelas, como el de Fusion. Devuelve los ids de las líneas."""
    u, v = _base(u, v)
    p0 = np.array(_xyz(esquina))
    d = np.array(_xyz(opuesta)) - p0
    ancho, alto = float(d @ u), float(d @ v)
    if abs(ancho) < _TOL or abs(alto) < _TOL:
        raise ErrorBoceto("El rectángulo necesita ancho y alto > 0.")
    esquinas = [p0, p0 + ancho * u, p0 + ancho * u + alto * v, p0 + alto * v]
    lineas = [agregar_linea(b, esquinas[i], esquinas[(i + 1) % 4], construccion) for i in range(4)]
    agregar_restriccion(b, "perpendicular", lineas[:2])
    agregar_restriccion(b, "paralela", [lineas[0], lineas[2]])
    agregar_restriccion(b, "paralela", [lineas[1], lineas[3]])
    return lineas


def _contornos(texto, altura, fuente, altura_a=True):
    """`altura_a`: ver `Texto.altura_a` del boceto plano; False en las recetas anteriores."""
    from ..nucleo import fuentes
    try:
        tamano = fuentes.tamano_fuente(fuente, altura) if altura_a else altura
        return [puntos_primitiva(p) for p in fuentes.contornos_texto(texto, fuente, tamano)]
    except fuentes.ErrorFuente as e:
        raise ErrorBoceto(str(e)) from e


def agregar_texto(b, origen, texto, altura, u=(1, 0, 0), v=(0, 1, 0), fuente="Arial", construccion=False):
    """Texto 3D (3D Sketch › Texto): una línea de texto con la base en `origen`, a lo largo de `u` y hacia arriba
    según `v` (el plano de la tríada). Sus contornos se dibujan como polilíneas."""
    if not isinstance(texto, str) or not texto.strip():
        raise ErrorBoceto("Escribí el texto (no puede quedar vacío).")
    altura = _positivo(altura, "La altura del texto")
    u, v = _base(u, v)
    if not _contornos(texto, altura, fuente):
        raise ErrorBoceto(f"Sin contornos en «{fuente}» para «{texto}».")
    return _curva(b, "texto", [origen], construccion, texto=texto, altura=altura, fuente=str(fuente),
                  u=_lista(u), v=_lista(v), altura_a=True)


_CURVAS = ("linea", "arco", "circulo", "elipse", "conica", "spline")
_FIRMAS = {"coincidente": ({"punto", "punto"}, *({"punto", c} for c in _CURVAS)), "eje": ({"linea"},),
           "paralela": ({"linea"},), "perpendicular": ({"linea"},), "igual": ({"linea"},), "colineal": ({"linea"},),
           "tangente": tuple({a, c} for a in _CURVAS for c in _CURVAS if {a, c} != {"linea"}),
           "punto_medio": ({"punto", "linea"},)}
_CANTIDAD = {"eje": 1}
_TEXTO_FIRMA = {"coincidente": "dos puntos o un punto y una curva", "tangente": "dos curvas (no dos líneas)"}


def agregar_restriccion(b, tipo, entidades, eje=None):
    if tipo not in TIPOS_RESTRICCION:
        raise ErrorBoceto(f"Restricción 3D: {tipo!r} (valen {', '.join(TIPOS_RESTRICCION)}).")
    entidades = list(entidades)
    tipos = [tipo_de(b, e) for e in entidades]
    distintas = len(set(entidades)) == len(entidades)
    if tipo == "fijo":
        if not entidades:
            raise ErrorBoceto("Fijar necesita al menos una entidad.")
    elif tipo == "concentrica":
        if len(entidades) != 2 or not distintas or not set(tipos) <= set(CON_CENTRO):
            raise ErrorBoceto(f"Concéntrica: arco/círculo/elipse ({'+'.join(tipos)}).")
    elif len(entidades) != _CANTIDAD.get(tipo, 2) or set(tipos) not in _FIRMAS[tipo] or not distintas:
        esperado = _TEXTO_FIRMA.get(tipo) or " o ".join("+".join(sorted(f)) for f in _FIRMAS[tipo])
        raise ErrorBoceto(f"{tipo}: {esperado} (llegó {'+'.join(tipos)}).")
    datos_r = {"tipo": tipo, "entidades": entidades}
    if tipo == "eje":
        if eje not in EJES:
            raise ErrorBoceto(f"El eje debe ser x, y o z (llegó {eje!r}).")
        datos_r["eje"] = eje
    if tipo == "tangente" and set(tipos) <= {"linea", "spline"} and _comun(datos(b), *entidades) is None:
        raise ErrorBoceto("Tangencia: la spline debe tocar "
                          "un extremo.")
    rid = b._nuevo_id()
    datos(b)["restricciones"][rid] = datos_r
    return rid


def agregar_si_cumple(b, tipo, entidades, valores, eje=None):
    """Agrega la restricción solo si la geometría YA la cumple (el solver no mueve ningún punto), para que una ayuda de
    dibujo deje su restricción sin arrastrar lo que ya está bien puesto. Devuelve su id, o None si no hace falta
    (ya estaba), no se puede (la restricción no admite esas entidades) o la geometría no la cumple."""
    g = datos(b)
    if any(r["tipo"] == tipo and set(r["entidades"]) == set(entidades) for r in g["restricciones"].values()):
        return None
    antes = {k: list(v) for k, v in g["puntos"].items()}
    try:
        rid = agregar_restriccion(b, tipo, entidades, eje)
    except ErrorBoceto:
        return None
    if resolver(b, valores).ok and all(math.dist(g["puntos"][k], v) < 1e-7 for k, v in antes.items()):
        return rid
    del g["restricciones"][rid]
    g["puntos"].update(antes)
    return None


def aplicar_uniones(b, uniones, punto, linea, valores):
    """Deja en `b` las restricciones de `inferencia3d.uniones`: las de `uniones["punto"]` con el punto `punto` y las de
    `uniones["curva"]` con la línea `linea` (None si no hay). Cada una se agrega solo si ya se cumple (`agregar_si_cumple`).
    Devuelve cuántas quedaron."""
    g, n = datos(b), 0
    for tipo, destino in uniones.get("punto", ()):
        if punto in g["puntos"] and destino in g["curvas"]:
            n += agregar_si_cumple(b, tipo, [punto, destino], valores) is not None
    for tipo, destino in uniones.get("curva", ()) if linea in g["curvas"] else ():
        if tipo == "eje":
            a, c = (np.array(g["puntos"][i], float) for i in g["curvas"][linea]["puntos"])
            d = (c - a) / max(float(np.linalg.norm(c - a)), 1e-12)
            eje = next((k for k, e in EJES.items() if abs(abs(float(d @ np.array(e))) - 1.0) < 1e-9), None)
            n += eje is not None and agregar_si_cumple(b, "eje", [linea], valores, eje) is not None
        elif destino in g["curvas"]:
            n += agregar_si_cumple(b, tipo, [linea, destino], valores) is not None
    return n


def punta_comun(g, a, c):
    """(índice en `a`, índice en `c`: 0 o -1) de la punta que comparten las líneas (el mismo punto o dos coincidentes), o
    None."""
    pa, pc = g["curvas"][a]["puntos"], g["curvas"][c]["puntos"]
    unidos = [set(r["entidades"]) for r in g["restricciones"].values() if r["tipo"] == "coincidente"]
    return next(((i, j) for i in (0, -1) for j in (0, -1) if pa[i] == pc[j] or {pa[i], pc[j]} in unidos), None)


def al_reves(g, a, c):
    """B-2380: ¿de la punta común de las líneas `a` y `c` una sale y la otra llega, según se dibujaron? Entonces la
    esquina que se ve es el suplemento del ángulo entre sus sentidos. Sin punta común, False."""
    comun = punta_comun(g, a, c)
    return comun is not None and comun[0] != comun[1]


def medir_angulo(g, P, a, c, reves):
    """El ángulo (radianes) de la cota entre las líneas `a` y `c`: la única medida, para el solver y la ventana. `reves`:
    la marca "al_reves" de la cota (`al_reves` al crearla); una guardada sin ella mide entre los sentidos, como siempre."""
    u, w = (d / max(np.linalg.norm(d), 1e-12) for d in
            (P[g["curvas"][k]["puntos"][-1]] - P[g["curvas"][k]["puntos"][0]] for k in (a, c)))
    return math.atan2(np.linalg.norm(_cruz(u, w)), float(u @ (-w if reves else w)))


def agregar_cota(b, entidades, expresion, tipo="distancia"):
    """Cota 3D: distancia entre dos puntos o largo de una línea (`tipo` distancia), o ángulo entre dos líneas
    (`tipo` angulo, en grados: la esquina que se ve desde la punta común). `expresion`: texto (puede usar parámetros)."""
    entidades = list(entidades)
    tipos = [tipo_de(b, e) for e in entidades]
    if tipo == "angulo":
        if tipos != ["linea", "linea"] or entidades[0] == entidades[1]:
            raise ErrorBoceto("La cota angular 3D mide un ángulo.")
    elif tipos not in (["linea"], ["punto", "punto"]):
        raise ErrorBoceto("La cota 3D mide largo o distancia.")
    kid = b._nuevo_id()
    datos(b)["cotas"][kid] = {"entidades": entidades, "expresion": str(expresion),
                              **({"tipo": "angulo"} if tipo == "angulo" else {}),
                              **({"al_reves": True} if tipo == "angulo" and al_reves(datos(b), *entidades) else {})}
    return kid


def borrar(b, ids):
    """Borra entidades, restricciones o cotas 3D. Con una curva se van sus restricciones y cotas y los puntos que
    ninguna otra curva usa; con un punto, las curvas que lo usan. Devuelve los ids borrados."""
    g = datos(b)
    todos = set(g["puntos"]) | set(g["curvas"]) | set(g["restricciones"]) | set(g["cotas"])
    faltan = [i for i in ids if i not in todos]
    if faltan:
        raise ErrorBoceto(f"No existen las entidades 3D {faltan}.")
    borrar_ids = set(ids)
    borrar_ids |= {c for c, d in g["curvas"].items() if borrar_ids & set(d["puntos"])}
    usados = {p for c, d in g["curvas"].items() if c not in borrar_ids for p in d["puntos"]}
    borrar_ids |= {p for c in borrar_ids & set(g["curvas"]) for p in g["curvas"][c]["puntos"] if p not in usados}
    for tabla in ("restricciones", "cotas"):
        borrar_ids |= {k for k, d in g[tabla].items() if borrar_ids & set(d["entidades"])}
    for tabla in ("puntos", "curvas", "restricciones", "cotas"):
        for k in borrar_ids & set(g[tabla]):
            del g[tabla][k]
    for k in borrar_ids & set(g.get("vinculos", ())):
        del g["vinculos"][k]
    if "vinculos" in g and not g["vinculos"]:
        del g["vinculos"]
    return sorted(borrar_ids)


def vincular_punto(b, pid, origen):
    """Incluir geometría 3D (H-79): el punto 3D `pid` sigue al vértice de `origen` ({"tool": "include_3d", "refs":
    [referencia del vértice]}) cuando el modelo cambia (`OpBoceto._seguir_al_modelo`)."""
    datos(b).setdefault("vinculos", {})[pid] = origen


def soltar_del_modelo(b, pids):
    """Lo que se movió a mano (los puntos `pids`) deja de seguir al modelo, como en Fusion: si no, el próximo recálculo
    (`OpBoceto._seguir_al_modelo`) lo devuelve a donde estaba. Las curvas que tocan esos puntos pierden su `origen`."""
    g, pids = datos(b), set(pids)
    for c in g["curvas"].values():
        if pids.intersection(c["puntos"]):
            c.pop("origen", None)
    for p in pids & set(g.get("vinculos", ())):
        del g["vinculos"][p]
    if "vinculos" in g and not g["vinculos"]:
        del g["vinculos"]


def transformar(b, ids, matriz, traslacion=(0, 0, 0), centro=(0, 0, 0), copiar=False):
    """Mover / rotar / escalar (y con `copiar`, copiar) entidades 3D: p' = centro + matriz·(p − centro) + traslación.
    `matriz` es una semejanza (giro × escala uniforme). Las curvas se llevan sus puntos; radios, alturas, normales y
    ejes se transforman con ellas. Devuelve los ids transformados (los nuevos si se copió)."""
    m = np.asarray(matriz, float)
    det = float(np.linalg.det(m)) if m.shape == (3, 3) else 0.0
    if not det > 1e-12:
        raise ErrorBoceto("Transformación: giro con escala positiva.")
    escala = det ** (1 / 3)
    giro = m / escala
    c0, t = np.array(_xyz(centro)), np.array(_xyz(traslacion))
    g = datos(b)
    faltan = [i for i in ids if i not in g["puntos"] and i not in g["curvas"]]
    if faltan or not ids:
        raise ErrorBoceto(f"No existen las entidades 3D {faltan}." if faltan else "Elegí qué transformar.")
    curvas = [i for i in ids if i in g["curvas"]]
    puntos = list(dict.fromkeys([p for c in curvas for p in g["curvas"][c]["puntos"]]
                                + [i for i in ids if i in g["puntos"]]))
    nuevo = {p: _lista(c0 + m @ (np.array(g["puntos"][p]) - c0) + t) for p in puntos}
    mapa = {p: agregar_punto(b, nuevo[p], unir=False) for p in puntos} if copiar else {p: p for p in puntos}
    if not copiar:
        for p in puntos:
            g["puntos"][p] = nuevo[p]
        soltar_del_modelo(b, puntos)
    salida = []
    for cid in curvas:
        c = dict(g["curvas"][cid], puntos=[mapa[p] for p in g["curvas"][cid]["puntos"]])
        c.pop("origen", None)                       # movida, ya no es la curva que dejó la intersección
        for clave in ("radio", "radio_menor", "altura"):
            if clave in c:
                c[clave] = c[clave] * escala
        for clave, mat in (("normal", giro), ("u", giro), ("v", giro), ("eje_mayor", m)):
            if clave in c:
                c[clave] = _lista(mat @ np.array(c[clave]))
        nid = b._nuevo_id() if copiar else cid
        g["curvas"][nid] = c
        salida.append(nid)
    return salida + [mapa[i] for i in ids if i not in curvas]


# ---------------------------------------------------------------- solver
class Resultado3D:
    def __init__(self, ok, gdl, mensaje=""):
        self.ok, self.gdl, self.mensaje = ok, gdl, mensaje


class _Lectura(dict):
    """P que anota qué puntos lee una ecuación y qué parámetros de contacto (`("aux", j)`): con eso el solver separa
    los grupos que no se tocan (BOC-82). Las ecuaciones solo leen `P[clave]` y `P["aux"][j]`."""
    def __init__(self, P):
        super().__init__(P)
        self.leidos = set()

    def __getitem__(self, k):
        self.leidos.add(k)
        v = dict.__getitem__(self, k)
        return _AuxLeido(v, self.leidos) if k == "aux" else v


class _AuxLeido:
    def __init__(self, v, leidos):
        self.v, self.leidos = v, leidos

    def __getitem__(self, j):
        self.leidos.add(("aux", j))
        return self.v[j]


def _grupos(fs, P, libres):
    """[(ecuaciones, columnas de x)] de los grupos independientes: dos ecuaciones van juntas si comparten una incógnita.
    Las que no tocan ninguna (solo geometría fija) quedan en grupos sin columnas."""
    indice = {p: i for i, p in enumerate(libres)}
    padre = {}

    def raiz(k):
        while padre.setdefault(k, k) != k:
            k = padre[k]
        return k
    columnas = []
    for i, f in enumerate(fs):
        L = _Lectura(P)
        f(L)
        cols = [c for k in L.leidos if k != "aux" for c in (
            (3 * indice[k] + j for j in range(3)) if k in indice else
            (3 * len(libres) + k[1],) if isinstance(k, tuple) else ())]
        columnas.append(cols)
        for c in cols:
            padre[raiz(("c", c))] = raiz(("f", i))
        raiz(("f", i))
    grupos = {}
    for i, cols in enumerate(columnas):
        ecs, cs = grupos.setdefault(raiz(("f", i)), ([], set()))
        ecs.append(fs[i])
        cs.update(cols)
    return [(ecs, sorted(cs)) for ecs, cs in grupos.values()]


def _quietos_del_giro(g, a, c, fijos):
    """B-1979 (como B-1690 en 2D): si las líneas `a` y `c` no tienen nada más que su cota de ángulo, los puntos de la más
    vieja, que no se mueven (gira la más nueva, no las dos). Con cualquier otro vínculo, ninguno."""
    lineas = {a, c}
    pts = {p for k in lineas for p in g["curvas"][k]["puntos"]}
    toca = lambda v: bool((pts | lineas) & set(v["entidades"]))  # noqa: E731
    if (pts & fijos
            or any(toca(r) and not (r["tipo"] == "coincidente" and pts.issuperset(r["entidades"]))
                   for r in g["restricciones"].values())
            or any(toca(k) and not (k.get("tipo") == "angulo" and set(k["entidades"]) == lineas)
                   for k in g["cotas"].values())
            or any(i not in lineas and pts.intersection(k["puntos"]) for i, k in g["curvas"].items())
            or set(g["curvas"][max(a, c)]["puntos"]) <= set(g["curvas"][min(a, c)]["puntos"])):  # encimadas
        return set()
    return set(g["curvas"][min(a, c)]["puntos"])


def _largos_a_conservar(g, giros, puntos):
    """B-1979: (punto, punto, largo, peso) de las líneas que la pasada previa de un giro trata de no cambiar, como el 2D
    (`solver._Giro`): las del ángulo, y con menos peso las demás de la parte. La que tiene cota de largo no: manda la cota."""
    from .solver import _PESO_LARGO_AJENO
    del_angulo = {k for par in giros for k in par}
    medidos = [set(k["entidades"]) for k in g["cotas"].values() if k.get("tipo") != "angulo"]
    salida = []
    for i, k in g["curvas"].items():
        ext = k["puntos"]
        if k["tipo"] == "linea" and puntos.intersection(ext) and {i} not in medidos and set(ext) not in medidos:
            a, c = (np.array(g["puntos"][p], float) for p in (ext[0], ext[-1]))
            salida.append((ext[0], ext[-1], float(np.linalg.norm(c - a)), 1.0 if i in del_angulo else _PESO_LARGO_AJENO))
    return salida


def _sacar_del_paralelo(g, P, giros, inicio, columnas, quietos):
    """B-2051: con las dos líneas paralelas o antiparalelas, |u×v| no dice hacia dónde girar y la cota daba conflicto.
    En `inicio` se gira un poco (en XY si se puede) la punta libre de una de las dos; el solver hace el resto."""
    for a, c in giros:
        u, w = (P[g["curvas"][k]["puntos"][-1]] - P[g["curvas"][k]["puntos"][0]] for k in (a, c))
        if np.linalg.norm(_cruz(u, w)) > 1e-6 * np.linalg.norm(u) * np.linalg.norm(w):
            continue
        for linea, otra in ((max(a, c), min(a, c)), (min(a, c), max(a, c))):
            p, q = (g["curvas"][linea]["puntos"][i] for i in (0, -1))
            compartidos = set(g["curvas"][otra]["puntos"])
            gira = next((m for m in (q, p) if m in columnas and m not in quietos | compartidos), None)
            if gira is None:
                continue
            v = P[gira] - P[p if gira == q else q]
            lado = _cruz(np.array([0.0, 0.0, 1.0]), v)
            if np.linalg.norm(lado) < 1e-6 * np.linalg.norm(v):
                lado = _cruz(np.array([1.0, 0.0, 0.0]), v)
            k = columnas[gira]
            inicio[k:k + 3] = P[gira] - v + v * math.cos(0.05) + lado * (np.linalg.norm(v) * math.sin(0.05) / np.linalg.norm(lado))
            break


def puntos_fijos(b):
    g = datos(b)
    fijos = set()
    for r in g["restricciones"].values():
        if r["tipo"] == "fijo":
            for e in r["entidades"]:
                fijos |= {e} if e in g["puntos"] else set(g["curvas"].get(e, {}).get("puntos", ()))
    return fijos


def _circuncentro(a, m, c):
    ab, ac = m - a, c - a
    n = _cruz(ab, ac)
    return a + (_cruz(n, ab) * (ac @ ac) + _cruz(ac, n) * (ab @ ab)) / (2 * max(n @ n, 1e-24))


def _centro(g, P, cid):
    pts = g["curvas"][cid]["puntos"]
    return _circuncentro(*(P[p] for p in pts)) if g["curvas"][cid]["tipo"] == "arco" else P[pts[0]]


def _medida(g, P, cid):
    """Radio de un arco o largo de una línea."""
    pts = g["curvas"][cid]["puntos"]
    return float(np.linalg.norm(P[pts[0]] - (_centro(g, P, cid) if g["curvas"][cid]["tipo"] == "arco" else P[pts[-1]])))


def _cruz(a, c):
    """`np.cross` de dos vectores 3D, sin su sobrecosto (BOC-82: el solver la llama miles de veces por resolución)."""
    return np.array([a[1] * c[2] - a[2] * c[1], a[2] * c[0] - a[0] * c[2], a[0] * c[1] - a[1] * c[0]])


def _P(b):
    return {p: np.array(v, float) for p, v in datos(b)["puntos"].items()}


def centro(b, cid):
    """Centro (coordenadas del boceto) de un arco, círculo o elipse 3D."""
    return _centro(datos(b), _P(b), cid)


@dataclass
class Curva:
    """Una curva 3D como C(t): `f(t)` da (punto, derivada) y [t0, t1] es su tramo dibujado (fuera de él sigue la recta
    o el círculo entero). `marco` = (centro, e1, e2, a, b) en arcos, círculos y elipses: C(t) = centro + a·cos t·e1 +
    b·sin t·e2, y en un arco e1 apunta al inicio."""
    f: object
    t0: float
    t1: float
    marco: tuple | None = None

    def en_tramo(self, t):
        """Si el parámetro `t` cae en lo dibujado; en arcos y círculos da igual la vuelta, y el inicio vale también por debajo."""
        if self.marco is None:
            return self.t0 - 1e-6 <= t <= self.t1 + 1e-6
        s = t % math.tau
        return s <= self.t1 + 1e-6 or s >= math.tau - 1e-6


def _sobre_marco(centro, e1, e2, a, b, barrido):
    def f(t):
        c, s = math.cos(t), math.sin(t)
        return centro + a * c * e1 + b * s * e2, -a * s * e1 + b * c * e2
    return Curva(f, 0.0, barrido, (centro, e1, e2, a, b))


_SPLINES = {}          # BOC-82: (puntos, tangentes, cerrada, nudos) → Curva; el jacobiano la pide igual en casi cada evaluación


def _bspline(c, polos):
    """Arista de la spline de puntos de control `c` (B-619b) con sus `polos` (mundo o boceto: es afín)."""
    return curvas3d.arista_bspline(polos, c["nudos"], c["grado"], c["pesos"])


def _spline_parametrica(b, cid, c, P):
    pts = [P[p] for p in c["puntos"]]
    # shortcut: la spline de control no se dobla para cumplir una tangencia (la de ajuste sí, `_tangentes`); si hiciera
    # falta, sumar la tangencia como residuo entre polos.
    exacta = (tuple(c["nudos"]), c["grado"], tuple(c["pesos"] or ())) if "nudos" in c else None
    tangentes, cerrada = ({} if exacta else _tangentes(b, cid, P)), c.get("cerrada", False)
    clave = (np.array(pts, float).tobytes(), tuple((i, tuple(v)) for i, v in sorted(tangentes.items())), cerrada, exacta)
    if clave in _SPLINES:
        _SPLINES[clave] = _SPLINES.pop(clave)          # la más usada queda al final
        return _SPLINES[clave]
    try:
        curva = Curva(*curvas3d.parametrica(_bspline(c, pts) if exacta else curvas3d.arista_spline(pts, tangentes, cerrada)))
    except geo.ErrorGeometria as e:
        raise ErrorBoceto(f"No se pudo construir la curva {cid}: {e}") from e
    if len(_SPLINES) >= 16:
        _SPLINES.pop(next(iter(_SPLINES)))
    _SPLINES[clave] = curva
    return curva


def curva_parametrica(b, cid, P=None):
    """La `Curva` de `cid` con los puntos `P` ({id: array xyz}; sin `P`, los del boceto). El texto no tiene."""
    P = _P(b) if P is None else P
    c = datos(b)["curvas"][cid]
    t, q = c["tipo"], [P[p] for p in c["puntos"]]
    if t == "linea":
        d = q[1] - q[0]
        return Curva(lambda s: (q[0] + s * d, d), 0.0, 1.0)
    if t == "arco":
        centro = _circuncentro(*q)
        r = float(np.linalg.norm(q[0] - centro))
        n = _cruz(q[1] - q[0], q[2] - q[0])
        n = n / max(float(np.linalg.norm(n)), 1e-12)
        e1 = (q[0] - centro) / max(r, 1e-12)
        e2 = _cruz(n, e1)
        fin = q[2] - centro
        return _sobre_marco(centro, e1, e2, r, r, math.atan2(float(fin @ e2), float(fin @ e1)) % math.tau)
    if t == "circulo":
        n = np.array(c["normal"], float)
        e = np.zeros(3)
        e[int(np.argmin(np.abs(n)))] = 1.0
        e1 = _cruz(n, e)
        e1 = e1 / np.linalg.norm(e1)
        return _sobre_marco(q[0], e1, _cruz(n, e1), c["radio"], c["radio"], math.tau)
    if t == "elipse":
        e = np.array(c["eje_mayor"], float)
        a = float(np.linalg.norm(e))
        return _sobre_marco(q[0], e / a, _cruz(np.array(c["normal"], float), e / a), a, c["radio_menor"], math.tau)
    if t == "conica":
        w = c["rho"] / (1 - c["rho"])                  # Bézier racional de `curvas3d.arista_conica`

        def f(s):
            u = 1 - s
            pesos = np.array([u * u, 2 * u * s * w, s * s])
            dpesos = np.array([-2 * u, 2 * (1 - 2 * s) * w, 2 * s])
            n, dn = sum(p * v for p, v in zip(pesos, q, strict=True)), sum(p * v for p, v in zip(dpesos, q, strict=True))
            m, dm = float(pesos.sum()), float(dpesos.sum())
            return n / m, (dn * m - n * dm) / (m * m)
        return Curva(f, 0.0, 1.0)
    if t == "spline":
        return _spline_parametrica(b, cid, c, P)
    raise ErrorBoceto(f"Un {t} no es curva para restringir.")


def _muestras(c, recta=False):
    """(parámetros, puntos) a lo largo de la curva; una recta se mira también más allá de sus extremos."""
    ts = np.linspace(-2.0, 3.0, 96) if recta else np.linspace(c.t0, c.t1, 96)
    return ts, np.array([c.f(t)[0] for t in ts])


def _parametro_cercano(c, q):
    """Parámetro de la `Curva` c más cercano al punto q."""
    from scipy.optimize import least_squares
    ts, pts = _muestras(c)
    t0 = ts[int(np.argmin(np.linalg.norm(pts - q, axis=1)))]
    return float(least_squares(lambda x: c.f(x[0])[0] - q, [t0], xtol=1e-14, ftol=1e-14, gtol=1e-14).x[0])


def _residuo_tangencia(ca, cc, s, t):
    (pa, da), (pc, dc) = ca.f(s), cc.f(t)
    u = lambda v: v / max(np.linalg.norm(v), 1e-12)  # noqa: E731
    return np.concatenate([pa - pc, _cruz(u(da), u(dc)) * _ESCALA_TANGENTE])


_CONTACTOS = {}        # BOC-82: (curvas, puntos) → (s, t); un arrastre no mueve la mayoría de las tangentes


def _contacto(b, a, c):
    """Parámetros (s, t) del contacto de dos curvas: el par de muestras más cercano y, sin mover ningún punto, lo más
    tangente que se pueda desde ahí (así, si ya son tangentes, los residuos arrancan en 0 y nada se mueve)."""
    g = datos(b)
    tipos = g["curvas"]
    # Una spline depende también de sus vecinas (`_tangentes`): esa no se guarda.
    if "spline" in (tipos[a]["tipo"], tipos[c]["tipo"]):
        return _contacto_nuevo(b, a, c)
    clave = repr([(tipos[k], [g["puntos"][p] for p in tipos[k]["puntos"]]) for k in (a, c)])
    if clave not in _CONTACTOS:
        if len(_CONTACTOS) >= 256:
            _CONTACTOS.pop(next(iter(_CONTACTOS)))
        _CONTACTOS[clave] = _contacto_nuevo(b, a, c)
    return _CONTACTOS[clave]


def _contacto_nuevo(b, a, c):
    from scipy.optimize import least_squares
    tipos = datos(b)["curvas"]
    ca, cc = curva_parametrica(b, a), curva_parametrica(b, c)
    (ts, pa), (us, pc) = _muestras(ca, tipos[a]["tipo"] == "linea"), _muestras(cc, tipos[c]["tipo"] == "linea")
    i, j = np.unravel_index(int(np.argmin(np.linalg.norm(pa[:, None] - pc[None, :], axis=2))), (len(ts), len(us)))
    x = least_squares(lambda x: _residuo_tangencia(ca, cc, x[0], x[1]), [ts[i], us[j]], xtol=1e-14, ftol=1e-14, gtol=1e-14).x
    return float(x[0]), float(x[1])


def tangencias_fuera_del_arco(b):
    """[[a, b]] de las tangentes 3D cuyo contacto cae fuera del tramo dibujado de un arco: se resuelven contra el círculo
    entero, como en el boceto 2D (ver `Boceto.tangencias_fuera_del_arco`)."""
    g, salida = datos(b), []
    for r in g["restricciones"].values():
        tipos = [g["curvas"][e]["tipo"] for e in r["entidades"]] if r["tipo"] == "tangente" else ()
        if "arco" in tipos and _comun(g, *r["entidades"]) is None:
            for cid, t in zip(r["entidades"], _contacto(b, *r["entidades"]), strict=True):
                if g["curvas"][cid]["tipo"] == "arco" and not curva_parametrica(b, cid).en_tramo(t):
                    salida.append(list(r["entidades"]))
                    break
    return salida


def _ecuaciones(b, valores, aux):
    """Lista de funciones P → residuos (P: {id: array xyz} y "aux", los parámetros de contacto, que arrancan en los
    valores que se agregan a `aux`)."""
    g = datos(b)
    ext = lambda c: g["curvas"][c]["puntos"]  # noqa: E731
    d = lambda P, c: P[ext(c)[-1]] - P[ext(c)[0]]  # noqa: E731
    u = lambda v: v / max(np.linalg.norm(v), 1e-12)  # noqa: E731
    fs = []
    for r in g["restricciones"].values():
        t, e = r["tipo"], r["entidades"]
        if t == "coincidente":
            p, o = sorted(e, key=lambda i: i not in g["puntos"])
            if o in g["puntos"]:
                fs.append(lambda P, p=p, o=o: P[p] - P[o])
            elif g["curvas"][o]["tipo"] == "linea":
                fs.append(lambda P, p=p, o=o: _cruz(P[p] - P[ext(o)[0]], u(d(P, o))))
            else:
                aux.append(_parametro_cercano(curva_parametrica(b, o), np.array(g["puntos"][p], float)))
                fs.append(lambda P, p=p, o=o, j=len(aux) - 1: P[p] - curva_parametrica(b, o, P).f(P["aux"][j])[0])
        elif t == "eje":
            otros = [i for i, n in enumerate("xyz") if n != r["eje"]]
            fs.append(lambda P, c=e[0], k=otros: d(P, c)[k])
        elif t == "paralela":
            fs.append(lambda P, a=e[0], c=e[1]: _cruz(u(d(P, a)), u(d(P, c))))
        elif t == "colineal":
            fs.append(lambda P, a=e[0], c=e[1]: np.concatenate([_cruz(u(d(P, a)), u(d(P, c))),
                                                                _cruz(u(d(P, a)), P[ext(c)[0]] - P[ext(a)[0]])]))
        elif t == "perpendicular":
            fs.append(lambda P, a=e[0], c=e[1]: [float(u(d(P, a)) @ u(d(P, c)))])
        elif t == "igual":
            fs.append(lambda P, a=e[0], c=e[1]: [np.linalg.norm(d(P, a)) - np.linalg.norm(d(P, c))])
        elif t == "punto_medio":
            p, c = sorted(e, key=lambda i: i not in g["puntos"])
            fs.append(lambda P, p=p, c=c: P[p] - (P[ext(c)[0]] + P[ext(c)[1]]) / 2)
        elif t == "concentrica":
            fs.append(lambda P, a=e[0], c=e[1]: _centro(g, P, a) - _centro(g, P, c))
        elif t == "tangente":
            comun = _comun(g, *e)
            if comun is None:
                aux.extend(_contacto(b, *e))
                # B-669 (como B-650 en 2D): en una línea, el contacto dentro del tramo (s en [0, 1]), no en la prolongación;
                # con un arco, como antes (contra su círculo entero, BOC-52)
                clases = [g["curvas"][k]["tipo"] for k in e]
                tramo = [(0.0, 1.0) if k == "linea" and "arco" not in clases else (-math.inf, math.inf) for k in clases]
                fs.append(lambda P, a=e[0], c=e[1], j=len(aux) - 2, tramo=tramo: _residuo_tangencia(
                    curva_parametrica(b, a, P), curva_parametrica(b, c, P),
                    min(max(P["aux"][j], tramo[0][0]), tramo[0][1]), min(max(P["aux"][j + 1], tramo[1][0]), tramo[1][1])))
            elif "spline" not in (g["curvas"][e[0]]["tipo"], g["curvas"][e[1]]["tipo"]):
                fs.append(lambda P, a=e[0], c=e[1], k=comun: _cruz(u(_llegada(b, a, k, P)), u(_llegada(b, c, k, P)))
                          * _ESCALA_TANGENTE)                       # la spline la cumple al construirse (`_tangentes`)
    for k, cota in g["cotas"].items():
        e, v = cota["entidades"], float(valores[k])
        if cota.get("tipo") == "angulo":
            fs.append(lambda P, a=e[0], c=e[1], v=math.radians(v), r=cota.get("al_reves", False):
                      [medir_angulo(g, P, a, c, r) - v])
            fs[-1].giro = (e[0], e[1])
            continue
        a, c = (ext(e[0])[0], ext(e[0])[1]) if len(e) == 1 else e
        fs.append(lambda P, a=a, c=c, v=v: [np.linalg.norm(P[c] - P[a]) - v])
    return fs


def _jacobiano_rango(r, x, patron):
    """Como `solver._jacobiano_rango` (H38): diferencias centradas, y adelante en un quiebre. `patron` (qué incógnitas
    lee cada ecuación) sale del jacobiano de `least_squares`: las que no comparten ninguna se perturban juntas."""
    from .solver import _colorear
    h = 1e-5 * max(1.0, float(np.ptp(x)) / 1e4)
    f0 = r(x)
    adelante, atras = np.zeros(patron.shape), np.zeros(patron.shape)
    for cols in _colorear(patron):
        for jac, paso in ((adelante, h), (atras, -h)):
            xp = x.copy()
            xp[cols] += paso
            jac[:, cols] = (r(xp) - f0)[:, None] / paso * patron[:, cols]
    return np.where(np.abs(adelante - atras) < 2e-2, (adelante + atras) / 2, adelante)


def resolver(b, valores, quietas=(), medidas=None):
    """Resuelve la geometría 3D de `b` EN EL LUGAR con las cotas `valores` ({id: mm o grados}). Si queda en conflicto
    no mueve nada y devuelve ok=False. Grados de libertad: coordenadas libres − rango del jacobiano. `quietas` (curvas que
    no se mueven) y `medidas` ({curva: radio o largo que se conserva}) son solo de `acomodar_tangente`: con ellas solo se
    mueve geometría y no se cuentan grados de libertad (gdl None); las partes que ya cumplen no se tocan, porque el paso
    del boceto vuelve a resolver todo enseguida (FL-28: antes, cada parte sacaba su jacobiano y su rango dos veces)."""
    g, acomodar = datos(b), medidas is not None
    if not g["puntos"]:
        return Resultado3D(True, 0)
    for k, cota in g["cotas"].items():
        if not valores.get(k, 0) > 0:
            return Resultado3D(False, None, f"La cota 3D {k} tiene que medir más que 0.")
        if cota.get("tipo") == "angulo" and not valores[k] < 180:
            return Resultado3D(False, None, f"Cota angular 3D {k}: menor de 180°.")
    fijos = puntos_fijos(b).union(*(g["curvas"][k]["puntos"] for k in quietas))
    libres = [p for p in g["puntos"] if p not in fijos]
    aux = []
    try:
        fs = _ecuaciones(b, valores, aux)
    except ErrorBoceto as e:
        return Resultado3D(False, None, str(e))
    fs += [lambda P, k=k, v=v: [_medida(g, P, k) - v] for k, v in (medidas or {}).items()]
    x0 = np.array([c for p in libres for c in g["puntos"][p]] + aux, float)

    def puntos(x):
        P = _P(b)
        for i, p in enumerate(libres):
            P[p] = x[3 * i:3 * i + 3]
        P["aux"] = x[3 * len(libres):]
        return P

    def residuos(x):
        P = puntos(x)
        return np.concatenate([np.ravel(f(P)) for f in fs]) if fs else np.zeros(0)

    if not fs or not len(x0):
        r = residuos(x0)
        ok = not len(r) or float(np.max(np.abs(r))) < _TOL
        return Resultado3D(ok, len(x0), "" if ok else "Restricciones 3D fijas en conflicto.")
    from scipy.optimize import least_squares
    from scipy.optimize._numdiff import approx_derivative
    # BOC-82: cada grupo independiente se resuelve aparte; junto, el jacobiano por diferencias finitas evaluaba todo el
    # boceto una vez por incógnita.
    x, gdl, n = x0.copy(), len(x0), 3 * len(libres)
    try:
        for ecs, cols in _grupos(fs, puntos(x0), libres):
            # FL-30: los puntos se arman una vez por grupo y cada evaluación pisa solo sus incógnitas (antes, el boceto
            # entero en cada una: resolver una parte costaba como todas)
            P = puntos(x)
            P["aux"] = P["aux"].copy()
            pos = [(libres[c // 3], k) for k, c in enumerate(cols) if c < n and c % 3 == 0]
            cols_aux = [(c - n, k) for k, c in enumerate(cols) if c >= n]

            def r(xc, ecs=ecs, P=P, pos=pos, cols_aux=cols_aux):
                for p, k in pos:
                    P[p] = xc[k:k + 3]
                for j, k in cols_aux:
                    P["aux"][j] = xc[k]
                return np.concatenate([np.ravel(f(P)) for f in ecs])
            if not cols:
                if float(np.max(np.abs(r(x[cols])))) > _TOL:
                    return Resultado3D(False, None, "Restricciones o cotas 3D en conflicto.")
                continue
            r0 = r(x[cols])
            if float(np.max(np.abs(r0))) <= _YA_CUMPLE:      # un arrastre solo mueve su grupo: el resto ya cumple
                if acomodar:
                    continue
                jac = approx_derivative(r, x[cols], method="2-point", f0=r0)     # el mismo de `least_squares`
            else:
                # B-1979 (como B-786 en 2D): si cambia un ángulo, primero se gira conservando el largo de sus líneas
                # y la solución exacta sale de ahí; si otro vínculo pide otro largo, manda el vínculo.
                giros = [f.giro for f in ecs if hasattr(f, "giro") and abs(f(P)[0]) > _TOL]
                quietos = set().union(*(_quietos_del_giro(g, *par, fijos) for par in giros))
                mueven = [k for k, c in enumerate(cols) if not (c < n and libres[c // 3] in quietos)]
                inicio = x[cols]
                if b.acomodo >= 3:
                    _sacar_del_paralelo(g, P, giros, inicio, dict(pos), quietos)

                def parcial(xm, r=r, inicio=inicio, mueven=mueven):
                    xc = inicio.copy()
                    xc[mueven] = xm
                    return r(xc)
                if giros:
                    conservar = _largos_a_conservar(g, giros, {libres[c // 3] for c in cols if c < n})

                    def conservando(xm, P=P, parcial=parcial, conservar=conservar):
                        e = parcial(xm)             # primero: deja en P los puntos de `xm`
                        return np.concatenate([e, [w * (np.linalg.norm(P[c] - P[a]) - v) for a, c, v, w in conservar]])
                    try:
                        inicio[mueven] = least_squares(conservando, inicio[mueven], method="trf", xtol=1e-14,
                                                       ftol=1e-14, gtol=1e-14, max_nfev=2000).x
                    except ValueError:   # la pasada previa es solo una ayuda: si falla, sigue la corrida normal
                        pass
                sol = least_squares(parcial, inicio[mueven], method="trf", xtol=1e-14, ftol=1e-14, gtol=1e-14,
                                    max_nfev=2000)
                if float(np.max(np.abs(parcial(sol.x)))) > _TOL:
                    return Resultado3D(False, None, "Restricciones o cotas 3D en conflicto.")
                x[cols] = inicio
                x[np.array(cols)[mueven]] = sol.x
                jac = sol.jac if not quietos else approx_derivative(r, x[cols], method="2-point", f0=r(x[cols]))
            if not acomodar:
                gdl -= int(np.linalg.matrix_rank(_jacobiano_rango(r, x[cols], np.atleast_2d(jac) != 0), tol=1e-6))
    except ErrorBoceto as e:
        return Resultado3D(False, None, str(e))
    for p, v in puntos(x).items():
        if p in libres:
            g["puntos"][p] = _lista(v)
    return Resultado3D(True, None if acomodar else gdl)


def acomodar_tangente(b, entidades, valores):
    """Antes de resolver una tangente recién agregada con el comando: la cumple sin mover el primer arco o círculo y sin
    cambiar ningún radio de arco ni el largo de la línea (`solver.acomodar_tangente` en 2D; en la figura de la ayuda de
    Fusion el círculo no cambia). Si no, el solver reparte el salto entre los tres puntos sueltos del arco y su radio
    cambia (BOC-81). Si la otra curva no puede moverse, se mueve el arco entero; si tampoco, queda el reparto del solver.
    Las recetas guardadas no pasan por acá: resuelven igual que siempre."""
    g, P = datos(b), _P(b)
    quieta = ([e for e in entidades if g["curvas"][e]["tipo"] in ("arco", "circulo")]
              or [e for e in entidades if g["curvas"][e]["tipo"] == "linea"])[:1]     # B-487: si no, la línea
    medidas = {k: _medida(g, P, k) for k, c in g["curvas"].items()
               if c["tipo"] == "arco" or (c["tipo"] == "linea" and k in entidades)}
    if quieta:
        for quietas in (quieta, ()):
            if resolver(b, valores, quietas, medidas).ok:
                return


def _comun(g, a, c):
    """El punto en que terminan las dos curvas, o None si no comparten extremo (un círculo o una elipse no tienen)."""
    ca, cc = g["curvas"][a], g["curvas"][c]
    if ca["tipo"] not in _CON_EXTREMOS or cc["tipo"] not in _CON_EXTREMOS:
        return None
    pa, pc = ca["puntos"], cc["puntos"]
    return next((pc[e] for e in (0, -1) if pc[e] in (pa[0], pa[-1])), None)


def _llegada(b, cid, pid, P):
    """Dirección de la curva `cid` al llegar a su extremo `pid`."""
    c, ultimo = curva_parametrica(b, cid, P), datos(b)["curvas"][cid]["puntos"][-1] == pid
    return c.f(c.t1)[1] if ultimo else -c.f(c.t0)[1]


def _tangentes(b, cid, P):
    """{índice: vector} de la spline `cid` por sus tangencias con un extremo común. Con otra curva, su dirección al
    llegar ahí; entre dos splines, la cuerda entre los puntos vecinos al común (la misma para las dos: continuidad G1)."""
    g = datos(b)
    pts, salida = g["curvas"][cid]["puntos"], {}
    vecino = lambda c, p: g["curvas"][c]["puntos"][1 if g["curvas"][c]["puntos"][0] == p else -2]  # noqa: E731
    for r in g["restricciones"].values():
        if r["tipo"] != "tangente" or cid not in r["entidades"]:
            continue
        comun = _comun(g, *r["entidades"])
        if comun is None:
            continue
        a, s = sorted(r["entidades"], key=lambda i: g["curvas"][i]["tipo"] == "spline")
        if g["curvas"][a]["tipo"] != "spline":
            t = _llegada(b, a, comun, P)
        else:
            t = P[vecino(s, comun)] - P[vecino(a, comun)]          # del lado de a hacia el de s
        al_inicio = pts[0] == comun
        salida[0 if al_inicio else len(pts) - 1] = t if al_inicio == (cid == s) else -t
    return salida


# ---------------------------------------------------------------- geometría OCC
def a_mundo(plano, p):
    """Coordenadas del boceto [x, y, z] → punto 3D del mundo."""
    return plano.a_3d(p[0], p[1]) + plano.normal * p[2]


def a_boceto(plano, p, vector=False):
    """Punto (o vector) del mundo → coordenadas del boceto [x, y, z]."""
    d = np.asarray(p, float) - (0 if vector else plano.origen)
    return _lista((d @ plano.u, d @ plano.v, d @ plano.normal))


def _vec(plano, v):
    return np.asarray(v, float) @ np.array([plano.u, plano.v, plano.normal])


def _polilineas_texto(c, P, plano):
    o, u, v = P[c["puntos"][0]], np.array(c["u"]), np.array(c["v"])
    return [np.array([a_mundo(plano, o + x * u + y * v) for x, y in uv], np.float32)
            for uv in _contornos(c["texto"], c["altura"], c.get("fuente", "Arial"), c.get("altura_a", False))
            if len(uv) >= 2]


def arista(b, cid, plano):
    """Arista OCC de la curva 3D `cid` en el mundo (la spline respeta sus tangencias); el texto da un compuesto de
    aristas rectas."""
    g = datos(b)
    c = g["curvas"][cid]
    P = _P(b)
    pts = [a_mundo(plano, P[p]) for p in c["puntos"]]
    t = c["tipo"]
    try:
        if t == "linea":
            return curvas3d.arista_recta(pts[0], pts[1])
        if t == "arco":
            return curvas3d.arista_arco(*pts)
        if t == "circulo":
            return curvas3d.arista_circulo(pts[0], c["radio"], _vec(plano, c["normal"]))
        if t == "elipse":
            return curvas3d.arista_elipse(pts[0], _vec(plano, c["eje_mayor"]), c["radio_menor"],
                                          _vec(plano, c["normal"]))
        if t == "conica":
            return curvas3d.arista_conica(*pts, c["rho"])
        if t == "texto":
            return curvas3d.compuesto_polilineas(_polilineas_texto(c, P, plano))
        if "nudos" in c:
            return _bspline(c, pts)
        tangentes = {i: _vec(plano, v) for i, v in _tangentes(b, cid, P).items()}
        return curvas3d.arista_spline(pts, tangentes, c.get("cerrada", False))
    except geo.ErrorGeometria as e:
        raise ErrorBoceto(f"No se pudo construir la curva {cid}: {e}") from e


def polilineas_de(b, cid, plano, muestras=48):
    """Polilíneas (Nx3, mundo) de la curva 3D `cid` (varias si es un texto)."""
    c, P = datos(b)["curvas"][cid], _P(b)
    if c["tipo"] == "linea":
        return [np.array([a_mundo(plano, P[p]) for p in c["puntos"]], np.float32)]
    if c["tipo"] == "texto":
        return _polilineas_texto(c, P, plano)
    return [curvas3d.muestrear(arista(b, cid, plano), muestras)]


def polilineas(b, plano, muestras=48):
    """Polilíneas (Nx3, mundo) de las curvas 3D para dibujarlas en la vista (salta las que no se pueden construir)."""
    salida = []
    for cid in datos(b)["curvas"]:
        try:
            salida.extend(polilineas_de(b, cid, plano, muestras))
        except ErrorBoceto:
            continue
    return salida


def agregar_desde_mundo(b, desc, plano, construccion=False, origen=None):
    """Agrega la curva descrita por `curvas3d.describir` (coordenadas del mundo) al boceto 3D. `origen` anota de qué
    selección salió (Intersection Curve / Project To Surface). Devuelve el id."""
    t = desc["tipo"]
    pts = [a_boceto(plano, p) for p in desc.get("puntos", ())]
    if t == "linea":
        cid = agregar_linea(b, *pts, construccion)
    elif t == "arco":
        cid = agregar_arco(b, *pts, construccion)
    elif t == "circulo":
        cid = agregar_circulo(b, a_boceto(plano, desc["centro"]), desc["radio"],
                              a_boceto(plano, desc["normal"], vector=True), construccion)
    elif t == "elipse":
        cid = agregar_elipse(b, a_boceto(plano, desc["centro"]), a_boceto(plano, desc["eje_mayor"], vector=True),
                             desc["radio_menor"], a_boceto(plano, desc["normal"], vector=True), construccion)
    elif "nudos" in desc:
        cid = _curva(b, "spline", pts, construccion, True, nudos=desc["nudos"], grado=desc["grado"], pesos=desc["pesos"])
    else:
        cid = agregar_spline(b, pts, construccion, desc.get("cerrada", False))
    if origen:
        datos(b)["curvas"][cid]["origen"] = origen
    return cid


def sin_indice(origen):
    return {k: v for k, v in origen.items() if k != "index"}


def grupo_de(b, cid):
    """Las curvas 3D que dejó la misma llamada que `cid` (mismo «origen» salvo el índice), en orden de índice; [] si
    `cid` no tiene origen (curva dibujada o sin vínculo)."""
    g = datos(b)
    origen = g["curvas"].get(cid, {}).get("origen")
    if origen is None:
        return []
    clave = sin_indice(origen)
    ids = [k for k, c in g["curvas"].items() if "origen" in c and sin_indice(c["origen"]) == clave]
    return sorted(ids, key=lambda k: g["curvas"][k]["origen"].get("index", 0))


def reemplazar_grupo(b, ids, curvas, plano, origen):
    """Edita una curva derivada ya creada (BOC-76, Isoparametric Curve): borra las curvas `ids` (un `grupo_de`), con sus
    restricciones y cotas, y agrega `curvas` (`curvas3d.describir`, mundo) con el `origen` nuevo, como construcción
    si lo eran. Devuelve los ids nuevos."""
    construccion = datos(b)["curvas"][ids[0]]["construccion"]
    borrar(b, ids)
    return [agregar_desde_mundo(b, d, plano, construccion, {**origen, "index": i}) for i, d in enumerate(curvas)]


# ---------------------------------------------------------------- serialización (claves enteras ↔ listas JSON)
def a_dict(g):
    return {"puntos": [[k, *v] for k, v in g.get("puntos", {}).items()],
            **{t: [{"id": k, **v} for k, v in g.get(t, {}).items()] for t in ("curvas", "restricciones", "cotas")},
            **({"vinculos": [{"id": k, **v} for k, v in g["vinculos"].items()]} if g.get("vinculos") else {})}


def desde_dict(d):
    g = {"puntos": {int(p[0]): [float(v) for v in p[1:4]] for p in d.get("puntos", [])}}
    for t in ("curvas", "restricciones", "cotas"):
        g[t] = {int(x["id"]): {k: v for k, v in x.items() if k != "id"} for x in d.get(t, [])}
    if d.get("vinculos"):
        g["vinculos"] = {int(x["id"]): {k: v for k, v in x.items() if k != "id"} for x in d["vinculos"]}
    return g
