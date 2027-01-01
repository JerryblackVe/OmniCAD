"""Proceso aparte de un plugin Python (P-516): importa la rueda, declara lo suyo y atiende las llamadas de OmniCAD.

Corre sin Qt y sin ventana: `python -m omnicad.sdk_anfitrion <rueda.whl> <id>` (la app instalada lo atiende con
`--anfitrion-plugin`). Habla con OmniCAD por la entrada y la salida estándar, con mensajes de `sdk_codec`; todo lo
que el plugin imprime va al registro de OmniCAD, nunca al canal. Lo vivo de OmniCAD (la sesión, el documento, el
estado de un paso, el trazo de un boceto) llega como referencias: cada lectura es un pedido a OmniCAD, que mira si el
plugin tiene el permiso antes de contestar (`sdk_proceso`)."""
import inspect
import logging
import os
import sys
import threading
import time
import typing
from types import SimpleNamespace, UnionType

from . import sdk_codec as codec

_MODULOS_BASE = ("omnicad.",)
_IDENTIDAD = codec.Identidad()        # formas ya mandadas/recibidas (una cara de un cuerpo llega como esa cara)


class _Orilla:
    """El canal del lado del hijo: una sola conversación a la vez, con pedidos anidados en los dos sentidos."""

    def __init__(self, entrada, salida):
        self.entrada, self.salida, self._n = entrada, salida, 0
        self.atender = None
        self._cerrojo = threading.Lock()          # un hilo del plugin puede escribir (log) mientras se contesta

    def enviar(self, mensaje):
        with self._cerrojo:
            self.salida.write(codec.a_bytes(mensaje))
            self.salida.flush()

    def pedir(self, op, **datos):
        self._n += 1
        mio = self._n
        self.enviar({"id": mio, "op": op, **datos})
        while True:
            mensaje = codec.leer_mensaje(self.entrada)
            if mensaje is None:
                os._exit(0)                      # OmniCAD se cerró: sin dueño no se queda
            if mensaje.get("re") == mio:
                if "error" in mensaje:
                    raise _error_de(mensaje["error"])
                return mensaje.get("ok")
            self._responder(mensaje)

    def _responder(self, mensaje):
        try:
            valor = self.atender(mensaje["op"], mensaje)
            self.enviar({"re": mensaje["id"], "ok": valor})
        except BaseException as exc:             # un fallo del plugin vuelve como dato, no tumba al hijo
            if isinstance(exc, (KeyboardInterrupt, SystemExit)):
                raise
            self.enviar({"re": mensaje["id"], "error": _datos_de(exc)})

    def servir(self):
        while (mensaje := codec.leer_mensaje(self.entrada)) is not None:
            self._responder(mensaje)


class _RegistroAlAnfitrion(logging.Handler):
    """Manda los registros (`logging`) del plugin a OmniCAD, donde se ven igual que los de un plugin sin aislar."""

    def emit(self, record):
        try:
            ORILLA.enviar({"log": [record.name, record.levelno, record.getMessage()[:4000]]})
        except Exception:                          # el log nunca tumba al plugin
            pass


ORILLA = None
FUNCIONES, CLASES = [], []
PREFERENCIAS = {}


def _datos_de(exc):
    d = {"k": type(exc).__name__, "m": str(exc) or type(exc).__name__}
    for atributo in ("error_kind", "pistas", "campo"):
        if hasattr(exc, atributo):
            d[atributo] = getattr(exc, atributo)
    return d


def _error_de(d):
    from .timeline.operaciones import ErrorOperacion
    if d["k"] == "ErrorOperacion":
        return ErrorOperacion(d["m"], campo=d.get("campo", ""))
    if d["k"] == "ErrorAPI":
        from .api.errores import ErrorAPI
        return ErrorAPI(d.get("error_kind", "OPERATION_FAILED"), d["m"], d.get("pistas", ()))
    if d["k"] == "ValueError":           # `tarjeta.escribir` rechaza un valor: el plugin lo atrapa como en casa
        return ValueError(d["m"])
    return RuntimeError(d["m"])


# ---------------------------------------------------------------- lo vivo de OmniCAD, visto desde el plugin
class Metodo:
    def __init__(self, h, nombre):
        self._h, self._nombre = h, nombre

    def __call__(self, *args, **kw):
        return _recibir(ORILLA.pedir("invocar", h=self._h, n=self._nombre, a=_enviar(list(args)), kw=_enviar(kw)))


