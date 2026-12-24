"""P-290: AppContainer de privilegios reducidos (LPAC) de Windows para los motores nativos `.omplugin`.

Qué impone el sistema operativo a un motor lanzado acá (Microsoft: «AppContainer isolation» y «LPAC»):
- SID propio (uno por plugin: `OmniCAD.Plugin.<id>` la rueda, `OmniCAD.Nativo.<id>` el motor; sin `plugin`,
  `OmniCAD.Motor.Nativo` de la prueba de arranque), sin «ALL APPLICATION PACKAGES» ni capacidades de red (ni loopback):
  no hay sockets; sin permisos sobre Documentos, Escritorio ni nada de la persona.
- Solo ve lo que se le concede acá: la copia instalada del paquete (leer y ejecutar) y su carpeta de trabajo
  (leer y escribir). El resto del disco da «acceso denegado».
- Límite (B-1306): cada plugin, Python o motor nativo, tiene su perfil y los permisos se dan a ese SID: el A no ve la
  carpeta de trabajo ni los archivos instalados del B, y la rueda «foo» y el «foo.omplugin» tampoco se ven entre sí.
  El permiso de lectura sobre la carpeta instalada queda puesto tras la corrida, solo para el perfil del dueño. Lo que
  una versión anterior dejó al SID compartido sigue en la lista de permisos, pero ningún motor corre ya con ese SID (B-1318).
- Hereda solo la tubería de salida y NUL como entrada; los hijos nacen con el mismo token.
- El proceso nace suspendido; `lanzar` comprueba su token (LPAC se reconoce por el atributo de seguridad
  `WIN://NOALLAPPPKG`) y no corre hasta que el llamador lo mete en el Job.
- Un intérprete CPython incluido necesita además `registryRead` (su DLL no inicia sin leer el registro, medido en
  Windows 11 el 9/12): es la única capacidad que se concede, y solo a los motores que el manifiesto declara en
  `python_engines` (no por el nombre del ejecutable).
Nunca importa nada de Qt. Cualquier fallo es `OSError` con un mensaje corto: quien llama no lanza el motor sin él."""
import contextlib
import ctypes
import errno
import functools
import os
import re
import subprocess
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

NOMBRE_PERFIL = "OmniCAD.Motor.Nativo"             # el de la prueba de arranque (`comprobar`): no corre código de nadie
PREFIJO_PERFIL = "OmniCAD.Plugin."                  # B-1306: un perfil por plugin Python: «OmniCAD.Plugin.<id>»
PREFIJO_NATIVO = "OmniCAD.Nativo."                  # y otro por motor `.omplugin`: el mismo id no hereda permisos de la rueda
_MARCA_NATIVO = "nativo:"                           # «:» no entra en un id: una rueda no puede pedir un perfil nativo
_ID_PLUGIN = re.compile(r"[a-z][a-z0-9_]{0,23}\Z")
CAPACIDAD_PYTHON = "registryRead"
CAPACIDAD_RED = "internetClient"                      # P-521: solo si la persona aprobó la red de un plugin .whl
_LEER_EJECUTAR, _MODIFICAR = 0x1200A9, 0x1301BF      # FILE_GENERIC_READ|EXECUTE ; READ|WRITE|EXECUTE|DELETE
_TODOS_LOS_RESTRINGIDOS = "S-1-15-2-2"               # «todos los paquetes restringidos»: el grupo que un LPAC sí cuenta
_SOLO_HEREDAR, _ACCESO_DENEGADO = 0x8, 5             # INHERIT_ONLY_ACE ; ERROR_ACCESS_DENIED
_YA_EXISTE = 0x800700B7                               # HRESULT de «el perfil ya existe»
_EXTENDIDO, _SUSPENDIDO, _ENTORNO_UNICODE, _SIN_VENTANA = 0x80000, 0x4, 0x400, 0x08000000
_TOKEN_ES_APPCONTAINER, _TOKEN_CAPACIDADES, _TOKEN_SID_APPCONTAINER, _TOKEN_ATRIBUTOS = 29, 30, 31, 39
_MARCA_LPAC = "WIN://NOALLAPPPKG".encode("utf-16-le")   # atributo de seguridad que el sistema pone a un token LPAC
# PROC_THREAD_ATTRIBUTE_* (winbase.h)
_ATRIBUTO_CAPACIDADES, _ATRIBUTO_HANDLES, _ATRIBUTO_SIN_TODOS_LOS_PAQUETES = 0x20009, 0x20002, 0x2000F


