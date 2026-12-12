# -*- coding: utf-8 -*-
"""P-397 · Personalización por plugin (SDK 1.37 y 1.38): temas de color y submenús de la cinta, con el ejemplo
20_personalizar, por MCP/CLI y en la ventana."""
import os
import struct
import zlib

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication, QToolButton  # noqa: E402

from omnicad import api, sdk, sdk_recarga  # noqa: E402
from omnicad.api import cinta_personal as cp  # noqa: E402
from omnicad.timeline.documento import Documento  # noqa: E402
from omnicad.ui import temas  # noqa: E402
from omnicad.ui.comandos import CATALOGO, POR_TIPO, registrar  # noqa: E402
from omnicad.ui.comandos.plugins import crear_comando  # noqa: E402
from omnicad.ui.preferencias import Preferencias  # noqa: E402
from omnicad.ui.ventana import VentanaPrincipal  # noqa: E402

from test_sdk_ejemplos import activar  # noqa: E402,F401
from test_sdk_operaciones import entorno  # noqa: E402,F401

TEMA = "plugin_estilo__papel"
CAJA, ESFERA = "plugin_estilo__caja", "plugin_estilo__esfera"


@pytest.fixture
def ajustes(tmp_path, monkeypatch):
    monkeypatch.setenv("OMNICAD_AJUSTES_INI", str(tmp_path / "a.ini"))
    return QSettings(str(tmp_path / "a.ini"), QSettings.IniFormat)


@pytest.fixture(autouse=True)
def aislados(monkeypatch):
    """Lo que declara un plugin se vacía al terminar cada prueba."""
    monkeypatch.setattr(temas, "PLUGINS", {})
    monkeypatch.setattr(sdk, "MENUS", {})
    monkeypatch.setattr(sdk, "ICONOS", {})


@pytest.fixture
def estilo(activar, monkeypatch):  # noqa: F811
    """El ejemplo 20 cargado y publicado en los catálogos, como al arrancar la app."""
    activar("20_personalizar")
    for tipo in (CAJA, ESFERA):
        monkeypatch.setitem(cp.COMANDOS, tipo, (sdk.COMANDOS_VISUALES[tipo][0].ETIQUETA, ""))


def _llamar(herramienta, **args):
    respuesta = api.llamar(api.Sesion(), herramienta, args)
    assert respuesta["ok"], respuesta
    return respuesta["result"]


# ---------------------------------------------------------------- temas (SDK 1.37)

def test_el_tema_del_plugin_se_lista_se_elige_y_se_resuelve(estilo, ajustes):
    fila = next(t for t in _llamar("list_themes")["themes"] if t["theme"] == TEMA)
    assert fila["source"] == "plugin" and fila["name"] == "Papel cálido" and fila["colors"]["fondo"] == "#f1ebde"
    assert {t["source"] for t in _llamar("list_themes")["themes"]} == {"system", "builtin", "plugin"}
    assert _llamar("set_theme", theme=TEMA) == {"theme": TEMA}
    assert _llamar("list_themes")["current"] == TEMA
    tema, avisos = temas.resolver(TEMA)
    base = temas.INCLUIDOS["claro_moderno"]["colores"]
    assert avisos == [] and tema["nombre"] == "Papel cálido" and tema["colores"]["fondo"] == "#f1ebde"
    assert tema["colores"]["texto"] == base["texto"] and tema["colores"]["acento"] == "#9a4a00"      # lo no nombrado: la base
    assert temas.existe(TEMA) and (TEMA, "Papel cálido (estilo)", False) in temas.disponibles()[0]
    assert "#f1ebde" in temas.generar_qss(tema["colores"])


def test_sacar_el_plugin_devuelve_la_app_al_tema_de_fabrica(estilo):
    sdk_recarga._quitar("estilo")
    assert temas.PLUGINS == {} and sdk.MENUS == {} and not temas.existe(TEMA)
    tema, avisos = temas.resolver(TEMA)
    assert tema["clave"] == temas.DEFECTO and "No se encontró el tema" in avisos[0]
    respuesta = api.llamar(api.Sesion(), "set_theme", {"theme": TEMA})
    assert not respuesta["ok"] and respuesta["error_kind"] == "INVALID_ARGUMENTS"


@pytest.mark.parametrize("base, colores, mensaje", [
    ("nada", {"fondo": "#ffffff"}, "la base"),
    ("claro_moderno", {"colorin": "#ffffff"}, "no existe"),
    ("claro_moderno", {"fondo": "rojo"}, "no es un color"),
    ("claro_moderno", {"texto": "#f1f5f9"}, "se lee mal"),
])
def test_un_tema_mal_hecho_impide_cargar_el_plugin(base, colores, mensaje):
    plugin = sdk.Plugin(1)
    plugin.tema("malo", "Malo", colores, base=base)
    with pytest.raises(ValueError, match=mensaje):
        sdk._validar_temas(plugin, "prueba")