class Remoto:
    """Una cosa de OmniCAD que el plugin puede mirar pero no tener: cada lectura es un pedido y puede ser negada."""

    def __init__(self, h):
        object.__setattr__(self, "_h", h)

    def __getattr__(self, nombre):
        if nombre.startswith("_"):
            raise AttributeError(nombre)
        return _recibir(ORILLA.pedir("atributo", h=self._h, n=nombre))

    def __iter__(self):
        return iter(_recibir(ORILLA.pedir("iterar", h=self._h)))

    def __len__(self):
        return ORILLA.pedir("largo", h=self._h)

    def __bool__(self):
        return True

    def __getitem__(self, clave):
        return _recibir(ORILLA.pedir("item", h=self._h, k=_enviar(clave)))

    def __contains__(self, clave):
        return ORILLA.pedir("contiene", h=self._h, k=_enviar(clave))

    def __setattr__(self, nombre, valor):
        raise AttributeError("Un plugin no cambia el diseño asignando: usá las herramientas")


_DOCUMENTOS = {}    # asa negativa (el documento, ver `_objeto` en sdk_proceso) → su Remoto: el mismo objeto cada vez, para que sirva de clave


def _remoto(h):
    return _DOCUMENTOS.setdefault(h, Remoto(h)) if h < 0 else Remoto(h)


def _objeto(nombre, a):
    """Copia de una entidad, un cuerpo o un plano de OmniCAD (con sus formas ya leídas)."""
    if nombre == "Entidad":
        from .timeline.entidades import Entidad
        return Entidad(a["tipo"], a.get("forma"), a.get("cuerpo"), a.get("plano"), a.get("eje"), a.get("punto"))
    if nombre == "Plano":
        from .nucleo import geometria as geo
        plano = geo.Plano.desde_marco(a["origen"], a["normal"], a["u"], a.get("nombre", "Cara"))
        return plano
    return SimpleNamespace(**a)


def _funcion_del_otro(n):
    raise codec.ErrorCodec("OmniCAD no manda funciones")


def _recibir(valor):
    if isinstance(valor, dict) and "$met" in valor:
        return Metodo(valor["h"], valor["$met"])
    return codec.decodificar(valor, funcion=_funcion_del_otro, objeto=_objeto, referencia=_remoto, identidad=_IDENTIDAD)


def _enviar(valor):
    def funcion(f):
        if f not in FUNCIONES:
            FUNCIONES.append(f)
        return FUNCIONES.index(f)

    def clase(c):
        if c not in CLASES:
            CLASES.append(c)
        return CLASES.index(c)

    def referencia(o):
        return o._h if isinstance(o, Remoto) else None

    return codec.codificar(valor, funcion, clase, referencia, identidad=_IDENTIDAD)


# ---------------------------------------------------------------- las funciones públicas del SDK, hechas pedidos
def _llamar(sesion, nombre, args=None):
    return _recibir(ORILLA.pedir("llamar", h=sesion._h, nombre=nombre, a=_enviar(args or {})))


def _recorrer_documentos(origen, funcion, guardar=False, patron="*.omnicad"):
    """`sdk.recorrer_documentos` en el plugin aislado: OmniCAD lista, abre, guarda y cierra; la función corre acá."""
    from . import sdk
    o = [str(r) for r in origen] if isinstance(origen, (list, tuple)) else str(origen)
    rutas = ORILLA.pedir("doc_listar", o=o, p=patron)
    return sdk._recorrer(
        rutas, funcion, guardar, lambda r: _recibir(ORILLA.pedir("doc_abrir", ruta=r)),
        lambda s: ORILLA.pedir("doc_guardar", h=s._h), lambda s: ORILLA.pedir("doc_cerrar", h=s._h))


def _preguntar(sesion, texto, opciones=("Sí", "No"), defecto=None):
    """`sdk.preguntar` en el plugin aislado: la ventana (o las respuestas del agente) contesta en OmniCAD."""
    from . import sdk
    texto, opciones = sdk._validar_pregunta(texto, opciones, defecto)
    return ORILLA.pedir("preguntar", h=sesion._h, t=texto, o=opciones, d=defecto)


def _resolver_seleccion(valor, estado, tipo):
    return _recibir(ORILLA.pedir("resolver", h=estado._h, v=_enviar(valor), tipo=tipo))


def _resolver_perfiles(valor, estado):
    return _recibir(ORILLA.pedir("perfiles", h=estado._h, v=_enviar(valor)))


def _aplicar_resultado(estado, ctx, op_id, herramienta, operacion, objetivo="", tipo="solido", apoyos=None,
                       limites=None):
    return _recibir(ORILLA.pedir("aplicar", h=estado._h, c=ctx._h, a=_enviar(
        [op_id, herramienta, operacion, objetivo, tipo, apoyos, limites])))