@functools.cache
def _api():
    from ctypes import wintypes as w

    class Capacidades(ctypes.Structure):
        _fields_ = [("Sid", ctypes.c_void_p), ("Capacidades", ctypes.c_void_p), ("Cantidad", w.DWORD),
                    ("Reservado", w.DWORD)]

    class SidYAtributos(ctypes.Structure):
        _fields_ = [("Sid", ctypes.c_void_p), ("Atributos", w.DWORD)]

    class Inicio(ctypes.Structure):
        _fields_ = [("cb", w.DWORD), ("a", w.LPWSTR), ("b", w.LPWSTR), ("c", w.LPWSTR)] + [
            (n, w.DWORD) for n in ("x", "y", "ancho", "alto", "cols", "filas", "relleno", "banderas")] + [
            ("mostrar", w.WORD), ("r2", w.WORD), ("r2p", ctypes.c_void_p), ("entrada", w.HANDLE),
            ("salida", w.HANDLE), ("error", w.HANDLE), ("lista", ctypes.c_void_p)]

    class InfoProceso(ctypes.Structure):
        _fields_ = [("proceso", w.HANDLE), ("hilo", w.HANDLE), ("pid", w.DWORD), ("tid", w.DWORD)]

    class Seguridad(ctypes.Structure):
        _fields_ = [("tam", w.DWORD), ("descriptor", ctypes.c_void_p), ("heredar", w.BOOL)]

    class Administrado(ctypes.Structure):                  # TRUSTEE_W
        _fields_ = [("multiple", ctypes.c_void_p), ("operacion", ctypes.c_int), ("forma", ctypes.c_int),
                    ("tipo", ctypes.c_int), ("nombre", ctypes.c_void_p)]

    class Acceso(ctypes.Structure):                        # EXPLICIT_ACCESS_W
        _fields_ = [("permisos", w.DWORD), ("modo", ctypes.c_int), ("herencia", w.DWORD),
                    ("sujeto", Administrado)]

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    adv = ctypes.WinDLL("advapi32", use_last_error=True)
    ue = ctypes.WinDLL("userenv", use_last_error=True)
    kb = ctypes.WinDLL("kernelbase", use_last_error=True)
    P, H, D, V = ctypes.POINTER, w.HANDLE, w.DWORD, ctypes.c_void_p
    k32.CreatePipe.argtypes = [P(H), P(H), P(Seguridad), D]
    k32.CreateFileW.argtypes = [w.LPCWSTR, D, D, P(Seguridad), D, D, H]
    k32.CreateFileW.restype = H
    k32.SetHandleInformation.argtypes = [H, D, D]
    k32.InitializeProcThreadAttributeList.argtypes = [V, D, D, P(ctypes.c_size_t)]
    k32.UpdateProcThreadAttribute.argtypes = [V, D, ctypes.c_size_t, V, ctypes.c_size_t, V, V]
    k32.DeleteProcThreadAttributeList.argtypes = [V]
    k32.CreateProcessW.argtypes = [w.LPCWSTR, w.LPWSTR, V, V, w.BOOL, D, V, w.LPCWSTR, P(Inicio), P(InfoProceso)]
    k32.CloseHandle.argtypes = [H]
    k32.WaitForSingleObject.argtypes = [H, D]
    k32.CreateMutexW.argtypes = [V, w.BOOL, w.LPCWSTR]
    k32.CreateMutexW.restype = H
    k32.ReleaseMutex.argtypes = [H]
    k32.GetExitCodeProcess.argtypes = [H, P(D)]
    k32.TerminateProcess.argtypes = [H, w.UINT]
    k32.LocalFree.argtypes = [V]
    adv.OpenProcessToken.argtypes = [H, D, P(H)]
    adv.GetTokenInformation.argtypes = [H, ctypes.c_int, V, D, P(D)]
    adv.GetNamedSecurityInfoW.argtypes = [w.LPCWSTR, ctypes.c_int, D, V, V, P(V), V, P(V)]
    adv.SetNamedSecurityInfoW.argtypes = [w.LPCWSTR, ctypes.c_int, D, V, V, V, V]
    adv.SetEntriesInAclW.argtypes = [w.ULONG, P(Acceso), V, P(V)]
    adv.BuildTrusteeWithSidW.argtypes = [P(Administrado), V]
    adv.EqualSid.argtypes = [V, V]
    adv.GetAclInformation.argtypes = [V, V, D, ctypes.c_int]
    adv.GetAce.argtypes = [V, D, P(V)]
    adv.GetLengthSid.argtypes = [V]
    adv.ConvertStringSidToSidW.argtypes = [w.LPCWSTR, P(V)]
    adv.FreeSid.argtypes = [V]
    ue.CreateAppContainerProfile.argtypes = [w.LPCWSTR, w.LPCWSTR, w.LPCWSTR, V, D, P(V)]
    ue.DeriveAppContainerSidFromAppContainerName.argtypes = [w.LPCWSTR, P(V)]
    ue.DeleteAppContainerProfile.argtypes = [w.LPCWSTR]
    PP = P(P(V))
    kb.DeriveCapabilitySidsFromName.argtypes = [w.LPCWSTR, PP, P(D), PP, P(D)]
    return SimpleNamespace(w=w, k32=k32, adv=adv, ue=ue, kb=kb, Capacidades=Capacidades, SidYAtributos=SidYAtributos,
                           Inicio=Inicio, InfoProceso=InfoProceso, Seguridad=Seguridad, Administrado=Administrado,
                           Acceso=Acceso)


