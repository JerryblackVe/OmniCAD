"""P-424 · Un paso de plugin con campo «archivo» no lee una ruta que vino con el diseño: solo la que alguien eligió en
esta PC (diálogo de la tarjeta, agente o acción)."""
import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QFileDialog

from omnicad import api, sdk, sdk_acciones
from omnicad.io_archivos import proyecto
from omnicad.nucleo import geometria as geo
from omnicad.timeline import operaciones
from omnicad.timeline.documento import Documento
from omnicad.ui.comandos import CATALOGO, POR_TIPO
from omnicad.ui.comandos.plugins import crear_comando
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal

TIPO = "plugin_prueba_p424__caja_v1"
AJENA = r"\\servidor-ajeno\recurso\datos.txt"
# El plugin anota cada ruta que le llega (en el paso y en el renglón calculado) y saca el lado de la caja del archivo.
CODIGO = '''from pathlib import Path
from omnicad.sdk import Plugin
from omnicad.timeline.operaciones import Operacion
from omnicad.nucleo import geometria as geo

plugin = Plugin(2)
VISTAS = []
DIBUJOS = []

@plugin.operacion
class Caja(Operacion):
    """Caja con el lado que dice un archivo."""
    TIPO = "plugin_prueba_p424__caja_v1"
    ETIQUETA = "Caja de archivo"
    PARAMS = {"origen": ""}

    def ejecutar(self, estado, ctx):
        VISTAS.append(self.p["origen"])
        lado = float(Path(self.p["origen"]).read_text(encoding="utf-8"))
        estado.nuevo_cuerpo(self.id, geo.caja(lado, lado, lado))

def mirar(valores, estado):
    VISTAS.append(valores["origen"])
    return "listo"

def dibujar(valores, estado):
    DIBUJOS.append(valores["origen"])
    return ()

plugin.comando(Caja, [("origen", "Origen", "archivo"), ("nota", "Nota", "calculado", {"calcular": mirar})],
               icono="caja", ayuda="Prueba.", vista=dibujar)
'''


@pytest.fixture
def plugin(monkeypatch, tmp_path):
    monkeypatch.setattr(sdk, "carpeta_datos", lambda: tmp_path)
    monkeypatch.setattr(sdk, "COMANDOS_VISUALES", {})
    monkeypatch.setenv("OMNICAD_ARCHIVOS_PERMITIDOS", str(tmp_path / "permitidos.json"))
    monkeypatch.setenv("OMNICAD_PLUGINS", "prueba_p424")
    monkeypatch.syspath_prepend(str(tmp_path))
    (tmp_path / "omnicad_prueba_p424.py").write_text(CODIGO, encoding="utf-8")
    metadatos = tmp_path / "omnicad_prueba_p424-1.0.dist-info"
    metadatos.mkdir()
    (metadatos / "METADATA").write_text("Name: omnicad-prueba-p424\nVersion: 1.0\n", encoding="utf-8")
    (metadatos / "entry_points.txt").write_text(
        "[omnicad.plugins]\nprueba_p424 = omnicad_prueba_p424:plugin\n", encoding="utf-8")
    from omnicad.api import registro
    sdk._cargar_plugins(registro.herramienta, registro._CATALOGO, operaciones)
    try:
        assert TIPO in operaciones.TIPOS_OPERACION, sdk.ERRORES_CARGA
        datos = tmp_path / "lado.txt"
        datos.write_text("10", encoding="utf-8")
        modulo = sys.modules["omnicad_prueba_p424"]
        yield SimpleNamespace(carpeta=tmp_path, datos=str(datos), vistas=modulo.VISTAS, dibujos=modulo.DIBUJOS)
    finally:
        operaciones.TIPOS_OPERACION.pop(TIPO, None)
        sdk.VISTAS.pop(TIPO, None)
        sys.modules.pop("omnicad_prueba_p424", None)


def _llamar(sesion, nombre, **argumentos):
    respuesta = api.llamar(sesion, nombre, argumentos)
    assert respuesta["ok"], respuesta
    return respuesta["result"]


