"""P-271 y P-290: el motor corre con aislamiento real y límites del SO. Linux: espacios de nombres, sin reserva. Windows:
AppContainer de privilegios reducidos (LPAC) dentro del Job Object (`sdk_contenedor_windows`); si esta máquina no puede
aplicarlo, corre solo con el Job Object y se avisa que no hay aislamiento de red ni de archivos."""
import errno
import functools
import hashlib
import json
import logging
import os
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

from . import sdk_paquetes_nativos as paquetes
from .sdk_puertos_nativos import _es_enlace

_LOG = logging.getLogger(__name__)

SIN_WINDOWS = "No disponible: AppContainer sin verificar"           # un paquete Windows en otro sistema
SIN_APPCONTAINER = "No disponible: aislamiento Windows"             # el aislamiento falló al lanzar el motor
AVISO_WINDOWS = "Sin aislamiento de red ni de archivos en Windows"  # solo con el Job Object
SIN_LINUX = "No disponible: aislamiento Linux"
# Causas que se pueden nombrar (P-389). El renglón de la tarjeta se corta: el arreglo queda al pasar el mouse.
SIN_APPARMOR = ("No disponible: AppArmor bloquea el aislamiento. El administrador puede dar «userns» a /usr/bin/unshare "
                "con un perfil o, bajando la protección de todo el equipo: "
                "sudo sysctl kernel.apparmor_restrict_unprivileged_userns=0")
SIN_USERNS = ("No disponible: espacios de usuario apagados. El administrador puede activarlos con "
              "user.max_user_namespaces (y kernel.unprivileged_userns_clone=1 si existe)")
SIN_SYSTEMD = "No disponible: falta systemd de usuario. Iniciá una sesión gráfica o: loginctl enable-linger $USER"
SIN_PLATAFORMA = "No disponible: plataforma incompatible"
SIN_PRUEBA = "No disponible: sin disco o permisos para probar el aislamiento"      # B-1652: la prueba no llegó a preguntar
# B-1651/B-1652: faltan disco, memoria o procesos para PROBAR: no dice nada de si esta máquina aísla (ni se guarda, ni suelta a nadie)
FALTA_RECURSO = frozenset((errno.ENOSPC, errno.EDQUOT, errno.EMFILE, errno.ENFILE, errno.ENOMEM, errno.EAGAIN, errno.EIO,
                           errno.EROFS))
_LANZADOR = Path(__file__).with_name("sdk_aislamiento_linux.py")
_BANDERAS_UNSHARE = ("--user", "--map-root-user", "--mount", "--net", "--pid", "--ipc", "--uts", "--cgroup",
                     "--fork", "--kill-child")
_BIBLIOTECAS = ("/lib/x86_64-linux-gnu", "/usr/lib/x86_64-linux-gnu", "/lib64")


def _ruta_sistema(ruta):
    # Las bibliotecas y util-linux no pueden provenir de una carpeta de la persona.
    ruta = Path(ruta).resolve(strict=True)
    for parte in (ruta, *ruta.parents):
        info = parte.stat()
        if info.st_uid != 0 or info.st_mode & 0o022:
            raise OSError(SIN_LINUX)
    return ruta


def _bibliotecas_sistema():
    """Las raíces y su contenido no pueden pertenecer a la persona ni ser modificables por ella."""
    vistas = set()

    def error_recorrido(exc):
        raise exc

    for ruta in _BIBLIOTECAS:
        real = _ruta_sistema(ruta)
        if not real.is_dir():
            raise OSError(SIN_LINUX)
        if real in vistas:
            continue
        vistas.add(real)
        for directorio, carpetas, archivos in os.walk(real, onerror=error_recorrido):
            for nombre in carpetas + archivos:
                info = (Path(directorio) / nombre).lstat()
                if (info.st_uid != 0 or not stat.S_ISLNK(info.st_mode) and (
                        info.st_mode & 0o022 or not (stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode)))):
                    raise OSError(SIN_LINUX)


