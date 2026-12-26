"""P-268 etapa 3a: la geometría de las tareas de plugins nativos. El motor recibe una copia STEP o STL de los cuerpos
elegidos (nunca el objeto vivo) y su resultado se valida antes de verse; aplicarlo agrega UN paso del timeline que
guarda la geometría en la receta (el de Crear operación base, o el de Insertar malla): el documento se abre igual sin
el plugin y se deshace con un Ctrl+Z.

Etapa 3b: `iniciar` / `trabajo` / `cancelar` son el único registro de trabajos; lo usan la tarjeta de la ventana, el
Asistente IA, el MCP y la CLI (las herramientas `*_plugin_task`)."""
import json
import math
import secrets
import threading
from pathlib import Path

import numpy as np

from . import sdk_cache_nativa as cache
from . import sdk_datos_nativos as datos
from . import sdk_ejecutor_nativo as ejecutor
from . import sdk_enlaces_nativos as enlaces
from . import sdk_gestor_nativo as gestor
from . import sdk_historial_nativo as historial
from . import sdk_paquetes_nativos as paquetes
from . import sdk_puertos_nativos as puertos
from .nucleo import geometria as geo
from .nucleo import intercambio
from .nucleo import malla as ml
from .nucleo.comparar_malla import TOPE_TRIANGULOS
from .timeline.operaciones import OpOperacionBase
from .timeline.ops_malla import OpInsertarMalla

CAJA_MAXIMA = 1e6           # mm: un resultado que llega a 1 km del origen es basura del motor
TOPE_RESULTADO = {n: f["tope_bytes"] for n, f in paquetes.REGISTRO_FORMATOS.items()}


def escribir_entrada(cuerpos, formato):
    """La función que deja la copia de `cuerpos` en la carpeta del trabajo (`iniciar_tarea(..., entrada=)`)."""
    if not cuerpos:
        raise ValueError("Elegí al menos un cuerpo para la tarea")
    if formato not in paquetes.REGISTRO_FORMATOS:
        raise ValueError("Formato de entrada desconocido")
    escribir = paquetes.REGISTRO_FORMATOS[formato]["escribir"]
    return lambda ruta: escribir(cuerpos, ruta)


def _leer_stl(ruta):
    resultado = ml.leer_stl(ruta)
    if len(resultado.caras) > TOPE_TRIANGULOS:
        raise ValueError(f"El resultado tiene más de {TOPE_TRIANGULOS:,} triángulos".replace(",", "."))
    return resultado, resultado.caja()


def _leer_step(ruta):
    resultado = intercambio.leer_step(ruta)
    if not geo.caras(resultado) or not geo.es_valida(resultado):
        raise ValueError("El resultado del motor no es una geometría válida con caras")
    return resultado, geo.caja_envolvente(resultado)


def _leer_3mf(ruta):
    resultado = ml.leer_3mf(ruta, tope_triangulos=TOPE_TRIANGULOS)
    if len(resultado.caras) > TOPE_TRIANGULOS:
        raise ValueError("3MF: demasiados triángulos")
    return resultado, resultado.caja()


def _leer_brep(ruta):
    resultado = intercambio.leer_brep(ruta)
    if not geo.caras(resultado) or not geo.es_valida(resultado):
        raise ValueError("BREP: geometría inválida")
    return resultado, geo.caja_envolvente(resultado)


def leer_resultado(ruta, formato):
    """Lee y valida lo que dejó el motor: una forma OCC (STEP) o una `Malla` (STL). ValueError si no sirve."""
    ruta = Path(ruta)
    if formato not in paquetes.REGISTRO_FORMATOS:
        raise ValueError("Formato de salida desconocido")
    if not ruta.is_file():
        raise ValueError("El motor terminó sin dejar resultado")
    if ruta.stat().st_size > TOPE_RESULTADO[formato]:
        raise ValueError(f"El resultado pesa más de {TOPE_RESULTADO[formato] // 2**20} MiB")
    try:
        resultado, caja = paquetes.REGISTRO_FORMATOS[formato]["leer"](ruta)
    except geo.ErrorGeometria as e:
        raise ValueError(f"El resultado del motor no se pudo leer: {e}") from e
    if isinstance(resultado, datos.Datos):
        return resultado
    if caja is None or not all(math.isfinite(v) and abs(v) <= CAJA_MAXIMA for punto in caja for v in punto):
        raise ValueError("El resultado del motor está vacío o lejos del origen (más de 1 km)")
    return resultado


