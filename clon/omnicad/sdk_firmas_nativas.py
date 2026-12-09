"""P-269: firma ECDSA P-256/SHA-256 de manifiestos; no certifica el nombre del publicador."""
import hashlib
import json
import re
import unicodedata

SIN_FIRMA = "Sin firma del publicador"
VALIDA = "Firma válida; identidad no certificada"
INVALIDA = "Firma del publicador inválida"
SIN_BIBLIOTECA = "No disponible: falta cryptography/ECDSA"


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
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec

    return ec, hashes, InvalidSignature, UnsupportedAlgorithm


def _resultado(estado, mensaje, nombre=None, huella=None):
    return {"state": estado, "name": nombre, "fingerprint": huella, "message": mensaje}


def estado_firma(manifiesto):
    """Verifica la firma, nunca deduce confianza a partir de una clave incluida."""
    if "publisher" not in manifiesto and manifiesto.get("format") in (1, 2, 3, 4, 5):
        return _resultado("unsigned", SIN_FIRMA)
    p = manifiesto.get("publisher")
    if (manifiesto.get("format") not in (6, 7, 8, 9) or not isinstance(p, dict)
            or set(p) != {"name", "public_key", "signature"} or not _nombre_valido(p["name"])
            or not isinstance(p["public_key"], str) or not re.fullmatch(r"04[0-9a-f]{128}", p["public_key"])
            or not isinstance(p["signature"], str) or not re.fullmatch(r"(?:[0-9a-f]{2}){8,72}", p["signature"])):
        return _resultado("invalid", INVALIDA)
    clave = bytes.fromhex(p["public_key"])
    huella = hashlib.sha256(clave).hexdigest()
    try:
        ec, hashes, firma_invalida, no_soportado = _biblioteca()
    except (ImportError, OSError):
        return _resultado("unavailable", SIN_BIBLIOTECA, p["name"], huella)
    try:
        publica = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), clave)
        publica.verify(bytes.fromhex(p["signature"]), bytes_firmados(manifiesto), ec.ECDSA(hashes.SHA256()))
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
    """Solo para el publicador local: recibe una clave P-256 ya cargada."""
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    if (not isinstance(privada, ec.EllipticCurvePrivateKey) or not isinstance(privada.curve, ec.SECP256R1)
            or not _nombre_valido(nombre)):
        raise ValueError("Clave P-256 o publicador inválido")
    nuevo = {**manifiesto, "format": manifiesto["format"] if manifiesto.get("format") in (7, 8, 9) else 6, "publisher": {
        "name": nombre, "public_key": privada.public_key().public_bytes(
            serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint).hex()}}
    nuevo["publisher"]["signature"] = privada.sign(bytes_firmados(nuevo), ec.ECDSA(hashes.SHA256())).hex()
    exigir_firma(nuevo)
    return nuevo
