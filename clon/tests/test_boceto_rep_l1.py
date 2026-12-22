# -*- coding: utf-8 -*-
"""Reparación de Boceto, paso L1 (el lienzo): escribir medidas (H65, H66, H68, H71, H72, H83, H84, H85) y dibujar y
arrastrar (H80, H86 a H90, H92, H115, H116, H124 y H128).

Todo se prueba como un usuario, con eventos simulados de mouse y teclado sobre el lienzo de la ventana."""

import math

import pytest

import test_boceto_rep_pantalla as rep
from omnicad import api
from omnicad.restricciones.boceto import Boceto

app_qt, ventana_del_modulo, ventana = rep.app_qt, rep.ventana_del_modulo, rep.ventana      # las mismas fixtures
_boceto, _clic, _tecla, _enter = rep._boceto, rep._clic, rep._tecla, rep._enter


def _teclear(lz, texto):
    """Como el usuario: la primera letra va al lienzo (abre la caja) y el resto, a la caja."""
    from PySide6.QtTest import QTest
    if lz.entrada is None:
        QTest.keyClicks(lz, texto[0])
        texto = texto[1:]
    if texto:
        QTest.keyClicks(lz.entrada.campos[0], texto)


def _tab(lz):
    from PySide6.QtCore import Qt
    _tecla(lz.entrada.campos[0], Qt.Key_Tab)


def _mensajes(lz):
    dichos = []
    lz.mensaje.connect(dichos.append)
    lz.aviso.connect(dichos.append)
    return dichos


def _rojas(lz):
    return [i for i, c in enumerate(lz.entrada.campos) if c.styleSheet()]


def _cotas(lz, tipo):
    return [c for c in lz.b.cotas.values() if c.tipo == tipo]


def _curvas(lz, tipo):
    return [c for c in lz.b.curvas.values() if c.tipo == tipo]


# ------------------------------------------------------------ H65 y H66: la caja que está mal se pone roja
@pytest.mark.parametrize("herramienta,caja,texto", [
    ("chaflan", 0, "0"), ("chaflan", 0, "-5"), ("chaflan", 0, "1e9"), ("chaflan_dos_dist", 1, "0"),
    ("chaflan_dos_dist", 1, "-5"), ("chaflan_dist_angulo", 0, "-5"), ("chaflan_dist_angulo", 1, "0"),
    ("chaflan_dist_angulo", 1, "-5"), ("chaflan_dist_angulo", 1, "100"), ("empalme", 0, "0.00001"),
    ("empalme", 0, "1000")])
def test_h65_un_valor_rechazado_pone_roja_su_caja(ventana, herramienta, caja, texto):
    lz = _boceto(ventana, herramienta, rep._rectangulo)
    dichos = _mensajes(lz)
    _clic(lz, -30, -20)
    rep._escribir(lz, texto, caja)
    from PySide6.QtCore import Qt
    _tecla(lz.entrada.campos[caja], Qt.Key_Return)
    assert lz.entrada is not None and _rojas(lz) == [caja] and dichos


@pytest.mark.parametrize("herramienta", ["chaflan", "chaflan_dos_dist", "chaflan_dist_angulo"])
def test_h65_el_aviso_nombra_al_chaflan(ventana, herramienta):
    lz = _boceto(ventana, herramienta, rep._rectangulo)
    dichos = _mensajes(lz)
    _clic(lz, -30, -20)
    rep._escribir(lz, "0")
    _enter(lz)
    assert "La distancia del chaflán debe ser positiva." in dichos, dichos


@pytest.mark.parametrize("caja,texto", [(0, "abc"), (1, "abc"), (1, "1e9")])
def test_h66_la_espiral_pinta_la_caja_equivocada_de_verdad(ventana, caja, texto):
    lz = _boceto(ventana, "espiral")
    _clic(lz, 0, 0)
    _clic(lz, 10, 0)
    rep._escribir(lz, texto, caja)
    from PySide6.QtCore import Qt
    _tecla(lz.entrada.campos[caja], Qt.Key_Return)
    assert lz.entrada is not None and _rojas(lz) == [caja] and not lz.b.curvas


