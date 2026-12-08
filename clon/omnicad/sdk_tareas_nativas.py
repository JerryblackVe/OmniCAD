"""P-268 etapa 3a: la geometría de las tareas de plugins nativos. El motor recibe una copia STEP o STL de los cuerpos
elegidos (nunca el objeto vivo) y su resultado se valida antes de verse; aplicarlo agrega UN paso del timeline que
guarda la geometría en la receta (el de Crear operación base, o el de Insertar malla): el documento se abre igual sin
el plugin y se deshace con un Ctrl+Z.

Etapa 3b: `iniciar` / `trabajo` / `cancelar` son el único registro de trabajos; lo usan la tarjeta de la ventana, el
Asistente IA, el MCP y la CLI (las herramientas `*_plugin_task`)."""
import json
import math
import threading
from pathlib import Path

from . import sdk_datos_nativos as datos
from . import sdk_ejecutor_nativo as ejecutor
from . import sdk_gestor_nativo as gestor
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
        raise PermissionError(f"El plugin {plugin} no está autorizado: autorizalo en Archivo › Plugins")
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
ACTIVOS = ("corriendo", "revisando")
_TRABAJOS = {}
_CANDADO = threading.Lock()


class Trabajo:
    """Una tarea lanzada. Un hilo espera al motor y, si terminó bien, lee y revisa el resultado fuera del hilo de la
    ventana; recién ahí pasa a «listo». La carpeta del trabajo se borra siempre al terminar: el resultado queda en
    memoria. Estados: corriendo, revisando, listo, fallido, cancelado, tiempo, cpu, memoria y disco."""

    def __init__(self, plugin, tarea_id, tarea, ejecucion):
        self.id, self.plugin, self.tarea_id = ejecucion.carpeta.name, plugin, tarea_id
        self.titulo, self.tarea = tarea["title"], tarea
        self.formato = tarea.get("output")
        self.resultados = {}
        self.vistas_datos = {}
        self._cancelado = threading.Event()
        self._publicacion = threading.Lock()
        self.ejecucion, self.estado, self.mensaje, self.resultado = ejecucion, "corriendo", "", None
        self._hilo = threading.Thread(target=self._seguir, daemon=True, name=f"tarea-{self.id}")
        self._hilo.start()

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

        return {"job": self.id, "plugin": self.plugin, "task": self.tarea_id, "title": self.titulo,
                "state": self.estado, "progress": self.progreso, "message": self.mensaje,
                "has_result": self.estado == "listo" and bool(self.resultados), "engine_output": self.ejecucion.salida_motor[-2000:],
                **datos_dispositivo(self.ejecucion)}

    def cancelar(self):
        with self._publicacion:
            if self.estado in ACTIVOS:
                self._cancelado.set()
                self.ejecucion.cancelar()

    def _seguir(self):
        estado = self.ejecucion.esperar()
        mensaje = self.ejecucion.mensaje
        resultados, vistas = {}, {}
        if estado == "terminado":
            self.estado = "revisando"
            try:
                if not self._cancelado.is_set():
                    resultados = puertos.leer_salidas(self.ejecucion.carpeta, self.tarea, paquetes.EXTENSIONES,
                                                     TOPE_RESULTADO, leer_resultado)
                    vistas = {n: datos.vista_previa(s["resultado"]) for n, s in resultados.items()
                              if isinstance(s["resultado"], datos.Datos)}
                estado = "listo"
            except Exception as error:          # hilo aparte: una falla rara no puede dejarlo «revisando» para siempre
                estado, mensaje = "fallido", str(error) or type(error).__name__
            finally:
                self.ejecucion.descartar()       # sin temporales: el resultado ya está en memoria
        with self._publicacion:
            if self._cancelado.is_set():
                estado, mensaje = "cancelado", "Tarea cancelada"
            if estado == "listo":
                self.resultados = resultados
                self.vistas_datos = vistas
                if len(resultados) == 1:
                    self.resultado = next(iter(resultados.values()))["resultado"]
            self.mensaje, self.estado = mensaje, estado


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


