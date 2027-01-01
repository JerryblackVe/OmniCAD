"""Los errores de un proveedor o de un programa de IA, en castellano y con qué hacer (B-2540, B-2541). Sin Qt."""
import re

SIN_CUPO = re.compile(r"capacity|rate.?limit|usage.?limit|quota|too many requests|\b429\b|overloaded", re.I)
# Windows sin memoria: el CLI no arranca (CreateProcess) o node no puede reservar (B-1053, 5/12)
SIN_MEMORIA = re.compile(r"memory allocation|out of memory|not enough memory|no puede ejecutar el programa|"
                         r"memoria insuficiente|insufficient (system )?resources", re.I)
# p. ej. Codex: «The 'x' model is not supported when using Codex with a ChatGPT account»; Ollama: «model 'x' not found»
MODELO_NO_VA = re.compile(r"model.{0,60}(not supported|not found|does not exist)|model_?not_?found|unknown model|"
                          r"not_found_error.{0,40}model|invalid model|model unavailable|issue with the selected model", re.I)
# P-655: OpenCode atiende sus modelos gratis solo si el pedido sale de OpenCode tal como viene; con el agente de OmniCAD
# contesta esto aunque la persona no haya gastado nada
SOLO_OPENCODE = re.compile(r"free usage limit|free models work in opencode", re.I)
AVISO_SOLO_OPENCODE = ("OpenCode no deja usar este modelo gratis desde OmniCAD. Elegí otro en «Modelo», arriba. Si no hay "
                       "otro, conectá una cuenta: abrí una terminal, corré «opencode» y escribí /connect.")
# B-2490 (Gerardo: «nada debe salir en inglés»): lo que dijo otro programa va detrás de esto, y a la persona no se le muestra
DETALLE = " Detalle técnico: "
VIEJO = re.compile(r"unknown option|unrecognized (option|argument)|unexpected argument", re.I)
CERRADO = "se cerró sin contestar"     # B-2618: el programa terminó mal sin mandar ningún error
SIN_SESION = re.compile(r"not logged in|run /login|please log ?in|\b401\b|unauthori[sz]ed|authentication_error", re.I)
NADIE_ESCUCHA = re.compile(r"10061|connection refused|econnrefused|errno 111|actively refused", re.I)
CORTADA = re.compile(r"(connection|socket)( was)? (closed|reset|aborted)|econnreset|socket hang up|fetch failed|"
                     r"1005[34]\b|remote end closed", re.I)
SIN_RED = re.compile(r"getaddrinfo|name or service not known|name resolution|network is unreachable|1005[01]\b|"
                     r"11001|certificate_verify|enotfound", re.I)


# B-2618: lo que dice otro programa va al registro y al detalle sin claves ni datos de la persona
_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
_PRIVADO = (
    (re.compile(r"([A-Za-z]:[\\/]+Users[\\/]+|/home/|/Users/)[^\\/\n'\":]+"), r"\1…"),
    (re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+"), "«correo»"),
    (re.compile(r"\b(bearer|basic)\s+\S+|\b(sk|pk|ghp|gho|xox[a-z])[-_][\w-]{8,}|\bAIza[\w-]{20,}|\b[\w-]{32,}\b", re.I), "«oculto»"),
    (re.compile(r"((api[_-]?key|token|secret|password|authorization)[\"']?\s*[:=]\s*)[\"']?[^\s\"',}]+", re.I), r"\1«oculto»"),
    (re.compile(r"(https?://)[^\s/'\"]*@"), r"\1"),
)


def limpio(texto):
    """`texto` de otro programa sin colores, claves, correos ni la carpeta de usuario."""
    texto = _ANSI.sub("", str(texto))
    for patron, por in _PRIVADO:
        texto = patron.sub(por, texto)
    return texto.strip()


def motivo_cli(codigo, *salidas):
    """«código N: último renglón útil» de un programa que terminó mal. `salidas`: primero la que manda (stderr)."""
    for salida in salidas:
        renglones = [x for x in limpio(salida).splitlines() if x.strip() and not x.lstrip().startswith("at ")]
        if renglones:
            return f"código {codigo}: {renglones[-1].strip()[:200]}"
    return f"código {codigo}"


def detalle(texto):
    """El «Detalle técnico» de un error, limpio, para el que quiera verlo; "" si no trae."""
    _frase, marca, resto = texto.partition(DETALLE)
    return f"{DETALLE.strip()} {limpio(resto)[:400]}".replace("<", "‹") if marca else ""  # Qt no lo toma como HTML


def ajeno(nombre, detalle):
    """Un error con las palabras de otro programa: la frase para la persona y, aparte, lo que dijo."""
    return f"{nombre} no pudo contestar. Probá de nuevo o elegí otra IA.{DETALLE}{detalle}"


def para_mostrar(texto, nombre="", comando=""):
    """Lo que ve la persona: siempre en castellano, sin las palabras del otro programa."""
    return en_criollo(texto, nombre, comando) or texto.split(DETALLE)[0]


def pedir_sesion(nombre, comando):
    if comando == "opencode":
        return "Falta conectar una cuenta en OpenCode: abrí una terminal, corré «opencode» y escribí /connect."
    return f"¿{nombre} está logueado? Abrí una terminal, corré «{comando}» y entrá con tu cuenta."


def en_criollo(texto, nombre="", comando=""):
    """La frase en castellano para un error conocido; None si no se reconoce (se muestra como vino).
    `nombre` y `comando`: el programa de IA ("" = un servicio por clave o local)."""
    texto = texto.split(DETALLE)[-1]
    if SOLO_OPENCODE.search(texto):
        return AVISO_SOLO_OPENCODE
    if VIEJO.search(texto):
        return f"{nombre or 'El programa'} es una versión vieja. Actualizalo y probá de nuevo."
    if MODELO_NO_VA.search(texto):
        return "Ese modelo no anda en esta IA. Elegí otro en «Modelo», arriba."
    if SIN_CUPO.search(texto):
        return "La IA está saturada o sin cupo. Esperá un rato o elegí otro modelo."
    if SIN_MEMORIA.search(texto):
        return "A la PC le falta memoria: cerrá programas y probá de nuevo."
    if NADIE_ESCUCHA.search(texto):
        return "No me pude conectar. Si es Ollama o LM Studio, abrilo y probá de nuevo."
    if SIN_RED.search(texto):
        return "No hay conexión a internet (o la dirección está mal)."
    if CORTADA.search(texto) and CERRADO not in texto:     # ahí no se sabe que haya sido la conexión con la IA
        return "Se cortó la conexión con la IA. Mirá si llegó a hacer algo y probá de nuevo."
    if SIN_SESION.search(texto):
        return pedir_sesion(nombre, comando) if nombre else "La clave no sirve. Tocá «Cambiar» y pegala de nuevo."
    return None
