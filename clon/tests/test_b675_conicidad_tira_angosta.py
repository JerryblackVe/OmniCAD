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


def _perfil_concavo(sesion, lados=21):
    """Perfil cóncavo con una muesca en V y el borde de arriba partido en colineales (la región de 21 lados de
    la galería 115524)."""
    puntos = [(0, 0), (40, 0), (40, 30), (24, 30), (20, 22), (16, 30)]
    tranche = lados - 6
    puntos += [(16 * i / tranche, 30) for i in range(tranche - 1, 0, -1)]
    puntos += [(0, 30)]
    assert len(puntos) == lados
    for a, b in zip(puntos, puntos[1:] + puntos[:1], strict=True):
        _ok(sesion, "draw_line", start_x=a[0], start_y=a[1], end_x=b[0], end_y=b[1])


def test_b675_perfil_concavo_de_21_lados_con_inclinacion_negativa():
    """B-675: con −25° el perfil cóncavo de 21 lados de la galería 115524 ya no deja un sólido inválido: el kernel
    no desmoldea un perfil con muchas aristas, así que la inclinación se arma con el perfil desfado."""
    sesion = api.Sesion()
    _ok(sesion, "create_sketch")
    _perfil_concavo(sesion)
    resultado = _ok(sesion, "extrude", sketch="Boceto1", profile="all", distance=10, taper_angle=-25)
    cuerpos = [sesion.cuerpo(c["id"]).forma for c in resultado["bodies_created"]]
    assert len(cuerpos) == 1 and geo.es_valida(cuerpos[0])
    # El volumen es el del tronco entre el perfil y su desfase de 10·tan 25° (4,663 mm).
    assert geo.volumen_exacto(cuerpos[0]) == pytest.approx(8419.844, rel=1e-4)


def test_b675_cuando_el_perfil_se_cierra_el_error_es_claro():
    """B-675: si la inclinación cierra el perfil (la muesca angosta se achica antes que la pieza), el error dice
    qué pasó y cuánto hay que bajar, en vez de un «sólido inválido» del kernel."""
    sesion = api.Sesion()
    _ok(sesion, "create_sketch")
    puntos = [(0, 0), (40, 0), (40, 30), (23, 30), (20, 20), (17, 30), (0, 30)]
    for a, b in zip(puntos, puntos[1:] + puntos[:1], strict=True):
        _ok(sesion, "draw_line", start_x=a[0], start_y=a[1], end_x=b[0], end_y=b[1])
    respuesta = api.llamar(sesion, "extrude", {"sketch": "Boceto1", "profile": "all", "distance": 10, "taper_angle": -25})
    assert not respuesta["ok"]
    assert "sólido inválido" not in respuesta["mensaje"]
    assert "inclinación" in respuesta["mensaje"] and "Bajá la distancia" in respuesta["mensaje"]
    assert not sesion.doc.estado_final.cuerpos

