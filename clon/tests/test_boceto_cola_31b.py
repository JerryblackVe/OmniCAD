"""Lote 31B del carril Pantalla de Boceto."""
import pytest

from omnicad.restricciones.boceto import Boceto

T = 0.01


def _limpiar(*figuras):
    b = Boceto()
    for tipo, *datos in figuras:
        if tipo == "linea":
            b.agregar_linea(*(b.agregar_punto(*p) for p in datos))
        else:
            b.agregar_circulo(b.agregar_punto(*datos[0]), datos[1])
    return b.limpiar(T, huecos=False, colineales=False)["duplicadas"]


@pytest.mark.parametrize(("a", "b", "repetidas"), [
    # B-1682: en diagonal, las puntas a 1,39 veces la tolerancia caían en la misma celda y se borraba una
    (("linea", (-0.0049, -0.0049), (9.9951, 9.9951)), ("linea", (0.0049, 0.0049), (10.0049, 10.0049)), 0),
    (("circulo", (-0.0049, -0.0049), 5.0), ("circulo", (0.0049, 0.0049), 5.0), 0),
    # y dos casi iguales a caballo del borde de una celda no se reconocían
    (("linea", (0.00499, 0), (10, 0)), ("linea", (0.00501, 0), (10, 0)), 1),
    (("linea", (0.00499, 0), (10, 0)), ("linea", (10, 0), (0.00501, 0)), 1),
    (("circulo", (0, 0), 5.00499), ("circulo", (0, 0), 5.00501), 1),
    (("circulo", (0, 0), 5.0), ("circulo", (0, 0), 5.02), 0),
])
def test_b1682_las_repetidas_se_comparan_por_distancia(a, b, repetidas):
    assert _limpiar(a, b) == repetidas
