"""BOC-86: en el Boceto 3D las cotas se ponen, se cambian y se borran con el mouse y el teclado. Eventos simulados."""
import math
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np  # noqa: E402
import pytest  # noqa: E402
from PySide6.QtCore import QEvent, QPointF, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from omnicad import api  # noqa: E402
from omnicad.restricciones import boceto3d as b3  # noqa: E402
from omnicad.ui import formato  # noqa: E402
from test_boceto_fase9_3d_ui import _clic, _evento, boceto3d as boceto3d, v as v, ventana as ventana  # noqa: E402, F401


def _pantalla(m, p):
    return QPointF(m.v.visor.proyectar(b3.a_mundo(m.plano, p)))


def _escribir(m, texto):
    campo = m.lienzo.entrada.campos[0]
    QTest.keyClick(campo, Qt.Key_A, Qt.ControlModifier)
    QTest.keyClicks(campo, texto)
    QTest.keyClick(campo, Qt.Key_Return)
    QApplication.processEvents()


def _rotulos(m):
    return m.v.visor.textos_etiquetas("cotas3d")


def _clic_en_rotulo(m, i, tipo=None):
    etiqueta = m.v.visor._etiquetas["cotas3d"][i][1]
    pos = QPointF(etiqueta.geometry().center())
    if tipo is None:
        _clic(m.lienzo, pos)
    else:
        _evento(m.lienzo, tipo, pos)
        _evento(m.lienzo, QEvent.MouseButtonRelease, pos)


@pytest.fixture
def dos_lineas(boceto3d):
    """Dos líneas lejos de la tríada: una de 40 en X y otra en el plano, a 60°."""
    m = boceto3d
    puntos = []

    def poner(b):
        for a, c in (((20, -20, 0), (60, -20, 0)), ((20, 20, 0), (40, 54.641, 0))):
            puntos.append(b3.agregar_linea(b, a, c))
    assert m.interaccion3d._aplicar(poner)
    avisos = []
    m.v.mensaje = lambda t, ms=0: avisos.append(t)
    m.herramienta("cota")
    QApplication.processEvents()
    assert m.interaccion3d.herramienta == "cota"
    assert "2 líneas" in avisos[-1]                     # sin el «ubicala» del boceto plano
    del m.v.mensaje
    return m, puntos


def _puntas(m, linea):
    g = b3.datos(m.boceto)
    return [np.array(g["puntos"][p], float) for p in g["curvas"][linea]["puntos"]]


def _medio(m, linea):
    a, c = _puntas(m, linea)
    return (a + c) / 2


def _largo(m, linea):
    a, c = _puntas(m, linea)
    return np.linalg.norm(c - a)


def test_clic_en_una_linea_escribir_y_enter_pone_la_cota_y_se_cambia(dos_lineas):
    m, (l1, _l2) = dos_lineas
    _clic(m.lienzo, _pantalla(m, _medio(m, l1)))
    assert m.lienzo.entrada is not None and m.lienzo.entrada.campos[0].text() == "40"
    _escribir(m, "25")
    assert m.lienzo.entrada is None and _largo(m, l1) == pytest.approx(25)
    assert _rotulos(m) == ["25 mm"]
    _clic_en_rotulo(m, 0)
    assert m.lienzo.entrada.campos[0].text() == "25"
    _escribir(m, "3 cm")
    assert _largo(m, l1) == pytest.approx(30) and len(b3.datos(m.boceto)["cotas"]) == 1


@pytest.mark.parametrize("texto", ["0", "-5", "abc"])
def test_un_valor_que_no_vale_se_marca_y_no_toca_nada(dos_lineas, texto):
    m, (l1, _l2) = dos_lineas
    avisos = []
    m.lienzo.mensaje.connect(avisos.append)
    _clic(m.lienzo, _pantalla(m, _medio(m, l1)))
    _escribir(m, texto)
    assert m.lienzo.entrada is not None and m.lienzo.entrada.campos[0].styleSheet()
    assert avisos[-1].startswith("⚠ ")                                    # UX-9: con ícono
    assert not b3.datos(m.boceto)["cotas"] and _largo(m, l1) == pytest.approx(40)


