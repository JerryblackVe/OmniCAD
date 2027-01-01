# -*- coding: utf-8 -*-
"""B-2618: las fallas de OpenCode, con un OpenCode de mentira (un guion de verdad, lanzado como el CLI) que falla la
primera vez, tarda, rechaza --verbose, devuelve vacío, se cae o manda un error. No usa ninguna IA ni la red."""
import json
import os
import sys
from pathlib import Path

import pytest

from omnicad.asistente import config, modelos  # noqa: F401 — config primero: evita el ciclo con agente_local
from omnicad.asistente.mensajes import detalle, limpio, motivo_cli, para_mostrar
from omnicad.asistente.proveedores import agente_local

GUION = r'''
import json, os, sys, time
aqui = os.path.dirname(os.path.abspath(__file__))
plan = json.load(open(os.path.join(aqui, "plan.json"), encoding="utf-8"))
args = sys.argv[1:]
clave = "ayuda" if "--help" in args else "verbose" if "--verbose" in args else args[0]
with open(os.path.join(aqui, "llamadas"), "a", encoding="utf-8") as f:
    f.write(clave + "\n")
veces = open(os.path.join(aqui, "llamadas"), encoding="utf-8").read().split().count(clave)
pasos = plan[clave]
paso = pasos[min(veces, len(pasos)) - 1]
if clave == "run":
    sys.stdin.read()
    # como OpenCode 2: la config en línea reemplaza por nombre al MCP global; un «enabled» suelto se descarta
    if "global" in plan:
        servidores = dict(plan["global"])
        for n, s in json.loads(os.environ["OPENCODE_CONFIG_CONTENT"])["mcp"].items():
            if "type" in s:
                servidores[n] = s
        vivos = sorted(n for n, s in servidores.items() if n != "omnicad" and s.get("enabled", True))
        if vivos:
            sys.stderr.write("WARN mcp " + ",".join(vivos) + "\nMCP error -32000: Connection closed\n")
            sys.exit(1)
time.sleep(paso.get("tarda", 0))
sys.stdout.write(paso.get("sale", ""))
sys.stderr.write(paso.get("error", ""))
sys.exit(paso.get("codigo", 0))
'''
AYUDA = {"sale": "--format --standalone --model, -m provider/model#variant --title --session --file\n"}
TEXTO = {"sale": json.dumps({"type": "text", "sessionID": "ses_1", "part": {"text": "Listo."}}) + "\n"}
LISTA = {"sale": "openai/gpt-6-luna\nmia/modelo\n"}
SIN_VERBOSE = {"codigo": 1, "sale": "USAGE\n  opencode models\n" + "  ayuda larga\n" * 40,
               "error": "ERROR\n  Unrecognized flag: --verbose in command opencode models\n" + "  ver la ayuda\n" * 30}


@pytest.fixture
def falso(tmp_path, monkeypatch):
    """(ruta del OpenCode de mentira, función que le pone el plan y devuelve las llamadas hechas)."""
    casa = tmp_path / "casa"
    casa.mkdir()
    for v in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(v, str(casa))
    for v in ("XDG_CONFIG_HOME", "OPENCODE_CONFIG", "OPENCODE_CONFIG_DIR", "CODEX_HOME"):
        monkeypatch.delenv(v, raising=False)
    guion = tmp_path / "guion.py"
    guion.write_text(GUION, encoding="utf-8")
    if os.name == "nt":
        ruta = tmp_path / "opencode.cmd"
        ruta.write_text(f'@"{sys.executable}" "{guion}" %*\n', encoding="utf-8")
    else:
        ruta = tmp_path / "opencode"
        ruta.write_text(f"#!{sys.executable}\n" + GUION, encoding="utf-8")
        ruta.chmod(0o755)
    (tmp_path / "llamadas").write_text("", encoding="utf-8")

    def plan(**pasos):
        (tmp_path / "plan.json").write_text(json.dumps(pasos), encoding="utf-8")
        return lambda: (tmp_path / "llamadas").read_text(encoding="utf-8").split()

    monkeypatch.setattr(modelos, "_memoria", {})
    monkeypatch.setattr(agente_local, "servidor_http", lambda *a: None)
    agente_local.opencode_ayuda.cache_clear()
    yield str(ruta), plan
    agente_local.opencode_ayuda.cache_clear()


def test_falla_la_primera_vez_y_se_reintenta(falso, caplog):
    ruta, plan = falso
    llamadas = plan(verbose=[{"codigo": 1, "error": "database is locked\n"}, LISTA], models=[LISTA])
    r = modelos.modelos_disponibles("opencode", ruta)
    assert r["motivo"] == "" and r["modelos"] == ["openai/gpt-6-luna", "mia/modelo"]
    assert llamadas() == ["verbose", "verbose", "models"]      # LISTA no trae JSON: además el respaldo
    assert "código 1: database is locked" in caplog.text