# ------------------------------------------------------------ H68: Enter con la caja vacía no crea
@pytest.mark.parametrize("herramienta", ["circulo", "rectangulo", "linea", "poligono_inscrito"])
def test_h68_enter_con_la_caja_vacia_no_crea_con_el_valor_del_mouse(ventana, herramienta):
    from PySide6.QtCore import Qt
    lz = _boceto(ventana, herramienta)
    dichos = _mensajes(lz)
    _clic(lz, 0, 0)
    lz.cursor = (12, 7)
    _teclear(lz, "5")
    _tecla(lz.entrada.campos[0], Qt.Key_Backspace)
    _enter(lz)
    assert not lz.b.curvas and lz.entrada is not None and _rojas(lz) == [0] and "Expresión vacía." in dichos


def test_h68_sin_abrir_ninguna_caja_nada_cambia(ventana):
    """Enter sin caja abierta ni valor escrito sigue soltando la figura (como antes); el clic crea con el ratón."""
    from PySide6.QtCore import Qt
    lz = _boceto(ventana, "circulo")
    _clic(lz, 0, 0)
    _tecla(lz, Qt.Key_Return)
    assert not lz.b.curvas and not lz.clics
    _clic(lz, 0, 0)
    _clic(lz, 12, 0)
    (c,) = _curvas(lz, "circulo")
    assert lz.b.radio(c.id) == pytest.approx(12, abs=0.3)


# ------------------------------------------------------------ H71: la ranura total conserva el largo total
def _largo_total(lz):
    eje = next(c for c in _curvas(lz, "linea") if c.construccion)
    (tapa,) = _cotas(lz, "diametro")
    return math.dist(lz.b.coords(eje.p1), lz.b.coords(eje.p2)) + lz.b.medir(tapa), tapa


@pytest.mark.parametrize("ancho", ["8", ""])
def test_h71_al_cambiar_el_ancho_el_largo_total_queda(ventana, ancho):
    lz = _boceto(ventana, "ranura_total")
    _clic(lz, -20, 0)
    lz.cursor = (20, 0)
    _teclear(lz, "1 in")
    _enter(lz)
    if ancho:
        lz.cursor = (0, 4)
        _teclear(lz, ancho)
        _enter(lz)
    else:
        _clic(lz, 0, 4)
    total, tapa = _largo_total(lz)
    assert total == pytest.approx(25.4, abs=1e-6)
    lz.editar_cota(tapa.id, rep._px(lz, 0, 4).toPointF())
    rep._escribir(lz, "5")
    _enter(lz)
    total, tapa = _largo_total(lz)
    assert lz.b.medir(tapa) == pytest.approx(5.0, abs=1e-6) and total == pytest.approx(25.4, abs=1e-6)


def _ranura_total_escrita(v):
    lz = _boceto(v, "ranura_total")
    _clic(lz, -20, 0)
    lz.cursor = (20, 0)
    _teclear(lz, "40")
    _enter(lz)
    lz.cursor = (0, 6)
    _teclear(lz, "10")
    _enter(lz)
    lz.set_herramienta("seleccionar")
    lz.encuadrar()
    lz.grab()
    (ancho,), (largo,) = _cotas(lz, "diametro"), _cotas(lz, "distancia")
    return lz, ancho, largo


def test_h71_el_doble_clic_muestra_la_cuenta(ventana):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    lz, ancho, largo = _ranura_total_escrita(ventana)
    QTest.mouseDClick(lz, Qt.LeftButton, Qt.NoModifier, lz._zonas_cotas[largo.id].center().toPoint())
    assert lz.entrada.campos[0].text() == f"(40) - {ancho.nombre}"
    _enter(lz)
    assert lz.b.medir(lz.b.cotas[largo.id]) == pytest.approx(30, abs=1e-6) and lz.resultado.ok


