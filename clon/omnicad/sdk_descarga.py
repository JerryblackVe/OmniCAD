"""Bajar un plugin de una release de GitHub (P-493). Sin Qt.

Solo https, solo el archivo de una release (`https://github.com/<dueño>/<repo>/releases/download/<etiqueta>/<archivo>`,
`.whl` o `.omplugin`) y solo los servidores que GitHub mismo usa para entregarlo. Va a una carpeta temporal, con el
tope de tamaño que ya tiene cada tipo de paquete. Esto NO instala ni activa nada: la persona sigue pasando por el
diálogo de permisos y firma de siempre (`ui/dialogo_plugins.py`, `sdk_gestor_nativo`).
"""
from __future__ import annotations

import re
import shutil
import tempfile
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

from . import sdk_paquetes, sdk_paquetes_nativos

HOST_PEDIDO = "github.com"
# A donde GitHub redirige un archivo de release (objects.… hasta 2025, release-assets.… desde entonces).
HOSTS_REDIRECCION = frozenset({HOST_PEDIDO, "objects.githubusercontent.com", "release-assets.githubusercontent.com"})
ESPERA = 30                # segundos sin respuesta
TOPE_REDIRECCIONES = 5
_TOPES = {".whl": sdk_paquetes.TOPE_ARCHIVO, ".omplugin": sdk_paquetes_nativos.TOPE_ARCHIVO}
_RUTA = re.compile(r"/[\w.-]+/[\w.-]+/releases/download/[^/?#]+/(?P<archivo>[\w.+-]+\.(?:whl|omplugin))", re.IGNORECASE)
_BLOQUE = 1024 * 256


class ErrorDescarga(ValueError):
    """Mensaje de un renglón, en español, para la persona."""


def _servidor_permitido(url):
    try:
        partes = urlsplit(url)
        return (partes.scheme == "https" and partes.hostname in HOSTS_REDIRECCION
                and partes.port in (None, 443) and partes.username is None and partes.password is None)
    except ValueError:       # un puerto que no es número
        return False


def validar_url(url):
    """El nombre de archivo si `url` es el archivo de una release de GitHub por https; si no, ErrorDescarga."""
    url = (url or "").strip()
    try:
        partes = urlsplit(url)
    except ValueError:
        raise ErrorDescarga("El enlace no es válido") from None
    if partes.scheme != "https":
        raise ErrorDescarga("Solo se baja por https")
    if partes.hostname != HOST_PEDIDO or not _servidor_permitido(url):
        raise ErrorDescarga("Solo se baja de github.com")
    coincide = _RUTA.fullmatch(partes.path)
    if coincide is None or partes.query or partes.fragment:
        raise ErrorDescarga("Pegá el enlace de un archivo .whl o .omplugin de una release de GitHub")
    return coincide["archivo"]


class _SoloGitHub(urllib.request.HTTPRedirectHandler):
    """Cada salto de una redirección también tiene que ser https y de un servidor de GitHub."""
    max_redirections = TOPE_REDIRECCIONES

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _servidor_permitido(newurl):
            raise ErrorDescarga("GitHub mandó el archivo a otro servidor: no se baja")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _abrir(url):
    abridor = urllib.request.build_opener(_SoloGitHub)
    return abridor.open(urllib.request.Request(url, headers={"User-Agent": "OmniCAD"}), timeout=ESPERA)


def descargar(url, *, abrir=_abrir):
    """Baja el plugin a una carpeta temporal nueva y devuelve su ruta (quien la pide borra `ruta.parent`).
    `abrir(url)` devuelve la respuesta (con `.headers` y `.read(n)`): se cambia solo en las pruebas."""
    archivo = validar_url(url)
    tope = _TOPES[Path(archivo).suffix.lower()]
    carpeta = Path(tempfile.mkdtemp(prefix="omnicad_plugin_"))
    try:
        with abrir(url.strip()) as respuesta:
            largo = respuesta.headers.get("Content-Length", "")
            if largo.isdigit() and int(largo) > tope:
                raise ErrorDescarga(f"El archivo es demasiado grande (tope {tope // 1024**2} MB)")
            ruta = carpeta / archivo
            total = 0
            with open(ruta, "wb") as salida:
                while bloque := respuesta.read(_BLOQUE):
                    total += len(bloque)
                    if total > tope:
                        raise ErrorDescarga(f"El archivo es demasiado grande (tope {tope // 1024**2} MB)")
                    salida.write(bloque)
        if total == 0:
            raise ErrorDescarga("El archivo bajó vacío")
        return ruta
    except ErrorDescarga:
        shutil.rmtree(carpeta, ignore_errors=True)
        raise
    except urllib.error.HTTPError as exc:
        shutil.rmtree(carpeta, ignore_errors=True)
        raise ErrorDescarga("No se encontró el archivo en GitHub" if exc.code == 404 else f"GitHub respondió {exc.code}") from None
    except (urllib.error.URLError, OSError, TimeoutError) as exc:      # URLError ya es un OSError
        shutil.rmtree(carpeta, ignore_errors=True)
        motivo = getattr(exc, "reason", None) or exc
        raise ErrorDescarga(f"No se pudo bajar: {str(motivo)[:60]}") from None
