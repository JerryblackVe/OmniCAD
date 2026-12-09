"""P-281: regresiones de capacidad, exclusión y recuperación entre sesiones."""
import multiprocessing as mp
import os
import subprocess
import sys
import time
from threading import Event

import pytest
from test_sdk_cola_nativa import Motor, _id
from test_sdk_historial_nativo import crear

from omnicad import sdk_cola_nativa as cola
from omnicad import sdk_historial_nativo as historial


@pytest.fixture
def trabajo(tmp_path):
    """Misma fixture que `test_sdk_historial_nativo`, reexportada para este módulo."""
    raiz = tmp_path / "trabajos" / "abcdef012345"
    (raiz / "entrada").mkdir(parents=True)
    (raiz / "salida").mkdir()
    (raiz / "entrada/tabla.csv").write_bytes(b"a\n5\n")
    (raiz / "salida/informe.json").write_bytes(b'{"media":5}')
    return raiz


def test_tope_real_32_en_espera(tmp_path):
    turnos = []
    try:
        for n in range(1, 35):
            t = cola.Turno(tmp_path, _id(n))
            turnos.append(t)
            if n <= 2:
                assert t.intentar()
            else:
                assert not t.intentar()
        with pytest.raises(ValueError, match="Cola llena"):
            cola.Turno(tmp_path, _id(35))
        assert len(cola.protegidos(tmp_path)) == 34
        turnos[-1].cerrar()
        turnos.append(cola.Turno(tmp_path, _id(35)))
        assert not turnos[-1].intentar()
    finally:
        for t in turnos:
            t.cerrar()
    assert not cola.protegidos(tmp_path)


def _sesion(base, n, exclusivo, admitido, activo, terminar):
    turno = cola.Turno(base, _id(n), exclusivo)
    motor = None
    try:
        admitido.set()
        fin = time.monotonic() + 20
        while not turno.intentar():
            if time.monotonic() > fin:
                raise RuntimeError("Turno no concedido")
            time.sleep(0.02)
        motor = subprocess.Popen([sys.executable, "-c", "import sys; sys.stdin.buffer.read(1)"],
                                 stdin=subprocess.PIPE)
        activo.set()
        terminar.wait(20)
        motor.communicate(b"x", timeout=5)
        assert motor.returncode == 0
    finally:
        if motor is not None and motor.poll() is None:
            motor.kill()
            motor.wait()
        turno.cerrar()


def test_cuatro_sesiones_con_procesos_reales(tmp_path):
    ctx = mp.get_context("spawn")
    sesiones = []
    try:
        for n in range(1, 5):
            admitido, activo, terminar = ctx.Event(), ctx.Event(), ctx.Event()
            p = ctx.Process(target=_sesion, args=(tmp_path, n, n == 3, admitido, activo, terminar))
            p.start()
            sesiones.append((p, activo, terminar))
            assert admitido.wait(10)
            if n <= 2:
                assert activo.wait(10)
            else:
                assert not activo.wait(0.1)
        a, b, exclusivo, ultimo = sesiones
        a[2].set()
        a[0].join(10)
        assert a[0].exitcode == 0
        assert not exclusivo[1].wait(0.1) and not ultimo[1].is_set()
        b[2].set()
        b[0].join(10)
        assert b[0].exitcode == 0 and exclusivo[1].wait(10)
        assert not ultimo[1].wait(0.1)
        exclusivo[2].set()
        exclusivo[0].join(10)
        assert exclusivo[0].exitcode == 0 and ultimo[1].wait(10)
        ultimo[2].set()
        ultimo[0].join(10)
        assert ultimo[0].exitcode == 0
        assert not cola.protegidos(tmp_path)
    finally:
        for p, _, terminar in sesiones:
            terminar.set()
            p.join(3)
            if p.is_alive():
                p.terminate()
                p.join(5)


def test_cancelar_al_conceder_turno(tmp_path, monkeypatch):
    turno = cola.Turno(tmp_path / "cola", _id(1))
    trabajo = tmp_path / _id(1)
    trabajo.mkdir()
    cancelar = Event()
    original = turno.intentar

    def conceder(cancelado=None):
        concedido = original(cancelado)
        cancelar.set()
        return concedido

    monkeypatch.setattr(turno, "intentar", conceder)
    with pytest.raises(InterruptedError, match="cancelada"):
        cola.EjecucionEnCola(trabajo, turno, lambda _: pytest.fail("Arrancó tras cancelar"), cancelar)
    assert not cola.protegidos(turno.base)


