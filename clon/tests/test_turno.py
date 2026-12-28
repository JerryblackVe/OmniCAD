"""`scripts/turno.py`: la fila respeta el orden de llegada (P-131)."""
import importlib.util
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "turno.py"
ESPEC = importlib.util.spec_from_file_location("turno", SCRIPT)
turno = importlib.util.module_from_spec(ESPEC)
ESPEC.loader.exec_module(turno)


def test_la_fila_respeta_el_orden_de_llegada_y_limpia_numeros_muertos(tmp_path, monkeypatch):
    monkeypatch.setattr(turno.tempfile, "tempdir", str(tmp_path))     # candados aislados de la PC
    muerto = tmp_path / "omnicad_turno_fila_00000000000000000001_1.lock"   # número de un proceso que ya murió
    muerto.write_text("")
    dormir = time.sleep
    # B consulta 50 veces más seguido que A: sin fila, B le gana el lugar aunque A llegó antes.
    monkeypatch.setattr(turno.time, "sleep", lambda s: dormir(0.5 if threading.current_thread().name == "A" else 0.01))
    ocupado = open(tmp_path / "omnicad_turno_0.lock", "a+")
    assert turno._tomar(ocupado)
    orden = []

    def esperar():
        candado = turno._esperar_lugar(1)
        orden.append(threading.current_thread().name)
        turno._soltar(candado)
        candado.close()

    a = threading.Thread(target=esperar, name="A")
    a.start()
    limite = time.monotonic() + 3
    while muerto.exists() and time.monotonic() < limite:
        dormir(0.02)
    dormir(0.1)
    b = threading.Thread(target=esperar, name="B")
    b.start()
    dormir(0.2)
    turno._soltar(ocupado)
    ocupado.close()
    a.join(10)
    b.join(10)
    assert orden == ["A", "B"]
    assert not muerto.exists()
    assert not list(tmp_path.glob("omnicad_turno_fila_*"))


def test_quien_pide_un_solo_lugar_no_frena_a_quien_puede_usar_otro(tmp_path, monkeypatch):
    """23/12: una corrida con OMNICAD_TURNOS=1, primera en la fila, dejó 12 minutos parados a 5 lugares libres."""
    monkeypatch.setattr(turno.tempfile, "tempdir", str(tmp_path))
    ocupado = open(tmp_path / "omnicad_turno_0.lock", "a+")
    primero = open(tmp_path / "omnicad_turno_fila_00000000000000000001_1_L1.lock", "a+")   # espera el lugar 0
    assert turno._tomar(ocupado) and turno._tomar(primero)
    candado = turno._esperar_lugar(6)
    assert Path(candado.name).name == "omnicad_turno_1.lock"      # el 0 queda para quien ya esperaba
    mio = str(tmp_path / "omnicad_turno_fila_00000000000000000009_9_L6.lock")
    open(mio, "a+").close()
    assert turno._reservados(str(tmp_path), mio) == 1
    viejo = open(tmp_path / "omnicad_turno_fila_00000000000000000002_2.lock", "a+")       # turno.py sin el cambio
    assert turno._tomar(viejo)
    assert turno._reservados(str(tmp_path), mio) >= 6
    for f in (ocupado, primero, candado, viejo):
        turno._soltar(f)
        f.close()


def test_los_lugares_tienen_tope_segun_los_hilos(monkeypatch):
    monkeypatch.setattr(turno.os, "cpu_count", lambda: 12)
    monkeypatch.setenv("OMNICAD_TURNOS", "6")
    assert turno._leer_opciones(["--", "x"])[1] == 4
    assert turno._leer_opciones(["--lugares", "6", "--", "x"])[1] == 6      # pedido a mano: máquina dedicada
    monkeypatch.delenv("OMNICAD_TURNOS")          # la PC no define la variable: de a 1
    assert turno._leer_opciones(["--", "x"])[1] == 1


def test_con_omnicad_hilos_opencascade_usa_esa_cantidad():
    codigo = ("from omnicad.nucleo import geometria\n"
              "from OCP.OSD import OSD_ThreadPool\n"
              "print(OSD_ThreadPool.DefaultPool_s().NbThreads())")
    salida = subprocess.run([sys.executable, "-c", codigo], env={**os.environ, "OMNICAD_HILOS": "2"},
                            cwd=SCRIPT.parents[1] / "clon", capture_output=True, text=True, check=True).stdout
    assert salida.split()[-1] == "2"
