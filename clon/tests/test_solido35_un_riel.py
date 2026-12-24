"""SOLIDO-35: un solo riel que dobla o gira (B-1967, B-1964)."""
import math

import pytest
from test_b1965_solevacion_rieles import CUADRADO, Pieza, _circulo, _lados, _polar

from omnicad import api
from omnicad.nucleo import aislado
from omnicad.nucleo import geometria as geo
from omnicad.nucleo.superficies import TORCIDA_POR_RIEL
from omnicad.timeline.documento import Documento

TORO = math.pi * 100 * 40 * math.pi / 2        # codo exacto: radio 10 sobre un eje de radio 40, 90°


def _codo(angulos=(0, 22.5, 45, 67.5, 90), perfil=None, al_reves=False):
    """Perfiles perpendiculares entre sí y un riel por afuera, de radio 50."""
    d = Pieza()
    a = d.boceto(perfil or _circulo(10))
    d.L("create_construction_plane", plane="YZ", offset=40, name="Arriba")
    arriba = [{"type": "circle", "center": [0, 40], "radius": 10}]
    d.L("sketch_from_spec", plane="Arriba", name="B", entities=arriba)
    puntos = [(40 - 50 * math.cos(math.radians(t)), 0, 50 * math.sin(math.radians(t))) for t in angulos]
    return d, [a, "B"], d.riel(*(puntos[::-1] if al_reves else puntos))


def _volumen(documento):
    (cuerpo,) = documento.estado_final.cuerpos.values()
    assert geo.es_valida(cuerpo.forma)
    return geo.volumen(cuerpo.forma)


def _guardado(documento, version):
    receta = documento.a_dict()
    for op in receta["operaciones"]:
        if op["tipo"] == "solevacion":
            op["params"]["version_solevacion"] = version
    return Documento.desde_dict(receta)


@pytest.mark.parametrize("al_reves", [False, True])
def test_b1967_un_codo_con_un_riel_da_el_volumen_de_fusion(al_reves):
    d, bocetos, riel = _codo(al_reves=al_reves)
    d.solevar(bocetos, [riel])
    assert _volumen(d.s.doc) == pytest.approx(19593.02, rel=0.005)   # Fusion (B-2139): algo menos que el toro exacto


def test_b1967_el_agujero_gira_con_la_seccion():
    d = Pieza()
    anillo = _circulo(10) + _circulo(6)
    a = d.boceto(anillo)
    d.L("create_construction_plane", plane="YZ", offset=40, name="Arriba")
    d.L("sketch_from_spec", plane="Arriba", name="B",
        entities=[{"type": "circle", "center": [0, 40], "radius": r} for r in (10, 6)])
    riel = d.riel(*[(40 - 50 * math.cos(math.radians(t)), 0, 50 * math.sin(math.radians(t))) for t in (0, 22.5, 45, 67.5, 90)])
    areas = [p["area"] for p in d.L("get_sketch", sketch=a)["profiles"]]
    corona = min(range(2), key=lambda i: abs(areas[i] - math.pi * 64))
    d.L("loft", sketches=[a, "B"], profiles=[corona, corona], rails=[riel])
    assert _volumen(d.s.doc) == pytest.approx(TORO * 0.64, rel=0.005)


def test_b1967_un_codo_en_u_con_un_riel():
    """Los dos perfiles en el mismo plano: la sección da media vuelta siguiendo el riel."""
    d = Pieza()
    a = d.boceto([{"type": "circle", "center": [-50, 0], "radius": 10}])
    b = d.boceto([{"type": "circle", "center": [50, 0], "radius": 10}])
    riel = d.riel(*[(-60 * math.cos(math.radians(t)), 0, 60 * math.sin(math.radians(t))) for t in range(0, 181, 30)])
    d.solevar([a, b], [riel])
    assert _volumen(d.s.doc) == pytest.approx(math.pi * 100 * 50 * math.pi, rel=0.01)


