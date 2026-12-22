"""P-580 (SDK 1.85): `sdk_vista.rayo_contra_cuerpos` devuelve también `normal`, la normal unitaria de la cara tocada
(hacia afuera del material), y la capacidad `rayo_con_normal` existe desde 1.85."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from omnicad import api, sdk  # noqa: E402
from omnicad.timeline.documento import Documento  # noqa: E402
from omnicad.timeline.operaciones import OpPrimitiva  # noqa: E402

ABAJO = [0.0, 0.0, -1.0]


def _caja(doc):
    """Una caja de 20 × 20 × 20 centrada en x, y y apoyada en z = 0 (su cara de arriba está a z = 20)."""
    doc.agregar(OpPrimitiva(doc.nuevo_id(), forma="caja", ancho="20 mm", largo="20 mm", alto="20 mm", x="-10 mm", y="-10 mm"))
    return doc


def test_el_rayo_devuelve_la_normal_de_la_cara_tocada():
    assert sdk._version(sdk.VERSION_SDK) >= sdk._version("1.85") and sdk.ofrece("rayo_con_normal") and sdk.ofrece("rayo_contra_cuerpos")
    doc = _caja(Documento())
    arriba = sdk.rayo_contra_cuerpos(doc, [[0, 0, 100.0], ABAJO])
    assert arriba["punto"] == pytest.approx([0, 0, 20]) and arriba["normal"] == pytest.approx([0, 0, 1])
    assert sum(c * c for c in arriba["normal"]) == pytest.approx(1)
    lateral = sdk.rayo_contra_cuerpos(doc, [[-100.0, 0, 10], [5, 0, 0]])      # entra por la cara x = −10
    assert lateral["punto"] == pytest.approx([-10, 0, 10]) and lateral["normal"] == pytest.approx([-1, 0, 0])
    assert sdk.rayo_contra_cuerpos(doc, [[50, 50, 100.0], ABAJO]) is None      # sin toque no hay normal (ni punto)


def test_ray_hit_bodies_expone_la_normal():
    s = api.Sesion()
    s.doc = _caja(s.doc)
    r = api.llamar(s, "ray_hit_bodies", {"origin": [0, 0, 100], "direction": [0, 0, -2]})["result"]
    assert r["hit"] and r["normal"] == pytest.approx([0, 0, 1]) and r["point"] == pytest.approx([0, 0, 20])


def test_la_capacidad_es_de_1_83(monkeypatch):
    monkeypatch.setattr(sdk, "VERSION_SDK", "1.82")
    assert not sdk.ofrece("rayo_con_normal") and sdk.ofrece("rayo_contra_cuerpos")
    assert sdk.capacidades()["rayo_con_normal"] is False
