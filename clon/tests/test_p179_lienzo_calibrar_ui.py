# -*- coding: utf-8 -*-
"""P-179 y P-644 · Calibrar el lienzo en la ventana: un clic pone A, otro pone B, se arrastran, «Línea recta» o Mayús,
la lupa, escribir la medida real y Aceptar (eventos al widget, no al cursor real)."""
import math

import numpy as np
import pytest
from PIL import Image
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QColor, QImage, QKeyEvent, QMouseEvent, QPainter
from PySide6.QtWidgets import QApplication

from omnicad import api
from omnicad.ui import calibrar
from omnicad.ui.comandos import CATALOGO
from test_gizmo_lienzo import llamar
from test_p23_navegador import ventana as ventana  # noqa: F401  (fixture)


@pytest.fixture
def lienzo(tmp_path):
    """40 × 20 mm en XY; la imagen tiene un color por píxel para saber cuál se mira."""
    ruta = tmp_path / "foto.png"
    img = Image.new("RGB", (80, 40))
    img.putdata([(x * 3, y * 6, 90) for y in range(40) for x in range(80)])
    img.save(ruta)
    s = api.Sesion()
    ident = llamar(s, "insert_canvas", path=str(ruta), plane="XY", width=40)["feature"]["id"]
    return s, ident


@pytest.fixture
def panel(lienzo, ventana):  # noqa: F811
    s, ident = lienzo
    ventana.set_documento(s.doc)
    ventana.visor.vista("arriba")
    ventana.editar_operacion(ident)
    p = ventana.panel
    p._calcular_previa()
    yield p
    if ventana.panel is not None:
        ventana.panel.cancelar()


def _marcar_calibrar(p):
    p.widgets["calibrar"].setChecked(True)
    p._calcular_previa()


def _capa(p):
    return p.comando._capa


def _px(p, u, v):
    """Píxel del visor del punto (u, v) del plano XY."""
    q = _capa(p).pantalla((u, v))
    return QPointF(q)


def _evento(p, tipo, pos, boton=Qt.NoButton, botones=Qt.NoButton, mods=Qt.NoModifier):
    QApplication.sendEvent(p.visor, QMouseEvent(tipo, pos, pos, boton, botones, mods))


def _mover(p, u, v, mods=Qt.NoModifier, botones=Qt.NoButton):
    _evento(p, QEvent.MouseMove, _px(p, u, v), botones=botones, mods=mods)


def _clic(p, u, v, mods=Qt.NoModifier):
    q = _px(p, u, v)
    _evento(p, QEvent.MouseButtonPress, q, Qt.LeftButton, Qt.LeftButton, mods)
    _evento(p, QEvent.MouseButtonRelease, q, Qt.LeftButton, mods=mods)
    p._calcular_previa()


def _arrastrar(p, desde, hasta, mods=Qt.NoModifier):
    _evento(p, QEvent.MouseButtonPress, _px(p, *desde), Qt.LeftButton, Qt.LeftButton, mods)
    _mover(p, *hasta, mods=mods, botones=Qt.LeftButton)
    _evento(p, QEvent.MouseButtonRelease, _px(p, *hasta), Qt.LeftButton, mods=mods)
    p._calcular_previa()


def _se_ve(p):
    """La imagen sigue en la vista con la tarjeta abierta (editando, el estado anterior al paso no la tiene)."""
    return [i for i, _d in p.visor.config.lienzos]


def _puntos(p):
    capa = _capa(p)
    return {n: capa.punto(n) for n in "ab" if capa.punto(n) is not None}


def _escribir(p, texto):
    p.widgets["distancia_real"].setText(texto)
    p._calcular_previa()


def _ancho(lienzo):
    s, ident = lienzo
    return s.doc.estado_final.lienzos[ident]["ancho"]


