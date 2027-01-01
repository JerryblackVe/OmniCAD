# -*- coding: utf-8 -*-
"""`omnicad setup` (conecta OmniCAD a Claude Code, OpenCode y Cline CLI) y la skill `.claude/skills/omnicad/SKILL.md`.

Ninguna prueba toca la configuración real: todo va a una carpeta temporal (`--inicio`), HOME apunta a otra carpeta
temporal y cualquier subproceso (`claude`) está prohibido salvo el simulado de la prueba que lo pide."""
import argparse
import importlib.metadata
import json
import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path
from types import SimpleNamespace

import pytest

from omnicad.cli import construir_parser, main
from omnicad.cli import cmd_setup

RAIZ = Path(__file__).resolve().parent.parent          # D:/PROGRAMA/clon
REPO = RAIZ.parent                                     # D:/PROGRAMA
SKILL = REPO / ".claude" / "skills" / "omnicad" / "SKILL.md"
PYTHON = str(Path(sys.executable).absolute()).replace("\\", "/")


@pytest.fixture(autouse=True)
def aislar(monkeypatch, tmp_path_factory):
    """HOME falso, `claude` inexistente y subprocesos prohibidos: un error de código nunca toca lo real."""
    falso = tmp_path_factory.mktemp("home_falso")
    monkeypatch.setenv("USERPROFILE", str(falso))
    monkeypatch.setenv("HOME", str(falso))
    monkeypatch.setenv("APPDATA", str(falso / "AppData" / "Roaming"))
    monkeypatch.delenv("CLINE_MCP_SETTINGS_PATH", raising=False)
    monkeypatch.delenv("CODEX_HOME", raising=False)
    monkeypatch.setattr(cmd_setup, "_buscar", lambda nombre: None)

    def prohibido(*a, **k):
        raise AssertionError("se intentó correr un subproceso real")
    monkeypatch.setattr(cmd_setup, "_ejecutar", prohibido)
    return falso


@pytest.fixture
def home(tmp_path):
    carpeta = tmp_path / "usuario"
    carpeta.mkdir()
    return carpeta


def correr(capsys, *argv):
    capsys.readouterr()
    codigo = main([str(a) for a in argv])
    salida = capsys.readouterr()
    return codigo, salida.out, salida.err


def setup_json(capsys, home, *extra):
    codigo, out, _ = correr(capsys, "setup", "--inicio", home, "--json", *extra)
    return codigo, json.loads(out)


def estados(res):
    return {(a["client"], a["kind"]): a["status"] for a in res["result"]["actions"]}


