# -*- coding: utf-8 -*-
"""H-127 y H-128: Dividir cuerpo con varias herramientas en un paso y con curvas de boceto."""
import pytest
from omnicad import api
from omnicad.nucleo import geometria as geo


def ok(s, herramienta, **a):
    r = api.llamar(s, herramienta, a)
    assert r["ok"], r
    return r["result"]


def _volumenes(s):
    formas = [c.forma for c in s.doc.estado_final.cuerpos.values()]
    assert all(geo.es_valida(f) for f in formas)
    return sorted(round(geo.volumen(f), 3) for f in formas)


@pytest.fixture
def caja():
    s = api.Sesion()
    ok(s, "create_box", length=40, width=30, height=10, name="A")
    return s


def test_dos_planos_en_un_paso(caja):
    ok(caja, "create_construction_plane", plane="YZ", offset=5, name="P1")
    ok(caja, "create_construction_plane", plane="XZ", offset=0, name="P2")
    pasos = len(caja.doc.operaciones)
    ok(caja, "split_body", body="A", tool=["P1", "P2"])
    assert len(caja.doc.operaciones) == pasos + 1
    assert _volumenes(caja) == [2250, 2250, 3750, 3750]


def _boceto(s, puntos):
    ok(s, "create_sketch", plane="XY", name="B")
    for a, b in zip(puntos, puntos[1:], strict=False):
        ok(s, "draw_line", sketch="B", start_x=a[0], start_y=a[1], end_x=b[0], end_y=b[1])
    curvas = list(s.doc.estado_final.bocetos.values())[-1].boceto.curvas
    return [{"sketch": "B", "curve": c} for c in curvas]


def test_linea_corta_que_se_extiende(caja):
    curvas = _boceto(caja, [[5, -2], [5, 2]])
    ok(caja, "split_body", body="A", tool=curvas[0])
    assert _volumenes(caja) == [4500, 7500]


def test_sin_extender_la_linea_corta_no_divide(caja):
    curvas = _boceto(caja, [[5, -2], [5, 2]])
    r = api.llamar(caja, "split_body", {"body": "A", "tool": curvas[0], "extend": False})
    assert not r["ok"] and "no divide" in r["mensaje"]
    assert len(caja.doc.estado_final.cuerpos) == 1


def test_trazo_en_l_de_dos_lineas(caja):
    curvas = _boceto(caja, [[0, -15], [0, 0], [20, 0]])
    ok(caja, "split_body", body="A", tool=curvas)
    assert _volumenes(caja) == [3000, 9000]


def test_guardar_y_reabrir(caja, tmp_path):
    curvas = _boceto(caja, [[5, -20], [5, 20]])
    ok(caja, "create_construction_plane", plane="XZ", offset=0, name="P")
    ok(caja, "split_body", body="A", tool=[curvas[0], "P"])
    antes = _volumenes(caja)
    ruta = str(tmp_path / "d.omnicad")
    ok(caja, "save_document", path=ruta)
    otra = api.Sesion()
    ok(otra, "open_document", path=ruta)
    assert _volumenes(otra) == antes == [2250, 2250, 3750, 3750]
