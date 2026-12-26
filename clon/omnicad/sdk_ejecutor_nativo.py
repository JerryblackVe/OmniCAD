"""P-268 etapa 2 y P-272: corre una tarea de un plugin nativo `.omplugin` fuera de OmniCAD, dentro de un objeto de
trabajo (Job Object) en Windows o de un grupo de control (cgroup v2, vía systemd) en Linux. Guía y límites reales de
aislamiento: docs/plugins/README.md › «Plugins nativos».

Dónde se aplica cada control:
- Solo motores declarados y autorizados (`sdk_gestor_nativo.concedido`) con sus archivos intactos (`extraccion`).
- Sin shell: la línea de comandos sale de la plantilla del manifiesto, con argumentos tipados y validados acá.
- Entorno mínimo (`PATH` = carpeta del motor, temporales = carpeta del trabajo; en Windows también `SystemRoot`);
  sin secretos.
- El sistema operativo impone: memoria, cantidad de procesos, prioridad baja, que los hijos no se escapen y que todo
  muera si OmniCAD se cierra o se cae. Windows: el Job (KILL_ON_JOB_CLOSE, sin «breakaway»), también el tiempo de
  CPU. Linux: el cgroup (`memory.max` sin intercambio, `pids.max`, `cgroup.kill`); el CPU se lee de `cpu.stat`.
- Este módulo impone: tiempo real y disco (vigila la carpeta del trabajo), salida acotada y cancelación.
- P-271 y P-290: la entrada de producción exige aislamiento de archivos/red además de los límites. En Linux, sin
  reserva: si falta un control exigido, el motor no arranca. En Windows corre en un AppContainer de privilegios
  reducidos (LPAC) dentro del Job Object (`sdk_contenedor_windows`); con `confirmar_aislamiento` no hay camino sin él.
  Si esa máquina no puede aplicarlo, `sdk_aislamiento_nativo` lo dice y la tarea corre solo con el Job y el aviso.
"""
import functools
import json
import math
import os
import re
import secrets
import shutil
import stat
import subprocess
import sys
import threading
import time
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

from . import carpeta_datos
from . import sdk_aislamiento_nativo as aislamiento
from . import sdk_cola_nativa as cola
from . import sdk_custodia_nativa as custodia
from . import sdk_firmas_nativas as firmas
from . import sdk_gestor_nativo as gestor
from . import sdk_dependencias_nativas as dependencias
from . import sdk_gpu_nativa as gpu
from . import sdk_historial_nativo as historial
from . import sdk_paquetes_nativos as paquetes
from . import sdk_python_nativo as python
from .sdk_puertos_nativos import comprobar_salida, preparar_archivos, puertos

TOPE_SALIDA = 64 * 1024          # lo que se guarda de la salida del motor (lo último)
MAXIMO_PROCESOS = 32             # el motor y sus hijos, a la vez
_PROGRESO = re.compile(rb"^PROGRESO (\d{1,3})\s*$")
_PREFIJO_LARGO = "\\\\?\\"

# Job Objects (winnt.h)
_CLASE_PUERTO, _CLASE_LIMITES, _CLASE_CUENTAS = 7, 9, 1
_LIMITE_TIEMPO_TRABAJO, _LIMITE_PROCESOS, _LIMITE_PRIORIDAD = 0x4, 0x8, 0x20
_LIMITE_MEMORIA_TRABAJO, _LIMITE_EXCEPCION, _LIMITE_CERRAR = 0x200, 0x400, 0x2000
_MSG_FIN_TIEMPO, _MSG_MEMORIA_PROCESO, _MSG_MEMORIA_TRABAJO = 1, 9, 10
_PRIORIDAD_BAJA = 0x4000
_SUSPENDIDO, _SIN_VENTANA = 0x4, 0x08000000


@functools.cache
def _winapi():
    """kernel32 y estructuras, solo en Windows (el módulo se importa igual en Linux para la API)."""
    import ctypes
    from ctypes import wintypes

    class Basica(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_longlong), ("PerJobUserTimeLimit", ctypes.c_longlong),
                    ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                    ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                    ("SchedulingClass", wintypes.DWORD)]

    class Extendida(ctypes.Structure):
        _fields_ = [("BasicLimitInformation", Basica), ("IoInfo", ctypes.c_ulonglong * 6),
                    ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                    ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]

    class Puerto(ctypes.Structure):
        _fields_ = [("CompletionKey", ctypes.c_void_p), ("CompletionPort", wintypes.HANDLE)]

    class Cuentas(ctypes.Structure):
        _fields_ = [("TotalUserTime", ctypes.c_longlong), ("TotalKernelTime", ctypes.c_longlong),
                    ("ThisPeriodTotalUserTime", ctypes.c_longlong), ("ThisPeriodTotalKernelTime", ctypes.c_longlong),
                    ("TotalPageFaultCount", wintypes.DWORD), ("TotalProcesses", wintypes.DWORD),
                    ("ActiveProcesses", wintypes.DWORD), ("TotalTerminatedProcesses", wintypes.DWORD)]

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateJobObjectW.restype = wintypes.HANDLE
    k32.CreateIoCompletionPort.restype = wintypes.HANDLE
    k32.CreateIoCompletionPort.argtypes = [wintypes.HANDLE, wintypes.HANDLE, ctypes.c_size_t, wintypes.DWORD]
    for nombre in ("SetInformationJobObject", "QueryInformationJobObject"):
        getattr(k32, nombre).argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD] + (
            [ctypes.c_void_p] if nombre.startswith("Query") else [])
    k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    k32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    k32.GetQueuedCompletionStatus.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD),
                                              ctypes.POINTER(ctypes.c_size_t), ctypes.POINTER(ctypes.c_void_p),
                                              wintypes.DWORD]
    ntdll = ctypes.WinDLL("ntdll")
    ntdll.NtResumeProcess.argtypes = [wintypes.HANDLE]
    return ctypes, wintypes, k32, ntdll, Extendida, Puerto, Cuentas


