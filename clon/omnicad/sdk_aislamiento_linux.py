"""Lanzador de confianza x86-64: se ejecuta en namespaces antes del motor.

Fuentes: man7.org/linux/man-pages/man7/user_namespaces.7.html,
mount_namespaces(7), chroot(2), seccomp(2) y asm/unistd_64.h.
No importar el SDK ni cargar código del paquete antes de cerrar la raíz.
"""
import ctypes as C
import errno
import os
import re
import socket
import stat
import sys
from pathlib import Path

_LIBC = C.CDLL(None, use_errno=True)
_LIBC.mount.argtypes = [C.c_char_p, C.c_char_p, C.c_char_p, C.c_ulong, C.c_char_p]
_LIBC.mount.restype = C.c_int
_RO, _NOSUID, _NODEV, _NOEXEC, _REMOUNT, _BIND, _REC, _PRIVATE = 1, 2, 4, 8, 32, 4096, 16384, 1 << 18
_ETAPA = "argumentos"      # B-1632: dónde estaba el lanzador cuando falló; sale en el mensaje, junto con el errno


def _exigir(resultado):
    if resultado != 0:
        raise OSError(C.get_errno(), "Control de aislamiento rechazado")


def _montar(origen, destino, tipo=None, banderas=0, opciones=None):
    def bytes_ruta(ruta):
        return None if ruta is None else os.fsencode(ruta)

    _exigir(_LIBC.mount(bytes_ruta(origen), bytes_ruta(destino), bytes_ruta(tipo), banderas, bytes_ruta(opciones)))


def _enlazar(origen, destino, banderas, archivo=False):
    destino.parent.mkdir(parents=True, exist_ok=True)
    if archivo:
        destino.touch(exist_ok=False)
    else:
        destino.mkdir(exist_ok=True)
    # No recursivo: no copiar submontajes del anfitrión.
    _montar(origen, destino, banderas=_BIND)
    _montar(None, destino, banderas=_BIND | _REMOUNT | banderas)


_RESERVADAS = ("/", "/proc", "/dev", "/paquete", "/trabajo", "/sys")


def _rutas_lectura(texto):
    """P-521: rutas absolutas que el anfitrión de un plugin Python lee (intérprete, su biblioteca, el código de OmniCAD
    y la rueda). Las pone OmniCAD, nunca el plugin; igual se validan acá porque este lanzador es el último filtro."""
    rutas = texto.split(":") if texto else []
    if len(rutas) > 16 or len(set(rutas)) != len(rutas):
        raise ValueError("Rutas de lectura inválidas")
    for ruta in rutas:
        partes = ruta.split("/")
        if (not re.fullmatch(r"/[A-Za-z0-9_.+@=, -]+(/[A-Za-z0-9_.+@=, -]+)*", ruta) or ".." in partes
                or any(ruta == r or ruta.startswith(r + "/") for r in _RESERVADAS[1:]) or not Path(ruta).exists()):
            raise ValueError("Rutas de lectura inválidas")
    return sorted(rutas, key=len)                      # primero la carpeta madre, después lo que cuelga de ella


