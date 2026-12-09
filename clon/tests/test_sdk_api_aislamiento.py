"""P-271: contrato de estado, rechazo y CLI."""
import argparse
from types import SimpleNamespace

import pytest

from omnicad.api import herramientas_plugins as api
from omnicad.cli import cmd_plugin as cli


@pytest.mark.parametrize("disponible", [False, True])
def test_estado_api_y_cli(monkeypatch, disponible):
    estado = {"platform": "linux-x64", "available": disponible,
              "backend": "linux-namespaces" if disponible else None,
              "reason": None if disponible else "No disponible: aislamiento Linux"}
    monkeypatch.setattr(api.sdk_aislamiento_nativo, "estado_aislamiento", lambda: estado.copy())
    assert api.get_native_isolation_status(None) == estado
    parser = argparse.ArgumentParser()
    comun = argparse.ArgumentParser(add_help=False)
    comun.add_argument("--json", action="store_true")
    cli.registrar(parser.add_subparsers(), comun)
    ns = parser.parse_args(["plugin-isolation", "--json"])
    llamadas = []

    def llamar(sesion, nombre, args):
        llamadas.append((nombre, args))
        return {"ok": True, "result": api.get_native_isolation_status(sesion)}

    monkeypatch.setattr(cli.util, "abrir_sesion", lambda _: (None, None, [], None))
    monkeypatch.setattr(cli.util, "api", lambda: SimpleNamespace(llamar=llamar))
    monkeypatch.setattr(cli.util, "mostrar", lambda *args: None)
    assert cli.aislamiento(ns) == (0 if disponible else 1)
    assert llamadas == [("get_native_isolation_status", {})]


def test_rechazo_api_aislamiento():
    def falla():
        raise ValueError("No disponible: AppContainer sin verificar")

    with pytest.raises(api.error("NATIVE_UNAVAILABLE", "").__class__) as exc:
        api._tarea(falla)
    assert exc.value.a_dict()["error_kind"] == "NATIVE_UNAVAILABLE"


def test_fallo_cgroup_es_indisponibilidad():
    from omnicad.sdk_ejecutor_nativo import ControlesNoDisponibles

    def falla():
        raise ControlesNoDisponibles("Control no disponible")

    with pytest.raises(api.error("NATIVE_UNAVAILABLE", "").__class__) as exc:
        api._tarea(falla)
    assert exc.value.a_dict()["error_kind"] == "NATIVE_UNAVAILABLE"
