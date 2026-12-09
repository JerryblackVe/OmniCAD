"""P-282: informes durables de optimización; cada corrida usa el SDK de tareas."""
import json
import time
import os
import logging
import secrets
import threading

from . import sdk_barrido_nativo as barrido
from . import sdk_cola_nativa as cola
from . import sdk_ejecutor_nativo as ejecutor
from . import sdk_historial_nativo as historial
from . import sdk_paquetes_nativos as paquetes
from . import sdk_puertos_nativos as puertos
from . import sdk_tareas_nativas as tareas
from .sdk_cerrojos_nativos import _exclusion

_LOG = logging.getLogger(__name__)
_VIVOS = {}
_CANDADO = threading.Lock()
_ESTADOS = ("corriendo", "listo", "cancelado", "tiempo", "fallido", "interrumpido")
_FILAS = (*historial.ESTADOS, "revisando", "sin_medida")
_CAMPOS = ("format", "optimization", "base_job", "plugin", "task", "state", "rows", "total",
           "output", "metric", "direction", "max_runs", "max_seconds", "use_cache", "message")


def raiz():
    return ejecutor.carpeta_trabajos().parent / "optimizaciones_nativas"


def _texto(valor, tope):
    return isinstance(valor, str) and 0 < len(valor) <= tope and "\x00" not in valor


def _contrato(r, id_):
    puertos._claves(r, _CAMPOS, (), "optimización")
    if (type(r["format"]) is not int or r["format"] != 1 or not historial.id_valido(id_)
            or r["optimization"] != id_ or not historial.id_valido(r["base_job"])
            or not all(_texto(r[k], 128) for k in ("plugin", "task", "output", "metric"))
            or r["state"] not in _ESTADOS or r["direction"] not in ("min", "max")
            or type(r["use_cache"]) is not bool or not isinstance(r["message"], str)
            or type(r["max_runs"]) is not int or not 1 <= r["max_runs"] <= barrido.TOPE_CORRIDAS
            or type(r["max_seconds"]) is not int or not 1 <= r["max_seconds"] <= barrido.TOPE_SEGUNDOS
            or type(r["total"]) is not int or not 1 <= r["total"] <= r["max_runs"]
            or not isinstance(r["rows"], list) or len(r["rows"]) > r["total"]):
        raise ValueError("Informe de optimización inválido")
    for f in r["rows"]:
        puertos._claves(f, ("args", "job", "state", "value", "message"), (), "corrida")
        if (not isinstance(f["args"], dict) or len(f["args"]) > 15
                or not all(_texto(n, 32) and type(v) in (str, int, float, bool) for n, v in f["args"].items())
                or f["job"] is not None and not historial.id_valido(f["job"])
                or f["state"] not in _FILAS or not isinstance(f["message"], str)):
            raise ValueError("Corrida inválida")
        if f["value"] is not None:
            if f["state"] != "listo" or f["job"] is None:
                raise ValueError("Medida sin trabajo listo")
            barrido.valor_objetivo(f, "value")
    return r


def _leer(carpeta):
    ruta = carpeta / "registro.json"
    puertos.comprobar_salida(carpeta, ruta, {"required": True, "label": "Optimización"},
                            historial.TOPE_REGISTRO)
    for intento in range(100):
        try:
            with ruta.open("rb") as f:
                r = json.loads(f.read(historial.TOPE_REGISTRO + 1), object_pairs_hook=paquetes._objeto)
            break
        except PermissionError:
            # Windows niega abrir mientras el escritor reemplaza el archivo; dura milisegundos.
            if os.name != "nt" or intento == 99:
                raise
            time.sleep(0.01)
    return _contrato(r, carpeta.name)


def _datos(r):
    return {**{k: v for k, v in r.items() if k != "format"},
            "best": barrido.mejor(r["rows"], r["direction"])}


def consultar(id_):
    if not historial.id_valido(id_):
        raise ValueError("ID de optimización inválido")
    carpeta = raiz() / id_
    if not carpeta.is_dir():
        raise LookupError("No existe la optimización")
    r = _leer(carpeta)
    if r["state"] == "corriendo":
        try:
            with _exclusion(carpeta):
                r = _leer(carpeta)
                if r["state"] == "corriendo":
                    r.update(state="interrumpido", message="Optimización interrumpida")
                    historial._guardar(carpeta, r)
        except OSError as exc:
            if not cola._ocupado(exc):
                raise
    return _datos(r)


def listar():
    base = raiz()
    if not base.is_dir():
        return []
    informes = []
    for carpeta in sorted(base.iterdir()):
        if historial.id_valido(carpeta.name) and carpeta.is_dir():
            try:
                informes.append(consultar(carpeta.name))
            except (OSError, ValueError, TypeError, KeyError, RecursionError):
                informes.append({"optimization": carpeta.name, "state": "no_recuperable",
                                 "rows": [], "best": None, "message": "Informe no recuperable"})
    return informes


