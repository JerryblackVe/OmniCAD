# -*- coding: utf-8 -*-
"""B-1045: Aceptar un Extruir › Unir con el cálculo aparte no vuelve a mallar el cuerpo en el hilo de la ventana. La
malla llega hecha; el redibujado de la previa que hace Aceptar (oculta el boceto consumido, B-755) la tiraba."""
import threading

import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from _calculo_aparte import barra, esperar_barra
from omnicad.nucleo import aislado
from omnicad.nucleo import geometria as geo
from omnicad.restricciones.boceto import Boceto
from omnicad.timeline.documento import Documento
from omnicad.timeline.operaciones import OpBoceto, OpExtrusion, OpPrimitiva
from omnicad.ui.comando import hit_desde_ref
from omnicad.ui.comandos.solido import Extruir
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal
from omnicad.ui.visor3d import Visor3D


@pytest.fixture
def ventana(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(aislado, "UMBRAL_PREVUELO_PARAMETROS", 1)      # documento «grande»: el cambio va aparte
    doc = Documento()
    doc.agregar(OpPrimitiva(doc.nuevo_id(), forma="caja", ancho="60", largo="40", alto="4"))
    placa = next(iter(doc.estado_final.cuerpos))
    doc.agregar(OpPrimitiva(doc.nuevo_id(), forma="cilindro", radio="3", alto="10", x="15", y="20", z="-3",
                            operacion="cortar", objetivo=placa))       # cuerpo YA modificado (B-453)
    boceto = Boceto()
    boceto.agregar_rectangulo((10, 10), (50, 30))
    doc.agregar(OpBoceto(doc.nuevo_id(), desplazamiento="4 mm", boceto=boceto))
    v = VentanaPrincipal(doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.show()
    app.processEvents()
    yield v, placa, doc.operaciones[-1].id
    if v.panel is not None:
        v.panel.cancelar()
    v.doc.modificado = False
    v.close()
    v.deleteLater()
    app.processEvents()
    aislado.cerrar_trabajador()


def test_aceptar_unir_no_malla_el_cuerpo_en_la_ventana(ventana, monkeypatch):
    v, placa, bid = ventana
    en_la_ventana, original = [], Visor3D.datos_cuerpo

    def datos_cuerpo(self, forma, preparada=None, gruesa=False):
        if preparada is None and threading.current_thread() is threading.main_thread():
            en_la_ventana.append(forma)
        return original(self, forma, preparada, gruesa)

    monkeypatch.setattr(Visor3D, "datos_cuerpo", datos_cuerpo)
    p = v.ejecutar_comando(Extruir())
    p._elegida(hit_desde_ref(OpExtrusion.referencia_perfil(p.ctx.estado.bocetos[bid].perfiles[0]), p.ctx.estado))
    p.set_valor("distancia", "2 mm")
    p.set_valor("operacion", "unir")
    p._t_previa.stop()
    p._calcular_previa()
    esperar_barra(v)
    QTest.mouseClick(p.boton_ok, Qt.LeftButton)
    assert barra(v) is not None, "la unión no fue al proceso aparte"
    esperar_barra(v)
    assert v.panel is None and bid in v.ocultos                 # B-755: el boceto consumido queda oculto
    forma = v.doc.estado_final.cuerpos[placa].forma
    assert geo.volumen(forma) == pytest.approx(60 * 40 * 4 - 3 ** 2 * 3.141592653589793 * 4 + 40 * 20 * 2)
    assert not any(f is forma for f in en_la_ventana), "la ventana volvió a mallar el cuerpo que ya venía mallado"
    assert v.visor._cache[id(forma)][0] is forma                # y lo dibuja con esa malla
