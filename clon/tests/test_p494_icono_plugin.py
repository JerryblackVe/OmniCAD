"""P-494: ícono propio por plugin (PNG o SVG chico), validado, leído del paquete sin importarlo y visible en su tarjeta."""
import struct
import sys
import zlib
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

import pytest
from PySide6.QtWidgets import QApplication, QLabel
from test_sdk_dialogo_plugins import app_plugins  # noqa: F401 — fixture de la ventana de plugins
from test_sdk_gestor_nativo import _paquete, datos  # noqa: F401 — datos: fixture de la carpeta de plugins nativos
from test_sdk_paquetes import rueda

from omnicad import api, sdk, sdk_gestor_nativo, sdk_iconos
from omnicad.ui import dialogo_plugins
from omnicad.ui.dialogo_plugins import DialogoPlugins


def _png(lado=32, color=(200, 30, 30, 255)):
    """Un PNG RGBA liso de `lado` px (válido de verdad: Qt lo dibuja)."""
    def trozo(tipo, cuerpo):
        return struct.pack(">I", len(cuerpo)) + tipo + cuerpo + struct.pack(">I", zlib.crc32(tipo + cuerpo))
    filas = b"".join(b"\x00" + bytes(color) * lado for _ in range(lado))
    return (b"\x89PNG\r\n\x1a\n" + trozo(b"IHDR", struct.pack(">IIBBBBB", lado, lado, 8, 6, 0, 0, 0))
            + trozo(b"IDAT", zlib.compress(filas)) + trozo(b"IEND", b""))


def _svg(interior):
    return b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">' + interior + b"</svg>"


_SVG = _svg(b'<defs><linearGradient id="g"><stop offset="0"/></linearGradient></defs>'
            b'<rect width="32" height="32" fill="url(#g)"/><circle cx="16" cy="16" r="8" fill="red"/>')


def test_validar_png_y_svg_buenos():
    assert sdk_iconos.validar(_png(32)) == ("png", _png(32))
    assert sdk_iconos.validar(_png(128))[0] == "png"
    assert sdk_iconos.validar(_SVG) == ("svg", _SVG)
    assert sdk_iconos.resumen(("png", b"abc")) == {"format": "png", "size": 3} and sdk_iconos.resumen(None) is None


@pytest.mark.parametrize("malo", [
    _png(129), b"", b"no es una imagen", b"\x89PNG\r\n\x1a\n" + b"\0" * 70000,
    b"<svg>sin namespace</svg>", b"<html xmlns='http://www.w3.org/2000/svg'/>", b"<svg xmlns=",
    _SVG + b" " * 17000,
    _svg(b"<script>alert(1)</script>"),
    _svg(b'<rect width="1" height="1" onload="x()"/>'),
    _svg(b'<rect width="1" height="1" fill="javascript:x()"/>'),
    _svg(b"<foreignObject><div/></foreignObject>"),
    _svg(b'<image href="http://malo.example/x.png"/>'),
    _svg(b'<use href="#a"/>'),
    _svg(b"<style>rect{fill:url(http://x)}</style>"),
    _svg(b'<rect width="1" height="1" fill="url(http://x/y)"/>'),
    _svg(b'<a href="x"><rect width="1" height="1"/></a>'),
    b'<!DOCTYPE svg [<!ENTITY a "aaaa">]>' + _svg(b"<text>&a;</text>"),
    _svg(b"<rect/>" * 600),
    ('<?xml version="1.0" encoding="UTF-16"?><!DOCTYPE svg [<!ENTITY a "aaaa">]>'
     + _svg(b"<text>&a;</text>").decode()).encode("utf-16"),                     # el DOCTYPE escondido en UTF-16
], ids=lambda d: repr(d[:24]))
def test_validar_rechaza(malo):
    assert sdk_iconos.validar(malo) is None


def _con_icono(carpeta, miembros):
    ruta = rueda(carpeta, resumen="Hace cajas")
    with ZipFile(ruta, "a") as zip_:
        for nombre, contenido in miembros.items():
            zip_.writestr(nombre, contenido)
    return ruta


def _icono_listado():
    respuesta = api.llamar(api.Sesion(), "list_plugins", {})
    assert respuesta["ok"], respuesta
    return next(p for p in respuesta["result"]["plugins"] if p["id"] == "prueba")["icon"]


@pytest.mark.parametrize(("miembros", "esperado"), [
    ({"omnicad_plugin_prueba/icono.png": _png(32)}, {"format": "png", "size": len(_png(32))}),
    ({"omnicad_plugin_prueba/icono.svg": _SVG}, {"format": "svg", "size": len(_SVG)}),
    ({"omnicad_plugin_prueba/icono.png": b"basura", "omnicad_plugin_prueba/icono.svg": _SVG},
     {"format": "svg", "size": len(_SVG)}),
    ({}, None),                                                                          # falta → genérico
    ({"omnicad_plugin_prueba/icono.png": b"basura"}, None),                              # inválido → genérico
    ({"omnicad_plugin_prueba/icono.svg": _svg(b"<script>1</script>")}, None),            # con script → genérico
    ({"omnicad_plugin_prueba/icono.png": _png(32) + b"\0" * 70000}, None),               # enorme → genérico
    ({"omnicad_plugin_prueba/icono.svg": b"<svg xmlns='http://www.w3.org/2000/svg'>" + b" " * 20000 + b"</svg>"}, None),
], ids=["png", "svg", "png_malo_svg_bueno", "falta", "invalido", "svg_con_script", "png_enorme", "svg_enorme"])
def test_list_plugins_dice_el_icono_sin_cargar_el_plugin(app_plugins, monkeypatch, tmp_path, miembros, esperado):  # noqa: F811
    monkeypatch.setattr(sdk, "entry_points", lambda **_: [])
    sdk.instalar_plugin(_con_icono(tmp_path, miembros))
    assert _icono_listado() == esperado
    assert "omnicad_plugin_prueba" not in sys.modules


