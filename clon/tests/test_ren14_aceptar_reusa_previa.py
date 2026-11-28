"""REN-14: Aceptar un Barrido o una Solevación reusa la forma de la vista previa (0 cálculos del paso, 0 mallas nuevas:
la ventana malla por identidad de forma) y le corre el análisis de autointersecciones que la previa no hizo. Una forma
que se cruza sigue siendo un error (B-462), y el Engrosar, cuya previa difiere el análisis por dentro (B-630), recalcula."""
import json
from pathlib import Path

import pytest

from omnicad import api
from omnicad.timeline import ops_solido
from omnicad.timeline.documento import Documento
from omnicad.timeline.operaciones import Operacion, operacion_desde_dict

REPROS = json.loads((Path(__file__).parent / "datos" / "b462_autointersecciones.json").read_text(encoding="utf-8"))


@pytest.fixture
def calculos(monkeypatch):
    hechos, original = [], Operacion.calcular
    monkeypatch.setattr(Operacion, "calcular", lambda self, *a, **k: hechos.append(self.TIPO) or original(self, *a, **k))
    return hechos


def _sesion_con_bocetos():
    s = api.Sesion()
    for nombre, plano, entidad in (("Perfil", "XY", {"type": "circle", "center": [0, 0], "radius": 3}),
                                   ("Ruta", "YZ", {"type": "line", "start": [0, 0], "end": [0, 40]})):
        assert api.llamar(s, "sketch_from_spec", {"name": nombre, "plane": plano, "entities": [entidad]})["ok"]
    return s


def test_aceptar_el_barrido_reusa_la_forma_de_la_previa_sin_recalcular(calculos):
    s = _sesion_con_bocetos()
    assert api.llamar(s, "sweep", {"sketch": "Perfil", "path_sketch": "Ruta", "twist_angle": 40})["ok"]
    receta = s.doc.operaciones[-1].a_dict()
    assert api.llamar(s, "undo", {})["ok"]
    op = operacion_desde_dict(receta)
    previa, _ = s.doc.previsualizar(op)
    calculos.clear()
    s.doc.agregar(op)
    assert calculos == [] and s.doc.resultados[-1].estado == "ok"
    nuevos = [c for c in s.doc.estado_final.cuerpos.values() if c.op_id == op.id]
    assert nuevos and all(c.forma is previa.cuerpos[c.id].forma for c in nuevos)    # misma forma: la malla ya está
    assert s.doc._memo[op.id]["revisado"]      # un recálculo posterior no vuelve a analizar


def test_una_solevacion_que_se_cruza_sigue_siendo_un_error_al_aceptar(calculos, monkeypatch):
    monkeypatch.setattr(ops_solido, "PLAZO_CRUCES", 120.0)      # B-490: mide la guarda, no el reloj
    receta = REPROS["solevacion_cerrada_3_cuadrados_girados"]
    doc = Documento.desde_dict(dict(receta, operaciones=receta["operaciones"][:-1]))
    op = operacion_desde_dict(receta["operaciones"][-1])
    previa, _ = doc.previsualizar(op)                        # la previa no analiza: muestra el cuerpo
    assert previa.cuerpos
    calculos.clear()
    doc.agregar(op)
    assert calculos == []                                    # el error sale de la revisión, sin recalcular
    paso = doc.resultados[-1]
    assert paso.estado == "error" and "La solevación se autointerseca (" in paso.mensaje, paso.mensaje
    assert not doc.estado_final.cuerpos


def test_aceptar_el_engrosar_recalcula(calculos):
    s = api.Sesion()
    assert api.llamar(s, "create_surface_box", {"length": 20, "width": 20, "height": 20})["ok"]
    assert api.llamar(s, "thicken", {"faces": next(iter(s.doc.estado_final.cuerpos)), "thickness": 1})["ok"]
    receta = s.doc.operaciones[-1].a_dict()
    assert api.llamar(s, "undo", {})["ok"]
    op = operacion_desde_dict(receta)
    s.doc.previsualizar(op)
    calculos.clear()
    s.doc.agregar(op)
    assert calculos == ["engrosar"], s.doc.resultados[-1].mensaje
