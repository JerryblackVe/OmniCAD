# -*- coding: utf-8 -*-
"""B-1404: el empalme nunca devuelve un sólido de volumen ≤ 0. B-1405: print_clearance negativo se rechaza."""
import pytest

from omnicad import api
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import solidos_modificar as sm


def test_empalme_rechaza_volumen_negativo(monkeypatch):
    al_reves = geo.caja(40, 30, 20).Reversed()
    assert geo.volumen_exacto(al_reves) < 0
    monkeypatch.setattr(sm, "_empalme", lambda *a, **k: al_reves)
    with pytest.raises(geo.ErrorGeometria, match="el radio no entra"):
        sm.empalme(geo.caja(40, 30, 20), [{"aristas": [], "radio": 10.01}])


def test_empalme_radio_justo_sigue_dando_error_normal():
    s = api.Sesion()
    api.llamar(s, "create_box", dict(length=40, width=30, height=20))
    r = api.llamar(s, "fillet", dict(edges="*", radius=10.01))
    assert not r["ok"]


def test_empalme_que_no_entra_falla_sin_depender_de_la_revision_de_cruces(monkeypatch):
    """B-2057: el kernel da un resultado inválido y ShapeFix lo dejaba como cáscara al revés (0 sólidos, volumen
    negativo); que se rechazara dependía de si la revisión de cruces (tope de 5 s) llegaba a terminar."""
    monkeypatch.setattr(sm, "_cruza_mas_que", lambda *a, **k: False)     # como una PC lenta: no llegó a contar
    caja = geo.caja(40, 30, 20)
    with pytest.raises(geo.ErrorGeometria, match="el radio no entra"):
        sm.empalme(caja, [{"aristas": sm._aristas(caja), "radio": 10.01}])


@pytest.mark.parametrize("valor", [-1])
def test_holgura_negativa_se_rechaza(valor):
    s = api.Sesion()
    api.llamar(s, "create_box", dict(length=40, width=30, height=20))
    api.llamar(s, "create_box", dict(length=5, width=5, height=5, operation="new_body"))
    r = api.llamar(s, "boolean_operation", dict(target="Cuerpo1", tools=["Cuerpo2"], operation="cut",
                                                print_clearance=valor))
    assert not r["ok"] and "negativa" in r["mensaje"], r


def test_holgura_cero_y_expresion_siguen_valiendo():
    s = api.Sesion()
    api.llamar(s, "create_box", dict(length=40, width=30, height=20))
    api.llamar(s, "create_box", dict(length=5, width=5, height=5, operation="new_body"))
    r = api.llamar(s, "boolean_operation", dict(target="Cuerpo1", tools=["Cuerpo2"], operation="cut",
                                                print_clearance=0, keep_tools=True))
    assert r["ok"], r
