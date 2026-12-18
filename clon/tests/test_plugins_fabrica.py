"""P-570: los plugins de fábrica vienen instalados y activos al primer arranque; después son un plugin más."""
import re
import shutil
import sys
from pathlib import Path

import pytest

from omnicad import sdk, sdk_fabrica, sdk_paquetes
from omnicad.api import llamar
from omnicad.api.sesion import Sesion


@pytest.fixture
def entorno(monkeypatch, tmp_path):
    monkeypatch.setattr(sdk, "carpeta_datos", lambda: tmp_path / "datos")
    monkeypatch.setattr(sdk, "entry_points", lambda **_: [])
    monkeypatch.delenv("OMNICAD_PLUGINS", raising=False)
    monkeypatch.delenv("OMNICAD_SIN_FABRICA", raising=False)
    return tmp_path


def test_primer_arranque_instala_y_activa(entorno):
    assert sdk_fabrica.aprovisionar() == list(sdk_fabrica.IDS_DE_FABRICA)
    assert set(sdk.plugins_instalados()) == set(sdk_fabrica.IDS_DE_FABRICA)
    assert set(sdk.autorizados()) == set(sdk_fabrica.IDS_DE_FABRICA)
    assert (entorno / "datos" / sdk_fabrica.MARCA).is_file()
    assert sdk_fabrica.aprovisionar() == []          # el segundo arranque no hace nada


def test_lo_que_la_persona_decide_se_respeta(entorno):
    sdk_fabrica.aprovisionar()
    sdk.guardar_autorizados(())                      # la desactiva
    sdk_fabrica.aprovisionar()
    assert sdk.autorizados() == ()
    nombre = sdk_fabrica.IDS_DE_FABRICA[0]
    sdk.eliminar_plugin(nombre)                      # la elimina
    sdk_fabrica.aprovisionar()
    assert nombre not in sdk.plugins_instalados()


def test_actualizar_pisa_la_de_fabrica(entorno):
    sdk_fabrica.aprovisionar()
    nombre = sdk_fabrica.IDS_DE_FABRICA[0]
    sdk.guardar_autorizados(())
    destino = entorno / "datos" / "plugins" / f"{nombre}.whl"
    fuente = entorno / "fuente" / nombre
    shutil.copytree(sdk_fabrica.CARPETA_FUENTES / nombre, fuente, ignore=shutil.ignore_patterns("tests", "__pycache__"))
    pyproject = fuente / "pyproject.toml"
    pyproject.write_text(re.sub(r'(?m)^version = "[^"]+"', 'version = "99.0.0"', pyproject.read_text(encoding="utf-8")),
                         encoding="utf-8")
    nueva = sdk_paquetes.empaquetar(fuente, entorno / "nueva", sdk.GRUPO_ENTRADA, sdk._id_valido)
    original = destino.read_bytes()
    assert sdk.actualizar_plugin(nombre, nueva) == nombre
    assert destino.read_bytes() == nueva.read_bytes() != original


def test_ya_instalado_a_mano_no_se_activa(entorno):
    nombre = sdk_fabrica.IDS_DE_FABRICA[0]
    ruedas = sdk_fabrica.armar_ruedas(entorno / "ruedas")
    sdk.instalar_plugin(ruedas[0])
    assert sdk_fabrica.aprovisionar() == []
    assert sdk.autorizados() == () and nombre in sdk.plugins_instalados()


@pytest.mark.parametrize("variable", ["OMNICAD_PLUGINS", "OMNICAD_SIN_FABRICA"])
def test_variables_de_control_lo_apagan(entorno, monkeypatch, variable):
    monkeypatch.setenv(variable, ",")
    assert sdk_fabrica.aprovisionar() == []
    assert sdk.plugins_instalados() == {}


def test_cada_id_de_fabrica_tiene_fuente_y_rueda_valida(entorno):
    ruedas = sdk_fabrica.armar_ruedas(entorno / "ruedas")
    for nombre, ruta in zip(sdk_fabrica.IDS_DE_FABRICA, ruedas, strict=True):
        assert sdk_paquetes.inspeccionar(ruta, sdk.GRUPO_ENTRADA, sdk._id_valido).name == nombre


def test_list_plugins_marca_los_de_fabrica(entorno):
    sdk_fabrica.aprovisionar()
    r = llamar(Sesion(), "list_plugins", {})
    assert r["ok"]
    por_id = {p["id"]: p for p in r["result"]["plugins"]}
    assert all(por_id[i]["factory"] and por_id[i]["authorized"] for i in sdk_fabrica.IDS_DE_FABRICA)


def test_la_app_congelada_lanza_el_plugin_con_omnicad_y_no_con_la_cli(monkeypatch, tmp_path):
    """En la app instalada `sys.executable` puede ser omnicad-cli: no atiende `--anfitrion-plugin` y el plugin no cargaba."""
    from omnicad import sdk_proceso
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "omnicad-cli"))
    argv, _ = sdk_proceso._argv("a.whl", "patrones_pro")
    assert Path(argv[0]).name in ("OmniCAD", "OmniCAD.exe") and argv[1:] == ["--anfitrion-plugin", "a.whl", "patrones_pro"]


def test_si_no_se_puede_activar_no_queda_instalado_a_medias(entorno, monkeypatch):
    def falla(_nombres):
        raise OSError("disco lleno")
    bueno = sdk.guardar_autorizados
    monkeypatch.setattr(sdk, "guardar_autorizados", falla)
    assert sdk_fabrica.aprovisionar() == []
    assert sdk.plugins_instalados() == {} and not (entorno / "datos" / sdk_fabrica.MARCA).exists()
    monkeypatch.setattr(sdk, "guardar_autorizados", bueno)
    assert sdk_fabrica.aprovisionar() == list(sdk_fabrica.IDS_DE_FABRICA)      # el siguiente arranque lo termina