def _en_otra_pc(plugin):
    """Nadie eligió nada en esta PC."""
    (plugin.carpeta / "permitidos.json").unlink(missing_ok=True)
    plugin.vistas.clear()


def _ajeno(ruta=AJENA, pasos=1):
    """El diseño tal como llega de otra persona: la receta trae la ruta."""
    return Documento.desde_dict({"operaciones": [
        {"tipo": TIPO, "id": f"op{i}", "nombre": f"Caja{i}", "params": {"origen": ruta}} for i in range(1, pasos + 1)]})


def test_la_ruta_que_vino_con_el_diseno_no_se_lee_y_avisa(plugin):
    for ruta in (AJENA, plugin.datos, "relativa.txt", ["x"]):     # de red, local que existe y cosas raras
        doc = _ajeno(ruta)
        resultado = doc.resultados[0]
        assert resultado.estado == "error" and "vino con el diseño" in resultado.mensaje
        assert len(resultado.mensaje) <= 60 and not doc.estado_final.cuerpos
    assert plugin.vistas == []     # el plugin ni vio la ruta


def test_la_que_pasa_un_agente_se_lee_y_el_proceso_aparte_usa_la_misma_lista(plugin):
    sesion = api.Sesion()
    paso = _llamar(sesion, "run_operation", type=TIPO, params={"origen": plugin.datos})
    assert paso["status"] == "ok", paso
    ruta = plugin.carpeta / "a.omnicad"
    _llamar(sesion, "save_document", path=str(ruta))

    codigo = ('import sys\nfrom omnicad.io_archivos import proyecto\n'
              'print(proyecto.abrir(sys.argv[1]).resultados[0].estado)')
    entorno = dict(os.environ, PYTHONPATH=os.pathsep.join((str(plugin.carpeta),
                                                           str(Path(__file__).resolve().parents[1]))))
    # El hijo no tiene el parche de `carpeta_datos`: autoriza al plugin como lo hace OmniCAD, por la variable.
    for lista, esperado in ((str(plugin.carpeta / "permitidos.json"), "ok"),
                            (str(plugin.carpeta / "otra_pc.json"), "error")):
        hijo = subprocess.run([sys.executable, "-c", codigo, str(ruta)], capture_output=True, text=True, timeout=90,
                              env=dict(entorno, OMNICAD_ARCHIVOS_PERMITIDOS=lista))
        assert hijo.returncode == 0 and hijo.stdout.split() == [esperado], (hijo.stdout, hijo.stderr)


def test_elegirla_en_un_paso_destraba_a_los_demas(plugin):
    sesion = api.Sesion()
    sesion.doc = _ajeno(plugin.datos, pasos=2)
    assert [r.estado for r in sesion.doc.resultados] == ["error", "error"]
    _llamar(sesion, "edit_feature", feature="op1", params={"origen": plugin.datos})
    assert [r.estado for r in sesion.doc.resultados] == ["ok", "ok"]     # sin la memoria vieja del segundo
    assert geo.volumen(next(iter(sesion.doc.estado_final.cuerpos.values())).forma) == pytest.approx(1000)
    _en_otra_pc(plugin)
    sesion.doc = Documento.desde_dict(sesion.doc.a_dict())               # guardado y abierto donde nadie la eligió
    assert [r.estado for r in sesion.doc.resultados] == ["error", "error"] and plugin.vistas == []


def test_lo_que_elige_quien_usa_una_accion_queda_permitido(plugin):
    accion = SimpleNamespace(campos=[("origen", "Origen", "archivo")], PARAMS={"origen": ""})
    assert not sdk._archivo_permitido(plugin.datos)
    sdk_acciones.valores_de(accion, {"origen": plugin.datos}, None)     # lo que hace MCP o CLI
    assert sdk._archivo_permitido(plugin.datos) and not sdk._archivo_permitido(AJENA)


