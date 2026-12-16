# -*- coding: utf-8 -*-
"""Colores del boceto y el lienzo configurables (ui/colores_boceto.py): la tabla única de fábrica, las claves en
Preferencias y en la API, el lienzo que los usa, la página con muestra en vivo y el viaje en el JSON de espacio
de trabajo."""
import os
import re

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from omnicad.ui import colores_boceto as cb  # noqa: E402


@pytest.fixture(scope="module")
def app_qt():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def _de_fabrica():
    yield
    cb.aplicar(cb.DEFECTOS)          # que ninguna prueba deje su color a la siguiente


def _aplicar(**cambios):
    cb.aplicar({**cb.DEFECTOS, **{cb.clave(k): v for k, v in cambios.items()}})


def test_la_tabla_tiene_todos_los_grupos_con_colores_validos():
    assert set(cb.SECCIONES) == {sec for *_x, sec, _q in cb.GRUPOS.values()}
    for grupo, (_t, oscuro, claro, alfa, _sec, _q) in cb.GRUPOS.items():
        assert re.fullmatch(r"#[0-9a-f]{6}", oscuro) and re.fullmatch(r"#[0-9a-f]{6}", claro), grupo
        assert 0 < alfa <= 255, grupo
    # los valores de fábrica son los que el lienzo usaba antes de la tabla
    assert cb.fabrica("cota", oscuro=True) == "#e7ebf0" and cb.fabrica("cota") == "#1f2937"
    assert cb.fabrica("proyectada") == "#aa5ae6" and cb.fabrica("conflicto") == "#e12d2d"
    assert cb.fabrica("fondo_lienzo") == "#fafafc" and cb.fabrica("triada_x") == "#e0302a"
    assert cb.fabrica("fondo_dibujo") == "#a3a3a3" and cb.fabrica("previa_dibujo") == "#1f7fd0"


def test_las_claves_de_fabrica_son_las_mismas_en_la_interfaz_y_en_la_api():
    from omnicad.api.herramientas_preferencias import _OPCIONES
    from omnicad.ui.preferencias import DEFECTOS, Preferencias  # noqa: F401
    assert set(cb.CLAVES) <= set(DEFECTOS) and set(cb.CLAVES) <= set(_OPCIONES)
    for k, v in cb.DEFECTOS.items():
        assert DEFECTOS[k] == v and _OPCIONES[k][0] == v


def test_el_color_elegido_pisa_al_de_fabrica_en_los_dos_fondos_y_conserva_la_transparencia():
    assert cb.hex("libre", oscuro=True) == "#5aa0ff" and cb.hex("libre") == "#195ac8"
    _aplicar(libre="#ff00aa", ventana_relleno="#00a86b")
    assert cb.hex("libre", oscuro=True) == "#ff00aa" and cb.hex("libre") == "#ff00aa"
    assert cb.rgb("libre") == pytest.approx((1.0, 0.0, 170 / 255))
    assert cb.alfa("ventana_relleno") == 70 and cb.propio("ventana_relleno")


def _lienzo(app_qt, b):     # noqa: ARG001 - la app de módulo ya existe
    from omnicad.nucleo import geometria as g
    from omnicad.timeline.parametros import TablaParametros
    from omnicad.ui.editor_boceto import Lienzo
    lz = Lienzo(b, TablaParametros().evaluar, plano=g.Plano("XY"))
    lz.ajustar_grilla = False
    lz.resize(800, 600)
    lz.show()
    return lz


def test_la_curva_y_el_fondo_del_lienzo_usan_la_tabla(app_qt):
    from omnicad.restricciones import Boceto
    b = Boceto()
    lid = b.agregar_linea((0, 0), (60, 40))
    lz = _lienzo(app_qt, b)
    try:
        assert lz._color_curva(b.curvas[lid], frozenset(), frozenset())[0].name() == "#195ac8"   # libre, fondo claro
        assert lz._color_cota().name() == "#1f2937"
        assert lz._color_fondo().name() == "#fafafc"
        _aplicar(libre="#ff00aa", cota="#123456", fondo_lienzo="#101820")
        assert lz._color_curva(b.curvas[lid], frozenset(), frozenset())[0].name() == "#ff00aa"
        assert lz._color_cota().name() == "#123456"
        assert lz._color_fondo().name() == "#101820"
    finally:
        lz.close()
        lz.deleteLater()


