"""B-2171 (restos): casquetes quitando la cara curva, cuña sin la cara inclinada y cono con punta, redondeados."""
import math

import pytest

from omnicad import api
from omnicad.nucleo import geometria as geo


def _sesion():
    s = api.Sesion()

    def pedir(nombre, **args):
        r = api.llamar(s, nombre, args)
        assert r["ok"], (nombre, r)
        return r["result"]

    return s, pedir


def _volumen(s):
    forma = s.cuerpo("Cuerpo1").forma
    assert geo.es_valida(forma)
    return geo.volumen_exacto(forma)


def test_b2171_media_esfera_quitando_la_cupula():
    """Placa de 1 mm bajo la cara plana, limitada por la esfera de radio 16: π (256 − 1/3)."""
    s, pedir = _sesion()
    pedir("create_sphere", radius=15)
    pedir("create_box", length=40, width=40, height=20, anchor="corner", x=-20, y=-20, z=-20, operation="cut")
    cupula = pedir("find_faces", body="Cuerpo1", selector="%SPHERE")["faces"][0]["id"]
    pedir("shell", body="Cuerpo1", faces=[cupula], thickness=1, direction="outside", tangent_chain=False)
    assert _volumen(s) == pytest.approx(math.pi * (256 - 1 / 3), rel=1e-4)


def test_b2171_cuna_sin_la_cara_inclinada_redondeada():
    """Redondeada corta en el plano de la cara quitada, como la viva, y lleva menos material."""
    s, pedir = _sesion()
    pedir("sketch_from_spec", plane="XZ", name="S", entities=[
        {"type": "line", "start": a, "end": b} for a, b in (([0, 0], [40, 0]), ([40, 0], [0, 25]), ([0, 25], [0, 0]))])
    pedir("extrude", sketch="S", distance=30)
    inclinada = next(c["id"] for c in pedir("find_faces", body="Cuerpo1")["faces"]
                     if c["center"][0] == pytest.approx(20) and c["center"][2] == pytest.approx(12.5))
    volumenes = []
    for esquinas in ("sharp", "rounded"):
        pedir("shell", body="Cuerpo1", faces=[inclinada], thickness=1, direction="outside", corners=esquinas,
              tangent_chain=False)
        volumenes.append(_volumen(s))
        pedir("undo")
    assert volumenes == pytest.approx([3147.60, 3101.32], abs=0.05)


def test_b2171_cono_con_punta_ambos_redondeado():
    s, pedir = _sesion()
    pedir("sketch_from_spec", plane="XZ", name="S", entities=[
        {"type": "line", "start": a, "end": b} for a, b in (([0, 0], [15, 0]), ([15, 0], [0, 30]), ([0, 30], [0, 0]))])
    pedir("revolve", sketch="S", axis="Z")
    pedir("shell", body="Cuerpo1", faces=[], thickness=1, direction="both", corners="rounded")
    assert 4000 < _volumen(s) < 4592.63
