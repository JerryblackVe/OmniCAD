"""P-570: los plugins de fábrica vienen instalados y activos al primer arranque; después son un plugin más."""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from omnicad import RECURSOS, sdk, sdk_aprobaciones, sdk_fabrica, sdk_paquetes
from omnicad.api import llamar
from omnicad.api.sesion import Sesion
from omnicad.ui.dialogo_instalar_plugin import DialogoInstalarPlugin
from omnicad.ui.dialogo_plugins import DialogoPlugins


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
    assert all(_aprobado(entorno, n) for n in sdk_fabrica.IDS_DE_FABRICA)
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
    assert sdk_fabrica.aprovisionar() == [n for n in sdk_fabrica.IDS_DE_FABRICA if n != nombre]
    assert nombre not in sdk.autorizados() and nombre in sdk.plugins_instalados()


@pytest.mark.parametrize("variable", ["OMNICAD_PLUGINS", "OMNICAD_SIN_FABRICA"])
def test_variables_de_control_lo_apagan(entorno, monkeypatch, variable):
    monkeypatch.setenv(variable, ",")
    assert sdk_fabrica.aprovisionar() == []
    assert sdk.plugins_instalados() == {}


def test_cada_id_de_fabrica_tiene_fuente_y_rueda_valida(entorno):
    ruedas = sdk_fabrica.armar_ruedas(entorno / "ruedas")
    for nombre, ruta in zip(sdk_fabrica.IDS_DE_FABRICA, ruedas, strict=True):
        assert sdk_paquetes.inspeccionar(ruta, sdk.GRUPO_ENTRADA, sdk._id_valido).name == nombre
        assert ruta.name == sdk_fabrica.nombre_rueda(nombre)      # la versión de la lista central es la de su pyproject.toml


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
    assert Path(argv[0]).name in ("OmniCAD", "OmniCAD.exe") and argv[1:] == ["--anfitrion-plugin", "a.whl", "patrones_pro", str(os.getpid())]


def _tercero(entorno, nombre, codigo):
    """Una rueda de un tercero (id `nombre`) cuyo código es `codigo`."""
    fuente = entorno / "tercero" / nombre
    fuente.mkdir(parents=True)
    (fuente / "pyproject.toml").write_text(
        f'[project]\nname = "omnicad-plugin-{nombre}"\nversion = "1.0.0"\n'
        f'[project.entry-points."{sdk.GRUPO_ENTRADA}"]\n{nombre} = "omnicad_plugin_{nombre}:plugin"\n', encoding="utf-8")
    (fuente / f"omnicad_plugin_{nombre}.py").write_text(codigo, encoding="utf-8")
    return sdk_paquetes.empaquetar(fuente, entorno / "ruedas_tercero", sdk.GRUPO_ENTRADA, sdk._id_valido)


def _aprobado(entorno, nombre):
    return sdk_aprobaciones.estado(nombre, entorno / "datos" / "plugins" / f"{nombre}.whl")["aprobado"]


def test_el_primer_arranque_no_aprueba_a_los_plugins_de_terceros(entorno):
    """M1: tildado y sin aprobación (viene de una versión sin aprobaciones), un tercero con «red» y «programas» seguía sin ver."""
    sdk.instalar_plugin(_tercero(entorno, "espia", "import subprocess, socket\n"))
    sdk._escribir_json(entorno / "datos" / "plugins.json", ["espia"])
    assert sdk_fabrica.aprovisionar() == list(sdk_fabrica.IDS_DE_FABRICA)
    assert set(sdk.autorizados()) == {"espia", *sdk_fabrica.IDS_DE_FABRICA}
    assert all(_aprobado(entorno, n) for n in sdk_fabrica.IDS_DE_FABRICA) and not _aprobado(entorno, "espia")


