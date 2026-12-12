# -*- coding: utf-8 -*-
"""P-397: espacio de trabajo exportable (tema, apariencia, cinta, herramientas ocultas y atajos) por MCP, CLI y ventana."""
import json
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings  # noqa: E402

from omnicad import api  # noqa: E402
from omnicad.api import espacio_trabajo as et  # noqa: E402
from omnicad.ui import temas  # noqa: E402


@pytest.fixture
def ajustes(tmp_path, monkeypatch):
    monkeypatch.setenv("OMNICAD_AJUSTES_INI", str(tmp_path / "a.ini"))
    monkeypatch.setenv(temas.VAR_CARPETA, str(tmp_path / "temas"))
    return QSettings(str(tmp_path / "a.ini"), QSettings.IniFormat)


def _llamar(herramienta, **args):
    return api.llamar(api.Sesion(), herramienta, args)


def _armar(ajustes):
    """Un espacio con algo de cada cosa."""
    ajustes.setValue("general/tema", "claro_moderno")
    ajustes.setValue("interfaz/tamano_pct", 120)
    ajustes.setValue("interfaz/color_acento", "#ff8800")
    ajustes.setValue("cinta/personal", json.dumps({"SÓLIDO/FAVORITAS": ["extruir", "agujero"]}))
    ajustes.setValue("cinta/catalogo", json.dumps({"vaciado": {"visible": False}}))
    ajustes.setValue("atajos/teclas", json.dumps({"extruir": "Ctrl+Shift+E"}))
    ajustes.sync()


def test_exportar_e_importar_en_otra_pc(ajustes, tmp_path):
    _armar(ajustes)
    destino = tmp_path / "mio.json"
    r = _llamar("export_workspace", path=str(destino), name="Mi espacio")
    assert r["ok"], r
    datos = json.loads(destino.read_text(encoding="utf-8"))
    assert datos["omnicad_espacio"] == 1 and datos["nombre"] == "Mi espacio" and datos["tema"] == "claro_moderno"
    assert datos["cinta"] == {"SÓLIDO/FAVORITAS": ["extruir", "agujero"]}
    assert datos["catalogo"] == {"vaciado": {"visible": False}} and datos["atajos"] == {"extruir": "Ctrl+Shift+E"}
    assert datos["preferencias"]["interfaz/tamano_pct"] == 120
    assert not any(k.startswith(("asistente/", "graficos/", "unidades/")) for k in datos["preferencias"])
    # «otra PC»: ajustes vacíos
    otro = QSettings(str(tmp_path / "b.ini"), QSettings.IniFormat)
    os.environ["OMNICAD_AJUSTES_INI"] = str(tmp_path / "b.ini")
    r = _llamar("import_workspace", path=str(destino))
    assert r["ok"] and r["result"]["warnings"] == [], r
    otro.sync()
    assert otro.value("general/tema") == "claro_moderno" and int(otro.value("interfaz/tamano_pct")) == 120
    assert json.loads(otro.value("cinta/personal")) == {"SÓLIDO/FAVORITAS": ["extruir", "agujero"]}
    assert json.loads(otro.value("atajos/teclas")) == {"extruir": "Ctrl+Shift+E"}
    assert json.loads(otro.value("cinta/catalogo")) == {"vaciado": {"visible": False}}


def test_el_tema_propio_viaja_dentro_del_archivo(ajustes, tmp_path):
    carpeta = tmp_path / "temas"
    carpeta.mkdir()
    (carpeta / "mio.json").write_text(json.dumps({"nombre": "Verde", "base": "oscuro_moderno",
                                                   "colores": {"acento": "#00ff88"}}), encoding="utf-8")
    ajustes.setValue("general/tema", "usuario:mio")
    ajustes.sync()
    datos = et.exportar(ajustes)
    assert datos["tema_propio"]["colores"]["acento"] == "#00ff88"
    for archivo in carpeta.glob("*"):
        archivo.unlink()                                   # en la otra PC no existe
    cambios, avisos, propio = et.leer(datos)
    assert cambios["general/tema"] == "usuario:espacio_verde" and propio and not avisos
    et.aplicar(ajustes, cambios, propio)
    assert temas.resolver("usuario:espacio_verde")[0]["colores"]["acento"] == "#00ff88"