def _comando_lanzador():
    if getattr(sys, "frozen", False):
        # La app instalada no trae el `.py` y `sys.executable` puede ser omnicad-cli/-mcp: lo atiende OmniCAD.
        return [str(Path(sys.executable).with_name("OmniCAD")), "--lanzador-aislado"]
    return [sys.executable, "-I", "-S", str(_LANZADOR.resolve())]


def envolver(paquete,trabajo, argv, *, bibliotecas=(), confirmar=False):
    """Comando fijo de confianza; argv=None comprueba el aislamiento, sin motor."""
    if sys.platform != "linux" or paquetes.plataforma_actual() != "linux-x64" or os.getuid() == 0:
        raise OSError(SIN_LINUX)
    util = _ruta_sistema("/usr/bin/unshare")
    _bibliotecas_sistema()
    paquete_original, trabajo_original = Path(paquete).absolute(), Path(trabajo).absolute()
    paquete, trabajo = paquete_original.resolve(strict=True), trabajo_original.resolve(strict=True)
    if paquete == trabajo or paquete in trabajo.parents or trabajo in paquete.parents:
        raise OSError(SIN_LINUX)
    if argv is None:
        comando = ["--probe", str(trabajo.parent / "ajeno")]
    else:
        motor = Path(argv[0]).absolute().relative_to(paquete_original)
        if ".." in motor.parts:
            raise OSError(SIN_LINUX)
        prefijo = str(trabajo_original) + os.sep
        comando = ["/paquete/" + motor.as_posix(), *(
            "/trabajo/" + arg[len(prefijo):] if arg.startswith(prefijo) else arg for arg in argv[1:])]
    if bibliotecas:
        if argv is None or len(bibliotecas) > 16 or not all(
                r.startswith("/paquete/") and paquetes._ruta_valida(r[len("/paquete/"):]) for r in bibliotecas):
            raise ValueError("Rutas de bibliotecas inválidas")
        comando = ["--bibliotecas", ":".join(bibliotecas), *comando]
    if confirmar:
        comando.insert(0, "--confirmar")
    return [str(util), *_BANDERAS_UNSHARE, *_comando_lanzador(), str(paquete), str(trabajo), *comando]


def envolver_python(trabajo, argv, lecturas, pythonpath):
    """P-521: el comando que corre el anfitrión de un plugin Python (`argv[0]` = intérprete, ruta absoluta) en los mismos
    namespaces, chroot y seccomp que un motor nativo: sin red, sin ver tus carpetas y solo con `lecturas` (solo lectura)
    y su carpeta de trabajo. Si este sistema no puede aislar, `OSError`: quien llama decide qué decir."""
    if sys.platform != "linux" or paquetes.plataforma_actual() != "linux-x64" or os.getuid() == 0:
        raise OSError(SIN_LINUX)
    util = _ruta_sistema("/usr/bin/unshare")
    _bibliotecas_sistema()
    trabajo = Path(trabajo).resolve(strict=True)
    vacio = trabajo.parent / ".vacio"                  # el lanzador monta siempre /paquete: acá, una carpeta vacía
    vacio.mkdir(exist_ok=True)
    try:                                                # la carpeta de trabajo se reutiliza: el lanzador exige su raíz vacía
        (trabajo / ".aislamiento").rmdir()
    except OSError:
        pass
    rutas = list(dict.fromkeys(str(Path(p).resolve(strict=True)) for p in lecturas))
    motor = Path(argv[0]).resolve(strict=True)
    if not any(motor == Path(r) or Path(r) in motor.parents for r in rutas) or str(trabajo) in rutas:
        raise OSError(SIN_LINUX)
    return [str(util), *_BANDERAS_UNSHARE, *_comando_lanzador(), str(vacio), str(trabajo), "--lectura", ":".join(rutas),
            "--pythonpath", ":".join(pythonpath), *argv]


# B-2109: en Linux el aislamiento es un `chroot` que nace con cada proceso. Lo que la persona elige en un campo «archivo»
# se anota por plugin (como queda el permiso en el archivo en Windows) y se le monta antes de cada pedido.
def _lista_elegidos():
    from . import sdk
    return sdk.carpeta_datos() / "plugins_archivos_linux.json"


