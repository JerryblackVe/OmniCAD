# -*- coding: utf-8 -*-
"""P-179 · Insertar › Lienzo: calibrar con dos puntos y una medida real (Fusion «Calibrate canvas»), reemplazar la imagen
y «Mostrar a través»."""
import math

import pytest
from PIL import Image

from omnicad import api
from omnicad.timeline.operaciones import ErrorOperacion
from omnicad.timeline.ops_insertar import enderezar_en_imagen, factor_de_calibracion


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


def test_calibrar_rechaza_medidas_y_escalas_fuera_de_rango(tmp_path):
    """Informe Fable 4, S4: puntos a 1e-8 mm con distancia 1000 dejaban un lienzo de 4e12 mm, y 1e-300 uno de 4e-300 mm."""
    nan, inf = float("nan"), float("inf")
    s, fid = _lienzo(tmp_path)                              # 40 × 20 mm
    casos = (([0, 0], [1e-8, 0], 1000),                    # lado 4e12 mm
             ([0, 0], [10, 0], 1e-300),                    # lado 4e-300 mm
             ([0, 0], [10, 0], 1e12),                      # lado 4e12 mm
             ([0, 0], [10, 0], 0.00001),                   # lado 4e-5 mm: bajo el piso de 0,001
             ([nan, 0], [10, 0], 10), ([0, 0], [inf, 0], 10), ([0, 0], [10, 0], inf), ([0, 0], [10, 0], nan))
    for a, b, d in casos:
        r = api.llamar(s, "calibrate_canvas", {"canvas": fid, "point_a": a, "point_b": b, "distance": d})
        assert not r["ok"] and r["error_kind"] == "INVALID_ARGUMENTS", (a, b, d, r)
    assert float(s.doc.operacion(fid).p["escala"]) == 1                 # ninguna se guardó
    assert s.doc.estado_final.lienzos[fid]["ancho"] == pytest.approx(40)
    llamar(s, "calibrate_canvas", canvas=fid, point_a=[0, 0], point_b=[10, 0], distance=250000)   # 40 × 25 000 = 1e6: el borde entra
    assert s.doc.estado_final.lienzos[fid]["ancho"] == pytest.approx(1_000_000)
    r = api.llamar(s, "calibrate_canvas", {"canvas": fid, "point_a": [0, 0], "point_b": [10, 0], "distance": 11})   # ×1,1: se pasa
    assert not r["ok"] and r["error_kind"] == "INVALID_ARGUMENTS"


def test_factor_de_calibracion_con_lado():
    assert factor_de_calibracion(50, 100, lado=40) == pytest.approx(2)
    for medida, real in ((float("nan"), 10), (10, float("inf")), (1e-8, 1000), (10, 1e-300)):
        with pytest.raises(ErrorOperacion):
            factor_de_calibracion(medida, real, lado=40)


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


def test_enderezar_en_los_ejes_de_la_imagen():
    assert enderezar_en_imagen((1, 2), (11, 5), 0) == pytest.approx((11, 2))
    assert enderezar_en_imagen((1, 2), (4, -20), 0) == pytest.approx((1, -20))
    assert enderezar_en_imagen((0, 0), (10, 1), 90) == pytest.approx((10, 0))
    x, y = enderezar_en_imagen((0, 0), (10, 4), 15)      # queda sobre el eje de la imagen girada
    assert math.degrees(math.atan2(y, x)) == pytest.approx(15)


def test_calibrar_por_la_api_con_linea_recta(tmp_path):
    s, fid = _lienzo(tmp_path)                              # 40 × 20 mm
    llamar(s, "calibrate_canvas", canvas=fid, point_a=[0, 0], point_b=[20, 5], distance=100, straight=True)
    assert s.doc.estado_final.lienzos[fid]["ancho"] == pytest.approx(40 * 100 / 20)      # el Y no cuenta
