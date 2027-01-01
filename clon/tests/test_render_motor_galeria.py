# -*- coding: utf-8 -*-
"""P-663: el agente elige el motor del render (placa o procesador) y lista la Galería."""
import io

import numpy as np
import pytest
from PIL import Image
from PySide6.QtWidgets import QApplication

from omnicad import api
from omnicad.ui import render as ur
from omnicad.ui.ventana import VentanaPrincipal


def _llamar(s, nombre, **argumentos):
    r = api.llamar(s, nombre, argumentos)
    assert r["ok"], r
    return r["result"]


@pytest.fixture
def sesion():
    s = api.Sesion()
    _llamar(s, "create_box", length=20, width=20, height=10)
    _llamar(s, "create_box", length=20, width=20, height=10, x=40)
    return s


def test_sin_ventana_la_placa_se_rechaza_y_la_galeria_lista_lo_hecho(sesion, tmp_path):
    r = api.llamar(sesion, "render_image", {"engine": "gpu", "width": 64, "height": 48})
    assert r["error_kind"] == "ENGINE_NOT_AVAILABLE" and "engine='cpu'" in " ".join(r["pistas"]), r
    assert _llamar(sesion, "list_render_gallery") == {"renders": []}
    ruta = tmp_path / "a.png"
    assert _llamar(sesion, "render_image", width=64, height=48, path=str(ruta))["engine"] == "cpu"
    (hecho,) = _llamar(sesion, "list_render_gallery")["renders"]
    assert (hecho["width"], hecho["height"], hecho["engine"], hecho["source"]) == (64, 48, "cpu", "agent")
    assert hecho["path"] == str(ruta.resolve())


@pytest.fixture
def en_vivo(sesion, monkeypatch):
    """La ventana de Renderizar de verdad, prestada a la sesión como en `ui/puente.py`; el dibujo por placa se finge."""
    QApplication.instance() or QApplication([])
    v = ur.VentanaRender(sesion.doc)
    v.cargados = []

    def dibujar(ancho, alto, ss, motor, transparente, progreso):
        v.lienzo.ultimo_motor, v.lienzo.ultimo_ss = "OpenGL", ss
        v.cargados.append(sorted(v.lienzo.objetos))
        return np.full((alto, ancho, 4), 255, np.uint8)
    monkeypatch.setattr(v.lienzo, "renderizar_imagen", dibujar)
    monkeypatch.setattr(v.lienzo, "gl_disponible", lambda: True)
    monkeypatch.setattr(v, "isVisible", lambda: True)
    principal = type("Principal", (), {"doc": sesion.doc, "_espacios": {"render": v},
                                       "_espacio_render": VentanaPrincipal._espacio_render})()
    sesion.render_por_placa = VentanaPrincipal.render_por_placa.__get__(principal)
    sesion.galeria_render = VentanaPrincipal.galeria_render.__get__(principal)
    yield sesion, v
    sesion.doc.modificado = False
    v.close()


def test_por_placa_dibuja_la_ventana_solo_los_cuerpos_pedidos_y_queda_en_la_galeria(en_vivo, tmp_path):
    s, v = en_vivo
    todos = sorted(v.lienzo.objetos)
    assert len(todos) == 2
    escena, camara = dict(v.lienzo.escena), v.lienzo.camara_dict()
    ruta = tmp_path / "p.png"
    r = _llamar(s, "render_image", engine="gpu", width=64, height=48, bodies=[todos[0]], path=str(ruta))
    assert r["engine"] == "gpu" and v.cargados == [[todos[0]]]
    with Image.open(ruta) as guardada:
        assert Image.open(io.BytesIO(r["image"].png)).size == guardada.size == (64, 48)
    # La ventana queda como estaba.
    assert sorted(v.lienzo.objetos) == todos and v.lienzo.escena == escena
    assert np.allclose(v.lienzo.camara_dict()['R'], camara['R'])
    (hecho,) = _llamar(s, "list_render_gallery")["renders"]
    assert (hecho["engine"], hecho["source"], hecho["path"]) == ("gpu", "window", str(ruta.resolve()))
    v.volver_a_renderizar(0)          # repite con los mismos cuerpos
    assert v.cargados[-1] == [todos[0]]


def test_sin_renderizar_abierto_la_placa_dice_que_hacer(en_vivo, monkeypatch):
    s, v = en_vivo
    monkeypatch.setattr(v, "isVisible", lambda: False)
    r = api.llamar(s, "render_image", {"engine": "gpu"})
    assert r["error_kind"] == "APP_NOT_RUNNING" and "Renderizar" in r["mensaje"], r
    monkeypatch.setattr(v, "isVisible", lambda: True)
    monkeypatch.setattr(v.lienzo, "gl_disponible", lambda: False)
    assert api.llamar(s, "render_image", {"engine": "gpu"})["error_kind"] == "ENGINE_NOT_AVAILABLE"


def test_si_la_placa_falla_lo_dice_y_no_quedan_calcomanias_de_otros_cuerpos(en_vivo, monkeypatch):
    s, v = en_vivo
    uno, otro = sorted(v.lienzo.objetos)
    monkeypatch.setattr(ur, "calcomanias_vigentes",
                        lambda *_a: [(c, {"calcomania": True, "cuerpo": c}) for c in (uno, otro)])
    vistas = []

    def dibujar(ancho, alto, ss, motor, transparente, progreso):
        v.lienzo.ultimo_motor, v.lienzo.ultimo_ss = "CPU", ss
        vistas.append([d["cuerpo"] for _i, d in v.lienzo.config.lienzos])
        return np.full((alto, ancho, 4), 255, np.uint8)
    monkeypatch.setattr(v.lienzo, "renderizar_imagen", dibujar)
    r = api.llamar(s, "render_image", {"engine": "gpu", "width": 64, "height": 48, "bodies": [otro]})
    assert r["ok"] and r["result"]["engine"] == "cpu" and "procesador" in " ".join(r["avisos"]), r
    assert vistas == [[otro]] and len(v.lienzo.config.lienzos) == 2
    assert [g["engine"] for g in _llamar(s, "list_render_gallery")["renders"]] == ["cpu"]
