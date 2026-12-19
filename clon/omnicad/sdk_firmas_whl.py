"""P-516: firma OPCIONAL de un plugin .whl: Ed25519 sobre su sha256, en `<rueda>.whl.sig` (JSON junto a la rueda).

La firma dice «esta rueda es la que firmó esa clave»; no certifica quién es el publicador. Estados: `unsigned` (sin .sig),
`trusted` (válida y la clave está en la lista de confianza de esta PC), `untrusted` (válida, clave desconocida: la
persona decide si confía), `invalid` (el .sig está roto, no es de esta rueda o la firma no cierra: la rueda cambió
después de firmarse; no se instala), `unavailable` (falta la biblioteca `cryptography`). Sin firma se instala como
siempre. La clave privada la guarda quien publica FUERA del repo (`generar_clave` rehúsa pisar un archivo)."""
import hashlib
import json
import os
import re
from pathlib import Path

SUFIJO = ".sig"
DOMINIO = b"omnicad-plugin-whl-v2\x00"        # la firma cubre este prefijo, el sha256 y el publicador: no sirve para otra cosa
TOPE_FIRMA = 4096
MENSAJES = {"unsigned": "Sin firma del publicador",
            "trusted": "Firma válida de un firmante de confianza",
            "untrusted": "Firma válida; el firmante no está en tu lista de confianza",
            "invalid": "Firma inválida: el paquete cambió después de firmarse o el archivo .sig está roto",
            "unavailable": "No disponible: falta cryptography"}


def ruta_firma(rueda):
    return Path(f"{rueda}{SUFIJO}")


def huella(publica_hex):
    return hashlib.sha256(bytes.fromhex(publica_hex)).hexdigest()


def _resultado(estado, nombre=None, clave=None):
    return {"state": estado, "name": nombre, "fingerprint": huella(clave) if clave else None, "message": MENSAJES[estado]}


def _ed25519():
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric import ed25519
    return ed25519, InvalidSignature


def _bytes_firmados(sha256_hex, publicador):
    return DOMINIO + bytes.fromhex(sha256_hex) + b"\x00" + publicador.encode("utf-8")


def estado(datos_rueda, datos_firma, confiables=None):
    """Estado de la firma de una rueda (sus bytes) con el contenido de su .sig (o None). `confiables`: claves públicas
    hex de confianza; None las lee de la lista de esta PC."""
    if datos_firma is None:
        return _resultado("unsigned")
    try:
        f = json.loads(datos_firma)
        if (not isinstance(f, dict) or set(f) != {"formato", "algoritmo", "sha256", "publicador", "clave", "firma"}
                or f["formato"] != 1 or f["algoritmo"] != "ed25519" or not isinstance(f["publicador"], str)
                or not 1 <= len(f["publicador"]) <= 100
                or not all(isinstance(f[k], str) and re.fullmatch(r"[0-9a-f]{%d}" % n, f[k])
                           for k, n in (("sha256", 64), ("clave", 64), ("firma", 128)))):
            raise ValueError("firma mal formada")
    except (ValueError, RecursionError):
        return _resultado("invalid")
    if f["sha256"] != hashlib.sha256(datos_rueda).hexdigest():
        return _resultado("invalid", f["publicador"], f["clave"])
    try:
        ed25519, firma_invalida = _ed25519()
    except (ImportError, OSError):
        return _resultado("unavailable", f["publicador"], f["clave"])
    try:
        ed25519.Ed25519PublicKey.from_public_bytes(bytes.fromhex(f["clave"])).verify(
            bytes.fromhex(f["firma"]), _bytes_firmados(f["sha256"], f["publicador"]))
    except (firma_invalida, ValueError):
        return _resultado("invalid", f["publicador"], f["clave"])
    lista = claves_confiables() if confiables is None else [{"public_key": c, "name": None} for c in confiables]
    propios = {c["public_key"]: c["name"] for c in lista}
    if f["clave"] in propios:          # de confianza: el nombre es el de TU lista, no el que la rueda dice de sí misma
        return _resultado("trusted", propios[f["clave"]] or f["publicador"], f["clave"])
    return _resultado("untrusted", f["publicador"], f["clave"])


def estado_de(rueda):
    """Estado de la rueda en disco con su .sig vecino."""
    rueda = Path(rueda)
    sig = ruta_firma(rueda)
    try:
        datos = leer_firma(sig)
        return estado(rueda.read_bytes(), datos)
    except (OSError, ValueError):          # ValueError: un .sig de más de TOPE_FIRMA bytes
        return _resultado("invalid") if sig.exists() else _resultado("unsigned")


def leer_firma(sig):
    """Los bytes de un .sig (con tope), o None si no existe."""
    try:
        with Path(sig).open("rb") as archivo:
            datos = archivo.read(TOPE_FIRMA + 1)
    except FileNotFoundError:
        return None
    if len(datos) > TOPE_FIRMA:
        raise ValueError("Archivo de firma demasiado grande")
    return datos


