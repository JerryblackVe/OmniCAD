# -*- coding: utf-8 -*-
"""Herramientas del grupo `asistente` (api/herramientas_asistente.py): configuración, pedido sin ventana con un
proveedor falso (sin red ni gasto), historial y su lugar en el MCP y la CLI."""
import json

import pytest

from omnicad import api
from omnicad.api import herramientas_asistente
from omnicad.asistente import config, historial
from omnicad.asistente.proveedores.base import ErrorProveedor, PedidoHerramienta, ProveedorFalso, Respuesta
from omnicad.servidor_mcp.servidor import GRUPOS_CONOCIDOS, GRUPOS_POR_DEFECTO

CLAVE_FALSA = "sk-FALSA-api-asistente-0123456789"
CAJA = PedidoHerramienta("h1", "create_box", {"length": 40, "width": 30, "height": 20})
CAJA2 = PedidoHerramienta("h2", "create_box", {"length": 5, "width": 5, "height": 10})


@pytest.fixture(autouse=True)
def aislado(tmp_path, monkeypatch):
    monkeypatch.setenv("OMNICAD_AJUSTES_INI", str(tmp_path / "prefs.ini"))
    monkeypatch.setenv(historial.VAR_CARPETA, str(tmp_path / "chats"))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)


def falso(monkeypatch, *respuestas):
    monkeypatch.setattr(config, "crear_proveedor", lambda cfg: ProveedorFalso(list(respuestas)))


def test_config_por_defecto_y_la_clave_nunca_sale(monkeypatch):
    s = api.Sesion()
    r = api.llamar(s, "get_assistant_config")["result"]
    assert r | {"providers": None} == {"provider": "anthropic", "model": "", "effective_model": "claude-opus-5-6",
                                       "base_url": "", "default_mode": "guiar", "max_usd": 0.5, "send_images": True, "effort": "",
                                       "instructions": "", "permissions": "una_vez", "show_tools": False,
                                       "key_env_var": "ANTHROPIC_API_KEY", "key_set": False, "key_source": None, "providers": None}
    monkeypatch.setenv("ANTHROPIC_API_KEY", CLAVE_FALSA)
    r = api.llamar(s, "get_assistant_config")
    assert r["result"]["key_set"] is True and CLAVE_FALSA not in json.dumps(r)


def test_set_cambia_solo_lo_pasado_y_valida(tmp_path, monkeypatch):
    s = api.Sesion()
    monkeypatch.setenv("OPENAI_API_KEY", CLAVE_FALSA)
    r = api.llamar(s, "set_assistant_config", {"provider": "local", "model": "qwen3:8b",
                                                "base_url": "http://localhost:11434/v1", "max_usd": 0, "send_images": False})
    assert r["ok"] and r["result"]["updated"] == ["base_url", "imagenes", "modelo", "proveedor", "tope_usd"]
    leido = api.llamar(s, "get_assistant_config")["result"]
    assert (leido["provider"], leido["model"], leido["max_usd"], leido["send_images"], leido["default_mode"]) == \
        ("local", "qwen3:8b", 0.0, False, "guiar")
    assert CLAVE_FALSA not in (tmp_path / "prefs.ini").read_text(encoding="utf-8")
    for args, texto in [({"provider": "otro"}, "Proveedor desconocido"),
                        ({"base_url": "https://malo.example.com/v1"}, "base_url"),
                        ({"base_url": "ftp://localhost/"}, "base_url"),
                        ({"max_usd": 101}, "max_usd"), ({"max_usd": -1}, "max_usd"),
                        ({"model": "a\nb"}, "modelo"), ({"default_mode": "todo"}, ""), ({"permissions": "a_veces"}, ""),
                        ({"api_key": CLAVE_FALSA}, ""), ({"ruta_claude_code": "C:/x.exe"}, "")]:
        r = api.llamar(s, "set_assistant_config", args)
        assert r["error_kind"] == "INVALID_ARGUMENTS" and texto in r["mensaje"], args
    assert api.llamar(s, "set_assistant_config", {"base_url": "https://openrouter.ai/api/v1"})["ok"]
    assert api.llamar(s, "get_assistant_config")["result"]["provider"] == "local"   # lo rechazado no cambió nada
    r = api.llamar(s, "set_assistant_config", {"permissions": "nunca", "show_tools": True})
    assert r["ok"] and r["result"]["updated"] == ["permisos", "ver_herramientas"]
    assert (r["result"]["permissions"], r["result"]["show_tools"]) == ("nunca", True)


