"""Lote 28B de la cola de Boceto (carril Pantalla): B-2088, B-2089, B-2090 y B-1688."""
import pytest
from PySide6.QtCore import QEvent, QPointF, QRectF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDoubleSpinBox, QToolTip

import test_boceto_rep_pantalla as rep
from test_boceto_rep_pantalla import _boceto, _procesar

app_qt, ventana_del_modulo, ventana = rep.app_qt, rep.ventana_del_modulo, rep.ventana


def test_b2088_con_una_herramienta_puesta_no_pide_elegir_una(ventana):
    lz = _boceto(ventana, "seleccionar")
    estado = ventana.modo_boceto.paleta.estado
    assert estado.text() == "Elegí una herramienta para empezar."
    lz.set_herramienta("linea")
    assert estado.text() == "Todavía no dibujaste nada."
    lz.set_herramienta("seleccionar")
    assert estado.text() == "Elegí una herramienta para empezar."


def test_b2089_el_texto_que_esquiva_la_paleta_queda_en_el_lienzo(ventana):
    ventana.resize(1280, 800)
    lz = _boceto(ventana, "seleccionar")
    _procesar()
    paleta = ventana.modo_boceto.paleta.geometry().translated(-lz.pos())
    x = paleta.left() - 12            # el lado derecho, justo antes de la Paleta: su cota cae debajo de ella
    q = [lz.b.agregar_punto(*lz.a_mm(QPointF(*c))) for c in
         ((x - 200, paleta.bottom() - 20), (x, paleta.bottom() - 20), (x, paleta.top() + 20), (x - 200, paleta.top() + 20))]
    lineas = [lz.b.agregar_linea(q[i], q[(i + 1) % 4]) for i in range(4)]
    cota = lz.b.agregar_cota("distancia", [lineas[1]], "25")
    lz.grab()
    texto = lz._fondos_cotas[cota]
    assert QRectF(lz.rect()).contains(texto), (texto, lz.rect())
    assert not texto.intersects(QRectF(paleta)), (texto, paleta)


def test_b2090_cada_cota_sin_nombre_muestra_su_propio_nombre(ventana, monkeypatch):
    dicho = []
    monkeypatch.setattr(QToolTip, "showText", staticmethod(lambda pos, texto, *a, **k: dicho.append(texto)))
    ids = []

    def preparar(b):
        q = [b.agregar_punto(*c) for c in ((0, 0), (40, 0), (40, 20), (0, 20))]
        lineas = [b.agregar_linea(q[i], q[(i + 1) % 4]) for i in range(4)]
        ids.extend([b.agregar_cota("distancia", [lineas[0]], "40"), b.agregar_cota("distancia", [lineas[1]], "20")])

    lz = _boceto(ventana, "seleccionar", preparar)
    lz.grab()

    def pasar(cid):
        p = QPointF(lz._zonas_cotas[cid].center())
        QApplication.sendEvent(lz, QMouseEvent(QEvent.MouseMove, p, p, Qt.NoButton, Qt.NoButton, Qt.NoModifier))

    for cid in ids:
        pasar(cid)
    assert dicho == ["d1 : 40 mm", "d2 : 20 mm"]
    assert lz._nombre_libre(lz.b.cotas[ids[1]]) == "d2"
    lz.b.cotas[ids[1]].nombre = "d2"                  # al citar la segunda se le queda el nombre que mostraba
    assert lz._nombre_libre(lz.b.cotas[ids[0]]) == "d1"


def _teclear(caja, texto):
    caja.setFocus()
    caja.selectAll()
    QTest.keyClicks(caja, texto)
    QTest.keyClick(caja, Qt.Key_Return)


def test_b1688_en_pulgadas_las_cajas_del_boceto_muestran_y_leen_pulgadas(ventana):
    ventana.elegir_unidad("longitud", "in")
    lz = _boceto(ventana, "estrella")
    m = ventana.modo_boceto
    redondeo = m.tarjeta.findChild(QDoubleSpinBox, "redondeo_puntas")
    assert redondeo.suffix() == " in"
    coma = redondeo.locale().decimalPoint()           # el separador es el del sistema: punto o coma
    _teclear(redondeo, "0.125")
    assert lz.opciones["redondeo_puntas"] == pytest.approx(3.175) and redondeo.text() == f"0{coma}125 in"
    _teclear(redondeo, "0,1*2")                       # la expresión: los números pelados, en pulgadas
    assert lz.opciones["redondeo_puntas"] == pytest.approx(5.08)
    _teclear(redondeo, "5 mm")
    assert lz.opciones["redondeo_puntas"] == pytest.approx(5.0)
    assert m.tarjeta.findChild(QDoubleSpinBox, "interior_estrella").suffix() == " %"

    lz.set_herramienta("texto")
    altura = m.caracter.altura
    assert altura.text() == f"0{coma}19685 in"        # 5 mm
    QTest.keyClick(altura, Qt.Key_Return)             # sin tocar: sigue en 5 mm, no en lo redondeado
    assert altura.value() == 5.0
    _teclear(altura, "1")
    assert lz.opciones["altura_texto"] == pytest.approx(25.4)

    lz.set_herramienta("seleccionar")
    m.paleta.checks["boceto3d"].setChecked(True)
    assert m.paleta.altura3d.suffix() == " in" and "(in)" in m.paleta.puntos3d.toolTip()
    m.paleta.puntos3d.setText("0, 0, 0; 1, 0, 1")
    m.paleta.dibujar3d.emit("linea", "libre", m.paleta.puntos3d.text(), "")
    assert sorted(m.boceto.geo3d["puntos"].values()) == [pytest.approx((0, 0, 0)), pytest.approx((25.4, 0, 25.4))]

    ventana.elegir_unidad("longitud", "mm")           # con el boceto abierto, las cajas ya armadas cambian
    assert (altura.text(), m.paleta.altura3d.suffix()) == (f"25{coma}40 mm", " mm")
    assert "(mm)" in m.paleta.puntos3d.toolTip() and m.paleta.largo3d.placeholderText() == "mm, con signo"


@pytest.mark.parametrize(("idioma", "coma"), [("es_AR", ","), ("en_US", ".")])
def test_b1688_la_caja_usa_el_mismo_separador_en_pulgadas_que_en_mm_y_lee_los_dos(ventana, idioma, coma):
    from PySide6.QtCore import QLocale
    ventana.elegir_unidad("longitud", "in")
    lz = _boceto(ventana, "estrella")
    caja = ventana.modo_boceto.tarjeta.findChild(QDoubleSpinBox, "redondeo_puntas")
    antes = caja.locale()
    try:
        caja.setLocale(QLocale(idioma))
        for escrito in ("0.125", "0,125"):
            _teclear(caja, escrito)
            assert lz.opciones["redondeo_puntas"] == pytest.approx(3.175) and caja.text() == f"0{coma}125 in"
        QTest.keyClick(caja, Qt.Key_Return)           # sin tocar: el mismo valor, no el redondeado
        assert lz.opciones["redondeo_puntas"] == pytest.approx(3.175)
        ventana.elegir_unidad("longitud", "mm")
        assert caja.text() == f"3{coma}175 mm"
    finally:
        caja.setLocale(antes)