def cancelar(id_):
    if not historial.id_valido(id_):
        raise ValueError("ID de optimización inválido")
    with _CANDADO:
        vivo = _VIVOS.get(id_)
    if vivo is not None:
        vivo.set()
    r = consultar(id_)
    if vivo is None and r["state"] == "corriendo":
        raise RuntimeError("No disponible: optimización de otra sesión")
    return r


def _fuentes(carpeta, base, control):
    rutas = historial.verificar(carpeta, base, 0)
    fuentes = {}
    for n, ruta in rutas.items():
        esperado = base["inputs"][n]

        def copiar(destino, ruta=ruta, esperado=esperado):
            if historial._copiar(ruta, destino, esperado[0], control) != esperado:
                raise ValueError("Cambió una entrada del trabajo base")

        fuentes[n] = copiar
    return fuentes


def _lanzar(base, carpeta, argumentos, control, usar_cache):
    if control.is_set():
        raise InterruptedError("Optimización cancelada")
    if not tareas._puede_repetir(base):
        raise PermissionError("Cambió el paquete, configuración o autorización")
    fuentes = _fuentes(carpeta, base, control)
    return tareas._lanzar(base["plugin"], base["task"], base["declaration"], base["sha256"], argumentos,
                         entradas=fuentes, cancelacion=control, config_esperada=base["config"],
                         origenes=base.get("links"), usar_cache=usar_cache)


def _medir(trabajo, puerto, clave):
    resultado = tareas.resultado_listo(trabajo, puerto)
    return barrido.valor_objetivo(resultado.leer(), clave)


def iniciar(job, grilla, puerto, medida, direccion="min", max_corridas=20, max_segundos=300, usar_cache=False):
    if not historial.id_valido(job):
        raise ValueError("ID de trabajo base inválido")
    if direccion not in ("min", "max") or not _texto(medida, 128) or type(usar_cache) is not bool:
        raise ValueError("Objetivo u opción de caché inválidos")
    carpeta_base = tareas._base_historial() / job
    if not carpeta_base.is_dir():
        raise LookupError("No existe el trabajo base")
    base = historial.recuperar(carpeta_base)
    if not tareas._puede_repetir(base):
        raise ValueError("No disponible: elegí un trabajo base repetible")
    _, salidas = puertos.puertos(base["declaration"])
    if not isinstance(puerto, str) or salidas.get(puerto, {}).get("format") != "json":
        raise ValueError("Elegí un puerto de salida JSON")
    combinaciones = barrido.planificar(base["declaration"].get("args", {}), base["args"], grilla,
                                      max_corridas, max_segundos, ejecutor.valor_argumento)
    control = barrido.Control(max_segundos)
    id_ = secrets.token_hex(6)
    carpeta = raiz() / id_
    carpeta.mkdir(parents=True)
    cerrojo = _exclusion(carpeta)
    cerrojo.__enter__()
    r = {"format": 1, "optimization": id_, "base_job": job, "plugin": base["plugin"], "task": base["task"],
         "state": "corriendo", "rows": [], "total": len(combinaciones), "output": puerto, "metric": medida,
         "direction": direccion, "max_runs": max_corridas, "max_seconds": max_segundos,
         "use_cache": usar_cache, "message": ""}

    def publicar(fila, nueva):
        copia = {**fila, "message": " ".join(fila["message"].split())[:1000]}
        if nueva:
            r["rows"].append(copia)
        else:
            r["rows"][-1] = copia
        historial._guardar(carpeta, r)

    def seguir():
        estado, mensaje = "fallido", ""
        try:
            estado = barrido.recorrer(combinaciones, control,
                                      lambda args, c: _lanzar(base, carpeta_base, args, c, usar_cache),
                                      lambda t: _medir(t, puerto, medida), publicar)
        except Exception as exc:
            mensaje = " ".join(str(exc).split())[:1000] or "No se pudo guardar la optimización"
            _LOG.exception("Falló la optimización nativa")
        finally:
            try:
                r.update(state=estado, message=mensaje or {"listo": "Optimización terminada",
                         "cancelado": "Optimización cancelada", "tiempo": "Tiempo máximo alcanzado",
                         "fallido": "No se pudo continuar la optimización"}[estado])
                historial._guardar(carpeta, r)
            finally:
                cerrojo.__exit__(None, None, None)
                with _CANDADO:
                    _VIVOS.pop(id_, None)

    try:
        _contrato(r, id_)
        historial._guardar(carpeta, r)
        historial._sincronizar(carpeta.parent)
        historial._sincronizar(carpeta.parent.parent)
        inicial = _datos(r)
        inicial["rows"] = []
        with _CANDADO:
            _VIVOS[id_] = control
        threading.Thread(target=seguir, daemon=True, name=f"optimizar-{id_}").start()
    except BaseException:
        with _CANDADO:
            _VIVOS.pop(id_, None)
        cerrojo.__exit__(None, None, None)
        raise
    return inicial
