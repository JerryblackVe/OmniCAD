# -*- coding: utf-8 -*-
"""B-2650: pasar de Mover/copiar a Mover fácil con un movimiento sin aceptar lo acepta, como al revés."""
import pytest
from PySide6.QtWidgets import QApplication

from omnicad.nucleo import geometria as geo
from omnicad.ui.comando import hits_cuerpos
from omnicad.ui.comandos import CATALOGO
from test_mover_pivote_movido import ventana  # noqa: F401


def _mover_y_pasar(v, dx):
    p = v.ejecutar_comando(CATALOGO["mover_copiar"]())
    p.set_valor("cuerpos", hits_cuerpos(list(v.doc.estado_final.cuerpos), p.ctx.estado))
    p.set_valor("dx", dx)
    v.ejecutar_comando(CATALOGO["mover_facil"]())
    QApplication.processEvents()
    return p


def _x(v):
    return geo.caja_envolvente(next(iter(v.doc.estado_final.cuerpos.values())).forma)[0][0]


@pytest.mark.parametrize("dx, pasos, x", [("11 mm", 2, 1.0), ("0 mm", 1, -10.0)], ids=["movido", "sin_mover"])
def test_pasar_a_mover_facil(ventana, dx, pasos, x):  # noqa: F811
    _mover_y_pasar(ventana, dx)
    assert ventana.panel.comando.CLAVE == "mover_facil"
    assert len(ventana.doc.operaciones) == pasos and _x(ventana) == pytest.approx(x)
    ventana.panel.cancelar()


def test_un_valor_que_no_sirve_no_se_pierde(ventana):  # noqa: F811
    p = _mover_y_pasar(ventana, "abc")
    assert ventana.panel is p and len(ventana.doc.operaciones) == 1
    p.cancelar()