def _raiz(paquete, trabajo, lectura=()):
    # B-2295: la raíz no va en la carpeta de trabajo (la comparten los arranques del mismo plugin y el plugin la escribe): el
    # tmpfs se monta sobre `/sys`, de root y nunca origen de un montaje; solo cambia en este espacio de montajes.
    if os.path.lexists(trabajo / ".aislamiento"):       # lo que el plugin deje ahí se sigue rechazando (B-1631)
        raise OSError(errno.EEXIST, "«.aislamiento» ocupada")
    raiz = Path("/sys")
    _montar(None, "/", banderas=_REC | _PRIVATE)
    _montar("tmpfs", raiz, "tmpfs", _NOSUID | _NODEV, "size=16m,mode=755")
    # Solo ABI de bibliotecas del sistema Debian/Ubuntu x86-64; no /usr, /etc ni /home.
    for ruta in ("/lib/x86_64-linux-gnu", "/usr/lib/x86_64-linux-gnu", "/lib64"):
        origen = Path(ruta)
        if not origen.is_dir():
            raise OSError("Bibliotecas del sistema no disponibles")
        _enlazar(origen, raiz / ruta.lstrip("/"), _RO | _NOSUID | _NODEV)
    _enlazar(paquete, raiz / "paquete", _RO | _NOSUID | _NODEV)
    _enlazar(trabajo, raiz / "trabajo", _NOSUID | _NODEV | _NOEXEC)
    for ruta in lectura:                               # solo lectura y en la misma ruta: el intérprete las encuentra donde esperan
        origen = Path(ruta)
        if not (raiz / ruta.lstrip("/")).exists():
            _enlazar(origen, raiz / ruta.lstrip("/"), _RO | _NOSUID | _NODEV, archivo=origen.is_file())
    _enlazar("/dev/null", raiz / "dev/null", _NOSUID | _NOEXEC, archivo=True)
    (raiz / "proc").mkdir()
    try:
        _montar("proc", raiz / "proc", "proc", _RO | _NOSUID | _NODEV | _NOEXEC, "subset=pid")
    except OSError as exc:
        if exc.errno not in (errno.EPERM, errno.EACCES, errno.EINVAL):
            raise
        # Sin proc es más restrictivo; nunca montar el proc del anfitrión.
        (raiz / "proc").rmdir()
    _montar(None, raiz, banderas=_REMOUNT | _RO | _NOSUID | _NODEV | _NOEXEC)
    # No conservar cwd ni descriptores hacia la raíz anterior.
    for fd in os.listdir("/proc/self/fd"):
        if int(fd) > 2:
            try:
                os.close(int(fd))
            except OSError as exc:
                if exc.errno != errno.EBADF:
                    raise
    os.chroot(raiz)
    os.chdir("/trabajo")


class _CapCabecera(C.Structure):
    _fields_ = [("version", C.c_uint32), ("pid", C.c_int)]


class _CapDatos(C.Structure):
    _fields_ = [("efectivas", C.c_uint32), ("permitidas", C.c_uint32), ("heredables", C.c_uint32)]


def _sin_privilegios():
    # Impedir recuperarlas en exec; la lista de bounding se vacía antes de capset.
    _exigir(_LIBC.prctl(38, 1, 0, 0, 0))  # PR_SET_NO_NEW_PRIVS
    for cap in range(64):
        resultado = _LIBC.prctl(24, cap, 0, 0, 0)  # PR_CAPBSET_DROP
        if resultado and C.get_errno() != errno.EINVAL:
            _exigir(resultado)
    cabecera = _CapCabecera(0x20080522, 0)
    _exigir(_LIBC.capset(C.byref(cabecera), C.byref((_CapDatos * 2)())))
    actuales = (_CapDatos * 2)()
    _exigir(_LIBC.capget(C.byref(cabecera), C.byref(actuales)))
    if any(c.efectivas or c.permitidas or c.heredables for c in actuales):
        raise OSError("Quedaron capacidades")


class _Filtro(C.Structure):
    _fields_ = [("code", C.c_ushort), ("jt", C.c_ubyte), ("jf", C.c_ubyte), ("k", C.c_uint32)]


class _Programa(C.Structure):
    _fields_ = [("len", C.c_ushort), ("filter", C.POINTER(_Filtro))]


