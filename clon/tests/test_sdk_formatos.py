"""Formatos de archivo de plugins (P-402): el ejemplo 05 de punta a punta, la ventana y los archivos ajenos."""
import os
import shutil
import sys
import time
from pathlib import Path

import pytest

from omnicad import api, sdk
from omnicad import sdk_formatos_archivo as formatos
from omnicad.api import registro
from omnicad.io_archivos import abrir_externo, exportar
from omnicad.nucleo import aislado
from omnicad.nucleo import geometria as geo
from omnicad.timeline import operaciones
from omnicad.timeline.operaciones import OpPrimitiva

EJEMPLO = Path(__file__).resolve().parents[2] / "clon" / "tests" / "plugins_prueba" / "06_formato"
# Tetraedro de 10 mm de lado en los ejes: volumen 10³/6.
TETRAEDRO = "OFF\n# comentario\n4 4 0\n0 0 0\n10 0 0\n0 10 0\n0 0 10\n3 0 2 1\n3 0 1 3\n3 0 3 2\n3 1 2 3\n"


@pytest.fixture
def off(monkeypatch, tmp_path):
    """El ejemplo empaquetado, instalado en una carpeta temporal, autorizado y cargado como al arrancar."""
    # P-409: el proceso aparte lee los plugins de %LOCALAPPDATA%\\OmniCAD: la misma carpeta que este proceso
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(sdk, "carpeta_datos", lambda: tmp_path / "OmniCAD")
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
    assert plugin["formats"] == [{"extension": ".off", "label": "Malla OFF", "import": True, "export": True,
                                  "export_options": {}}]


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
        sdk.Plugin(2).formato(extension, etiqueta, importar=lambda _d: None)


def test_sin_funciones_y_extension_de_otro_plugin(off):
    with pytest.raises(ValueError):
        sdk.Plugin(2).formato(".ok", "Nada")
    otro = sdk.Plugin(2)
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
        _esperar(lambda: len(win.doc.operaciones) == 2)
        assert win.doc.operaciones[-1].TIPO == "insertar_malla" and _volumen(win.doc) == pytest.approx(2000)
    finally:
        win.doc.modificado = False
        win.close()


# --------------------------------------------------------------- P-409: un importador lento no traba la ventana
# Espera hasta que exista «<carpeta>/seguir»; el archivo trae la carpeta. Anota en qué proceso corrió.
LENTO = """import os
import sys
import time
from pathlib import Path

from omnicad import sdk

plugin = sdk.Plugin(2, sdk_minimo="1.9")


def leer(datos):
    carpeta = Path(os.getcwd())          # su carpeta de trabajo: lo único donde el sistema le deja escribir (P-521)
    (carpeta / "pid").write_text(str(os.getpid()))
    limite = time.monotonic() + 120
    while not (carpeta / "seguir").exists():
        if time.monotonic() > limite:
            raise ValueError("nadie avisó que siga")
        time.sleep(0.01)
    if (carpeta / "solo_ventana").exists() and "PySide6.QtWidgets" not in sys.modules:
        raise ValueError("necesito la ventana")
    if (carpeta / "romper").exists():
        raise ValueError("archivo roto a propósito")
    return [(0, 0, 0), (10, 0, 0), (0, 10, 0), (0, 0, 10)], [(0, 2, 1), (0, 1, 3), (0, 3, 2), (1, 2, 3)]


plugin.formato(".lento", "Lento", importar=leer)
"""


@pytest.fixture
def lento(off):
    """Un plugin cuyo `importar` no termina hasta que la prueba crea «seguir». Devuelve (carpeta, archivo)."""
    fuente = off / "fuente"
    shutil.copytree(EJEMPLO, fuente)
    (fuente / "omnicad_plugin_off.py").unlink()
    (fuente / "omnicad_plugin_lento.py").write_text(LENTO, encoding="utf-8")
    proyecto = (fuente / "pyproject.toml").read_text(encoding="utf-8")
    (fuente / "pyproject.toml").write_text(proyecto.replace("omnicad-plugin-off", "omnicad-plugin-lento")
                                           .replace('off = "omnicad_plugin_off', 'lento = "omnicad_plugin_lento'),
                                           encoding="utf-8")
    paquete = _ok(api.Sesion(), "pack_plugin", folder=str(fuente), output=str(off / "dist_lento"))
    sdk.guardar_autorizados([sdk.instalar_plugin(paquete["path"])])
    sdk._cargar_plugins(registro.herramienta, registro._CATALOGO, operaciones, solo="lento")
    assert "lento" in sdk.CARGADOS, sdk.ERRORES_CARGA
    anfitrion = sdk.CARGADOS["lento"]._anfitrion
    if anfitrion.trabajo.confinamiento["files"] != "enforced":
        pytest.skip("sin confinar, el plugin no trabaja en su carpeta de trabajo: la señal no llega")
    senal = sdk.carpeta_datos() / "plugins_trabajo" / "lento"
    senal.mkdir(parents=True, exist_ok=True)
    ruta = off / "a.lento"
    ruta.write_text("x", encoding="utf-8")
    yield senal, ruta
    (senal / "seguir").touch()     # si la prueba falló a medias, el importador no queda esperando
    sys.modules.pop("omnicad_plugin_lento", None)


def _esperar(condicion, tope=300):
    """Espera a un proceso aparte: con el servidor sin memoria ni CPU (muchas sesiones a la vez) una pasada tardó 150 s,
    así que el tope no es la medida de nada: solo corta una espera que no termina nunca."""
    from PySide6.QtWidgets import QApplication
    limite = time.monotonic() + tope
    while not condicion():
        assert time.monotonic() < limite, "no llegó a tiempo"
        QApplication.processEvents()
        time.sleep(0.01)


