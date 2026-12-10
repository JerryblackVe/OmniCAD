"""Formatos de archivo de plugins (P-402): el ejemplo 05 de punta a punta, la ventana y los archivos ajenos."""
import sys
from pathlib import Path

import pytest

from omnicad import api, sdk
from omnicad import sdk_formatos_archivo as formatos
from omnicad.api import registro
from omnicad.io_archivos import abrir_externo, exportar
from omnicad.nucleo import geometria as geo
from omnicad.timeline import operaciones
from omnicad.timeline.operaciones import OpPrimitiva

EJEMPLO = Path(__file__).resolve().parents[2] / "ejemplos" / "plugins" / "05_formato"
# Tetraedro de 10 mm de lado en los ejes: volumen 10³/6.
TETRAEDRO = "OFF\n# comentario\n4 4 0\n0 0 0\n10 0 0\n0 10 0\n0 0 10\n3 0 2 1\n3 0 1 3\n3 0 3 2\n3 1 2 3\n"


@pytest.fixture
def off(monkeypatch, tmp_path):
    """El ejemplo empaquetado, instalado en una carpeta temporal, autorizado y cargado como al arrancar."""
    monkeypatch.setattr(sdk, "carpeta_datos", lambda: tmp_path)
    for nombre, valor in (("COMANDOS_VISUALES", {}), ("UBICACIONES", {}), ("CARGADOS", {}), ("ERRORES_CARGA", {}),
                          ("_MANEJADORES", {e: [] for e in sdk.EVENTOS})):
        monkeypatch.setattr(sdk, nombre, valor)
    monkeypatch.setattr(formatos, "REGISTRADOS", {})
    monkeypatch.delenv("OMNICAD_PLUGINS", raising=False)
    paquete = api.llamar(api.Sesion(), "pack_plugin", {"folder": str(EJEMPLO), "output": str(tmp_path / "dist")})
    assert paquete["ok"], paquete
    revisado = api.llamar(api.Sesion(), "check_plugin_package", {"path": paquete["result"]["path"]})
    assert revisado["ok"], revisado
    sdk.guardar_autorizados([sdk.instalar_plugin(paquete["result"]["path"])])
    sdk._cargar_plugins(registro.herramienta, registro._CATALOGO, operaciones)
    assert sdk.ERRORES_CARGA == {} and "off" in sdk.CARGADOS
    yield tmp_path
    sys.modules.pop("omnicad_plugin_off", None)


def _ok(sesion, nombre, **args):
    respuesta = api.llamar(sesion, nombre, args)
    assert respuesta["ok"], respuesta
    return respuesta["result"]


def _volumen(doc):
    return sum(c.forma.volumen() if c.tipo == "malla" else geo.volumen(c.forma)
               for c in doc.estado_final.cuerpos.values())


def test_exportar_abrir_e_insertar_por_mcp_y_cli(off):
    sesion = api.Sesion()
    sesion.doc.agregar(OpPrimitiva(sesion.doc.nuevo_id(), "Caja", forma="caja", largo="10", ancho="20", alto="30"))
    ruta = off / "caja.off"
    assert _ok(sesion, "export", path=str(ruta))["format"] == "off"
    assert ruta.read_text(encoding="utf-8").startswith("OFF\n")

    abierta = api.Sesion()
    _ok(abierta, "open_document", path=str(ruta))
    assert [c.tipo for c in abierta.doc.estado_final.cuerpos.values()] == ["malla"]
    assert _volumen(abierta.doc) == pytest.approx(6000)
    assert _ok(abierta, "insert_file", path=str(ruta))["type"] == "insertar_malla"
    assert _volumen(abierta.doc) == pytest.approx(12000)
    _ok(abierta, "export", path=str(off / "mallas.off"))          # también exporta cuerpos de malla

    plugin = next(p for p in _ok(sesion, "list_plugins")["plugins"] if p["id"] == "off")
    assert plugin["formats"] == [{"extension": ".off", "label": "Malla OFF", "import": True, "export": True}]


def test_el_diseno_se_abre_sin_el_plugin(off, monkeypatch):
    (off / "t.off").write_text(TETRAEDRO, encoding="utf-8")
    sesion = api.Sesion()
    _ok(sesion, "open_document", path=str(off / "t.off"))
    _ok(sesion, "save_document", path=str(off / "t.omnicad"))
    monkeypatch.setattr(formatos, "REGISTRADOS", {})
    otra = api.Sesion()
    _ok(otra, "open_document", path=str(off / "t.omnicad"))
    assert _volumen(otra.doc) == pytest.approx(1000 / 6)
    assert not api.llamar(otra, "open_document", {"path": str(off / "t.off"), "discard": True})["ok"]


@pytest.mark.parametrize("texto", [
    "", "NOFF\n", "OFF\n", "OFF\n999999999999 1 0\n", "OFF\n3 1 0\n0 0 0\n1 0 0\n0 1 0\n3 0 1 7\n",
    "OFF\n3 1 0\n0 0 nan\n1 0 0\n0 1 0\n3 0 1 2\n", "OFF\n3 1 0\n0 0 0\n1 0 0\n0 1 0\n3 0 1\n"])
