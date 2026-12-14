"""P-512 · SDK 1.52: preferencias de plugin con `tipo` («secreto», «lista» y «carpeta»). Ejemplo: plugins_prueba/preferencias_avanzadas."""
import json
import os
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QComboBox, QLineEdit  # noqa: E402

from omnicad import api, sdk  # noqa: E402
from test_sdk_vista import _llamar, instalar  # noqa: E402, F401

EJEMPLO = Path(__file__).parent / "plugins_prueba" / "preferencias_avanzadas"
SECRETO = "tk-12345-ultra-privado"


def _plugin():
    plugin = sdk.Plugin(2, descripcion="Prueba.")
    plugin.preferencia("token", "Token", "", tipo="secreto")
    plugin.preferencia("calidad", "Calidad", "media", tipo="lista", opciones=["baja", "media", "alta"])
    plugin.preferencia("salida", "Salida", "", tipo="carpeta")
    plugin.preferencia("n", "N", 3)      # una común sigue andando al lado
    plugin.id = "p"
    return plugin


@pytest.fixture
def cargado(monkeypatch, tmp_path):
    monkeypatch.setattr(sdk, "carpeta_datos", lambda: tmp_path)
    plugin = _plugin()
    monkeypatch.setattr(sdk, "CARGADOS", {"p": plugin})
    return plugin


def test_declaracion_valida_lo_que_recibe():
    malos = [dict(tipo="otro"), dict(tipo="lista"), dict(tipo="lista", opciones=[]), dict(tipo="lista", opciones=["a", "a"]),
             dict(tipo="lista", opciones=["a", "b"], defecto="c"), dict(tipo="lista", opciones=[1, 2], defecto=1),
             dict(tipo="lista", opciones=[f"o{i}" for i in range(51)], defecto="o0"), dict(tipo="secreto", opciones=["a"]),
             dict(opciones=["a"]), dict(tipo="carpeta", defecto="/tmp"), dict(tipo="secreto", defecto=3)]
    for i, caso in enumerate(malos):
        defecto = caso.pop("defecto", "a" if caso.get("tipo") == "lista" else "")
        with pytest.raises(ValueError, match="Preferencia «x»"):
            sdk.Plugin(2).preferencia("x", f"X{i}", defecto, **caso)
    assert len(malos) == 11
    ok = sdk.Plugin(2)
    ok.preferencia("l", "L", "b", tipo="lista", opciones=[f"o{i}" for i in range(49)] + ["b"])    # 50: el tope
    assert len(ok._pref_tipos["l"]["opciones"]) == 50


def test_lista_solo_acepta_sus_opciones(cargado):
    assert sdk.preferencias_de("p")["calidad"] == "media"
    assert sdk.guardar_preferencias("p", {"calidad": "alta"})["calidad"] == "alta"
    with pytest.raises(ValueError, match="baja, media, alta"):
        sdk.guardar_preferencias("p", {"calidad": "ultra"})
    assert sdk.preferencias_de("p")["calidad"] == "alta"       # lo inválido no pisó nada


def test_carpeta_existente_o_vacia(cargado, tmp_path):
    destino = tmp_path / "salida"
    destino.mkdir()
    assert sdk.guardar_preferencias("p", {"salida": str(destino)})["salida"] == str(destino)
    for malo in (str(tmp_path / "no_existe"), str(destino / "x.txt"), ".", 5):      # «.» existe pero no es un camino completo
        with pytest.raises(ValueError, match="carpeta"):
            sdk.guardar_preferencias("p", {"salida": malo})
    assert sdk.guardar_preferencias("p", {"salida": ""})["salida"] == ""
    sdk.guardar_preferencias("p", {"salida": str(destino)})
    destino.rmdir()      # la carpeta desapareció: vuelve el valor por defecto en vez de un camino roto
    assert sdk.preferencias_de("p")["salida"] == ""


def test_secreto_se_lee_entero_y_la_mascara_no_lo_pisa(cargado):
    sdk.guardar_preferencias("p", {"token": SECRETO})
    assert sdk.preferencias_de("p")["token"] == SECRETO and cargado.preferencias["token"] == SECRETO
    sdk.guardar_preferencias("p", {"token": sdk.MASCARA_SECRETO, "n": 7})      # lo que muestran la API y la ventana
    assert sdk.preferencias_de("p")["token"] == SECRETO and sdk.preferencias_de("p")["n"] == 7
    sdk.guardar_preferencias("p", {"token": ""})
    assert sdk.preferencias_de("p")["token"] == ""
    with pytest.raises(ValueError, match="un texto"):
        sdk.guardar_preferencias("p", {"token": 5})