def test_calibrar_arranca_sin_puntos_y_solo_con_sus_campos(panel):  # noqa: F811
    _marcar_calibrar(panel)
    assert _puntos(panel) == {} and not panel.manipuladores.manips
    visibles = [c.clave for c in panel.campos if panel._visible(c)]
    assert visibles == ["paso", "distancia_real", "recta", "otra"]
    assert panel.titulo.text() == "CALIBRAR LIENZO"
    assert panel.widgets["paso"].text() == "1. Hacé clic en el primer punto"
    assert panel.widgets["distancia_real"].text() == ""
    assert not panel.boton_ok.isEnabled() and panel.mensaje.text() == ""
    assert _se_ve(panel)


def test_dos_clics_y_la_medida_real_escalan_la_imagen(panel, lienzo):  # noqa: F811
    _marcar_calibrar(panel)
    _clic(panel, -10, 0)
    assert panel.widgets["paso"].text() == "2. Hacé clic en el segundo punto"
    _clic(panel, 10, 5)
    assert panel.widgets["paso"].text() == "3. Escribí cuánto miden de verdad"
    a, b = _puntos(panel)["a"], _puntos(panel)["b"]
    assert a == pytest.approx((-10, 0), abs=0.2) and b == pytest.approx((10, 5), abs=0.2)
    assert not panel.boton_ok.isEnabled() and "medida real" in panel.mensaje.text() and _se_ve(panel)
    campo = panel.widgets["distancia_real"]
    assert QApplication.focusWidget() in (campo, None)                  # tras B se escribe sin otro clic
    _escribir(panel, "100 mm")
    assert panel.boton_ok.isEnabled()
    assert panel.ultima_op.p["escala"] == panel.valores["escala"]      # la previa no reescala
    QApplication.sendEvent(campo, QKeyEvent(QEvent.KeyPress, Qt.Key_Return, Qt.NoModifier))     # Enter acepta
    esperado = 40 * 100 / math.dist(a, b)
    assert _ancho(lienzo) == pytest.approx(esperado, rel=1e-6)
    s = lienzo[0]
    s.doc.deshacer()
    assert _ancho(lienzo) == pytest.approx(40)
    s.doc.rehacer()
    assert _ancho(lienzo) == pytest.approx(esperado, rel=1e-6)


@pytest.mark.parametrize("destino, fijo", [((10, 3), (1, 0.0)), ((-9, 8), (0, -10.0))])
def test_mayus_al_poner_b_lo_deja_horizontal_o_vertical(panel, destino, fijo):  # noqa: F811
    _marcar_calibrar(panel)
    _clic(panel, -10, 0)
    _clic(panel, *destino, mods=Qt.ShiftModifier)
    a, b = _puntos(panel)["a"], _puntos(panel)["b"]
    assert b[fijo[0]] == pytest.approx(a[fijo[0]], abs=1e-6)
    assert b[1 - fijo[0]] == pytest.approx(destino[1 - fijo[0]], abs=0.2)


def test_casilla_linea_recta_y_mayus_al_arrastrar(panel):  # noqa: F811
    _marcar_calibrar(panel)
    _clic(panel, -10, 0)
    _clic(panel, 10, 3)
    panel.widgets["recta"].setChecked(True)             # con los dos puestos: B se endereza
    a, b = _puntos(panel)["a"], _puntos(panel)["b"]
    assert b == pytest.approx((10, a[1]), abs=0.2) and b[1] == pytest.approx(a[1], abs=1e-6)
    panel.widgets["recta"].setChecked(False)
    _arrastrar(panel, a, (-8, -6))                      # libre
    assert _puntos(panel)["a"] == pytest.approx((-8, -6), abs=0.2)
    _arrastrar(panel, _puntos(panel)["a"], (-12, -2), mods=Qt.ShiftModifier)
    assert _puntos(panel)["a"][1] == pytest.approx(b[1], abs=1e-6)     # el punto movido toma el eje del otro


