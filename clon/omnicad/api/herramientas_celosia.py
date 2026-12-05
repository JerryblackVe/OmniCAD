"""Acceso MCP y CLI a los patrones del comando Celosía."""
from typing import Literal

from .. import deshabilitado
from ..nucleo.celosias import PATRONES, PUNTOS_DELAUNAY
from ..timeline.ops_celosia import OpCelosia
from .errores import error
from .registro import Expr, herramienta


def _crear_celosia(sesion, body, patron, clase=OpCelosia, **params):
    from .herramientas_boceto import texto_expr
    from .herramientas_preferencias import pared_minima
    from .herramientas_solido_extra import _crear

    if patron not in PATRONES:
        raise error("INVALID_ARGUMENTS", "Patrón de celosía no válido.", "Elegí: " + ", ".join(PATRONES) + ".")
    if motivo := deshabilitado.motivo(f"celosia.patron.{patron}"):
        raise error("FEATURE_DISABLED", motivo)
    semilla = params.get("semilla", 42)
    if type(semilla) is not int or not 0 <= semilla < 2**31:
        raise error("INVALID_ARGUMENTS", "Semilla fuera de rango.")
    if patron == "voronoi":
        cantidad, puntos = params["cantidad"], params["puntos"]
        if type(cantidad) is not int or not 3 <= cantidad <= 200:
            raise error("INVALID_ARGUMENTS", "Cantidad de puntos: entre 3 y 200.")
        if params["modo"] == "manual" and (not 3 <= len(puntos) <= 200 or any(len(p) != 3 for p in puntos)):
            raise error("INVALID_ARGUMENTS", "Ingresá de 3 a 200 puntos XYZ.")
    elif patron == "voronoi_organico" and (type(params["celdas"]) is not int or not 2 <= params["celdas"] <= 500):
        raise error("INVALID_ARGUMENTS", "Celdas: entre 2 y 500.")
    if "espesor_min" in clase.PARAMS and params.get("espesor_min") is None:
        params["espesor_min"] = f"{pared_minima():g} mm"
    if clase is OpCelosia:
        params["patron"] = patron
    return _crear(sesion, clase, cuerpo=sesion.cuerpo(body).id,
                  **{k: texto_expr(v) if k in clase.EXPRESIONES else v for k, v in params.items()})


@herramienta("create_lattice_infill", "solido", "Llena un sólido con una celosía de malla cerrada y piel opcional.", modifica=True)
def create_lattice_infill(sesion, body: str, pattern: str = "gyroid", cell_size: Expr = 10, thickness: Expr = 1.2,
                          skin: Expr = 0, mode: Literal["sheet", "network"] = "sheet", density: Expr = 30,
                          cone_x: Expr = 90, cone_y: Expr = 90, cone_z: Expr = 90,
                          delaunay_points: int = PUNTOS_DELAUNAY, amplitude: Expr = 1.5, wavelength: Expr = 20,
                          seed: int = 42, smoothness: Expr | None = None, min_thickness: Expr | None = None,
                          point_count: int = 5, points: list[list[float]] | None = None, regularity: Expr = 65,
                          cells: int = 120, hole: Expr = 85):
    """
    body: nombre o id del sólido.
    pattern: voronoi, organic_voronoi, gyroid, schwarz_p, diamond, spinodoid, delaunay o honeycomb.
    cell_size: tamaño de celda en mm, para Gyroid, Schwarz P, Diamond, Spinodoid y Honeycomb.
    thickness: espesor de pared o diámetro de barra en mm; Spinodoid usa density en su lugar.
    skin: espesor de la piel exterior en mm, hacia adentro. Cero deja ver la celosía.
    mode: sheet (lámina) o network (red), para Gyroid, Schwarz P y Diamond.
    density: porcentaje de material para Spinodoid, mayor que 0 y menor que 100.
    cone_x: ángulo en grados alrededor de X para Spinodoid, de 0 a 90. Cero apaga ese cono.
    cone_y: lo mismo alrededor de Y.
    cone_z: lo mismo alrededor de Z.
    delaunay_points: cantidad de puntos de Delaunay, de 4 a 200.
    amplitude: amplitud en mm de la deformación del panal; cero da un panal recto.
    wavelength: largo de onda en mm de la deformación del panal.
    seed: semilla reproducible de los patrones con azar.
    smoothness: suavidad de las uniones, de 0 a 100 %. Por defecto cero; 50 para Voronoi orgánico.
    min_thickness: pared mínima imprimible en mm; si se omite, se toma de Preferencias.
    point_count: puntos automáticos de Voronoi (barras), de 3 a 200.
    points: puntos manuales XYZ en mm de Voronoi (barras); si se omite, se generan automáticamente.
    regularity: regularidad de los puntos automáticos de Voronoi (barras), de 0 a 100.
    cells: celdas de Voronoi orgánico, de 2 a 500.
    hole: tamaño de los agujeros de Voronoi orgánico, de 10 a 90 % de la celda.
    """
    if pattern == "organic_voronoi":
        pattern = "voronoi_organico"
    if smoothness is None:
        smoothness = 50 if pattern == "voronoi_organico" else 0
    return _crear_celosia(sesion, body, pattern, celda=cell_size, espesor=thickness, piel=skin,
                          tipo="lamina" if mode == "sheet" else "red", densidad=density,
                          cono_x=cone_x, cono_y=cone_y, cono_z=cone_z, puntos_delaunay=delaunay_points,
                          amplitud=amplitude, onda=wavelength, semilla=seed, suavidad=smoothness,
                          espesor_min=min_thickness, cantidad=point_count, puntos=points or [],
                          modo="automatico" if points is None else "manual", regularidad=regularity,
                          celdas=cells, agujero=hole)
