# -*- coding: utf-8 -*-
"""Reparación de Boceto, paso L2: H93, «Aceptar» del menú radial con una tarjeta de boceto abierta."""

import pytest

import test_boceto_rep_l1 as l1
import test_boceto_rep_pantalla as rep

app_qt, ventana_del_modulo, ventana = rep.app_qt, rep.ventana_del_modulo, rep.ventana      # las mismas fixtures
_boceto, _clic, _curvas, _mensajes = rep._boceto, rep._clic, l1._curvas, l1._mensajes


# ------------------------------------------------------------ H93: «Aceptar» del menú radial acepta lo armado
def _linea_elegida(v, herramienta):
    lz = _boceto(v, preparar=lambda b: (b.agregar_linea((0, 0), (20, 0)), b.agregar_linea((0, -20), (20, -20))))
    linea, eje = [c.id for c in _curvas(lz, "linea")]
    lz.seleccion = [linea]
    lz.set_herramienta(herramienta)
    return lz, eje


@pytest.mark.parametrize("herramienta", ["mover", "escala", "patron_rectangular", "simetria"])
def test_h93_aceptar_del_menu_radial_acepta_lo_armado(ventana, herramienta):
    lz, eje = _linea_elegida(ventana, herramienta)
    if herramienta == "mover":
        lz.transformar.textos["dy"] = "30"
    elif herramienta == "escala":
        lz.transformar.base = (0.0, 0.0)
        lz.transformar.textos["factor"] = "2"
    elif herramienta == "patron_rectangular":
        lz.patron.textos["distancia1"] = "35"
    else:
        lz.elegir_campo_simetria("eje")
        _clic(lz, 10, -20)
    antes = lz.b.a_dict()
    assert ventana._items_radial()[2].texto == "Aceptar"
    ventana._gesto_radial(2)                                    # clic derecho, arrastrar a la derecha y soltar
    assert lz.herramienta == "seleccionar" and lz.b.a_dict() != antes and lz.resultado.ok


def test_h93_si_falta_algo_la_tarjeta_sigue_abierta_y_lo_dice(ventana):
    lz, _eje = _linea_elegida(ventana, "simetria")              # sin la línea de simetría
    dichos = _mensajes(lz)
    antes = lz.b.a_dict()
    ventana._gesto_radial(2)
    assert lz.herramienta == "simetria" and lz.b.a_dict() == antes and dichos


def test_h93_con_la_tarjeta_de_proyectar_aceptar_es_su_boton(ventana, monkeypatch):
    lz = _boceto(ventana, "proyectar")
    pedidos = []
    monkeypatch.setattr(lz, "aceptar_proyeccion", lambda: pedidos.append(1))
    ventana._gesto_radial(2)
    assert pedidos and lz.herramienta == "proyectar"