def _mostrar(self, doc, nombre, dibujos, fija=False):
    ORILLA.pedir("mostrar", h=doc._h, nombre=nombre, d=_enviar(list(dibujos)), fija=bool(fija))


def _rayo_contra_cuerpos(doc, rayo):
    """`sdk.rayo_contra_cuerpos` en el plugin aislado: los cuerpos están en OmniCAD, que corta el rayo."""
    return _recibir(ORILLA.pedir("rayo", h=doc._h, r=_enviar(rayo)))


def _datos(self, sesion, cuerpo=None):
    return _recibir(ORILLA.pedir("datos", h=sesion._h, cuerpo=cuerpo))


def _guardar_datos(self, sesion, datos, cuerpo=None):
    ORILLA.pedir("guardar_datos", h=sesion._h, cuerpo=cuerpo, d=_enviar(datos))


def _guardar_preferencias(self, valores):
    nuevas = _recibir(ORILLA.pedir("guardar_preferencias", v=_enviar(valores)))     # solo las propias: lo fija el anfitrión
    PREFERENCIAS.update(nuevas)
    return nuevas


def _preferencias(nombre):
    """Lo guardado sobre los valores por defecto que el plugin declaró."""
    from . import sdk
    plugin = sdk.CARGADOS.get(nombre)
    defectos = {k: d for k, (_e, d, _a) in plugin._preferencias.items()} if plugin else {}
    return {**defectos, **PREFERENCIAS}


def _conectar(sdk):
    """Antes de importar el plugin: lo que usa de OmniCAD pasa a ser un pedido."""
    sdk.llamar = _llamar
    sdk.recorrer_documentos = _recorrer_documentos
    sdk.preguntar = _preguntar
    sdk.resolver_seleccion = _resolver_seleccion
    sdk.resolver_perfiles = _resolver_perfiles
    sdk.preferencias_de = _preferencias
    sdk._comprobar_dependencia = lambda nombre, minima: ORILLA.pedir("dependencia", n=nombre, v=minima)   # lo decide OmniCAD
    sdk.Plugin.mostrar, sdk.Plugin.datos, sdk.Plugin.guardar_datos = _mostrar, _datos, _guardar_datos
    sdk.Plugin.guardar_preferencias = _guardar_preferencias
    sdk.aplicar_resultado = _aplicar_resultado
    sdk.rayo_contra_cuerpos = _rayo_contra_cuerpos
    # B-1333: acá adentro vive solo ESTE plugin. Sin esto, el primer `omnicad.api` (errores, selectores, trabajos) cargaba
    # los plugins autorizados e instalaba los de fábrica dentro del aislamiento, y el pedido no contestaba
    sdk._cargar_plugins = lambda *a, **k: None
    _parchar_operaciones_al_importar()


def _temporales_que_el_plugin_pueda_usar():
    """B-1333: en Windows `tempfile` crea sus carpetas con modo 0o700, que desde Python 3.12.4 es una lista de permisos
    para el dueño, SYSTEM y administradores: el AppContainer queda afuera y `mkdtemp` reintenta sin fin. Sin ese modo,
    la carpeta hereda los permisos de la carpeta del plugin (la persona y su perfil), igual que el resto."""
    crear = os.mkdir
    os.mkdir = lambda ruta, mode=0o777, **k: crear(ruta, 0o777 if mode == 0o700 else mode, **k)


def _parchar_operaciones_al_importar():
    """P-524: `timeline.operaciones` trae OCP (~190 MB y ~1 s); solo se importa si el plugin lo pide, y recién ahí se le
    cambia `aplicar_resultado` por el pedido a OmniCAD (también en lo que lo importe por nombre después)."""
    import importlib.abc
    import importlib.util

    class Parchador(importlib.abc.MetaPathFinder):
        def find_spec(self, nombre, ruta=None, destino=None):
            if nombre != "omnicad.timeline.operaciones":
                return None
            sys.meta_path.remove(self)
            spec = importlib.util.find_spec(nombre)
            ejecutar = spec.loader.exec_module

            def exec_parchado(modulo):
                ejecutar(modulo)
                modulo.aplicar_resultado = _aplicar_resultado

            spec.loader.exec_module = exec_parchado
            return spec

    sys.meta_path.insert(0, Parchador())


# ---------------------------------------------------------------- el manifiesto
def _anotacion(t):
    if t is inspect.Parameter.empty or t is typing.Any:
        return {"n": "Any"}
    if t is type(None):
        return {"n": "None"}
    origen, args = typing.get_origin(t), typing.get_args(t)
    if origen is typing.Literal:
        return {"lit": list(args)}
    if origen is typing.Union or origen is UnionType:
        return {"uni": [_anotacion(a) for a in args]}
    if origen in (list, dict, tuple):
        return {"gen": origen.__name__, "args": [_anotacion(a) for a in args]}
    return {"n": getattr(t, "__name__", str(t))}


