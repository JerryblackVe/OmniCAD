"""P-507 · SDK 1.44: campos «carpeta» y «varios» (archivos) de una acción y `sdk.recorrer_documentos`, con el plugin de
prueba `plugins_prueba/recorrer_documentos`. Los .omnicad son de verdad: se abren, se cambian y se vuelven a leer."""
import os
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication, QFileDialog  # noqa: E402

from omnicad import api, sdk, sdk_permisos  # noqa: E402
from omnicad.timeline.documento import Documento  # noqa: E402
from omnicad.ui.comandos import CATALOGO  # noqa: E402
from omnicad.ui.comandos.plugins import crear_comando  # noqa: E402
from omnicad.ui.preferencias import Preferencias  # noqa: E402
from omnicad.ui.ventana import VentanaPrincipal  # noqa: E402
import test_sdk_ejemplos  # noqa: E402

activar = test_sdk_ejemplos.activar
CARPETA = str(Path(__file__).parent / "plugins_prueba" / "recorrer_documentos")
CONTAR, MARCAR = "plugin_recorrer__contar", "plugin_recorrer__marcar"


def _documento(ruta, cajas):
    """Un .omnicad con `cajas` cuerpos."""
    s = api.Sesion()
    for i in range(cajas):
        assert api.llamar(s, "create_box", {"length": 5 + i, "width": 5, "height": 5})["ok"]
    s.guardar(ruta)
    return str(ruta)


def _cuerpos(ruta):
    s = api.Sesion()
    s.abrir(ruta)
    return len(s.doc.estado_final.cuerpos)


@pytest.fixture
def carpeta(tmp_path):
    datos = tmp_path / "docs"
    datos.mkdir()
    _documento(datos / "a.omnicad", 1)
    _documento(datos / "b.omnicad", 0)
    (datos / "roto.omnicad").write_bytes(b"esto no es un zip")
    (datos / "nota.txt").write_text("no es un documento")
    return datos


# ---------------------------------------------------------------- recorrer_documentos (sin plugin)

def test_recorre_la_carpeta_en_orden_y_un_documento_roto_no_frena_a_los_demas(carpeta):
    r = sdk.recorrer_documentos(carpeta, lambda s, ruta: len(s.doc.estado_final.cuerpos))
    assert [Path(x["path"]).name for x in r] == ["a.omnicad", "b.omnicad", "roto.omnicad"]      # nota.txt no cuenta
    assert [x["ok"] for x in r] == [True, True, False] and [x.get("result") for x in r[:2]] == [1, 0]
    assert r[2]["error"] and len(r[2]["error"]) <= 200


def test_la_falla_de_la_funcion_queda_en_su_documento_y_no_se_guarda(carpeta):
    def mala(s, ruta):
        api.llamar(s, "create_box", {"length": 9, "width": 9, "height": 9})
        raise RuntimeError("se rompió")
    a = carpeta / "a.omnicad"
    r = sdk.recorrer_documentos([str(a)], mala, guardar=True)
    assert r == [{"path": str(a), "ok": False, "error": "se rompió"}] and _cuerpos(str(a)) == 1


def test_con_guardar_el_cambio_queda_en_el_archivo_y_sin_guardar_no(carpeta):
    a = str(carpeta / "a.omnicad")

    def agregar(s, ruta):
        api.llamar(s, "create_box", {"length": 9, "width": 9, "height": 9})
    assert sdk.recorrer_documentos([a], agregar)[0]["ok"] and _cuerpos(a) == 1
    assert sdk.recorrer_documentos([a], agregar, guardar=True)[0]["ok"] and _cuerpos(a) == 2


def test_tope_de_documentos_y_carpeta_que_no_existe(carpeta, monkeypatch):
    monkeypatch.setattr(sdk, "TOPE_VARIOS", 2)
    r = sdk.recorrer_documentos(carpeta, lambda s, r: None)
    assert len(r) == 3 and "primeros 2" in r[-1]["error"] and not r[-1]["ok"]          # 3 documentos, tope 2
    with pytest.raises(ValueError, match="carpeta"):
        sdk.recorrer_documentos(carpeta / "no_existe", lambda s, r: None)
    with pytest.raises(ValueError, match="carpeta"):
        sdk.recorrer_documentos("relativa", lambda s, r: None)


