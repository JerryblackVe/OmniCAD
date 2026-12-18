# -*- coding: utf-8 -*-
"""P-247 (UX-16): `interfaz/modo` se elige en Preferencias y por la API; en simple la cinta muestra menos."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication, QToolButton  # noqa: E402

from omnicad import api  # noqa: E402
from omnicad.api import cinta_personal as cp  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def test_en_simple_cada_pestana_lleva_12_botones_como_mucho():
    totales = {}
    for seccion in cp.SECCIONES:
        pestana = seccion.split("/")[0]
        totales[pestana] = totales.get(pestana, 0) + len(cp.de_modo(seccion, True))
        assert set(cp.de_modo(seccion, True)) <= set(cp.SECCIONES[seccion])
        assert cp.de_modo(seccion, True) or not cp.SECCIONES[seccion]     # ningún grupo queda sin botón
        assert cp.de_modo(seccion, False) == cp.SECCIONES[seccion]
    assert all(n <= 12 for p, n in totales.items() if p != "BOCETO"), totales      # BOCETO: ver P-187


def test_la_api_elige_el_modo(tmp_path, monkeypatch):
    monkeypatch.setenv("OMNICAD_AJUSTES_INI", str(tmp_path / "a.ini"))
    sesion = api.Sesion()
    leido = api.llamar(sesion, "get_preferences", {"keys": ["interfaz/modo"]})["result"]["preferences"][0]
    assert (leido["value"], leido["options"]) == ("simple", ["simple", "experto"])
    assert api.llamar(sesion, "set_preference", {"key": "interfaz/modo", "value": "experto"})["ok"]
    assert QSettings(str(tmp_path / "a.ini"), QSettings.IniFormat).value("interfaz/modo") == "experto"
    assert not api.llamar(sesion, "set_preference", {"key": "interfaz/modo", "value": "otro"})["ok"]


def _botones(ventana, seccion):
    """Las claves de los botones grandes que la cinta muestra en `seccion`, leídas de los widgets."""
    claves = {a: c for c, a in ventana.acciones.items()}
    cinta = ventana.cinta
    pagina = cinta.pila.widget([n for n, _ in cinta._paginas].index(seccion.split("/")[0]))     # las viejas mueren después
    titulo = next(t for t in pagina.findChildren(QToolButton, "titulo_grupo")
                  if t.property("seccion_cinta") == seccion)
    return [claves[b.defaultAction()] for b in titulo.parentWidget().findChildren(QToolButton, "boton_cinta")]


def test_cambiar_el_modo_en_preferencias_cambia_la_cinta(qapp, tmp_path):
    from omnicad.ui.preferencias import DialogoPreferencias, Preferencias
    from omnicad.ui.ventana import VentanaPrincipal
    ventana = VentanaPrincipal(prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    try:
        assert _botones(ventana, "SÓLIDO/MODIFICAR") == cp.de_modo("SÓLIDO/MODIFICAR", True)
        dialogo = DialogoPreferencias(ventana.prefs, ventana)
        combo = dialogo.controles["interfaz/modo"]
        combo.setCurrentIndex(combo.findData("experto"))
        ventana.prefs["interfaz/modo"] = dialogo.valores()["interfaz/modo"]
        ventana.aplicar_preferencias()
        QApplication.processEvents()
        assert _botones(ventana, "SÓLIDO/MODIFICAR") == cp.SECCIONES["SÓLIDO/MODIFICAR"]
        # anclar en simple suma al botón que se ve, no a la sección entera de fábrica
        ventana.prefs["interfaz/modo"] = "simple"
        ventana.aplicar_preferencias()
        ventana.cinta.anclar("SÓLIDO", "CONSTRUIR", "medir")
        assert cp.leer(ventana.prefs["cinta/personal"]) == {"SÓLIDO/CONSTRUIR": ["plano_desfase", "medir"]}
    finally:
        ventana.close()
        ventana.deleteLater()


def test_en_experto_una_tarjeta_nativa_recuerda_mas_opciones(qapp, tmp_path):
    from omnicad.ui import comando as ui_comando
    from omnicad.ui.preferencias import Preferencias
    from omnicad.ui.ventana import VentanaPrincipal
    ventana = VentanaPrincipal(prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    try:
        for modo, queda_abierta in (("simple", False), ("experto", True)):
            ventana.prefs["interfaz/modo"] = modo
            for abrir in (True, False):
                ui_comando._SECCIONES_ABIERTAS.clear()                    # como al volver a abrir OmniCAD
                panel = ui_comando.PanelComando(_patron(), ui_comando.ContextoComando(ventana.doc, ventana),
                                                ventana.visor, None, ventana.area)
                if abrir:
                    panel.seccion.boton.setChecked(True)
                else:
                    assert panel.seccion.abierta is queda_abierta, modo
                panel.deleteLater()
    finally:
        ui_comando._SECCIONES_ABIERTAS.clear()                            # no contaminar otros tests
        ventana.doc.modificado = False
        ventana.close()
        ventana.deleteLater()


def test_en_simple_mas_opciones_arranca_cerrado_aunque_se_abrio_antes(qapp, tmp_path):
    """B-1179: dos aperturas seguidas en simple, sin limpiar el conjunto entre ellas."""
    from omnicad.ui import comando as ui_comando
    from omnicad.ui.preferencias import Preferencias
    from omnicad.ui.ventana import VentanaPrincipal
    ventana = VentanaPrincipal(prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    try:
        ventana.prefs["interfaz/modo"] = "simple"
        ctx = ui_comando.ContextoComando(ventana.doc, ventana)
        primero = ui_comando.PanelComando(_patron(), ctx, ventana.visor, None, ventana.area)
        primero.seccion.boton.setChecked(True)
        primero.deleteLater()
        segundo = ui_comando.PanelComando(_patron(), ctx, ventana.visor, None, ventana.area)
        assert segundo.seccion.abierta is False
        segundo.deleteLater()
    finally:
        ui_comando._SECCIONES_ABIERTAS.clear()
        ventana.doc.modificado = False
        ventana.close()
        ventana.deleteLater()


def _patron():
    from omnicad.ui.comandos import CATALOGO
    return CATALOGO["patron_rectangular_3d"]()
