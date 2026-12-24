"""B-2167: un resorte de varias vueltas no se vaciaba («Rosca modelada»). Cerrado: hueco medido en Fusion (24/12/2026). Sin
una punta Fusion falla: hueco cerrado × (L − t) / (L − 2t), con L = largo del círculo por las vueltas."""

import math
import time

import pytest

from omnicad import api
from omnicad.nucleo import geometria as geo


def _ok(s, herramienta, **args):
    r = api.llamar(s, herramienta, args)
    assert r["ok"], r
    return r


def _resorte(vueltas, alto, seccion):
    s = api.Sesion()
    _ok(s, "create_coil", diameter=40, revolutions=vueltas, height=alto, section_size=8, section=seccion)
    return s


def _volumen(s):
    return geo.volumen_exacto(s.cuerpo("Cuerpo1").forma)


@pytest.mark.parametrize("vueltas,alto,seccion,t,hueco", [
    (2, 40, "circular", 0.5, 9616.92), (2, 40, "circular", 1, 7020.38), (2, 40, "circular", 2, 3068.41),
    (5, 60, "circular", 1, 17682.05), (2, 40, "square", 0.5, 5414.45), (5, 40, "square", 0.5, 13598.85),
])
def test_b2167_cerrado_como_fusion(vueltas, alto, seccion, t, hueco):
    s = _resorte(vueltas, alto, seccion)
    macizo = _volumen(s)
    _ok(s, "shell", body="Cuerpo1", faces=[], thickness=t)
    forma = s.cuerpo("Cuerpo1").forma
    assert geo.es_valida(forma)
    assert macizo - _volumen(s) == pytest.approx(hueco, rel=2e-4)


@pytest.mark.parametrize("vueltas,alto,seccion", [(2, 40, "circular"), (2.5, 50, "square")])
def test_b2167_sin_una_o_las_dos_puntas(vueltas, alto, seccion):
    largo = 40 * math.pi * vueltas
    huecos = []
    for puntas in (0, 1, 2):
        s = _resorte(vueltas, alto, seccion)
        macizo = _volumen(s)
        caras = [c["id"] for c in _ok(s, "find_faces", body="Cuerpo1", selector="%PLANE")["result"]["faces"]]
        _ok(s, "shell", body="Cuerpo1", faces=caras[:puntas], thickness=1)
        huecos.append(macizo - _volumen(s))
    assert huecos[1] == pytest.approx(huecos[0] * (largo - 1) / (largo - 2), rel=5e-4)
    assert huecos[2] == pytest.approx(huecos[0] * largo / (largo - 2), rel=5e-4)


def test_b2167_lo_que_no_puede_lo_dice_y_la_rosca_avisa_enseguida():
    s = _resorte(2, 40, "circular")
    r = api.llamar(s, "shell", {"body": "Cuerpo1", "faces": [], "thickness": 1, "direction": "outside"})
    assert not r["ok"] and "solo se vacía hacia adentro" in r["mensaje"], r
    s = api.Sesion()
    _ok(s, "create_cylinder", radius=4, height=20)
    _ok(s, "create_thread", body="Cuerpo1", faces=[_cara_cilindrica(s)], modeled=True)
    empieza = time.perf_counter()
    r = api.llamar(s, "shell", {"body": "Cuerpo1", "faces": ">Z", "thickness": 1})
    assert not r["ok"] and "Rosca modelada" in r["mensaje"] and time.perf_counter() - empieza < 1, r


def _cara_cilindrica(s):
    return _ok(s, "find_faces", body="Cuerpo1", selector="%CYLINDER")["result"]["faces"][0]["id"]


def test_b2167_resorte_corrido_y_cara_lateral():
    s = api.Sesion()
    _ok(s, "create_coil", diameter=40, revolutions=2, height=40, section_size=8, center_point=[900, -700, 500])
    macizo = _volumen(s)
    lateral = _ok(s, "find_faces", body="Cuerpo1", selector="%BSPLINE")["result"]["faces"]
    r = api.llamar(s, "shell", {"body": "Cuerpo1", "faces": [lateral[0]["id"]], "thickness": 1})
    assert not r["ok"] and "quitá solo las puntas" in r["mensaje"], r
    _ok(s, "shell", body="Cuerpo1", faces=[], thickness=1)
    assert macizo - _volumen(s) == pytest.approx(7020.38, rel=2e-4)
