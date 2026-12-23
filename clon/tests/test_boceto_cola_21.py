# -*- coding: utf-8 -*-
"""Cola de Boceto de la entrega 21: B-2024, B-2025, P-589, P-588, B-2020, B-2019 y B-2026."""

import math

import pytest

import test_boceto_rep_pantalla as rep

app_qt, ventana_del_modulo, ventana = rep.app_qt, rep.ventana_del_modulo, rep.ventana      # las mismas fixtures
_boceto, _clic, _tecla = rep._boceto, rep._clic, rep._tecla


# ------------------------------------------------------------ B-2024: un número con la figura a medias no la cancela
@pytest.mark.parametrize("herramienta, puntos", [
    ("conica", [(-20, 0)]),
    ("conica", [(-20, 0), (20, 0)]),
    ("spline_ajuste", [(-20, 0), (20, 0)]),
    ("circulo_3p", [(-20, 0), (20, 0)]),
])
@pytest.mark.parametrize("tecla", ["1", "2", "3"])
def test_b2024_un_numero_con_la_figura_a_medias_no_la_cancela(ventana, herramienta, puntos, tecla):
    lz = _boceto(ventana, herramienta)
    for x, y in puntos:
        _clic(lz, x, y)
    marcados = list(lz.clics)
    _tecla(lz, tecla)
    assert lz.herramienta == herramienta and lz.clics == marcados


def test_b2024_con_la_caja_de_rho_abierta_el_numero_entra_en_la_caja(ventana):
    lz = _boceto(ventana, "conica")
    for x, y in [(-20, 0), (20, 0), (0, 15)]:
        _clic(lz, x, y)
    _tecla(lz, "3")                                                     # con el foco en el lienzo
    assert lz.herramienta == "conica" and lz.entrada is not None and lz.entrada.campos[0].text() == "3"


# ------------------------------------------------------------ B-2025: la cota de ángulo contra un eje, junto a su línea
def _linea_con_angulo(p1, p2, eje="X", **datos):
    from omnicad.restricciones import Boceto
    b = Boceto()
    linea = b.agregar_linea(p1, p2)
    ref = Boceto.EJE_X if eje == "X" else Boceto.EJE_Y
    b.asegurar_referencias([ref])
    medida = b.medir_cota("angulo", [linea, ref], cuadrante=datos.get("cuadrante"))
    return b, b.cotas[b.agregar_cota("angulo", [linea, ref], str(round(medida, 6)), dict(datos))]


@pytest.mark.parametrize("p1, p2, eje", [((10, 30), (45, 50), "X"), ((10, -30), (45, -10), "X"),
                                         ((30, 10), (50, 45), "Y")])
def test_b2025_el_arco_nace_en_la_linea_y_no_sobre_el_eje(p1, p2, eje):
    b, cota = _linea_con_angulo(p1, p2, eje)
    o, t0, t1 = b.arco_angulo(cota)
    assert o == pytest.approx(p1)
    assert b.rayo_angulo(cota, o, t0, t1) == pytest.approx(t1)          # el eje, corrido hasta el arco


def test_b2025_si_la_linea_cruza_el_eje_el_arco_va_en_el_cruce():
    b, cota = _linea_con_angulo((-10, -10), (20, 20))
    o, t0, t1 = b.arco_angulo(cota)
    assert o == pytest.approx((0, 0)) and b.rayo_angulo(cota, o, t0, t1) is None


def test_b2025_medida_desde_el_otro_lado_el_arco_apoya_en_la_linea():
    b, cota = _linea_con_angulo((45, 50), (10, 30), cuadrante=1)        # dibujada hacia la izquierda
    assert b.arco_angulo(cota)[0] == pytest.approx((10, 30))             # la semirrecta −d1 sale de p2 sobre la línea


def test_b2025_una_cota_guardada_se_queda_donde_estaba():
    from omnicad.restricciones import Boceto
    b, cota = _linea_con_angulo((10, 30), (45, 50))
    guardado = b.a_dict()
    for c in guardado["cotas"]:
        c["datos"].pop("en_linea")                                       # como la guardaba la versión anterior
    viejo = Boceto.desde_dict(guardado)
    o, t0, t1 = viejo.arco_angulo(viejo.cotas[cota.id])
    assert o == pytest.approx((-42.5, 0)) and viejo.rayo_angulo(viejo.cotas[cota.id], o, t0, t1) is None


def test_b2025_arrastrarla_junto_a_la_linea_no_cambia_el_angulo():
    b, cota = _linea_con_angulo((10, 30), (45, 50))
    b.mover_cota(cota, (25, 33))                                        # debajo de la línea, a la derecha de su inicio
    assert cota.datos["cuadrante"] == 0 and cota.datos["ubic"] == [25, 33]


def test_b2025_al_teclear_el_angulo_la_cota_queda_junto_a_la_linea(ventana):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication

    from omnicad.ui.cotas_visor import marcas
    lz = _boceto(ventana, "linea")
    _clic(lz, 10, 30)
    _tecla(lz, "4")
    _tecla(lz.entrada.campos[0], "0")
    _tecla(lz.entrada.campos[0], Qt.Key_Tab)
    _tecla(lz, "3")
    _tecla(lz.entrada.campos[0], "0")
    _tecla(lz.entrada.campos[0], Qt.Key_Return)
    QApplication.processEvents()
    lz.grab()                                                            # dibuja: llena las zonas de las cotas
    (cota,) = [c for c in lz.b.cotas.values() if c.tipo == "angulo"]
    linea = lz.b.curvas[cota.entidades[0]]
    inicio, fin = lz.b.coords(linea.p1), lz.b.coords(linea.p2)
    centro = lz.a_mm(lz._zonas_cotas[cota.id].center())
    assert inicio[0] - 3 < centro[0] < fin[0] + 3 and inicio[1] - 8 < centro[1] < fin[1]
    (segmentos, ancla, _texto) = [m for m in marcas(lz.b) if m[2].endswith("°")][0]    # el boceto terminado, en 3D
    assert ancla[0] > inicio[0] and any(math.dist(a, inicio) < 1e-6 for a, _b in segmentos)


@pytest.mark.parametrize("operacion", ["mover", "girar", "copiar", "espejar", "patron"])
def test_b2025_mover_copiar_espejar_o_patron_no_deja_el_arco_lejos(operacion):
    from omnicad.restricciones import resolver
    b, cota = _linea_con_angulo((10, 30), (45, 50))
    (linea, _eje) = cota.entidades
    if operacion == "mover":
        b.transformar([linea], dx=25, dy=15)
    elif operacion == "girar":
        b.transformar([linea], angulo=40, centro=(10, 30))
    elif operacion == "copiar":
        b.transformar([linea], dx=25, dy=15, copiar=True)
    elif operacion == "espejar":
        b.simetria([linea], b.agregar_linea((60, 0), (60, 60), True))
    else:
        b.patron_rectangular([linea], 3, 20)
    resolver(b)
    angulos = [c for c in b.cotas.values() if c.tipo == "angulo"]
    assert angulos
    for c in angulos:                                   # la copia no se lleva la cota (el eje no se copia)
        l = b.curvas[c.entidades[0]]
        assert b.arco_angulo(c)[0] == pytest.approx(b.coords(l.p1), abs=1e-6)
