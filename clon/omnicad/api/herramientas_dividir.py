"""División, sustitución y eliminación mediante referencias persistentes."""
from typing import Literal

from ..nucleo import impresion
from ..timeline import entidades as ent
from ..timeline.operaciones import Contexto
from ..timeline.ops_modificar import (OpBorrarCaras, OpDividirCara, OpDividirCuerpo, OpDivisionSilueta, OpEditarCara,
                                      OpQuitar, OpReemplazarCara)
from .herramientas_boceto import texto_expr
from .herramientas_construccion import Referencia, _crear, _referencia
from .herramientas_modificar import Elementos, _refs
from .herramientas_solido import Cuerpos, _agregar, _ids_cuerpos
from .errores import error
from .registro import Expr, herramienta


@herramienta("split_face", "solido", "Divide caras con un plano, cara, arista o curva de boceto. split_type: surface "
             "(proyecta la herramienta sobre la cara, por defecto), vector (la proyecta a lo largo de direction y parte "
             "una vez por cada cruce) o closest_point (cada punto de la herramienta va al más cercano de la cara).",
             modifica=True)
def split_face(sesion, faces: Elementos, tool: Referencia, extend: bool = True, body: str | None = None,
               split_type: Literal["surface", "vector", "closest_point"] = "surface",
               direction: Referencia | None = None, chain: bool = False):
    """
    faces: caras a dividir: selector, ids de find_faces o lista de ambos.
    tool: plano, cara, arista o {sketch, curve}; acepta id/nombre de construcción, selector o id de find_faces/find_edges.
    extend: extiende la herramienta de división (solo con split_type=surface).
    body: cuerpo donde se evalúan los selectores; vacío = el único cuerpo.
    split_type: surface, vector o closest_point; vector y closest_point necesitan curvas, aristas o una cara como tool.
    direction: dirección de proyección con split_type=vector: eje X/Y/Z, eje o arista recta de construcción, plano o cara plana (su normal).
    chain: true suma a las caras las que les siguen tangentes (Chain Selection).
    """
    refs, _ = _refs(sesion, faces, "cara", body)
    if split_type == "vector" and direction is None:
        raise error("INVALID_ARGUMENTS", "split_type=vector necesita direction.")
    if split_type != "vector" and direction is not None:
        raise error("INVALID_ARGUMENTS", "direction solo vale con split_type=vector.")
    permitidas = {"plano", "cara", "arista", "curva_boceto"} if split_type == "surface" else {"cara", "arista", "curva_boceto"}
    corte = _referencia(sesion, tool, permitidas, body)
    extra = {}
    if split_type != "surface":
        extra["tipo"] = {"vector": "vector", "closest_point": "cercano"}[split_type]
    if direction is not None:
        extra["direccion"] = _referencia(sesion, direction, {"plano", "cara", "eje", "arista"}, body, "direccion")
    return _agregar(sesion, _crear(sesion, OpDividirCara, caras=refs, herramienta=corte, extender=extend, cadena=bool(chain),
                                   **extra))


@herramienta("split_body", "solido", "Parte un cuerpo en varios con planos, caras, otros cuerpos o curvas de un boceto "
             "(cortan a lo largo de la normal del boceto). Con una lista, todas en un paso. Devuelve cuántas piezas quedan "
             "(pieces), la caja de la más grande en mm (largest_size) y si todas entran en una cama de 256 mm (fits_bed).",
             modifica=True)
def split_body(sesion, body: str, tool: str | dict | list[str | dict], extend: bool = True):
    """
    body: id o nombre del cuerpo a dividir.
    tool: plano de origen/construcción, una cara (selector o id), cuerpo herramienta por id/nombre o {body: nombre}, o
        curva de boceto {sketch, curve}; o una lista de cualquiera de ellas.
    extend: extiende la herramienta de división.
    """
    cuerpo = sesion.cuerpo(body)
    lista = tool if isinstance(tool, list) else [tool]
    if not lista:
        raise error("INVALID_ARGUMENTS", "Elegí al menos una herramienta de división.")
    corte = [_referencia(sesion, t, {"plano", "cara", "cuerpo", "curva_boceto"}, cuerpo.id) for t in lista]
    if len(corte) == 1:
        corte = corte[0]
    antes = set(sesion.doc.estado_final.cuerpos) - {cuerpo.id}
    res = _agregar(sesion, _crear(sesion, OpDividirCuerpo, cuerpo=cuerpo.id, herramienta=corte, extender=extend))
    solidas = [c.forma for i, c in sesion.doc.estado_final.cuerpos.items() if i not in antes and c.tipo == "solido"]
    if solidas:      # P-734; una superficie partida no se imprime
        piezas, mayor, entran = impresion.resumen_piezas(solidas)
        res.update(pieces=piezas, largest_size=[round(m, 3) for m in mayor], fits_bed=entran)
    return res


