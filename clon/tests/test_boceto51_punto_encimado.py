"""B-2268 (BOCETO-51): un clic suelto a pocos píxeles del anterior (doble clic lento para terminar) no suma un punto."""

import pytest
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from test_boceto_fase9_3d_ui import _herramienta, boceto3d  # noqa: F401
from test_p23_navegador import v, ventana  # noqa: F401

from omnicad.nucleo import geometria as geo
from omnicad.restricciones import Boceto
from omnicad.timeline.parametros import TablaParametros
from omnicad.ui.editor_boceto import Lienzo

PUNTOS = [(-89.12, 5.86), (-49.01, 40.1), (41.51, 3.99), (120.31, 51.36)]     # los del informe
SPLINES = ["spline_ajuste", "spline_control"]


@pytest.fixture
def lienzo():
    app = QApplication.instance() or QApplication([])
    lz = Lienzo(Boceto(), TablaParametros().evaluar, plano=geo.Plano("XY"))
    lz.ajustar_grilla = False
    lz.ajustes_inf["inferencias"] = False       # el clic cae donde se hace, sin imanes de alineación
    lz.resize(800, 600)
    lz.show()
    app.processEvents()
    yield lz
    lz.close()
    lz.deleteLater()
    app.sendPostedEvents(None, QEvent.DeferredDelete)


def _clic(lz, pos, doble=False):
    tipos = [QEvent.MouseButtonPress, QEvent.MouseButtonRelease]
    if doble:       # Qt reemplaza la segunda presión por DblClick
        tipos += [QEvent.MouseButtonDblClick, QEvent.MouseButtonRelease]
    for tipo in tipos:
        botones = Qt.NoButton if tipo == QEvent.MouseButtonRelease else Qt.LeftButton
        QApplication.sendEvent(lz, QMouseEvent(tipo, pos, QPointF(lz.mapToGlobal(pos.toPoint())),
                                               Qt.LeftButton, botones, Qt.NoModifier))


def _marcar(lz, herramienta, escala, puntos):
    lz.escala = escala
    lz.set_herramienta(herramienta)
    for punto in puntos:
        _clic(lz, lz.a_px(*punto))


def _cantidad_de_puntos(lz):
    (spline,) = [c for c in lz.b.curvas.values() if c.tipo == "spline"]
    return len(spline.pts)


@pytest.mark.parametrize("escala", [1.0, 3.0, 4.3])      # con 800×600 los puntos del informe entran en pantalla
@pytest.mark.parametrize("herramienta", SPLINES)
@pytest.mark.parametrize("corrimiento", [1, 5])
@pytest.mark.parametrize("final", ["enter", "doble_clic", "doble_clic_en_el_ultimo"])
def test_clic_pegado_al_ultimo_no_suma_punto(lienzo, herramienta, escala, corrimiento, final):
    _marcar(lienzo, herramienta, escala, PUNTOS)
    pegado = lienzo.a_px(*PUNTOS[-1]) + QPointF(0, -corrimiento)
    if final == "enter":
        _clic(lienzo, pegado)
        QTest.keyClick(lienzo, Qt.Key_Return)
    elif final == "doble_clic":          # doble clic apenas corrido del último punto
        _clic(lienzo, pegado, doble=True)
    else:                                # clic apenas corrido y después doble clic ahí mismo
        _clic(lienzo, pegado)
        _clic(lienzo, pegado, doble=True)
    assert _cantidad_de_puntos(lienzo) == len(PUNTOS)
    assert not lienzo.clics


@pytest.mark.parametrize("herramienta", SPLINES)
def test_un_punto_a_la_vista_se_sigue_agregando(lienzo, herramienta):
    _marcar(lienzo, herramienta, 3.0, PUNTOS)
    _clic(lienzo, lienzo.a_px(*PUNTOS[-1]) + QPointF(0, -12))
    QTest.keyClick(lienzo, Qt.Key_Return)
    assert _cantidad_de_puntos(lienzo) == len(PUNTOS) + 1


@pytest.mark.parametrize("herramienta", SPLINES)
def test_con_zoom_se_ponen_puntos_cercanos(lienzo, herramienta):
    cerca = [(1, 1), (3, 2), (5, 1), (5.5, 1)]          # medio milímetro: a 40 px/mm son 20 px (el tope va en píxeles)
    _marcar(lienzo, herramienta, 40.0, cerca)
    QTest.keyClick(lienzo, Qt.Key_Return)
    assert _cantidad_de_puntos(lienzo) == len(cerca)


def test_linea_un_segundo_clic_pegado_no_dibuja_un_trocito(lienzo):
    _marcar(lienzo, "linea", 3.0, [(-30, 15)])
    inicio = lienzo.a_px(-30, 15)
    _clic(lienzo, inicio + QPointF(1, 0))
    assert not lienzo.b.curvas and len(lienzo.clics) == 1
    _clic(lienzo, lienzo.a_px(30, 20))
    assert [c.tipo for c in lienzo.b.curvas.values()] == ["linea"]


def test_linea_un_largo_tecleado_chico_se_respeta(lienzo):
    _marcar(lienzo, "linea", 3.0, [(10, 10)])
    lienzo.mouseMoveEvent(QMouseEvent(QEvent.MouseMove, lienzo.a_px(30, 10), Qt.NoButton, Qt.NoButton, Qt.NoModifier))
    QTest.keyClicks(lienzo, "1")                         # 1 mm son 3 px: menos que la tolerancia
    QTest.keyClick(lienzo.entrada.campos[0], Qt.Key_Return)
    (linea,) = lienzo.b.curvas.values()
    assert lienzo.b.medir_cota("distancia", [linea.id]) == pytest.approx(1.0)


def test_conica_un_extremo_pegado_al_otro_no_cuenta(lienzo):
    _marcar(lienzo, "conica", 3.0, [(-20, 0.5)])
    _clic(lienzo, lienzo.a_px(-20, 0.5) + QPointF(2, 0))
    assert len(lienzo.clics) == 1
    _clic(lienzo, lienzo.a_px(20, 0.5))
    assert len(lienzo.clics) == 2


@pytest.mark.parametrize("final", ["enter", "doble_clic"])
def test_spline_3d_un_clic_pegado_al_ultimo_no_suma_punto(boceto3d, final):  # noqa: F811
    m, it = boceto3d, boceto3d.interaccion3d
    _herramienta(m, "spline")
    for p in ((0, 0, 0), (10, 10, 0), (20, 0, 0)):
        _clic(m.lienzo, it.a_pantalla(p))
    pegado = it.a_pantalla((20, 0, 0)) + QPointF(0, -2)
    _clic(m.lienzo, pegado, doble=final == "doble_clic")
    if final == "enter":
        it.tecla(Qt.Key_Return)
    (curva,) = m.boceto.geo3d["curvas"].values()
    assert curva["tipo"] == "spline" and len(curva["puntos"]) == 3 and it.picks == []


def test_linea_3d_un_segundo_clic_pegado_no_dibuja_un_trocito(boceto3d):  # noqa: F811
    m, it = boceto3d, boceto3d.interaccion3d
    _herramienta(m, "linea")
    _clic(m.lienzo, it.a_pantalla((0, 0, 0)))
    _clic(m.lienzo, it.a_pantalla((0, 0, 0)) + QPointF(2, 0))
    assert not m.boceto.geo3d.get("curvas") and len(it.picks) == 1
    _clic(m.lienzo, it.a_pantalla((30, 20, 0)))
    assert [c["tipo"] for c in m.boceto.geo3d["curvas"].values()] == ["linea"]
