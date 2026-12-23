"""SOLIDO-23: una Solevación guardada antes de SOLIDO-19/20 (sin `version_solevacion`) abre con el mismo cuerpo de antes y
un aviso; un paso nuevo o editado da el error."""
import math

import pytest

from omnicad.api import llamar
from omnicad.api.herramientas_boceto import boceto_activo
from omnicad.api.herramientas_solido import _ref_perfil
from omnicad.api.sesion import Sesion
from omnicad.timeline.documento import Documento

CONO = math.pi * 100 * 40                     # círculo de 10, macizo, 40 de alto
TUBO = math.pi * (100 - 36) * 40


def _ok(sesion, herramienta, **args):
    r = llamar(sesion, herramienta, args)
    assert r["ok"], r
    return r["result"]


def _circulos(sesion, z, *radios):
    plano = "XY"
    if z:
        plano = _ok(sesion, "create_construction_plane", plane="XY", offset=z)["plane"]["id"]
    return _ok(sesion, "sketch_from_spec", plane=plano,
               entities=[{"type": "circle", "center": [0, 0], "radius": r} for r in radios])["sketch"]["id"]


def _perfil(sesion, boceto):
    """El perfil más grande (el anillo, si hay agujero), como lo guarda la herramienta `loft`."""
    op, br = boceto_activo(sesion, boceto)
    return _ref_perfil(op, max(br.perfiles, key=lambda p: p.area), br)


def _curva(sesion, boceto):
    return {"tipo": "curva_boceto", "boceto": boceto, "curva": min(boceto_activo(sesion, boceto)[1].boceto.curvas)}


def _linea(sesion, hasta):
    return _ok(sesion, "sketch_from_spec", plane="XZ",
               entities=[{"type": "line", "start": [0, 0], "end": [0, hasta]}])["sketch"]["id"]


def _pieza(abajo, arriba, largo=None, superficie=False):
    """Sesión con una solevación entre dos perfiles, armada con la receta vieja: sin `version_solevacion`."""
    sesion = Sesion()
    secciones = [_circulos(sesion, 0, *abajo), _circulos(sesion, 40, *arriba)]
    tipo = "sup_solevacion" if superficie else "solevacion"
    params = {"secciones": [_curva(sesion, b) if superficie else _perfil(sesion, b)
                            for b in secciones]}
    if largo:
        params["linea_central"] = [_curva(sesion, _linea(sesion, largo))]
    return sesion, tipo, params


def _vieja(sesion, tipo, params):
    """Agrega el paso y lo reabre como lo hubiera guardado una versión anterior."""
    receta = sesion.doc.a_dict()
    receta["operaciones"].append({"tipo": tipo, "id": "viejo", "nombre": "Vieja", "params": params})
    receta["marcador"] = len(receta["operaciones"])
    doc = Documento.desde_dict(receta)
    return doc, doc.resultados[-1], doc.operaciones[-1]


def _volumen(doc):
    from omnicad.nucleo import geometria as geo
    (cuerpo,) = doc.estado_final.cuerpos.values()
    assert geo.es_valida(cuerpo.forma)
    return geo.volumen(cuerpo.forma)


@pytest.mark.parametrize("abajo,arriba,largo,volumen,aviso", [
    ((10, 6), (10,), None, CONO, "agujeros"),          # distinta cantidad: antes, macizo
    ((10, 6), (10, 6), 40, CONO, "agujeros"),          # con línea central no se hacían
    ((10,), (10,), 30, None, "no llega"),              # línea corta: antes daba cuerpo
])
def test_solido23_receta_vieja_da_el_cuerpo_de_antes(abajo, arriba, largo, volumen, aviso):
    sesion, tipo, params = _pieza(abajo, arriba, largo)
    doc, resultado, op = _vieja(sesion, tipo, params)
    assert op.p["version_solevacion"] == 1
    assert resultado.estado == "aviso" and aviso in resultado.mensaje, resultado.mensaje
    assert "\n" not in resultado.mensaje
    medido = _volumen(doc)
    if volumen:
        assert medido == pytest.approx(volumen, rel=1e-3)


@pytest.mark.parametrize("abajo,arriba,largo,texto", [
    ((10, 6), (10,), None, "distinta cantidad de agujeros"),
    ((10,), (10,), 30, "no llega a los perfiles"),
])
def test_solido23_paso_nuevo_o_editado_da_el_error(abajo, arriba, largo, texto):
    sesion, tipo, params = _pieza(abajo, arriba, largo)
    nuevo = llamar(sesion, "run_operation", {"type": tipo, "params": params})
    assert not nuevo["ok"] and texto in nuevo["mensaje"], nuevo
    sesion.doc, _, _ = _vieja(sesion, tipo, params)
    editado = llamar(sesion, "edit_feature", {"feature": "viejo", "params": {"cadena": True}})
    assert texto in str(editado), editado


def test_solido23_superficie_vieja_con_linea_corta():
    sesion, tipo, params = _pieza((10,), (10,), 30, superficie=True)
    doc, resultado, _ = _vieja(sesion, tipo, params)
    assert resultado.estado == "aviso" and "no llega" in resultado.mensaje, resultado.mensaje
    assert doc.estado_final.cuerpos


def test_solido23_paso_nuevo_hace_los_agujeros():
    sesion, tipo, params = _pieza((10, 6), (10, 6))
    r = _ok(sesion, "run_operation", type=tipo, params=params)
    assert r["status"] == "ok", r
    assert _volumen(sesion.doc) == pytest.approx(TUBO, rel=1e-3)


def test_solido23_editar_en_el_dialogo_pasa_a_las_reglas_de_hoy():
    from types import SimpleNamespace

    from omnicad.timeline.ops_solido import OpSolevacion
    from omnicad.ui.comando import Comando
    vieja = OpSolevacion("v", version_solevacion=1)
    nueva = Comando.crear_op(None, OpSolevacion, {}, SimpleNamespace(op=vieja))
    assert nueva.p["version_solevacion"] == 2


def test_receta_vieja_con_un_riel_y_perfiles_de_distintas_esquinas_da_cuerpo():
    """Triángulo a hexágono con un riel: partido por esquinas el kernel no cierra; cae al contorno liso, como antes."""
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
    doc, resultado, _op = _vieja(sesion, "solevacion", {"secciones": [_perfil(sesion, b) for b in secciones],
                                                        "carriles": [_curva(sesion, riel)]})
    assert resultado.estado != "error", resultado.mensaje
    assert _volumen(doc) == pytest.approx(7813, rel=0.01)