def test_tarda_y_se_reintenta(falso, monkeypatch):
    ruta, plan = falso
    monkeypatch.setattr(modelos, "ESPERA", 2)
    plan(verbose=[{"tarda": 30}, LISTA], models=[LISTA])
    assert modelos.modelos_disponibles("opencode", ruta)["modelos"]


def test_rechaza_verbose_con_un_mensaje_largo_y_entra_el_respaldo_sin_reintentar(falso):
    ruta, plan = falso
    llamadas = plan(verbose=[SIN_VERBOSE], models=[LISTA])
    r = modelos.modelos_disponibles("opencode", ruta)
    assert r["motivo"] == "" and r["modelos"] == ["openai/gpt-6-luna", "mia/modelo"]
    assert llamadas() == ["verbose", "models", "api"]      # sin «api» en el plan: quedan los nombres solos


API = {"sale": json.dumps({"location": {}, "data": [
    {"providerID": "openai", "id": "gpt-6-luna", "variants": [{"id": "low"}, {"id": "high"}, {"id": "a b&c"}],
     "cost": [{"input": 1, "output": 2}], "headers": {"Authorization": "Bearer secretisimo"}},
    {"providerID": "opencode", "id": "nuevo", "variants": [], "cost": [{"input": 0, "output": 0}]}]}) + "\n"}


def test_b2546_opencode_2_trae_esfuerzos_y_gratis_de_su_servidor(falso, caplog):
    ruta, plan = falso
    llamadas = plan(verbose=[SIN_VERBOSE], models=[{"sale": "openai/gpt-6-luna\nopencode/nuevo\n"}], api=[API])
    r = modelos.modelos_disponibles("opencode", ruta)
    assert r["variantes"] == {"openai/gpt-6-luna": ["low", "high"], "opencode/nuevo": []}
    assert r["no_van"] == ["opencode/nuevo"] and "secretisimo" not in caplog.text
    assert llamadas() == ["verbose", "models", "api"]


@pytest.mark.parametrize("ayuda, modelo, variante", [
    (AYUDA, "mia/modelo#high", None),                                                       # OpenCode 2
    ({"sale": "--format --model --variant --title --session --file\n"}, "mia/modelo", "high"),   # OpenCode 1
])
def test_b2546_el_esfuerzo_llega_en_las_dos_versiones(falso, ayuda, modelo, variante):
    ruta, plan = falso
    plan(ayuda=[ayuda])
    agente = agente_local.AgenteLocal("opencode", ruta=ruta, modelo="mia/modelo", variante="high")
    argv, _ = agente.argumentos("hacer", os.path.dirname(ruta), __file__)
    assert argv[argv.index("-m") + 1] == modelo
    assert (argv[argv.index("--variant") + 1] if "--variant" in argv else None) == variante


@pytest.mark.parametrize("paso, motivo", [
    ({}, "no devolvió ningún modelo"),
    ({"codigo": 7, "error": r"cargando C:\Users\Ana Perez\x api_key=sk-abcdefgh12345678" + "\n"}, "código 7"),
])
def test_falla_dos_veces_dice_el_motivo_limpio_y_no_queda_guardada(falso, caplog, paso, motivo):
    ruta, plan = falso
    plan(verbose=[paso], models=[paso])
    r = modelos.modelos_disponibles("opencode", ruta)
    assert r["modelos"] == [] and motivo in r["motivo"]
    assert motivo in caplog.text and "Ana" not in caplog.text + r["motivo"] and "sk-abc" not in caplog.text + r["motivo"]
    plan(verbose=[LISTA], models=[LISTA])
    assert modelos.modelos_disponibles("opencode", ruta)["modelos"]


def test_ayuda_vacia_no_se_guarda(falso):
    ruta, plan = falso
    llamadas = plan(ayuda=[{}, {"codigo": 1}, AYUDA])
    assert agente_local.opencode_ayuda(ruta) == "" and llamadas() == ["ayuda", "ayuda"]   # dos intentos
    assert agente_local.opencode_standalone(ruta) is True
    agente_local.opencode_standalone(ruta)
    assert llamadas() == ["ayuda"] * 3                                                   # la buena sí se guarda


def pedido(ruta, modelo="mia/modelo"):
    eventos = []
    r = agente_local.AgenteLocal("opencode", ruta=ruta, modelo=modelo).correr(
        "redondeá las aristas", "SISTEMA", "hacer", lambda t, d: eventos.append((t, d)))
    return r, [d for t, d in eventos if t == "error"], eventos


