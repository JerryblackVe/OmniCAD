# -*- coding: utf-8 -*-
# ruff: noqa: F811  (el fixture `abrir` llega importado)
"""Mover fácil «Llevar a…»: de frente y de costado la cama se ve como una raya y tocarla la encuentra."""
import numpy as np
import pytest
from PySide6.QtTest import QTest

from omnicad.nucleo import mover_facil as mf
from test_mover_facil import PIEZA, _boton, _pasar, _tocar, _toque, abrir  # noqa: F401


@pytest.mark.parametrize("vista, corre", [("frente", (1, 0, 0)), ("derecha", (0, 1, 0))])
def test_llevar_a_la_cama_mirando_de_canto(abrir, vista, corre):
    v, _p, c = abrir()
    c.elegir(PIEZA)
    c.escribir(np.array([0.0, 0, 27, 0, 0, 0]))
    v.visor.vista(vista)
    v.visor.objetivo = np.array([35.0, 0, 20])
    v.visor.camara_cambiada.emit()
    QTest.qWait(450)
    mn, mx = mf.caja(c.pieza, c.pos)
    cara = (mn + mx) / 2
    cara[1 if vista == "frente" else 0] = mn[1] if vista == "frente" else mx[0]
    _boton(c, c.boton_juntar)
    _tocar(v, cara + (0, 0, -4) + 4 * np.array(corre))
    assert c.juntando["a"] is not None
    en_la_cama = np.array((45.0, 0, 0) if vista == "frente" else (0, -45.0, 0))      # lejos de las piezas
    _pasar(v, en_la_cama + (0, 0, 12))
    assert c.resalte is None                                         # lejos de la raya no hay nada
    _pasar(v, en_la_cama)
    assert c.resalte["texto"] == "La cama" and "sobre la cama" in c.cartel
    _toque(v, v.visor.proyectar(en_la_cama))
    assert c.juntando is None and c.altura(c.pos) == pytest.approx(0, abs=1e-6)