def _exigir_windows(correcto, que):
    if not correcto:
        import ctypes
        raise OSError(f"No se pudo {que} (error {ctypes.get_last_error()}): el motor no se lanza sin sus controles")


def tamano_carpeta(carpeta):
    total = 0
    if hasattr(os, "fwalk"):
        # El motor puede cambiar enlaces mientras se vigila el disco: mantener el descriptor del directorio.
        for _, _, archivos, fd in os.fwalk(carpeta, follow_symlinks=False):
            for nombre in archivos:
                try:
                    total += os.stat(nombre, dir_fd=fd, follow_symlinks=False).st_size
                except OSError:
                    pass
    else:
        for raiz, carpetas, archivos in os.walk(carpeta):
            # `os.walk` entra en las uniones de Windows (B-1087): una a `C:\\` frenaría al vigía.
            carpetas[:] = [c for c in carpetas if not os.path.isjunction(os.path.join(raiz, c))]
            for nombre in archivos:
                try:
                    total += os.stat(os.path.join(raiz, nombre), follow_symlinks=False).st_size
                except OSError:
                    pass
    return total


class _Ejecucion:
    """Un proceso (y sus hijos) encerrado con límites del sistema operativo. `estado`: corriendo, terminado, fallido,
    cancelado, tiempo, cpu, memoria o disco. Al terminar mal borra la carpeta del trabajo; si terminó bien la deja
    para quien lea el resultado, que llama a `descartar()` cuando lo tomó.

    limites: seconds (tiempo real), cpu_seconds, memory_mb y disk_mb (lo que el motor suma a la carpeta del trabajo).
    Cada plataforma pone `_lanzar`, `_aviso`, `_matar`, `_quedan` y `_cerrar_handles`; la vigilancia es una sola.
    """

    def __init__(self, argv, carpeta, entorno, limites, *, salida=None, sin_motor=None, confirmar_aislamiento=False,
                 es_python=False, plugin=None):
        self.carpeta, self.salida, self.limites = Path(carpeta), salida and Path(salida), dict(limites)
        self.estado, self.codigo, self.progreso, self.mensaje = "corriendo", None, None, ""
        self._salida_motor = bytearray()
        self._cancelar = threading.Event()
        self._motivo = None
        self._confirmar_aislamiento = confirmar_aislamiento
        self._es_python = es_python      # lo dice el manifiesto (`python_engines`), no el nombre del ejecutable
        self._plugin = plugin            # B-1306: su perfil AppContainer es solo suyo (ver `sdk_contenedor_windows`)
        self._proceso, self._fin_confirmado = None, False
        try:
            self._tope_disco = int(self.limites["disk_mb"]) * 2**20 + tamano_carpeta(self.carpeta)
            self._lanzar(argv, entorno)
        except BaseException:
            if sin_motor is not None and (self._proceso is None or self._fin_confirmado):
                sin_motor()
            raise
        self._lector = None
        try:
            self._inicio = time.monotonic()
            self._lector = threading.Thread(target=self._leer, daemon=True, name="motor-salida")
            self._vigia = threading.Thread(target=self._vigilar, daemon=True, name="motor-vigia")
            self._lector.start()
            self._vigia.start()
        except BaseException:
            self._confirmar_fin()
            self._cerrar_handles()
            if self._lector is not None and self._lector.is_alive():
                self._lector.join(5)
            elif not self._proceso.stdout.closed:
                self._proceso.stdout.close()
            if sin_motor is not None:
                sin_motor()
            raise

    # --- público ---
    def cancelar(self):
        self._cancelar.set()

    def esperar(self, timeout=None):
        """Espera el final (o `timeout` segundos) y devuelve el estado."""
        self._vigia.join(timeout)
        return self.estado

    @property
    def salida_motor(self):
        return bytes(self._salida_motor).decode("utf-8", "replace")

    def descartar(self):
        """Borra la carpeta del trabajo (resultado incluido). Solo con el trabajo terminado."""
        if self.estado == "corriendo":
            raise RuntimeError("El trabajo sigue corriendo")
        shutil.rmtree(self.carpeta, ignore_errors=True)

    # --- hilos ---
    def _leer(self):
        """Lee toda la salida (si no, el motor se traba con la tubería llena) y guarda solo lo último."""
        for linea in iter(lambda: self._proceso.stdout.readline(TOPE_SALIDA), b""):   # sin líneas infinitas
            if marca := _PROGRESO.match(linea):
                self.progreso = min(int(marca[1]), 100) / 100
                continue
            self._salida_motor += linea
            if len(self._salida_motor) > TOPE_SALIDA:
                del self._salida_motor[:-TOPE_SALIDA]
        self._proceso.stdout.close()

    def _cortar(self, motivo):
        self._motivo = self._motivo or motivo
        self._matar()

    def _confirmar_fin(self):
        """Conservar el cupo si el SO todavía no confirma la salida de todos los procesos."""
        while True:
            try:
                self._matar()
                if self._proceso.poll() is not None and not self._quedan():
                    return
            except OSError:
                pass
            time.sleep(0.05)

    def _vigilar(self):
        proximo_disco = 0.0
        try:
            while True:
                termino = self._proceso.poll() is not None
                if motivo := self._aviso(50):   # memoria o CPU: lo que vio el sistema
                    self._cortar(motivo)
                ahora = time.monotonic()
                if self._cancelar.is_set():
                    self._cortar("cancelado")
                if ahora - self._inicio > self.limites["seconds"]:
                    self._cortar("tiempo")
                if termino or ahora >= proximo_disco:
                    proximo_disco = ahora + 0.25
                    if tamano_carpeta(self.carpeta) > self._tope_disco:
                        self._cortar("disco")
                if termino:
                    self._matar()                              # el motor terminó: no quedan nietos sueltos
                    if not self._quedan():
                        break
            self._lector.join(5)
            self.codigo = self._proceso.returncode
            estado = self._motivo or ("terminado" if self.codigo == 0 else "fallido")
            if estado == "terminado" and self.salida is not None:
                try:
                    info = self.salida.lstat()
                    segura = (stat.S_ISREG(info.st_mode) and info.st_nlink == 1
                              and not getattr(info, "st_file_attributes", 0) & 0x400)
                    if not segura:
                        estado, self.mensaje = "fallido", "El motor no dejó un resultado seguro"
                except FileNotFoundError:
                    estado, self.mensaje = "fallido", "El motor terminó sin dejar el resultado"
                except OSError:
                    estado, self.mensaje = "fallido", "El motor no dejó un resultado seguro"
            self.mensaje = self.mensaje or _MENSAJES.get(estado, "")
        except BaseException as error:
            self._confirmar_fin()
            estado, self.mensaje = "fallido", f"Error al vigilar el motor: {error}"
        finally:
            self._cerrar_handles()
        if estado != "terminado":
            shutil.rmtree(self.carpeta, ignore_errors=True)   # sin resultados parciales ni temporales
        self.estado = estado