def instantanea(carpeta):
    # Se excluyen __pycache__ y *.pyc: son caches de bytecode que el intérprete genera en el
    # árbol fuente cuando la suite importa el complemento (p. ej. test_abrir_externo); el
    # instalador (cmd_setup._archivos) no los copia, y el contenido FUENTE se sigue comparando
    # byte a byte, así que el test no se debilita.
    return {str(p.relative_to(carpeta)): p.read_bytes() for p in sorted(carpeta.rglob("*"))
            if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc"}


ENTRADA_OPENCODE = {"type": "local", "command": [PYTHON, "-m", "omnicad.servidor_mcp"], "enabled": True,
                    "timeout": 600000}
ENTRADA_CLAUDE = {"type": "stdio", "command": PYTHON, "args": ["-m", "omnicad.servidor_mcp"], "env": {}}
ENTRADA_CLINE = {"transport": {"type": "stdio", "command": PYTHON, "args": ["-m", "omnicad.servidor_mcp"]}}
AJUSTES_CLINE = Path(".cline") / "data" / "settings" / "cline_mcp_settings.json"


def _escribir(ruta, datos):
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(json.dumps(datos, indent=2), encoding="utf-8")


# ---------------------------------------------------------------- sin --aplicar: no escribe nada
def test_sin_aplicar_no_escribe_nada(capsys, home):
    codigo, res = setup_json(capsys, home, "--cliente", "todos")
    assert codigo == 0 and res["ok"] and res["result"]["applied"] is False
    assert set(estados(res).values()) == {"pending"} and len(res["result"]["actions"]) == 5   # 2 MCP + 3 skills
    assert list(home.rglob("*")) == []                  # ni carpetas ni archivos


def test_sin_aplicar_texto_dice_que_es_un_plan(capsys, home):
    codigo, out, _ = correr(capsys, "setup", "--inicio", home)
    assert codigo == 0 and "PLAN" in out and "--aplicar" in out and "omnicad.servidor_mcp" in out
    assert list(home.rglob("*")) == []


def test_sin_aplicar_con_configuracion_existente_no_la_toca(capsys, home):
    _escribir(home / ".claude.json", {"mcpServers": {"otro": {"command": "x"}}})
    _escribir(home / ".config" / "opencode" / "opencode.json", {"mcp": {"otro": {"type": "local"}}})
    antes = instantanea(home)
    correr(capsys, "setup", "--inicio", home)
    assert instantanea(home) == antes                   # ni .bak ni cambios


# ---------------------------------------------------------------- --aplicar: Claude Code
def test_aplicar_claude_code_fusiona_sin_borrar_y_respalda(capsys, home):
    original = {"numStartups": 7, "mcpServers": {"otro": {"type": "stdio", "command": "x", "args": ["-y"], "env": {}}}}
    _escribir(home / ".claude.json", original)
    bytes_originales = (home / ".claude.json").read_bytes()
    codigo, res = setup_json(capsys, home, "--cliente", "claude-code", "--aplicar")
    assert codigo == 0 and estados(res) == {("claude-code", "mcp"): "done", ("claude-code", "skill"): "done"}
    datos = json.loads((home / ".claude.json").read_text(encoding="utf-8"))
    assert datos["numStartups"] == 7                                    # lo demás intacto
    assert datos["mcpServers"]["otro"] == original["mcpServers"]["otro"]  # el otro servidor sigue
    assert datos["mcpServers"]["omnicad"] == ENTRADA_CLAUDE
    assert (home / ".claude.json.bak").read_bytes() == bytes_originales  # copia del estado previo
    assert not (home / ".config").exists()                              # solo se tocó Claude Code


def test_aplicar_claude_code_crea_el_archivo_si_no_existe(capsys, home):
    codigo, res = setup_json(capsys, home, "--cliente", "claude-code", "--aplicar")
    assert codigo == 0
    assert json.loads((home / ".claude.json").read_text(encoding="utf-8")) == {"mcpServers": {"omnicad": ENTRADA_CLAUDE}}
    assert not (home / ".claude.json.bak").exists()                     # no había nada que respaldar


# ---------------------------------------------------------------- --aplicar: OpenCode
def test_aplicar_opencode_fusiona_sin_borrar_y_respalda(capsys, home):
    ruta = home / ".config" / "opencode" / "opencode.json"
    original = {"$schema": "https://opencode.ai/config.json", "model": "x/y",
                "mcp": {"otro": {"type": "local", "command": ["a"], "enabled": False}}}
    _escribir(ruta, original)
    bytes_originales = ruta.read_bytes()
    codigo, res = setup_json(capsys, home, "--cliente", "opencode", "--aplicar")
    assert codigo == 0 and estados(res) == {("opencode", "mcp"): "done", ("opencode", "skill"): "done"}
    datos = json.loads(ruta.read_text(encoding="utf-8"))
    assert datos["model"] == "x/y" and datos["mcp"]["otro"] == original["mcp"]["otro"]
    assert datos["mcp"]["omnicad"] == ENTRADA_OPENCODE
    assert (ruta.parent / "opencode.json.bak").read_bytes() == bytes_originales
    assert not (home / ".claude").exists()


def test_opencode_crea_opencode_json_con_esquema_si_no_hay_config(capsys, home):
    codigo, _ = setup_json(capsys, home, "--cliente", "opencode", "--aplicar")
    assert codigo == 0
    datos = json.loads((home / ".config" / "opencode" / "opencode.json").read_text(encoding="utf-8"))
    assert datos == {"$schema": "https://opencode.ai/config.json", "mcp": {"omnicad": ENTRADA_OPENCODE}}


def test_opencode_edita_el_jsonc_existente_y_no_crea_otro_archivo(capsys, home):
    ruta = home / ".config" / "opencode" / "opencode.jsonc"
    _escribir(ruta, {"mcp": {"otro": {"type": "local", "command": ["a"]}}})        # JSON estricto con extensión .jsonc
    codigo, _ = setup_json(capsys, home, "--cliente", "opencode", "--aplicar")
    assert codigo == 0
    assert set(json.loads(ruta.read_text(encoding="utf-8"))["mcp"]) == {"otro", "omnicad"}
    assert not (ruta.parent / "opencode.json").exists() and (ruta.parent / "opencode.jsonc.bak").is_file()


def test_opencode_con_comentarios_no_se_reescribe(capsys, home):
    ruta = home / ".config" / "opencode" / "opencode.jsonc"
    ruta.parent.mkdir(parents=True)
    ruta.write_text('{\n  // mis servidores\n  "mcp": {"otro": {"type": "local", "command": ["a"],},},\n}\n', encoding="utf-8")
    antes = ruta.read_bytes()
    codigo, res = setup_json(capsys, home, "--cliente", "opencode")       # plan: informa, no es una falla
    assert codigo == 0 and estados(res)[("opencode", "mcp")] == "manual"
    codigo, res = setup_json(capsys, home, "--cliente", "opencode", "--aplicar")
    assert codigo == 1 and estados(res)[("opencode", "mcp")] == "manual"   # no se pudo completar solo
    accion = next(a for a in res["result"]["actions"] if a["kind"] == "mcp")
    assert accion["merge"] == {"mcp": {"omnicad": ENTRADA_OPENCODE}} and "a mano" in accion["message"]
    assert ruta.read_bytes() == antes and not list(ruta.parent.glob("*.bak"))   # intacto y sin respaldo inútil
    assert (home / ".config" / "opencode" / "skills" / "omnicad" / "SKILL.md").is_file()  # la skill sí se copia


# ---------------------------------------------------------------- --aplicar: Cline CLI
def test_aplicar_cline_fusiona_sin_borrar_respalda_y_copia_la_skill(capsys, home):
    ruta = home / AJUSTES_CLINE
    otro = {"transport": {"type": "stdio", "command": "npx", "args": ["-y", "@playwright/mcp@latest"]}}
    remoto = {"transport": {"type": "streamableHttp", "url": "https://mcp.vercel.com"},
              "oauth": {"authorizationRequired": True}}
    _escribir(ruta, {"mcpServers": {"playwright": otro, "vercel": remoto}})
    bytes_originales = ruta.read_bytes()
    codigo, res = setup_json(capsys, home, "--cliente", "cline", "--aplicar")
    assert codigo == 0 and estados(res) == {("cline", "mcp"): "done", ("cline", "skill"): "done"}
    servidores = json.loads(ruta.read_text(encoding="utf-8"))["mcpServers"]
    assert list(servidores) == ["playwright", "vercel", "omnicad"]
    assert servidores["playwright"] == otro and servidores["vercel"] == remoto      # lo demás, intacto
    assert servidores["omnicad"] == ENTRADA_CLINE
    assert (ruta.parent / "cline_mcp_settings.json.bak").read_bytes() == bytes_originales
    assert (home / ".cline" / "skills" / "omnicad" / "SKILL.md").read_bytes() == SKILL.read_bytes()
    assert not (home / ".claude").exists() and not (home / ".config").exists()      # solo se tocó Cline


def test_cline_crea_el_archivo_si_no_existe_y_no_lleva_bom(capsys, home):
    codigo, _ = setup_json(capsys, home, "--cliente", "cline", "--aplicar")
    assert codigo == 0
    ruta = home / AJUSTES_CLINE
    assert not ruta.read_bytes().startswith(b"\xef\xbb\xbf")        # Cline no lee un JSON con BOM
    assert json.loads(ruta.read_text(encoding="utf-8")) == {"mcpServers": {"omnicad": ENTRADA_CLINE}}
    assert not list(ruta.parent.glob("*.bak"))                      # no había nada que respaldar


def test_cline_sin_aplicar_no_escribe_nada(capsys, home):
    _escribir(home / AJUSTES_CLINE, {"mcpServers": {}})
    antes = instantanea(home)
    codigo, res = setup_json(capsys, home, "--cliente", "cline")
    assert codigo == 0 and estados(res) == {("cline", "mcp"): "pending", ("cline", "skill"): "pending"}
    assert next(a for a in res["result"]["actions"] if a["kind"] == "mcp")["merge"] == {"mcpServers": {"omnicad": ENTRADA_CLINE}}
    assert instantanea(home) == antes


def test_cline_idempotente_y_reconoce_la_forma_plana_de_la_documentacion(capsys, home):
    codigo, res = setup_json(capsys, home, "--cliente", "cline", "--aplicar")
    assert set(estados(res).values()) == {"done"}
    primera = instantanea(home)
    codigo, res = setup_json(capsys, home, "--cliente", "cline", "--aplicar")
    assert codigo == 0 and set(estados(res).values()) == {"unchanged"} and instantanea(home) == primera
    plana = {"mcpServers": {"omnicad": {"command": PYTHON, "args": ["-m", "omnicad.servidor_mcp"], "disabled": False}}}
    _escribir(home / AJUSTES_CLINE, plana)                          # forma de docs.cline.bot: también vale
    codigo, res = setup_json(capsys, home, "--cliente", "cline", "--aplicar")
    assert estados(res)[("cline", "mcp")] == "unchanged"
    assert json.loads((home / AJUSTES_CLINE).read_text(encoding="utf-8")) == plana


def test_cline_actualiza_el_comando_y_conserva_lo_del_usuario(capsys, home):
    _escribir(home / AJUSTES_CLINE, {"mcpServers": {"omnicad": {
        "command": "C:/viejo/python.exe", "args": ["-m", "omnicad.servidor_mcp"], "env": {"A": "1"},
        "disabled": True, "autoApprove": ["get_scene_info"]}}})
    codigo, res = setup_json(capsys, home, "--cliente", "cline", "--aplicar")
    assert codigo == 0 and estados(res)[("cline", "mcp")] == "done"
    entrada = json.loads((home / AJUSTES_CLINE).read_text(encoding="utf-8"))["mcpServers"]["omnicad"]
    assert entrada["transport"] == {**ENTRADA_CLINE["transport"], "env": {"A": "1"}}      # comando nuevo, env conservado
    assert entrada["disabled"] is True and entrada["autoApprove"] == ["get_scene_info"]   # lo que puso el usuario
    assert "command" not in entrada and "args" not in entrada                             # sin la forma plana vieja


def test_cline_json_roto_es_un_error_y_no_se_toca(capsys, home):
    ruta = home / AJUSTES_CLINE
    ruta.parent.mkdir(parents=True)
    ruta.write_text("{esto no es json", encoding="utf-8")
    codigo, res = setup_json(capsys, home, "--cliente", "cline", "--aplicar")
    assert codigo == 1 and estados(res)[("cline", "mcp")] == "error"
    assert ruta.read_text(encoding="utf-8") == "{esto no es json" and not list(ruta.parent.glob("*.bak"))
    assert estados(res)[("cline", "skill")] == "done"               # una falla no frena lo demás


def test_en_la_app_instalada_no_pide_pip_install(capsys, monkeypatch, home):
    """ENSAYO-INST: congelada (AppImage o .exe) el MCP que registra trae todo adentro: «pip install -e .» no aplica."""
    def sin_paquete(nombre):
        raise importlib.metadata.PackageNotFoundError(nombre)
    monkeypatch.setattr(importlib.metadata, "distribution", sin_paquete)
    argv = ("--cliente", "claude-code", "--skill-origen", SKILL.parent)
    assert any("pip install" in a for a in setup_json(capsys, home, *argv)[1]["avisos"])
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert not any("pip install" in a for a in setup_json(capsys, home, *argv)[1]["avisos"])


def test_cline_con_todos_solo_si_esta_instalado(capsys, home):
    codigo, res = setup_json(capsys, home)                          # sin ~/.cline: ni lo toca ni lo crea
    assert all(c != "cline" for c, _ in estados(res)) and any("Cline CLI no está instalado" in a for a in res["avisos"])
    (home / ".cline").mkdir()
    codigo, res = setup_json(capsys, home, "--aplicar")
    assert codigo == 0 and estados(res)[("cline", "mcp")] == "done" and estados(res)[("cline", "skill")] == "done"
    assert json.loads((home / AJUSTES_CLINE).read_text(encoding="utf-8"))["mcpServers"]["omnicad"] == ENTRADA_CLINE
    assert not (home / ".config" / "opencode" / "skills").exists()   # OpenCode sigue con la skill de ~/.claude/skills


def test_cline_respeta_cline_mcp_settings_path_salvo_con_inicio(capsys, monkeypatch, aislar, tmp_path):
    propia = tmp_path / "otro" / "mis_servidores.json"
    monkeypatch.setenv("CLINE_MCP_SETTINGS_PATH", str(propia))
    codigo, out, _ = correr(capsys, "setup", "--cliente", "cline", "--aplicar", "--json")
    assert codigo == 0 and json.loads(propia.read_text(encoding="utf-8"))["mcpServers"]["omnicad"] == ENTRADA_CLINE
    assert not (aislar / AJUSTES_CLINE).exists()                    # el archivo por defecto no se tocó
    carpeta = tmp_path / "con_inicio"
    carpeta.mkdir()
    setup_json(capsys, carpeta, "--cliente", "cline", "--aplicar")  # con --inicio la variable se ignora
    assert (carpeta / AJUSTES_CLINE).is_file()


def test_json_roto_es_un_error_y_no_se_toca(capsys, home):
    (home / ".claude.json").write_text("{esto no es json", encoding="utf-8")
    codigo, res = setup_json(capsys, home, "--cliente", "claude-code", "--aplicar")
    assert codigo == 1 and estados(res)[("claude-code", "mcp")] == "error"
    assert (home / ".claude.json").read_text(encoding="utf-8") == "{esto no es json"
    assert estados(res)[("claude-code", "skill")] == "done"             # una falla no frena lo demás


# ---------------------------------------------------------------- idempotencia y actualización
def test_idempotente_dos_veces_no_duplica_ni_reescribe(capsys, home):
    _escribir(home / ".claude.json", {"mcpServers": {"otro": {"command": "x"}}})
    _escribir(home / ".config" / "opencode" / "opencode.json", {"mcp": {"otro": {"type": "local"}}})
    codigo, res = setup_json(capsys, home, "--aplicar")
    assert codigo == 0 and set(estados(res).values()) == {"done"}
    despues_de_la_primera = instantanea(home)
    codigo, res = setup_json(capsys, home, "--aplicar")
    assert codigo == 0 and set(estados(res).values()) == {"unchanged"}
    assert instantanea(home) == despues_de_la_primera                   # mismos archivos, mismos bytes, sin .bak nuevos
    datos = json.loads((home / ".claude.json").read_text(encoding="utf-8"))
    assert list(datos["mcpServers"]) == ["otro", "omnicad"]
    codigo, res = setup_json(capsys, home)                              # el plan posterior también dice "ya está"
    assert set(estados(res).values()) == {"unchanged"}


def test_actualiza_la_entrada_si_cambio_el_python_y_conserva_lo_demas(capsys, home):
    ruta = home / ".config" / "opencode" / "opencode.json"
    _escribir(ruta, {"mcp": {"omnicad": {"type": "local", "command": ["C:/viejo/python.exe", "-m", "omnicad.servidor_mcp"],
                                         "enabled": False, "environment": {"A": "1"}}}})
    _escribir(home / ".claude.json", {"mcpServers": {"omnicad": {"type": "stdio", "command": "C:/viejo/python.exe",
                                                                  "args": ["-m", "omnicad.servidor_mcp"], "env": {}}}})
    codigo, res = setup_json(capsys, home, "--aplicar")
    assert codigo == 0 and estados(res)[("opencode", "mcp")] == "done" and estados(res)[("claude-code", "mcp")] == "done"
    entrada = json.loads(ruta.read_text(encoding="utf-8"))["mcp"]["omnicad"]
    assert entrada["command"][0] == PYTHON                              # comando nuevo
    assert entrada["enabled"] is False and entrada["environment"] == {"A": "1"}   # lo que puso el usuario, intacto
    assert json.loads((home / ".claude.json").read_text(encoding="utf-8"))["mcpServers"]["omnicad"]["command"] == PYTHON


def test_dos_cambios_distintos_no_pisan_el_primer_respaldo(capsys, home):
    _escribir(home / ".claude.json", {"mcpServers": {"omnicad": {"command": "C:/viejo/python.exe", "args": ["-m", "omnicad.servidor_mcp"]}}})
    setup_json(capsys, home, "--cliente", "claude-code", "--aplicar")
    primero = (home / ".claude.json.bak").read_bytes()
    _escribir(home / ".claude.json", {"mcpServers": {"omnicad": {"command": "C:/otro/python.exe", "args": ["-m", "omnicad.servidor_mcp"]}}})
    setup_json(capsys, home, "--cliente", "claude-code", "--aplicar")
    assert (home / ".claude.json.bak").read_bytes() == primero          # el primer .bak sigue ahí
    assert len(list(home.glob(".claude.json.bak*"))) == 2               # y el segundo tiene su propio nombre


# ---------------------------------------------------------------- la skill se copia
def test_todos_copia_la_skill_una_sola_vez(capsys, home):
    """OpenCode también lee ~/.claude/skills: con «todos» la skill va solo ahí (dos copias = «duplicate skill name»)."""
    codigo, _ = setup_json(capsys, home, "--aplicar")
    assert codigo == 0
    destino = home / ".claude" / "skills" / "omnicad"
    assert (destino / "SKILL.md").read_bytes() == SKILL.read_bytes() and not list(destino.glob("*.bak"))
    assert not (home / ".config" / "opencode" / "skills").exists()


def test_solo_opencode_copia_la_skill_en_su_carpeta(capsys, home):
    codigo, _ = setup_json(capsys, home, "--cliente", "opencode", "--aplicar")
    assert codigo == 0
    assert (home / ".config" / "opencode" / "skills" / "omnicad" / "SKILL.md").read_bytes() == SKILL.read_bytes()


def test_skill_distinta_se_reemplaza_guardando_la_anterior(capsys, home):
    destino = home / ".claude" / "skills" / "omnicad"
    destino.mkdir(parents=True)
    (destino / "SKILL.md").write_text("version vieja", encoding="utf-8")
    codigo, res = setup_json(capsys, home, "--cliente", "claude-code", "--aplicar")
    assert codigo == 0 and estados(res)[("claude-code", "skill")] == "done"
    assert (destino / "SKILL.md").read_bytes() == SKILL.read_bytes()
    assert (destino / "SKILL.md.bak").read_text(encoding="utf-8") == "version vieja"   # *.bak no se carga como skill


def test_skill_origen_propio_y_archivos_extra(capsys, home, tmp_path):
    origen = tmp_path / "mi_skill"
    (origen / "referencias").mkdir(parents=True)
    (origen / "SKILL.md").write_text("---\nname: omnicad\ndescription: x\n---\n", encoding="utf-8")
    (origen / "referencias" / "a.md").write_text("a", encoding="utf-8")
    codigo, _ = setup_json(capsys, home, "--cliente", "claude-code", "--skill-origen", origen, "--aplicar")
    assert codigo == 0
    assert (home / ".claude" / "skills" / "omnicad" / "referencias" / "a.md").read_text(encoding="utf-8") == "a"
    assert not (home / ".claude" / "skills" / "omnicad-plugins").exists()    # sin hermana no falla ni copia


# ---------------------------------------------------------------- errores de uso
def test_inicio_inexistente_es_error_de_uso(capsys, tmp_path):
    codigo, out, err = correr(capsys, "setup", "--inicio", tmp_path / "no_existe", "--json")
    assert codigo == 2 and json.loads(out)["error_kind"] == "CLI_USAGE"


def test_skill_origen_sin_skill_md_es_error_de_uso(capsys, home, tmp_path):
    codigo, out, _ = correr(capsys, "setup", "--inicio", home, "--skill-origen", tmp_path, "--json")
    assert codigo == 2 and "SKILL.md" in json.loads(out)["mensaje"] and list(home.rglob("*")) == []


def test_cliente_invalido_es_error_de_uso(capsys, home):
    codigo, _, err = correr(capsys, "setup", "--inicio", home, "--cliente", "cursor")
    assert codigo == 2 and "opción inválida" in err


def test_setup_esta_en_la_ayuda(capsys):
    assert "setup" in construir_parser().format_help()
    codigo, out, _ = correr(capsys, "setup", "--help")
    assert codigo == 0 and "--aplicar" in out and "--inicio" in out and "opencode debug paths" in out


def test_el_modulo_setup_no_carga_la_api_pesada():
    r = subprocess.run([sys.executable, "-c", "import sys; import omnicad.cli.cmd_setup; "
                        "print('omnicad.api' in sys.modules)"], capture_output=True, text=True, cwd=RAIZ, timeout=60,
                       env=dict(os.environ, PYTHONPATH=str(RAIZ)))
    assert r.returncode == 0 and r.stdout.strip() == "False", r.stderr


# ---------------------------------------------------------------- con el ejecutable `claude` (simulado)
class ClaudeFalso:
    """Imita `claude mcp add|remove --scope user` escribiendo el .claude.json de la carpeta falsa."""

    def __init__(self, carpeta, codigo=0):
        self.carpeta, self.codigo, self.llamadas = carpeta, codigo, []

    def __call__(self, comando, **kw):
        self.llamadas.append(list(comando))
        if self.codigo:
            return SimpleNamespace(returncode=self.codigo, stdout="", stderr="algo falló\nno se pudo guardar")
        cfg = self.carpeta / ".claude.json"
        datos = json.loads(cfg.read_text(encoding="utf-8")) if cfg.is_file() else {}
        if comando[1:3] == ["mcp", "add"]:
            i = comando.index("--")
            datos.setdefault("mcpServers", {})[comando[5]] = {"type": "stdio", "command": comando[i + 1],
                                                              "args": comando[i + 2:], "env": {}}
        elif comando[1:3] == ["mcp", "remove"]:
            datos.get("mcpServers", {}).pop(comando[-1], None)
        cfg.write_text(json.dumps(datos), encoding="utf-8")
        return SimpleNamespace(returncode=0, stdout="", stderr="")


def test_con_claude_instalado_usa_claude_mcp_add_scope_user(capsys, monkeypatch, aislar):
    falso = ClaudeFalso(aislar)
    monkeypatch.setattr(cmd_setup, "_buscar", lambda nombre: "claude" if nombre == "claude" else None)
    monkeypatch.setattr(cmd_setup, "_ejecutar", falso)
    _escribir(aislar / ".claude.json", {"mcpServers": {"otro": {"command": "x"}}})
    previo = (aislar / ".claude.json").read_bytes()
    assert Path.home() == aislar                                        # el HOME es el falso, nunca el real
    codigo, out, _ = correr(capsys, "setup", "--cliente", "claude-code", "--json")   # plan: no corre nada
    plan = json.loads(out)
    assert falso.llamadas == [] and plan["result"]["actions"][0]["command"] == \
        ["claude", "mcp", "add", "--scope", "user", "omnicad", "--", PYTHON, "-m", "omnicad.servidor_mcp"]
    codigo, out, _ = correr(capsys, "setup", "--cliente", "claude-code", "--aplicar", "--json")
    res = json.loads(out)
    assert codigo == 0 and estados(res)[("claude-code", "mcp")] == "done"
    assert falso.llamadas == [["claude", "mcp", "add", "--scope", "user", "omnicad", "--", PYTHON, "-m", "omnicad.servidor_mcp"]]
    assert (aislar / ".claude.json.bak").read_bytes() == previo         # respaldo ANTES de que la CLI escriba
    assert set(json.loads((aislar / ".claude.json").read_text(encoding="utf-8"))["mcpServers"]) == {"otro", "omnicad"}
    codigo, out, _ = correr(capsys, "setup", "--cliente", "claude-code", "--aplicar", "--json")   # idempotente
    assert estados(json.loads(out))[("claude-code", "mcp")] == "unchanged" and len(falso.llamadas) == 1


def test_con_claude_y_entrada_vieja_la_quita_antes_de_agregar(capsys, monkeypatch, aislar):
    falso = ClaudeFalso(aislar)
    monkeypatch.setattr(cmd_setup, "_buscar", lambda nombre: "claude")
    monkeypatch.setattr(cmd_setup, "_ejecutar", falso)
    _escribir(aislar / ".claude.json", {"mcpServers": {"omnicad": {"command": "C:/viejo/python.exe", "args": ["-m", "x"]}}})
    codigo, _, _ = correr(capsys, "setup", "--cliente", "claude-code", "--aplicar")
    assert codigo == 0
    assert [c[1:3] for c in falso.llamadas] == [["mcp", "remove"], ["mcp", "add"]]
    assert falso.llamadas[0] == ["claude", "mcp", "remove", "--scope", "user", "omnicad"]
    assert json.loads((aislar / ".claude.json").read_text(encoding="utf-8"))["mcpServers"]["omnicad"]["command"] == PYTHON


def test_si_claude_falla_es_un_error_con_su_mensaje(capsys, monkeypatch, aislar):
    monkeypatch.setattr(cmd_setup, "_buscar", lambda nombre: "claude")
    monkeypatch.setattr(cmd_setup, "_ejecutar", ClaudeFalso(aislar, codigo=3))
    codigo, out, _ = correr(capsys, "setup", "--cliente", "claude-code", "--aplicar", "--json")
    accion = next(a for a in json.loads(out)["result"]["actions"] if a["kind"] == "mcp")
    assert codigo == 1 and accion["status"] == "error" and "código 3" in accion["message"] and "no se pudo guardar" in accion["message"]


def test_con_inicio_o_sin_cli_no_se_usa_claude_nunca(capsys, monkeypatch, home, aislar):
    monkeypatch.setattr(cmd_setup, "_buscar", lambda nombre: "claude")      # `claude` existe, pero no se llama
    codigo, _ = setup_json(capsys, home, "--cliente", "claude-code", "--aplicar")      # _ejecutar prohíbe subprocesos
    assert codigo == 0 and (home / ".claude.json").is_file()
    codigo, out, _ = correr(capsys, "setup", "--cliente", "claude-code", "--sin-cli", "--aplicar", "--json")
    assert codigo == 0 and (aislar / ".claude.json").is_file()              # editó a mano el HOME falso


# ---------------------------------------------------------------- SKILL.md
def _separar(texto):
    m = re.match(r"\A---\r?\n(.*?)\r?\n---\r?\n(.*)\Z", texto, re.S)
    assert m, "SKILL.md tiene que empezar con un frontmatter entre líneas ---"
    return m.group(1), m.group(2)


def _frontmatter(bloque):
    """Frontmatter mínimo `clave: valor` (valor plano o entre comillas dobles, como lo escribe esta skill)."""
    claves = {}
    for linea in bloque.splitlines():
        m = re.match(r"^([A-Za-z][\w-]*):\s*(.*)$", linea)
        assert m, f"línea de frontmatter que no es `clave: valor`: {linea[:60]}"
        valor = m.group(2).strip()
        claves[m.group(1)] = json.loads(valor) if valor.startswith('"') else valor
    return claves


def test_skill_md_tiene_frontmatter_valido():
    bloque, cuerpo = _separar(SKILL.read_text(encoding="utf-8"))
    fm = _frontmatter(bloque)
    assert set(fm) == {"name", "description"}
    assert fm["name"] == SKILL.parent.name == "omnicad"
    assert re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", fm["name"]) and len(fm["name"]) <= 64   # regla de OpenCode y Claude
    assert 100 <= len(fm["description"]) <= 1024
    for frase in ("soporte en L", "design a bracket", "STL", "OmniCAD", "NO usarla"):      # cuándo sí y cuándo no
        assert frase in fm["description"]
    assert len(SKILL.read_text(encoding="utf-8").splitlines()) <= 150


# Palabras entre comillas invertidas que NO son herramientas (vistas, valores, operadores, módulos, claves de la respuesta).
NO_HERRAMIENTAS = {"and", "or", "not", "body", "cut", "join", "new_body", "error_kind", "flujo", "selectores", "front",
                   "iso", "right", "top", "io_archivos", "mensaje", "nucleo", "omnicad", "pistas", "push", "reverse",
                   "timeline", "topic", "restricciones", "llamar"}


def _codigo_en_linea(texto):
    return re.findall(r"`([^`]+)`", texto)


def test_skill_md_cada_herramienta_nombrada_existe_en_el_catalogo():
    from omnicad import api
    catalogo = {h["nombre"] for h in api.catalogo()}
    cuerpo = _separar(SKILL.read_text(encoding="utf-8"))[1]
    sueltas = {s for s in _codigo_en_linea(cuerpo) if re.fullmatch(r"[a-z][a-z0-9_]*", s)}
    llamadas = {m.group(1) for s in _codigo_en_linea(cuerpo) if (m := re.match(r"([a-z][a-z0-9_]*)\(", s))}
    desconocidas = sorted((sueltas | llamadas) - catalogo - NO_HERRAMIENTAS)
    assert not desconocidas, (f"{desconocidas} no están en api.catalogo(): corregí el nombre en SKILL.md o, si no es una "
                              "herramienta, sumalo a NO_HERRAMIENTAS")
    nombradas = (sueltas | llamadas) & catalogo
    assert {"get_scene_info", "get_viewport_image", "get_physical_properties", "save_document", "get_guide"} <= nombradas


def _subparsers():
    parser = construir_parser()
    accion = next(a for a in parser._actions if isinstance(a, argparse._SubParsersAction))
    return accion.choices


def _opciones(parser):
    return {o for a in parser._actions for o in a.option_strings}


def test_skill_md_cada_comando_omnicad_es_un_subcomando_real_con_opciones_reales():
    subs = _subparsers()
    cuerpo = _separar(SKILL.read_text(encoding="utf-8"))[1]
    comandos = [s for s in _codigo_en_linea(cuerpo) if re.match(r"omnicad\s+[a-z]", s)]
    assert len(comandos) >= 8
    for texto in comandos:
        palabras = texto.split()
        assert palabras[1] in subs, f"`omnicad {palabras[1]}` no es un subcomando (hay: {', '.join(subs)})"
        parser = subs[palabras[1]]
        if palabras[1] == "dev":
            hijo = next(a for a in parser._actions if isinstance(a, argparse._SubParsersAction))
            assert palabras[2] in hijo.choices, f"`omnicad dev {palabras[2]}` no existe"
            parser = hijo.choices[palabras[2]]
        for opcion in re.findall(r"--[a-z][a-z-]*", texto):
            assert opcion in _opciones(parser), f"`{texto}`: {opcion} no existe en omnicad {palabras[1]}"
    assert {"tools", "describe", "new", "call", "render", "export", "batch", "run", "info", "setup", "dev"} <= \
        {t.split()[1] for t in comandos}


def test_b683_skill_da_un_ejemplo_de_verificacion_acotada():
    cuerpo = _separar(SKILL.read_text(encoding="utf-8"))[1]
    assert any(re.fullmatch(r'run_checks\(pytest_args="tests/[^"]+\.py"\)', s)
               for s in _codigo_en_linea(cuerpo))


def test_skill_md_cada_error_kind_existe_y_cada_herramienta_de_ejemplo_acepta_sus_argumentos():
    from omnicad.api import errores
    cuerpo = _separar(SKILL.read_text(encoding="utf-8"))[1]
    kinds = {s for s in _codigo_en_linea(cuerpo) if re.fullmatch(r"[A-Z][A-Z_]+", s)}
    assert len(kinds) >= 10
    assert not kinds - set(errores.PISTAS), f"error_kind inexistentes: {sorted(kinds - set(errores.PISTAS))}"
    # Los ejemplos con la forma nombre(arg=..., ...) usan parámetros que existen en el esquema de la herramienta.
    from omnicad import api
    por_nombre = {h["nombre"]: h for h in api.catalogo()}
    for s in _codigo_en_linea(cuerpo):
        m = re.match(r"([a-z][a-z0-9_]*)\((.*)\)$", s)
        if m and m.group(1) in por_nombre:
            props = por_nombre[m.group(1)]["esquema"]["properties"]
            for arg in re.findall(r"(\w+)=", m.group(2)):
                assert arg in props, f"{s}: {m.group(1)} no tiene el parámetro {arg}"


def test_skill_md_los_enlaces_a_archivos_del_repo_existen():
    cuerpo = _separar(SKILL.read_text(encoding="utf-8"))[1]
    rutas = {r for s in _codigo_en_linea(cuerpo) for r in re.findall(r"(?:[\w-]+/)*\w+\.md", s)}
    assert {"docs/agentes/guia_diseno.md", "docs/agentes/conectar.md", "AGENTS.md", "PROJECT_LOG.md"} <= rutas
    for r in rutas:
        assert (REPO / r).is_file(), f"SKILL.md nombra {r} y no existe en el repo"


# ---------------------------------------------------------------- complemento de Fusion 360
def _api_fusion(home):
    api_fusion = home / "AppData" / "Roaming" / "Autodesk" / "Autodesk Fusion 360" / "API"
    api_fusion.mkdir(parents=True)
    return api_fusion / "AddIns" / "OmniCADPuente"


@pytest.mark.skipif(os.name != "nt", reason="la carpeta de Windows; macOS usa ~/Library/Application Support")
def test_fusion_instala_el_complemento_en_la_carpeta_del_usuario(capsys, home):
    destino = _api_fusion(home)
    codigo, res = setup_json(capsys, home, "--cliente", "fusion")            # plan: no escribe
    assert codigo == 0 and estados(res) == {("fusion", "addin"): "pending"} and not destino.exists()
    codigo, res = setup_json(capsys, home, "--cliente", "fusion", "--aplicar")
    assert codigo == 0 and estados(res) == {("fusion", "addin"): "done"}
    origen = cmd_setup._origen_complemento()
    assert instantanea(destino) == instantanea(origen)
    manifiesto = json.loads((destino / "OmniCADPuente.manifest").read_text(encoding="utf-8"))
    assert manifiesto["type"] == "addin" and manifiesto["runOnStartup"] is True
    codigo, res = setup_json(capsys, home, "--cliente", "fusion", "--aplicar")   # idempotente
    assert estados(res) == {("fusion", "addin"): "unchanged"}


def test_fusion_con_todos_solo_si_esta_instalado(capsys, home):
    codigo, res = setup_json(capsys, home)
    assert ("fusion", "addin") not in estados(res)
    assert any("Fusion 360 no" in a for a in res["avisos"])


def test_fusion_nunca_en_la_instalacion_de_autodesk(monkeypatch):
    monkeypatch.setattr(cmd_setup, "carpeta_addins", lambda inicio=None: Path("D:/Autodesk/API/AddIns"))
    accion, aviso = cmd_setup._accion_fusion(None, True)
    assert accion.status == "error" and "solo lectura" in accion.message and aviso is None


def test_app_instalada_registra_omnicad_mcp_y_su_skill(capsys, home, monkeypatch, tmp_path):
    """Con la app congelada (instalador) no hay intérprete: el MCP es `omnicad-mcp(.exe)` junto al ejecutable y la skill
    viaja adentro del paquete (`_MEIPASS/skill_omnicad`)."""
    carpeta = tmp_path / "OmniCAD"
    (carpeta / "_internal" / "skill_omnicad").mkdir(parents=True)
    (carpeta / "_internal" / "skill_omnicad" / "SKILL.md").write_text(SKILL.read_text(encoding="utf-8"), encoding="utf-8")
    (carpeta / "_internal" / "skill_omnicad_plugins").mkdir()
    (carpeta / "_internal" / "skill_omnicad_plugins" / "SKILL.md").write_text("---\nname: omnicad-plugins\n---\n", encoding="utf-8")
    (carpeta / "_internal" / "skill_omnicad_lazy").mkdir()
    (carpeta / "_internal" / "skill_omnicad_lazy" / "SKILL.md").write_text("---\nname: omnicad-lazy\n---\n", encoding="utf-8")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(carpeta / "omnicad.exe"))
    monkeypatch.setattr(sys, "_MEIPASS", str(carpeta / "_internal"), raising=False)
    mcp = (carpeta / ("omnicad-mcp.exe" if os.name == "nt" else "omnicad-mcp")).as_posix()
    codigo, res = setup_json(capsys, home, "--aplicar")
    assert codigo == 0
    claude = json.loads((home / ".claude.json").read_text(encoding="utf-8"))["mcpServers"]["omnicad"]
    assert claude["command"] == mcp and claude["args"] == []
    opencode = json.loads((home / ".config" / "opencode" / "opencode.json").read_text(encoding="utf-8"))["mcp"]["omnicad"]
    assert opencode["command"] == [mcp]
    assert (home / ".claude" / "skills" / "omnicad" / "SKILL.md").is_file()