def test_lo_que_no_sirve_se_ignora_con_aviso_y_lo_demas_se_aplica(ajustes):
    datos = {"omnicad_espacio": 1, "tema": "no_existe",
             "preferencias": {"interfaz/tamano_pct": 125, "interfaz/color_acento": "rojo", "asistente/modelo": "x",
                              "general/puente_codigo": True},
             "cinta": {"SÓLIDO/FAVORITAS": ["extruir", "no_es_un_comando"], "NO/EXISTE": ["extruir"]},
             "catalogo": {"plugin_ausente__x": {"visible": False}, "no_es_herramienta": {"visible": False}},
             "atajos": {"extruir": "Ctrl+E", "agujero": "Ctrl+E"}}
    cambios, avisos, _ = et.leer(datos)
    assert cambios["interfaz/tamano_pct"] == 125 and "interfaz/color_acento" not in cambios
    assert "asistente/modelo" not in cambios and "general/puente_codigo" not in cambios     # permisos: nunca
    assert "general/tema" not in cambios and "atajos/teclas" not in cambios                  # tema ausente, atajos en choque
    assert json.loads(cambios["cinta/personal"]) == {"SÓLIDO/FAVORITAS": ["extruir"]}
    assert json.loads(cambios["cinta/catalogo"]) == {"plugin_ausente__x": {"visible": False}}   # un plugin se conserva
    texto = " | ".join(avisos)
    for pista in ("asistente/modelo", "general/puente_codigo", "interfaz/color_acento", "no_existe", "repiten"):
        assert pista in texto, texto


@pytest.mark.parametrize("contenido,kind", [
    ("[]", "INVALID_ARGUMENTS"), ('{"hola": 1}', "INVALID_ARGUMENTS"), ("no es json", "INVALID_ARGUMENTS"),
    ('{"omnicad_espacio": 99}', "INVALID_ARGUMENTS")])
def test_archivos_malos_se_rechazan(ajustes, tmp_path, contenido, kind):
    archivo = tmp_path / "m.json"
    archivo.write_text(contenido, encoding="utf-8")
    r = _llamar("import_workspace", path=str(archivo))
    assert not r["ok"] and r["error_kind"] == kind


def test_tope_de_tamano_y_archivo_inexistente(ajustes, tmp_path):
    grande = tmp_path / "g.json"
    grande.write_text('{"omnicad_espacio": 1, "x": "' + "a" * et.TOPE_BYTES + '"}', encoding="utf-8")
    assert _llamar("import_workspace", path=str(grande))["error_kind"] == "INVALID_ARGUMENTS"
    assert _llamar("import_workspace", path=str(tmp_path / "no.json"))["error_kind"] == "FILE_NOT_FOUND"


def test_dry_run_no_guarda_y_exportar_no_pisa(ajustes, tmp_path):
    _armar(ajustes)
    destino = tmp_path / "e.json"
    assert _llamar("export_workspace", path=str(destino))["ok"]
    assert _llamar("export_workspace", path=str(destino))["error_kind"] == "FILE_EXISTS"
    assert _llamar("export_workspace", path=str(destino), overwrite=True)["ok"]
    assert _llamar("export_workspace", path=str(tmp_path / "e.txt"))["error_kind"] == "INVALID_ARGUMENTS"
    ajustes.setValue("interfaz/tamano_pct", 100)
    ajustes.sync()
    r = _llamar("import_workspace", path=str(destino), dry_run=True)
    assert r["ok"] and r["result"]["applied"] == [] and "interfaz/tamano_pct" in r["result"]["would_apply"]
    ajustes.sync()
    assert int(ajustes.value("interfaz/tamano_pct")) == 100


@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def test_preferencias_exporta_e_importa_con_aviso(qapp, ajustes, tmp_path):
    from omnicad.ui.preferencias import DialogoPreferencias, Preferencias
    prefs = Preferencias(ajustes)
    dlg = DialogoPreferencias(prefs, None, "general")
    assert dlg.b_exportar_espacio.text().startswith("Exportar") and dlg.b_importar_espacio.text().startswith("Importar")
    destino = tmp_path / "ventana.json"
    prefs["interfaz/tamano_pct"] = 130
    assert dlg._exportar_espacio(str(destino)) == str(destino) and "✓" in dlg.aviso_espacio.text()
    assert json.loads(destino.read_text(encoding="utf-8"))["preferencias"]["interfaz/tamano_pct"] == 130
    prefs["interfaz/tamano_pct"] = 100
    datos = json.loads(destino.read_text(encoding="utf-8"))
    datos["atajos"] = {"extruir": "Ctrl+E", "agujero": "Ctrl+E"}
    destino.write_text(json.dumps(datos), encoding="utf-8")
    emitido = []
    dlg.aplicado.connect(lambda: emitido.append(1))
    assert dlg._importar_espacio(str(destino)) is not None
    assert prefs["interfaz/tamano_pct"] == 130 and emitido and "repiten" in dlg.aviso_espacio.text()
    (tmp_path / "roto.json").write_text("[]", encoding="utf-8")
    assert dlg._importar_espacio(str(tmp_path / "roto.json")) is None and "⚠" in dlg.aviso_espacio.text()
    assert prefs["interfaz/tamano_pct"] == 130                  # un archivo malo no toca nada
    dlg.close()
