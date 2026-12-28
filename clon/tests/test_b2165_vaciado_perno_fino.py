"""B-2165: un perno más fino que la pared quedaba hueco por dentro y decía ok. Queda macizo y el techo del hueco plano,
como en Fusion (volúmenes medidos el 24/12). Lo guardado no cambia solo: avisa."""
import pytest

from omnicad import api
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import solidos_modificar as sm


def _ok(s, nombre, **args):
    r = api.llamar(s, nombre, args)
    assert r["ok"], r


def _forma(s):
    return next(iter(s.doc.estado_final.cuerpos.values())).forma


def _perno(radio):
    s = api.Sesion()
    _ok(s, "create_box", length=40, width=30, height=20, anchor="corner")
    _ok(s, "create_cylinder", radius=radio, height=10, x=20, y=15, z=20, operation="join")
    return s


def _vaciar(s, espesor, caras="<Z"):
    _ok(s, "shell", body="Cuerpo1", faces=caras, thickness=espesor)
    forma = _forma(s)
    assert geo.es_valida(forma) and len(geo.solidos(forma)) == 1
    return geo.volumen_exacto(forma)


@pytest.mark.parametrize("radio,espesor,volumen", [
    (1, 1.5, 5549.92), (1, 1.9, 6864.65), (1, 2, 7183.42), (1, 2.5, 8718.92), (1, 3, 10159.42), (1.5, 2, 7222.69),
    (2, 2, 7277.66), (2, 2.1, 7592.51), (2, 3, 10253.66), (2.5, 3, 10324.35), (3, 4, 13018.74), (4, 5, 15502.66),
    (4, 3, 10599.24)])
def test_b2165_perno_macizo(radio, espesor, volumen):
    assert _vaciar(_perno(radio), espesor) == pytest.approx(volumen, rel=1e-4)


def test_b2165_cerrada():
    assert _vaciar(_perno(2), 3, []) == pytest.approx(12701.66, rel=1e-4)


@pytest.mark.parametrize("version", [1, 2])
def test_b2165_lo_guardado_queda_igual_y_avisa(version):
    s = _perno(2)
    _ok(s, "shell", body="Cuerpo1", faces="<Z", thickness=3)
    s.doc.operaciones[-1].p["version_vaciado"] = version
    _ok(s, "recompute_all")
    assert geo.volumen_exacto(_forma(s)) == pytest.approx(10222.25, rel=1e-5)
    assert "Saliente fino mal vaciado: editá el paso." in s.doc.resultados[-1].mensaje


def test_b2165_nunca_ok_con_el_perno_hueco(monkeypatch):
    """Si el otro camino no sale, un paso nuevo da error en vez de dejar una pared más fina que la pedida."""
    def romper(*_a, **_k):
        raise RuntimeError("respaldo roto")
    monkeypatch.setattr(sm, "_suprimir", romper)
    monkeypatch.setattr(sm, "_por_niveles", lambda *_a, **_k: None)     # B-2219: el otro respaldo, que acá sí podría
    s = _perno(2)
    antes = geo.volumen_exacto(_forma(s))
    r = api.llamar(s, "shell", {"body": "Cuerpo1", "faces": "<Z", "thickness": 3})
    assert not r["ok"] and "saliente fino" in r["mensaje"] and "respaldo roto" not in r["mensaje"], r
    assert geo.volumen_exacto(_forma(s)) == pytest.approx(antes, rel=1e-9)


def test_b2165_un_saliente_ancho_con_empalmes_chicos_no_es_un_perno():
    """El radio chico de sus esquinas no lo vuelve fino: un paso guardado no avisa de saliente fino. Con esa versión la
    pieza fallaba («el espesor no cabe»), así que ahora sí dice que queda más hueca (B-2331)."""
    s = api.Sesion()
    _ok(s, "create_box", length=40, width=30, height=20, anchor="corner")
    _ok(s, "create_box", length=10, width=10, height=10, anchor="corner", x=15, y=10, z=20, operation="join")
    _ok(s, "fillet", body="Cuerpo1", edges="|Z", radius=1)
    _ok(s, "shell", body="Cuerpo1", faces="<Z", thickness=2)
    volumen = geo.volumen_exacto(_forma(s))
    s.doc.operaciones[-1].p["version_vaciado"] = 2
    _ok(s, "recompute_all")
    assert s.doc.resultados[-1].mensaje == sm._VACIADO_CAMBIO
    assert geo.volumen_exacto(_forma(s)) == pytest.approx(volumen, rel=1e-9)


def _empalmada():
    s = api.Sesion()
    _ok(s, "create_box", length=40, width=30, height=20, anchor="corner")
    _ok(s, "fillet", body="Cuerpo1", edges="|Z", radius=2)
    return s


@pytest.mark.parametrize("armar", [lambda: _perno(1.5), _empalmada], ids=["perno", "empalmes"])
def test_b2163_b2165_hacia_ambos_lados(armar):
    """«Ambos» es la pared de adentro (la nueva, con lo fino macizo) más la de afuera (la de siempre)."""
    volumen = {}
    for direccion in ("inside", "outside", "both"):
        s = armar()
        _ok(s, "shell", body="Cuerpo1", faces="<Z", thickness=2, direction=direccion)
        volumen[direccion] = geo.volumen_exacto(_forma(s))
        assert geo.es_valida(_forma(s))
    assert volumen["both"] == pytest.approx(volumen["inside"] + volumen["outside"], rel=1e-5)