class ErrorAislamiento(OSError):
    """Fallo del aislamiento con mensaje propio, corto y en español (nunca el texto crudo de Windows)."""


# Faltan recursos: disco lleno (39, 112), cuota (1816) o memoria (8, 14, 1450, 1455)
_SIN_RECURSOS = (8, 14, 39, 112, 1450, 1455, 1816)


def _error(mensaje, codigo):
    """B-1651: si faltan recursos lleva `errno`, como un error de Python: no es Windows diciendo que no puede aislar."""
    error = ErrorAislamiento(mensaje)
    if codigo in _SIN_RECURSOS:
        error.errno = errno.EAGAIN
    return error


def _fallo(que):
    codigo = ctypes.get_last_error()
    return _error(f"No se pudo {que} (error {codigo}): el motor no se lanza sin su aislamiento", codigo)


def de_motor(plugin):
    """El `plugin` con que un motor `.omplugin` pide `preparar` y `lanzar`: su perfil no es el de la rueda del mismo id."""
    return None if plugin is None else _MARCA_NATIVO + plugin


def nombre_perfil(plugin=None):
    """B-1306: el perfil de un plugin es solo suyo, así el plugin A confinado no ve la carpeta de trabajo ni los archivos
    del B (cada perfil tiene su SID y los permisos se dan a ese SID). `de_motor(id)`: el de su motor nativo. Sin
    `plugin`: el de la prueba de arranque."""
    if plugin is None:
        return NOMBRE_PERFIL
    prefijo = PREFIJO_PERFIL
    if isinstance(plugin, str) and plugin.startswith(_MARCA_NATIVO):
        prefijo, plugin = PREFIJO_NATIVO, plugin.removeprefix(_MARCA_NATIVO)
    if not isinstance(plugin, str) or not _ID_PLUGIN.match(plugin):
        raise ErrorAislamiento("El nombre del plugin no sirve para su perfil de aislamiento: el motor no se lanza")
    return prefijo + plugin


_SIDS = {}                              # nombre del perfil → SID, mientras el perfil exista
_CERROJO_PERFILES = threading.Lock()    # B-1632: crear y borrar un perfil, y recordar o olvidar su SID, de a uno


def _sid_de(nombre):
    """SID del perfil `nombre`. Se crea una vez por usuario de Windows; solo `borrar_perfil` lo quita (y lo olvida)."""
    with _CERROJO_PERFILES:
        if nombre not in _SIDS:
            _SIDS[nombre] = _crear_sid(nombre)
        return _SIDS[nombre]


