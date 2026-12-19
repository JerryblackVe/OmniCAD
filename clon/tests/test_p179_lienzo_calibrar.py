# -*- coding: utf-8 -*-
"""P-179 · Insertar › Lienzo: calibrar con dos puntos y una medida real (Fusion «Calibrate canvas»), reemplazar la imagen
y «Mostrar a través»."""
import pytest
from PIL import Image

from omnicad import api
from omnicad.timeline.operaciones import ErrorOperacion
from omnicad.timeline.ops_insertar import factor_de_calibracion


def llamar(s, nombre, **args):
    r = api.llamar(s, nombre, args)
    assert r["ok"], r
    return r["result"]


def _lienzo(tmp_path, **extra):
    s = api.Sesion()
    ruta = tmp_path / "plano.png"
    Image.new("RGB", (8, 4), "white").save(ruta)
    r = llamar(s, "insert_canvas", path=str(ruta), plane="XY", width=40, **extra)
    return s, r["feature"]["id"]


def test_factor_de_calibracion():
    assert factor_de_calibracion(50, 100) == pytest.approx(2)
    for medida, real in ((0, 10), (10, 0), (10, -5)):
        with pytest.raises(ErrorOperacion):
            factor_de_calibracion(medida, real)


def test_calibrar_escala_la_imagen_para_que_los_puntos_midan_lo_real(tmp_path):
    s, fid = _lienzo(tmp_path)                              # 40 × 20 mm
    r = llamar(s, "calibrate_canvas", canvas=fid, point_a=[-20, 0], point_b=[20, 0], distance=100)   # hoy miden 40
    assert r["width"] == pytest.approx(100) and r["height"] == pytest.approx(50)
    lienzo = s.doc.estado_final.lienzos[fid]
    assert lienzo["ancho"] == pytest.approx(100) and lienzo["alto"] == pytest.approx(50)
    llamar(s, "calibrate_canvas", canvas=fid, point_a=[0, 0], point_b=[30, 40], distance=25)  # miden 50 → la mitad
    assert s.doc.estado_final.lienzos[fid]["ancho"] == pytest.approx(50)
    llamar(s, "undo")
    assert s.doc.estado_final.lienzos[fid]["ancho"] == pytest.approx(100)        # un paso de deshacer


def test_calibrar_rechaza_lo_raro(tmp_path):
    s, fid = _lienzo(tmp_path)
    for a, b, d in (([0, 0], [0, 0], 10), ([0, 0], [10, 0], 0), ([0, 0], [10, 0], -3)):
        r = api.llamar(s, "calibrate_canvas", {"canvas": fid, "point_a": a, "point_b": b, "distance": d})
        assert not r["ok"] and r["error_kind"] == "INVALID_ARGUMENTS", r
    r = api.llamar(s, "calibrate_canvas", {"canvas": fid, "point_a": [0], "point_b": [1, 1], "distance": 5})
    assert not r["ok"]
    assert s.doc.estado_final.lienzos[fid]["ancho"] == pytest.approx(40)         # nada cambió


def test_reemplazar_imagen_y_mostrar_a_traves(tmp_path):
    s, fid = _lienzo(tmp_path)
    assert s.doc.estado_final.lienzos[fid]["a_traves"] is False
    nueva = tmp_path / "otra.png"
    Image.new("RGB", (4, 4), "black").save(nueva)
    r = llamar(s, "edit_canvas", canvas=fid, image=str(nueva), display_through=True)
    assert r["width"] == pytest.approx(40) and r["height"] == pytest.approx(40)        # proporción de la imagen nueva
    lienzo = s.doc.estado_final.lienzos[fid]
    assert lienzo["a_traves"] and s.doc.operacion(fid).p["archivo"] == "otra.png"
    rota = tmp_path / "rota.png"
    rota.write_bytes(b"no es imagen")
    assert not api.llamar(s, "edit_canvas", {"canvas": fid, "image": str(rota)})["ok"]
    assert s.doc.operacion(fid).p["archivo"] == "otra.png"


def test_insert_canvas_acepta_mostrar_a_traves(tmp_path):
    s, fid = _lienzo(tmp_path, display_through=True)
    assert s.doc.estado_final.lienzos[fid]["a_traves"] is True
