"""B-2326: Vaciado hacia adentro quitando una cara curva de costado con filo vivo dejaba la pieza recortada (piso, techo y
paredes comidos), con «ok». Media caña R20 de alto 12: queda la pieza menos todo lo que está a más de `t` de las caras que
se conservan."""

import math

import pytest
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.GeomAbs import GeomAbs_Cylinder, GeomAbs_Intersection

from omnicad import api
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import solidos_modificar


def _ok(s, herramienta, **args):
    r = api.llamar(s, herramienta, args)
    assert r["ok"], r
    return r["result"]


@pytest.mark.parametrize("t", [1, 2])
def test_b2326_media_cana_sin_la_cara_curva(t):
    s = api.Sesion()
    _ok(s, "sketch_from_spec", plane="XY", name="S", entities=[
        {"type": "arc", "start": [0, -20], "mid": [20, 0], "end": [0, 20]},
        {"type": "line", "start": [0, 20], "end": [0, -20]}])
    _ok(s, "extrude", sketch="S", distance=12)
    curva = _ok(s, "find_faces", body="Cuerpo1", selector="%CYLINDER")["faces"][0]["id"]
    _ok(s, "shell", body="Cuerpo1", faces=[curva], thickness=t, direction="inside", tangent_chain=False)
    hueco = (400 * math.acos(t / 20) - t * math.sqrt(400 - t * t)) * (12 - 2 * t)     # segmento x > t, por el alto libre
    forma = s.cuerpo("Cuerpo1").forma
    assert geo.es_valida(forma)
    assert geo.volumen_exacto(forma) == pytest.approx(math.pi * 200 * 12 - hueco, rel=1e-6)


def test_b2326_caja_con_un_canto_redondo_no_pierde_la_tapa():
    """Antes la tapa y el fondo quedaban abiertos sobre el canto (8680,6). El hueco es la caja interior más el cuarto de
    disco del canto."""
    s = api.Sesion()
    _ok(s, "create_box", length=40, width=30, height=20, anchor="corner")
    _ok(s, "fillet", edges=[_ok(s, "find_edges", body="Cuerpo1", selector="|Z")["edges"][0]["id"]], radius=5)
    curva = _ok(s, "find_faces", body="Cuerpo1", selector="%CYLINDER")["faces"][0]["id"]
    _ok(s, "shell", body="Cuerpo1", faces=[curva], thickness=2, direction="inside", tangent_chain=False)
    cuarto = math.pi * 25 / 4
    assert geo.volumen_exacto(s.cuerpo("Cuerpo1").forma) == pytest.approx(
        24000 - (25 - cuarto) * 20 - (36 * 26 + cuarto - 9) * 16, rel=1e-6)


def test_b2326_muesca_chica_en_una_pieza_grande():
    """La muesca de 5,4 mm³ en 24 litros también cuenta: no alcanza con mirar la proporción del volumen. Se llama a la vía
    directo porque con 0,5 mm el kernel resuelve solo."""
    s = api.Sesion()
    _ok(s, "create_box", length=400, width=300, height=200, anchor="corner")
    _ok(s, "fillet", edges=[_ok(s, "find_edges", body="Cuerpo1", selector="|Z")["edges"][0]["id"]], radius=5)
    forma = s.cuerpo("Cuerpo1").forma
    curva = next(c for c in geo.caras(forma) if BRepAdaptor_Surface(c).GetType() == GeomAbs_Cylinder)
    hueca = solidos_modificar._cascara_con_labio(forma, [curva], -0.5, GeomAbs_Intersection)
    cuarto = math.pi * 25 / 4
    assert geo.volumen_exacto(hueca) == pytest.approx(
        24e6 - (25 - cuarto) * 200 - (399 * 299 + cuarto - 4.5 ** 2) * 199, abs=0.1)
