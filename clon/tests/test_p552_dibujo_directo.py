# -*- coding: utf-8 -*-
"""P-552 · F5 de `docs/plan_boceto_caras_curvas.md`: dibujar con el mouse directo sobre la cara curva (cilindro y cono). El lienzo
lleva el dibujo a la cara con el mapa de la hoja y apunta con el rayo del mouse contra la cara; las medidas son las de la hoja.
Eventos simulados al lienzo, nunca el cursor real."""
import math
import os

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPointF, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from omnicad.nucleo import envolver  # noqa: E402
from omnicad.nucleo import geometria as geo  # noqa: E402
import test_p76_f2_interfaz as F2  # noqa: E402

ventana, _costado = F2.ventana, F2._costado          # la ventana con un cilindro R=10 y el costado tocado


def _mapas():
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeCone, BRepPrimAPI_MakeCylinder
    cil = next(c for c in geo.caras(BRepPrimAPI_MakeCylinder(10, 60).Shape()) if geo.plano_de_cara(c) is None)
    cono = next(c for c in geo.caras(BRepPrimAPI_MakeCone(20, 8, 40).Shape()) if geo.plano_de_cara(c) is None)
    return [envolver.hoja_de_cara(cil, envolver.ancla_de_cara(cil, [10, 0, 30])),
            envolver.hoja_de_cara(cono, envolver.ancla_de_cara(cono, [14, 0, 20]))]


@pytest.mark.parametrize("i", [0, 1])
def test_el_rayo_vuelve_al_punto_de_la_hoja_y_ve_la_cara_de_adelante(i):
    mapa = _mapas()[i]
    normal = mapa.plano_hoja().normal                              # hacia afuera de la cara, hacia la cámara
    for xy in ([0, 0], [-6, 3], [7.5, -4], [12, 8]):
        p = mapa.a_cara(xy)
        for torcida in (np.zeros(3), 0.15 * mapa.v, -0.2 * mapa.eje):      # mirando de frente y un poco de costado
            o = p + normal * 80 + torcida * 80
            hoja = mapa.interseccion_rayo(o, p - o)
            assert hoja is not None and np.allclose(hoja, xy, atol=1e-6), (xy, hoja)
    lejos = mapa.a_cara([0, 0]) + normal * 80 + mapa.v * 200      # el rayo pasa de largo: cae en el borde de la silueta, no salta
    hoja = mapa.interseccion_rayo(lejos, -normal)
    assert hoja is not None and abs(hoja[0]) == pytest.approx(math.pi * mapa.radio / 2, rel=0.1 if i == 0 else 0.5) and abs(hoja[1]) < 1.5


def test_el_rayo_por_detras_de_la_pieza_toca_primero_la_cara_que_ve_la_camara():
    mapa = _mapas()[0]
    atras = mapa.a_cara([math.pi * mapa.radio * 0.9, 0])
    o = atras + (atras - mapa.origen - mapa.eje * float((atras - mapa.origen) @ mapa.eje)) * 8     # la cámara del otro lado
    hoja = mapa.interseccion_rayo(o, atras - o)
    assert hoja is not None and abs(hoja[0]) > 0.8 * math.pi * mapa.radio


def test_dibujar_con_el_mouse_sobre_el_cilindro_da_las_medidas_de_la_hoja(ventana):
    v = ventana
    _costado(v)
    mb = v.modo_boceto
    try:
        _dibujar(v, mb)
    finally:
        mb.cancelar()


def _dibujar(v, mb):
    lz = mb.lienzo
    assert lz.mapa is mb._mapa and mb.paleta.checks["sobre_pieza"].isChecked() and not mb.paleta.checks["sobre_pieza"].isHidden()
    lz.ajustar_grilla = False
    # ida y vuelta: el píxel de un punto de la hoja apunta otra vez a ese punto
    for xy in ((0, 0), (-6, 3), (8, -4)):
        px = lz.a_px(*xy)
        assert lz.a_mm(px) == pytest.approx(xy, abs=0.02)
    lz.set_herramienta("circulo")
    centro, borde = lz.a_px(4, 3).toPoint(), lz.a_px(8, 6).toPoint()
    QTest.mouseMove(lz, centro)
    QTest.mouseClick(lz, Qt.LeftButton, Qt.NoModifier, centro)
    QTest.mouseMove(lz, borde)
    QTest.mouseClick(lz, Qt.LeftButton, Qt.NoModifier, borde)
    QTest.qWait(50)
    c = next(iter(lz.b.curvas.values()))
    cx, cy = lz.b.coords(c.centro) if hasattr(c, "centro") else (None, None)
    assert (cx, cy) == pytest.approx((4, 3), abs=0.3) and c.radio == pytest.approx(5, abs=0.4)       # la precisión es la del píxel
    azul = [len(p[1]) for p in v.visor._capas["envuelto"]][0]
    assert azul > 0
    centro2 = lz.a_px(-6, -4).toPoint()                       # un círculo con el radio tecleado: la medida es exacta, no del píxel
    QTest.mouseMove(lz, centro2)
    QTest.mouseClick(lz, Qt.LeftButton, Qt.NoModifier, centro2)
    QTest.keyClick(lz, "6")      # el campo del círculo es el diámetro
    QTest.keyClick(lz.entrada.campos[0], Qt.Key_Return)
    QTest.qWait(50)
    assert list(lz.b.curvas.values())[-1].radio == pytest.approx(3.0, abs=1e-9)


