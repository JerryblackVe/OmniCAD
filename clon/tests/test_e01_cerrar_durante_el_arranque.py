"""E01 (R3, B-1248): en un proceso corto de la API salía «ErrorPlugin: El plugin «x» se detuvo (cerrado).» (con traceback) aunque
todo hubiera salido bien. Causa: un plugin que escucha avisos arranca en un hilo aparte; si el proceso termina justo ahí,
`cerrar_todos` lo cierra a propósito, pero `arrancar` pisaba ese motivo con «no arrancó» y `_arrancar_aparte` ya no lo
reconocía como cierre voluntario (por eso lo anotaba como fallo)."""
import logging
import sys
import threading
import time

from omnicad import sdk_proceso
from omnicad.sdk_proceso import Anfitrion


def _anfitrion_que_no_contesta(tmp_path, monkeypatch):
    """Un hijo real que nunca responde «iniciar»: el arranque queda esperando hasta que alguien lo cierre."""
    monkeypatch.setattr(sdk_proceso, "_argv", lambda ruta, nombre: ([sys.executable, "-c", "import time; time.sleep(60)"], str(tmp_path)))
    a = Anfitrion("x", tmp_path, ())
    a._exigir_aprobacion = lambda: None
    return a


def test_cerrar_a_mitad_del_arranque_aparte_no_se_anota_como_fallo(tmp_path, monkeypatch, caplog):
    a = _anfitrion_que_no_contesta(tmp_path, monkeypatch)
    a.de_cache = True
    with caplog.at_level(logging.WARNING, logger="omnicad.sdk_proceso"):
        a._arrancar_aparte()
        for _ in range(100):                      # espera a que el hijo exista: el arranque ya está esperando su respuesta
            if a.proceso is not None:
                break
            time.sleep(0.05)
        assert a.proceso is not None
        time.sleep(0.2)
        a.cerrar()                                # lo que hace `cerrar_todos` al salir el proceso
        for hilo in threading.enumerate():
            if hilo.name == "plugin-x":
                hilo.join(5)
    assert a.caido == "cerrado"
    assert not [r for r in caplog.records if "no arrancó" in r.getMessage()]
    assert not a.vivo()


def test_un_arranque_que_falla_solo_sigue_diciendo_que_no_arranco(tmp_path, monkeypatch):
    monkeypatch.setattr(sdk_proceso, "_argv", lambda ruta, nombre: ([sys.executable, "-c", "raise SystemExit(3)"], str(tmp_path)))
    a = Anfitrion("x", tmp_path, ())
    a._exigir_aprobacion = lambda: None
    try:
        a.arrancar()
    except sdk_proceso.ErrorPlugin:
        pass
    assert a.caido == "no arrancó"
