"""P-281: custodio independiente del dueño del ticket; no mata por PID."""
import json
import os
import stat
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import sdk_cola_nativa as cola

_ORDEN = "orden_custodia.json"
_ESTADO = "estado_custodia.json"


def _guardar(ruta, datos):
    temporal = ruta.with_suffix(".tmp")
    temporal.write_text(json.dumps(datos, ensure_ascii=True), encoding="utf-8")
    for intento in range(10):
        try:
            os.replace(temporal, ruta)
            return
        except PermissionError:
            if intento == 9:
                raise
            time.sleep(0.02)  # Windows: el lector puede tener abierto el destino


def _leer(ruta):
    info = ruta.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > 1024**2
            or getattr(info, "st_file_attributes", 0) & 0x400):
        raise ValueError("Registro de custodia inseguro")
    return json.loads(ruta.read_text(encoding="utf-8"))


def cgroup_poblado(carpeta):
    """La cuenta recursiva del núcleo; nunca confundir error de lectura con grupo vacío."""
    carpeta = Path(carpeta)
    try:
        texto = (carpeta / "cgroup.events").read_text(encoding="ascii")
    except FileNotFoundError:
        try:
            carpeta.stat()
        except FileNotFoundError:
            return False  # cgroup v2 no permite retirar un grupo poblado
        raise
    valores = [linea.split()[1:] for linea in texto.splitlines() if linea.split()[:1] == ["populated"]]
    if valores not in ([["0"]], [["1"]]):
        raise OSError("No se pudo confirmar la población del cgroup")
    return valores == [["1"]]


def _padre_vivo():
    """La tubería no transporta órdenes: EOF (o cualquier dato) significa cancelar."""
    try:
        if sys.platform == "win32":
            import _winapi
            import msvcrt

            return _winapi.PeekNamedPipe(msvcrt.get_osfhandle(0))[0] == 0
        import select

        if not stat.S_ISFIFO(os.fstat(0).st_mode):
            return False
        return not select.select([0], [], [], 0)[0]
    except (OSError, ValueError):
        return False


def _datos(motor):
    return {"state": motor.estado, "message": motor.mensaje, "progress": motor.progreso,
            "code": motor.codigo, "output": motor.salida_motor}


def principal(argv, fabrica=None):
    """Proceso de confianza. Solo él lanza el motor y certifica el fin del grupo."""
    if fabrica is None:
        from .sdk_ejecutor_nativo import Ejecucion

        fabrica = Ejecucion
    ruta = Path(argv[0]).absolute()
    orden = _leer(ruta / _ORDEN)
    trabajo = Path(orden["trabajo"]).absolute()
    if (ruta.parent != cola.raiz(trabajo.parent) or not cola._TICKET.fullmatch(ruta.name)
            or cola._TICKET.fullmatch(ruta.name)[2] != trabajo.name):
        raise ValueError("Ticket de custodia inválido")
    if not _padre_vivo():
        return 0
    cola.armar_custodia(ruta)
    motor = None
    seguro = threading.Event()
    cancelado = False
    estado = {"state": "fallido", "message": "No se pudo arrancar el motor", "progress": None,
              "code": None, "output": ""}
    try:
        if not _padre_vivo():
            seguro.set()  # no se llamó al ejecutor
            estado.update(state="cancelado", message="Tarea cancelada")
        else:
            extra = {"confirmar_aislamiento": True} if orden.get("confirmar_aislamiento") else {}
            if orden.get("es_python"):
                extra["es_python"] = True
            if orden.get("plugin") is not None:
                extra["plugin"] = orden["plugin"]
            motor = fabrica(orden["argv"], trabajo, orden["entorno"], orden["limites"],
                            salida=orden["salida"], sin_motor=seguro.set, **extra)
            anterior = None
            while True:
                if not _padre_vivo() and not cancelado:
                    cancelado = True
                    motor.cancelar()
                final = motor.esperar(cola.PAUSA)
                estado = _datos(motor)
                if final in cola._TERMINALES:
                    seguro.set()
                    break
                if final != "corriendo":
                    raise RuntimeError("Estado de motor desconocido")
                if estado != anterior:
                    try:
                        _guardar(ruta / _ESTADO, estado)
                    except OSError:
                        pass  # la telemetría no puede impedir cortar el motor
                    anterior = estado
    except Exception as error:
        estado = {"state": "fallido", "message": str(error) or type(error).__name__, "progress": None,
                  "code": None, "output": ""}
    finally:
        # Si el constructor falló sin acreditar limpieza, no certificar ni retirar el ticket.
        if motor is not None and not seguro.is_set():
            while not seguro.is_set():
                try:
                    motor.cancelar()
                    if motor.esperar(cola.PAUSA) in cola._TERMINALES:
                        seguro.set()
                except Exception:
                    pass
                if not seguro.is_set():
                    seguro.wait(cola.PAUSA)
        try:
            _guardar(ruta / _ESTADO, estado)
        finally:
            if seguro.is_set():
                cola.confirmar_custodia(ruta)
    return 0 if seguro.is_set() else 1