@pytest.mark.parametrize("como", ["menu de la cota", "suprimir la tapa"])
def test_h71_borrar_el_ancho_no_deja_rota_la_del_largo(ventana, como):
    from PySide6.QtCore import Qt
    lz, ancho, largo = _ranura_total_escrita(ventana)
    if como == "menu de la cota":
        next(a for a in lz._menu_cota(ancho.id).actions() if a.text() == "Borrar").trigger()
    else:
        lz.seleccion = list(ancho.entidades)
        _tecla(lz, Qt.Key_Delete)
    assert ancho.id not in lz.b.cotas
    if largo.id in lz.b.cotas:
        assert float(lz.b.cotas[largo.id].expresion) == pytest.approx(30, abs=1e-6)
    lz.valores_cotas()                                       # ninguna expresión cita una cota que ya no está
    assert lz.resultado.ok


def test_h71_terminar_y_volver_a_abrir_conserva_la_cuenta(ventana):
    _lz, ancho, largo = _ranura_total_escrita(ventana)
    assert ventana.modo_boceto.terminar()
    op = ventana.doc.operaciones[-1]
    ventana.editar_operacion(op.id)
    lz = ventana.modo_boceto.lienzo
    (despues,) = _cotas(lz, "distancia")
    assert despues.expresion == f"(40) - {ancho.nombre}" and lz.resultado.ok
    assert lz.b.medir(despues) == pytest.approx(30, abs=1e-6)


def test_h71_en_pulgadas_el_largo_total_queda(ventana):
    ventana.doc.fijar_unidades(longitud="in")
    try:
        lz = _boceto(ventana, "ranura_total")
        _clic(lz, -20, 0)
        lz.cursor = (20, 0)
        _teclear(lz, "1")
        _enter(lz)
        _clic(lz, 0, 4)
        total, _tapa = _largo_total(lz)
        assert total == pytest.approx(25.4, abs=1e-6) and lz.resultado.ok
    finally:
        ventana.doc.fijar_unidades(longitud="mm")


# ------------------------------------------------------------ H72: una elipse muy chica no «choca»
def test_h72_una_elipse_muy_chica_no_dice_que_choca(ventana):
    lz = _boceto(ventana, "elipse")
    dichos = _mensajes(lz)
    _clic(lz, 0, 0)
    _clic(lz, 10, 0)
    lz.cursor = (0, 4)
    _teclear(lz, "0.0001")
    _enter(lz)
    assert not any("Choca" in m or "conflicto" in m for m in dichos), dichos
    assert _curvas(lz, "elipse") or any("chica" in m for m in dichos), dichos


# ------------------------------------------------------------ H83: la previa de la cónica acepta una expresión
@pytest.mark.parametrize("escrito,rho", [("1/2", 0.5), ("0,25", 0.25), ("1 / 4", 0.25)])
def test_h83_la_previa_de_la_conica_no_desaparece(ventana, monkeypatch, escrito, rho):
    lz = _boceto(ventana, "conica")
    for p in ((-20, 0), (20, 0), (0, 15)):
        _clic(lz, *p)
    rep._escribir(lz, escrito)
    pedidos = []
    original = Boceto.agregar_conica
    monkeypatch.setattr(Boceto, "agregar_conica", lambda b, *a, **k: (pedidos.append(a[3]), original(b, *a, **k))[1])
    lz.grab()
    assert pedidos and pedidos[-1] == pytest.approx(rho, abs=1e-9)


# ------------------------------------------------------------ H84: un radio menor que media cuerda no se acepta
def test_h84_radio_menor_que_media_cuerda_se_rechaza(ventana):
    lz = _boceto(ventana, "arco")
    dichos = _mensajes(lz)
    _clic(lz, -10, 0)
    _clic(lz, 10, 0)
    lz.cursor = (0, 3)
    _teclear(lz, "5")
    _enter(lz)
    (_, (x1, y1)), (_, (x2, y2)) = lz.clics                    # los clics caen en píxeles: la cuerda real, no 20 justos
    media = math.hypot(x2 - x1, y2 - y1) / 2
    assert not lz.b.curvas and _rojas(lz) == [0] and any("radio mínimo" in m for m in dichos), dichos
    rep._escribir(lz, "12")
    _enter(lz)
    (arco,) = _curvas(lz, "arco")
    assert lz.b.radio(arco.id) == pytest.approx(12, abs=1e-6) and media < 12
    assert sorted(lz.b.coords(p)[0] for p in (arco.inicio, arco.fin)) == pytest.approx(sorted([x1, x2]), abs=1e-6)