@pytest.mark.parametrize("nombre, titulo, colores, mensaje", [
    ("Mal Nombre", "T", {"fondo": "#fff"}, "Nombre de tema"),
    ("t", "", {"fondo": "#fff"}, "título"),
    ("t", "x" * 41, {"fondo": "#fff"}, "título"),
    ("t", "T", {}, "al menos un color"),
    ("t", "T", ["#fff"], "al menos un color"),
])
def test_declarar_un_tema_mal_falla_al_escribirlo(nombre, titulo, colores, mensaje):
    with pytest.raises(ValueError, match=mensaje):
        sdk.Plugin(1).tema(nombre, titulo, colores)


def test_dos_temas_con_el_mismo_nombre_se_rechazan():
    plugin = sdk.Plugin(1)
    plugin.tema("t", "T", {"acento": "#9a4a00"})
    with pytest.raises(ValueError, match="repetido"):
        plugin.tema("t", "Otro", {"acento": "#9a4a00"})


def test_un_plugin_solo_de_tema_carga_y_si_algo_falla_no_deja_nada(entorno, monkeypatch):  # noqa: F811
    for nombre in ("CARGADOS", "ERRORES_CARGA", "COMANDOS_VISUALES", "UBICACIONES", "VISTAS"):
        monkeypatch.setattr(sdk, nombre, {})
    _registro, _catalogo, cargar = entorno
    bueno = sdk.Plugin(1)
    bueno.tema("t", "T", {"acento": "#9a4a00"}, base="claro_moderno")
    cargar(bueno)
    assert list(temas.PLUGINS) == ["plugin_prueba__t"] and sdk.ERRORES_CARGA == {}
    temas.PLUGINS.clear()
    sdk.CARGADOS.clear()
    malo = sdk.Plugin(1)
    malo.tema("t", "T", {"acento": "#9a4a00"}, base="claro_moderno")
    malo.menu("m", "M", ["no_existe"])
    cargar(malo)
    assert temas.PLUGINS == {} and sdk.MENUS == {} and "no_existe" in sdk.ERRORES_CARGA["prueba"]


# ---------------------------------------------------------------- submenús (SDK 1.38)

def _plugin_con(*menus):
    plugin = sdk.Plugin(1)
    for nombre, titulo, herramientas, kw in menus:
        plugin.menu(nombre, titulo, herramientas, **kw)
    return plugin


COMANDOS = {"plugin_prueba__a": object(), "plugin_prueba__b": object()}


def test_un_menu_resuelve_los_nombres_locales_y_los_tipos_completos():
    plugin = _plugin_con(("m", "Mi menú", ["a", "plugin_prueba__b"], {"pestana": "SÓLIDO", "grupo": "CREAR"}))
    assert sdk._validar_menus(plugin, "prueba", COMANDOS) == {
        "plugin_prueba__m": {"plugin": "prueba", "titulo": "Mi menú", "seccion": "SÓLIDO/CREAR",
                             "herramientas": ("plugin_prueba__a", "plugin_prueba__b")}}


@pytest.mark.parametrize("menus, mensaje", [
    ([("m", "M", ["nada"], {})], "no es un comando"),
    ([("m", "M", ["a"], {}), ("n", "N", ["a"], {})], "ya está en el menú"),
    ([("m", "M", ["a"], {"pestana": "SÓLIDO", "grupo": "NO EXISTE"})], "no existe la sección"),
    ([("m", "M", ["a"], {"pestana": "BOCETO", "grupo": "CREAR"})], "no existe la sección"),
    ([("m", "M", ["a"], {"pestana": "SÓLIDO", "grupo": "FAVORITAS"})], "no existe la sección"),
])
def test_un_menu_mal_hecho_impide_cargar_el_plugin(menus, mensaje):
    with pytest.raises(ValueError, match=mensaje):
        sdk._validar_menus(_plugin_con(*menus), "prueba", COMANDOS)


@pytest.mark.parametrize("args, mensaje", [
    (("Mal Menu", "M", ["a"]), "Nombre de menú"),
    (("m", " ", ["a"]), "título"),
    (("m", "M", []), "al menos una"),
    (("m", "M", "a"), "al menos una"),
])
def test_declarar_un_menu_mal_falla_al_escribirlo(args, mensaje):
    with pytest.raises(ValueError, match=mensaje):
        sdk.Plugin(1).menu(*args)


def test_el_catalogo_dice_en_que_submenu_esta_cada_herramienta(estilo, ajustes):
    todas = {f["tool"]: f for f in _llamar("list_tool_catalog", source="estilo")["tools"]}
    for tipo in (CAJA, ESFERA):
        assert todas[tipo]["submenu"] == "Formas de prueba" and todas[tipo]["menu"] == "UTILIDADES/COMPLEMENTOS"
    nativa = _llamar("list_tool_catalog", query="extruir")["tools"][0]
    assert nativa["submenu"] is None