def test_en_el_appimage_registra_el_appimage_con_mcp(monkeypatch, tmp_path):
    """Dentro del AppImage sys.executable vive en /tmp/.mount_XXXX (cambia en cada arranque): se registra el .AppImage."""
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", "/tmp/.mount_ab12/usr/lib/omnicad/omnicad-cli")
    monkeypatch.setenv("APPIMAGE", "/home/ana/Aplicaciones/OmniCAD-0.1.0-x86_64.AppImage")
    assert cmd_setup._comando_mcp() == ("/home/ana/Aplicaciones/OmniCAD-0.1.0-x86_64.AppImage", ["mcp"])


@pytest.mark.parametrize("carpeta", ["omnicad", *cmd_setup.HERMANAS, "omnicad-test"])
def test_encabezado_de_cada_skill_es_yaml_valido(carpeta):
    """Sin PyYAML: regla más estricta que YAML. Cada línea es `clave: valor`; el valor va entre comillas dobles o es
    texto simple sin «: » ni « #» ni un signo inicial reservado (con eso Codex y OpenCode descartaban la skill)."""
    bloque = _separar((REPO / ".claude" / "skills" / carpeta / "SKILL.md").read_text(encoding="utf-8"))[0]
    claves = {}
    for linea in bloque.splitlines():
        m = re.fullmatch(r"(?:  )?([A-Za-z][\w/-]*):(?: (.*))?", linea)
        assert m, f"línea que no es `clave: valor`: {linea[:60]}"
        valor = (m.group(2) or "").strip()
        if valor.startswith('"'):
            valor = json.loads(valor)
        else:
            assert not re.search(r": | #|:$", valor) and not re.match(r"""[-?:,\[\]{}#&*!|>'%@`]""", valor), \
                f"`{m.group(1)}` tiene que ir entre comillas dobles"
        claves[m.group(1)] = valor
    assert claves["name"] == carpeta and 0 < len(claves["description"]) <= 1024     # tope de la especificación