def test_usar_recorrer_documentos_pide_el_permiso_de_archivos():
    assert [p["key"] for p in sdk_permisos._permisos_de(["sdk.recorrer_documentos(c, f)"])] == ["archivos"]
    assert sdk_permisos._permisos_de(["x = 1"]) == []


# ---------------------------------------------------------------- la declaración
# (que en un paso no valen, está en test_sdk_campos._MALOS)

@pytest.mark.parametrize("modo,defecto", [("carpeta", "algo"), ("varios", ""), ("varios", ["x"]), ("otro", "")])
def test_el_valor_de_fabrica_de_carpeta_y_varios_es_vacio(modo, defecto):
    plugin = sdk.Plugin(sdk.VERSION_API)
    plugin.accion("a", "A", [("c", "C", "archivo", {"modo": modo})], ayuda="x", valores={"c": defecto})(lambda s, v: None)
    with pytest.raises(ValueError, match="no coincide"):
        sdk._validar_acciones(plugin, "prueba", set())


@pytest.mark.parametrize("modo,defecto", [("carpeta", ""), ("varios", [])])
def test_carpeta_y_varios_con_su_valor_de_fabrica_valen_en_una_accion(modo, defecto):
    plugin = sdk.Plugin(sdk.VERSION_API)
    plugin.accion("a", "A", [("c", "C", "archivo", {"modo": modo})], ayuda="x", valores={"c": defecto})(lambda s, v: None)
    assert sdk._validar_acciones(plugin, "prueba", set())


# ---------------------------------------------------------------- por MCP y CLI

def test_contar_por_la_api_recorre_la_carpeta_sin_tocar_el_diseno(activar, carpeta):
    activar(CARPETA)
    sesion = api.Sesion()
    r = api.llamar(sesion, CONTAR, {"values": {"carpeta": str(carpeta)}})
    assert r["ok"], r
    docs = r["result"]["result"]["documentos"]
    assert [(Path(d["path"]).name, d["ok"], d.get("result")) for d in docs[:2]] == [("a.omnicad", True, 1), ("b.omnicad", True, 0)]
    assert docs[2]["ok"] is False and not sesion.doc.operaciones            # el diseño de la sesión ni se enteró


def test_marcar_varios_documentos_los_cambia_y_los_guarda(activar, carpeta):
    activar(CARPETA)
    sesion = api.Sesion()
    a, b = str(carpeta / "a.omnicad"), str(carpeta / "b.omnicad")
    r = api.llamar(sesion, MARCAR, {"values": {"archivos": [a, b]}})
    assert r["ok"], r
    docs = r["result"]["result"]["documentos"]
    assert [d["ok"] for d in docs] == [True, True], docs
    assert (_cuerpos(a), _cuerpos(b)) == (2, 1) and not sesion.doc.operaciones


@pytest.mark.parametrize("valor,texto", [
    (["no_existe.omnicad"], "ruta completa"),          # relativa
    ([str(Path.cwd().anchor + "esto/no/existe.omnicad")], "no existe"),      # absoluta en esta plataforma (B-1300)
    ("a.omnicad", "Valor inválido"),                   # no es una lista
    ([], "Valor inválido"),                            # sin elegir
    ([1], "lista de rutas"),
])
def test_varios_rechaza_lo_que_no_es_una_lista_de_archivos_que_existen(activar, valor, texto):
    activar(CARPETA)
    r = api.llamar(api.Sesion(), MARCAR, {"values": {"archivos": valor}})
    assert not r["ok"] and r["error_kind"] == "INVALID_ARGUMENTS" and texto in r["mensaje"]


def test_varios_rechaza_mas_de_los_permitidos_y_carpeta_rechaza_un_archivo(activar, carpeta, monkeypatch):
    activar(CARPETA)
    monkeypatch.setattr(sdk, "TOPE_VARIOS", 1)
    a, b = str(carpeta / "a.omnicad"), str(carpeta / "b.omnicad")
    r = api.llamar(api.Sesion(), MARCAR, {"values": {"archivos": [a, b]}})
    assert not r["ok"] and "hasta 1 archivos" in r["mensaje"]
    r = api.llamar(api.Sesion(), CONTAR, {"values": {"carpeta": a}})            # un archivo no es una carpeta
    assert not r["ok"] and "no existe" in r["mensaje"]
    r = api.llamar(api.Sesion(), CONTAR, {"values": {"carpeta": ""}})
    assert not r["ok"] and "Valor inválido" in r["mensaje"]