def test_mayus_apretada_sin_mover_el_mouse_endereza_la_previa(panel):  # noqa: F811
    _marcar_calibrar(panel)
    _clic(panel, -10, 0)
    _mover(panel, 8, 4)
    capa = _capa(panel)
    for tipo, apretada in ((QEvent.KeyPress, True), (QEvent.KeyRelease, False)):
        QApplication.sendEvent(panel.visor, QKeyEvent(tipo, Qt.Key_Shift, Qt.NoModifier))
        assert capa.mayus is apretada


@pytest.mark.parametrize("giro", [15, 90, -30])
def test_con_el_lienzo_girado_la_recta_sigue_los_ejes_de_la_imagen(lienzo, ventana, giro):  # noqa: F811
    s, ident = lienzo
    op = s.doc.operacion(ident)
    s.doc.reemplazar(ident, type(op)(ident, op.nombre, False, **dict(op.p, angulo=f"{giro} deg")))
    ventana.set_documento(s.doc)
    ventana.visor.vista("arriba")
    ventana.editar_operacion(ident)
    p = ventana.panel
    p._calcular_previa()
    _marcar_calibrar(p)
    c, si = math.cos(math.radians(giro)), math.sin(math.radians(giro))
    _clic(p, -10 * c, -10 * si)
    _clic(p, 10 * c - 2 * si, 10 * si + 2 * c, mods=Qt.ShiftModifier)      # 20 a lo ancho de la imagen y 2 para arriba
    a, b = _puntos(p)["a"], _puntos(p)["b"]
    d = np.subtract(b, a)
    assert abs(float(d @ (-si, c))) < 1e-6 and float(d @ (c, si)) == pytest.approx(20, abs=0.2)
    p.cancelar()


def test_casos_raros_avisan_en_un_renglon_y_no_cambian_nada(panel, lienzo):  # noqa: F811
    _marcar_calibrar(panel)
    _clic(panel, 0, 0)
    q = _px(panel, 0, 0)
    _evento(panel, QEvent.MouseButtonDblClick, q, Qt.LeftButton, Qt.LeftButton)     # B en el mismo lugar que A
    _evento(panel, QEvent.MouseButtonRelease, q, Qt.LeftButton)
    _escribir(panel, "10")
    # el segundo clic cae sobre A: lo toma para arrastrarlo y B queda sin poner
    assert list(_puntos(panel)) == ["a"] and not panel.boton_ok.isEnabled()
    panel.set_valores({"bx": panel.valores["ax"], "by": panel.valores["ay"]})
    panel._calcular_previa()
    assert "mismo lugar" in panel.mensaje.text() and not panel.boton_ok.isEnabled()
    panel.set_valores({"bx": "10 mm"})
    for texto in ("", "0", "-5", "hola", "1e12"):
        _escribir(panel, texto)
        assert not panel.boton_ok.isEnabled(), texto
        assert "\n" not in panel.mensaje.text(), texto
        assert _se_ve(panel), texto
        panel.aceptar()
        assert panel.comando._capa is not None and _ancho(lienzo) == pytest.approx(40), texto
    for texto, mm in (("2 cm", 20), ("10 + 15", 25), ("1 in", 25.4), ("1000000 / 40", 25000)):
        _escribir(panel, texto)
        assert panel.boton_ok.isEnabled(), (texto, panel.mensaje.text())
        lado = math.dist(_puntos(panel)["a"], _puntos(panel)["b"])
        assert panel.comando.construir(panel.valores, panel.ctx) is not None
        assert _capa(panel).medida(_puntos(panel)["a"], _puntos(panel)["b"]) == f"{mm:.6g} mm", lado


def test_clic_fuera_de_la_imagen_vale(panel):  # noqa: F811
    _marcar_calibrar(panel)
    _clic(panel, 24, 12)
    assert _puntos(panel)["a"] == pytest.approx((24, 12), abs=0.2)


def test_marcar_de_nuevo_y_salir_del_modo(panel):  # noqa: F811
    _marcar_calibrar(panel)
    _clic(panel, -5, 0)
    _clic(panel, 5, 0)
    _escribir(panel, "20")
    panel.widgets["otra"].click()
    assert _puntos(panel) == {} and panel.widgets["distancia_real"].text() == ""
    capa = _capa(panel)
    panel.set_valor("calibrar", False)
    assert panel.comando._capa is None and capa.isHidden()
    assert panel.titulo.text() == "EDITAR LIENZO" and panel._visible(panel._por_clave["ancho"])