def test_ask_crea_una_caja_y_un_undo_la_saca_entera(monkeypatch):
    s = api.Sesion()
    falso(monkeypatch, Respuesta(herramientas=[CAJA], uso={"entrada": 10, "salida": 5, "costo_usd": 0.001}),
          Respuesta(herramientas=[CAJA2]), Respuesta(texto="Listo: dos cajas."))
    r = api.llamar(s, "assistant_ask", {"prompt": "hace dos cajas"})
    assert r["ok"], r
    assert r["result"] | {"usage": None} == {"text": "Listo: dos cajas.", "stop_reason": "fin", "turns": 3,
                                             "tools": [{"name": "create_box", "ok": True},
                                                       {"name": "create_box", "ok": True}], "usage": None}
    assert r["result"]["usage"] == {"input_tokens": 10, "output_tokens": 5, "cost_usd": 0.001}
    assert any("aprobaron solos" in a for a in r["avisos"])
    assert len(s.doc.operaciones) == 2
    assert api.llamar(s, "undo")["ok"] and s.doc.operaciones == []      # UN paso de deshacer para todo el pedido


def test_ask_explicar_no_cambia_nada(monkeypatch):
    s = api.Sesion()
    falso(monkeypatch, Respuesta(herramientas=[CAJA]), Respuesta(texto="Se hace con Caja."))
    r = api.llamar(s, "assistant_ask", {"prompt": "como hago una caja", "mode": "explicar"})
    assert r["ok"] and r["result"]["tools"] == [{"name": "create_box", "ok": False}] and s.doc.operaciones == []
    assert not any("aprobaron solos" in a for a in r["avisos"])


def test_ask_tope_de_gasto_vuelve_atras(monkeypatch):
    s = api.Sesion()
    falso(monkeypatch, Respuesta(herramientas=[CAJA], uso={"costo_usd": 0.9}), Respuesta(herramientas=[CAJA2]))
    r = api.llamar(s, "assistant_ask", {"prompt": "caja"})
    assert r["error_kind"] == "BUDGET_EXCEEDED" and s.doc.operaciones == []


def test_ask_errores_claros(monkeypatch):
    s = api.Sesion()
    assert api.llamar(s, "assistant_ask", {"prompt": "   "})["error_kind"] == "INVALID_ARGUMENTS"
    r = api.llamar(s, "assistant_ask", {"prompt": "hola"})            # sin clave de verdad: crear_proveedor falla
    assert r["error_kind"] == "PROVIDER_ERROR" and "ANTHROPIC_API_KEY" in r["mensaje"]

    def roto(cfg):
        raise ErrorProveedor("no hay red")
    monkeypatch.setattr(config, "crear_proveedor", roto)
    assert api.llamar(s, "assistant_ask", {"prompt": "hola"})["mensaje"] == "no hay red"
    api.llamar(s, "set_assistant_config", {"provider": "claude_code"})
    r = api.llamar(s, "assistant_ask", {"prompt": "hola"})
    assert r["error_kind"] == "PROVIDER_ERROR" and "ventana" in r["mensaje"]


