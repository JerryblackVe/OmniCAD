"""B-969: Vaciado y Engrosar de un perno con ranura (desfase 3D del kernel) no dependen de DÓNDE está el cuerpo."""
import pytest

from omnicad import api
from omnicad.nucleo import geometria as geo

LEJOS = (160, 440, 480, 540)        # medido en la VPS: sin el arreglo fallaban o daban otra cosa que en el origen


def _perno_y(x, nombre, args):
    """Cilindro Ø10 × 20 con una ranura de 2 mm en la cabeza, en `x`; después `nombre(args)`. Devuelve el
    resultado de la API y los volúmenes de los cuerpos que tocó."""
    s = api.Sesion()
    for paso, a in (("create_cylinder", dict(height=20, diameter=10, x=x, name="Perno")),
                    ("create_box", dict(length=2, width=12, height=3, x=x, z=17, operation="cut", target="Perno"))):
        assert api.llamar(s, paso, a)["ok"]
    r = api.llamar(s, nombre, args)
    if not r["ok"]:
        return False, None
    cuerpos = r["result"]["bodies_created"] or r["result"]["bodies_modified"]
    for c in cuerpos:
        assert geo.es_valida(s.cuerpo(c["id"]).forma), (x, c)
    return True, sorted(round(c["volume"], 3) for c in cuerpos)


@pytest.mark.parametrize("args", [
    dict(faces=[], direction="outside", corners="rounded"),     # hueco cerrado: MakeOffsetShape
    dict(faces="<Z", direction="outside"),                      # sin la base: MakeThickSolid
])
@pytest.mark.parametrize("espesor", [0.075, 0.2])
def test_b969_vaciado_igual_en_cualquier_x(args, espesor):
    args = dict(args, body="Perno", thickness=espesor)
    en_el_origen = _perno_y(0, "shell", args)
    assert en_el_origen[0]
    for x in LEJOS:
        assert _perno_y(x, "shell", args) == pytest.approx(en_el_origen), x


@pytest.mark.parametrize("args", [
    dict(faces="Perno/F1", thickness=0.075, thicken_type="rounded"),
    dict(faces="Perno/F1", thickness=0.2, direction="symmetric"),
])
def test_b969_engrosar_igual_en_cualquier_x(args):
    en_el_origen = _perno_y(0, "thicken", args)
    for x in LEJOS:
        assert _perno_y(x, "thicken", args) == pytest.approx(en_el_origen), x
