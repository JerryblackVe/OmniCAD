"""UX-6 / UX-7: en TODAS las tarjetas Cancelar queda a la izquierda de Aceptar, y un comando sin paso (SIN_OP) con algo
por elegir deja Aceptar gris (y «Cerrar» siempre activo)."""
import pytest
from PySide6.QtCore import QSettings
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from omnicad import api
from omnicad.ui.comando import Seleccion, hit_desde_ref
from omnicad.ui.comandos import CATALOGO
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def ventana(tmp_path, app):
    s = api.Sesion()
    assert api.llamar(s, "create_box", {"length": 20, "width": 20, "height": 20})["ok"]
    v = VentanaPrincipal(s.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.resize(1280, 800)
    v.show()
    app.processEvents()
    yield v
    if v.panel is not None:
        v.panel.cancelar()
    v.doc.modificado = False
    v.close()
    v.deleteLater()
    app.processEvents()


# Las que antes tenían Aceptar a la izquierda (y las que ya lo tenían a la derecha), de cada familia.
CLAVES = ["vaciado", "extruir", "medir", "mover_copiar", "caja", "interferencia", "seccion", "aspecto", "suprimir",
          "fijar_componente", "centro_masa", "material_fisico", "consejos_diseno"]


@pytest.mark.parametrize("clave", CLAVES)
def test_cancelar_a_la_izquierda_de_aceptar(ventana, clave):
    ventana.ejecutar_comando(CATALOGO[clave]())
    QTest.qWait(100)
    p = ventana.panel
    assert p is not None
    assert p.boton_cancelar.x() < p.boton_ok.x()


@pytest.mark.parametrize("clave", ["suprimir", "fijar_componente", "material_fisico"])
def test_sin_paso_y_sin_seleccion_aceptar_gris_y_vuelve_al_elegir(ventana, clave):
    ventana.ejecutar_comando(CATALOGO[clave]())
    QTest.qWait(200)
    p = ventana.panel
    assert not p.boton_ok.isEnabled() and p.mensaje.text().startswith("Elegí")
    campo = next(c for c in p.campos if isinstance(c, Seleccion) and c.minimo > 0)
    estado = ventana.doc.estado_final
    p.set_valor(campo.clave, [hit_desde_ref({"tipo": "cuerpo", "cuerpo": next(iter(estado.cuerpos))}, estado)])
    p._calcular_previa()
    assert p.boton_ok.isEnabled()


@pytest.mark.parametrize("clave", ["medir", "interferencia", "consejos_diseno"])
def test_cerrar_no_necesita_datos(ventana, clave):
    ventana.ejecutar_comando(CATALOGO[clave]())
    QTest.qWait(200)
    assert ventana.panel.boton_ok.text() == "Cerrar" and ventana.panel.boton_ok.isEnabled()