def _crear_sid(nombre):
    a = _api()
    psid = ctypes.c_void_p()
    hr = a.ue.CreateAppContainerProfile(nombre, nombre, "Plugins de OmniCAD", None, 0,
                                        ctypes.byref(psid)) & 0xFFFFFFFF
    if hr == _YA_EXISTE:
        hr = a.ue.DeriveAppContainerSidFromAppContainerName(nombre, ctypes.byref(psid)) & 0xFFFFFFFF
    if hr:
        raise _error(f"No se pudo crear el perfil del aislamiento (0x{hr:08X}): el motor no se lanza sin él", hr & 0xFFFF)
    try:
        largo = a.adv.GetLengthSid(psid)
        return ctypes.create_string_buffer(ctypes.string_at(psid, largo), largo)
    finally:
        a.adv.FreeSid(psid)


def sid_perfil(plugin=None):
    return _sid_de(nombre_perfil(plugin))


def _sujeto(a, plugin):
    sujeto = a.Administrado()
    a.adv.BuildTrusteeWithSidW(ctypes.byref(sujeto), ctypes.cast(sid_perfil(plugin), ctypes.c_void_p))
    return sujeto


_CONCEDIDOS = set()      # (ruta, permisos) ya puestos en esta sesión: no se vuelve a recorrer el paquete entero


def _ya_concedido(a, dacl, permisos, sid):
    """¿El DACL ya trae una entrada de «permitir» para `sid` con estos permisos, que valga para esto mismo (no solo para
    lo que hereda)? Poner la misma entrada del perfil otra vez recorre todo el árbol (el intérprete y el venv de un plugin .whl son decenas de segundos en cada arranque)."""
    if not dacl:
        return False
    cuenta = (a.w.DWORD * 3)()                                  # ACL_SIZE_INFORMATION: AceCount, bytes en uso, libres
    if not a.adv.GetAclInformation(dacl, cuenta, ctypes.sizeof(cuenta), 2):
        return False
    for i in range(cuenta[0]):
        ace = ctypes.c_void_p()
        if not a.adv.GetAce(dacl, i, ctypes.byref(ace)):
            continue
        tipo, mascara = ctypes.c_ubyte.from_address(ace.value).value, ctypes.c_uint32.from_address(ace.value + 4).value
        banderas = ctypes.c_ubyte.from_address(ace.value + 1).value
        if (tipo == 0 and not banderas & _SOLO_HEREDAR and mascara & permisos == permisos     # ACCESS_ALLOWED_ACE
                and a.adv.EqualSid(ace.value + 8, sid)):
            return True
    return False


def _abierto_a_los_restringidos(a, dacl, permisos):
    """B-2141: ¿un LPAC ya puede con `permisos` sin tocar nada? Program Files se lo da a todos los paquetes restringidos
    (S-1-15-2-1 no sirve: el LPAC lo dejó afuera)."""
    sid = ctypes.c_void_p()
    if not a.adv.ConvertStringSidToSidW(_TODOS_LOS_RESTRINGIDOS, ctypes.byref(sid)):
        return False
    try:
        return _ya_concedido(a, dacl, permisos, sid)
    finally:
        a.k32.LocalFree(sid)


@contextlib.contextmanager
def _de_a_uno(a):
    """Candado de Windows (vale entre hilos y entre la app, la CLI y el MCP) para leer y reescribir un DACL. B-2105: los
    plugins arrancan a la vez y comparten el intérprete y el código; sin esto el último en escribir borraba el permiso
    de otro, que no podía importar nada («DLL load failed») hasta reabrir la app."""
    candado = a.k32.CreateMutexW(None, False, "Local\\OmniCAD-permisos")
    if not candado:
        raise ErrorAislamiento("No se pudieron preparar los permisos de la carpeta del motor")
    try:
        a.k32.WaitForSingleObject(candado, 0xFFFFFFFF)      # también si el dueño anterior murió (queda «abandonado»)
        try:
            yield
        finally:
            a.k32.ReleaseMutex(candado)
    finally:
        a.k32.CloseHandle(candado)


