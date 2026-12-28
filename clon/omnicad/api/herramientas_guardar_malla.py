# -*- coding: utf-8 -*-
"""Guardar como malla con los mismos controles que el diálogo."""
from pathlib import Path
from typing import Literal

from ..io_archivos import exportar as ex
from ..timeline.ops_ensamblar import cuerpos_ocultos
from .errores import error
from .registro import herramienta
from .sesion import borrar_carpetas, crear_carpeta


def cuerpos_a_exportar(sesion, include_hidden):
    """Los cuerpos del modelo (sin patrones planos) que se exportan cuando no se nombran: solo los visibles (B-942)."""
    estado = sesion.doc.estado_final
    todos = list(estado.cuerpos.values())
    if include_hidden:
        return todos
    ocultos = cuerpos_ocultos(estado, sesion.doc.propiedad("__navegador__", "ocultos", []))
    visibles = [c for c in todos if c.id not in ocultos]
    if todos and not visibles:
        raise error("INVALID_ARGUMENTS", "Todos los cuerpos están ocultos: no hay nada para exportar.",
                    "Pasá include_hidden=true o nombrá los cuerpos en bodies.")
    if len(visibles) < len(todos):
        sesion.avisar(f"{len(todos) - len(visibles)} cuerpo(s) oculto(s) quedaron afuera (include_hidden=true los suma).")
    return visibles


@herramienta("export_mesh", "documento", "Guardar como malla: 3MF, STL binario/ASCII u OBJ, unidades, un archivo "
             "o uno por cuerpo y refinado con recuento de triángulos. Cada cuerpo lleva su nombre y color en 3MF "
             "(m:colorgroup) y OBJ (con su .mtl al lado); STL no tiene color y solo el ASCII separa los cuerpos "
             "por nombre. Sin bodies exporta solo los cuerpos visibles (include_hidden=true suma los ocultos). "
             "Las mallas existentes conservan sus facetas; "
             "los controles personalizados de arista y aspecto también las subdividen. Con purpose=print_utility "
             "abre además el archivo en una utilidad de impresión (slicer) instalada.")
def export_mesh(sesion, path: str, bodies: list[str] | None = None,
                format: Literal["3mf", "stl_binario", "stl_ascii", "obj"] = "stl_binario",
                units: Literal["mm", "cm", "m", "in", "ft"] = "mm",
                structure: Literal["un_archivo", "uno_por_cuerpo"] = "un_archivo",
                refinement: Literal["bajo", "medio", "alto", "personalizado"] = "personalizado",
                surface_deviation: float = 0.02, normal_deviation: float = ex.ANGULO_MALLA,
                maximum_edge_length: float = 0.0, aspect_ratio: float = 0.0,
                overwrite: bool = False, create_folders: bool = True,
                purpose: Literal["export", "print_utility"] = "export", application: str = "",
                include_hidden: bool = False):
    """
    path: archivo de destino con extensión correspondiente al formato (.3mf, .stl u .obj).
    bodies: ids o nombres de los cuerpos; vacío = los visibles del modelo, sin patrones planos.
    format: 3mf, stl_binario, stl_ascii u obj.
    units: unidad del archivo: mm, cm, m, in o ft; el modelo sigue en mm.
    structure: un_archivo o uno_por_cuerpo; los separados llevan índice y nombre del cuerpo.
    refinement: bajo, medio, alto o personalizado; solo este último usa los cuatro controles numéricos.
    surface_deviation: desviación máxima de superficie en mm (por defecto 0,02).
    normal_deviation: desviación angular en grados (por defecto 0,3 radianes expresados en grados).
    maximum_edge_length: longitud máxima de arista en mm; 0 = sin límite.
    aspect_ratio: arista mayor / altura menor, mayor que 1,154701; 0 = sin límite.
    overwrite: true permite reemplazar archivos existentes; se comprueban todos antes de escribir.
    create_folders: true crea las carpetas que faltan; false falla si la carpeta no existe.
    purpose: export solo guarda el archivo; print_utility lo guarda y lo abre en la utilidad de impresión.
    application: con print_utility, nombre de una utilidad instalada (OrcaSlicer, PrusaSlicer, Bambu Studio, UltiMaker Cura,
        Creality Print) o ruta de un programa (Personalizada); vacío = la primera instalada. Sin ninguna, solo guarda y avisa.
    include_hidden: con bodies vacío, true exporta también los cuerpos ocultos en el navegador (ojo propio o del componente).
    """
    if not path.strip() or Path(path).is_dir():
        raise error("INVALID_ARGUMENTS", "path debe ser un archivo de destino con extensión.")
    cuerpos = ([sesion.cuerpo(b) for b in dict.fromkeys(bodies)] if bodies
               else cuerpos_a_exportar(sesion, include_hidden))
    ruta = Path(path)
    ejecutable = None
    if purpose == "print_utility":
        try:
            ejecutable = ex.resolver_utilidad(application)
        except ex.ErrorExportacion as e:
            raise error("FILE_NOT_FOUND", str(e)) from e
    rutas = ex.rutas_malla(cuerpos, ruta, formato=format, estructura=structure)
    for destino in [a for r in rutas for a in ex.archivos_de_malla(r)]:
        if destino.exists() and not overwrite:
            raise error("FILE_EXISTS", f"Ya existe el archivo: {destino}")
    nuevas = crear_carpeta(ruta.parent) if create_folders else []
    if not ruta.parent.is_dir():
        raise error("FILE_NOT_FOUND", f"No existe la carpeta: {ruta.parent}")
    avisos = []
    try:
        n = ex.exportar_malla(cuerpos, ruta, formato=format, unidades=units, estructura=structure,
                              refinamiento=refinement, desviacion=surface_deviation, angulo=normal_deviation,
                              longitud_maxima=maximum_edge_length, relacion_aspecto=aspect_ratio,
                              sobrescribir=overwrite, propiedades=sesion.doc.propiedades, avisos=avisos)
    except BaseException:
        borrar_carpetas(nuevas)
        raise
    if nuevas:
        sesion.avisar(f"Se creó la carpeta {ruta.parent}.")
    for aviso in avisos:
        sesion.avisar(aviso + ".")
    abierto = None
    if purpose == "print_utility":
        if ejecutable is None:
            sesion.avisar("No hay ninguna utilidad de impresión instalada: el archivo quedó guardado, pero no se abrió en ninguna.")
        else:
            ex.abrir_en_utilidad(ejecutable, rutas)
            abierto = str(ejecutable)
    return {"paths": [str(p.resolve()) for p in rutas], "format": format, "units": units,
            "bodies": [c.id for c in cuerpos], "triangles": n,
            "size_bytes": sum(p.stat().st_size for p in rutas), "opened_in": abierto}
