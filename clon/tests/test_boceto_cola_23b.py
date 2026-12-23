# -*- coding: utf-8 -*-
"""Boceto 23B: cuatro arreglos de pantalla (B-1929, B-1741, P-591 y P-592), probados como un usuario."""

import math

import numpy as np
import pytest
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QMouseEvent

import test_boceto_rep_pantalla as base
from omnicad.restricciones import objetos, resolver
from omnicad.restricciones.boceto_entidades import circunferencia_3_puntos

app_qt, ventana_del_modulo, ventana = base.app_qt, base.ventana_del_modulo, base.ventana      # las mismas fixtures


# ------------------------------------------------------------ B-1929: cotas de un objeto vectorial movido

def _trazos_mm(lz, cid):
    """Las puntas de las rayas de la cota `cid` que están dibujadas, en mm del boceto."""
    lz.grab()
    return np.array([lz.a_mm(q) for raya in lz._trazos_cotas[cid] for q in raya])


def _cotas_en_objeto(v):
    """Un rectángulo de 20 × 10 y un círculo acotados (distancia, horizontal, radio y ángulo) en un objeto."""
    ids = {}

    def preparar(b):
        lineas = b.agregar_rectangulo((0, 0), (20, 10))
        circulo = b.agregar_circulo((8, 5), 3)
        ids["cotas"] = [b.agregar_cota("distancia", [lineas[0]], "20"),
                        b.agregar_cota("distancia_v", [lineas[1]], "10"),
                        b.agregar_cota("radio", [circulo], "3"),
                        b.agregar_cota("angulo", [lineas[0], lineas[1]], "90")]
        ids["objeto"] = objetos.crear(b, [*lineas, circulo])

    lz = base._boceto(v, preparar=preparar)
    return lz, ids["cotas"], ids["objeto"]


def _mover_objeto(lz, oid, m):
    objetos.transformar(lz.b, [oid], m)
    lz.resultado = resolver(lz.b)


@pytest.mark.parametrize("cambio", [{"dx": 30, "dy": 15}, {"angulo": 90}, {"sx": -1, "dy": 20}],
                         ids=["movido", "girado", "espejado"])
def test_b1929_las_cotas_siguen_al_objeto(ventana, cambio):
    lz, cotas, oid = _cotas_en_objeto(ventana)
    antes = {c: _trazos_mm(lz, c) for c in cotas}
    m = objetos.afin(**cambio)
    _mover_objeto(lz, oid, m)
    for c in cotas:
        esperado = antes[c] @ m[:2, :2].T + m[:2, 2]
        ahora = _trazos_mm(lz, c)
        if c == cotas[2]:                       # el radio sin ubicar tiene una cola fija en píxeles
            esperado, ahora = esperado[:2], ahora[:2]
        assert ahora == pytest.approx(esperado, abs=1e-3), lz.b.cotas[c].tipo


def test_b1929_con_el_objeto_escalado_avisa_y_al_volver_a_escala_1_reaparecen(ventana):
    lz, cotas, oid = _cotas_en_objeto(ventana)
    avisos = []
    lz.mensaje.connect(avisos.append)
    _mover_objeto(lz, oid, objetos.afin(sx=2, sy=2))
    lz.grab()
    lz.grab()
    base._procesar()
    assert not set(cotas) & set(lz._trazos_cotas) and not set(cotas) & set(lz._zonas_cotas)
    assert [a for a in avisos if "escala" in a] == ["Cotas ocultas por la escala: «Restablecer»."]      # una sola vez
    objetos.restablecer(lz.b, [oid])
    lz.grab()
    assert set(cotas) <= set(lz._trazos_cotas)
    lz.mensaje.disconnect(avisos.append)