# ---------------------------------------------------------------- Codex
def _codex_toml(home):
    return tomllib.loads((home / ".codex" / "config.toml").read_text(encoding="utf-8-sig"))["mcp_servers"]


def test_codex_con_todos_solo_si_esta_instalado(capsys, home):
    codigo, res = setup_json(capsys, home, "--aplicar")             # sin ~/.codex: ni lo toca ni lo crea
    assert all(c != "codex" for c, _ in estados(res)) and any("Codex no está instalado" in a for a in res["avisos"])
    assert not (home / ".codex").exists() and not (home / ".agents").exists()
    (home / ".codex").mkdir()
    codigo, res = setup_json(capsys, home)                          # vista previa: nada escrito, texto a la vista
    assert estados(res)[("codex", "mcp")] == "pending" and not list((home / ".codex").iterdir())
    assert "[mcp_servers.omnicad]" in next(a["merge"] for a in res["result"]["actions"] if a["client"] == "codex"
                                           and a["kind"] == "mcp")
    codigo, res = setup_json(capsys, home, "--aplicar")
    assert codigo == 0 and estados(res)[("codex", "mcp")] == "done" and estados(res)[("codex", "skill")] == "done"
    assert _codex_toml(home)["omnicad"] == {"command": PYTHON, "args": ["-m", "omnicad.servidor_mcp"],
                                            "startup_timeout_sec": 30, "tool_timeout_sec": 600}
    for nombre in ("omnicad", *cmd_setup.HERMANAS):
        assert (home / ".agents" / "skills" / nombre / "SKILL.md").is_file()
    antes = instantanea(home)
    codigo, res = setup_json(capsys, home, "--aplicar")
    assert codigo == 0 and estados(res)[("codex", "mcp")] == "unchanged" and instantanea(home) == antes