def test_api_nunca_muestra_el_secreto(cargado, monkeypatch):
    monkeypatch.setattr("omnicad.api.herramientas_plugins._plugin", lambda nombre: cargado)
    sesion = api.Sesion()
    antes = _llamar(sesion, "get_plugin_settings", plugin="p")["settings"]
    por_clave = {a["key"]: a for a in antes}
    assert por_clave["token"]["type"] == "secret" and por_clave["token"]["value"] == ""
    assert por_clave["calidad"]["type"] == "list" and por_clave["calidad"]["choices"] == ["baja", "media", "alta"]
    assert por_clave["salida"]["type"] == "folder" and por_clave["n"]["type"] == "int" and "choices" not in por_clave["n"]
    _llamar(sesion, "set_plugin_settings", plugin="p", values={"token": SECRETO, "calidad": "baja"})
    despues = _llamar(sesion, "get_plugin_settings", plugin="p")
    assert SECRETO not in json.dumps(despues)
    assert {a["key"]: a["value"] for a in despues["settings"]}["token"] == sdk.MASCARA_SECRETO
    _llamar(sesion, "set_plugin_settings", plugin="p", values={"token": sdk.MASCARA_SECRETO})
    assert sdk.preferencias_de("p")["token"] == SECRETO
    malo = api.llamar(sesion, "set_plugin_settings", {"plugin": "p", "values": {"calidad": "ultra"}})
    assert not malo["ok"] and malo["error_kind"] == "INVALID_ARGUMENTS" and "baja, media, alta" in malo["mensaje"]


def test_el_ejemplo_empaquetado_corre_aislado_y_ve_el_secreto(instalar, tmp_path):  # noqa: F811
    instalar(True, EJEMPLO, "prefs")
    sesion = api.Sesion()
    assert _llamar(sesion, "plugin_prefs__estado_prefs") == {"has_token": False, "quality": "media", "folder": ""}
    salida = tmp_path / "salida"
    salida.mkdir()
    _llamar(sesion, "set_plugin_settings", plugin="prefs",
            values={"token": SECRETO, "calidad": "alta", "salida": str(salida)})
    assert _llamar(sesion, "plugin_prefs__estado_prefs") == {"has_token": True, "quality": "alta", "folder": str(salida)}
    assert SECRETO not in json.dumps(_llamar(sesion, "get_plugin_settings", plugin="prefs"))
    assert SECRETO not in json.dumps(_llamar(sesion, "list_plugins"))


def test_capacidad_y_version():
    assert sdk.VERSION_SDK == "1.52" and sdk.ofrece("preferencias_avanzadas") and sdk.capacidades()["preferencias_avanzadas"]


def test_ventana_secreto_tapado_lista_y_carpeta(cargado, tmp_path, monkeypatch):
    from omnicad.ui import dialogo_plugins
    QApplication.instance() or QApplication([])
    sdk.guardar_preferencias("p", {"token": SECRETO, "calidad": "alta"})
    dlg = dialogo_plugins.DialogoPreferenciasPlugin("p")
    dlg.show()
    token, calidad, salida = dlg.controles["token"], dlg.controles["calidad"], dlg.controles["salida"]
    assert token.echoMode() == QLineEdit.Password and token.text() == sdk.MASCARA_SECRETO and SECRETO not in token.text()
    assert isinstance(calidad, QComboBox) and [calidad.itemText(i) for i in range(calidad.count())] == ["baja", "media", "alta"]
    assert calidad.currentText() == "alta"
    elegida = tmp_path / "elegida"
    elegida.mkdir()
    monkeypatch.setattr(dialogo_plugins.QFileDialog, "getExistingDirectory", lambda *a, **k: str(elegida))
    QTest.mouseClick(salida.examinar, dialogo_plugins.Qt.LeftButton)
    assert salida.text() == str(elegida) and salida.examinar.toolTip() == "Elegir una carpeta"
    calidad.setCurrentText("baja")
    QTest.mouseClick(dlg.boton_ok, dialogo_plugins.Qt.LeftButton)      # el token no se tocó: sigue el guardado
    assert sdk.preferencias_de("p") == {"token": SECRETO, "calidad": "baja", "salida": str(elegida), "n": 3}
    dlg2 = dialogo_plugins.DialogoPreferenciasPlugin("p")
    dlg2.controles["token"].setText("nuevo-token")
    QTest.mouseClick(dlg2.boton_ok, dialogo_plugins.Qt.LeftButton)
    assert sdk.preferencias_de("p")["token"] == "nuevo-token"
