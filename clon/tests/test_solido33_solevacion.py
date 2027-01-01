"""SOLIDO-33: B-2006 (esquinas redondeadas sin aviso), B-2018 (rieles que dejan la pared en cero) y B-2017 (la cerrada
tardaba en revisarse)."""
import math

import pytest
from OCP.BRep import BRep_Tool
from test_solido23_solevacion_receta_vieja import TUBO, Sesion, _circulos, _curva, _ok, _perfil, _volumen

from omnicad.api import llamar
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import superficies as sfc
from omnicad.timeline.documento import Documento


def _poligonos_con_riel():
    """Triángulo (z=0) y hexágono (z=40) de radio 10 con un riel curvo."""
    sesion = Sesion()
    secciones = []
    for z, lados in ((0, 3), (40, 6)):
        puntos = [[10 * math.cos(2 * math.pi * i / lados), 10 * math.sin(2 * math.pi * i / lados)] for i in range(lados)]
        plano = _ok(sesion, "create_construction_plane", plane="XY", offset=z)["plane"]["id"] if z else "XY"
        secciones.append(_ok(sesion, "sketch_from_spec", plane=plano, entities=[
            {"type": "line", "start": a, "end": b} for a, b in zip(puntos, puntos[1:] + puntos[:1], strict=True)
        ])["sketch"]["id"])
    riel = _ok(sesion, "sketch_from_spec", plane="XZ",
               entities=[{"type": "spline", "points": [[10, 0], [13, 20], [10, 40]]}])["sketch"]["id"]
    return sesion, {"secciones": [_perfil(sesion, b) for b in secciones], "carriles": [_curva(sesion, riel)]}


def test_b2006_el_contorno_liso_de_respaldo_avisa(monkeypatch):
    """Ninguna entrada probada hace fallar hoy el contorno partido por esquinas: se le hace fallar el primer intento."""
    sesion, params = _poligonos_con_riel()
    sin_falla = _ok(sesion, "run_operation", type="solevacion", params=params)
    assert sin_falla["status"] == "ok", sin_falla
    sfc._iniciar_opencascade()
    real, intentos = sfc.BRepOffsetAPI_ThruSections, []

    class Falla:
        def __init__(self, *a):
            self.real = real(*a)
            intentos.append(self)

        def __getattr__(self, nombre):
            return getattr(self.real, nombre)

        def IsDone(self):
            return self is not intentos[0] and self.real.IsDone()

    monkeypatch.setattr(sfc, "BRepOffsetAPI_ThruSections", Falla)
    sesion, params = _poligonos_con_riel()
    liso = _ok(sesion, "run_operation", type="solevacion", params=params)
    assert len(intentos) == 2
    assert liso["status"] == "aviso" and sfc.ESQUINAS_REDONDEADAS in str(liso), liso
    assert len(sfc.ESQUINAS_REDONDEADAS) <= 45


def _cintura(x):
    """Tubo 10/6 de 40 de alto con dos rieles opuestos que lo angostan `x` mm a media altura."""
    sesion = Sesion()
    secciones = [_circulos(sesion, 0, 10, 6), _circulos(sesion, 40, 10, 6)]
    rieles = [_ok(sesion, "sketch_from_spec", plane="XZ", entities=[
        {"type": "spline", "points": [[10 * lado, 0], [(10 - x) * lado, 20], [10 * lado, 40]]}])["sketch"]["id"]
        for lado in (1, -1)]
    return sesion, {"secciones": [_perfil(sesion, b) for b in secciones], "carriles": [_curva(sesion, r) for r in rieles]}


def test_b2018_rieles_que_dejan_la_pared_en_cero_se_rechazan():
    sesion, params = _cintura(4)
    r = llamar(sesion, "run_operation", {"type": "solevacion", "params": params})
    assert not r["ok"] and "Los rieles dejan la pared en cero." in r["mensaje"], r
    sesion, params = _cintura(3.9)                          # queda 0,1 mm: vale
    assert _ok(sesion, "run_operation", type="solevacion", params=params)["status"] == "ok"
    assert 0 < _volumen(sesion.doc) < TUBO