def test_dos_puntos_dan_la_distancia_y_dos_lineas_el_angulo(dos_lineas):
    m, (l1, l2) = dos_lineas
    _clic(m.lienzo, _pantalla(m, _puntas(m, l1)[1]))
    assert m.lienzo.entrada is None
    _clic(m.lienzo, _pantalla(m, _puntas(m, l2)[0]))
    _escribir(m, "50")
    assert np.linalg.norm(_puntas(m, l1)[1] - _puntas(m, l2)[0]) == pytest.approx(50)

    _clic(m.lienzo, _pantalla(m, _medio(m, l1)))
    _clic(m.lienzo, _pantalla(m, _medio(m, l2)))
    _escribir(m, "90")
    (a, c), (d, e) = _puntas(m, l1), _puntas(m, l2)
    assert (c - a) @ (e - d) == pytest.approx(0, abs=1e-4)
    assert _rotulos(m)[1] == "90°"


def test_elegir_la_cota_y_supr_la_borra_y_doble_clic_la_edita(dos_lineas):
    m, (l1, _l2) = dos_lineas
    _clic(m.lienzo, _pantalla(m, _medio(m, l1)))
    _escribir(m, "25")
    m.herramienta("seleccionar")
    QApplication.processEvents()
    _clic_en_rotulo(m, 0, QEvent.MouseButtonDblClick)
    assert m.lienzo.entrada is not None
    QTest.keyClick(m.lienzo.entrada.campos[0], Qt.Key_Escape)
    _clic_en_rotulo(m, 0)
    QTest.keyClick(m.lienzo, Qt.Key_Delete)
    assert not b3.datos(m.boceto)["cotas"] and _rotulos(m) == [] and _largo(m, l1) == pytest.approx(25)
    m.lienzo.deshacer()
    assert len(b3.datos(m.boceto)["cotas"]) == 1


def test_en_pulgadas_enter_sin_tocar_no_cambia_el_largo_y_lo_tecleado_son_pulgadas(dos_lineas):
    m, (l1, _l2) = dos_lineas
    formato.configurar_unidades("in")
    try:
        _clic(m.lienzo, _pantalla(m, _medio(m, l1)))
        QTest.keyClick(m.lienzo.entrada.campos[0], Qt.Key_Return)
        assert m.lienzo.entrada is None and _largo(m, l1) == pytest.approx(40, abs=0.01)
        _clic_en_rotulo(m, 0)
        _escribir(m, "2")
        assert _largo(m, l1) == pytest.approx(50.8)
    finally:
        formato.configurar_unidades("mm")


def test_un_angulo_escrito_con_unidad_no_rompe_la_cota_siguiente(dos_lineas):
    m, (l1, l2) = dos_lineas
    _clic(m.lienzo, _pantalla(m, _medio(m, l1)))
    _clic(m.lienzo, _pantalla(m, _medio(m, l2)))
    _escribir(m, "90 deg")
    assert m.lienzo.entrada is None and _rotulos(m) == ["90°"]
    _clic(m.lienzo, _pantalla(m, _medio(m, l1)))
    _escribir(m, "25")
    assert m.lienzo.entrada is None and _largo(m, l1) == pytest.approx(25)


def test_un_agente_cambia_el_valor_de_una_cota_3d():
    s = api.Sesion()

    def llamar(nombre, **a):
        return api.llamar(s, nombre, a)
    llamar("create_sketch", name="R", plane="XY")
    linea = llamar("draw_line_3d", start=[0, 0, 0], end=[40, 0, 0])["result"]["entity"]
    cota = llamar("add_dimension_3d", entities=[linea], value=40)["result"]["dimension"]
    r = llamar("edit_dimension", dimension=cota, value="25 mm")
    assert r["ok"], r
    datos = llamar("get_sketch", sketch="R")["result"]
    a, c = ((p["x"], p["y"], p["z"]) for p in datos["points_3d"])
    assert math.dist(a, c) == pytest.approx(25)
    assert llamar("edit_dimension", dimension=cota, value=0)["error_kind"] == "INVALID_DIMENSION"
    assert llamar("edit_dimension", dimension=cota, offset=5)["error_kind"] == "INVALID_ARGUMENTS"
