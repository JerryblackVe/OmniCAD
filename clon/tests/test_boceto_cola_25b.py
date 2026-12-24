# -*- coding: utf-8 -*-
"""Boceto 25B: cuatro arreglos de pantalla (B-1911, B-1677, B-1678 y B-1974), probados como un usuario."""

import pytest
from PySide6.QtCore import QRectF
from PySide6.QtTest import QTest

import test_boceto_rep_pantalla as base

app_qt, ventana_del_modulo, ventana = base.app_qt, base.ventana_del_modulo, base.ventana      # las mismas fixtures


def _medir(ventana, ancho, alto):
    antes = ventana.size()
    ventana.resize(ancho, alto)
    QTest.qWait(100)
    yield ventana
    ventana.resize(antes)
    QTest.qWait(100)


@pytest.fixture
def mediana(ventana):
    """La ventana de B-1911 (1200 de ancho): la tarjeta, junto a la Paleta, caía sobre el centro."""
    yield from _medir(ventana, 1200, 750)


@pytest.fixture
def ancha(ventana):
    yield from _medir(ventana, 1600, 900)


def _transformar(v, herramienta, elegir, lejos=1):
    """Una línea y un círculo; `elegir` dice qué curvas quedan elegidas antes de tomar la herramienta."""
    lz = base._boceto(v, "seleccionar", lambda b: (b.agregar_linea((-20, -10), (10, -20)), b.agregar_circulo((8, 8), 6)))
    curvas = [c for c in lz.b.curvas if c > 0]
    lz.seleccion = elegir(curvas)
    lz.encuadrar()
    if lejos != 1 and lz.visor is not None:
        lz.visor.distancia *= lejos                               # el dibujo, chico en el medio de la vista
        lz._camara()
    QTest.qWait(60)
    lz.set_herramienta(herramienta)
    QTest.qWait(100)
    panel = v.modo_boceto._paneles["transformar"]
    assert panel.isVisible()
    return lz, panel


def _en_area(lz, ids):
    """Las curvas `ids`, como rectángulo en px del área del visor."""
    pts = [lz.a_px(*q) + lz.pos().toPointF() for i in ids for poli in lz._polilineas(lz.b.curvas[i]) for q in poli]
    xs, ys = [p.x() for p in pts], [p.y() for p in pts]
    return QRectF(min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))


@pytest.mark.parametrize("herramienta", ["mover", "escala"])
@pytest.mark.parametrize("elegir", [lambda c: c, lambda c: c[1:], lambda c: []], ids=["todo", "circulo", "nada"])
def test_b1911_la_tarjeta_nace_sin_tapar_lo_elegido_ni_sus_asas(mediana, herramienta, elegir):
    lz, panel = _transformar(mediana, herramienta, elegir)
    tarjeta = QRectF(panel.geometry())
    elegidas = lz.seleccion or [c for c in lz.b.curvas if c > 0]       # sin nada elegido, lo dibujado
    assert not tarjeta.intersects(_en_area(lz, elegidas))
    asas = lz._asas.posiciones_px() if lz._asas is not None else []
    assert not [a.ayuda for a, q in asas if tarjeta.contains(q + lz.pos().toPointF())]


def test_b1911_si_no_tapa_nada_queda_junto_a_la_paleta(ancha):
    _lz, panel = _transformar(ancha, "mover", lambda c: c, lejos=3)
    assert 0 < ancha.area.paleta.x() - panel.geometry().right() <= 12


# ------------------------------------------------------------ B-1678: con un valor escrito, clic en otra curva
def _dos_lineas(b):
    b.agregar_linea((-20, 0), (20, 0))
    b.agregar_linea((-20, -15), (25, -25))


def _medidas(lz):
    return sorted(round(lz.b.medir(c), 3) for c in lz.b.cotas.values())


def _acotando(v, preparar=_dos_lineas):
    """Cota de la línea de arriba puesta y con su caja abierta."""
    lz = base._boceto(v, "cota", preparar)
    base._clic(lz, 8, 0)
    base._clic(lz, 0, 10)
    assert lz.entrada is not None and not lz.b.cotas
    return lz


def test_b1678_el_clic_en_otra_linea_crea_la_cota_con_lo_escrito_y_sigue_con_esa(ventana):
    lz = _acotando(ventana)
    base._escribir(lz, "30")
    base._clic(lz, 2.5, -20)
    assert _medidas(lz) == [30]
    assert lz.herramienta == "cota" and [lz.b.tipo_de(i) for i in lz.picks] == ["linea"]   # el clic eligió la otra


def test_b1678_la_otra_linea_se_elige_aunque_la_cota_la_mueva(ventana):
    lz = _acotando(ventana, lambda b: b.agregar_rectangulo((-20, -15), (20, 0)))
    base._escribir(lz, "60")
    base._clic(lz, 20, -8)                                    # el lado derecho, que la cota corre a otro lugar
    assert _medidas(lz) == [60] and len(lz.picks) == 1


def test_b1678_el_clic_en_un_circulo_abre_su_cota(ventana):
    lz = _acotando(ventana, lambda b: (b.agregar_linea((-20, 0), (20, 0)), b.agregar_circulo((0, -20), 6)))
    base._escribir(lz, "30")
    base._clic(lz, 6, -20)
    assert _medidas(lz) == [30] and lz.entrada is not None and lz.entrada.campos[0].text() == "12"


@pytest.mark.parametrize("texto", ["-5", "abc"])
def test_b1678_un_valor_que_no_sirve_deja_la_caja_en_rojo(ventana, texto):
    lz = _acotando(ventana)
    base._escribir(lz, texto)
    base._clic(lz, 2.5, -20)
    assert not lz.b.cotas and lz.entrada.campos[0].text() == texto and lz.entrada.campos[0].styleSheet()


