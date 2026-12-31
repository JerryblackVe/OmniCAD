# -*- coding: utf-8 -*-
"""OmniCAD — CAD 3D paramétrico minimalista (re-implementación limpia, uso educativo)."""
import os
from pathlib import Path

# P-244: un hilo de OpenBLAS en todo proceso de OmniCAD (ventana, CLI, MCP, hijos), antes de que se importe numpy. Con
# uno por núcleo, las cuentas chicas del solver y de Inspeccionar tardan mucho más (200×200: 0,3 ms contra cientos
# con la máquina cargada) y cada proceso reserva ~700 MB de más (B-1053). Si el usuario puso la variable, vale la suya.
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

VERSION = "0.5.5"
NOMBRE_APP = "OmniCAD"
RECURSOS = Path(__file__).resolve().parent / "recursos"     # ícono (.ico y .png) y portada de la pantalla de carga


def carpeta_datos():
    """Donde la app guarda lo suyo (autoguardado, temas, puente.json…): %LOCALAPPDATA%/OmniCAD en Windows y
    ~/.local/share/OmniCAD en Linux y macOS (la misma regla que el complemento de Fusion, `OmniCADPuente.py`)."""
    base = os.environ.get("LOCALAPPDATA")
    return (Path(base) if base else Path.home() / ".local" / "share") / NOMBRE_APP