@pytest.mark.parametrize("paso, dice, registro", [
    ({"codigo": 1, "sale": json.dumps({"type": "error", "error": {"message": "The socket connection was closed"}}) + "\n"},
     "Se cortó la conexión con la IA", "error que mandó OpenCode (código 1)"),
    ({"codigo": 134, "error": "FATAL ERROR: heap out of memory\n"}, "memoria", "se cerró sin contestar; código 134"),
    ({"codigo": 3}, "OpenCode se cerró sin contestar", "se cerró sin contestar; código 3"),
    ({"codigo": 1, "error": "MCP error -32000: Connection closed\n"}, "OpenCode se cerró sin contestar", "código 1"),
])
def test_cada_condicion_dice_cual_fue_y_el_pedido_no_se_repite(falso, caplog, paso, dice, registro):
    ruta, plan = falso
    llamadas = plan(ayuda=[AYUDA], run=[paso])
    r, errores, _ = pedido(ruta)
    assert r["motivo"] == "error" and llamadas().count("run") == 1
    assert dice in para_mostrar(errores[0], "OpenCode", "opencode")
    assert registro.split(" (")[0].split(";")[0] in detalle(errores[0]) + caplog.text and registro in caplog.text
    assert "modelo mia/modelo" in caplog.text and "redonde" not in caplog.text


def test_sin_decir_nada_y_con_codigo_0_queda_en_el_registro(falso, caplog):
    ruta, plan = falso
    plan(ayuda=[AYUDA], run=[{}])
    r, errores, eventos = pedido(ruta)
    assert not errores and any(t == "aviso" for t, _ in eventos) and "terminó sin decir nada" in caplog.text


def test_si_se_cayo_el_mcp_de_omnicad_lo_dice(falso, caplog, monkeypatch):
    ruta, plan = falso
    plan(ayuda=[AYUDA], run=[{"codigo": 1}])
    monkeypatch.setattr(agente_local, "servidor_caido", lambda: True)
    _, errores, _ = pedido(ruta)
    assert "perdió la conexión con OmniCAD" in para_mostrar(errores[0]) and "MCP de OmniCAD se cerró" in caplog.text


GLOBALES = {"se-cae": {"type": "local", "command": ["node", "x"]},
            "pide-permiso": {"type": "remote", "url": "https://ejemplo.invalid/mcp",
                             "headers": {"Authorization": "Bearer secretisimo-123"}}}


@pytest.mark.parametrize("formato", ["v1", "v2"])
def test_los_mcp_de_la_configuracion_global_no_se_arrancan(falso, caplog, formato):
    """El MCP que se cae (exit 134) y el que da 401 quedan apagados en la config en línea, sin tocar su archivo."""
    ruta, plan = falso
    carpeta = Path.home() / ".config" / "opencode"
    carpeta.mkdir(parents=True)
    mcp = GLOBALES if formato == "v1" else {"servers": GLOBALES, "timeout": {"startup": 5000}}
    original = "// mío\n" + json.dumps({"mcp": mcp, "provider": {}}, indent=1)[:-2] + ",\n}\n"
    (carpeta / "opencode.jsonc").write_text(original, encoding="utf-8")
    (carpeta / "opencode.json").write_bytes(b"{\xff")        # una config rota no frena el pedido
    plan(ayuda=[AYUDA], run=[TEXTO], **{"global": GLOBALES})
    r, errores, eventos = pedido(ruta)
    assert not errores and ("texto", "Listo.") in eventos, (errores, caplog.text)
    apagados = agente_local.mcp_apagados(agente_local.carpeta_de_trabajo())
    assert apagados["se-cae"] == {"type": "local", "command": ["omnicad-apagado"], "enabled": False}
    assert apagados["pide-permiso"]["type"] == "remote" and "secretisimo" not in json.dumps(apagados)
    assert (carpeta / "opencode.jsonc").read_text(encoding="utf-8") == original and "secretisimo" not in caplog.text


def test_codex_apaga_los_mcp_de_la_persona(falso, tmp_path):
    (Path.home() / ".codex").mkdir()
    (Path.home() / ".codex" / "config.toml").write_text(
        '[mcp_servers.otro]\ncommand = "x"\n[mcp_servers.omnicad]\ncommand = "y"\n[mcp_servers."con punto.a"]\ncommand="z"\n',
        encoding="utf-8")
    agente = agente_local.AgenteLocal.__new__(agente_local.AgenteLocal)
    agente.tipo, agente.ruta, agente.modelo, agente.variante, agente.sesion, agente.carpeta_puente = \
        "codex", "codex", "", "", None, tmp_path
    agente.documento, agente.prueba = None, False
    argv, _ = agente.argumentos("hacer", str(tmp_path), str(tmp_path / "s.md"))
    assert "mcp_servers.otro.enabled=false" in argv and "mcp_servers.omnicad.enabled=false" not in argv
    assert not [a for a in argv if "punto" in a]


def test_limpio_y_motivo_cli():
    sucio = "\x1b[31m/home/ana/x token: abc123 Bearer zzz ana@correo.com https://u:p@host/ " + "A" * 40
    salida = limpio(sucio)
    for dato in ("ana", "abc123", "zzz", "u:p", "AAAA", "\x1b"):
        assert dato not in salida
    assert motivo_cli(1, "Error: roto\n    at x (y)\n", "nada") == "código 1: Error: roto"
    assert motivo_cli(2, "", "") == "código 2"


