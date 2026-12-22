"""SDK 1.43 (P-506): trabajo largo de un plugin Python, con avance y cancelar. Sin Qt.

Un plugin .whl corre en su propio proceso (`sdk_proceso`): ahí viven sus trabajos y OmniCAD los consulta con el pedido
«trabajo» (`consultar`). Un plugin que corre en la app los tiene en la app. El id lleva el del plugin: «plugin:3».

La función del plugin corre en un hilo, con copias de los valores de la tarjeta y SIN sesión ni documento: el diseño no
es seguro entre hilos. Calcula, avisa cómo va (`trabajo.avance`) y devuelve un dict; aplicarlo al diseño es otra
`@plugin.accion` que lo lee con `get_plugin_job`. Cancelar corta en el próximo `avance`."""
import itertools
import json
import threading
import time
from copy import deepcopy

TOPE_ACTIVOS = 4          # trabajos corriendo a la vez en toda la app
TOPE_GUARDADOS = 20       # trabajos terminados que se recuerdan
TOPE_RESULTADO = 1 << 20  # 1 MiB de JSON
TOPE_TEXTO = 200
ACTIVO, LISTO, CANCELADO, FALLO = "running", "done", "cancelled", "failed"

_LOCK = threading.RLock()
_TRABAJOS = {}            # id → Trabajo, en orden de creación
_CONTADOR = itertools.count(1)


class Cancelado(BaseException):
    """Lo lanza `Trabajo.avance` al cancelar. Es BaseException: un `except Exception` del plugin no la traga."""


class Trabajo:
    """Lo que recibe la función del plugin: `avance(fraccion, texto)` y `cancelado`."""

    def __init__(self, ident, plugin, nombre, titulo):
        self.id, self.plugin, self.nombre, self.titulo = ident, plugin, nombre, titulo
        self.estado, self.progreso, self.texto, self.resultado, self.error = ACTIVO, 0.0, "", None, ""
        self._cancelar = threading.Event()
        self._fin = threading.Event()

    @property
    def cancelado(self):
        return self._cancelar.is_set()

    def avance(self, fraccion, texto=""):
        """Anota cómo va (`fraccion` de 0 a 1, `texto` corto) y, si se pidió cancelar, corta el trabajo."""
        if self._cancelar.is_set():
            raise Cancelado
        with _LOCK:
            self.progreso = min(1.0, max(0.0, float(fraccion)))
            self.texto = str(texto)[:TOPE_TEXTO]

    def a_dict(self, con_resultado=True):
        with _LOCK:
            d = {"job": self.id, "plugin": self.plugin, "task": self.nombre, "title": self.titulo,
                 "state": self.estado, "progress": round(self.progreso, 3), "text": self.texto}
            if self.error:
                d["error"] = self.error
            if con_resultado and self.estado == LISTO:
                d["result"] = deepcopy(self.resultado)
            return d

    def esperar(self, tiempo=None):
        """Espera a que termine (para pruebas y scripts); True si terminó."""
        return self._fin.wait(tiempo)


def _correr(trabajo, funcion, valores):
    try:
        resultado = funcion(trabajo, valores)
        resultado = {} if resultado is None else resultado
        if not isinstance(resultado, dict) or len(json.dumps(resultado)) > TOPE_RESULTADO:
            raise ValueError("el trabajo devuelve un dict que entre en JSON, de hasta 1 MiB")
        estado, texto = LISTO, ""
        with _LOCK:
            trabajo.resultado, trabajo.progreso = resultado, 1.0
    except Cancelado:
        estado, texto = CANCELADO, ""
    except BaseException as exc:  # incluso un sys.exit() del plugin: si no, el trabajo quedaría «running» y ocuparía un cupo para siempre
        estado, texto = FALLO, (str(exc) or type(exc).__name__)[:TOPE_TEXTO]
    with _LOCK:
        trabajo.estado, trabajo.error = estado, texto
    trabajo._fin.set()