def test_chats_desde_el_catalogo():
    s = api.Sesion()
    id_chat = historial.guardar([{"rol": "usuario", "contenido": [{"tipo": "texto", "texto": "hola"}]},
                                 {"rol": "asistente", "contenido": [{"tipo": "texto", "texto": "chau"},
                                                                    {"tipo": "pedido_herramienta", "id": "1",
                                                                     "nombre": "undo", "args": {}}]}],
                                "explicar", "local", "qwen3")
    lista = api.llamar(s, "list_assistant_chats")["result"]["chats"]
    assert [(c["id"], c["title"], c["messages"]) for c in lista] == [(id_chat, "hola", 2)]
    chat = api.llamar(s, "get_assistant_chat", {"chat_id": id_chat})["result"]
    assert chat["messages"] == [{"role": "usuario", "text": "hola"}, {"role": "asistente", "text": "chau"},
                                {"role": "asistente", "tool": "undo", "args": {}}]
    assert api.llamar(s, "get_assistant_chat", {"chat_id": "../x"})["error_kind"] == "NOT_FOUND"


def test_grupo_fuera_de_los_por_defecto_del_mcp_y_fuera_del_propio_asistente():
    from omnicad.asistente.herramientas import Herramientas
    assert "asistente" in GRUPOS_CONOCIDOS and "asistente" not in GRUPOS_POR_DEFECTO
    assert not {h["nombre"] for h in api.catalogo(["asistente"])} & set(Herramientas().catalogo)


def test_cli_assistant_ask(monkeypatch, capsys, tmp_path):
    from omnicad.cli import main
    assert main(["assistant_ask", "--help"]) == 0 and "GASTA" in capsys.readouterr().out
    falso(monkeypatch, Respuesta(herramientas=[CAJA]), Respuesta(texto="Hecho."))
    doc = tmp_path / "pieza.omnicad"
    assert main(["new", str(doc)]) == 0
    capsys.readouterr()
    assert main(["assistant_ask", "hace una caja", "--doc", str(doc), "--json"]) == 0
    salida = json.loads(capsys.readouterr().out)
    assert salida["ok"] and salida["result"]["text"] == "Hecho."
    assert main(["info", str(doc), "--json"]) == 0
    assert len(json.loads(capsys.readouterr().out)["result"]["bodies"]) == 1     # se guardó con la caja


def test_ask_con_adjuntos_como_el_clip(monkeypatch, tmp_path):
    """IA-9 en el catálogo: attachments lleva los archivos al modelo; uno inválido o el 11.º fallan antes de gastar."""
    s = api.Sesion()
    pdf, svg = tmp_path / "plano.pdf", tmp_path / "logo.svg"
    pdf.write_bytes(b"%PDF-1.4\n%%EOF\n")
    svg.write_text('<svg xmlns="http://www.w3.org/2000/svg"><rect x="1" y="1" width="8" height="4"/></svg>',
                   encoding="utf-8")
    proveedor = ProveedorFalso([Respuesta(texto="Vi el plano.")])
    monkeypatch.setattr(config, "crear_proveedor", lambda cfg: proveedor)
    r = api.llamar(s, "assistant_ask", {"prompt": "mira", "mode": "explicar", "attachments": [str(pdf), str(svg)]})
    assert r["ok"] and r["result"]["text"] == "Vi el plano."
    contenido = proveedor.recibidos[0][0][0]["contenido"]
    assert [b["tipo"] for b in contenido] == ["texto", "texto", "documento", "texto", "imagen"]
    assert "insert_svg(path=" in contenido[3]["texto"]
    for adjuntos, texto in (([str(tmp_path / "x.exe")], "solo PDF"), ([str(pdf)] * 11, "Máximo 10")):
        r = api.llamar(s, "assistant_ask", {"prompt": "mira", "attachments": adjuntos})
        assert r["error_kind"] == "INVALID_ARGUMENTS" and texto in r["mensaje"]
    assert len(proveedor.recibidos) == 1