# Lista positiva ABI Linux x86-64. Sin sockets, io_uring, ptrace, namespaces,
# montaje, dispositivos nuevos, handles de archivo ni acceso a otros procesos.
# E/S, memoria, señales, reloj, archivos, ejecución, hilos y procesos del PID namespace.
# 191 (getxattr, solo lectura): sin ella no arranca la app instalada, que la usa sobre su propio ejecutable (B-2430).
_PERMITIDAS = (
    0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24,
    25, 26, 27, 28, 32, 33, 34, 35, 36, 37, 38, 39, 40, 57, 58, 59, 60, 61, 62, 63,
    72, 73, 74, 75, 76, 77, 78, 79, 80, 81, 82, 83, 84, 85, 86, 87, 88, 89, 90, 91, 92, 93, 94, 95,
    96, 97, 98, 99, 100, 102, 104, 107, 108, 110, 111, 115, 118, 120, 121, 124, 127, 128, 129, 130,
    131, 137, 138, 157, 158, 160, 186, 187, 191, 201, 202, 203, 204, 217, 218, 219, 228, 229, 230, 231,
    232, 233, 234, 257, 258, 260, 262, 263, 264, 265, 266, 267, 268, 269, 270, 271,
    273, 274, 275, 276, 277, 278, 280, 281, 282, 283, 286, 287, 289, 290, 291, 292,
    293, 295, 296, 302, 306, 316, 318, 322, 326, 327, 328, 332, 334, 436, 437, 439,
)


def _seccomp():
    # No admitir otras ABI, incluido x32. clone3 -> ENOSYS para el fallback de libc.
    permitir, denegar = 0x7fff0000, 0x00050000 | errno.EPERM
    filtros = [(0x20, 0, 0, 4), (0x15, 1, 0, 0xc000003e), (0x06, 0, 0, 0x80000000),
               (0x20, 0, 0, 0), (0x15, 0, 1, 435), (0x06, 0, 0, 0x00050000 | errno.ENOSYS),
               (0x15, 0, 4, 56), (0x20, 0, 0, 16), (0x45, 0, 1, 0x7e020000),
               (0x06, 0, 0, denegar), (0x06, 0, 0, permitir)]
    for numero in _PERMITIDAS:
        filtros.extend(((0x15, 0, 1, numero), (0x06, 0, 0, permitir)))
    filtros.append((0x06, 0, 0, denegar))
    matriz = (_Filtro * len(filtros))(*(_Filtro(*f) for f in filtros))
    programa = _Programa(len(matriz), matriz)
    _exigir(_LIBC.prctl(22, 2, C.byref(programa), 0, 0))  # PR_SET_SECCOMP, FILTER


def _prueba(ajeno):
    if Path("/etc/passwd").exists() or Path("/home").exists() or Path("/sys").exists():
        raise OSError("Raíz aislada incorrecta")
    try:
        Path(ajeno).read_bytes()
    except OSError:
        pass
    else:
        raise OSError("Archivo ajeno visible")
    if Path("/paquete/prueba").read_bytes() != b"paquete":
        raise OSError("No se puede leer paquete")
    try:
        Path("/paquete/prueba").write_bytes(b"no")
    except OSError as exc:
        if exc.errno != errno.EROFS:
            raise
    else:
        raise OSError("Paquete escribible")
    for familia in (socket.AF_INET, socket.AF_INET6, socket.AF_UNIX):
        try:
            s = socket.socket(familia, socket.SOCK_STREAM)
        except OSError as exc:
            if exc.errno != errno.EPERM:
                raise
        else:
            s.close()
            raise OSError("Socket disponible")
    Path("/trabajo/prueba").write_bytes(b"trabajo")
    print("AISLAMIENTO_OK", flush=True)


