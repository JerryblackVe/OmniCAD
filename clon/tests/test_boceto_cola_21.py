# -*- coding: utf-8 -*-
"""Cola de Boceto de la entrega 21: B-2024, B-2025, P-589, P-588, B-2020, B-2019 y B-2026."""

import pytest

import test_boceto_rep_pantalla as rep

app_qt, ventana_del_modulo, ventana = rep.app_qt, rep.ventana_del_modulo, rep.ventana      # las mismas fixtures
_boceto, _clic, _tecla = rep._boceto, rep._clic, rep._tecla


# ------------------------------------------------------------ B-2024: un número con la figura a medias no la cancela
@pytest.mark.parametrize("herramienta, puntos", [
    ("conica", [(-20, 0)]),
    ("conica", [(-20, 0), (20, 0)]),
    ("spline_ajuste", [(-20, 0), (20, 0)]),
    ("circulo_3p", [(-20, 0), (20, 0)]),
])
@pytest.mark.parametrize("tecla", ["1", "2", "3"])
def test_b2024_un_numero_con_la_figura_a_medias_no_la_cancela(ventana, herramienta, puntos, tecla):
    lz = _boceto(ventana, herramienta)
    for x, y in puntos:
        _clic(lz, x, y)
    marcados = list(lz.clics)
    _tecla(lz, tecla)
    assert lz.herramienta == herramienta and lz.clics == marcados


def test_b2024_con_la_caja_de_rho_abierta_el_numero_entra_en_la_caja(ventana):
    lz = _boceto(ventana, "conica")
    for x, y in [(-20, 0), (20, 0), (0, 15)]:
        _clic(lz, x, y)
    _tecla(lz, "3")                                                     # con el foco en el lienzo
    assert lz.herramienta == "conica" and lz.entrada is not None and lz.entrada.campos[0].text() == "3"
