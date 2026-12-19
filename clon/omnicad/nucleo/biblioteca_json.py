# -*- coding: utf-8 -*-
"""Bibliotecas propias en un .json (materiales de análisis, reglas de plástico): leer y cambiar UNA entrada."""
import json
from pathlib import Path


def leer_biblioteca_json(ruta, clave):
    """{nombre: datos} guardados en `ruta` bajo `clave`; {} si no existe o está dañado (nunca lanza)."""
    try:
        datos = json.loads(Path(ruta).read_text(encoding="utf-8"))
        salida = datos.get(clave) if isinstance(datos, dict) else None
        return dict(salida) if isinstance(salida, dict) else {}
    except (OSError, ValueError):
        return {}


def escribir_biblioteca_json(ruta, clave, nombre, valor):
    """Cambia UNA entrada (None la borra) leyendo antes el archivo: otro proceso (la app y el servidor MCP) puede
    haber sumado las suyas. Escribe en un temporal y lo renombra: un corte no deja el archivo a medias."""
    ruta = Path(ruta)
    datos = leer_biblioteca_json(ruta, clave)
    if valor is None:
        datos.pop(nombre, None)
    else:
        datos[nombre] = valor
    ruta.parent.mkdir(parents=True, exist_ok=True)
    temporal = ruta.with_name(ruta.name + ".tmp")
    temporal.write_text(json.dumps({"version": 1, clave: datos}, ensure_ascii=False, indent=1), encoding="utf-8")
    temporal.replace(ruta)
