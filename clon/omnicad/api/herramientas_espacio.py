# -*- coding: utf-8 -*-
"""Espacio de trabajo por MCP y CLI (P-397): lo mismo que Preferencias › General › Espacio de trabajo."""
import json
import os
import tempfile
from pathlib import Path

from . import espacio_trabajo as et
from .errores import error
from .herramientas_preferencias import _ajustes
from .registro import herramienta


@herramienta("export_workspace", "documento", "Guarda tu espacio de trabajo en un archivo .json para llevarlo a otra PC o "
             "pasárselo a otra persona: tema, fuente y colores, cinta, herramientas ocultas y atajos. No incluye el "
             "diseño ni preferencias de cada PC (gráficos, unidades, asistente, claves).")
def export_workspace(sesion, path: str, name: str = "", overwrite: bool = False):
    """
    path: archivo .json a escribir; la carpeta tiene que existir.
    name: nombre del espacio, solo para reconocerlo (hasta 80 letras).
    overwrite: true para reemplazar un archivo existente.
    """
    ruta = Path(path).expanduser()
    if not path.strip() or not ruta.name or ruta.is_dir() or ruta.suffix.lower() != ".json":
        raise error("INVALID_ARGUMENTS", "path debe indicar un archivo .json.")
    if not ruta.parent.is_dir():
        raise error("FILE_NOT_FOUND", f"No existe la carpeta: {ruta.parent}")
    if ruta.exists() and not overwrite:
        raise error("FILE_EXISTS", f"Ya existe el archivo: {ruta}")
    datos = json.dumps(et.exportar(_ajustes(), name), ensure_ascii=False, indent=2, sort_keys=True).encode("utf-8")
    with tempfile.NamedTemporaryFile(dir=ruta.parent, delete=False) as f:
        temporal = Path(f.name)
        f.write(datos)
    try:
        os.replace(temporal, ruta)
    finally:
        temporal.unlink(missing_ok=True)
    return {"path": str(ruta.resolve()), "size_bytes": len(datos)}


@herramienta("import_workspace", "documento", "Aplica un espacio de trabajo guardado con export_workspace: reemplaza el "
             "tema, la apariencia, la cinta, las herramientas ocultas y los atajos por los del archivo. Lo que no sirve "
             "(un plugin que falta, un atajo repetido) se ignora y se avisa; lo demás se aplica. No modifica el "
             "documento ni entra en deshacer; la ventana lo toma al aplicar preferencias.", modifica=True,
             transaccion=False)
def import_workspace(sesion, path: str, dry_run: bool = False):
    """
    path: archivo .json de export_workspace.
    dry_run: true solo dice qué cambiaría y avisa lo que se ignoraría, sin guardar nada.
    """
    cambios, avisos, propio = et.leer(et.cargar_archivo(Path(path).expanduser()))
    if not dry_run:
        et.aplicar(_ajustes(), cambios, propio)
    for aviso in avisos:
        sesion.avisar(aviso)
    return {"applied": [] if dry_run else sorted(cambios), "would_apply": sorted(cambios), "warnings": avisos,
            "dry_run": dry_run}
