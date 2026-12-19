# -*- coding: utf-8 -*-
"""H-68: preferencia «Crear un parámetro por cada medida de una operación nueva»."""
import pytest

from omnicad import api
from omnicad.timeline.documento import Documento


@pytest.fixture(autouse=True)
def _restaurar(tmp_path, monkeypatch):
    monkeypatch.setenv("OMNICAD_AJUSTES_INI", str(tmp_path / "aj.ini"))
    yield
    Documento.parametros_de_pasos = True


def _llamar(s, nombre, **a):
    r = api.llamar(s, nombre, a)
    assert r["ok"], r
    return r["result"]


def _caja(s):
    _llamar(s, "create_sketch", name="B")
    lado = _llamar(s, "draw_rectangle", x1=0, y1=0, x2=30, y2=20)["entities"][0]["id"]
    _llamar(s, "add_dimension", sketch="B", type="distance", entities=[lado], value="30")
    _llamar(s, "extrude", sketch="B", profile=0, distance="15")


def _de_pasos(s):
    return [p for p in _llamar(s, "get_parameters")["parameters"] if p.get("source") == "feature"]


def test_por_defecto_la_extrusion_crea_sus_parametros():
    s = api.Sesion()
    _caja(s)
    assert [p["role"] for p in _de_pasos(s)] == ["distancia", "conicidad"]


def test_apagada_no_crea_y_las_cotas_siguen_nombradas():
    s = api.Sesion()
    assert _llamar(s, "set_preference", key="modelo/parametros_pasos", value=False)["value"] is False
    _caja(s)
    nombres = [p["name"] for p in _llamar(s, "get_parameters")["parameters"]]
    assert _de_pasos(s) == [] and "d1" in nombres          # la cota del boceto sí: es su nombre


def test_apagada_deja_nombrar_a_mano_y_conserva_lo_que_ya_habia():
    s = api.Sesion()
    _caja(s)
    antes = _de_pasos(s)
    _llamar(s, "set_preference", key="modelo/parametros_pasos", value=False)
    _llamar(s, "extrude", sketch="B", profile=0, distance="alto=7", operation="join")
    nombres = {p["name"]: p for p in _de_pasos(s)}
    assert "alto" in nombres and nombres["alto"]["expression"] == "7"
    assert all(a["name"] in nombres for a in antes)          # los de la extrusión anterior siguen
    assert len(nombres) == len(antes) + 1                    # y la nueva solo creó el que se nombró


def test_la_sesion_real_lee_la_preferencia_guardada():
    api.llamar(api.Sesion(), "set_preference", {"key": "modelo/parametros_pasos", "value": False})
    Documento.parametros_de_pasos = True
    api.Sesion(autoguardado=False)
    assert Documento.parametros_de_pasos is True            # una sesión de prueba no toca el valor del proceso
    api.Sesion(autoguardado=True)
    assert Documento.parametros_de_pasos is False
