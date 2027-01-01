# -*- coding: utf-8 -*-
"""B-2444: «Clase» ofrece solo las del lado de la cara (antes: 6g en un agujero, y al elegirla, error)."""
from omnicad.ui.comandos import CATALOGO

from test_b2438_rosca_tamano_visible import _cara, _detalle, ventana  # noqa: F401 — la misma ventana


def _clases(q, clave="clase_iso_metrica"):
    w = q.widgets[clave]
    return [w.itemData(i) for i in range(w.count())]


def test_en_agujero_solo_las_interiores_y_en_eje_las_exteriores(ventana):  # noqa: F811
    q = ventana.ejecutar_comando(CATALOGO["rosca"]())
    q.set_valor("caras", [_cara(ventana, "eje", 10)])
    _detalle(q)
    assert set(_clases(q)) == {"auto", "", "6g", "4g6g"}
    q.set_valor("clase_iso_metrica", "6g")
    q.set_valor("caras", [_cara(ventana, "tubo", 9)])       # cambia de lado: la elegida ya no vale, vuelve a Automática
    _detalle(q)
    assert set(_clases(q)) == {"auto", "", "6H"}
    assert q.valores["clase_iso_metrica"] == "auto"
    q.set_valor("caras", [_cara(ventana, "eje", 10), _cara(ventana, "tubo", 9)])     # una de cada lado
    _detalle(q)
    assert _clases(q) == ["auto", ""]


def test_la_tarjeta_agujero_no_ofrece_clases_de_eje(ventana):  # noqa: F811
    q = ventana.ejecutar_comando(CATALOGO["agujero"]())
    q.set_valor("rosca", "cosmetica")
    q.set_valor("rosca_modelada", True)
    _detalle(q)
    assert set(_clases(q)) == {"auto", "", "6H"}