def aplicar(doc, plugin, resultado, nombre):
    """Agrega `resultado` (de `leer_resultado`) como un paso nuevo llamado `nombre`; los cuerpos de antes quedan.
    Pide el permiso «aplicar_resultados» del plugin y que siga autorizado; sin él, el resultado solo se ve o se
    exporta. Devuelve el paso."""
    registro = gestor.instalados().get(plugin)
    if registro is None or "aplicar_resultados" not in registro["manifest"]["permissions"]:
        raise PermissionError(f"El plugin {plugin} no pide permiso para cambiar el documento: el resultado se puede "
                              "ver o exportar, no aplicar")
    if not gestor.concedido(plugin):
        raise PermissionError(f"El plugin {plugin} no está autorizado: autorizalo en Archivo › Administrar plugins")
    op_id = doc.nuevo_id()
    if isinstance(resultado, ml.Malla):
        op = OpInsertarMalla(op_id, nombre, archivo=nombre, datos=resultado.a_dict())
    else:
        tipo = "solido" if geo.solidos(resultado) else "superficie"
        op = OpOperacionBase(op_id, nombre, cuerpos=[{"id": f"{op_id}.plugin", "nombre": nombre, "tipo": tipo,
                                                      "apariencia": None, "brep": intercambio.brep_a_texto(resultado)}])
    doc.agregar(op)
    return op


# --- P-268 etapa 3b: un solo registro de trabajos ---
TOPE_TERMINADOS = 10        # trabajos terminados que se recuerdan (cada uno puede guardar una malla grande)
ACTIVOS = ("en_cola", "corriendo", "revisando")
_TRABAJOS = {}
_CANDADO = threading.Lock()


