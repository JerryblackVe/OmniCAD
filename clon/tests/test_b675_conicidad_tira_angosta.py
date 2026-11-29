"""B-675: una tira angosta junto a un perfil vecino se extruye con inclinación negativa y se une a la base."""
import pytest

from omnicad import api
from omnicad.nucleo import geometria as geo


def _ok(sesion, herramienta, **argumentos):
    respuesta = api.llamar(sesion, herramienta, argumentos)
    assert respuesta["ok"], respuesta
    return respuesta["result"]


def _boceto(sesion, x):
    _ok(sesion, "create_sketch")
    _ok(sesion, "draw_rectangle", x1=0, y1=0, x2=30, y2=20)
    _ok(sesion, "draw_line", start_x=x, start_y=0, end_x=x, end_y=20)


@pytest.mark.parametrize("x", [1, 2])
def test_b675_tira_angosta_con_inclinacion_negativa(x):
    sesion = api.Sesion()
    _boceto(sesion, x)
    # Antes DraftAngle fallaba en la tira: se cerraba antes de la distancia con su pared compartida fija.
    resultado = _ok(sesion, "extrude", sketch="Boceto1", profile="all", distance=10, taper_angle=-20)
    cuerpos = [sesion.cuerpo(c["id"]).forma for c in resultado["bodies_created"]]
    assert len(cuerpos) == 2 and all(geo.es_valida(c) for c in cuerpos)
    # Igual que la región entera inclinada (la pared común no se inclina).
    assert sum(geo.volumen_exacto(c) for c in cuerpos) == pytest.approx(4356.781, rel=1e-5)


def test_b675_unir_a_la_base_deja_un_solo_solido():
    sesion = api.Sesion()
    _ok(sesion, "create_box", length=30, width=20, height=5, x=0, y=0, z=-5, anchor="corner")
    _boceto(sesion, 2)
    _ok(sesion, "extrude", sketch="Boceto1", profile="all", distance=10, taper_angle=-20, operation="join")
    cuerpos = list(sesion.doc.estado_final.cuerpos.values())
    assert len(cuerpos) == 1
    forma = cuerpos[0].forma
    assert geo.es_valida(forma) and len(geo.solidos(forma)) == 1
    assert geo.volumen_exacto(forma) == pytest.approx(3000 + 4356.781, rel=1e-5)
