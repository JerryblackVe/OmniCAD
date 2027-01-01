"""B-2440: comprobar un corte tardaba 17 s de los 18 al roscar el cuello de un frasco: el muestreo clasificaba cada
punto con el clasificador exacto (4 ms) en vez de con un rayo."""
import pytest

from omnicad.nucleo import geometria as geo


def test_el_muestreo_clasifica_con_rayos_y_da_lo_mismo_que_el_exacto(monkeypatch):
    grande = geo.booleano(geo.cilindro(50, 70), geo.cilindro(48, 70), "cortar")
    anillo = geo.booleano(geo.cilindro(49.4, 11, base=(0, 0, 60)), geo.cilindro(47.35, 11, base=(0, 0, 60)), "cortar")
    usados = []
    real = geo.clasificadores_rayo
    monkeypatch.setattr(geo, "clasificadores_rayo", lambda f: usados.append(f) or real(f))
    con_rayos = geo._parte_afuera(anillo, grande, 500)
    assert usados
    monkeypatch.setattr(geo, "clasificadores_rayo", lambda f: [geo._clasificador(s) for s in geo.solidos(f)])
    assert con_rayos == pytest.approx(geo._parte_afuera(anillo, grande, 500))