def test_h84_en_pulgadas_se_puede_escribir_el_minimo_que_dice(ventana):
    ventana.doc.fijar_unidades(longitud="in")
    try:
        lz = _boceto(ventana, "arco")
        dichos = _mensajes(lz)
        _clic(lz, -10, 0)
        _clic(lz, 10, 0)
        lz.cursor = (0, 3)
        _teclear(lz, "0.1")
        _enter(lz)
        dicho = next(m for m in dichos if "radio mínimo" in m)
        rep._escribir(lz, dicho.split("es ")[1].split(" in")[0])
        _enter(lz)
        assert len(_curvas(lz, "arco")) == 1, dichos
    finally:
        ventana.doc.fijar_unidades(longitud="mm")


# ------------------------------------------------------------ H85: el ángulo escrito queda como cota
def _angulos_con_x(lz):
    return [(c, lz.b.medir(c)) for c in _cotas(lz, "angulo") if Boceto.EJE_X in c.entidades]


def _direccion_grados(lz, linea):
    (x1, y1), (x2, y2) = lz.b.coords(linea.p1), lz.b.coords(linea.p2)
    return math.degrees(math.atan2(y2 - y1, x2 - x1)) % 180


@pytest.mark.parametrize("herramienta,largo,despues", [
    ("linea_medio", "20", []), ("elipse", "12", ["ancho:4"]), ("poligono_arista", "15", ["clic"]),
    ("ranura_centro", "20", ["ancho:6"]), ("ranura_total", "30", ["ancho:6"]), ("ranura_punto", "12", ["ancho:6"]),
    ("estrella", "15", [])])
@pytest.mark.parametrize("angulo", ["30", "210"])
def test_h85_el_angulo_escrito_queda_como_cota(ventana, herramienta, largo, despues, angulo):
    lz = _boceto(ventana, herramienta)
    dichos = _mensajes(lz)
    _clic(lz, 1, 2)
    lz.cursor = (11, 5) if angulo == "30" else (-9, -3)
    _teclear(lz, largo)
    _tab(lz)
    _teclear(lz, angulo)
    _enter(lz)
    for paso in despues:
        if paso == "clic":
            _clic(lz, 1, 30)
        else:
            lz.cursor = (-4, 12)
            _teclear(lz, paso.split(":")[1])
            _enter(lz)
    assert lz.b.curvas, dichos
    ((cota, medida),) = _angulos_con_x(lz)
    linea = lz.b.curvas[next(e for e in cota.entidades if e != Boceto.EJE_X)]
    assert _direccion_grados(lz, linea) == pytest.approx(30, abs=1e-6), dichos
    assert min(medida, 180 - medida) == pytest.approx(30, abs=1e-6)
    assert lz.resultado.ok


@pytest.mark.parametrize("vuelta_a_elegir", [False, True])
@pytest.mark.parametrize("puntas", [7, 4])
def test_h85_cambiar_las_puntas_conserva_el_angulo_editado(ventana, puntas, vuelta_a_elegir):
    lz = _boceto(ventana, "estrella")
    _clic(lz, 1, 2)
    lz.cursor = (11, 5)
    _teclear(lz, "15")
    _tab(lz)
    _teclear(lz, "30")
    _enter(lz)
    ((cota, _m),) = _angulos_con_x(lz)
    lz.editar_cota(cota.id, rep._px(lz, 8, 8).toPointF())
    rep._escribir(lz, "50")
    _enter(lz)
    if vuelta_a_elegir:                                                  # BOC-84: una estrella vieja elegida
        lz.set_herramienta("seleccionar")
        lz.seleccion = [next(c.id for c in _curvas(lz, "linea") if not c.construccion)]
        lz.set_herramienta("estrella")
        assert lz._ultima_figura is not None
    lz.opciones["puntas_estrella"] = puntas
    assert lz.rehacer_figura()
    ((cota, medida),) = _angulos_con_x(lz)
    guia = lz.b.curvas[next(e for e in cota.entidades if e != Boceto.EJE_X)]
    vertices = {p for c in _curvas(lz, "linea") if not c.construccion for p in c.puntos()}
    assert medida == pytest.approx(50, abs=1e-6) and lz.resultado.ok
    assert guia.p2 in vertices and len(vertices) == 2 * puntas
    assert _direccion_grados(lz, guia) == pytest.approx(50, abs=1e-6)


