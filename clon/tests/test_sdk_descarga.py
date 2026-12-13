"""P-493: bajar un plugin de una release de GitHub: solo https, solo GitHub, con tope de tamaño, sin instalar nada."""
import http.server
import io
import shutil
import tempfile
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from omnicad import sdk_descarga
from omnicad.sdk_descarga import ErrorDescarga

BUENA = "https://github.com/JerryblackVe/omnicad-plugin-demo/releases/download/v1.0/omnicad_plugin_demo-1.0-py3-none-any.whl"


class _Respuesta:
    """Lo que devuelve `abrir` en las pruebas: encabezados, `read` y uso con `with`."""

    def __init__(self, datos, largo=None):
        self._datos = io.BytesIO(datos)
        self.headers = {} if largo is None else {"Content-Length": str(largo)}

    def read(self, n=-1):
        return self._datos.read(n)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


@pytest.mark.parametrize("url", [
    "http://github.com/a/b/releases/download/v1/x.whl",                      # sin https
    "https://gitlab.com/a/b/releases/download/v1/x.whl",                     # otro servidor
    "https://github.com.evil.com/a/b/releases/download/v1/x.whl",            # parecido, pero otro
    "https://github.com@evil.com/a/b/releases/download/v1/x.whl",            # usuario@: el servidor es evil.com
    "https://user@github.com/a/b/releases/download/v1/x.whl",                # con usuario
    "https://github.com:8443/a/b/releases/download/v1/x.whl",                # otro puerto
    "https://github.com:abc/a/b/releases/download/v1/x.whl",                 # puerto roto
    "https://raw.githubusercontent.com/a/b/main/x.whl",                      # no es una release
    "https://github.com/a/b/archive/refs/heads/main.zip",                    # no es una release
    "https://github.com/a/b/releases/download/v1/x.exe",                     # ni .whl ni .omplugin
    "https://github.com/a/b/releases/download/v1/x.whl?token=1",             # con parámetros
    "https://github.com/a/b/releases/download/v1/x.whl#frag",
    "https://github.com/a/b/releases/download/v1/../../x.whl",               # sube de carpeta
    "file:///C:/x.whl", "ftp://github.com/a/b/releases/download/v1/x.whl", "", None, "no es un enlace",
])
def test_validar_url_rechaza(url):
    with pytest.raises(ErrorDescarga):
        sdk_descarga.validar_url(url)


def test_validar_url_acepta_una_release_de_github():
    assert sdk_descarga.validar_url(BUENA) == "omnicad_plugin_demo-1.0-py3-none-any.whl"
    assert sdk_descarga.validar_url(f"  {BUENA.replace('.whl', '.omplugin')}  ") == \
        "omnicad_plugin_demo-1.0-py3-none-any.omplugin"


def test_descargar_deja_el_archivo_en_una_carpeta_temporal():
    ruta = sdk_descarga.descargar(BUENA, abrir=lambda url: _Respuesta(b"PK-contenido", largo=12))
    try:
        assert ruta.name == "omnicad_plugin_demo-1.0-py3-none-any.whl" and ruta.read_bytes() == b"PK-contenido"
    finally:
        shutil.rmtree(ruta.parent, ignore_errors=True)


def test_descargar_rechaza_un_archivo_enorme_y_no_deja_nada(monkeypatch):
    monkeypatch.setitem(sdk_descarga._TOPES, ".whl", 100)
    carpetas, real = [], tempfile.mkdtemp

    def mkdtemp(**kwargs):
        carpetas.append(Path(real(**kwargs)))
        return str(carpetas[-1])

    monkeypatch.setattr(sdk_descarga.tempfile, "mkdtemp", mkdtemp)
    with pytest.raises(ErrorDescarga, match="demasiado grande"):         # lo dice el encabezado: ni se lee
        sdk_descarga.descargar(BUENA, abrir=lambda url: _Respuesta(b"x" * 10, largo=101))
    with pytest.raises(ErrorDescarga, match="demasiado grande"):         # no lo dice: se corta al pasar el tope
        sdk_descarga.descargar(BUENA, abrir=lambda url: _Respuesta(b"x" * 101))
    assert len(carpetas) == 2 and not any(c.exists() for c in carpetas)


