# -*- coding: utf-8 -*-
"""B-2483: los filos y las crestas de rosca no son paredes de 0 mm; una pared fina de verdad se sigue informando."""
import pytest

from omnicad import api


def llamar(s, nombre, **args):
    r = api.llamar(s, nombre, args)
    assert r["ok"], r
    return r["result"]


@pytest.mark.parametrize("diametro", [3, 10, 24])
def test_cresta_de_rosca_no_es_pared(diametro):
    s = api.Sesion()
    llamar(s, "create_cylinder", diameter=diametro, height=2 * diametro)
    llamar(s, "create_thread", faces="%CYLINDER", modeled=True)
    (b,) = llamar(s, "check_printability", min_thickness=0.8)["bodies"]
    assert b["thin_regions"] == 0 and b["printable"] and b["min_thickness_measured"] >= 0.8, b["issues"]


def test_aleta_fina_chica_se_sigue_informando():
    s = api.Sesion()
    llamar(s, "create_box", length=20, width=20, height=20)
    llamar(s, "create_box", length=5, width=0.4, height=5, z=20, operation="join")   # 50 mm² de caras: 1 % del total
    (b,) = llamar(s, "check_printability", min_thickness=0.8)["bodies"]
    assert b["thin_regions"] >= 1 and not b["printable"]
    assert b["min_thickness_measured"] == pytest.approx(0.4, abs=0.01)
