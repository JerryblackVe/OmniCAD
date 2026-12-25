# -*- coding: utf-8 -*-
"""Vista previa 3D para el usuario: el documento como una página .html autocontenida."""
from pathlib import Path

from ..io_archivos.visor_html import escribir_visor
from .errores import error
from .herramientas_guardar_malla import cuerpos_a_exportar
from .registro import herramienta
from .sesion import borrar_carpetas, crear_carpeta


@herramienta("export_viewer", "documento", "Vista previa 3D para el usuario: escribe UN .html sin internet con los "
             "cuerpos visibles (girar, acercar, mover, 6 vistas y medidas en mm) y devuelve la ruta y las medidas, nunca "
             "la malla. No hace falta exportar antes. Tras cambiar una medida, llamala de nuevo con overwrite=true.")
def export_viewer(sesion, path: str, bodies: list[str] | None = None, overwrite: bool = False,
                  create_folders: bool = True, include_hidden: bool = False):
    """
    path: archivo .html a escribir.
    bodies: ids o nombres de los cuerpos (también los ocultos); vacío = los visibles.
    overwrite: true para reemplazar el archivo si ya existe.
    create_folders: true (por defecto) crea las carpetas de la ruta que no existen; false = FILE_NOT_FOUND.
    include_hidden: con bodies vacío, true muestra también los cuerpos ocultos en el navegador.
    """
    ruta = Path(path)
    if ruta.suffix.lower() not in (".html", ".htm") or ruta.is_dir():
        raise error("INVALID_ARGUMENTS", "path tiene que ser un archivo .html, p. ej. C:/piezas/soporte.html.")
    cuerpos = ([sesion.cuerpo(b) for b in dict.fromkeys(bodies)] if bodies
               else cuerpos_a_exportar(sesion, include_hidden))
    if ruta.exists() and not overwrite:
        raise error("FILE_EXISTS", f"Ya existe el archivo: {ruta}")
    nuevas = crear_carpeta(ruta.parent) if create_folders else []
    if not ruta.parent.is_dir():
        raise error("FILE_NOT_FOUND", f"No existe la carpeta: {ruta.parent}")
    try:
        datos = escribir_visor(cuerpos, ruta, sesion.doc.nombre)
    except BaseException:
        borrar_carpetas(nuevas)
        raise
    if nuevas:
        sesion.avisar(f"Se creó la carpeta {ruta.parent}.")
    return {"path": str(ruta.resolve()), "bodies": [c.id for c in cuerpos], **datos,
            "size_bytes": ruta.stat().st_size}
