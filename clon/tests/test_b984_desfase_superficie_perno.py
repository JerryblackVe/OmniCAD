"""B-984: Desfase de superficie del cuerpo entero de un perno Ø10 × 20 con ranura de 2 mm (cuerpo ya modificado por un
corte). El kernel no desfasaba la cara cerrada del cilindro cortado (agudo ±, redondeado −) y la medida de
`_desfase_imposible` tiraba StdFail_NotDone con el redondeado + («Error inesperado:» vacío)."""
import math

import pytest
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeSolid
from OCP.TopAbs import TopAbs_SHELL
from OCP.TopoDS import TopoDS

from omnicad import api
from omnicad.nucleo import geometria as geo


def _perno():
    s = api.Sesion()
    for paso, a in (("create_cylinder", dict(height=20, diameter=10, name="Perno")),
                    ("create_box", dict(length=2, width=12, height=3, z=17, operation="cut", target="Perno"))):
        assert api.llamar(s, paso, a)["ok"]
    return s


def _volumen_agudo(d):
    """Perno de radio 5+d y alto 20+2d menos la ranura de ancho 2-2d y 3 de hondo (desfase agudo exacto)."""
    r, w = 5 + d, 1 - d
    franja = 2 * (w * math.sqrt(r * r - w * w) + r * r * math.asin(w / r))     # área |x| < w dentro del círculo
    return math.pi * r * r * (20 + 2 * d) - 3 * franja


@pytest.mark.parametrize("tipo, d", [("sharp", 0.2), ("sharp", -0.2), ("rounded", 0.2), ("rounded", -0.2)])
def test_b984_desfase_del_perno_entero(tipo, d):
    s = _perno()
    r = api.llamar(s, "offset_surface", dict(faces={"body": "Perno"}, distance=d, offset_type=tipo))
    assert r["ok"], r
    piel = s.cuerpo(r["result"]["bodies_created"][0]["id"]).forma
    assert geo.es_valida(piel)
    cascaras = list(geo._explorar(piel, TopAbs_SHELL))
    assert len(cascaras) == 1
    volumen = abs(geo.volumen_exacto(BRepBuilderAPI_MakeSolid(TopoDS.Shell(cascaras[0])).Solid()))
    if tipo == "sharp":
        assert volumen == pytest.approx(_volumen_agudo(d), rel=1e-6)
    else:       # redondeado: las aristas vivas del lado del desfase quedan redondeadas, apenas distinto del agudo
        assert 1e-5 < abs(volumen / _volumen_agudo(d) - 1) < 5e-3


def test_b984_ranura_cerrada_da_mensaje_claro():
    """+2 mm cierra la ranura de 2 mm: imposible de verdad, con un mensaje de 1 renglón (nunca «Error inesperado»)."""
    r = api.llamar(_perno(), "offset_surface", dict(faces={"body": "Perno"}, distance=2, offset_type="sharp"))
    assert not r["ok"] and "Desfase de 2 mm: se cruza sola." in r["mensaje"] and "inesperado" not in r["mensaje"]
