"""BOC-85: la elipse se arrastra con el mouse: la curva cambia el eje menor (o el mayor, agarrada por las puntas) y el
centro la lleva entera, con y sin sus ejes de construcción."""
import math

import pytest
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication

from omnicad import api
from omnicad.nucleo import geometria as g
from omnicad.restricciones.boceto import Boceto
from omnicad.timeline.parametros import TablaParametros
from omnicad.ui.editor_boceto import Lienzo


def _lienzo(ejes=True, arco=False, cota=False):
    QApplication.instance() or QApplication([])
    b = Boceto()
    e = b.agregar_elipse((0, 0), (20, 0), 8, ejes=ejes)
    if arco:
        b.agregar_linea((0, -30), (0, 30))
        e = b.recortar(e, (-20, 0)) and e          # queda la mitad derecha
    if cota:
        menor = [k for k, c in b.curvas.items() if c.tipo == "linea"][1]       # el eje menor de construcción
        b.agregar_cota("distancia", [menor], "16 mm")
    lz = Lienzo(b, TablaParametros().evaluar, plano=g.Plano("XY"))
    lz.resize(800, 600)
    lz.resolver()
    return lz, lz.b, e


def _arrastrar(lz, desde, hasta, pasos=6):
    """Botón izquierdo sobre `desde` (mm), moverlo hasta `hasta` y soltar: los eventos que manda Qt."""
    def evento(tipo, p, boton, botones):
        pos = QPointF(lz.a_px(*p))
        QApplication.sendEvent(lz, QMouseEvent(tipo, pos, lz.mapToGlobal(pos), boton, botones, Qt.NoModifier))

    evento(QEvent.MouseButtonPress, desde, Qt.LeftButton, Qt.LeftButton)
    for i in range(1, pasos + 1):
        p = tuple(a + (z - a) * i / pasos for a, z in zip(desde, hasta, strict=True))
        evento(QEvent.MouseMove, p, Qt.NoButton, Qt.LeftButton)
    evento(QEvent.MouseButtonRelease, hasta, Qt.LeftButton, Qt.NoButton)


def _medidas(b, e):
    c = b.curvas[e]
    centro, mayor = b.coords(c.centro), b.coords(c.mayor)
    return centro, math.dist(centro, mayor), c.radio_menor


def _en(t, a=20.0, b=8.0):
    return a * math.cos(t), b * math.sin(t)


@pytest.mark.parametrize("ejes", [True, False])
def test_arrastrar_la_curva_cambia_el_eje_menor(ejes):
    lz, b, e = _lienzo(ejes)
    desde = _en(math.radians(60))
    _arrastrar(lz, desde, (desde[0], desde[1] * 1.5))
    centro, a, menor = _medidas(lz.b, e)
    assert menor == pytest.approx(12, abs=0.3) and a == pytest.approx(20, abs=0.1)
    assert centro == pytest.approx((0, 0), abs=0.1)
    assert len(lz.historial) == 1                       # un solo Ctrl+Z


@pytest.mark.parametrize("ejes", [True, False])
def test_agarrada_por_la_punta_cambia_el_eje_mayor(ejes):
    lz, b, e = _lienzo(ejes)
    desde = _en(math.radians(22))       # lejos del punto del eje, que se arrastra aparte
    _arrastrar(lz, desde, (desde[0] * 1.5, desde[1]))
    centro, a, menor = _medidas(lz.b, e)
    assert a == pytest.approx(30, abs=0.5) and menor == pytest.approx(8, abs=0.1)
    assert centro == pytest.approx((0, 0), abs=0.1)


@pytest.mark.parametrize("ejes", [True, False])
def test_arrastrar_el_centro_lleva_la_elipse_entera(ejes):
    lz, b, e = _lienzo(ejes)
    _arrastrar(lz, (0, 0), (10, 5))                     # un cruce de la grilla: el punto se engancha a ella
    centro, a, menor = _medidas(lz.b, e)
    assert centro == pytest.approx((10, 5), abs=0.3)
    assert a == pytest.approx(20, abs=0.1) and menor == pytest.approx(8, abs=0.1)


