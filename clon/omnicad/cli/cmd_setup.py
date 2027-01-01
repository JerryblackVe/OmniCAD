# -*- coding: utf-8 -*-
"""Subcomando `setup`: conecta OmniCAD a Claude Code, OpenCode, Cline CLI y Codex (registra el MCP y copia las skills
`omnicad`, `omnicad-plugins` y `omnicad-lazy`) y instala en Fusion 360 el complemento OmniCADPuente (para abrir .f3d/.f3z desde OmniCAD).

SEGURO POR DEFECTO: sin `--aplicar` solo muestra el plan y no escribe nada. Con `--aplicar`:
  - cada archivo de configuración que se modifica se respalda antes (`archivo.bak`; si ya hay uno, `.bak-FECHA`);
  - el JSON se fusiona sin tocar los demás servidores y la escritura es atómica;
  - es idempotente: lo que ya está igual da "unchanged" y no se vuelve a escribir.
`--inicio DIR` reemplaza la carpeta del usuario (las pruebas nunca tocan la configuración real).

Dónde va cada cosa (ver el epílogo de la ayuda para las fuentes):
  Claude Code: MCP con `claude mcp add --scope user` (queda en ~/.claude.json); skill en ~/.claude/skills/omnicad/.
  OpenCode:    MCP en la clave "mcp" de ~/.config/opencode/opencode.jsonc (o .json); skill en ~/.config/opencode/skills/omnicad/ (con «todos», la de ~/.claude/skills).
  Cline CLI:   MCP en la clave "mcpServers" de ~/.cline/data/settings/cline_mcp_settings.json (o la ruta de la variable
               CLINE_MCP_SETTINGS_PATH); skill en ~/.cline/skills/omnicad/. Con «todos» solo si existe ~/.cline.
  Codex:       MCP en [mcp_servers.omnicad] de ~/.codex/config.toml (o $CODEX_HOME), solo sumando al final; skill en
               ~/.agents/skills/omnicad/. Con «todos» solo si existe ~/.codex.
  Fusion 360:  complemento en la carpeta AddIns DEL USUARIO (%APPDATA%/Autodesk/Autodesk Fusion 360/API/AddIns);
               nunca en la instalación de Fusion (p. ej. D:/Autodesk, que es solo lectura).

No importa `omnicad.api` (arranque instantáneo). `_buscar` y `_ejecutar` se pueden reemplazar en las pruebas.
"""
import importlib.metadata
import json
import os
import shutil
import subprocess
import sys
import time
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from . import util

NOMBRE = "omnicad"                      # nombre del servidor MCP y de la skill
HERMANAS = ("omnicad-plugins", "omnicad-lazy")      # van con `omnicad`: hacer plugins (P-285) y control para modelos flojos (P-635)
ARGS_MCP = ["-m", "omnicad.servidor_mcp"]
ESQUEMA_OPENCODE = "https://opencode.ai/config.json"
TIMEOUT_OPENCODE_MS = 600000            # E-06: también corta las llamadas largas (video, estudio de movimiento)

_buscar = shutil.which                  # reemplazables en las pruebas: nunca se corre `claude` de verdad
_ejecutar = subprocess.run


class _Falla(Exception):
    """Una acción no se pudo hacer: el mensaje dice por qué (la configuración queda como estaba)."""


@dataclass
class Accion:
    client: str                         # "claude-code" | "opencode" | "cline" | "codex" | "fusion"
    kind: str                           # "mcp" | "skill"
    status: str                         # pending | unchanged | manual | error | done
    file: str
    detail: str
    command: list | None = None         # comando de `claude` que se correría
    merge: dict | str | None = None     # lo que se fusiona en el JSON, o el texto que se suma al TOML
    backup: str = ""
    message: str = ""
    aplicar: object = field(default=None, repr=False)   # callable sin argumentos; no sale en el JSON

    def a_dict(self):
        d = {"client": self.client, "kind": self.kind, "status": self.status, "file": self.file, "detail": self.detail}
        for clave in ("command", "merge"):
            if getattr(self, clave) is not None:
                d[clave] = getattr(self, clave)
        for clave in ("backup", "message"):
            if getattr(self, clave):
                d[clave] = getattr(self, clave)
        return d


# ---------------------------------------------------------------- utilidades de archivos
def _python():
    """Ruta absoluta del intérprete con barras `/` (sin duplicar `\\` en JSON; Windows las acepta)."""
    return os.path.abspath(sys.executable).replace("\\", "/")