def _elegidos():
    try:
        datos = json.loads(_lista_elegidos().read_text(encoding="utf-8"))
    except (OSError, ValueError):     # sin lista o rota: nada elegido
        return {}
    return datos if isinstance(datos, dict) else {}


def archivos_elegidos(plugin):
    """{ruta: escribir} de lo que la persona eligió para `plugin` y sigue en la lista de elegidos. Nada de las carpetas de
    trabajo de los plugins: ahí ellos crean enlaces, y uno «elegido» se podría cambiar para que se monte cualquier cosa."""
    from . import sdk
    mios = _elegidos().get(plugin)
    if not isinstance(mios, dict) or not mios:
        return {}
    permitidos = set(sdk._permitidos())     # se lee una vez: esto corre antes de cada pedido
    trabajos = os.path.realpath(sdk.carpeta_datos() / "plugins_trabajo") + os.sep

    def de_la_persona(r):
        return not os.path.join(os.path.realpath(os.path.dirname(r)), os.path.basename(r)).startswith(trabajos)

    return {r: bool(e) for r, e in mios.items() if sdk._clave_ruta(r) in permitidos and de_la_persona(r)}


def permitir_archivo(ruta, escribir, plugin=None):
    """El par de `sdk_contenedor_windows.permitir_archivo`: anota `ruta` para ese plugin. Uno nuevo para guardar se crea
    vacío y devuelve True, para borrarlo si la acción falla."""
    if not plugin:
        return False
    creado = False
    if escribir:
        try:
            os.close(os.open(ruta, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o666))
            creado = True
        except FileExistsError:
            pass
    from . import sdk
    datos = _elegidos()
    mios = datos.get(plugin) if isinstance(datos.get(plugin), dict) else {}
    mios[ruta] = bool(mios.pop(ruta, False) or escribir)
    datos[plugin] = dict(list(mios.items())[-1000:])
    sdk._escribir_json(_lista_elegidos(), datos)
    return creado


def olvidar_archivos(plugin, ruta=None):
    """Borra lo anotado de `plugin`, todo o solo `ruta`. B-1319: un plugin nuevo con el mismo id no hereda lo del anterior.
    Un archivo que se creó vacío y se borró porque la acción falló tampoco queda: lo que aparezca ahí no lo eligió nadie."""
    datos = _elegidos()
    mios = datos.get(plugin)
    if isinstance(mios, dict) and (ruta is None or ruta in mios):
        if ruta is None:
            del datos[plugin]
        else:
            del mios[ruta]
        from . import sdk
        sdk._escribir_json(_lista_elegidos(), datos)


def abrir_en_plugin(pid, archivos):
    """Monta `archivos` [(ruta, escribir)] dentro del aislamiento vivo cuyo `unshare` es `pid`. `OSError` si alguno no se
    pudo (los demás quedan montados)."""
    pedidos = [x for ruta, escribir in archivos for x in ("w" if escribir else "r", ruta)]
    try:
        r = subprocess.run([*_comando_lanzador(), "--abrir", str(pid), *pedidos], capture_output=True, timeout=15)
    except subprocess.TimeoutExpired as exc:
        raise OSError("abrir el archivo elegido tardó más de 15 s") from exc
    if r.returncode:
        raise OSError(r.stderr.decode("utf-8", "replace").strip()[-300:] or f"salió con {r.returncode}")


