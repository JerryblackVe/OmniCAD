# -*- coding: utf-8 -*-
"""Reparación de Boceto, paso L3: H93 con herramientas de varios clics («Aceptar» del menú radial no pierde lo marcado)
y H62 (textos a la vista sin jerga)."""

import math

import pytest

import test_boceto_rep_l1 as l1
import test_boceto_rep_pantalla as rep

app_qt, ventana_del_modulo, ventana = rep.app_qt, rep.ventana_del_modulo, rep.ventana      # las mismas fixtures
_boceto, _clic, _curvas, _mensajes = rep._boceto, rep._clic, l1._curvas, l1._mensajes


def _marcando(v, herramienta, *puntos):
    lz = _boceto(v, herramienta)
    for x, y in puntos:
        _clic(lz, x, y)
    return lz


def _aceptar(v):
    assert v._items_radial()[2].texto == "Aceptar"
    v._gesto_radial(2)                                    # clic derecho, arrastrar a la derecha y soltar


@pytest.mark.parametrize("herramienta", ["spline_ajuste", "spline_control"])
@pytest.mark.parametrize("cuantos", [2, 3, 5])
def test_h93_aceptar_termina_la_spline_con_los_puntos_puestos(ventana, herramienta, cuantos):
    lz = _marcando(ventana, herramienta, *[(0, 0), (20, 15), (40, -5), (60, 10), (80, 0)][:cuantos])
    _aceptar(ventana)
    assert len(_curvas(lz, "spline")) == 1 and lz.herramienta == "seleccionar"


@pytest.mark.parametrize("herramienta, puntos", [
    ("spline_ajuste", [(0, 0)]),
    ("linea", [(0, 0)]),
    ("rectangulo", [(0, 0)]),
    ("arco", [(0, 0), (30, 0)]),
    ("arco_centro", [(0, 0), (30, 0)]),
    ("circulo_3p", [(0, 0), (30, 0)]),
    ("elipse", [(0, 0), (30, 0)]),
    ("ranura_centro", [(0, 0), (30, 0)]),
])
def test_h93_si_faltan_puntos_aceptar_avisa_y_no_borra_nada(ventana, herramienta, puntos):
    lz = _marcando(ventana, herramienta, *puntos)
    dichos = _mensajes(lz)
    marcados, antes = list(lz.clics), lz.b.a_dict()
    _aceptar(ventana)
    assert lz.herramienta == herramienta and lz.clics == marcados and lz.b.a_dict() == antes
    assert any("Faltan puntos" in m for m in dichos)


def test_h93_la_cadena_de_lineas_ya_hecha_se_termina_sin_aviso(ventana):
    lz = _marcando(ventana, "linea", (0, 0), (30, 0), (30, 20))
    _aceptar(ventana)
    assert lz.herramienta == "seleccionar" and len(_curvas(lz, "linea")) == 2


def test_h93_tras_un_arco_tangente_arrastrado_la_cadena_tambien_esta_hecha(ventana):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    lz = _marcando(ventana, "linea", (0, 0), (30, 0))
    QTest.mousePress(lz, Qt.LeftButton, Qt.NoModifier, rep._px(lz, 30, 0))
    rep._mover(lz, (45, 15))
    QTest.mouseRelease(lz, Qt.LeftButton, Qt.NoModifier, QPoint(rep._px(lz, 45, 15)))
    assert len(_curvas(lz, "arco")) == 1 and len(lz.clics) == 1
    _aceptar(ventana)
    assert lz.herramienta == "seleccionar"


def test_h93_si_la_figura_avanza_un_paso_no_tapa_el_mensaje(ventana):
    lz = _marcando(ventana, "arco", (0, 0))
    rep._tecla(lz, "9")                                   # la cuerda: falta el tercer punto
    dichos = _mensajes(lz)
    _aceptar(ventana)
    assert lz.herramienta == "arco" and len(lz.clics) == 2 and dichos and "Faltan puntos" not in dichos[-1]


