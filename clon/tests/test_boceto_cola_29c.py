"""Lote 29C del carril Reparar."""

import pytest
from omnicad import api
from omnicad.restricciones import Boceto, resolver
from omnicad.restricciones.boceto_entidades import ArcoElipse


def _pedir(s, herramienta, **a):
    r = api.llamar(s, herramienta, a)
    assert r["ok"], r
    return r


@pytest.mark.parametrize("horizontal", [True, False])
def test_espejar_con_cotas_horizontales_y_verticales_no_se_deshace(horizontal):
    b = Boceto()
    abajo, derecha, *_ = b.agregar_rectangulo((10, 5), (40, 25))
    ids = [b.agregar_cota("distancia_h", [abajo], 30), b.agregar_cota("distancia_v", [derecha], 20)]
    sx, sy = (-1, 1) if horizontal else (1, -1)
    espejado = {p.id: (sx * p.x, sy * p.y) for p in b.puntos.values()}
    b.reflejar(list(b.curvas), (0, 0), horizontal)
    resolver(b, dict(zip(ids, (30.0, 20.0), strict=True)))
    assert {p.id: (p.x, p.y) for p in b.puntos.values()} == {i: pytest.approx(q, abs=1e-6) for i, q in espejado.items()}


def test_espejar_una_cota_entre_puntos_cambia_su_signo_y_por_api_queda():
    s = api.Sesion()
    _pedir(s, "create_sketch", plane="XY", name="B")
    r = _pedir(s, "draw_line", sketch="B", start_x=10, start_y=0, end_x=30, end_y=8)["result"]
    _pedir(s, "add_dimension", sketch="B", type="horizontal", entities=r["points"], value=20)
    _pedir(s, "transform_sketch", sketch="B", mirror="horizontal", center_x=0, center_y=0)
    puntos = {p["id"]: (p["x"], p["y"]) for p in _pedir(s, "get_sketch", sketch="B")["result"]["points"]}
    assert [puntos[i] for i in r["points"]] == [pytest.approx(q, abs=1e-6) for q in ((-10, 0), (-30, 8))]


@pytest.mark.parametrize("horizontal", [True, False])
@pytest.mark.parametrize("tipo", ["elipse", "arco_elipse"])
def test_b1681_espejar_un_ovalo_deja_cada_punto_de_la_copia_en_su_espejo(tipo, horizontal):
    b = Boceto()
    if tipo == "elipse":
        madre = b.agregar_elipse((10, 5), (30, 5), 8)
    else:
        c, m, pi, pf = (b._punto(p) for p in ((10, 5), (30, 5), (30, 5), (10, 13)))      # un cuarto, como lo deja Recortar
        madre = b._agregar_curva(ArcoElipse(b._nuevo_id(), c, m, 8, pi, pf))
    b.desfasar(madre, 1.0)
    sx, sy = (-1, 1) if horizontal else (1, -1)
    espejado = {p.id: (sx * p.x, sy * p.y) for p in b.puntos.values()}
    b.reflejar(list(b.curvas), (0, 0), horizontal)
    resolver(b, {k: 1.0 for k in b.cotas})
    assert {p.id: (p.x, p.y) for p in b.puntos.values()} == {i: pytest.approx(q, abs=1e-6) for i, q in espejado.items()}
