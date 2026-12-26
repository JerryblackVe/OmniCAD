"""P-219: planos de origen y de desfase con un solo tamaño en el modelo."""
import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from omnicad import api
from omnicad.nucleo import geometria as geo
from omnicad.timeline.operaciones import EstadoModelo
from omnicad.ui.preferencias import DialogoPreferencias, Preferencias
from omnicad.ui.ventana import VentanaPrincipal
from omnicad.ui.visor3d import Visor3D


@pytest.fixture
def visor():
    app = QApplication.instance() or QApplication([])
    v = Visor3D()
    v.resize(800, 600)
    v.vista("arriba")
    yield v
    v.close()
    app.processEvents()


def lados(visor):
    return {ref: (u1 - u0, v1 - v0) for ref, _, (u0, v0, u1, v1) in visor.planos_elegibles()}


@pytest.mark.parametrize("factor", [4, 0.25])
def test_origen_no_cambia_con_zoom(visor, factor):
    estado = EstadoModelo()
    estado.nuevo_cuerpo("caja", geo.caja(80, 40, 20))
    visor.set_modelo(estado)
    antes = lados(visor)
    visor.distancia *= factor
    assert lados(visor) == antes


@pytest.mark.parametrize("factor", [4, 0.25])
def test_b2396_sin_nada_dibujado_miden_lo_mismo_en_pantalla(visor, factor):
    en_pantalla = lambda: lados(visor)["XY"][0] * visor.px_por_mm()
    assert en_pantalla() == pytest.approx(140)
    visor.distancia *= factor
    assert en_pantalla() == pytest.approx(140)


@pytest.mark.parametrize("ancho, esperado", [(0.1, 10), (80, 32)])
def test_origen_y_desfase_miden_igual_con_modelo(visor, ancho, esperado):
    estado = EstadoModelo()
    estado.nuevo_cuerpo("caja", geo.caja(ancho, ancho / 2, ancho / 4))
    visor.set_modelo(estado)
    visor.config.planos_usuario = [("op1", "Desfase", geo.Plano("XY", 10))]
    distancia = visor.distancia
    for modo in (None, "elegir_plano"):
        visor.set_modo(modo)
        for factor in (1, 4, 0.25):
            visor.distancia = distancia * factor
            assert lados(visor) == {ref: pytest.approx((esperado, esperado)) for ref in ("XY", "XZ", "YZ", "op1")}


def test_preferencia_graficos_cambia_ambos_planos(visor, tmp_path, monkeypatch):
    clave = "graficos/tamano_planos"
    ruta = str(tmp_path / "preferencias.ini")
    monkeypatch.setenv("OMNICAD_AJUSTES_INI", ruta)
    prefs = Preferencias(QSettings(ruta, QSettings.IniFormat))
    ventana = VentanaPrincipal(prefs=prefs)
    dlg = DialogoPreferencias(prefs, ventana, "graficos")
    try:
        combo = dlg.controles[clave]
        assert [combo.itemText(i) for i in range(combo.count())] == ["Chico", "Normal", "Grande"]
        assert combo.currentData() == "normal"
        dlg.graficos_cambiados.connect(ventana.aplicar_preferencias)
        v = ventana.visor
        v.config.planos_usuario = [("op1", "Desfase", geo.Plano("XY", 10))]
        medidas = []
        for i in range(combo.count()):
            combo.setCurrentIndex(i)
            medidas.append(lados(v)["XY"][0])
            assert lados(v)["op1"] == lados(v)["XY"]
        assert medidas[0] < medidas[1] < medidas[2]
        dlg.reject()
        assert lados(v)["XY"][0] == medidas[1]
        sesion = api.Sesion()
        assert api.llamar(sesion, "set_preference", {"key": clave, "value": "grande"})["ok"]
        ventana.aplicar_preferencias()
        assert lados(v)["XY"][0] == medidas[2]
        r = api.llamar(sesion, "set_preference", {"key": clave, "value": "enorme"})
        assert not r["ok"] and r["error_kind"] == "INVALID_ARGUMENTS"
    finally:
        dlg.close()
        ventana.close()
        ventana.deleteLater()


def test_clic_dentro_del_cuadro_elige_xy_y_fuera_no(visor):
    estado = EstadoModelo()
    estado.nuevo_cuerpo("punto", geo.caja(0.1, 0.1, 0.1))     # con algo dibujado el cuadro mide 10 mm (B-2396)
    visor.set_modelo(estado)
    visor.set_modo("elegir_plano")
    elegidos = []
    visor.plano_elegido.connect(lambda hit: elegidos.append(hit["ref"]))
    for punto in ((20, 5, 0), (5, 5, 0)):    # el de afuera, pasado el margen de ~12 px (P-468)
        QTest.mouseClick(visor, Qt.LeftButton, pos=visor.proyectar(punto).toPoint())
    assert elegidos == ["XY"]
