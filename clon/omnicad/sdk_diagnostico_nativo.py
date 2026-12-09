"""Diagnóstico de motores instalados. Nunca concede permisos ni recibe un documento."""
import hashlib
import os
import stat
import threading
import unicodedata

from . import sdk_datos_nativos as datos
from . import sdk_dependencias_nativas as dependencias
from . import sdk_ejecutor_nativo as ejecutor
from . import sdk_gestor_nativo as gestor
from . import sdk_gpu_nativa as gpu
from . import sdk_paquetes_nativos as paquetes
from . import sdk_puertos_nativos as puertos
from . import sdk_python_nativo as python

TOPE_INFORME = 64 * 1024


def _texto(valor, tope):
    return (isinstance(valor, str) and 0 < len(valor) <= tope and bool(valor.strip())
            and all(not unicodedata.category(c).startswith("C") and c not in "\u2028\u2029" for c in valor))


def validar_informe(contenido):
    """Un exit 0 no basta: todas las comprobaciones deben ser coherentes."""
    if len(contenido) > TOPE_INFORME:
        raise ValueError("Informe demasiado grande")
    informe = datos._json(contenido)
    puertos._claves(informe, ("ok", "checks"), (), "informe")
    checks = informe["checks"]
    if type(informe["ok"]) is not bool or not isinstance(checks, list) or not 1 <= len(checks) <= 32:
        raise ValueError("Informe inválido")
    nombres = set()
    for c in checks:
        puertos._claves(c, ("name", "ok", "message"), (), "comprobación")
        if (not _texto(c["name"], 64) or c["name"] in nombres or type(c["ok"]) is not bool
                or not _texto(c["message"], 200)):
            raise ValueError("Comprobación inválida")
        nombres.add(c["name"])
    if informe["ok"] != all(c["ok"] for c in checks):
        raise ValueError("Informe incoherente")
    return informe


def _vigente(nombre, sha):
    return (gestor.instalados().get(nombre) or {}).get("sha256") == sha


def _integridad(nombre, registro, cancelar):
    """Comprueba los bytes actuales, no solo los metadatos de extracción."""
    if not all(paquetes._ruta_valida(r) for r in registro["manifest"]["files"]):
        return False
    raiz = gestor.extraccion(nombre)
    info = raiz.lstat()
    if puertos._es_enlace(info) or not stat.S_ISDIR(info.st_mode):
        return False
    esperados = {raiz}
    for ruta, esperado in registro["manifest"]["files"].items():
        archivo = raiz
        partes = ruta.split("/")
        for i, parte in enumerate(partes):
            archivo /= parte
            esperados.add(archivo)
            info = archivo.lstat()
            tipo = stat.S_ISREG if i == len(partes) - 1 else stat.S_ISDIR
            if puertos._es_enlace(info) or not tipo(info.st_mode):
                return False
        if info.st_nlink != 1 or info.st_size != registro["files"][ruta][0]:
            return False
        suma = hashlib.sha256()
        leidos = 0
        with archivo.open("rb") as f:
            while bloque := f.read(paquetes.BLOQUE):
                if cancelar.is_set():
                    raise InterruptedError("Diagnóstico cancelado")
                leidos += len(bloque)
                if leidos > info.st_size:
                    return False
                suma.update(bloque)
        if leidos != info.st_size or suma.hexdigest() != esperado:
            return False
    for carpeta in {archivo.parent for archivo in esperados if archivo != raiz}:
        with os.scandir(carpeta) as miembros:
            if any(carpeta / miembro.name not in esperados for miembro in miembros):
                return False
    return True


def _fila(motor, estado, mensaje, checks=None, salida=""):
    salida = "".join(c for c in salida[-2000:] if c in "\n\t" or not unicodedata.category(c).startswith("C"))
    return {"engine": motor, "state": estado, "message": mensaje, "checks": checks or [],
            "engine_output": salida}


