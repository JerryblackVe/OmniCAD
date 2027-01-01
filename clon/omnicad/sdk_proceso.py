"""P-516 · Plugins Python (.whl) en un proceso aparte: el lado de OmniCAD.

Cada plugin corre en su propio proceso (`sdk_anfitrion`), dentro de un Job Object en Windows (memoria, CPU, procesos,
prioridad baja, muere con OmniCAD). OmniCAD arma un `Plugin` sombra con las mismas declaraciones, cuyas funciones son
pedidos al hijo, de modo que el registro, la tarjeta, el MCP y la CLI no cambian. Lo vivo de OmniCAD (la sesión, el
documento, el estado de un paso) no cruza: el hijo recibe asas numeradas y cada lectura o cambio pasa por acá, que lo
permite solo si el plugin tiene el permiso aprobado («lee», «cambia», «datos», «archivos») y la clase y el nombre
están en las listas de abajo. Lo que no está en la lista se niega.

P-521 · Confinamiento por el sistema operativo (también en docs/plugins/README.md): en Windows el hijo nace dentro del
AppContainer de privilegios reducidos de los motores nativos (sin red, sin los archivos de la persona) y el Job Object
no deja crear procesos; «red» y «programas» aprobados abren justo eso. Si esta máquina no puede aislar, el plugin corre
como antes y `trabajo.confinamiento` lo dice (nunca se afirma un aislamiento que no se midió). Un hijo que no arranca
dentro del aislamiento NO se reintenta sin él: un plugin hostil se haría arrancar mal a propósito. Sin Qt."""
import atexit
import collections
import errno
import logging
import os
import queue
import re
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time
import weakref
from importlib import import_module
from pathlib import Path

from . import sdk_codec as codec

_LOG = logging.getLogger(__name__)
TOPE_LLAMADA = 30.0          # s para una herramienta, una operación o un evento
TOPE_PEDIDOS = 20000          # B-1307: lo que el plugin le pide a OmniCAD dentro de UNA llamada; más es un plugin que no para
TOPE_ARRANQUES_MINUTO = 10      # B-1326 (N1): arranques de un plugin por minuto; más, y se frena aunque cada uno responda bien
TOPE_ENVIO = 10.0            # B-1307: s que OmniCAD espera para escribirle al hijo; si no lee su entrada se lo detiene
TOPE_ATENDER = 10 * TOPE_LLAMADA   # B-1307: s en total que una llamada puede gastar atendiendo pedidos del hijo
TOPE_COLA = 64               # B-1308: mensajes del hijo sin recoger; más es un plugin que habla solo y se corta
TOPE_COLA_BYTES = 2 * codec.TOPE_MENSAJE   # B-1323: y sus bytes (un mensaje legítimo llega a 64 MiB); sin esto, 64 × 64 MiB = 4 GiB
TOPE_LINEA_ERROR = 65536     # B-1308: bytes por trozo de su salida de errores (sin salto de línea no hay fin de línea)
TOPE_VISTA = 0.25            # s que se espera una vista o un aviso rápido: al vencer vale el último dibujo y el hijo
TOPE_ARRANQUE = 40.0         # sigue (su respuesta se recoge después, B-1266). Arranque: s para importar y declarar
MEMORIA_MB = 2048
CPU_SEGUNDOS = 3600
MAX_PROCESOS = 16
PERMISOS_ASAS = {"lee", "cambia", "datos", "archivos", "eventos"}
_DATOS = (dict, list, tuple, str, int, float, bool, type(None))   # lo que identifica un pedido de dibujo
_PARAMETROS_DE_ARCHIVO = frozenset({"path", "file", "filepath", "file_path", "output", "output_path", "folder",
                                    "directory", "ruta", "url", "paths", "files", "input_path", "source"})
_ENTORNO_SECRETO = ("KEY", "TOKEN", "SECRET", "PASSWORD", "PASSWD", "CREDENTIAL", "AUTH")


class ErrorPlugin(RuntimeError):
    """El plugin aislado no respondió, se cayó o rompió una regla."""


class ManifiestoViejo(ErrorPlugin):
    """El proceso declaró otra cosa que el manifiesto guardado con el que se registró el plugin (P-524)."""


class PermisoDenegado(ErrorPlugin):
    """El plugin pidió algo que su aprobación no cubre."""


# ---------------------------------------------------------------- qué puede mirar y tocar el hijo
# clase de OmniCAD → {atributo: permiso}. Se busca por el nombre de cada clase del MRO, así vale para las subclases.
LECTURAS = {
    "Sesion": {"doc": "lee", "ruta": "lee"},
    "Documento": {"estado_final": "lee", "operaciones": "lee", "parametros": "lee", "nombre": "lee"},
    "EstadoModelo": {"cuerpos": "lee", "bocetos": "lee", "planos": "lee", "ejes": "lee", "puntos": "lee",
                     "componentes": "lee", "operaciones": "lee", "herramientas": "lee", "retoques": "lee"},
    "Operacion": {"id": "lee", "nombre": "lee", "suprimida": "lee", "p": "lee", "TIPO": "lee"},
    "Parametro": {"nombre": "lee", "expresion": "lee", "valor": "lee"},
    "CuerpoExportado": {"nombre": "lee", "color": "lee", "forma": "lee"},
    "Tarjeta": {"comando": "lee", "valores": "lee", "estado_previo": "lee"},      # SDK 1.42: la tarjeta abierta, en un evento
    "Contexto": {"previa_aproximada": "lee"},             # SDK 1.45: la previa barata de `PREVIA_APROXIMADA` (README)
    # B-1254: la `forma` de un cuerpo de malla cruza como asa; los arreglos viajan (copiados) solo si el plugin los lee
    "Malla": {"vertices": "lee", "caras": "lee", "grupos": "lee"},
}
# clase → {método: permiso}
METODOS = {
    "Sesion": {"cuerpo": "lee", "paso": "lee", "nombre_cuerpo": "lee", "cuerpos_de_pasos": "lee", "avisar": "lee"},
    "EstadoModelo": {"nuevo_cuerpo": "cambia"},
    "Contexto": {"evaluar": "lee", "aviso": "lee"},
    "Tarjeta": {"escribir": "cambia"},
    "CuerpoExportado": {"triangulos": "lee"},
    "Parametros": {"evaluar": "lee"},
    "TablaParametros": {"evaluar": "lee", "obtener": "lee", "valores": "lee"},
    "Trazo": {"punto": "cambia", "linea": "cambia", "circulo": "cambia", "arco": "cambia", "restriccion": "cambia",
              "candidato": "lee", "enganchar": "lee"},
}
ITERABLES = {"Parametros": "lee", "TablaParametros": "lee", "Documento": "lee"}      # clases cuya asa se puede recorrer (`for p in doc.parametros`)
_COPIAS = {"Cuerpo": ("id", "nombre", "forma", "op_id", "tipo", "apariencia", "material", "componente"),
           "Plano": ("nombre", "normal", "u", "v", "origen"),
           "Imagen": ("png", "ancho", "alto"),
           "Inferencia": ("tipo", "xy", "objetivo", "restriccion", "guias", "etiqueta", "distancia", "clase", "referencias",
                          "punto", "persistente")}      # lo que `Trazo.candidato` le da al plugin


def _tabla(tabla, objeto):
    for clase in type(objeto).__mro__:
        if clase.__name__ in tabla:
            return tabla[clase.__name__]
    return None