class _EjecucionWindows(_Ejecucion):
    """Dentro de un objeto de trabajo (Job Object): el proceso se crea suspendido, se mete en el Job y recién ahí
    arranca. Con `confirmar_aislamiento` nace además en el AppContainer LPAC, con su token ya comprobado."""

    def _lanzar(self, argv, entorno):
        ctypes, wintypes, k32, ntdll, Extendida, Puerto, Cuentas = _winapi()
        self._ctypes, self._wintypes, self._k32, self._Cuentas = ctypes, wintypes, k32, Cuentas
        self._job = self._puerto = None
        try:
            self._job = k32.CreateJobObjectW(None, None)        # sin seguridad heredable: no pasa a los hijos
            _exigir_windows(self._job, "crear el objeto de trabajo")
            self._puerto = k32.CreateIoCompletionPort(wintypes.HANDLE(-1), None, 0, 1)
            _exigir_windows(self._puerto, "crear el puerto de avisos")
            puerto = Puerto(None, self._puerto)
            _exigir_windows(k32.SetInformationJobObject(self._job, _CLASE_PUERTO, ctypes.byref(puerto),
                                                        ctypes.sizeof(puerto)), "asociar el puerto de avisos")
            info = Extendida()
            basica = info.BasicLimitInformation
            basica.LimitFlags = (_LIMITE_CERRAR | _LIMITE_MEMORIA_TRABAJO | _LIMITE_TIEMPO_TRABAJO | _LIMITE_PROCESOS
                                 | _LIMITE_PRIORIDAD | _LIMITE_EXCEPCION)          # sin BREAKAWAY_OK
            basica.PerJobUserTimeLimit = int(self.limites["cpu_seconds"]) * 10**7   # en unidades de 100 ns
            basica.ActiveProcessLimit = MAXIMO_PROCESOS
            basica.PriorityClass = _PRIORIDAD_BAJA                    # la ventana de OmniCAD sigue fluida
            info.JobMemoryLimit = int(self.limites["memory_mb"]) * 2**20
            _exigir_windows(k32.SetInformationJobObject(self._job, _CLASE_LIMITES, ctypes.byref(info),
                                                        ctypes.sizeof(info)), "poner los límites del trabajo")
            if self._confirmar_aislamiento:
                from . import sdk_contenedor_windows as contenedor

                capacidades = (contenedor.CAPACIDAD_PYTHON,) if self._es_python else ()
                self._proceso = contenedor.lanzar(argv, self.carpeta, entorno, capacidades,
                                                 plugin=contenedor.de_motor(self._plugin))
            else:
                # subprocess hereda solo los 3 handles estándar (lista explícita: close_fds=True); sin shell.
                self._proceso = subprocess.Popen(
                    argv, cwd=self.carpeta, env=entorno, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT, creationflags=_SUSPENDIDO | _SIN_VENTANA, close_fds=True)
            asignado = False
            try:
                _exigir_windows(k32.AssignProcessToJobObject(self._job, int(self._proceso._handle)),
                                "meter el motor en el objeto de trabajo")
                asignado = True
                _exigir_windows(ntdll.NtResumeProcess(int(self._proceso._handle)) == 0, "arrancar el motor")
            except BaseException:
                if asignado:
                    self._confirmar_fin()
                else:
                    self._proceso.kill()  # suspendido, sin hijos
                    self._proceso.wait()
                self._fin_confirmado = True
                self._proceso.stdout.close()
                raise
        except BaseException:
            self._cerrar_handles()
            raise

    def _aviso(self, espera_ms):
        w = self._wintypes
        mensaje, clave, dato = w.DWORD(), self._ctypes.c_size_t(), self._ctypes.c_void_p()
        if self._k32.GetQueuedCompletionStatus(self._puerto, self._ctypes.byref(mensaje), self._ctypes.byref(clave),
                                               self._ctypes.byref(dato), espera_ms):
            if mensaje.value in (_MSG_MEMORIA_TRABAJO, _MSG_MEMORIA_PROCESO):
                return "memoria"
            if mensaje.value == _MSG_FIN_TIEMPO:                # el sistema ya lo terminó
                return "cpu"
        return None

    def _matar(self):
        if self._job:
            self._k32.TerminateJobObject(self._job, 1)

    def _quedan(self):
        cuentas = self._Cuentas()
        if not self._k32.QueryInformationJobObject(self._job, _CLASE_CUENTAS, self._ctypes.byref(cuentas),
                                                   self._ctypes.sizeof(cuentas), None):
            raise OSError("No se pudo comprobar si quedan procesos del motor")
        return cuentas.ActiveProcesses > 0

    def _cerrar_handles(self):
        for nombre in ("_puerto", "_job"):
            handle = getattr(self, nombre, None)
            if handle:
                self._k32.CloseHandle(handle)                 # cerrar el Job mata lo que quede (KILL_ON_JOB_CLOSE)
                setattr(self, nombre, None)
        if hasattr(self._proceso, "cerrar"):
            self._proceso.cerrar()                            # el proceso del AppContainer no es un Popen


