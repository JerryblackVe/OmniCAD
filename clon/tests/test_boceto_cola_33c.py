"""Lote 33C de Boceto: cota que no entra, cotas H/V de un rectángulo de centro inclinado, tangencia y cota a círculo."""
import math

import pytest

from omnicad.restricciones import Boceto, resolver
from omnicad.restricciones.boceto_crear import agregar_rectangulo_3p


def _coords(b):
    return {p: b.coords(p) for p in b.puntos}


def _con_chaflan():
    b = Boceto()
    lados = b.agregar_rectangulo((13, 7), (53, 27))
    b.chaflan(lados[1], lados[2], 3)
    return b, lados


def _valores(b):
    return {k.id: float(k.expresion) for k in b.cotas.values()}


@pytest.mark.parametrize("grados", [30, 100])
def test_cota_de_angulo_que_no_entra_deja_el_boceto_como_estaba(grados):
    b, lados = _con_chaflan()                       # lado contra chaflán: antes quedaba en decenas de millones de mm
    corte = next(i for i, c in b.curvas.items() if c.tipo == "linea" and i not in lados)
    b.agregar_cota("angulo", [lados[0], corte], str(grados))
    antes = _coords(b)
    assert not resolver(b, _valores(b)).ok
    assert _coords(b) == antes


def test_la_parte_que_si_entra_se_resuelve_igual():
    b, lados = _con_chaflan()
    corte = next(i for i, c in b.curvas.items() if c.tipo == "linea" and i not in lados)
    b.agregar_cota("angulo", [lados[0], corte], "30")
    aparte = b.agregar_linea((100, 0), (110, 0))
    k = b.agregar_cota("distancia", [aparte], "25")
    antes = {p: b.coords(p) for p in b.curvas[lados[0]].puntos()}
    valores = _valores(b)
    assert not resolver(b, valores).ok
    assert b.medir(b.cotas[k]) == pytest.approx(25, abs=1e-6)
    assert {p: b.coords(p) for p in antes} == antes


# ------------------------------------------------------- distancia_h / distancia_v en un rectángulo de centro inclinado
def _inclinado(grados):
    """Rectángulo de centro 40×20 girado `grados`: (boceto, centro, puntas)."""
    b, t = Boceto(), math.radians(grados)

    def p(x, y):
        return 13 + x * math.cos(t) - y * math.sin(t), 17 + x * math.sin(t) + y * math.cos(t)

    ls = agregar_rectangulo_3p(b, p(-20, -10), p(20, -10), p(20, 10))
    puntas = [b.curvas[linea].p1 for linea in ls]
    diagonal = b.agregar_linea(puntas[0], puntas[2], True)
    b.agregar_linea(puntas[1], puntas[3], True)
    centro = b.agregar_punto(13, 17)
    b.agregar_restriccion("punto_medio", [centro, diagonal])
    return b, centro, puntas


@pytest.mark.parametrize("delta", [7, -4])
@pytest.mark.parametrize("par", [(0, 1), (1, 0), (1, 2), (3, 2), (0, 2), (3, 1)])
@pytest.mark.parametrize("tipo", ["distancia_h", "distancia_v"])
@pytest.mark.parametrize("grados", [10, 30, 80, 200])
def test_cota_hv_de_esquinas_de_un_rectangulo_de_centro_inclinado_no_corre_el_centro(grados, tipo, par, delta):
    b, centro, puntas = _inclinado(grados)
    ends = [puntas[i] for i in par]
    valor = b.medir_cota(tipo, ends)
    if valor < 5:
        pytest.skip("casi a plomo: no hay medida que achicar")
    cota = b.agregar_cota(tipo, ends, repr(valor))
    assert resolver(b, {cota: valor}).ok
    donde = b.coords(centro)
    assert resolver(b, {cota: valor + delta}).ok
    assert b.medir(b.cotas[cota]) == pytest.approx(valor + delta, abs=1e-6)
    assert b.coords(centro) == pytest.approx(donde, abs=1e-4)
    if abs(par[0] - par[1]) == 1:                               # entre vecinas: el otro lado no cambia
        largos = sorted(round(math.dist(b.coords(puntas[i]), b.coords(puntas[(i + 1) % 4])), 4) for i in (0, 1))
        assert min(abs(v - w) for v in largos for w in (20, 40)) < 1e-3, largos
