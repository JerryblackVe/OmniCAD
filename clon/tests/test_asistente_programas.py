"""Programas de IA de mentira (B-2536, B-2537, B-2540, B-2541, P-678): guiones que imitan a Claude Code, Codex y
OpenCode. Responden, tardan, fallan, no tienen sesión o contestan en inglés. Ni red, ni cuentas, ni gasto."""
import json
import os
import stat
import sys
import threading
import time

import pytest

from omnicad.asistente import mensajes, precios
from omnicad.asistente.proveedores import agente_local, openai_compat
from omnicad.asistente.proveedores.agente_local import AgenteLocal
from omnicad.asistente.proveedores.base import ErrorProveedor

pytestmark = pytest.mark.skipif(os.name == "nt", reason="los programas de mentira son guiones con shebang")

GUION = """#!{python}
import json, sys, time
conf = json.load(open({conf!r}))
args = sys.argv[1:]
with open({llamadas!r}, "a") as f:
    f.write(json.dumps(args) + "\\n")
for clave in ("--version", "auth status", "login status", "run --help"):
    if " ".join(args).startswith(clave):
        codigo, texto = conf.get(clave, [0, ""])
        print(texto)
        sys.exit(codigo)
sys.stdin.read() if not sys.stdin.isatty() else None
time.sleep(conf.get("tarda", 0))
for evento in conf.get("eventos", []):
    print(json.dumps(evento), flush=True)
    time.sleep(conf.get("entre", 0))
sys.stderr.write(conf.get("stderr", ""))
sys.exit(conf.get("codigo", 0))
"""


@pytest.fixture
def programa(tmp_path, monkeypatch):
    """programa(tipo, **conf) → (AgenteLocal, líneas de comando recibidas)."""
    monkeypatch.setenv("OMNICAD_PUENTE_DIR", str(tmp_path))
    agente_local.opencode_ayuda.cache_clear()

    def armar(tipo, modelo="", variante="", **conf):
        ruta, datos, llamadas = tmp_path / f"falso_{tipo}", tmp_path / "conf.json", tmp_path / "llamadas.txt"
        datos.write_text(json.dumps(conf), encoding="utf-8")
        llamadas.write_text("", encoding="utf-8")
        ruta.write_text(GUION.format(python=sys.executable, conf=str(datos), llamadas=str(llamadas)), encoding="utf-8")
        ruta.chmod(ruta.stat().st_mode | stat.S_IXUSR)
        return AgenteLocal(tipo, str(ruta), modelo, variante), lambda: [json.loads(x) for x in
                                                                        llamadas.read_text().splitlines()]

    yield armar
    agente_local.opencode_ayuda.cache_clear()


def correr(agente, **kw):
    eventos = []
    r = agente.correr("hacé una caja", "SISTEMA", "hacer", lambda t, d: eventos.append((t, d)), **kw)
    return r, eventos


def de(eventos, tipo):
    return [d for t, d in eventos if t == tipo]


EXITO = {"type": "result", "subtype": "success", "is_error": False}
TEXTO = {"type": "assistant", "message": {"content": [{"type": "text", "text": "Listo."}]}}
LOGUEADO = {"auth status": [0, '{"loggedIn": true, "authMethod": "claude.ai"}'], "--version": [0, "2.1.358 (x)"]}


def test_claude_responde_y_tarda(programa):
    agente, llamadas = programa("claude_code", eventos=[TEXTO, EXITO], tarda=0.3, **LOGUEADO)
    agente.tope_usd = 0.5
    r, eventos = correr(agente)
    assert r["motivo"] == "fin" and de(eventos, "texto") == ["Listo."]
    assert "--max-budget-usd" not in llamadas()[-1]          # con la suscripción no se paga por pedido


def test_claude_con_clave_de_api_recibe_el_tope_y_avisa_si_lo_pasa(programa):
    agente, llamadas = programa("claude_code", eventos=[{"type": "result", "subtype": "error_max_budget_usd",
                                                         "is_error": True}], codigo=1,
                                **{"auth status": [0, '{"loggedIn": true, "authMethod": "api_key"}']})
    agente.tope_usd = 0.25
    r, _eventos = correr(agente)
    args = llamadas()[-1]
    assert args[args.index("--max-budget-usd") + 1] == "0.25" and r["motivo"] == "tope_gasto"


@pytest.mark.parametrize("tipo,conf,frase", [
    ("claude_code", {"auth status": [1, '{"loggedIn": false, "authMethod": "none"}']}, "¿Claude Code está logueado?"),
    ("claude_code", {"--version": [0, "2.0.1 (Claude Code)"]}, "versión vieja"),
    ("codex", {"login status": [1, "Not logged in"]}, "¿Codex está logueado?"),
])
def test_sin_sesion_o_viejo_se_dice_antes_de_mandar(programa, tipo, conf, frase):
    agente, llamadas = programa(tipo, **conf)
    with pytest.raises(ErrorProveedor, match=frase.replace("?", r"\?")):
        correr(agente)
    assert all(a[0] in ("--version", "auth", "login") for a in llamadas())      # no se mandó nada


def test_codex_con_clave_de_api_y_tope_no_corre_a_ciegas(programa):
    agente, llamadas = programa("codex", **{"login status": [0, "Logged in using an API key - sk-***"]})
    agente.tope_usd = 0.5
    with pytest.raises(ErrorProveedor, match="no avisa cuánto gasta"):
        correr(agente)
    assert [a for a in llamadas() if a[0] == "exec"] == []


