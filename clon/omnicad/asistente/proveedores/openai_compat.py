"""Proveedor con formato OpenAI Chat Completions: OpenAI, OpenRouter, Ollama y LM Studio por base_url."""
import base64
import json

from .. import precios
from .base import ErrorProveedor, PedidoHerramienta, Proveedor, Respuesta, clave_de, pedir_json

OPENAI = "https://api.openai.com/v1"
OPENROUTER = "https://openrouter.ai/api/v1"
OLLAMA = "http://localhost:11434/v1"


def _imagen(bloque):
    return {"type": "image_url",
            "image_url": {"url": "data:image/png;base64," + base64.b64encode(bloque["png"]).decode("ascii")}}


def _mensajes(sistema, mensajes):
    """Traduce el chat neutral. El rol tool no acepta imágenes: van en un mensaje de usuario a continuación."""
    salida = [{"role": "system", "content": sistema}] if sistema else []
    for mensaje in mensajes:
        if mensaje["rol"] == "asistente":
            texto = "\n".join(b["texto"] for b in mensaje["contenido"] if b["tipo"] == "texto")
            llamadas = [{"id": b["id"], "type": "function",
                         "function": {"name": b["nombre"], "arguments": json.dumps(b["args"], ensure_ascii=False)}}
                        for b in mensaje["contenido"] if b["tipo"] == "pedido_herramienta"]
            asistente = {"role": "assistant", "content": texto or None}
            if llamadas:
                asistente["tool_calls"] = llamadas
            salida.append(asistente)
            continue
        partes = []
        for bloque in mensaje["contenido"]:
            if bloque["tipo"] == "resultado_herramienta":
                salida.append({"role": "tool", "tool_call_id": bloque["id"],
                               "content": "\n".join(b["texto"] for b in bloque["contenido"] if b["tipo"] == "texto")})
                partes += [_imagen(b) for b in bloque["contenido"] if b["tipo"] == "imagen"]
            elif bloque["tipo"] == "imagen":
                partes.append(_imagen(bloque))
            elif bloque["tipo"] == "documento":
                partes.append({"type": "file", "file": {
                    "filename": bloque["nombre"],
                    "file_data": "data:application/pdf;base64," + base64.b64encode(bloque["pdf"]).decode("ascii")}})
            else:
                partes.append({"type": "text", "text": bloque["texto"]})
        if partes:
            salida.append({"role": "user", "content": partes})
    return salida


class ProveedorOpenAI(Proveedor):
    def __init__(self, modelo, base_url=OPENAI, clave=None, timeout=300, gratis=False):
        self.modelo, self.timeout = modelo, timeout
        self.gratis = gratis            # un modelo que corre en esta PC no cuesta
        self.url = base_url.rstrip("/") + "/chat/completions"
        # Local (Ollama, LM Studio) no pide clave: sin ella no se manda Authorization.
        self.clave = clave_de(clave, "OPENROUTER_API_KEY" if "openrouter.ai" in base_url else "OPENAI_API_KEY")

    def cuerpo(self, sistema, mensajes, herramientas):
        """El JSON del pedido a /chat/completions."""
        cuerpo = {"model": self.modelo, "messages": _mensajes(sistema, mensajes)}
        if herramientas:
            cuerpo["tools"] = [{"type": "function", "function": {"name": h["nombre"], "description": h["descripcion"],
                                                                 "parameters": h["esquema"]}} for h in herramientas]
        return cuerpo

    def responder(self, sistema, mensajes, herramientas):
        """Manda la conversación y traduce texto, tool_calls y uso (costo solo si lo informa, p. ej. OpenRouter)."""
        encabezados = {"authorization": f"Bearer {self.clave}"} if self.clave else {}
        cuerpo = self.cuerpo(sistema, mensajes, herramientas)
        try:
            datos = pedir_json(self.url, cuerpo, encabezados, self.timeout, self.clave)
        except ErrorProveedor as e:
            if any(b["tipo"] == "documento" for m in mensajes for b in m["contenido"]):
                raise ErrorProveedor(f"{e} El chat lleva un PDF adjunto: puede que este proveedor o modelo no acepte "
                                     "archivos PDF. Probá con otro modelo, o empezá un chat nuevo sin el PDF.") from None
            raise
        try:
            mensaje = datos["choices"][0]["message"]
        except (KeyError, IndexError, TypeError):
            raise ErrorProveedor("La respuesta del proveedor no trae ningún mensaje.") from None
        pedidos = []
        for i, llamada in enumerate(mensaje.get("tool_calls") or []):
            funcion = llamada.get("function") or {}
            try:
                args = json.loads(funcion.get("arguments") or "{}")
            except ValueError:
                args = None
            if not isinstance(args, dict):  # la herramienta rechaza la clave rara y el error vuelve al modelo
                args = {"_argumentos_invalidos": funcion.get("arguments")}
            pedidos.append(PedidoHerramienta(llamada.get("id") or f"llamada_{i}", funcion.get("name") or "", args))
        return Respuesta(texto=mensaje.get("content") or "", herramientas=pedidos,
                         uso=self._uso(datos.get("usage") or {}, cuerpo, mensaje))

    def _uso(self, uso, cuerpo, mensaje):
        """Tokens y costo: el que informe el servicio; si no, la tabla de OpenAI; si no, el de precaución (B-2537)."""
        entrada, salida = uso.get("prompt_tokens") or 0, uso.get("completion_tokens") or 0
        cache = (uso.get("prompt_tokens_details") or {}).get("cached_tokens") or 0
        costo, estimado = uso.get("cost"), False
        if self.gratis:
            costo = 0.0
        elif costo is None:
            costo = precios.openai(self.modelo, entrada, salida, cache) if entrada or salida else None
            if costo is None:
                estimado = True
                if not (entrada or salida):     # aprox. 3 caracteres por token: de más antes que de menos
                    entrada, salida = len(json.dumps(cuerpo)) // 3, len(json.dumps(mensaje)) // 3
                costo = precios.de_precaucion(entrada, salida)
        return {"entrada": entrada, "salida": salida, "costo_usd": costo, "cache": cache,
                **({"estimado": True} if estimado else {})}