class Trabajo:
    """Una tarea lanzada. Un hilo espera al motor y, si terminó bien, lee y revisa el resultado fuera del hilo de la
    ventana; recién ahí pasa a «listo». El historial se publica antes de borrar la carpeta temporal.
    La memoria conserva solo los últimos trabajos terminados."""

    def __init__(self, plugin, tarea_id, tarea, ejecucion, archivo=None):
        self.id, self.plugin, self.tarea_id = ejecucion.carpeta.name, plugin, tarea_id
        self.titulo, self.tarea = tarea["title"], tarea
        self.archivo = archivo
        self.sha_paquete = archivo.registro["sha256"] if archivo is not None else None
        self.formato = tarea.get("output")
        self.resultados = {}
        self.vistas_datos = {}
        self._cancelado = threading.Event()
        self._publicacion = threading.Lock()
        self.ejecucion, self.estado, self.mensaje, self.resultado = (
            ejecucion, getattr(ejecucion, "estado", "corriendo"), "", None)
        if self.estado not in ACTIVOS:
            self.estado = "corriendo"
        self._hilo = threading.Thread(target=self._seguir, daemon=True, name=f"tarea-{self.id}")
        self._hilo.start()

    @property
    def estado(self):
        if self._estado == "en_cola" and getattr(self.ejecucion, "estado", "corriendo") == "corriendo":
            return "corriendo"
        return self._estado

    @estado.setter
    def estado(self, valor):
        self._estado = valor

    @property
    def progreso(self):
        return 1.0 if self.estado == "listo" else self.ejecucion.progreso

    def esperar(self, timeout=None):
        self._hilo.join(timeout)
        return self.estado

    @property
    def aviso_dispositivo(self):
        return getattr(self.ejecucion, "aviso_dispositivo", "")

    def datos(self):
        from .sdk_gpu_nativa import datos_dispositivo

        estado = self.estado
        return {"job": self.id, "plugin": self.plugin, "task": self.tarea_id, "title": self.titulo,
                "state": estado, "progress": None if estado == "en_cola" else self.progreso,
                "message": "En cola: esperando turno" if estado == "en_cola" else self.mensaje or self.ejecucion.mensaje,
                "has_result": self.estado == "listo" and bool(self.resultados), "engine_output": self.ejecucion.salida_motor[-2000:],
                "recovered": False, "can_retry": self.estado not in ACTIVOS and self.archivo is not None
                and _puede_repetir(self.archivo.registro),
                **({"links": self.archivo.registro["links"]}
                   if self.archivo is not None and "links" in self.archivo.registro else {}),
                **(cache.datos(self.archivo.registro) if self.archivo is not None and self.estado == "listo" else {}),
                **datos_dispositivo(self.ejecucion)}

    def cancelar(self):
        with self._publicacion:
            if self.estado in ACTIVOS:
                self._cancelado.set()
                self.ejecucion.cancelar()

    def _seguir(self):
        estado = self.ejecucion.esperar()
        con_salida = estado == "terminado"
        mensaje = self.ejecucion.mensaje
        resultados, vistas = {}, {}
        if estado == "terminado":
            self.estado = "revisando"
            try:
                if not self._cancelado.is_set():
                    carpeta = (self.archivo.copiar_salidas(self.ejecucion.carpeta) if self.archivo is not None
                               else self.ejecucion.carpeta)
                    resultados = puertos.leer_salidas(carpeta, self.tarea, paquetes.EXTENSIONES,
                                                     TOPE_RESULTADO, leer_resultado)
                    vistas = {n: datos.vista_previa(s["resultado"]) for n, s in resultados.items()
                              if isinstance(s["resultado"], datos.Datos)}
                estado = "listo"
            except OSError as error:
                estado, mensaje = ("no_recuperable", historial.NO_RECUPERABLE) if self.archivo is not None else (
                    "fallido", str(error) or type(error).__name__)
            except Exception as error:          # hilo aparte: una falla rara no puede dejarlo «revisando» para siempre
                estado, mensaje = "fallido", str(error) or type(error).__name__
        with self._publicacion:
            if self._cancelado.is_set():
                estado, mensaje = "cancelado", "Tarea cancelada"
            if self.archivo is not None:
                try:
                    self.archivo.finalizar(estado, mensaje, self.ejecucion.salida_motor)
                except (OSError, ValueError):
                    estado, mensaje = "no_recuperable", historial.NO_RECUPERABLE
                finally:
                    self.archivo.cerrar()
            if (con_salida or isinstance(self.ejecucion, cache.EjecucionReutilizada)) and (
                    self.archivo is None or estado in ("listo", "cancelado")):
                self.ejecucion.descartar()
            if estado == "listo":
                self.resultados = resultados
                self.vistas_datos = vistas
                if len(resultados) == 1:
                    self.resultado = next(iter(resultados.values()))["resultado"]
            self.mensaje, self.estado = mensaje, estado
        with _CANDADO:
            _recortar_memoria()


def instantanea_parametros(doc):
    """Valores numéricos en la unidad declarada, sin redondear ni evaluar código del motor."""
    from .timeline.parametros import TEXTO, unidad_de

    if doc is None:
        raise ValueError("Falta el documento para los parámetros")
    valores = doc.parametros.valores()
    salida = {}
    for p in doc.parametros:
        if p.tipo == TEXTO:
            continue
        if p.nombre not in valores:
            raise ValueError(f"Parámetro sin valor: {p.nombre}")
        valor = float(unidad_de(p.tipo, p.unidad).desde_interno(valores[p.nombre]))
        if not math.isfinite(valor):
            raise ValueError(f"Parámetro no finito: {p.nombre}")
        salida[p.nombre] = {"value": valor, "unit": p.texto_unidad, "expression": p.expresion}
    return salida


