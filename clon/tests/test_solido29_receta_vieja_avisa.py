"""SOLIDO-29: lo que una Solevación guardada antes hace distinto se avisa (al abrir o al editar) y la línea central que
abre la pared de un tubo es un error, no un cuerpo roto."""
import math

import pytest
from test_solido23_solevacion_receta_vieja import _circulos, _curva, _ok, _perfil, _pieza, _vieja, _volumen

from omnicad.api import llamar
from omnicad.api.sesion import Sesion


def test_solido29_linea_larga_vieja_avisa_al_abrir_y_al_editar():
    sesion, tipo, params = _pieza((10,), (10,), 60)
    sesion.doc, resultado, _ = _vieja(sesion, tipo, params)
    assert resultado.estado == "aviso" and "pasa los perfiles" in resultado.mensaje, resultado.mensaje
    assert _volumen(sesion.doc) == pytest.approx(math.pi * 100 * 60, rel=1e-3)
    editado = llamar(sesion, "edit_feature", {"feature": "viejo", "params": {"cadena": False}})
    assert editado["ok"] and "La pieza cambió" in str(editado["avisos"]), editado
    assert sesion.doc.resultados[-1].estado == "aviso"         # es lo que la ventana muestra al Aceptar
    assert _volumen(sesion.doc) == pytest.approx(math.pi * 100 * 40, rel=1e-3)


@pytest.mark.parametrize("puntos", [None, [[0, 0], [5, 20], [0, 40]], [[0, 0], [9, 20], [0, 40]]])
def test_solido29_linea_justa_no_avisa(puntos):
    sesion, tipo, params = _pieza((10,), (10,), 40)
    if puntos:
        linea = _ok(sesion, "sketch_from_spec", plane="XZ", entities=[{"type": "spline", "points": puntos}])
        params["linea_central"] = [_curva(sesion, linea["sketch"]["id"])]
    _, resultado, _ = _vieja(sesion, tipo, params)
    assert resultado.estado == "ok", resultado.mensaje


def _placas(sesion, z, *xs):
    """Placa de 60×20 con agujeros de radio 4 en `xs`."""
    plano = _ok(sesion, "create_construction_plane", plane="XY", offset=z)["plane"]["id"] if z else "XY"
    return _ok(sesion, "sketch_from_spec", plane=plano,
               entities=[{"type": "rectangle", "center": [0, 0], "width": 60, "height": 20},
                         *({"type": "circle", "center": [x, 0], "radius": 4} for x in xs)])["sketch"]["id"]


def test_solido29_dos_agujeros_que_iban_al_mismo():
    sesion = Sesion()
    params = {"secciones": [_perfil(sesion, _placas(sesion, 0, -20, 0)), _perfil(sesion, _placas(sesion, 30, -2, 22))]}
    doc, resultado, _ = _vieja(sesion, "solevacion", params)
    assert resultado.estado == "aviso" and "distinto" in resultado.mensaje, resultado.mensaje
    assert _volumen(doc) == pytest.approx((1200 - 32 * math.pi) * 30, rel=1e-2)


def test_solido29_tubo_viejo_con_punta_avisa():
    sesion = Sesion()
    secciones = [_perfil(sesion, _circulos(sesion, z, 10, 6)) for z in (0, 30)]
    plano = _ok(sesion, "create_construction_plane", plane="XY", offset=60)["plane"]["id"]
    punta = _ok(sesion, "create_construction_point", type="tres_planos", references=["XZ", "YZ", plano])["point"]["id"]
    # la punta se guarda como la elige `loft`; los dos anillos, con `_perfil` (el perfil de afuera)
    _ok(sesion, "loft", sections=[{"sketch": secciones[0]["boceto"], "profile": 0}, punta])
    ref_punta = sesion.doc.operaciones[-1].p["secciones"][-1]
    _ok(sesion, "undo")
    doc, _, _ = _vieja(sesion, "solevacion", {"secciones": [*secciones, ref_punta]})
    assert doc.resultados[-1].estado == "aviso" and "distinto" in doc.resultados[-1].mensaje, doc.resultados[-1]


def _tubo_en_ese(desvio):
    sesion = Sesion()
    secciones = [_perfil(sesion, _circulos(sesion, z, 10, 6)) for z in (0, 40)]
    linea = _ok(sesion, "sketch_from_spec", plane="XZ", entities=[
        {"type": "spline", "points": [[0, 0], [desvio, 13], [-desvio, 26], [0, 40]]}])["sketch"]["id"]
    return llamar(sesion, "run_operation", {"type": "solevacion", "params": {
        "secciones": secciones, "linea_central": [_curva(sesion, linea)]}}), sesion


def test_solido29_linea_en_ese_que_abre_la_pared_es_error():
    r, sesion = _tubo_en_ese(4)
    assert not r["ok"] and "central la pared se abre" in r["mensaje"], r
    assert not sesion.doc.estado_final.cuerpos


def test_solido29_linea_en_ese_suave_sigue_andando():
    r, sesion = _tubo_en_ese(2)
    assert r["ok"] and r["result"]["status"] == "ok", r
    _volumen(sesion.doc)


def test_solido29_punta_con_linea_y_agujero_no_se_confunde_con_cruce():
    sesion = Sesion()
    abajo = _circulos(sesion, 0, 10, 6)
    plano = _ok(sesion, "create_construction_plane", plane="XY", offset=30)["plane"]["id"]
    punta = _ok(sesion, "create_construction_point", type="tres_planos", references=["XZ", "YZ", plano])["point"]["id"]
    linea = _ok(sesion, "sketch_from_spec", plane="XZ", entities=[
        {"type": "spline", "points": [[0, 0], [4, 15], [0, 30]]}])["sketch"]["id"]
    _ok(sesion, "loft", sections=[{"sketch": abajo, "profile": 0}, punta])
    ref_punta = sesion.doc.operaciones[-1].p["secciones"][-1]
    _ok(sesion, "undo")
    r = _ok(sesion, "run_operation", type="solevacion", params={
        "secciones": [_perfil(sesion, abajo), ref_punta], "linea_central": [_curva(sesion, linea)]})
    assert r["status"] == "ok", r
