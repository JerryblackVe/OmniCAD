"""B-1317: un plugin que llega como entry point de pip corre dentro de OmniCAD, sin proceso aparte, sin hash ni permisos, y
`get_plugin_permissions` contestaba «No hay un plugin .whl» en vez de decir que no está aislado."""
from types import SimpleNamespace

from omnicad import api, sdk


def _permisos(plugin):
    return api.llamar(api.Sesion(), "get_plugin_permissions", {"plugin": plugin})


def test_un_plugin_de_pip_dice_que_no_esta_aislado(monkeypatch, tmp_path):
    monkeypatch.setattr(sdk, "carpeta_datos", lambda: tmp_path)
    monkeypatch.setattr(sdk, "entry_points", lambda **_: [SimpleNamespace(name="depip", load=lambda: None)])
    r = _permisos("depip")
    assert r["ok"] and r["result"]["isolated"] is False and r["result"]["confinement"] == "in_process"
    assert r["result"]["approved"] is False and "sin proceso aparte" in r["result"]["note"]


def test_un_plugin_que_no_existe_sigue_siendo_un_error(monkeypatch, tmp_path):
    monkeypatch.setattr(sdk, "carpeta_datos", lambda: tmp_path)
    monkeypatch.setattr(sdk, "entry_points", lambda **_: [])
    r = _permisos("noesta")
    assert not r["ok"] and r["error_kind"] == "PLUGIN_NOT_LOADED"
