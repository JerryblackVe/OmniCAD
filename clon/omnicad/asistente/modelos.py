"""Modelos disponibles de cada proveedor del Asistente (IA-10), para el combo «Modelo» de Preferencias. Sin Qt.

- OpenCode: `opencode models --verbose` (un `proveedor/modelo` por línea seguido de su JSON, con las variantes); si
  no lo entiende (OpenCode 2), `opencode models` y las variantes y precios de `opencode api GET /api/model`.
- Codex: `codex debug models` (catálogo JSON; solo los de visibilidad «list», con sus niveles de esfuerzo); si el
  comando falla, la caché `~/.codex/models_cache.json`. El de fábrica es el `model` de `~/.codex/config.toml`.
- Claude Code no tiene comando para listar: sus alias y los nombres completos actuales; el de fábrica es el `model`
  de `~/.claude/settings.json`. Esfuerzos (`--effort`): low, medium, high, xhigh y max en los modelos actuales; el
  CLI baja en silencio el que su modelo no acepte. Los viejos de `SIN_ESFUERZO` no tienen (regla del CLI 2.1.334).
- Por API: `GET /models` (no gasta). Con los que piden clave, solo si la variable de la clave está definida.

Los tres CLI se buscan solos (agente_local.ejecutable); `detectar_clis` dice cuáles están.

El resultado queda en memoria mientras dure la sesión (`refrescar=True` lo vuelve a pedir). Nunca lanza: si algo
falla, vuelve la última lista buena (B-1049) o, sin ninguna, la lista vacía y `motivo` dice por qué.
"""
import json
import logging
import os
import re
import subprocess
import tomllib
import urllib.request
from pathlib import Path

from . import config
from .mensajes import DETALLE, limpio, motivo_cli
from .proveedores.agente_local import AGENTES, GRATIS_DE_OPENCODE, SEGURO, correr_corto, ejecutable

# Alias y nombres: https://code.claude.com/docs/en/model-config y
# https://platform.claude.com/docs/en/models/overview (2026-12-31)
CLAUDE_CODE = ["fable", "opus", "sonnet", "haiku", "claude-fable-5-2", "claude-opus-5-6", "claude-sonnet-5-6",
               "claude-haiku-5-5"]
ESFUERZOS_CLAUDE = ["low", "medium", "high", "xhigh", "max"]
SIN_ESFUERZO = re.compile(r"claude-3-|claude-(opus-4-[01]|sonnet-4-[05]|haiku-4-5)\b")
ESPERA = 45          # s: el CLI podría colgarse (corre en un hilo); el primer arranque de OpenCode pasa los 20 s
ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
_memoria = {}
registro = logging.getLogger("omnicad.asistente")
# el CLI no entiende lo que se le pidió (effect, yargs, clap, commander): reintentar no sirve, va el respaldo (B-2618)
RECHAZO = re.compile(r"(unrecogni[sz]ed|unknown|unexpected|unsupported|invalid) (flag|option|argument|(sub)?command)", re.I)


class Rechazado(RuntimeError):
    pass


def detectar_clis(rutas=None):
    """{tipo: ruta del CLI o None} de Claude Code, Codex y OpenCode. `rutas`: {tipo: la escrita en Preferencias}."""
    return {tipo: ejecutable(tipo, (rutas or {}).get(tipo, "")) for tipo in config.AGENTES_LOCALES}


def _no_instalado(tipo, ruta):
    return (f"no se encuentra «{AGENTES[tipo][1]}» en «{ruta}»" if ruta else
            f"no se encontró {AGENTES[tipo][0]} en esta PC")


def _correr(tipo, ruta, *args):
    exe = ejecutable(tipo, ruta)
    if exe is None:
        raise RuntimeError(_no_instalado(tipo, ruta))
    nombre = AGENTES[tipo][0]
    for intento in (1, 2):      # B-2618: una falla pasajera (arranque en frío) se reintenta una vez
        try:
            r = correr_corto([exe, *args], ESPERA)
        except subprocess.TimeoutExpired:
            detalle, motivo = f"no respondió en {ESPERA} s", f"{nombre} no respondió en {ESPERA} s"
        except OSError as e:
            detalle = limpio(f"{type(e).__name__}: {e}")[:200]
            motivo = f"{nombre} no respondió bien{DETALLE}{detalle}"
        else:
            salida, errores = (x.decode("utf-8", "replace") for x in (r.stdout, r.stderr))
            if r.returncode == 0 and salida.strip():
                return salida
            detalle = motivo_cli(r.returncode, errores, salida)
            motivo = (f"{nombre} no devolvió ningún modelo" if r.returncode == 0 else
                      f"{nombre} no respondió bien{DETALLE}{detalle}")
            if r.returncode != 0 and RECHAZO.search(errores + salida):
                registro.warning("%s %s: %s", tipo, " ".join(args), detalle)
                raise Rechazado(motivo)
        registro.warning("%s %s, intento %d: %s", tipo, " ".join(args), intento, detalle)
    raise RuntimeError(motivo)


