# -*- coding: utf-8 -*-
"""Vista previa 3D para el usuario: el documento como una página .html autocontenida.

Decisión de Gerardo (2026-12-31): es solo para agentes (OpenCode, Claude Code…); no lleva botón en la ventana.
"""
from pathlib import Path

from ..io_archivos.visor_html import escribir_visor
from ..io_archivos.visor_mover import mecanismos
from .errores import error
from .herramientas_guardar_malla import cuerpos_a_exportar
from .registro import herramienta
from .sesion import borrar_carpetas, crear_carpeta


@herramienta("export_viewer", "documento", "Vista previa 3D para el usuario: escribe UN .html sin internet con los "
             "cuerpos visibles y su color. En la página se gira, se mide, se toca un punto para copiar el pedido de un "
             "cambio, se corta, se separan las piezas, se anima el armado y se ve si cada una se puede imprimir (capa "
             "por capa: islas, voladizos, estabilidad, paredes finas y la cama). Si hay uniones con movimiento (giro, "
             "corredera, vínculos, topes, cadenas), en «Ver» las piezas se arrastran y se mueven como en el ensamble. "
             "Devuelve la ruta, las medidas, el orden de armado, las piezas a revisar y en moving lo que se puede "
             "mover, nunca la malla. No hace falta exportar antes. Tras cambiar una medida, "
             "llamala de nuevo con overwrite=true.")
def export_viewer(sesion, path: str, bodies: list[str] | None = None, overwrite: bool = False,
                  create_folders: bool = True, include_hidden: bool = False, print_check: bool = True,
                  bed_size: int = 220, min_thickness: float = 0.8, time_limit: float = 60.0):
    """
    path: archivo .html a escribir.
    bodies: ids o nombres de los cuerpos (también los ocultos); vacío = los visibles.
    overwrite: true para reemplazar el archivo si ya existe.
    create_folders: true (por defecto) crea las carpetas de la ruta que no existen; false = FILE_NOT_FOUND.
    include_hidden: con bodies vacío, true muestra también los cuerpos ocultos en el navegador.
    print_check: true (por defecto) simula la impresión de cada pieza; false arma la página más rápido sin eso.
    bed_size: lado de la cama de la impresora en mm, elegida al abrir la página (se puede cambiar ahí).
    min_thickness: espesor de pared en mm por debajo del cual se pinta la zona como pared fina.
    time_limit: segundos como máximo para la revisión de impresión; lo que no llegue queda dicho en la página.
    """
    ruta = Path(path)
    if ruta.suffix.lower() not in (".html", ".htm") or ruta.is_dir():
        raise error("INVALID_ARGUMENTS", "path tiene que ser un archivo .html, p. ej. C:/piezas/soporte.html.")
    if not (bed_size > 0 and min_thickness >= 0 and time_limit >= 0):
        raise error("INVALID_ARGUMENTS", "bed_size tiene que ser mayor que 0; min_thickness y time_limit, 0 o más.")
    cuerpos = ([sesion.cuerpo(b) for b in dict.fromkeys(bodies)] if bodies
               else cuerpos_a_exportar(sesion, include_hidden))
    if ruta.exists() and not overwrite:
        raise error("FILE_EXISTS", f"Ya existe el archivo: {ruta}")
    nuevas = crear_carpeta(ruta.parent) if create_folders else []
    if not ruta.parent.is_dir():
        raise error("FILE_NOT_FOUND", f"No existe la carpeta: {ruta.parent}")
    try:
        try:
            mecs, cadenas, sin_mover = mecanismos(sesion.doc, [c.id for c in cuerpos])
        except Exception as e:  # noqa: BLE001 — mover es un extra: sin él la página sale igual
            mecs, cadenas, sin_mover = [], {}, [f"En la página las piezas no se mueven: {type(e).__name__}."]
        datos = escribir_visor(cuerpos, ruta, sesion.doc.nombre, sesion.doc.propiedades, simular=print_check,
                               cama=bed_size, espesor_minimo=min_thickness, tope_s=time_limit, mover=(mecs, cadenas))
    except BaseException:
        borrar_carpetas(nuevas)
        raise
    if not datos.pop("print_complete"):
        sesion.avisar("La revisión de impresión quedó incompleta por time_limit: la página dice qué faltó.")
    for aviso in sin_mover:
        sesion.avisar(aviso)
    if mecs:
        datos["moving"] = [m["n"] for m in mecs]
    if nuevas:
        sesion.avisar(f"Se creó la carpeta {ruta.parent}.")
    return {"path": str(ruta.resolve()), "bodies": [c.id for c in cuerpos], **datos,
            "size_bytes": ruta.stat().st_size}
