# -*- coding: utf-8 -*-
"""B-900: suprimir, mover, rodar el marcador y pegar desde el timeline calculan en el proceso aparte desde otro hilo
(`_cambio_aparte`, FL-3b), como borrar (B-896); antes calculaban en el hilo de la ventana y la trababan."""
import threading
import time

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from omnicad import api
from omnicad.nucleo import aislado
from omnicad.timeline import documento
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal


@pytest.fixture
def ventana(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(aislado, "UMBRAL_PREVUELO_PARAMETROS", 1)      # documento «grande»: todo cambio va aparte
    monkeypatch.setattr(documento, "_barata", lambda d: False)         # FL-5 no saltea el ensayo de las cajas
    s = api.Sesion()
    for x in (0, 20, 40):
        assert api.llamar(s, "create_box", {"length": 5, "width": 5, "height": 5, "x": x})["ok"]
    v = VentanaPrincipal(s.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.show()
    yield v
    v.doc.modificado = False
    v.close()
    v.deleteLater()
    app.processEvents()
    aislado.cerrar_trabajador()


@pytest.mark.parametrize("como", ["suprimir", "mover", "marcador", "pegar"])
def test_cambios_del_timeline_calculan_aparte(ventana, como, monkeypatch):
    hilos, calcular = [], documento.Documento.calcular_aparte
    monkeypatch.setattr(documento.Documento, "calcular_aparte",
                        lambda self, *a, **k: (hilos.append(threading.current_thread()), calcular(self, *a, **k))[1])
    doc = ventana.doc
    if como == "suprimir":
        ventana.timeline.suprimir.emit("op1", True)                 # menú del paso › «Suprimir»
    elif como == "mover":
        ventana.timeline.mover.emit("op3", 0)                       # arrastrar el paso en el timeline
    elif como == "marcador":
        doc.mover_marcador(1)                                       # volver atrás es barato (FL-5): no va aparte
        ventana.timeline.marcador.emit(3)                           # rodar el marcador hacia adelante
    else:
        ventana.timeline.pegar.emit(doc.operaciones[0].a_dict(), [])  # Ctrl+V
    assert ventana.timeline.espera.isVisible()                     # calcula aparte: la ventana sigue viva
    limite = time.monotonic() + 60
    while ventana.timeline.espera.isVisible() and time.monotonic() < limite:
        QTest.qWait(20)
    ids = [o.id for o in doc.operaciones]
    esperado = {"suprimir": doc.operaciones[0].suprimida, "mover": ids[0] == "op3", "marcador": doc.marcador == 3,
                "pegar": len(ids) == 4}
    assert esperado[como]
    assert all(r.estado in ("ok", "suprimida") for r in doc.resultados)
    assert hilos and threading.main_thread() not in hilos


def test_reproducir_no_lanza_dos_calculos_a_la_vez(ventana, monkeypatch):
    """▶ del timeline: cada paso espera a que termine el cálculo aparte del anterior (antes, un reloj fijo de 350 ms)."""
    activos, maximo, calcular = [0], [0], documento.Documento.calcular_aparte

    def contar(self, *a, **k):
        activos[0] += 1
        maximo[0] = max(maximo[0], activos[0])
        try:
            time.sleep(0.5)                                         # más que los 350 ms entre pasos
            return calcular(self, *a, **k)
        finally:
            activos[0] -= 1
    monkeypatch.setattr(documento.Documento, "calcular_aparte", contar)
    ventana.timeline._reproducir()
    limite = time.monotonic() + 60
    while (ventana.doc.marcador != 3 or ventana.timeline.espera.isVisible()) and time.monotonic() < limite:
        QTest.qWait(20)
    assert ventana.doc.marcador == 3 and maximo[0] == 1
    assert all(r.estado == "ok" for r in ventana.doc.resultados)
