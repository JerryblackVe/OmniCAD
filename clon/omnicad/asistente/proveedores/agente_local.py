"""Modo suscripción (IA-6): lanza el Claude Code, Codex u OpenCode que la persona ya instaló y logueó.

El agente externo se conecta a la ventana abierta con `omnicad-mcp --modo vivo` (puente en vivo: el servidor MCP lee
`puente.json`, así que ningún token pasa por la línea de comandos ni por los archivos temporales). A OpenCode ≥ 2.3,
que espera solo 2 s al servidor y sigue sin herramientas, se le da uno ya prendido por HTTP (`servidor_http`, B-2405).
Este módulo traduce
la salida JSON de cada CLI a los mismos eventos que el modo API (texto, herramienta, imagen, uso, error). Sin Qt.
OmniCAD nunca ve, pide ni guarda las credenciales de la suscripción: el login lo hace cada CLI con su propio flujo.

Seguridad en Windows: los CLI de npm son `.cmd` y pasan por cmd.exe, que interpreta `&|<>^%`. Por eso el pedido de la
persona va SIEMPRE por la entrada estándar, nunca en los argumentos; en los argumentos solo hay flags fijos, nombres
de herramientas, rutas temporales y modelos/sesiones validados con `SEGURO`.

Adjuntos (IA-9): sus rutas van en el texto del pedido (así la IA puede usar insert_svg / insert_dxf). Las imágenes y
los PDF van además por el mecanismo de cada CLI: Claude Code los recibe como bloques en `--input-format stream-json`;
OpenCode, con `-f`; Codex, solo las imágenes, con `--image` (los PDF no: se avisa en el chat). Se copian a la carpeta
temporal del pedido con nombre propio (`adjunto_1.png`…): ninguna ruta de la persona llega a la línea de comandos.
"""
import base64
import binascii
import functools
import glob
import json
import logging
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import tomllib
from collections import deque

from omnicad import api
from omnicad.api import protocolo_puente
from omnicad.cli.cmd_setup import ARGS_MCP, _comando_mcp

from .. import precios
from ..bucle import SIN_RESPUESTA
from ..mensajes import (
    AVISO_SOLO_OPENCODE,
    CERRADO,
    DETALLE,
    MODELO_NO_VA,
    SIN_CUPO,
    SIN_MEMORIA,
    SOLO_OPENCODE,
    ajeno,
    en_criollo,
    limpio,
    motivo_cli,
    pedir_sesion,
)
from .. import herramientas  # el módulo y no la clase: herramientas → api → config → acá (ciclo)
from .anthropic import _bloque
from .base import ErrorProveedor

registro = logging.getLogger("omnicad.asistente")

# tipo → (nombre visible, ejecutable por defecto, prefijo de las herramientas MCP en su salida)
AGENTES = {
    "claude_code": ("Claude Code", "claude", "mcp__omnicad__"),
    "codex": ("Codex", "codex", ""),
    "opencode": ("OpenCode", "opencode", "omnicad_"),
}
SEGURO = re.compile(r"^[\w.:/@+-]*$")      # modelos, variantes e ids de sesión: nada que cmd.exe interprete
GRATIS_DE_OPENCODE = re.compile(r"^opencode/(.+-free|big-pickle)$")  # P-655: los rechaza OpenCode (mensajes.SOLO_OPENCODE)


def _mcp(documento=None):
    """Orden del servidor MCP: la ventana abierta o un documento. La de `omnicad setup`: la app instalada no tiene
    `python -m` (B-1085)."""
    programa, args = _comando_mcp() if getattr(sys, "frozen", False) else (sys.executable, ARGS_MCP)
    return [programa, *args, *(["--modo", "vivo"] if documento is None else
                               ["--doc", documento, "--guardar-cambios"])]
ESPERA_HERRAMIENTA = 300   # s: la persona puede tardar en apretar Aplicar en la tarjeta de plan
AVISO_CALLADO = 60         # s sin señales de la IA: se avisa que sigue sin contestar (P-655)
TOPE_CALLADO = 300         # s sin ninguna respuesta desde que se mandó: se corta con el motivo
ESPERA_SERVIDOR = 60       # s: lo más que se espera a que escuche el omnicad-mcp por HTTP
NO_LOGUEADO = re.compile(r"log ?in|logged|authenticat|unauthori[sz]ed|\b401\b|api key|credential", re.I)
CLAUDE_MINIMO = (2, 1, 259)      # --permission-prompts (https://code.claude.com/docs/en/headless)
if os.name == "nt":
    # sin ventana de consola (OmniCAD es una app de ventanas) y en su propio grupo, para matar el árbol entero
    LANZAR = {"creationflags": subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP}
else:
    LANZAR = {"start_new_session": True}


# Dónde dejan los CLI sus instaladores (npm, pnpm, bun, volta, scoop, winget, el propio de cada uno…), por si no están
# en el PATH: una app abierta desde el menú no ve lo que agrega la terminal (nvm, ~/.local/bin…). `*` = glob.
CARPETAS_WINDOWS = (
    "%APPDATA%/npm", "%LOCALAPPDATA%/pnpm", "%LOCALAPPDATA%/Volta/bin", "%LOCALAPPDATA%/Yarn/bin",
    "%LOCALAPPDATA%/Microsoft/WinGet/Links", "%LOCALAPPDATA%/Microsoft/WindowsApps",
    "%LOCALAPPDATA%/Programs/OpenAI/Codex/bin", "%LOCALAPPDATA%/OpenAI/Codex/bin", "%LOCALAPPDATA%/OpenAI/Codex/bin/*",
    "%LOCALAPPDATA%/Programs/*", "%LOCALAPPDATA%/Programs/*/bin",
    "%USERPROFILE%/.local/bin", "%USERPROFILE%/.claude/local", "%USERPROFILE%/.opencode/bin",
    "%USERPROFILE%/.bun/bin", "%USERPROFILE%/.cargo/bin", "%USERPROFILE%/scoop/shims", "%ProgramData%/chocolatey/bin",
    "%NVM_SYMLINK%", "%ProgramFiles%/nodejs",
    "%USERPROFILE%/.vscode/extensions/openai.chatgpt-*/bin/windows-*",       # Codex que trae la extensión de VS Code
)
CARPETAS_LINUX = (
    "~/.local/bin", "~/.claude/local", "~/.opencode/bin", "~/.npm-global/bin", "~/.bun/bin", "~/.cargo/bin",
    "~/.volta/bin", "~/.yarn/bin", "~/.local/share/pnpm", "~/.nvm/versions/node/*/bin",
    "~/.local/share/fnm/node-versions/*/installation/bin", "/usr/local/bin", "/usr/bin", "/snap/bin",
    "/home/linuxbrew/.linuxbrew/bin", "/opt/homebrew/bin", "~/.vscode/extensions/openai.chatgpt-*/bin/linux-*",
)


