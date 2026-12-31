# -*- coding: utf-8 -*-
"""Aviso de versión nueva (P-731), sin Qt: consultar la última Release pública, bajar su instalador y comprobarlo.

No se manda nada del usuario: un GET anónimo por HTTPS con un User-Agent genérico. Todo lo que llega de afuera se
desconfía: la dirección del instalador tiene que ser la del repo oficial (también cada redirección), y el archivo solo
sirve si coincide con el sha256 y el tamaño que publica la Release.

`OMNICAD_SIN_AVISO_VERSION=1` corta la red de este módulo (las pruebas lo ponen: ninguna llama a GitHub).
"""
import hashlib
import json
import logging
import os
import re
import tempfile
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from http.client import HTTPException
from pathlib import Path
from urllib.parse import urlsplit

from . import VERSION, carpeta_datos

REPO = "JerryblackVe/OmniCAD"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
HOSTS = ("github.com", "api.github.com", "objects.githubusercontent.com", "release-assets.githubusercontent.com")
AGENTE = "OmniCAD"
TOPE_JSON = 1_000_000
TOPE_INSTALADOR = 1_500_000_000
TOPE_NOVEDAD = 70
ESPERA_CONSULTA = 10            # segundos en total: un servidor que gotea no la deja colgada (ni al puente en vivo)
TROZO = 256 * 1024
_log = logging.getLogger("omnicad.actualizaciones")


class ErrorActualizacion(Exception):
    """Mensaje corto en español, apto para la tarjeta."""


@dataclass(frozen=True)
class Version:
    numero: str                 # «0.5.6»
    novedad: str = ""           # primera novedad, en texto plano y corta
    url: str = ""               # instalador de Windows; vacío = no hay uno que se pueda comprobar
    sha256: str = ""
    tamano: int = 0

    @property
    def pagina(self):           # se arma acá: nunca se abre una dirección que llegó de afuera
        return f"https://github.com/{REPO}/releases/tag/v{self.numero}"

    @property
    def archivo(self):
        return f"OmniCAD-{self.numero}-windows-instalador.exe"


def partes(texto):
    """(0, 5, 6) de «v0.5.6» o «0.5.6»; None si no es una versión final (previas y rarezas no cuentan)."""
    m = re.fullmatch(r"v?(\d{1,4})\.(\d{1,4})\.(\d{1,4})", texto) if isinstance(texto, str) else None
    return tuple(int(x) for x in m.groups()) if m else None


def novedad_corta(notas):
    """La primera viñeta de las notas de la Release como texto plano de una línea, recortada. Si su tema en negrita ya es
    una frase («**Mirar la pieza sin tocarla:** …»), alcanza con el tema."""
    m = re.search(r"^\s*[-*]\s+(.+)$", notas[:20_000], re.M) if isinstance(notas, str) else None
    if not m:
        return ""
    tema = re.match(r"\*\*([^*]+?)[:.]?\*\*", m.group(1))
    linea = f"{tema.group(1)}." if tema and len(tema.group(1).split()) >= 3 else m.group(1)
    texto = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", linea)             # enlaces: queda su texto
    texto = re.sub(r"\*\*|__|`", "", texto)
    texto = " ".join("".join(c for c in texto if c.isprintable() or c.isspace()).split())
    if len(texto) <= TOPE_NOVEDAD:
        return texto
    return texto[:TOPE_NOVEDAD].rsplit(" ", 1)[0].rstrip(" ,;:.") + "…"


def leer_release(datos, actual=VERSION):
    """La `Version` de la respuesta de la API si es mayor que `actual`; None si no. ValueError si es rara."""
    if not isinstance(datos, dict) or not isinstance(datos.get("tag_name"), str):
        raise ValueError("respuesta sin etiqueta de versión")
    if datos.get("draft") is not False or datos.get("prerelease") is not False:
        return None
    nueva = partes(datos["tag_name"])
    if nueva is None or nueva <= partes(actual):
        return None
    numero = ".".join(map(str, nueva))
    version = Version(numero, novedad_corta(datos.get("body")))
    oficial = f"https://github.com/{REPO}/releases/download/{datos['tag_name']}/{version.archivo}"
    assets = datos.get("assets")
    for a in assets if isinstance(assets, list) else []:
        if not (isinstance(a, dict) and a.get("name") == version.archivo and a.get("browser_download_url") == oficial):
            continue
        sha = re.fullmatch(r"sha256:([0-9a-fA-F]{64})", str(a.get("digest")))
        tam = a.get("size")
        if sha and type(tam) is int and 0 < tam <= TOPE_INSTALADOR:
            return Version(numero, version.novedad, oficial, sha.group(1).lower(), tam)
    return version


