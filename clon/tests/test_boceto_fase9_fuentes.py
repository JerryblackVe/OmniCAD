"""Fase 9 del boceto, grupo «Fuentes y perfiles»: BOC-21 (fuentes de una línea: minúsculas propias y más familias),
P-558 (sin archivos .shx de usuario) y BOC-28 (texto largo)."""
import math

import pytest

from omnicad import api
from omnicad.nucleo import fuentes, perfiles

from _tiempo import mejor_tiempo

TRAZO = "OmniCAD Trazo SHX"


def _pts(prims):
    return [q for p in prims for q in ((p[2], p[3]) if p[0] == "linea" else p[2])]


def _caja(texto, fuente=TRAZO, altura=10.0):
    pts = _pts(fuentes.contornos_texto(texto, fuente, altura))
    xs, ys = [q[0] for q in pts], [q[1] for q in pts]
    return min(xs), min(ys), max(xs), max(ys)


# ---------------------------------------------------------------- BOC-21: minúsculas y familias propias
def test_boc21_minusculas_son_glifos_propios():
    a, mayus = fuentes.contornos_texto("a", TRAZO, 10), fuentes.contornos_texto("A", TRAZO, 10)
    assert a and a != mayus
    assert _caja("a")[3] == pytest.approx(10 * 0.45, rel=0.02)        # altura de x: 4,5 de 7 de la mayúscula
    assert _caja("A")[3] == pytest.approx(10 * 0.70, rel=0.02)
    assert _caja("b")[3] == pytest.approx(10 * 0.70, rel=0.02)        # asta ascendente
    assert _caja("g")[1] == pytest.approx(-10 * 0.20, rel=0.05)       # asta descendente
    assert _caja("x")[3] == pytest.approx(10 * 0.45, rel=0.02)


def test_boc21_todas_las_minusculas_y_acentos_tienen_glifo():
    alfabeto = "abcdefghijklmnopqrstuvwxyzáéíóúüñ"
    assert fuentes.glifos_faltantes(alfabeto, TRAZO) == []
    for ch in alfabeto:
        assert fuentes.contornos_texto(ch, TRAZO, 10), ch
    assert _caja("á")[3] > _caja("a")[3] + 10 * 0.1                   # la tilde sube sobre la letra


def test_boc21_hay_tres_familias_de_una_linea_con_distinto_aspecto():
    r = api.llamar(api.Sesion(), "list_fonts", {"query": "SHX"})["result"]
    nombres = [f["name"] for f in r["families"] if f["single_line"] and f["name"].startswith("OmniCAD")]
    assert len(nombres) >= 3
    anchos = {n: _caja("HOLA", n)[2] for n in nombres}
    assert len({round(v, 1) for v in anchos.values()}) == len(nombres)            # tres anchos distintos
    cursiva = next(n for n in nombres if "Cursiva" in n)
    x0, _, x1, _ = _caja("I", cursiva)
    pts = _pts(fuentes.contornos_texto("I", cursiva, 10))
    arriba = max(q[0] for q in pts if q[1] > 6.9)
    abajo = max(q[0] for q in pts if q[1] < 0.1)
    assert arriba > abajo + 1.0                                                   # inclinada a la derecha
    assert x1 > x0


# ---------------------------------------------------------------- P-558: sin fuentes .shx de usuario
def test_p558_una_carpeta_con_shx_se_escanea_sin_error_y_las_ignora(tmp_path, monkeypatch):
    (tmp_path / "miletra.shx").write_bytes(b"AutoCAD-86 shapes 1.1\r\n\x1a" + b"\0" * 40)
    (tmp_path / "roto.shx").write_bytes(b"basura")
    monkeypatch.setattr(fuentes, "carpetas_de_fuentes", lambda: [tmp_path])
    assert ".shx" not in fuentes.EXTENSIONES
    assert not [r for r in fuentes.catalogo(forzar=True) if r["ruta"].lower().endswith(".shx")]
    r = api.llamar(api.Sesion(), "list_fonts", {"query": "miletra"})["result"]
    assert r["families"] == []
    assert fuentes.buscar_fuente(str(tmp_path / "miletra.shx")) is None
    monkeypatch.undo()
    fuentes.catalogo(forzar=True)


def test_p558_un_texto_guardado_con_fuente_shx_de_usuario_se_dibuja_con_la_de_reemplazo():
    """Un boceto viejo con texto en «… SHX» de usuario no rompe: cae al administrador de fuentes de OpenCascade, como
    cualquier fuente que falta."""
    assert fuentes.buscar_fuente("miletra SHX") is None
    assert perfiles.contornos_texto("A", "miletra SHX", 10)


# ---------------------------------------------------------------- BOC-28: corte en perfiles de un texto largo
def _sesion_con_boceto():
    s = api.Sesion()
    api.llamar(s, "create_sketch", {"plane": "XY", "name": "B"})
    return s


def test_boc28_perfiles_de_curvas_que_se_cruzan_dan_areas_exactas():
    """Un círculo de radio 10 cortado por una recta: dos segmentos circulares cuyas áreas suman π·100."""
    s = _sesion_con_boceto()
    api.llamar(s, "draw_circle", {"radius": 10})
    api.llamar(s, "draw_line", {"start_x": -20, "start_y": 4, "end_x": 20, "end_y": 4})
    perfiles = api.llamar(s, "get_sketch", {})["result"]["profiles"]
    areas = sorted(p["area"] for p in perfiles)
    d = 4.0
    menor = 100 * math.acos(d / 10) - d * math.sqrt(100 - d * d)
    assert areas == pytest.approx(sorted([menor, math.pi * 100 - menor]), rel=1e-6)


def test_boc28_texto_largo_sobre_un_circulo_cuenta_y_tiempo(monkeypatch):
    """200 «W» sobre un círculo de radio 20: ~14,8 mil perfiles. Medido: 4,7 s antes de BOC-28 (Python alrededor del
    Splitter) y 3,9 s después, en la misma PC y con la misma carga; el resto es OpenCascade. Tope holgado."""
    monkeypatch.setattr(perfiles, "_CACHE_PERFILES", {})    # sin caché de otro test: el tiempo medido es real
    s = _sesion_con_boceto()
    c = api.llamar(s, "draw_circle", {"radius": 20})["result"]["entities"][0]["id"]

    def correr():
        perfiles._CACHE_PERFILES.clear()
        return api.llamar(s, "add_text", {"text": "W" * 200, "height": 5, "path_entity": c, "fit_path": True})["result"]

    segundos, r = mejor_tiempo(correr, 25.0)
    assert 20000 < r["profiles"] < 24000
    assert segundos < 25.0
