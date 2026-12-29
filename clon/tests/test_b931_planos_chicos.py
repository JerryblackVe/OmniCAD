"""Los planos de trabajo no son hojas del tamaño de la vista ni tapan el boceto."""
import sys
from unittest import mock

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from omnicad.nucleo import geometria as geo
from omnicad.timeline.operaciones import EstadoModelo
from omnicad.ui.visor3d import Visor3D


@pytest.fixture
def visor():
    app = QApplication.instance() or QApplication([])
    v = Visor3D()
    v.resize(800, 600)
    v.vista("arriba")
    v.config.planos_usuario = [(f"op{i}", f"Plano{i}", geo.Plano("XY", i * 10)) for i in range(1, 5)]
    yield v
    v.close()
    app.processEvents()


@pytest.mark.parametrize("ancho", [0.1, 80])     # sin nada dibujado rige la pantalla (B-2396, test_p219)
def test_tamano_predeterminado_sigue_la_caja_y_no_el_zoom(visor, ancho):
    estado = EstadoModelo()
    estado.nuevo_cuerpo("caja", geo.caja(ancho, ancho / 2, ancho / 4, origen=(100, 0, 0)))
    visor.set_modelo(estado)

    def rect():
        return dict((ref, limites) for ref, _, limites in visor.planos_elegibles())["op1"]

    limites = rect()
    visor.distancia *= 4
    assert rect() == limites
    u0, v0, u1, v1 = limites
    assert u1 - u0 == pytest.approx(v1 - v0)
    assert u1 - u0 == pytest.approx(max(10, 0.4 * ancho))  # P-219: misma proporción que el origen
    assert (u1 + u0) / 2 == pytest.approx(100 + ancho / 2)


def test_se_respetan_los_limites_explicitos_y_el_modo_extendido(visor):
    limites = (1, 2, 51, 32)
    visor.config.medidas = {"op1": {"limites": limites}, "op2": {"redimensionar": "extendido"}}
    antes = {ref: rect for ref, _, rect in visor.planos_elegibles()}
    visor.distancia *= 2
    despues = {ref: rect for ref, _, rect in visor.planos_elegibles()}
    assert antes["op1"] == despues["op1"] == limites
    assert despues["op2"][2] - despues["op2"][0] == pytest.approx(2 * (antes["op2"][2] - antes["op2"][0]))


def test_boceto_atenua_los_otros_planos_y_sus_nombres(visor, monkeypatch):
    opacidades = {}
    monkeypatch.setattr(visor, "_cuadro_plano", lambda pl, rect, color, alfa, *args: opacidades.update({pl: alfa}))
    planos = [pl for _, _, pl in visor.config.planos_usuario]
    # Fuera de paintGL no hay contexto GL (en Windows falla glLineWidth): solo importan las opacidades.
    monkeypatch.setattr(sys.modules[type(visor).__module__], "GL", mock.MagicMock())
    visor._origen_y_planos()
    normal = opacidades[planos[1]]
    # Otro marco del mismo plano: no depende de la identidad del objeto Plano.
    visor.set_plano_boceto(geo.Plano.desde_marco((3, 8, 20), (0, 0, -1), (1, 0, 0)))
    visor._origen_y_planos()
    assert opacidades[planos[1]] == normal
    assert all(0 < opacidades[p] <= normal / 4 for i, p in enumerate(planos) if i != 1)
    assert [nombre for nombre, _ in visor.etiquetas_planos()] == ["Plano2"]
    visor.set_plano_boceto(None)
    assert len(visor.etiquetas_planos()) == 4


def test_clic_elige_el_plano_dentro_del_cuadro_y_no_fuera(visor):
    estado = EstadoModelo()
    estado.nuevo_cuerpo("punto", geo.caja(0.1, 0.1, 0.1))     # con algo dibujado el cuadro mide 10 mm (B-2396)
    visor.set_modelo(estado)
    visor.set_modo("elegir_plano")
    elegidos = []
    visor.plano_elegido.connect(lambda hit: elegidos.append(hit["ref"]))
    for x in (-9, -3):
        QTest.mouseClick(visor, Qt.LeftButton, pos=visor.proyectar((x, -3, 40)).toPoint())
    assert elegidos == ["op4"]
