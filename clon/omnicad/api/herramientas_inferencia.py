"""Ayudas de dibujo del boceto para agentes: lo que el cursor propone en `x, y` (el motor de la interfaz, sin Qt)."""
import math

from .. import sdk_vista
from ..restricciones.boceto import Boceto
from ..restricciones.inferencia import TIPOS_INFERENCIA, TIPOS_PUNTO, candidatos
from .errores import error
from .herramientas_boceto import _RESTRICCION_A_INGLES, _paso, _r, _sincronizar_con_solver, boceto_activo
from .registro import herramienta

_TIPOS = {"midpoint": "medio", "intersection": "interseccion", "tangent": "tangente", "perpendicular": "perpendicular",
          "on_curve": "curva", "alignment": "alineacion", "horizontal": "horizontal", "vertical": "vertical",
          "parallel": "paralela", "equal": "igual",
          "endpoint": "extremo", "center": "centro", "point": "punto", "origin": "origen"}
assert set(_TIPOS.values()) == set(TIPOS_INFERENCIA + TIPOS_PUNTO)
_NOMBRE = {"punto_medio": "midpoint", "interseccion": "intersection", "tangente": "tangent",
           "perpendicular": "perpendicular", "sobre_curva": "on_curve", "alineado_h": "aligned_horizontal",
           "alineado_v": "aligned_vertical", "alineado_hv": "aligned_cross", "horizontal": "horizontal",
           "vertical": "vertical", "paralela": "parallel", "colineal": "collinear",
           "perpendicular_dir": "perpendicular_direction", "tangente_circulo": "tangent_circle", "igual": "equal",
           "interseccion_aparente": "apparent_intersection", "extremo": "endpoint", "centro": "center",
           "punto": "point", "origen": "origin", "rejilla": "grid"}
CAPA = "snap_candidates"          # la capa de `show` (se quita con clear_plugin_overlays)
TOPE_MARCAS = sdk_vista.TOPE_PUNTOS // 4


def _par(a, b, nombre):
    if (a is None) != (b is None):
        raise error("INVALID_ARGUMENTS", f"{nombre}_x y {nombre}_y van juntos: pasá los dos o ninguno.")
    return None if a is None else (a, b)


def _restriccion(inf):
    """La restricción que dejaría confirmar la ayuda, o None si es solo una guía temporal."""
    if not inf.restriccion:
        return None
    tipo, *resto = inf.restriccion
    salida = {"type": _RESTRICCION_A_INGLES.get(tipo, tipo), "target": resto[0] if resto else None}
    extra = [{"type": _RESTRICCION_A_INGLES.get(t, t), "target": d} for t, d in resto[1:]]
    if extra:
        salida["also"] = extra
    return salida


def _candidata(inf):
    return {"type": _NOMBRE[inf.tipo], "x": _r(inf.xy[0]), "y": _r(inf.xy[1]), "label": inf.etiqueta,
            "priority": inf.clase, "distance": _r(inf.distancia), "constraint": _restriccion(inf),
            "persistent": inf.persistente, "point": inf.punto,
            "guides": [[_r(a[0]), _r(a[1]), _r(b[0]), _r(b[1])] for a, b in inf.guias]}


def dibujos(lista, elegida, plano):
    """Cómo se ven los candidatos en la vista: verde los que quedan atados, color de guía los solo visuales; la elegida
    más grande, con sus guías punteadas y un rótulo que lo dice."""
    def mundo(xy):
        return tuple(float(v) for v in plano.a_3d(*xy))
    salida = []
    for color, atado in (("ok", True), ("guia", False)):     # juntos: la vista admite pocos dibujos, no pocos puntos
        puntos = tuple(mundo(c.xy) for c in lista if c.persistente is atado and c is not elegida)[:TOPE_MARCAS]
        if puntos:
            salida.append(sdk_vista.Marcas(puntos, tamano=6.0, color=color))
    if elegida is not None:
        color = "ok" if elegida.persistente else "guia"
        salida.append(sdk_vista.Marcas((mundo(elegida.xy),), tamano=11.0, color=color))
        salida += [sdk_vista.Polilinea((mundo(a), mundo(b)), discontinua=True, ancho=1.4, color=color)
                   for a, b in elegida.guias]
        sufijo = " · queda unido" if elegida.persistente else " · solo guía"
        salida.append(sdk_vista.Rotulo(mundo(elegida.xy), elegida.etiqueta[:60 - len(sufijo)] + sufijo, color=color))
    return salida


