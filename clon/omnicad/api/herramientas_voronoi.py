"""Firmas MCP y CLI anteriores a Celosía, con sus formatos de paso originales."""
from ..timeline.ops_celosia import OpVoronoi, OpVoronoiOrganico
from .herramientas_celosia import _crear_celosia
from .registro import Expr, herramienta


@herramienta("create_voronoi", "solido",
             "Recorta una red de barras Voronoi dentro de un sólido. Conserva el resultado como cuerpo sólido.", modifica=True)
def create_voronoi(sesion, body: str, point_count: int = 5, thickness: Expr = 0.8,
                   regularity: Expr = 65, seed: int = 42, points: list[list[float]] | None = None):
    """
    body: nombre o id del sólido.
    point_count: cantidad de puntos automáticos (3 a 200; sujeta al límite de barras).
    thickness: diámetro de barra en mm.
    regularity: regularidad de la distribución automática, de 0 a 100.
    seed: semilla reproducible de los puntos automáticos.
    points: puntos manuales XYZ en mm; si se omite, se generan automáticamente.
    """
    return _crear_celosia(sesion, body, "voronoi", OpVoronoi, cantidad=point_count,
                          espesor=thickness, regularidad=regularity, semilla=seed,
                          modo="automatico" if points is None else "manual", puntos=points or [])


@herramienta("create_organic_voronoi", "solido",
             "Convierte un sólido en una cáscara hueca de malla estanca, con las aristas redondeadas y un agujero "
             "redondeado por celda de Voronoi (lista para imprimir). El sólido pasa a ser un cuerpo de malla.", modifica=True)
def create_organic_voronoi(sesion, body: str, cells: int = 120, wall: Expr = 2.0, hole: Expr = 85,
                           smoothness: Expr = 50, seed: int = 42, min_thickness: Expr | None = None):
    """
    body: nombre o id del sólido.
    cells: cantidad total de celdas (2 a 500), más chicas cerca de las aristas.
    wall: espesor de pared en mm, hacia adentro.
    hole: tamaño del agujero en % de la celda, de 10 a 90.
    smoothness: redondeo de aristas, agujeros y uniones, de 0 a 100 %.
    seed: semilla reproducible del reparto de celdas.
    min_thickness: pared más fina imprimible en mm (los nervios no bajan de ahí; avisa si al medir queda menos); si se omite, la de Preferencias (impresion/pared_min_mm).
    """
    return _crear_celosia(sesion, body, "voronoi_organico", OpVoronoiOrganico, celdas=cells, espesor=wall,
                          agujero=hole, suavidad=smoothness, semilla=seed, espesor_min=min_thickness)
