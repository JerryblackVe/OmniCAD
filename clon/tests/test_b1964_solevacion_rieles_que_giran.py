"""B-1964, B-2014 y B-2139: los rieles de la solevación, contra los volúmenes medidos en Fusion (2026-12-24)."""
import math

import pytest
from test_b1965_solevacion_rieles import CUADRADO, Pieza, _circulo, _lados, _lejos, _polar
from test_solido35_un_riel import TORO, _codo, _guardado, _volumen

from omnicad import api
from omnicad.nucleo import geometria as geo


def _helice(j=0, giro=90):
    return [_polar(10, 90 * j + giro * i / 4, 10 * i) for i in range(5)]


def _girada(perfil, rieles=1):
    """Perfiles iguales a 40 mm y rieles en hélice de 90°: la sección da un cuarto de vuelta."""
    d = Pieza()
    entidades = _circulo(10) if perfil == "circulo" else _lados([_polar(10, 90 * i) for i in range(4)])
    bocetos = [d.boceto(entidades), d.boceto(entidades, 40)]
    return d, bocetos, [d.riel(*_helice(j)) for j in range(rieles)]


@pytest.mark.parametrize(("perfil", "rieles", "fusion", "caras"), [
    ("cuadrado", 1, 7433.26, 7),     # cada esquina sigue a la de enfrente: 5 lados, como Fusion
    ("circulo", 1, 9007.61, 3),
    ("cuadrado", 4, 7996.95, 6),
])
def test_b1964_un_riel_que_gira_la_seccion_como_fusion(perfil, rieles, fusion, caras):
    d, bocetos, guias = _girada(perfil, rieles)
    forma = d.solevar(bocetos, guias)
    assert geo.volumen(forma) == pytest.approx(fusion, rel=0.01)
    assert len(geo.caras(forma)) == caras


def _a_grados(perfil, giro, hueco=False):
    """Los mismos dos perfiles girados `giro` grados y un riel en hélice; con `hueco`, además un agujero de la misma forma."""
    d = Pieza()

    def entidades(g):
        radios = (10, 6) if hueco else (10,)
        return [e for r in radios for e in (_circulo(r) if perfil == "circulo" else _lados([_polar(r, g + 90 * i) for i in range(4)]))]

    return d, [d.boceto(entidades(0)), d.boceto(entidades(giro), 40)], [d.riel(*_helice(0, giro))]


@pytest.mark.parametrize(("perfil", "giro", "fusion"), [
    ("cuadrado", 44, 7257.20),       # cada esquina todavía con la suya: avanza parejo
    ("cuadrado", 45, 7778.47),       # desde acá, con la de enfrente
    ("cuadrado", -45, 7778.47),      # el espejo
    ("cuadrado", 60, 7814.68),
    ("cuadrado", 120, 6553.25),
    ("cuadrado", 130, 6178.23),
    ("cuadrado", 134, 6019.60),
    ("cuadrado", 135, 6798.83),
    ("circulo", 120, 7228.24),       # más de 90°: antes «no encierra volumen»
    ("circulo", 135, 6491.19),
])
def test_b1964_cada_angulo_como_fusion(perfil, giro, fusion):
    d, bocetos, rieles = _a_grados(perfil, giro)
    assert geo.volumen(d.solevar(bocetos, rieles)) == pytest.approx(fusion, rel=0.01)


@pytest.mark.parametrize(("giro", "antes"), [(1, 10251.42), (3, 10252.35), (5, 10253.34)])
def test_b1964_una_esquina_pegada_al_riel_no_cambia_lo_guardado(giro, antes):
    """Cuadrado → círculo, riel curvo, esquina casi sobre el riel: el tope de las esquinas corridas no toca la versión 5."""
    d = Pieza()
    en_el_lado = 10 * math.cos(math.radians(45)) / math.cos(math.radians(45 - giro))
    bocetos = [d.boceto(_lados([_polar(10, giro + 90 * i) for i in range(4)])), d.boceto(_circulo(10), 40)]
    d.solevar(bocetos, [d.riel((en_el_lado, 0, 0), (13, 0, 20), (10, 0, 40))])
    assert _volumen(_guardado(d.s.doc, 5)) == pytest.approx(antes, rel=1e-5)


@pytest.mark.parametrize(("perfil", "giro"), [("circulo", 45), ("circulo", 120), ("cuadrado", 60), ("cuadrado", 90)])
def test_b1964_el_agujero_gira_con_la_seccion(perfil, giro):
    d, bocetos, rieles = _a_grados(perfil, giro)
    lleno = geo.volumen(d.solevar(bocetos, rieles))
    d, bocetos, rieles = _a_grados(perfil, giro, hueco=True)
    areas = [p["area"] for p in d.L("get_sketch", sketch=bocetos[0])["profiles"]]
    corona = areas.index(min(areas, key=lambda a: abs(a - (64 * math.pi if perfil == "circulo" else 128))))
    d.L("loft", sketches=bocetos, profiles=[corona, corona], rails=rieles)
    assert _volumen(d.s.doc) == pytest.approx(0.64 * lleno, rel=1e-3)


def test_b1964_a_180_dice_por_que_no():
    d, bocetos, rieles = _a_grados("circulo", 180)
    r = api.llamar(d.s, "loft", {"sketches": bocetos, "rails": rieles})
    assert not r["ok"] and "A 180° la sección se cierra sobre sí misma." in r["mensaje"], r


