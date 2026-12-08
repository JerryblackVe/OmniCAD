"""P-275: contrato MCP/CLI de campos y renglones, sin lanzar motores."""
import argparse
from types import SimpleNamespace

import pytest

from omnicad.api import herramientas_plugins as api
from omnicad.cli import cmd_plugin as cli


def _salida(tmp_path, monkeypatch, formato, contenido):
    ruta = tmp_path / f"salida.{formato}"
    ruta.write_bytes(contenido)
    resultado = api.tareas.leer_resultado(ruta, formato)
    t = SimpleNamespace(id="j", estado="listo", resultados={"r": {
        "format": formato, "label": "Dato", "resultado": resultado, "bytes": len(contenido)}})
    monkeypatch.setattr(api.tareas, "trabajo", lambda _: t)
    return resultado


def test_gcode_api(tmp_path, monkeypatch):
    _salida(tmp_path, monkeypatch, "gcode", b"G21\nM83\nG1 X1 E2\n")
    assert api.read_plugin_task_output(None, "j", "r", 1, 100) == {
        "job": "j", "output": "r", "format": "gcode", "offset": 1, "lines": ["M83", "G1 X1 E2"], "total": 3}
    assert api.get_plugin_task_result(None, "j")["outputs"]["r"]["summary"]["extrude_mm"] == 2
    with pytest.raises(api.error("INVALID_ARGUMENTS", "").__class__, match="rejilla"):
        api.read_plugin_task_output(None, "j", "r", field="altura")


def test_campo_api(tmp_path, monkeypatch):
    vtk = (b"# vtk DataFile Version 4.2\n\nASCII\nDATASET POLYDATA\nPOINTS 36 double\n" + b"0 0 10\n" * 36
           + b"POLYGONS 12 48\n" + b"3 0 1 2\n" * 12 + b"POINT_DATA 36\nSCALARS altura double\n"
           b"LOOKUP_TABLE default\n" + b"10\n" * 36 + b"CELL_DATA 12\nSCALARS area double\n"
           b"LOOKUP_TABLE default\n" + b"50\n" * 12)
    _salida(tmp_path, monkeypatch, "vtk", vtk)
    r = api.read_plugin_task_output(None, "j", "r", 30, 100, "altura")
    assert r == {"job": "j", "output": "r", "format": "vtk", "offset": 30, "rows": [[10]] * 6,
                 "total": 36, "association": "point", "field": "altura"}
    assert api.read_plugin_task_output(None, "j", "r", 35, 100)["rows"] == [[0, 0, 10]]
    c = api.read_plugin_task_output(None, "j", "r", 11, 100, "area")
    assert c["rows"] == [[50]] and c["total"] == 12 and c["association"] == "cell"
    with pytest.raises(api.error("INVALID_ARGUMENTS", "").__class__) as exc:
        api.read_plugin_task_output(None, "j", "r", field="fantasma")
    assert exc.value.a_dict()["error_kind"] == "INVALID_ARGUMENTS"
    with pytest.raises(api.error("INVALID_ARGUMENTS", "").__class__):
        api.get_plugin_task_result(None, "j", apply=True)


def test_cli_field(monkeypatch):
    parser = argparse.ArgumentParser()
    comun = argparse.ArgumentParser(add_help=False)
    comun.add_argument("--json", action="store_true")
    cli.registrar(parser.add_subparsers(), comun)
    ns = parser.parse_args(["plugin-task", "motor", "campo", "--input", "campo=@malla.vtu",
                            "--read", "campo", "--field", "altura", "--offset", "30"])
    llamadas = []

    def llamar(sesion, nombre, argumentos):
        llamadas.append((nombre, argumentos))
        return {"ok": True, "result": {"job": "j", "state": "listo", "has_result": True}}

    monkeypatch.setattr(cli.util, "abrir_sesion", lambda _: (None, None, [], None))
    monkeypatch.setattr(cli.util, "api", lambda: SimpleNamespace(llamar=llamar))
    monkeypatch.setattr(cli.util, "mostrar", lambda *args: None)
    assert cli.correr_tarea(ns) == 0
    assert llamadas[0][1]["inputs"] == {"campo": {"file": "malla.vtu"}}
    assert llamadas[1] == ("read_plugin_task_output", {"job": "j", "output": "campo", "offset": 30,
                                                       "limit": 100, "field": "altura"})
    ns.read = None
    with pytest.raises(cli.util.UsoError, match="--field requiere --read"):
        cli.correr_tarea(ns)
    assert len(llamadas) == 2


def test_datos_no_aplicables_aunque_plugin_tenga_permiso(monkeypatch):
    tarea = {"title": "Campo", "inputs": {}, "outputs": {"r": {"format": "vtk", "label": "Campo"}}}
    monkeypatch.setattr(api.sdk_gestor_nativo, "instalados", lambda: {"motor": {"manifest": {
        "permissions": ["datos", "aplicar_resultados"], "tasks": {"campo": tarea}}}})
    monkeypatch.setattr(api.sdk_gestor_nativo, "concedido", lambda _: True)
    monkeypatch.setattr(api.sdk_gestor_nativo, "disponible", lambda: True)
    assert api.list_plugin_tasks(None)["tasks"][0]["can_apply"] is False
