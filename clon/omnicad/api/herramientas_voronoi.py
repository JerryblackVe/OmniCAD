"""Acceso MCP y CLI a Voronoi 3D."""
from ..timeline.ops_voronoi import OpVoronoi, OpVoronoiOrganico
from .errores import error
from .herramientas_boceto import texto_expr
from .herramientas_solido_extra import _crear
from .registro import Expr, herramienta


@herramienta("create_voronoi", "solido",
             "Recorta una red de barras Voronoi dentro de un sólido, sin fusionarlas. "
             "El volumen del compuesto puede contar solapes.", modifica=True)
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
    if type(point_count) is not int or not 3 <= point_count <= 200:
        raise error("INVALID_ARGUMENTS", "Cantidad de puntos: entre 3 y 200.")
    if type(seed) is not int or not 0 <= seed < 2**31:
        raise error("INVALID_ARGUMENTS", "Variación fuera de rango.")
    if points is not None and (not 3 <= len(points) <= 200 or any(len(p) != 3 for p in points)):
        raise error("INVALID_ARGUMENTS", "Ingresá de 3 a 200 puntos XYZ.")
    return _crear(sesion, OpVoronoi, cuerpo=sesion.cuerpo(body).id, cantidad=point_count,
                  espesor=texto_expr(thickness), regularidad=texto_expr(regularity), semilla=seed,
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
    if min_thickness is None:
        from .herramientas_preferencias import pared_minima
        min_thickness = f"{pared_minima():g} mm"
    if type(cells) is not int or not 2 <= cells <= 500:
        raise error("INVALID_ARGUMENTS", "Celdas: entre 2 y 500.")
    if type(seed) is not int or not 0 <= seed < 2**31:
        raise error("INVALID_ARGUMENTS", "Variación fuera de rango.")
    return _crear(sesion, OpVoronoiOrganico, cuerpo=sesion.cuerpo(body).id, celdas=cells, espesor=texto_expr(wall),
                  agujero=texto_expr(hole), suavidad=texto_expr(smoothness), semilla=seed,
                  espesor_min=texto_expr(min_thickness))
