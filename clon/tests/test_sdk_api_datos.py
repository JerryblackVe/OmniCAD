"""P-274: herramientas y CLI, sin arrancar motores."""
import argparse
from types import SimpleNamespace

import pytest

from omnicad.api import herramientas_plugins as api
from omnicad.cli import cmd_plugin as cli


def test_entradas_mixtas(monkeypatch):
    tarea = {"inputs": {"tabla": {"format": "csv", "source": "file", "label": "Tabla"},
                        "caso": {"format": "json", "source": "parameters", "label": "Caso"},
                        "pieza": {"format": "step", "label": "Pieza"}}, "outputs": {}}
    monkeypatch.setattr(api.sdk_gestor_nativo, "instalados", lambda: {"motor": {"manifest": {
        "tasks": {"datos": tarea}}}})
    documento = object()
    vistos = []

    def iniciar(plugin, task, args, *, entradas, documento):
        vistos.append((entradas, documento))
        return SimpleNamespace(datos=lambda: {"job": "j"})

    monkeypatch.setattr(api.tareas, "iniciar", iniciar)
    sesion = SimpleNamespace(doc=documento, cuerpo=lambda ref: f"cuerpo:{ref}")
    seleccion = {"tabla": {"file": "medición.csv"}, "caso": {"parameters": True}, "pieza": ["c1"]}
    assert api.start_plugin_task(sesion, "motor", "datos", inputs=seleccion) == {"job": "j"}
    assert vistos == [({**seleccion, "pieza": ["cuerpo:c1"]}, documento)]


def _salidas(tmp_path, monkeypatch, json_bytes=b'{"largo":20}'):
    salidas = {}
    for nombre, formato, contenido in (("resumen", "json", json_bytes),
                                        ("tabla", "csv", ("a,b\n" + "1,2\n" * 10000).encode())):
        ruta = tmp_path / f"{nombre}.{formato}"
        ruta.write_bytes(contenido)
        salidas[nombre] = {"format": formato, "label": nombre, "bytes": len(contenido),
                           "resultado": api.tareas.leer_resultado(ruta, formato)}
    t = SimpleNamespace(id="j", titulo="Datos", estado="listo", resultados=salidas, tarea={"inputs": {}, "outputs": {
        "resumen": {"format": "json", "apply": "parameters"}, "tabla": {"format": "csv"}}})
    monkeypatch.setattr(api.tareas, "trabajo", lambda _: t)
    return t


def test_lectura_y_resumen(tmp_path, monkeypatch):
    t = _salidas(tmp_path, monkeypatch)
    r = api.get_plugin_task_result(None, "j")
    assert r["outputs"]["resumen"]["summary"] == {"bytes": 12, "keys": ["largo"]}
    assert r["outputs"]["tabla"]["summary"]["rows"] == 10000
    assert api.read_plugin_task_output(None, "j", "resumen")["value"] == {"largo": 20}
    pagina = api.read_plugin_task_output(None, "j", "tabla", 9990, 100)
    assert pagina["rows"] == [["1", "2"]] * 10 and pagina["total"] == 10000
    del t.resultados["tabla"]
    assert "kind" not in api.get_plugin_task_result(None, "j")


def test_json_grande_error_api(tmp_path, monkeypatch):
    _salidas(tmp_path, monkeypatch, b'"' + b'x' * (2**21) + b'"')
    with pytest.raises(api.error("OUTPUT_TOO_LARGE", "").__class__) as exc:
        api.read_plugin_task_output(None, "j", "resumen")
    assert exc.value.a_dict()["error_kind"] == "OUTPUT_TOO_LARGE"


def test_aplica_parametros_no_tabla(tmp_path, monkeypatch):
    _salidas(tmp_path, monkeypatch)
    vistos = []

    def aplicar(doc, job, nombre, puerto):
        vistos.append(puerto)
        return {"parameters": ["largo"]}

    monkeypatch.setattr(api.tareas, "aplicar_trabajo", aplicar)
    sesion = SimpleNamespace(doc=object())
    r = api.get_plugin_task_result(sesion, "j", apply=True)
    assert r["parameters"] == {"resumen": ["largo"]} and r["steps"] == {} and vistos == ["resumen"]
    with pytest.raises(api.error("INVALID_ARGUMENTS", "").__class__):
        api.get_plugin_task_result(sesion, "j", apply=True, outputs=["tabla"])
    assert vistos == ["resumen"]


def test_cli_exporta_y_lee(monkeypatch):
    parser = argparse.ArgumentParser()
    comun = argparse.ArgumentParser(add_help=False)
    comun.add_argument("--json", action="store_true")
    cli.registrar(parser.add_subparsers(), comun)
    ns = parser.parse_args(["plugin-task", "motor", "datos", "--input", "tabla=@medición,1.csv",
                            "--input", "caso=@parametros", "--export", "resumen=r.json",
                            "--read", "tabla", "--offset", "9990", "--limit", "100"])
    llamadas = []

    def llamar(sesion, nombre, datos):
        llamadas.append((nombre, datos))
        return {"ok": True, "result": {"job": "j", "state": "listo", "has_result": True}}

    monkeypatch.setattr(cli.util, "abrir_sesion", lambda _: (None, None, [], None))
    monkeypatch.setattr(cli.util, "api", lambda: SimpleNamespace(llamar=llamar))
    monkeypatch.setattr(cli.util, "mostrar", lambda *args: None)
    assert cli.correr_tarea(ns) == 0
    assert llamadas[0][1]["inputs"] == {"tabla": {"file": "medición,1.csv"}, "caso": {"parameters": True}}
    assert llamadas[1] == ("read_plugin_task_output", {"job": "j", "output": "tabla", "offset": 9990, "limit": 100})
    assert llamadas[2][1]["export_path"] == "r.json" and llamadas[2][1]["output"] == "resumen"
    assert cli._exportacion("viejo.stl", None) == ("viejo.stl", None)
    assert cli._exportacion("a=b.stl", "union") == ("a=b.stl", "union")
    with pytest.raises(cli.util.UsoError):
        cli._entradas(["tabla=@"])
    with pytest.raises(cli.util.UsoError):
        cli._exportacion("resumen=", None)