@pytest.mark.parametrize("herramienta,largo,despues", [
    ("linea", "20", []), ("linea_medio", "20", []), ("elipse", "12", ["ancho:4"]), ("estrella", "15", []),
    ("ranura_punto", "12", ["ancho:6"])])          # la ranura total no deja ningún punto en el primer clic
def test_h85_la_cota_de_angulo_no_le_saca_el_anclaje_al_origen(ventana, herramienta, largo, despues):
    lz = _boceto(ventana, herramienta)
    _clic(lz, 0, 0)
    lz.cursor = (10, 3)
    _teclear(lz, largo)
    _tab(lz)
    _teclear(lz, "30")
    _enter(lz)
    for paso in despues:
        lz.cursor = (-4, 12)
        _teclear(lz, paso.split(":")[1])
        _enter(lz)
    (fijo,) = [r for r in lz.b.restricciones.values() if r.tipo == "fijo"]
    assert fijo.entidades[0] != Boceto.ORIGEN and lz.b.coords(fijo.entidades[0]) == pytest.approx((0, 0), abs=1e-9)
    assert _angulos_con_x(lz) and lz.resultado.ok


# ------------------------------------------------------------ H80: la ayuda del Texto dice cómo se acepta
def test_h80_la_ayuda_del_texto_dice_ctrl_enter():
    from omnicad.ui.editor_boceto_comun import HERRAMIENTAS
    ayuda = HERRAMIENTAS["texto"][1]
    assert "Ctrl+Enter" in ayuda and ", Enter acepta" not in ayuda


# ------------------------------------------------------------ H86: Esc corta el arrastre del marco y el 3D
def _dos_horizontales(b):
    b.agregar_linea((-20, 10), (20, 10))
    b.agregar_linea((-20, -10), (20, -10))


def test_h86_esc_en_pleno_arrastre_del_marco_no_mueve_nada(ventana):
    from PySide6.QtCore import Qt
    lz = _boceto(ventana, preparar=_dos_horizontales)
    _tecla(lz, Qt.Key_A, Qt.ControlModifier)
    antes = lz.b.a_dict()
    rep._apretar_y_mover(lz, (0, 0), (15, 5))
    assert lz._marco is not None
    _tecla(lz, Qt.Key_Escape)
    assert lz._marco is None
    rep._mover(lz, (25, 8))
    rep._soltar(lz, (25, 8))
    assert lz.b.a_dict() == antes and not lz.historial and lz.seleccion


def test_h86_esc_en_pleno_arrastre_3d_vuelve_a_su_lugar(ventana):
    from PySide6.QtCore import Qt
    m, it = rep._linea_elegida_3d(ventana)
    lz = m.lienzo
    antes = {k: list(v) for k, v in m.boceto.geo3d["puntos"].items()}
    pasos = len(lz.historial)
    a = it.a_pantalla((25, 10, 0)).toPoint()
    b = it.a_pantalla((25, 30, 0)).toPoint()
    from PySide6.QtTest import QTest
    QTest.mousePress(lz, Qt.LeftButton, Qt.NoModifier, a)
    _mover_px(lz, b)
    assert m.boceto.geo3d["puntos"] != antes
    _tecla(lz, Qt.Key_Escape)
    _mover_px(lz, it.a_pantalla((35, 35, 0)).toPoint())
    QTest.mouseRelease(lz, Qt.LeftButton, Qt.NoModifier, b)
    assert {k: list(v) for k, v in m.boceto.geo3d["puntos"].items()} == antes and len(lz.historial) == pasos


def _mover_px(lz, punto):
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QApplication
    p = QPointF(punto)
    QApplication.sendEvent(lz, QMouseEvent(QEvent.MouseMove, p, p, Qt.NoButton, Qt.LeftButton, Qt.NoModifier))