@pytest.mark.parametrize("tipo", ["claude_code", "codex", "opencode"])
def test_termina_sin_nada_y_no_queda_mudo(programa, tipo):
    agente, _ = programa(tipo, eventos=[EXITO] if tipo == "claude_code" else [], **LOGUEADO)
    r, eventos = correr(agente)
    assert r["motivo"] == "fin" and any("no contestó nada" in a for a in de(eventos, "aviso"))


def test_falla_en_ingles_y_se_traduce(programa):
    agente, _ = programa("claude_code", stderr="error: unknown option '--permission-prompts'\n", codigo=1)
    r, eventos = correr(agente)
    [error] = de(eventos, "error")
    assert r["motivo"] == "error" and "unknown option" in error
    assert mensajes.en_criollo(error, "Claude Code", "claude") == \
        "Claude Code es una versión vieja. Actualizalo y probá de nuevo."


@pytest.mark.parametrize("texto,frase", [
    ("No se pudo conectar con localhost: [WinError 10061] No connection could be made", "Ollama"),
    ('HTTP 404: model "qwen3" not found, try pulling it first', "modelo"),
    ("There's an issue with the selected model (x). It may not exist", "modelo"),
    ("Not logged in · Please run /login", "¿Claude Code está logueado?"),
    ("429 Too Many Requests", "saturada o sin cupo"),
    ("No se pudo conectar con api.openai.com: [Errno -3] Temporary failure in name resolution", "internet"),
])
def test_errores_en_castellano(texto, frase):
    assert frase in mensajes.en_criollo(texto, "Claude Code", "claude")


def test_una_clave_rechazada_se_dice_en_castellano():
    assert "La clave no sirve" in mensajes.en_criollo("HTTP 401: invalid x-api-key")


def test_cancelar_corta_un_programa_que_tarda(programa):
    agente, _ = programa("opencode", tarda=20)
    cortar = threading.Event()
    threading.Timer(0.3, cortar.set).start()
    antes = time.monotonic()
    r, _ = correr(agente, cancelado=cortar.is_set)
    assert r["motivo"] == "cancelado" and time.monotonic() - antes < 10


def test_opencode_suma_el_costo_y_corta_en_el_tope(programa):
    paso = {"type": "step_finish", "part": {"type": "step-finish", "cost": 0.4,
                                           "tokens": {"input": 100, "output": 50}}}
    agente, _ = programa("opencode", eventos=[paso, paso, paso], entre=0.6)
    agente.tope_usd = 0.5
    gasto = []
    r = agente.correr("x", "S", "hacer", lambda t, d: gasto.append(d["costo_usd"]) if t == "uso" else None,
                      lambda: sum(gasto) > 0.5)
    assert r["motivo"] == "cancelado" and len(gasto) < 3


def test_opencode_sin_costo_informado_se_cuenta_de_precaucion(programa):
    agente, _ = programa("opencode", eventos=[{"type": "step_finish", "part": {"tokens": {"input": 1_000_000}}}])
    agente.tope_usd = 0.5
    _r, eventos = correr(agente)
    [uso] = de(eventos, "uso")
    assert uso["costo_usd"] == pytest.approx(precios.DESCONOCIDO[0]) and uso["estimado"]


def test_opencode_2_no_recibe_las_opciones_que_su_ayuda_no_nombra(programa):
    ayuda = [0, "opencode run [message..]\n  --format  --agent string  --model string"]
    agente, llamadas = programa("opencode", modelo="a/b", variante="high", **{"run --help": ayuda})
    correr(agente)
    args = llamadas()[-1]
    assert "--model" not in args or "-m" in args
    assert "--title" not in args and "--variant" not in args


@pytest.mark.parametrize("modelo,uso,costo,estimado", [
    ("gpt-6.2-sol", {"prompt_tokens": 1_000_000, "completion_tokens": 0}, 4.0, False),       # tramo largo
    ("gpt-6.2-sol", {"prompt_tokens": 100_000, "completion_tokens": 100_000}, 1.2, False),
    ("modelo-nuevo", {"prompt_tokens": 100_000, "completion_tokens": 10_000}, 1.5, True),    # sin precio: caro
    ("cualquiera", {"prompt_tokens": 10, "completion_tokens": 10, "cost": 0.0123}, 0.0123, False),
])
def test_todo_pedido_por_api_tiene_un_costo(monkeypatch, modelo, uso, costo, estimado):
    respuesta = {"choices": [{"message": {"content": "ok"}}], "usage": uso}
    monkeypatch.setattr(openai_compat, "pedir_json", lambda *a, **k: respuesta)
    r = openai_compat.ProveedorOpenAI(modelo, clave="x").responder("", [], [])
    assert r.uso["costo_usd"] == pytest.approx(costo) and r.uso.get("estimado", False) is estimado


def test_sin_datos_de_uso_igual_se_cuenta_y_en_esta_pc_es_gratis(monkeypatch):
    monkeypatch.setattr(openai_compat, "pedir_json", lambda *a, **k: {"choices": [{"message": {"content": "o" * 3000}}]})
    caro = openai_compat.ProveedorOpenAI("x", clave="x").responder("s" * 3000, [], [])
    assert caro.uso["costo_usd"] > 0 and caro.uso["estimado"]
    gratis = openai_compat.ProveedorOpenAI("x", base_url="http://localhost:11434/v1", gratis=True).responder("", [], [])
    assert gratis.uso["costo_usd"] == 0
    assert precios.es_de_esta_pc("http://127.0.0.1:1234/v1") and not precios.es_de_esta_pc("http://192.168.0.5/v1")


def test_la_conexion_cortada_se_dice_en_castellano():
    from omnicad.asistente.mensajes import en_criollo
    texto = "OpenCode: The socket connection was closed unexpectedly. For more information, pass `verbose: true` to fetch()"
    assert en_criollo(texto, "OpenCode", "opencode").startswith("Se cortó la conexión")
