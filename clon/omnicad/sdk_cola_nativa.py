"""P-281: cola FIFO compartida por los procesos del mismo almacén local."""
import errno
import re
import shutil
import stat
import threading
import time
from contextlib import contextmanager
from pathlib import Path

from .sdk_cerrojos_nativos import _exclusion

TOPE_ACTIVOS = 2
TOPE_ESPERA = 32
PAUSA = 0.05
ESPERA_CERROJO = 5
_TICKET = re.compile(r"([0-9]{16})-([0-9a-f]{12})-([ps])\Z")
_EN_COLA = "En cola: esperando turno"
_TERMINALES = ("terminado", "fallido", "cancelado", "tiempo", "cpu", "memoria", "disco")


def _ocupado(error):
    return error.errno in (errno.EACCES, errno.EAGAIN, errno.EDEADLK)


def _seguro(ruta):
    info = ruta.lstat()
    return stat.S_ISDIR(info.st_mode) and not getattr(info, "st_file_attributes", 0) & 0x400


def _activo(ticket):
    try:
        info = (ticket / "activo").lstat()
    except FileNotFoundError:
        return False
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or getattr(info, "st_file_attributes", 0) & 0x400):
        raise ValueError("Estado de cola inseguro")
    return True


def raiz(trabajos):
    return Path(trabajos).parent / "cola_motores"


@contextmanager
def _global(base, cancelado=None):
    base.mkdir(parents=True, exist_ok=True)
    if not _seguro(base):
        raise ValueError("Cola de motores insegura")
    fin = time.monotonic() + ESPERA_CERROJO
    while True:
        if cancelado is not None and cancelado():
            raise InterruptedError("Tarea cancelada")
        cerrojo = _exclusion(base)
        try:
            cerrojo.__enter__()
        except OSError as error:
            if not _ocupado(error) or time.monotonic() >= fin:
                raise OSError("No se pudo controlar la cola de motores") from error
            time.sleep(PAUSA)
        else:
            break
    try:
        if cancelado is not None and cancelado():
            raise InterruptedError("Tarea cancelada")
        yield
    finally:
        cerrojo.__exit__(None, None, None)


def _tickets(base):
    """Bajo el cerrojo global: sacar solo tickets cuyo dueño perdió el cerrojo."""
    vivos = []
    for ruta in sorted(base.iterdir()):
        if not _TICKET.fullmatch(ruta.name):
            continue
        if not _seguro(ruta):
            raise ValueError("Ticket de cola inseguro")
        try:
            with _exclusion(ruta):
                pass
        except OSError as error:
            if not _ocupado(error):
                raise
            vivos.append(ruta)
        else:
            shutil.rmtree(ruta)
    activos = [p for p in vivos if _activo(p)]
    if len(activos) > TOPE_ACTIVOS or len(activos) > 1 and any(p.name.endswith("-s") for p in activos):
        raise ValueError("Estado de cola incoherente")
    return vivos


def _elegible(ticket, vivos, tope):
    activos = [p for p in vivos if _activo(p)]
    espera = [p for p in vivos if p not in activos]
    if not espera or espera[0] != ticket:
        return False
    if ticket.name.endswith("-s"):
        return not activos
    return len(activos) < tope and not any(p.name.endswith("-s") for p in activos)


class Turno:
    """Ticket con dueño vivo. El cerrojo se conserva durante espera y ejecución."""
    def __init__(self, base, job, exclusivo=False, *, cancelado=None):
        self.base = Path(base)
        if not isinstance(job, str) or not re.fullmatch(r"[0-9a-f]{12}", job):
            raise ValueError("ID de trabajo inválido")
        if type(exclusivo) is not bool:
            raise ValueError("Modo de ejecución inválido")
        self.cerrojo = None
        with _global(self.base, cancelado):
            vivos = _tickets(self.base)
            if any(_TICKET.fullmatch(p.name)[2] == job for p in vivos):
                raise ValueError("Trabajo ya en cola")
            if sum(not _activo(p) for p in vivos) >= TOPE_ESPERA:
                raise ValueError("Cola llena: esperá un turno")
            orden = max((int(p.name[:16]) for p in vivos), default=0) + 1
            if orden >= 10**16:
                raise ValueError("Cola de motores agotada")
            self.ruta = self.base / f"{orden:016d}-{job}-{'s' if exclusivo else 'p'}"
            self.ruta.mkdir()
            try:
                self.cerrojo = _exclusion(self.ruta)
                self.cerrojo.__enter__()
            except BaseException:
                shutil.rmtree(self.ruta, ignore_errors=True)
                raise

    def intentar(self, cancelado=None):
        with _global(self.base, cancelado):
            vivos = _tickets(self.base)
            if self.ruta not in vivos:
                raise OSError("Se perdió el turno del motor")
            if _activo(self.ruta):
                return True
            if _elegible(self.ruta, vivos, TOPE_ACTIVOS):
                (self.ruta / "activo").touch(exist_ok=False)
                return True
            return False

    def cerrar(self):
        # Un dueño que cae deja el ticket, no el cerrojo. La próxima admisión lo retira.
        cerrojo, self.cerrojo = self.cerrojo, None
        if cerrojo is None:
            return
        try:
            with _global(self.base):
                liberar, cerrojo = cerrojo, None
                liberar.__exit__(None, None, None)
                shutil.rmtree(self.ruta)
        finally:
            if cerrojo is not None:
                cerrojo.__exit__(None, None, None)


