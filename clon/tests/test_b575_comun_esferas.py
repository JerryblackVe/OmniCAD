# -*- coding: utf-8 -*-
"""B-575: juntar caras y aristas a la vez dejaba inválido el común de dos esferas (daba la esfera entera) y cada común
esfera-esfera pagaba 3 pasadas del kernel en vez de 1."""
import math

import pytest

from omnicad.nucleo import geometria as geo


def _lente(r, d):
    """Volumen exacto del común de dos esferas de radio `r` con centros a distancia `d`."""
    return math.pi * (4 * r + d) * (2 * r - d) ** 2 / 12


@pytest.mark.parametrize("r2, d", [(20, 15), (12, 18)])
def test_comun_de_dos_esferas_es_una_sola_pasada(monkeypatch, r2, d):
    original, pasadas = geo._booleana, []

    def espia(*a, **kw):
        pasadas.append(kw)
        return original(*a, **kw)

    monkeypatch.setattr(geo, "_booleana", espia)
    comun = geo.booleano(geo.esfera(20), geo.esfera(r2, (d, 0, 0)), "intersecar")
    assert len(pasadas) == 1
    assert geo.es_valida(comun)
    if r2 == 20:
        assert geo.volumen(comun) == pytest.approx(_lente(20, d), rel=1e-4)
    else:
        assert 0 < geo.volumen(comun) < 4 / 3 * math.pi * 12 ** 3
