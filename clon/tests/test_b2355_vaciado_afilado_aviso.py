"""B-2355: el Vaciado «Afilado» de un contorno spline con un empalme más chico que la pared lo quita, vacía y lo repone:
el hueco sigue derecho hasta la boca y ahí queda espesor − radio. Salía sin aviso (la caja y el cilindro ya lo daban)."""
import math

import pytest
from OCP.BRepExtrema import BRepExtrema_DistShapeShape

from omnicad import api
from omnicad.nucleo import geometria as geo

_OVALO = [(40 * math.cos(2 * math.pi * k / 12), 25 * math.sin(2 * math.pi * k / 12)) for k in range(12)]
_AVISO = "Quedó pared más fina que la pedida."


def _ok(s, nombre, **args):
    r = api.llamar(s, nombre, args)
    assert r["ok"], r
    return r["result"]


@pytest.mark.parametrize("cara, fina", [(">Z", True), ("<Z", False)], ids=["empalme en la boca", "empalme abajo"])
def test_b2355_avisa_solo_si_la_pared_queda_fina(cara, fina):
    s = api.Sesion()
    _ok(s, "create_sketch", plane="XY", name="S")
    _ok(s, "draw_spline", points=[[round(x, 3), round(y, 3)] for x, y in _OVALO], closed=True, sketch="S")
    _ok(s, "extrude", sketch="S", distance=10)
    _ok(s, "fillet", edges=[e["id"] for e in _ok(s, "find_edges", body="Cuerpo1", selector=cara)["edges"]], radius=0.8)
    entera = s.cuerpo("Cuerpo1").forma
    tapa = max(geo.caras(entera), key=lambda c: geo.centro_masa(c, True)[2])
    r = api.llamar(s, "shell", {"body": "Cuerpo1", "thickness": 2, "tangent_chain": False, "corners": "sharp",
                                "faces": [f["id"] for f in _ok(s, "find_faces", body="Cuerpo1", selector=">Z")["faces"]]})
    assert r["ok"], r
    forma = s.cuerpo("Cuerpo1").forma
    piel = geo.compuesto([c for c in geo.caras(entera) if not c.IsSame(tapa)])
    pared = BRepExtrema_DistShapeShape(geo.booleano(entera, forma, "cortar"), piel).Value()
    assert geo.es_valida(forma) and (pared < 1.98) == fina, pared
    assert any(_AVISO in a for a in r.get("avisos") or []) == fina, r
