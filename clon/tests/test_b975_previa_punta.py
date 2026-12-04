# -*- coding: utf-8 -*-
"""B-975: en el empalme hasta una punta (B-644), si el radio no entra junto a la bolita, la previa avisaba «Sin vista
previa con este radio cerca de la punta» aunque el empalme de siempre lo lograra (la pirámide, radio 2: 2,5 s), y Aceptar
quedaba frenado por la previa en rojo. Ahora la previa corre el empalme de siempre en un proceso aparte con tope: si
termina, muestra lo mismo que Aceptar; si no, el aviso, y un radio igual o mayor no lo vuelve a esperar."""
import pytest
from OCP.BRep import BRep_Tool

from omnicad.nucleo import aislado
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import solidos_modificar as sm
from tests.test_b644_empalme_hasta_la_punta import punta_agujereada  # noqa: F401 — fixture


def _par(forma):
    crestas = [e for e in sm._aristas(forma) if not BRep_Tool.Degenerated_s(e) and sm._puntas(forma, [e])]
    return next([a, b] for a in crestas for b in crestas if a is not b and sm._par_vecino(forma, [a, b]) is not None)


def test_b975_la_previa_muestra_el_empalme_que_logra_aceptar(punta_agujereada, monkeypatch):  # noqa: F811
    forma, _ = punta_agujereada
    par = _par(forma)
    aceptar = sm.empalme(forma, [{"aristas": par, "radio": 2.0}])
    monkeypatch.setattr(aislado, "EN_PREVIA", True)
    previa = sm.empalme(forma, [{"aristas": par, "radio": 2.0}])
    assert geo.es_valida(previa) and len(geo.solidos(previa)) == 1
    assert geo.volumen(previa) == pytest.approx(geo.volumen(aceptar), abs=1e-6)
    assert geo.volumen(previa) < geo.volumen(forma)


def test_b975_si_pasa_del_tope_un_radio_mayor_no_vuelve_a_esperar(punta_agujereada, monkeypatch):  # noqa: F811
    forma, _ = punta_agujereada
    par = _par(forma)
    pedidos = []

    def agotado(tarea, f, tope, **args):
        pedidos.append((tarea, tope))
        raise aislado.TiempoAgotado("pasó de 10 s")
    monkeypatch.setattr(aislado, "correr", agotado)
    monkeypatch.setattr(sm, "_PUNTA_AGOTADA", {})
    monkeypatch.setattr(aislado, "EN_PREVIA", True)
    for radio, espera in ((2.0, 1), (3.0, 1), (1.5, 2)):
        with pytest.raises(geo.ErrorGeometria, match="cerca de la punta"):
            sm.empalme(forma, [{"aristas": par, "radio": radio}])
        assert len(pedidos) == espera, radio
    assert pedidos[0] == ("empalme_de_siempre", sm.tope_punta_previa())
    assert sm.tope_punta_previa() < aislado.PACIENCIA_PREVIA     # el trabajador corta a su hijo antes de que lo cierren