def test_descargar_rechaza_vacio_y_dice_el_motivo_en_un_renglon():
    with pytest.raises(ErrorDescarga, match="vacío"):
        sdk_descarga.descargar(BUENA, abrir=lambda url: _Respuesta(b""))

    def no_existe(url):
        raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)

    def sin_red(url):
        raise urllib.error.URLError("getaddrinfo failed")

    with pytest.raises(ErrorDescarga, match="No se encontró") as e404:
        sdk_descarga.descargar(BUENA, abrir=no_existe)
    with pytest.raises(ErrorDescarga, match="No se pudo bajar: getaddrinfo") as esin:
        sdk_descarga.descargar(BUENA, abrir=sin_red)
    assert "\n" not in str(e404.value) and "\n" not in str(esin.value)


def test_una_url_mala_ni_abre_la_conexion():
    abierto = []
    with pytest.raises(ErrorDescarga):
        sdk_descarga.descargar("http://github.com/a/b/releases/download/v1/x.whl", abrir=abierto.append)
    assert abierto == []


@pytest.mark.parametrize("destino,sirve", [
    ("https://objects.githubusercontent.com/github-production-release-asset/x", True),
    ("https://release-assets.githubusercontent.com/github-production-release-asset/x", True),
    ("https://github.com/otra/ruta", True),
    ("http://objects.githubusercontent.com/x", False),                       # baja a http
    ("https://evil.com/x.whl", False),                                       # otro servidor
    ("https://objects.githubusercontent.com.evil.com/x", False),
    ("https://objects.githubusercontent.com@evil.com/x", False),
    ("file:///C:/x.whl", False),
])
def test_una_redireccion_a_otro_servidor_se_rechaza(destino, sirve):
    manejador = sdk_descarga._SoloGitHub()
    pedido = urllib.request.Request(BUENA)
    if sirve:
        assert manejador.redirect_request(pedido, None, 302, "Found", {}, destino).full_url == destino
    else:
        with pytest.raises(ErrorDescarga, match="otro servidor"):
            manejador.redirect_request(pedido, None, 302, "Found", {}, destino)


def test_el_abridor_real_corta_una_redireccion_a_otro_servidor():
    """De punta a punta con un servidor local que redirige: el abridor de verdad no sigue el salto."""
    class Redirige(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(302)
            self.send_header("Location", "https://evil.com/x.whl")
            self.end_headers()

        def log_message(self, *args):
            pass

    servidor = http.server.HTTPServer(("127.0.0.1", 0), Redirige)
    hilo = threading.Thread(target=servidor.serve_forever, daemon=True)
    hilo.start()
    try:
        with pytest.raises(ErrorDescarga, match="otro servidor"):
            sdk_descarga._abrir(f"http://127.0.0.1:{servidor.server_port}/a.whl")
    finally:
        servidor.shutdown()
        servidor.server_close()


def test_herramienta_download_plugin_baja_revisa_y_no_instala(monkeypatch, tmp_path):
    """La herramienta de agentes: rechaza lo que no es de GitHub y, si baja, revisa el archivo sin instalarlo."""
    from test_sdk_paquetes import rueda

    from omnicad import api, sdk
    sesion = api.Sesion()
    malo = api.llamar(sesion, "download_plugin", {"url": "http://github.com/a/b/releases/download/v1/x.whl"})
    assert not malo["ok"] and malo["error_kind"] == "DOWNLOAD_FAILED" and "https" in malo["mensaje"]
    (tmp_path / "temporal").mkdir()
    bajado = rueda(tmp_path / "temporal")
    monkeypatch.setattr(sdk_descarga, "descargar", lambda url: bajado)
    instalado = []
    monkeypatch.setattr(sdk, "instalar_plugin", lambda *a, **k: instalado.append(a))
    bien = api.llamar(sesion, "download_plugin", {"url": BUENA})
    assert bien["ok"] and bien["result"]["path"] == str(bajado) and bien["result"]["id"] == "prueba"
    assert "no se instaló" in bien["result"]["next"] and instalado == []
