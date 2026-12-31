"""Configuración del asistente: arma el proveedor elegido en el Asistente o en Preferencias › Asistente IA.

La clave de API NUNCA está en la configuración ni en las preferencias: sale del llavero del sistema (omnicad/llavero.py) o de
la variable de entorno del proveedor. La guardada en la app manda y viaja solo a la dirección oficial de su servicio.
"""
import os

from .. import llavero
from . import precios
from .proveedores import agente_local  # el módulo: agente_local → api → herramientas_asistente → acá (ciclo)
from .proveedores.anthropic import ProveedorAnthropic
from .proveedores.base import ErrorProveedor
from .proveedores.openai_compat import OLLAMA, OPENAI, OPENROUTER, ProveedorOpenAI

# clave → (nombre visible, variable de la clave o None, modelo de fábrica, base_url de fábrica)
PROVEEDORES = {
    "anthropic": ("Claude por API", "ANTHROPIC_API_KEY", "claude-opus-5-6", ""),
    "openai": ("OpenAI", "OPENAI_API_KEY", "gpt-6.2-sol", OPENAI),
    "openrouter": ("OpenRouter", "OPENROUTER_API_KEY", "anthropic/claude-sonnet-5.6", OPENROUTER),
    "local": ("Local compatible con OpenAI (Ollama, LM Studio)", None, "qwen3", OLLAMA),
    # Modo suscripción (IA-6): el CLI que la persona ya instaló y logueó; modelo vacío = el que use el CLI
    "claude_code": ("Claude Code (tu suscripción)", None, "", ""),
    "codex": ("Codex (tu suscripción ChatGPT)", None, "", ""),
    "opencode": ("OpenCode", None, "", ""),
}
AGENTES_LOCALES = ("claude_code", "codex", "opencode")
# Modelos: comprobados el 2026-12-31 en https://platform.claude.com/docs/en/models/overview,
# https://developers.openai.com/api/docs/models y https://openrouter.ai/api/v1/models (usa «5.6», con punto).
# Preferencias del asistente (prefijo «asistente/»): las usan la ventana (ui/preferencias.py) y el catálogo
# (api/herramientas_asistente.py). Nunca la clave: sale de la variable de entorno del proveedor.
DEFECTOS = {
    "proveedor": "anthropic",     # sin elegir ninguno: el primer CLI instalado (proveedor_por_defecto)
    "modelo": "",            # vacío = el de fábrica del proveedor
    "base_url": "",          # vacío = la del proveedor (OpenAI, OpenRouter, Ollama)
    "modo": "guiar",
    "tope_usd": 0.5,         # gasto máximo por pedido; 0 = sin tope
    "imagenes": True,        # mandarle al modelo las imágenes del visor
    "variante": "",          # esfuerzo: --effort de Claude Code, --variant de OpenCode o model_reasoning_effort de Codex
    "ruta_claude_code": "",  # modo suscripción: ruta del CLI; vacío = se busca solo
    "ruta_codex": "",
    "ruta_opencode": "",
    "instrucciones": "",     # instrucciones propias de la persona (IA-12): van al prompt de todos los chats
    "permisos": "una_vez",   # cuándo pregunta (IA-15): cada_paso, una_vez o nunca (asistente/herramientas.PERMISOS)
    "ver_herramientas": False,   # el chat muestra una línea por herramienta que usa la IA (IA-15)
    # B-1049: el modelo y el esfuerzo que cada proveedor tenía elegidos («modelo» y «variante» son los del elegido)
    **{f"{k}_{p}": "" for p in PROVEEDORES for k in ("modelo", "variante", "base_url")},
    "ventana_suelta": True,    # P-675: el panel flota (False = pegado al costado)
    "ventana_lugar": "",       # «x,y,ancho,alto» de la ventana suelta
}
# Lo que lee crear_proveedor de las preferencias (prefijo «asistente/»). ruta_<agente> vacía = se busca solo.
CLAVES = ("proveedor", "modelo", "base_url", "variante") + tuple(f"ruta_{a}" for a in AGENTES_LOCALES)


