"""P-285: cierre del SDK 2.1. La skill `omnicad-plugins` (instalada por `omnicad setup`), el recorrido de punta a punta
que ella describe y la auditoría de que cada herramienta de plugins llega a un agente por el MCP y por la CLI."""
import argparse
import json
import re
from pathlib import Path

import pytest
from test_sdk_dependencias_paquete import _paquete  # paquete nativo firmado, formato 9, con una biblioteca

from omnicad import api
from omnicad import sdk_paquetes_nativos as paquetes
from omnicad.cli import construir_parser, main, util

REPO = Path(__file__).resolve().parents[2]
SKILL = REPO / ".claude" / "skills" / "omnicad-plugins" / "SKILL.md"
CATALOGO = {h["nombre"]: h for h in api.catalogo()}
PLUGINS = {n for n in CATALOGO if "plugin" in n or "native" in n}


def _cuerpo():
    m = re.match(r"\A---\r?\n(.*?)\r?\n---\r?\n(.*)\Z", SKILL.read_text(encoding="utf-8"), re.S)
    assert m, "SKILL.md tiene que empezar con un frontmatter entre líneas ---"
    return m.group(1), m.group(2)


def _codigo(texto):
    return re.findall(r"`([^`]+)`", texto)


def _subcomandos():
    accion = next(a for a in construir_parser()._actions if isinstance(a, argparse._SubParsersAction))
    return accion.choices


# ---------------------------------------------------------------- la skill
def test_frontmatter_de_la_skill():
    bloque, texto = _cuerpo()
    claves = dict(re.findall(r"^([a-z]+): (.*)$", bloque, re.M))
    assert set(claves) == {"name", "description"} and claves["name"] == SKILL.parent.name == "omnicad-plugins"
    assert 100 <= len(claves["description"]) <= 1024
    for frase in ("plugin", ".whl", ".omplugin", "NO la uses"):
        assert frase in claves["description"]
    assert len(SKILL.read_text(encoding="utf-8").splitlines()) <= 150


def test_cada_herramienta_nombrada_existe_y_acepta_sus_argumentos():
    texto = _cuerpo()[1]
    nombradas = set()
    for s in _codigo(texto):
        m = re.match(r"([a-z][a-z0-9_]*)\((.*)\)$", s, re.S)
        if m:
            assert m.group(1) in CATALOGO, f"{s}: no está en api.catalogo()"
            nombradas.add(m.group(1))
            props = CATALOGO[m.group(1)]["esquema"]["properties"]
            for arg in re.findall(r"(\w+)=", m.group(2)):
                assert arg in props, f"{s}: {m.group(1)} no tiene el parámetro {arg}"
        elif re.fullmatch(r"[a-z]+(_[a-z0-9]+)+", s) and ("plugin" in s or "native" in s):
            assert s in CATALOGO, f"`{s}` no está en api.catalogo()"
            nombradas.add(s)
    # el ciclo de vida completo está contado, menos lo que a propósito se deja a la persona
    assert PLUGINS - nombradas <= set(), f"la skill no nombra: {sorted(PLUGINS - nombradas)}"


def test_cada_comando_omnicad_es_un_subcomando_real_con_opciones_reales():
    subs = _subcomandos()
    comandos = [s for s in _codigo(_cuerpo()[1]) if re.match(r"omnicad\s+[a-z]", s)]
    assert len(comandos) >= 6
    for texto in comandos:
        palabras = texto.split()
        assert palabras[1] in subs, f"`omnicad {palabras[1]}` no es un subcomando"
        opciones = {o for a in subs[palabras[1]]._actions for o in a.option_strings}
        for opcion in re.findall(r"--[a-z][a-z-]*", texto):
            assert opcion in opciones, f"`{texto}`: {opcion} no existe en omnicad {palabras[1]}"


def test_las_rutas_del_repo_que_nombra_existen():
    rutas = {r for s in _codigo(_cuerpo()[1]) for r in re.findall(r"(?:docs|clon/tests)/[\w./-]+\w", s)}
    assert {"docs/plugins/README.md", "clon/tests/plugins_prueba/motor_nativo", "clon/tests/plugins_prueba/python_externo"} <= rutas
    for r in rutas:
        assert (REPO / r).exists(), f"SKILL.md nombra {r} y no existe"


def test_la_skill_no_promete_lo_que_la_persona_decide():
    texto = _cuerpo()[1]
    assert "Autorizar" in texto and "NO podés" in texto
    for nombre in CATALOGO:   # no hay herramienta para autorizar ni para activar: la skill no puede mandar a buscarla
        assert not re.search(r"(authorize|grant|approve).*plugin|plugin.*(authorize|grant|approve)", nombre), nombre


# ---------------------------------------------------------------- omnicad setup la instala
@pytest.mark.parametrize("cliente, carpeta", [("claude-code", ".claude/skills"), ("cline", ".cline/skills"),
                                              ("opencode", ".config/opencode/skills")])
