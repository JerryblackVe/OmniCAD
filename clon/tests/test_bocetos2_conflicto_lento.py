# -*- coding: utf-8 -*-
"""BOCETOS-2: editar una cota que deja un boceto de 40 curvas en conflicto casi singular (residuo ~3e-5 mm) bajaba el
costo ~0,1 % por trozo de Levenberg-Marquardt y daba 846 trozos (124 s) antes de decir «en conflicto». Ahora corta
cuando a ese ritmo faltan más de TROZOS_PARA_CUMPLIR trozos para cumplir, y el afinado de B-658 no se repite si no baja el
error a la mitad (B-1411: de 135 trozos y 18 s a ~33 y 5 s). Hallado por la tortura de bocetos (semilla 106)."""
import json
from pathlib import Path

import pytest

from omnicad import api
from omnicad.nucleo import aislado
from omnicad.restricciones import solver
from omnicad.timeline.documento import Documento


@pytest.mark.lento
def test_conflicto_casi_singular_corta_en_pocos_trozos(monkeypatch):
    datos = json.loads((Path(__file__).parent / "datos" / "bocetos2_conflicto_lento.json").read_text(encoding="utf-8"))
    s = api.Sesion()
    s.nuevo()
    s.reemplazar_doc(Documento.desde_dict(datos["doc"]))
    trozos = []
    original = solver._lm

    def contar(*a):
        trozos.append(1)
        return original(*a)

    def directo(tarea, args, tope, esperar=None):      # el ensayo en el mismo proceso: así se cuentan los trozos
        return json.loads(json.dumps(aislado._TAREAS_JSON[tarea](**{k: v for k, v in args.items() if k != "_cwd"}),
                                     default=str))

    monkeypatch.setattr(solver, "_lm", contar)
    monkeypatch.setattr(aislado, "correr_json", directo)
    nombre, args = datos["llamada"]
    r = api.llamar(s, nombre, args)
    assert not r["ok"] and r["error_kind"] == "SKETCH_OVERCONSTRAINED", r
    assert len(trozos) < 80, f"{len(trozos)} trozos (antes de BOCETOS-2: 846; con BOCETOS-2: 135)"
