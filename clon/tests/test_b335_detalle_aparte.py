"""B-335: el detalle a la distancia (mallas gruesas para lo que se ve chico) se calcula en un proceso aparte, nunca en
la ventana. Con un STEP de 48 MB la bobina `CuCoil` congeló la ventana 6,19 s: el mallador de OCC no suelta el GIL,
así que tampoco alcanzaba un hilo."""
import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from omnicad.nucleo import aislado  # noqa: E402
from omnicad.nucleo import geometria as geo  # noqa: E402
from omnicad.registro_uso.detector import UMBRALES  # noqa: E402
from omnicad.timeline.documento import Documento  # noqa: E402
from omnicad.timeline.operaciones import OpPrimitiva  # noqa: E402
from omnicad.timeline.ops_solido import OpBobina  # noqa: E402
from omnicad.ui import visor3d  # noqa: E402


@pytest.fixture
def visor():
    app = QApplication.instance() or QApplication([])
    v = visor3d.Visor3D()
    v.resize(800, 600)
    yield v, app
    v.deleteLater()


def _bobina_cortada():
    """Bobina chica ya modificada por un paso anterior (un corte), como pide la regla de las vías rápidas."""
    doc = Documento()
    doc.agregar(OpBobina(doc.nuevo_id(), diametro="20 mm", revoluciones="6", altura="30 mm", tamano="2 mm"))
    doc.agregar(OpPrimitiva(doc.nuevo_id(), forma="caja", ancho="6", largo="6", alto="40", x="10", operacion="cortar",
                            objetivo="op1.c1"))
    assert [r.estado for r in doc.resultados] == ["ok", "ok"]
    return doc.estado_final


def _lejos(v):
    v.set_modelo(_bobina_cortada())
    v.encuadrar()
    fina = v.triangulos_dibujados()
    v.distancia *= 30                                   # la bobina queda de unos 20 px
    assert v.triangulos_dibujados() == fina and v._lod_pendientes
    return fina


def _hasta_terminar(v, app, segundos=120):
    """Corre el bucle de eventos hasta que llega el detalle; devuelve el mayor hueco entre vueltas, en ms."""
    hueco, limite = 0.0, time.perf_counter() + segundos
    while (v._lod_pendientes or v._lod_lote or v._t_lod.isActive()) and time.perf_counter() < limite:
        antes = time.perf_counter()
        app.processEvents()
        hueco = max(hueco, time.perf_counter() - antes)
        time.sleep(0.002)
    assert time.perf_counter() < limite, "el detalle a la distancia no llegó"
    return hueco * 1000


def test_b335_el_detalle_de_una_bobina_no_traba_la_ventana(visor, monkeypatch):
    v, app = visor
    fina = _lejos(v)
    llamadas = []

    def mallador_lento(*a, **k):        # como BRepMesh: retiene el GIL (sum en C no lo suelta) y tarda
        llamadas.append(1)
        sum(range(60_000_000))
        return (0, 0)

    for nombre in ("teselar", "teselar_aparte", "teselar_por_cara"):
        monkeypatch.setattr(geo, nombre, mallador_lento)
    hueco = _hasta_terminar(v, app)
    assert hueco < UMBRALES["bloqueo_ui_ms"], f"la ventana quedó {hueco:.0f} ms sin responder"
    assert not llamadas                                 # la ventana no malló nada
    assert v.triangulos_dibujados() < fina / 2          # llegó la malla gruesa del proceso aparte


def test_b335_si_el_proceso_aparte_falla_queda_la_malla_fina(visor, monkeypatch):
    v, app = visor
    fina = _lejos(v)

    def romper(*a, **k):
        raise aislado.CaidaNativa("simulada")

    monkeypatch.setattr(aislado, "_correr", romper)
    _hasta_terminar(v, app)
    assert v.triangulos_dibujados() == fina and not v._lod_pendientes and not v._lod_lote
