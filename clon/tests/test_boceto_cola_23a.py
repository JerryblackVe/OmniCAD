# -*- coding: utf-8 -*-
"""Cola 23A de Boceto: valor inválido más clic, cota editada muy chica, «Limpiar geometría» con una guía en la esquina y
submenús en gris en Boceto 3D. Se prueba como un usuario, con eventos simulados sobre la ventana."""

import pytest

import test_boceto_cola_22a as c22
import test_boceto_rep_l1 as l1
import test_boceto_rep_pantalla as rep

app_qt, ventana_del_modulo, ventana = rep.app_qt, rep.ventana_del_modulo, rep.ventana      # las mismas fixtures
_boceto, _clic = rep._boceto, rep._clic


# ------------------------------------------------------------ 1: con un valor inválido en la caja, el clic no crea
@pytest.mark.parametrize("texto", ["abc", "-5", "0.0001", "0,0001"])
@pytest.mark.parametrize("herramienta", ["circulo", "linea", "rectangulo"])
def test_clic_con_un_valor_invalido_no_crea_y_deja_la_caja_en_rojo(ventana, herramienta, texto):
    lz = _boceto(ventana, herramienta)
    dichos = l1._mensajes(lz)
    _clic(lz, 0, 0)
    l1._teclear(lz, texto)
    _clic(lz, 20, 12)
    assert not lz.b.curvas and len(lz.clics) == 1 and dichos
    assert lz.entrada is not None and l1._rojas(lz) == [0]
    c = lz.entrada.campos[0]
    assert c.hasSelectedText() and c.selectedText() == c.text()      # se corrige tecleando encima
    rep._escribir(lz, "8")
    rep._enter(lz)
    assert lz.b.curvas


def _dos_rectas(b):
    for a, z in (((-30, 0), (30, 0)), ((-30, 0), (-30, 40))):
        b.agregar_linea(b.agregar_punto(*a), b.agregar_punto(*z))


def _circulo_2t_con_caja(v, texto):
    lz = _boceto(v, "circulo_2t", _dos_rectas)
    _clic(lz, 0, 0)
    _clic(lz, -30, 20)
    l1._teclear(lz, texto)
    return lz


@pytest.mark.parametrize("texto", ["abc", "-5", "0,0001"])
def test_clic_con_un_radio_invalido_no_crea_el_circulo_de_dos_tangentes(ventana, texto):
    lz = _circulo_2t_con_caja(ventana, texto)
    _clic(lz, -10, 20)
    assert not l1._curvas(lz, "circulo") and lz.entrada is not None and l1._rojas(lz) == [0]


def test_clic_con_un_radio_valido_crea_el_circulo_con_lo_escrito(ventana):
    lz = _circulo_2t_con_caja(ventana, "7")
    rep._mover(lz, (-10, 20))
    _clic(lz, -10, 20)
    (c,) = l1._curvas(lz, "circulo")
    assert lz.b.radio(c.id) == pytest.approx(7, abs=1e-6) and lz.entrada is None


def test_clic_con_la_caja_vacia_sigue_usando_el_mouse_en_el_circulo_de_dos_tangentes(ventana):
    """H68: borrar lo escrito devuelve el mando al mouse."""
    from PySide6.QtCore import Qt
    lz = _circulo_2t_con_caja(ventana, "7")
    rep._tecla(lz.entrada.campos[0], Qt.Key_Backspace)
    rep._mover(lz, (-10, 20))
    _clic(lz, -10, 20)
    (c,) = l1._curvas(lz, "circulo")
    assert lz.b.radio(c.id) == pytest.approx(20, abs=0.3) and lz.entrada is None


# ------------------------------------------------------------ 2: una cota escrita muy chica no queda en «0 mm»
_MUY_CHICA = "Muy chica: mínimo 0,001 mm."


def _con_cota(v, forma):
    """Boceto con una línea o un círculo (lejos de los ejes) ya acotado con la herramienta Cota."""
    def preparar(b):
        if forma == "linea":
            b.agregar_linea((5, 10), (45, 10))
        else:
            b.agregar_circulo((20, 20), 10)
    lz = _boceto(v, "cota", preparar)
    for p in (((15, 10), (15, 24)) if forma == "linea" else ((30, 20), (42, 28))):
        _clic(lz, *p)
    rep._enter(lz)
    (cota,) = lz.b.cotas.values()
    lz.set_herramienta("seleccionar")
    lz.repaint()
    return lz, cota


