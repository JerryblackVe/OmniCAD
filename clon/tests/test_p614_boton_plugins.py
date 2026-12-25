# -*- coding: utf-8 -*-
"""P-614: «Plugins ▾» al lado del Asistente IA en todas las pestañas; su lista sale de lo instalado y se arma al abrirla."""
import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QApplication, QMenu, QToolButton

from omnicad import sdk, sdk_gestor_nativo
from omnicad.ejemplo import crear_documento_ejemplo
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal

PESTANAS = ["SÓLIDO", "SUPERFICIE", "MALLA", "PLÁSTICO", "ADMINISTRAR", "UTILIDADES", "BOCETO"]


@pytest.fixture(scope="module")
def ventana(tmp_path_factory):
    app = QApplication.instance() or QApplication([])
    v = VentanaPrincipal(crear_documento_ejemplo(), prefs=Preferencias(
        QSettings(str(tmp_path_factory.mktemp("p614") / "p.ini"), QSettings.IniFormat)))
    v.show()
    app.processEvents()
    yield v
    v.doc.modificado = False
    v.close()


def _pagina(v, nombre, ancho=1366):
    v.resize(ancho, 800)
    c = v.cinta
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


@pytest.mark.parametrize("ancho", [2560, 1920, 1366])
def test_el_boton_esta_en_todas_las_pestanas_al_lado_del_asistente(ventana, ancho):
    for nombre in PESTANAS:
        botones = {b.defaultAction().property("clave"): b
                   for b in _pagina(ventana, nombre, ancho).findChildren(QToolButton, "boton_cinta")}
        boton, asistente = botones["menu_plugins"], botones["asistente"]
        assert boton.isVisible() and boton.text().strip() == "Plugins ▾" and boton.toolButtonStyle() == Qt.ToolButtonTextUnderIcon
        hueco = boton.parentWidget().parentWidget().x() - asistente.parentWidget().parentWidget().geometry().right()
        assert 0 < hueco <= 12, (nombre, hueco)
        assert boton.parentWidget().parentWidget().geometry().right() < ventana.cinta.pila.width(), nombre


@pytest.fixture
def instalados(ventana, monkeypatch):
    """Cuatro plugins de mentira: uno con una herramienta, uno con dos, uno apagado y uno solo de boceto."""
    ids = ["apagado", "dibuja", "dos", "uno_solo"]
    monkeypatch.setattr(sdk, "detalles_plugins", lambda: {n: {"icono": None} for n in ids})
    monkeypatch.setattr(sdk, "autorizados", lambda: ("dibuja", "dos", "uno_solo"))
    monkeypatch.setattr(sdk_gestor_nativo, "instalados", lambda: {})
    monkeypatch.setattr(sdk, "CARGADOS", {})
    corridas = []
    claves = ["plugin_uno_solo__a", "plugin_dos__a", "plugin_dos__b", "plugin_apagado__a", "sk_plugin_dibuja__a"]
    for clave in claves:
        a = QAction(clave, ventana)
        a.triggered.connect(lambda _=False, c=clave: corridas.append(c))
        monkeypatch.setitem(ventana.acciones, clave, a)
    return corridas


def _lista(ventana, pestana):
    _pagina(ventana, pestana)
    menu = QMenu()
    ventana.cinta.llenar_plugins(menu)
    return menu, {a.text(): a for a in menu.actions() if not a.isSeparator()}


def test_la_lista_abre_la_herramienta_y_lo_que_no_va_queda_en_gris_con_su_motivo(ventana, instalados):
    menu, filas = _lista(ventana, "SÓLIDO")
    assert list(filas) == ["Apagado\tApagado", "Dibuja\tDentro de un boceto", "Dos", "Uno solo", "Administrar plugins…"]
    assert not filas["Apagado\tApagado"].isEnabled() and not filas["Dibuja\tDentro de un boceto"].isEnabled()
    assert [a.text() for a in filas["Dos"].menu().actions()] == ["plugin_dos__a", "plugin_dos__b"]
    filas["Uno solo"].trigger()
    assert instalados == ["plugin_uno_solo__a"]
    assert menu.actions()[-2].isSeparator()


def test_en_el_boceto_van_las_de_boceto(ventana, instalados):
    _menu, filas = _lista(ventana, "BOCETO")
    assert filas["Dibuja"].isEnabled() and not filas["Uno solo\tFuera del boceto"].isEnabled()


def test_sin_plugins_solo_queda_administrar(ventana, monkeypatch):
    monkeypatch.setattr(sdk, "detalles_plugins", lambda: {})
    monkeypatch.setattr(sdk_gestor_nativo, "instalados", lambda: {})
    monkeypatch.setattr(sdk, "CARGADOS", {})
    abiertos = []
    monkeypatch.setattr(ventana.acciones["plugins"], "trigger", lambda: abiertos.append(1))
    menu, filas = _lista(ventana, "SÓLIDO")
    assert list(filas) == ["Administrar plugins…"] and len(menu.actions()) == 1
    filas["Administrar plugins…"].trigger()
    assert abiertos == [1]


def test_el_clic_en_el_boton_despliega_la_lista(ventana, monkeypatch):
    abiertas = []
    monkeypatch.setattr(QMenu, "popup", lambda self, *a: abiertas.append(self))
    boton = next(b for b in _pagina(ventana, "SÓLIDO").findChildren(QToolButton, "boton_cinta")
                 if b.defaultAction().property("clave") == "menu_plugins")
    boton.click()
    assert len(abiertas) == 1


def test_el_boton_de_complementos_se_llama_como_en_la_lista(ventana):
    boton = next(b for b in ventana.cinta.findChildren(QToolButton)
                 if b.defaultAction() is ventana.acciones["plugins"])
    assert ventana.acciones["plugins"].text() == "Administrar plugins…"
    assert boton.text().split() == ["Administrar", "plugins"]
