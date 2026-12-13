"""P-517 · `plugin-test` (sdk_probador): casos declarativos en un JSON contra un plugin .whl, en una carpeta de datos
temporal; modo estricto; permisos delicados nunca concedidos solos; capacidades `sdk.ofrece`."""
import json
from pathlib import Path

import pytest

from omnicad import api, cli, sdk, sdk_probador
from omnicad.api import registro

EJEMPLOS = Path(__file__).parent / "plugins_prueba"
PYPROJECT = ('[project]\nname = "omnicad-plugin-dos"\nversion = "1.0.0"\n\n[project.entry-points."omnicad.plugins"]\n'
             'dos = "omnicad_plugin_dos:plugin"\n\n[build-system]\nrequires = ["setuptools>=61"]\n'
             'build-backend = "setuptools.build_meta"\n')
CODIGO = '''from omnicad import sdk

plugin = sdk.Plugin(2, descripcion="Dos herramientas de prueba.")


@plugin.herramienta("uno", "Devuelve un 1.")
def uno(sesion):
    return {"n": 1, "caja": [10.0, 20.0, 30.0]}


@plugin.herramienta("dos", "Crea una caja de 10 mm.", modifica=True)
def dos(sesion):
    return sdk.llamar(sesion, "create_box", {"length": 10, "width": 10, "height": 10})
'''


def _plugin(tmp_path, codigo=CODIGO):
    carpeta = tmp_path / "dos"
    carpeta.mkdir()
    (carpeta / "pyproject.toml").write_text(PYPROJECT, encoding="utf-8")
    (carpeta / "omnicad_plugin_dos.py").write_text(codigo, encoding="utf-8")
    return carpeta


def _casos(tmp_path, casos, **extra):
    ruta = tmp_path / "casos.json"
    ruta.write_text(json.dumps({"cases": casos, **extra}), encoding="utf-8")
    return ruta


def test_el_ejemplo_de_la_bisagra_pasa_con_volumen_y_caja(tmp_path):
    informe = sdk_probador.probar(EJEMPLOS / "05_accion", EJEMPLOS / "05_accion" / "casos.json", estricto=True)
    assert informe["ok"], informe
    assert informe["plugin"] == "bisagra" and informe["passed"] == 2 and informe["uncovered"] == []


def test_un_caso_que_no_se_cumple_dice_que_esperaba_y_que_dio(tmp_path):
    casos = _casos(tmp_path, [
        {"name": "bien", "tool": "uno", "expect": {"result": {"n": 1, "caja": [10, 20, 30]}}},
        {"name": "mal", "tool": "uno", "expect": {"result": {"n": 2}}},
        {"name": "sin herramienta", "tool": "no_existe"},
        {"name": "volumen", "tool": "dos", "expect": {"volume": 1000, "bbox": [10, 10, 10]}},
        {"name": "volumen mal", "tool": "dos", "expect": {"volume": 999}},
    ])
    informe = sdk_probador.probar(_plugin(tmp_path), casos)
    por_nombre = {c["name"]: c for c in informe["cases"]}
    assert por_nombre["bien"]["ok"] and por_nombre["volumen"]["ok"], informe
    assert "esperaba 2, dio 1" in por_nombre["mal"]["problems"][0]
    assert "no tiene la herramienta" in por_nombre["sin herramienta"]["problems"][0]
    assert "volume: esperaba 999" in por_nombre["volumen mal"]["problems"][0]
    assert informe["failed"] == 3 and informe["ok"] is False


def test_estricto_falla_si_algo_que_el_plugin_ofrece_no_tiene_caso(tmp_path):
    casos = _casos(tmp_path, [{"name": "solo uno", "tool": "uno"}])
    suelto = sdk_probador.probar(_plugin(tmp_path), casos)
    assert suelto["ok"] and suelto["uncovered"] == ["dos"]
    estricto = sdk_probador.probar(tmp_path / "dos", casos, estricto=True)
    assert estricto["ok"] is False and estricto["uncovered"] == ["dos"] and estricto["failed"] == 0


