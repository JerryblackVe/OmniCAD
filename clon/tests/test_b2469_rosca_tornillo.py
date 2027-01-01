# -*- coding: utf-8 -*-
"""B-2469: la tarjeta Rosca dice para qué tornillo es y avisa si en ese agujero el tornillo de la medida pasa de largo."""
from omnicad.nucleo.solidos_crear_roscas import datos_rosca
from omnicad.ui.comandos import CATALOGO

from test_b2438_rosca_tamano_visible import _cara, _detalle, ventana  # noqa: F401 — la misma ventana

AVISO = "⚠ El M20 pasa de largo.\nUsá un agujero de 17,5 mm."


def _abrir(v, diametro_agujero):
    from omnicad import api
    assert api.llamar(v.sesion_de_prueba, "create_cylinder", {"radius": 20, "height": 30, "x": 150, "name": "a"})["ok"]
    assert api.llamar(v.sesion_de_prueba, "create_hole", {"face": "%PLANE and >Z", "diameter": diametro_agujero,
                                                          "body": "a", "through_all": True, "points": [[150, 0, 30]]})["ok"]
    q = v.ejecutar_comando(CATALOGO["rosca"]())
    q.set_valor("caras", [_cara(v, "a", diametro_agujero / 2)])
    return q


def test_agujero_justo_de_m20_avisa_que_pasa_de_largo(ventana):  # noqa: F811
    q = _abrir(ventana, 20)
    lineas = _detalle(q).splitlines()
    assert lineas == ["Automático: M22x2.5", "Para un tornillo M22.", *AVISO.splitlines()]
    assert all(len(x) <= 45 for x in lineas)
    assert datos_rosca("M20")["broca"] == 17.5
    q.set_valor("tam_iso_metrica", "M20")       # elegida M20 y modelada: el agujero se achica, ya no pasa
    assert "Para un tornillo M20." in _detalle(q) and "largo" not in _detalle(q)
    q.set_valor("modelada", False)             # la cosmética no toca el agujero: sigue pasando
    assert AVISO in _detalle(q)


def test_agujero_para_roscar_m20_y_eje_no_avisan(ventana):  # noqa: F811
    q = _abrir(ventana, 17.5)
    assert _detalle(q).splitlines() == ["Automático: M20x2.5", "Para un tornillo M20."]
    q.set_valor("caras", [_cara(ventana, "eje", 10)])
    assert _detalle(q).splitlines() == ["Automático: M20x2.5", "Para una tuerca M20."]
    q.set_valor("tipo_rosca", "trapezoidal")   # no es de tornillo métrico: no se inventa nada
    assert "Para" not in _detalle(q)