def test_la_linea_de_cota_elegida_manda_aunque_este_seleccionada(app_qt):
    from omnicad.restricciones import Boceto
    from omnicad.ui import temas
    from omnicad.ui.editor_boceto_comun import color_lienzo

    b = Boceto()
    linea_id = b.agregar_linea((0, 0), (60, 0))
    cid = b.agregar_cota("distancia", [linea_id], "60")
    lz = _lienzo(app_qt, b)
    c = b.cotas[cid]
    try:
        lz.seleccion = {cid}
        _aplicar(cota_linea="#ff1020")
        elegida = color_lienzo("cota_linea", lz._oscuro())
        assert lz._color_linea_cota(c, set(), elegida).name() == "#ff1020"   # seleccionada: manda lo elegido
        assert lz._color_linea_cota(c, {cid}, elegida).name() == cb.hex("conflicto")   # el conflicto sigue avisando
        _aplicar()      # sin color propio: seleccionada vuelve al acento de siempre
        assert lz._color_linea_cota(c, set(), elegida).name() == temas.color("acento")
    finally:
        lz.close()
        lz.deleteLater()


def test_el_color_devuelto_es_copia_y_no_ensucia_la_cache(app_qt):  # noqa: ARG001
    from omnicad.ui.editor_boceto_comun import color_lienzo
    c = color_lienzo("halo")
    c.setAlpha(255)
    assert color_lienzo("halo").alpha() == cb.alfa("halo")


def test_la_pagina_arma_un_control_por_color_y_escribe_al_tocar(app_qt, tmp_path):  # noqa: ARG001
    from PySide6.QtCore import QSettings
    from omnicad.ui.preferencias import DialogoPreferencias, Preferencias
    prefs = Preferencias(QSettings(str(tmp_path / "prefs.ini"), QSettings.IniFormat))
    dlg = DialogoPreferencias(prefs, inicial="colores_boceto")
    dlg.show()
    try:
        assert set(cb.CLAVES) <= set(dlg._indice_de_clave)
        assert cb.clave("fondo_dibujo") not in dlg.controles   # se arma al entrar en Planos y dibujos
        dlg.controles[cb.clave("cota")].setValue("#c2185b")
        assert prefs[cb.clave("cota")] == "#c2185b" and cb.hex("cota") == "#c2185b"
        dlg.reject()                       # Cancelar vuelve al color que había al abrir
        assert prefs[cb.clave("cota")] == ""
    finally:
        dlg.deleteLater()


def test_los_colores_viajan_en_el_json_de_espacio_de_trabajo(tmp_path):
    from PySide6.QtCore import QSettings
    from omnicad.api import espacio_trabajo as espacio
    ajustes = QSettings(str(tmp_path / "a.ini"), QSettings.IniFormat)
    ajustes.setValue(cb.clave("cota"), "#c2185b")
    ajustes.setValue(cb.clave("libre"), "#ff00aa")
    ajustes.sync()
    datos = espacio.exportar(ajustes)
    assert datos["preferencias"][cb.clave("cota")] == "#c2185b"
    cambios, avisos, _propio = espacio.leer(datos)
    assert not avisos and cambios[cb.clave("cota")] == "#c2185b" and cambios[cb.clave("libre")] == "#ff00aa"
    otros = QSettings(str(tmp_path / "b.ini"), QSettings.IniFormat)
    espacio.aplicar(otros, cambios)
    cb.aplicar({k: otros.value(k, "") for k in cb.CLAVES})
    assert cb.hex("cota") == "#c2185b" and cb.hex("libre", oscuro=True) == "#ff00aa"


def test_la_etiqueta_de_medida_usa_sus_colores():
    from omnicad.ui.visor3d import qss_etiqueta
    assert "#f29a1f" in qss_etiqueta()
    _aplicar(etiqueta_borde="#123456", etiqueta_fondo="#102030")
    qss = qss_etiqueta()
    assert "#123456" in qss and "rgba(16, 32, 48, 225)" in qss
