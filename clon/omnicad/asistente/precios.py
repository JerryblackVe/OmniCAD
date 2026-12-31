"""Precios en USD por millón de tokens, para el tope de gasto por pedido (B-2537).

Regla: nunca se gasta a ciegas. Si el servicio informa el costo (OpenRouter, OpenCode), vale ese; si no, se calcula con
estas tablas; si el modelo no está, o la respuesta no trae tokens, se cuenta como el más caro de los modelos comunes
(DESCONOCIDO) y se avisa que es una cuenta de precaución. Gratis solo un servidor de esta PC.

Comprobados el 2026-12-31 en la documentación oficial:
- Claude: https://platform.claude.com/docs/en/about-claude/pricing (nombres:
  https://platform.claude.com/docs/en/models/overview)
- OpenAI: https://developers.openai.com/api/docs/pricing (nombres: https://developers.openai.com/api/docs/models)
"""
import re
from urllib.parse import urlsplit

# modelo → (entrada, salida, lectura de caché). Escribir en la caché (5 min) cuesta 1,25 × la entrada.
CLAUDE = {
    "claude-fable-5-2": (8.0, 40.0, 0.20), "claude-fable-5-1": (10.0, 50.0, 0.25), "claude-fable-5": (10.0, 50.0, 1.0),
    "claude-opus-5-6": (4.0, 20.0, 0.20), "claude-opus-5-5": (4.0, 20.0, 0.20), "claude-opus-5": (5.0, 25.0, 0.50),
    "claude-opus-4-8": (5.0, 25.0, 0.50), "claude-opus-4-7": (5.0, 25.0, 0.50), "claude-opus-4-6": (5.0, 25.0, 0.50),
    "claude-opus-4-5": (5.0, 25.0, 0.50),
    "claude-sonnet-5-6": (2.0, 10.0, 0.10), "claude-sonnet-5-5": (2.0, 10.0, 0.10), "claude-sonnet-5": (2.0, 10.0, 0.20),
    "claude-sonnet-4-6": (3.0, 15.0, 0.30),
    "claude-haiku-5-5": (0.10, 0.50, 0.01), "claude-haiku-4-5": (1.0, 5.0, 0.10),
}
HAIKU_LARGO = (0.50, 2.50, 0.05)     # claude-haiku-5-5 con más de 100.000 tokens de entrada
# modelo → (entrada, entrada en caché, salida); con más de 272.000 de entrada: × 2, × 2 y × 1,5
OPENAI = {
    "gpt-6.3-astra": (8.0, 0.40, 40.0), "gpt-6.2-astra": (8.0, 0.40, 40.0), "gpt-6-astra": (10.0, 1.0, 50.0),
    "gpt-6.2-sol": (2.0, 0.10, 10.0), "gpt-6.1-sol": (2.0, 0.10, 10.0), "gpt-6-sol": (2.0, 0.20, 10.0),
    "gpt-6.1-terra": (1.0, 0.05, 5.0), "gpt-6-luna": (0.10, 0.01, 0.50),
    "gpt-5.6-sol": (5.0, 0.50, 30.0), "gpt-5.6-terra": (2.0, 0.20, 12.0), "gpt-5.6-luna": (0.20, 0.02, 1.20),
    "gpt-5.5": (5.0, 0.50, 30.0), "gpt-5.4": (2.50, 0.25, 15.0), "gpt-5.4-mini": (0.75, 0.075, 4.50),
    "gpt-5.4-nano": (0.20, 0.02, 1.25),
}
DESCONOCIDO = (10.0, 50.0)           # precio de precaución (entrada, salida), sin descuento de caché
_LOCALES = {"localhost", "127.0.0.1", "::1"}


def de_precaucion(entrada, salida):
    return (entrada * DESCONOCIDO[0] + salida * DESCONOCIDO[1]) / 1_000_000


def es_de_esta_pc(url):
    return urlsplit(url or "").hostname in _LOCALES


def claude(modelo, entrada, salida, escrita=0, leida=0):
    """Costo de un pedido a Claude (`entrada` es la NO cacheada); None si no se conoce el precio del modelo."""
    modelo = re.sub(r"-\d{8}$", "", modelo or "")
    precio = CLAUDE.get(modelo)
    if precio is None:
        return None
    if modelo == "claude-haiku-5-5" and entrada + escrita + leida > 100_000:
        precio = HAIKU_LARGO
    return (entrada * precio[0] + escrita * precio[0] * 1.25 + leida * precio[2] + salida * precio[1]) / 1_000_000


def openai(modelo, entrada, salida, leida=0):
    """Costo de un pedido a OpenAI (`entrada` incluye la cacheada); None si no se conoce el precio del modelo."""
    precio = OPENAI.get(modelo or "")
    if precio is None:
        return None
    largo = entrada > 272_000
    return (((entrada - leida) * precio[0] + leida * precio[1]) * (2 if largo else 1)
            + salida * precio[2] * (1.5 if largo else 1)) / 1_000_000
