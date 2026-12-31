"""Proveedor de Claude por clave de API (Anthropic Messages API), con urllib y sin SDK."""
import base64
import json
import re

from .. import precios
from .base import ErrorProveedor, PedidoHerramienta, Proveedor, Respuesta, clave_de, pedir_json

URL = "https://api.anthropic.com/v1/messages"
VERSION_API = "2023-06-01"
CACHE = {"type": "ephemeral"}
ESFUERZOS = ("low", "medium", "high", "xhigh", "max")
# Los que aceptan `output_config.effort` (https://platform.claude.com/docs/en/build-with-claude/effort, 2026-12-31)
CON_ESFUERZO = re.compile(r"claude-(fable|mythos|opus-5|opus-4-[5-8]|sonnet-5|sonnet-4-6|haiku-5)")


def costo_usd(modelo, entrada, salida, cache_escrita=0, cache_leida=0):
    """Costo del pedido (precios.py); None si no se conoce el del modelo. `entrada` es la NO cacheada."""
    return precios.claude(modelo, entrada, salida, cache_escrita, cache_leida)


def _bloque(bloque):
    if bloque["tipo"] == "texto":
        return {"type": "text", "text": bloque["texto"]}
    if bloque["tipo"] == "imagen":
        return {"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                            "data": base64.b64encode(bloque["png"]).decode("ascii")}}
    if bloque["tipo"] == "documento":
        return {"type": "document", "source": {"type": "base64", "media_type": "application/pdf",
                                               "data": base64.b64encode(bloque["pdf"]).decode("ascii")}}
    if bloque["tipo"] == "pedido_herramienta":
        return {"type": "tool_use", "id": bloque["id"], "name": bloque["nombre"], "input": bloque["args"]}
    return {"type": "tool_result", "tool_use_id": bloque["id"], "is_error": bloque["error"],
            "content": [_bloque(b) for b in bloque["contenido"]]}


class ProveedorAnthropic(Proveedor):
    def __init__(self, modelo="claude-opus-5-6", clave=None, timeout=300, max_tokens=16000, esfuerzo=""):
        self.modelo, self.timeout, self.max_tokens = modelo, timeout, max_tokens
        self.esfuerzo = esfuerzo if esfuerzo in ESFUERZOS and CON_ESFUERZO.match(modelo or "") else ""
        self.clave = clave_de(clave, "ANTHROPIC_API_KEY")
        if not self.clave:
            raise ErrorProveedor("Falta la clave de API de Anthropic: definí la variable ANTHROPIC_API_KEY.")

    def cuerpo(self, sistema, mensajes, herramientas):
        """El JSON del pedido a la Messages API."""
        # Caché del prompt: las herramientas (orden estable, las habilitadas al final) y el sistema llevan su marca;
        # la de arriba del todo cachea la conversación hasta el último bloque.
        cuerpo = {
            "model": self.modelo,
            "max_tokens": self.max_tokens,
            "cache_control": CACHE,
            "messages": [{"role": "user" if m["rol"] == "usuario" else "assistant",
                          "content": [_bloque(b) for b in m["contenido"]]} for m in mensajes],
        }
        if self.esfuerzo:
            cuerpo["output_config"] = {"effort": self.esfuerzo}
        if herramientas:
            cuerpo["tools"] = [{"name": h["nombre"], "description": h["descripcion"], "input_schema": h["esquema"]}
                               for h in herramientas]
            cuerpo["tools"][-1]["cache_control"] = CACHE
        if sistema:
            cuerpo["system"] = [{"type": "text", "text": sistema, "cache_control": CACHE}]
        return cuerpo

    def responder(self, sistema, mensajes, herramientas):
        """Manda la conversación y traduce texto, pedidos de herramientas y uso."""
        cuerpo = self.cuerpo(sistema, mensajes, herramientas)
        datos = pedir_json(URL, cuerpo, {"x-api-key": self.clave, "anthropic-version": VERSION_API}, self.timeout,
                           self.clave)
        if datos.get("stop_reason") == "refusal":
            categoria = (datos.get("stop_details") or {}).get("category") or "sin categoría"
            raise ErrorProveedor(f"El modelo se negó a responder (filtro de seguridad: {categoria}).")
        contenido = datos.get("content") or []
        uso = datos.get("usage") or {}
        entrada, salida = uso.get("input_tokens") or 0, uso.get("output_tokens") or 0
        escrita, leida = uso.get("cache_creation_input_tokens") or 0, uso.get("cache_read_input_tokens") or 0
        texto = "\n".join(b["text"] for b in contenido if b.get("type") == "text")
        costo = costo_usd(self.modelo, entrada, salida, escrita, leida) if uso else None
        estimado = costo is None
        if estimado:            # B-2537: sin precio o sin tokens, se cuenta como caro
            if not uso:         # aprox. 3 caracteres por token: de más antes que de menos
                entrada, salida = len(json.dumps(cuerpo)) // 3, len(json.dumps(contenido)) // 3
            costo = precios.de_precaucion(entrada + escrita + leida, salida)
        return Respuesta(
            texto=texto,
            herramientas=[PedidoHerramienta(b["id"], b["name"], b.get("input") or {})
                          for b in contenido if b.get("type") == "tool_use"],
            uso={"entrada": entrada + escrita + leida, "salida": salida, "costo_usd": costo, "cache": leida,
                 **({"estimado": True} if estimado else {})},
        )