def _firma(funcion):
    try:
        tipos = typing.get_type_hints(funcion)
    except Exception:
        tipos = {}
    parametros = [{"n": p.name, "k": p.kind.name, "def": _enviar(None if p.default is inspect.Parameter.empty else p.default),
                   "sin": p.default is inspect.Parameter.empty, "t": _anotacion(tipos.get(p.name, inspect.Parameter.empty))}
                  for p in inspect.signature(funcion).parameters.values()]
    return {"p": parametros, "doc": inspect.getdoc(funcion) or "", "nombre": getattr(funcion, "__name__", "f")}


def _descriptor_de_clase(clase):
    cadena = []
    for c in clase.__mro__:
        if c.__module__.startswith(_MODULOS_BASE):
            base = c
            break
        cadena.append(c)
    propios = {}
    for c in reversed(cadena):             # lo de una clase intermedia o un mixin del plugin también viaja
        propios.update(vars(c))
    if any(isinstance(v, (staticmethod, classmethod, property)) for v in propios.values()):
        raise ValueError(f"{clase.__name__}: una operación de plugin no admite métodos estáticos, de clase ni propiedades")
    metodos = [n for n, v in propios.items() if inspect.isfunction(v)]
    datos = {n: v for n, v in propios.items() if not n.startswith("__") and not callable(v)}
    return {"base": [base.__module__, base.__name__], "nombre": clase.__name__, "doc": clase.__doc__,
            "metodos": metodos, "datos": _enviar(datos)}


_EVENTOS_RAPIDOS = ("puntero", "tecla", "seleccion_cambiada")      # se disparan muchas veces por segundo
_ATRIBUTOS = ("_requiere", "_herramientas", "_comandos", "_paneles", "_barras", "_contextos", "_acciones", "_vivas",
              "_bocetos", "_vistas", "_ubicaciones", "_siguientes", "_temas", "_menus", "_iconos", "_eventos", "_preferencias",
              "_pref_tipos", "_formatos", "_trabajos", "_clic_derecho", "_datos_version", "_migraciones", "_estilos")


def _manifiesto(plugin):
    for clase in plugin._operaciones:
        CLASES.append(clase)
    estado = {a: _enviar(getattr(plugin, a)) for a in _ATRIBUTOS}
    firmas = {nombre: _firma(f) for nombre, (_d, _m, f) in plugin._herramientas.items()}
    return {"version_api": plugin.version_api, "sdk_minimo": plugin.sdk_minimo, "descripcion": plugin.descripcion,
            "operaciones": [_enviar(c) for c in plugin._operaciones], "estado": estado, "firmas": firmas,
            "herr": {n: _enviar(f)["$fn"] for n, (_d, _m, f) in plugin._herramientas.items()},
            "vistas": {str(k): _enviar(f)["$fn"] for k, f in plugin._vistas.items()},
            "rapidas": [_enviar(f)["$fn"] for n, f in plugin._eventos if n in _EVENTOS_RAPIDOS],
            "clases": [_descriptor_de_clase(c) for c in plugin._operaciones], "n_funciones": len(FUNCIONES)}


# ---------------------------------------------------------------- lo que OmniCAD pide
def _atender(op, m):
    if op == "funcion":
        PREFERENCIAS.update(_recibir(m["prefs"]))
        resultado = FUNCIONES[m["fn"]](*_recibir(m["a"]), **_recibir(m["kw"]))
        return _enviar(resultado)
    if op == "metodo_op":
        clase = CLASES[m["k"]]
        p = _recibir(m["p"])
        from .sdk import admitir_campos
        admitir_campos(clase)
        paso = clase(m["paso_id"], m["nombre"], m["suprimida"], **p)
        PREFERENCIAS.update(_recibir(m["prefs"]))
        return _enviar(getattr(paso, m["metodo"])(*_recibir(m["a"])))
    if op == "preferencias":
        PREFERENCIAS.clear()
        PREFERENCIAS.update(_recibir(m["prefs"]))
        return None
    if op == "trabajo":                            # P-506: los trabajos largos viven en este proceso
        from . import sdk_trabajos
        return sdk_trabajos.servir(m["accion"], m.get("ident"), m.get("espera", 0.0))
    if op == "cerrar":
        os._exit(0)
    raise ValueError(f"Pedido desconocido: {op!r}")


