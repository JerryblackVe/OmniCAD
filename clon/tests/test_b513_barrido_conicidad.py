"""B-513 (parte del Barrido): la inclinación (taper) desfasa el contorno como Fusion; no lo escala. Un círculo r 3 barrido
30 mm con ±2° da el tronco de cono exacto (antes se medía +8,62 % en E11)."""
import math

import pytest

from omnicad import api


@pytest.mark.parametrize("grados", [2, -2])
def test_barrido_con_inclinacion_da_el_tronco_de_cono_exacto(grados):
    s = api.Sesion()
    for args in ({"name": "Perfil", "entities": [{"type": "circle", "center": [0, 0], "radius": 3}]},
                 {"plane": "XZ", "name": "Ruta", "entities": [{"type": "line", "start": [0, 0], "end": [0, 30]}]}):
        assert api.llamar(s, "sketch_from_spec", args)["ok"]
    r = api.llamar(s, "sweep", {"sketch": "Perfil", "profile": 0, "path_sketch": "Ruta", "taper_angle": grados})
    assert r["ok"], r
    r1 = 3 + 30 * math.tan(math.radians(grados))
    assert r["result"]["bodies_created"][0]["volume"] == pytest.approx(math.pi * 30 / 3 * (9 + 3 * r1 + r1 * r1), rel=1e-4)
