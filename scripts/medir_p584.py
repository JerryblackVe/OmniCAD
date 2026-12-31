# -*- coding: utf-8 -*-
"""P-584: ms de redibujar un boceto de 400 curvas sin y con la placa de video, 3 vueltas intercaladas.
No muestra ninguna ventana ni mueve el mouse. Desde clon/: .venv/Scripts/python.exe ../scripts/medir_p584.py"""
import os
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

CURVAS, CUADROS = 400, 30


def una():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "clon"))
    from PySide6.QtWidgets import QApplication
    app = QApplication([])
    from omnicad.nucleo import geometria as g
    from omnicad.restricciones import Boceto
    from omnicad.timeline.parametros import TablaParametros
    from omnicad.ui import boceto_placa
    from omnicad.ui.editor_boceto import Lienzo
    b = Boceto()
    for i in range(CURVAS):
        x, y = -190 + 19 * (i % 20), -95 + 10 * (i // 20)
        if i % 4 == 0:
            b.agregar_circulo(b.agregar_punto(x + 4, y), 3.5)
        elif i % 4 == 1:
            b.agregar_spline([b.agregar_punto(x + 3 * k, y + 3 * (k % 2)) for k in range(5)])
        else:
            b.agregar_linea(b.agregar_punto(x, y), b.agregar_punto(x + 14, y + 5))
    lz = Lienzo(b, TablaParametros().evaluar, plano=g.Plano("XY"))
    lz.resize(1920, 1000)
    lz.centro, lz.escala = [0.0, 0.0], 4.5
    lz.set_herramienta("seleccionar")
    for _ in range(3):
        lz._capa_clave = None
        lz.grab()
    ms = []
    for _ in range(CUADROS):
        lz._capa_clave = None                # como al mover la vista: la imagen de las curvas se arma de nuevo
        inicio = time.perf_counter()
        lz.grab()
        ms.append(1000 * (time.perf_counter() - inicio))
    placa = "no se usa"
    if boceto_placa._contexto:
        contexto, superficie = boceto_placa._contexto
        contexto.makeCurrent(superficie)
        placa = contexto.functions().glGetString(boceto_placa.GL_RENDERER)
        contexto.doneCurrent()
    lz.grab().save(os.environ["P584_IMAGEN"])
    print(f"mediana {statistics.median(ms):6.1f} ms · mínimo {min(ms):6.1f} · máximo {max(ms):6.1f} · placa: {placa}", flush=True)
    app.quit()
    os._exit(0)


if __name__ == "__main__":
    if sys.argv[1:] == ["una"]:
        una()
    carpeta = Path(tempfile.mkdtemp(prefix="p584_"))
    for vuelta in range(1, 1 + int(os.environ.get("VUELTAS", 3))):
        for modo in ("0", "1"):
            r = subprocess.run([sys.executable, __file__, "una"], env={**os.environ, "OMNICAD_BOCETO_PLACA": modo, "PYTHONIOENCODING": "utf-8",
                                    "P584_IMAGEN": str(carpeta / f"placa{modo}.png")},
                               capture_output=True, text=True, encoding="utf-8", timeout=180)
            print(f"vuelta {vuelta} · placa={modo} · {r.stdout.strip() or 'FALLÓ: ' + r.stderr[-600:]}", flush=True)
    import numpy as np
    from PIL import Image
    a, b = (np.asarray(Image.open(carpeta / f"placa{m}.png").convert("RGB")).astype(int) for m in "01")
    lejos = np.abs(a - b).max(axis=2) > 64
    fondo = np.abs(a - a[0, 0]).max(axis=2) > 64
    print(f"imágenes: {lejos.sum()} píxeles muy distintos de {fondo.sum()} dibujados · mirarlas en {carpeta}")