# ---------------------------------------------------------------- el proceso
def _entorno():
    env = {k: v for k, v in os.environ.items() if not any(s in k.upper() for s in _ENTORNO_SECRETO)}
    env.update(PYTHONUNBUFFERED="1", OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1", PYTHONIOENCODING="utf-8")
    env.setdefault("MALLOC_ARENA_MAX", "2")     # B-2569: en Linux cada hilo reserva 64 MB del tope de memoria
    env.pop("PYTHONSTARTUP", None)
    return env


_SIN_CONFINAR = {"backend": "none", "network": "not_enforced", "programs": "not_enforced", "files": "not_enforced"}


def _arranque_contenedor(argv, confinar):
    """(argv, carpeta de trabajo, entorno, rutas a leer) del hijo dentro del AppContainer: ni el entorno ni la carpeta
    de la persona; solo el intérprete, el código de OmniCAD y la rueda del plugin se pueden leer."""
    import sysconfig

    from . import sdk
    frozen = getattr(sys, "frozen", False)
    exe = Path(argv[0] if frozen else getattr(sys, "_base_executable", None) or argv[0])      # el python.exe del venv lanza otro
    codigo = Path(__file__).resolve().parent.parent
    lecturas = [exe.parent, confinar["ruta"]]
    entorno = {"SystemRoot": os.environ.get("SystemRoot", r"C:\Windows"), "PYTHONUNBUFFERED": "1",
               "PYTHONIOENCODING": "utf-8", "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1",
               "PYTHONDONTWRITEBYTECODE": "1"}
    if not frozen:
        paquetes = Path(sysconfig.get_paths()["purelib"])
        lecturas += [Path(sys.prefix), codigo]
        entorno["PYTHONPATH"] = os.pathsep.join((str(paquetes), str(codigo)))
    trabajo = sdk.carpeta_datos() / "plugins_trabajo" / confinar["nombre"]
    trabajo.mkdir(parents=True, exist_ok=True)
    return [str(exe), *argv[1:]], trabajo, entorno, lecturas


_SONDEOS_LINUX = {}        # (intérprete, código) → True si arrancó adentro; si falló, (momento, motivo)
_REPETIR_SONDEO_S = 60     # un fallo suelto (carga, tiempo) no apaga el aislamiento de todos los plugins hasta cerrar la app


class SinAislamiento(OSError):
    """Esta máquina no puede aislar al plugin (el intérprete no arranca adentro): es la única señal que lo deja correr suelto
    junto con un sistema que ya dijo que no aísla. Cualquier otro `OSError` (carpeta, temporal, arranque) es del plugin o del
    disco y NO suelta nada (B-1631)."""


def _envolver(*args):
    """`envolver_python` con su «esta máquina no aísla» como `SinAislamiento`: un `OSError` con solo texto (sin errno) o la falta de
    `unshare` o de las bibliotecas del sistema (otra distribución). Un error del sistema sobre la carpeta (disco, permisos)
    sigue siendo un `OSError` con errno."""
    from . import sdk_aislamiento_nativo as aislamiento
    try:
        return aislamiento.envolver_python(*args)
    except OSError as exc:
        if exc.errno is None or getattr(exc, "filename", None) in ("/usr/bin/unshare", *aislamiento._BIBLIOTECAS):
            raise SinAislamiento(*exc.args) from exc
        raise


_CERROJO_SONDEOS = threading.Lock()   # B-1632: dos arranques a la vez no se pisan; un fallo tardío no borra un True
# B-1750: el sondeo solo suelta al plugin ante una causa CONOCIDA de «esta máquina no aísla»; cualquier otra (memoria, procesos,
# lentitud, un texto que no conocemos) rechaza este arranque y no se guarda: se vuelve a probar en el próximo.
_ERRNO_CARPETA = frozenset((errno.EACCES, errno.ENOENT, errno.ENODEV, errno.ENOEXEC))   # también los da una carpeta o un archivo
_ERRNO_NO_AISLA = frozenset((errno.EPERM, errno.EINVAL, errno.ENOSYS)) | _ERRNO_CARPETA
_TEXTO_NO_AISLA = re.compile(
    r"unshare failed: (Operation not permitted|Invalid argument|No space left on device|Function not implemented)"  # ENOSPC = tope de namespaces
    r"|unshare: (write failed|cannot open) .*: (Operation not permitted|Permission denied)"
    r"|error while loading shared libraries: \S+: cannot open shared object file: No such file or directory"   # con ENOMEM no: suelta nada
    r"|^No disponible: aislamiento Linux \([^,)]*\)$")                  # el lanzador sin errno: no es un fallo del sistema


def _errno_dicho(ultima):
    return int(falta[1]) if (falta := re.search(r"errno (\d+) ", ultima)) else None


def _causa_conocida(ultima):
    """¿La última línea de lo que dijo el sondeo es una causa conocida de que esta máquina no aísla?"""
    if (n := _errno_dicho(ultima)) is not None:
        return n in _ERRNO_NO_AISLA
    return bool(_TEXTO_NO_AISLA.search(ultima))


def _descartar_la_carpeta(n, detalle):
    """B-1750: un errno de carpeta (permiso, falta un archivo) lo da tanto una máquina que no aísla como la carpeta o la rueda de
    ese plugin. Si el kernel sí crea espacios de usuario (`PRUEBA_USERNS`), la culpa es de la carpeta: no se suelta a nadie."""
    from . import sdk_aislamiento_nativo as aislamiento
    if n in _ERRNO_CARPETA and aislamiento._corre(aislamiento.PRUEBA_USERNS):
        raise OSError(errno.EAGAIN, f"el sondeo del aislamiento falló ({str(detalle)[:200]}) pero esta máquina sí crea espacios de "
                      "usuario: se revisa la carpeta del plugin y no se suelta")


def _quitar_restos(raiz):
    """B-2610: hasta 0.5.0 el lanzador armaba su raíz en «.aislamiento» y dos arranques cruzados dejaban ahí carpetas y
    puntos de montaje vacíos que traban el plugin para siempre. Solo se quitan carpetas y archivos de 0 bytes, por
    descriptor y sin seguir enlaces (la carpeta la escribe el plugin); con cualquier otra cosa queda y se rechaza."""
    try:
        for _carpeta, carpetas, archivos, fd in os.fwalk(raiz, topdown=False):
            for nombre in archivos:
                e = os.stat(nombre, dir_fd=fd, follow_symlinks=False)
                if stat.S_ISREG(e.st_mode) and not e.st_size:
                    os.unlink(nombre, dir_fd=fd)
            for nombre in carpetas:
                os.rmdir(nombre, dir_fd=fd)            # un enlace o una carpeta con cosas: falla y no se toca más
        os.rmdir(raiz)
    except (OSError, RecursionError):
        pass


def _arranque_linux(argv, confinar):
    """(comando aislado, carpeta de trabajo) del hijo en los namespaces de Linux, o `OSError` si esta máquina no puede
    aislarlo o el intérprete no arranca allá adentro (se prueba una vez por intérprete: nunca se rompe un plugin que
    antes cargaba)."""
    import sysconfig

    from . import sdk
    frozen = getattr(sys, "frozen", False)
    exe = Path(argv[0] if frozen else getattr(sys, "_base_executable", None) or argv[0]).resolve(strict=True)
    codigo = Path(__file__).resolve().parent
    lecturas = [exe, Path(confinar["ruta"])]
    if frozen:
        lecturas[0] = exe.parent                       # la app instalada trae sus bibliotecas junto al ejecutable
        pythonpath = [str(exe.parent)]
    else:
        paquetes = Path(sysconfig.get_paths()["purelib"])
        lecturas += [Path(sysconfig.get_paths()["stdlib"]), paquetes, codigo]    # `codigo`: solo el paquete omnicad
        pythonpath = [str(paquetes), str(codigo.parent)]
    trabajo = sdk.carpeta_datos() / "plugins_trabajo" / confinar["nombre"]
    trabajo.mkdir(parents=True, exist_ok=True)
    comando = [str(exe), *argv[1:]]
    clave = (str(exe), str(codigo))
    previo = _SONDEOS_LINUX.get(clave)
    if previo is not True and (previo is None or time.monotonic() - previo[0] > _REPETIR_SONDEO_S):
        sondeo = [comando[0], "--sondeo-anfitrion"] if frozen else [comando[0], "-c", "import omnicad.sdk_anfitrion"]   # B-1328
        motivo = None       # B-1585: el motivo llega al registro y a get_plugin_permissions; no se calla
        # B-1631: el resultado vale para TODOS los plugins, así que el sondeo corre en una carpeta propia, nueva y vacía,
        # nunca en la de un plugin: un `omnicad.py` o un `.aislamiento` que deje uno no puede hacerlo fallar y soltar a los demás.
        with tempfile.TemporaryDirectory(prefix=".sondeo-", dir=trabajo.parent, ignore_cleanup_errors=True) as vacia:
            prueba = _envolver(vacia, sondeo, [str(p) for p in lecturas], pythonpath)
            try:
                r = subprocess.run(prueba, capture_output=True, timeout=30, env={**os.environ, "LC_ALL": "C"})   # B-1750: los textos de arriba están en inglés
                if r.returncode:
                    ultima = (r.stderr.decode("utf-8", "replace").strip().splitlines() or ["sin mensaje"])[-1]
                    motivo = f"salió con {r.returncode}: {ultima[:200]}"
                    if not _causa_conocida(ultima):
                        raise OSError(errno.EAGAIN, f"el sondeo del aislamiento falló por una causa que no se conoce ({ultima[:200]}); "
                                      "este plugin no se suelta y se vuelve a probar")      # B-1652/B-1750: ni se guarda ni suelta
                    _descartar_la_carpeta(_errno_dicho(ultima), ultima)
            except subprocess.TimeoutExpired as exc:
                raise OSError(errno.ETIMEDOUT, "el sondeo del aislamiento tardó más de 30 s (la máquina está cargada); "
                              "este plugin no se suelta y se vuelve a probar") from exc          # B-1750
            except OSError as exc:
                if exc.errno not in _ERRNO_NO_AISLA:       # B-1750: memoria, procesos u otra cosa: no suelta
                    raise
                _descartar_la_carpeta(exc.errno, exc)
                motivo = str(exc)[:200]
        with _CERROJO_SONDEOS:
            if _SONDEOS_LINUX.get(clave) is not True:     # otro arranque ya probó que anda: un fallo de este no lo pisa
                _SONDEOS_LINUX[clave] = True if motivo is None else (time.monotonic(), motivo)
            previo = _SONDEOS_LINUX[clave]
    if previo is not True:
        raise SinAislamiento(f"el intérprete no arranca dentro del aislamiento ({previo[1]})")
    # `envolver_python` quita una `.aislamiento` vacía (B-1294). Si sigue ahí es que algo la ocupó (un plugin que quiere
    # que el lanzador falle): se rechaza el arranque, nunca se suelta el aislamiento (B-1631).
    _quitar_restos(trabajo / ".aislamiento")
    envuelto = _envolver(trabajo, comando, [str(p) for p in lecturas], pythonpath)
    try:
        os.lstat(trabajo / ".aislamiento")          # no `lexists`: sin permiso sobre la carpeta diría «no existe» (chmod 0)
    except FileNotFoundError:
        pass
    else:
        raise OSError(errno.EBUSY, "hay algo en «.aislamiento»")
    return envuelto, trabajo


def sueltos_con(permisos):
    """B-1751: en Linux el filtro es todo o nada, así que con red o programas el plugin corre SIN confinar aunque la máquina aísle
    (`_crear_posix`). Devuelve cuáles de `permisos` lo sueltan (vacío en otros sistemas o si queda confinado)."""
    return tuple(p for p in ("red", "programas") if p in permisos) if sys.platform == "linux" else ()


def suelto_por_permisos(nombre, ruta):
    """`sueltos_con` los permisos aprobados de la rueda actual (vacío si no hay aprobación vigente)."""
    from . import sdk_aprobaciones
    try:
        return sueltos_con(sdk_aprobaciones.permisos_vigentes(nombre, ruta))
    except (sdk_aprobaciones.ErrorAprobacion, OSError):
        return ()


def _carpeta_de_trabajo_no_sirve():
    """Por qué un plugin no podría arrancar desde la carpeta de datos (sin permiso, sin disco, sin permisos de archivo), o None."""
    from . import sdk
    base = sdk.carpeta_datos() / "plugins_trabajo"
    try:
        base.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".sondeo-", dir=base, ignore_cleanup_errors=True) as prueba:
            (Path(prueba) / "x").write_bytes(b"x")
            if os.name == "posix":
                os.chmod(prueba, 0o700)
                if stat.S_IMODE(os.stat(prueba).st_mode) != 0o700:
                    return "la carpeta de datos no admite permisos"
    except OSError:
        return "no se puede escribir en la carpeta de datos"
    return None


