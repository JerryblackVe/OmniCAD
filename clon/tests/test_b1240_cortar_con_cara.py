# -*- coding: utf-8 -*-
"""B-1240: cortar o unir un sólido con una cara daba «falló en el kernel» (OpenCascade no opera un sólido contra algo sin
volumen) y Combinar › Intersecar lo dejaba reducido a una cara, sin avisar. Como Fusion, Combinar un sólido pide
herramientas sólidas; para partirlo con una superficie está Dividir cuerpo."""
import pytest

from omnicad import api, sdk
from omnicad.nucleo import geometria as geo


def _cara():
    return sdk.geo.cara_plana([(-5, -5), (25, -5), (25, 25), (-5, 25)], "XY", 5)     # atraviesa la caja a media altura


@pytest.mark.parametrize("operacion, al_reves", [("cortar", False), ("unir", False), ("unir", True)])
def test_booleano_solido_y_cara_da_un_error_claro(operacion, al_reves):
    pieza, cara = geo.caja(20, 20, 10), _cara()
    with pytest.raises(geo.ErrorGeometria, match="no tiene volumen.*Dividir cuerpo"):
        sdk.geo.booleano(*((cara, pieza) if al_reves else (pieza, cara)), operacion)


def test_booleano_recortar_una_cara_con_un_solido_sigue_andando():
    pieza, cara = geo.caja(20, 20, 10), _cara()                                        # la cara: 900 mm², 400 adentro
    assert geo.area(geo.booleano(cara, pieza, "cortar")) == pytest.approx(500)
    assert geo.area(geo.booleano(pieza, cara, "intersecar")) == pytest.approx(400)


def _caja_y_superficie():
    s = api.Sesion()
    r = api.llamar(s, "create_box", {"length": 20, "width": 20, "height": 10})
    assert r["ok"], r
    r = api.llamar(s, "offset_surface", {"faces": ">Z", "distance": -5, "body": "Cuerpo1"})
    assert r["ok"], r
    return s


def _volumenes(s):
    return [geo.volumen(c.forma) for c in s.doc.estado_final.cuerpos.values() if geo.solidos(c.forma)]


@pytest.mark.parametrize("operacion", ["cut", "join", "intersect"])
def test_combinar_un_solido_con_una_superficie_avisa_y_no_lo_toca(operacion):
    s = _caja_y_superficie()
    r = api.llamar(s, "boolean_operation", {"target": "Cuerpo1", "tools": ["Cuerpo2"], "operation": operacion})
    assert not r["ok"] and "Cuerpo2 es una superficie" in r["mensaje"] and "Dividir cuerpo" in r["mensaje"], r
    assert len(s.doc.estado_final.cuerpos) == 2 and _volumenes(s) == [pytest.approx(4000)]


def test_el_camino_que_indica_el_error_parte_el_solido():
    s = _caja_y_superficie()
    r = api.llamar(s, "split_body", {"body": "Cuerpo1", "tool": "Cuerpo2"})
    assert r["ok"], r
    assert sorted(_volumenes(s)) == [pytest.approx(2000), pytest.approx(2000)]