def _comando_mcp():
    """(programa, argumentos) del servidor MCP. Con la app instalada (congelada con PyInstaller) no hay intérprete:
    el servidor es `omnicad-mcp(.exe)`, junto al ejecutable que corre (instalador/omnicad.spec)."""
    if getattr(sys, "frozen", False) and os.environ.get("APPIMAGE"):
        # AppImage: la carpeta interna cambia en cada arranque (/tmp/.mount_…); se registra el .AppImage, que con `mcp`
        # lanza el servidor (instalador/linux/AppRun).
        return _norm(os.environ["APPIMAGE"]), ["mcp"]
    if getattr(sys, "frozen", False):
        return _norm(Path(sys.executable).resolve().parent / ("omnicad-mcp.exe" if os.name == "nt" else "omnicad-mcp")), []
    return _python(), list(ARGS_MCP)


def _norm(texto):
    return str(texto).replace("\\", "/")


def _leer_json(ruta):
    """(datos, error). `datos` es un dict. Un archivo con comentarios o comas finales NO es JSON: error."""
    try:
        datos = json.loads(ruta.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as e:
        return None, str(e)
    if not isinstance(datos, dict):
        return None, "la raíz no es un objeto JSON"
    return datos, None


def _reemplazar(ruta, contenido):
    """Escritura atómica (archivo temporal + reemplazo). Puede haber claves adentro: conserva los permisos del original
    (uno nuevo queda solo para el usuario) y nunca es legible por otros, ni un instante."""
    destino = ruta.resolve()                    # un enlace (dotfiles) sigue siendo enlace
    destino.parent.mkdir(parents=True, exist_ok=True)
    temporal = destino.with_name(destino.name + ".tmp-omnicad")
    try:
        temporal.unlink(missing_ok=True)        # el de una corrida cortada podría tener otros permisos
        temporal.touch(mode=0o600)
        temporal.write_bytes(contenido)
        if destino.is_file():
            shutil.copymode(destino, temporal)
        os.replace(temporal, destino)
    finally:
        temporal.unlink(missing_ok=True)


def _escribir_json(ruta, datos, como_original=""):
    """Conserva el salto de línea del original."""
    texto = json.dumps(datos, indent=2, ensure_ascii=False) + "\n"
    _reemplazar(ruta, (texto.replace("\n", "\r\n") if "\r\n" in como_original else texto).encode("utf-8"))


def _respaldar(ruta):
    """Copia `ruta` a `ruta.bak` (o `.bak-AAAAMMDD-HHMMSS[-n]` si ya hay uno). Devuelve la copia, o '' si no hay archivo."""
    if not ruta.is_file():
        return ""
    destino = ruta.with_name(ruta.name + ".bak")
    n = 0
    while destino.exists():
        sello = time.strftime("%Y%m%d-%H%M%S")
        destino = ruta.with_name(f"{ruta.name}.bak-{sello}" + (f"-{n}" if n else ""))
        n += 1
    shutil.copy2(ruta, destino)
    return str(destino)


def _guardar_fusion(ruta, modificar):
    """Lee `ruta` (o parte de cero), aplica `modificar(datos)`, respalda y escribe. Devuelve la ruta del respaldo."""
    original = ""
    datos = {}
    if ruta.is_file():
        original = ruta.read_bytes().decode("utf-8-sig")       # `read_text` cambiaría los saltos de línea
        datos, error = _leer_json(ruta)
        if datos is None:
            raise _Falla(f"{ruta} no es JSON válido ({error}): no se toca.")
    modificar(datos)
    respaldo = _respaldar(ruta)
    _escribir_json(ruta, datos, original)
    return respaldo


# ---------------------------------------------------------------- skill
def _origen_skill(ns):
    if ns.skill_origen:
        candidatos = [Path(ns.skill_origen)]
    elif getattr(sys, "frozen", False):         # app instalada: la skill viaja adentro (instalador/omnicad.spec)
        candidatos = [Path(sys._MEIPASS) / "skill_omnicad"]
    else:
        candidatos = [Path(__file__).resolve().parents[3] / ".claude" / "skills" / NOMBRE]
    for c in candidatos:
        if (c / "SKILL.md").is_file():
            return c
    raise util.UsoError(f"No encuentro la skill (SKILL.md) en {candidatos[0]}.",
                        ["Con una instalación no editable pasá --skill-origen <carpeta con SKILL.md>.",
                         "En el repo está en .claude/skills/omnicad/."])


def _origen_hermana(ns, origen, nombre):
    """Cada skill hermana viaja junto a `omnicad`: carpeta hermana de `--skill-origen`, `skill_omnicad_…` en la app
    instalada o `.claude/skills/omnicad-…` del repo. Con `--skill-origen` sin hermana no se copia (None)."""
    if ns.skill_origen:
        c = origen.parent / nombre
        return c if (c / "SKILL.md").is_file() else None
    if getattr(sys, "frozen", False):
        c = Path(sys._MEIPASS) / f"skill_{nombre.replace('-', '_')}"
    else:
        c = Path(__file__).resolve().parents[3] / ".claude" / "skills" / nombre
    if not (c / "SKILL.md").is_file():
        raise util.UsoError(f"No encuentro la skill {nombre} (SKILL.md) en {c}.",
                            [f"En el repo está en .claude/skills/{nombre}/."])
    return c


def _acciones_skill(ns, cliente, origen, carpeta):
    """Copia `omnicad` y sus hermanas en la carpeta de skills del cliente."""
    acciones = [_accion_skill(cliente, origen, carpeta / NOMBRE)]
    for nombre in HERMANAS:
        hermana = _origen_hermana(ns, origen, nombre)
        if hermana:
            acciones.append(_accion_skill(cliente, hermana, carpeta / nombre))
    return acciones


def _archivos(carpeta):
    return sorted(p.relative_to(carpeta) for p in carpeta.rglob("*")
                  if p.is_file() and "__pycache__" not in p.parts and ".bak" not in p.name)


def _accion_skill(cliente, origen, destino, tipo="skill", mensaje=""):
    archivos = _archivos(origen)
    distintos = [r for r in archivos
                 if not (destino / r).is_file() or (destino / r).read_bytes() != (origen / r).read_bytes()]
    detalle = f"copia {len(archivos)} archivo(s) desde {origen}"
    if not distintos:
        que = "la skill" if tipo == "skill" else "el complemento"
        return Accion(cliente, tipo, "unchanged", str(destino), f"{que} ya está copiado y es idéntico")

    def aplicar():
        respaldos = []
        for r in distintos:
            if (destino / r).is_file():
                respaldos.append(_respaldar(destino / r))     # SKILL.md.bak: no se carga como skill
            (destino / r).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(origen / r, destino / r)
        if any((destino / r).read_bytes() != (origen / r).read_bytes() for r in archivos):
            raise _Falla(f"la copia a {destino} no quedó idéntica.")
        return ", ".join(respaldos)

    return Accion(cliente, tipo, "pending", str(destino), detalle, aplicar=aplicar, message=mensaje)


# ---------------------------------------------------------------- complemento de Fusion 360
COMPLEMENTO = "OmniCADPuente"
# Instalaciones de Fusion: solo lectura. El complemento va SIEMPRE a la carpeta del usuario.
_PROHIBIDAS = [Path("D:/Autodesk")]


def _origen_complemento():
    origen = Path(__file__).resolve().parents[1] / "integraciones" / "fusion" / COMPLEMENTO
    if not (origen / f"{COMPLEMENTO}.py").is_file():
        raise util.UsoError(f"No encuentro el complemento de Fusion en {origen}.",
                            ["Reinstalá OmniCAD (pip install -e .) desde el repo."])
    return origen


def carpeta_addins(inicio=None):
    """Carpeta AddIns de Fusion del usuario, o None si el sistema no tiene Fusion (Linux)."""
    if sys.platform == "darwin":
        base = Path(inicio) if inicio else Path.home()
        return base / "Library" / "Application Support" / "Autodesk" / "Autodesk Fusion 360" / "API" / "AddIns"
    if os.name == "nt":
        appdata = Path(inicio) / "AppData" / "Roaming" if inicio else Path(os.environ.get("APPDATA") or
                                                                            Path.home() / "AppData" / "Roaming")
        return appdata / "Autodesk" / "Autodesk Fusion 360" / "API" / "AddIns"
    return None


def _prohibida(destino):
    destino = Path(destino).resolve()
    return any(destino == p.resolve() or p.resolve() in destino.parents for p in _PROHIBIDAS)


def _accion_fusion(inicio, explicito):
    addins = carpeta_addins(inicio)
    if addins is None:
        return None, "Fusion 360 no existe para este sistema: no se instala el complemento."
    destino = addins / COMPLEMENTO
    if _prohibida(destino):
        return Accion("fusion", "addin", "error", str(destino), "no se instala ahí",
                      message="Esa carpeta es de la instalación de Fusion (solo lectura)."), None
    if not addins.parent.is_dir() and not explicito:
        return None, "Fusion 360 no está instalado para este usuario: no se instala el complemento (--cliente fusion lo fuerza)."
    return _accion_skill("fusion", _origen_complemento(), destino, "addin",
                         "Después: reiniciá Fusion o, en Utilidades › Complementos (Mayús+S), ejecutá OmniCADPuente."), None


# ---------------------------------------------------------------- Claude Code
def _entrada_claude():
    programa, args = _comando_mcp()
    return {"type": "stdio", "command": programa, "args": args, "env": {}}


def _accion_claude_mcp(ns, inicio):
    cfg = inicio / ".claude.json"
    py, args = _comando_mcp()
    existente = None
    if cfg.is_file():
        datos, error = _leer_json(cfg)
        if datos is None:
            return Accion("claude-code", "mcp", "error", str(cfg), "no se puede leer la configuración",
                          message=f"{cfg} no es JSON válido ({error}): no se toca.")
        servidores = datos.get("mcpServers", {})
        if not isinstance(servidores, dict):
            return Accion("claude-code", "mcp", "error", str(cfg), "no se puede fusionar",
                          message='"mcpServers" no es un objeto JSON: no se toca.')
        existente = servidores.get(NOMBRE)
    if isinstance(existente, dict) and _norm(existente.get("command", "")) == py and existente.get("args") == args:
        return Accion("claude-code", "mcp", "unchanged", str(cfg), f'"{NOMBRE}" ya está registrado con este Python')
    reemplaza = existente is not None
    claude = None if (ns.inicio or ns.sin_cli) else _buscar("claude")
    if claude:
        comando = [claude, "mcp", "add", "--scope", "user", NOMBRE, "--", py, *args]
        detalle = (f"{'reemplaza la entrada existente y ' if reemplaza else ''}registra el MCP para todos tus proyectos "
                   f"(alcance user); la CLI edita ese archivo y se respalda antes")

        def aplicar():
            respaldo = _respaldar(cfg)
            if reemplaza:
                _correr([claude, "mcp", "remove", "--scope", "user", NOMBRE])
            _correr(comando)
            datos2, error2 = _leer_json(cfg)
            nuevo = (datos2 or {}).get("mcpServers", {}).get(NOMBRE)
            if not isinstance(nuevo, dict) or _norm(nuevo.get("command", "")) != py:
                raise _Falla(f"`claude mcp add` terminó bien pero {NOMBRE} no aparece en {cfg}"
                             + (f" ({error2})" if error2 else "") + ".")
            return respaldo

        return Accion("claude-code", "mcp", "pending", str(cfg), detalle, command=comando, aplicar=aplicar)
    entrada = _entrada_claude()

    def aplicar():
        def poner(datos):
            datos.setdefault("mcpServers", {})[NOMBRE] = entrada
        return _guardar_fusion(cfg, poner)

    motivo = "con --inicio" if ns.inicio else ("por --sin-cli" if ns.sin_cli else "no hay ejecutable `claude`")
    return Accion("claude-code", "mcp", "pending", str(cfg),
                  f"edita el archivo a mano ({motivo}), con copia .bak; cerrá Claude Code antes: lo reescribe seguido",
                  merge={"mcpServers": {NOMBRE: entrada}}, aplicar=aplicar)


def _correr(comando):
    try:
        r = _ejecutar(comando, capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.SubprocessError) as e:
        raise _Falla(f"no se pudo correr {' '.join(map(str, comando[:3]))}: {e}") from None
    if r.returncode != 0:
        salida = (r.stderr or r.stdout or "").strip().splitlines()
        raise _Falla(f"`{' '.join(map(str, comando[1:4]))}` salió con código {r.returncode}"
                     + (f": {salida[-1]}" if salida else "") + ".")


# ---------------------------------------------------------------- OpenCode
def _entrada_opencode():
    programa, args = _comando_mcp()
    return {"type": "local", "command": [programa, *args], "enabled": True, "timeout": TIMEOUT_OPENCODE_MS}


def _accion_opencode_mcp(inicio):
    base = inicio / ".config" / "opencode"
    ruta = next((base / n for n in ("opencode.jsonc", "opencode.json") if (base / n).is_file()), base / "opencode.json")
    deseado = _entrada_opencode()
    snippet = {"mcp": {NOMBRE: deseado}}
    datos = {}
    if ruta.is_file():
        datos, error = _leer_json(ruta)
        if datos is None:
            texto = ruta.read_text(encoding="utf-8-sig", errors="replace")
            ya = f' Ya aparece la palabra "{NOMBRE}": revisá que no esté duplicado.' if f'"{NOMBRE}"' in texto else ""
            return Accion("opencode", "mcp", "manual", str(ruta),
                          "no se reescribe: tiene comentarios o comas finales (JSONC) y se perderían",
                          merge=snippet, message=f"Sumá a mano la entrada dentro de la clave \"mcp\" ({error}).{ya}")
        if not isinstance(datos.get("mcp", {}), dict):
            return Accion("opencode", "mcp", "error", str(ruta), "no se puede fusionar",
                          message='"mcp" no es un objeto JSON: no se toca.')
    existente = datos.get("mcp", {}).get(NOMBRE)
    if isinstance(existente, dict) and [_norm(c) for c in existente.get("command", [])] == deseado["command"] \
            and existente.get("type") == "local":
        return Accion("opencode", "mcp", "unchanged", str(ruta), f'"{NOMBRE}" ya está registrado con este Python')

    def aplicar():
        def poner(d):
            d.setdefault("$schema", ESQUEMA_OPENCODE)
            previa = d.setdefault("mcp", {}).get(NOMBRE)
            # Si ya había una entrada con otro comando se conserva lo demás (p. ej. enabled, environment).
            d["mcp"][NOMBRE] = {**deseado, **{k: v for k, v in previa.items() if k not in ("type", "command")}} \
                if isinstance(previa, dict) else deseado
        return _guardar_fusion(ruta, poner)

    verbo = "fusiona" if ruta.is_file() else "crea"
    extra = " (reemplaza el comando de la entrada existente)" if existente is not None else ""
    return Accion("opencode", "mcp", "pending", str(ruta),
                  f"{verbo} la clave mcp.{NOMBRE}" + (", con copia .bak" if ruta.is_file() else "") + extra,
                  merge=snippet, aplicar=aplicar)


# ---------------------------------------------------------------- Cline CLI
def _ruta_cline_mcp(ns, inicio):
    """Archivo de servidores MCP de Cline CLI. La variable CLINE_MCP_SETTINGS_PATH (documentada por Cline) lo
    reemplaza, salvo con --inicio: las pruebas nunca tocan la configuración real."""
    propia = "" if ns.inicio else os.environ.get("CLINE_MCP_SETTINGS_PATH", "").strip()
    if propia:
        return Path(propia).expanduser()
    return inicio / ".cline" / "data" / "settings" / "cline_mcp_settings.json"


def _cline_instalado(ns, inicio):
    return (inicio / ".cline").is_dir() or _ruta_cline_mcp(ns, inicio).parent.is_dir()


def _entrada_cline():
    """La forma que escribe la propia CLI de Cline (`cline mcp add`): el comando va dentro de `transport`."""
    programa, args = _comando_mcp()
    transporte = {"type": "stdio", "command": programa}
    if args:
        transporte["args"] = args
    return {"transport": transporte}


def _transporte_cline(entrada):
    """El dict que lleva `command` y `args`: `transport` (CLI) o la propia entrada (forma plana de la documentación)."""
    if not isinstance(entrada, dict):
        return {}
    return entrada["transport"] if isinstance(entrada.get("transport"), dict) else entrada


def _accion_cline_mcp(ns, inicio):
    ruta = _ruta_cline_mcp(ns, inicio)
    deseada = _entrada_cline()
    snippet = {"mcpServers": {NOMBRE: deseada}}
    datos = {}
    if ruta.is_file():
        datos, error = _leer_json(ruta)
        if datos is None:
            return Accion("cline", "mcp", "error", str(ruta), "no se puede leer la configuración",
                          message=f"{ruta} no es JSON válido ({error}): no se toca.")
        if not isinstance(datos.get("mcpServers", {}), dict):
            return Accion("cline", "mcp", "error", str(ruta), "no se puede fusionar",
                          message='"mcpServers" no es un objeto JSON: no se toca.')
    existente = datos.get("mcpServers", {}).get(NOMBRE)
    quiere = deseada["transport"]
    actual = _transporte_cline(existente)
    if actual.get("type", "stdio") == "stdio" and _norm(actual.get("command", "")) == quiere["command"] \
            and list(actual.get("args", [])) == quiere.get("args", []):
        return Accion("cline", "mcp", "unchanged", str(ruta), f'"{NOMBRE}" ya está registrado con este Python')

    def aplicar():
        def poner(d):
            previa = d.setdefault("mcpServers", {}).get(NOMBRE)
            nueva = {"transport": dict(quiere)}
            if isinstance(previa, dict):
                # Se conserva lo que puso el usuario (disabled, autoApprove, oauth, env…); se reemplaza el comando.
                viejo = _transporte_cline(previa)
                if isinstance(viejo.get("env"), dict) and viejo["env"]:
                    nueva["transport"]["env"] = viejo["env"]
                resto = {k: v for k, v in previa.items() if k not in ("transport", "command", "args", "type", "env")}
                nueva = {**resto, **nueva}
            d["mcpServers"][NOMBRE] = nueva
        return _guardar_fusion(ruta, poner)

    verbo = "fusiona" if ruta.is_file() else "crea"
    extra = " (reemplaza el comando de la entrada existente)" if existente is not None else ""
    return Accion("cline", "mcp", "pending", str(ruta),
                  f"{verbo} la clave mcpServers.{NOMBRE}" + (", con copia .bak" if ruta.is_file() else "") + extra,
                  merge=snippet, aplicar=aplicar)


# ---------------------------------------------------------------- Codex
def _carpeta_codex(ns, inicio):
    """~/.codex, o CODEX_HOME si está (salvo con --inicio: las pruebas nunca tocan la configuración real)."""
    propia = "" if ns.inicio else os.environ.get("CODEX_HOME", "").strip()
    return Path(propia).expanduser() if propia else inicio / ".codex"


def _bloque_codex():
    """La tabla TOML del servidor. Una cadena o lista de cadenas en JSON también es TOML válido."""
    programa, args = _comando_mcp()
    return (f"[mcp_servers.{NOMBRE}]\n"
            f"command = {json.dumps(programa, ensure_ascii=False)}\n"
            f"args = {json.dumps(args, ensure_ascii=False)}\n"
            "startup_timeout_sec = 30\n"
            f"tool_timeout_sec = {TIMEOUT_OPENCODE_MS // 1000}\n")


def _accion_codex_mcp(ns, inicio):
    """La biblioteca estándar lee TOML pero no lo escribe: solo se SUMA la tabla al final (lo del usuario queda byte
    a byte) y si eso no da un TOML válido, o ya hay otra entrada `omnicad`, se muestra el texto para copiar."""
    ruta = _carpeta_codex(ns, inicio) / "config.toml"
    programa, args = _comando_mcp()
    bloque = _bloque_codex()

    def frenar(estado, mensaje):
        return Accion("codex", "mcp", estado, str(ruta), "no se toca", merge=bloque, message=mensaje)

    original, datos = b"", {}
    if ruta.is_file():
        try:
            original = ruta.read_bytes()
            datos = tomllib.loads(original.decode("utf-8-sig"))
        except (OSError, ValueError) as e:
            return frenar("error", f"{ruta} no es TOML válido ({e}).")
    servidores = datos.get("mcp_servers", {})
    if not isinstance(servidores, dict):
        return frenar("error", '"mcp_servers" no es una tabla TOML.')
    existente = servidores.get(NOMBRE)
    if isinstance(existente, dict) and _norm(existente.get("command", "")) == programa \
            and existente.get("args", []) == args:
        return Accion("codex", "mcp", "unchanged", str(ruta), f'"{NOMBRE}" ya está registrado con este Python')
    if existente is not None:
        return frenar("manual", f'Ya hay un "{NOMBRE}" distinto: cambiá a mano command y args por los de arriba.')
    salto = b"\r\n" if b"\r\n" in original else b"\n"
    separador = b"" if not original else salto if original.endswith(b"\n") else salto * 2
    nuevo = original + separador + bloque.encode("utf-8").replace(b"\n", salto)
    try:
        tomllib.loads(nuevo.decode("utf-8-sig"))
    except ValueError as e:
        return frenar("manual", f"No se puede sumar al final sin reescribir el archivo ({e}): agregala a mano.")

    def aplicar():
        respaldo = _respaldar(ruta)
        _reemplazar(ruta, nuevo)
        return respaldo

    return Accion("codex", "mcp", "pending", str(ruta),
                  f"suma la tabla mcp_servers.{NOMBRE} al final" + (", con copia .bak" if original else ""),
                  merge=bloque, aplicar=aplicar)


# ---------------------------------------------------------------- plan y aplicación
def _planear(ns):
    inicio = Path(ns.inicio) if ns.inicio else Path.home()
    origen = _origen_skill(ns)
    acciones, avisos = [], []
    if ns.cliente in ("claude-code", "todos"):
        acciones.append(_accion_claude_mcp(ns, inicio))
        acciones += _acciones_skill(ns, "claude-code", origen, inicio / ".claude" / "skills")
    if ns.cliente in ("opencode", "todos"):
        acciones.append(_accion_opencode_mcp(inicio))
    if ns.cliente == "cline" or (ns.cliente == "todos" and _cline_instalado(ns, inicio)):
        acciones.append(_accion_cline_mcp(ns, inicio))
        acciones += _acciones_skill(ns, "cline", origen, inicio / ".cline" / "skills")
    elif ns.cliente == "todos":
        avisos.append("Cline CLI no está instalado para este usuario (no existe ~/.cline): no se configura "
                      "(--cliente cline lo fuerza).")
    if ns.cliente == "codex" or (ns.cliente == "todos" and _carpeta_codex(ns, inicio).is_dir()):
        acciones.append(_accion_codex_mcp(ns, inicio))
        acciones += _acciones_skill(ns, "codex", origen, inicio / ".agents" / "skills")
    elif ns.cliente == "todos":
        avisos.append("Codex no está instalado para este usuario (no existe ~/.codex): no se configura "
                      "(--cliente codex lo fuerza).")
    if ns.cliente in ("fusion", "todos"):
        accion, aviso = _accion_fusion(ns.inicio, ns.cliente == "fusion")
        acciones += [accion] if accion else []
        avisos += [aviso] if aviso else []
    if ns.cliente == "opencode":
        acciones += _acciones_skill(ns, "opencode", origen, inicio / ".config" / "opencode" / "skills")
    elif ns.cliente == "todos":
        # OpenCode también lee ~/.claude/skills: una segunda copia en su carpeta daría «duplicate skill name».
        avisos.append("OpenCode usa la skill de ~/.claude/skills (la lee también): no se copia dos veces.")
    try:
        importlib.metadata.distribution("omnicad")
    except importlib.metadata.PackageNotFoundError:
        if not getattr(sys, "frozen", False):       # la app instalada trae el paquete adentro (ENSAYO-INST)
            avisos.append("omnicad no está instalado en este Python (pip install -e .): el MCP registrado solo arranca "
                          "si Python encuentra el paquete.")
    return acciones, avisos


def _aplicar(acciones):
    for a in acciones:
        if a.status != "pending":
            continue
        try:
            a.backup = a.aplicar() or ""
            a.status = "done"
        except _Falla as e:
            a.status, a.message = "error", str(e)
        except OSError as e:
            a.status, a.message = "error", f"{type(e).__name__}: {e}"


_ROTULO = {"pending": "HARÍA", "done": "HECHO", "unchanged": "YA ESTÁ", "manual": "A MANO", "error": "ERROR"}
_CLIENTE = {"claude-code": "Claude Code", "opencode": "OpenCode", "cline": "Cline CLI", "codex": "Codex",
            "fusion": "Fusion 360"}


def _mostrar(acciones, avisos, aplicado):
    util.decir("omnicad setup: " + ("resultado." if aplicado else
                                    "PLAN, no se escribió nada. Para aplicarlo agregá --aplicar."))
    actual = None
    for a in acciones:
        if a.client != actual:
            actual = a.client
            util.decir(f"\n{_CLIENTE[actual]}")
        rotulo = _ROTULO[a.status] if not (aplicado and a.status == "pending") else "PENDIENTE"
        util.decir(f"  {a.kind:<5} {rotulo:<8} {a.file}")
        util.decir(f"        {a.detail}")
        if a.command:
            util.decir(f"        comando: {' '.join(map(str, a.command))}")
        if a.merge and (a.status in ("pending", "manual", "done") or isinstance(a.merge, str)):
            util.decir("        contenido: " + ("\n" + a.merge if isinstance(a.merge, str) else util.a_json(a.merge)))
        if a.backup:
            util.decir(f"        respaldo: {a.backup}")
        if a.message:
            util.decir(f"        {a.message}")
    for aviso in avisos:
        util.decir(f"\naviso: {aviso}")


def setup(ns):
    if ns.inicio and not Path(ns.inicio).is_dir():
        raise util.UsoError(f"--inicio tiene que ser una carpeta que exista: {ns.inicio}")
    acciones, avisos = _planear(ns)
    if ns.aplicar:
        _aplicar(acciones)
    malas = {"error", "manual"} if ns.aplicar else {"error"}
    fallo = any(a.status in malas for a in acciones)
    if ns.json:
        print(util.a_json({"ok": not fallo, "result": {"applied": bool(ns.aplicar), "actions": [a.a_dict() for a in acciones]},
                           "avisos": avisos}))
    else:
        _mostrar(acciones, avisos, ns.aplicar)
    return 1 if fallo else 0


EPILOGO = """\
dónde escribe (carpeta del usuario; --inicio la reemplaza):
  Claude Code  MCP    claude mcp add --scope user  (queda en ~/.claude.json)
               skill  ~/.claude/skills/omnicad/, omnicad-plugins/ y omnicad-lazy/
  OpenCode     MCP    ~/.config/opencode/opencode.jsonc (o opencode.json), clave "mcp"
               skill  ~/.config/opencode/skills/omnicad/ (solo con --cliente opencode; con «todos» usa la de
                      ~/.claude/skills, que OpenCode también lee)
  Cline CLI    MCP    ~/.cline/data/settings/cline_mcp_settings.json, clave "mcpServers" (CLINE_MCP_SETTINGS_PATH la
                      reemplaza; con --inicio se ignora)
               skill  ~/.cline/skills/omnicad/ (con «todos» solo si existe ~/.cline; --cliente cline lo fuerza)
  Codex        MCP    ~/.codex/config.toml (o $CODEX_HOME; con --inicio se ignora), tabla [mcp_servers.omnicad];
                      solo suma al final: una entrada distinta se cambia a mano
               skill  ~/.agents/skills/omnicad/ (con «todos» solo si existe ~/.codex; --cliente codex lo fuerza)
fuentes: code.claude.com/docs/en/mcp y /skills; opencode.ai/docs/mcp-servers, /skills y /config;
docs.cline.bot/mcp/mcp-overview y /customization/skills; learn.chatgpt.com/docs/build-skills y /docs/extend/mcp.
La carpeta de OpenCode en Windows se confirmó con
`opencode debug paths` (la documentación solo dice ~/.config/opencode/). La entrada de Cline usa la forma que escribe
su propia CLI (`transport`); `cline config mcp --json` la lista.
no confirmado: que se respeten CLAUDE_CONFIG_DIR ni XDG_CONFIG_HOME (se usa siempre ~/.claude.json y ~/.config), ni
CLINE_DATA_DIR (solo se respeta CLINE_MCP_SETTINGS_PATH).
Un opencode.jsonc con comentarios no se reescribe (se perderían): el comando muestra qué sumar a mano.
  Fusion 360   complemento  %APPDATA%/Autodesk/Autodesk Fusion 360/API/AddIns/OmniCADPuente/ (macOS: ~/Library/
               Application Support/...); con «todos» solo si Fusion está instalado. Nunca en D:/Autodesk.
"""


def registrar(sub, comun):
    p = sub.add_parser("setup", parents=[comun], epilog=EPILOGO,
                       help="conecta OmniCAD a Claude Code, OpenCode, Cline CLI y Codex (MCP + skill) y a Fusion 360 "
                            "(complemento); sin --aplicar solo muestra el plan",
                       description="Registra el servidor MCP de OmniCAD y copia la skill `omnicad` en Claude Code, "
                                   "OpenCode, Cline CLI y/o Codex. SIN --aplicar solo muestra qué haría y no escribe nada. Con --aplicar "
                                   "respalda (.bak) cada archivo de configuración que modifica, fusiona la configuración sin "
                                   "borrar otros servidores y es idempotente. El MCP se registra con el Python que "
                                   "corre este comando (ruta absoluta).")
    p.add_argument("--cliente", "-c", choices=["claude-code", "opencode", "cline", "codex", "fusion", "todos"], default="todos",
                   help="a quién conectar (defecto todos; con todos, Cline, Codex y Fusion solo si están instalados)")
    p.add_argument("--aplicar", action="store_true", help="escribir de verdad (sin esto solo muestra el plan)")
    p.add_argument("--inicio", metavar="DIR", help="usar esta carpeta en lugar de la del usuario (para pruebas); "
                   "implica editar ~/.claude.json a mano en vez de correr `claude`")
    p.add_argument("--sin-cli", action="store_true",
                   help="no usar el ejecutable `claude`: editar ~/.claude.json a mano (con copia .bak)")
    p.add_argument("--skill-origen", metavar="DIR",
                   help="carpeta de la skill `omnicad` a copiar (por defecto .claude/skills/omnicad del repo); "
                        "omnicad-plugins y omnicad-lazy se copian si están al lado")
    p.set_defaults(func=setup)