@pytest.mark.parametrize("con_tab", [False, True])
def test_h93_aceptar_usa_lo_tecleado_en_las_cajas(ventana, con_tab):
    from PySide6.QtCore import Qt
    lz = _marcando(ventana, "rectangulo", (0, 0))
    rep._tecla(lz, "2")
    assert lz.entrada is not None
    rep._tecla(lz.entrada.campos[0], "5")
    if con_tab:                                           # fija el ancho y pasa al alto: ya no hay caja abierta
        rep._tecla(lz.entrada.campos[0], Qt.Key_Tab)
        assert lz._bloqueos
    _aceptar(ventana)
    xs = [p.x for p in lz.b.puntos.values()]
    assert len(_curvas(lz, "linea")) == 4 and lz.herramienta == "seleccionar"
    assert any(abs(abs(x) - 25) < 1e-6 for x in xs)


@pytest.mark.parametrize("herramienta, tipo", [("conica", "conica"), ("espiral", "spline")])
def test_h93_con_la_caja_de_valor_abierta_aceptar_es_enter(ventana, herramienta, tipo):
    puntos = [(0, 0), (40, 0), (20, 25)] if herramienta == "conica" else [(0, 0), (20, 0)]
    lz = _marcando(ventana, herramienta, *puntos)
    assert lz.entrada is not None
    _aceptar(ventana)
    assert len(_curvas(lz, tipo)) == 1 and lz.entrada is None and lz.herramienta == "seleccionar"


def test_h93_una_caja_con_un_valor_invalido_no_se_cierra(ventana):
    lz = _marcando(ventana, "conica", (0, 0), (40, 0), (20, 25))
    lz.entrada.campos[0].setText("abc")
    antes = lz.b.a_dict()
    _aceptar(ventana)
    assert lz.herramienta == "conica" and lz.entrada is not None and lz.b.a_dict() == antes


@pytest.mark.parametrize("cuantos", [1, 3])
def test_h93_aceptar_termina_un_comando_de_plugin_o_deja_su_error(ventana, monkeypatch, cuantos):
    from omnicad import sdk
    from omnicad.ui import boceto_plugins

    def poli(trazo, puntos, valores):
        if len(puntos) < 2:
            raise ValueError("Hacen falta 2 puntos.")
        for a, b in zip(puntos, puntos[1:], strict=False):
            trazo.linea(a, b)
    nombre = "plugin_prueba__poli"
    monkeypatch.setitem(sdk.BOCETOS, nombre, sdk.sdk_boceto.ComandoBoceto(nombre, poli, (), {}, None, "caja", "Prueba"))
    boceto_plugins.sincronizar(ventana.modo_boceto)
    lz = _marcando(ventana, nombre, *[(-30, 0), (0, 20), (30, 0)][:cuantos])
    dichos = _mensajes(lz)
    _aceptar(ventana)
    if cuantos == 3:
        assert len(lz.b.curvas) == 2 and lz.herramienta == "seleccionar"
    else:                                                 # como Enter: el plugin dice qué falta y la herramienta sigue
        assert not lz.b.curvas and lz.herramienta == nombre and any("2 puntos" in m for m in dichos)


# ------------------------------------------------------------ H62: textos a la vista sin jerga
def test_h62_la_lista_de_restringir_automaticamente_no_muestra_codigos():
    from omnicad.restricciones import Boceto, auto_restringir, sugerir_auto_restricciones
    b = Boceto()
    b.agregar_rectangulo((10, 10), (40, 30))
    nombres = [r.nombre for r in sugerir_auto_restricciones(b, resultados=9)]
    textos = [s.descripcion for s in auto_restringir(b)]
    assert "Distancia horizontal: origen y punto 1" in textos
    assert any(t.startswith("Largo: línea ") for t in textos) and not any("_" in t for t in textos)
    assert any(n.startswith("Desde el punto ") for n in nombres) and not any("Datum" in n for n in nombres)


def test_h62_la_medida_que_sobra_lo_dice_sin_jerga(ventana):
    lz = _boceto(ventana, preparar=lambda b: b.agregar_linea((0, 0), (20, 0)))
    linea = _curvas(lz, "linea")[0].id
    lz.b.agregar_cota("distancia", [linea], "20")
    otra = lz.b.agregar_cota("distancia", [linea], "20", referencia=True)
    dichos = _mensajes(lz)
    lz.alternar_referencia(otra)
    assert "La medida sobra: sigue solo informando." in dichos and lz.b.cotas[otra].referencia


