"""P-276: API y CLI, sin iniciar motores."""
import argparse
from types import SimpleNamespace

import pytest

from omnicad.api import herramientas_plugins as api
from omnicad.cli import cmd_diagnostico as cli


def test_api(monkeypatch):
    llamadas = []

    def diagnosticar(plugin, motor, *, ejecutar):
        llamadas.append((plugin, motor, ejecutar))
        return {"integrity": True, "motors": []}

    monkeypatch.setattr(api.diagnostico, "diagnosticar", diagnosticar)
    assert api.diagnose_native_plugin(None, "motor", "calculo", False)["integrity"]
    assert llamadas == [("motor", "calculo", False)]


@pytest.mark.parametrize("estado,integridad,codigo", [("passed", True, 0), ("not_run", True, 0),
    ("not_declared", True, 0), ("failed", True, 1), ("not_granted", True, 1), ("passed", False, 1)])
def test_cli(monkeypatch, estado, integridad, codigo):
    parser = argparse.ArgumentParser()
    comun = argparse.ArgumentParser(add_help=False)
    comun.add_argument("--json", action="store_true")
    cli.registrar(parser.add_subparsers(), comun)
    ns = parser.parse_args(["plugin-diagnose", "motor", "--engine", "calculo", "--static", "--json"])
    llamadas = []

    def llamar(sesion, nombre, args):
        llamadas.append((nombre, args))
        return {"ok": True, "result": {"integrity": integridad, "motors": [{"state": estado}]}}

    monkeypatch.setattr(cli.util, "abrir_sesion", lambda _: (None, None, [], None))
    monkeypatch.setattr(cli.util, "api", lambda: SimpleNamespace(llamar=llamar))
    monkeypatch.setattr(cli.util, "mostrar", lambda *args: None)
    assert cli.diagnosticar(ns) == codigo
    assert llamadas == [("diagnose_native_plugin", {"plugin": "motor", "engine": "calculo", "run": False})]


def test_cli_ctrl_c(monkeypatch):
    def llamar(*args):
        raise KeyboardInterrupt

    monkeypatch.setattr(cli.util, "abrir_sesion", lambda _: (None, None, [], None))
    monkeypatch.setattr(cli.util, "api", lambda: SimpleNamespace(llamar=llamar))
    monkeypatch.setattr(cli.util, "decir", lambda *a, **k: None, raising=False)
    assert cli.diagnosticar(SimpleNamespace(plugin="motor", engine=None, static=False, json=False)) == 130
