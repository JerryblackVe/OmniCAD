#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Rehace las miniaturas de los ejemplos de la pantalla de Inicio: clon/omnicad/recursos/ejemplos/<clave>.png
(render por CPU con fondo transparente, así sirven en todos los temas). Correr con el Python del venv."""
import sys
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "clon"))

from omnicad import RECURSOS, api  # noqa: E402
from omnicad.api.sesion import Sesion  # noqa: E402
from omnicad.ejemplo import EJEMPLOS, crear_ejemplo  # noqa: E402

for clave in EJEMPLOS:
    ruta = RECURSOS / "ejemplos" / f"{clave}.png"
    sesion = Sesion(crear_ejemplo(clave))
    api.llamar(sesion, "set_render_scene", {"reflections": False, "ground": False})
    respuesta = api.llamar(sesion, "render_image",
                           {"width": 320, "height": 240, "view": "iso", "transparent_background": True,
                            "quality": "final", "path": str(ruta), "overwrite": True})
    if respuesta["ok"]:                      # sin el margen vacío del render: la pieza llena la miniatura
        with Image.open(ruta) as imagen:
            recorte = imagen.crop(imagen.getbbox())
        recorte.save(ruta, optimize=True)
    print(clave, respuesta["ok"], respuesta.get("error") or recorte.size)
