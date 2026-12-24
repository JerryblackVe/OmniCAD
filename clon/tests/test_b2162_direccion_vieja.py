"""B-2162: una Solevación con «Dirección» guardada en la 0.4.0 (sin `version_solevacion`) abre con la misma pieza y avisa;
lo nuevo o editado usa la forma de hoy. Los volúmenes son los que da la 0.4.0."""
import pytest
from test_solido23_solevacion_receta_vieja import _circulos, _ok, _volumen

from omnicad.api import llamar
from omnicad.api.sesion import Sesion
from omnicad.nucleo import geometria as geo
from omnicad.timeline.documento import Documento

AVISO = "«Dirección» como en la versión anterior."


def _direccion(angulo, peso=1):
    return {"type": "direction", "angle": angulo, "weight": peso}


def _nueva(inicio, fin):
    """Cilindro r10×20 y, unida arriba, una solevación desde su cara a un círculo r5 en z 50."""
    sesion = Sesion()
    _ok(sesion, "create_cylinder", radius=10, height=20)
    arriba = _circulos(sesion, 50, 5)
    args = {"sections": [">Z", {"sketch": arriba, "profile": 0}], "operation": "join", "body": "Cuerpo1", "end_condition": fin}
    if inicio:
        lado = next(c["id"] for c in _ok(sesion, "find_faces", body="Cuerpo1")["faces"] if "cyl" in str(c).lower())
        args["start_condition"] = {"type": inicio, "face": lado, "weight": 1}
    _ok(sesion, "loft", **args)
    return sesion


def _como_la_040(sesion):
    """El mismo diseño como lo guardó la 0.4.0: su receta no trae `version_solevacion` ni `version_tope`."""
    receta = sesion.doc.a_dict()
    params = receta["operaciones"][-1]["params"]
    del params["version_solevacion"], params["version_tope"]
    sesion.doc = Documento.desde_dict(receta)
    return sesion


@pytest.mark.parametrize("inicio,fin,volumen", [
    (None, _direccion(20), 12418.8), (None, _direccion(20, 2), 13159.1), ("tangent", _direccion(20), 13113.8),
    ("smooth", _direccion(20), 13408.4), (None, _direccion(0), 11253.6)])
def test_b2162_lo_guardado_en_la_040_abre_igual_y_avisa(inicio, fin, volumen):
    sesion = _como_la_040(_nueva(inicio, fin))
    resultado = sesion.doc.resultados[-1]
    assert resultado.estado == "aviso" and AVISO in resultado.mensaje, resultado.mensaje
    assert _volumen(sesion.doc) == pytest.approx(volumen, rel=1e-3)


def _boceto(sesion, z, forma):
    plano = "XY" if not z else _ok(sesion, "create_construction_plane", plane="XY", offset=z)["plane"]["id"]
    return _ok(sesion, "sketch_from_spec", plane=plano, entities=[{"center": [0, 0], **forma}])["sketch"]["id"]


def _cuadrado(lado):
    return {"type": "rectangle", "width": lado, "height": lado}


@pytest.mark.parametrize("abajo,arriba,angulo,volumen,area", [
    ({"type": "circle", "radius": 10}, {"type": "circle", "radius": 5}, 20, 6135.64, 1522.14),
    (_cuadrado(20), _cuadrado(10), 30, 8435.27, 1938.08)])      # con lados rectos, sin el inglete de hoy
def test_b2162_de_boceto_a_boceto_en_solido_y_en_superficie(abajo, arriba, angulo, volumen, area):
    for herramienta, clave, medida, valor in (("loft", "sections", geo.volumen, volumen),
                                              ("create_surface_loft", "profiles", geo.area, area)):
        sesion = Sesion()
        secciones = [{"sketch": _boceto(sesion, z, f), "profile": 0} for z, f in ((0, abajo), (30, arriba))]
        _ok(sesion, herramienta, **{clave: secciones}, end_condition=_direccion(angulo))
        _como_la_040(sesion)
        resultado = sesion.doc.resultados[-1]
        assert resultado.estado == "aviso" and AVISO in resultado.mensaje, resultado.mensaje
        (cuerpo,) = sesion.doc.estado_final.cuerpos.values()
        assert geo.es_valida(cuerpo.forma) and medida(cuerpo.forma) == pytest.approx(valor, rel=1e-3)


def test_b2162_editar_pasa_a_la_forma_de_hoy_y_lo_dice():
    sesion = _nueva(None, _direccion(20))
    de_hoy = _volumen(sesion.doc)
    assert AVISO not in (sesion.doc.resultados[-1].mensaje or "") and abs(de_hoy - 12418.8) > 500
    _como_la_040(sesion)
    paso = sesion.doc.operaciones[-1]
    editado = llamar(sesion, "edit_feature", {"feature": paso.id, "params": {"cadena": True}})
    assert editado["ok"] and "La pieza cambió" in str(editado["avisos"]), editado
    assert _volumen(sesion.doc) == pytest.approx(de_hoy, rel=1e-6)