@pytest.mark.parametrize(("cuales", "fusion", "medios"), [
    ((0, 1, 2, 3), 22620.21, [(0, 12.83, 20), (-12.83, 0, 20), (0, -12.83, 20), (12.83, 0, 20)]),
    ((0, 2), 18975.70, [(1.41, 11.41, 20), (-11.41, -1.41, 20)]),
    ((0,), 16000.0, [(2.83, 12.83, 20)]),        # el cuadrado entero se traslada
])
def test_b2014_los_lados_rectos_salen_rectos(cuales, fusion, medios):
    d, k = Pieza(), 4 / math.sqrt(2)
    bocetos = [d.boceto(_lados(CUADRADO)), d.boceto(_lados(CUADRADO), 40)]
    guias = [d.riel((x, y, 0), (x + math.copysign(k, x), y + math.copysign(k, y), 20), (x, y, 40))
             for x, y, _z in (CUADRADO[i] for i in cuales)]
    forma = d.solevar(bocetos, guias)
    assert geo.volumen(forma) == pytest.approx(fusion, rel=0.01)
    assert _lejos(geo.compuesto(geo.caras(forma)), medios) < 0.05


def _arco(radio):
    return [(40 - radio * math.cos(math.radians(t)), 0, radio * math.sin(math.radians(t))) for t in (0, 22.5, 45, 67.5, 90)]


@pytest.mark.parametrize(("guias", "fusion"), [
    ({"rails": (30, 50)}, 19687.82),
    ({"rails": (50,)}, 19593.02),
    ({"center_line": (40,)}, 19733.88),
])
def test_b2139_con_guia_la_seccion_gira_con_el_codo(guias, fusion):
    d, bocetos, _riel = _codo()
    d.L("loft", sketches=bocetos, **{k: [d.riel(*_arco(r)) for r in radios] for k, radios in guias.items()})
    assert _volumen(d.s.doc) == pytest.approx(fusion, rel=0.005)


def _editar(d, documento):
    d.s.doc = documento
    r = api.llamar(d.s, "edit_feature", {"feature": documento.operaciones[-1].id, "params": {"cadena": True}})
    assert r["ok"], r
    assert "Ahora usa las reglas de hoy: revisá la forma." in documento.resultados[-1].mensaje


def test_b1964_lo_guardado_abre_igual_y_editarlo_avisa():
    d, bocetos, guias = _girada("cuadrado")
    d.solevar(bocetos, guias)
    viejo = _guardado(d.s.doc, 5)
    assert _volumen(viejo) == pytest.approx(5333.3, rel=1e-4)
    _editar(d, viejo)
    assert _volumen(viejo) == pytest.approx(7433.26, rel=0.01)


def test_b2139_lo_guardado_abre_igual_y_editarlo_avisa():
    d, bocetos, _riel = _codo()
    d.L("loft", sketches=bocetos, rails=[d.riel(*_arco(30)), d.riel(*_arco(50))])
    viejo = _guardado(d.s.doc, 5)
    assert _volumen(viejo) == pytest.approx(19584.5, rel=1e-4)
    _editar(d, viejo)
    assert _volumen(viejo) == pytest.approx(TORO, rel=0.005)


def test_b1964_la_lamina_guardada_abre_igual_y_editarla_avisa():
    d, bocetos, guias = _girada("circulo")
    d.L("create_surface_loft", profiles=[{"sketch": b, "profile": 0} for b in bocetos], rails=guias)

    def area(documento):
        (cuerpo,) = documento.estado_final.cuerpos.values()
        return geo.area(cuerpo.forma)

    nueva = area(d.s.doc)
    receta = d.s.doc.a_dict()
    receta["operaciones"][-1]["params"]["version_solevacion"] = 5
    viejo = type(d.s.doc).desde_dict(receta)
    assert area(viejo) != pytest.approx(nueva, rel=0.005)
    _editar(d, viejo)
    assert area(viejo) == pytest.approx(nueva, rel=1e-6)


def test_b1964_un_riel_que_no_tuerce_no_cambia_la_forma_en_planos_inclinados():
    """El paso suave es solo del giro: un cono con el perfil de arriba apenas inclinado sigue recto."""
    d, c, s = Pieza(), math.cos(math.radians(2)), math.sin(math.radians(2))
    a = d.boceto(_circulo(10))
    d.L("create_sketch", plane="XY", name="B")
    d.L("draw_spline_3d", sketch="B", points=[[5 * math.cos(t) * c, 5 * math.sin(t), 40 + 5 * math.cos(t) * s]
                                               for t in (2 * math.pi * (i % 24) / 24 for i in range(25))])
    arriba = {"sketch": "B", "curve": next(iter(d.s.doc.estado_final.bocetos[d.s.paso("B").id].boceto.geo3d["curvas"]))}
    d.L("loft", sections=[{"sketch": a, "profile": 0}, arriba], rails=[d.riel((10, 0, 0), (7.5, 0, 20), (5 * c, 0, 40 + 5 * s))])
    assert _volumen(d.s.doc) == pytest.approx(_volumen(_guardado(d.s.doc, 5)), rel=0.001)