def path_de_windows():
    """Las carpetas del PATH guardado en Windows (usuario y equipo): lo que vería «where codex» en una terminal nueva,
    aunque OmniCAD se haya abierto antes de instalar el CLI («where» desde OmniCAD miraría su PATH viejo)."""
    try:
        import winreg
    except ImportError:
        return []
    salida = []
    for raiz, clave in ((winreg.HKEY_CURRENT_USER, "Environment"),
                        (winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment")):
        try:
            with winreg.OpenKey(raiz, clave) as llave:
                salida += os.path.expandvars(winreg.QueryValueEx(llave, "Path")[0]).split(";")
        except OSError:
            pass
    return [c for c in salida if c]


def carpetas_tipicas():
    """Las carpetas de CARPETAS_* que existen en esta PC (de un glob, la versión más nueva primero)."""
    salida = []
    for patron in CARPETAS_WINDOWS if os.name == "nt" else CARPETAS_LINUX:
        if patron.startswith("%"):
            variable, _, resto = patron[1:].partition("%")
            if not os.environ.get(variable):
                continue
            patron = os.environ[variable] + resto
        patron = os.path.expanduser(patron)
        if "*" in patron:   # v22 va antes que v9: se ordena por los números, no por letras
            salida += sorted(glob.glob(patron), reverse=True,
                             key=lambda c: [int(n) for n in re.findall(r"\d+", c)])
        else:
            salida.append(patron)
    if os.name == "nt":
        salida += path_de_windows()
    return [os.path.normpath(c) for c in salida if os.path.isdir(c)]   # en Windows, todo con «\\» (lo pide cmd.exe)


def ejecutable(tipo, ruta="", store=True):
    """Ruta completa del CLI; None si no está. La escrita en Preferencias manda; vacía, se busca sola: PATH, carpetas
    típicas y (Codex en Windows, con `store`) la app de la Microsoft Store."""
    ruta = (ruta or "").strip().strip('"')      # «Copiar como ruta» de Windows la pega entre comillas
    if ruta:
        return shutil.which(ruta)
    comando = AGENTES[tipo][1]
    encontrado = shutil.which(comando)
    if encontrado is None:
        carpetas = carpetas_tipicas()
        encontrado = shutil.which(comando, path=os.pathsep.join(carpetas)) if carpetas else None
    if encontrado is None and store and tipo == "codex" and os.name == "nt":
        encontrado = codex_de_la_store()
    return encontrado


def entorno_cli(exe):
    """Entorno para lanzar `exe`: los CLI de npm son guiones que buscan «node». Si su carpeta no está en el PATH va
    primera (nvm: ahí está su node); las típicas van al final."""
    path, carpeta = os.environ.get("PATH", ""), os.path.dirname(exe)
    partes = [*([] if carpeta in path.split(os.pathsep) else [carpeta]), path, *carpetas_tipicas()]
    return {**os.environ, "PATH": os.pathsep.join(p for p in partes if p)}


def correr_corto(argv, espera):
    """`subprocess.run` de un comando corto de un CLI que, si no responde en `espera` s, mata el árbol entero: con un
    `.cmd` de npm, `run` mata solo a cmd.exe y se queda esperando a node para siempre."""
    with subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          env=entorno_cli(argv[0]), **LANZAR) as proceso:
        try:
            salida, errores = proceso.communicate(timeout=espera)
        except BaseException:
            matar(proceso)
            raise
    return subprocess.CompletedProcess(argv, proceso.returncode, salida, errores)


@functools.cache
def _ayuda_buena(ruta):
    """La ayuda de `opencode run`; lanza si no la dio (así `functools.cache` no guarda la falla: B-2618)."""
    for intento in (1, 2):
        try:
            r = correr_corto([ruta, "run", "--help"], 60)
        except (OSError, subprocess.SubprocessError) as e:
            motivo = limpio(f"{type(e).__name__}: {e}")[:200]
        else:
            texto = (r.stdout + r.stderr).decode("utf-8", "replace")
            if r.returncode == 0 and texto.strip():
                return texto
            motivo = motivo_cli(r.returncode, r.stderr.decode("utf-8", "replace"), texto)
        registro.warning("opencode run --help, intento %d: %s", intento, motivo)
    raise RuntimeError(motivo)


def opencode_ayuda(ruta):
    """Lo que dice `opencode run --help` (se pregunta hasta que conteste, una vez por ruta); "" si no contesta."""
    try:
        return _ayuda_buena(ruta)
    except RuntimeError:
        return ""


opencode_ayuda.cache_clear = _ayuda_buena.cache_clear


def opencode_standalone(ruta):
    """True si `opencode run` acepta `--standalone` (OpenCode ≥ 2.3, B-1048): sin esa opción `run` se conecta al
    servicio de fondo (`opencode serve --service`), que no lee OPENCODE_CONFIG_CONTENT y no conoce el agente
    «omnicad». Las versiones viejas no tienen la opción y la rechazan."""
    return "--standalone" in opencode_ayuda(ruta)


_CADENA = r'"(?:\\.|[^"\\])*"'


def _jsonc(ruta):
    """Un opencode.json(c) como dict: con comentarios y comas de más. {} si no está o no se puede leer."""
    try:
        with open(ruta, encoding="utf-8-sig") as f:
            texto = f.read(2_000_000)
    except (OSError, ValueError):       # ValueError: no está en UTF-8
        return {}
    texto = re.sub(rf"({_CADENA})|//[^\n]*|/\*.*?\*/", lambda m: m[1] or " ", texto, flags=re.S)
    texto = re.sub(rf"({_CADENA})|,(?=\s*[}}\]])", lambda m: m[1] or "", texto)
    try:
        datos = json.loads(texto)
    except ValueError:
        registro.warning("no pude leer una configuración de OpenCode: sus servidores MCP quedan prendidos")
        return {}
    return datos if isinstance(datos, dict) else {}


def _configs_de_opencode(cwd):
    """Los archivos de configuración que OpenCode lee para `cwd`: la global, OPENCODE_CONFIG[_DIR] y las de las carpetas
    de arriba (con la temporal dentro de la de usuario, ~/.opencode entra por ahí)."""
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    carpetas = [os.path.join(base, "opencode"), os.environ.get("OPENCODE_CONFIG_DIR") or ""]
    arriba = os.path.abspath(cwd)
    while True:
        carpetas += [arriba, os.path.join(arriba, ".opencode")]
        if os.path.dirname(arriba) == arriba:
            break
        arriba = os.path.dirname(arriba)
    carpetas.append(os.path.join(os.path.expanduser("~"), ".opencode"))
    rutas = [os.path.join(c, n) for c in carpetas if c for n in ("opencode.json", "opencode.jsonc")]
    rutas.append(os.path.join(carpetas[0], "config.json"))      # el nombre viejo: solo en la global
    return dict.fromkeys(rutas + [p for p in [os.environ.get("OPENCODE_CONFIG")] if p])


def mcp_ajenos(cwd):
    """{nombre: "local" o "remote"} de los servidores MCP que la persona tiene en su OpenCode (B-2618). Se leen solo
    nombres y tipo: ni claves, encabezados ni direcciones. No ve los que agregan un plugin o una config remota."""
    salida = {}
    for ruta in _configs_de_opencode(cwd):
        mcp = _jsonc(ruta).get("mcp")
        if not isinstance(mcp, dict):
            continue
        servidores = mcp.get("servers")
        if isinstance(servidores, dict) and "type" not in servidores:      # formato de OpenCode 2: mcp.servers
            mcp = {**{k: v for k, v in mcp.items() if k not in ("servers", "timeout")}, **servidores}
        for nombre, valor in mcp.items():
            if isinstance(valor, dict) and ("type" in valor or "enabled" in valor or "disabled" in valor):
                if valor.get("type") in ("local", "remote") or nombre not in salida:
                    salida[nombre] = "remote" if valor.get("type") == "remote" else "local"
    return salida


def mcp_apagados(cwd):
    """Para la config en línea: cada MCP de la persona, entero y apagado. Va entero porque OpenCode 2 reemplaza el
    servidor (y descarta un `enabled` suelto); del mismo tipo porque 1.x los mezcla. No toca sus archivos."""
    falsos = {"local": {"command": ["omnicad-apagado"]}, "remote": {"url": "http://127.0.0.1:9/"}}
    return {nombre: {"type": tipo, **falsos[tipo], "enabled": False} for nombre, tipo in mcp_ajenos(cwd).items()}


def mcp_de_codex():
    """Nombres de los servidores MCP del config.toml de Codex (solo los que pueden ir en `-c` sin comillas)."""
    casa = os.environ.get("CODEX_HOME") or os.path.join(os.path.expanduser("~"), ".codex")
    try:
        with open(os.path.join(casa, "config.toml"), "rb") as f:
            servidores = tomllib.load(f).get("mcp_servers")
    except (OSError, ValueError):
        return []
    return [n for n in servidores if re.fullmatch(r"[A-Za-z0-9_-]+", n)] if isinstance(servidores, dict) else []


def carpeta_de_trabajo():
    """La carpeta fija donde corre el CLI (B-1051)."""
    return os.path.join(tempfile.gettempdir(), "omnicad_agente")


def estado_sesion(tipo, ruta):
    """(problema o None, se paga por pedido) antes de mandar (P-678). Solo frena lo que el programa dice seguro: si no
    contesta o no entiende la pregunta, se sigue y habla el pedido."""
    def preguntar(*args):
        try:
            r = correr_corto([ruta, *args], 30)
        except (OSError, subprocess.SubprocessError):
            return None, ""
        return r.returncode, (r.stdout + b"\n" + r.stderr).decode("utf-8", "replace")

    nombre, comando, _ = AGENTES[tipo]
    if tipo == "claude_code":         # https://code.claude.com/docs/en/cli-reference (auth status: 0 o 1)
        codigo, texto = preguntar("--version")
        version = re.match(r"\s*(\d+)\.(\d+)\.(\d+)", texto) if codigo == 0 else None
        if version and tuple(map(int, version.groups())) < CLAUDE_MINIMO:
            return f"{nombre} es una versión vieja ({version.group(0).strip()}). Actualizalo y probá de nuevo.", True
        codigo, texto = preguntar("auth", "status")
        try:
            datos = json.JSONDecoder().raw_decode(texto, max(texto.find("{"), 0))[0]
        except ValueError:
            datos = {}
        datos = datos if isinstance(datos, dict) else {}
        if codigo == 1 and datos.get("loggedIn") is False:
            return pedir_sesion(nombre, comando), True
        return None, datos.get("authMethod") not in ("claude.ai", "oauth_token")
    if tipo == "codex":               # https://learn.chatgpt.com/docs/developer-commands (login status)
        codigo, texto = preguntar("login", "status")
        if codigo not in (None, 0) and "not logged in" in texto.lower():
            return pedir_sesion(nombre, comando), False
        return None, "api key" in texto.lower() or bool(os.environ.get("CODEX_API_KEY"))
    return None, False                # OpenCode anda sin cuenta (modelos gratis) e informa el costo él


@functools.cache
def codex_de_la_store():
    """Codex de la app de la Microsoft Store: queda fuera del PATH, en la carpeta del paquete (su versión cambia con
    cada actualización, así que se pregunta a Windows). Una sola vez por sesión: PowerShell tarda ~1 s."""
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command",
                            "(Get-AppxPackage -Name OpenAI.Codex).InstallLocation"],
                           capture_output=True, stdin=subprocess.DEVNULL, timeout=15, **LANZAR)
    except (OSError, subprocess.SubprocessError):
        return None
    for carpeta in r.stdout.decode("utf-8", "replace").splitlines():
        ruta = os.path.join(carpeta.strip(), "app", "resources", "codex.exe")
        if carpeta.strip() and os.path.isfile(ruta):
            return ruta
    return None