def test_no_liberar_sin_confirmar_fin(tmp_path):
    fallo, confirmar = Event(), Event()

    class MotorDudoso(Motor):
        def esperar(self, timeout=None):
            if not confirmar.is_set():
                fallo.set()
                raise OSError("No se pudo consultar el motor")
            return super().esperar(timeout)

        def cancelar(self):
            if not confirmar.is_set():
                raise OSError("No se pudo cortar el motor")
            super().cancelar()

    base = tmp_path / "cola"
    carpeta = tmp_path / _id(1)
    carpeta.mkdir()
    turno = cola.Turno(base, carpeta.name, exclusivo=True)
    e = cola.EjecucionEnCola(carpeta, turno, lambda _: MotorDudoso())
    otro = cola.Turno(base, _id(2))
    try:
        assert fallo.wait(5)
        time.sleep(0.15)
        assert e.estado == "corriendo" and carpeta.exists() and not otro.intentar()
        confirmar.set()
        assert e.esperar(5) == "fallido"
        assert otro.intentar() and not carpeta.exists()
    finally:
        confirmar.set()
        e.cancelar()
        e.esperar(5)
        otro.cerrar()


@pytest.mark.parametrize("tipo", ["simbolico", "duro"])
def test_cerrojo_inseguro(tmp_path, tipo):
    externo = tmp_path / "externo"
    externo.write_bytes(b"no tocar")
    base = tmp_path / "cola"
    base.mkdir()
    try:
        if tipo == "duro":
            (base / ".cerrojo").hardlink_to(externo)
        else:
            (base / ".cerrojo").symlink_to(externo)
    except OSError:
        pytest.skip("Sistema sin enlaces")
    with pytest.raises(ValueError, match="Cerrojo inseguro"):
        cola.Turno(base, _id(1))
    assert externo.read_bytes() == b"no tocar"


def test_marcador_activo_inseguro(tmp_path):
    a = cola.Turno(tmp_path, _id(1))
    try:
        (a.ruta / "activo").mkdir()
        with pytest.raises(ValueError, match="Estado de cola inseguro"):
            cola.Turno(tmp_path, _id(2))
    finally:
        (a.ruta / "activo").rmdir()
        a.cerrar()


@pytest.mark.parametrize("error,estado", [(ValueError("Cola llena"), "fallido"),
                                           (InterruptedError("Tarea cancelada"), "cancelado")])
def test_abortar_registra_fallo_explicito(trabajo, error, estado):
    archivo = crear(trabajo)
    archivo.finalizar("en_cola", cola._EN_COLA, "")
    archivo.abortar(error)
    r = historial.recuperar(archivo.carpeta)
    assert r["state"] == estado and r["message"] == str(error)
    assert historial.verificar(archivo.carpeta, r, 0)["tabla"].read_bytes() == b"a\n5\n"


def _caer_en_cola(trabajo, listo, terminar):
    archivo = crear(trabajo)
    archivo.finalizar("en_cola", cola._EN_COLA, "")
    turno = cola.Turno(cola.raiz(trabajo.parent), trabajo.name)
    assert not turno.intentar()
    listo.set()
    terminar.wait(20)
    os._exit(0)


def test_caida_en_espera_conserva_historial(trabajo):
    base = cola.raiz(trabajo.parent)
    bloque = cola.Turno(base, _id(1), exclusivo=True)
    assert bloque.intentar()
    ctx = mp.get_context("spawn")
    listo, terminar = ctx.Event(), ctx.Event()
    p = ctx.Process(target=_caer_en_cola, args=(trabajo, listo, terminar))
    p.start()
    carpeta = historial.raiz(trabajo.parent) / trabajo.name
    try:
        assert listo.wait(10)
        assert historial.recuperar(carpeta)["state"] == "en_cola"
        terminar.set()
        p.join(10)
        assert p.exitcode == 0
        assert cola.protegidos(base) == {_id(1)}
        r = historial.recuperar(carpeta)
        assert r["state"] == "interrumpido"
        assert historial.verificar(carpeta, r, 0)["tabla"].read_bytes() == b"a\n5\n"
    finally:
        terminar.set()
        if p.is_alive():
            p.terminate()
        p.join(10)
        bloque.cerrar()


def test_cancelacion_verificando_copias(trabajo):
    archivo = crear(trabajo)
    try:
        cancelar = Event()
        cancelar.set()
        with pytest.raises(InterruptedError, match="cancelada"):
            historial.verificar(trabajo, archivo.registro, 0, cancelar)
    finally:
        archivo.cerrar()



def test_repetir_verifica_bytes_copiados(trabajo, tmp_path):
    archivo = crear(trabajo)
    archivo.finalizar("en_cola", cola._EN_COLA, "")
    archivo.abortar(InterruptedError("Tarea cancelada"))
    registro = historial.recuperar(archivo.carpeta)
    historial.verificar(archivo.carpeta, registro, 0)
    destino = tmp_path / "repetida.csv"
    historial.copiar_entrada_guardada(archivo.carpeta, registro, "tabla", destino)
    assert destino.read_bytes() == b"a\n5\n"
    (archivo.carpeta / "entrada/tabla.csv").write_bytes(b"a\n9\n")
    with pytest.raises(ValueError, match="No se recuperó"):
        historial.copiar_entrada_guardada(archivo.carpeta, registro, "tabla", tmp_path / "alterada.csv")