def test_b1967_tres_perfiles_sobre_el_codo():
    d, (a, b), riel = _codo()
    c = math.cos(math.radians(45))
    d.L("create_sketch", plane="XY", name="M")
    d.L("draw_spline_3d", sketch="M",
        points=[[40 - (40 - 10 * math.cos(t)) * c, 10 * math.sin(t), (40 - 10 * math.cos(t)) * c]
                for t in (2 * math.pi * (i % 24) / 24 for i in range(25))])
    medio = {"sketch": "M", "curve": next(iter(d.s.doc.estado_final.bocetos[d.s.paso("M").id].boceto.geo3d["curvas"]))}
    d.L("loft", sections=[{"sketch": a, "profile": 0}, medio, {"sketch": b, "profile": 0}], rails=[riel])
    assert _volumen(d.s.doc) == pytest.approx(TORO, rel=0.005)


@pytest.mark.parametrize("umbral", [0.0, float("inf")])     # aparte y acá: el aviso sale una sola vez
def test_b1967_un_codo_guardado_abre_igual_y_editarlo_avisa(umbral, monkeypatch):
    monkeypatch.setattr(aislado, "UMBRAL_COSTO_AISLAR_S", umbral)
    d, bocetos, riel = _codo()
    d.solevar(bocetos, [riel])
    viejo = _guardado(d.s.doc, 4)
    assert _volumen(viejo) == pytest.approx(16862.6, rel=1e-4)
    assert viejo.resultados[-1].estado == "ok", viejo.resultados[-1].mensaje
    d.s.doc = viejo
    r = api.llamar(d.s, "edit_feature", {"feature": viejo.operaciones[-1].id, "params": {"cadena": True}})
    assert r["ok"], r
    assert _volumen(d.s.doc) == pytest.approx(19593.02, rel=0.005)
    assert d.s.doc.resultados[-1].mensaje == "Ahora usa las reglas de hoy: revisá la forma."


def test_b1967_la_lamina_sigue_el_mismo_codo():
    d, (a, b), riel = _codo()
    d.L("create_surface_loft", profiles=[{"sketch": a, "profile": 0}, {"sketch": b, "profile": 0}], rails=[riel])
    (cuerpo,) = d.s.doc.estado_final.cuerpos.values()
    assert geo.area(cuerpo.forma) == pytest.approx(2 * math.pi * 10 * 40 * math.pi / 2, rel=0.005)


@pytest.mark.parametrize("giro,avisa", [(90, True), (44, True), (45, False), (20, False)])   # a 45° Fusion casi no angosta
def test_b1964_un_riel_que_tuerce_la_seccion_avisa(giro, avisa):
    d = Pieza()
    a = d.boceto(_lados(CUADRADO))
    b = d.boceto(_lados([_polar(math.hypot(10, 10), 45 + giro + 90 * i) for i in range(4)]), 40)
    riel = d.riel(*[_polar(math.hypot(10, 10), 45 + giro * i / 4, 10 * i) for i in range(5)])
    r = api.llamar(d.s, "loft", {"sketches": [a, b], "rails": [riel]})
    assert r["ok"], r
    assert any(TORCIDA_POR_RIEL in x for x in r.get("avisos", [])) is avisa, r


@pytest.mark.parametrize("grados", [200, 270])
def test_b1967_un_codo_de_mas_de_media_vuelta_gira_por_donde_va_el_riel(grados):
    d, g = Pieza(), math.radians(grados)
    a = d.boceto(_circulo(10))
    d.L("create_sketch", plane="XY", name="M")      # el perfil del final, en su plano girado
    d.L("draw_spline_3d", sketch="M",
        points=[[40 - (40 - 10 * math.cos(t)) * math.cos(g), 10 * math.sin(t), (40 - 10 * math.cos(t)) * math.sin(g)]
                for t in (2 * math.pi * (i % 24) / 24 for i in range(25))])
    fin = {"sketch": "M", "curve": next(iter(d.s.doc.estado_final.bocetos[d.s.paso("M").id].boceto.geo3d["curvas"]))}
    riel = d.riel(*[(40 - 50 * math.cos(u), 0, 50 * math.sin(u)) for u in (g * i / 12 for i in range(13))])
    d.L("loft", sections=[{"sketch": a, "profile": 0}, fin], rails=[riel])
    assert _volumen(d.s.doc) == pytest.approx(math.pi * 100 * 40 * g, rel=0.005)
