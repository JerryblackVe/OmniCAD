# -*- coding: utf-8 -*-
"""Boceto 26B: B-2031, B-2032 y B-2087, probados como un usuario (ventana real y eventos simulados)."""

import pytest

import test_boceto_rep_pantalla as base
import test_boceto_reparacion as rep
from omnicad import api
from omnicad.restricciones import Boceto, objetos
from omnicad.timeline.operaciones import OpBoceto

app_qt, ventana_del_modulo, ventana = base.app_qt, base.ventana_del_modulo, base.ventana      # las mismas fixtures


def _reabrir(v, parametros=()):
    """El boceto de `_empezar` (d1 = 40, d2 = d1/2) terminado, con esos parámetros de usuario, y reabierto."""
    lz, _abajo, _costado, d1, _d2 = rep._empezar(v)
    assert v.modo_boceto.terminar() is True
    for nombre, expresion in parametros:
        assert api.llamar(api.Sesion(v.doc), "create_parameter", {"name": nombre, "expression": expresion})["ok"]
    (op,) = [o for o in v.doc.operaciones if o.TIPO == "boceto"]
    v.editar_operacion(op.id)
    return v.modo_boceto.lienzo, d1, op


# ------------------------------------------------------------ B-2031: textos y objetos siguen a la cota que se edita
def _dibujo(lz, tid):
    return [(round(x, 6), round(y, 6)) for poli in lz._polilineas(lz.b.curvas[tid]) for x, y in poli]


@pytest.mark.parametrize("parametros, texto", [
    ((), "L {d1}"),
    ([("P", "d1")], "L {P}"),
    ((), "L {d2}"),                                          # d2 = d1/2: por otra cota
], ids=["la cota", "un parametro", "otra cota"])
def test_b2031_el_texto_sigue_a_la_cota_con_el_boceto_abierto(ventana, parametros, texto):
    lz, d1, op = _reabrir(ventana, parametros)
    lz.aplicar_cambio(lambda: lz.b.agregar_texto((0, 30), texto, 5.0), anclar=False)
    (tid,) = [i for i, c in lz.b.curvas.items() if c.tipo == "texto"]
    assert ventana.modo_boceto.terminar() is True
    ventana.editar_operacion(op.id)
    lz = ventana.modo_boceto.lienzo
    antes = _dibujo(lz, tid)
    rep._editar(lz, d1, "1111")
    abierto = _dibujo(lz, tid)
    assert abierto != antes
    assert ventana.modo_boceto.terminar() is True
    ventana.editar_operacion(op.id)
    assert _dibujo(ventana.modo_boceto.lienzo, tid) == abierto          # lo mismo que sale al terminar


def test_b2031_una_formula_que_deja_de_dar_no_corta_el_dibujo(ventana):
    lz, d1, _op = _reabrir(ventana)
    lz.aplicar_cambio(lambda: lz.b.agregar_texto((0, 30), "L {100 mm * 1 mm / (d1 - 25 mm)}", 5.0), anclar=False)
    (tid,) = [i for i, c in lz.b.curvas.items() if c.tipo == "texto"]
    assert ventana.modo_boceto.terminar() is True
    ventana.editar_operacion(ventana.doc.operaciones[-1].id)
    lz = ventana.modo_boceto.lienzo
    rep._editar(lz, d1, "25")                                # división por cero
    assert _dibujo(lz, tid)


def _ancho(b, oid):
    x0, _y0, x1, _y1 = objetos.caja(b, [oid])
    return x1 - x0


@pytest.mark.parametrize("expresion", ["d1", "P"])
def test_b2031_el_objeto_con_formula_sigue_a_la_cota_con_el_boceto_abierto(ventana, expresion):
    lz, d1, op = _reabrir(ventana, [("P", "d1")])
    nuevos = []

    def crear():
        antes = set(lz.b.curvas)
        lz.b.agregar_rectangulo((0, 40), (10, 45))
        nuevos.append(objetos.crear(lz.b, sorted(set(lz.b.curvas) - antes)))
    assert lz.aplicar_cambio(crear, anclar=False)
    (oid,) = nuevos
    lz.seleccion = [oid]
    assert lz.objetos.confirmar_campo("ancho", lz.evaluar(expresion), expresion)
    assert _ancho(lz.b, oid) == pytest.approx(40, abs=1e-6)
    rep._editar(lz, d1, "25")
    assert _ancho(lz.b, oid) == pytest.approx(25, abs=1e-6)
    assert ventana.modo_boceto.terminar() is True
    assert _ancho(ventana.doc.estado_final.bocetos[op.id].boceto, oid) == pytest.approx(25, abs=1e-6)


# ------------------------------------------------------------ B-2032: un círculo por la referencia de OTRO boceto
def _con_referencia_en_otro_boceto(v, parametro):
    """El boceto A de `_empezar` (d1 = 40) y uno B con «d8 = d1» y la referencia d9 sobre la misma línea."""
    lz, _abajo, _costado, d1, _d2 = rep._empezar(v)
    assert v.modo_boceto.terminar() is True
    a = v.doc.operaciones[-1].id
    b = Boceto()
    linea = b.agregar_linea((0, 0), (40, 0))
    for nombre, expresion, referencia in (("d8", "d1", False), ("d9", "0", True)):
        b.cotas[b.agregar_cota("distancia", [linea], expresion, referencia=referencia)].nombre = nombre
    v.doc.agregar(OpBoceto(v.doc.nuevo_id(), "B", plano="XY", boceto=b))
    if parametro:
        assert api.llamar(api.Sesion(v.doc), "create_parameter", {"name": "P", "expression": "d9"})["ok"]
    v.editar_operacion(a)
    return v.modo_boceto.lienzo, d1


@pytest.mark.parametrize("texto", ["d9", "d9 / 2", "P"])
def test_b2032_el_circulo_por_otro_boceto_deja_la_caja_en_rojo(ventana, texto):
    lz, d1 = _con_referencia_en_otro_boceto(ventana, texto == "P")
    boceto, pasos, dichos = lz.b.a_dict(), len(lz.historial), []
    lz.mensaje.connect(dichos.append)
    rep._editar(lz, d1, texto)
    assert lz.entrada is not None and lz.entrada.campos[0].styleSheet()          # la caja sigue, en rojo
    assert dichos[-1] == "Referencia circular con otro boceto."
    assert lz.b.a_dict() == boceto and len(lz.historial) == pasos
    lz.entrada.aceptado.emit(["50"])
    assert lz.entrada is None and ventana.modo_boceto.terminar() is True


def test_b2032_una_cota_nueva_puede_citar_esa_referencia(ventana):
    from PySide6.QtCore import QPointF
    lz, _d1 = _con_referencia_en_otro_boceto(ventana, False)
    suelta = []
    assert lz.aplicar_cambio(lambda: suelta.append(lz.b.agregar_linea((0, -30), (15, -30))), anclar=False)
    antes = set(lz.b.cotas)
    lz._abrir_cota("distancia", suelta, QPointF(500, 200))
    lz.entrada.aceptado.emit(["d9"])                        # no mueve lo que mide d9: no hay círculo
    assert lz.entrada is None and len(set(lz.b.cotas) - antes) == 1 and ventana.modo_boceto.terminar() is True
