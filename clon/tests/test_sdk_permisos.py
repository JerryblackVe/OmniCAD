"""Lo que toca un `.whl` de otra persona (P-465): se lee de su código, sin importarlo, y se ve antes de instalar."""
from omnicad import api, sdk_permisos


def test_un_whl_dice_lo_que_toca_leyendo_su_codigo(tmp_path):
    from test_sdk_paquetes import rueda
    claves = lambda ruta: [p["key"] for p in sdk_permisos.permisos_paquete(ruta)]    # noqa: E731
    assert claves(rueda(tmp_path)) == ["lee"]                       # solo una herramienta que lee
    otra = tmp_path / "otra"
    otra.mkdir()
    ruta = rueda(otra, codigo_calculo="import urllib.request\nfrom subprocess import run\n")
    assert claves(ruta) == ["lee", "red", "programas"]
    tercera = tmp_path / "tercera"
    tercera.mkdir()
    assert "programas" in claves(rueda(tercera, codigo_calculo="import os\ndef f():\n    os.system('x')\n"))
    quinta = tmp_path / "quinta"
    quinta.mkdir()
    assert "programas" in claves(rueda(quinta, codigo_calculo="from os import system\n"))
    cuarta = tmp_path / "cuarta"
    cuarta.mkdir()
    assert claves(rueda(cuarta, codigo_calculo="def (:\n")) == ["lee"]          # código que no se lee: no rompe ni inventa


def test_la_herramienta_de_revision_dice_lo_que_toca(tmp_path):
    from test_sdk_paquetes import rueda
    ruta = rueda(tmp_path, codigo_calculo="import socket\n")
    revision = api.llamar(api.Sesion(), "check_plugin_package", {"path": str(ruta)})
    assert revision["ok"], revision
    assert [p["key"] for p in revision["result"]["touches"]] == ["lee", "red"]


def test_llamar_a_una_herramienta_cuenta_como_cambia_y_con_ruta_como_archivos(tmp_path):
    from test_sdk_paquetes import rueda
    claves = lambda ruta: [p["key"] for p in sdk_permisos.permisos_paquete(ruta)]    # noqa: E731
    ruta = rueda(tmp_path, codigo_calculo="from omnicad import sdk\ndef f(s):\n    sdk.llamar(s, 'create_box', {'length': 1})\n")
    assert claves(ruta) == ["lee", "cambia"]
    otra = tmp_path / "otra"
    otra.mkdir()
    ruta = rueda(otra, codigo_calculo="from omnicad import sdk\ndef f(s):\n    sdk.llamar(s, 'render_image', {'path': 'a.png'})\n")
    assert claves(ruta) == ["lee", "cambia", "archivos"]