@pytest.mark.parametrize("herramienta", ["cota", "seleccionar"])
def test_b1678_editando_una_cota_el_clic_en_otra_linea_guarda_lo_escrito(ventana, herramienta):
    lz = _acotando(ventana)
    base._escribir(lz, "30")
    base._enter(lz)
    lz.set_herramienta(herramienta)
    lz.grab()
    (cid,) = lz.b.cotas
    lz.editar_cota(cid, lz._zonas_cotas[cid].center())
    base._escribir(lz, "35")
    base._clic(lz, 2.5, -20)
    assert _medidas(lz) == [35] and lz.entrada is None


def test_b1678_sin_escribir_el_clic_en_otra_linea_no_crea_nada(ventana):
    lz = _acotando(ventana)
    base._clic(lz, 2.5, -20)
    assert not lz.b.cotas


# ------------------------------------------------------------ B-1974: los mosaicos de «Restringir automáticamente»
@pytest.mark.parametrize("pct", [100, 150])
def test_b1974_los_mosaicos_no_se_cortan(ventana, pct):
    from omnicad.ui.dialogo_autorestringir import DialogoAutoRestringir

    antes = ventana.prefs["interfaz/tamano_pct"]
    ventana.prefs["interfaz/tamano_pct"] = pct
    try:
        ventana.aplicar_tema()
        lz = base._boceto(ventana, "seleccionar", lambda b: b.agregar_rectangulo((-30, -20), (30, 20)))
        d = DialogoAutoRestringir(lz.b, {}, parent=ventana)
        d.show()
        QTest.qWait(60)
        lista = d.lista
        renglon = max(lista.fontMetrics().horizontalAdvance(t) for t in ("Restricciones: 00 /", "Cotas: 00 añadidas"))
        assert lista.count() and lista.gridSize().width() >= renglon + 20
        assert lista.gridSize().height() >= lista.iconSize().height() + 2 * lista.fontMetrics().height() + 20
        assert d.width() >= 3 * lista.gridSize().width()                                    # 3 mosaicos en una fila
        d.close()
    finally:
        ventana.prefs["interfaz/tamano_pct"] = antes
        ventana.aplicar_tema()


def _editando(v, herramienta):
    """Una cota de 30 ya puesta y su caja abierta con doble clic, como una persona."""
    from PySide6.QtCore import Qt
    lz = _acotando(v)
    base._escribir(lz, "30")
    base._enter(lz)
    lz.set_herramienta(herramienta)
    lz.grab()
    (zona,) = lz._zonas_cotas.values()
    q = zona.center().toPoint()
    QTest.mouseClick(lz, Qt.LeftButton, Qt.NoModifier, q)
    QTest.mouseDClick(lz, Qt.LeftButton, Qt.NoModifier, q)
    assert lz.entrada is not None and lz._cota_editada in lz.b.cotas
    return lz


@pytest.mark.parametrize("herramienta", ["cota", "seleccionar"])
def test_b1678_editando_una_cota_el_clic_en_vacio_guarda_lo_escrito(ventana, herramienta):
    lz = _editando(ventana, herramienta)
    base._escribir(lz, "35")
    n = len(lz.historial)
    base._clic(lz, 10, 25)
    assert _medidas(lz) == [35] and lz.entrada is None and len(lz.historial) == n + 1      # un solo Deshacer


def test_b1678_editando_un_valor_que_no_sirve_el_clic_en_vacio_deja_la_caja(ventana):
    lz = _editando(ventana, "seleccionar")
    base._escribir(lz, "-5")
    base._clic(lz, 10, 25)
    assert _medidas(lz) == [30] and lz.entrada.campos[0].styleSheet()


def test_b1678_editando_sin_escribir_el_clic_en_vacio_solo_cierra(ventana):
    lz = _editando(ventana, "seleccionar")
    n = len(lz.historial)
    base._clic(lz, 10, 25)
    assert _medidas(lz) == [30] and lz.entrada is None and len(lz.historial) == n


# ------------------------------------------------------------ B-1677: no se reproduce; los seis intentos quedan de guardia
def _tres_rectas(b):
    for a, z in (((-30, 0), (30, 0)), ((-30, 0), (-30, 40)), ((-30, 40), (30, 40))):
        b.agregar_linea(b.agregar_punto(*a), b.agregar_punto(*z))


@pytest.mark.parametrize(("donde", "como"), [((10, 25), "clic"), ((0, 40), "clic"), ((10, 0), "clic"),
                                             ((10, 25), "doble"), ((15, 15), "sin_mover"), ((-10, 20), "corregido")],
                         ids=["vacio", "tercera_linea", "linea_ya_elegida", "doble_clic", "sin_mover_el_mouse",
                              "radio_corregido"])
def test_b1677_un_clic_respeta_el_radio_escrito(ventana, donde, como):
    from PySide6.QtCore import Qt
    lz = base._boceto(ventana, "circulo_2t", _tres_rectas)
    base._clic(lz, 0, 0)
    base._clic(lz, -30, 20)
    QTest.keyClicks(lz, "7")                                  # tecleado sobre el lienzo
    if como == "corregido":
        QTest.keyClicks(lz.entrada.campos[0], "5")
        QTest.keyClick(lz.entrada.campos[0], Qt.Key_Backspace)
    if como != "sin_mover":
        base._mover(lz, donde)
    base._clic(lz, *donde)
    if como == "doble":
        QTest.mouseDClick(lz, Qt.LeftButton, Qt.NoModifier, base._px(lz, *donde))
    (c,) = [c for c in lz.b.curvas.values() if c.tipo == "circulo" and c.id > 0]
    assert lz.b.radio(c.id) == pytest.approx(7, abs=1e-6) and lz.entrada is None