@pytest.fixture
def ventana(tmp_path):
    app = QApplication.instance() or QApplication([])
    v = VentanaPrincipal(Documento(), prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.resize(1100, 750)
    v.show()
    app.processEvents()
    yield v
    v.doc.modificado = False
    v.close()


def test_la_tarjeta_no_toca_la_ruta_ajena_y_elegirla_la_permite(plugin, ventana, monkeypatch):
    clase = crear_comando(TIPO, sdk.COMANDOS_VISUALES[TIPO])
    monkeypatch.setitem(CATALOGO, TIPO, clase)
    monkeypatch.setitem(POR_TIPO, TIPO, clase)
    proyecto.guardar(_ajeno(), plugin.carpeta / "ajeno.omnicad")
    ventana.abrir_ruta(str(plugin.carpeta / "ajeno.omnicad"), preguntar=False)
    QApplication.processEvents()
    assert "vino con el diseño" in ventana.timeline.estado.toolTip()     # avisa al abrir, no solo en el paso
    consultadas, abiertos = [], []
    original = Path.is_file
    monkeypatch.setattr(Path, "is_file", lambda self: (consultadas.append(str(self)), original(self))[1])

    ventana.editar_operacion("op1")
    QApplication.processEvents()
    panel = ventana.panel
    panel._calcular_previa_ahora()
    boton = panel.widgets["origen"]
    assert boton.text().startswith("⚠ ") and boton.toolTip() == f"No se leyó: {AJENA}"
    assert "No se leyó" in panel.mensaje.text() and not panel.boton_ok.isEnabled()
    assert not [r for r in consultadas if "servidor-ajeno" in r] and set(plugin.vistas) <= {""}
    assert set(plugin.dibujos) == {""}     # los dibujos de la tarjeta (SDK 1.14) tampoco la reciben

    def dialogo(_padre, _titulo, inicio, _filtro):
        abiertos.append(inicio)
        return plugin.datos, ""

    monkeypatch.setattr(QFileDialog, "getOpenFileName", dialogo)
    boton.click()
    panel._calcular_previa_ahora()
    assert abiertos == [""] and boton.text() == "lado.txt" and panel.boton_ok.isEnabled(), panel.mensaje.text()
    panel.aceptar()
    QApplication.processEvents()
    assert ventana.panel is None and ventana.doc.resultados[0].estado == "ok"


def _foto(ruta):
    """La foto «congelada» del primer paso, tal como quedó en el archivo."""
    with zipfile.ZipFile(ruta) as z:
        return json.loads(z.read("receta.json"))["operaciones"][0]["congelado"]


def test_b1110_guardar_con_la_ruta_sin_permiso_conserva_la_foto_buena(plugin):
    sesion = api.Sesion()
    assert _llamar(sesion, "run_operation", type=TIPO, params={"origen": plugin.datos})["status"] == "ok"
    buena = plugin.carpeta / "buena.omnicad"
    _llamar(sesion, "save_document", path=str(buena))
    _en_otra_pc(plugin)                              # en esta PC nadie eligió esa ruta
    doc = proyecto.abrir(buena)
    assert doc.resultados[0].estado == "error"       # el paso queda frenado
    otra = plugin.carpeta / "otra.omnicad"
    proyecto.guardar(doc, otra)
    assert "error" not in _foto(otra) and _foto(otra) == _foto(buena)
    assert set(_foto(otra)) > {"etiqueta", "expresiones", "dependencias"}     # trae lo que el paso hizo

    doc.agregar(operaciones.OpPrimitiva(doc.nuevo_id(), "Caja", ancho="1", largo="1", alto="1"))
    doc.deshacer()                                   # deshacer rehace los pasos desde el texto: sin la foto
    proyecto.guardar(doc, otra)
    assert "error" not in _foto(otra) and _foto(otra) == _foto(buena)

    doc.operaciones[0].p["origen"] = "otra.txt"       # un paso editado ya no es el de la foto
    doc.recalcular()
    proyecto.guardar(doc, otra)
    assert "error" in _foto(otra)
