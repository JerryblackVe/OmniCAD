# -*- coding: utf-8 -*-
"""P-709: Alinear cara con cara puede solo arrimar, sin centrar la pieza sobre la otra."""
from omnicad import api
from omnicad.nucleo import geometria as geo


def _alinear(**extra):
    s = api.Sesion()
    for nombre, x, alto in (("Base", 0, 10), ("Pieza", 60, 15)):
        assert api.llamar(s, "create_box", {"length": 20, "width": 20, "height": alto, "x": x, "name": nombre})["ok"]
    r = api.llamar(s, "align_bodies", dict({"bodies": "Pieza", "source": "<X", "source_body": "Pieza",
                                           "destination": ">X", "destination_body": "Base"}, **extra))
    assert r["ok"], r
    pieza = next(c for c in s.doc.estado_final.cuerpos.values() if c.nombre == "Pieza")
    return [[round(x, 3) for x in p] for p in geo.caja_envolvente(pieza.forma)]


def test_sin_centrar_solo_arrima():
    assert _alinear(center=False) == [[10, -10, 0], [30, 10, 15]]      # toca la base y sigue apoyada en el piso


def test_por_defecto_sigue_centrando():
    assert _alinear() == [[10, -10, -2.5], [30, 10, 12.5]]
