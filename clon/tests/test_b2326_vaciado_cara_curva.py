"""B-2326: Vaciado hacia adentro quitando una cara curva de costado con filo vivo dejaba la pieza recortada (piso, techo y
paredes comidos), con «ok». Media caña R20 de alto 12: queda la pieza menos todo lo que está a más de `t` de las caras que
se conservan."""

import math
import sys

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


@pytest.mark.parametrize("t", [2, pytest.param(3, marks=pytest.mark.skipif(
    sys.platform == "win32", reason="B-2337: en Windows da «falla por el empalme de 1 mm»"))])
def test_b2326_empalme_conservado_mas_chico_que_la_pared(t):
    """Tapa con empalme de 1 mm y un canto de radio 5 que se quita: la lámina del empalme no se puede engrosar más que su
    radio. El hueco es la caja interior más el cuarto de disco del canto y, sobre la altura `20 - t`, el aro que queda
    fuera de la tapa plana hasta el labio (z = 19)."""
    s = api.Sesion()
    _ok(s, "create_box", length=40, width=30, height=20, anchor="corner")
    _ok(s, "fillet", edges=[_ok(s, "find_edges", body="Cuerpo1", selector="|Z")["edges"][0]["id"]], radius=5)
    _ok(s, "fillet", edges=[e["id"] for e in _ok(s, "find_edges", body="Cuerpo1", selector=">Z")["edges"]], radius=1)
    antes = geo.volumen_exacto(s.cuerpo("Cuerpo1").forma)
    curva = max(_ok(s, "find_faces", body="Cuerpo1", selector="%CYLINDER")["faces"], key=lambda c: c["area"])["id"]
    _ok(s, "shell", body="Cuerpo1", faces=[curva], thickness=t, direction="inside", tangent_chain=False)
    cuarto = math.pi * 25 / 4
    hueco = ((40 - 2 * t) * (30 - 2 * t) + cuarto - (5 - t) ** 2) * (20 - 2 * t) + math.pi * 9 / 4 * (t - 1)
    assert geo.volumen_exacto(s.cuerpo("Cuerpo1").forma) == pytest.approx(antes - hueco, rel=1e-6)


def test_b2326_chaflan_de_canto_redondo_no_queda_sin_pared():
    """El núcleo engrosa al revés la cara cónica del chaflán: sin mirar el lado, faltaba pared ahí y daba 8362,15. El
    valor se comprobó aparte, punto por punto."""
    s = api.Sesion()
    _ok(s, "create_box", length=40, width=30, height=20, anchor="corner")
    _ok(s, "fillet", edges=[_ok(s, "find_edges", body="Cuerpo1", selector="|Z")["edges"][0]["id"]], radius=8)
    _ok(s, "chamfer", edges=[e["id"] for e in _ok(s, "find_edges", body="Cuerpo1", selector=">Z")["edges"]], distance=1)
    curva = _ok(s, "find_faces", body="Cuerpo1", selector="%CYLINDER")["faces"][0]["id"]
    _ok(s, "shell", body="Cuerpo1", faces=[curva], thickness=2, direction="inside", tangent_chain=False)
    assert geo.volumen_exacto(s.cuerpo("Cuerpo1").forma) == pytest.approx(8449.79, abs=0.05)


def test_b2326_borde_de_agujero_que_el_nucleo_no_corta():
    """Media caña con un agujero, quitando el agujero: el núcleo no descontaba el fondo de la capa (superficies que
    coinciden) sin avisar. Queda la pieza menos el segmento de radio 18 desde x = 2, sin el agujero, en 8 de alto."""
    s = api.Sesion()
    _ok(s, "sketch_from_spec", plane="XY", name="S", entities=[
        {"type": "arc", "start": [0, -20], "mid": [20, 0], "end": [0, 20]},
        {"type": "line", "start": [0, 20], "end": [0, -20]}])
    _ok(s, "extrude", sketch="S", distance=12)
    _ok(s, "create_cylinder", radius=2, height=30, x=8, z=-5, operation="cut")
    forma = s.cuerpo("Cuerpo1").forma
    agujero = min((c for c in geo.caras(forma) if BRepAdaptor_Surface(c).GetType() == GeomAbs_Cylinder), key=geo.area)
    hueca = solidos_modificar._cascara_con_labio(forma, [agujero], -2, GeomAbs_Intersection)
    hueco = (324 * math.acos(2 / 18) - 2 * math.sqrt(320) - 4 * math.pi) * 8
    assert geo.volumen_exacto(hueca) == pytest.approx(math.pi * 196 * 12 - hueco, rel=1e-6)


def test_b2337_ranura_con_empalme_chico_no_pierde_la_tapa_junto_a_la_boca():
    """Ranura de 30 + 2 × R10, alto 12, empalme 0,5 arriba, sin un extremo redondo, pared 2: la boca no afina la tapa
    (daba 5039,5). El hueco es, en 8 de alto, el medio disco R8 del otro extremo, el tramo recto y lo que entra en el
    extremo quitado."""
    s = api.Sesion()
    _ok(s, "sketch_from_spec", plane="XY", name="S", entities=[
        {"type": "arc", "start": [15, -10], "mid": [25, 0], "end": [15, 10]},
        {"type": "line", "start": [15, 10], "end": [-15, 10]},
        {"type": "arc", "start": [-15, 10], "mid": [-25, 0], "end": [-15, -10]},
        {"type": "line", "start": [-15, -10], "end": [15, -10]}])
    _ok(s, "extrude", sketch="S", distance=12)
    _ok(s, "fillet", edges=[e["id"] for e in _ok(s, "find_edges", body="Cuerpo1", selector=">Z")["edges"]], radius=0.5)
    antes = geo.volumen_exacto(s.cuerpo("Cuerpo1").forma)
    punta = max(_ok(s, "find_faces", body="Cuerpo1", selector="%CYLINDER")["faces"],
                key=lambda c: (c["area"] > 40, c["center"][0]))["id"]
    _ok(s, "shell", body="Cuerpo1", faces=[punta], thickness=2, direction="inside", tangent_chain=False)
    hueco = (32 * math.pi + 480 + 48 + 100 * math.asin(0.8)) * 8
    assert geo.volumen_exacto(s.cuerpo("Cuerpo1").forma) == pytest.approx(antes - hueco, rel=1e-6)


def test_b2337_caja_con_empalme_de_medio_milimetro_se_vacia():
    """Daba «queda un lado sin vaciar». El hueco es la caja interior menos lo que su esquina asoma del canto quitado."""
    s = api.Sesion()
    _ok(s, "create_box", length=40, width=30, height=20, anchor="corner")
    _ok(s, "fillet", edges=[_ok(s, "find_edges", body="Cuerpo1", selector="|Z")["edges"][0]["id"]], radius=5)
    _ok(s, "fillet", edges=[e["id"] for e in _ok(s, "find_edges", body="Cuerpo1", selector=">Z")["edges"]], radius=0.5)
    antes = geo.volumen_exacto(s.cuerpo("Cuerpo1").forma)
    curva = max(_ok(s, "find_faces", body="Cuerpo1", selector="%CYLINDER")["faces"], key=lambda c: c["area"])["id"]
    _ok(s, "shell", body="Cuerpo1", faces=[curva], thickness=1, direction="inside", tangent_chain=False)
    asoma = 4 - 12.5 * (math.asin(0.8) - math.asin(0.6))
    assert geo.volumen_exacto(s.cuerpo("Cuerpo1").forma) == pytest.approx(antes - (38 * 28 - asoma) * 18, rel=1e-6)
