"""B-2202: la misma receta arma otra pared según el procesador (en el Windows del servidor se cruzaba sola). Una Solevación
guardada antes avisa en vez de fallar; la nueva o editada sigue dando error."""
import pytest
from test_solido23_solevacion_receta_vieja import _circulos, _curva, _ok, _perfil, _volumen

from omnicad.api import llamar
from omnicad.api.sesion import Sesion
from omnicad.nucleo import revision
from omnicad.timeline import ops_solido
from omnicad.timeline.documento import Documento


@pytest.mark.parametrize("tipo,ref", [("solevacion", _perfil), ("sup_solevacion", _curva)])
def test_b2202_con_autointersecciones_lo_guardado_avisa_y_lo_nuevo_falla(monkeypatch, tipo, ref):
    sesion = Sesion()
    params = {"secciones": [ref(sesion, _circulos(sesion, z, r)) for z, r in ((0, 10), (40, 6))]}
    receta = sesion.doc.a_dict()
    receta["operaciones"].append({"tipo": tipo, "id": "guardado", "nombre": "Guardada",
                                  "params": {**params, "version_tope": 2, "version_solevacion": 2}})
    receta["marcador"] = len(receta["operaciones"])
    monkeypatch.setattr(ops_solido, "_cruces", lambda forma: (1, []))   # lo que contaba en esa máquina
    resultado = Documento.desde_dict(receta).resultados[-1]
    assert resultado.estado == "aviso" and "se autointerseca." in resultado.mensaje, resultado.mensaje
    if tipo == "solevacion":
        assert _volumen(Documento.desde_dict(receta)) > 0
    nuevo = llamar(sesion, "run_operation", {"type": tipo, "params": params})
    assert not nuevo["ok"] and "se autointerseca (1)" in nuevo["mensaje"], nuevo
    monkeypatch.undo()
    _ok(sesion, "run_operation", type=tipo, params=params)


def test_b2204_con_condicion_y_sin_guias_lo_guardado_avisa_y_lo_nuevo_falla(monkeypatch):
    """B-2204: `solevar` tiene su propio control cuando hay condición y no hay guías."""
    sesion = Sesion()
    params = {"secciones": [_perfil(sesion, _circulos(sesion, z, r)) for z, r in ((0, 10), (40, 6))],
              "condicion_inicio": {"tipo": "direccion", "angulo": "0 deg", "peso": "1"}}
    receta = sesion.doc.a_dict()
    receta["operaciones"].append({"tipo": "solevacion", "id": "guardado", "nombre": "Guardada",
                                  "params": {**params, "version_angulo": ops_solido.OpSolevacion.PARAMS["version_angulo"],
                                             "version_tope": 2, "version_solevacion": 5}})
    receta["marcador"] = len(receta["operaciones"])
    monkeypatch.setattr(revision, "_autointersecciones_seguras", lambda *a, **k: (1, [{"mensaje": "cara"}], True))
    resultado = Documento.desde_dict(receta).resultados[-1]
    assert resultado.estado == "aviso" and resultado.mensaje.count("se autointerseca.") == 1, resultado.mensaje
    assert _volumen(Documento.desde_dict(receta)) > 0
    nuevo = llamar(sesion, "run_operation", {"type": "solevacion", "params": params})
    assert not nuevo["ok"] and "se autointersecta." in nuevo["mensaje"], nuevo
