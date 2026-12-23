"""B-1388: las tarjetas de Inspeccionar, Insertar y otras dejan a la vista como mucho 5 campos (UX-5)."""
import importlib.util
from pathlib import Path

from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from omnicad.ejemplo import crear_documento_ejemplo
from omnicad.ui.comandos import CATALOGO
from omnicad.ui.ventana import VentanaPrincipal

RUTA = Path(__file__).resolve().parents[2] / "scripts" / "auditoria_tarjetas.py"
TARJETAS = ["reconocer_funciones", "lienzo", "calcomania", "vectorizar_imagen", "calibracion_holguras", "medir",
            "origen_union", "reticula_volumetrica", "insertar_svg", "insertar_dxf", "mapa_curvatura", "cebra",
            "barrido_parametros", "plano_ruta", "punto_ruta"]


def test_b1388_cinco_campos_a_la_vista():
    spec = importlib.util.spec_from_file_location("auditoria_tarjetas", RUTA)
    auditoria = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(auditoria)
    resultado = auditoria.auditar(TARJETAS)
    assert {k: r["error"] for k, r in resultado.items() if r["error"]} == {}
    assert {k: t for k, r in resultado.items() for letra, t in r["violaciones"] if letra == "a"} == {}


def test_b1388_en_medir_mas_opciones_queda_a_la_vista():
    app = QApplication.instance() or QApplication([])
    v = VentanaPrincipal(crear_documento_ejemplo())
    v.resize(1400, 1000)
    v.show()
    v.ejecutar_comando(CATALOGO["medir"]())
    QTest.qWait(400)
    seccion, cuerpo = v.panel.seccion, v.panel.desplazador.widget()
    assert seccion.isVisible() and seccion.geometry().bottom() <= cuerpo.height(), (seccion.geometry(), cuerpo.height())
    v.panel.cancelar()
    v.doc.modificado = False
    v.close()
    v.deleteLater()
    app.processEvents()
