"""B-676: Extruir › Unir de una oreja que se mete en la pared de un tubo y comparte con él la cara de arriba (z 75,
coplanar). Antes salía «unir sin resultado estanco (2 aristas libres)»; Fusion une en 1 cuerpo de 168 013 mm³.
Caso 55756_070bfb3e_0000 del Fusion 360 Gallery Dataset (AG-20), con las mismas llamadas que hace la galería."""
import pytest

from omnicad import api


def _llamar(s, nombre, **args):
    r = api.llamar(s, nombre, args)
    assert r["ok"], r
    return r["result"]


def test_unir_la_oreja_con_la_cara_de_arriba_del_tubo_da_un_cuerpo_como_fusion():
    s = api.Sesion()
    _llamar(s, "create_sketch", plane="XY", name="S0")
    _llamar(s, "draw_circle", sketch="S0", center_x=0.0, center_y=0.0, radius=25.0)
    _llamar(s, "draw_circle", sketch="S0", center_x=0.0, center_y=0.0, radius=35.0)
    anillo = min(_llamar(s, "get_sketch", sketch="S0")["profiles"], key=lambda q: abs(q["area"] - 1884.96))
    _llamar(s, "extrude", profiles=[{"sketch": "S0", "profile": anillo["index"]}], operation="new_body", distance=75.0)
    _llamar(s, "create_sketch", plane="XZ", name="S2")
    _llamar(s, "draw_arc", sketch="S2", start_x=49.862572742375846, start_y=75.02035068443588,
            mid_x=62.36257074974187, mid_y=62.526712107391724, end_x=49.87529558663974, end_y=50.020357159648825)
    for x1, y1, x2, y2 in ((-35.0, 75.0, 35.0, 75.0), (25.0, 75.0, -25.0, 75.0),
                           (29.875295587596476, 74.99999999999999, 49.862572742375846, 75.02035068443588),
                           (49.87529558663974, 50.020357159648825, 29.875295587596476, 50.00000000000094),
                           (29.875295587596476, 50.00000000000094, 29.875295587596476, 74.99999999999999)):
        _llamar(s, "draw_line", sketch="S2", start_x=x1, start_y=y1, end_x=x2, end_y=y2)
    oreja = max(_llamar(s, "get_sketch", sketch="S2")["profiles"], key=lambda q: q["area"])
    union = _llamar(s, "extrude", profiles=[{"sketch": "S2", "profile": oreja["index"]}], operation="join",
            direction="symmetric", distance=20.0, symmetric_measure="half")
    total = _llamar(s, "get_physical_properties")["total"]
    assert total["volume"] == pytest.approx(168013.285, rel=1e-4)
    assert total["area"] == pytest.approx(35580.678, rel=1e-4)
    assert not union["bodies_created"] and len(union["bodies_modified"]) == 1      # un cuerpo, como Fusion