def _dar_permiso(ruta, permisos, plugin=None):
    """Suma al DACL de `ruta` una entrada solo para el SID del perfil, heredable a lo que contiene (el sistema la
    propaga a los archivos que ya hay). No agrega entradas para «todas las aplicaciones» ni para Todos. No se saltea por
    los derechos efectivos: cuentan «Todos» y el AppContainer no los respeta. B-2141: sin permiso para cambiar el DACL
    (instalada para todos, sin administrador) alcanza con que la lectura ya esté dada a los paquetes restringidos."""
    a = _api()
    clave = (str(ruta), permisos, plugin)
    if clave in _CONCEDIDOS and Path(ruta).is_dir():    # un archivo (la rueda de un plugin) se reemplaza en el lugar: no se recuerda
        return
    ruta, dacl, descriptor, nuevo = str(ruta), ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p()
    with _de_a_uno(a):
        if a.adv.GetNamedSecurityInfoW(ruta, 1, 4, None, None, ctypes.byref(dacl), None, ctypes.byref(descriptor)):
            raise ErrorAislamiento("No se pudieron leer los permisos de la carpeta del motor")
        try:
            if _ya_concedido(a, dacl, permisos, ctypes.cast(sid_perfil(plugin), ctypes.c_void_p)):
                _CONCEDIDOS.add(clave)
                return
            acceso = a.Acceso(permisos, 1, 3, _sujeto(a, plugin))   # GRANT_ACCESS, OBJECT_INHERIT|CONTAINER_INHERIT
            if a.adv.SetEntriesInAclW(1, ctypes.byref(acceso), dacl, ctypes.byref(nuevo)):
                raise ErrorAislamiento("No se pudieron preparar los permisos de la carpeta del motor")
            error = a.adv.SetNamedSecurityInfoW(ruta, 1, 4, None, None, nuevo, None)
            if error and not (error == _ACCESO_DENEGADO and permisos == _LEER_EJECUTAR
                              and _abierto_a_los_restringidos(a, dacl, permisos)):
                raise ErrorAislamiento("No se pudieron conceder los permisos de la carpeta del motor")
            _CONCEDIDOS.add(clave)
        finally:
            for puntero in (descriptor, nuevo):
                if puntero:
                    a.k32.LocalFree(puntero)


def permitir_archivo(ruta, escribir, plugin=None):
    """B-1220: el archivo que la persona eligió para un plugin: leerlo o, con `escribir`, escribirlo. El perfil no puede
    crear en la carpeta de la persona, así que un archivo nuevo se crea vacío acá (uno que existe no se pisa; devuelve
    True si lo creó). Solo esa ruta: el resto de la carpeta sigue cerrado. El permiso es del perfil de `plugin` (el de la
    prueba de arranque sin él) y no se retira: lo que la persona eligió queda abierto a ese plugin."""
    ruta = Path(ruta)
    creado = escribir and not ruta.exists()
    if creado:
        ruta.touch()
    _dar_permiso(ruta, _MODIFICAR if escribir else _LEER_EJECUTAR, plugin)
    return creado


def carpeta_temporal(trabajo, plugin=None):
    """El sistema pone TEMP/TMP de un AppContainer en `%LOCALAPPDATA%\\Packages\\<perfil>\\AC\\Temp` y no la crea:
    LOCALAPPDATA apunta a la carpeta del trabajo, así que lo que el motor escribe cuenta para su tope de disco."""
    return Path(trabajo) / "Packages" / nombre_perfil(plugin).lower() / "AC" / "Temp"


def borrar_perfil(plugin):
    """B-1319: al desinstalar un plugin, quita del registro del usuario su perfil (`plugin`: el id de la rueda o
    `de_motor(id)`) y lo que recordaba de él. No lanza: un perfil que sobra no frena la desinstalación. Los permisos que el
    perfil dejó en archivos que la persona eligió siguen en esos archivos: el SID sale del nombre y un plugin nuevo con el
    mismo id lo vuelve a tener (pendiente: anotarlos para retirarlos)."""
    if sys.platform != "win32":
        return
    try:
        nombre = nombre_perfil(plugin)
    except ErrorAislamiento:
        return
    with _CERROJO_PERFILES:      # un arranque que pide el SID espera a que el perfil esté borrado Y olvidado: nunca recibe el viejo
        _api().ue.DeleteAppContainerProfile(nombre)      # sin perfil devuelve un error que no importa: ya no está
        _SIDS.pop(nombre, None)
    _CONCEDIDOS.difference_update([c for c in tuple(_CONCEDIDOS) if c[2] == plugin])