@pytest.fixture
def ventana(tmp_path_factory, monkeypatch, lento):
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

    from omnicad.ui import ventana as v
    from omnicad.ui.preferencias import Preferencias
    QApplication.instance() or QApplication([])
    prefs = Preferencias(QSettings(str(tmp_path_factory.mktemp("prefs") / "p.ini"), QSettings.IniFormat))
    win = v.VentanaPrincipal(prefs=prefs)
    win.avisos_de_error = []
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a: (str(lento[1]), ""))
    monkeypatch.setattr(QMessageBox, "critical", lambda *a: win.avisos_de_error.append((a[1], a[2])))
    yield win
    for pestana in win._pestanas:
        pestana.doc.modificado = False
    win.doc.modificado = False
    win.close()


def _barras(win):
    from PySide6.QtWidgets import QProgressDialog
    return [d for d in win.findChildren(QProgressDialog) if d.isVisible()]


def _leido_aparte(senal):
    _esperar(lambda: (senal / "pid").is_file() and (senal / "pid").read_text())
    return int((senal / "pid").read_text()) != os.getpid()


def test_insertar_no_traba_la_ventana_y_lee_en_otro_proceso(ventana, lento):
    senal, _ruta = lento
    ventana.insertar_de_plugin()          # vuelve enseguida: el importador todavía está esperando
    assert _leido_aparte(senal) and ventana.doc.operaciones == [] and len(_barras(ventana)) == 1
    (senal / "seguir").touch()
    _esperar(lambda: ventana.doc.operaciones and not _barras(ventana))
    assert ventana.doc.operaciones[-1].TIPO == "insertar_malla"
    assert _volumen(ventana.doc) == pytest.approx(1000 / 6) and ventana.avisos_de_error == []


def test_cancelar_corta_un_importador_que_no_termina(ventana, lento):
    senal, _ruta = lento
    ventana.insertar_de_plugin()
    assert _leido_aparte(senal)
    (barra,) = _barras(ventana)
    barra.cancel()
    _esperar(lambda: not _barras(ventana), 30)     # sin «seguir»: la barra se va igual
    assert ventana.doc.operaciones == [] and ventana.avisos_de_error == []


def test_insertar_un_archivo_roto_avisa_y_no_cambia_nada(ventana, lento):
    senal, _ruta = lento
    (senal / "romper").touch()
    (senal / "seguir").touch()
    ventana.insertar_de_plugin()
    toast = ventana.area.toast
    _esperar(lambda: not toast.isHidden())
    texto = toast.texto.text()                      # P-410 / UX-9: 1 renglón en la vista, el detalle en «Más información»
    assert ventana.avisos_de_error == [] and len(texto) <= 60 and "\n" not in texto and "No se pudo insertar" in texto
    assert "«lento»" in toast._detalle and "archivo roto a propósito" in toast._detalle and toast._nivel == "error"
    assert ventana.doc.operaciones == []


def test_abrir_no_traba_la_ventana_y_lee_en_otro_proceso(ventana, lento):
    senal, ruta = lento
    ventana.abrir_ruta(str(ruta), aparte=True)
    assert _leido_aparte(senal) and ventana.doc.operaciones == [] and len(_barras(ventana)) == 1
    (senal / "seguir").touch()
    _esperar(lambda: ventana.doc.operaciones and not _barras(ventana))
    assert _volumen(ventana.doc) == pytest.approx(1000 / 6) and ventana.avisos_de_error == []


def test_insert_file_en_vivo_lee_en_otro_proceso(lento):
    senal, ruta = lento
    (senal / "seguir").touch()
    sesion = api.Sesion()
    sesion.doc.al_esperar = lambda _s: None      # como la pone la ventana: el agente trabaja sobre su documento
    _ok(sesion, "insert_file", path=str(ruta))
    assert _leido_aparte(senal) and _volumen(sesion.doc) == pytest.approx(1000 / 6)


def test_sin_el_plugin_en_el_proceso_aparte_se_lee_aca(off):
    formatos.REGISTRADOS[".bloque"] = formatos.Formato("x", ".bloque", "Bloque", lambda _d: geo.caja(10, 10, 10), None)
    (off / "a.bloque").write_bytes(b"x")
    op = abrir_externo.operacion_para_insertar(off / "a.bloque", "op1", esperar=lambda _s: None)
    assert op.TIPO == "operacion_base" and op.id == "op1"


def test_un_plugin_nunca_corre_en_la_ventana_ni_aun_si_pide_la_ventana(ventana, lento):
    """P-516: el código del plugin corre en su propio proceso; no hay vuelta a leerlo en el de OmniCAD."""
    senal, _ruta = lento
    (senal / "solo_ventana").touch()          # el plugin de prueba falla si no tiene Qt: en su proceso no lo tiene
    (senal / "seguir").touch()
    ventana.insertar_de_plugin()
    toast = ventana.area.toast
    _esperar(lambda: not toast.isHidden())
    assert "necesito la ventana" in toast._detalle and ventana.doc.operaciones == []
    assert int((senal / "pid").read_text()) != os.getpid()


def test_si_el_proceso_aparte_se_cae_avisa_y_no_lo_repite_aca(off, monkeypatch):
    def caer(*_a):
        raise aislado.CaidaNativa("se cayó el kernel")
    monkeypatch.setattr(aislado, "correr_json", caer)
    formatos.REGISTRADOS[".bloque"] = formatos.Formato("x", ".bloque", "Bloque", pytest.fail, None)
    (off / "a.bloque").write_bytes(b"x")
    with pytest.raises(abrir_externo.ErrorAbrir, match="«x» no pudo leer a.bloque: se cayó el kernel"):
        abrir_externo.operacion_para_insertar(off / "a.bloque", "op1", esperar=lambda _s: None)