def _comando(ruta):
    if getattr(sys, "frozen", False):
        app = Path(sys.executable).with_name("OmniCAD.exe" if sys.platform == "win32" else "OmniCAD")
        return [str(app), "--custodia-nativa", str(ruta)]
    return [sys.executable, "-m", "omnicad.sdk_custodia_nativa", str(ruta)]


class EjecucionCustodiada:
    """Proxy: el motor y los handles del SO pertenecen al custodio, no a la sesión."""
    def __init__(self, ruta, argv, carpeta, entorno, limites, *, salida=None, confirmar_aislamiento=False,
                 es_python=False, plugin=None):
        self.ruta, self.carpeta = Path(ruta).absolute(), Path(carpeta).absolute()
        self.salida, self.limites = Path(salida) if salida is not None else None, dict(limites)
        self.estado, self.mensaje, self.progreso, self.codigo, self.salida_motor = "corriendo", "", None, None, ""
        self._candado = threading.Lock()
        _guardar(self.ruta / _ORDEN, {"argv": list(argv), "trabajo": str(self.carpeta), "entorno": entorno,
                                     "limites": limites, "salida": str(salida) if salida is not None else None,
                                     "confirmar_aislamiento": bool(confirmar_aislamiento),
                                     "es_python": bool(es_python), "plugin": plugin})
        opciones = ({"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt"
                    else {"start_new_session": True})
        self._proceso = subprocess.Popen(_comando(self.ruta), cwd=Path(__file__).resolve().parents[1],
                                         stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                         close_fds=True, **opciones)
        try:
            # El llamador conserva el cerrojo de instalación hasta el arranque real.
            # Si no responde, cerrar la tubería y esperar: no puede arrancar más tarde.
            fin = time.monotonic() + 30
            while self._proceso.poll() is None and not self._leer_estado():
                if time.monotonic() >= fin:
                    self.cancelar()
                    self._proceso.wait()
                    raise OSError("No respondió el custodio del motor")
                self._dormir()
            self._hilo = threading.Thread(target=self._seguir, daemon=True, name=f"custodia-{self.carpeta.name}")
            self._hilo.start()
        except BaseException:
            self.cancelar()
            self._proceso.wait()
            raise

    def _leer_estado(self, final=False):
        try:
            datos = _leer(self.ruta / _ESTADO)
            estado = datos["state"]
            if estado != "corriendo" and estado not in cola._TERMINALES:
                return False
            if final != (estado in cola._TERMINALES):
                return False
            self.mensaje, self.progreso = datos["message"], datos["progress"]
            self.codigo, self.salida_motor = datos["code"], datos["output"]
            self.estado = estado
            return True
        except (OSError, ValueError, TypeError, KeyError):
            return False

    def _dormir(self):
        """Una `PAUSA` entre lecturas del estado, que se corta apenas el custodio termina (un motor corto no espera)."""
        try:
            self._proceso.wait(cola.PAUSA)
        except subprocess.TimeoutExpired:
            pass

    def _seguir(self):
        try:
            while self._proceso.poll() is None:
                self._leer_estado()
                self._dormir()
        finally:
            self.cancelar()
            self._proceso.wait()
            if not self._leer_estado(final=True):
                self.mensaje, self.estado = "No se pudo confirmar el fin del custodio", "fallido"
            if cola.retenido(self.ruta):
                self.mensaje = "No se confirmó la terminación del motor; cupo retenido"
                self.estado = "fallido"

    def cancelar(self):
        with self._candado:
            if not self._proceso.stdin.closed:
                self._proceso.stdin.close()

    def esperar(self, timeout=None):
        self._hilo.join(timeout)
        return self.estado


if __name__ == "__main__":
    sys.exit(principal(sys.argv[1:]))
