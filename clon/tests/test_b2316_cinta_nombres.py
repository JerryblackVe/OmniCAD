# -*- coding: utf-8 -*-
"""B-2316: los botones de la cinta llevan su nombre siempre; lo que no entra va al menú de SU sección. Solo ícono queda
para cuando ni un botón con nombre por sección entra."""
import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QApplication, QToolButton, QWidget

from omnicad import sdk, sdk_fabrica
from omnicad.ejemplo import crear_documento_ejemplo
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal

PESTANAS = ["SÓLIDO", "SUPERFICIE", "MALLA", "PLÁSTICO", "ADMINISTRAR", "UTILIDADES", "BOCETO"]


@pytest.fixture(scope="module")
def cinta(tmp_path_factory):
    app = QApplication.instance() or QApplication([])
    v = VentanaPrincipal(crear_documento_ejemplo(), prefs=Preferencias(
        QSettings(str(tmp_path_factory.mktemp("b2316") / "p.ini"), QSettings.IniFormat)))
    v.show()
    app.processEvents()
    yield v.cinta
    v.doc.modificado = False
    v.close()


def _pagina(c, nombre, ancho):
    c.window().resize(ancho, 800)
    if nombre == "BOCETO":
        c.mostrar_contextual(nombre)
    else:
        c.ocultar_contextual("BOCETO")
        next(b for b in c.pestanas if b.toolTip() == nombre).click()
    for _ in range(4):
        QApplication.processEvents()
    c.ajustar_textos()
    QApplication.processEvents()
    return c.pila.currentWidget()


def _botones(pagina):
    return pagina.findChildren(QToolButton, "boton_cinta")


def _acciones(menu):
    for a in menu.actions():
        yield a
        if a.menu():
            yield from _acciones(a.menu())


def _nada_se_pierde(pagina):
    for titulo in pagina.findChildren(QToolButton, "titulo_grupo"):
        if titulo.menu() is not None:
            en_menu = set(_acciones(titulo.menu()))
            for b in titulo.parentWidget().findChildren(QToolButton, "boton_cinta"):
                assert b.defaultAction() in en_menu, (titulo.text(), b.text())


@pytest.mark.parametrize("modo", ["simple", "experto"])
@pytest.mark.parametrize("ancho", [2560, 1920, 1366])
def test_cada_pestana_muestra_nombres_sin_encimar_ni_perder_herramientas(cinta, modo, ancho):
    cinta.personalizar(cinta._personal, simple=modo == "simple")
    for nombre in PESTANAS:
        pagina = _pagina(cinta, nombre, ancho)
        visibles = [b for b in _botones(pagina) if not b.isHidden()]
        assert visibles and all(b.toolButtonStyle() == Qt.ToolButtonTextUnderIcon for b in visibles), nombre
        for b in visibles:
            assert b.width() >= max(b.fontMetrics().horizontalAdvance(r) for r in b.text().split("\n")), b.text()
            assert b.geometry().right() < b.parentWidget().width(), (nombre, b.text())        # sin recortar
        tarjetas = [g.geometry() for g in pagina.findChildren(QWidget, "grupo_cinta")]
        tarjetas.sort(key=lambda g: g.left())
        assert all(a.right() < b.left() for a, b in zip(tarjetas, tarjetas[1:], strict=False)), nombre
        assert tarjetas[-1].right() < cinta.pila.width(), nombre
        _nada_se_pierde(pagina)


@pytest.mark.parametrize("modo", ["simple", "experto"])
def test_al_achicar_agrandar_y_achicar_queda_igual_y_sin_saltos(cinta, modo):
    cinta.personalizar(cinta._personal, simple=modo == "simple")
    anchos = [2560, 2200, 1920, 1800, 1680, 1560, 1500, 1440, 1366, 1280, 1200]
    for nombre in PESTANAS:
        pasadas = []
        for orden in (anchos, anchos[::-1], anchos):
            visto = {}
            for ancho in orden:
                pagina = _pagina(cinta, nombre, ancho)
                visto[ancho] = [i for i, b in enumerate(_botones(pagina)) if not b.isHidden()]
            pasadas.append(visto)
        assert pasadas[0] == pasadas[1] == pasadas[2], nombre
        cuantos = [len(pasadas[0][a]) for a in anchos]
        assert cuantos == sorted(cuantos, reverse=True), (nombre, cuantos)    # al achicar nunca reaparece un botón