def verificar_version(raiz, inventario, cancelacion=None):
    """No montar archivos extra, enlaces ni bytes distintos del inventario instalado."""
    raiz = Path(raiz)
    if cancelacion is not None and cancelacion.is_set():
        raise InterruptedError("Tarea cancelada")
    try:
        info = raiz.lstat()
    except FileNotFoundError as exc:
        raise ValueError("Versión del motor insegura") from exc
    if _es_enlace(info) or not stat.S_ISDIR(info.st_mode):
        raise ValueError("Versión del motor insegura")
    vistos = set()
    directorios = {p.as_posix() for r in inventario for p in Path(r).parents}

    def error_recorrido(exc):
        raise exc

    for directorio, carpetas, archivos in os.walk(raiz, onerror=error_recorrido):
        for nombre in carpetas:
            ruta = Path(directorio) / nombre
            info = ruta.lstat()
            if (_es_enlace(info) or not stat.S_ISDIR(info.st_mode)
                    or ruta.relative_to(raiz).as_posix() not in directorios):
                raise ValueError("Versión del motor insegura")
        for nombre in archivos:
            archivo = Path(directorio) / nombre
            relativa = archivo.relative_to(raiz).as_posix()
            info = archivo.lstat()
            if relativa not in inventario or _es_enlace(info) or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise ValueError("Versión del motor insegura")
            suma = hashlib.sha256()
            leidos = 0
            with archivo.open("rb") as origen:
                while bloque := origen.read(paquetes.BLOQUE):
                    if cancelacion is not None and cancelacion.is_set():
                        raise InterruptedError("Tarea cancelada")
                    leidos += len(bloque)
                    if leidos > info.st_size:
                        raise ValueError("Archivos modificados: reinstalá")
                    suma.update(bloque)
            if leidos != info.st_size or suma.hexdigest() != inventario[relativa]:
                raise ValueError("Archivos modificados: reinstalá")
            vistos.add(relativa)
    if vistos != set(inventario):
        raise ValueError("Archivos modificados: reinstalá")


def _probar_linux():
    # Usa exactamente el cgroup, el centinela y el lanzador de producción. No un motor.
    from .sdk_ejecutor_nativo import Ejecucion

    with tempfile.TemporaryDirectory(prefix="omnicad-aislamiento-") as temporal:
        base = Path(temporal)
        paquete, trabajo = base / "paquete", base / "trabajo"
        paquete.mkdir()
        trabajo.mkdir()
        (paquete / "prueba").write_bytes(b"paquete")
        (base / "ajeno").write_bytes(b"secreto sintetico")
        ejecucion = None
        try:
            argv = envolver(paquete, trabajo, None)
            ejecucion = Ejecucion(argv, trabajo, {"PATH": "/usr/bin:/bin", "HOME": str(trabajo),
                                  "TMPDIR": str(trabajo), "LANG": "C.UTF-8"},
                                 {"seconds": 5, "cpu_seconds": 5, "memory_mb": 128, "disk_mb": 16})
            estado = ejecucion.esperar(15)
            return (estado == "terminado" and ejecucion.salida_motor.strip() == "AISLAMIENTO_OK"
                    and (trabajo / "prueba").read_bytes() == b"trabajo"
                    and (paquete / "prueba").read_bytes() == b"paquete")
        finally:
            if ejecucion is not None:
                if ejecucion.estado == "corriendo":
                    ejecucion.cancelar()
                    ejecucion.esperar()
                ejecucion.descartar()


def _sysctl(nombre):
    try:
        return Path("/proc/sys", nombre).read_text(encoding="ascii").strip()
    except OSError:
        return ""


PRUEBA_USERNS = ["/usr/bin/unshare", "--user", "--map-root-user", "/usr/bin/true"]   # lo que el lanzador necesita del kernel


def _corre(argv):
    try:
        return subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              timeout=5, check=False).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _causa_linux():
    """Por qué falló el sondeo (P-389). Solo lee y prueba órdenes inocuas: no cambia nada del sistema."""
    if sys.platform != "linux":
        return SIN_LINUX
    if not _corre(PRUEBA_USERNS):
        if _sysctl("kernel/apparmor_restrict_unprivileged_userns") == "1":
            return SIN_APPARMOR
        if _sysctl("user/max_user_namespaces") == "0" or _sysctl("kernel/unprivileged_userns_clone") == "0":
            return SIN_USERNS
    elif not _corre(["/usr/bin/systemd-run", "--user", "--scope", "--quiet", "--collect", "--no-ask-password",
                     "/usr/bin/true"]):
        return SIN_SYSTEMD
    return SIN_LINUX


class _SinRespuesta(Exception):
    """B-1651: el sondeo de Windows no llegó a preguntar (disco o permisos). Como excepción, `lru_cache` no la guarda."""