@herramienta("silhouette_split", "solido", "Divide un cuerpo por su silueta vista desde una dirección. operation: "
             "faces_only (solo parte las caras; el cuerpo sigue siendo uno), shelled_body (parte en dos un cuerpo "
             "vaciado) o solid_body (parte en dos un sólido). Las dos últimas necesitan que la línea de partición sea "
             "plana.", modifica=True)
def silhouette_split(sesion, body: str, direction: Referencia = "Z",
                     operation: Literal["faces_only", "shelled_body", "solid_body"] = "faces_only"):
    """
    body: id o nombre del cuerpo de destino.
    direction: eje, arista recta, plano o cara plana: X/Y/Z, XY/XZ/YZ, construcción, selector o id.
    operation: faces_only, shelled_body (cuerpo vaciado) o solid_body (cuerpo sólido).
    """
    cuerpo = sesion.cuerpo(body)
    ref = _referencia(sesion, direction, {"plano", "cara", "eje", "arista"}, cuerpo.id, "direccion")
    return _agregar(sesion, _crear(sesion, OpDivisionSilueta, cuerpo=cuerpo.id, direccion=ref,
                                   operacion={"faces_only": "caras", "shelled_body": "vaciado",
                                              "solid_body": "solido"}[operation]))


@herramienta("replace_face", "solido", "Lleva caras de un cuerpo hasta otra cara o un plano.", modifica=True)
def replace_face(sesion, faces: Elementos, target: Referencia, body: str | None = None, tangent_chain: bool = False):
    """
    faces: caras de origen: selector, ids de find_faces o lista.
    target: una cara o plano de destino: selector, id de find_faces, XY/XZ/YZ o construcción por id/nombre.
    body: cuerpo donde se evalúan los selectores; vacío = el único cuerpo.
    tangent_chain: true suma a las caras de origen las que les siguen tangentes (Tangent Chain).
    """
    refs, _ = _refs(sesion, faces, "cara", body)
    destino = _referencia(sesion, target, {"plano", "cara"}, body)
    return _agregar(sesion, _crear(sesion, OpReemplazarCara, caras=refs, destino=destino, cadena_tangente=bool(tangent_chain)))


def _milimetros(sesion, valor):
    return Contexto(sesion.doc.parametros.valores()).evaluar(texto_expr(valor))


@herramienta("get_face_grid", "inspeccion", "Grilla de control de una cara para edit_face (no cambia el documento): sus puntos sobre "
             "la cara, cuáles mueven el contorno (contour: las caras vecinas lo siguen) y cuáles quedan fijos (fixed: en una costura o "
             "afuera de la cara).")
def get_face_grid(sesion, face: Elementos, length_factor: int = 1, width_factor: int = 1, body: str | None = None,
                  length_cuts: list[float] | None = None, width_cuts: list[float] | None = None, contour_spacing: Expr = 0):
    """
    face: una cara: selector o id de find_faces.
    length_factor: Factor de longitud, desde 1: la grilla tiene length_factor + 3 puntos a lo largo.
    width_factor: Factor de anchura, desde 1: la grilla tiene width_factor + 3 puntos a lo ancho.
    body: cuerpo donde se evalúa el selector; vacío = el único cuerpo.
    length_cuts: líneas de más a lo largo, como fracciones de 0 a 1 (las que dejó extrude en edit_face).
    width_cuts: líneas de más a lo ancho, como fracciones de 0 a 1.
    contour_spacing: Espaciado de contorno en mm: suma una fila de cuadros a esa distancia del contorno; 0 = ninguna.
    """
    from ..nucleo import editar_cara
    refs, _ = _refs(sesion, face, "cara", body)
    if len(refs) != 1:
        raise error("INVALID_ARGUMENTS", "Elegí una sola cara.")
    g = editar_cara.grilla_cara(ent.resolver(refs[0], sesion.doc.estado_final).forma, length_factor, width_factor, length_cuts or (),
                                width_cuts or (), _milimetros(sesion, contour_spacing))
    return {"size": list(g["fijos"].shape), "points": [[[round(float(x), 6) for x in p] for p in fila] for fila in g["puntos"]],
            "fixed": [[bool(x) for x in fila] for fila in g["fijos"]], "contour": [[bool(x) for x in fila] for fila in g["contorno"]]}