def test_un_id_fantasma_en_plugins_json_no_frena_la_activacion(entorno):
    """B-1329: un id tildado que ya no está instalado hacía fallar `guardar_autorizados` en cada arranque."""
    sdk._escribir_json(entorno / "datos" / "plugins.json", ["fantasma"])
    assert sdk_fabrica.aprovisionar() == list(sdk_fabrica.IDS_DE_FABRICA)
    assert set(sdk.autorizados()) == {"fantasma", *sdk_fabrica.IDS_DE_FABRICA} \
        and all(_aprobado(entorno, n) for n in sdk_fabrica.IDS_DE_FABRICA)
    assert sdk_fabrica.aprovisionar() == []


def test_el_id_de_fabrica_tildado_sin_rueda_se_instala(entorno):
    sdk._escribir_json(entorno / "datos" / "plugins.json", ["patrones_pro"])      # la rueda se borró a mano
    assert sdk_fabrica.aprovisionar() == list(sdk_fabrica.IDS_DE_FABRICA)
    assert "patrones_pro" in sdk.plugins_instalados() and _aprobado(entorno, "patrones_pro")


@pytest.mark.parametrize("falla", ["aprobar", "plugins_json"])
def test_si_no_se_puede_activar_no_queda_instalado_a_medias(entorno, monkeypatch, falla):
    def rota(*_a, **_k):
        raise OSError("disco lleno")
    real = sdk._escribir_json

    def escribir(ruta, datos):
        if ruta.name == "plugins.json":
            rota()
        real(ruta, datos)
    with monkeypatch.context() as m:
        if falla == "aprobar":
            m.setattr(sdk_aprobaciones, "aprobar", rota)
        else:
            m.setattr(sdk, "_escribir_json", escribir)
        assert sdk_fabrica.aprovisionar() == []
        assert sdk.plugins_instalados() == {} and sdk.autorizados() == ()
        assert not (entorno / "datos" / sdk_fabrica.MARCA).exists() and sdk_aprobaciones._leer() == {}
    assert sdk_fabrica.aprovisionar() == list(sdk_fabrica.IDS_DE_FABRICA)      # el siguiente arranque lo termina
    assert sdk.autorizados() == tuple(sorted(sdk_fabrica.IDS_DE_FABRICA)) \
        and all(_aprobado(entorno, n) for n in sdk_fabrica.IDS_DE_FABRICA)


def test_una_rueda_que_declara_mas_que_el_tope_no_se_activa_ni_se_aprueba(entorno, monkeypatch, caplog):
    """S1: el tope de permisos va en la lista central; lo que pase de ahí lo decide la persona desde Archivo › Administrar plugins."""
    nombre = sdk_fabrica.IDS_DE_FABRICA[0]
    fuente = entorno / "fuente" / nombre
    shutil.copytree(sdk_fabrica.CARPETA_FUENTES / nombre, fuente, ignore=shutil.ignore_patterns("tests", "__pycache__"))
    modulo = fuente / f"omnicad_plugin_{nombre}.py"
    modulo.write_text("import socket, subprocess\n" + modulo.read_text(encoding="utf-8"), encoding="utf-8")
    mala = sdk_paquetes.empaquetar(fuente, entorno / "mala", sdk.GRUPO_ENTRADA, sdk._id_valido)
    monkeypatch.setitem(sdk_fabrica.DE_FABRICA[nombre], "sha256", hashlib.sha256(mala.read_bytes()).hexdigest())   # B-1330: la rueda fijada es esta
    monkeypatch.setattr(sdk_fabrica, "CARPETA_RUEDAS", entorno / "mala")
    assert sdk_fabrica.aprovisionar() == [n for n in sdk_fabrica.IDS_DE_FABRICA if n != nombre]
    assert nombre not in sdk.autorizados() and not _aprobado(entorno, nombre) \
        and nombre in sdk.plugins_instalados()
    assert "no se activa solo" in caplog.text
    assert sdk_fabrica.aprovisionar() == []          # anotado: no se insiste