def test_b1929_arrastrar_la_cota_de_un_objeto_girado_la_lleva_al_cursor(ventana):
    lz, cotas, oid = _cotas_en_objeto(ventana)
    _mover_objeto(lz, oid, objetos.afin(angulo=90))
    lz.grab()
    qa, qb = lz._trazos_cotas[cotas[0]][0]          # la línea de cota (después van las auxiliares)
    agarre = qa + (qb - qa) * 0.25
    destino = agarre + QPointF(40, 0)               # girada 90°, la línea es vertical: se corre en X
    base._raton(lz, QMouseEvent.MouseButtonPress, agarre, Qt.LeftButton)
    base._raton(lz, QMouseEvent.MouseMove, destino, Qt.LeftButton)
    base._raton(lz, QMouseEvent.MouseButtonRelease, destino, Qt.NoButton)
    lz.grab()
    qa, qb = lz._trazos_cotas[cotas[0]][0]
    assert math.isclose(qa.x(), destino.x(), abs_tol=1.5) and math.isclose(qb.x(), destino.x(), abs_tol=1.5)


def test_b1929_punto_y_spline_miden_igual_despues_de_mover():
    from omnicad.restricciones import Boceto

    b = Boceto()
    s = b.agregar_spline([(0, 0), (10, 8), (20, 0)])
    linea = b.agregar_linea((10, 20), (15, 22))
    cid = b.agregar_cota("distancia", [b.curvas[linea].p1, s], "12")
    oid = objetos.crear(b, [s, linea])
    antes, tramo = b.medir(b.cotas[cid]), b.segmento_cota(b.cotas[cid])
    objetos.transformar(b, [oid], objetos.afin(dy=50))
    assert b.medir(b.cotas[cid]) == pytest.approx(antes, abs=1e-6)
    assert np.array(b.segmento_cota(b.cotas[cid])) == pytest.approx(np.array(tramo), abs=1e-6)


# ------------------------------------------------------------ B-1741: el texto de la cota pasado un extremo

def _cota_de_linea(v, fin, **datos):
    ids = {}

    def preparar(b):
        linea = b.agregar_linea((0, 0), fin)
        ids["cota"] = b.agregar_cota("distancia", [linea], "20", datos=datos)

    lz = base._boceto(v, preparar=preparar)
    lz.grab()
    return lz, ids["cota"]


def _sobre_la_linea(lz, cid):
    """Hasta dónde llega lo dibujado sobre la recta de la línea de cota, en fracciones de su largo (0..1 = entre
    flechas), y en qué fracción está el centro del texto."""
    rayas = lz._trazos_cotas[cid]
    qa, qb = rayas[0]
    eje = qb - qa
    largo2 = QPointF.dotProduct(eje, eje)
    fraccion = lambda q: QPointF.dotProduct(q - qa, eje) / largo2
    encima = [q for raya in rayas for q in raya
              if abs((q - qa).x() * eje.y() - (q - qa).y() * eje.x()) < 0.01 * math.sqrt(largo2)]
    fracciones = [fraccion(q) for q in encima]
    return min(fracciones), max(fracciones), fraccion(lz._zonas_cotas[cid].center())


@pytest.mark.parametrize("fin", [(20, 0), (0, 20), (12, 16)], ids=["horizontal", "vertical", "inclinada"])
@pytest.mark.parametrize("texto", [25, -25], ids=["pasado_b", "pasado_a"])
def test_b1741_la_linea_de_cota_llega_hasta_el_texto(ventana, fin, texto):
    lz, cid = _cota_de_linea(ventana, fin, desfase=-8, texto=texto)
    desde, hasta, centro = _sobre_la_linea(lz, cid)
    assert not 0 <= centro <= 1
    assert desde < centro < hasta, (desde, centro, hasta)


def test_b1741_con_el_texto_entre_las_flechas_la_linea_no_cambia(ventana):
    lz, cid = _cota_de_linea(ventana, (20, 0), desfase=-8, texto=5)
    desde, hasta, _centro = _sobre_la_linea(lz, cid)
    assert (desde, hasta) == pytest.approx((0, 1), abs=1e-6) and len(lz._trazos_cotas[cid]) == 3