def fuentes_entrada(declarados, elegidos, documento=None, cancelacion=None):
    """Convierte una selección ya validada en archivos o funciones de escritura."""
    fuentes = {}
    contenido = None
    for nombre, valor in elegidos.items():
        puerto = declarados[nombre]
        if enlaces.es_enlace(valor):
            referencia = enlaces.validar(valor, puerto)

            def copiar(ruta, referencia=referencia, puerto=puerto):
                historial.copiar_salida(_base_historial(), referencia, ruta, puerto["format"], cancelacion)
                if not puerto.get("source"):
                    leer_resultado(ruta, puerto["format"])

            fuentes[nombre] = copiar
        elif puerto.get("source") == "file":
            fuentes[nombre] = Path(valor["file"])
        elif puerto.get("source") == "parameters":
            if contenido is None:
                contenido = json.dumps(instantanea_parametros(documento), ensure_ascii=False, allow_nan=False).encode("utf-8")
            fuentes[nombre] = lambda ruta, copia=contenido: ruta.write_bytes(copia)
        else:
            fuentes[nombre] = escribir_entrada(valor, puerto["format"])
    return fuentes


def iniciar(plugin, tarea_id, valores=None, cuerpos=None, *, entradas=None, cancelacion=None, documento=None,
            exclusivo=False, usar_cache=False, ident=None):
    """Lanza la tarea con copias de los cuerpos por puerto y devuelve el trabajo sin esperar."""
    registro = gestor.instalados().get(plugin) or {}
    tarea = registro.get("manifest", {}).get("tasks", {}).get(tarea_id) or {}
    if not tarea:
        raise ValueError(f"No existe la tarea «{tarea_id}»")
    if type(exclusivo) is not bool:
        raise ValueError("Modo de ejecución inválido")
    if type(usar_cache) is not bool:
        raise ValueError("La opción de caché debe ser booleana")
    modo = {"exclusivo": True} if exclusivo else {}
    if ident:
        modo["ident"] = ident
    if usar_cache and cache.permitida(registro["manifest"], tarea_id):
        modo["usar_cache"] = True
    if "inputs" not in tarea and entradas is None:
        # Compatibilidad: los llamadores anteriores pasan [] para una tarea sin entrada.
        if cuerpos and not tarea.get("input"):
            raise ValueError(f"La tarea «{tarea_id}» no usa cuerpos")
        entrada = escribir_entrada(cuerpos, tarea["input"]) if tarea.get("input") else None
        return _lanzar(plugin, tarea_id, tarea, registro["sha256"], valores, entrada, cancelacion=cancelacion, **modo)
    declarados, _ = puertos.puertos(tarea)
    elegidos = puertos.validar_seleccion(declarados, cuerpos, entradas)
    fuentes = fuentes_entrada(declarados, elegidos, documento, cancelacion)
    origenes = {n: v for n, v in elegidos.items() if enlaces.es_enlace(v)}
    return _lanzar(plugin, tarea_id, tarea, registro["sha256"], valores, entradas=fuentes,
                   cancelacion=cancelacion, origenes=origenes, **modo)


class _Arrancando:
    """Un trabajo que todavía revisa el paquete y escribe sus entradas en su hilo (B-1081)."""
    archivo, ejecucion, resultados = None, None, {}
    progreso = 0.0

    def __init__(self, plugin, tarea_id):
        self.id, self.plugin, self.tarea_id = secrets.token_hex(6), plugin, tarea_id
        self.titulo = gestor.instalados().get(plugin, {}).get("manifest", {}).get("tasks", {}).get(tarea_id, {}).get(
            "title", tarea_id)
        self.estado, self.mensaje, self.error = "en_cola", "Preparando la tarea", None
        self.evento = threading.Event()
        self.hilo = None

    def cancelar(self):
        self.evento.set()
        real = _TRABAJOS.get(self.id, self)
        if real is not self:
            real.cancelar()

    def esperar(self, timeout=None):
        self.hilo.join(timeout)
        real = _TRABAJOS.get(self.id, self)
        return self.estado if real is self else real.esperar(timeout)

    def datos(self):
        return {"job": self.id, "plugin": self.plugin, "task": self.tarea_id, "title": self.titulo,
                "state": self.estado, "progress": None, "message": self.mensaje, "has_result": False,
                "engine_output": "", "recovered": False, "can_retry": False}


