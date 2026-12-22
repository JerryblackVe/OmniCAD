# -*- coding: utf-8 -*-
"""Reparación de Boceto, paso P6 (tarjetas, paleta y cinta): el conflicto en un renglón, H60 a H64, H69, H81, H82, H91,
H94, H95 y H127. Se prueba como un usuario, sobre la ventana y con eventos simulados."""

import re
from pathlib import Path

import pytest

import test_boceto_rep_pantalla as pantalla
from test_boceto_rep_pantalla import _boceto, _clic, _procesar, _tarjeta_de, _teclear, _triangulo_imposible

app_qt, ventana_del_modulo, ventana = pantalla.app_qt, pantalla.ventana_del_modulo, pantalla.ventana

# las que tienen tarjeta propia; «Más opciones» no cuenta
CON_TARJETA = ("mover", "escala", "patron_rectangular", "patron_circular", "simetria", "proyectar", "perfil_giratorio",
               "isoparametrica", "estrella")


@pytest.fixture
def letra_grande(ventana):
    antes = ventana.prefs["interfaz/tamano_pct"]
    ventana.prefs["interfaz/tamano_pct"] = 150
    ventana.aplicar_tema()
    _procesar()
    yield ventana
    ventana.prefs["interfaz/tamano_pct"] = antes
    ventana.aplicar_tema()
    _procesar()


def _tarjeta(v, herramienta):
    if herramienta == "simetria":
        v.modo_boceto.herramienta(herramienta)
        _procesar()
        return v.modo_boceto._paneles["simetria"]
    return _tarjeta_de(v, herramienta)


def _estado(v):
    return v.modo_boceto.paleta.estado


def _un_renglon(etiqueta):
    return etiqueta.heightForWidth(etiqueta.width()) < 2 * etiqueta.fontMetrics().lineSpacing()


def test_h95_los_archivos_del_boceto_no_traen_colores_sueltos():
    ui = Path(__file__).resolve().parents[1] / "omnicad" / "ui"
    sueltos = {}
    for nombre in ("modo_boceto", "asas_boceto", "panel_patron", "panel_transformar", "panel_simetria",
                   "transformar_boceto"):
        hallados = re.findall(r"#[0-9a-fA-F]{6}\b|QColor\(\s*\d+\s*,", (ui / f"{nombre}.py").read_text(encoding="utf-8"))
        if hallados:
            sueltos[nombre] = hallados
    assert not sueltos