def _datos_de_opencode2(ruta):
    """{modelo: ([esfuerzos], gratis)} de OpenCode 2, que no tiene `models --verbose`: se le pregunta a su servidor
    (`opencode api`, sin gastar). {} si no contesta o no se entiende: quedan los nombres solos. La respuesta puede
    traer claves del proveedor: se leen solo nombres, variantes y precio, y no va al registro."""
    try:
        r = correr_corto([ejecutable("opencode", ruta), "api", "GET", "/api/model"], ESPERA)
        texto = r.stdout.decode("utf-8", "replace")
        datos = json.JSONDecoder().raw_decode(texto, max(texto.find("{"), 0))[0]["data"] if r.returncode == 0 else []
        salida = {}
        for m in datos:
            esfuerzos = [v["id"] for v in m.get("variants") or [] if SEGURO.match(v.get("id") or " ")]
            precios = m.get("cost") or []
            gratis = bool(precios) and not any(p.get("input") or p.get("output") for p in precios)
            salida[f"{m['providerID']}/{m['id']}"] = (esfuerzos, gratis)
        return salida
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError, AttributeError):
        return {}


def _opencode(ruta):
    """({modelo: [variantes]}, los gratis de OpenCode Zen) en el orden de `opencode models --verbose` (OpenCode 2:
    el de `opencode models`, con lo que diga su servidor); los avisos sueltos del CLI se saltean."""
    def es_modelo(linea):
        return "/" in linea and SEGURO.match(linea)

    segundo = False
    try:
        texto = ANSI.sub("", _correr("opencode", ruta, "models", "--verbose"))
    except Rechazado:           # OpenCode 2 no tiene --verbose
        texto, segundo = "", True
    salida, gratis, i = {}, set(), 0
    decodificar = json.JSONDecoder().raw_decode
    while (llave := texto.find("{", i)) >= 0:
        lineas = texto[i:llave].strip().splitlines()
        try:
            datos, i = decodificar(texto, llave)
        except ValueError:      # una llave suelta en un aviso
            i = llave + 1
            continue
        if lineas and es_modelo(lineas[-1].strip()):
            modelo, datos = lineas[-1].strip(), datos if isinstance(datos, dict) else {}
            salida[modelo] = list(datos.get("variants") or {})
            costo = datos.get("cost")
            if modelo.startswith("opencode/") and isinstance(costo, dict) and not (costo.get("input") or costo.get("output")):
                gratis.add(modelo)
    if not salida:              # versión sin --verbose o con otro formato: al menos los nombres
        lineas = ANSI.sub("", _correr("opencode", ruta, "models")).splitlines()
        salida = {x.strip(): [] for x in lineas if es_modelo(x.strip())}
        datos = _datos_de_opencode2(ruta) if segundo and salida else {}
        for modelo in salida:
            esfuerzos, sin_costo = datos.get(modelo, ([], False))
            salida[modelo] = esfuerzos
            if sin_costo and modelo.startswith("opencode/"):
                gratis.add(modelo)
    return salida, gratis | {m for m in salida if GRATIS_DE_OPENCODE.match(m)}


