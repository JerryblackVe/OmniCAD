# -*- coding: utf-8 -*-
"""B-951: el atajo y el botón puestos a un comando de plugin sobreviven con el plugin desactivado."""
import json
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from omnicad import api  # noqa: E402
from omnicad.api import cinta_personal as cp  # noqa: E402
from omnicad.ui.pagina_atajos import PaginaAtajos  # noqa: E402
from omnicad.ui.pagina_cinta import PaginaCinta  # noqa: E402

PLUGIN = "plugin_apagado__caja_v1"          # ninguna acción ni catálogo lo conoce: así queda un plugin desactivado
SECCION = "SÓLIDO/CREAR"


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def ajustes(tmp_path, monkeypatch):
    monkeypatch.setenv("OMNICAD_AJUSTES_INI", str(tmp_path / "a.ini"))
    ini = QSettings(str(tmp_path / "a.ini"), QSettings.IniFormat)
    ini.setValue("atajos/teclas", json.dumps({PLUGIN: "Ctrl+Alt+P"}))
    ini.setValue("cinta/personal", cp.a_texto({SECCION: ["extruir", PLUGIN]}))
    ini.sync()
    return ini


def test_aceptar_en_preferencias_conserva_lo_del_plugin(qapp, ajustes):
    atajos, cinta = PaginaAtajos(), PaginaCinta()
    atajos.setValue(ajustes.value("atajos/teclas"))
    cinta.setValue(ajustes.value("cinta/personal"))
    assert atajos.valido()
    assert json.loads(atajos.value()) == {PLUGIN: "Ctrl+Alt+P"}
    assert json.loads(cinta.value()) == {SECCION: ["extruir", PLUGIN]}
    cinta.seccion.setCurrentIndex(cinta.seccion.findData(SECCION))
    assert cinta.tira.item(1).text() == "Comando de plugin"


def test_cambiar_otro_atajo_o_boton_por_la_api_conserva_lo_del_plugin(ajustes):
    sesion = api.Sesion()
    assert api.llamar(sesion, "set_shortcut", {"command": "medir", "keys": "Ctrl+Alt+M"})["ok"]
    filas = api.llamar(sesion, "get_ribbon", {})["result"]["sections"]
    claves = [t["command"] for f in filas if f["section"] == SECCION for t in f["tools"]]
    assert claves == ["extruir", PLUGIN]
    assert api.llamar(sesion, "set_ribbon_section", {"section": SECCION, "tools": [*claves, "medir"]})["ok"]
    ajustes.sync()
    assert json.loads(ajustes.value("atajos/teclas"))[PLUGIN] == "Ctrl+Alt+P"
    assert json.loads(ajustes.value("cinta/personal"))[SECCION] == ["extruir", PLUGIN, "medir"]


def test_anclar_en_la_cinta_no_borra_el_boton_del_plugin(qapp, tmp_path):
    from omnicad.ui.preferencias import Preferencias
    from omnicad.ui.ventana import VentanaPrincipal
    ventana = VentanaPrincipal(prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    try:
        cinta = ventana.cinta
        cinta.personalizar(cp.leer(cp.a_texto({SECCION: ["extruir", PLUGIN]})))
        cinta.anclar("SÓLIDO", "CREAR", "medir")
        assert cp.leer(ventana.prefs["cinta/personal"])[SECCION] == ["extruir", PLUGIN, "medir"]
    finally:
        ventana.close()
        ventana.deleteLater()
