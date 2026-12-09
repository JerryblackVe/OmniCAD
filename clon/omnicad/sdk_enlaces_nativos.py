"""P-280: referencias de salidas guardadas, sin rutas ni objetos del documento."""
import re


def id_valido(job):
    return isinstance(job, str) and re.fullmatch(r"[0-9a-f]{12}", job) is not None


def es_enlace(valor):
    """Reconoce también una referencia incompleta para dar su error específico."""
    return isinstance(valor, dict) and bool({"job", "output"} & valor.keys())


def validar(valor, puerto):
    """Una sola salida declarada, jamás una ruta ni una fuente de parámetros."""
    if puerto.get("source") == "parameters":
        raise ValueError("Este puerto pide parámetros del documento")
    if (not isinstance(valor, dict) or set(valor) != {"job", "output"}
            or not id_valido(valor["job"]) or not isinstance(valor["output"], str)
            or not re.fullmatch(r"[a-z][a-z0-9_]{0,31}", valor["output"])):
        raise ValueError("Enlace inválido: elegí trabajo y salida")
    return dict(valor)


def desde_cli(texto):
    """Convierte @job:ID:puerto al mismo objeto que recibe MCP."""
    partes = texto.split(":")
    if len(partes) != 3 or partes[0] != "@job":
        raise ValueError("Usá @job:ID:salida")
    return validar({"job": partes[1], "output": partes[2]}, {})