def test_un_archivo_roto_se_rechaza_sin_cambiar_el_documento(off, texto):
    ruta = off / "roto.off"
    ruta.write_text(texto, encoding="utf-8")
    sesion = api.Sesion()
    for herramienta in ("open_document", "insert_file"):
        respuesta = api.llamar(sesion, herramienta, {"path": str(ruta)})
        assert not respuesta["ok"] and "off" in respuesta["mensaje"], respuesta
    assert not sesion.doc.operaciones


def test_tope_de_tamano_antes_de_llamar_al_plugin(off, monkeypatch):
    from omnicad.io_archivos import proyecto
    monkeypatch.setattr(proyecto, "TOPE_MIEMBRO_ZIP", 10)
    (off / "t.off").write_text(TETRAEDRO, encoding="utf-8")
    with pytest.raises(abrir_externo.ErrorAbrir, match="tope"):
        abrir_externo.documento_desde_archivo(off / "t.off")


def test_formas_de_opencascade_entran_como_operacion_base(off):
    # Un compuesto con un sólido y una cara suelta: la cara no se pierde.
    forma = geo.compuesto([geo.caja(10, 10, 10), geo.caras(geo.caja(5, 5, 5))[0]])
    formatos.REGISTRADOS[".bloque"] = formatos.Formato("x", ".bloque", "Bloque", lambda _d: forma, None)
    (off / "a.bloque").write_bytes(b"x")
    doc, _avisos = abrir_externo.documento_desde_archivo(off / "a.bloque")
    cuerpos = list(doc.estado_final.cuerpos.values())
    assert doc.operaciones[0].TIPO == "operacion_base" and [c.tipo for c in cuerpos] == ["solido", "superficie"]
    assert geo.volumen(cuerpos[0].forma) == pytest.approx(1000)


def test_exportar_que_falla_no_pisa_el_archivo(off):
    formatos.REGISTRADOS[".mal"] = formatos.Formato("x", ".mal", "Mal", None, lambda _c: 1 / 0)
    ruta = off / "a.mal"
    ruta.write_text("lo de antes", encoding="utf-8")
    sesion = api.Sesion()
    sesion.doc.agregar(OpPrimitiva(sesion.doc.nuevo_id(), "Caja", forma="caja"))
    cuerpos = list(sesion.doc.estado_final.cuerpos.values())
    with pytest.raises(exportar.ErrorExportacion, match="ZeroDivisionError|division"):
        exportar.exportar(cuerpos, ruta)
    assert ruta.read_text(encoding="utf-8") == "lo de antes"


@pytest.mark.parametrize("extension, etiqueta", [(".stl", "Mía"), (".omnicad", "Mía"), (".dxf", "Mía"),
                                                 ("off", "Mía"), (".OFF", "Mía"), (".ok", "Con (paréntesis)")])
def test_declaraciones_invalidas(extension, etiqueta):
    with pytest.raises(ValueError):
        sdk.Plugin(1).formato(extension, etiqueta, importar=lambda _d: None)


def test_sin_funciones_y_extension_de_otro_plugin(off):
    with pytest.raises(ValueError):
        sdk.Plugin(1).formato(".ok", "Nada")
    otro = sdk.Plugin(1)
    otro.formato(".off", "Otro", importar=lambda _d: None)
    with pytest.raises(ValueError, match="ya lo agrega"):
        formatos.preparar(otro, "otro")


def test_ventana_abrir_insertar_y_exportar(off, monkeypatch, tmp_path_factory):
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication, QFileDialog

    from omnicad.ui import ventana as v
    from omnicad.ui.preferencias import Preferencias
    QApplication.instance() or QApplication([])
    prefs = Preferencias(QSettings(str(tmp_path_factory.mktemp("prefs") / "p.ini"), QSettings.IniFormat))
    win = v.VentanaPrincipal(prefs=prefs)
    try:
        assert "insertar_de_plugin" in win.acciones
        assert "*.off" in v.filtro_abrir().split(";;")[0] and "Malla OFF (*.off)" in v.filtro_abrir()
        win.doc.agregar(OpPrimitiva(win.doc.nuevo_id(), "Caja", forma="caja", largo="10", ancho="10", alto="10"))
        ruta, pedidos = off / "v.off", []
        monkeypatch.setattr(QFileDialog, "getSaveFileName",
                            lambda *a: pedidos.append(a[3]) or (str(ruta.with_suffix("")), "Malla OFF (*.off)"))
        win.exportar(None)
        assert "Malla OFF (*.off)" in pedidos[0] and ruta.is_file()
        monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a: (str(ruta), ""))
        monkeypatch.setattr(win, "_cambio_aparte", lambda f: f())
        win.insertar_de_plugin()
        assert win.doc.operaciones[-1].TIPO == "insertar_malla" and _volumen(win.doc) == pytest.approx(2000)
    finally:
        win.doc.modificado = False
        win.close()