def test_probar_no_toca_el_estado_de_la_app_ni_lo_instalado(tmp_path):
    antes = (dict(sdk.CARGADOS), dict(registro._CATALOGO), sdk.carpeta_datos)
    sdk_probador.probar(_plugin(tmp_path), _casos(tmp_path, [{"name": "uno", "tool": "uno"}]))
    assert (dict(sdk.CARGADOS), dict(registro._CATALOGO), sdk.carpeta_datos) == antes
    assert not any(clave.startswith("plugin_dos__") for clave in registro._CATALOGO)


def test_los_permisos_delicados_no_se_conceden_solos_y_permissions_puede_achicar(tmp_path):
    carpeta = _plugin(tmp_path, "import socket  # noqa: F401\n" + CODIGO)
    informe = sdk_probador.probar(carpeta, _casos(tmp_path, [{"name": "uno", "tool": "uno"}]))
    assert "red" in informe["denied"] and "red" not in informe["granted"], informe
    chico = sdk_probador.probar(carpeta, _casos(tmp_path, [{"name": "crea", "tool": "dos", "expect": {"ok": False}}],
                                                permissions=["lee"]))
    assert chico["granted"] == ["lee"] and chico["ok"], chico      # sin «cambia» no puede crear la caja


@pytest.mark.parametrize("casos, dice", [
    ([], "«cases»"),
    ([{"name": "a"}], "«tool» u «operation»"),
    ([{"name": "a", "tool": "x"}, {"name": "a", "tool": "y"}], "repetido"),
    ([{"name": "a", "tool": "x", "operation": "y"}], "«tool» u «operation»"),
    ([{"name": "a", "tool": "x", "setup": [{"args": {}}]}], "«setup»"),
])
def test_un_archivo_de_casos_mal_hecho_dice_cual_caso_y_que_campo(tmp_path, casos, dice):
    with pytest.raises(sdk_probador.ErrorCasos, match=dice):
        sdk_probador.leer_casos(_casos(tmp_path, casos))


def test_la_cli_devuelve_0_con_todo_bien_y_1_si_falta_un_caso_en_estricto(tmp_path, capsys):
    carpeta, casos = _plugin(tmp_path), _casos(tmp_path, [{"name": "uno", "tool": "uno"}])
    assert cli.main(["plugin-test", str(carpeta), str(casos)]) == 0
    assert "1 de 1 casos bien" in capsys.readouterr().out
    assert cli.main(["plugin-test", str(carpeta), str(casos), "--strict", "--json"]) == 1
    informe = json.loads(capsys.readouterr().out)["result"]
    assert informe["uncovered"] == ["dos"] and informe["strict"] is True
    assert cli.main(["plugin-test", str(carpeta), str(tmp_path / "nada.json")]) == 2


def test_la_herramienta_del_mcp_prueba_en_otro_proceso(tmp_path):
    carpeta, casos = _plugin(tmp_path), _casos(tmp_path, [{"name": "uno", "tool": "uno"}])
    r = api.llamar(api.Sesion(), "test_plugin", {"path": str(carpeta), "cases": str(casos), "strict": True})
    assert r["ok"] and r["result"]["ok"] is False and r["result"]["uncovered"] == ["dos"], r
    mal = api.llamar(api.Sesion(), "test_plugin", {"path": str(carpeta), "cases": str(tmp_path / "nada.json")})
    assert mal["ok"] is False and mal["error_kind"] == "FILE_NOT_FOUND"


def test_las_capacidades_dicen_que_ofrece_esta_omnicad_y_un_nombre_nuevo_da_false():
    assert sdk.ofrece("paneles_vivos") and sdk.ofrece("capacidades")
    assert sdk.ofrece("algo_de_un_sdk_futuro") is False
    todas = sdk.capacidades()
    assert all(todas.values()) and set(todas) == set(sdk.CAPACIDADES)
    r = api.llamar(api.Sesion(), "get_plugin_capabilities", {})
    assert r["ok"] and r["result"] == {"sdk_version": sdk.VERSION_SDK, "capabilities": todas}
    # cada capacidad nace en una versión que existe y no pasa de la actual
    assert all(sdk._version(v) <= sdk._version(sdk.VERSION_SDK) for v in sdk.CAPACIDADES.values())