@functools.lru_cache(maxsize=1)
def _estado(plataforma):
    backend, detalle = None, ""
    motivo = SIN_PLATAFORMA
    if plataforma == "win-amd64":
        if sys.platform == "win32":
            backend, motivo = "job-object", None      # P-271: lo mínimo si AppContainer no se puede aplicar acá
            try:
                from . import sdk_contenedor_windows as contenedor

                contenedor.comprobar()
                backend = "appcontainer"
            except Exception as exc:
                # B-1750: solo un fallo CONOCIDO («Windows no puede aislar»: `OSError` sin errno, como dice `comprobar`, o falta el
                # módulo) cae al Job con el aviso y se guarda; memoria, cualquier errno u otra cosa es «no se pudo probar»
                if not (isinstance(exc, ImportError) or isinstance(exc, OSError) and exc.errno is None):
                    raise _SinRespuesta(str(exc) or type(exc).__name__) from exc
                detalle = str(exc) or type(exc).__name__
                _LOG.warning("AppContainer no se pudo aplicar en esta máquina: %s", detalle)
        else:
            motivo = SIN_WINDOWS
    elif plataforma == "linux-x64":
        try:
            funciona = _probar_linux()
        except OSError as exc:
            if exc.errno in FALTA_RECURSO:      # B-1652: disco lleno o sin memoria no es «no puede aislar»: no se guarda
                raise _SinRespuesta(str(exc)) from exc
            funciona = False  # No hay reserva: el motor no arranca.
        except (ValueError, RuntimeError):
            funciona = False
        backend, motivo = ("linux-namespaces", None) if funciona else (None, _causa_linux())
    return plataforma, backend, motivo, detalle


def estado_aislamiento():
    """Estado para la tarjeta, la CLI y el MCP. `notice` avisa sin bloquear qué aislamiento falta; `detail`
    (solo si el AppContainer falló) es la causa, para diagnóstico: la tarjeta muestra solo `notice`."""
    actual = paquetes.plataforma_actual()
    try:
        plataforma, backend, motivo, detalle = _estado(actual)
    except _SinRespuesta as exc:     # B-1651: no suelta a nadie: en Windows se exige el AppContainer (si no arranca, no se lanza)
        _LOG.warning("No se pudo probar el aislamiento (se vuelve a probar): %s", exc)
        # B-1652: sin respuesta tampoco está «disponible»; el `backend` se queda: `usa_appcontainer` lo lee para no soltar
        plataforma, backend, motivo, detalle = actual, "appcontainer" if actual == "win-amd64" else None, SIN_PRUEBA, str(exc)
    return {"platform": plataforma, "available": backend is not None and motivo is None, "backend": backend, "reason": motivo,
            "notice": AVISO_WINDOWS if backend == "job-object" else None, **({"detail": detalle} if detalle else {})}


def sin_appcontainer(exc):
    """Texto de 1 renglón para la tarjeta cuando el aislamiento falla al lanzar: suma la causa solo si es un mensaje
    propio del aislamiento (corto y en español), nunca el texto crudo de Windows; la causa completa va al registro."""
    from .sdk_contenedor_windows import ErrorAislamiento

    _LOG.warning("AppContainer falló al lanzar el motor: %s", exc)
    if isinstance(exc, ErrorAislamiento):
        return f"{SIN_APPCONTAINER} ({str(exc).split(' (')[0].split(':')[0]})"
    return SIN_APPCONTAINER


def usa_job_object():
    """Windows: los límites son siempre los del Job Object, con o sin AppContainer."""
    return sys.platform == "win32" and estado_aislamiento()["backend"] in ("job-object", "appcontainer")


def usa_appcontainer():
    return sys.platform == "win32" and estado_aislamiento()["backend"] == "appcontainer"


def preparar_windows(paquete, trabajo, plugin=None):
    """Concede al AppContainer del plugin lo mínimo sobre la versión instalada y el trabajo, justo antes de lanzar."""
    from . import sdk_contenedor_windows as contenedor

    contenedor.preparar(paquete, trabajo, plugin=contenedor.de_motor(plugin))
