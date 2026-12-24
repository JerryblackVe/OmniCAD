"""B-2174: un nervio de dos paredes o menos dejaba el techo del hueco levantado (ok con la pieza mal) o daba error. Queda
macizo y el techo plano, como en Fusion (24/12). Lo guardado no cambia solo: avisa."""
import pytest

from omnicad import api
from omnicad.nucleo import geometria as geo


def _ok(s, nombre, **args):
    r = api.llamar(s, nombre, args)
    assert r["ok"], r


def _forma(s):
    return next(iter(s.doc.estado_final.cuerpos.values())).forma


def _nervio(ancho, largo, x=None):
    s = api.Sesion()
    _ok(s, "create_box", length=40, width=30, height=20, anchor="corner")
    _ok(s, "create_box", length=ancho, width=largo, height=10, anchor="corner", x=20 - ancho / 2 if x is None else x,
        y=15 - largo / 2, z=20, operation="join")
    return s


@pytest.mark.parametrize("ancho,largo,x,volumen", [
    (3, 30, None, 8052.0), (4, 30, None, 8352.0), (3, 3, None, 7242.0), (3, 10, None, 7452.0),
    (3, 30, 0, 8052.0)])       # a ras de un costado: esa cara es también del cuerpo
def test_b2174_nervio_macizo(ancho, largo, x, volumen):
    s = _nervio(ancho, largo, x)
    _ok(s, "shell", body="Cuerpo1", faces="<Z", thickness=2)
    forma = _forma(s)
    assert geo.es_valida(forma) and len(geo.solidos(forma)) == 1
    assert geo.volumen_exacto(forma) == pytest.approx(volumen, rel=1e-4)
    assert not s.doc.resultados[-1].mensaje


def test_b2174_lo_guardado_queda_igual_y_avisa():
    s = _nervio(3, 30)
    _ok(s, "shell", body="Cuerpo1", faces="<Z", thickness=2)
    s.doc.operaciones[-1].p["version_vaciado"] = 2
    _ok(s, "recompute_all")
    assert geo.volumen_exacto(_forma(s)) == pytest.approx(8035.79, rel=1e-5)
    assert "Saliente fino mal vaciado: editá el paso." in s.doc.resultados[-1].mensaje