# ---------------------------------------------------------------- paquetes de íconos (SDK 1.39)

PAQUETE = "plugin_estilo__formas"


def _png(lado=16, pixel=b"\x20\x80\xc0\xff"):
    """Un PNG cuadrado y liso, el mínimo que acepta el SDK."""
    def trozo(tipo, datos):
        cuerpo = tipo + datos
        return struct.pack(">I", len(datos)) + cuerpo + struct.pack(">I", zlib.crc32(cuerpo))
    filas = b"".join(b"\x00" + pixel * lado for _ in range(lado))
    return (b"\x89PNG\r\n\x1a\n" + trozo(b"IHDR", struct.pack(">IIBBBBB", lado, lado, 8, 6, 0, 0, 0))
            + trozo(b"IDAT", zlib.compress(filas)) + trozo(b"IEND", b""))


def test_el_paquete_de_iconos_se_lista_y_se_elige(estilo, ajustes):
    filas = {p["pack"]: p for p in _llamar("list_icon_packs")["packs"]}
    assert filas[""]["current"] is True and filas[PAQUETE]["plugin"] == "estilo"
    assert filas[PAQUETE]["icons"] == ["extruir", "revolucion", "vaciado"]
    assert _llamar("set_icon_pack", pack=PAQUETE) == {"pack": PAQUETE}
    assert ajustes.value("cinta/iconos") == PAQUETE
    assert {p["pack"]: p["current"] for p in _llamar("list_icon_packs")["packs"]}[PAQUETE] is True
    _llamar("set_icon_pack", pack="")
    assert ajustes.value("cinta/iconos") == ""


def test_elegir_un_paquete_que_no_existe_falla(estilo, ajustes):
    respuesta = api.llamar(api.Sesion(), "set_icon_pack", {"pack": "plugin_nada__x"})
    assert not respuesta["ok"] and respuesta["error_kind"] == "INVALID_ARGUMENTS"


def test_sacar_el_plugin_quita_su_paquete(estilo):
    sdk_recarga._quitar("estilo")
    assert [p["pack"] for p in _llamar("list_icon_packs")["packs"]] == [""]