def test_h62_terminar_y_restringir_y_el_filtro_de_proyectar():
    from omnicad.api import catalogo_atajos
    from omnicad.ui.modo_boceto import OPCIONES_HERRAMIENTA
    assert "Terminar y restringir" in str(catalogo_atajos.CATALOGO)
    assert OPCIONES_HERRAMIENTA["proyectar"][0][2][0] == ("entidades", "Lo que elijas")


# ------------------------------------------------------------ la cota de la ranura total nace fuera de la figura
@pytest.mark.parametrize("ancho", ["0.5", "10", "30"])
def test_h71_la_cota_del_largo_total_nace_pasando_el_borde(ventana, ancho):
    lz = l1._ranura_total_escrita(ventana, ancho=ancho)
    barra = ventana.area.barra_boceto          # B-2340: el número esquiva lo flotante; acá se mide sin nada encima
    barra.hide()
    barra.solapa.hide()
    lz.grab()
    (largo,) = l1._cotas(lz, "distancia")
    eje, radio = lz.a_px(0, 0).y(), float(ancho) / 2 * lz.px_por_mm()
    (a, b), *_auxiliares = lz._trazos_cotas[largo.id]               # la línea de medida
    assert abs(abs(a.y() - eje) - (radio + 22)) < 1.5 and abs(a.y() - b.y()) < 0.5     # el margen de un rectángulo
    zona = lz._zonas_cotas[largo.id]                                 # el número, entero del otro lado del borde
    assert zona.top() > eje + radio or zona.bottom() < eje - radio


def test_h71_al_cambiar_el_ancho_la_cota_del_largo_se_redibuja_en_el_arrastre(ventana):
    lz = l1._ranura_total_escrita(ventana)
    (ancho,), (largo,) = l1._cotas(lz, "diametro"), l1._cotas(lz, "distancia")
    antes = lz._firma_cota(largo)                       # el caché del arrastre rehace la cota si cambia su firma
    lz.editar_cota(ancho.id, rep._px(lz, 0, 8).toPointF())
    rep._escribir(lz, "20")
    l1._enter(lz)
    lz.grab()
    assert lz._firma_cota(largo) != antes


# ------------------------------------------------------------ Enter con la caja de medida vacía: manda el ratón
def _enter_vacio(lz, x, y):
    """Lleva el ratón a (x, y), abre la caja activa, la vacía y da Enter."""
    from PySide6.QtCore import Qt
    rep._mover(lz, (x, y))
    rep._tecla(lz, "5")
    rep._tecla(lz.entrada.campos[0], Qt.Key_Backspace)
    rep._tecla(lz.entrada.campos[0], Qt.Key_Return)


def _largos(lz):
    lineas = [c for c in _curvas(lz, "linea") if not c.construccion]
    return sorted(round(math.dist(lz.b.coords(c.p1), lz.b.coords(c.p2)), 3) for c in lineas)


def _radios(lz, tipo):
    return sorted(round(lz.b.radio(c.id), 3) for c in _curvas(lz, tipo))