@pytest.mark.parametrize("version", [2, 3])
def test_b2018_lo_guardado_sigue_abriendo(version):
    sesion, params = _cintura(4)
    receta = sesion.doc.a_dict()
    receta["operaciones"].append({"tipo": "solevacion", "id": "guardado", "nombre": "Guardada",
                                  "params": {**params, "version_tope": 2, "version_solevacion": version}})
    receta["marcador"] = len(receta["operaciones"])
    doc = Documento.desde_dict(receta)
    assert doc.resultados[-1].estado != "error", doc.resultados[-1].mensaje      # en Windows avisa (B-2202)
    assert _volumen(doc) > 0


@pytest.mark.parametrize("x,version,volumen,error", [
    (4, 7, None, "Los rieles dejan la pared en cero."),
    (4, 2, 4882.4, None), (4, 3, 4882.4, None), (3, 7, 5673.1, None),
    (4.5, 7, None, "Los rieles abren la pared por el agujero."),
])
def test_b2507_si_el_kernel_devuelve_la_pieza_sin_cortar_se_reintenta(monkeypatch, x, version, volumen, error):
    """En GitHub Windows el corte del agujero volvía entero según el procesador; acá se simula en todos."""
    sesion, params = _cintura(x)
    receta = sesion.doc.a_dict()
    receta["operaciones"].append({"tipo": "solevacion", "id": "guardado", "nombre": "Guardada",
                                  "params": {**params, "version_tope": 2, "version_solevacion": version}})
    receta["marcador"] = len(receta["operaciones"])
    real = geo.booleano
    monkeypatch.setattr(geo, "booleano", lambda a, b, op, *r, **k: a if op == "cortar" else real(a, b, op, *r, **k))
    doc = Documento.desde_dict(receta)
    paso = doc.resultados[-1]
    if error:
        assert paso.estado == "error" and error in paso.mensaje, paso.mensaje
    else:
        assert paso.estado != "error", paso.mensaje
        assert _volumen(doc) == pytest.approx(volumen, rel=2e-4)


def test_b2018_el_paso_creado_o_editado_por_la_api_usa_la_version_de_hoy():
    sesion, params = _cintura(3)
    paso = _ok(sesion, "run_operation", type="solevacion", params=params)["id"]
    assert sesion.doc.operaciones[-1].p["version_solevacion"] == 7
    sesion.doc.operaciones[-1].p["version_solevacion"] = 2
    _ok(sesion, "edit_feature", feature=paso, params={"cadena": True})
    assert sesion.doc.operaciones[-1].p["version_solevacion"] == 7


@pytest.mark.parametrize("version,polos,volumen", [(4, 51, 11096.3), (3, 403, 11094.1)])
def test_b2017_la_cerrada_nueva_comparte_los_nudos(version, polos, volumen):
    """Anillo 6/3 cerrado por tres planos. Con 403 polos a lo ancho, revisar las autointersecciones pasaba de 30 s; la
    versión 3 (lo guardado) queda como estaba."""
    sesion = Sesion()
    bocetos = [_ok(sesion, "sketch_from_spec", plane=plano, entities=[
        {"type": "circle", "center": [x, 0], "radius": r} for r in (6, 3)])["sketch"]["id"]
        for plano, x in (("XZ", 30), ("YZ", 30), ("XZ", -30))]
    receta = sesion.doc.a_dict()
    receta["operaciones"].append({"tipo": "solevacion", "id": "anillo", "nombre": "Anillo", "params": {
        "secciones": [_perfil(sesion, b) for b in bocetos], "cerrada": True, "version_tope": 2, "version_solevacion": version}})
    receta["marcador"] = len(receta["operaciones"])
    doc = Documento.desde_dict(receta)
    (cuerpo,) = doc.estado_final.cuerpos.values()
    assert geo.es_valida(cuerpo.forma) and geo.volumen_exacto(cuerpo.forma) == pytest.approx(volumen, abs=0.3)
    sfc._iniciar_opencascade()
    assert [BRep_Tool.Surface_s(c).NbUPoles() for c in geo.caras(cuerpo.forma)] == [polos, polos]