def test_modelos_y_esfuerzo_desde_el_catalogo(monkeypatch):
    """IA-10: list_assistant_models da lo mismo que el combo de Preferencias; set_assistant_config guarda el esfuerzo."""
    from omnicad.asistente import modelos
    s = api.Sesion()
    pedidos = []
    monkeypatch.setattr(modelos, "modelos_disponibles", lambda *a, **k: pedidos.append((a, k)) or {
        "modelos": ["gpt-6.1-sol"], "fabrica": "gpt-6.1-sol · medium", "variantes": {"gpt-6.1-sol": ["low", "high"]},
        "motivo": ""})
    r = api.llamar(s, "list_assistant_models", {"provider": "codex", "refresh": True})["result"]
    assert r == {"provider": "codex", "models": ["gpt-6.1-sol"], "default": "gpt-6.1-sol · medium",
                 "efforts": {"gpt-6.1-sol": ["low", "high"]}, "reason": ""}
    assert pedidos[0] == (("codex", "", ""), {"refrescar": True})
    assert api.llamar(s, "list_assistant_models", {"provider": "otro"})["error_kind"] == "INVALID_ARGUMENTS"
    assert api.llamar(s, "set_assistant_config", {"effort": " high "})["result"]["effort"] == "high"
    assert api.llamar(s, "set_assistant_config", {"effort": "a & b"})["error_kind"] == "INVALID_ARGUMENTS"


def test_instrucciones_propias_y_del_proyecto_desde_el_catalogo(monkeypatch, tmp_path):
    """IA-12: las propias van a las preferencias; las del proyecto, dentro del .omnicad (fuera del deshacer)."""
    s = api.Sesion()
    r = api.llamar(s, "set_assistant_config", {"instructions": "  Explicame paso a paso.  "})
    assert r["ok"] and r["result"]["updated"] == ["instrucciones"] and r["result"]["instructions"] == "Explicame paso a paso."
    assert api.llamar(s, "set_assistant_config", {"instructions": "x" * 4001})["error_kind"] == "INVALID_ARGUMENTS"
    assert api.llamar(s, "set_assistant_config", {"instructions": "x" * 4000})["ok"]
    assert api.llamar(s, "set_project_instructions", {"instructions": "x" * 4001})["error_kind"] == "INVALID_ARGUMENTS"
    assert api.llamar(s, "create_box", {"length": 10, "width": 10, "height": 10})["ok"]
    r = api.llamar(s, "set_project_instructions", {"instructions": "Todo para imprimir en PETG."})
    assert r["result"] == {"instructions": "Todo para imprimir en PETG.", "max_chars": 4000}
    assert api.llamar(s, "undo")["ok"] and s.doc.operaciones == []     # el undo saca la caja, no las instrucciones
    assert api.llamar(s, "get_project_instructions")["result"]["instructions"] == "Todo para imprimir en PETG."
    ruta = tmp_path / "pieza.omnicad"
    assert api.llamar(s, "save_document", {"path": str(ruta)})["ok"]
    otra = api.Sesion()
    assert api.llamar(otra, "open_document", {"path": str(ruta)})["ok"]
    assert otra.doc.instrucciones == "Todo para imprimir en PETG."
    # la propia IA no puede reescribirse las instrucciones: el grupo asistente está fuera de su catálogo
    from omnicad.asistente.herramientas import Herramientas
    assert not {"set_project_instructions", "set_assistant_config"} & set(Herramientas(modo="hacer").catalogo)
    # pedido sin ventana: las dos van al prompt de sistema
    class ConSistema(ProveedorFalso):
        def responder(self, sistema, mensajes, herramientas):
            self.sistemas.append(sistema)
            return super().responder(sistema, mensajes, herramientas)

    proveedor = ConSistema([Respuesta(texto="ok")])
    proveedor.sistemas = []
    monkeypatch.setattr(config, "crear_proveedor", lambda cfg: proveedor)
    api.llamar(s, "set_assistant_config", {"instructions": "Respondé en una línea."})
    assert api.llamar(s, "assistant_ask", {"prompt": "hola", "mode": "explicar"})["ok"]
    assert "Respondé en una línea." in proveedor.sistemas[0] and "PETG" in proveedor.sistemas[0]


