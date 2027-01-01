# -*- coding: utf-8 -*-
"""B-2500: `add_animation_action` gira alrededor de un punto elegido (un perno); sin él, como antes."""
import numpy as np
import pytest

from omnicad import api
from omnicad.nucleo import animacion as anim


def llamar(s, nombre, **args):
    r = api.llamar(s, nombre, args)
    assert r["ok"], r
    return r["result"]


def pieza():
    """Un cubo con el centro en x = 10, con un guion gráfico vacío."""
    s = api.Sesion()
    cid = llamar(s, "create_box", length=2, width=2, height=2, x=10)["bodies_created"][0]["id"]
    llamar(s, "create_storyboard")
    return s, cid


def centro(guion, cid, t):
    m = anim.evaluar(guion, t, {cid: np.array([10.0, 0.0, 0.0])})["matrices"][cid]
    return m[:3, :3] @ [10.0, 0.0, 0.0] + m[:3, 3]


@pytest.mark.parametrize("pivote, fin", [(None, (10, 0, 5)), ([0, 0, 0], (0, 10, 5))])
def test_gira_por_el_pivote_y_el_invertido_vuelve_por_el_mismo_camino(pivote, fin):
    s, cid = pieza()
    extra = {} if pivote is None else {"pivot": pivote}
    llamar(s, "add_animation_action", bodies=[cid], rotation=[0, 0, 90], translation=[0, 0, 5], **extra)
    guion = anim.Guion.desde_dict(llamar(s, "get_storyboard")["storyboard"])
    assert centro(guion, cid, 1.0) == pytest.approx(fin, abs=1e-9)
    vuelta = anim.invertir(guion, {cid: np.array([10.0, 0.0, 0.0])})
    for t in (0.0, 0.3, 1.0):
        assert centro(vuelta, cid, t) == pytest.approx(centro(guion, cid, 1.0 - t), abs=1e-9)


def test_editar_cambia_y_quita_el_pivote_y_rechaza_uno_mal_escrito():
    s, cid = pieza()
    assert not api.llamar(s, "add_animation_action", {"bodies": [cid], "pivot": [1, 2]})["ok"]
    a = llamar(s, "add_animation_action", bodies=[cid], rotation=[0, 0, 90])["id"]
    for pivote in ([0, 0, 0], []):
        llamar(s, "edit_animation_action", action=a, pivot=pivote)
        guardado = llamar(s, "get_storyboard")["storyboard"]["acciones"][0]
        assert guardado.get("pivote") == (pivote or None)
