"""B-2587: con el espesor justo en la mitad de la pared entre un agujero y el costado (o entre dos agujeros), los dos
desfases quedan tangentes y el núcleo fallaba."""
import math

import pytest

from omnicad.nucleo import geometria as geo
from omnicad.nucleo.solidos_modificar import vaciado

N, PASO = 15, 10.0
LADO = N * PASO


@pytest.fixture(scope="module")
def placa():
    """150 × 150 × 10 con 225 agujeros pasantes de radio 2: 3 mm entre cada agujero del borde y el costado."""
    agujeros = geo.compuesto([geo.cilindro(2, 12, (PASO * (i + 0.5), PASO * (j + 0.5), -1))
                              for i in range(N) for j in range(N)])
    return geo.booleano(geo.caja(LADO, LADO, 10), agujeros, "cortar")


@pytest.mark.parametrize("t", [1.0, 1.2, 1.5])
def test_placa_con_225_agujeros_abierta_arriba(placa, t):
    arriba = [c for c in geo.caras(placa) if geo.caja_envolvente(c)[0][2] > 9.9]
    hueco = ((LADO - 2 * t) ** 2 - N * N * math.pi * (2 + t) ** 2) * (10 - t)
    r = vaciado(placa, arriba, espesor_interior=t)
    assert geo.es_valida(r) and len(geo.solidos(r)) == 1
    assert geo.volumen_exacto(r) == pytest.approx(geo.volumen_exacto(placa) - hueco, rel=2e-6)


def test_hueco_cerrado_con_el_espesor_justo(placa):
    t = 1.5
    hueco = ((LADO - 2 * t) ** 2 - N * N * math.pi * (2 + t) ** 2) * (10 - 2 * t)
    r = vaciado(placa, [], espesor_interior=t)
    assert geo.es_valida(r)
    assert geo.volumen_exacto(r) == pytest.approx(geo.volumen_exacto(placa) - hueco, rel=2e-6)
