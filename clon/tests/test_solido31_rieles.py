"""SOLIDO-31 (B-2016): la solevación con rieles admite Empalme chico y Vaciado."""
import pytest

from omnicad.nucleo import geometria as geo
from test_b1965_solevacion_rieles import Pieza, _polar
from test_solido31_rieles_viejos import _con_rieles, _cuerpo


@pytest.mark.parametrize("angulos,medios,radio", [((0, 180), (16, 10), 0.5), ((0, 180), (16, 10), 1),
                                                  ((0, 90, 180, 270), (16,) * 4, 0.5)])
def test_b2016_empalme_chico_sobre_una_pieza_con_rieles(angulos, medios, radio):
    d = _con_rieles(angulos, medios)
    antes = geo.volumen_exacto(_cuerpo(d.s.doc))
    d.L("fillet", body="Cuerpo1", edges="<Z", radius=radio)
    assert 0 < antes - geo.volumen_exacto(_cuerpo(d.s.doc)) < 40 * radio ** 2


@pytest.mark.parametrize("angulos,medios,arriba", [((0, 180), (16, 10), None), ((0, 120, 240), (16, 10, 10), None),
                                                  ((0, 180), (16, 16), None)])
def test_b2016_vaciado_de_1_mm_sobre_una_pieza_con_rieles(angulos, medios, arriba):
    d = _con_rieles(angulos, medios, arriba)
    antes = geo.volumen_exacto(_cuerpo(d.s.doc))
    d.L("shell", body="Cuerpo1", faces=">Z", thickness=1)
    assert 0.1 * antes < geo.volumen_exacto(_cuerpo(d.s.doc)) < 0.3 * antes


def test_b2016_vaciado_del_cuadrado_con_rieles_en_las_esquinas():
    d = Pieza()
    lado = [{"type": "rectangle", "center": [0, 0], "width": 20, "height": 20}]
    esquina = 10 * 2 ** 0.5
    d.solevar([d.boceto(lado), d.boceto(lado, 40)],
              [d.riel(_polar(esquina, g), _polar(esquina + 4, g, 20), _polar(esquina, g, 40)) for g in (45, 135, 225, 315)])
    antes = geo.volumen_exacto(_cuerpo(d.s.doc))
    d.L("shell", body="Cuerpo1", faces=">Z", thickness=1)
    assert 0.1 * antes < geo.volumen_exacto(_cuerpo(d.s.doc)) < 0.3 * antes
