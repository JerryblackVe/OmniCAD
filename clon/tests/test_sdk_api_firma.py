"""P-269: consulta pública MCP y códigos de salida CLI."""
import argparse
from types import SimpleNamespace

import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from _omplugin import escribir, manifiesto

from omnicad import sdk_firmas_nativas as firmas
from omnicad.api import herramientas_plugins as api
from omnicad.cli import cmd_diagnostico as cli


@pytest.mark.parametrize("estado", ["valid", "unsigned", "invalid", "unavailable"])
def test_api_cli_publicador(monkeypatch, estado):
    resultado = {"state": estado, "message": "Aviso", "name": None, "fingerprint": None}
    monkeypatch.setattr(api.sdk_gestor_nativo, "instalados", lambda: {"motor": {}})
    monkeypatch.setattr(api.sdk_gestor_nativo, "estado_publicador", lambda _: resultado)
    assert api.get_native_publisher_status(None, "motor") == resultado
    parser = argparse.ArgumentParser()
    comun = argparse.ArgumentParser(add_help=False)
    comun.add_argument("--json", action="store_true")
    cli.registrar(parser.add_subparsers(), comun)
    ns = parser.parse_args(["plugin-publisher", "motor", "--json"])
    llamadas = []

    def llamar(sesion, nombre, args):
        llamadas.append((nombre, args))
        return {"ok": True, "result": api.get_native_publisher_status(sesion, args["plugin"])}

    monkeypatch.setattr(cli.util, "abrir_sesion", lambda _: (None, None, [], None))
    monkeypatch.setattr(cli.util, "api", lambda: SimpleNamespace(llamar=llamar))
    monkeypatch.setattr(cli.util, "mostrar", lambda *args: None)
    assert cli.publicador(ns) == (0 if estado == "valid" else 1)
    assert llamadas == [("get_native_publisher_status", {"plugin": "motor"})]


def test_inspeccion_api_firma(tmp_path, monkeypatch):
    archivos = {"engines/motor.exe": b"motor"}
    m = manifiesto(archivos, format=5)
    monkeypatch.setattr(api.sdk_paquetes_nativos, "plataforma_actual", lambda: "win-amd64")
    ruta = escribir(tmp_path / "a.omplugin", archivos, m)
    assert api.check_plugin_package(None, str(ruta))["publisher"]["state"] == "unsigned"
    m = firmas.firmar(m, "Ejemplo", ec.generate_private_key(ec.SECP256R1()))
    assert api.check_plugin_package(None, str(escribir(ruta, archivos, m)))["publisher"] == firmas.estado_firma(m)
    m["version"] = "9.0.0"
    with pytest.raises(api.error("INVALID_PLUGIN_PACKAGE", "").__class__, match="Firma"):
        api.check_plugin_package(None, str(escribir(ruta, archivos, m)))
