"""B-1382: la sonda de fluidez (`scripts/prueba_ui/sonda.py`) contaba como congelamiento todo el tiempo que un diálogo
modal estaba abierto dentro del click que lo abre (Restringir automáticamente «1,3 s»; el cálculo real son ~60 ms).
Ahora lo descuenta y vigila el diálogo con un latido: solo cuenta lo que retrasa al bucle de eventos."""
import importlib.util
import time
from pathlib import Path

from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QApplication

from omnicad.restricciones import auto_restringir
from omnicad.restricciones.boceto import Boceto

RAIZ = Path(__file__).resolve().parents[2]


def _sonda():
    QApplication.instance() or QApplication([])
    spec = importlib.util.spec_from_file_location("sonda_b1382", RAIZ / "scripts" / "prueba_ui" / "sonda.py")
    sonda = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sonda)
    return sonda


def _click_con_dialogo(sonda, congelar_ms):
    """Un «click» que abre un lazo modal de 400 ms; con `congelar_ms`, un manejador lo bloquea ese rato adentro."""
    def dialogo():
        lazo = QEventLoop()
        QTimer.singleShot(400, lazo.quit)
        if congelar_ms:
            QTimer.singleShot(100, lambda: time.sleep(congelar_ms / 1000))
        lazo.exec()
    sonda._medir("click", sonda._en_dialogo("dialogo", dialogo))()


def test_dialogo_abierto_no_cuenta_como_congelamiento():
    sonda = _sonda()
    _click_con_dialogo(sonda, 0)
    assert sonda.BLOQUEOS == []


def test_lo_que_congela_adentro_del_dialogo_si_cuenta():
    sonda = _sonda()
    _click_con_dialogo(sonda, 300)
    assert [n for n, ms, _ in sonda.BLOQUEOS] == ["dialogo"] and sonda.BLOQUEOS[0][1] >= 250, sonda.BLOQUEOS


def test_restringir_automaticamente_un_rectangulo_baja_de_250_ms():
    """El cálculo del boceto «Auto» de la prueba de cortes (rectángulo suelto); medido ~2 ms, con margen 100×."""
    b = Boceto()
    b.agregar_rectangulo((-15, -10), (15, 10))
    t = time.perf_counter()
    agregado = auto_restringir(b, {})
    assert (time.perf_counter() - t) * 1000 < 250
    assert len(agregado) >= 4
