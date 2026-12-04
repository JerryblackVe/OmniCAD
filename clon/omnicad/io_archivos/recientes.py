# -*- coding: utf-8 -*-
"""
Datos de los documentos recientes para la pantalla de Inicio y la API (P-256): tipo, si el archivo sigue estando,
cantidad de cuerpos y fecha en palabras. Solo mira archivos; sin Qt. La lista de rutas la guarda quien llama
(`Preferencias.recientes()`).
"""
import json
import time
import zipfile
import zlib
from pathlib import Path

from . import proyecto

TIPOS = {"diseno": "Diseño", "step": "STEP", "importado": "Importado"}


def tipo_de(ruta):
    extension = Path(ruta).suffix.lower()
    if extension in proyecto.EXTENSIONES:
        return "diseno"
    return "step" if extension in (".step", ".stp") else "importado"


def datos(ruta):
    """{"ruta", "nombre", "tipo", "existe", "modificado"} de una ruta reciente (`modificado`: segundos, o None)."""
    ruta = Path(ruta)
    try:
        modificado = ruta.stat().st_mtime if ruta.is_file() else None
    except (OSError, ValueError):
        modificado = None
    return {"ruta": str(ruta), "nombre": ruta.stem, "tipo": tipo_de(ruta), "existe": modificado is not None,
            "modificado": modificado}


def cuerpos(ruta):
    """Cantidad de cuerpos anotada al guardar el proyecto; None si no la tiene (archivo viejo, ajeno o dañado)."""
    if tipo_de(ruta) != "diseno":
        return None
    try:
        with zipfile.ZipFile(ruta) as z:
            n = json.loads(proyecto._leer_miembro(z, "manifiesto.json")).get("cuerpos")
    # RuntimeError: ErrorProyecto (miembro sobre el tope), cifrado, compresión desconocida o JSON anidado de más
    except (OSError, KeyError, ValueError, AttributeError, RuntimeError, zlib.error, zipfile.BadZipFile):
        return None
    return n if type(n) is int and n >= 0 else None


def fecha_relativa(instante, ahora=None):
    """«hace 5 min», «ayer»… de un instante en segundos; con más de 30 días, la fecha."""
    ahora = time.time() if ahora is None else ahora
    minutos = max(0, int((ahora - instante) // 60))
    if minutos < 1:
        return "hace un momento"
    if minutos < 60:
        return f"hace {minutos} min"
    if minutos < 24 * 60:
        return f"hace {minutos // 60} h"
    dias = minutos // (24 * 60)
    if dias == 1:
        return "ayer"
    if dias <= 30:
        return f"hace {dias} días"
    return time.strftime("%d/%m/%Y", time.localtime(instante))
