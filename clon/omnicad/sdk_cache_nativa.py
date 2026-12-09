"""P-270: clave de caché de resultados, sin Qt ni dependencias."""
import hashlib
import json
import platform
import shutil

from . import VERSION

AVISO = "Resultado reutilizado de caché"


def clave(registro):
    """Solo identidad y contenido efectivo, nunca rutas ni estado del trabajo."""
    from .sdk_paquetes_nativos import VERSION_SDK

    campos = ("plugin", "task", "sha256", "declaration", "args", "config", "inputs")
    contenido = {k: registro[k] for k in campos}
    declarados = registro["declaration"].get("args", {})
    # valor_argumento() del ejecutor convierte los float a repr(float(valor)).
    contenido["args"] = {k: float(v) if declarados.get(k, {}).get("type") == "float" else v
                         for k, v in registro["args"].items()}
    contenido.update(version_clave=2, aplicacion=VERSION, sdk=VERSION_SDK, sistema=platform.system(),
                     arquitectura=platform.machine(), sistema_version=platform.release())
    return hashlib.sha256(json.dumps(contenido, sort_keys=True, ensure_ascii=True,
                                     allow_nan=False, separators=(",", ":")).encode("utf-8")).hexdigest()


def permitida(manifiesto, tarea_id):
    """Nunca omitir una autoprueba ni un recurso cuya identidad no está en la clave."""
    from .sdk_puertos_nativos import puertos

    tarea = manifiesto.get("tasks", {}).get(tarea_id)
    return bool(tarea and puertos(tarea)[1] and tarea_id not in manifiesto.get("self_tests", {}).values()
                and not tarea.get("gpu") and manifiesto.get("format", 1) in (1, 2, 3, 4, 5, 6))


def datos(registro):
    origen = registro.get("cache_source")
    return {"cache_hit": True, "cache_source": origen} if origen and registro.get("state") == "listo" else {}


class EjecucionReutilizada:
    """Adaptador del ejecutor: las salidas copiadas siguen la revisión normal."""
    def __init__(self, carpeta):
        self.carpeta = carpeta
        self.estado = "terminado"
        self.progreso = 1.0
        self.mensaje = AVISO
        self.salida_motor = ""

    def esperar(self, timeout=None):
        return self.estado

    def cancelar(self):
        self.estado = "cancelado"
        self.mensaje = "Tarea cancelada"

    def descartar(self):
        shutil.rmtree(self.carpeta, ignore_errors=True)
