"""B-403 / FL-4: Unir y Cortar con «Objetos» vacío operan solo contra los cuerpos que tocan; un cuerpo lejano cuesta
una caja envolvente, no una booleana, ni `se_tocan`, ni un volumen. Con 11 cuerpos el texto tarda lo mismo que con 1
y da el mismo resultado."""
import pytest

from omnicad import api
from omnicad.nucleo import geometria as geo


def llamar(s, nombre, **a):
    r = api.llamar(s, nombre, a)
    assert r["ok"], r
    return r["result"]


def escena(n):
    s = api.Sesion()
    for i in range(n):
        b = llamar(s, "create_sketch", plane="XY")["sketch"]["id"]
        llamar(s, "create_polygon", sides=60, center_x=i * 400, center_y=0, radius=60)     # lejos unos de otros
        llamar(s, "extrude", sketch=b, profile=0, distance=20)
    t = llamar(s, "create_sketch", plane="XY", name="Texto")["sketch"]["id"]
    llamar(s, "add_text", text="EMILIA", x=-40, y=-10, height=30)
    return s, t


def extruir_texto(n, operacion, monkeypatch):
    s, t = escena(n)
    llamadas = {"booleano": 0, "se_tocan": 0}
    for nombre in llamadas:
        original = getattr(geo, nombre)
        monkeypatch.setattr(geo, nombre, lambda *a, _n=nombre, _f=original, **k: (
            llamadas.__setitem__(_n, llamadas[_n] + 1), _f(*a, **k))[1])
    llamar(s, "extrude", sketch=t, profile="text", distance="0.563 mm", operation=operacion)
    monkeypatch.undo()
    return s, llamadas


@pytest.mark.parametrize("operacion", ["join", "cut"])
def test_un_cuerpo_que_no_toca_no_se_opera_ni_cambia_el_resultado(operacion, monkeypatch):
    s1, l1 = extruir_texto(1, operacion, monkeypatch)
    s11, l11 = extruir_texto(11, operacion, monkeypatch)
    assert l1 == l11 and l1["booleano"] == 1                  # una sola booleana, contra el que toca
    c1, c11 = s1.doc.estado_final.cuerpos, s11.doc.estado_final.cuerpos
    assert len(c1) == 1 and len(c11) == 11
    assert geo.volumen_exacto(next(iter(c11.values())).forma) == pytest.approx(
        geo.volumen_exacto(next(iter(c1.values())).forma), rel=1e-9)
    lejanos = list(c11.values())[1:]
    assert all(geo.volumen_exacto(c.forma) > 0 for c in lejanos)      # los otros 10 siguen enteros
