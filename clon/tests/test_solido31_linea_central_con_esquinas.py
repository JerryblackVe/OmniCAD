"""SOLIDO-31 (B-2013): perfil con esquinas y línea central muy curva. Las esquinas se emparejaban con la de al lado y la
pieza salía retorcida sin aviso. La meta es la de un círculo en la misma línea, a escala de área."""
import math

import pytest

from omnicad.api import llamar
from omnicad.nucleo import geometria as geo
from test_solido23_solevacion_receta_vieja import _perfil
from test_solido26_linea_central_muy_curva import _arco, _correr, _ok, _solevar


def _lados(puntos):
    return [{"type": "line", "start": list(a), "end": list(b)}
            for a, b in zip(puntos, puntos[1:] + puntos[:1], strict=True)]


def _rect(ancho, alto, giro=0.0):
    c, s = math.cos(math.radians(giro)), math.sin(math.radians(giro))
    esquinas = [(ancho / 2, alto / 2), (-ancho / 2, alto / 2), (-ancho / 2, -alto / 2), (ancho / 2, -alto / 2)]
    return _lados([(x * c - y * s, x * s + y * c) for x, y in esquinas])


HEXAGONO = _lados([(10 * math.cos(math.radians(60 * i)), 10 * math.sin(math.radians(60 * i))) for i in range(6)])


def _con_perfiles(abajo, arriba, flecha):
    """La sesión de SOLIDO-26 con `abajo` y `arriba` (listas de entidades) en lugar de los círculos."""
    sesion, params = _solevar((10,), (10,), _arco(flecha))
    for i, (z, entidades) in enumerate(zip((0, 40), (abajo, arriba), strict=True)):
        plano = "XY" if not z else _ok(sesion, "create_construction_plane", plane="XY", offset=z)["plane"]["id"]
        params["secciones"][i] = _perfil(sesion, _ok(sesion, "sketch_from_spec", plane=plano, entities=entidades)["sketch"]["id"])
    return sesion, params


@pytest.mark.parametrize("perfil,area,flecha", [(_rect(16, 16), 256.0, 20), (_rect(20, 8), 160.0, 12),
                                                (HEXAGONO, 150 * math.sqrt(3), 25)],
                         ids=["cuadrado", "rectangulo", "hexagono"])
def test_b2013_con_esquinas_no_sale_retorcida(perfil, area, flecha):
    circulo = geo.volumen(_correr(*_solevar((8,), (8,), _arco(flecha)))) / (64 * math.pi)
    forma = _correr(*_con_perfiles(perfil, perfil, flecha))
    assert geo.volumen(forma) == pytest.approx(area * circulo, rel=3e-3)


@pytest.mark.parametrize("abajo,arriba", [(_rect(16, 16), _rect(16, 16, 45)),
                                          (_lados([(10, 0), (-5, 8.66), (-5, -8.66)]),
                                           _lados([(5, 8.66), (-10, 0), (5, -8.66)]))],
                         ids=["cuadrado_45", "triangulo_60"])
def test_b2013_un_giro_a_proposito_no_es_retorcida(abajo, arriba):
    assert geo.volumen(_correr(*_con_perfiles(abajo, arriba, 20))) > 0


def _lente(giro):
    """Dos arcos entre dos esquinas: emparejadas como sea, a 90° quedan cruzadas."""
    c, s = math.cos(math.radians(giro)), math.sin(math.radians(giro))
    def en(x, y):
        return [x * c - y * s, x * s + y * c]
    return [{"type": "arc", "start": en(10, 0), "mid": en(0, 3), "end": en(-10, 0)},
            {"type": "arc", "start": en(-10, 0), "mid": en(0, -3), "end": en(10, 0)}]


def test_b2013_si_sale_retorcida_es_un_error():
    sesion, params = _con_perfiles(_lente(0), _lente(90), 20)
    r = llamar(sesion, "run_operation", {"type": "solevacion", "params": params})
    assert not r["ok"] and "retorcida" in r["mensaje"], r
    assert len(r["mensaje"].splitlines()) == 1
