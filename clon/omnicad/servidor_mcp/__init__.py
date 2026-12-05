# -*- coding: utf-8 -*-
"""
Servidor MCP de OmniCAD (stdio y HTTP local). Las herramientas salen solas de `omnicad.api.catalogo()`.

    python -m omnicad.servidor_mcp [--modo auto|vivo|sin_ventana] [--doc ruta.omnicad] [--toolsets a,b] [--dev]
                                  [--http --port 27190]

El paquete no se llama `omnicad/mcp` porque chocaría con el paquete `mcp` del SDK.
"""
import os

# Antes de numpy: con un hilo por núcleo, OpenBLAS reserva ~700 MB por proceso (924 → 216 MB comprometidos), y cada
# sesión de agente y cada pedido del Asistente abre un servidor. Sin memoria, Windows no lanza los CLI (B-1053).
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

from .principal import main  # noqa: E402
from .servidor import ServidorOmniCAD, crear_servidor  # noqa: E402

__all__ = ["main", "crear_servidor", "ServidorOmniCAD"]