def iniciar(plugin, nombre, titulo, funcion, valores):
    """Lanza `funcion(trabajo, valores)` en un hilo y devuelve el `Trabajo`. Lanza ErrorAPI si ya hay demasiados."""
    from .api.errores import error
    with _LOCK:
        if sum(t.estado == ACTIVO for t in _TRABAJOS.values()) >= TOPE_ACTIVOS:
            raise error("INVALID_ARGUMENTS", f"Ya hay {TOPE_ACTIVOS} trabajos de plugins corriendo.",
                        "Esperá a que termine uno o cancelalo con cancel_plugin_job.")
        trabajo = Trabajo(f"{plugin}:{next(_CONTADOR)}", plugin, nombre, titulo)
        _TRABAJOS[trabajo.id] = trabajo
        for viejo in [t.id for t in _TRABAJOS.values() if t.estado != ACTIVO][:-TOPE_GUARDADOS]:
            del _TRABAJOS[viejo]
    threading.Thread(target=_correr, args=(trabajo, funcion, deepcopy(valores)), daemon=True,
                     name=f"plugin_{plugin}__{nombre}").start()
    return trabajo


def trabajo(ident):
    """El trabajo con ese id; KeyError si no existe (o ya se olvidó)."""
    with _LOCK:
        return _TRABAJOS[ident]


def trabajos():
    with _LOCK:
        return list(_TRABAJOS.values())


def activos():
    return [t for t in trabajos() if t.estado == ACTIVO]


def cancelar(ident):
    """Pide cancelar; corta en el próximo `avance` del plugin. Un trabajo que ya terminó no cambia."""
    t = trabajo(ident)
    t._cancelar.set()
    return t


def cancelar_de(plugin):
    """Cancela los trabajos de un plugin (al recargarlo o quitarlo)."""
    for t in activos():
        if t.plugin == plugin:
            t._cancelar.set()


def esperar_todos(tiempo=5.0):
    """Para las pruebas: espera a que no quede ninguno activo."""
    limite = time.monotonic() + tiempo
    while activos() and time.monotonic() < limite:
        time.sleep(0.01)


def servir(accion, ident=None, espera=0.0):
    """Lo que se pide en el proceso donde viven los trabajos: «lista», «estado» o «cancelar» (esperando hasta `espera`
    s a que corte). None si el trabajo no existe."""
    if accion == "lista":
        return [t.a_dict(con_resultado=False) for t in trabajos()]
    try:
        t = cancelar(ident) if accion == "cancelar" else trabajo(ident)
    except KeyError:
        return None
    if accion == "cancelar" and espera:
        t.esperar(espera)
    return t.a_dict()


def _anfitriones():
    """{id: proceso} de los plugins aislados que declaran trabajos."""
    from . import sdk
    return {n: h for n, p in list(sdk.CARGADOS.items()) if getattr(p, "_trabajos", None)
            and (h := getattr(p, "_anfitrion", None)) is not None}


def _propios(plugin, datos):
    """B-1632: de lo que un plugin dice de sus trabajos, solo lo que de verdad es suyo y cabe en lo que se guarda: un proceso
    que miente (otro id, otro plugin, no-lista, mil filas) no se mete en la lista de los demás."""
    if not isinstance(datos, list):
        return []
    propios = [d for d in datos if isinstance(d, dict) and d.get("plugin") == plugin
               and isinstance(d.get("job"), str) and d["job"].partition(":")[0] == plugin]
    return propios[:TOPE_ACTIVOS + TOPE_GUARDADOS]


def consultar(accion, ident=None, espera=0.0):
    """`servir` visto desde la app: manda el pedido al proceso del plugin dueño del trabajo (o lo resuelve acá). Sin
    `ident`, la lista de todos. KeyError si no existe."""
    if ident is None:
        lista = servir("lista")
        for nombre, host in _anfitriones().items():
            try:
                lista += _propios(nombre, host._dec(host.llamar("trabajo", accion="lista")))
            except Exception:       # un plugin caído no tapa a los demás
                continue
        return lista
    host = _anfitriones().get(ident.partition(":")[0])
    r = servir(accion, ident, espera) if host is None else host._dec(
        host.llamar("trabajo", accion=accion, ident=ident, espera=espera))
    if r is None:
        raise KeyError(ident)
    return r