# Primer proceso del grupo de control (cgroup) en Linux, ya adentro del «scope» de systemd: avisa «listo», espera
# que OmniCAD compruebe los topes (le manda la ruta del cgroup) y recién ahí se convierte en el motor. Deja un
# vigía que lee la tubería de OmniCAD: si OmniCAD se cierra o se cae, la tubería da fin de archivo y el vigía mata
# todo el cgroup (motor, nietos y él mismo), como KILL_ON_JOB_CLOSE en Windows.
_CENTINELA = (
    'echo listo; read -r cg || exit 125; '
    'unset DBUS_SESSION_BUS_ADDRESS XDG_RUNTIME_DIR; exec 3<&0; '
    '(while read -r _ <&3; do :; done; echo 1 > "/sys/fs/cgroup$cg/cgroup.kill") </dev/null >/dev/null 2>&1 & '
    'exec "$@" 3<&- </dev/null')
_ESPERA_SCOPE = 10                  # segundos para que systemd cree el scope


def controles_cgroup(carpeta, memoria):
    """Lo que falta en el cgroup `carpeta` para correr el motor con `memoria` bytes como tope (lista vacía: está todo).
    systemd acepta `MemoryMax`/`TasksMax` aunque el controlador no esté delegado y entonces no limitan nada: por eso
    se leen los archivos del cgroup en vez de creerle."""
    def leer(nombre):
        try:
            return (Path(carpeta) / nombre).read_text(encoding="ascii").strip()
        except OSError:
            return None
    faltan = []
    if leer("memory.max") != str(memoria):
        faltan.append("el tope de memoria")
    if leer("pids.max") != str(MAXIMO_PROCESOS):
        faltan.append("el tope de procesos")
    if (Path(carpeta) / "memory.swap.max").exists() and leer("memory.swap.max") != "0":
        faltan.append("el tope de memoria de intercambio")
    if not os.access(Path(carpeta) / "cgroup.kill", os.W_OK):
        faltan.append("la orden de matar el grupo (núcleo 5.14 o más nuevo)")
    if leer("cpu.stat") is None:
        faltan.append("la cuenta de CPU")
    try:
        if not custodia.cgroup_poblado(carpeta):
            raise OSError("Grupo vacío antes de lanzar")
    except OSError:
        faltan.append("la cuenta de procesos del grupo")
    return faltan


