"""P-281: cola con cerrojos reales, sin Qt ni motor nativo."""
import multiprocessing as mp
import os
import time
from threading import Event

import pytest

from omnicad import sdk_cola_nativa as cola


def _id(n):
    return f"{n:012x}"


def test_fifo_y_exclusivo(tmp_path):
    turnos = [cola.Turno(tmp_path, _id(n), exclusivo=n == 3) for n in range(1, 5)]
    a, b, exclusivo, ultimo = turnos
    try:
        assert a.intentar() and b.intentar()
        assert not exclusivo.intentar() and not ultimo.intentar()
        a.cerrar()
        assert not exclusivo.intentar() and not ultimo.intentar()
        b.cerrar()
        assert exclusivo.intentar() and not ultimo.intentar()
        exclusivo.cerrar()
        assert ultimo.intentar()
    finally:
        for turno in turnos:
            turno.cerrar()
    assert cola.protegidos(tmp_path) == set()


def test_tope_y_cancelar_turno(tmp_path, monkeypatch):
    monkeypatch.setattr(cola, "TOPE_ESPERA", 2)
    a = cola.Turno(tmp_path, _id(1))
    b = cola.Turno(tmp_path, _id(2))
    try:
        with pytest.raises(ValueError, match="Cola llena"):
            cola.Turno(tmp_path, _id(3))
        b.cerrar()
        c = cola.Turno(tmp_path, _id(3))
        try:
            assert not c.intentar()  # no adelanta a A aunque haya cupos
            assert a.intentar() and c.intentar()
        finally:
            c.cerrar()
    finally:
        a.cerrar()
        b.cerrar()


def _hijo(base, listo, terminar):
    turno = cola.Turno(base, _id(1), exclusivo=True)
    assert turno.intentar()
    listo.set()
    terminar.wait(20)
    os._exit(0)  # simula caída: no llama cerrar()


def test_otro_proceso_y_caida(tmp_path):
    ctx = mp.get_context("spawn")
    listo, terminar = ctx.Event(), ctx.Event()
    hijo = ctx.Process(target=_hijo, args=(tmp_path, listo, terminar))
    hijo.start()
    try:
        assert listo.wait(10)
        otro = cola.Turno(tmp_path, _id(2))
        try:
            assert not otro.intentar()
            assert cola.protegidos(tmp_path) == {_id(1), _id(2)}
            terminar.set()
            hijo.join(10)
            assert hijo.exitcode == 0
            assert otro.intentar()
            assert cola.protegidos(tmp_path) == {_id(2)}
        finally:
            otro.cerrar()
    finally:
        if hijo.is_alive():
            hijo.terminate()
        hijo.join(10)


class Motor:
    def __init__(self):
        self.fin = Event()
        self.estado, self.mensaje, self.codigo = "corriendo", "", None
        self.progreso, self.salida_motor = None, ""

    def esperar(self, timeout=None):
        self.fin.wait(timeout)
        return self.estado

    def terminar(self, estado="terminado"):
        self.estado, self.codigo = estado, 0 if estado == "terminado" else 1
        self.fin.set()

    def cancelar(self):
        self.terminar("cancelado")


def test_ejecucion_en_cola_y_cancelacion(tmp_path):
    base = tmp_path / "cola"
    bloque = cola.Turno(base, _id(1), exclusivo=True)
    assert bloque.intentar()
    llamadas = []

    def arrancar(cancelado):
        assert not cancelado()
        llamadas.append(Motor())
        return llamadas[-1]

    carpeta = tmp_path / _id(2)
    carpeta.mkdir()
    e = cola.EjecucionEnCola(carpeta, cola.Turno(base, carpeta.name), arrancar)
    try:
        assert e.estado == "en_cola" and e.progreso is None and not llamadas
        e.cancelar()
        assert e.esperar(5) == "cancelado"
        assert not carpeta.exists() and not llamadas
        assert cola.protegidos(base) == {_id(1)}
    finally:
        bloque.cerrar()
        e.cancelar()
        e.esperar(5)


def test_fallo_libera_cupo(tmp_path):
    base = tmp_path / "cola"
    a = cola.Turno(base, _id(1), exclusivo=True)
    assert a.intentar()
    carpeta = tmp_path / _id(2)
    carpeta.mkdir()

    def falla(_):
        raise ValueError("Cambió la autorización")

    e = cola.EjecucionEnCola(carpeta, cola.Turno(base, carpeta.name), falla)
    a.cerrar()
    assert e.esperar(5) == "fallido"
    assert "autorización" in e.mensaje and not carpeta.exists()
    assert cola.protegidos(base) == set()


def test_dos_motores_y_tercero(tmp_path):
    base = tmp_path / "cola"
    motores, ejecuciones = [], []

    def arrancar(cancelado):
        assert not cancelado()
        motores.append(Motor())
        return motores[-1]

    try:
        for n in range(1, 4):
            carpeta = tmp_path / _id(n)
            carpeta.mkdir()
            ejecuciones.append(cola.EjecucionEnCola(carpeta, cola.Turno(base, carpeta.name), arrancar))
        assert len(motores) == 2 and ejecuciones[2].estado == "en_cola"
        motores[0].terminar()
        assert ejecuciones[0].esperar(5) == "terminado"
        fin = time.monotonic() + 5
        while len(motores) < 3 and time.monotonic() < fin:
            time.sleep(0.01)
        assert len(motores) == 3 and ejecuciones[2].estado == "corriendo"
        motores[1].terminar("fallido")
        motores[2].terminar()
        assert ejecuciones[1].esperar(5) == "fallido"
        assert ejecuciones[2].esperar(5) == "terminado"
        assert cola.protegidos(base) == set()
    finally:
        for e in ejecuciones:
            e.cancelar()
            e.esperar(5)