def test_cli_instrucciones_del_proyecto(capsys, tmp_path):
    from omnicad.cli import main
    doc = tmp_path / "pieza.omnicad"
    assert main(["new", str(doc)]) == 0
    assert main(["call", "set_project_instructions", "instructions=Pared mínima de 2 mm", "--doc", str(doc), "--json"]) == 0
    capsys.readouterr()
    assert main(["call", "get_project_instructions", "--doc", str(doc), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["result"]["instructions"] == "Pared mínima de 2 mm"


def test_ask_en_vivo_lleva_la_seleccion_de_la_ventana(monkeypatch):
    """IA-13: con la ventana en vivo (la sesión del puente tiene leer_seleccion), el prompt describe lo elegido."""
    from omnicad.api import selectores as sl
    s = api.Sesion()
    api.llamar(s, "create_box", {"length": 40, "width": 20, "height": 10})
    c = s.cuerpo("op1.c1")
    s.leer_seleccion = lambda: [sl.referencia(c, e) for e in sl.listar(c.forma, "cara")][-1:]
    recibidos = []

    class Lector(ProveedorFalso):
        def responder(self, sistema, mensajes, herramientas):
            recibidos.append(sistema)
            return Respuesta(texto="ok")

    monkeypatch.setattr(config, "crear_proveedor", lambda cfg: Lector([]))
    assert api.llamar(s, "assistant_ask", {"prompt": "que es esto?", "mode": "explicar"})["ok"]
    assert "cara plana de Cuerpo1 · 40 × 20 mm · área 800 mm² · ref Cuerpo1/F" in recibidos[0]


def test_b1049_cada_proveedor_guarda_su_modelo_y_su_esfuerzo():
    s = api.Sesion()
    ajustes = herramientas_asistente._ajustes()                 # como lo dejaba la versión anterior: sin modelo_opencode
    ajustes.setValue("asistente/proveedor", "opencode")
    ajustes.setValue("asistente/modelo", "viejo/modelo")
    ajustes.sync()
    assert api.llamar(s, "set_assistant_config", {"provider": "codex"})["ok"]
    assert api.llamar(s, "set_assistant_config", {"provider": "opencode"})["result"]["model"] == "viejo/modelo"
    assert api.llamar(s, "set_assistant_config", {"provider": "opencode", "model": "nvidia/kimi-k3.1-pro",
                                                  "effort": "high"})["ok"]
    r = api.llamar(s, "set_assistant_config", {"provider": "codex"})["result"]
    assert (r["model"], r["effort"], r["updated"]) == ("", "", ["proveedor"])     # el de OpenCode no pasa a Codex
    assert api.llamar(s, "set_assistant_config", {"model": "gpt-6-luna", "effort": "medium"})["ok"]
    r = api.llamar(s, "set_assistant_config", {"provider": "opencode"})["result"]
    assert (r["model"], r["effort"]) == ("nvidia/kimi-k3.1-pro", "high")
    r = api.llamar(s, "set_assistant_config", {"provider": "codex"})["result"]
    assert (r["model"], r["effort"]) == ("gpt-6-luna", "medium")


def test_b1049_list_assistant_models_trae_los_esfuerzos_de_claude_code(monkeypatch, tmp_path):
    from omnicad.asistente import modelos
    monkeypatch.setattr(modelos, "_memoria", {})
    monkeypatch.setattr(modelos, "ejecutable", lambda tipo, ruta="": f"C:/bin/{tipo}.exe")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))          # sin settings.json: ningún modelo de fábrica
    r = api.llamar(api.Sesion(), "list_assistant_models", {"provider": "claude_code"})["result"]
    assert r["efforts"]["opus"] == ["low", "medium", "high", "xhigh", "max"] and "fable" in r["models"]
