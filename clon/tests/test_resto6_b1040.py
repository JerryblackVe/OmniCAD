"""B-1040 y B-515: la vista previa de un análisis de Inspeccionar se calcula en otro hilo: la ventana no espera, Aceptar
queda gris con «Calculando…» y la tarjeta se pinta sola al terminar."""
import ctypes
import sys
import time

import pytest
from PySide6.QtCore import QPoint, QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from omnicad import api
from omnicad.ui import analisis_vista
from omnicad.ui.comando import ContextoComando, ErrorComando, PanelComando
from omnicad.ui.comandos import CATALOGO, inspeccionar

LENTO_S = 0.8


def _llamar(s, nombre, **args):
    r = api.llamar(s, nombre, args)
    assert r["ok"], r
    return r["result"]


@pytest.fixture
def ventana(tmp_path):
    from omnicad.ui.preferencias import Preferencias
    from omnicad.ui.ventana import VentanaPrincipal
    app = QApplication.instance() or QApplication([])
    v = VentanaPrincipal(prefs=Preferencias(QSettings(str(tmp_path / "prefs.ini"), QSettings.IniFormat)))
    v.resize(1280, 720)
    v.show()
    s = api.Sesion()                                  # una placa YA cortada por un paso anterior
    _llamar(s, "create_box", length=40, width=40, height=10, name="Placa")
    _llamar(s, "create_cylinder", height=10, radius=5, operation="cut", target="Placa")
    v.set_documento(s.doc)
    app.processEvents()
    yield v
    v.doc.modificado = False
    v.close()
    v.deleteLater()
    app.processEvents()


def _abrir(ventana, clave):
    cmd = CATALOGO[clave]()
    ctx = ContextoComando(ventana.doc, ventana)
    return cmd, PanelComando(cmd, ctx, ventana.visor, cmd.desde_params({}, ctx))


def _esperar(condicion, segundos=30):
    fin = time.monotonic() + segundos
    while not condicion() and time.monotonic() < fin:
        QApplication.processEvents()
        time.sleep(0.01)
    assert condicion()


@pytest.mark.parametrize("clave", ["mapa_curvatura", "isocurva", "radio_minimo"])
def test_un_analisis_lento_no_traba_la_ventana_y_se_pinta_solo(ventana, monkeypatch, clave):
    original, hilos = analisis_vista.calcular, []

    def lento(*a, **k):
        time.sleep(LENTO_S)
        hilos.append(1)
        return original(*a, **k)

    monkeypatch.setattr(analisis_vista, "calcular", lento)
    cmd, panel = _abrir(ventana, clave)
    intervalo = sys.getswitchinterval()
    try:
        inicio = time.perf_counter()
        with pytest.raises(ErrorComando, match="Calculando"):
            cmd.mostrar(panel.valores, panel.ctx)
        assert time.perf_counter() - inicio < 0.25               # la meta de la fila
        panel._calcular_previa()
        assert not panel.boton_ok.isEnabled()
        _esperar(panel.boton_ok.isEnabled)                        # la tarjeta se repite sola al terminar
        assert sys.getswitchinterval() == intervalo
        visor = ventana.visor
        assert visor.mallas_analisis or visor._capas.get("analisis")
        assert len(hilos) <= 2                                    # el primer `mostrar` y la tarjeta comparten el cálculo
    finally:
        panel.cancelar()
        panel.deleteLater()


@pytest.mark.parametrize("reloj_fino", [False, True])
def test_el_calculo_acorta_la_espera_del_gil_y_la_deja_como_estaba(ventana, monkeypatch, reloj_fino):
    original, vistos, pedidos = analisis_vista.calcular, [], []

    class Winmm:                                               # el de Windows, para correr esa rama en cualquier lado
        def timeBeginPeriod(self, ms):
            pedidos.append(("pide", ms))

        def timeEndPeriod(self, ms):
            pedidos.append(("suelta", ms))

    def mirar(*a, **k):
        vistos.append((sys.getswitchinterval(), list(pedidos)))
        return original(*a, **k)

    monkeypatch.setattr(analisis_vista, "calcular", mirar)
    monkeypatch.setattr(inspeccionar, "RELOJ_FINO", reloj_fino)
    monkeypatch.setattr(ctypes, "windll", type("Dll", (), {"winmm": Winmm()}), raising=False)
    monkeypatch.setattr(inspeccionar, "INTERVALO_CALCULO_S", 0.001)
    cmd, panel = _abrir(ventana, "mapa_curvatura")
    monkeypatch.setattr(type(cmd), "ESPERA_S", 30)
    antes = sys.getswitchinterval()
    try:
        cmd.mostrar(panel.valores, panel.ctx)
        assert vistos[0] == (pytest.approx(0.001), [("pide", 1)] if reloj_fino else [])
        assert sys.getswitchinterval() == antes
        assert pedidos == ([("pide", 1), ("suelta", 1)] if reloj_fino else []) * len(vistos)
    finally:
        panel.cancelar()
        panel.deleteLater()


def test_un_calculo_que_falla_se_dice_en_la_tarjeta(ventana, monkeypatch):
    def rompe(*a, **k):
        raise ValueError("la cara no se puede medir")

    monkeypatch.setattr(analisis_vista, "calcular", rompe)
    cmd, panel = _abrir(ventana, "mapa_curvatura")
    try:
        with pytest.raises(ValueError, match="no se puede medir"):
            cmd.mostrar(panel.valores, panel.ctx)
    finally:
        panel.cancelar()
        panel.deleteLater()


def test_una_pieza_chica_se_pinta_en_el_acto(ventana, monkeypatch):
    cmd, panel = _abrir(ventana, "mapa_curvatura")
    monkeypatch.setattr(type(cmd), "ESPERA_S", 30)
    try:
        cmd.mostrar(panel.valores, panel.ctx)
        assert ventana.visor.mallas_analisis
    finally:
        panel.cancelar()
        panel.deleteLater()


@pytest.mark.parametrize("clave", ["mapa_curvatura", "isocurva"])
def test_elegir_el_cuerpo_reusa_la_malla_del_visor(ventana, monkeypatch, clave):
    from omnicad.ui import visor3d

    cuerpo = next(iter(ventana.doc.estado_final.cuerpos))
    ventana.ejecutar_comando(CATALOGO[clave]())
    llamadas = []                                              # `hit_desde_ref` se traga los errores: se cuentan
    monkeypatch.setattr(visor3d, "teselar_cuerpo", lambda *a, **k: llamadas.append(1))
    try:
        assert ventana._elegido_en_navegador(cuerpo)
        assert [h["ref"]["cuerpo"] for h in ventana.panel.valores["cuerpos"]] == [cuerpo]
        assert not llamadas
        ventana.panel.set_valor("cuerpos", [])
        visor, clics = ventana.visor, []
        visor.encuadrar()
        QApplication.processEvents()
        visor.entidad_elegida.connect(clics.append)
        QTest.mouseClick(visor, Qt.LeftButton, pos=visor.rect().center() + QPoint(40, 40))     # el clic de una persona
        assert clics and ventana.panel.valores["cuerpos"]
        assert not llamadas
    finally:
        ventana.panel.cancelar()