def _pid_de_omnicad(argv):
    """El PID de OmniCAD que `sdk_proceso._argv` pone como tercer argumento, o None."""
    return int(argv[2]) if len(argv) > 2 and argv[2].isascii() and argv[2].isdigit() else None


def _vigilar_padre(padre=None):
    """B-1327: el hijo se va solo si OmniCAD muere, aunque su entrada no llegue a cerrarse (un hermano que heredó la
    tubería) y el Job Object no lo alcance. Windows: espera a OmniCAD (`padre`, su PID: el padre directo puede ser el
    lanzador del venv); POSIX: mira que no lo adopte otro (el padre directo, que ahí sí es OmniCAD)."""
    padre = padre if padre and sys.platform == "win32" else os.getppid()
    if padre <= 1:          # dentro de un espacio de nombres propio el padre no se ve: queda lo demás
        return

    def esperar():
        if sys.platform == "win32":
            import ctypes
            k32 = ctypes.windll.kernel32
            k32.OpenProcess.restype = ctypes.c_void_p
            k32.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
            manejador = k32.OpenProcess(0x00100000, False, padre)       # SYNCHRONIZE
            if not manejador:       # confinado: no puede mirar al padre; queda el Job Object
                return
            k32.WaitForSingleObject(manejador, 0xFFFFFFFF)
        else:
            while os.getppid() == padre:
                time.sleep(1)
        os._exit(0)
    threading.Thread(target=esperar, daemon=True, name="vigilar-padre").start()


def _apartar_canales():
    """(entrada, salida) del canal con OmniCAD, en descriptores propios; los estándar quedan para el plugin."""
    entrada, salida = os.fdopen(os.dup(0), "rb"), os.fdopen(os.dup(1), "wb")
    # B-1333: sin `os.devnull`: en Windows el AppContainer puede no dejar abrir NUL (lo decide el permiso del dispositivo)
    vacia, punta = os.pipe()                      # la entrada del plugin: una tubería ya cerrada da fin de archivo
    os.close(punta)
    os.dup2(vacia, 0)
    os.close(vacia)
    os.dup2(2, 1)                                 # lo que el plugin imprime no puede mezclarse con el canal
    sys.stdin, sys.stdout = open(0, closefd=False), sys.stderr
    if sys.platform == "win32":
        # B-2137: en un proceso de ventana (pythonw, la app instalada) el CRT no le avisa a Windows de `dup2`: los canales
        # estándar quedaban en el handle ya cerrado y una DLL con su propio runtime de C no se inicializaba (1114, OCP).
        import ctypes
        import msvcrt
        k32 = ctypes.WinDLL("kernel32")
        k32.SetStdHandle.argtypes = [ctypes.c_ulong, ctypes.c_void_p]
        for fd in (0, 1, 2):
            k32.SetStdHandle((-10 - fd) & 0xFFFFFFFF, msvcrt.get_osfhandle(fd))
    return entrada, salida


def principal(argv):
    global ORILLA
    _vigilar_padre(_pid_de_omnicad(argv))
    os.environ["OMNICAD_SIN_FABRICA"] = "1"      # B-2096: acá adentro (y en lo que lance) nunca se ponen plugins de fábrica
    ruta, nombre = argv[0], argv[1]
    entrada, salida = _apartar_canales()
    if sys.platform == "win32":
        _temporales_que_el_plugin_pueda_usar()
    ORILLA = _Orilla(entrada, salida)
    ORILLA.atender = _atender
    logging.getLogger().addHandler(_RegistroAlAnfitrion())
    logging.getLogger().setLevel(logging.INFO)
    inicio = codec.leer_mensaje(entrada)
    try:
        from pathlib import Path

        from . import sdk, sdk_paquetes
        _conectar(sdk)
        PREFERENCIAS.update(_recibir(inicio["prefs"]))
        punto = sdk_paquetes.inspeccionar(Path(ruta), sdk.GRUPO_ENTRADA, sdk._id_valido)
        plugin = sdk_paquetes.cargar(punto, Path(ruta))
        if not isinstance(plugin, sdk.Plugin):
            raise ValueError("El punto de entrada debe ser un objeto Plugin (plugin = Plugin(2))")
        plugin.id = nombre
        sdk.CARGADOS[nombre] = plugin
        respuesta = {"re": inicio["id"], "ok": _manifiesto(plugin)}
    except BaseException as exc:
        respuesta = {"re": inicio["id"], "error": _datos_de(exc)}
    ORILLA.enviar(respuesta)
    if "error" in respuesta:
        return 1
    ORILLA.servir()
    return 0


if __name__ == "__main__":
    sys.exit(principal(sys.argv[1:]))