def iniciar_sin_esperar(plugin, tarea_id, valores=None, cuerpos=None, **opciones):
    """`iniciar` en un hilo, para no trabar la ventana (B-1081)."""
    return _sin_esperar(plugin, tarea_id, lambda ident, evento: iniciar(
        plugin, tarea_id, valores, cuerpos, ident=ident, cancelacion=evento, **opciones))


def repetir_sin_esperar(job):
    """`repetir` en un hilo, para no trabar la ventana (B-1082)."""
    t = trabajo(job)
    return _sin_esperar(t.plugin, t.tarea_id, lambda ident, evento: repetir(job, evento, ident=ident))


def _sin_esperar(plugin, tarea_id, lanzar, plazo=0.1):
    """Corre `lanzar(ident, cancelacion)` en un hilo. Si en `plazo` segundos ya arrancó o falló, se comporta como una
    llamada directa; si no, devuelve el trabajo «en_cola» y `trabajo(id)` dice después cómo siguió."""
    nuevo = _Arrancando(plugin, tarea_id)

    def arrancar():
        try:
            real = lanzar(nuevo.id, nuevo.evento)
        except BaseException as error:          # hilo aparte: sin esto quedaría «en_cola» para siempre
            nuevo.error = error
            nuevo.mensaje = str(error) or type(error).__name__
            nuevo.estado = "cancelado" if isinstance(error, InterruptedError) else "fallido"
            if (_base_historial() / nuevo.id).is_dir():        # el historial lo guardó y sabe si se puede repetir
                with _CANDADO:
                    _TRABAJOS.pop(nuevo.id, None)
        else:
            if nuevo.evento.is_set():
                real.cancelar()

    nuevo.hilo = threading.Thread(target=arrancar, daemon=True, name=f"arranque-{nuevo.id}")
    with _CANDADO:
        _TRABAJOS[nuevo.id] = nuevo
    nuevo.hilo.start()
    nuevo.hilo.join(plazo)
    if nuevo.error is not None:
        with _CANDADO:
            _TRABAJOS.pop(nuevo.id, None)
        raise nuevo.error
    return _TRABAJOS.get(nuevo.id, nuevo)


def _lanzar(plugin, tarea_id, tarea, sha, valores, *args, origenes=None, usar_cache=False, **opciones):
    archivo = None

    def preparado(carpeta, declaracion, huella, efectivos, config):
        nonlocal archivo
        archivo = historial.Archivo(carpeta, plugin, tarea_id, declaracion, huella, efectivos, config,
                                   **({"origenes": origenes} if origenes else {}))
        return archivo

    if usar_cache and puertos.puertos(tarea)[1] and "gpu" not in tarea:
        # El ejecutor consulta la caché con el cerrojo de instalación tomado y la versión ya revalidada (P-270).
        opciones["buscar_cache"] = (lambda a, carpeta, cancelar:
                                    historial.reutilizar(a, carpeta, leer_resultado, cancelar))

    try:
        ejecucion = ejecutor.iniciar_tarea(plugin, tarea_id, valores, *args, sha_esperado=sha,
                                          preparado=preparado, **opciones)
    except BaseException as error:
        if archivo is not None:
            archivo.abortar(error)
        raise
    nuevo = Trabajo(plugin, tarea_id, tarea, ejecucion, archivo)
    with _CANDADO:
        _TRABAJOS[nuevo.id] = nuevo
        _recortar_memoria()
    return nuevo


def _recortar_memoria():
    viejos = [t for t in _TRABAJOS.values() if t.estado not in ACTIVOS][:-TOPE_TERMINADOS]
    for viejo in viejos:
        del _TRABAJOS[viejo.id]


