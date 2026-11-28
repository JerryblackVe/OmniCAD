# -*- coding: utf-8 -*-
"""B-902: Guardar como malla teselaba y escribía en el hilo de la ventana (segundos congelada con piezas pesadas);
ahora lo hace un hilo y la ventana sigue atendiendo."""
import time

from PySide6.QtCore import QSettings, QTimer
from PySide6.QtWidgets import QApplication, QFileDialog

from omnicad import api
from omnicad.ui import guardar_malla
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal


def test_guardar_malla_no_traba_la_ventana(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    s = api.Sesion()
    for x in range(6):
        assert api.llamar(s, "create_sphere", {"radius": 8, "x": 30 * x})["ok"]
    v = VentanaPrincipal(s.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.show()
    destino = tmp_path / "pieza.stl"

    def aceptar(caja):
        caja.campos["desviacion"].setValue(0.003)          # malla fina: la tesela tarda
        return 1
    monkeypatch.setattr(guardar_malla.DialogoGuardarMalla, "exec", aceptar)
    # el recuento del diálogo es de B-882: acá se mide solo el guardado
    monkeypatch.setattr(guardar_malla.DialogoGuardarMalla, "_actualizar_recuento", lambda self: None)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (str(destino), ""))
    ultimo, huecos = [time.perf_counter()], []

    def latido():
        ahora = time.perf_counter()
        huecos.append((ahora - ultimo[0]) * 1000)
        ultimo[0] = ahora
    reloj = QTimer()
    reloj.timeout.connect(latido)
    try:
        app.processEvents()
        reloj.start(10)
        app.processEvents()
        ultimo[0] = time.perf_counter()
        v.exportar_malla()
        fin = time.time() + 120
        while getattr(v, "_guardando_malla", False) and time.time() < fin:
            app.processEvents()
        app.processEvents()
        reloj.stop()
        hueco = max(huecos)
        print(f"B-902 hueco máx de la ventana: {hueco:.0f} ms")
        assert destino.exists() and destino.stat().st_size > 1000
        assert hueco < 1200, f"la ventana quedó {hueco:.0f} ms sin atender"
    finally:
        reloj.stop()
        v.doc.modificado = False
        v.close()
        v.deleteLater()
        app.processEvents()