def permitida(url):
    """¿HTTPS, a un dominio de GitHub, sin usuario ni puerto raro?"""
    try:
        u = urlsplit(url)
        return u.scheme == "https" and u.hostname in HOSTS and u.port in (None, 443) and "@" not in u.netloc
    except ValueError:
        return False


class _Redireccion(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not permitida(newurl):
            raise urllib.error.URLError("redirección fuera de GitHub")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _abrir(url, espera):
    if os.environ.get("OMNICAD_SIN_AVISO_VERSION"):
        raise urllib.error.URLError("consulta de versiones apagada")
    if not permitida(url):
        raise urllib.error.URLError("dirección no permitida")
    pedido = urllib.request.Request(url, headers={"User-Agent": AGENTE, "Accept": "application/vnd.github+json"
                                                  if url == API else "application/octet-stream"})
    return urllib.request.build_opener(_Redireccion).open(pedido, timeout=espera)


def consultar(actual=VERSION):
    """La `Version` más nueva que `actual`, o None si está al día. ErrorActualizacion si no se pudo saber."""
    limite = time.monotonic() + ESPERA_CONSULTA
    try:
        with _abrir(API, 5) as r:
            cuerpo = bytearray()
            while trozo := r.read1(TROZO):
                cuerpo += trozo
                if len(cuerpo) > TOPE_JSON or time.monotonic() > limite:
                    raise ValueError("respuesta demasiado grande o lenta")
        return leer_release(json.loads(cuerpo), actual)
    except (OSError, HTTPException, ValueError, RecursionError) as e:
        _log.info("No se pudo mirar si hay una versión nueva: %s", e)
        raise ErrorActualizacion("No se pudo consultar. Revisá la conexión.") from e


def carpeta():
    return carpeta_datos() / "actualizaciones"


def limpiar(destino=None, actual=VERSION):
    """Borra descargas a medias e instaladores de versiones que ya no hacen falta. Solo archivos propios."""
    for ruta in (destino or carpeta()).glob("*"):
        m = re.fullmatch(r"OmniCAD-([\d.]+)-windows-instalador\.exe", ruta.name)
        if ruta.suffix == ".parcial" or (m and (partes(m.group(1)) or (0,)) <= partes(actual)):
            try:
                ruta.unlink()
            except OSError:
                pass        # lo tiene abierto otro proceso


def comprobar(ruta, version):
    """¿El archivo es exactamente el que publica la Release (tamaño y sha256)?"""
    try:
        if not version.sha256 or Path(ruta).stat().st_size != version.tamano:
            return False
        with open(ruta, "rb") as f:
            return hashlib.file_digest(f, "sha256").hexdigest() == version.sha256
    except OSError:
        return False


def descargar(version, destino=None, progreso=lambda porcentaje: None, cancelado=lambda: False):
    """Baja el instalador a un `.parcial`, lo comprueba y recién entonces le pone su nombre. Devuelve la ruta, o None si
    se canceló. ErrorActualizacion si algo falla; en ningún caso queda un archivo sin comprobar con nombre de `.exe`."""
    if not (version.url and version.sha256 and partes(version.numero)):
        raise ErrorActualizacion("Esta versión no se puede comprobar.")
    destino = Path(destino or carpeta())
    parcial = None
    try:
        destino.mkdir(parents=True, exist_ok=True)
        final = destino / version.archivo
        if comprobar(final, version):
            return final
        descriptor, nombre = tempfile.mkstemp(suffix=".parcial", dir=destino)
        parcial = Path(nombre)
        total, visto = 0, -1
        with open(descriptor, "wb") as f, _abrir(version.url, 30) as r:
            while trozo := r.read1(TROZO):
                if cancelado():
                    return None
                total += len(trozo)
                if total > version.tamano:
                    raise ErrorActualizacion("La descarga no coincide. No se guardó.")
                f.write(trozo)
                if (porcentaje := total * 100 // version.tamano) != visto:
                    visto = porcentaje
                    progreso(porcentaje)
        if cancelado():
            return None
        if total < version.tamano:
            raise ErrorActualizacion("Se cortó la descarga. Probá de nuevo.")
        if not comprobar(parcial, version):
            raise ErrorActualizacion("La descarga no coincide. No se guardó.")
        os.replace(parcial, final)
        return final
    except (OSError, HTTPException, ValueError) as e:
        _log.warning("No se pudo bajar la versión %s: %s", version.numero, e)
        lleno = getattr(e, "errno", None) == 28 or getattr(e, "winerror", None) == 112
        raise ErrorActualizacion("No hay lugar en el disco." if lleno else
                                 "Se cortó la descarga. Probá de nuevo.") from e
    finally:
        if parcial is not None:
            try:
                parcial.unlink(missing_ok=True)
            except OSError:
                pass