def test_setup_copia_las_tres_skills(cliente, carpeta, tmp_path, capsys):
    assert main(["setup", "--inicio", str(tmp_path), "--cliente", cliente, "--aplicar", "--json"]) == 0
    acciones = json.loads(capsys.readouterr().out)["result"]["actions"]
    assert [a["status"] for a in acciones if a["kind"] == "skill"] == ["done"] * 3
    for nombre in ("omnicad", "omnicad-plugins", "omnicad-lazy"):
        copia = tmp_path / carpeta / nombre / "SKILL.md"
        assert copia.read_bytes() == (REPO / ".claude" / "skills" / nombre / "SKILL.md").read_bytes()
    assert main(["setup", "--inicio", str(tmp_path), "--cliente", cliente, "--aplicar", "--json"]) == 0
    otra = json.loads(capsys.readouterr().out)["result"]["actions"]
    assert {a["status"] for a in otra if a["kind"] == "skill"} == {"unchanged"}      # idempotente


def test_la_app_instalada_lleva_las_tres_skills():
    spec = (REPO / "instalador" / "omnicad.spec").read_text(encoding="utf-8")
    assert '"skill_omnicad"' in spec and '"skill_omnicad_plugins"' in spec and '"skill_omnicad_lazy"' in spec


# ---------------------------------------------------------------- auditoría de MCP y CLI
def test_cada_herramienta_de_plugins_llega_por_la_cli():
    """`omnicad call <herramienta>` sirve para todas, salvo las que lanzan algo vivo: esas tienen su subcomando."""
    assert {"start_plugin_task", "retry_plugin_task", "start_plugin_optimization"} == set(util.SOLO_EN_VIVO)
    for nombre, camino in util.SOLO_EN_VIVO.items():
        assert nombre in CATALOGO
        sub = camino.split()[1]
        assert sub in _subcomandos(), f"{nombre}: la CLI promete `{camino}` y no existe"
    for nombre in sorted(PLUGINS - set(util.SOLO_EN_VIVO)):
        util.exigir_herramienta(nombre, CATALOGO)    # no lanza: `omnicad call` la acepta


def test_la_doc_de_agentes_lista_cada_herramienta_de_plugins():
    doc = (REPO / "docs" / "agentes" / "herramientas.md").read_text(encoding="utf-8")
    faltan = sorted(n for n in PLUGINS if f"`{n}`" not in doc)
    assert not faltan, f"docs/agentes/herramientas.md no las lista: {faltan} (regenerala con omnicad tools --markdown)"


# ---------------------------------------------------------------- el recorrido que la skill cuenta
def test_recorrido_python_empaquetar_y_revisar(tmp_path):
    """Pasos 2 y 3 de la skill con un ejemplo real: arma el .whl y lo revisa sin ejecutarlo."""
    carpeta = tmp_path / "medidas"
    carpeta.mkdir()
    for f in (REPO / "clon" / "tests" / "plugins_prueba" / "01_simple").iterdir():
        (carpeta / f.name).write_bytes(f.read_bytes())
    sesion = api.Sesion()
    armado = api.llamar(sesion, "pack_plugin", {"folder": str(carpeta)})
    assert armado["ok"], armado
    ruta = armado["result"].get("path") or armado["result"].get("output")
    revision = api.llamar(sesion, "check_plugin_package", {"path": ruta})
    assert revision["ok"] and revision["result"]["id"] == "medidas", revision


@pytest.fixture
def entorno(tmp_path, monkeypatch):
    from omnicad import sdk, sdk_ejecutor_nativo as ejecutor, sdk_gestor_nativo as gestor
    monkeypatch.setattr(sdk, "carpeta_datos", lambda: tmp_path / "datos")
    monkeypatch.setattr(gestor, "carpeta_datos", lambda: tmp_path / "datos")
    monkeypatch.setattr(gestor, "disponible", lambda: True)
    monkeypatch.setattr(gestor.aislamiento, "estado_aislamiento", lambda: {"available": True, "notice": None})
    monkeypatch.setattr(ejecutor, "Ejecucion", lambda *_a, **_k: pytest.fail("Sin autorización no corre nada"))
    return gestor


def test_recorrido_nativo_sin_la_autorizacion_de_la_persona(tmp_path, entorno):
    """Pasos 2 a 9 de la skill, solo con herramientas: revisar, instalar, mirar, intentar correr, quitar."""
    sesion = api.Sesion()
    ruta = str(_paquete(tmp_path / "ciencia.omplugin", paquetes.plataforma_actual()))
    llamar = lambda n, **a: api.llamar(sesion, n, a)    # noqa: E731

    revision = llamar("check_plugin_package", path=ruta)
    assert revision["ok"]
    assert llamar("install_native_plugin", path=ruta, sha256=revision["result"]["sha256"])["ok"]
    tareas = llamar("list_plugin_tasks", plugin="motor")["result"]["tasks"]
    assert [t["task"] for t in tareas] == ["prueba"]
    assert llamar("get_plugin_dependencies", plugin="motor")["result"]["dependencies"]["motor"]["components"] == ["Ciencia"]
    assert llamar("get_native_publisher_status", plugin="motor")["ok"]
    assert llamar("diagnose_native_plugin", plugin="motor", run=False)["ok"]
    # el agente NO puede saltear a la persona: sin autorizar, correr falla con un error claro y no ejecuta nada
    intento = llamar("start_plugin_task", plugin="motor", task="prueba")
    assert not intento["ok"] and intento["error_kind"] and intento["mensaje"]
    assert not entorno.concedido("motor")
    assert llamar("uninstall_native_plugin", plugin="motor")["ok"]
    assert not llamar("list_plugin_tasks", plugin="motor")["ok"]      # ya no existe: error, no una lista vieja
