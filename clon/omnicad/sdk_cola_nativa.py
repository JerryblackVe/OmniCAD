"""P-281: cola FIFO compartida por los procesos del mismo almacén local."""
import errno
import re
import shutil
import stat
import sys
import threading
import time
from contextlib import contextmanager
from pathlib import Path

from .sdk_cerrojos_nativos import _exclusion

TOPE_ACTIVOS = 2
TOPE_ESPERA = 32
PAUSA = 0.05
# Tope solo contra un dueño colgado: quien retiene el cerrojo está verificando el motor (se suelta solo si muere) y
# varias tareas a la vez esperan más de unos segundos (B-1078). Se puede cancelar mientras tanto.
ESPERA_CERROJO = 120
ESPERA_VENTANA = 5      # en el hilo de la ventana (MCP en vivo) no se congela 2 minutos: el tope de siempre (B-1081)
_TICKET = re.compile(r"([0-9]{16})-([0-9a-f]{12})-([ps])\Z")
_EN_COLA = "En cola: esperando turno"
_TERMINALES = ("terminado", "fallido", "cancelado", "tiempo", "cpu", "memoria", "disco")


def _ocupado(error):
    return error.errno in (errno.EACCES, errno.EAGAIN, errno.EDEADLK)


def _seguro(ruta):
    info = ruta.lstat()
    return stat.S_ISDIR(info.st_mode) and not getattr(info, "st_file_attributes", 0) & 0x400


def _marca(ticket, nombre):
    try:
        info = (ticket / nombre).lstat()
    except FileNotFoundError:
        return False
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or getattr(info, "st_file_attributes", 0) & 0x400):
        raise ValueError("Estado de cola inseguro")
    return True


def _activo(ticket):
    return _marca(ticket, "activo")


def _retirable(ticket):
    """Sin dueño no significa sin motor. Los tickets antiguos activos no tienen prueba."""
    if not _activo(ticket):
        return True
    if not _marca(ticket, "protocolo2"):
        return False
    armado = _marca(ticket, "custodia")
    fin = _marca(ticket, "fin_custodia")
    if fin and not armado:
        raise ValueError("Custodia incoherente")
    return not armado or fin


def retenido(ticket):
    """La duda sobre el estado de custodia tampoco autoriza borrar temporales."""
    try:
        return not _seguro(ticket) or not _retirable(ticket)
    except FileNotFoundError:
        return False
    except (OSError, ValueError):
        return True


def raiz(trabajos):
    return Path(trabajos).parent / "cola_motores"


def _en_ventana():
    qt = sys.modules.get("PySide6.QtWidgets")     # sin importar Qt: la CLI y el núcleo no lo tienen
    return threading.current_thread() is threading.main_thread() and bool(qt and qt.QApplication.instance())


@contextmanager
def _global(base, cancelado=None):
    base.mkdir(parents=True, exist_ok=True)
    if not _seguro(base):
        raise ValueError("Cola de motores insegura")
    fin = time.monotonic() + (ESPERA_VENTANA if _en_ventana() else ESPERA_CERROJO)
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
    """Conservar también los tickets huérfanos cuyo motor no tiene fin certificado."""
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
            if _retirable(ruta):
                shutil.rmtree(ruta)
            else:
                vivos.append(ruta)
    activos = [p for p in vivos if _activo(p)]
    if len(activos) > TOPE_ACTIVOS or len(activos) > 1 and any(p.name.endswith("-s") for p in activos):
        raise ValueError("Estado de cola incoherente")
    return vivos


def armar_custodia(ruta):
    """La marca se publica antes de poder lanzar el motor, bajo el mismo cerrojo que recupera."""
    with _global(ruta.parent):
        if (ruta not in _tickets(ruta.parent) or not _activo(ruta) or not _marca(ruta, "protocolo2")
                or _marca(ruta, "custodia") or _marca(ruta, "fin_custodia")):
            raise ValueError("No hay turno para el custodio")
        (ruta / "custodia").touch(exist_ok=False)


def confirmar_custodia(ruta):
    """Solo el custodio, después de confirmar que el grupo no contiene procesos."""
    if not _marca(ruta, "custodia"):
        raise ValueError("Custodia no armada")
    (ruta / "fin_custodia").touch(exist_ok=False)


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
                (self.ruta / "protocolo2").touch(exist_ok=False)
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
        # Soltar el dueño no retira un ticket armado sin fin confirmado.
        cerrojo, self.cerrojo = self.cerrojo, None
        if cerrojo is None:
            return
        try:
            with _global(self.base):
                liberar, cerrojo = cerrojo, None
                liberar.__exit__(None, None, None)
                if _retirable(self.ruta):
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
                # El cerrojo de dueño ya se soltó; se retira solo con el fin certificado.
                pass
            if estado != "terminado" and not retenido(self.turno.ruta):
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
        if retenido(self.turno.ruta):
            return  # no borrar temporales de un motor cuyo fin no se conoce
        shutil.rmtree(self.carpeta, ignore_errors=True)