# ------------------------------------------------------------ H87: un movimiento devuelto no deja «rehacer»
def _circulos_en_el_origen(b):
    b.asegurar_referencias([Boceto.ORIGEN, Boceto.EJE_X])     # el eje: el punto del origen queda en su lugar
    for r in (5, 10):
        c = b.agregar_circulo((0, 0), r)
        b.agregar_restriccion("coincidente", [b.curvas[c].centro, Boceto.ORIGEN])


def test_h87_un_movimiento_que_vuelve_no_deja_rehacer(ventana):
    lz = _boceto(ventana, preparar=_circulos_en_el_origen)
    dichos = _mensajes(lz)
    lz.seleccion = [k for k, c in lz.b.curvas.items() if c.tipo == "circulo"]
    lz.update()
    rep._apretar_y_mover(lz, (0, 0), (15, 5))                           # el asa «mover» del marco
    rep._soltar(lz, (15, 5))
    assert any("Atada" in m for m in dichos), dichos
    assert not lz.historial and not lz.pila_rehacer


# ------------------------------------------------------------ H88: lo ya proyectado no frena al resto
def test_h88_una_referencia_ya_proyectada_no_frena_a_las_demas(ventana):
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder
    from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt
    lz = _boceto(ventana)
    eje_y = gp_Ax2(gp_Pnt(0, 0, 0), gp_Dir(0, 1, 0))                   # el eje de giro, dentro del plano del boceto
    chico, grande = (BRepPrimAPI_MakeCylinder(eje_y, r, h).Shape() for r, h in ((5.0, 7.0), (12.0, 20.0)))
    lz.opciones["eje_giro"] = "Y"
    dichos = _mensajes(lz)

    def proyectar(*formas):
        lz.set_herramienta("perfil_giratorio")
        for forma in formas:
            lz._elegir_proyeccion({"ref": None, "forma": forma, "tipo": "cuerpo", "dibujo": []})
        return lz.aceptar_proyeccion()
    assert proyectar(chico), dichos
    unas = len(lz.b.curvas)
    pasos = len(lz.historial)
    assert proyectar(chico, grande), dichos
    assert len(lz.b.curvas) > unas and len(lz.historial) == pasos + 1


# ------------------------------------------------------------ H89: terminar eligiendo el punto no reabre el cuadro
def test_h89_terminar_mientras_se_elige_el_punto_no_reabre_el_cuadro(ventana, monkeypatch):
    from PySide6.QtCore import QTimer
    from omnicad.ui.dialogo_autorestringir import ELEGIR_DATUM, DialogoAutoRestringir
    lz = _boceto(ventana, preparar=_dos_horizontales)
    abiertos = []

    def cuadro(d):
        abiertos.append(lz.isVisible())
        if len(abiertos) == 1:
            QTimer.singleShot(0, ventana.modo_boceto.terminar)
        return ELEGIR_DATUM if len(abiertos) == 1 else 0
    monkeypatch.setattr(DialogoAutoRestringir, "exec", cuadro)
    assert lz.auto_restringir_dialogo() == []
    assert abiertos == [True] and not ventana.modo_boceto.activo


# ------------------------------------------------------------ H90: un arco tangente recto avisa
def test_h90_el_arco_tangente_alineado_avisa(ventana):
    lz = _boceto(ventana, "arco_tangente", lambda b: b.agregar_linea((-20, 0), (0, 0)))
    dichos = _mensajes(lz)
    _clic(lz, 0, 0)
    _clic(lz, 15, 0)
    assert len(lz.b.curvas) == 1 and any("recto" in m for m in dichos), dichos


# ------------------------------------------------------------ H92: Ctrl+Mayús+Z rehace
def test_h92_ctrl_mayus_z_rehace(ventana):
    from PySide6.QtCore import Qt
    lz = rep._dos_lineas(ventana)
    _tecla(lz, Qt.Key_Z, Qt.ControlModifier)
    assert len(lz.b.curvas) == 1
    _tecla(lz, Qt.Key_Z, Qt.ControlModifier | Qt.ShiftModifier)
    assert len(lz.b.curvas) == 2


