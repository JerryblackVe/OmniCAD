# -*- coding: utf-8 -*-
"""B-1007: Aceptar (o recalcular) un empalme hasta la punta (B-644) cuyo radio no entra junto a la bolita caía al empalme
de siempre sin tope: en el exprimidor, las crestas con radio 2 pasaban de 600 s. Ahora va al proceso aparte con el tope
de la previa (B-975) y, si no termina, sale el error en 1 renglón (exprimidor: 9 s)."""
import pytest

from omnicad.nucleo import aislado
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import solidos_modificar as sm
from tests.test_b644_empalme_hasta_la_punta import punta_agujereada  # noqa: F401 — fixture


def test_b1007_aceptar_no_espera_al_empalme_de_siempre(punta_agujereada, monkeypatch):  # noqa: F811
    forma, aristas = punta_agujereada
    pedidos = []

    def colgado(tarea, f, tope, **args):        # el empalme de siempre de OCC que no termina
        pedidos.append((tarea, tope))
        raise aislado.TiempoAgotado("pasó del tope")
    monkeypatch.setattr(aislado, "correr", colgado)
    monkeypatch.setattr(sm, "_PUNTA_AGOTADA", {})
    assert not aislado.EN_PREVIA
    with pytest.raises(geo.ErrorGeometria, match="^⚠ El empalme no termina con este radio cerca de la punta"):
        sm.empalme(forma, [{"aristas": aristas, "radio": 2.0}])
    (tarea, tope), = pedidos
    assert tarea == "empalme_de_siempre" and 1 <= tope < sm.tope_punta_previa() < 10    # lo que dejó la vía rápida