@pytest.mark.parametrize("mapa, mensaje", [
    ({"no_es_un_comando": "caja"}, "no es un comando de fábrica"),
    ({"plugin_prueba__a": "caja"}, "no es un comando de fábrica"),
    ({"extruir": b"no es un png"}, "PNG cuadrado"),
    ({"extruir": 5}, "PNG cuadrado"),
    ({"extruir": b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\rIHDR" + (200).to_bytes(4, "big") * 2 + b"\x08\x06\x00\x00\x00"}, "PNG cuadrado"),
])
def test_un_paquete_mal_hecho_impide_cargar_el_plugin(mapa, mensaje):
    plugin = sdk.Plugin(1)
    plugin.iconos("p", "P", mapa)
    with pytest.raises(ValueError, match=mensaje):
        sdk._validar_iconos(plugin, "prueba")


def test_un_paquete_con_png_valido_se_acepta():
    plugin = sdk.Plugin(1)
    plugin.iconos("p", "P", {"extruir": _png(), "vaciado": "esfera"})
    assert sdk._validar_iconos(plugin, "prueba")["plugin_prueba__p"]["iconos"]["vaciado"] == "esfera"


@pytest.mark.parametrize("args, mensaje", [
    (("Mal Nombre", "P", {"extruir": "caja"}), "Nombre de paquete"),
    (("p", " ", {"extruir": "caja"}), "título"),
    (("p", "P", {}), "al menos un ícono"),
    (("p", "P", ["extruir"]), "al menos un ícono"),
])
def test_declarar_un_paquete_mal_falla_al_escribirlo(args, mensaje):
    with pytest.raises(ValueError, match=mensaje):
        sdk.Plugin(1).iconos(*args)


def test_el_espacio_de_trabajo_lleva_el_paquete_y_avisa_si_falta_su_plugin(estilo, ajustes):
    from omnicad.api import espacio_trabajo
    ajustes.setValue("cinta/iconos", PAQUETE)
    assert espacio_trabajo.exportar(ajustes)["iconos"] == PAQUETE
    cambios, avisos, _propio = espacio_trabajo.leer({"omnicad_espacio": 1, "iconos": PAQUETE})
    assert cambios["cinta/iconos"] == PAQUETE and avisos == []
    cambios, avisos, _propio = espacio_trabajo.leer({"omnicad_espacio": 1, "iconos": "plugin_otro__x"})
    assert "cinta/iconos" not in cambios and "íconos" in avisos[0]


# ---------------------------------------------------------------- la cinta

@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def ventana(qapp, estilo, ajustes, monkeypatch, tmp_path):
    for tipo in (CAJA, ESFERA):
        clase = crear_comando(tipo, sdk.COMANDOS_VISUALES[tipo])
        monkeypatch.setitem(CATALOGO, tipo, clase)
        monkeypatch.setitem(POR_TIPO, tipo, clase)
        registrar(clase)
    v = VentanaPrincipal(Documento(), prefs=Preferencias(QSettings(str(tmp_path / "a.ini"), QSettings.IniFormat)))
    v.resize(1500, 900)
    v.show()
    qapp.processEvents()
    yield v
    v.doc.modificado = False
    v.close()
    v.deleteLater()
    qapp.processEvents()


def _menu_de(v, seccion):
    boton = next(b for b in v.cinta.findChildren(QToolButton) if b.property("seccion_cinta") == seccion)
    return boton.menu()


def _claves(menu):
    return [a.property("clave") for a in menu.actions() if a.property("clave")]


def _submenu(menu, titulo):
    return next(a.menu() for a in menu.actions() if a.menu() is not None and a.text() == titulo)


def test_la_cinta_muestra_el_submenu_y_no_deja_las_herramientas_sueltas(ventana):
    menu = _menu_de(ventana, "UTILIDADES/COMPLEMENTOS")
    assert CAJA not in _claves(menu) and ESFERA not in _claves(menu)
    assert _claves(_submenu(menu, "Formas de prueba")) == [CAJA, ESFERA]


def test_ocultar_una_herramienta_la_saca_del_submenu_y_ocultar_todas_lo_saca(ventana):
    _llamar("set_tool_visibility", tools=[CAJA], visible=False)
    ventana.prefs.q.sync()
    ventana.aplicar_preferencias()
    assert _claves(_submenu(_menu_de(ventana, "UTILIDADES/COMPLEMENTOS"), "Formas de prueba")) == [ESFERA]
    _llamar("set_tool_visibility", tools=[ESFERA], visible=False)
    ventana.prefs.q.sync()
    ventana.aplicar_preferencias()
    assert all(a.text() != "Formas de prueba" for a in _menu_de(ventana, "UTILIDADES/COMPLEMENTOS").actions())


def test_el_paquete_cambia_los_iconos_de_la_cinta_y_se_devuelven(ventana, monkeypatch):
    from omnicad.ui.iconos import icono
    acciones = ventana.acciones
    fabrica = {c: acciones[c].icon().cacheKey() for c in ("extruir", "revolucion", "vaciado", "mover_copiar")}
    _llamar("set_icon_pack", pack=PAQUETE)
    ventana.prefs.q.sync()
    ventana.aplicar_preferencias()
    assert acciones["extruir"].icon().cacheKey() == icono("cilindro").cacheKey()
    assert acciones["vaciado"].icon().cacheKey() == icono("esfera").cacheKey()
    assert acciones["mover_copiar"].icon().cacheKey() == fabrica["mover_copiar"]          # lo que no nombra no cambia
    _llamar("set_icon_pack", pack="")
    ventana.prefs.q.sync()
    ventana.aplicar_preferencias()
    assert {c: acciones[c].icon().cacheKey() for c in fabrica} == fabrica


def test_un_png_del_paquete_se_dibuja_en_el_boton(ventana, monkeypatch):
    monkeypatch.setitem(sdk.ICONOS, "plugin_estilo__png", {"plugin": "estilo", "titulo": "PNG", "iconos": {"extruir": _png()}})
    ventana.aplicar_iconos("plugin_estilo__png")
    pm = ventana.acciones["extruir"].icon().pixmap(28, 28)
    assert not pm.isNull() and pm.toImage().pixelColor(14, 14).alpha() > 0
    ventana.aplicar_iconos("")
    assert ventana.acciones["extruir"].icon().cacheKey() != ventana.acciones["vaciado"].icon().cacheKey()


def test_dos_paquetes_con_png_distintos_no_comparten_el_dibujo(ventana, monkeypatch):
    rojo, azul = _png(), _png(pixel=b"\xff\x00\x00\xff")
    for clave, png in (("a", rojo), ("b", azul)):
        monkeypatch.setitem(sdk.ICONOS, f"plugin_estilo__{clave}", {"plugin": "estilo", "titulo": clave, "iconos": {"extruir": png}})
    ventana.aplicar_iconos("plugin_estilo__a")
    antes = ventana.acciones["extruir"].icon().pixmap(28, 28).toImage().pixelColor(14, 14).name()
    ventana.aplicar_iconos("plugin_estilo__b")
    assert ventana.acciones["extruir"].icon().pixmap(28, 28).toImage().pixelColor(14, 14).name() != antes