# (herramienta, clics, puntos donde queda el ratón en cada Enter vacío, qué medir, lo que tiene que salir)
FIGURAS = [
    ("circulo", [(0, 0)], [(12, 0)], lambda lz: _radios(lz, "circulo"), [12]),
    ("circulo_2p", [(0, 0)], [(20, 0)], lambda lz: _radios(lz, "circulo"), [10]),
    ("linea", [(0, 0)], [(30, 40)], _largos, [50]),
    ("linea_medio", [(0, 0)], [(15, 20)], _largos, [50]),
    ("rectangulo", [(0, 0)], [(30, 20)], _largos, [20, 20, 30, 30]),
    ("rectangulo_centro", [(0, 0)], [(15, 10)], _largos, [20, 20, 30, 30]),
    ("rectangulo_3p", [(0, 0)], [(30, 0), (30, 20)], _largos, [20, 20, 30, 30]),
    ("poligono_inscrito", [(0, 0)], [(20, 0)], lambda lz: _radios(lz, "circulo"), [20]),
    ("poligono_circunscrito", [(0, 0)], [(20, 0)], lambda lz: _radios(lz, "circulo"), [20]),
    ("poligono_arista", [(0, 0)], [(20, 0)], _largos, [20] * 6),        # después, el clic que elige el lado
    ("arco", [(0, 0)], [(40, 0), (20, 20)], lambda lz: _radios(lz, "arco"), [20]),
    ("arco_centro", [(0, 0)], [(20, 0), (0, 20)], lambda lz: _radios(lz, "arco"), [20]),
    ("elipse", [(0, 0)], [(30, 0), (0, 12)],
     lambda lz: sorted(round(v, 3) for v in next(g for g in lz.b.geometria() if g[0] == "elipse")[3:5]), [12, 30]),
    ("ranura_centro", [(-20, 0)], [(20, 0), (0, 6)], lambda lz: _radios(lz, "arco"), [6, 6]),
    ("ranura_total", [(-20, 0)], [(20, 0), (0, 6)], lambda lz: _radios(lz, "arco"), [6, 6]),
    ("ranura_punto", [(0, 0)], [(20, 0), (0, 6)], lambda lz: _radios(lz, "arco"), [6, 6]),
    ("ranura_arco_3p", [(-20, 0), (20, 0), (0, 20)], [(0, 26)], lambda lz: min(_radios(lz, "arco")), 6),
    ("ranura_arco_centro", [(0, 0), (20, 0), (0, 20)], [(30, 0)], lambda lz: min(_radios(lz, "arco")), 10),
    ("estrella", [(0, 0)], [(20, 0)], lambda lz: (_radios(lz, "circulo")[-1], len(_largos(lz))), (20, 10)),
]


@pytest.mark.parametrize("herramienta, clics, ratones, medir, esperado", FIGURAS, ids=[f[0] for f in FIGURAS])
def test_enter_con_la_caja_vacia_toma_la_medida_del_raton(ventana, herramienta, clics, ratones, medir, esperado):
    lz = _boceto(ventana, herramienta)
    lz.ajustes_inf["inferencias"] = False
    lz.ajustar_grilla = False
    try:
        dichos = _mensajes(lz)
        for x, y in clics:
            _clic(lz, x, y)
        for x, y in ratones:
            _enter_vacio(lz, x, y)
        if herramienta == "poligono_arista":
            _clic(lz, 10, 30)
        assert medir(lz) == pytest.approx(esperado, abs=0.5) and lz.entrada is None      # el ratón cae en píxeles enteros
        assert "Expresión vacía." not in dichos
    finally:
        lz.ajustes_inf["inferencias"] = True


def test_enter_con_puntas_vacio_usa_las_de_la_caja(ventana):
    from PySide6.QtCore import Qt
    lz = _boceto(ventana, "estrella")
    _clic(lz, 0, 0)
    rep._mover(lz, (20, 0))
    rep._tecla(lz, Qt.Key_Tab)                              # radio → ángulo → puntas
    rep._tecla(lz, "7")
    rep._tecla(lz.entrada.campos[0], Qt.Key_Backspace)
    rep._tecla(lz.entrada.campos[0], Qt.Key_Return)
    assert len(_largos(lz)) == 10                           # 5 puntas, las de fábrica


@pytest.mark.parametrize("herramienta", ["circulo", "linea", "rectangulo", "poligono_inscrito", "elipse"])
def test_enter_vacio_con_el_raton_sobre_el_primer_clic_avisa_y_no_crea(ventana, herramienta):
    lz = _boceto(ventana, herramienta)
    _clic(lz, 0, 0)
    dichos = _mensajes(lz)
    _enter_vacio(lz, 0, 0)
    assert not lz.b.curvas and lz.entrada is not None and dichos[-1] == "Alejá el mouse o escribí una medida."


def test_vaciar_una_caja_ya_fijada_con_tab_vuelve_al_raton(ventana):
    from PySide6.QtCore import Qt
    lz = _marcando(ventana, "rectangulo", (0, 0))
    rep._tecla(lz, "2")
    rep._tecla(lz.entrada.campos[0], "5")
    rep._tecla(lz.entrada.campos[0], Qt.Key_Tab)            # ancho 25 fijado
    rep._tecla(lz, Qt.Key_Tab)                              # vuelve al ancho
    _enter_vacio(lz, 40, 30)
    assert _largos(lz) == pytest.approx([30, 30, 40, 40], abs=0.2)