def test_b1741_arrastrando_el_texto_afuera_la_linea_se_estira_con_el_mouse(ventana):
    lz, cid = _cota_de_linea(ventana, (20, 0))
    agarre = lz._zonas_cotas[cid].center()
    destino = agarre + (lz.a_px(30, 0) - lz.a_px(0, 0))
    base._raton(lz, QMouseEvent.MouseButtonPress, agarre, Qt.LeftButton)
    base._raton(lz, QMouseEvent.MouseMove, destino, Qt.LeftButton)
    base._raton(lz, QMouseEvent.MouseButtonRelease, destino, Qt.NoButton)
    lz.grab()
    desde, hasta, centro = _sobre_la_linea(lz, cid)
    assert centro > 1 and desde < centro < hasta


# ------------------------------------------------------------ P-591: en Boceto 3D, sin el marcador del lienzo 2D

@pytest.mark.parametrize("herramienta", ["linea", "circulo"])
def test_p591_en_3d_no_se_ve_el_marcador_del_lienzo(ventana, herramienta):
    m, _it = base._boceto3d(ventana, herramienta)
    lz = m.lienzo
    lz.cursor = lz.inf_actual = None
    limpio = lz.grab().toImage()
    base._raton(lz, QMouseEvent.MouseMove, QPointF(lz.width() * 0.31, lz.height() * 0.27), Qt.NoButton)
    assert lz.ayuda_3d is None                  # ahí no hay ayuda 3D que dibujar
    assert lz.grab().toImage() == limpio
    m.paleta.checks["boceto3d"].setChecked(False)
    m.herramienta(herramienta)                  # al apagarlo, la herramienta «prestada» por el 3D se suelta
    lz.cursor = lz.inf_actual = None
    limpio = lz.grab().toImage()
    base._raton(lz, QMouseEvent.MouseMove, QPointF(lz.width() * 0.31, lz.height() * 0.27), Qt.NoButton)
    assert lz.grab().toImage() != limpio        # en 2D el marcador sigue


# ------------------------------------------------------------ P-592: con letra al 150 % la herramienta se lee entera

def _hueco_del_texto(combo):
    """Cuánto ancho tiene la lista cerrada para su texto."""
    from PySide6.QtWidgets import QStyle, QStyleOptionComboBox
    opcion = QStyleOptionComboBox()
    combo.initStyleOption(opcion)
    return combo.style().subControlRect(QStyle.CC_ComboBox, opcion, QStyle.SC_ComboBoxEditField, combo).width()


@pytest.mark.parametrize("pct", [100, 125, 150])
def test_p592_la_herramienta_del_boceto_3d_se_lee_entera(ventana, pct):
    antes = ventana.prefs["interfaz/tamano_pct"]
    ventana.prefs["interfaz/tamano_pct"] = pct
    ventana.aplicar_tema()
    try:
        m, _it = base._boceto3d(ventana, "seleccionar")
        m.paleta.plegar_por_ventana(False)
        base._procesar()
        combo = m.paleta.h3d
        assert combo.currentText() == "Seleccionar" and "arrastrar" in combo.toolTip()
        assert combo.fontMetrics().horizontalAdvance(combo.currentText()) <= _hueco_del_texto(combo)
        m.paleta.checks["boceto3d"].setChecked(False)
    finally:
        ventana.prefs["interfaz/tamano_pct"] = antes
        ventana.aplicar_tema()
        base._procesar()


# ------------------------------------------------------------ B-2003: el ancho puede citar la referencia del alto

