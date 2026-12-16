# -*- coding: utf-8 -*-
"""Regenera el logotipo de OmniCAD desde `clon/omnicad/recursos/omnicad.svg` (fuente vectorial).

Escribe `omnicad_256.png`, `omnicad_512.png` y `omnicad.ico` (16/24/32/48/256, PNG dentro del ICO)
en `clon/omnicad/recursos/` y el maestro `docs/diseno/icono_omnicad_1024.png`.
Uso (desde la raíz del repo):  clon/.venv/Scripts/python.exe scripts/generar_logo.py
(Sin QtSvg no hay forma fiel de rasterizar los degradés: es el mismo PySide6 de la app.)
"""
import os
import struct
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "clon"))

from PySide6.QtCore import QByteArray, QBuffer, QIODevice  # noqa: E402
from PySide6.QtGui import QGuiApplication, QImage, QPainter  # noqa: E402
from PySide6.QtSvg import QSvgRenderer  # noqa: E402

from omnicad import RECURSOS  # noqa: E402

RAIZ = Path(__file__).resolve().parent.parent
FUENTE = RECURSOS / "omnicad.svg"


def _png(rend, lado):
    img = QImage(lado, lado, QImage.Format_ARGB32)
    img.fill(0)
    p = QPainter(img)
    rend.render(p)
    p.end()
    datos = QByteArray()
    buf = QBuffer(datos)
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "PNG")
    return bytes(datos)


def _ico(imagenes):
    """ICO con PNG embebidos (válido desde Windows Vista; lo lee QIcon y el instalador)."""
    cabecera = struct.pack("<HHH", 0, 1, len(imagenes))
    entradas, cuerpo = b"", b""
    desplazamiento = len(cabecera) + 16 * len(imagenes)
    for lado, png in imagenes:
        b = 0 if lado >= 256 else lado
        entradas += struct.pack("<BBBBHHII", b, b, 0, 0, 1, 32, len(png), desplazamiento)
        cuerpo += png
        desplazamiento += len(png)
    return cabecera + entradas + cuerpo


def main():
    app = QGuiApplication([])          # noqa: F841 (hace falta para QPainter/QImage)
    rend = QSvgRenderer(str(FUENTE))
    if not rend.isValid():
        raise SystemExit(f"No se pudo leer {FUENTE}")
    (RECURSOS / "omnicad_256.png").write_bytes(_png(rend, 256))
    (RECURSOS / "omnicad_512.png").write_bytes(_png(rend, 512))
    (RECURSOS / "omnicad.ico").write_bytes(_ico([(n, _png(rend, n)) for n in (16, 24, 32, 48, 256)]))
    maestro = RAIZ / "docs" / "diseno" / "icono_omnicad_1024.png"
    maestro.parent.mkdir(parents=True, exist_ok=True)
    maestro.write_bytes(_png(rend, 1024))
    print("logo regenerado desde", FUENTE.name)


if __name__ == "__main__":
    main()
