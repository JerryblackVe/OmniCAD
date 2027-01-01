# -*- coding: utf-8 -*-
# ruff: noqa: F811  (el arnés `abrir` se importa de test_mover_facil y pytest lo pide por nombre)
"""El eje de girar en «Mover fácil» es un punto fijo de la pieza: con una L o una cuña, el medio de su caja se corre."""
import numpy as np
import pytest
from PySide6.QtCore import QEvent
from PySide6.QtWidgets import QApplication

from omnicad import api
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import mover_facil as mf
from test_mover_facil import _boton, _mouse, _ultimo, abrir  # noqa: F401


def _ok(r):
    assert r["ok"], r


def _ele(s):
    for medidas in (dict(length=60, width=10, x=70, y=60, name="brazo"), dict(length=10, width=40, x=45, y=85, name="pata")):
        _ok(api.llamar(s, "create_box", {"height": 10} | medidas))
    _ok(api.llamar(s, "boolean_operation", {"target": "brazo", "tools": ["pata"], "operation": "join"}))


def _cuna(s):
    _ok(api.llamar(s, "create_sketch", {"plane": "XY", "name": "tri"}))
    for a, b in (((40, 45), (100, 45)), ((100, 45), (40, 85)), ((40, 85), (40, 45))):
        _ok(api.llamar(s, "draw_line", {"start_x": a[0], "start_y": a[1], "end_x": b[0], "end_y": b[1]}))
    _ok(api.llamar(s, "extrude", {"sketch": "tri", "distance": 10}))


FORMAS = pytest.mark.parametrize("forma", [_ele, _cuna], ids=["ele", "cuna"])
EJES = pytest.mark.parametrize("eje", [0, 1, 2], ids=["x", "y", "z"])


def _de_canto(forma, eje):
    """La forma con su dibujo (la L, el triángulo) de cara al eje y apoyada en la cama: de otro modo, vista a lo largo de
    X o de Y es un rectángulo y su caja no se corre."""
    def hacer(s):
        forma(s)
        if eje == 2:
            return
        ident = list(s.doc.estado_final.cuerpos)[-1]
        _ok(api.llamar(s, "move_body", {"body": ident, "rotate": [[0, 90, 0], [90, 0, 0]][eje]}))
        bajo = geo.caja_envolvente(s.doc.estado_final.cuerpo(ident).forma)[0][2]
        _ok(api.llamar(s, "move_body", {"body": ident, "translate": [0, 0, -float(bajo)]}))
    return hacer


def _elegida(abrir, forma, eje=2):
    v, p, c = abrir(extra=_de_canto(forma, eje))
    v.visor.vista("iso")
    QApplication.processEvents()
    c.elegir(_ultimo(v))
    return v, p, c


def _quieto(c, eje):
    """El punto fijo de la pieza sigue en su lugar: girar no la sube ni la baja, aunque pase la cama."""
    assert np.allclose(c.pos[:3], 0, atol=1e-4), (eje, c.pos)


@FORMAS
@EJES
def test_girar_de_a_poco_no_corre_el_eje_y_al_volver_queda_exacta(abrir, forma, eje):
    _v, _p, c = _elegida(abrir, forma, eje)
    c.eje_giro = eje
    for _ in range(24):
        assert c.girar(15), c.cartel
        _quieto(c, eje)
    assert np.allclose(c.pos, 0, atol=1e-4), c.pos


@FORMAS
@EJES
def test_el_boton_girar_90_desde_un_giro_cualquiera(abrir, forma, eje):
    _v, _p, c = _elegida(abrir, forma, eje)
    c.eje_giro = eje
    c.girar(30)
    for _ in range(4):
        _boton(c, c.boton_girar)
        _quieto(c, eje)
    c.eje_giro = eje             # el botón, sin nada tocado, giró sobre la cama (A5): se deshace el giro sobre `eje`
    c.girar(-30)
    assert np.allclose(c.pos, 0, atol=1e-4), c.pos


@FORMAS
@EJES
def test_arrastrar_el_arco_no_corre_el_eje(abrir, forma, eje):
    v, _p, c = _elegida(abrir, forma, eje)
    cara = next(r for r in c.rasgos_de(c.pieza.id)[2] if r["clase"] == "plano" and abs(r["d"][eje]) > 0.9)
    c.tocar_parte(cara)
    assert c.parte["tipo"] == "lado" and c.asas["arco"]
    clavo = c.eje_de_la_parte()[0]                            # el medio del lado tocado
    movio = False
    for _ in range(2):                                        # dos gestos seguidos
        arco = list(c.asas["arco"])
        _mouse(v, QEvent.MouseButtonPress, arco[3])
        for i in (5, 8, 11, 14, 15, 12):
            _mouse(v, QEvent.MouseMove, arco[i])
            assert np.allclose(c.eje_de_la_parte()[0], clavo, atol=1e-3), (eje, c.pos)
            movio = movio or abs(c.girado) > 1
        _mouse(v, QEvent.MouseButtonRelease, arco[12])
        QApplication.processEvents()
    assert movio, "el arco no giró"
    c.girar(-c.girado)
    assert np.allclose(c.pos, 0, atol=1e-4), c.pos


@FORMAS
def test_varias_piezas_giran_sobre_un_punto_fijo(abrir, forma):
    v, _p, c = _elegida(abrir, forma)
    c.elegir(_ultimo(v), ids=[_ultimo(v), "op2.c1"])
    assert len(c.grupo) == 2
    for _ in range(24):
        assert c.girar(15, frenar=False)
        assert np.allclose(c.pos[:3], 0, atol=1e-4), c.pos


def test_girar_sobre_una_union_que_sube_la_pieza_no_se_corre(abrir):
    """Recién pegada por un costado, el eje es el de la unión: si al girar sube por la cama, el punto sube con ella."""
    _v, _p, c = _elegida(abrir, _ele)
    c.escribir(np.array([0, 60.0, 0, 0, 0, 0]))
    antes = c.pos.copy()
    punto = mf.caja(c.pieza, antes)[0] + (0, 5, 5)            # en el costado de la punta, sobre un eje horizontal
    c.union = (punto, np.array([1.0, 0, 0]), "plano")
    for _ in range(24):
        assert c.girar(15, frenar=False)
    assert np.allclose(c.pos, antes, atol=1e-4), (antes, c.pos)