def test_el_ejemplo_21_icono_se_arma_instala_y_muestra_su_icono(app_plugins, monkeypatch, tmp_path):  # noqa: F811
    monkeypatch.setattr(sdk, "entry_points", lambda **_: [])
    ejemplo = Path(__file__).resolve().parents[2] / "clon" / "tests" / "plugins_prueba" / "21_icono"
    armado = api.llamar(api.Sesion(), "pack_plugin", {"folder": str(ejemplo), "output": str(tmp_path / "dist")})
    assert armado["ok"], armado
    assert sdk.instalar_plugin(armado["result"]["path"]) == "conicono"
    plugin = next(p for p in api.llamar(api.Sesion(), "list_plugins", {})["result"]["plugins"] if p["id"] == "conicono")
    assert plugin["icon"]["format"] == "svg" and plugin["icon"]["size"] == (ejemplo / "omnicad_plugin_conicono/icono.svg").stat().st_size
    assert dialogo_plugins.pixmap_plugin(sdk.detalles_plugins()["conicono"]["icono"]).width() > 0


def test_icono_de_otro_plugin_no_cuenta(tmp_path):
    ruta = _con_icono(tmp_path, {"omnicad_plugin_prueba/icono.png": _png(32)})
    assert sdk_iconos.de_rueda(SimpleNamespace(name="prueba"), ruta) is not None
    assert sdk_iconos.de_rueda(SimpleNamespace(name="otro"), ruta) is None


def test_icono_de_plugin_nativo_por_manifiesto(datos, tmp_path):  # noqa: F811
    png = _png(64)
    archivos = {"engines/motor.exe": b"motor", "LICENSES/motor.txt": b"MIT", "recursos/icono.png": png}
    sdk_gestor_nativo.instalar(_paquete(tmp_path, archivos=archivos, icon="recursos/icono.png"))
    registro = sdk_gestor_nativo.instalados()["motor"]
    assert sdk_gestor_nativo.icono(registro) == ("png", png)
    assert sdk_gestor_nativo.resumen(registro)["icon"] == {"format": "png", "size": len(png)}


def test_nativo_sin_icon_es_generico(datos, tmp_path):  # noqa: F811
    sdk_gestor_nativo.instalar(_paquete(tmp_path))
    registro = sdk_gestor_nativo.instalados()["motor"]
    assert sdk_gestor_nativo.icono(registro) is None and sdk_gestor_nativo.resumen(registro)["icon"] is None


def test_nativo_icono_con_script_se_instala_pero_se_ve_generico(datos, tmp_path):  # noqa: F811
    archivos = {"engines/motor.exe": b"motor", "LICENSES/motor.txt": b"MIT",
                "recursos/icono.svg": _svg(b"<script>1</script>")}
    sdk_gestor_nativo.instalar(_paquete(tmp_path, archivos=archivos, icon="recursos/icono.svg"))
    assert sdk_gestor_nativo.icono(sdk_gestor_nativo.instalados()["motor"]) is None


@pytest.mark.parametrize("icon", ["recursos/no_esta.png", "engines/motor.exe", "../fuera.png", 5, ["a.png"], ""],
                         ids=["fuera_del_paquete", "no_imagen", "ruta_escapa", "numero", "lista", "vacio"])
def test_nativo_rechaza_icon_invalido(datos, tmp_path, icon):  # noqa: F811
    with pytest.raises(ValueError):
        sdk_gestor_nativo.instalar(_paquete(tmp_path, icon=icon))


def _como_la_tarjeta(pixmap):
    """El pixmap tal como lo devuelve una QLabel (tamaño lógico), para comparar con el de una tarjeta."""
    etiqueta = QLabel()
    etiqueta.setPixmap(pixmap)
    return etiqueta.pixmap()


def test_tarjeta_dibuja_el_icono_propio_y_cae_al_generico(app_plugins, monkeypatch, tmp_path):  # noqa: F811
    monkeypatch.setattr(sdk, "entry_points", lambda **_: [])
    sdk.instalar_plugin(_con_icono(tmp_path, {"omnicad_plugin_prueba/icono.png": _png(32)}))
    archivos = {"engines/motor.exe": b"motor", "LICENSES/motor.txt": b"MIT", "recursos/icono.svg": _SVG}
    sdk_gestor_nativo.instalar(_paquete(tmp_path, archivos=archivos, icon="recursos/icono.svg"))
    generico = _como_la_tarjeta(dialogo_plugins.pixmap_plugin(None)).toImage()
    dlg = DialogoPlugins()
    dlg.show()
    QApplication.processEvents()
    propio, nativo = dlg._tarjetas["prueba"].icono.pixmap(), dlg._tarjetas["motor"].icono.pixmap()
    assert propio.toImage() != generico and nativo.toImage() != generico
    assert propio.size() == nativo.size() == generico.size()                                  # mismo lugar en la tarjeta
    assert propio.toImage().pixelColor(propio.width() // 2, propio.height() // 2).red() > 150   # el rojo del PNG
    assert nativo.toImage().pixelColor(nativo.width() // 2, nativo.height() // 2).alpha() > 0   # el SVG dibujó algo
    dlg.close()
    for roto in (("png", b"no es png"), ("svg", b"<svg")):                                     # roto → genérico
        assert _como_la_tarjeta(dialogo_plugins.pixmap_plugin(roto)).toImage() == generico
