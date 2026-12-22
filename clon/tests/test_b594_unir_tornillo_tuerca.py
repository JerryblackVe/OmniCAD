# -*- coding: utf-8 -*-
"""B-594: unir un tornillo Tr12x3 con su tuerca (filetes que se tocan) con un solape real aparte tiene que dar UN sólido y
contar el solape una sola vez. El «modo pegado primero» (SOLIDO-6, sacado) los dejaba sin fusionar: 2 sólidos y la suma."""
import pytest
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox

from omnicad import api
from omnicad.nucleo import geometria as geo


def _ok(s, nombre, **args):
    r = api.llamar(s, nombre, args)
    assert r["ok"], r
    return r["result"]


@pytest.fixture(scope="module")
def tornillo_y_tuerca():
    s = api.Sesion()
    _ok(s, "create_cylinder", height=40, radius=6, name="Tornillo")
    _ok(s, "create_thread", faces=["%CYLINDER"], body="Tornillo", thread="Tr12x3", modeled=True)
    _ok(s, "create_cylinder", height=15, radius=12, z=10, name="Tuerca")
    _ok(s, "create_cylinder", height=15, radius=4.75, z=10, name="Hueco")
    _ok(s, "boolean_operation", target="Tuerca", tools=["Hueco"], operation="cut")
    cara = next(f["id"] for f in _ok(s, "find_faces", selector="%CYLINDER", body="Tuerca")["faces"]
                if abs(f["radius"] - 4.75) < 1e-6)
    _ok(s, "create_thread", faces=[cara], body="Tuerca", thread="Tr12x3", modeled=True)
    return s.cuerpo("Tornillo").forma, s.cuerpo("Tuerca").forma


def test_unir_con_solape_real_da_un_solido_y_no_cuenta_el_solape_dos_veces(tornillo_y_tuerca):
    tornillo, tuerca = tornillo_y_tuerca
    lengueta = geo.trasladar(BRepPrimAPI_MakeBox(2, 10, 1).Shape(), (-1, -1, 25))       # se mete en el núcleo del tornillo
    herramienta = geo.booleano(tuerca, lengueta, "unir", [])
    comun = geo.volumen(geo.booleano(tornillo, herramienta, "intersecar", []))
    assert comun > 5                                                                     # el solape es real
    unido = geo.booleano(tornillo, herramienta, "unir", [])
    assert len(geo.solidos(unido)) == 1
    assert geo.es_valida(unido)
    assert geo.volumen(unido) == pytest.approx(geo.volumen(tornillo) + geo.volumen(herramienta) - comun, rel=1e-4)