def _base_historial():
    return historial.raiz(ejecutor.carpeta_trabajos())


def _puede_repetir(r):
    instalado = gestor.instalados().get(r["plugin"]) or {}
    entradas = puertos.puertos(r["declaration"])[0]
    try:
        return (r["state"] not in ("preparando", "en_cola", "corriendo")
                and r["inputs_complete"]
                and all(not p["required"] or n in r["inputs"] for n, p in entradas.items())
                and instalado.get("sha256") == r["sha256"]
                and instalado.get("manifest", {}).get("tasks", {}).get(r["task"]) == r["declaration"]
                and gestor.concedido(r["plugin"])
                and gestor.disponible() and gestor.config(r["plugin"]) == r["config"])
    except (OSError, ValueError):
        return False


class TrabajoGuardado:
    """Metadatos livianos; solo al pedir resultados se vuelven a leer las copias."""
    def __init__(self, carpeta):
        self.carpeta, self.id = carpeta, carpeta.name
        self._resultados = self._vistas = None
        try:
            self.registro = r = historial.recuperar(carpeta)
            self.plugin, self.tarea_id, self.tarea = r["plugin"], r["task"], r["declaration"]
            self.sha_paquete = r["sha256"]
            self.titulo, self.estado, self.mensaje = self.tarea["title"], r["state"], r["message"]
        except (OSError, ValueError, TypeError, KeyError, RecursionError):
            self.registro, self.tarea, self.sha_paquete = None, {}, None
            self.plugin = self.tarea_id = ""
            self.titulo, self.estado, self.mensaje = "Trabajo guardado", "no_recuperable", historial.NO_RECUPERABLE

    @property
    def progreso(self):
        return 1.0 if self.estado == "listo" else None

    def datos(self):
        r = self.registro or {}
        return {"job": self.id, "plugin": self.plugin, "task": self.tarea_id, "title": self.titulo,
                "state": self.estado, "progress": self.progreso, "message": self.mensaje,
                "has_result": self.estado == "listo" and bool(r.get("outputs")), "engine_output": r.get("engine_output", ""),
                "recovered": True, "can_retry": bool(self.registro and _puede_repetir(self.registro)),
                **({"links": r["links"]} if "links" in r else {}), **cache.datos(r),
                **({"device": r["device"], "device_message": r["device_message"]} if "device" in r else {})}

    @property
    def resultados(self):
        if self.estado != "listo":
            return {}
        if self._resultados is None:
            try:
                historial.verificar(self.carpeta, self.registro, 1)
                self._resultados = puertos.leer_salidas(self.carpeta, self.tarea, paquetes.EXTENSIONES,
                                                       TOPE_RESULTADO, leer_resultado)
            except Exception as exc:
                self.estado, self.mensaje = "no_recuperable", historial.NO_RECUPERABLE
                raise RuntimeError(self.mensaje) from exc
        return self._resultados

    @property
    def vistas_datos(self):
        if self._vistas is None:
            self._vistas = {n: datos.vista_previa(s["resultado"]) for n, s in self.resultados.items()
                            if isinstance(s["resultado"], datos.Datos)}
        return self._vistas

    def cancelar(self):
        if self.estado in ("preparando", *ACTIVOS):
            raise RuntimeError("No disponible: trabajo de otra sesión")

    def esperar(self, timeout=None):
        return self.estado


def trabajo(job):
    with _CANDADO:
        encontrado = _TRABAJOS.get(job)
    if encontrado is not None:
        return encontrado
    if historial.id_valido(job) and (carpeta := _base_historial() / job).is_dir():
        return TrabajoGuardado(carpeta)
    raise LookupError("No hay un trabajo con ese ID")


def trabajos():
    with _CANDADO:
        vivos = dict(_TRABAJOS)
    base = _base_historial()
    if base.is_dir():
        for carpeta in sorted(base.iterdir()):
            if historial.id_valido(carpeta.name) and carpeta.name not in vivos and carpeta.is_dir():
                vivos[carpeta.name] = TrabajoGuardado(carpeta)
    return list(vivos.values())