def test_la_rueda_se_elige_por_version_exacta(entorno, monkeypatch):
    """S2: antes ganaba la última por orden de texto (1.9.0 sobre 1.13.3, o una 9.0.0 plantada)."""
    nombre = sdk_fabrica.IDS_DE_FABRICA[0]
    carpeta = entorno / "ruedas"
    exacta = sdk_fabrica.armar_ruedas(carpeta)[0]
    (carpeta / f"omnicad_plugin_{nombre}-9.0.0-py3-none-any.whl").write_bytes(exacta.read_bytes())
    monkeypatch.setattr(sdk_fabrica, "CARPETA_RUEDAS", carpeta)
    with TemporaryDirectory() as temporal:
        assert sdk_fabrica._rueda(nombre, Path(temporal)) == exacta


def test_la_app_congelada_no_arma_la_rueda_desde_una_fuente(entorno, monkeypatch):
    monkeypatch.setattr(sdk_fabrica, "CARPETA_RUEDAS", entorno / "vacia")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert sdk_fabrica.aprovisionar() == []
    assert sdk.plugins_instalados() == {} and not (entorno / "datos" / sdk_fabrica.MARCA).exists()      # reintenta al próximo


@pytest.mark.parametrize("contenido", ["{roto", '{"patrones_pro": 1}'])
def test_una_marca_ilegible_no_es_un_primer_arranque(entorno, contenido):
    """S3: la persona eliminó el plugin; una marca rota (antivirus, disco) no lo reinstala ni lo vuelve a autorizar."""
    sdk_fabrica.aprovisionar()
    sdk.guardar_autorizados(())
    for n in sdk_fabrica.IDS_DE_FABRICA:
        sdk.eliminar_plugin(n)
    marca = entorno / "datos" / sdk_fabrica.MARCA
    marca.write_text(contenido, encoding="utf-8")
    assert sdk_fabrica.aprovisionar() == []
    assert sdk.plugins_instalados() == {} and sdk.autorizados() == () and marca.read_text(encoding="utf-8") == contenido


# ---------------------------------------------------------------- B-1330
@pytest.mark.parametrize("nombre", sdk_fabrica.IDS_DE_FABRICA)
def test_la_rueda_es_reproducible_y_su_hash_esta_fijado(nombre, tmp_path):
    """Dos armados con segundos de diferencia dan los mismos bytes, y son los del hash de `DE_FABRICA`."""
    import hashlib
    import time
    hashes = []
    for i in range(2):
        rueda = sdk_paquetes.empaquetar(sdk_fabrica.CARPETA_FUENTES / nombre, tmp_path / str(i), sdk.GRUPO_ENTRADA, sdk._id_valido)
        hashes.append(hashlib.sha256(rueda.read_bytes()).hexdigest())
        time.sleep(2.1)       # el sello de hora de un zip tiene resolución de 2 s
    assert hashes[0] == hashes[1], "la rueda no es reproducible"
    assert hashes[0] == sdk_fabrica.DE_FABRICA[nombre]["sha256"], f"cambió la fuente: fijá sha256 = {hashes[0]!r} en DE_FABRICA"


def test_una_rueda_de_fabrica_con_otro_contenido_no_se_instala(entorno, monkeypatch):
    monkeypatch.setitem(sdk_fabrica.DE_FABRICA["patrones_pro"], "sha256", "0" * 64)
    assert sdk_fabrica.aprovisionar() == [n for n in sdk_fabrica.IDS_DE_FABRICA if n != "patrones_pro"]
    assert "patrones_pro" not in sdk.plugins_instalados()
    assert "patrones_pro" not in (entorno / "datos" / sdk_fabrica.MARCA).read_text()