def test_la_ayuda_de_la_accion_cuenta_que_espera_cada_campo(activar):
    activar(CARPETA)
    herramientas = {t["nombre"]: t for t in api.catalogo()}
    assert "carpeta que existe" in herramientas[CONTAR]["descripcion"]
    assert "lista de rutas completas de archivos que existen" in herramientas[MARCAR]["descripcion"]


# ---------------------------------------------------------------- la tarjeta

@pytest.fixture
def ventana(activar, monkeypatch, tmp_path):
    activar(CARPETA)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "datos"))
    monkeypatch.setenv("OMNICAD_PREAJUSTES", str(tmp_path / "preajustes.json"))
    monkeypatch.setenv("OMNICAD_AJUSTES_INI", str(tmp_path / "p.ini"))
    for tipo, declaracion in sdk.COMANDOS_VISUALES.items():
        monkeypatch.setitem(CATALOGO, tipo, crear_comando(tipo, declaracion))
    app = QApplication.instance() or QApplication([])
    v = VentanaPrincipal(Documento(), prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.resize(1100, 750)
    v.show()
    app.processEvents()
    yield v
    v.doc.modificado = False
    v.close()


def test_la_tarjeta_elige_carpeta_y_varios_archivos_y_los_corre(ventana, carpeta, monkeypatch):
    a, b = str(carpeta / "a.omnicad"), str(carpeta / "b.omnicad")
    panel = ventana.ejecutar_comando(CATALOGO[MARCAR]())
    QApplication.processEvents()
    boton = panel.widgets["archivos"]
    assert boton.text() == "Elegir archivos…" and not panel.valores["archivos"]
    monkeypatch.setattr(QFileDialog, "getOpenFileNames", lambda *_a, **_k: ([], ""))      # cancelar no cambia nada
    boton.click()
    assert panel.valores["archivos"] == [] and boton.text() == "Elegir archivos…"
    monkeypatch.setattr(QFileDialog, "getOpenFileNames", lambda *_a, **_k: ([a, b], ""))
    boton.click()
    assert panel.valores["archivos"] == [os.path.normpath(a), os.path.normpath(b)]
    assert boton.text() == "2 archivo(s)" and os.path.basename(a) in boton.toolTip()
    panel.aceptar()
    QApplication.processEvents()
    assert ventana.panel is None and (_cuerpos(a), _cuerpos(b)) == (2, 1)
    assert not ventana.doc.estado_final.cuerpos      # el diseño abierto, intacto


def test_la_tarjeta_de_carpeta_muestra_el_nombre_y_no_acepta_una_ruta_que_nadie_eligio(ventana, carpeta, monkeypatch):
    panel = ventana.ejecutar_comando(CATALOGO[CONTAR]())
    QApplication.processEvents()
    boton = panel.widgets["carpeta"]
    assert boton.text() == "Elegir carpeta…"
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *_a, **_k: str(carpeta))
    boton.click()
    assert panel.valores["carpeta"] == os.path.normpath(str(carpeta)) and boton.text() == carpeta.name
    # una ruta que vino con el diseño (nadie la eligió en esta PC) no se lee: el campo avisa con ⚠
    boton.poner("C:/ajena/carpeta")
    assert boton.text().startswith("⚠")


def test_la_tarjeta_no_lee_archivos_de_varios_que_nadie_eligio(ventana, carpeta):
    a = str(carpeta / "a.omnicad")
    panel = ventana.ejecutar_comando(CATALOGO[MARCAR]())
    QApplication.processEvents()
    panel.set_valores({"archivos": [a]})                    # a mano, sin pasar por el diálogo: no está elegido
    QApplication.processEvents()
    assert panel.widgets["archivos"].text().startswith("⚠")
    panel.aceptar()
    QApplication.processEvents()
    assert _cuerpos(a) == 1                              # no se leyó ni se guardó