def fuentes_entrada(declarados, elegidos, documento=None):
    """Convierte una selección ya validada en archivos o funciones de escritura."""
    fuentes = {}
    contenido = None
    for nombre, valor in elegidos.items():
        puerto = declarados[nombre]
        if puerto.get("source") == "file":
            fuentes[nombre] = Path(valor["file"])
        elif puerto.get("source") == "parameters":
            if contenido is None:
                contenido = json.dumps(instantanea_parametros(documento), ensure_ascii=False, allow_nan=False).encode("utf-8")
            fuentes[nombre] = lambda ruta, copia=contenido: ruta.write_bytes(copia)
        else:
            fuentes[nombre] = escribir_entrada(valor, puerto["format"])
    return fuentes


def iniciar(plugin, tarea_id, valores=None, cuerpos=None, *, entradas=None, cancelacion=None, documento=None):
    """Lanza la tarea con copias de los cuerpos por puerto y devuelve el trabajo sin esperar."""
    tarea = ((gestor.instalados().get(plugin) or {}).get("manifest", {}).get("tasks", {}).get(tarea_id)) or {}
    if not tarea:
        raise ValueError(f"No existe la tarea «{tarea_id}»")
    if "inputs" not in tarea and entradas is None:
        # Compatibilidad: los llamadores anteriores pasan [] para una tarea sin entrada.
        if cuerpos and not tarea.get("input"):
            raise ValueError(f"La tarea «{tarea_id}» no usa cuerpos")
        entrada = escribir_entrada(cuerpos, tarea["input"]) if tarea.get("input") else None
        ejecucion = ejecutor.iniciar_tarea(plugin, tarea_id, valores, entrada)
    else:
        declarados, _ = puertos.puertos(tarea)
        elegidos = puertos.validar_seleccion(declarados, cuerpos, entradas)
        fuentes = fuentes_entrada(declarados, elegidos, documento)
        opciones = {"entradas": fuentes}
        if cancelacion is not None:
            opciones["cancelacion"] = cancelacion
        ejecucion = ejecutor.iniciar_tarea(plugin, tarea_id, valores, **opciones)
    nuevo = Trabajo(plugin, tarea_id, tarea, ejecucion)
    with _CANDADO:
        _TRABAJOS[nuevo.id] = nuevo
        viejos = [t for t in _TRABAJOS.values() if t.estado not in ACTIVOS][:-TOPE_TERMINADOS]
        for viejo in viejos:
            del _TRABAJOS[viejo.id]
    return nuevo


def trabajo(job):
    with _CANDADO:
        encontrado = _TRABAJOS.get(job)
    if encontrado is None:
        raise LookupError(f"No hay un trabajo «{job}» en esta sesión de OmniCAD (los trabajos no sobreviven a cerrarla)")
    return encontrado


def trabajos():
    with _CANDADO:
        return list(_TRABAJOS.values())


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


def exportar_resultado(job, ruta, puerto=None):
    """Escribe un resultado revisado, geométrico o de datos."""
    resultado, ruta = resultado_listo(trabajo(job), puerto), Path(ruta)
    if isinstance(resultado, datos.Datos):
        return resultado.exportar(ruta)
    sufijo = ruta.suffix.lower()
    if isinstance(resultado, ml.Malla):
        if sufijo == ".3mf":
            # El escritor recibe un objeto por malla; conservar los grupos de la salida.
            partes = [ml.Malla.desde_triangulos(resultado.vertices[resultado.caras[resultado.grupos == g]])
                      for g in dict.fromkeys(resultado.grupos)]
            ml.escribir_3mf(partes, ruta)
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
    resultado = resultado_listo(t, puerto)
    puerto = puerto if puerto is not None else next(iter(t.resultados))
    aplicacion = aplicacion_salida(t, puerto)
    if aplicacion == "parameters":
        return aplicar_parametros(doc, t.plugin, resultado)
    if aplicacion is None:
        raise ValueError("Esta salida no se aplica al diseño")
    return aplicar(doc, t.plugin, resultado, nombre or t.titulo)
