"""P-268 etapa 2: corre una tarea de un plugin nativo `.omplugin` fuera de OmniCAD, dentro de un objeto de trabajo
(Job Object) de Windows. Guía y límites reales de aislamiento: docs/plugins/README.md › «Plugins nativos».

Dónde se aplica cada control:
- Solo motores declarados y autorizados (`sdk_gestor_nativo.concedido`) con sus archivos intactos (`extraccion`).
- Sin shell: la línea de comandos sale de la plantilla del manifiesto, con argumentos tipados y validados acá.
- Entorno mínimo (`SystemRoot`, `PATH` = carpeta del motor, `TEMP`/`TMP` = carpeta del trabajo); sin secretos.
- El Job (el sistema operativo) impone: memoria, tiempo de CPU, cantidad de procesos, prioridad baja, sin escaparse
  del trabajo (sin «breakaway») y que todo muera si OmniCAD se cierra o se cae (KILL_ON_JOB_CLOSE).
- Este módulo impone: tiempo real y disco (vigila la carpeta del trabajo), salida acotada y cancelación.
- No corta la red ni impide leer archivos del usuario: el motor corre con los permisos de la persona.
Si falta un control exigido, el motor no arranca: el proceso se crea suspendido y se mata sin haber corrido.
"""
import functools
import json
import math
import os
import re
import secrets
import shutil
import subprocess
import threading
import time
from pathlib import Path

from . import carpeta_datos
from . import sdk_gestor_nativo as gestor
from . import sdk_paquetes_nativos as paquetes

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
    for raiz, _, archivos in os.walk(carpeta):
        for nombre in archivos:
            try:
                total += os.stat(os.path.join(raiz, nombre)).st_size
            except OSError:
                pass
    return total


class Ejecucion:
    """Un proceso (y sus hijos) dentro de un Job con límites. `estado`: corriendo, terminado, fallido, cancelado,
    tiempo, cpu, memoria o disco. Al terminar mal borra la carpeta del trabajo; si terminó bien la deja para quien
    lea el resultado, que llama a `descartar()` cuando lo tomó.

    limites: seconds (tiempo real), cpu_seconds, memory_mb y disk_mb (lo que el motor suma a la carpeta del trabajo).
    """

    def __init__(self, argv, carpeta, entorno, limites, *, salida=None):
        ctypes, wintypes, k32, ntdll, Extendida, Puerto, Cuentas = _winapi()
        self._ctypes, self._wintypes, self._k32, self._Cuentas = ctypes, wintypes, k32, Cuentas
        self.carpeta, self.salida, self.limites = Path(carpeta), salida and Path(salida), dict(limites)
        self.estado, self.codigo, self.progreso, self.mensaje = "corriendo", None, None, ""
        self._salida_motor = bytearray()
        self._cancelar = threading.Event()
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
            # subprocess hereda solo los 3 handles estándar (lista explícita: close_fds=True); sin shell.
            self._proceso = subprocess.Popen(
                argv, cwd=self.carpeta, env=entorno, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, creationflags=_SUSPENDIDO | _SIN_VENTANA, close_fds=True)
            try:
                _exigir_windows(k32.AssignProcessToJobObject(self._job, int(self._proceso._handle)),
                                "meter el motor en el objeto de trabajo")
                _exigir_windows(ntdll.NtResumeProcess(int(self._proceso._handle)) == 0, "arrancar el motor")
            except BaseException:
                self._proceso.kill()                                   # nunca corrió: estaba suspendido
                self._proceso.wait()
                self._proceso.stdout.close()
                raise
        except BaseException:
            self._cerrar_handles()
            raise
        self._inicio = time.monotonic()
        self._lector = threading.Thread(target=self._leer, daemon=True, name="motor-salida")
        self._vigia = threading.Thread(target=self._vigilar, daemon=True, name="motor-vigia")
        self._lector.start()
        self._vigia.start()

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

    def _mensaje(self, espera_ms):
        w = self._wintypes
        mensaje, clave, dato = w.DWORD(), self._ctypes.c_size_t(), self._ctypes.c_void_p()
        if self._k32.GetQueuedCompletionStatus(self._puerto, self._ctypes.byref(mensaje), self._ctypes.byref(clave),
                                               self._ctypes.byref(dato), espera_ms):
            return mensaje.value
        return None

    def _activos(self):
        cuentas = self._Cuentas()
        if not self._k32.QueryInformationJobObject(self._job, _CLASE_CUENTAS, self._ctypes.byref(cuentas),
                                                   self._ctypes.sizeof(cuentas), None):
            return 0
        return cuentas.ActiveProcesses

    def _cortar(self, motivo):
        self._motivo = self._motivo or motivo
        self._k32.TerminateJobObject(self._job, 1)

    def _vigilar(self):
        self._motivo = None
        disco = int(self.limites["disk_mb"]) * 2**20 + tamano_carpeta(self.carpeta)   # la entrada no cuenta
        proximo_disco = 0.0
        try:
            while True:
                mensaje = self._mensaje(50)
                if mensaje in (_MSG_MEMORIA_TRABAJO, _MSG_MEMORIA_PROCESO):
                    self._cortar("memoria")
                elif mensaje == _MSG_FIN_TIEMPO:               # el sistema ya lo terminó
                    self._motivo = self._motivo or "cpu"
                ahora = time.monotonic()
                if self._cancelar.is_set():
                    self._cortar("cancelado")
                if ahora - self._inicio > self.limites["seconds"]:
                    self._cortar("tiempo")
                if ahora >= proximo_disco:
                    proximo_disco = ahora + 0.25
                    if tamano_carpeta(self.carpeta) > disco:
                        self._cortar("disco")
                if self._proceso.poll() is not None:
                    self._k32.TerminateJobObject(self._job, 1)   # el motor terminó: no quedan nietos sueltos
                    if self._activos() == 0:
                        break
            self._lector.join(5)
            self.codigo = self._proceso.returncode
            estado = self._motivo or ("terminado" if self.codigo == 0 else "fallido")
            if estado == "terminado" and self.salida is not None and not self.salida.is_file():
                estado, self.mensaje = "fallido", "El motor terminó sin dejar el resultado"
            self.mensaje = self.mensaje or _MENSAJES.get(estado, "")
        except BaseException as error:                        # nunca dejar el trabajo «corriendo» para siempre
            self._k32.TerminateJobObject(self._job, 1)
            estado, self.mensaje = "fallido", f"Error al vigilar el motor: {error}"
        finally:
            self._cerrar_handles()
        if estado != "terminado":
            shutil.rmtree(self.carpeta, ignore_errors=True)   # sin resultados parciales ni temporales
        self.estado = estado

    def _cerrar_handles(self):
        for nombre in ("_puerto", "_job"):
            handle = getattr(self, nombre, None)
            if handle:
                self._k32.CloseHandle(handle)                 # cerrar el Job mata lo que quede (KILL_ON_JOB_CLOSE)
                setattr(self, nombre, None)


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
    limite = time.time() - 2 * paquetes.LIMITES_MAXIMOS["seconds"]
    for hijo in base.iterdir():
        if hijo.is_dir() and hijo.stat().st_mtime < limite:
            shutil.rmtree(hijo, ignore_errors=True)