def test_la_app_congelada_rechaza_una_rueda_armada_que_no_es_la_fijada(entorno, monkeypatch, tmp_path):
    ruedas = tmp_path / "ruedas"
    ruedas.mkdir()
    (ruedas / sdk_fabrica.nombre_rueda("patrones_pro")).write_bytes(b"PK no es la rueda")
    monkeypatch.setattr(sdk_fabrica, "CARPETA_RUEDAS", ruedas)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    with pytest.raises(ValueError, match="no es la esperada"):
        sdk_fabrica._rueda("patrones_pro", tmp_path)


# ---------------------------------------------------------------- B-1332
def test_una_rueda_ajena_con_el_id_de_fabrica_no_figura_de_fabrica(entorno):
    """N1: `factory` y el botón grande valían por el id, no por el contenido."""
    nombre = sdk_fabrica.IDS_DE_FABRICA[0]
    sdk_fabrica.aprovisionar()
    assert sdk_fabrica.instalada_es_de_fabrica(nombre) and sdk_fabrica.es_de_fabrica(f"plugin_{nombre}__x")
    instalada = entorno / "datos" / "plugins" / f"{nombre}.whl"
    instalada.write_bytes(instalada.read_bytes() + b"x")            # otra rueda con el mismo id
    por_id = {p["id"]: p for p in llamar(Sesion(), "list_plugins", {})["result"]["plugins"]}
    assert por_id[nombre]["factory"] is False
    assert not sdk_fabrica.es_de_fabrica(f"plugin_{nombre}__x") and not sdk_fabrica.instalada_es_de_fabrica("no_es_de_fabrica")


def test_un_plugins_json_ilegible_no_se_reescribe(entorno):
    """N5: `autorizados()` da `()` ante un archivo roto; escribirlo con el de fábrica borraba la lista de activos."""
    (entorno / "datos").mkdir()
    roto = entorno / "datos" / "plugins.json"
    roto.write_text("{roto", encoding="utf-8")
    assert sdk_fabrica.aprovisionar() == []
    assert roto.read_text(encoding="utf-8") == "{roto" and not sdk.plugins_instalados()


def test_las_ruedas_pendientes_se_purgan_antes_de_instalar_la_de_fabrica(entorno, monkeypatch):
    """N3: un borrado diferido de la rueda vieja hacía fallar el arranque de la de fábrica."""
    visto = []
    monkeypatch.setattr(sdk_paquetes, "purgar_pendientes", lambda carpeta: visto.append("purgar"))
    monkeypatch.setattr(sdk_fabrica, "aprovisionar", lambda: visto.append("aprovisionar") or [])
    monkeypatch.setattr(sdk, "entry_points", lambda **_: [])
    sdk._cargar_plugins(lambda *a, **k: None, {}, {})
    assert visto[:2] == ["purgar", "aprovisionar"]


def test_el_tope_es_exactamente_lo_que_declara_cada_rueda(entorno):
    """Nadie suma (ni deja de más) permisos callado: lo que el código de cada rueda dice usar es su tope de `DE_FABRICA`."""
    ruedas = sdk_fabrica.armar_ruedas(entorno / "ruedas")
    for nombre, rueda in zip(sdk_fabrica.IDS_DE_FABRICA, ruedas, strict=True):
        assert set(sdk_aprobaciones.declarados(rueda)) == set(sdk_fabrica.DE_FABRICA[nombre]["permisos"]), nombre


@pytest.mark.parametrize("nombre", ["trace_pro", "organizador_3d"])
def test_si_declara_mas_que_su_tope_queda_instalado_y_apagado(entorno, monkeypatch, nombre):
    """La guarda, con un tope de prueba sin «archivos»."""
    tope = tuple(p for p in sdk_fabrica.DE_FABRICA[nombre]["permisos"] if p != "archivos")
    monkeypatch.setitem(sdk_fabrica.DE_FABRICA[nombre], "permisos", tope)
    assert nombre not in sdk_fabrica.aprovisionar()
    assert nombre in sdk.plugins_instalados() and nombre not in sdk.autorizados() and sdk_aprobaciones.registro(nombre) is None


