# -*- coding: utf-8 -*-
"""VEL-11 (P-232): cuánto tarda `malla_suave` de todos los cuerpos ya mallados de un archivo, en bloque y de a uno.

    clon/.venv/Scripts/python.exe scripts/medir_mallas.py "ruta/Brazo.step"      # .omnicad, .step, .f3d…

No guarda nada. Informa también si las dos vías dan las mismas mallas."""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "clon"))


def main(ruta):
    import numpy as np

    from omnicad.io_archivos import abrir_externo, proyecto
    from omnicad.nucleo import geometria as geo
    from omnicad.nucleo import render_cpu as rc

    doc = abrir_externo.documento_desde_archivo(ruta)[0] if abrir_externo.es_externo(ruta) else proyecto.abrir(ruta)
    formas = [c.forma for c in doc.estado_final.cuerpos.values() if not rc.es_malla(c.forma)]
    deflexion = [rc.deflexion_automatica(f) for f in formas]

    def pasada():
        rc._vaciar_cache_caras()
        t = time.perf_counter()
        mallas = [rc.malla_suave(f, d) for f, d in zip(formas, deflexion, strict=True)]
        return time.perf_counter() - t, mallas

    pasada()                                # la primera malla con OCC
    original, tandas = geo._leer_en_bloque, []
    geo._leer_en_bloque = lambda t: tandas.append(original(t)) or tandas[-1]
    a = pasada()[1]
    geo._leer_en_bloque = original
    bloque = [pasada()[0] for _ in range(3)]
    geo._leer_en_bloque = lambda t: None
    de_a_uno = [pasada()[0] for _ in range(3)]
    b = pasada()[1]
    iguales = all(np.array_equal(x, z) and np.array_equal(y, w) for (x, y), (z, w) in zip(a, b, strict=True))
    print(f"{len(formas)} cuerpos, {sum(len(v) for v, _ in a) // 3} triángulos")
    print(f"en bloque: {min(bloque):.2f} s · de a uno: {min(de_a_uno):.2f} s (la mejor de 3)")
    print(f"tandas leídas en bloque: {sum(t is not None for t in tandas)} de {len(tandas)} · mallas idénticas: {iguales}")


if __name__ == "__main__":
    main(sys.argv[1])