def preparar(paquete, trabajo, *otras_lecturas, plugin=None):
    """Concede lo mínimo (paquete y `otras_lecturas`: leer y ejecutar; trabajo: leer y escribir) y crea la carpeta temporal."""
    for ruta in (paquete, *otras_lecturas):
        _dar_permiso(ruta, _LEER_EJECUTAR, plugin)
    _dar_permiso(trabajo, _MODIFICAR, plugin)
    carpeta_temporal(trabajo, plugin).mkdir(parents=True, exist_ok=True)   # hereda el permiso de la carpeta del trabajo


class ProcesoContenedor:
    """Lo que `_Ejecucion` usa de un `subprocess.Popen`: `stdout`, `poll`, `wait`, `kill`, `returncode` y `_handle`."""

    def __init__(self, handle, pid, salida, entrada=None, errores=None):
        self._handle, self.pid, self.stdout, self.returncode = handle, pid, salida, None
        self.stdin, self.stderr = entrada, errores           # solo con `tuberias=True`

    def poll(self):
        if self.returncode is None and self._handle is not None:
            a = _api()
            if a.k32.WaitForSingleObject(self._handle, 0) == 0:
                codigo = a.w.DWORD()
                a.k32.GetExitCodeProcess(self._handle, ctypes.byref(codigo))
                self.returncode = codigo.value
        return self.returncode

    def wait(self, timeout=None):
        if self.returncode is None and self._handle is not None:
            if _api().k32.WaitForSingleObject(self._handle, 0xFFFFFFFF if timeout is None else int(timeout * 1000)) == 0x102:
                raise subprocess.TimeoutExpired(self.pid, timeout)
        return self.poll()

    def kill(self):
        if self.returncode is None and self._handle is not None:
            _api().k32.TerminateProcess(self._handle, 1)

    def cerrar(self):
        self.poll()
        if self._handle is not None:
            _api().k32.CloseHandle(self._handle)
            self._handle = None


def _info_token(a, token, clase):
    tamano = a.w.DWORD()
    a.adv.GetTokenInformation(token, clase, None, 0, ctypes.byref(tamano))
    datos = ctypes.create_string_buffer(max(tamano.value, 4))
    if not a.adv.GetTokenInformation(token, clase, datos, len(datos), ctypes.byref(tamano)):
        raise _fallo("leer el token del motor")
    return datos


def _comprobar_token(a, proceso, capacidades, plugin=None):
    """Antes de que el motor corra una sola instrucción: AppContainer, LPAC, SID del perfil y capacidades exactas."""
    token = a.w.HANDLE()
    if not a.adv.OpenProcessToken(proceso, 8, ctypes.byref(token)):         # TOKEN_QUERY
        raise _fallo("abrir el token del motor")
    try:
        es_ac = ctypes.c_ulong.from_buffer(_info_token(a, token, _TOKEN_ES_APPCONTAINER)).value
        # shortcut: busca la marca en los bytes del atributo en vez de recorrer la estructura; si hace falta más, parsearla.
        es_lpac = _MARCA_LPAC in _info_token(a, token, _TOKEN_ATRIBUTOS).raw
        datos_sid = _info_token(a, token, _TOKEN_SID_APPCONTAINER)      # el SID vive dentro de este búfer
        sid = ctypes.c_void_p.from_buffer(datos_sid).value
        cantidad = ctypes.c_ulong.from_buffer(_info_token(a, token, _TOKEN_CAPACIDADES)).value
        if (es_ac != 1 or not es_lpac or not sid or cantidad != len(capacidades)
                or not a.adv.EqualSid(sid, ctypes.cast(sid_perfil(plugin), ctypes.c_void_p))):
            raise ErrorAislamiento("El token del motor no es el aislado: el motor no se lanza")
    finally:
        a.k32.CloseHandle(token)


def _bloque_entorno(entorno):
    if any("\0" in str(k) + str(v) or "=" in str(k) for k, v in entorno.items()):
        raise ValueError("Entorno del motor inválido")
    texto = "".join(f"{k}={v}\0" for k, v in sorted(entorno.items(), key=lambda i: i[0].upper())) + "\0"
    return ctypes.create_unicode_buffer(texto, len(texto))