def test_la_casilla_vuelve_a_la_hoja_plana_y_se_ve_igual_que_antes(ventana):
    v = ventana
    _costado(v)
    mb = v.modo_boceto
    lz = mb.lienzo
    mb.paleta.checks["sobre_pieza"].setChecked(False)
    assert lz.mapa is None and v.visor.opciones_boceto["rejilla"] is True
    assert mb.paleta.checks["rejilla"].isEnabled()
    hoja = mb._mapa.plano_hoja()
    assert np.allclose(lz.plano.origen, hoja.origen, atol=1e-6)
    mb.paleta.checks["sobre_pieza"].setChecked(True)
    assert lz.mapa is mb._mapa and v.visor.opciones_boceto["rejilla"] is False
    assert not mb.paleta.checks["rejilla"].isEnabled() and mb.paleta.checks["rejilla"].toolTip()      # UX: en gris, con su motivo
    mb.cancelar()


def test_un_boceto_plano_no_muestra_la_casilla_ni_cambia(ventana):
    v = ventana
    v.crear_boceto()
    v._plano_elegido({"ref": "XY", "plano": geo.Plano("XY"), "marco": None})
    mb = v.modo_boceto
    assert mb.lienzo.mapa is None and not not mb.paleta.checks["sobre_pieza"].isHidden()
    px = mb.lienzo.a_px(5, 5)
    assert mb.lienzo.a_mm(px) == pytest.approx((5, 5), abs=0.02)
    mb.cancelar()


def test_un_trazo_recto_en_pantalla_se_ve_curvo_sobre_la_cara(ventana):
    v = ventana
    _costado(v)
    lz = v.modo_boceto.lienzo
    poli = lz._poli_px(((-12.0, 0.0), (12.0, 0.0)))               # una recta de la hoja
    assert len(poli) > 10                                         # partida en tramos: sobre el cilindro es un arco
    ys = [p.y() for p in poli]
    assert max(ys) - min(ys) < 1.0 and isinstance(poli[0], QPointF)


def test_dibujar_con_el_mouse_sobre_un_cono(tmp_path):
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication

    from omnicad import api
    from omnicad.ui.preferencias import Preferencias
    from omnicad.ui.ventana import VentanaPrincipal
    QApplication.instance() or QApplication([])
    v = VentanaPrincipal(prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.resize(1200, 800)
    v.show()
    v.nuevo()
    s = api.Sesion(v.doc)
    sk = api.llamar(s, "create_sketch", {"plane": "XY"})["result"]["sketch"]["id"]
    api.llamar(s, "draw_circle", {"sketch": sk, "center_x": 0, "center_y": 0, "radius": 20})
    api.llamar(s, "extrude", {"sketch": sk, "profile": 0, "distance": 30, "taper_angle": 15})
    QTest.qWait(300)
    try:
        v.crear_boceto()
        v.visor.encuadrar()
        hit = v.visor.elegir(v.visor.proyectar(np.array([0, -(20 - 15 * math.tan(math.radians(15))), 15.0])))
        assert hit is not None and hit.get("ancla") is not None
        v._plano_elegido(hit)
        QTest.qWait(100)
        mb = v.modo_boceto
        lz = mb.lienzo
        assert mb._mapa.tipo == "cono" and lz.mapa is mb._mapa
        for xy in ((0, 0), (-4, 3), (5, -2)):
            assert lz.a_mm(lz.a_px(*xy)) == pytest.approx(xy, abs=0.02)
        lz.ajustar_grilla = False
        lz.set_herramienta("circulo")
        centro, borde = lz.a_px(3, 2).toPoint(), lz.a_px(6, 6).toPoint()
        QTest.mouseMove(lz, centro)
        QTest.mouseClick(lz, Qt.LeftButton, Qt.NoModifier, centro)
        QTest.mouseMove(lz, borde)
        QTest.mouseClick(lz, Qt.LeftButton, Qt.NoModifier, borde)
        QTest.qWait(50)
        c = next(iter(lz.b.curvas.values()))
        assert c.radio == pytest.approx(5, abs=0.4)
        mb.cancelar()
    finally:
        for p in v._pestanas:
            p.doc.modificado = False
        v.close()
        v.deleteLater()
