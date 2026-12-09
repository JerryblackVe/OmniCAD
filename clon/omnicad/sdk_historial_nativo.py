"""P-279: copias durables fuera de la carpeta accesible al motor."""
import hashlib
import json
import os
import re
import tempfile
import time
from pathlib import Path

from . import sdk_almacen_nativo as almacen
from . import sdk_cache_nativa as cache
from . import sdk_enlaces_nativos as enlaces
from . import sdk_paquetes_nativos as paquetes
from . import sdk_puertos_nativos as puertos

TOPE_REGISTRO = 2 * 1024**2
ESTADOS = ("preparando", "en_cola", "corriendo", "listo", "fallido", "cancelado", "tiempo", "cpu", "memoria", "disco",
           "interrumpido", "no_recuperable")
INTERRUMPIDO = "Trabajo interrumpido: volvé a correrlo"
NO_RECUPERABLE = "No se recuperó: volvé a correrlo"


def raiz(trabajos):
    return Path(trabajos).parent / "trabajos_persistentes"


def id_valido(job):
    return enlaces.id_valido(job)


def _sincronizar(carpeta):
    if os.name != "nt":
        fd = os.open(carpeta, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def _guardar(carpeta, registro):
    contenido = json.dumps(registro, ensure_ascii=True, allow_nan=False).encode("utf-8")
    if len(contenido) > TOPE_REGISTRO:
        raise ValueError("Registro demasiado grande")
    temporal = None
    try:
        with tempfile.NamedTemporaryFile(dir=carpeta, delete=False) as f:
            temporal = Path(f.name)
            f.write(contenido)
            f.flush()
            os.fsync(f.fileno())
        for intento in range(100):
            try:
                os.replace(temporal, carpeta / "registro.json")
                break
            except PermissionError:
                # Windows niega el reemplazo mientras otro hilo lee el archivo; el lector suelta en milisegundos.
                if os.name != "nt" or intento == 99:
                    raise
                time.sleep(0.01)
        _sincronizar(carpeta)
    finally:
        if temporal is not None:
            temporal.unlink(missing_ok=True)


def _contrato(registro):
    puertos._claves(registro, ("format", "plugin", "task", "sha256", "declaration", "args", "config", "state",
                               "message", "inputs", "outputs", "engine_output", "inputs_complete"),
                    ("links", "cache_key", "cache_source", "device", "device_message"), "trabajo")

    def nombre(n):
        return (isinstance(n, str) and re.fullmatch(r"[a-z][a-z0-9_]{0,23}", n) is not None
                and "__" not in n and not n.endswith("_"))

    tarea = registro["declaration"]
    if (type(registro["format"]) is not int or registro["format"] != 1 or not nombre(registro["plugin"])
            or not nombre(registro["task"]) or not isinstance(registro["sha256"], str)
            or not re.fullmatch(r"[0-9a-f]{64}", registro["sha256"]) or registro["state"] not in ESTADOS
            or not isinstance(tarea, dict) or not nombre(tarea.get("engine"))
            or type(registro["inputs_complete"]) is not bool
            or not isinstance(registro["args"], dict) or not isinstance(registro["config"], dict)
            or not isinstance(registro["message"], str) or not isinstance(registro["engine_output"], str)):
        raise ValueError(NO_RECUPERABLE)
    formato = 7 if "gpu" in tarea else (5 if "inputs" in tarea else 1)
    permisos = paquetes._PERMISOS | ({"gpu"} if formato >= 7 else set())
    paquetes._tarea(registro["task"], tarea, {tarea["engine"]: ""}, permisos, nombre, formato)
    for clave, declarados in zip(("inputs", "outputs"), puertos.puertos(tarea), strict=True):
        inventario = registro[clave]
        if not isinstance(inventario, dict) or not inventario.keys() <= declarados.keys():
            raise ValueError(NO_RECUPERABLE)
        for n, info in inventario.items():
            if (not isinstance(info, list) or len(info) != 2 or type(info[0]) is not int or info[0] < 0
                    or info[0] > paquetes.REGISTRO_FORMATOS[declarados[n]["format"]]["tope_bytes"]
                    or not isinstance(info[1], str) or not re.fullmatch(r"[0-9a-f]{64}", info[1])):
                raise ValueError(NO_RECUPERABLE)
    origenes = registro.get("links", {})
    declarados, _ = puertos.puertos(tarea)
    if (not isinstance(origenes, dict) or not origenes.keys() <= declarados.keys()
            or registro["inputs_complete"] and not origenes.keys() <= registro["inputs"].keys()):
        raise ValueError(NO_RECUPERABLE)
    for nombre, referencia in origenes.items():
        enlaces.validar(referencia, declarados[nombre])
    if "cache_key" in registro and (not isinstance(registro["cache_key"], str)
                                    or not re.fullmatch(r"[0-9a-f]{64}", registro["cache_key"])):
        raise ValueError(NO_RECUPERABLE)
    if "cache_source" in registro and ("cache_key" not in registro or not id_valido(registro["cache_source"])):
        raise ValueError(NO_RECUPERABLE)
    if ("device" in registro) != ("device_message" in registro) or (
            "device" in registro and (registro["device"] not in ("cuda", "cpu") or "gpu" not in tarea
                                      or not isinstance(registro["device_message"], str))):
        raise ValueError(NO_RECUPERABLE)
    return registro


def leer_registro(ruta):
    """Lee un registro.json; en Windows reintenta mientras el escritor lo reemplaza."""
    for intento in range(100):
        try:
            with ruta.open("rb") as f:
                return json.loads(f.read(TOPE_REGISTRO + 1), object_pairs_hook=paquetes._objeto)
        except PermissionError:
            if os.name != "nt" or intento == 99:
                raise
            time.sleep(0.01)


def _leer(carpeta):
    if puertos._es_enlace(carpeta.lstat()) or not carpeta.is_dir():
        raise ValueError(NO_RECUPERABLE)
    ruta = carpeta / "registro.json"
    puerto = {"required": True, "label": "Registro"}
    puertos.comprobar_salida(carpeta, ruta, puerto, TOPE_REGISTRO)
    return _contrato(leer_registro(ruta))


def _copiar(origen, destino, cantidad, cancelacion=None):
    if cancelacion is not None and cancelacion.is_set():
        raise InterruptedError("Tarea cancelada")
    destino.parent.mkdir(parents=True, exist_ok=True)
    suma = hashlib.sha256()
    leidos = 0
    with origen.open("rb") as f, destino.open("xb") as g:
        while bloque := f.read(paquetes.BLOQUE):
            if cancelacion is not None and cancelacion.is_set():
                raise InterruptedError("Tarea cancelada")
            leidos += len(bloque)
            if leidos > cantidad:
                raise ValueError(NO_RECUPERABLE)
            suma.update(bloque)
            g.write(bloque)
        if leidos != cantidad:
            raise ValueError(NO_RECUPERABLE)
        g.flush()
        os.fsync(g.fileno())
    _sincronizar(destino.parent)
    return [leidos, suma.hexdigest()]


def _archivos(carpeta, tarea, indice):
    declarados = puertos.puertos(tarea)[indice]
    caminos = puertos.rutas(carpeta, tarea, paquetes.EXTENSIONES)[indice]
    return [(n, p, caminos[n], paquetes.REGISTRO_FORMATOS[p["format"]]["tope_bytes"])
            for n, p in declarados.items()]


def _capturar(origen, destino, tarea, indice):
    inventario = {}
    for n, p, ruta, tope in _archivos(origen, tarea, indice):
        cantidad = puertos.comprobar_salida(origen, ruta, p, tope)
        if cantidad is not None:
            inventario[n] = _copiar(ruta, destino / ruta.relative_to(origen.absolute()), cantidad)
    _sincronizar(destino)
    return inventario


def verificar(carpeta, registro, indice, cancelacion=None):
    """No usar rutas guardadas: se derivan del contrato validado."""
    inventario = registro[("inputs", "outputs")[indice]]
    resultado = {}
    for n, p, ruta, tope in _archivos(carpeta, registro["declaration"], indice):
        if cancelacion is not None and cancelacion.is_set():
            raise InterruptedError("Tarea cancelada")
        if n not in inventario:
            if p["required"] or ruta.exists() or ruta.is_symlink():
                raise ValueError(NO_RECUPERABLE)
            continue
        cantidad = puertos.comprobar_salida(carpeta, ruta, {**p, "required": True}, tope)
        esperado, huella = inventario[n]
        if cantidad != esperado:
            raise ValueError(NO_RECUPERABLE)
        suma = hashlib.sha256()
        leidos = 0
        with ruta.open("rb") as f:
            while bloque := f.read(paquetes.BLOQUE):
                if cancelacion is not None and cancelacion.is_set():
                    raise InterruptedError("Tarea cancelada")
                leidos += len(bloque)
                if leidos > esperado:
                    raise ValueError(NO_RECUPERABLE)
                suma.update(bloque)
        if leidos != esperado or suma.hexdigest() != huella:
            raise ValueError(NO_RECUPERABLE)
        resultado[n] = ruta
    return resultado


def reutilizar(archivo, trabajo, lector, cancelacion=None):
    """Busca candidatos opt-in; una copia corrupta es un fallo de caché, no un resultado."""
    registro = archivo.registro
    clave = registro["cache_key"] = cache.clave(registro)
    base = archivo.carpeta.parent
    tarea = registro["declaration"]
    destinos = {n: ruta for n, _, ruta, _ in _archivos(trabajo, tarea, 1)}
    if cancelacion is not None and cancelacion.is_set():
        raise InterruptedError("Tarea cancelada")
    try:
        if puertos._es_enlace(base.lstat()) or not base.is_dir():
            return None
        candidatos = sorted(base.iterdir(), reverse=True)
    except OSError:
        return None
    for carpeta in candidatos:
        if cancelacion is not None and cancelacion.is_set():
            raise InterruptedError("Tarea cancelada")
        if carpeta == archivo.carpeta or not id_valido(carpeta.name):
            continue
        creados = []
        try:
            candidato = _leer(carpeta)
            if (candidato["state"] != "listo" or not candidato["outputs"] or not candidato["inputs_complete"]
                    or candidato.get("cache_key") != clave or cache.clave(candidato) != clave):
                continue
            verificar(carpeta, candidato, 0, cancelacion)
            rutas = verificar(carpeta, candidato, 1, cancelacion)
            limite = paquetes.limites_efectivos(tarea)["disk_mb"] * 2**20
            if sum(info[0] for info in candidato["outputs"].values()) > limite:
                continue
            for n, origen in rutas.items():
                destino = destinos[n]
                creados.append(destino)
                esperado = candidato["outputs"][n]
                if _copiar(origen, destino, esperado[0], cancelacion) != esperado:
                    raise ValueError(NO_RECUPERABLE)
            verificar(trabajo, candidato, 1, cancelacion)
            puertos.leer_salidas(trabajo, tarea, paquetes.EXTENSIONES,
                                 {n: f["tope_bytes"] for n, f in paquetes.REGISTRO_FORMATOS.items()}, lector)
            if cancelacion is not None and cancelacion.is_set():
                raise InterruptedError("Tarea cancelada")
        except InterruptedError:
            raise
        except Exception:  # una entrada de caché nunca impide intentar la ejecución normal
            for destino in creados:
                destino.unlink(missing_ok=True)
            continue
        registro["cache_source"] = carpeta.name
        return cache.EjecucionReutilizada(trabajo)
    return None


def copiar_salida(base, referencia, destino, formato, cancelacion=None):
    """Copia una salida publicada al trabajo nuevo y verifica el hash de los bytes copiados."""
    referencia = enlaces.validar(referencia, {})
    if cancelacion is not None and cancelacion.is_set():
        raise InterruptedError("Tarea cancelada")
    base = Path(base)
    if not base.is_dir() or puertos._es_enlace(base.lstat()):
        raise ValueError("No existe un historial seguro")
    carpeta = base / referencia["job"]
    if not carpeta.is_dir():
        raise ValueError("No existe el trabajo de origen")
    try:
        registro = recuperar(carpeta)
    except (OSError, ValueError, TypeError, KeyError, RecursionError) as exc:
        raise ValueError("No se recuperó el trabajo de origen") from exc
    if registro["state"] != "listo":
        raise ValueError("El trabajo de origen no está listo")
    nombre = referencia["output"]
    if nombre not in registro["outputs"]:
        raise ValueError("La salida de origen no está disponible")
    for n, puerto, ruta, tope in _archivos(carpeta, registro["declaration"], 1):
        if n == nombre:
            if puerto["format"] != formato:
                raise ValueError("Los formatos de entrada y salida no coinciden")
            esperado = registro["outputs"][nombre]
            try:
                cantidad = puertos.comprobar_salida(carpeta, ruta, {**puerto, "required": True}, tope)
                copiado = _copiar(ruta, Path(destino), cantidad, cancelacion)
            except InterruptedError:
                raise
            except (OSError, ValueError) as exc:
                raise ValueError("No se pudo copiar la salida de origen") from exc
            if cantidad != esperado[0] or copiado != esperado:
                raise ValueError("La salida de origen fue modificada")
            if cancelacion is not None and cancelacion.is_set():
                raise InterruptedError("Tarea cancelada")
            return
    raise ValueError("Puerto de salida desconocido")


def copiar_entrada_guardada(carpeta, registro, nombre, destino, cancelacion=None):
    """Repetición: verificar los bytes efectivamente copiados, no solo una lectura previa."""
    if cancelacion is not None and cancelacion.is_set():
        raise InterruptedError("Tarea cancelada")
    esperado = registro["inputs"].get(nombre)
    if not esperado:
        raise ValueError(NO_RECUPERABLE)
    for n, puerto, ruta, tope in _archivos(carpeta, registro["declaration"], 0):
        if n == nombre:
            cantidad = puertos.comprobar_salida(carpeta, ruta, {**puerto, "required": True}, tope)
            if cantidad != esperado[0] or _copiar(ruta, Path(destino), cantidad, cancelacion) != esperado:
                raise ValueError(NO_RECUPERABLE)
            if cancelacion is not None and cancelacion.is_set():
                raise InterruptedError("Tarea cancelada")
            return
    raise ValueError(NO_RECUPERABLE)


class Archivo:
    def __init__(self, trabajo, plugin, tarea_id, tarea, sha, valores, config, *, origenes=None):
        if not id_valido(trabajo.name):
            raise ValueError("ID de trabajo inválido")
        self.carpeta = raiz(trabajo.parent) / trabajo.name
        self.carpeta.parent.mkdir(parents=True, exist_ok=True)
        self.carpeta.mkdir()
        self.cerrojo = almacen._exclusion(self.carpeta)
        self.cerrojo.__enter__()
        self.registro = {"format": 1, "plugin": plugin, "task": tarea_id, "sha256": sha, "declaration": tarea,
                         "args": valores, "config": config, "state": "preparando", "message": "",
                         "inputs": {}, "outputs": {}, "engine_output": "", "inputs_complete": False}
        if origenes:
            self.registro["links"] = origenes
        try:
            _contrato(self.registro)
            _guardar(self.carpeta, self.registro)
            _sincronizar(self.carpeta.parent)
            _sincronizar(self.carpeta.parent.parent)
            self.registro["inputs"] = _capturar(trabajo, self.carpeta, tarea, 0)
            self.registro["inputs_complete"] = True
            self.finalizar("corriendo", "", "")
        except BaseException:
            self.cerrar()
            raise

    def dispositivo(self, dispositivo, mensaje):
        """P-292: guarda el dispositivo elegido (GPU o CPU) para informarlo al reabrir el trabajo."""
        nuevo = {**self.registro, "device": dispositivo, "device_message": mensaje[:500]}
        _guardar(self.carpeta, nuevo)
        self.registro = nuevo

    def copiar_salidas(self, trabajo):
        self.registro["outputs"] = _capturar(trabajo, self.carpeta, self.registro["declaration"], 1)
        return self.carpeta

    def finalizar(self, estado, mensaje, salida):
        nuevo = {**self.registro, "state": estado, "message": mensaje[:2000], "engine_output": salida[-2000:]}
        _guardar(self.carpeta, nuevo)
        self.registro = nuevo

    def abortar(self, error):
        """Un fallo conocido de admisión/arranque no es una caída del proceso."""
        try:
            estado = "cancelado" if isinstance(error, (InterruptedError, KeyboardInterrupt)) else "fallido"
            self.finalizar(estado, str(error) or type(error).__name__, "")
        except (OSError, ValueError):
            pass  # no ocultar el fallo original si también falla el disco
        finally:
            self.cerrar()

    def cerrar(self):
        self.cerrojo.__exit__(None, None, None)


def recuperar(carpeta):
    registro = _leer(carpeta)
    if registro["state"] in ("preparando", "en_cola", "corriendo"):
        try:
            with almacen._exclusion(carpeta):
                registro = _leer(carpeta)
                if registro["state"] in ("preparando", "en_cola", "corriendo"):
                    registro.update(state="interrumpido", message=INTERRUMPIDO)
                    _guardar(carpeta, registro)
        except OSError:
            # Otro proceso puede seguir activo. No reclamar ni borrar.
            pass
    return registro