def lanzar(argv, carpeta, entorno, capacidades=(), tuberias=False, plugin=None):
    """Crea el proceso SUSPENDIDO dentro del AppContainer de bajos privilegios y comprueba su token. Quien llama lo
    mete en el Job y lo reanuda. `capacidades`: nombres de capacidades del sistema (`CAPACIDAD_PYTHON`, y
    `CAPACIDAD_RED` si la persona aprobó la red de un plugin .whl). `tuberias`: entrada y errores también por tubería
    (P-521: el anfitrión de un plugin conversa por stdin/stdout y lee sus errores aparte); sin ellas, NUL y errores a la salida."""
    a = _api()
    w, k32 = a.w, a.k32
    carpeta = str(carpeta)
    entorno = {**entorno, "LOCALAPPDATA": carpeta}          # sin esta variable CreateProcess falla con el error 203
    sid, lista, creados = ctypes.cast(sid_perfil(plugin), ctypes.c_void_p), None, []
    cuerpos, reservas = [], []                               # memoria que Windows lee hasta CreateProcess
    try:
        seg = a.Seguridad(ctypes.sizeof(a.Seguridad), None, True)
        leer, escribir = w.HANDLE(), w.HANDLE()
        if not k32.CreatePipe(ctypes.byref(leer), ctypes.byref(escribir), ctypes.byref(seg), 0):
            raise _fallo("crear la salida del motor")
        creados += [leer, escribir]
        k32.SetHandleInformation(leer, 1, 0)                 # el motor no hereda el extremo de lectura
        nulo = k32.CreateFileW("NUL", 0x80000000, 3, ctypes.byref(seg), 3, 0, None)
        if nulo in (None, w.HANDLE(-1).value):
            raise _fallo("abrir la entrada vacía del motor")
        creados.append(w.HANDLE(nulo))
        entrada, errores = w.HANDLE(nulo), escribir          # lo que el motor recibe como stdin y stderr
        if tuberias:
            leer_e, escribir_e, leer_i, escribir_i = w.HANDLE(), w.HANDLE(), w.HANDLE(), w.HANDLE()
            for par in ((leer_e, escribir_e), (leer_i, escribir_i)):
                if not k32.CreatePipe(ctypes.byref(par[0]), ctypes.byref(par[1]), ctypes.byref(seg), 0):
                    raise _fallo("crear los canales del plugin")
                creados += list(par)
            k32.SetHandleInformation(leer_e, 1, 0)           # el plugin no hereda los extremos del anfitrión
            k32.SetHandleInformation(escribir_i, 1, 0)
            entrada, errores = leer_i, escribir_e
        tam = ctypes.c_size_t(0)
        k32.InitializeProcThreadAttributeList(None, 3, 0, ctypes.byref(tam))
        lista = ctypes.create_string_buffer(tam.value)
        if not k32.InitializeProcThreadAttributeList(lista, 3, 0, ctypes.byref(tam)):
            raise _fallo("preparar los atributos del motor")
        ids = []
        for nombre in capacidades:
            grupos, sids = ctypes.POINTER(ctypes.c_void_p)(), ctypes.POINTER(ctypes.c_void_p)()
            n_grupos, n_sids = w.DWORD(), w.DWORD()
            if not a.kb.DeriveCapabilitySidsFromName(nombre, ctypes.byref(grupos), ctypes.byref(n_grupos),
                                                     ctypes.byref(sids), ctypes.byref(n_sids)) or n_sids.value != 1:
                raise _fallo("obtener la capacidad del motor")
            ids.append(sids[0])
            reservas += [(grupos, n_grupos.value), (sids, n_sids.value)]
        entradas = (a.SidYAtributos * max(1, len(ids)))(*[a.SidYAtributos(i, 4) for i in ids])   # SE_GROUP_ENABLED
        seguridad = a.Capacidades(sid, ctypes.cast(entradas, ctypes.c_void_p) if ids else None, len(ids), 0)
        unicos = list(dict.fromkeys(h.value for h in (escribir, entrada, errores)))   # un handle repetido da el error 87
        heredados = (w.HANDLE * len(unicos))(*unicos)
        cuerpos += [entradas, seguridad, heredados]
        directiva = w.DWORD(1)                              # PROCESS_CREATION_ALL_APPLICATION_PACKAGES_OPT_OUT = LPAC
        for atributo, valor, tamano in ((_ATRIBUTO_CAPACIDADES, seguridad, ctypes.sizeof(seguridad)),
                                        (_ATRIBUTO_SIN_TODOS_LOS_PAQUETES, directiva, 4),
                                        (_ATRIBUTO_HANDLES, heredados, ctypes.sizeof(heredados))):
            cuerpos.append(valor)
            if not k32.UpdateProcThreadAttribute(lista, 0, atributo, ctypes.byref(valor) if atributo != _ATRIBUTO_HANDLES
                                                 else valor, tamano, None, None):
                raise _fallo("poner los atributos de aislamiento")
        inicio = a.Inicio()
        inicio.cb, inicio.banderas = ctypes.sizeof(a.Inicio), 0x100            # STARTF_USESTDHANDLES
        inicio.entrada, inicio.salida, inicio.error = entrada, escribir, errores
        inicio.lista = ctypes.cast(lista, ctypes.c_void_p)
        linea, bloque, info = ctypes.create_unicode_buffer(subprocess.list2cmdline([str(p) for p in argv])), \
            _bloque_entorno(entorno), a.InfoProceso()
        if not k32.CreateProcessW(str(argv[0]), linea, None, None, True,
                                  _EXTENDIDO | _SUSPENDIDO | _ENTORNO_UNICODE | _SIN_VENTANA, bloque, carpeta,
                                  ctypes.byref(inicio), ctypes.byref(info)):
            raise _fallo("crear el proceso aislado del motor")
        k32.CloseHandle(info.hilo)                           # NtResumeProcess reanuda todos los hilos
        try:                                                 # cualquier fallo desde acá mata al proceso suspendido
            _comprobar_token(a, info.proceso, capacidades, plugin)
            import msvcrt

            for extremo in (escribir, *((leer_i, escribir_e) if tuberias else ())):
                k32.CloseHandle(extremo)                     # solo el motor escribe (así se ve el final de la salida) y lee
                creados.remove(extremo)

            def abrir(handle, modo, bandera):
                descriptor = msvcrt.open_osfhandle(handle.value, bandera)
                creados.remove(handle)                       # desde acá el handle es del descriptor
                try:
                    return os.fdopen(descriptor, modo)
                except BaseException:
                    os.close(descriptor)
                    raise

            salida = abrir(leer, "rb", os.O_RDONLY)
            entrada_pipe = abrir(escribir_i, "wb", 0) if tuberias else None
            errores_pipe = abrir(leer_e, "rb", os.O_RDONLY) if tuberias else None
        except BaseException:
            k32.TerminateProcess(info.proceso, 1)
            k32.CloseHandle(info.proceso)
            raise
        return ProcesoContenedor(info.proceso, info.pid, salida, entrada_pipe, errores_pipe)
    finally:
        if lista is not None:
            k32.DeleteProcThreadAttributeList(lista)
        for matriz, cantidad in reservas:                    # DeriveCapabilitySidsFromName los reservó con LocalAlloc
            for i in range(cantidad):
                k32.LocalFree(matriz[i])
            k32.LocalFree(ctypes.cast(matriz, ctypes.c_void_p))
        for handle in creados:
            k32.CloseHandle(handle)