def protegidos(base):
    """La limpieza de temporales no debe tocar trabajos en espera (ni autopruebas)."""
    if not base.exists():
        return set()
    with _global(base):
        return {_TICKET.fullmatch(p.name)[2] for p in _tickets(base)}


class EjecucionEnCola:
    """Adaptador del ejecutor: entrega ID sin esperar un cupo y conserva cancelación."""
    def __init__(self, carpeta, turno, arrancar, cancelacion=None):
        self.carpeta, self.turno = carpeta, turno
        self._motor = None
        self._estado, self._mensaje = "en_cola", _EN_COLA
        self._cancelar = threading.Event()
        self._externa = cancelacion
        self._codigo = None
        try:
            if self._cancelado():
                raise InterruptedError("Tarea cancelada")
            if turno.intentar(self._cancelado):
                if self._cancelado():
                    raise InterruptedError("Tarea cancelada")
                self._motor = arrancar(self._cancelado)
            self._hilo = threading.Thread(target=self._seguir, args=(arrancar,), daemon=True,
                                          name=f"cola-{carpeta.name}")
            self._hilo.start()
        except BaseException:
            if self._motor is not None:
                self._detener()
            turno.cerrar()
            raise

    def _cancelado(self):
        return self._cancelar.is_set() or self._externa is not None and self._externa.is_set()

    @property
    def estado(self):
        if self._estado in _TERMINALES:
            return self._estado
        return "corriendo" if self._motor is not None else "en_cola"

    @property
    def mensaje(self):
        return self._motor.mensaje if self._motor is not None and self._mensaje == _EN_COLA else self._mensaje

    @property
    def progreso(self):
        return self._motor.progreso if self._motor is not None else None

    @property
    def salida_motor(self):
        return self._motor.salida_motor if self._motor is not None else ""

    @property
    def codigo(self):
        return self._motor.codigo if self._motor is not None else self._codigo

    def __getattr__(self, nombre):
        motor = self._motor
        if motor is None:
            raise AttributeError(nombre)
        return getattr(motor, nombre)

    def _detener(self):
        """No liberar el cupo hasta que esperar() confirme un estado terminal."""
        self._mensaje = "Confirmando la terminación del motor"
        while True:
            try:
                self._motor.cancelar()
            except Exception:
                pass
            try:
                if self._motor.esperar(PAUSA) in _TERMINALES:
                    return
            except Exception:
                pass
            time.sleep(PAUSA)

    def _seguir(self, arrancar):
        estado, mensaje = "fallido", "No se pudo arrancar el motor"
        confirmado = False
        try:
            while self._motor is None:
                if self._cancelado():
                    raise InterruptedError("Tarea cancelada")
                if self.turno.intentar(self._cancelado):
                    if self._cancelado():
                        raise InterruptedError("Tarea cancelada")
                    self._motor = arrancar(self._cancelado)
                    break
                self._cancelar.wait(PAUSA)
            while True:
                if self._cancelado():
                    self._motor.cancelar()
                estado_motor = self._motor.esperar(PAUSA)
                if estado_motor in _TERMINALES:
                    confirmado = True
                    estado, mensaje = estado_motor, self._motor.mensaje
                    break
                if estado_motor != "corriendo":
                    raise RuntimeError("Estado de motor desconocido")
        except InterruptedError:
            estado, mensaje = "cancelado", "Tarea cancelada"
        except Exception as error:
            mensaje = str(error) or type(error).__name__
        finally:
            if self._motor is not None and not confirmado:
                self._detener()
            try:
                self.turno.cerrar()
            except (OSError, ValueError):
                # El cerrojo de dueño ya se soltó: una próxima consulta retira el ticket.
                pass
            if estado != "terminado":
                shutil.rmtree(self.carpeta, ignore_errors=True)
            self._mensaje, self._estado = mensaje, estado

    def esperar(self, timeout=None):
        self._hilo.join(timeout)
        return self.estado

    def cancelar(self):
        self._cancelar.set()
        # El hilo vigía solicita la cancelación y confirma la terminación.

    def descartar(self):
        if self.estado in ("en_cola", "corriendo"):
            raise RuntimeError("El trabajo sigue activo")
        shutil.rmtree(self.carpeta, ignore_errors=True)
