"""P-273: contrato de puertos de las herramientas y CLI, sin lanzar motores."""
import argparse
from types import SimpleNamespace

import pytest

from omnicad.api import herramientas_plugins as api
from omnicad.cli import cmd_plugin as cli


@pytest.fixture
def instalados(monkeypatch):
    tarea = {"title": "Unir", "inputs": {"a": {"format": "stl", "label": "A"},
                                          "b": {"format": "stl", "label": "B"}},
             "outputs": {"union": {"format": "stl", "label": "Unión"}}}
    monkeypatch.setattr(api.sdk_gestor_nativo, "instalados", lambda: {"motor": {"manifest": {
        "permissions": ["mallas", "aplicar_resultados"], "tasks": {"unir": tarea}}}})
    monkeypatch.setattr(api.sdk_gestor_nativo, "concedido", lambda _: True)
    monkeypatch.setattr(api.sdk_gestor_nativo, "disponible", lambda: True)
    return tarea


def test_lista_y_lanza_por_puerto(monkeypatch, instalados):
    fila = api.list_plugin_tasks(None)["tasks"][0]
    assert set(fila["inputs"]) == {"a", "b"}
    assert fila["outputs"]["union"]["required"] is True
    vistos = []

    def iniciar(plugin, tarea, args, *, entradas):
        vistos.append((plugin, tarea, args, entradas))
        return SimpleNamespace(datos=lambda: {"job": "j"})

    monkeypatch.setattr(api.tareas, "iniciar", iniciar)
    sesion = SimpleNamespace(cuerpo=lambda ref: f"cuerpo:{ref}")
    assert api.start_plugin_task(sesion, "motor", "unir", inputs={"a": ["c1"], "b": ["c1"]}) == {"job": "j"}
    assert vistos == [("motor", "unir", None, {"a": ["cuerpo:c1"], "b": ["cuerpo:c1"]})]


@pytest.mark.parametrize("datos", [{"bodies": ["c1"]}, {"inputs": {"x": ["c1"]}},
                                   {"inputs": {"a": ["c1"], "b": []}},
                                   {"bodies": [], "inputs": {"a": ["c1"], "b": ["c2"]}}])
def test_seleccion_invalida_no_resuelve_cuerpos(instalados, datos):
    sesion = SimpleNamespace(cuerpo=lambda _: pytest.fail("No debe buscar cuerpos"))
    with pytest.raises(api.error("INVALID_ARGUMENTS", "").__class__) as exc:
        api.start_plugin_task(sesion, "motor", "unir", **datos)
    assert exc.value.a_dict()["error_kind"] == "INVALID_ARGUMENTS"


def test_resultados_y_aplicacion(monkeypatch):
    t = SimpleNamespace(titulo="Unir")
    salidas = {n: {"format": "stl", "label": n, "bytes": cantidad, "resultado": None}
               for n, cantidad in (("union", 24), ("solo_a", 12))}
    monkeypatch.setattr(api.tareas, "trabajo", lambda _: t)
    monkeypatch.setattr(api.tareas, "resultados_listos", lambda _: salidas)
    monkeypatch.setattr(api, "_resumen_salida", lambda s: {"kind": "mesh", "bbox": None, "bytes": s["bytes"]})
    aplicadas = []

    def aplicar(doc, job, nombre, puerto):
        aplicadas.append(puerto)
        return SimpleNamespace(id=f"paso-{puerto}")

    monkeypatch.setattr(api.tareas, "aplicar_trabajo", aplicar)
    sesion = SimpleNamespace(doc=object())
    r = api.get_plugin_task_result(sesion, "j", apply=True, outputs=["union"])
    assert r["outputs"]["solo_a"]["summary"]["bytes"] == 12
    assert r["step"] == "paso-union" and aplicadas == ["union"]
    with pytest.raises(api.error("INVALID_ARGUMENTS", "").__class__):
        api.get_plugin_task_result(sesion, "j", apply=True, outputs=["union", "fantasma"])
    assert aplicadas == ["union"]
    r = api.get_plugin_task_result(sesion, "j", apply=True)
    assert r["steps"] == {"union": "paso-union", "solo_a": "paso-solo_a"}


def test_cli_envia_puertos_y_aplica(monkeypatch):
    parser = argparse.ArgumentParser()
    comun = argparse.ArgumentParser(add_help=False)
    comun.add_argument("--json", action="store_true")
    cli.registrar(parser.add_subparsers(), comun)
    ns = parser.parse_args(["plugin-task", "motor", "unir", "--input", "a=c1", "--input", "b=c2,c3",
                            "--apply", "union", "--no-save"])
    llamadas = []

    def llamar(sesion, nombre, datos):
        llamadas.append((nombre, datos))
        return {"ok": True, "result": {"job": "j", "state": "listo", "has_result": True}}

    monkeypatch.setattr(cli.util, "abrir_sesion", lambda _: (None, None, [], None))
    monkeypatch.setattr(cli.util, "api", lambda: SimpleNamespace(llamar=llamar))
    monkeypatch.setattr(cli.util, "mostrar", lambda *args: None)
    assert cli.correr_tarea(ns) == 0
    assert llamadas[0][1]["inputs"] == {"a": ["c1"], "b": ["c2", "c3"]}
    assert llamadas[1][1]["apply"] is True and llamadas[1][1]["outputs"] == ["union"]
    antigua = parser.parse_args(["plugin-task", "motor", "unir", "--bodies", "c1", "--apply", "--no-save"])
    assert antigua.apply == "" and antigua.input is None
    with pytest.raises(SystemExit):
        parser.parse_args(["plugin-task", "motor", "unir", "--input", "a=c1", "--bodies", "c1"])


@pytest.mark.parametrize("pares", [["a=c1", "a=c2"], ["a="], ["a=c1,,c2"], ["a"]])
def test_cli_entrada_malformada(pares):
    with pytest.raises(cli.util.UsoError):
        cli._entradas(pares)