def comprobar():
    """Prueba real del aislamiento sin ejecutar ningún motor: crea el perfil, concede permisos a carpetas
    temporales, crea el proceso (un ejecutable del sistema) suspendido, comprueba su token y lo termina sin
    reanudarlo. `OSError` si algo de esto no se puede: con `errno` si es del disco o de los permisos de las carpetas
    (B-1651: no dice nada de Windows), sin él si Windows no puede aislar."""
    if sys.platform != "win32":
        raise ErrorAislamiento("Solo en Windows")
    import tempfile

    from . import carpeta_datos

    datos = carpeta_datos()
    datos.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="omnicad-aislamiento-", dir=datos) as temporal:
        paquete, trabajo = Path(temporal) / "paquete", Path(temporal) / "trabajo"
        paquete.mkdir()
        trabajo.mkdir()
        sid_perfil()                        # lo que falle acá lo dice Windows; desde `preparar`, las carpetas
        try:
            preparar(paquete, trabajo)
        except ErrorAislamiento as exc:     # no se pudieron poner los permisos
            raise PermissionError(errno.EACCES, str(exc)) from exc
        sistema = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "cmd.exe"
        proceso = lanzar([str(sistema)], trabajo, {"SystemRoot": os.environ.get("SystemRoot", r"C:\Windows")})
        try:
            proceso.kill()
            proceso.wait()
        finally:
            proceso.stdout.close()
            proceso.cerrar()
