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
AVISO_SOLO_OPENCODE = "OpenCode no deja usar este modelo gratis desde OmniCAD. Elegí otro en «Modelo», arriba."
VIEJO = re.compile(r"unknown option|unrecognized (option|argument)|unexpected argument", re.I)
SIN_SESION = re.compile(r"not logged in|run /login|please log ?in|\b401\b|unauthori[sz]ed|authentication_error", re.I)
NADIE_ESCUCHA = re.compile(r"10061|connection refused|econnrefused|errno 111|actively refused", re.I)
CORTADA = re.compile(r"(connection|socket)( was)? (closed|reset|aborted)|econnreset|socket hang up|fetch failed|"
                     r"1005[34]\b|remote end closed", re.I)
SIN_RED = re.compile(r"getaddrinfo|name or service not known|name resolution|network is unreachable|1005[01]\b|"
                     r"11001|certificate_verify|enotfound", re.I)


def pedir_sesion(nombre, comando):
    return f"¿{nombre} está logueado? Abrí una terminal, corré «{comando}» y entrá con tu cuenta."


def en_criollo(texto, nombre="", comando=""):
    """La frase en castellano para un error conocido; None si no se reconoce (se muestra como vino).
    `nombre` y `comando`: el programa de IA ("" = un servicio por clave o local)."""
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
    if CORTADA.search(texto):
        return "Se cortó la conexión con la IA. Mirá si llegó a hacer algo y probá de nuevo."
    if SIN_SESION.search(texto):
        return pedir_sesion(nombre, comando) if nombre else "La clave no sirve. Tocá «Cambiar» y pegala de nuevo."
    return None