def salidas_enlazables(lista=None):
    """Metadatos de salidas publicadas para el selector; el archivo se verifica al correr."""
    salidas = []
    for t in trabajos() if lista is None else lista:
        if getattr(t, "estado", None) != "listo":
            continue
        registro = t.archivo.registro if isinstance(t, Trabajo) and t.archivo is not None else getattr(t, "registro", None)
        if not registro or registro["state"] != "listo":
            continue
        _, declaradas = puertos.puertos(t.tarea)
        for n in registro["outputs"]:
            p = declaradas[n]
            salidas.append({"job": t.id, "output": n, "format": p["format"], "label": p["label"],
                            "title": t.titulo, "plugin": t.plugin})
    return salidas


def repetir(job, cancelacion=None, *, ident=None):
    t = trabajo(job)
    if t.estado in ("preparando", *ACTIVOS):
        raise RuntimeError("El trabajo todavía está activo")
    if not historial.id_valido(job):
        raise ValueError(historial.NO_RECUPERABLE)
    carpeta = _base_historial() / job
    try:
        r = historial.recuperar(carpeta)
        entradas = historial.verificar(carpeta, r, 0) if _puede_repetir(r) else None
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        raise ValueError(historial.NO_RECUPERABLE) from None
    if entradas is None:
        raise ValueError("No disponible: elegí nuevas entradas")
    # Relacionadas (o no): copiar con re-verificación durante la copia y validar el archivo copiado.
    declarados, _ = puertos.puertos(r["declaration"])

    def fuente(nombre):
        puerto = declarados[nombre]

        def copiar(destino):
            historial.copiar_entrada_guardada(carpeta, r, nombre, destino, cancelacion)
            if not puerto.get("source"):
                leer_resultado(destino, puerto["format"])

        return copiar

    entradas = {n: fuente(n) for n in entradas}
    return _lanzar(r["plugin"], r["task"], r["declaration"], r["sha256"], r["args"], entradas=entradas,
                   cancelacion=cancelacion, config_esperada=r["config"], origenes=r.get("links"), **({"ident": ident} if ident else {}))


def version_vigente(t):
    sha = getattr(t, "sha_paquete", None)
    return sha is None or (gestor.instalados().get(t.plugin) or {}).get("sha256") == sha


def cancelar(job):
    """Corta el motor y sus hijos; la carpeta del trabajo se borra. Sin efecto si ya terminó."""
    t = trabajo(job)
    t.cancelar()
    return t


def resultados_listos(t):
    if t.estado != "listo":
        raise RuntimeError(f"El trabajo «{t.id}» está {t.estado}: {t.mensaje}")
    return t.resultados


def resultado_listo(t, puerto=None):
    resultados = resultados_listos(t)
    if not resultados:
        raise RuntimeError(f"El trabajo «{t.id}» no deja resultado")
    if puerto is None:
        if len(resultados) != 1:
            raise ValueError("Elegí un puerto de salida")
        puerto = next(iter(resultados))
    if puerto not in resultados:
        raise ValueError(f"Puerto de salida desconocido: {puerto}")
    return resultados[puerto]["resultado"]


def _partes_por_grupo(malla):
    """Una malla por grupo, en el orden de primera aparición (el escritor 3MF recibe un objeto por malla).
    P-287: una sola pasada ordenada; antes cada grupo recorría todas las caras (O(grupos × caras))."""
    if not len(malla.caras):
        return []
    ids, primera, inverso = np.unique(malla.grupos, return_index=True, return_inverse=True)
    rango = np.empty(len(ids), np.int64)
    rango[np.argsort(primera)] = np.arange(len(ids))
    rangos = rango[inverso]
    orden = np.argsort(rangos, kind="stable")
    cortes = np.flatnonzero(np.diff(rangos[orden])) + 1
    return [ml.Malla.desde_triangulos(t) for t in np.split(malla.vertices[malla.caras[orden]], cortes)]