def estado_de_plugins():
    """B-1630: qué le da esta máquina a un plugin .whl, para la ventana, la CLI y el MCP. `isolated`: el sistema operativo lo
    confina; `reason` (1 renglón) por qué no; `detail` el arreglo, si hay; `blocked`: algo impide arrancarlo AUNQUE el sistema
    sepa aislar (la carpeta de datos), y por eso «aísla» no alcanza para decir que anda."""
    from . import sdk_aislamiento_nativo as aislamiento
    estado = aislamiento.estado_aislamiento()
    detalle = estado.get("detail") or ""
    if estado["reason"] == aislamiento.SIN_PRUEBA:     # B-1652: sin disco o permisos para probar: no se sabe y por ahora no arrancan
        return {"isolated": None, "reason": None, "detail": detalle or None,
                "blocked": "sin disco o permisos para probar"}
    if sys.platform == "win32":
        aisla = estado["backend"] == "appcontainer"
        texto = None if aisla else "AppContainer no se pudo aplicar"
        detalle = "" if aisla else f"{aislamiento.AVISO_WINDOWS}. {detalle}".strip()
    elif sys.platform == "linux":
        aisla = estado["available"]
        texto = None if aisla else (estado["reason"] or aislamiento.SIN_LINUX)
        previos = list(_SONDEOS_LINUX.values())     # el intérprete que arranca los plugins también tiene que andar adentro
        if aisla and previos and True not in previos:
            aisla, texto = False, f"el intérprete no arranca dentro del aislamiento ({previos[0][1]})"
        if texto and texto.startswith("No disponible: "):
            texto, _, resto = texto[len("No disponible: "):].partition(". ")
            detalle = (estado["reason"] if resto else "") or detalle
    else:
        aisla, texto = False, "este sistema no aísla plugins"
    return {"isolated": aisla, "reason": texto, "detail": detalle or None, "blocked": _carpeta_de_trabajo_no_sirve()}


def _argv(ruta, nombre):
    """El último argumento es el PID de OmniCAD: en Windows el python.exe del venv es un lanzador que arranca al real, y el
    padre del plugin sería el lanzador, no OmniCAD (B-1327)."""
    if getattr(sys, "frozen", False):
        # `sys.executable` puede ser omnicad-cli u omnicad-mcp, que no atienden `--anfitrion-plugin`: lo atiende OmniCAD.
        app = Path(sys.executable).with_name("OmniCAD.exe" if sys.platform == "win32" else "OmniCAD")
        return [str(app), "--anfitrion-plugin", str(ruta), nombre, str(os.getpid())], None
    return [sys.executable, "-m", "omnicad.sdk_anfitrion", str(ruta), nombre, str(os.getpid())], str(Path(__file__).resolve().parent.parent)


class _Medido:
    """El flujo del hijo, contando los bytes leídos (B-1323: el tope de la cola es en bytes, no solo en mensajes)."""

    def __init__(self, flujo):
        self.flujo, self.n = flujo, 0

    def read(self, k):
        datos = self.flujo.read(k)
        self.n += len(datos)
        return datos


class _ColaMedida(queue.Queue):
    """Una cola que lleva la cuenta de los bytes que guarda: `put(m, tamano)`; `get` devuelve el mensaje de siempre."""

    def __init__(self):
        super().__init__()
        self.bytes = 0

    def put(self, m, tamano=0, **kw):
        with self.mutex:
            self.bytes += tamano
        super().put((tamano, m), **kw)

    def get(self, *a, **kw):
        tamano, m = super().get(*a, **kw)
        with self.mutex:
            self.bytes -= tamano
        return m


