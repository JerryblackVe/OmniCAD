"""Acceso MCP y CLI a Voronoi 3D."""
from ..timeline.ops_voronoi import OpVoronoi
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