def _campo(texto, clave):
    """Valor numérico de `clave` en un archivo «clave valor» del cgroup (memory.events, cpu.stat)."""
    for linea in (texto or "").splitlines():
        nombre, _, valor = linea.partition(" ")
        if nombre == clave:
            return int(valor)
    return 0


class ControlesNoDisponibles(OSError):
    """No se pudo preparar el aislamiento obligatorio del motor."""

    def __init__(self, detalle):
        super().__init__(f"{detalle}: el motor no se lanza sin sus controles")


class _EjecucionLinux(_Ejecucion):
    """Dentro de un grupo de control (cgroup v2) propio, creado por `systemd-run --user --scope`: memoria total sin
    intercambio, cantidad de procesos y la orden de matar el grupo entero los pone el núcleo; el tiempo de CPU se lee
    de `cpu.stat`. Si systemd no puede crear el grupo o no aplica un tope, el motor no arranca.

    Este mecanismo solo aporta límites. iniciar_tarea exige también el aislamiento de P-271.
    """

    # Sin esto systemd borra el grupo al saltar el tope y no queda `memory.events` para saber que fue memoria.
    _politica_oom = ("-p", "OOMPolicy=continue")

    def _lanzar(self, argv, entorno):
        try:
            self._lanzar_en_grupo(argv, entorno)
        except ControlesNoDisponibles as exc:
            # B-1125: antes de systemd 253 (Ubuntu 22.04) un scope no conoce la propiedad y no arranca nada; tampoco
            # borra el grupo al saltar el tope, así que se pide sin ella (y ya no se vuelve a probar).
            if "Unknown assignment: OOMPolicy" not in str(exc):
                raise
            _EjecucionLinux._politica_oom = ()
            self._proceso, self._fin_confirmado = None, False     # el primero ya terminó
            self._lanzar_en_grupo(argv, entorno)

    def _lanzar_en_grupo(self, argv, entorno):
        self._cgroup = None
        try:
            systemd_run, nice = (str(aislamiento._ruta_sistema("/usr/bin/" + n))
                                 for n in ("systemd-run", "nice"))
        except OSError as exc:
            raise ControlesNoDisponibles("No se encontró systemd-run o nice de confianza") from exc
        memoria = int(self.limites["memory_mb"]) * 2**20
        sesion = {k: os.environ[k] for k in ("XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS") if k in os.environ}
        unidad = f"omnicad-motor-{secrets.token_hex(16)}.scope"
        self._proceso = subprocess.Popen(
            [nice, "-n", "10", systemd_run, "--user", "--scope", "--quiet", "--collect", "--no-ask-password",
             "--unit", unidad,
             "-p", f"MemoryMax={memoria}", "-p", "MemorySwapMax=0", "-p", f"TasksMax={MAXIMO_PROCESOS}",
             *self._politica_oom, "--", "/bin/sh", "-c", _CENTINELA, "centinela", *argv],
            cwd=self.carpeta, env={**entorno, **sesion}, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, close_fds=True)
        habilitado = False
        try:
            import select
            listo = b""
            if select.select([self._proceso.stdout], [], [], _ESPERA_SCOPE)[0]:
                listo = self._proceso.stdout.readline(4096)
            if listo.strip() != b"listo":
                detalle = listo.decode("utf-8", "replace").strip() or "systemd no respondió"
                raise ControlesNoDisponibles(f"No se pudo crear el grupo de control ({detalle})")
            ruta = next((linea[3:] for linea in Path(f"/proc/{self._proceso.pid}/cgroup").read_text().splitlines()
                         if linea.startswith("0::")), None)
            if ruta is None or Path(ruta).name != unidad or not ruta.startswith("/") or ".." in Path(ruta).parts:
                raise ControlesNoDisponibles("No se confirmó el cgroup v2 propio")
            self._cgroup = Path("/sys/fs/cgroup" + ruta)
            if faltan := controles_cgroup(self._cgroup, memoria):
                raise ControlesNoDisponibles(f"No se pudo poner {', '.join(faltan)}")
            habilitado = True
            self._proceso.stdin.write(ruta.encode() + b"\n")     # recién ahora el centinela pasa a ser el motor
            self._proceso.stdin.flush()
            if self._confirmar_aislamiento:
                # Solo el lanzador de confianza emite esta marca antes de execve.
                # Si el namespace/montaje/seccomp falla, no se devuelve un trabajo vivo.
                marca = b""
                if select.select([self._proceso.stdout], [], [], _ESPERA_SCOPE)[0]:
                    marca = self._proceso.stdout.readline(4096)
                if marca != b"AISLAMIENTO_PREPARADO\n":
                    raise ControlesNoDisponibles(aislamiento.SIN_LINUX)
        except BaseException:
            if habilitado:
                self._confirmar_fin()  # escribir en la tubería pudo habilitar el motor
            else:
                self._matar()
                self._proceso.kill()  # la orden de arrancar no se envió
                self._proceso.wait()
            self._fin_confirmado = True
            self._proceso.stdout.close()
            self._cerrar_handles()
            raise

    def _leer_cgroup(self, nombre):
        try:
            return (self._cgroup / nombre).read_text(encoding="ascii")
        except (OSError, TypeError):
            return None

    def _aviso(self, espera_ms):
        time.sleep(espera_ms / 1000)
        if _campo(self._leer_cgroup("memory.events"), "oom_kill") > 0:
            return "memoria"
        if _campo(self._leer_cgroup("cpu.stat"), "usage_usec") > self.limites["cpu_seconds"] * 10**6:
            return "cpu"
        return None

    def _matar(self):
        if self._cgroup is not None:
            try:
                (self._cgroup / "cgroup.kill").write_text("1", encoding="ascii")
            except OSError:
                pass                                            # el grupo ya no existe: no queda nadie

    def _quedan(self):
        return custodia.cgroup_poblado(self._cgroup)

    def _cerrar_handles(self):
        self._matar()
        if self._proceso.stdin and not self._proceso.stdin.closed:
            self._proceso.stdin.close()                         # el vigía del centinela ve el fin y se va


