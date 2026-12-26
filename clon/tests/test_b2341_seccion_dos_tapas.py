# -*- coding: utf-8 -*-
"""B-2341: con dos o más secciones a la vista, cada tapa (y su contorno y rayado) se recorta por los otros cortes."""
import numpy as np
import pytest

from omnicad import api
from omnicad.timeline import analisis_vista as av


def _llamar(sesion, nombre, **argumentos):
    r = api.llamar(sesion, nombre, argumentos)
    assert r["ok"], r
    return r["result"]


def _combinadas(*secciones):
    """Caja de 40³ centrada en X e Y (z de 0 a 40) con las secciones pedidas: lo que dibujan juntas."""
    s = api.Sesion()
    _llamar(s, "create_box", length=40, width=40, height=40)
    for extra in secciones:
        _llamar(s, "section_view", hatch=True, **extra)
    doc = s.doc
    return av.combinar([av.calcular(a["tipo"], a["params"], doc.estado_final, doc.propiedades) for a in doc.analisis.values()])


@pytest.mark.parametrize("secciones,area", [
    ([{"plane": "XY", "offset": 20}], 1600),
    ([{"plane": "XY", "offset": 20}, {"plane": "YZ"}], 800 + 800),
    ([{"plane": "XY", "offset": 20}, {"plane": "YZ"}, {"plane": "XZ"}], 400 + 400 + 400),
    ([{"plane": "XY", "offset": 20}, {"plane": "YZ", "flip": True}], 800 + 800),
    ([{"plane": "XY", "offset": 20}, {"plane": "XY", "offset": 20}], 1600 + 1600),      # el mismo plano dos veces
])
def test_ninguna_parte_de_una_tapa_queda_del_lado_cortado_por_otro(secciones, area):
    datos = _combinadas(*secciones)
    for tipo, puntos, *_ in datos["capas"]:
        p = np.asarray(puntos, float)
        assert p.ndim == 2 and len(p), tipo            # el visor dibuja len(p) vértices
        for normal, origen in datos["cortes"]:
            assert float(((p - origen) @ normal).max()) < 1e-2, tipo
    tris = [np.asarray(c[1], float).reshape(-1, 3, 3) for c in datos["capas"] if c[0] == "tris"]
    total = sum(np.linalg.norm(np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]), axis=1).sum() / 2 for t in tris)
    assert total == pytest.approx(area, rel=1e-4)