class _Trabajo:
    """Job Object de Windows (cerrar OmniCAD cierra el plugin). En otros sistemas: el grupo de procesos."""

    def __init__(self):
        self.job = None
        self.grupo = None                              # B-1311: grupo de procesos del plugin (Linux y macOS), hasta matarlo
        self.confinamiento = dict(_SIN_CONFINAR)       # lo que el sistema operativo SÍ le impone a este plugin (P-521)
        self.sin_aislamiento = None                    # B-1585: por qué esta máquina no pudo aislarlo (Linux), si no pudo

    def lanzar(self, argv, cwd, env, confinar=None):
        """`confinar`: {"nombre", "ruta", "red", "programas"} de un plugin .whl; sin él, como antes (sin confinar)."""
        self.cerrar()                                  # B-1314: el objeto de trabajo del arranque anterior no queda abierto
        self.confinamiento = dict(_SIN_CONFINAR)
        self.sin_aislamiento = None
        if sys.platform != "win32":
            if self.grupo:                             # B-1324: el plugin terminó solo y se relanza: el nieto del arranque anterior se mata
                with _ignorar():
                    os.killpg(self.grupo, signal.SIGKILL)
                self.grupo = None
            proceso = self._crear_posix(argv, cwd, env, confinar)
            self.grupo = proceso.pid                   # `start_new_session`: el hijo es jefe de su grupo
            return proceso
        from . import sdk_ejecutor_nativo as ej
        ctypes, wintypes, k32, ntdll, Extendida, _Puerto, _Cuentas = ej._winapi()
        self._k32, self._ctypes = k32, ctypes
        self.job = k32.CreateJobObjectW(None, None)
        ej._exigir_windows(self.job, "crear el objeto de trabajo del plugin")
        info = Extendida()
        b = info.BasicLimitInformation
        b.LimitFlags = (ej._LIMITE_CERRAR | ej._LIMITE_MEMORIA_TRABAJO | ej._LIMITE_TIEMPO_TRABAJO
                        | ej._LIMITE_PROCESOS | ej._LIMITE_PRIORIDAD | ej._LIMITE_EXCEPCION)
        b.PerJobUserTimeLimit = CPU_SEGUNDOS * 10**7
        b.ActiveProcessLimit = MAX_PROCESOS
        b.PriorityClass = 0x4000                      # baja: la ventana sigue fluida
        info.JobMemoryLimit = MEMORIA_MB * 2**20
        ej._exigir_windows(k32.SetInformationJobObject(self.job, ej._CLASE_LIMITES, ctypes.byref(info),
                                                       ctypes.sizeof(info)), "poner los límites del plugin")
        proceso = self._crear(argv, cwd, env, confinar, ej)
        try:
            if self.confinamiento["programs"] == "enforced":      # el hijo ya existe (él mismo cuenta como 1): ningún otro
                b.ActiveProcessLimit = 1
                ej._exigir_windows(k32.SetInformationJobObject(self.job, ej._CLASE_LIMITES, ctypes.byref(info),
                                                               ctypes.sizeof(info)), "cerrar los programas del plugin")
            ej._exigir_windows(k32.AssignProcessToJobObject(self.job, int(proceso._handle)),
                               "meter el plugin en su objeto de trabajo")
            ej._exigir_windows(ntdll.NtResumeProcess(int(proceso._handle)) == 0, "arrancar el plugin")
        except BaseException:
            proceso.kill()
            for tuberia in (proceso.stdin, proceso.stdout, proceso.stderr):      # nadie más las va a cerrar
                with _ignorar():
                    tuberia.close()
            raise
        return proceso

    def _crear_posix(self, argv, cwd, env, confinar):
        """Linux: namespaces + chroot + seccomp si la persona no aprobó red ni programas (el filtro es todo o nada) y
        esta máquina puede; si no, como siempre y `confinamiento` lo dice. macOS: sin confinar."""
        def lanzar(comando, carpeta, entorno):
            return subprocess.Popen(comando, cwd=carpeta, env=entorno, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                    stderr=subprocess.PIPE, start_new_session=True, close_fds=True,
                                    preexec_fn=_limites_posix)

        if confinar and sys.platform == "linux" and not (confinar["red"] or confinar["programas"]):
            try:
                comando, trabajo = _arranque_linux(argv, confinar)
                proceso = lanzar(comando, trabajo, {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"})
                self.confinamiento = {"backend": "linux-namespaces", "files": "enforced", "network": "enforced",
                                      "programs": "enforced"}
                return proceso
            except OSError as exc:
                from . import sdk
                if not isinstance(exc, SinAislamiento):
                    # B-1631: solo `SinAislamiento` suelta (`estado_aislamiento` mide otra cosa: los motores nativos). Esto es de
                    # la carpeta, el disco o el arranque: no se suelta a nadie
                    carpeta = sdk.carpeta_datos() / "plugins_trabajo"
                    raise ErrorPlugin(f"«{confinar['nombre']}» no se lanza: {exc}. Revisá los permisos y el espacio de "
                                      f"{carpeta} y vaciá {carpeta / confinar['nombre'] / '.aislamiento'} si existe") from exc
                self.sin_aislamiento = str(exc)         # esta máquina no puede aislar: el plugin carga igual y se dice
                _LOG.warning("Plugin %s: sin aislamiento del sistema (%s)", confinar["nombre"], exc)
        if confinar:
            self.confinamiento = {"backend": "none", "files": "not_enforced",
                                  "network": "allowed" if confinar["red"] else "not_enforced",
                                  "programs": "allowed" if confinar["programas"] else "not_enforced"}
        return lanzar(argv, cwd, env)

    def _crear(self, argv, cwd, env, confinar, ej):
        """El hijo suspendido: dentro del AppContainer si el sistema puede (y si ahí falla, no se lanza); si no puede, un
        proceso normal con el Job."""
        if confinar:
            from . import sdk_aislamiento_nativo as aislamiento
            if aislamiento.usa_appcontainer():
                try:
                    from . import sdk_contenedor_windows as contenedor
                    argv, carpeta, entorno, lecturas = _arranque_contenedor(argv, confinar)
                    contenedor.preparar(lecturas[0], carpeta, *lecturas[1:], plugin=confinar["nombre"])
                    capacidades = (contenedor.CAPACIDAD_PYTHON, *((contenedor.CAPACIDAD_RED,) if confinar["red"] else ()))
                    proceso = contenedor.lanzar(argv, carpeta, entorno, capacidades, tuberias=True, plugin=confinar["nombre"])
                    self.confinamiento = {"backend": "appcontainer", "files": "enforced",
                                          "network": "allowed" if confinar["red"] else "enforced",
                                          "programs": "allowed" if confinar["programas"] else "enforced"}
                    return proceso
                except OSError as exc:
                    # B-1633: la máquina sí aísla, así que esto es de la carpeta del plugin (él puede escribirla: un archivo
                    # donde va `Temp`) o del arranque: no se suelta, se rechaza
                    from . import sdk
                    carpeta = sdk.carpeta_datos() / "plugins_trabajo" / confinar["nombre"]
                    raise ErrorPlugin(f"«{confinar['nombre']}» no se lanza: {exc}. Revisá la carpeta {carpeta}") from exc
            self.confinamiento = {"backend": "job-object", "files": "not_enforced", "network": "not_enforced",
                                  "programs": "allowed" if confinar["programas"] else "not_enforced"}   # el python.exe del venv lanza otro
        return subprocess.Popen(argv, cwd=cwd, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, creationflags=ej._SUSPENDIDO | ej._SIN_VENTANA, close_fds=True)

    def soltar_grupo(self, proceso):
        """B-1346: mata el grupo de ESTE proceso, y una sola vez (el número podría ser de otro más tarde). Se llama al verlo terminar:
        su nieto (lo lanzó con «programas») no espera horas, hasta el relanzamiento, para morir."""
        grupo = self.grupo if self.grupo and self.grupo == proceso.pid else None
        if grupo:
            self.grupo = None
            with _ignorar():
                os.killpg(grupo, signal.SIGKILL)       # B-1311: también al nieto que lanzó con «programas»

    def matar(self, proceso):
        if self.job:
            self._k32.TerminateJobObject(self.job, 1)
        self.soltar_grupo(proceso)
        with _ignorar():
            proceso.kill()

    def cerrar(self):
        if self.job:
            self._k32.CloseHandle(self.job)
            self.job = None


class _ignorar:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return True


def _limites_posix():     # pragma: no cover (Linux/macOS, sin probar en esta PC)
    import resource
    resource.setrlimit(resource.RLIMIT_AS, (MEMORIA_MB * 2**20,) * 2)
    resource.setrlimit(resource.RLIMIT_CPU, (CPU_SEGUNDOS,) * 2)


_VIVOS = weakref.WeakSet()       # todos los anfitriones: al salir (o entre pruebas) se cierran, no quedan procesos sueltos


def cerrar_todos():
    for host in list(_VIVOS):
        with _ignorar():
            host.cerrar()


atexit.register(cerrar_todos)


def esperando():
    """True si algún plugin todavía debe una respuesta que pasó `TOPE_VISTA`; de paso atiende lo que pidió para armarla."""
    return any([host.recoger() for host in list(_VIVOS)])


def olvidar_dibujos():
    """Se cerró la tarjeta: lo que llegue tarde ya no vale para la próxima."""
    for host in list(_VIVOS):
        host.llegada = None
        if host.tardia:
            host.tardia[1] = None


def _salio(proceso):
    """¿Terminó el hijo? B-1326 (N4): en Linux se mira sin recogerlo (`WNOWAIT`): un `poll()` lo recoge y libera su número, que otro
    proceso podía reusar como jefe de su grupo antes de que `killpg` matara el grupo del plugin (el nieto de «programas»); sin
    recoger, el número queda reservado hasta que se relance o se detenga."""
    if proceso.returncode is None and hasattr(os, "waitid") and isinstance(proceso, subprocess.Popen):
        try:
            return os.waitid(os.P_PID, proceso.pid, os.WEXITED | os.WNOHANG | os.WNOWAIT) is not None
        except ChildProcessError:                  # ya lo recogió otro: `poll()` dice lo que quedó
            pass
    return proceso.poll() is not None


class Anfitrion:
    """Un plugin en su proceso: arranca, atiende los pedidos del hijo y le manda los suyos con tiempo tope."""

    tope_arranque = None      # B-2155: el primer arranque, en segundo plano, espera más que `TOPE_ARRANQUE`

    def __init__(self, nombre, ruta, permisos, prefs=None):
        self.nombre, self.ruta, self.permisos = nombre, Path(ruta), frozenset(permisos)
        self._prefs = prefs or (lambda: {})
        self.proceso = None
        self.trabajo = _Trabajo()
        self.cola = _ColaMedida()
        self.cerrojo = threading.RLock()
        self.errores = collections.deque(maxlen=200)       # lo último que el plugin escribió en su salida de errores
        self.denegados = []                                # lo que se le negó (para mostrarlo)
        self.asas, self._por_id, self._n_asa, self._n, self._prof = {}, {}, 0, 0, 0
        self._estables, self._estable_de, self._n_estable = weakref.WeakValueDictionary(), {}, 0   # documentos: asa negativa que dura lo que el documento; shortcut: `_estable_de` no se poda, podar si se abren cientos
        self.recorridos = []                               # P-507: sesiones que abrió `recorrer_documentos` y siguen abiertas
        self.caido = None                                 # motivo si se detuvo
        self.tardia = None                                # B-1266: [id, clave, límite] del pedido que pasó TOPE_VISTA
        self._montados = {}                               # B-2109: ruta → qué archivo (y modo) se le montó a ESTE proceso
        self.llegada = None                               # (clave, error, dibujo) de una vista que llegó tarde
        self.arranques = 0
        self._arranques_t = collections.deque(maxlen=TOPE_ARRANQUES_MINUTO)     # B-1326 (N1): cuándo arrancó las últimas veces
        self.arranques_seguidos = 0                        # B-1313: desde la última llamada que respondió bien; el tope de relanzamientos
        self.manifiesto = None
        self.de_cache = False                              # P-524: el manifiesto viene de la caché y el proceso aún no lo confirmó
        self.obsoleto = False                              # el proceso declaró otra cosa que la caché: no se usa más
        self._arrancando_aparte = False
        self.clases = []
        self.plugin = None
        self._guardia, self._escribiendo = None, None        # B-1307: ver `_enviar`
        self.ultimo_bueno = {}
        self.identidad = codec.Identidad()                 # formas ya mandadas por esta conexión (ver sdk_codec)
        _VIVOS.add(self)

    # ---- vida
    def _exigir_aprobacion(self):
        """B-1309: la rueda de ahora tiene que ser la aprobada, con al menos los permisos con que se carga; si la reemplazaron
        con OmniCAD abierto, no corre con permisos de otro código. shortcut: queda la ventana entre esta lectura y la del
        hijo; cerrarla (copia privada ya verificada) si se ve un reemplazo en esa fracción de segundo."""
        from . import sdk_aprobaciones
        try:
            vigentes = sdk_aprobaciones.permisos_vigentes(self.nombre, self.ruta)
        except sdk_aprobaciones.ErrorAprobacion as exc:
            raise ErrorPlugin(str(exc)) from None
        if not self.permisos <= vigentes:
            raise ErrorPlugin(f"El plugin «{self.nombre}» tiene permisos que ya no están aprobados: revisalos en "
                              "Archivo › Administrar plugins.")

    def arrancar(self):
        """B-2137: una DLL que Windows no inicializa dentro del aislamiento se reintenta una vez sin decir nada; si vuelve a
        fallar es del lugar donde corre (sin escritorio falla siempre) y el error lo dice."""
        try:
            return self._arrancar_una_vez()
        except ErrorPlugin as exc:
            if self.caido == "cerrado" or "DLL load failed" not in str(exc):
                raise
            _LOG.warning("Plugin %s: Windows no inicializó una biblioteca; se reintenta", self.nombre, exc_info=True)
        try:
            return self._arrancar_una_vez()
        except ErrorPlugin as exc:
            if "DLL load failed" not in str(exc):
                raise
            raise ErrorPlugin(f"{exc} Pasa si OmniCAD corre sin escritorio (por ejemplo, por SSH).") from None

    def _arrancar_una_vez(self):
        self._exigir_aprobacion()
        argv, cwd = _argv(self.ruta, self.nombre)
        self.cola = _ColaMedida()
        self.asas.clear()
        self._por_id.clear()
        self._n = 0
        self.caido = self.tardia = self.llegada = None
        self._montados = {}
        self.identidad = codec.Identidad()                 # un proceso nuevo no recuerda nada
        self.proceso = self.trabajo.lanzar(argv, cwd, _entorno(), {
            "nombre": self.nombre, "ruta": self.ruta, "red": "red" in self.permisos, "programas": "programas" in self.permisos})
        self.arranques += 1
        self.arranques_seguidos += 1
        threading.Thread(target=self._leer, args=(self.proceso, self.cola), daemon=True).start()
        threading.Thread(target=self._leer_errores, args=(self.proceso,), daemon=True).start()
        try:
            nuevo = self._pedir("iniciar", self.tope_arranque or TOPE_ARRANQUE, prefs=self._enc(self._prefs()))
            if self.de_cache and nuevo != self.manifiesto:       # los índices de las funciones ya no valen: no se ejecuta
                self.obsoleto = True
                from . import sdk_manifiestos
                sdk_manifiestos.borrar(self.nombre)
                raise ManifiestoViejo(f"El plugin «{self.nombre}» cambió desde que OmniCAD lo cargó: recargalo desde "
                                      "Archivo › Administrar plugins")
        except BaseException:
            cerrado = self.caido == "cerrado"
            self.detener("no arrancó")      # mata al hijo igual (puede haberse lanzado después del cierre)
            if cerrado:
                self.caido = "cerrado"      # E01: lo cerraron a propósito (salida del proceso, recarga): ese motivo no se pisa
            raise
        self.manifiesto, self.de_cache = nuevo, False
        return self.manifiesto

    def _leer(self, proceso, cola):
        flujo = _Medido(proceso.stdout)
        try:
            while (m := codec.leer_mensaje(flujo)) is not None:
                tamano, flujo.n = flujo.n, 0
                if not isinstance(m, dict):
                    raise codec.ErrorCodec("un mensaje que no es un objeto")
                if "log" in m:                              # un `logging` del plugin: se ve aquí como si corriera aquí
                    _n, nivel, texto = m["log"]
                    if not isinstance(texto, str):          # B-1348: ni se convierte (`str()` armaría el texto entero de lo que mande)
                        raise codec.ErrorCodec("un log que no es texto")
                    logging.getLogger(f"omnicad.plugin.{self.nombre}").log(min(50, max(10, int(nivel))), "%s", str(texto)[:4000])   # el plugin no elige el logger
                elif "op" in m or "re" in m:                # lo demás no es de nadie: se descarta
                    if cola.qsize() >= TOPE_COLA or cola.bytes + tamano > TOPE_COLA_BYTES:    # nadie lo recoge y sigue hablando
                        self._cortar(proceso, "mandó mensajes sin que se le pidiera nada")      # no se le deja llenar la memoria
                        break
                    cola.put(m, tamano)
        except Exception as exc:                            # un mensaje roto: el plugin se da por perdido
            _LOG.warning("Plugin %s: mensaje ilegible (%s)", self.nombre, exc)
            self._cortar(proceso, "mandó un mensaje ilegible")     # B-1314: si no, seguía vivo y sin nadie que lo leyera
        finally:
            with _ignorar():
                proceso.stdout.close()
            with _ignorar():
                proceso.stdin.close()               # el hijo terminó solo: nadie más cierra su entrada
            if proceso is self.proceso:
                self.trabajo.soltar_grupo(proceso)  # B-1346: ya nadie lo lee; si el nieto no tenía su salida, no se espera al relanzamiento
        cola.put(None)

    def _cortar(self, proceso, motivo):
        """El lector corta a SU proceso; si ya arrancó otro en su lugar, ese no se toca."""
        if proceso is self.proceso:
            self.caido = self.caido or motivo
            self.trabajo.matar(proceso)

    def _leer_errores(self, proceso):
        try:
            for linea in iter(lambda: proceso.stderr.readline(TOPE_LINEA_ERROR), b""):
                self.errores.append(linea.decode("utf-8", "replace").rstrip())
        except (OSError, ValueError):
            pass
        finally:
            with _ignorar():
                proceso.stderr.close()

    def vivo(self):
        proceso = self.proceso
        if proceso is not None and _salio(proceso):
            self.trabajo.soltar_grupo(proceso)      # B-1346: terminó solo; en Windows no hace nada (el objeto de trabajo lo cierra)
            return False
        return proceso is not None and self.caido is None

    def detener(self, motivo):
        self.caido, self.tardia = motivo, None
        if self.proceso is not None:
            self.trabajo.matar(self.proceso)
            with _ignorar():
                self.proceso.stdin.close()
            with _ignorar():
                self.proceso.wait(2)
        self.trabajo.cerrar()
        self.cola.put(None)

    def cerrar(self):
        if self.vivo():
            with _ignorar():
                self._enviar({"id": 0, "op": "cerrar"})      # B-1326 (N5): con la guardia de B-1307, como todo lo que se le manda
            time.sleep(0.05)
        self.detener("cerrado")

    # ---- conversación
    def _enviar(self, mensaje):
        """B-1307: si el hijo no lee su entrada, la tubería se llena y escribir bloquea para siempre (el plazo de la llamada
        no se mira): una guardia detiene al hijo pasado `TOPE_ENVIO`, y eso destraba la escritura."""
        datos = codec.a_bytes(mensaje)
        if self._guardia is None or self._guardia[0] is not self.proceso or not self._guardia[1].is_alive():
            hilo = threading.Thread(target=self._vigilar_envio, args=(self.proceso,), daemon=True,
                                    name=f"plugin-guardia-{self.nombre}")
            self._guardia = (self.proceso, hilo)
            hilo.start()
        self._escribiendo = time.monotonic()
        try:
            self.proceso.stdin.write(datos)
            self.proceso.stdin.flush()
        except (OSError, ValueError):
            if self.caido:                  # lo detuvo la guardia: no es un error de tubería suelto
                raise ErrorPlugin(f"El plugin «{self.nombre}» se detuvo ({self.caido})") from None
            raise
        finally:
            self._escribiendo = None

    def _vigilar_envio(self, proceso):
        while proceso is not None and self.proceso is proceso and self.caido is None and not _salio(proceso):
            desde = self._escribiendo
            if desde is not None and time.monotonic() - desde > TOPE_ENVIO:
                self.detener(f"no leyó lo que OmniCAD le mandó en {TOPE_ENVIO:g} s")
                return
            time.sleep(0.1)

    def _arrancar_aparte(self):
        """Primer uso desde una vista: el proceso arranca en otro hilo para no frenar la ventana (la vista vale el último dibujo)."""
        if self._arrancando_aparte:
            return
        self._arrancando_aparte = True

        def arrancar():
            try:
                with self.cerrojo:
                    if not self.vivo() and self.arranques == 0:
                        self.arrancar()
            except Exception:
                if self.caido != "cerrado":   # cerrado a propósito (salida de la app): no es un fallo
                    _LOG.warning("Plugin %s: no arrancó en segundo plano", self.nombre, exc_info=True)

        threading.Thread(target=arrancar, daemon=True, name=f"plugin-{self.nombre}").start()

    def _tomar_vivo(self, tope):
        """Toma el cerrojo con el proceso arriba (lo arranca si falta); quien lo llama lo suelta."""
        if tope <= TOPE_VISTA and self.de_cache and self.arranques == 0:   # primer uso desde una vista: no frenar la ventana
            self._arrancar_aparte()
            raise ErrorPlugin(f"El plugin «{self.nombre}» está arrancando")
        if not self.cerrojo.acquire(timeout=tope if tope <= TOPE_VISTA else -1):
            raise ErrorPlugin(f"El plugin «{self.nombre}» está ocupado")
        try:
            # shortcut: un aviso rápido que llega mientras se termina el atrasado se descarta; encolarlo si un plugin lo pide
            if self.tardia and not self._prof:       # nunca dos pedidos a la vez: primero termina el atrasado
                self._recibir_tardia(esperar=tope > TOPE_VISTA)
                if self.tardia:
                    raise ErrorPlugin(f"El plugin «{self.nombre}» todavía está dibujando")
            if not self.vivo():
                if self.obsoleto:
                    raise ManifiestoViejo(f"El plugin «{self.nombre}» cambió desde que OmniCAD lo cargó: recargalo "
                                          "desde Archivo › Administrar plugins")
                if self.arranques_seguidos >= 4:
                    raise ErrorPlugin(f"El plugin «{self.nombre}» se detuvo ({self.caido or 'terminó'}) y ya se "
                                      "reinició varias veces; recargalo desde Archivo › Administrar plugins")
                ahora = time.monotonic()
                if len(self._arranques_t) == TOPE_ARRANQUES_MINUTO and ahora - self._arranques_t[0] < 60:
                    raise ErrorPlugin(f"El plugin «{self.nombre}» ya arrancó {TOPE_ARRANQUES_MINUTO} veces en el último "
                                      "minuto; esperá un rato o recargalo desde Archivo › Administrar plugins")
                self._arranques_t.append(ahora)
                self.arrancar()
        except BaseException:
            self.cerrojo.release()
            raise

    def asegurar(self, tope=TOPE_LLAMADA):
        """Arranca el proceso si falta, ANTES de armar un pedido: arrancar borra las asas, y un pedido ya codificado las perdería."""
        self._tomar_vivo(tope)
        self.cerrojo.release()

    def llamar(self, op, tope=TOPE_LLAMADA, **datos):
        """Un pedido al hijo (lo relanza una vez si se había caído). `PermisoDenegado`/`ErrorPlugin` si falla."""
        self._tomar_vivo(tope)
        try:
            resultado = self._pedir(op, tope, **datos)
            self.arranques_seguidos = 1     # B-1313: respondió bien; el tope es por caídas seguidas, no de toda la sesión
            return resultado
        finally:
            self.cerrojo.release()

    def _montar_elegidos(self, tope):
        """B-2109: en Linux, lo que la persona eligió para este plugin se le monta antes de cada pedido; si otro programa
        volvió a guardar el archivo (cambió de inodo), se monta el nuevo."""
        if self.trabajo.confinamiento["backend"] != "linux-namespaces":
            return
        from . import sdk_aislamiento_nativo as aislamiento
        nuevos = []
        for ruta, escribir in aislamiento.archivos_elegidos(self.nombre).items():
            try:
                info = os.stat(ruta)
            except OSError:
                continue
            firma = info.st_dev, info.st_ino, escribir
            if self._montados.get(ruta) != firma:
                self._montados[ruta] = firma
                nuevos.append((ruta, escribir))
        if nuevos:
            try:
                aislamiento.abrir_en_plugin(self.proceso.pid, nuevos)
            except OSError:
                _LOG.exception("Plugin %s: no se le pudo abrir el archivo elegido", self.nombre)
                if tope > TOPE_VISTA:                      # se reintenta en el próximo pedido; no en cada redibujo
                    for ruta, _escribir in nuevos:
                        del self._montados[ruta]

    def _pedir(self, op, tope, **datos):
        if op != "iniciar":                               # antes de «iniciar» el aislamiento todavía se está armando
            self._montar_elegidos(tope)
        self._n += 1
        mio = self._n
        self._prof += 1
        if self._prof > 1:                   # anidado en otro pedido: dejarlo a medias rompería la conversación
            tope = max(tope, TOPE_LLAMADA)
        try:
            self._enviar({"id": mio, "op": op, **datos})
            limite = time.monotonic() + tope
            duro = time.monotonic() + TOPE_ATENDER
            pedidos = 0
            while True:
                try:
                    if time.monotonic() > limite:       # B-1307: el reloj se mira en cada vuelta, no solo con la cola vacía
                        raise queue.Empty
                    m = self.cola.get(timeout=max(0.001, limite - time.monotonic()))
                except queue.Empty:
                    if tope <= TOPE_VISTA:          # B-1266: tarda, no está colgado; se recoge después
                        self.tardia = [mio, None, time.monotonic() + TOPE_LLAMADA]
                        raise ErrorPlugin(f"El plugin «{self.nombre}» todavía está dibujando") from None
                    self.detener(f"no respondió en {tope:g} s")
                    raise ErrorPlugin(f"El plugin «{self.nombre}» no respondió en {tope:g} s y se detuvo") from None
                if m is None:
                    cola = "; ".join(list(self.errores)[-3:])
                    self.caido = self.caido or "terminó"
                    raise ErrorPlugin(f"El plugin «{self.nombre}» se detuvo ({self.caido}). {cola}".strip())
                if m.get("re") == mio:
                    if "error" in m:
                        raise _error_de(m["error"])
                    return m.get("ok")
                if "op" in m:                               # el hijo pide algo de OmniCAD: no gasta el tiempo del hijo
                    pedidos += 1
                    if pedidos > TOPE_PEDIDOS or time.monotonic() > duro:
                        self._demasiados_pedidos()
                    t0 = time.monotonic()
                    self._atender(m)
                    limite += time.monotonic() - t0
        finally:
            self._soltar()

    def _demasiados_pedidos(self):
        """B-1307: un plugin que manda pedidos sin parar mantiene la cola llena y el plazo no corre: se lo detiene (por
        cantidad, o porque atenderlo ya llevó `TOPE_ATENDER` s)."""
        self.detener(f"pidió más de {TOPE_PEDIDOS} cosas (o tardó más de {TOPE_ATENDER:g} s de pedidos) a OmniCAD en una llamada")
        raise ErrorPlugin(f"El plugin «{self.nombre}» pidió demasiadas cosas a OmniCAD en una llamada y se detuvo")

    def _soltar(self):
        """Fin de una conversación: si no queda nada atrasado, las asas vencen."""
        self._prof -= 1
        if self._prof == 0 and not self.tardia:
            self.asas.clear()
            self._por_id.clear()
            while self.recorridos:               # el plugin se cayó a mitad de un recorrido
                self.recorridos.pop().doc.cerrar()

    # ---- B-1266: el pedido que pasó TOPE_VISTA
    def recoger(self):
        """Atiende sin esperar lo que mandó el hijo; True si la respuesta atrasada todavía no llegó."""
        if self.tardia and self.cerrojo.acquire(blocking=False):
            try:
                if self.tardia and not self._prof:
                    self._recibir_tardia(esperar=False)
            finally:
                self.cerrojo.release()
        return self.tardia is not None

    def _recibir_tardia(self, esperar):
        """Con el cerrojo tomado y sin otro pedido en curso. `esperar`: hasta que llegue. Pasado `TOPE_LLAMADA` desde
        que venció la espera corta, el hijo está colgado y se detiene."""
        mio = self.tardia[0]
        self._prof += 1
        pedidos, duro = 0, time.monotonic() + TOPE_ATENDER
        try:
            while self.tardia:
                limite = self.tardia[2]
                try:
                    if time.monotonic() >= limite:          # B-1307: también con la cola llena
                        raise queue.Empty
                    m = (self.cola.get(timeout=max(0.001, limite - time.monotonic())) if esperar
                         else self.cola.get_nowait())
                except queue.Empty:
                    if time.monotonic() >= limite:
                        self.detener(f"no respondió en {TOPE_LLAMADA:g} s")
                    return
                if m is None:
                    self.caido, self.tardia = self.caido or "terminó", None
                elif "op" in m:                             # como en `_pedir`: no gasta el tiempo del hijo
                    pedidos += 1
                    if pedidos > TOPE_PEDIDOS or time.monotonic() > duro:
                        self._demasiados_pedidos()
                    t0 = time.monotonic()
                    self._atender(m)
                    if self.tardia:
                        self.tardia[2] += time.monotonic() - t0
                elif m.get("re") == mio:
                    clave, self.tardia = self.tardia[1], None
                    try:        # se decodifica siempre: el codec recuerda las formas ya recibidas
                        fallo, valor = ((_error_de(m["error"]), None) if "error" in m
                                        else (None, self._dec(m.get("ok"))))
                    except Exception as exc:
                        fallo, valor = exc, None
                    if clave is not None:
                        self.llegada = (clave, fallo, valor)
        finally:
            self._soltar()

    # ---- codificar y decodificar
    def _enc(self, valor):
        return codec.codificar(valor, None, None, self._objeto, identidad=self.identidad)

    def _dec(self, valor, clase=None):
        try:
            return codec.decodificar(valor, referencia=self._asa, clase=clase, identidad=self.identidad)
        except ErrorPlugin:
            raise
        except Exception as e:      # B-1325: `$brep` o `$t` mal armados del hijo son un fallo del plugin, no una excepción cruda
            raise ErrorPlugin(f"El plugin mandó datos mal formados: {type(e).__name__}: {str(e)[:200]}") from None

    def _asa(self, n):
        try:
            return self._estables[n] if n < 0 else self.asas[n]
        except KeyError:
            raise PermisoDenegado("Asa inválida o vencida") from None

    def _objeto(self, o):
        nombre = next((c.__name__ for c in type(o).__mro__ if c.__name__ in _COPIAS or c.__name__ == "Entidad"), None)
        if nombre == "Entidad":
            return "Entidad", {k: getattr(o, k, None) for k in ("tipo", "forma", "cuerpo", "plano", "eje", "punto")}
        if nombre in _COPIAS:
            return nombre, {k: getattr(o, k, None) for k in _COPIAS[nombre]}
        if _tabla(LECTURAS, o) is None and _tabla(METODOS, o) is None and _tabla(ITERABLES, o) is None:
            return None
        if type(o).__name__ == "Documento":                 # el plugin lo usa de clave entre llamadas: misma asa mientras viva
            n = self._estable_de.get(id(o))
            if n is None or self._estables.get(n) is not o:
                self._n_estable -= 1
                n = self._estable_de[id(o)] = self._n_estable
                self._estables[n] = o
            return n
        if id(o) not in self._por_id:
            self._n_asa += 1
            self.asas[self._n_asa] = o
            self._por_id[id(o)] = self._n_asa
        return self._por_id[id(o)]

    # ---- lo que el hijo pide
    def _exigir(self, permiso, que):
        if permiso not in self.permisos:
            self.denegados.append(que)
            raise PermisoDenegado(f"El plugin «{self.nombre}» no tiene el permiso «{permiso}» (pidió {que}). "
                                  "Aprobalo en Archivo › Administrar plugins.")

    def _atender(self, m):
        try:
            resultado = self._servir(m["op"], m)
            self._enviar({"re": m.get("id"), "ok": resultado})
        except BaseException as exc:
            if isinstance(exc, (KeyboardInterrupt, SystemExit)):
                raise
            self._enviar({"re": m.get("id"), "error": _datos_de(exc)})

    def _servir(self, op, m):
        if op == "atributo":
            objeto, nombre = self._asa(m["h"]), m["n"]
            if nombre.startswith("_"):
                raise PermisoDenegado(f"«{nombre}» no se puede leer")
            metodos = _tabla(METODOS, objeto) or {}
            if nombre in metodos:
                return {"$met": nombre, "h": m["h"]}
            lecturas = _tabla(LECTURAS, objeto) or {}
            if nombre not in lecturas:
                self.denegados.append(f"{type(objeto).__name__}.{nombre}")
                raise PermisoDenegado(f"El plugin «{self.nombre}» no puede leer «{nombre}» de un "
                                      f"{type(objeto).__name__}")
            self._exigir(lecturas[nombre], f"leer {type(objeto).__name__}.{nombre}")
            return self._enc(getattr(objeto, nombre))
        if op == "invocar":
            objeto, nombre = self._asa(m["h"]), m["n"]
            metodos = _tabla(METODOS, objeto) or {}
            if nombre not in metodos:
                self.denegados.append(f"{type(objeto).__name__}.{nombre}()")
                raise PermisoDenegado(f"El plugin «{self.nombre}» no puede llamar «{nombre}»")
            self._exigir(metodos[nombre], f"llamar {type(objeto).__name__}.{nombre}()")
            return self._enc(getattr(objeto, nombre)(*self._dec(m["a"]), **self._dec(m["kw"])))
        if op in ("iterar", "largo", "item", "contiene"):
            objeto = self._asa(m["h"])
            permiso = _tabla(ITERABLES, objeto)
            if permiso is None:
                raise PermisoDenegado("Ese objeto no se recorre")
            self._exigir(permiso, "recorrer " + type(objeto).__name__)
            if op == "iterar":
                return self._enc(list(objeto))
            if op == "largo":
                return len(objeto)
            clave = self._dec(m["k"])
            return self._enc(objeto[clave]) if op == "item" else clave in objeto
        if op == "llamar":
            return self._herramienta(m)
        if op == "dependencia":                     # el otro plugin, ¿sigue activo y en la versión que se pidió?
            from . import sdk
            return sdk._comprobar_dependencia(m["n"], m["v"])
        if op in ("doc_listar", "doc_abrir", "doc_guardar", "doc_cerrar"):
            return self._recorrer(op, m)
        if op == "preguntar":                       # P-509: contesta la persona (o el agente) en OmniCAD; no gasta el plazo del hijo
            from . import sdk
            return sdk.preguntar(self._asa(m["h"]), m["t"], m["o"], m["d"])
        if op == "resolver":
            from . import sdk
            self._exigir("lee", "resolver una selección")
            return self._enc(sdk.resolver_seleccion(self._dec(m["v"]), self._asa(m["h"]), m["tipo"]))
        if op == "perfiles":
            from . import sdk
            self._exigir("lee", "resolver perfiles")
            return self._enc(sdk.resolver_perfiles(self._dec(m["v"]), self._asa(m["h"])))
        if op == "aplicar":
            from .timeline import operaciones
            self._exigir("cambia", "aplicar un resultado")
            return self._enc(operaciones.aplicar_resultado(self._asa(m["h"]), self._asa(m["c"]), *self._dec(m["a"])))
        if op == "guardar_preferencias":     # SDK 1.85: siempre las de este plugin, nunca las de otro
            from . import sdk
            self._exigir("datos", "guardar sus preferencias")
            return self._enc(sdk.guardar_preferencias(self.nombre, self._dec(m["v"])))
        if op == "mostrar":
            self._exigir("lee", "mostrar un dibujo")
            return self._enc(self.plugin.mostrar(self._asa(m["h"]), m["nombre"], self._dec(m["d"]), bool(m.get("fija"))))
        if op == "rayo":
            from . import sdk
            self._exigir("lee", "cortar un rayo con los cuerpos")
            return self._enc(sdk.rayo_contra_cuerpos(self._asa(m["h"]), self._dec(m["r"])))
        if op in ("datos", "guardar_datos"):
            self._exigir("datos", "los datos del plugin")
            doc = self._asa(m["h"])
            if op == "datos":
                return self._enc(self.plugin.datos(doc, m.get("cuerpo")))
            return self._enc(self.plugin.guardar_datos(doc, self._dec(m["d"]), m.get("cuerpo")))
        raise PermisoDenegado(f"Pedido desconocido: {op!r}")

    def _recorrer(self, op, m):
        """P-507: `sdk.recorrer_documentos` desde un plugin aislado; las sesiones viven acá y el plugin las usa por asa.
        Solo guarda o cierra las que abrió este mismo pedido."""
        from . import sdk
        self._exigir("archivos", "recorrer documentos")
        if op == "doc_listar":
            return sdk._rutas_de_origen(m["o"], m["p"])
        if op == "doc_abrir":
            sesion = sdk._abrir_sesion(m["ruta"])
            self.recorridos.append(sesion)
            return self._enc(sesion)
        sesion = self._asa(m["h"])
        if not any(sesion is s for s in self.recorridos):
            raise PermisoDenegado("Esa sesión no la abrió «recorrer_documentos»")
        if op == "doc_guardar":
            return sdk._guardar_sesion(sesion)
        self.recorridos = [s for s in self.recorridos if s is not sesion]
        return sdk._cerrar_sesion(sesion)

    def _herramienta(self, m):
        from .api import permisos_plugin, registro
        nombre = m["nombre"]
        h = registro._CATALOGO.get(nombre)
        if h is None:
            raise PermisoDenegado(f"No existe la herramienta «{nombre}»")
        nivel = permisos_plugin.nivel(nombre)       # B-1304: lista blanca por herramienta; lo que no está, no se abre
        if nivel == "nunca" and self._declarada(nombre):       # plugin.requiere(...): las del otro plugin que declaró usar
            nivel = "cambia" if h.modifica else "lee"
        if nivel == "nunca":
            self.denegados.append(nombre)
            raise PermisoDenegado(f"«{nombre}» no se puede usar desde un plugin aislado")
        self._exigir("cambia" if h.modifica or nivel == "cambia" else "lee", f"la herramienta «{nombre}»")
        from . import sdk
        sesion, args = self._asa(m["h"]), self._dec(m["a"])
        if nivel == "archivos" or _usa_archivos(nombre, sesion, args):
            self._exigir("archivos", f"la herramienta «{nombre}» (usa archivos)")
        if nombre == "clear_plugin_overlays" and (args or {}).get("plugin") != self._id():
            self.denegados.append(nombre)       # borrar los dibujos de otro plugin (o de todos) no es de este plugin
            raise PermisoDenegado(f"«{nombre}» solo borra los dibujos de este plugin: pasá plugin=\"{self._id()}\"")
        if nombre == "get_plugin_job" and (args or {}).get("job") is not None and not self._es_suyo(args["job"]):
            from .api.errores import error       # B-1580: un trabajo de otro plugin se ve igual que uno que no existe
            raise error("NOT_FOUND", f"No hay un trabajo «{args['job']}».", "get_plugin_job sin job lista los trabajos.")
        if nombre == "apply_recipe":
            args = self._receta_sin_datos_ajenos(sesion, args)
        if nombre == "show_field_mesh":       # B-1326 (N2): la capa es de este plugin; otro con el mismo nombre no la pisa
            args = {**args, "layer": f"{self._id()}__{args.get('layer', 'main')}"}
        marca = sdk._DESDE_PLUGIN.set(True)        # B-1320: la ruta que pase el plugin no queda «elegida por la persona»
        try:
            resultado = sdk.llamar(sesion, nombre, args)
        finally:
            sdk._DESDE_PLUGIN.reset(marca)
        if nombre == "get_recipe" and isinstance(resultado, dict) and isinstance(resultado.get("recipe"), dict):
            self._quitar_datos_ajenos(resultado["recipe"])
        if nombre == "get_plugin_overlays" and isinstance(resultado, dict):     # B-1347: las capas de otro plugin no son suyas
            propias = (f"plugin_{self._id()}__", f"field_mesh_{self._id()}__")
            from .api.herramientas_inferencia import CAPA   # la que deja `infer_sketch_snap` (show) es de quien la pide
            resultado["layers"] = [c for c in resultado.get("layers", []) if c["name"].startswith(propias) or c["name"] == CAPA]
        if nombre == "get_plugin_job" and isinstance(resultado, dict) and "jobs" in resultado:     # B-1580: solo los suyos
            resultado["jobs"] = [j for j in resultado["jobs"] if self._es_suyo(j.get("job"))]
        return self._enc(resultado)

    def _es_suyo(self, job):
        """Los trabajos de un plugin se llaman «<id del plugin>:<n>» (`sdk_trabajos`)."""
        return isinstance(job, str) and job.startswith(f"{self._id()}:")

    def _declarada(self, nombre):
        """`plugin_<id>__<herramienta>` que este plugin declaró con `requiere` (la comprobación del otro plugin es otro pedido)."""
        requiere = getattr(self.plugin, "_requiere", None) or {}
        return any(nombre == f"plugin_{otro}__{h}" for otro, (herramientas, _v) in requiere.items() for h in herramientas)

    def _id(self):
        return getattr(self.plugin, "id", None) or self.nombre

    def _quitar_datos_ajenos(self, receta):
        """B-1304: `get_recipe` trae los datos que guardó cada plugin; el permiso «datos» es de cada uno, no de «lee»."""
        propios = {k: v for k, v in (receta.get("datos_plugins") or {}).items() if k == self._id()}
        receta.pop("datos_plugins", None)
        if propios:
            receta["datos_plugins"] = propios

    def _receta_sin_datos_ajenos(self, sesion, args):
        """B-1304: `apply_recipe` no pisa ni suma los datos de otro plugin: de la receta entran solo los de este, y con
        mode="replace" los de los demás quedan como estaban en el documento."""
        from .timeline.documento import datos_plugins_de
        receta = args.get("recipe") if isinstance(args, dict) else None
        if not isinstance(receta, dict):
            return args
        if "operaciones" not in receta and isinstance(receta.get("recipe"), dict):
            receta = receta["recipe"]
        yo = self._id()
        datos = {k: v for k, v in datos_plugins_de(receta).items() if k == yo}
        if args.get("mode", "replace") == "replace":
            datos = {**{k: v for k, v in sesion.doc.datos_plugins.items() if k != yo}, **datos}
        nueva = {k: v for k, v in receta.items() if k != "datos_plugins"}
        if datos:
            nueva["datos_plugins"] = datos
        return {**args, "recipe": nueva}

    # ---- funciones y métodos del plugin
    def funcion(self, n, args, kw, tope=TOPE_LLAMADA):
        self.asegurar(tope)
        clave = None
        if tope <= TOPE_VISTA and n in (self.manifiesto or {}).get("vistas", {}).values():
            clave = n, repr(([a for a in args if isinstance(a, _DATOS)], kw))   # los datos de la tarjeta, sin objetos
            llegada, self.llegada = self.llegada, None
            if llegada and llegada[0] == clave:      # la que pasó el tope: no se vuelve a calcular
                if llegada[1]:
                    raise llegada[1]
                return llegada[2]
        try:
            return self._dec(self.llamar("funcion", tope, fn=n, a=self._enc(args), kw=self._enc(kw),
                                         prefs=self._enc(self._prefs())))
        finally:
            if self.tardia and self.tardia[1] is None:
                self.tardia[1] = clave

    def metodo_op(self, k, metodo, paso, args):
        self.asegurar(TOPE_LLAMADA)
        return self._dec(self.llamar("metodo_op", TOPE_LLAMADA, k=k, metodo=metodo, paso_id=paso.id, nombre=paso.nombre,
                                     suprimida=paso.suprimida, p=self._enc(dict(paso.p)), a=self._enc(tuple(args)),
                                     prefs=self._enc(self._prefs())))


def _usa_archivos(nombre, sesion, args):
    """B-1304: `run_operation`, `edit_feature` y `apply_recipe` leen un archivo de la persona si un paso con campo «archivo»
    (la derivación, o la operación de un plugin) lo trae lleno: ahí piden «archivos» como `insert_derive`. B-1320: también
    si la derivación va dentro de un `insertar_diseno` (`sdk.paso_lee_archivo`) y si es la acción de otro plugin con un
    campo «archivo» lleno en `values`."""
    from . import sdk
    if not isinstance(args, dict):
        return False
    if nombre == "bake_graph":      # el grafo va como dict; una ruta es un archivo
        return isinstance(args.get("graph"), str)
    if nombre in ("add_text", "edit_text", "draw_text_3d"):     # `font` puede ser un nombre de fuente o la ruta de un .ttf
        fuente = args.get("font")
        return isinstance(fuente, str) and (fuente.lower().endswith((".ttf", ".otf", ".ttc")) or "/" in fuente or "\\" in fuente)
    if nombre.startswith("plugin_"):        # N6: la acción de otro plugin (`requiere`): sus campos «archivo» llenos
        from .api import registro
        accion = getattr(getattr(registro._CATALOGO.get(nombre), "funcion", None), "accion", None)
        valores = args.get("values")
        return accion is not None and isinstance(valores, dict) and any(
            sdk.partes_campo(c)[2] == "archivo" and valores.get(sdk.partes_campo(c)[0]) for c in accion.campos)
    if nombre not in ("run_operation", "edit_feature", "apply_recipe"):
        return False
    if nombre == "run_operation":
        pasos = [(args.get("type"), args.get("params"))]
    elif nombre == "edit_feature":
        try:
            pasos = [(sesion.paso(args.get("feature")).TIPO, args.get("params"))]
        except Exception:        # no existe: la herramienta falla sola, sin leer nada
            return False
    else:
        receta = args.get("recipe")
        if isinstance(receta, dict) and "operaciones" not in receta:
            receta = receta.get("recipe")
        operaciones = receta.get("operaciones") if isinstance(receta, dict) else None
        pasos = [(o.get("tipo"), o.get("params")) for o in operaciones or [] if isinstance(o, dict)]
    return any(sdk.paso_lee_archivo(tipo, p) for tipo, p in pasos)


def _datos_de(exc):
    d = {"k": type(exc).__name__, "m": str(exc) or type(exc).__name__}
    for atributo in ("error_kind", "pistas", "campo"):
        if hasattr(exc, atributo):
            d[atributo] = getattr(exc, atributo)
    return d


def _error_de(d):
    if not isinstance(d, dict):                       # B-1314: un error mal formado sigue siendo un error del plugin
        return ErrorPlugin(f"El plugin mandó un error mal formado: {str(d)[:200]}")
    tipo, texto = d.get("k"), str(d.get("m", "el plugin falló sin decir por qué"))
    if tipo == "ErrorOperacion":
        from .timeline.operaciones import ErrorOperacion
        return ErrorOperacion(texto, campo=d.get("campo", ""))
    if tipo == "ErrorAPI":
        from .api.errores import ErrorAPI
        pistas = d.get("pistas")
        return ErrorAPI(str(d.get("error_kind", "OPERATION_FAILED")), texto,
                        [str(p) for p in pistas] if isinstance(pistas, list) else ())
    if tipo == "PermisoDenegado":
        return PermisoDenegado(texto)
    return ErrorPlugin(texto)


# ---------------------------------------------------------------- el Plugin sombra
_TIPOS = {"str": str, "int": int, "float": float, "bool": bool, "list": list, "dict": dict, "tuple": tuple,
          "None": type(None), "bytes": bytes, "set": set}


def _tipo(a):
    """La anotación que el hijo describió (`sdk_anfitrion._anotacion`), otra vez como tipo."""
    import typing
    if "lit" in a:
        return typing.Literal[tuple(a["lit"])]
    if "uni" in a:
        partes = [_tipo(x) for x in a["uni"]]
        r = partes[0]
        for p in partes[1:]:
            r = r | p
        return r
    if "gen" in a:
        base = _TIPOS[a["gen"]]
        return base[tuple(_tipo(x) for x in a["args"])] if a["args"] else base
    return _TIPOS.get(a["n"], typing.Any)


def _funcion_sombra(host, n, firma=None, tope=TOPE_LLAMADA):
    """Una función del plugin, hecha pedido. Con `firma` copia la del original (el registro de herramientas la lee)."""
    import inspect

    def f(*args, **kw):
        if tope <= TOPE_VISTA:                              # vista: sin tiempo para esperar; vale el último dibujo
            try:
                valor = host.funcion(n, args, kw, tope)
            except ErrorPlugin:
                return host.ultimo_bueno.get(n)
            host.ultimo_bueno[n] = valor
            return valor
        return host.funcion(n, args, kw, tope)

    if firma:
        parametros, notas = [], {}
        for p in firma["p"]:
            tipo = inspect.Parameter.empty if p["t"] == {"n": "Any"} else _tipo(p["t"])
            defecto = inspect.Parameter.empty if p["sin"] else host._dec(p["def"])
            parametros.append(inspect.Parameter(p["n"], getattr(inspect.Parameter, p["k"]), default=defecto,
                                                annotation=tipo))
            if tipo is not inspect.Parameter.empty:
                notas[p["n"]] = tipo
        f.__signature__ = inspect.Signature(parametros)
        f.__annotations__ = notas
        f.__doc__, f.__name__ = firma["doc"], firma["nombre"]
    return f


# B-1315: lo que el hijo declara no se importa ni se pone sin lista blanca (la lista de atributos es la de `sdk_anfitrion._ATRIBUTOS`)
BASES_OPERACION = {("omnicad.timeline.operaciones", "Operacion"), ("omnicad.sdk_compuesto", "Compuesta"),
                   ("omnicad.sdk_motor", "OperacionMotor")}
ATRIBUTOS_PLUGIN = ("_requiere", "_herramientas", "_comandos", "_paneles", "_barras", "_contextos", "_acciones", "_vivas",
                    "_bocetos", "_vistas", "_ubicaciones", "_siguientes", "_temas", "_menus", "_iconos", "_eventos", "_preferencias",
                    "_pref_tipos", "_formatos", "_trabajos", "_clic_derecho", "_datos_version", "_migraciones", "_estilos")


# B-1310 (S1): de lo que ya trae la base, un plugin solo puede cambiar esto; el resto (`_exigir_cuerpos_del_plugin`, `calcular`,
# `a_dict`, `__getattribute__`…) es del anfitrión: si no, el plugin saltea la revisión de lo que deja en el modelo.
SOBREESCRIBIBLES = frozenset({"ejecutar", "dependencias", "pasos", "TIPO", "ETIQUETA", "ICONO", "PARAMS", "EXPRESIONES",
                              "OPCIONES", "MEMORIZABLE", "ROTULOS_MACRO", "MOTOR", "PREVIA_APROXIMADA", "CALCULO_APARTE",
                              "REVISA_AUTOINTERSECCIONES"})


def _clase_sombra(host, k, d):
    try:
        modulo, nombre = d["base"]
        if (modulo, nombre) not in BASES_OPERACION:
            raise ErrorPlugin(f"Base de operación no permitida: {modulo}.{nombre}")
        base = getattr(import_module(modulo), nombre)
        espacio = dict(host._dec(d["datos"]))
        metodos = list(d["metodos"])
        vedado = next((n for n in [*metodos, *espacio] if not isinstance(n, str) or n.startswith("__")
                       or hasattr(base, n) and n not in SOBREESCRIBIBLES), None)
        if vedado is not None:
            raise ErrorPlugin(f"La operación no puede redefinir «{vedado}»: es del anfitrión")
        espacio["__doc__"] = d["doc"]

        def metodo(nombre_m):
            def f(self, *args):
                return host.metodo_op(k, nombre_m, self, args)
            f.__name__ = nombre_m
            return f

        for m in metodos:
            espacio[m] = metodo(m)
        espacio["__module__"] = f"omnicad_plugin_aislado.{host.nombre}"
        return type(d["nombre"], (base,), espacio)
    except ErrorPlugin:
        raise
    except Exception as e:      # B-1325: un manifiesto mal formado (base de 3 elementos, nombre numérico…) es un fallo del plugin
        raise ErrorPlugin(f"Clase de operación mal formada: {type(e).__name__}: {str(e)[:200]}") from None


def construir_plugin(host):
    """El `Plugin` de OmniCAD con lo que el hijo declaró. Las funciones y las clases de operación son proxies."""
    from . import sdk
    m = host.manifiesto
    plugin = sdk.Plugin(m["version_api"], sdk_minimo=m["sdk_minimo"], descripcion=m["descripcion"])
    host.clases = [_clase_sombra(host, k, d) for k, d in enumerate(m["clases"])]
    plugin._operaciones = list(host.clases)
    corto = set(m["vistas"].values()) | set(m["rapidas"])
    estado = codec.decodificar(
        m["estado"], funcion=lambda n: _funcion_sombra(host, n, tope=TOPE_VISTA if n in corto else TOPE_LLAMADA),
        clase=lambda n: host.clases[n], referencia=host._asa, identidad=host.identidad)
    for atributo, valor in estado.items():
        if atributo not in ATRIBUTOS_PLUGIN:
            raise ErrorPlugin(f"El plugin declaró un atributo que no existe: {atributo}")
        setattr(plugin, atributo, valor)
    if len(plugin._preferencias) > sdk._TOPE_CLAVES_PREFERENCIAS or not all(     # el manifiesto lo arma el hijo
            type(d) in (bool, str) or (type(d) in (int, float) and -sdk._TOPE_NUMERO <= d <= sdk._TOPE_NUMERO)
            for _etiqueta, d, _ayuda in plugin._preferencias.values()):
        raise ErrorPlugin("El plugin declaró preferencias fuera de los topes")
    plugin._herramientas = {
        nombre: (descripcion, modifica, _funcion_sombra(host, m["herr"][nombre], m["firmas"][nombre]))
        for nombre, (descripcion, modifica, _f) in plugin._herramientas.items()}
    host.plugin = plugin
    return plugin


def exigir_declaraciones(plugin, permisos):
    """No carga lo que declara y la aprobación no cubre: cambiar el diseño, abrir archivos o enterarse de lo que hace
    la persona. «lee» es de todo plugin; los datos se piden al usarlos."""
    pide = {"cambia": bool(plugin._operaciones or plugin._acciones or plugin._bocetos or plugin._comandos),
            "archivos": bool(plugin._formatos), "eventos": bool(plugin._eventos)}
    faltan = [p for p, usa in pide.items() if usa and p not in permisos]
    if faltan:
        raise PermisoDenegado("El plugin declara cosas que su aprobación no cubre (permiso «" + "», «".join(faltan)
                              + "»): revisalo y aprobalo de nuevo en Archivo › Administrar plugins.")


def _cargar(nombre, ruta, permisos, prefs, manifiesto, tope=None):
    host = Anfitrion(nombre, ruta, permisos, prefs)
    host.tope_arranque = tope
    try:
        if manifiesto is None:
            host.arrancar()
        else:
            host.manifiesto, host.de_cache = manifiesto, True
        plugin = construir_plugin(host)
        exigir_declaraciones(plugin, host.permisos)
        if host.de_cache and plugin._eventos:     # escucha avisos: arranca ya, pero aparte, sin demorar la carga de los demás
            host._arrancar_aparte()
    except BaseException:
        host.cerrar()
        raise
    plugin._anfitrion = host
    return plugin


def cargar_aislado(nombre, ruta, permisos, prefs, tope=None):
    """Devuelve el `Plugin` sombra de la rueda (`plugin._anfitrion` es el proceso). P-524: con el manifiesto guardado de esta
    rueda el proceso no arranca hasta el primer uso (salvo que el plugin escuche eventos); si la caché falla en cualquier
    punto, se carga como siempre y se vuelve a guardar."""
    from . import sdk_aprobaciones, sdk_manifiestos
    huella = sdk_aprobaciones.huella(ruta)
    guardado = sdk_manifiestos.leer(nombre, huella)
    if guardado is not None:
        try:
            return _cargar(nombre, ruta, permisos, prefs, guardado)
        except Exception:
            _LOG.warning("Plugin %s: la caché del manifiesto no sirvió, se carga de nuevo", nombre, exc_info=True)
            sdk_manifiestos.borrar(nombre)
    plugin = _cargar(nombre, ruta, permisos, prefs, None, tope)
    sdk_manifiestos.guardar(nombre, huella, plugin._anfitrion.manifiesto)
    return plugin