def proveedor_por_defecto(rutas=None):
    """El de quien nunca eligió: el primer CLI instalado (Claude Code, Codex, OpenCode); sin ninguno, la primera API
    con clave y, si no, la de Claude. Sin `rutas` (lo ya detectado) busca acá, sin el Codex de la Store (PowerShell tarda ~1 s y esto corre en
    el hilo de la ventana). OMNICAD_PROVEEDOR_DEFECTO lo fija (las pruebas no dependen de lo instalado)."""
    return os.environ.get("OMNICAD_PROVEEDOR_DEFECTO") or next(
        (t for t in AGENTES_LOCALES if (rutas.get(t) if rutas is not None else agente_local.ejecutable(t, store=False))),
        next((p for p in llavero.CUENTAS if clave_definida(p)), DEFECTOS["proveedor"]))


def variable_clave(proveedor):
    """Nombre de la variable de entorno con la clave del proveedor (None si no pide clave)."""
    return PROVEEDORES[proveedor][1] if proveedor in PROVEEDORES else None


def clave_de_api(proveedor, base_url=""):
    """La clave que va al servicio: la guardada en la app (solo si la dirección es la oficial: así nadie la desvía a
    otro servidor cambiando base_url) o la de la variable de entorno. None si no hay. No se muestra nunca."""
    variable = variable_clave(proveedor)
    if not variable:
        return None
    oficial = not (base_url or "").strip() or base_url.strip().rstrip("/") == PROVEEDORES[proveedor][3].rstrip("/")
    return (llavero.leer(proveedor) if oficial else None) or os.environ.get(variable) or None


def origen_clave(proveedor):
    """«llavero», «sesion», «entorno» o None."""
    variable = variable_clave(proveedor)
    if not variable:
        return None
    return llavero.origen(proveedor) or ("entorno" if os.environ.get(variable) else None)


def clave_definida(proveedor):
    """True si hay una clave (guardada o en la variable); nunca la devuelve."""
    return origen_clave(proveedor) is not None


def modelo_de(config):
    """El modelo elegido o el de fábrica del proveedor."""
    return (config.get("modelo") or "").strip() or PROVEEDORES[config["proveedor"]][2]


def crear_proveedor(config):
    """Proveedor listo desde CLAVES; ErrorProveedor si el proveedor no existe, falta la clave o no está el CLI."""
    nombre = config.get("proveedor")
    if nombre not in PROVEEDORES:
        raise ErrorProveedor(f"Proveedor desconocido: {nombre!r}. Opciones: {', '.join(PROVEEDORES)}.")
    modelo = modelo_de(config)
    if nombre in AGENTES_LOCALES:
        if nombre == "codex" and not modelo:        # B-1054: el de su config puede no andar con su cuenta
            from . import modelos
            modelo = modelos.codex_sin_elegir(config.get("ruta_codex") or "")
        return agente_local.AgenteLocal(nombre, config.get(f"ruta_{nombre}") or "", modelo,
                           (config.get("variante") or "").strip())
    base_url = (config.get("base_url") or "").strip() or PROVEEDORES[nombre][3]
    clave = clave_de_api(nombre, "" if nombre == "anthropic" else base_url)
    if nombre in llavero.CUENTAS and not clave:
        raise ErrorProveedor(f"Falta la clave de {PROVEEDORES[nombre][0]}: pegala en el Asistente («Pegar la clave») o "
                             f"definí la variable {PROVEEDORES[nombre][1]}.")
    if nombre == "anthropic":
        return ProveedorAnthropic(modelo, clave=clave, esfuerzo=(config.get("variante") or "").strip())
    local = nombre == "local"
    proveedor = ProveedorOpenAI(modelo, base_url=base_url, clave=clave,
                                gratis=local and precios.es_de_esta_pc(base_url))
    if local:
        proveedor.clave = None    # la clave de OpenAI del entorno no viaja a un servidor que eligió el usuario
    return proveedor
