"""B-2166 y B-2168: Vaciado hacia afuera con esquinas que no son de 90°. Con «Agudo», cerrado daba error y abierto salía
redondeado sin avisar. Volúmenes de Fusion (API, 24/12/2026)."""

import math

import pytest

from omnicad import api
from omnicad.nucleo import geometria as geo


def _ok(s, herramienta, **args):
    r = api.llamar(s, herramienta, args)
    assert r["ok"], r
    return r


def _prisma(n):
    """Prisma de `n` lados, radio 15 a los vértices, alto 25."""
    s = api.Sesion()
    _ok(s, "create_sketch", plane="XY", name="B")
    p = [(15 * math.cos(2 * math.pi * k / n), 15 * math.sin(2 * math.pi * k / n)) for k in range(n)]
    for (x0, y0), (x1, y1) in zip(p, p[1:] + p[:1], strict=True):
        _ok(s, "draw_line", sketch="B", start_x=x0, start_y=y0, end_x=x1, end_y=y1)
    _ok(s, "extrude", sketch="B", distance=25)
    return s


def _cilindro_con_perno():
    s = api.Sesion()
    _ok(s, "create_cylinder", radius=30, height=70)
    _ok(s, "create_sketch", plane="YZ", name="B")
    _ok(s, "draw_circle", sketch="B", radius=4.5, center_x=0, center_y=35)
    _ok(s, "extrude", sketch="B", distance=45, operation="join")
    return s


def _volumen(s):
    return geo.volumen_exacto(s.cuerpo("Cuerpo1").forma)


def _vaciar(s, caras, t=1, direccion="outside", esquinas="sharp"):
    return _ok(s, "shell", body="Cuerpo1", faces=caras, thickness=t, direction=direccion, corners=esquinas)


@pytest.mark.parametrize("pieza,caras,t,direccion,volumen", [
    (lambda: _prisma(6), [], 1, "outside", 3692.67),
    (lambda: _prisma(6), [], 1, "both", 6852.12),
    (lambda: _prisma(6), ">Z", 1, "outside", 3014.63),
    (lambda: _prisma(3), [], 3, "outside", 10452.06),
    (lambda: _prisma(3), ">Z", 1, "both", 4492.07),
    (_cilindro_con_perno, [], 1, "outside", 19930.19),
    (_cilindro_con_perno, ">Z", 3, "outside", 53555.60),
])
def test_b2166_la_esquina_de_afuera_queda_viva(pieza, caras, t, direccion, volumen):
    s = pieza()
    r = _vaciar(s, caras, t, direccion)
    assert _volumen(s) == pytest.approx(volumen, rel=1e-4)
    assert not [a for a in r.get("avisos", []) if "redonde" in a]


@pytest.mark.parametrize("caras,volumen", [([], 3643.23), (">Z", 2985.89)])
def test_b2166_redondeado_no_cambia(caras, volumen):
    s = _prisma(6)
    r = _vaciar(s, caras, esquinas="rounded")
    assert _volumen(s) == pytest.approx(volumen, rel=1e-4)
    assert not [a for a in r.get("avisos", []) if "redonde" in a]


def test_b2168_lo_guardado_sigue_redondeado_y_avisa():
    s = _prisma(6)
    _vaciar(s, ">Z")
    s.doc.operaciones[-1].p["version_vaciado"] = 2
    _ok(s, "recompute_all")
    assert _volumen(s) == pytest.approx(2985.89, rel=1e-4)
    assert "Afuera quedó redondeado: editá para avivar." in s.doc.resultados[-1].mensaje