@pytest.mark.parametrize("como", ["editando", "creando"])
def test_b2003_el_ancho_cita_la_referencia_del_alto_hasta_terminar(ventana, como):
    from PySide6.QtCore import QPointF

    lz = base._boceto(ventana, preparar=base._rectangulo_con_referencia(1))        # d1 = ancho, d3 = alto en referencia
    ids = base._ids(lz)
    ancho, alto = [i for i, c in lz.b.curvas.items() if c.tipo == "linea"][:2]
    if como == "editando":
        base.base._editar(lz, ids["d1"], "d3")
        cota = ids["d1"]
    else:
        del lz.b.cotas[ids["d1"]]
        antes = set(lz.b.cotas)
        lz._abrir_cota("distancia", [ancho], QPointF(500, 200))
        lz.entrada.aceptado.emit(["d3"])
        (cota,) = set(lz.b.cotas) - antes
    assert lz.entrada is None and lz.b.cotas[cota].expresion == "d3" and not lz.b.cotas[cota].referencia
    assert ventana.modo_boceto.terminar() is True
    b = ventana.doc.operaciones[-1].boceto
    largo = {i: math.dist(*(b.coords(p) for p in b.curvas[i].puntos())) for i in (ancho, alto)}
    assert largo[ancho] == pytest.approx(largo[alto], abs=1e-6)


# ------------------------------------------------------------ una cota no sale de un objeto vectorial


def _objeto_y_afuera():
    """Una línea dentro de un objeto y otra suelta: (boceto, línea del objeto, línea suelta)."""
    from omnicad.restricciones import Boceto

    b = Boceto()
    dentro = b.agregar_linea((0, 0.5), (20, 0.5))
    afuera = b.agregar_linea((0, 10), (20, 10))
    objetos.crear(b, [dentro])
    return b, dentro, afuera


def test_cota_no_sale_de_un_objeto_vectorial():
    from omnicad.restricciones import ErrorBoceto

    b, dentro, afuera = _objeto_y_afuera()
    p_dentro, p_afuera = b.curvas[dentro].p1, b.curvas[afuera].p1
    for entidades in ([dentro, afuera], [p_dentro, p_afuera], [b.ORIGEN, p_dentro]):
        b.asegurar_referencias(entidades)
        with pytest.raises(ErrorBoceto, match="salir del objeto") as e:
            b.agregar_cota("distancia", entidades, "10")
        assert len(str(e.value)) <= 45
    assert not b.cotas
    b.agregar_cota("distancia", [dentro], "20")                     # adentro, o afuera, sigue como antes
    b.agregar_cota("distancia", [b.ORIGEN, p_afuera], "10")
    otra = b.agregar_linea((0, 20), (20, 20))
    objetos.crear(b, [otra])
    with pytest.raises(ErrorBoceto, match="salir del objeto"):      # dos objetos: cada uno tiene su matriz
        b.agregar_cota("distancia", [dentro, otra], "20")


def test_cota_vieja_que_sale_de_un_objeto_sigue_abriendo():
    from omnicad.restricciones import Boceto

    b, dentro, afuera = _objeto_y_afuera()
    cid = b.agregar_cota("distancia", [dentro, afuera], "9.5", de_herramienta=True)     # como la guardaba antes
    leido = Boceto.desde_dict(b.a_dict())
    assert resolver(leido).ok and leido.cotas[cid].expresion == "9.5"
    leido._depurar()                                                # modificar geometría no la borra
    assert cid in leido.cotas


@pytest.mark.parametrize("herramienta", ["desfase", "chaflan"])
def test_desfase_y_chaflan_siguen_andando_sobre_un_objeto(herramienta):
    from omnicad.restricciones import Boceto

    b = Boceto()
    a = b.agregar_linea((0, 0.5), (20, 0.5))
    c = b.agregar_linea(b.curvas[a].p2, (20, 15))
    oid = objetos.crear(b, [a, c])
    if herramienta == "chaflan":
        b.chaflan(a, c, 3, angulo=30)
    else:
        b.objetos[oid]["bloqueado"] = True                          # la copia no entra al objeto: queda afuera
        b.desfase(a, 2)
    assert b.cotas and resolver(b).ok