@herramienta("edit_face", "solido", "Deforma una cara con una grilla de control (Editar cara): mueve puntos de la grilla. Si un punto "
             "toca el contorno, las caras vecinas siguen al borde nuevo, cada una sobre su superficie. extrude hace lo de Alt en Fusion: "
             "suma líneas alrededor de los puntos antes de moverlos. get_face_grid muestra la grilla.", modifica=True)
def edit_face(sesion, face: Elementos, moves: list[dict], length_factor: int = 1, width_factor: int = 1, body: str | None = None,
              length_cuts: list[float] | None = None, width_cuts: list[float] | None = None, contour_spacing: Expr = 0,
              extrude: bool = False):
    """
    face: una cara: selector o id de find_faces.
    moves: puntos a mover: [{"u": i, "v": j, "offset": [dx, dy, dz]}], con i y j desde 0 y el desplazamiento en mm.
    length_factor: Factor de longitud, desde 1 (Dividir caras).
    width_factor: Factor de anchura, desde 1 (Dividir caras).
    body: cuerpo donde se evalúa el selector; vacío = el único cuerpo.
    length_cuts: líneas de más a lo largo, como fracciones de 0 a 1.
    width_cuts: líneas de más a lo ancho, como fracciones de 0 a 1.
    contour_spacing: Espaciado de contorno en mm o expresión: suma una fila de cuadros a esa distancia del contorno; 0 = ninguna.
    extrude: true suma una línea de cada lado de los puntos de moves (Alt en Fusion); u y v son los de la grilla de antes.
    """
    refs, _ = _refs(sesion, face, "cara", body)
    if len(refs) != 1:
        raise error("INVALID_ARGUMENTS", "Elegí una sola cara.")
    try:
        despl = {f"{int(m['u'])},{int(m['v'])}": [float(x) for x in m["offset"]] for m in moves}
    except (KeyError, TypeError, ValueError) as e:
        raise error("INVALID_ARGUMENTS", 'Cada movimiento es {"u": i, "v": j, "offset": [dx, dy, dz]}.') from e
    if any(len(d) != 3 for d in despl.values()):
        raise error("INVALID_ARGUMENTS", "offset lleva tres números: dx, dy y dz.")
    cortes_u, cortes_v = list(length_cuts or ()), list(width_cuts or ())
    if extrude:
        if not despl:
            raise error("INVALID_ARGUMENTS", "extrude necesita los puntos a mover en moves.")
        from ..nucleo import editar_cara
        cara = ent.resolver(refs[0], sesion.doc.estado_final).forma
        puntos = {tuple(map(int, k.split(","))) for k in despl}
        r = editar_cara.extruir_grilla(editar_cara.divisiones(cara, length_factor, width_factor, cortes_u, cortes_v,
                                                              _milimetros(sesion, contour_spacing)), {}, puntos)
        despl = {"{},{}".format(*r["puntos"][tuple(map(int, k.split(",")))]): d for k, d in despl.items()}
        cortes_u, cortes_v = cortes_u + r["cortes_u"], cortes_v + r["cortes_v"]
    return _agregar(sesion, _crear(sesion, OpEditarCara, cara=refs[0], n_u=length_factor, n_v=width_factor, desplazamientos=despl,
                                   cortes_u=cortes_u, cortes_v=cortes_v, espaciado=texto_expr(contour_spacing)))


@herramienta("remove_bodies", "solido", "Quita cuerpos del diseño conservando la operación en el timeline.", modifica=True)
def remove_bodies(sesion, bodies: Cuerpos):
    """
    bodies: id, nombre o lista de cuerpos a quitar.
    """
    ids = _ids_cuerpos(sesion, bodies)
    if not ids:
        raise error("INVALID_ARGUMENTS", "Elegí los cuerpos a quitar.")
    return _agregar(sesion, _crear(sesion, OpQuitar, cuerpos=list(dict.fromkeys(ids))))


@herramienta("delete_faces", "solido", "Borra caras y cierra el hueco extendiendo sus vecinas.", modifica=True)
def delete_faces(sesion, faces: Elementos, body: str | None = None):
    """
    faces: caras a borrar: selector, ids de find_faces o lista.
    body: cuerpo donde se evalúan los selectores; vacío = el único cuerpo.
    """
    refs, _ = _refs(sesion, faces, "cara", body)
    return _agregar(sesion, _crear(sesion, OpBorrarCaras, caras=refs))