@pytest.mark.parametrize("texto", ["0.0001", "0,0001"])
@pytest.mark.parametrize("forma", ["linea", "circulo"])
def test_editar_una_cota_a_muy_chica_avisa_y_no_la_cambia(ventana, forma, texto):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    lz, cota = _con_cota(ventana, forma)
    antes, dichos, pasos = cota.expresion, l1._mensajes(lz), len(lz.historial)
    QTest.mouseDClick(lz, Qt.LeftButton, Qt.NoModifier, lz._zonas_cotas[cota.id].center().toPoint())
    rep._escribir(lz, texto)
    rep._enter(lz)
    assert dichos[-1] == _MUY_CHICA and lz.entrada is not None and l1._rojas(lz) == [0]
    assert lz.b.cotas[cota.id].expresion == antes and len(lz.historial) == pasos
    rep._escribir(lz, "0.001")
    rep._enter(lz)
    assert lz.entrada is None and lz.b.cotas[cota.id].expresion == "0.001"


def test_poner_una_cota_nueva_muy_chica_avisa_y_no_la_crea(ventana):
    lz = _boceto(ventana, "cota", lambda b: b.agregar_linea((5, 10), (45, 10)))
    dichos = l1._mensajes(lz)
    _clic(lz, 15, 10)
    _clic(lz, 15, 24)
    rep._escribir(lz, "0,0001")
    rep._enter(lz)
    assert dichos[-1] == _MUY_CHICA and l1._rojas(lz) == [0] and not lz.b.cotas


# ------------------------------------------------------------ 3: una guía en la punta no impide cerrar el hueco
def _esquina(b, ids, estilo):
    """Dos líneas con un hueco de 0,005 mm en la esquina y una guía que comparte una de las dos puntas."""
    p, q = b.agregar_punto(10, 0), b.agregar_punto(10.005, 0)
    ids["uno"] = b.agregar_linea((0, 0), p)
    ids["dos"] = b.agregar_linea(q, (10, 10))
    ids["guia"] = b.agregar_linea(p if ids["en"] == "p" else q, (30, 30), **estilo)


@pytest.mark.parametrize("en", ["p", "q"])
@pytest.mark.parametrize("estilo", c22._GUIAS, ids=["central", "construccion"])
def test_limpiar_cierra_la_esquina_aunque_una_guia_comparta_la_punta(ventana, estilo, en):
    ids = {"en": en}
    lz = _boceto(ventana, preparar=lambda b: _esquina(b, ids, estilo))
    ventana.modo_boceto.acciones["sk_limpiar"].trigger()
    uno, dos, guia = (lz.b.curvas[ids[k]] for k in ("uno", "dos", "guia"))
    assert uno.p2 == dos.p1 and guia.p1 == uno.p2
    assert (guia.construccion, guia.eje) == (bool(estilo.get("construccion")), bool(estilo.get("eje")))


@pytest.mark.parametrize("estilo", c22._GUIAS, ids=["central", "construccion"])
def test_clean_sketch_cierra_la_esquina_con_una_guia_en_la_punta(estilo):
    s, b = c22._por_la_api()
    ids = {"en": "p"}
    _esquina(b, ids, estilo)
    r = c22._limpiar_por_la_api(s)
    b = c22._boceto_de(s)
    assert r["gaps_closed"] == 1 and b.curvas[ids["uno"]].p2 == b.curvas[ids["dos"]].p1


@pytest.mark.parametrize("estilo", c22._GUIAS, ids=["central", "construccion"])
def test_limpiar_no_colapsa_una_guia_cortita_entre_dos_puntas(estilo):
    """Una guía de 0,005 mm que une las dos puntas del hueco no queda de largo cero."""
    s, b = c22._por_la_api()
    p, q = b.agregar_punto(10, 0), b.agregar_punto(10.005, 0)
    b.agregar_linea((0, 0), p)
    b.agregar_linea(q, (10, 10))
    guia = b.agregar_linea(p, q, **estilo)
    c22._limpiar_por_la_api(s)
    c = c22._boceto_de(s).curvas.get(guia)
    assert c is None or c.p1 != c.p2
