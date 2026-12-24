# -*- coding: utf-8 -*-
"""P-551: con el plugin confinado (AppContainer), el archivo elegido en un campo «archivo» se le abre para leer en el
momento de elegirlo, así su `vista` lo lee antes de Aceptar. Sin confinamiento no cambia nada."""
import os
import sys
from types import SimpleNamespace

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QFileDialog  # noqa: E402

from omnicad import sdk  # noqa: E402
from omnicad.ui.comandos import plugins  # noqa: E402


@pytest.fixture
def confinado(monkeypatch, tmp_path):
    """Windows con AppContainer simulado: `permitir_archivo` anota lo que se abre."""
    monkeypatch.setenv("OMNICAD_ARCHIVOS_PERMITIDOS", str(tmp_path / "permitidos.json"))
    abiertos = []
    falso = SimpleNamespace(permitir_archivo=lambda ruta, escribir, plugin=None: abiertos.append((ruta, escribir, plugin)))
    monkeypatch.setattr(sdk, "_contenedor", lambda: falso)
    return abiertos


def _elegir(monkeypatch, modo, ruta, metodo="getOpenFileName"):
    QApplication.instance() or QApplication([])
    panel = SimpleNamespace(valores={"f": [] if modo == "varios" else ""}, comando=SimpleNamespace(TITULO="T", CLAVE="plugin_demo__tarjeta"),
                            _cambiar=lambda clave, valor: None)
    monkeypatch.setattr(QFileDialog, metodo, lambda *_a, **_k: (ruta, ""))
    plugins._archivo(panel, "f", {"modo": modo} if modo else {}).click()


def test_el_archivo_elegido_se_abre_al_plugin_para_leer_antes_de_aceptar(confinado, monkeypatch, tmp_path):
    elegido = str(tmp_path / "foto.png")
    _elegir(monkeypatch, None, elegido)
    assert confinado == [(os.path.normpath(elegido), False, "demo")]


def test_varios_abre_solo_los_elegidos_y_guardar_o_carpeta_no_abren_nada(confinado, monkeypatch, tmp_path):
    a, b = str(tmp_path / "a.png"), str(tmp_path / "b.png")
    _elegir(monkeypatch, "varios", [a, b], "getOpenFileNames")
    assert confinado == [(a, False, "demo"), (b, False, "demo")]
    confinado.clear()
    _elegir(monkeypatch, "guardar", str(tmp_path / "nuevo.csv"), "getSaveFileName")
    _elegir(monkeypatch, "carpeta", str(tmp_path), "getExistingDirectory")
    assert confinado == []              # el archivo nuevo se crea al Aceptar, no al elegir


def test_una_ruta_que_no_se_eligio_no_se_abre(confinado, tmp_path):
    sdk.abrir_para_vista(str(tmp_path / "vino_con_el_diseno.png"))
    assert confinado == []


def test_sin_confinamiento_no_se_abre_nada(monkeypatch, tmp_path):
    monkeypatch.setenv("OMNICAD_ARCHIVOS_PERMITIDOS", str(tmp_path / "permitidos.json"))
    monkeypatch.setattr(sys, "platform", "darwin")      # B-2109: Linux sí abre (test_sdk_archivo_elegido)
    sdk._permitir_archivo(str(tmp_path / "x.png"))
    assert sdk._contenedor() is None
    sdk.abrir_para_vista(str(tmp_path / "x.png"))        # no lanza ni toca nada