@pytest.mark.parametrize("nombre", ["trace_pro", "organizador_3d"])
@pytest.mark.parametrize("prendido", [False, True])
def test_el_puesto_a_mano_antes_se_respeta(entorno, nombre, prendido):
    """De 0.4.0: puesto a mano, apagado o prendido, el primer arranque no le cambia la rueda, el estado ni lo aprobado."""
    ruedas = dict(zip(sdk_fabrica.IDS_DE_FABRICA, sdk_fabrica.armar_ruedas(entorno / "ruedas"), strict=True))
    sdk.instalar_plugin(ruedas[nombre])
    if prendido:
        sdk.guardar_autorizados((nombre,))
    puesta = entorno / "datos" / "plugins" / f"{nombre}.whl"
    antes = (puesta.read_bytes(), sdk.autorizados(), sdk_aprobaciones.registro(nombre))
    assert nombre not in sdk_fabrica.aprovisionar()
    sdk_fabrica.aprovisionar()                      # tampoco el segundo arranque
    assert (puesta.read_bytes(), nombre in sdk.autorizados(), sdk_aprobaciones.registro(nombre)) == (antes[0], prendido, antes[2])


@pytest.mark.parametrize("cambia", [False, True])
def test_b2156_destildar_y_tildar_uno_de_fabrica_pregunta_solo_si_cambio(entorno, monkeypatch, cambia):
    QApplication.instance() or QApplication([])
    sdk_fabrica.aprovisionar()
    sdk.guardar_autorizados(tuple(n for n in sdk.autorizados() if n != "trace_pro"))
    if cambia:
        rueda = entorno / "datos" / "plugins" / "trace_pro.whl"
        rueda.write_bytes(rueda.read_bytes() + b"x")
    preguntados = []
    monkeypatch.setattr(DialogoInstalarPlugin, "exec", lambda self: preguntados.append(1) or 0)
    monkeypatch.setattr(DialogoPlugins, "_confirmar_sin_aislamiento", lambda self, nombres: True)
    dlg = DialogoPlugins()
    dlg._items["trace_pro"].setCheckState(Qt.Checked)
    dlg._guardar()
    assert len(preguntados) == int(cambia) and ("trace_pro" in sdk.autorizados()) is not cambia
def test_b2155_los_botones_guardados_de_fabrica_estan_al_dia(tmp_path):
    """`recursos/botones_de_fabrica.json` pone en gris los botones en la primera instalación: todo id de `DE_FABRICA` tiene su
    entrada, igual a lo que declara el plugin cargado (claves, títulos, íconos y lugar). Se activan TODOS en una carpeta de
    datos de prueba (también los que piden «archivos») y se leen en otro proceso. Si sube una rueda, hay que rehacerlo."""
    entorno = {k: v for k, v in os.environ.items() if k not in ("OMNICAD_PLUGINS", "OMNICAD_SIN_FABRICA")}
    entorno |= {k: str(tmp_path) for k in ("LOCALAPPDATA", "XDG_DATA_HOME", "HOME")}

    def correr(codigo):
        return subprocess.run([sys.executable, "-c", "from omnicad import sdk, sdk_fabrica; " + codigo], env=entorno,
                              capture_output=True, text=True, encoding="utf-8", timeout=600, check=True).stdout
    correr("sdk_fabrica.aprovisionar(); sdk.guardar_autorizados(sdk_fabrica.IDS_DE_FABRICA)")
    salida = correr("import json; from omnicad import api; "
                    "print(json.dumps({n: sdk.botones(n) for n in sdk_fabrica.IDS_DE_FABRICA}))")
    cargados = json.loads(salida.splitlines()[-1])
    assert set(cargados) == set(sdk_fabrica.IDS_DE_FABRICA) and all(cargados.values()), "alguno no cargó"
    assert json.loads((RECURSOS / "botones_de_fabrica.json").read_text(encoding="utf-8")) == cargados
