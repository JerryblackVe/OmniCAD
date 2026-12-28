"""Espiral y edición de curvas con las operaciones del editor de bocetos."""
import math

from ..restricciones import ErrorBoceto
from ..restricciones.boceto import (
    MEDIDA_MAXIMA, MEDIDA_MINIMA, VUELTAS_MAX_ESPIRAL, Arco, ArcoElipse, Circulo, Elipse, cambiar_radio, mas_cercano, puntos_espiral,
)
from .errores import error
from .herramientas_boceto import (
    TOL_SOBRE_CURVA, _curva, _dibujar, _exigir_finitos, _exigir_sin_conflicto, _xy, boceto_activo,
)
from .registro import herramienta


@herramienta("draw_spiral", "boceto", "Dibuja la espiral plana del editor como spline cúbica de ajuste abierta. "
             "El radio crece pitch mm por vuelta antihoraria. Hasta 200 puntos de ajuste.", modifica=True)
def draw_spiral(sesion, center: list[float], start: list[float], turns: float, pitch: float,
                sketch: str | None = None, construction: bool = False, centerline: bool = False):
    """
    sketch: id o nombre del boceto; vacío = el último boceto del timeline.
    center: centro [x, y] en mm sobre el plano del boceto.
    start: inicio [x, y] en mm; su distancia al centro es el radio inicial.
    turns: cantidad positiva de vueltas, admite fracciones; hasta 200 puntos (8 tramos por vuelta).
    pitch: incremento de radio por vuelta en mm, admite valores negativos como el editor.
    construction: true para una spline de construcción (no forma perfiles).
    centerline: true para geometría central (forma perfiles); incompatible con construction=true.
    """
    _exigir_finitos(locals())
    centro, inicio = _xy(center, "center"), _xy(start, "start")
    if turns > VUELTAS_MAX_ESPIRAL:                   # el mismo tope que el núcleo, con su tipo de error de la API
        raise error("INVALID_ARGUMENTS", f"La espiral admite hasta 200 puntos de ajuste (turns ≤ {VUELTAS_MAX_ESPIRAL:g}).")
    return _dibujar(sesion, sketch, lambda b: b.agregar_spline(
        puntos_espiral(centro, inicio, turns, pitch), "ajuste", 3, False, construccion=construction),
        construccion=construction, central=centerline, anclar=True)


def _editar_curva(sesion, sketch, curve, point, partir):
    punto = _xy(point, "point")
    op, previo = boceto_activo(sesion, sketch, derivados=False)
    partes = []

    def modificar(b):
        c = _curva(b, curve)
        if partir:
            if c.tipo == "texto":
                raise ErrorBoceto("Un texto no se puede partir.")
            if mas_cercano(b.primitivas(curve)[0], punto)[1] > TOL_SOBRE_CURVA:
                raise ErrorBoceto("El punto no está sobre la curva a partir.")
            partes.extend(b.partir(curve, punto))
        else:
            if c.tipo == "linea" and math.dist(*b._extremos_linea(curve)) < 1e-9:
                raise ErrorBoceto("No se alarga una línea de longitud cero.")
            b.alargar(curve, punto)

    informe = _dibujar(sesion, op.id, modificar)
    _exigir_sin_conflicto(sesion, op, previo.solver.ok, "La edición de la curva")
    if partir:
        informe["pieces"] = partes
    return informe


@herramienta("set_circle_radius", "boceto", "Cambia el radio de un círculo o arco libre, sin cota (lo que hace arrastrarlo "
             "en el editor): el círculo toma el radio nuevo y en un arco se corren sus extremos libres. En una elipse o "
             "arco de elipse cambia el radio menor (el mayor: move_sketch_point sobre el punto del eje mayor). Si tiene "
             "una cota de radio o diámetro, o las demás restricciones lo impiden, falla (para eso, edit_dimension).",
             modifica=True)
def set_circle_radius(sesion, curve: int, radius: float, sketch: str | None = None):
    """
    sketch: id o nombre del boceto; vacío = el último boceto del timeline.
    curve: id del círculo, arco o elipse (get_sketch).
    radius: radio nuevo en mm, entre 0,000001 y 1.000.000 (1 km).
    """
    _exigir_finitos(locals())
    if not MEDIDA_MINIMA <= radius <= MEDIDA_MAXIMA:
        raise error("INVALID_GEOMETRY", f"El radio tiene que medir entre {MEDIDA_MINIMA:g} mm y "
                    f"{MEDIDA_MAXIMA:,.0f} mm (1 km); llegó {radius:g}.".replace(",", "."))
    op, previo = boceto_activo(sesion, sketch, derivados=False)

    def modificar(b):
        c = _curva(b, curve)
        if not isinstance(c, (Circulo, Arco, Elipse, ArcoElipse)):
            raise ErrorBoceto(f"Curva {curve}: no es círculo, arco ni elipse.")
        if c.proyectada:
            raise ErrorBoceto("La geometría proyectada no se puede cambiar.")
        if any(k.tipo in ("radio", "diametro") and curve in k.entidades for k in b.cotas.values()):
            raise ErrorBoceto(f"Curva {curve}: radio con cota.")
        if cambiar_radio(b, curve, radius) is None and isinstance(c, Arco):
            raise ErrorBoceto(f"Arco {curve}: extremos fijos, radio fijo.")

    informe = _dibujar(sesion, op.id, modificar)
    _exigir_sin_conflicto(sesion, op, previo.solver.ok, "El nuevo radio")
    c = sesion.doc.estado_final.bocetos[op.id].boceto.curvas[curve]
    if isinstance(c, (Elipse, ArcoElipse)) and abs(c.radio_menor - radius) > 1e-3:    # una cota del eje lo devolvió
        raise error("INVALID_GEOMETRY", f"Curva {curve}: radio con cota.")
    return informe


@herramienta("extend_sketch_curve", "boceto", "Alarga una línea, un arco o una spline abierta hasta la siguiente "
             "intersección, desde el extremo más cercano al punto. Falla si no hay una curva que alcanzar.", modifica=True)
def extend_sketch_curve(sesion, curve: int, point: list[float], sketch: str | None = None):
    """
    sketch: id o nombre del boceto; vacío = el último boceto del timeline.
    curve: id de la línea, el arco o la spline (get_sketch).
    point: [x, y] en mm del plano, cerca del extremo que se quiere alargar.
    """
    return _editar_curva(sesion, sketch, curve, point, False)


@herramienta("split_sketch_curve", "boceto", "Parte una curva en las intersecciones más cercanas al punto, "
             "como el editor; el punto debe caer sobre la curva. Devuelve los ids en pieces.", modifica=True)
def split_sketch_curve(sesion, curve: int, point: list[float], sketch: str | None = None):
    """
    sketch: id o nombre del boceto; vacío = el último boceto del timeline.
    curve: id de la curva (get_sketch); no admite textos ni geometría proyectada.
    point: [x, y] en mm sobre la curva (tolerancia 0,0005 mm); elige las intersecciones donde partir.
    """
    return _editar_curva(sesion, sketch, curve, point, True)