def _codex(ruta):
    """{modelo: [esfuerzos]} de los modelos visibles de Codex, y el de fábrica de su config."""
    casa = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    try:
        texto = _correr("codex", ruta, "debug", "models")
        catalogo = json.JSONDecoder().raw_decode(texto, max(texto.find("{"), 0))[0]   # puede venir con avisos antes
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
        cache = casa / "models_cache.json"
        if not cache.is_file():
            raise                                # sin caché, que se vea por qué falló el comando
        catalogo = json.loads(cache.read_text(encoding="utf-8"))
    modelos = {m["slug"]: [n["effort"] for n in m.get("supported_reasoning_levels") or []]
               for m in catalogo["models"] if m.get("visibility") in (None, "list")}
    try:
        cfg = tomllib.loads((casa / "config.toml").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cfg = {}
    if modelos and cfg.get("model") not in modelos:     # B-1054: el de su config no está en su cuenta: no anda
        cfg["model"] = next(iter(modelos))
    fabrica = " · ".join(str(cfg[k]) for k in ("model", "model_reasoning_effort") if cfg.get(k))
    return modelos, fabrica


def codex_sin_elegir(ruta=""):
    """Modelo que va a Codex cuando la persona no eligió: el de fábrica de la lista (B-1054). Si el de su config no
    está entre los de su cuenta, Codex falla con «model is not supported»; "" si no se pudo saber."""
    r = modelos_disponibles("codex", ruta)
    modelo = r["fabrica"].split(" · ")[0]
    return modelo if modelo in r["modelos"] else ""


def _claude():
    """Los alias y nombres de Claude Code, y el modelo de su configuración (el que usa sin elegir)."""
    casa = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    try:
        fabrica = json.loads((casa / "settings.json").read_text(encoding="utf-8")).get("model")
    except (OSError, ValueError, AttributeError):
        fabrica = None
    fabrica = fabrica if isinstance(fabrica, str) and SEGURO.match(fabrica) else ""
    nombres = list(dict.fromkeys(CLAUDE_CODE + ([fabrica] if fabrica else [])))
    # "" = sin elegir modelo: el que use el CLI, que también acepta --effort
    return nombres, fabrica, {m: [] if SIN_ESFUERZO.search(m) else ESFUERZOS_CLAUDE for m in ["", *nombres]}


def _api(proveedor, base_url):
    """Los modelos de `GET /models` (Anthropic u OpenAI compatible)."""
    clave = config.clave_de_api(proveedor, "" if proveedor == "anthropic" else base_url)
    if proveedor in ("anthropic", "openai") and not clave:
        raise RuntimeError(f"falta la clave (o la variable {config.variable_clave(proveedor)})")
    if clave and not all("!" <= c <= "~" for c in clave):     # urllib la repetiría en su mensaje de error
        raise RuntimeError("la clave tiene espacios o caracteres raros: pegala de nuevo")
    if proveedor == "anthropic":
        url, encabezados = "https://api.anthropic.com/v1/models?limit=100", {"x-api-key": clave,
                                                                            "anthropic-version": "2023-06-01"}
    else:
        url = ((base_url or "").strip() or config.PROVEEDORES[proveedor][3]).rstrip("/") + "/models"
        # «local» va a un servidor que eligió la persona: la clave de OpenAI del entorno no viaja ahí
        encabezados = {"authorization": f"Bearer {clave}"} if clave and proveedor != "local" else {}
    with urllib.request.urlopen(urllib.request.Request(url, headers=encabezados), timeout=ESPERA) as r:
        datos = json.loads(r.read().decode("utf-8"))
    ids = [m["id"] for m in datos.get("data") or [] if isinstance(m, dict) and m.get("id")]
    if not ids and proveedor == "local":
        raise RuntimeError("el servidor no tiene ningún modelo: descargá uno en Ollama o LM Studio")
    return ids


def modelos_disponibles(proveedor, ruta="", base_url="", refrescar=False):
    """{"modelos": [...], "fabrica": el que usa sin elegir ("" = el del CLI), "variantes": {modelo: [...]},
    "no_van": los que esa IA rechaza desde OmniCAD (P-655), "motivo": "" o por qué la lista vino vacía}."""
    clave = (proveedor, ruta or "", base_url or "")
    if not refrescar and clave in _memoria:
        return _memoria[clave]
    resultado = {"modelos": [], "fabrica": config.PROVEEDORES.get(proveedor, ("", "", ""))[2], "variantes": {},
                 "no_van": [], "motivo": ""}
    try:
        if proveedor in AGENTES and ejecutable(proveedor, ruta) is None:   # ni la caché de Codex: no se puede usar
            raise RuntimeError(_no_instalado(proveedor, ruta))
        if proveedor == "claude_code":
            resultado["modelos"], resultado["fabrica"], resultado["variantes"] = _claude()
        elif proveedor == "opencode":
            resultado["variantes"], gratis = _opencode(ruta)
            resultado["no_van"] = [m for m in resultado["variantes"] if m in gratis]
            resultado["modelos"] = [m for m in resultado["variantes"] if m not in resultado["no_van"]] + resultado["no_van"]
        elif proveedor == "codex":
            resultado["variantes"], resultado["fabrica"] = _codex(ruta)
            resultado["modelos"] = list(resultado["variantes"])
        elif proveedor in config.PROVEEDORES:
            resultado["modelos"] = _api(proveedor, base_url)
        else:
            raise RuntimeError(f"proveedor desconocido: {proveedor!r}")
        if proveedor in AGENTES and not resultado["modelos"]:
            raise RuntimeError(f"{AGENTES[proveedor][0]} no devolvió ningún modelo")
    except Exception as e:  # noqa: BLE001 — salida de otro programa o de la red: se informa, nunca rompe Preferencias
        resultado["motivo"] = (str(e) if isinstance(e, RuntimeError) else
                               f"no pude leer la lista{DETALLE}{limpio(f'{type(e).__name__}: {e}')}")[:300]
        registro.warning("lista de modelos de %s: %s", proveedor, limpio(resultado["motivo"]))
    if resultado["modelos"] or not resultado["motivo"]:
        _memoria[clave] = resultado        # una falla no queda guardada: el próximo intento vuelve a probar
    elif clave in _memoria:                # ↻ que falla: sigue la última lista buena, sin mostrar el error (B-1049)
        return _memoria[clave]
    return resultado
