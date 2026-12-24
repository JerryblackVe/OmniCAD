"""Lote 33C de Boceto: cota que no entra, cotas H/V de un rectángulo de centro inclinado, tangencia y cota a círculo."""
import pytest

from omnicad.restricciones import Boceto, resolver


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