def entorno_motor(comando, bibliotecas=(), pythonpath=None):
    """Solo se llama para execve después de cerrar la raíz y aplicar los controles."""
    entorno = {"PATH": str(Path(comando[0]).parent), "HOME": "/trabajo", "TMPDIR": "/trabajo", "LANG": "C.UTF-8"}
    if pythonpath is not None:                          # anfitrión de un plugin Python (P-521)
        _rutas_lectura(pythonpath)
        entorno.update(PYTHONPATH=pythonpath, PYTHONUNBUFFERED="1", PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8",
                       OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1",
                       MALLOC_ARENA_MAX="2")      # B-2569: cada hilo reservaba 64 MB del tope de memoria
    if bibliotecas:
        if (len(bibliotecas) > 16 or len(set(bibliotecas)) != len(bibliotecas)
                or not all(re.fullmatch(r"/paquete/(engines|libraries)/[A-Za-z0-9_. /-]+", r)
                           and all(p and p not in (".", "..") for p in r[1:].split("/")) for r in bibliotecas)):
            raise ValueError("Rutas de bibliotecas inválidas")
        entorno["LD_LIBRARY_PATH"] = ":".join(bibliotecas)
    return entorno


_CLONE_NEWNS, _CLONE_NEWUSER = 0x00020000, 0x10000000
_AT_FDCWD, _AT_EMPTY_PATH, _OPEN_TREE_CLONE = -100, 0x1000, 1
_SOLO_LECTURA, _SIN_SUID, _SIN_DEV, _SIN_EXEC = 1, 2, 4, 8        # MOUNT_ATTR_*


class _Atributos(C.Structure):
    _fields_ = [(n, C.c_uint64) for n in ("poner", "sacar", "propagacion", "userns")]


def _llamar(numero, *args):
    """Llamadas sin envoltorio en libc (x86-64): open_tree 428, move_mount 429, mount_setattr 442 (Linux 5.12)."""
    r = _LIBC.syscall(C.c_long(numero), *args)
    if r < 0:
        raise OSError(C.get_errno(), "Montaje rechazado")
    return r


def _montar_elegido(raiz, ruta, escribir):
    """El archivo `ruta` del anfitrión, y ninguno más, en la misma ruta dentro de la raíz `raiz` de un aislamiento vivo. El
    montaje nace aparte ya con sus banderas y recién entonces se pone en su lugar: uno de solo lectura no es escribible
    ni un instante. El destino se recorre sin seguir enlaces: el plugin no puede desviarlo."""
    partes = os.path.normpath(ruta).split("/")[1:]
    if not ruta.startswith("/") or not partes or partes[0] in {r.strip("/") for r in _RESERVADAS}:
        raise ValueError("Ruta no permitida")
    origen = os.open(ruta, os.O_PATH)                       # si lo elegido es un enlace, el archivo al que apunta
    carpeta = os.dup(raiz)
    abiertos = [origen]
    try:
        if not stat.S_ISREG(os.fstat(origen).st_mode):
            raise ValueError("No es un archivo")
        for parte in partes[:-1]:
            try:
                os.mkdir(parte, dir_fd=carpeta)
            except FileExistsError:
                pass
            siguiente = os.open(parte, os.O_PATH | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=carpeta)
            os.close(carpeta)
            carpeta = siguiente
        try:
            os.close(os.open(partes[-1], os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=carpeta))
        except FileExistsError:
            pass
        _LIBC.umount2(f"/proc/self/fd/{carpeta}/{partes[-1]}".encode("utf-8", "surrogateescape"), 2 | 8)   # el anterior: DETACH|NOFOLLOW
        destino = os.open(partes[-1], os.O_PATH | os.O_NOFOLLOW, dir_fd=carpeta)
        abiertos.append(destino)
        if not stat.S_ISREG(os.fstat(destino).st_mode):
            raise ValueError("Destino inválido")
        arbol = _llamar(428, C.c_int(origen), C.c_char_p(b""), C.c_uint(_OPEN_TREE_CLONE | _AT_EMPTY_PATH))
        abiertos.append(arbol)
        poner = _SIN_SUID | _SIN_DEV | _SIN_EXEC | (0 if escribir else _SOLO_LECTURA)
        atributos = _Atributos(poner, 0, 0, 0)
        _llamar(442, C.c_int(arbol), C.c_char_p(b""), C.c_uint(_AT_EMPTY_PATH), C.byref(atributos),
                C.c_size_t(C.sizeof(atributos)))
        _llamar(429, C.c_int(arbol), C.c_char_p(b""), C.c_int(destino), C.c_char_p(b""), C.c_uint(0x04 | 0x40))
    finally:
        for fd in (carpeta, *abiertos):
            os.close(fd)