# ------------------------------------------------------------ H115 y H116: lo que falla se dice
def test_h115_si_los_perfiles_fallan_el_clic_avisa(ventana, monkeypatch):
    from omnicad.nucleo import perfiles

    def romper(*a, **k):
        raise RuntimeError("OCC se rompió")
    lz = _boceto(ventana, preparar=rep._rectangulo)
    monkeypatch.setattr(perfiles, "detectar_boceto", romper)
    dichos = _mensajes(lz)
    _clic(lz, 5, 5)
    assert any("perfil" in m for m in dichos), dichos


def test_h116_una_cota_que_no_se_puede_medir_avisa_una_vez(ventana):
    from PySide6.QtWidgets import QApplication
    lz = _boceto(ventana, preparar=_dos_horizontales)
    dichos = _mensajes(lz)
    linea = next(iter(lz.b.curvas))
    cid = lz.b.agregar_cota("distancia", [linea], "40")
    lz.b.cotas[cid].entidades = [987654]
    for _ in range(3):
        lz.grab()
        QApplication.processEvents()
    assert len([m for m in dichos if "cota" in m.lower()]) == 1, dichos


# ------------------------------------------------------------ H124: un polígono hecho por API se arrastra o lo dice
@pytest.fixture
def poligono_de_api(ventana):
    """Como el usuario: el agente hace el polígono y la persona abre ese boceto desde el timeline."""
    from PySide6.QtTest import QTest

    def abrir(totalmente):
        s = api.Sesion()
        assert api.llamar(s, "create_sketch", {"name": "S", "plane": "XY"})["ok"]
        r = api.llamar(s, "create_polygon", {"sketch": "S", "sides": 6, "radius": 20, "fully_constrained": totalmente})
        assert r["ok"], r
        ventana.set_documento(s.doc)
        ventana.editar_operacion(s.paso("S").id)
        QTest.qWait(50)
        lz = ventana.modo_boceto.lienzo
        lz.encuadrar()
        lz.grab()                       # con los símbolos de restricción dibujados, como en pantalla
        return lz
    return abrir


@pytest.mark.parametrize("totalmente", [False, True])
def test_h124_un_poligono_de_la_api_se_arrastra_o_lo_dice(poligono_de_api, totalmente):
    lz = poligono_de_api(totalmente)
    dichos = _mensajes(lz)
    vertice = next(i for i in lz.b.puntos if math.dist(lz.b.coords(i), (20, 0)) < 1e-6)
    rep._apretar_y_mover(lz, (20, 0), (17, 10))
    rep._mover(lz, (26, 15))
    rep._soltar(lz, (26, 15))
    movido = math.dist(lz.b.coords(vertice), (20, 0)) > 1
    assert movido != totalmente
    assert movido or dichos


def test_h124_el_simbolo_de_la_restriccion_se_sigue_pudiendo_elegir(poligono_de_api):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    lz = poligono_de_api(False)
    ident, rect = next(iter(lz._zonas_glifos.items()))
    QTest.mouseClick(lz, Qt.LeftButton, Qt.NoModifier, rect.center().toPoint())
    assert lz.seleccion == [ident]


# ------------------------------------------------------------ H128: con una cota 3D rota no se arrastra sin solver
def test_h128_con_una_cota_3d_rota_no_se_arrastra_y_lo_dice(ventana):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from omnicad.restricciones import boceto3d as b3
    m, it = rep._linea_elegida_3d(ventana)
    lz = m.lienzo
    g = b3.datos(m.boceto)
    g["cotas"][999] = {"tipo": "distancia", "entidades": list(g["puntos"])[:2], "expresion": "no_existe"}
    antes = {k: list(v) for k, v in g["puntos"].items()}
    pasos = len(lz.historial)
    dichos = _mensajes(lz)
    QTest.mousePress(lz, Qt.LeftButton, Qt.NoModifier, it.a_pantalla((25, 10, 0)).toPoint())
    _mover_px(lz, it.a_pantalla((25, 30, 0)).toPoint())
    QTest.mouseRelease(lz, Qt.LeftButton, Qt.NoModifier, it.a_pantalla((25, 30, 0)).toPoint())
    assert {k: list(v) for k, v in g["puntos"].items()} == antes and len(lz.historial) == pasos
    assert any("cota" in m for m in dichos), dichos