Ejecucion = _EjecucionLinux if sys.platform.startswith("linux") else _EjecucionWindows


_MENSAJES = {"cancelado": "Cancelado", "tiempo": "Pasó su tope de tiempo", "cpu": "Pasó su tope de CPU",
             "memoria": "Pasó su tope de memoria", "disco": "Pasó su tope de disco",
             "fallido": "El motor terminó con error"}


def carpeta_trabajos():
    return carpeta_datos() / "trabajos"


def limpiar():
    """Al arrancar: borra carpetas de trabajos de un OmniCAD que se cerró. Solo las viejas: ningún trabajo vive más
    que el tope de tiempo, así que no toca los de otro OmniCAD abierto."""
    base = carpeta_trabajos()
    if not base.is_dir():
        return
    try:
        protegidos = cola.protegidos(cola.raiz(base))
    except (OSError, ValueError):
        return  # si no se sabe quién espera, no se borran temporales
    limite = time.time() - 2 * paquetes.LIMITES_MAXIMOS["seconds"]
    for hijo in base.iterdir():
        if (hijo.is_dir() and hijo.stat().st_mtime < limite
                and hijo.name not in protegidos and not (historial.raiz(base) / hijo.name).exists()):
            shutil.rmtree(hijo, ignore_errors=True)


def _corta(ruta):
    """CreateProcess no acepta el prefijo `\\\\?\\` en la carpeta de trabajo: se saca, y una ruta larga se rechaza."""
    texto = str(ruta)
    if os.name != "nt":
        return texto
    texto = texto[len(_PREFIJO_LARGO):] if texto.startswith(_PREFIJO_LARGO) else texto
    if len(texto) >= 260:
        raise ValueError("La ruta del plugin es demasiado larga para Windows: instalá OmniCAD en una carpeta más corta")
    return texto


def valor_argumento(nombre, declarado, valor):
    """Valida un argumento contra su declaración del manifiesto y lo devuelve como texto para el motor."""
    tipo = declarado["type"]
    if tipo == "bool":
        ok = type(valor) is bool
    elif tipo == "choice":
        ok = valor in declarado["options"]
    elif tipo == "int":
        ok = type(valor) is int
    else:
        ok = type(valor) in (int, float) and math.isfinite(valor)
    ok = ok and (tipo in ("bool", "choice") or declarado.get("min", valor) <= valor <= declarado.get("max", valor))
    if not ok:
        rango = f" entre {declarado['min']} y {declarado['max']}" if "min" in declarado and "max" in declarado else ""
        raise ValueError(f"«{nombre}» espera {tipo}{rango}, como {declarado['default']!r}")
    if tipo == "bool":
        return "true" if valor else "false"
    return repr(float(valor)) if tipo == "float" else str(valor)