def _probar(nombre, sha, motor, tarea_id, tarea, cancelar):
    ejecucion = None
    salida = ""

    def fila(estado, mensaje, checks=None, salida=""):
        return {**_fila(motor, estado, mensaje, checks, salida), **gpu.datos_dispositivo(ejecucion)}

    try:
        ejecucion = ejecutor.iniciar_tarea(nombre, tarea_id, entradas={}, cancelacion=cancelar, sha_esperado=sha)
        while ejecucion.esperar(0.1) in ("en_cola", "corriendo"):
            if cancelar.is_set():
                ejecucion.cancelar()
        salida = ejecucion.salida_motor
        if cancelar.is_set() or ejecucion.estado == "cancelado":
            return fila("canceled", "Diagnóstico cancelado", salida=salida)
        if ejecucion.estado != "terminado":
            if not _vigente(nombre, sha):
                return _fila(motor, "changed", "Cambió la versión instalada", salida=salida)
            if not gestor.concedido(nombre):
                return _fila(motor, "not_granted", "Autorizá el plugin primero", salida=salida)
            mensaje = ejecucion.mensaje or ejecutor._MENSAJES.get(ejecucion.estado, "Falló la ejecución del motor")
            if ejecucion.estado == "fallido" and ejecucion.codigo not in (None, 0):
                mensaje = f"El motor salió con código {ejecucion.codigo}"
            return fila("failed", mensaje[:45], salida=salida)
        _, salidas = puertos.puertos(tarea)
        _, rutas = puertos.rutas(ejecucion.carpeta, tarea, paquetes.EXTENSIONES)
        ruta = rutas["report"]
        puertos.comprobar_salida(ejecucion.carpeta, ruta, salidas["report"], TOPE_INFORME)
        with ruta.open("rb") as archivo:
            informe = validar_informe(archivo.read(TOPE_INFORME + 1))
        return fila("passed" if informe["ok"] else "failed",
                    "Prueba aprobada" if informe["ok"] else "Comprobación fallida", informe["checks"], salida)
    except InterruptedError:
        return fila("canceled", "Diagnóstico cancelado", salida=salida)
    except ejecutor.ControlesNoDisponibles:
        return fila("unavailable", gestor.motivo_no_disponible())
    except PermissionError:
        if not gestor.concedido(nombre):
            return fila("not_granted", "Autorizá el plugin primero", salida=salida)
        return fila("failed", "No se pudo abrir motor o informe", salida=salida)
    except (OSError, ValueError, RuntimeError):
        return fila("failed", "Motor o informe inválido", salida=salida)
    finally:
        if ejecucion is not None:
            if ejecucion.estado in ("en_cola", "corriendo"):
                ejecucion.cancelar()
                ejecucion.esperar()
            ejecucion.descartar()


def diagnosticar(plugin, motor=None, *, ejecutar=True, cancelacion=None):
    """Informe estático y, solo con autorización, autopruebas secuenciales."""
    cancelar = cancelacion if cancelacion is not None else threading.Event()
    registro = gestor.instalados().get(plugin)
    if registro is None:
        raise ValueError("Plugin no instalado")
    manifiesto, sha = registro["manifest"], registro["sha256"]
    motores = manifiesto["engines"]
    if motor is not None and motor not in motores:
        raise ValueError("Motor desconocido")
    elegidos = [motor] if motor is not None else sorted(motores)
    pruebas = manifiesto.get("self_tests", {})
    try:
        integridad = not cancelar.is_set() and _integridad(plugin, registro, cancelar)
    except (OSError, ValueError):
        integridad = False
    concedido = gestor.concedido(plugin)
    compatible = manifiesto["platform"] == paquetes.plataforma_actual()
    disponible = gestor.disponible() and compatible
    filas = []
    for nombre in elegidos:
        if cancelar.is_set():
            fila = _fila(nombre, "canceled", "Diagnóstico cancelado")
        elif not _vigente(plugin, sha):
            fila = _fila(nombre, "changed", "Cambió la versión instalada")
        elif not integridad:
            fila = _fila(nombre, "failed", "Archivos modificados: reinstalá")
        elif nombre not in pruebas:
            fila = _fila(nombre, "not_declared", "Sin autoprueba declarada")
        elif not ejecutar:
            fila = _fila(nombre, "not_run", "Inventario comprobado")
        elif not gestor.concedido(plugin):
            fila = _fila(nombre, "not_granted", "Autorizá el plugin primero")
        elif not disponible:
            motivo = gestor.motivo_no_disponible() if compatible else "No disponible: plataforma incompatible"
            fila = _fila(nombre, "unavailable", motivo)
        else:
            id_prueba = pruebas[nombre]
            fila = _probar(plugin, sha, nombre, id_prueba, manifiesto["tasks"][id_prueba], cancelar)
        filas.append(fila)
    if not _vigente(plugin, sha):
        integridad = False
        filas = [_fila(n, "changed", "Cambió la versión instalada") for n in elegidos]
    elif ejecutar and concedido and not gestor.concedido(plugin):
        concedido = False
        filas = [_fila(n, "changed", "Cambió la autorización") for n in elegidos]
    for fila in filas:
        fila.update(python.metadatos(manifiesto, fila["engine"]), **dependencias.metadatos(manifiesto, fila["engine"]))
    disponible = disponible and all(fila["state"] != "unavailable" for fila in filas)
    return {"plugin": plugin, "sha256": sha, "integrity": integridad, "granted": concedido,
            "available": disponible, "motors": filas}