def exportar_resultado(job, ruta, puerto=None):
    """Escribe un resultado revisado, geométrico o de datos."""
    resultado, ruta = resultado_listo(trabajo(job), puerto), Path(ruta)
    if isinstance(resultado, datos.Datos):
        return resultado.exportar(ruta)
    sufijo = ruta.suffix.lower()
    if isinstance(resultado, ml.Malla):
        if sufijo == ".3mf":
            ml.escribir_3mf(_partes_por_grupo(resultado), ruta)
        elif sufijo == ".stl":
            ml.escribir_stl(resultado, ruta)
        else:
            raise ValueError("Exportá la malla como .stl o .3mf")
    elif sufijo in (".step", ".stp"):
        intercambio.escribir_step(resultado, ruta)
    elif sufijo == ".brep":
        intercambio.escribir_brep(resultado, ruta)
    else:
        raise ValueError("Exportá la forma como .step o .brep")
    return ruta


def aplicacion_salida(t, puerto):
    """Tipo de aplicación declarada, sin conceder permisos."""
    salida = t.resultados[puerto]
    if paquetes.REGISTRO_FORMATOS[salida["format"]]["aplicable"]:
        return "geometry"
    if salida["format"] == "json" and puertos.puertos(t.tarea)[1][puerto].get("apply") == "parameters":
        return "parameters"
    return None


def aplicar_parametros(doc, plugin, resultado):
    """Acepta solo nombre → número en la unidad vigente del parámetro; una sola actualización."""
    from .timeline.operaciones import OpBoceto
    from .timeline.parametros import TEXTO, TablaParametros

    registro = gestor.instalados().get(plugin)
    if registro is None or "parametros" not in registro["manifest"]["permissions"]:
        raise PermissionError("Falta permiso «parametros»")
    if not gestor.concedido(plugin):
        raise PermissionError("El plugin no está autorizado")
    if not isinstance(resultado, datos.Datos) or resultado.formato != "json":
        raise ValueError("Se espera una salida JSON")
    valores = datos._json(resultado.contenido)
    if not isinstance(valores, dict):
        raise ValueError("Se espera un objeto de parámetros")
    referencias = {c.nombre for op in doc.operaciones if isinstance(op, OpBoceto)
                   for c in op.boceto.cotas.values() if c.referencia}
    filas = {p["nombre"]: p for p in doc.parametros.a_lista()}
    for nombre, valor in valores.items():
        if nombre not in filas:
            raise ValueError(f"Parámetro desconocido: {nombre}")
        if filas[nombre]["tipo"] == TEXTO or nombre in referencias:
            raise ValueError(f"Parámetro no editable: {nombre}")
        try:
            valido = type(valor) in (int, float) and math.isfinite(valor)
        except OverflowError:
            valido = False
        if not valido:
            raise ValueError(f"Valor no numérico: {nombre}")
        filas[nombre]["expresion"] = repr(float(valor))
    if valores:
        tabla = TablaParametros.desde_lista(list(filas.values()))
        for nombre in valores:
            tabla.validar(nombre)
        doc.aplicar_parametros(tabla)
    return {"parameters": list(valores)}


def aplicar_trabajo(doc, job, nombre=None, puerto=None):
    """Aplica el resultado revisado del trabajo como UN paso del timeline (ver `aplicar`)."""
    t = trabajo(job)
    if not version_vigente(t):
        raise PermissionError("Cambió la versión: solo exportá")
    resultado = resultado_listo(t, puerto)
    puerto = puerto if puerto is not None else next(iter(t.resultados))
    aplicacion = aplicacion_salida(t, puerto)
    if aplicacion == "parameters":
        return aplicar_parametros(doc, t.plugin, resultado)
    if aplicacion is None:
        raise ValueError("Esta salida no se aplica al diseño")
    return aplicar(doc, t.plugin, resultado, nombre or t.titulo)
