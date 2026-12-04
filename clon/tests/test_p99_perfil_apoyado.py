# -*- coding: utf-8 -*-
"""P-99: en Extruir, saber si un perfil se apoya en un sólido (Unir sola, B-344/B-753) se mide una vez por perfil y con
una vía rápida (punto interior adentro del sólido o sobre una cara plana suya); si no decide o falla, va la booleana."""
from types import SimpleNamespace

import pytest

from omnicad import api
from omnicad.nucleo import geometria as geo
from omnicad.timeline.operaciones import OpExtrusion
from omnicad.ui.comando import hit_desde_ref
from omnicad.ui.comandos import comunes
from test_cuerpos_partidos import llamar, rectangulo

CASOS = {"adentro de A": ((-40, -10, -30, 10), True), "en el agujero de A": ((27, -3, 33, 3), False),
         "sobre la cara de B": ((91, -5, 95, 5), True), "en el agujero de B": ((98, -2, 102, 2), False),
         "lejos": ((200, 0, 210, 10), False)}


@pytest.fixture(scope="module")
def escena():
    """Dos cuerpos ya modificados por un paso anterior: A (z −5..5) y B (z 0..10), cada uno con un agujero pasante."""
    s = api.Sesion()
    for caja in ({"length": 100, "width": 40, "height": 10, "z": -5},
                 {"length": 10, "width": 10, "height": 20, "x": 30, "z": -10, "operation": "cut"},
                 {"length": 20, "width": 20, "height": 10, "x": 100},
                 {"length": 6, "width": 6, "height": 20, "x": 100, "z": -5, "operation": "cut"}):
        llamar(s, "create_box", **caja)
    bocetos = {caso: rectangulo(s, *r) for caso, (r, _) in CASOS.items()}
    estado = s.doc.estado_final
    assert len(estado.cuerpos) == 2
    hits = {caso: hit_desde_ref({"tipo": "perfil", "boceto": b,
                                 **OpExtrusion.referencia_perfil(estado.bocetos[b].perfiles[0])}, estado)
            for caso, b in bocetos.items()}
    return SimpleNamespace(estado=estado, ventana=None), hits


def _apoyado(ctx, hits, apoyos=None):
    return comunes.perfil_apoyado(ctx, {"perfiles": hits}, {} if apoyos is None else apoyos, {})


@pytest.mark.parametrize("caso", CASOS)
def test_p99_via_rapida_da_lo_mismo_que_la_booleana(escena, monkeypatch, caso):
    ctx, hits = escena
    rapida = _apoyado(ctx, [hits[caso]])
    monkeypatch.setattr(comunes, "_apoyado_rapido", lambda *a: False)
    assert rapida == _apoyado(ctx, [hits[caso]]) == CASOS[caso][1]


@pytest.mark.parametrize("caso", ["adentro de A", "sobre la cara de B"])
def test_p99_si_la_via_rapida_falla_decide_la_booleana(escena, monkeypatch, caso):
    ctx, hits = escena
    booleanas = []
    monkeypatch.setattr(comunes.geo, "punto_dentro", lambda cara: 1 / 0)        # la vía rápida falla al empezar
    original = comunes._area_comun
    monkeypatch.setattr(comunes, "_area_comun", lambda *a: booleanas.append(1) or original(*a))
    assert _apoyado(ctx, [hits[caso]]) is True
    assert booleanas


def test_p99_sumar_un_perfil_no_vuelve_a_medir_los_otros(escena, monkeypatch):
    ctx, hits = escena
    booleanas, original = [], comunes._area_comun
    monkeypatch.setattr(comunes, "_area_comun", lambda *a: booleanas.append(1) or original(*a))
    apoyos = {}
    assert not _apoyado(ctx, [hits["en el agujero de A"]], apoyos)
    assert len(booleanas) == 1
    assert not _apoyado(ctx, [hits["en el agujero de A"], hits["en el agujero de B"]], apoyos)
    assert len(booleanas) == 2          # antes, la selección nueva volvía a cruzar los dos perfiles: 3
    assert _apoyado(ctx, [hits["en el agujero de B"], hits["sobre la cara de B"]], apoyos)
    assert len(booleanas) == 2          # el tercero lo decide la vía rápida, sin booleana


def test_p99_punto_adentro_y_sobre_cara_plana():
    caja = geo.caja(10, 10, 10)
    lo, hi = geo.caja_envolvente(caja)
    centro = [(a + b) / 2 for a, b in zip(lo, hi, strict=True)]
    base = [centro[0], centro[1], lo[2]]
    clasificadores = geo.clasificadores(caja)
    assert geo.punto_adentro(clasificadores, centro)
    assert not geo.punto_adentro(clasificadores, base)                     # sobre la cara: no es «adentro»
    assert not geo.punto_adentro(clasificadores, [centro[0], centro[1], hi[2] + 5])
    assert geo.sobre_cara_plana(caja, base, (0, 0, 1))
    assert geo.sobre_cara_plana(caja, base, (0, 0, -1))
    assert not geo.sobre_cara_plana(caja, base, (1, 0, 0))                 # otro plano
    assert not geo.sobre_cara_plana(caja, [hi[0] + 5, centro[1], lo[2]], (0, 0, 1))    # mismo plano, fuera de la cara
    assert not geo.sobre_cara_plana(caja, centro, (0, 0, 1))
