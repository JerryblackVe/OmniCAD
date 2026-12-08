"""P-269: firma Ed25519 de manifiestos; no certifica el nombre del publicador."""
import hashlib
import json
import re
import unicodedata

SIN_FIRMA = "Sin firma del publicador"
VALIDA = "Firma válida; identidad no certificada"
INVALIDA = "Firma del publicador inválida"
SIN_BIBLIOTECA = "No disponible: falta cryptography/Ed25519"


def bytes_firmados(manifiesto):
    publicador = dict(manifiesto["publisher"])
    publicador.pop("signature", None)
    return json.dumps({**manifiesto, "publisher": publicador}, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True, allow_nan=False).encode("utf-8")


def _nombre_valido(nombre):
    return (isinstance(nombre, str) and 1 <= len(nombre) <= 100 and bool(nombre.strip())
            and all(not unicodedata.category(c).startswith("C") and c not in "\u2028\u2029" for c in nombre))


def _biblioteca():
    from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    return Ed25519PublicKey, InvalidSignature, UnsupportedAlgorithm


def _resultado(estado, mensaje, nombre=None, huella=None):
    return {"state": estado, "name": nombre, "fingerprint": huella, "message": mensaje}


def estado_firma(manifiesto):
    """Verifica la firma, nunca deduce confianza a partir de una clave incluida."""
    if "publisher" not in manifiesto and manifiesto.get("format") in (1, 2, 3, 4, 5):
        return _resultado("unsigned", SIN_FIRMA)
    p = manifiesto.get("publisher")
    if (manifiesto.get("format") != 6 or not isinstance(p, dict)
            or set(p) != {"name", "public_key", "signature"} or not _nombre_valido(p["name"])
            or not isinstance(p["public_key"], str) or not re.fullmatch(r"[0-9a-f]{64}", p["public_key"])
            or not isinstance(p["signature"], str) or not re.fullmatch(r"[0-9a-f]{128}", p["signature"])):
        return _resultado("invalid", INVALIDA)
    clave = bytes.fromhex(p["public_key"])
    huella = hashlib.sha256(clave).hexdigest()
    try:
        publica, firma_invalida, no_soportado = _biblioteca()
    except (ImportError, OSError):
        return _resultado("unavailable", SIN_BIBLIOTECA, p["name"], huella)
    try:
        publica.from_public_bytes(clave).verify(bytes.fromhex(p["signature"]), bytes_firmados(manifiesto))
    except no_soportado:
        return _resultado("unavailable", SIN_BIBLIOTECA, p["name"], huella)
    except (firma_invalida, ValueError, TypeError, RecursionError):
        return _resultado("invalid", INVALIDA, p["name"], huella)
    return _resultado("valid", VALIDA, p["name"], huella)


def exigir_firma(manifiesto):
    estado = estado_firma(manifiesto)
    if estado["state"] not in ("valid", "unsigned"):
        raise ValueError(estado["message"])
    return estado


def comprobar_actualizacion(anterior, nuevo):
    previo, siguiente = exigir_firma(anterior), exigir_firma(nuevo)
    if previo["state"] == "valid" and (siguiente["state"] != "valid"
            or anterior["publisher"]["public_key"] != nuevo["publisher"]["public_key"]):
        raise ValueError("Cambió la clave o falta la firma")


def firmar(manifiesto, nombre, privada):
    """Solo para el publicador local: recibe una clave Ed25519 ya cargada."""
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    if not isinstance(privada, Ed25519PrivateKey) or not _nombre_valido(nombre):
        raise ValueError("Clave Ed25519 o publicador inválido")
    nuevo = {**manifiesto, "format": 6, "publisher": {
        "name": nombre, "public_key": privada.public_key().public_bytes_raw().hex()}}
    nuevo["publisher"]["signature"] = privada.sign(bytes_firmados(nuevo)).hex()
    exigir_firma(nuevo)
    return nuevo