def test_un_arco_de_elipse_tambien_se_arrastra():
    lz, b, e = _lienzo(ejes=False, arco=True)
    assert lz.b.curvas[e].tipo == "arco_elipse"
    desde = _en(math.radians(50))
    _arrastrar(lz, desde, (desde[0], desde[1] * 1.5))
    assert lz.b.curvas[e].radio_menor == pytest.approx(12, abs=0.4) and lz.resultado.ok


def test_con_cota_del_radio_la_curva_no_cambia_de_eje_menor():
    lz, b, e = _lienzo(cota=True)
    desde = _en(math.radians(60))
    _arrastrar(lz, desde, (desde[0] + 5, desde[1]))
    centro, a, menor = _medidas(lz.b, e)
    assert menor == pytest.approx(8, abs=1e-6) and a == pytest.approx(20, abs=0.1)
    assert centro == pytest.approx((5, 0), abs=0.3)     # se movió entera


def test_por_la_api_el_radio_menor_y_mover_la_elipse_por_su_centro():
    s = api.Sesion()

    def ok(nombre, **a):
        r = api.llamar(s, nombre, a)
        assert r["ok"], r
        return r["result"]

    ok("sketch_from_spec", plane="XY", name="B", entities=[{"type": "ellipse", "center": [0, 0], "major_radius": 20,
                                                            "minor_radius": 8, "angle": 0}])
    b = s.doc.operaciones[-1].boceto
    e = next(k for k, c in b.curvas.items() if c.tipo == "elipse")
    ok("set_circle_radius", sketch="B", curve=e, radius=12)
    centro, a, menor = _medidas(s.doc.estado_final.bocetos[s.doc.operaciones[-1].id].boceto, e)
    assert menor == pytest.approx(12, abs=1e-4) and a == pytest.approx(20, abs=1e-4) and centro == pytest.approx((0, 0), abs=1e-4)
    ok("move_sketch_point", sketch="B", point=s.doc.operaciones[-1].boceto.curvas[e].centro, x=6, y=4)
    centro, a, menor = _medidas(s.doc.operaciones[-1].boceto, e)
    assert centro == pytest.approx((6, 4), abs=1e-4) and a == pytest.approx(20, abs=1e-4) and menor == pytest.approx(12, abs=1e-4)
    ok("delete_sketch_entities", sketch="B",                  # sin sus ejes (como una importada) también va entera
       entities=[k for k, c in s.doc.operaciones[-1].boceto.curvas.items() if c.tipo == "linea"])
    ok("move_sketch_point", sketch="B", point=s.doc.operaciones[-1].boceto.curvas[e].centro, x=-3, y=2)
    centro, a, menor = _medidas(s.doc.operaciones[-1].boceto, e)
    assert centro == pytest.approx((-3, 2), abs=1e-4) and a == pytest.approx(20, abs=1e-4) and menor == pytest.approx(12, abs=1e-4)


def test_el_eje_mayor_de_un_arco_de_elipse_tambien_se_arrastra():
    lz, b, e = _lienzo(ejes=False, arco=True)
    desde = _en(math.radians(22))
    _arrastrar(lz, desde, (desde[0] * 1.5, desde[1]))
    assert _medidas(lz.b, e)[1] == pytest.approx(30, abs=1) and lz.resultado.ok


def test_por_la_api_con_el_eje_menor_acotado_no_dice_ok_sin_cambiar():
    s = api.Sesion()
    spec = {"type": "ellipse", "center": [0, 0], "major_radius": 20, "minor_radius": 8, "angle": 0}
    assert api.llamar(s, "sketch_from_spec", {"plane": "XY", "name": "B", "entities": [spec]})["ok"]
    b = s.doc.operaciones[-1].boceto
    e = next(k for k, c in b.curvas.items() if c.tipo == "elipse")
    menor = [k for k, c in b.curvas.items() if c.tipo == "linea"][1]
    r = api.llamar(s, "add_dimension", {"sketch": "B", "type": "distance", "entities": [menor], "value": 16})
    assert r["ok"], r
    r = api.llamar(s, "set_circle_radius", {"sketch": "B", "curve": e, "radius": 12})
    br = s.doc.estado_final.bocetos[s.doc.operaciones[-1].id]
    radio = br.boceto.curvas[e].radio_menor
    assert not r["ok"] and radio == pytest.approx(8, abs=1e-4), (r, radio)
