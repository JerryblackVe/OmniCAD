"""P-259: Aceptar con el cálculo en el proceso aparte cierra la tarjeta enseguida; el cuerpo se actualiza al terminar.
Mientras calcula, Deshacer (Ctrl+Z) descarta el paso como Cancelar y Guardar (Ctrl+S) guarda apenas termina."""
import time

import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from _calculo_aparte import barra, esperar_barra
from omnicad.io_archivos import proyecto
from omnicad.nucleo import aislado
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import referencias as refs
from omnicad.timeline import documento
from omnicad.ui.comando import hit_desde_ref
from omnicad.ui.comandos.solido import Extruir
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal
from test_b598_previa_unir import _caja_con_extrusion_unida


@pytest.fixture
def ventana(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(aislado, "UMBRAL_PREVUELO_PARAMETROS", 1)      # documento «grande»: el cambio va aparte
    doc, _, caja = _caja_con_extrusion_unida()
    doc.deshacer()                                            # sin el boceto: se extruye la cara de arriba
    v = VentanaPrincipal(doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.show()
    app.processEvents()
    yield v, caja
    if v.panel is not None:
        v.panel.cancelar()
    v.doc.modificado = False
    v.close()
    v.deleteLater()
    app.processEvents()
    aislado.cerrar_trabajador()


def _aceptar_unir(v, caja):
    """Extruir 5 mm la cara de arriba con Unir y pulsar Aceptar; devuelve el panel y el documento de antes."""
    forma = v.doc.estado_final.cuerpos[caja].forma
    arriba = max(refs.subformas(forma, "cara"), key=lambda c: refs.firma(c)["centro"][2])
    p = v.ejecutar_comando(Extruir())
    p._elegida(hit_desde_ref(refs.referencia(caja, arriba, forma), p.ctx.estado))
    p.set_valor("distancia", "5 mm")
    p.set_valor("operacion", "unir")
    p._t_previa.stop()
    p._calcular_previa()
    esperar_barra(v)
    antes = v.doc.a_dict()
    t0 = time.monotonic()
    QTest.mouseClick(p.boton_ok, Qt.LeftButton)
    assert time.monotonic() - t0 < 1                          # Aceptar vuelve enseguida
    assert barra(v) is not None, "la unión no fue al proceso aparte"
    return p, antes


def test_aceptar_cierra_la_tarjeta_y_el_cuerpo_llega_al_terminar(ventana):
    v, caja = ventana
    p, _ = _aceptar_unir(v, caja)
    assert not p.isVisible()                                  # la tarjeta se fue mientras calcula
    m = p.manipuladores                                       # y sus asas y el campo de la distancia también
    assert m is not None and m.oculto and not any(c.isVisible() for c in m.cajas.values())
    esperar_barra(v)
    assert v.panel is None
    final = v.doc.estado_final.cuerpos
    assert list(final) == [caja] and geo.es_valida(final[caja].forma)
    assert geo.volumen(final[caja].forma) == pytest.approx(1500)


def test_ctrl_z_mientras_calcula_descarta_el_paso(ventana):
    v, caja = ventana
    p, antes = _aceptar_unir(v, caja)
    QTest.keyClick(v.visor, Qt.Key_Z, Qt.ControlModifier)
    esperar_barra(v)
    assert v.panel is None and v.doc.a_dict() == antes


def test_ctrl_s_mientras_calcula_guarda_al_terminar(ventana, tmp_path):
    v, caja = ventana
    v.doc.ruta = str(tmp_path / "pieza.omnicad")
    pasos = len(v.doc.operaciones)
    _aceptar_unir(v, caja)
    QTest.keyClick(v.visor, Qt.Key_S, Qt.ControlModifier)
    assert not (tmp_path / "pieza.omnicad").exists()          # todavía calcula: no guarda a medias
    esperar_barra(v)
    QTest.qWait(50)
    assert (tmp_path / "pieza.omnicad").exists() and not v.doc.modificado
    guardado = proyecto.abrir(str(tmp_path / "pieza.omnicad"))
    assert len(guardado.operaciones) == len(v.doc.operaciones) == pasos + 1       # guardó con el paso ya unido


def test_si_el_calculo_aparte_falla_la_tarjeta_vuelve_con_el_error(ventana, monkeypatch):
    v, caja = ventana

    def falla(self, *a, **k):
        raise documento.ErrorDocumento("No se pudo unir")
    monkeypatch.setattr(documento.Documento, "calcular_aparte", falla)
    p, antes = _aceptar_unir(v, caja)
    esperar_barra(v)
    assert v.panel is p and p.isVisible() and not p.manipuladores.oculto
    assert "No se pudo unir" in p.mensaje.text() and v.doc.a_dict() == antes