@herramienta("infer_sketch_snap", "boceto",
             "Dice a qué engancha la interfaz con el cursor en (x, y): extremo, centro o punto que ya está, origen, "
             "punto medio, "
             "intersección (real y aparente, la del cruce de dos prolongaciones, solo guía), tangente, perpendicular, sobre la curva, "
             "paralela/perpendicular/colineal a una línea cercana, igual (largo de una línea o radio de un círculo), "
             "alineación con otros puntos (misma X o misma Y, "
             "solo guía y sin restricción), horizontal/vertical desde un punto base y, con grid, la rejilla. "
             "persistent=false marca un enganche solo visual y show=true los deja a la vista. Con radius_mode la base es el centro "
             "de un círculo o arco y el cursor fija su radio (tangente a otro círculo, radio igual). Devuelve las candidatas "
             "ordenadas (la primera es la que se activa; alternative elige otra, como la tecla Espacio) y, para cada "
             "una, el punto ajustado, las guías y la restricción que dejaría al confirmar. No modifica el boceto.")
def infer_sketch_snap(sesion, x: float, y: float, sketch: str | None = None, base_x: float | None = None,
                      base_y: float | None = None, tolerance: float = 0.5, types: list[str] | None = None,
                      exclude: list[int] | None = None, shift: bool = False, alternative: int = 0,
                      radius_mode: bool = False, grid: float | None = None, show: bool = False):
    """
    x: coordenada X del cursor en mm, sobre el plano del boceto.
    y: coordenada Y del cursor en mm, sobre el plano del boceto.
    sketch: id o nombre del boceto; vacío = el último boceto del timeline.
    base_x: X del punto anterior de la línea en curso (para tangente, perpendicular y horizontal/vertical); va con base_y.
    base_y: Y del punto anterior de la línea en curso.
    tolerance: radio de captura en mm (en pantalla son px / escala: con zoom 10 px/mm, 8 px son 0.8 mm).
    types: familias a considerar: endpoint, center, point, origin, midpoint, intersection, tangent, perpendicular, on_curve, alignment, horizontal, vertical, parallel, equal; vacío = todas.
    exclude: ids de puntos o curvas que no cuentan (la geometría que se está dibujando).
    shift: true imita Mayús: el punto medio queda como coincidente en vez de punto medio.
    alternative: 0 = la mejor; 1, 2… recorren las otras en vueltas.
    radius_mode: true si la base (base_x, base_y) es el centro de un círculo o arco y el cursor fija el radio: propone el radio tangente a otra circunferencia o igual al de otra; exige la base.
    grid: paso de la rejilla en mm; con él, la rejilla es el último candidato.
    show: true dibuja los candidatos en la vista (capa «snap_candidates»; sin candidatos, la quita).
    """
    for nombre, valor in (("x", x), ("y", y), ("tolerance", tolerance)):
        if not math.isfinite(valor):
            raise error("INVALID_ARGUMENTS", f"{nombre} tiene que ser un número finito.")
    if not 0 < tolerance <= 1000:
        raise error("INVALID_ARGUMENTS", "tolerance es un radio en mm: mayor que 0 y hasta 1000.")
    if isinstance(alternative, bool) or not isinstance(alternative, int) or alternative < 0:
        raise error("INVALID_ARGUMENTS", "alternative es un entero desde 0.")
    base = _par(base_x, base_y, "base")
    if base is not None and not all(math.isfinite(v) for v in base):
        raise error("INVALID_ARGUMENTS", "La base tiene que ser finita.")
    if radius_mode and base is None:
        raise error("INVALID_ARGUMENTS", "radius_mode necesita la base (base_x y base_y): es el centro del círculo.")
    if grid is not None and not 1e-3 <= grid <= 1e5:
        raise error("INVALID_ARGUMENTS", "grid es el paso de la rejilla en mm: entre 0.001 y 100000.")
    elegidas = None
    if types:
        malos = [t for t in types if t not in _TIPOS]
        if malos:
            raise error("INVALID_ARGUMENTS", f"Familias desconocidas {malos}: usá {sorted(_TIPOS)}.")
        elegidas = tuple(_TIPOS[t] for t in types)
    op, _ = boceto_activo(sesion, sketch, derivados=False)
    b: Boceto = op.boceto.copia()
    _sincronizar_con_solver(sesion, op, b)
    lista = candidatos(b, (x, y), tolerance, base=base, excluir=exclude or (), coincidente=shift, tipos=elegidas,
                       centro=radius_mode, rejilla=grid)
    elegida = lista[alternative % len(lista)] if lista else None
    if show:
        resuelto = sesion.doc.estado_final.bocetos.get(op.id)
        if resuelto is None:
            sesion.avisar("El boceto está suprimido o con error: no hay dónde dibujar los candidatos.")
        else:
            sdk_vista.poner_capa(sesion.doc, CAPA, dibujos(lista, elegida, resuelto.plano))
    return {"sketch": _paso(op), "tolerance": tolerance, "count": len(lista),
            "selected": _candidata(elegida) if elegida else None,
            "candidates": [_candidata(i) for i in lista]}