def test_cancelar_o_esc_dejan_todo_como_estaba(panel, lienzo):  # noqa: F811
    s, ident = lienzo
    antes = dict(s.doc.operacion(ident).p)
    _marcar_calibrar(panel)
    _clic(panel, -5, 0)
    _clic(panel, 5, 0)
    _escribir(panel, "300")
    capa = _capa(panel)
    QApplication.sendEvent(panel.widgets["distancia_real"], QKeyEvent(QEvent.KeyPress, Qt.Key_Escape, Qt.NoModifier))
    assert panel.cerrando and capa.isHidden() and s.doc.operacion(ident).p == antes


@pytest.mark.parametrize("voltear, voltear_v", [(False, False), (True, False), (False, True)])
def test_la_lupa_mira_el_pixel_de_abajo_del_puntero(panel, voltear, voltear_v):  # noqa: F811
    panel.set_valor("voltear", voltear)
    panel.set_valor("voltear_v", voltear_v)
    panel._calcular_previa()
    _marcar_calibrar(panel)
    capa = _capa(panel)
    img = capa.imagen()
    x, y = capa.pixel((-10, 5), img)          # a un cuarto de izquierda a derecha y a un cuarto desde arriba
    assert (x, y) == pytest.approx((60 if voltear else 20, 30 if voltear_v else 10), abs=1e-6)
    _mover(panel, -10.25, 5.25)               # el centro de un píxel
    foto = capa.grab()
    q = capa.centro_lupa(capa.pantalla(capa.cursor_uv))
    lienzo_qt = foto.toImage()
    esperado = img.pixelColor(int(capa.pixel(capa.cursor_uv, img)[0]), int(capa.pixel(capa.cursor_uv, img)[1]))
    r = lienzo_qt.devicePixelRatio()
    visto = lienzo_qt.pixelColor(int(q.x() * r), int(q.y() * r))       # el centro de la cruz está libre
    assert (visto.red(), visto.green(), visto.blue()) == pytest.approx(
        (esperado.red(), esperado.green(), esperado.blue()), abs=4)


def test_la_marca_mide_17_px_con_el_centro_libre():
    QApplication.instance() or QApplication([])
    img = QImage(31, 31, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QPainter(img)
    calibrar.marca(p, 15, 15, QColor("#ffb400"))
    p.end()
    fila = [x for x in range(31) if img.pixelColor(x, 15).alpha()]
    columna = [y for y in range(31) if img.pixelColor(15, y).alpha()]
    for eje in (fila, columna):
        assert (min(eje), max(eje)) == (7, 23)                       # 17 px de punta a punta
        assert not set(eje) & set(range(13, 18))                     # 5 px libres en el centro
    assert img.pixelColor(20, 15).red() == 255 and img.pixelColor(20, 14).red() == 0      # línea de 1 px con borde


def test_al_insertar_se_puede_calibrar_y_volver_atras(ventana, tmp_path):  # noqa: F811
    ruta = tmp_path / "foto.png"
    Image.new("RGB", (80, 40), "red").save(ruta)
    ventana.set_documento(api.Sesion().doc)
    ventana.ejecutar_comando(CATALOGO["lienzo"]())
    p = ventana.panel
    assert not p.widgets["calibrar"].isEnabled()             # sin imagen ni plano no hay qué marcar
    p.set_valor("archivo", str(ruta))
    p.set_valor("plano", [{"ref": {"tipo": "plano", "id": "XY"}}])
    assert p.widgets["calibrar"].isEnabled()
    p.widgets["calibrar"].setChecked(True)
    assert p.comando._capa is not None and p._visible(p._por_clave["calibrar"])
    p.widgets["calibrar"].setChecked(False)
    assert p.comando._capa is None
    p.cancelar()
