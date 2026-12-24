"""Cola 27b de Boceto (carril Pantalla): B-2026, B-1908, B-1676 y B-1909."""
import pytest
from PySide6.QtTest import QTest

import test_boceto_rep_pantalla as pantalla
from test_boceto_rep_p6 import letra_grande                                       # noqa: F401
from test_boceto_rep_pantalla import _boceto, _clic, _procesar, _px, _triangulo_imposible

app_qt, ventana_del_modulo, ventana = pantalla.app_qt, pantalla.ventana_del_modulo, pantalla.ventana      # las mismas fixtures


# ------------------------------------------------------------ B-1908: el aviso de «Qué choca» entra en la barra
def test_que_choca_entra_entero_en_la_barra_con_letra_grande(letra_grande):       # noqa: F811
    v = letra_grande
    v.resize(1024, 700)
    lz = _boceto(v, "seleccionar", _triangulo_imposible)
    lz.resolver()
    lz.conflictos                                              # espera el diagnóstico
    v.modo_boceto._cambio()
    _procesar()
    v.acciones["sk_conflictos"].trigger()
    _procesar()
    barra = v.timeline.estado
    assert barra.text() == "Chocan 3 cotas, en rojo."
    # el detalle no se pierde: la función lo devuelve entero y el ⚠ de la paleta lo tiene en su globo
    assert lz.mostrar_conflictos().startswith("Chocan: cota distancia = 30")
    assert "cota distancia = 200" in v.modo_boceto.paleta.estado.toolTip()


# ------------------------------------------------------------ B-1676: la ranura que no se puede se marca en el dibujo
def _ranura(v, herramienta, clics):
    lz = _boceto(v, herramienta)
    lz.centro, lz.escala = (0.0, 0.0), 10.0
    for q in clics:
        _clic(lz, *q)
    return lz


def _mover(lz, x, y):
    for dx in (1, 0):                                  # dos pasos: un solo movimiento al mismo píxel no llega
        QTest.mouseMove(lz, _px(lz, x + dx, y))
    lz.grab()                                          # pinta la vista previa


@pytest.mark.parametrize(("herramienta", "clics", "cursor", "motivo"), [
    ("ranura_total", [(-8, 0), (8, 0)], (0, 14), "La ranura es más corta que su ancho."),
    ("ranura_arco_3p", [(-10, 0), (0, 0), (10, 0)], (0, 8), "Tres puntos alineados: no hay arco."),
    ("ranura_centro", [(-10, 0), (10, 0)], (3, 0), "La ranura necesita un ancho.")])
def test_b1676_la_ranura_imposible_se_dice_en_el_dibujo(ventana, herramienta, clics, cursor, motivo):
    lz = _ranura(ventana, herramienta, clics)
    _mover(lz, *cursor)
    assert lz._nota_error and lz._nota_error[0] == motivo
    _clic(lz, *cursor)                                  # el clic no la crea y la marca sigue
    lz.grab()
    assert not lz.b.curvas and lz._nota_error[0] == motivo


def test_b1676_recien_puesto_el_punto_no_hay_error_y_el_clic_rechazado_si_se_marca(ventana):
    lz = _ranura(ventana, "ranura_centro", [(-10, 0), (10, 0)])
    _mover(lz, 0, 5)
    assert lz._nota_error is None                       # se puede crear: nada en rojo
    QTest.mouseMove(lz, _px(lz, 10, 0))
    lz.grab()
    assert lz._nota_error is None                       # la mano sigue en el segundo punto
    _clic(lz, 10, 0)                                    # ancho 0: rechazado
    lz.grab()
    assert not lz.b.curvas and lz._nota_error[0] == "La ranura necesita un ancho."


def test_b1676_el_aviso_no_queda_tapado_por_la_caja_ni_por_el_navegador(letra_grande):   # noqa: F811
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QImage, QPainter
    v = letra_grande
    v.resize(1024, 700)
    lz = _ranura(v, "ranura_total", [(-8, 0), (8, 0)])
    _mover(lz, 0, 14)
    imagen = QImage(lz.size(), QImage.Format_ARGB32)
    pintor = QPainter(imagen)
    pintor.setFont(lz.font())
    marco = lz._dibujar_nota_error(pintor, *lz._nota_error)
    pintor.end()
    tapan = [c for _, c in lz._cajas_vivas] + [QRectF(w.geometry().translated(-lz.pos()))
                                               for w in lz.parentWidget().arriba_izq if w.isVisible()]
    assert lz._cajas_vivas and not any(marco.intersects(t) for t in tapan)
    assert QRectF(lz.rect()).contains(marco)