@pytest.mark.parametrize("salto", ["\n", "\r\n"])
def test_codex_agrega_al_final_sin_tocar_lo_del_usuario(capsys, home, salto):
    previo = salto.join(['\ufeff# mis ajustes', 'model = "x"   # no tocar', '[mcp_servers.otro]', 'command = "y"',
                         '[mcp_servers.otro.env]', 'CLAVE = "secreta"']).encode()       # sin salto final
    ruta = home / ".codex" / "config.toml"
    ruta.parent.mkdir()
    ruta.write_bytes(previo)
    ruta.chmod(0o600)
    codigo, res = setup_json(capsys, home, "--cliente", "codex", "--aplicar")
    assert codigo == 0 and estados(res)[("codex", "mcp")] == "done"
    nuevo = ruta.read_bytes()
    assert nuevo.startswith(previo) and _codex_toml(home)["otro"] == {"command": "y", "env": {"CLAVE": "secreta"}}
    assert nuevo.count(b"\r\n") == (nuevo.count(b"\n") if salto == "\r\n" else 0)
    assert (ruta.parent / "config.toml.bak").read_bytes() == previo
    if os.name != "nt":
        assert ruta.stat().st_mode & 0o777 == 0o600                 # el archivo puede tener claves


@pytest.mark.parametrize("previo, estado", [
    ('[mcp_servers.omnicad]\ncommand = "viejo"\n[mcp_servers.omnicad.env]\nA = "1"\n', "manual"),
    ('mcp_servers = { otro = { command = "y" } }\n', "manual"),    # tabla en línea: no admite sumar abajo
    ('esto no es toml [', "error"),
    ('mcp_servers = 3\n', "error"),
])
def test_codex_lo_que_no_se_puede_sumar_no_se_toca(capsys, home, previo, estado):
    ruta = home / ".codex" / "config.toml"
    ruta.parent.mkdir()
    ruta.write_text(previo, encoding="utf-8")
    codigo, res = setup_json(capsys, home, "--cliente", "codex", "--aplicar")
    assert codigo == 1 and estados(res)[("codex", "mcp")] == estado and estados(res)[("codex", "skill")] == "done"
    assert ruta.read_text(encoding="utf-8") == previo and not list(ruta.parent.glob("*.bak*"))
    codigo, out, _ = correr(capsys, "setup", "--inicio", home, "--cliente", "codex")
    assert '[mcp_servers.omnicad]\ncommand = ' in out               # el texto exacto para copiar


