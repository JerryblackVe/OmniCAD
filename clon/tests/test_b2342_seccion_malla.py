# -*- coding: utf-8 -*-
"""B-2342: el Análisis de sección corta las mallas con su tapa, solas y al lado de un sólido; antes decía «El plano no
corta el cuerpo» y, al elegir la malla, tiraba un TypeError en inglés."""
import numpy as np
import pytest

from omnicad import api
from omnicad.timeline import analisis_vista as av


def _llamar(sesion, nombre, **argumentos):
    r = api.llamar(sesion, nombre, argumentos)
    assert r["ok"], r
    return r["result"]


def _sesion(con_solido=False):
    """Caja de 10³ convertida en malla y, si se pide, un sólido de 10³ al lado (x = 30)."""
    s = api.Sesion()
    cid = _llamar(s, "create_box", length=10, width=10, height=10)["bodies_created"][0]["id"]
    malla = _llamar(s, "tessellate", bodies=cid, keep_original=False)["bodies_created"][0]["id"]
    if con_solido:
        _llamar(s, "create_box", length=10, width=10, height=10, x=30)
    return s, malla


def _area_de_tapas(datos):
    tris = [np.asarray(c[1], float).reshape(-1, 3, 3) for c in datos["capas"] if c[0] == "tris"]
    return sum(np.linalg.norm(np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]), axis=1).sum() / 2 for t in tris)


@pytest.mark.parametrize("con_solido,elegida,area", [(False, False, 100), (False, True, 100), (True, False, 200),
                                                      (True, True, 100)])
def test_la_malla_se_corta_con_su_tapa(con_solido, elegida, area):
    s, malla = _sesion(con_solido)
    params = {"plano": {"tipo": "plano", "id": "XY"}, "desfase_mm": 5.0, "rayado": True, "color_modo": "componente",
              "cuerpos": [malla] if elegida else []}
    datos = av.calcular("seccion", params, s.doc.estado_final, s.doc.propiedades)
    assert _area_de_tapas(datos) == pytest.approx(area, rel=1e-4)


def test_section_view_tambien_corta_y_mide_una_malla():
    s, malla = _sesion()
    medida = _llamar(s, "section_view", plane="XY", offset=5)["bodies"][0]
    assert medida["body"] == malla and medida["intersects"]
    assert medida["area_mm2"] == pytest.approx(100, rel=1e-4) and medida["contour_length_mm"] == pytest.approx(40, rel=1e-4)
    otra = _llamar(s, "analyze_geometry", type="section", plane="XY", offset=50, bodies=[malla])["bodies"][0]
    assert otra["intersects"] is False and otra["area_mm2"] == 0


def test_una_malla_con_los_vertices_sin_unir_tambien_lleva_tapa():
    """Un OBJ puede traer un vértice por esquina de cada triángulo: se unen antes de cortar."""
    from omnicad.nucleo import analisis as an
    from omnicad.nucleo import geometria as geo
    from omnicad.nucleo import malla as ml
    cubo = ml.Malla(*_cubo_10())
    suelta = ml.Malla(cubo.triangulos().reshape(-1, 3), np.arange(len(cubo.caras) * 3).reshape(-1, 3))
    plano = geo.Plano.desde_marco((0, 0, 5), (0, 0, 1), (1, 0, 0))
    for _ in range(2):                                      # la segunda vez sale de lo recordado
        assert an.seccion(suelta, plano)["area"] == pytest.approx(100)


def _cubo_10():
    v = [[0, 0, 0], [10, 0, 0], [10, 10, 0], [0, 10, 0], [0, 0, 10], [10, 0, 10], [10, 10, 10], [0, 10, 10]]
    c = [[0, 2, 1], [0, 3, 2], [4, 5, 6], [4, 6, 7], [0, 1, 5], [0, 5, 4],
         [1, 2, 6], [1, 6, 5], [2, 3, 7], [2, 7, 6], [3, 0, 4], [3, 4, 7]]
    return v, c