def generar_clave(destino):
    """Crea una clave privada Ed25519 (PEM, solo para su dueño) en `destino`, sin pisar nada. Devuelve la pública."""
    from cryptography.hazmat.primitives import serialization
    ed25519, _ = _ed25519()
    destino = Path(destino)
    privada = ed25519.Ed25519PrivateKey.generate()
    pem = privada.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    destino.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(destino, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)       # FileExistsError si ya hay algo
    with os.fdopen(fd, "wb") as archivo:
        archivo.write(pem)
    return _publica_hex(privada)


def _publica_hex(privada):
    from cryptography.hazmat.primitives import serialization
    return privada.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw).hex()


def firmar(rueda, clave_pem, publicador):
    """Escribe `<rueda>.sig` con la firma de la rueda. Devuelve {"path", "public_key", "fingerprint"}."""
    from cryptography.hazmat.primitives import serialization
    ed25519, _ = _ed25519()
    rueda = Path(rueda)
    if not rueda.name.endswith("-py3-none-any.whl"):
        raise ValueError("Elegí un paquete Python .whl")
    if not isinstance(publicador, str) or not 1 <= len(publicador) <= 100:
        raise ValueError("El nombre del publicador va de 1 a 100 letras")
    privada = serialization.load_pem_private_key(Path(clave_pem).read_bytes(), password=None)
    if not isinstance(privada, ed25519.Ed25519PrivateKey):
        raise ValueError("La clave no es Ed25519")
    sha = hashlib.sha256(rueda.read_bytes()).hexdigest()
    publica = _publica_hex(privada)
    datos = {"formato": 1, "algoritmo": "ed25519", "sha256": sha, "publicador": publicador, "clave": publica,
             "firma": privada.sign(_bytes_firmados(sha, publicador)).hex()}
    sig = ruta_firma(rueda)
    sig.write_text(json.dumps(datos, indent=1) + "\n", encoding="utf-8")
    return {"path": str(sig), "public_key": publica, "fingerprint": huella(publica)}


# ---- lista de firmantes de confianza de esta PC
def _archivo_confianza():
    from . import sdk
    return sdk.carpeta_datos() / "plugins_firmantes.json"


def claves_confiables():
    """[{"name", "public_key", "fingerprint"}] de esta PC; un archivo roto no confía en nadie."""
    try:
        datos = json.loads(_archivo_confianza().read_text(encoding="utf-8"))
        return [{**c, "fingerprint": huella(c["public_key"])} for c in datos
                if isinstance(c, dict) and re.fullmatch(r"[0-9a-f]{64}", str(c.get("public_key"))) and isinstance(c.get("name"), str) and 1 <= len(c["name"]) <= 100]
    except (OSError, ValueError, TypeError, KeyError):
        return []


def _guardar_confianza(lista):
    from . import sdk
    sdk._escribir_json(_archivo_confianza(), [{"name": c["name"], "public_key": c["public_key"]} for c in lista])


def confiar(publica_hex, nombre):
    """Suma una clave pública (hex, 64 letras) a los firmantes de confianza. Devuelve la lista."""
    if not isinstance(publica_hex, str) or not re.fullmatch(r"[0-9a-f]{64}", publica_hex):
        raise ValueError("La clave pública son 64 letras hexadecimales (las que muestra la firma)")
    if not isinstance(nombre, str) or not 1 <= len(nombre) <= 100:
        raise ValueError("El nombre del firmante va de 1 a 100 letras")
    lista = [c for c in claves_confiables() if c["public_key"] != publica_hex] + [{"name": nombre, "public_key": publica_hex}]
    _guardar_confianza(lista)
    return claves_confiables()


def olvidar(huella_firmante):
    """Quita al firmante con esa huella. False si no estaba."""
    lista = claves_confiables()
    resto = [c for c in lista if c["fingerprint"] != huella_firmante]
    if len(resto) == len(lista):
        return False
    _guardar_confianza(resto)
    return True


def exigir_valida(datos_rueda, datos_firma):
    """Al instalar: una firma que no cierra frena la instalación; sin firma o de un desconocido sigue (es opcional)."""
    resultado = estado(datos_rueda, datos_firma, confiables=())
    if resultado["state"] == "invalid":
        raise ValueError(resultado["message"])
    return resultado


def copiar_firma(destino_rueda, datos_firma):
    """Deja `<destino>.sig` con la firma que trajo la rueda, o borra el que hubiera si no trajo (una rueda nueva no hereda
    la firma de la vieja)."""
    sig = ruta_firma(destino_rueda)
    if datos_firma is None:
        sig.unlink(missing_ok=True)
    else:
        sig.write_bytes(datos_firma)