def test_codex_respeta_codex_home_salvo_con_inicio(capsys, monkeypatch, aislar, tmp_path):
    propia = tmp_path / "otro_codex"
    propia.mkdir()
    monkeypatch.setenv("CODEX_HOME", str(propia))
    codigo, _, _ = correr(capsys, "setup", "--cliente", "codex", "--aplicar", "--json")
    assert codigo == 0 and (propia / "config.toml").is_file() and not (aislar / ".codex").exists()
    assert (aislar / ".agents" / "skills" / "omnicad" / "SKILL.md").is_file()   # las skills no dependen de CODEX_HOME
    carpeta = tmp_path / "con_inicio"
    carpeta.mkdir()
    setup_json(capsys, carpeta, "--cliente", "codex", "--aplicar")
    assert (carpeta / ".codex" / "config.toml").is_file()


@pytest.mark.parametrize("cliente, relativa", [("claude-code", ".claude.json"), ("opencode", ".config/opencode/opencode.json"),
                                               ("cline", ".cline/data/settings/cline_mcp_settings.json")])
def test_los_json_con_claves_conservan_permisos_y_saltos(capsys, home, cliente, relativa):
    """Un archivo 600 con claves quedaba legible por todos (664) y uno con CRLF, mudado a LF."""
    ruta = home / relativa
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_bytes(b'{\r\n  "clave": "secreta"\r\n}\r\n')
    ruta.chmod(0o600)
    codigo, _ = setup_json(capsys, home, "--cliente", cliente, "--aplicar")
    nuevo = ruta.read_bytes()
    assert codigo == 0 and json.loads(nuevo)["clave"] == "secreta" and nuevo.count(b"\n") == nuevo.count(b"\r\n") > 3
    if os.name != "nt":
        assert ruta.stat().st_mode & 0o777 == 0o600
