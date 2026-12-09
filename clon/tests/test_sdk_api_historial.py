"""P-279: consulta y repetición de trabajos en MCP/CLI, sin iniciar motores."""
import argparse
from types import SimpleNamespace

import pytest

from omnicad.api import herramientas_plugins as api
from omnicad.cli import cmd_plugin as cli


def test_api_repetir(monkeypatch):
    llamadas = []
    t = SimpleNamespace(datos=lambda: {"job": "nuevo", "state": "corriendo"})
    monkeypatch.setattr(api.tareas, "repetir", lambda job: llamadas.append(job) or t)
    assert api.retry_plugin_task(None, "viejo") == t.datos()
    assert llamadas == ["viejo"]


@pytest.mark.parametrize("estado,codigo", [("listo", 0), ("fallido", 1)])
def test_cli_repetir(monkeypatch, estado, codigo):
    p = argparse.ArgumentParser()
    comun = argparse.ArgumentParser(add_help=False)
    comun.add_argument("--json", action="store_true")
    cli.registrar(p.add_subparsers(), comun)
    ns = p.parse_args(["plugin-retry", "viejo", "--json"])
    llamadas = []

    def llamar(sesion, nombre, args):
        llamadas.append((nombre, args))
        return {"ok": True, "result": {"job": "nuevo", "state": estado}}

    monkeypatch.setattr(cli.util, "abrir_sesion", lambda _: (None, None, [], None))
    monkeypatch.setattr(cli.util, "api", lambda: SimpleNamespace(llamar=llamar))
    monkeypatch.setattr(cli.util, "mostrar", lambda *a: None)
    assert cli.repetir_trabajo(ns) == codigo
    assert llamadas == [("retry_plugin_task", {"job": "viejo"})]


def test_cli_lista(monkeypatch):
    p = argparse.ArgumentParser()
    comun = argparse.ArgumentParser(add_help=False)
    comun.add_argument("--json", action="store_true")
    cli.registrar(p.add_subparsers(), comun)
    ns = p.parse_args(["plugin-jobs", "--json"])
    r = {"ok": True, "result": {"jobs": [{"job": "viejo", "recovered": True}]}}
    monkeypatch.setattr(cli.util, "abrir_sesion", lambda _: (None, None, [], None))
    monkeypatch.setattr(cli.util, "api", lambda: SimpleNamespace(llamar=lambda *_: r))
    vistos = []
    monkeypatch.setattr(cli.util, "mostrar", lambda *a: vistos.append(a))
    assert cli.listar_trabajos(ns) == 0 and vistos[0][1] == r
