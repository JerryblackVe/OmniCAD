# -*- coding: utf-8 -*-
"""P-22b: el diario del solver graba las llamadas de `resolver` (no los arrastres) y las reproduce."""
import json

import pytest

from omnicad import api
from omnicad.restricciones import Boceto, diario, resolver


@pytest.fixture(autouse=True)
def _sin_diario():
    yield
    diario.detener()


def _rect():
    b = Boceto()
    lineas = b.agregar_rectangulo((0, 0), (30, 20))
    b.agregar_restriccion("fijo", [b.curvas[lineas[0]].p1])
    c1 = b.agregar_cota("distancia", [lineas[0]], "50")
    c2 = b.agregar_cota("distancia", [lineas[1]], "25")
    return b, lineas, {c1: 50, c2: 25}


def test_graba_una_llamada_y_la_reproduce_igual(tmp_path):
    b, _l, valores = _rect()
    ruta = tmp_path / "d.jsonl"
    diario.iniciar(ruta)
    r = resolver(b, valores)
    assert diario.detener() == 1
    linea = json.loads(ruta.read_text(encoding="utf-8"))
    assert linea["resultado"]["gdl"] == r.gdl == 0 and linea["resultado"]["estado"] == "ok"
    rep = diario.reproducir(ruta)
    assert (rep["llamadas"], rep["coinciden"], rep["diferencias"]) == (1, 1, [])


def test_no_graba_arrastres_ni_graba_sin_activar(tmp_path):
    b, lineas, valores = _rect()
    resolver(b, valores)                                   # sin diario: nada
    ruta = tmp_path / "d.jsonl"
    diario.iniciar(ruta)
    pid = b.curvas[lineas[1]].p2
    resolver(b, valores, arrastrado=pid)                   # un arrastre no se graba
    assert diario.detener() == 0 and ruta.read_text(encoding="utf-8") == ""


def test_reproducir_marca_la_diferencia(tmp_path):
    b, _l, valores = _rect()
    ruta = tmp_path / "d.jsonl"
    diario.iniciar(ruta)
    resolver(b, valores)
    diario.detener()
    d = json.loads(ruta.read_text(encoding="utf-8"))
    d["resultado"]["gdl"] = 3                              # un diario «de otro solver»
    ruta.write_text(json.dumps(d) + "\n", encoding="utf-8")
    rep = diario.reproducir(ruta)
    assert rep["coinciden"] == 0 and rep["diferencias"] == [{"n": 1, "campo": "gdl", "grabado": 3, "ahora": 0}]


def test_un_fallo_del_diario_no_rompe_el_solver(tmp_path):
    b, _l, valores = _rect()
    diario.iniciar(tmp_path / "d.jsonl")
    (tmp_path / "d.jsonl").unlink()
    (tmp_path / "d.jsonl").mkdir()                         # ya no se puede abrir como archivo
    assert resolver(b, valores).ok
    assert not diario.activo() and diario.estado()["error"]


def test_herramientas_mcp(tmp_path):
    s = api.Sesion()
    ruta = str(tmp_path / "x.jsonl")
    assert api.llamar(s, "solver_journal_start", {"path": str(tmp_path / "x.txt")})["ok"] is False
    assert api.llamar(s, "solver_journal_start", {"path": ruta})["ok"]
    b, _l, valores = _rect()
    resolver(b, valores)
    resolver(b, valores)
    assert api.llamar(s, "solver_journal_stop", {})["result"]["calls"] == 2
    rep = api.llamar(s, "solver_journal_replay", {"path": ruta})["result"]
    assert rep["calls"] == rep["matching"] == 2 and rep["differences"] == []
    assert api.llamar(s, "solver_journal_replay", {"path": str(tmp_path / "no.jsonl")})["ok"] is False
    otra = api.llamar(s, "solver_journal_start", {"path": ruta})          # ya existe: no se vacía sin permiso
    assert otra["ok"] is False and otra["error_kind"] == "FILE_EXISTS"
    assert api.llamar(s, "solver_journal_replay", {"path": ruta})["result"]["calls"] == 2
    assert api.llamar(s, "solver_journal_start", {"path": ruta, "append": True})["ok"]