def iniciar_tarea(nombre, tarea_id, valores=None, entrada=None, *, entradas=None, cancelacion=None, sha_esperado=None,
                  preparado=None, config_esperada=None, exclusivo=False, buscar_cache=None, ident=None):
    """Corre la tarea `tarea_id` del plugin nativo `nombre` con `valores` ({arg: valor}) y, si la tarea pide
    entrada, una copia del archivo `entrada` (o lo que escriba `entrada(ruta)`, p. ej.
    `sdk_tareas_nativas.escribir_entrada`). Devuelve la `Ejecucion` (no espera). Deniega por defecto."""
    if not gestor.disponible():
        raise ValueError(gestor.motivo_no_disponible())
    registro = gestor.instalados().get(nombre)
    if registro is None:
        raise ValueError(f"El plugin nativo {nombre} no está instalado")
    if not gestor.concedido(nombre):
        # Los formatos firmados con firma inválida no pueden correr.
        if registro["manifest"].get("format") in (6, 7):
            firmas.exigir_firma(registro["manifest"])
        raise PermissionError(f"El plugin {nombre} no está autorizado: autorizalo en Archivo › Administrar plugins")
    sha_inicial = registro["sha256"]
    if sha_esperado is not None and sha_inicial != sha_esperado:
        raise ValueError("Cambió la versión instalada")
    manifiesto = registro["manifest"]
    tarea = manifiesto.get("tasks", {}).get(tarea_id)
    if tarea is None:
        raise ValueError(f"El plugin {nombre} no tiene la tarea «{tarea_id}»; tiene: "
                         f"{', '.join(manifiesto.get('tasks', {})) or 'ninguna'}")
    if type(exclusivo) is not bool:
        raise ValueError("Modo de ejecución inválido")
    valores = dict(valores or {})
    declarados = tarea.get("args", {})
    if extra := set(valores) - set(declarados):
        raise ValueError(f"Argumentos desconocidos: {', '.join(sorted(extra))}")
    textos = {k: valor_argumento(k, d, valores.get(k, d["default"])) for k, d in declarados.items()}
    puertos_entrada, _ = puertos(tarea)
    if entradas is not None and entrada is not None:
        raise ValueError("Elegí entrada o entradas, no ambas")
    if entradas is None:
        if "inputs" not in tarea and bool(tarea["input"]) != (entrada is not None):
            raise ValueError(f"La tarea «{tarea_id}» {'pide' if tarea['input'] else 'no lleva'} un archivo de entrada")
        if entrada is not None and len(puertos_entrada) != 1:
            raise ValueError("La tarea no tiene una única entrada")
        entradas = {next(iter(puertos_entrada)): entrada} if entrada is not None else {}
    if "gpu" in tarea:
        # La elección puede tardar: conservar la identidad y volver a comprobarla antes del lanzamiento.
        sha_esperado = registro["sha256"]
        if cancelacion is not None and cancelacion.is_set():
            raise InterruptedError("Tarea cancelada")
    dispositivo, aviso_dispositivo = gpu.elegir_dispositivo(tarea)
    if dispositivo is not None:
        textos[gpu.MARCADOR] = dispositivo
    if cancelacion is not None and cancelacion.is_set():
        raise InterruptedError("Tarea cancelada")
    paquete = Path(_corta(gestor.extraccion(nombre)))       # comprueba que sus archivos no cambiaron
    motor = paquete.joinpath(*manifiesto["engines"][tarea["engine"]].split("/"))
    limites = paquetes.limites_efectivos(tarea)
    trabajo = carpeta_trabajos() / (ident or secrets.token_hex(6))
    trabajo.mkdir(parents=True)
    turno = None
    try:
        argumentos, salidas = preparar_archivos(trabajo, tarea, paquetes.EXTENSIONES, entradas, textos, cancelacion)
        salida = salidas.get("salida") if "inputs" not in tarea else None
        config = gestor.config(nombre)
        if config_esperada is not None and config != config_esperada:
            raise ValueError("Cambió la configuración")
        (trabajo / "config.json").write_text(json.dumps(config), encoding="utf-8")
        # Marca de qué corre acá, antes de lanzar: si OmniCAD se cae, la carpeta que `limpiar` encuentra lo dice. El
        # estado vivo está en `sdk_tareas_nativas` (el motor muere con el proceso que lo lanzó: ningún otro lo sigue).
        (trabajo / "estado.json").write_text(json.dumps({"plugin": nombre, "task": tarea_id, "state": "corriendo"}),
                                             encoding="utf-8")
        # No ejecutar nunca argv original, aunque el usuario haya autorizado el paquete.
        limites_job = {**limites, "cpu_seconds": limites["seconds"] * (os.cpu_count() or 1)}
        job_object = aislamiento.usa_job_object()
        contenedor = aislamiento.usa_appcontainer()
        bibliotecas = dependencias.rutas(paquete, manifiesto, tarea["engine"], "libraries", aislado=not job_object)
        if job_object:
            ruta_path = (_corta(motor.parent) if not bibliotecas else
                         dependencias.path_windows(_corta(motor), [_corta(r) for r in bibliotecas]))
            entorno = {"SystemRoot": os.environ.get("SystemRoot", r"C:\Windows"), "PATH": ruta_path,
                       "TEMP": str(trabajo), "TMP": str(trabajo)}
        else:
            entorno = {"PATH": "/usr/bin:/bin", "HOME": str(trabajo), "TMPDIR": str(trabajo), "LANG": "C.UTF-8"}
        cerrojo = (cola._global(gestor.carpeta(), cancelacion.is_set if cancelacion is not None else None)
                   if sha_esperado is not None else nullcontext())
        with cerrojo:
            if cancelacion is not None and cancelacion.is_set():
                raise InterruptedError("Tarea cancelada")
            if ((gestor.instalados().get(nombre) or {}).get("sha256") != sha_inicial
                    or not gestor.concedido(nombre)):
                raise PermissionError("Cambió la versión o autorización")
            archivo = None
            if preparado is not None:
                efectivos = {k: valores.get(k, d["default"]) for k, d in declarados.items()}
                archivo = preparado(trabajo, tarea, registro["sha256"], efectivos, config)
                if cancelacion is not None and cancelacion.is_set():
                    raise InterruptedError("Tarea cancelada")
        if archivo is not None:
            if dispositivo is not None:
                archivo.dispositivo(dispositivo, aviso_dispositivo)   # antes de que el hilo de la cola toque el registro
            archivo.finalizar("en_cola", cola._EN_COLA, "")
        turno =cola.Turno(cola.raiz(trabajo.parent), trabajo.name, exclusivo,
                           cancelado=cancelacion.is_set if cancelacion is not None else None)

        def arrancar(cancelado):
            cancelado_obj = SimpleNamespace(is_set=cancelado)
            if archivo is not None:
                # Comparar bytes preparados con el inventario persistente sin copiar otra vez.
                historial.verificar(trabajo, archivo.registro, 0, cancelado_obj)
            config_bytes = json.dumps(config).encode("utf-8")
            ruta_config = trabajo / "config.json"
            if (comprobar_salida(trabajo, ruta_config, {"required": True, "label": "Configuración"},
                                 len(config_bytes)) != len(config_bytes) or ruta_config.read_bytes() != config_bytes):
                raise ValueError("Cambió la copia de configuración")

            def revalidar():
                vigente = gestor.instalados().get(nombre) or {}
                if cancelado():
                    raise InterruptedError("Tarea cancelada")
                if (vigente.get("sha256") != registro.get("sha256")
                        or not gestor.concedido(nombre) or not gestor.disponible()):
                    raise PermissionError("Cambió la versión o autorización")
                if gestor.config(nombre) != config or Path(_corta(gestor.extraccion(nombre))) != paquete:
                    raise ValueError("Cambió la configuración o el paquete")

            # P-271: no montar archivos extra ni bytes distintos del inventario instalado.
            with cola._global(gestor.carpeta(), cancelado):
                revalidar()
                aislamiento.verificar_version(paquete, manifiesto["files"], cancelado_obj)
            reutilizada = (buscar_cache(archivo, trabajo, cancelado_obj)
                           if buscar_cache is not None and archivo is not None else None)
            with cola._global(gestor.carpeta(), cancelado):
                revalidar()
                if reutilizada is not None:
                    ejecucion = reutilizada
                else:
                    try:
                        argv = python.comando(paquete, manifiesto, tarea["engine"], argumentos, aislado=not job_object)
                        argv[0] = _corta(motor)
                        if contenedor:
                            aislamiento.preparar_windows(paquete, trabajo, nombre)   # permisos mínimos, a su propio perfil
                        elif not job_object:
                            argv = aislamiento.envolver(paquete, trabajo, argv, confirmar=True,
                                                      **({"bibliotecas": bibliotecas} if bibliotecas else {}))
                        ejecucion = custodia.EjecucionCustodiada(
                            turno.ruta, argv, trabajo, entorno, limites_job, salida=salida,
                            confirmar_aislamiento=contenedor or not job_object,
                            es_python=tarea["engine"] in manifiesto.get("python_engines", {}), plugin=nombre)
                    except ControlesNoDisponibles:
                        aislamiento._estado.cache_clear()
                        raise
                    except OSError as exc:
                        aislamiento._estado.cache_clear()
                        if contenedor:
                            raise ValueError(aislamiento.sin_appcontainer(exc)) from exc
                        if job_object:
                            raise ValueError(f"No se pudo iniciar el motor: {exc}") from exc
                        raise ValueError(aislamiento.SIN_LINUX) from exc
                if archivo is not None:
                    archivo.finalizar("corriendo", "", "")
                if cancelado():
                    raise InterruptedError("Tarea cancelada")
                return ejecucion

        ejecucion = cola.EjecucionEnCola(trabajo, turno, arrancar, cancelacion)
        ejecucion.dispositivo, ejecucion.aviso_dispositivo = dispositivo, aviso_dispositivo
        if cancelacion is not None and cancelacion.is_set():
            ejecucion.cancelar()
        return ejecucion
    except BaseException:
        if turno is None or not cola.retenido(turno.ruta):
            shutil.rmtree(trabajo, ignore_errors=True)
        raise