def test_api_no_acota_de_un_objeto_a_algo_de_afuera():
    from omnicad import api
    from omnicad.api.herramientas_boceto import boceto_activo

    s = api.Sesion()
    assert api.llamar(s, "create_sketch", {"plane": "XY"})["ok"]
    for y in (0.5, 10):
        r = api.llamar(s, "draw_line", {"start_x": 0, "start_y": y, "end_x": 20, "end_y": y})
        assert r["ok"], r
    dentro, afuera = [i for i, c in boceto_activo(s, None)[1].boceto.curvas.items() if c.tipo == "linea"]
    assert api.llamar(s, "create_vector_object", {"entities": [dentro]})["ok"]
    r = api.llamar(s, "add_dimension", {"sketch": "op1", "type": "distance", "entities": [dentro, afuera], "value": 20})
    assert not r["ok"] and r["error_kind"] == "INVALID_DIMENSION", r
    assert "salir del objeto" in r["mensaje"]
    assert not boceto_activo(s, None)[1].boceto.cotas


# ------------------------------------------------------------ B-2078: la barra tras cortar la línea con clic derecho


def test_b2078_tras_el_clic_derecho_la_barra_pide_el_primer_punto(ventana):
    from PySide6.QtTest import QTest

    lz = base._boceto(ventana, "linea")
    avisos = []
    lz.mensaje.connect(avisos.append)
    base._clic(lz, 5, 5)
    base._clic(lz, 30, 5)
    assert "siguiente punto" in avisos[-1]
    QTest.mouseClick(lz, Qt.RightButton, Qt.NoModifier, base._px(lz, 30, 20))
    assert lz.herramienta == "linea" and not lz.clics and len(lz.b.curvas) == 1
    assert avisos[-1] == "Línea: clic en el primer punto."


# ------------------------------------------------------------ B-2079: la vista previa del Círculo de 3 puntos


def test_b2079_con_dos_puntos_la_previa_es_el_circulo(ventana, monkeypatch):
    lz = base._boceto(ventana, "circulo_3p")
    base._clic(lz, 10, 10)
    base._clic(lz, 30, 10)
    base._raton(lz, QMouseEvent.MouseMove, QPointF(base._px(lz, 20, 22)), Qt.NoButton)
    polis, original = [], lz._dibujar_polilinea
    monkeypatch.setattr(lz, "_dibujar_polilinea", lambda p, pts: (polis.append(list(pts)), original(p, pts)))
    lz.grab()
    puntos = [q for _, q in lz.clics] + [lz._cursor_efectivo()]
    circ = circunferencia_3_puntos(*puntos)
    redondas = [c for c in polis if len(c) > 30 and all(math.dist(q, circ[:2]) == pytest.approx(circ[2]) for q in c)]
    assert redondas, [len(c) for c in polis]
    assert not [c for c in polis if len(c) == 3]                     # ya no son las dos rectas


# ------------------------------------------------------------ B-2080: «Elegir cara plana o plano» con letra grande


@pytest.mark.parametrize("letra", [100, 150])
def test_b2080_lo_que_pide_la_tarjeta_de_insertar_dxf_se_lee_entero(ventana, tmp_path, monkeypatch, letra):
    from PySide6.QtTest import QTest

    from omnicad.ui.comando import _BotonElidido

    antes = ventana.prefs["interfaz/tamano_pct"]
    ventana.prefs["interfaz/tamano_pct"] = letra
    ventana.aplicar_tema()
    try:
        base._insertar_dxf(ventana, base._dxf_de_prueba(tmp_path), monkeypatch)
        QTest.qWait(100)
        boton = next(b for b in ventana.findChildren(_BotonElidido) if b.isVisible() and b.text().startswith("Elegir"))
        assert " ".join(boton.text().split()) == "Elegir cara plana o plano"
        assert boton.height() >= boton.sizeHint().height()           # los dos renglones entran de alto
    finally:
        ventana.prefs["interfaz/tamano_pct"] = antes
        ventana.aplicar_tema()