def _corta(ruta):
    """CreateProcess no acepta el prefijo `\\\\?\\` en la carpeta de trabajo: se saca, y una ruta larga se rechaza."""
    texto = str(ruta)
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


def iniciar_tarea(nombre, tarea_id, valores=None, entrada=None):
    """Corre la tarea `tarea_id` del plugin nativo `nombre` con `valores` ({arg: valor}) y, si la tarea pide
    entrada, una copia del archivo `entrada` (o lo que escriba `entrada(ruta)`, p. ej.
    `sdk_tareas_nativas.escribir_entrada`). Devuelve la `Ejecucion` (no espera). Deniega por defecto."""
    if not gestor.disponible():
        raise ValueError(gestor.NO_DISPONIBLE)
    registro = gestor.instalados().get(nombre)
    if registro is None:
        raise ValueError(f"El plugin nativo {nombre} no está instalado")
    if not gestor.concedido(nombre):
        raise PermissionError(f"El plugin {nombre} no está autorizado: autorizalo en Archivo › Plugins")
    manifiesto = registro["manifest"]
    tarea = manifiesto.get("tasks", {}).get(tarea_id)
    if tarea is None:
        raise ValueError(f"El plugin {nombre} no tiene la tarea «{tarea_id}»; tiene: "
                         f"{', '.join(manifiesto.get('tasks', {})) or 'ninguna'}")
    valores = dict(valores or {})
    declarados = tarea.get("args", {})
    if extra := set(valores) - set(declarados):
        raise ValueError(f"Argumentos desconocidos: {', '.join(sorted(extra))}")
    textos = {k: valor_argumento(k, d, valores.get(k, d["default"])) for k, d in declarados.items()}
    if bool(tarea["input"]) != (entrada is not None):
        raise ValueError(f"La tarea «{tarea_id}» {'pide' if tarea['input'] else 'no lleva'} un archivo de entrada")
    paquete = Path(_corta(gestor.extraccion(nombre)))       # comprueba que sus archivos no cambiaron
    motor = paquete.joinpath(*manifiesto["engines"][tarea["engine"]].split("/"))
    limites = paquetes.limites_efectivos(tarea)
    trabajo = carpeta_trabajos() / secrets.token_hex(6)
    trabajo.mkdir(parents=True)
    try:
        if entrada is not None:
            destino = trabajo / f"entrada.{tarea['input']}"
            if callable(entrada):
                entrada(destino)
            else:
                shutil.copyfile(entrada, destino)
            textos["entrada"] = str(destino)
        salida = trabajo / f"salida.{tarea['output']}" if tarea["output"] else None
        if salida is not None:
            textos["salida"] = str(salida)
        (trabajo / "config.json").write_text(json.dumps(gestor.config(nombre)), encoding="utf-8")
        # Marca de qué corre acá, antes de lanzar: si OmniCAD se cae, la carpeta que `limpiar` encuentra lo dice. El
        # estado vivo está en `sdk_tareas_nativas` (el motor muere con el proceso que lo lanzó: ningún otro lo sigue).
        (trabajo / "estado.json").write_text(json.dumps({"plugin": nombre, "task": tarea_id, "state": "corriendo"}),
                                             encoding="utf-8")
        argv = [_corta(motor)] + [re.sub(r"^\{([a-z][a-z0-9_]*)\}$", lambda m: textos[m[1]], t)
                                  for t in tarea["command"]]
        entorno = {"SystemRoot": os.environ.get("SystemRoot", r"C:\Windows"), "PATH": _corta(motor.parent),
                   "TEMP": str(trabajo), "TMP": str(trabajo)}
        limites_job = {**limites, "cpu_seconds": limites["seconds"] * (os.cpu_count() or 1)}
        return Ejecucion(argv, trabajo, entorno, limites_job, salida=salida)
    except BaseException:
        shutil.rmtree(trabajo, ignore_errors=True)
        raise
