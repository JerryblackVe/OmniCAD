# -*- coding: utf-8 -*-
"""B-1905: importar muchos textos crece en línea recta (no busca en todos los objetos por cada texto)."""
import time

from omnicad.io_archivos.boceto_archivos import boceto_desde_primitivas


def _segundos(n):
    """El mejor de 3 para n textos, repartidos en 4 capas como los de un DXF."""
    class Leido(list):
        grupos, nombre = [(f"C{i % 4}",) for i in range(n)], "dxf"
        como_objeto = True

    prims = Leido(("texto", (i % 100 * 40.0, i // 100 * 10.0), 3.0, f"T{i}") for i in range(n))
    tiempos = []
    for _ in range(3):
        t = time.perf_counter()
        boceto_desde_primitivas(prims)
        tiempos.append(time.perf_counter() - t)
    return min(tiempos)


def test_cuatro_veces_mas_textos_no_cuesta_dieciseis_veces_mas():
    assert _segundos(8000) < 10 * _segundos(2000)          # en línea recta es 4; al cuadrado, 16