def matar(proceso):
    """Corta el proceso y TODOS sus hijos (cmd.exe → node → omnicad-mcp): sin huérfanos."""
    if proceso.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(proceso.pid)], capture_output=True, **LANZAR)
    else:
        import signal
        try:
            os.killpg(proceso.pid, signal.SIGKILL)
        except OSError:
            pass


_servidor = None                  # (clave, proceso, config) del omnicad-mcp por HTTP ya prendido
_candado = threading.Lock()


def apagar_servidor():
    """Cierra el omnicad-mcp por HTTP, si hay uno. Al cerrar o caerse la app se apaga solo (--atado)."""
    global _servidor
    with _candado:
        if _servidor is not None:
            _apagar(_servidor[1])
            _servidor = None


def _apagar(proceso):
    try:
        proceso.stdin.close()
        proceso.wait(5)
    except (OSError, subprocess.TimeoutExpired):
        matar(proceso)
        proceso.wait()
    proceso.stdout.close()      # ya terminó: el hilo que lo vaciaba llegó al final


def servidor_http(orden, entorno, cwd, cancelado=None):
    """Config MCP «remote» de un omnicad-mcp ya escuchando en 127.0.0.1 con `orden`; el mismo mientras no cambien
    `orden`, `entorno` ni el catálogo de la app (un plugin instalado o actualizado no está en el servidor viejo)
    (B-2405). None si no arranca: el pedido sigue por stdio, sin error a la vista.
    El token (uno por arranque) viaja por su entrada estándar: ni argumentos, ni archivo, ni registro."""
    global _servidor
    clave = (tuple(orden), tuple(sorted(entorno.items())), json.dumps(api.catalogo(), sort_keys=True, default=str))
    with _candado:
        if _servidor is not None:
            if _servidor[0] == clave and _servidor[1].poll() is None:
                return _servidor[2]
            _apagar(_servidor[1])
            _servidor = None
        token = secrets.token_urlsafe(32)
        try:
            proceso = subprocess.Popen([*orden, "--http", "--atado"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                       stderr=subprocess.DEVNULL, cwd=cwd, env={**os.environ, **entorno}, **LANZAR)
        except OSError:
            return None
        lineas = []

        def leer():                      # la primera línea es el puerto; lo demás se vacía para que no se trabe
            for linea in proceso.stdout:
                lineas[:1] = lineas[:1] or [linea]

        lector = threading.Thread(target=leer, daemon=True)
        lector.start()
        try:
            proceso.stdin.write((token + "\n").encode("ascii"))
            proceso.stdin.flush()
            limite = time.monotonic() + ESPERA_SERVIDOR
            while not lineas and lector.is_alive() and time.monotonic() < limite:
                if cancelado is not None and cancelado():
                    break
                time.sleep(0.05)
            puerto = int(lineas[0])
        except (OSError, ValueError, IndexError):
            registro.warning("el servidor MCP de OmniCAD no arrancó por HTTP: va por stdio")
            _apagar(proceso)
            return None
        config = {"type": "remote", "url": f"http://127.0.0.1:{puerto}/mcp",
                  "headers": {"Authorization": f"Bearer {token}"}, "oauth": False}
        _servidor = (clave, proceso, config)
        return config


def servidor_caido():
    """True si el omnicad-mcp por HTTP que se le dio a OpenCode ya no está corriendo."""
    return _servidor is not None and _servidor[1].poll() is not None


def _respuesta(contenido, es_error):
    """Resultado de una herramienta MCP (texto con el JSON de `api.llamar` e imágenes) → (respuesta, imágenes)."""
    bloques = [{"type": "text", "text": contenido}] if isinstance(contenido, str) else (contenido or [])
    textos, imagenes = [], []
    for b in bloques:
        if not isinstance(b, dict):
            continue
        if b.get("type") == "text":
            textos.append(b.get("text") or "")
        elif b.get("type") == "image":
            datos = (b.get("source") or {}).get("data") or b.get("data")   # Claude: source.data; MCP crudo: data
            try:
                imagenes.append(api.Imagen(base64.b64decode(datos), 0, 0))
            except (TypeError, ValueError, binascii.Error):
                pass
    texto = "\n".join(textos)
    try:
        respuesta = json.loads(texto)
    except ValueError:
        respuesta = None
    if not isinstance(respuesta, dict) or "ok" not in respuesta:
        respuesta = {"ok": not es_error, "result": texto}
    return respuesta, imagenes


class AgenteLocal:
    """Un CLI instalado. `sesion` es el id de su conversación: el panel lo guarda para seguir el chat."""

    tope_usd = 0.0     # gasto máximo del pedido (B-2537); 0 = sin tope
    de_pago = True     # lo dice estado_sesion antes de lanzar
    prueba = False     # «Probar conexión»: el mismo pedido, sin las herramientas de OmniCAD
    tope_callado = TOPE_CALLADO
    ultimo = 0.0       # última señal de la IA (monotonic); el panel la mueve con cada herramienta y la frena en la tarjeta
    documento = None   # sin ventana (assistant_ask): el .omnicad sobre el que trabaja, en vez de la app abierta

    def __init__(self, tipo, ruta="", modelo="", variante=""):
        if tipo not in AGENTES:
            raise ErrorProveedor(f"Agente desconocido: {tipo!r}. Opciones: {', '.join(AGENTES)}.")
        nombre, comando, _prefijo = AGENTES[tipo]
        self.tipo, self.nombre = tipo, nombre
        self.ruta = ejecutable(tipo, ruta)
        if self.ruta is None:
            donde = (f"en «{ruta}»" if (ruta or "").strip() else
                     f"en el PATH ni en las carpetas habituales (comando «{comando}»)")
            raise ErrorProveedor(f"{nombre} no está instalado o no se encuentra {donde}. Instalalo y logueate, o "
                                 "poné la ruta del ejecutable en Preferencias › Asistente IA.")
        for valor in (modelo, variante):
            if not SEGURO.match(valor or ""):
                raise ErrorProveedor(f"Valor inválido para {nombre}: {valor!r} (solo letras, números y . : / @ + -).")
        self.modelo, self.variante = modelo or "", variante or ""
        self.sesion = None
        self.proceso = None     # el CLI del pedido en curso (el panel lo mata al cancelar o cerrar la app)
        self.carpeta_puente = None   # la del puente.json que preparó el panel (None = la de siempre)

    def probar(self, espera=90):
        """Un pedido de verdad, mínimo (Preferencias › Probar conexión): (anduvo, lo que contestó o el error). P-655:
        encontrar el programa no dice nada de si el modelo elegido atiende."""
        self.prueba, self.tope_callado, limite = True, espera, time.monotonic() + espera + 30
        dicho = {"texto": "", "error": ""}

        def al_evento(tipo, datos):
            if tipo in dicho and not (tipo == "error" and dicho["error"]):
                dicho[tipo] += datos

        r = self.correr("Respondé solo OK.", "Respondé solo OK.", "explicar", al_evento,
                        lambda: time.monotonic() > limite)
        if r["motivo"] == "cancelado":
            return False, f"{self.nombre} no terminó de contestar en {espera + 30} s."
        if r["motivo"] == "fin" and dicho["texto"].strip():
            return True, dicho["texto"].strip()
        return False, dicho["error"] or SIN_RESPUESTA

    # ------------------------------------------------------------ cómo se lanza cada CLI
    def argumentos(self, modo, carpeta, sistema, archivos=(), cancelado=None):
        """Línea de comandos (lista, sin shell) y variables de entorno extra. `sistema` ya está en `carpeta`;
        `archivos`: (ruta, tipo del bloque) de los adjuntos copiados ahí."""
        # El servidor MCP expone SOLO las del CLI (--tools): los tres CLI ven la misma lista, sin listas por CLI ni el
        # tope de 8191 caracteres de cmd.exe; los cambios igual los frena la tarjeta Aplicar del panel.
        # Sin ventana no hay filtro del puente: sin --meta-tools, la lista del modo es todo lo que puede tocar.
        base = _mcp(self.documento)
        mcp = base + ["--tools", ",".join(herramientas.Herramientas(modo=modo).para_cli())]
        mcp += ["--meta-tools"] if self.documento is None else []
        # Explícita en la config del MCP: Codex no le pasa el entorno, y sin esto omnicad-mcp podría ir al puente.json
        # de OTRA OmniCAD abierta (pasó el 2026-10-25 en la prueba real de Codex).
        entorno = {protocolo_puente.VARIABLE_CARPETA: str(self.carpeta_puente or protocolo_puente.carpeta_info())}
        if self.sesion is not None and not SEGURO.match(self.sesion):
            self.sesion = None
        if self.tipo == "claude_code":
            ruta_mcp = os.path.join(carpeta, "mcp.json")
            with open(ruta_mcp, "w", encoding="utf-8") as f:
                json.dump({"mcpServers": {} if self.prueba else {"omnicad": {"command": mcp[0], "args": mcp[1:], "env": entorno}}}, f)
            argv = [self.ruta, "-p", "--output-format", "stream-json", "--verbose", "--mcp-config", ruta_mcp,
                    "--strict-mcp-config", "--tools", "", "--allowedTools", "mcp__omnicad",
                    "--permission-prompts", "none", "--append-system-prompt-file", sistema]
            argv += ["--model", self.modelo] if self.modelo else []
            argv += ["--effort", self.variante] if self.variante else []
            if self.tope_usd > 0 and self.de_pago:     # con clave de API, el propio Claude Code corta
                argv += ["--max-budget-usd", f"{self.tope_usd:g}"]
            argv += ["--resume", self.sesion] if self.sesion else []
            argv += ["--input-format", "stream-json"] if archivos else []   # los adjuntos van como bloques por stdin
            return argv, {"MCP_TOOL_TIMEOUT": str(ESPERA_HERRAMIENTA * 1000)}
        if self.tipo == "opencode":
            with open(sistema, encoding="utf-8") as f:
                prompt = f.read()
            standalone = opencode_standalone(self.ruta)
            # B-2405: OpenCode 2 no espera al servidor por stdio; 1.x sí y queda como estaba
            servidor = (servidor_http(mcp, entorno, os.path.dirname(carpeta), cancelado)
                        if standalone and not self.prueba else None)
            servidor = servidor or {"type": "local", "command": mcp, "environment": entorno}
            # B-2618: los MCP de la persona no se arrancan (uno que se cae o pide permiso cortaba el pedido)
            ajenos = mcp_apagados(carpeta_de_trabajo())
            config = {"mcp": {**ajenos, "omnicad": {**servidor, "enabled": True, "timeout": ESPERA_HERRAMIENTA * 1000}},
                      # «*» primero: en OpenCode gana la última regla que coincide
                      "agent": {"omnicad": {"mode": "primary", "prompt": prompt,
                                            "permission": {"*": "deny", "omnicad_*": "allow"},
                                            # solo las de OmniCAD en el contexto: los MCP del usuario no gastan tokens
                                            "tools": {"*": False, "omnicad_*": True}}}}
            if self.prueba:      # ni el «omnicad» de la config de la persona: su catálogo sumaba 245 mil tokens (P-655)
                config = {**({"mcp": ajenos} if ajenos else {}),
                          "agent": {"omnicad": {"mode": "primary", "prompt": prompt, "permission": {"*": "deny"}}}}
            ayuda = opencode_ayuda(self.ruta)

            def admite(opcion):      # B-2546: si la ayuda no nombra una opción (OpenCode 2), no se manda
                return "--format" not in ayuda or opcion in ayuda

            modelo = self.modelo
            if modelo and self.variante and "#variant" in ayuda:      # OpenCode 2: el esfuerzo va en el modelo
                modelo += f"#{self.variante}"

            argv = [self.ruta, "run", "--format", "json", "--agent", "omnicad"]
            argv += ["--title", "OmniCAD"] if admite("--title") else []
            argv += ["--standalone"] if standalone else []                        # B-1048: la config en línea
            argv += ["-m", modelo] if modelo and admite("--model") else []
            argv += ["--variant", self.variante] if self.variante and admite("--variant") else []
            argv += ["-s", self.sesion] if self.sesion and admite("--session") else []
            argv += [x for ruta, _tipo in archivos for x in ("-f", ruta)] if admite("--file") else []
            # config en línea (encima de la del usuario, sin tocar su archivo global)
            return argv, {"OPENCODE_CONFIG_CONTENT": json.dumps(config, ensure_ascii=False)}
        # `exec resume` no acepta --sandbox: el sandbox va por -c y las opciones después del subcomando
        argv = [self.ruta, "exec", *(["resume"] if self.sesion else []), "--json", "--skip-git-repo-check",
                "-c", 'sandbox_mode="read-only"', "-c", 'approval_policy="never"',
                "-c", f"model_instructions_file={json.dumps(sistema)}",
                "-c", f"mcp_servers.omnicad.command={json.dumps(mcp[0])}",
                "-c", f"mcp_servers.omnicad.args={json.dumps(mcp[1:])}",
                "-c", "mcp_servers.omnicad.env={" + ", ".join(f"{k} = {json.dumps(v)}" for k, v in entorno.items()) + "}",
                "-c", f"mcp_servers.omnicad.tool_timeout_sec={ESPERA_HERRAMIENTA}",
                # sin esto Codex pide aprobar cada herramienta y con approval_policy=never la rechaza: el que aprueba
                # es la tarjeta Aplicar del panel (filtro del puente)
                "-c", 'mcp_servers.omnicad.default_tools_approval_mode="approve"',
                "-c", "mcp_servers.omnicad.required=true"]
        for servidor in mcp_de_codex():                        # B-2618: los MCP de la persona no se arrancan
            argv += ["-c", f"mcp_servers.{servidor}.enabled=false"] if servidor != "omnicad" else []
        argv += ["-c", "mcp_servers.omnicad.enabled=false"] if self.prueba else []    # tampoco el de su config
        argv += ["-m", self.modelo] if self.modelo else []
        argv += ["-c", f'model_reasoning_effort="{self.variante}"'] if self.variante else []   # SEGURO ya lo validó
        imagenes = [ruta for ruta, tipo in archivos if tipo == "imagen"]
        # en un solo argumento: «-i a b -» se tragaría el «-» de la entrada estándar como otra imagen
        argv += ["--image=" + ",".join(imagenes)] if imagenes else []
        argv += [self.sesion] if self.sesion else []
        return argv + ["-"], {}

    # ------------------------------------------------------------ de su salida JSON a los eventos del panel
    def traducir(self, evento, estado, emitir):
        """Un objeto JSON de la salida del CLI → eventos. `estado`: pedidos de herramientas pendientes y texto de los errores."""
        prefijo = AGENTES[self.tipo][2]

        def herramienta(nombre, args, contenido, es_error):
            respuesta, imagenes = _respuesta(contenido, es_error)
            nombre = nombre.removeprefix(prefijo)
            if nombre == "call_tool" and isinstance(args, dict):     # el panel muestra la herramienta de verdad
                nombre, args = str(args.get("name") or "?"), args.get("args")
            emitir("herramienta", {"nombre": nombre, "args": args or {}, "respuesta": respuesta})
            for imagen in imagenes:
                emitir("imagen", imagen)

        def error(texto):
            estado["error"] += texto + " "
            emitir("error", texto)

        tipo = evento.get("type")
        if self.tipo == "claude_code":
            self.sesion = evento.get("session_id") or self.sesion
            if tipo == "system" and evento.get("subtype") == "init":
                caidos = [s for s in evento.get("mcp_servers") or [] if s.get("name") == "omnicad"
                          and s.get("status") != "connected"]
                if caidos:
                    error(f"Claude Code no pudo conectarse con OmniCAD (MCP: {caidos[0].get('status')}).")
            elif tipo == "assistant":
                for b in (evento.get("message") or {}).get("content") or []:
                    if b.get("type") == "text" and b.get("text"):
                        emitir("texto", b["text"])
                    elif b.get("type") == "tool_use":
                        estado["pendientes"][b.get("id")] = (b.get("name") or "", b.get("input"))
            elif tipo == "user":
                for b in (evento.get("message") or {}).get("content") or []:
                    if isinstance(b, dict) and b.get("type") == "tool_result":
                        nombre, args = estado["pendientes"].pop(b.get("tool_use_id"), ("?", {}))
                        herramienta(nombre, args, b.get("content"), bool(b.get("is_error")))
            elif tipo == "result":
                u = evento.get("usage") or {}
                emitir("uso", {"entrada": sum(u.get(k) or 0 for k in ("input_tokens", "cache_creation_input_tokens",
                                                                         "cache_read_input_tokens")),
                               "salida": u.get("output_tokens") or 0, "costo_usd": None,
                               "cache": u.get("cache_read_input_tokens") or 0})
                if evento.get("subtype") == "error_max_budget_usd":
                    estado["tope"] = True
                elif evento.get("is_error") or evento.get("subtype") != "success":
                    error(ajeno(self.nombre, evento.get("result") or evento.get("subtype")))
        elif self.tipo == "opencode":
            self.sesion = evento.get("sessionID") or self.sesion
            parte = evento.get("part") or {}
            if tipo == "text" and parte.get("text"):
                emitir("texto", parte["text"])
            elif tipo == "tool_use":
                st = parte.get("state") or {}
                if st.get("status") in ("completed", "error"):
                    texto = st.get("output") if st.get("status") == "completed" else st.get("error")
                    imagenes = [{"type": "image", "data": a["url"].split(",", 1)[1]} for a in st.get("attachments") or []
                                if str(a.get("url", "")).startswith("data:image/")]
                    herramienta(parte.get("tool") or "?", st.get("input"),
                                [{"type": "text", "text": texto or ""}, *imagenes], st.get("status") == "error")
            elif tipo == "step_finish":
                t = parte.get("tokens") or {}
                cache = t.get("cache") or {}
                entrada = (t.get("input") or 0) + (cache.get("read") or 0) + (cache.get("write") or 0)
                salida = (t.get("output") or 0) + (t.get("reasoning") or 0)
                costo, estimado = parte.get("cost"), {}
                if costo is None and self.tope_usd > 0:     # B-2537: no informa el costo: cuenta de precaución
                    costo, estimado = precios.de_precaucion(entrada, salida), {"estimado": True}
                emitir("uso", {"entrada": entrada, "salida": salida, "costo_usd": costo,
                               "cache": cache.get("read") or 0, **estimado})
            elif tipo == "error":
                e = evento.get("error") or {}
                error(ajeno(self.nombre, (e.get("data") or {}).get("message") or e.get("message") or e.get("name") or e))
        else:
            item = evento.get("item") or {}
            if tipo == "thread.started":
                self.sesion = evento.get("thread_id") or self.sesion
            elif tipo == "item.completed" and item.get("type") == "agent_message" and item.get("text"):
                emitir("texto", item["text"])
            elif tipo == "item.completed" and item.get("type") == "mcp_tool_call":
                fallo = item.get("error") or {}
                herramienta(item.get("tool") or "?", item.get("arguments"),
                            (item.get("result") or {}).get("content") or fallo.get("message") or "",
                            item.get("status") == "failed" or bool(fallo))
            elif tipo == "turn.completed":
                u = evento.get("usage") or {}
                emitir("uso", {"entrada": u.get("input_tokens") or 0, "salida": u.get("output_tokens") or 0,
                               "costo_usd": None, "cache": u.get("cached_input_tokens") or 0})
            elif tipo in ("turn.failed", "error"):
                error(ajeno(self.nombre, (evento.get("error") or {}).get("message") or evento.get("message") or evento))

    def _anotar(self, que):
        """Una falla del pedido, al registro (B-2618): sin el pedido, claves ni datos de la persona."""
        registro.warning("%s, modelo %s: %s", self.nombre, self.modelo or "de fábrica", que)

    # ------------------------------------------------------------ un pedido
    def correr(self, texto, sistema, modo, al_evento=None, cancelado=None, adjuntos=()):
        """Lanza el CLI con el pedido por stdin y emite sus eventos. Devuelve {"motivo", "uso"} como `bucle.correr`.
        `adjuntos`: los bloques imagen y documento de los adjuntos (`asistente/adjuntos.py`).

        `cancelado()` se consulta cada 0,1 s: si da True, se mata el árbol de procesos y el motivo es «cancelado».
        Los archivos temporales (config MCP y prompt de sistema) se borran al terminar, pase lo que pase.
        """
        # «cache»: la parte de la entrada que el modelo relee de su caché (cuesta ~10 %; IA-11)
        resultado = {"motivo": "fin", "uso": {"entrada": 0, "salida": 0, "cache": 0, "costo_usd": None}}
        estado = {"pendientes": {}, "error": "", "errores": set(), "ayuda_cupo": False, "dijo": False, "tope": False}
        if self.tipo == "opencode" and GRATIS_DE_OPENCODE.match(self.modelo):
            raise ErrorProveedor(AVISO_SOLO_OPENCODE)
        problema, self.de_pago = estado_sesion(self.tipo, self.ruta)
        if problema:
            raise ErrorProveedor(problema)
        if self.tipo == "codex" and self.de_pago and self.tope_usd > 0:     # B-2537: nunca a ciegas
            raise ErrorProveedor("Codex con clave de API no avisa cuánto gasta y no puedo cortar en el tope. Entrá "
                                 "con tu cuenta de ChatGPT o poné el tope en 0 en Preferencias › Asistente IA.")
        cortado, mudo = threading.Event(), threading.Event()

        def emitir(tipo, datos):
            if tipo == "error":
                if datos in estado["errores"]:   # Codex manda el mismo error en «error» y en «turn.failed»
                    return
                estado["errores"].add(datos)
            if tipo in ("texto", "herramienta", "imagen", "error"):
                estado["dijo"], self.ultimo = True, time.monotonic()
            if tipo == "uso":
                for k in ("entrada", "salida", "cache"):
                    resultado["uso"][k] += datos.get(k) or 0
                if datos.get("costo_usd") is not None:
                    resultado["uso"]["costo_usd"] = (resultado["uso"]["costo_usd"] or 0) + datos["costo_usd"]
            if al_evento is not None:
                al_evento(tipo, datos)
            if tipo == "error" and SOLO_OPENCODE.search(datos) and not estado["ayuda_cupo"]:
                estado["ayuda_cupo"] = True
                emitir("aviso", AVISO_SOLO_OPENCODE)
            elif tipo == "error" and SIN_CUPO.search(datos) and not estado["ayuda_cupo"]:
                estado["ayuda_cupo"] = True
                emitir("aviso", "El modelo está saturado o sin cupo: elegí otro en «Modelo», arriba, o esperá unos "
                                "minutos.")
            elif tipo == "error" and MODELO_NO_VA.search(datos) and not estado["ayuda_cupo"]:     # B-1052
                estado["ayuda_cupo"] = True
                emitir("aviso", "Ese modelo no anda con tu cuenta: elegí otro en «Modelo», arriba.")
            elif tipo == "error" and SIN_MEMORIA.search(datos) and not estado["ayuda_cupo"]:      # B-1053
                estado["ayuda_cupo"] = True
                emitir("aviso", "A la PC le falta memoria: cerrá programas o sesiones que no uses y probá de nuevo.")

        # B-1051: OpenCode y Claude Code atan cada chat a su carpeta de trabajo; si cambia en cada pedido, el segundo
        # mensaje no encuentra el chat («Location not found»). La de trabajo es fija; los archivos del pedido, aparte.
        fija = carpeta_de_trabajo()
        os.makedirs(fija, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="pedido_", dir=fija, ignore_cleanup_errors=True) as carpeta:
            ruta_sistema = os.path.join(carpeta, "sistema.md")
            with open(ruta_sistema, "w", encoding="utf-8") as f:
                f.write(sistema)
            archivos = []
            for i, b in enumerate(adjuntos, 1):
                ruta = os.path.join(carpeta, f"adjunto_{i}." + ("pdf" if b["tipo"] == "documento" else "png"))
                with open(ruta, "wb") as f:
                    f.write(b["pdf"] if b["tipo"] == "documento" else b["png"])
                archivos.append((ruta, b["tipo"]))
            if self.tipo == "codex" and any(t == "documento" for _r, t in archivos):
                emitir("aviso", "Codex no recibe PDF adjuntos: le llega solo la ruta del archivo, no su contenido.")
            if self.tipo == "claude_code" and adjuntos:
                texto = json.dumps({"type": "user", "message": {"role": "user", "content": [
                    {"type": "text", "text": texto}, *map(_bloque, adjuntos)]}}) + "\n"
            argv, extra = self.argumentos(modo, carpeta, ruta_sistema, archivos, cancelado)
            try:
                # cwd en una carpeta propia: el agente no lee ni toca archivos de donde se abrió OmniCAD
                self.proceso = proceso = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                           cwd=fija, env={**entorno_cli(self.ruta), **extra}, **LANZAR)
            except OSError as e:
                falta = " A la PC le falta memoria: cerrá programas y probá de nuevo." if SIN_MEMORIA.search(str(e)) else ""
                self._anotar(f"no se pudo lanzar: {limpio(f'{type(e).__name__}: {e}')[:200]}")
                raise ErrorProveedor(f"No se pudo lanzar {self.nombre} ({self.ruta}).{falta}{DETALLE}{e}") from None
            errores = deque(maxlen=40)
            lector = threading.Thread(target=lambda: errores.extend(
                l.decode("utf-8", "replace").rstrip() for l in proceso.stderr), daemon=True)
            lector.start()

            self.ultimo = inicio = time.monotonic()

            def vigilar():
                avisado = None          # el silencio que ya se avisó
                while proceso.poll() is None:
                    if cancelado is not None and cancelado():
                        cortado.set()
                        matar(proceso)
                        return
                    ultimo = self.ultimo
                    callado = time.monotonic() - ultimo
                    if ultimo == inicio and callado > self.tope_callado:     # nunca contestó
                        mudo.set()
                        matar(proceso)
                        return
                    if callado > AVISO_CALLADO and avisado != ultimo:
                        avisado = ultimo
                        emitir("aviso", f"{self.nombre} todavía no contesta. Podés esperar, o cancelar y elegir otro "
                                        "modelo.")
                    time.sleep(0.1)

            threading.Thread(target=vigilar, daemon=True).start()

            def escribir():   # en su hilo: si el CLI imprime mucho antes de leer stdin, nadie se traba
                try:
                    proceso.stdin.write(texto.encode("utf-8"))
                    proceso.stdin.close()
                except OSError:
                    pass   # el CLI terminó antes de leer (no instalado bien, sin login): lo dice stderr

            escritor = threading.Thread(target=escribir, daemon=True)
            escritor.start()
            try:
                for linea in proceso.stdout:
                    try:
                        evento = json.loads(linea)
                    except ValueError:
                        continue   # líneas de log sueltas
                    if isinstance(evento, dict):
                        self.traducir(evento, estado, emitir)
            except BaseException:
                matar(proceso)     # una salida rara que rompa traducir() no deja el CLI corriendo solo
                raise
            proceso.wait()
            escritor.join(5)
            lector.join(5)
            for tubo, libre in ((proceso.stdout, True), (proceso.stderr, not lector.is_alive())):
                if libre and hasattr(tubo, "close"):
                    tubo.close()
        if self.documento is not None:
            apagar_servidor()      # tiene el documento en memoria: no sirve para el pedido siguiente
        # un pedido que terminó solo no se deshace aunque el último paso haya pasado el tope
        if cancelado is not None and cancelado() and (cortado.is_set() or proceso.returncode != 0):
            resultado["motivo"] = "cancelado"
        elif estado["tope"]:
            resultado["motivo"] = "tope_gasto"
        elif mudo.is_set():
            detalle = " ".join(errores)[-500:]
            self._anotar(f"no contestó en {self.tope_callado} s; {motivo_cli(proceso.returncode, chr(10).join(errores))}")
            emitir("error", f"{self.nombre} no contestó en {self.tope_callado} s" +
                   ". Elegí otro modelo y probá de nuevo." + (DETALLE + detalle if detalle else ""))
            resultado["motivo"] = "error"
        elif estado["error"] or proceso.returncode != 0:
            if self.tipo == "opencode" and servidor_caido():      # B-2618: se cayó el MCP de OmniCAD
                self._anotar("el servidor MCP de OmniCAD se cerró durante el pedido")
                emitir("error", f"{self.nombre} perdió la conexión con OmniCAD. Probá de nuevo.{DETALLE}"
                                "el servidor MCP de OmniCAD se cerró durante el pedido")
            elif estado["error"]:
                self._anotar(f"error que mandó {self.nombre} (código {proceso.returncode}): {limpio(estado['error'])[:300]}")
            else:
                motivo = motivo_cli(proceso.returncode, chr(10).join(errores))
                self._anotar(f"{CERRADO}; {motivo}")
                detalle = " ".join(errores)[-500:]
                emitir("error", f"{self.nombre} {CERRADO}. Probá de nuevo o elegí otra IA."
                                f"{DETALLE}{CERRADO}, {motivo}. {detalle}")
            comando = AGENTES[self.tipo][1]
            sesion = pedir_sesion(self.nombre, comando)
            if (NO_LOGUEADO.search(" ".join(errores) + estado["error"])      # y no es otra cosa que ya se reconoce
                    and en_criollo(estado["error"], self.nombre, comando) in (None, sesion)):
                emitir("error", sesion)
            resultado["motivo"] = "error"
        elif not estado["dijo"]:                       # B-2536: que no quede mudo
            self._anotar(f"terminó sin decir nada; {motivo_cli(proceso.returncode, chr(10).join(errores))}")
            emitir("aviso", SIN_RESPUESTA)
        return resultado