def test_un_comando_fijado_de_otra_seccion_sigue_en_el_menu_y_sale_ultimo(cinta):
    """«medir» no está en el menú de PLÁSTICO › CREAR: si no entra en la cinta, tiene que aparecer igual."""
    antes = cinta._personal
    try:
        cinta.personalizar({"PLÁSTICO/CREAR": ["extruir", "revolucion", "agujero", "medir"]}, simple=False)
        pagina = _pagina(cinta, "PLÁSTICO", 1366)
        boton = next(b for b in _botones(pagina) if b.defaultAction().property("clave") == "medir")
        if boton.isHidden():                         # lo fijado es lo último que se va: nada sin fijar quedó de más
            for zona in {b.parentWidget() for b in _botones(pagina)} - {boton.parentWidget()}:
                assert [b.isHidden() for b in zona.findChildren(QToolButton, "boton_cinta")][1:].count(False) == 0
        _nada_se_pierde(pagina)
    finally:
        cinta.personalizar(antes)


def test_con_lugar_de_sobra_los_grupos_dicen_su_nombre_entero(cinta):
    cinta.personalizar(cinta._personal, simple=False)
    pagina = _pagina(cinta, "PLÁSTICO", 1920)
    libre = cinta.pila.width() - pagina.layout().totalSizeHint().width()
    for t in pagina.findChildren(QToolButton, "titulo_grupo"):
        completo = t.property("titulo_completo")
        if completo and t.text() != completo:
            falta = t.fontMetrics().horizontalAdvance(completo) - t.fontMetrics().horizontalAdvance(t.text())
            assert falta + 8 > libre, (t.text(), completo, libre)


def _vistas(pagina):
    return [b.defaultAction().property("clave") for b in _botones(pagina) if not b.isHidden()]


@pytest.mark.parametrize("modo", ["simple", "experto"])
def test_a_1366_boceto_deja_linea_circulo_rectangulo_y_terminar(cinta, modo):
    cinta.personalizar(cinta._personal, simple=modo == "simple")
    vistas = _vistas(_pagina(cinta, "BOCETO", 1366))
    assert {"sk_linea", "sk_circulo", "sk_rectangulo", "sk_terminar"} <= set(vistas), vistas


@pytest.mark.parametrize("modo", ["simple", "experto"])
@pytest.mark.parametrize("pestana", ["SÓLIDO", "SUPERFICIE", "PLÁSTICO"])
def test_a_1366_crear_boceto_queda_a_la_vista(cinta, modo, pestana):
    cinta.personalizar(cinta._personal, simple=modo == "simple")
    assert "boceto" in _vistas(_pagina(cinta, pestana, 1366))


def test_un_boton_con_nombre_ejecuta_su_herramienta_aunque_quede_solo(cinta):
    for nombre in PESTANAS:
        pagina = _pagina(cinta, nombre, 1366)
        assert not [b.text() for b in _botones(pagina) if not b.isHidden() and b.property("colapsado")
                    and b.toolButtonStyle() != Qt.ToolButtonIconOnly], nombre


def test_a_1366_los_botones_de_plugins_ceden_antes_que_los_de_la_seccion(cinta, monkeypatch):
    claves = ["plugin_x__cortar_y_unir", "plugin_x__unir_dos_piezas"]
    v = cinta.window()
    monkeypatch.setattr(sdk, "UBICACIONES", {c: ("SÓLIDO/MODIFICAR", ()) for c in claves})
    monkeypatch.setattr(sdk_fabrica, "es_de_fabrica", lambda c: c in claves)
    for c in claves:
        a = QAction(c.split("__")[1].replace("_", " ").capitalize(), v)
        a.setProperty("clave", c)
        a.setProperty("titulo", a.text())
        monkeypatch.setitem(v.acciones, c, a)
    cinta.personalizar(cinta._personal, simple=True, todas=True)
    try:
        vistas = _vistas(_pagina(cinta, "SÓLIDO", 1366))
        assert {"empalme_3d", "mover_copiar"} <= set(vistas), vistas     # lo propio del modo simple
    finally:
        monkeypatch.undo()
        cinta.personalizar(cinta._personal, todas=True)