def _abrir(argumentos):
    """`--abrir PID (r|w ruta)…` (B-2109): entra al aislamiento YA corriendo (PID = su `unshare`) y le monta los archivos
    que la persona eligió. Lo lanza OmniCAD, nunca el plugin."""
    pid = int(argumentos[0])
    hijo = int(Path(f"/proc/{pid}/task/{pid}/children").read_text().split()[0])
    raiz = os.open(f"/proc/{hijo}/root", os.O_PATH)          # antes de entrar: su raíz es el `chroot`
    espacios = [os.open(f"/proc/{hijo}/ns/{n}", os.O_RDONLY) for n in ("user", "mnt")]
    for fd, tipo in zip(espacios, (_CLONE_NEWUSER, _CLONE_NEWNS), strict=True):
        _exigir(_LIBC.setns(fd, tipo))
    banderas = _REMOUNT | _NOSUID | _NODEV | _NOEXEC
    _montar(None, f"/proc/self/fd/{raiz}", banderas=banderas)              # escribible solo mientras se crean los lugares
    fallos = []
    try:
        for modo, ruta in zip(argumentos[1::2], argumentos[2::2], strict=True):
            try:
                _montar_elegido(raiz, ruta, modo == "w")
            except (OSError, ValueError) as exc:
                fallos.append(f"{ruta}: {exc}")
    finally:
        _montar(None, f"/proc/self/fd/{raiz}", banderas=banderas | _RO)
    if fallos:
        raise ValueError("; ".join(fallos))


def principal():
    """`main` con el código 125 que espera el ejecutor; la app instalada entra por acá (`--lanzador-aislado`)."""
    if sys.argv[1:2] == ["--abrir"]:
        try:
            return _abrir(sys.argv[2:])
        except (OSError, ValueError, IndexError) as exc:
            print(f"{type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
            raise SystemExit(125) from None
    try:
        main()
    except (OSError, ValueError, IndexError) as exc:
        errno_ = f", errno {exc.errno} {errno.errorcode.get(exc.errno, '?')}" if isinstance(exc, OSError) and exc.errno else ""
        print(f"No disponible: aislamiento Linux ({_ETAPA}{errno_})", file=sys.stderr, flush=True)
        raise SystemExit(125) from None


def main():
    if sys.platform != "linux" or os.getuid() != 0 or os.getpid() != 1:
        raise OSError("Namespaces no aplicados")
    paquete, trabajo = map(Path, sys.argv[1:3])
    comando = sys.argv[3:]
    confirmar = bool(comando and comando[0] == "--confirmar")
    if confirmar:
        comando = comando[1:]
    opciones = {}
    while comando and comando[0] in ("--bibliotecas", "--lectura", "--pythonpath"):
        opciones[comando[0]], comando = comando[1], comando[2:]
    bibliotecas = opciones.get("--bibliotecas", "").split(":") if "--bibliotecas" in opciones else []
    lectura = _rutas_lectura(opciones.get("--lectura", ""))
    pythonpath = opciones.get("--pythonpath")
    global _ETAPA
    _ETAPA = "raíz"
    _raiz(paquete, trabajo, lectura)
    _ETAPA = "privilegios"
    _sin_privilegios()
    _ETAPA = "seccomp"
    _seccomp()
    if confirmar:
        print("AISLAMIENTO_PREPARADO", flush=True)
    _ETAPA = "ejecución"
    if not bibliotecas and len(comando) == 2 and comando[0] == "--probe":
        _prueba(comando[1])
    else:
        os.execve(comando[0], comando, entorno_motor(comando, bibliotecas, pythonpath))


if __name__ == "__main__":
    principal()
