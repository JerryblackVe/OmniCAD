# -*- coding: utf-8 -*-
"""
Documento paramétrico con timeline.

Equivalencias con Fusion 360 (informe_analisis.md §3.3):
  - Timeline.markerPosition      →  Documento.marcador (pasos activos = operaciones[:marcador])
  - TimelineObject.rollTo        →  Documento.mover_marcador(indice)
  - TimelineObject.isSuppressed  →  Documento.suprimir(id, True/False)
  - TimelineObject.reorder       →  Documento.mover(id, nuevo_indice) (valida dependencias, como canReorder)
  - TimelineObject.healthState   →  ResultadoPaso.estado: ok / aviso / error / suprimida / retrocedida
                                    (FeatureHealthStates: Healthy, Warning, Error, Suppressed, RolledBack)
  - Design.computeAll            →  Documento.recalcular()

Recalcular reutiliza el estado guardado de cada paso: si se edita el paso i, solo se
recalculan los pasos desde i en adelante. Al cambiar parámetros, se recalcula desde el primer paso
que LEYÓ un parámetro cuyo valor cambió (cada paso anota lo que lee al ejecutarse).

Abrir un proyecto no recalcula los pasos lentos (como Fusion, que abre con la geometría guardada): el proyecto
guarda el resultado de los pasos que tardaron al menos `_SEGUNDOS_CACHE` (`pasos_para_cache`) y `desde_dict(datos,
cache)` los toma de ahí en vez de ejecutarlos. Los demás pasos se calculan como siempre, y editar recalcula normal.
"""
import copy
import hashlib
import json
import logging
import math
import re
import time
import traceback
import uuid
from collections import Counter
from .. import VERSION, registro_uso, sdk
from ..registro_uso.ganchos import calculo as registrar_calculo

from ..nucleo import consultas, intercambio
from ..nucleo.geometria import ErrorGeometria
from ..nucleo import referencias as motor_refs
from ..nucleo.perfiles import referencia
from ..nucleo.solidos_crear_solevacion import NO_APLICADO
from ..nucleo.superficies import DIRECCION_VIEJA
from ..restricciones import ErrorBoceto
from ..restricciones.boceto import exigir_no_diminuta
from . import congelado
from .entidades import (ErrorReferencia, cambiar_refs, completar, dependencias_de, entorno_en_componente, es_de_texto,
                        problema_perfil, resolver as resolver_ref)
from .operaciones import (HEREDABLES, TIPOS_OPERACION, TODAS, Contexto, Cuerpo, ErrorOperacion, EstadoModelo, OpBoceto,
                          OpCongelada, OpPlano, OpQuitada, clase_de_paso, clase_operacion, es_tipo_plugin, exigir_nombre,
                          operacion_desde_dict, propiedades_cuerpo, _deps_objetivo, _mismo_volumen, fijar_cotas_borradas)
from .ops_ensamblar import OpComponente, familia, pose_de_componente
from .parametros import (ANGULO, LONGITUD, LONGITUDES, MASAS, ErrorExpresion, TablaParametros, evaluar,
                         nombres_usados, separar_nombre, tipo_de_clave, validar_nombre)

log = logging.getLogger(__name__)

VERSION_RECETA = 2
UNIDADES_DEFECTO = {"longitud": "mm", "masa": "g"}      # con qué se MUESTRAN las medidas; el modelo siempre va en mm y g
TOPE_INSTRUCCIONES = 4000   # caracteres de las instrucciones del asistente (las generales y las de cada proyecto)
TOPE_DATOS_PLUGIN = 1 << 20   # caracteres del JSON de un plugin en el documento o en un cuerpo (P-406)
_LIMITE_DESHACER = 200   # con 50 se perdía el deshacer de lo primero en una sesión larga; la memoria la acota el tope de bytes
_LIMITE_BYTES_DESHACER = 150_000_000   # un STEP importado viaja en cada instantánea: se acota la memoria
# Un paso que tarda al menos esto guarda su resultado con el proyecto: al abrirlo no se recalcula. Los más rápidos
# se recalculan (guardarlos agrandaría el archivo sin ganar casi nada de tiempo).
_SEGUNDOS_CACHE = 0.02   # B-887: con 0,1 los 242 pasos de ~18 ms de motor_impreso se rehacían al abrir (4,3 s; con 0,02: 0,6 s)
_CAMPOS_CUERPO = ("nombre", "op_id", "tipo", "apariencia", "material", "componente")


class ErrorDocumento(ValueError):
    pass


def _igual(a, b):
    """¿Dos valores de estados del modelo son iguales sin recalcular nada? Los objetos (formas, bocetos resueltos,
    planos) solo si son el MISMO; los dicts, listas, tuplas y valores simples, por contenido."""
    if a is b:
        return True
    if isinstance(a, dict) and isinstance(b, dict):
        return list(a) == list(b) and all(_igual(a[k], b[k]) for k in a)
    if isinstance(a, (list, tuple)) and type(a) is type(b):
        return len(a) == len(b) and all(_igual(x, y) for x, y in zip(a, b, strict=True))
    if isinstance(a, (str, int, float, bool)) and type(a) is type(b):
        return a == b
    return False


# B-1402: pasos cuya malla se guarda tal cual: al reabrir se rehacían sobre el sólido leído del BREP y daban otra malla.
_PASOS_DE_MALLA = ("teselar", "celosia", "voronoi_organico")


def _cambios_de_cuerpos(antes, despues, solo_mallas=False):
    """Lo que hizo un paso (de `antes` a `despues`) si solo cambió cuerpos que la caché del proyecto puede guardar:
    ([[id, None si es el mismo de antes | sus datos]] en el orden del estado, formas de los cuerpos cambiados).
    None si cambió otra cosa (bocetos, planos, componentes…) o un cuerpo que no va en un BREP (malla). Las
    herramientas anotadas (`EstadoModelo.herramientas`) no cuentan: no se guardan, y el paso cuya herramienta repite
    un patrón de operaciones se recalcula al abrir (`_pasos_repetidos`)."""
    va, vd = vars(antes), vars(despues)
    if list(va) != list(vd) or not all(_igual(va[k], vd[k]) for k in va
                                       if k not in ("cuerpos", "contador_cuerpos", "herramientas", "retoques")):
        return None
    lista, formas = [], []
    for cid, c in despues.cuerpos.items():
        previo = antes.cuerpos.get(cid)
        if previo is not None and type(c) is type(previo) and _igual(vars(c), vars(previo)):
            lista.append([cid, None])
            continue
        datos = {k: getattr(c, k) for k in _CAMPOS_CUERPO} | {"origen": list(c.origen)}
        try:
            se_guarda = json.loads(json.dumps(datos)) == datos
        except (TypeError, ValueError):
            se_guarda = False
        if (not se_guarda or type(c) is not Cuerpo or set(vars(c)) != {"id", "forma", "origen", *_CAMPOS_CUERPO}
                or (c.tipo != "malla" if solo_mallas else c.tipo == "malla" or not consultas.es_forma(c.forma))):
            return None
        lista.append([cid, datos])
        formas.append(c.forma)
    return lista, formas


def _foto_congelado(antes, despues, op_id, forma_a_dict):
    """P-404: lo que un paso de plugin hizo (cuerpos creados o cambiados, quitados, sus herramientas para el patrón y
    lo de `congelado.ATRIBUTOS`), para repetirlo sin el plugin. None si tocó algo que no se sabe guardar."""
    va, vd = vars(antes), vars(despues)
    if not all(_igual(va.get(k), v) for k, v in vd.items()
               if k not in ("cuerpos", "contador_cuerpos", "herramientas", "retoques", "componente_activo", *congelado.ATRIBUTOS)):
        return None
    otros = {}
    try:
        for atributo in congelado.ATRIBUTOS:
            viejo, nuevo = va[atributo], vd[atributo]
            if _igual(viejo, nuevo):
                continue
            if isinstance(nuevo, dict):
                cambios = {k: v for k, v in nuevo.items() if k not in viejo or not _igual(viejo[k], v)}
                quitados_aca = [k for k in viejo if k not in nuevo]
                otros[atributo] = {
                    "poner": congelado.empacar(cambios, forma_a_dict), "quitar": quitados_aca,
                    "previos": quitados_aca + [k for k in cambios if k in viejo]}
            else:      # grupos rígidos: solo lo que el paso sumó o sacó, no pisar los de otros pasos
                otros[atributo] = {"poner": congelado.empacar([g for g in nuevo if g not in viejo], forma_a_dict),
                                   "quitar": [g for g in viejo if g not in nuevo]}
    except TypeError:
        return None
    cuerpos = []
    for cid, c in despues.cuerpos.items():
        previo = antes.cuerpos.get(cid)
        if previo is not None and _mismo_valor(c, previo):
            continue
        if type(c) is not Cuerpo or set(vars(c)) - {"pose"} != {"id", "forma", "origen", *_CAMPOS_CUERPO}:
            return None
        cuerpos.append({k: getattr(c, k) for k in _CAMPOS_CUERPO}
                       | ({"pose": list(c.pose)} if c.pose is not None else {})      # B-2385: la calcomanía de la copia
                       | {"id": cid, "origen": list(c.origen)} | forma_a_dict(c.forma))
    quitados = [cid for cid in antes.cuerpos if cid not in despues.cuerpos]
    foto = {"cuerpos": cuerpos, "quitados": quitados,
            "previos": quitados + [m["id"] for m in cuerpos if m["id"] in antes.cuerpos],     # tienen que seguir estando
            "contador": despues.contador_cuerpos - antes.contador_cuerpos,
            "herramientas": [forma_a_dict(h) | {"operacion": o, "objetivo": obj, "tipo": t}
                             for h, o, obj, t in despues.herramientas.get(op_id, ())]}
    if otros:
        foto["otros"] = otros
    try:
        json.dumps(foto, allow_nan=False)
    except (TypeError, ValueError):
        return None
    return foto


_FALTA = object()      # parámetro que un paso consultó y no existía
# shortcut: solo la solevación tiene medida (11 s en la ventana, B-1066); el barrido es de la misma familia libre del kernel.
# Si otro tipo congela la ventana desde execute_code, se agrega acá.
TIPOS_COSTOSOS = ("solevacion", "barrido")


def _mismo_valor(a, b):
    """Igualdad de un valor del estado entre dos cálculos: los cuerpos se copian en cada paso, así que se comparan sus
    atributos (la forma, por identidad); lo demás, como `_igual`."""
    if isinstance(a, Cuerpo) and type(a) is type(b):
        return _igual(vars(a), vars(b))
    return _igual(a, b)


def _receta(op):
    """La receta del paso como texto (para saber si cambió desde su último cálculo); None si no se puede escribir."""
    try:
        return json.dumps(op.a_dict(), sort_keys=True)
    except (TypeError, ValueError):
        return None


def _cambiar_refs_del_paso(op, f):
    """Aplica `cambiar_refs` a los parámetros de `op` y a lo que su boceto guarda (proyecciones y curvas 3D), sin tocar
    los objetos anteriores (una foto del documento los puede tener). True si algo cambió."""
    p, cambio = cambiar_refs(op.p, f), False
    if p is not op.p:
        op.p, cambio = p, True
    if isinstance(op, OpBoceto):
        nuevos = {k: v for k in ("proyecciones", "geo3d") if (v := cambiar_refs(getattr(op.boceto, k), f))
                  is not getattr(op.boceto, k)}
        if nuevos:
            op.boceto, cambio = copy.copy(op.boceto), True
            vars(op.boceto).update(nuevos)
    return cambio


def _completadas_de(op):
    """Las referencias de `op` que ya se intentaron completar."""
    hechas = []

    def juntar(x):
        if isinstance(x, dict):
            if "completada" in x:
                hechas.append(x)
            x = list(x.values())
        if isinstance(x, list):
            for v in x:
                juntar(v)

    juntar(op.a_dict()["params"])
    return hechas


def _heredar_completadas(op, hechas):
    """`op` puede traer las referencias como estaban antes de completarlas (una tarjeta abierta antes, deshacer, una
    copia del paso): las que siguen siendo las mismas toman lo completado en `hechas`."""
    if hechas and _tiene_viejas(op):
        _cambiar_refs_del_paso(op, lambda r: next(
            (h for h in hechas if {k: v for k, v in h.items() if k != "completada"} == dict(r)), r))


def _tiene_viejas(op):
    partes = [op.p, *((op.boceto.proyecciones, op.boceto.geo3d) if isinstance(op, OpBoceto) else ())]
    return any(cambiar_refs(x, lambda r: None) is not x for x in partes)


def _refs_de(op, f):
    """Aplica `f` a CADA referencia a una cara, arista o vértice de los parámetros de `op` (copiando lo que cambia)."""
    def cambiar(x):
        if isinstance(x, dict):
            if x.get("tipo") in ("cara", "arista", "vertice") and isinstance(x.get("firma"), dict):
                return f(x)
            y = {k: cambiar(v) for k, v in x.items()}
            return x if all(y[k] is x[k] for k in x) else y
        if isinstance(x, list):
            y = [cambiar(v) for v in x]
            return x if all(a is b for a, b in zip(x, y, strict=True)) else y
        return x

    op.p = cambiar(op.p)


def _barata(d):
    """FL-5: el paso (en forma de receta) no necesita el ensayo aparte: una primitiva como cuerpo nuevo, mover cuerpos
    enteros (solo una matriz, sin booleanas: 25 ms en la ventana contra 185 ms ida y vuelta en motor_impreso), un Lienzo o
    Calcomanía (B-2365: solo una imagen; aparte, la cara quedaba en blanco varios segundos), un paso
    Componente (P-444: solo reasigna cuerpos y arma matrices; con 150 pasos cada uno iba aparte, ~90 ms) o un paso
    suprimido."""
    p = d.get("params") if isinstance(d, dict) else None
    return isinstance(d, dict) and (d.get("suprimida") is True or isinstance(p, dict) and (
        d.get("tipo") == "primitiva" and p.get("operacion") == "nuevo"
        or d.get("tipo") in ("componente", "lienzo")
        or d.get("tipo") == "mover" and bool(p.get("cuerpos"))
        and not any(p.get(k) for k in ("componentes", "caras", "bocetos", "curvas_boceto"))))


def _migrar(d):
    """Un paso de una receta leída (archivo, receta aplicada o diseño insertado): si su operación cambió de
    cálculo, `migrar_receta` le completa lo que le falta para que se calcule como antes (p. ej. las uniones
    sin «version_marco»). Un plugin, que no admite métodos estáticos, declara `PARAMS_AL_ABRIR`: lo que recibe un paso
    guardado sin esas claves."""
    clase = clase_de_paso(d) if isinstance(d, dict) else None
    faltan = getattr(clase, "PARAMS_AL_ABRIR", None)
    if isinstance(faltan, dict) and isinstance(d.get("params"), dict):
        d = dict(d, params={**faltan, **d["params"]})
    migrar = getattr(clase, "migrar_receta", None)
    return migrar(d) if migrar else d


def datos_plugins_de(datos):
    """P-406: los datos de plugins de una receta, con la forma {plugin: {"documento": {…}, "cuerpos": {id: {…}}}}.
    Un archivo ajeno puede traer cualquier cosa: lo que no tiene esa forma se ignora."""
    def objeto(x):
        return x if isinstance(x, dict) else {}

    salida = {}
    for plugin, de in objeto(datos.get("datos_plugins")).items():
        de = objeto(de)
        cuerpos = {k: v for k, v in objeto(de.get("cuerpos")).items() if isinstance(v, dict) and v}
        limpio = {}
        if objeto(de.get("documento")):
            limpio["documento"] = de["documento"]
        if cuerpos:
            limpio["cuerpos"] = cuerpos
        formato = de.get("formato")      # P-519: número de formato de sus datos; sin número es el 1
        if limpio and isinstance(formato, int) and not isinstance(formato, bool) and formato > 1:
            limpio["formato"] = formato
        if limpio:
            salida[plugin] = limpio
    return salida


def _json_de_plugin(datos):
    """Copia JSON de los datos que un plugin guarda en el archivo; `ErrorDocumento` si no son un dict que entre en JSON
    o pasan de `TOPE_DATOS_PLUGIN`."""
    if not isinstance(datos, dict):
        raise ErrorDocumento(f"Los datos de un plugin son un dict, llegó {type(datos).__name__}.")
    try:
        texto = json.dumps(datos, allow_nan=False)
    except (TypeError, ValueError, RecursionError) as e:
        raise ErrorDocumento(f"Los datos de un plugin tienen que entrar en JSON: {e}") from e
    if len(texto) > TOPE_DATOS_PLUGIN:
        raise ErrorDocumento(f"Los datos del plugin ocupan {len(texto)} caracteres; el máximo es {TOPE_DATOS_PLUGIN}.")
    return json.loads(texto)


def _grupos_de(datos, ids):
    """Las carpetas del timeline de una receta (texto venido de un archivo ajeno): se tira lo que no tenga forma de
    carpeta, los pasos que no existen en esa receta y los repetidos, y una carpeta sin pasos (SC9)."""
    salida = []
    for g in datos.get("grupos") if isinstance(datos.get("grupos"), list) else []:
        if not isinstance(g, dict) or not isinstance(g.get("id"), str):
            continue
        pasos = list(dict.fromkeys(i for i in (g.get("pasos") or []) if isinstance(i, str) and i in ids))
        if not pasos:
            continue
        nombre = g.get("nombre")
        salida.append({"id": g["id"], "nombre": nombre.strip() if isinstance(nombre, str) and nombre.strip()
                       else f"Grupo {len(salida) + 1}", "pasos": pasos, "plegado": bool(g.get("plegado"))})
    return salida


class ReferenciaCircular(ErrorExpresion):
    """Una cota cita una referencia que ella misma mueve."""


class CalculoDiferido(Exception):
    """FL-3b: con `Documento.diferir_calculo`, un cambio que necesita el proceso aparte no espera en la ventana: se lanza
    antes de tocar el documento, con lo que hay que calcular. La ventana lo calcula en otro hilo (`calcular_aparte`), lo
    deja en `_precalculo` y repite el cambio, que adopta el resultado sin volver a calcular. Al repetir, otro cambio que
    también necesita el proceso aparte se difiere solo dentro de una transacción (B-897: los anteriores vuelven atrás y
    se repiten con lo ya calculado); fuera de una, espera en la ventana como antes."""

    def __init__(self, tarea, datos):
        super().__init__(tarea)
        self.tarea, self.datos = tarea, datos


class ResultadoPaso:
    def __init__(self, estado, mensaje=""):
        self.estado, self.mensaje = estado, mensaje

    def __repr__(self):
        return f"ResultadoPaso({self.estado!r}, {self.mensaje!r})"


def _copia_plana(objeto):
    """Atributos de `objeto` con un nivel de copia en listas, dicts y sets (B-331: el cálculo los cambia en el lugar)."""
    return {k: v.copy() if isinstance(v, (list, dict, set)) else v for k, v in vars(objeto).items()}


def _redefinido(nueva, vieja):
    """True si a un boceto le cambiaron la cara, o a un plano de construcción aquello de donde sale."""
    claves = ("cara", "plano") if isinstance(nueva, OpBoceto) else ("tipo", "refs") if isinstance(nueva, OpPlano) else ()
    return any(nueva.p.get(k) != vieja.p.get(k) for k in claves)


class Documento:
    # H-68 (Preferencias › Avanzado): una operación nueva crea el parámetro de cada una de sus medidas. Un valor para
    # todo el proceso, como la preferencia: lo pone la ventana al aplicar preferencias y `set_preference`.
    parametros_de_pasos = True

    def __init__(self):
        self.nombre = "Sin título"
        self.ruta = None
        # B-2470: (versión, huella del código) que calculó lo que se ve, si se abrió de la caché de otra; None: lo de ahora.
        # `piezas_distintas`: cuántos cuerpos no salieron iguales a los guardados (pasos rápidos, que se calculan al abrir).
        self.calculado_con = None
        self.piezas_distintas = 0
        self.plugins_guardados = {}   # P-450: {id: {"version"}} de los plugins con que se guardó (ver `anotar_congelados`)
        self._fotos_abiertas = {}     # B-1110: {id de paso de plugin: (receta, foto)} tal como trajo el archivo al abrirlo
        self.token = uuid.uuid4().hex[:8]   # autoguardado de los «Sin título»: un archivo por documento (B-22)
        self.parametros = TablaParametros()
        self.operaciones = []
        self.marcador = 0
        self.resultados = []
        self._estados = []
        self._usados = []         # por paso: nombres de parámetros que leyó en el último cálculo
        self._valores = None      # valores de los parámetros con los que se hizo el último cálculo
        self._duraciones = []     # por paso: segundos que tardó su último cálculo (0 si no se ejecutó)
        self.al_calcular = None   # función(op) que la ventana pone para avisar «Calculando…» antes de un paso que se ejecuta
        self._esperando_hijo = False
        self.al_esperar = None    # función(segundos) que la ventana pone para avisar y repintar mientras trabaja el hijo (B-48)
        self._cache = {}          # solo mientras `desde_dict` abre un proyecto: índice → (datos, formas) guardados
        self._origen = {}         # REF-3: {id de paso con referencias viejas: estado antes de él, tal como se abrió}
        self._completadas = {}    # {id de paso: sus referencias ya completadas}, para quien las traiga sin completar
        self._memo = {}           # id de paso → su último cálculo (ver `_de_memo`)
        self._calcular_todo = False    # «Calcular todo» pedido: también el trabajador tiene que olvidar su memoria
        self._sin_partir = set()  # pasos de recetas viejas: su corte no divide el cuerpo (ver `_pasos_sin_partir`)
        self._previa = None       # la última vista previa calculada (ver `previsualizar` y `_de_previa`)
        self.posicion_pendiente = None    # componentes arrastrados sin capturar (`timeline/posicion.py`); no se guarda
        self._ultimo_prevuelo = None    # (huella, cálculo) de la última previa; se comparte con Aceptar
        self.diferir_calculo = False    # FL-3b: la ventana calcula en otro hilo (ver `CalculoDiferido`)
        self._precalculo = None         # [(tarea, datos, cálculo)] que la ventana ya hizo aparte para esta acción
        self._transacciones = 0         # `Sesion.transaccion` abiertas: un cambio a medias vuelve atrás (B-897)
        self.nuevos_aparte = False      # FL-3c: el puente en vivo calcula aparte los pasos nuevos (no hay previa que mida su costo)
        self._huellas_formas = {}       # FL-3c: huellas de `_conservar_formas`, entre ediciones
        self.diferir_avisos = False     # FL-3c: el puente avisa a los oyentes al terminar la herramienta (`_aviso_diferido`)
        self._aviso_diferido = False
        self._contador = 0
        self._contador_cotas = 0
        self.modificado = False
        self._oyentes = []
        self._deshacer, self._rehacer = [], []
        # Vistas guardadas (navegador › Vistas guardadas): nombre → cámara. Son datos del documento
        # (se guardan en el proyecto) pero no pasos del timeline: no entran en deshacer.
        self.vistas = {}
        # Datos de los otros espacios de trabajo (dibujo, render, animación): clave → dict de su ventana.
        # Como las vistas guardadas, se guardan con el proyecto pero no son pasos del timeline.
        self.espacios = {}
        # Comentarios del diseño (panel COMENTARIOS de Fusion): [{"texto", "fecha"}]. Se guardan con el proyecto.
        self.comentarios = []
        # Propiedades de cuerpos que en Fusion no son pasos del timeline (aspecto, material físico,
        # nombre, opacidad): id de cuerpo → {"apariencia": [r, g, b], "material": nombre, …}. Entran en
        # deshacer y se guardan con el proyecto.
        self.propiedades = {}
        # P-406: lo que los plugins guardan dentro del archivo, aparte de `propiedades` para no recalcular al deshacerlo:
        # {plugin: {"documento": {…}, "cuerpos": {id de cuerpo: {…}}}}. Entra en deshacer y se conserva sin el plugin.
        # Siempre se reemplaza entero, nunca se muta (`_foto` copia un solo nivel).
        self.datos_plugins = {}
        # Análisis guardados en el navegador (sección, cebra, curvatura…): nombre → {"tipo", "params",
        # "visible"}. Como en Fusion, no son pasos del timeline pero se guardan con el diseño.
        self.analisis = {}
        # Tabla de configuraciones (CONFIGURAR): {"columnas": [{"tipo": "parametro", "nombre"} |
        # {"tipo": "suprimir", "op"}], "filas": [{"nombre", "valores"}], "activa": nombre}.
        self.configuraciones = {}
        # Carpetas del timeline (Fusion: Organize features into groups): [{"id", "nombre", "pasos", "plegado"}].
        # Una carpeta NO es un paso: agrupa pasos ya existentes, no entra en el recálculo ni cambia el orden (SC9).
        self.grupos = []
        # Unidades de pantalla del documento (cm, m, in, ft; kg, lb): solo cambian cómo se muestran las medidas. Como los
        # comentarios, se guardan con el proyecto (solo si no son las de siempre) pero no entran en deshacer.
        self.unidades = dict(UNIDADES_DEFECTO)
        # Instrucciones de este proyecto para el Asistente IA (IA-12). Como los comentarios: se guardan con el proyecto
        # pero no entran en deshacer (son una nota para la IA, no el diseño). Un archivo ajeno las trae: son texto de otro.
        self.instrucciones = ""
        self._cerrado = False

    def cerrar(self):
        """Avisa a los plugins que este documento deja de estar abierto, una sola vez (P-395)."""
        if not self._cerrado:
            self._cerrado = True
            sdk.emitir("documento_cerrado", self, self.ruta)

    def _avisar_parametros(self, antes):
        """«parametro_cambiado» una vez por fila de la tabla creada, cambiada o quitada respecto de `antes` (`a_lista`)."""
        viejos = {p["nombre"]: p for p in antes}
        nuevos = {p["nombre"]: p for p in self.parametros.a_lista()}
        for nombre in {**viejos, **nuevos}:
            if viejos.get(nombre) != nuevos.get(nombre):
                sdk.emitir("parametro_cambiado", self, nombre)

    def fijar_instrucciones(self, texto):
        texto = str(texto).strip()
        if len(texto) > TOPE_INSTRUCCIONES:
            raise ErrorDocumento(f"Las instrucciones tienen {len(texto)} caracteres; el máximo es {TOPE_INSTRUCCIONES}.")
        if texto != self.instrucciones:
            self.instrucciones = texto
            self.modificado = True
            self._notificar()

    def fijar_unidades(self, longitud=None, masa=None):
        """Cambia las unidades con que se muestran longitudes (mm, cm, m, in, ft) y masas (g, kg, lb). No toca el
        modelo ni las expresiones: «2 in» sigue valiendo 50.8 mm en cualquier documento."""
        if longitud is not None and longitud not in LONGITUDES:
            raise ErrorDocumento(f"Unidad de longitud desconocida «{longitud}»: {', '.join(LONGITUDES)}.")
        if masa is not None and masa not in MASAS:
            raise ErrorDocumento(f"Unidad de masa desconocida «{masa}»: {', '.join(MASAS)}.")
        nuevas = {"longitud": longitud or self.unidades["longitud"], "masa": masa or self.unidades["masa"]}
        if nuevas != self.unidades:
            self.unidades = nuevas
            self.modificado = True
            self._notificar()

    # ------------------------------------------------------------ notificación
    def suscribir(self, funcion):
        self._oyentes.append(funcion)

    def desuscribir(self, funcion):
        self._oyentes.remove(funcion)

    def _notificar(self):
        if self.diferir_avisos:
            self._aviso_diferido = True
            return
        for f in list(self._oyentes):
            try:
                f()
            except Exception:       # B-950: el cambio ya está hecho; un oyente roto no lo da por fallido
                log.exception("Falló un oyente al avisar el cambio del documento; se sigue con los demás")

    # ------------------------------------------------------------ consultas
    def nuevo_id(self):
        self._contador += 1
        ids = {o.id for o in self.operaciones}
        while f"op{self._contador}" in ids:
            self._contador += 1
        return f"op{self._contador}"

    def indice(self, op_id):
        for i, o in enumerate(self.operaciones):
            if o.id == op_id:
                return i
        raise ErrorDocumento(f"No existe la operación '{op_id}'.")

    def operacion(self, op_id):
        return self.operaciones[self.indice(op_id)]

    def estado_en(self, indice):
        """Estado del modelo DESPUÉS de los primeros `indice` pasos (0 = vacío)."""
        indice = max(0, min(indice, len(self._estados)))
        estado = self._estados[indice - 1] if indice > 0 else EstadoModelo()
        estado.operaciones = self.operaciones
        return estado

    @property
    def estado_final(self):
        return self.estado_en(self.marcador)

    def resultado(self, op_id):
        return self.resultados[self.indice(op_id)]

    def dependientes(self, op_id):
        return [o for o in self.operaciones if op_id in o.dependencias()]

    # ------------------------------------------------------------ deshacer / rehacer
    def _historia(self, indice, valores):
        """REF-3: función(id de cuerpo) → {"giros": [[paso, giro…]] que giraron ese cuerpo, "cortes": [pasos que cortan],
        "patrones": [[paso, cantidades…]]}, de los pasos activos antes de `indice`."""
        def evaluar_angulo(expr):
            return evaluar(expr, ANGULO, valores)

        def de(cid):
            giros = []
            cortes = [op.id for op in self.operaciones[:indice]
                      if not op.suprimida and op.p.get("operacion") == "cortar"]
            for op in self.operaciones[:indice]:
                if op.suprimida or not (op.p.get("cuerpos") if isinstance(op.p.get("cuerpos"), list) else None):
                    continue
                if not (str(cid).split(".")[0] == op.id if op.p.get("copiar") else cid in op.p["cuerpos"]):
                    continue
                try:
                    g = op.giro(evaluar_angulo)
                except (ErrorExpresion, KeyError, TypeError, ValueError):
                    continue
                if g:
                    giros.append([op.id, *g])
            patrones = [[op.id, *(op.p.get(k) for k in ("n1", "n2", "n")),
                         *(len(v) if isinstance(v := op.p.get(k), list) else 0 for k in ("suprimir", "puntos", "coordenadas"))]
                        for op in self.operaciones[:indice] if not op.suprimida and op.TIPO == "patron"]
            return {"giros": giros, "cortes": cortes, "patrones": patrones}

        return de

    def _sellar_historia(self, op, indice):
        """Las referencias recién elegidas anotan la historia de su cuerpo, aunque esté vacía (ver `refs.anotar_dudas`):
        así volver a elegir la misma arista después de girar no hereda lo anotado antes."""
        de = self._historia(indice, self._valores_o_nada() or {})

        def sellar(r):
            if "historia" in r or "completada" in r:
                return r
            return type(r)({**r, **entorno_en_componente(r, self.estado_en(indice)), "historia": de(r.get("cuerpo"))})

        _refs_de(op, sellar)

    def _reanclar(self, op, indice):
        """REF-4: Aceptar un paso que avisaba «puede haber tomado otra» confirma lo que muestra: sus referencias se
        vuelven a tomar de ahí y el aviso no vuelve hasta que cambie la pieza."""
        estado = self.estado_en(indice)
        de = self._historia(indice, self._valores_o_nada() or {})

        def una(r):
            try:
                with motor_refs.anotar_dudas([], op.nombre, de):
                    sub = resolver_ref(r, estado).forma
                nueva = motor_refs.referencia(r["cuerpo"], sub, estado.cuerpos[r["cuerpo"]].forma)
            except Exception:  # noqa: BLE001 — una mejora (B-453): sin ella queda la referencia de antes
                log.warning("No se volvió a tomar una referencia de %s:\n%s", op.id, traceback.format_exc())
                return r
            return nueva if "indice" in nueva else r

        _refs_de(op, una)

    def completar_referencias(self, desde=0, *nuevas, del_padre=False):
        """REF-3 (B-2022): antes de cambiar un diseño abierto, completa las referencias viejas de los pasos desde `desde`
        (los que se van a recalcular) y de las versiones `nuevas` de pasos, contra el cuerpo tal como se abrió; desde ahí
        se portan como nuevas. No al abrir (tardaría más) ni al ejecutar un paso. Va al archivo cuando la persona guarda."""
        from ..nucleo import aislado

        # El proceso aparte no completa por su cuenta: solo para ponerse igual que el padre (`aislado._documento`)
        if not (self._origen or self._completadas) or aislado.EN_HIJO and not del_padre:
            return
        for op in (*self.operaciones[desde:], *nuevas):
            estado = self._origen.pop(op.id, None)
            if estado is None:
                _heredar_completadas(op, self._completadas.get(op.id))
                continue
            de = self._historia(next(i for i, o in enumerate(self.operaciones) if o.id == op.id),
                                self._valores_o_nada() or {})

            def una(r, e=estado, de=de):
                hecha = completar(r, e)
                if datos := hecha.get("completada"):
                    datos["historia"] = de(r.get("cuerpo"))
                return hecha

            try:
                cambio = _cambiar_refs_del_paso(op, una)
            except Exception:  # noqa: BLE001 — una mejora (B-453): sin ella el paso resuelve como siempre
                log.warning("No se completaron las referencias de %s:\n%s", op.id, traceback.format_exc())
                continue
            self._completadas[op.id] = _completadas_de(op)
            m = self._memo.get(op.id)
            if cambio and m is not None and m["op"] is op:     # mismo resultado: la memoria del paso sigue valiendo
                m["receta"] = _receta(op)

    def _instantanea(self):
        return json.dumps(self.a_dict())

    def _guardar_para_deshacer(self):
        self._deshacer.append(self._instantanea())
        del self._deshacer[:-_LIMITE_DESHACER]
        while len(self._deshacer) > 1 and sum(len(s) for s in self._deshacer) > _LIMITE_BYTES_DESHACER:
            del self._deshacer[0]
        self._rehacer.clear()

    def agrupar_deshacer(self, marca, propias=()):
        """Deja como un solo paso de deshacer cada tramo seguido de entradas propias hechas desde que la pila tenía
        `marca` entradas (diálogo Parámetros; `propias` son sus instantáneas). Conserva la primera de cada tramo,
        que guarda el estado de antes del tramo, y borra las demás: un comando hecho afuera mientras tanto corta el
        tramo y conserva su propio paso (H-59)."""
        # por identidad, no por texto: un apply que no cambia nada deja una instantánea igual a la de un comando de afuera
        propias, borrar, en_tramo = {id(s) for s in propias}, [], False
        for i in range(max(0, marca), len(self._deshacer)):
            propia = id(self._deshacer[i]) in propias
            if propia and en_tramo:
                borrar.append(i)              # sigue el tramo: la entrada intermedia no hace falta
            en_tramo = propia
        for i in reversed(borrar):
            del self._deshacer[i]

    def puede_deshacer(self):
        return bool(self._deshacer)

    def puede_rehacer(self):
        return bool(self._rehacer)

    def deshacer(self):
        if not self._deshacer:
            return
        if registro_uso.activo is not None:
            registro_uso.activo.emitir("deshacer")
        datos = json.loads(self._deshacer[-1])
        calculo = self._prevuelo_receta(datos)
        self._rehacer.append(self._instantanea())
        self._deshacer.pop()
        self._cargar(datos, calculo)
        sdk.emitir("cambio_deshecho", self, None)

    def rehacer(self):
        if not self._rehacer:
            return
        if registro_uso.activo is not None:
            registro_uso.activo.emitir("rehacer")
        datos = json.loads(self._rehacer[-1])
        calculo = self._prevuelo_receta(datos)
        self._deshacer.append(self._instantanea())
        self._rehacer.pop()
        self._cargar(datos, calculo)
        sdk.emitir("cambio_rehecho", self, None)

    def _cargar(self, datos, calculo=None, aparte=False):
        """Deshacer/rehacer: vuelve a la receta `datos` recalculando solo desde el primer paso que cambia (antes
        recalculaba desde el paso 0: con una rosca modelada de 30 s, cada deshacer tardaba ~35 s). `aparte`: B-1066,
        `apply_recipe` en vivo; si el proceso aparte falla, se calcula aquí como siempre."""
        for n, d in enumerate(datos.get("operaciones", []), 1):    # B-285: un id raro rompía después delete_feature
            if not isinstance(d.get("id"), str) or not d["id"].strip():
                raise ErrorOperacion(f"Paso {n}: id de texto, llegó {d.get('id')!r}.")
            if es_tipo_plugin(d.get("tipo")):
                clase_de_paso(d)  # falla antes de modificar el documento o lanzar el trabajador
        ids = Counter(d.get("id") for d in datos.get("operaciones", []))
        if repetidos := sorted((i for i, n in ids.items() if n > 1), key=str):      # B-262: un paso taparía al otro
            raise ErrorOperacion(f"Pasos con el mismo número interno: {', '.join(map(str, repetidos))}.")
        for d in datos.get("operaciones", []):
            if d.get("tipo") == "scu":
                for sufijo in ("_o", "_x", "_y", "_z", "_xy", "_xz", "_yz"):
                    derivado = f"{d['id']}{sufijo}"
                    if derivado in ids:
                        raise ErrorOperacion(f"Id derivado {derivado} choca con SCU {d['id']}.")
        for props in (datos.get("propiedades") or {}).values():                   # B-262: nombres de cuerpos también
            exigir_nombre(props.get("nombre") if isinstance(props, dict) else None)
        if calculo is None:
            try:
                calculo = self._prevuelo_receta(datos, aparte)
            except ErrorDocumento as e:
                from ..nucleo.aislado import Cancelado
                if not aparte or isinstance(e.__cause__, Cancelado):
                    raise
                calculo = self._prevuelo_receta(datos)
        antes_ops, antes_marcador, antes_props = self.operaciones, self.marcador, self.propiedades
        antes_valores = self._valores_o_nada()
        self.parametros = TablaParametros.desde_lista(datos.get("parametros"))
        self.propiedades = {k: dict(v) for k, v in (datos.get("propiedades") or {}).items()}
        self.datos_plugins = datos_plugins_de(datos)
        self.analisis = {k: dict(v) for k, v in (datos.get("analisis") or {}).items()}
        self.configuraciones = dict(datos.get("configuraciones") or {})
        self.espacios = dict(datos.get("espacios", {}))    # deshacer/rehacer también revierten los espacios
        nuevas = [operacion_desde_dict(_migrar(d)) for d in datos.get("operaciones", [])]
        self.grupos = _grupos_de(datos, {o.id for o in nuevas})     # deshacer/rehacer también revierten las carpetas
        antes_sin_partir, self._sin_partir = self._sin_partir, self._pasos_sin_partir(datos, nuevas)
        if self._sin_partir != antes_sin_partir:
            self._memo.clear()
        self._contador_cotas = datos.get("contador_cotas", 0)
        conocidos = {c.nombre for o in nuevas if isinstance(o, OpBoceto) for c in o.boceto.cotas.values() if c.nombre}
        self.parametros, self._contador_cotas = self._tabla_cotas(nuevas, conocidos)
        self.marcador = min(datos.get("marcador", len(nuevas)), len(nuevas))
        self._contador = datos.get("contador", len(nuevas))
        self.modificado = True
        despues_valores = self._valores_o_nada()
        a, d = antes_valores or {}, despues_valores or {}
        cambiados = {k for k in set(a) | set(d)
                     if a.get(k) != d.get(k)}
        desde = 0
        if (self.propiedades == antes_props and antes_valores is not None and despues_valores is not None
                and self._sin_partir == antes_sin_partir):
            tope = min(len(antes_ops), len(nuevas), antes_marcador, self.marcador, len(self._estados),
                       len(self._usados))
            while (desde < tope and nuevas[desde].a_dict() == antes_ops[desde].a_dict()
                   and not (self._usados[desde] & cambiados)):
                nuevas[desde] = antes_ops[desde]          # el mismo objeto: guarda lo que leyó al calcularse
                desde += 1
        viejas = {o.id: o for o in antes_ops}
        for k in range(desde, len(nuevas)):             # también los posteriores: la memoria por paso los reusa
            o = viejas.get(nuevas[k].id)
            if o is not None and type(o) is type(nuevas[k]) and o.a_dict() == nuevas[k].a_dict():
                nuevas[k] = o
        self.operaciones = nuevas
        self._terminar_recalculo(desde, calculo)

    def _foto(self):
        """Receta y cálculo del documento tal como están, para volver sin recalcular (`_volver_a_foto`)."""
        foto = _copia_plana(self)
        foto["_memo"] = {k: dict(m) for k, m in self._memo.items()}     # `_de_memo` cambia las entradas en el lugar
        # cada paso entero: `ejecutar` deja `_usados`, `_textos_parametricos`, `perdidas`... (y lo que se sume)
        return foto, [(op, _copia_plana(op)) for op in self.operaciones], self._nombres_cuerpos()

    def _volver_a_foto(self, foto, receta):
        """B-331: vuelve a `foto` (de `_foto`) sin recalcular, si su receta es todavía `receta` (el JSON de
        `a_dict` de cuando se tomó). Si algo se cambió en el lugar (un paso, un parámetro, un nombre de cuerpo), no
        toca nada y devuelve False: ahí hay que volver con `_cargar`, que recalcula."""
        valores, pasos, nombres = foto
        if self._nombres_cuerpos() != nombres:       # `_poner_nombres` también renombra los estados ya calculados
            return False
        ahora = dict(vars(self))
        self.__dict__.update(valores)
        if json.dumps(self.a_dict()) != receta:
            self.__dict__.clear()
            self.__dict__.update(ahora)
            return False
        for op, atributos in pasos:
            op.__dict__.clear()
            op.__dict__.update(atributos)
        self._notificar()
        return True

    @staticmethod
    def _pasos_sin_partir(datos, operaciones):
        """Pasos cuyo corte no divide el cuerpo: los que la receta nombra o, en una receta de antes de B-116 (sin la
        clave), todos. Así un archivo viejo abre igual: sus pasos siguientes nombran un solo cuerpo."""
        lista = datos.get("sin_partir")
        return {i for i in lista if isinstance(i, str)} if isinstance(lista, list) else {o.id for o in operaciones}

    def _valores_o_nada(self):
        try:
            return self.parametros.valores()
        except ErrorExpresion:
            return None

    # ------------------------------------------------------------ edición del timeline
    def componente_activo(self):
        """ASM-9 (Activate Component): id del componente activo, "" = el predeterminado (la raíz). Si ya no existe, la raíz."""
        activo = self.propiedad("__navegador__", "componente_activo", "")
        return activo if activo in self.estado_final.componentes else ""

    def activar_componente(self, ref):
        """Activa el componente `ref` (id, nombre o uno de sus cuerpos; "" = el predeterminado): los pasos nuevos crean
        sus cuerpos ahí. Como en Fusion, no cambia el modelo ni entra en el deshacer."""
        from .ops_ensamblar import componente_por_ref
        destino = componente_por_ref(self.estado_final, ref) if ref else ""
        if ref and destino is None:
            raise ErrorDocumento(f"No hay un componente «{ref}».")
        self.propiedades.setdefault("__navegador__", {})["componente_activo"] = destino
        self.modificado = True
        self._notificar()
        return destino

    def _fijar_ocultos(self, op):
        """B-118: como en Fusion, lo que combina sin objetos elegidos alcanza a lo que se veía al crear el paso. Lo
        oculto se anota en el paso: mostrar u ocultar después no cambia el resultado, y editarlo lo conserva."""
        vieja = next((o for o in self.operaciones if o.id == op.id), None)
        # B-2517: crear un paso, o cambiarle algo, lo pasa a las reglas de hoy
        op.reparar_curvas = not isinstance(op, OpBoceto) and (vieja is None or vieja.reparar_curvas or op.p != vieja.p)
        if vieja is not None:
            op.ocultos, op.activo, op.pose_activo = vieja.ocultos, vieja.activo, vieja.pose_activo
            op.seguir, op.con_pieza = copy.deepcopy(vieja.seguir), vieja.con_pieza
            if _redefinido(op, vieja):       # B-2607 y B-2609: su marco es de ahora
                op.seguir, op.con_pieza = None, isinstance(op, OpPlano)
                if isinstance(op, OpBoceto) and op.activo:
                    self._fijar_activo(op, self.estado_en(self.operaciones.index(vieja)))
            return
        op.activo = self.componente_activo()
        self._fijar_activo(op)
        op.seguir = None
        op.con_pieza = isinstance(op, OpPlano)
        if any(k in op.p for k in ("operacion", "forma_patron", "transformaciones")):
            ocultos = self.propiedad("__navegador__", "ocultos", [])
            op.ocultos = sorted(i for i in ocultos if isinstance(i, str)) if isinstance(ocultos, list) else []

    def _fijar_activo(self, op, estado=None):
        """Un paso nuevo con un componente activo guarda dónde estaba. Nuevo componente sin padre pedido lo toma
        como padre explícito. Un boceto en una cara suya ancla ahí su origen (`OpBoceto._anclar_a_la_cara`). El resto
        sigue al componente (B-1135) solo si no nace de geometría suya: un boceto en su cara, una copia o una
        división de sus cuerpos ya se mueven con él."""
        op.pose_activo = None
        if not op.activo:
            return
        estado = self.estado_final if estado is None else estado
        pose = pose_de_componente(estado, op.activo).tolist()
        if isinstance(op, OpComponente):
            if not op.p.get("padre"):
                op.p["padre"], op.p["pose_padre"] = op.activo, pose
            return
        suyos = familia(estado, op.activo)
        if isinstance(op, OpBoceto) and op.p.get("plano") == "cara":
            cuerpo = estado.cuerpos.get((op.p.get("cara") or {}).get("cuerpo"))
            if cuerpo is not None and cuerpo.componente in suyos:
                op.pose_activo = pose
            return
        if not self._nace_de(op, estado, suyos):
            op.pose_activo = pose

    def _nace_de(self, op, estado, suyos, deps=None):
        """True si `op` nace de geometría de los componentes `suyos` (un boceto en una cara suya, una copia…): ya se mueve
        con ellos. `deps`: solo esas dependencias, en vez de todas las de `op`."""
        creadores = {c.op_id for c in estado.cuerpos.values() if c.componente in suyos}
        pasos = {o.id: o for o in self.operaciones}
        vistos = set()
        # B-1150: sobre qué cuerpos corta o une (objetivo y afectados) no es de dónde nace: el paso sigue igual al componente
        faltan = list(deps if deps is not None else op.dependencias() - op._usados
                      - _deps_objetivo(op.p.get("objetivo")) - _deps_objetivo(op.p.get("objetivos")))
        while faltan:
            k = faltan.pop()
            if k in vistos:
                continue
            vistos.add(k)
            if k in creadores:
                return True
            if k in pasos and not isinstance(pasos[k], OpComponente):    # sus cuerpos no son una referencia
                faltan += pasos[k].dependencias()
        return False

    def _seguir_pieza(self, i):
        """B-2497: el paso `i`, recién calculado, corta, une o interseca: decide a qué componente movido por una unión sigue
        su herramienta, para que al accionarla la pieza no cambie de forma. Si no se puede seguir, deja el aviso. Solo
        pasos creados con uniones antes (`Operacion.seguir`); los de un archivo de antes no se tocan."""
        op = self.operaciones[i]
        antes, estado = self.estado_en(i), self.estado_en(i + 1)
        if self.resultados[i].estado not in ("ok", "aviso"):
            return
        nuevo = self._decidir_seguir(op, antes, estado)
        if nuevo.get("componente") and nuevo["componente"] == (op.seguir or {}).get("componente"):
            return                      # ya la seguía: la pose es la de cuando se creó
        viejo, op.seguir = op.seguir, nuevo
        if nuevo == (viejo or {}):
            return
        if viejo:                       # editarlo cambió a quién sigue: lo calculado usó lo de antes
            self.recalcular(i)
            return
        # recién decidido: la herramienta todavía no se movió (mismas formas), así que no hace falta calcular otra vez
        if "componente" in nuevo:
            op._usados = op._usados | {nuevo["componente"].split(".")[0]}
        if "aviso" in nuevo:
            r = self.resultados[i]
            self.resultados[i] = ResultadoPaso("aviso", " ".join(filter(None, (r.mensaje, nuevo["aviso"]))))
        if m := self._memo.get(op.id):
            m.update(receta=_receta(op), resultado=self.resultados[i], op_usados=set(op._usados))
        self._notificar()

    def _decidir_seguir(self, op, antes, estado):
        """El `seguir` que le toca a `op` (ver `Operacion.seguir`), con el estado de antes y de después del paso."""
        if isinstance(op, (OpBoceto, OpPlano)) and op.seguir is not None:     # se decide al crearlo o al redefinirlo
            return op.seguir
        movidos = {c for u in antes.uniones.values() for c in u["componentes"]}

        def lleva(comp):        # el componente (él o el de arriba) que una unión mueve y lo arrastra; "" si no se mueve
            vistos = set()
            while comp in antes.componentes and comp not in vistos:
                if comp in movidos:
                    return comp
                vistos.add(comp)
                comp = antes.componentes[comp].get("padre")
            return ""

        def de_cuerpo(ref):     # el componente movido que lleva la cara, arista o vértice `ref`; None si no es de un cuerpo
            while isinstance(ref, dict) and ref.get("tipo") == "forzado":
                ref = ref.get("base")
            cid = ref.get("cuerpo") if isinstance(ref, dict) else None
            cuerpo = antes.cuerpos.get(cid) if isinstance(cid, str) else None
            return None if cuerpo is None else lleva(cuerpo.componente)

        pasos = {o.id: o for o in self.operaciones}

        def va_con_pieza(pid):      # B-2612: el plano se mueve con sus cuerpos, y todos se mueven igual
            cuerpos = antes.planos_de_pieza.get(pid, ())
            return bool(cuerpos) and len({k in antes.cuerpos and lleva(antes.cuerpos[k].componente) for k in cuerpos}) == 1

        def suelto(pid):        # un plano de una pieza que se mueve pero que no la sigue (p. ej. de un archivo de antes)
            plano = pasos.get(str(pid).split("_")[0])
            if not isinstance(plano, OpPlano) or (plano.seguir or {}).get("componente") or va_con_pieza(plano.id):
                return False
            refs_plano = plano.p.get("refs") or []
            return any(de_cuerpo(r) for r in refs_plano) or any(
                suelto(k) for k in dependencias_de(refs_plano) if k != plano.id)

        if isinstance(op, OpPlano):     # B-2609: un plano sacado de una pieza que se mueve va con ella, como la hoja
            llevan = {de_cuerpo(r) for r in op.refs_de_forma()}
            if len(llevan) == 1 and (comp := next(iter(llevan))):
                return {"componente": comp, "pose": pose_de_componente(antes, comp).tolist()}
            if any(llevan):
                return {"aviso": f"«{op.nombre}»: sale de piezas que se mueven distinto; al accionar las uniones lo "
                                 "dibujado en él puede cambiar."}
            return {}

        if isinstance(op, OpBoceto):
            if op.p.get("plano") != "cara" and suelto(op.p.get("plano")):
                return {"aviso": f"«{op.nombre}»: queda fijo en el espacio; al accionar las uniones no va con la pieza."}
            # B-2607: la cara sola no dice cómo giró ni cuánto se corrió de costado: la hoja sigue a su pieza
            cara = antes.cuerpos.get((op.p.get("cara") or {}).get("cuerpo")) if op.p.get("plano") == "cara" else None
            comp = lleva(cara.componente) if cara is not None else ""
            if not comp or (op.pose_activo is not None and lleva(op.activo) == comp):   # si está activo, ya la sigue
                return {}
            return {"componente": comp, "pose": pose_de_componente(antes, comp).tolist()}

        combina, divide = op.TIPO == "combinar", op.TIPO == "dividir_cuerpo"      # B-2501 y B-2503: sin herramienta anotada
        if op.p.get("pose") or not (combina or divide) and all(     # B-178
                h[1] == "nuevo" for h in estado.herramientas.get(op.id, ())):
            return {}
        # por volumen, no solo por identidad: calculado en el proceso aparte, todas las formas vuelven nuevas
        tocados = [c for k, c in antes.cuerpos.items() if c.tipo == "solido" and (k not in estado.cuerpos or (
            estado.cuerpos[k].forma is not c.forma and not _mismo_volumen(c.forma, estado.cuerpos[k].forma, 1e-9)))]
        herramientas = []       # Combinar: cuerpos de verdad; los consumidos no cuentan como lo que el paso cambia
        if combina:
            herramientas = [antes.cuerpo(h) for h in op.p["herramientas"]]
            tocados = [c for c in tocados if c.id not in {h.id for h in herramientas}]
        nombres = ", ".join(c.nombre for c in tocados)
        aviso = {"aviso": f"«{nombres}»: queda fijo en el espacio; al accionar las uniones la pieza cambia."}
        llevan = {lleva(c.componente) for c in tocados}
        mueven = {lleva(h.componente) for h in herramientas} - {""}
        moviles = {k for k in antes.componentes if lleva(k)}
        if not any(llevan):
            # B-2506: una pieza quieta cortada «hasta» algo de una que se mueve también cambia al accionarla; solo si la
            # extensión lo usa (el diálogo guarda la cara aunque después se elija una distancia)
            p = op.p
            usa = {"hasta": p.get("extension") in ("objeto", "hasta"),
                   "hasta2": p.get("direccion") == "dos_lados" and p.get("extension2", p.get("extension")) == "objeto"}
            limite = any(self._nace_de(None, antes, moviles, dependencias_de([p[k]]))
                         for k in usa if usa[k] and p.get(k))
            # B-2607: tampoco la herramienta de un boceto que gira con una pieza que se mueve
            faltan, vistos, hoja = list(op.dependencias()), set(), False
            while faltan and not hoja:      # sus bocetos y los planos (y planos de planos) donde están
                o = pasos.get(str(faltan.pop()).split("_")[0])
                if isinstance(o, (OpBoceto, OpPlano)) and o.id not in vistos:
                    vistos.add(o.id)
                    hoja = bool((o.seguir or {}).get("componente")) or any(
                        k in antes.cuerpos and lleva(antes.cuerpos[k].componente)
                        for k in antes.planos_de_pieza.get(o.id, ()))
                    faltan += o.dependencias()
            return aviso if tocados and (mueven or limite or hoja) else {}
        if not combina and not divide and len(llevan) > 1 and op.pose_activo is not None and lleva(op.activo) in llevan - {""}:
            return {}                   # B-1150: activó una de las dos a propósito y el paso sigue a esa, como antes
        comp = next(iter(llevan))
        def sin_calcular(o):    # sus dependencias propias, sin lo que sumó al calcularse
            nuevo = copy.copy(o)
            nuevo._usados = set()
            nuevo.p = dict(o.p, objetivo="", objetivos=[])
            return nuevo

        sin_correr = sin_calcular(op)
        if divide:
            sin_correr.p["cuerpo"] = ""
        for clave in ("hasta", "hasta2"):      # B-2502: hasta dónde llega no es de dónde nace
            if clave in op.p:
                sin_correr.p[clave] = None
        if len(llevan) == 1:
            suyos = {k for k in antes.componentes if lleva(k) == comp}

            def ya_va(o):       # el paso `o` ya se mueve con la pieza: no hay que correrlo otra vez
                return ((o.seguir or {}).get("componente") == comp
                        or (o.pose_activo is not None and lleva(o.activo) == comp)
                        or self._nace_de(sin_calcular(o), antes, suyos))    # B-2504: p. ej. un agujero en su cara

            if pasos := op.p.get("pasos"):      # patrón o simetría de operaciones: copia herramientas ya puestas
                # B-2504: el original tiene que ir con la pieza; una unión puesta después lo dejó donde estaba
                union = max((self.indice(k.split(".")[0]) for k, u in antes.uniones.items()
                             if any(lleva(c) == comp for c in u["componentes"])), default=-1)
                if not all(self.indice(o.id) > union and ya_va(o)
                           for o in self.operaciones[:self.indice(op.id)] if o.id in pasos):
                    return aviso
                # el eje, las direcciones o el plano de las copias: todos de la pieza, ya giran con ella; ninguno, las sigue
                refs = [t.get(k) for t in (op.p, *op.p.get("transformaciones", ())) if isinstance(t, dict)
                        for k in ("dir1", "dir2", "plano_dir2", "eje", "plano", "ruta", "puntos", "referencia") if t.get(k)]
                deps = [dependencias_de(r if isinstance(r, list) else [r]) for r in refs]
                en_pieza = [self._nace_de(None, antes, suyos, d) for d in deps]
                if any(self._nace_de(None, antes, moviles - suyos, d) for d in deps) or any(en_pieza) != all(en_pieza):
                    return aviso
                return {} if any(en_pieza) else {"componente": comp, "pose": pose_de_componente(antes, comp).tolist()}
            if self._nace_de(sin_correr, antes, suyos) or (herramientas and all(
                    lleva(h.componente) == comp for h in herramientas)):
                return {}
            # la herramienta que se conserva y la copia que se une a la pieza se separarían: no se duplica en silencio
            if mueven - {comp} or (combina and op.p["mantener"] and op.p["operacion"] == "unir"):
                return aviso
            # un boceto suyo que se corre solo (marco propio en el componente activo) o algo nacido de otra pieza móvil
            otros = moviles - suyos
            sueltos = any(isinstance(o, OpBoceto) and o.pose_activo is not None and o.p.get("marco")
                          and lleva(o.activo) and o.id in sin_correr.dependencias() for o in self.operaciones)
            if not sueltos and not self._nace_de(sin_correr, antes, otros):
                return {"componente": comp, "pose": pose_de_componente(antes, comp).tolist()}
            if sueltos and op.pose_activo is not None and lleva(op.activo) == comp:
                return {}
        return aviso

    def actualizar_calculo(self):
        """B-2470: antes de un cambio, si lo que se ve lo calculó otra versión, se rehace todo con la de ahora: nunca se
        mezclan pasos viejos y nuevos. Va antes de tocar nada (la ventana puede diferirlo al proceso aparte)."""
        if self.calculado_con is not None:
            self.olvidar_memoria()
            self.recalcular(0)

    def agregar(self, op, revisar_autointersecciones=True, aparte=False):
        """Inserta la operación en la posición del marcador (como Fusion) y la ejecuta. `aparte`: la calcula en un proceso
        aparte aunque el documento sea chico (un paso pesado aceptado desde la ventana, B-306)."""
        self.actualizar_calculo()
        exigir_nombre(op.nombre)                       # P-93: el `name` de las herramientas de creación también
        if any(o is op for o in self.operaciones):     # B-592: un paso nunca queda dos veces
            raise ErrorDocumento(f"«{op.nombre}» ya está en el timeline.")
        if any(o.id == op.id for o in self.operaciones):    # B-592: un id repetido rompería la receta; el paso nuevo toma uno propio
            op.id = self.nuevo_id()
        self._fijar_ocultos(op)
        tabla, contador = self._tabla_cotas(self.operaciones[:self.marcador] + [op] + self.operaciones[self.marcador:])
        desde = min(self.marcador, self._primer_afectado(tabla))
        self.completar_referencias(desde, op)
        self._sellar_historia(op, self.marcador)
        cambio = {"tipo": "agregar", "indice": self.marcador, "operacion": op.a_dict()}
        # B-1066: un paso al final solo calcula aparte él mismo (los anteriores ya están hechos aquí): un boceto con proyecciones
        # antes no lo deja en la ventana (solevar círculo→ranura la congelaba ~11 s).
        al_final = desde == self.marcador == len(self.operaciones)
        forzado = (not aparte and self._nuevo_aparte(op)
                   and not self._pasos_con_efectos_propios([op] if al_final else self.operaciones))
        try:
            calculo = (None if not aparte and desde == self.marcador and _barata(cambio["operacion"])   # FL-5
                       else self._prevuelo_cambio(cambio, aparte=aparte or forzado or self._tarda_por_si([op])))
        except ErrorDocumento as e:
            from ..nucleo.aislado import Cancelado
            if not forzado or isinstance(e.__cause__, Cancelado):
                raise
            calculo = self._prevuelo_cambio(cambio)     # FL-3c: si el proceso aparte falla, el cálculo de siempre
        self._guardar_para_deshacer()
        i = self.marcador
        self.operaciones.insert(i, op)
        self._traer_aspectos_de_insercion(op)
        antes = self.parametros.a_lista()
        self.parametros, self._contador_cotas = tabla, contador
        self.marcador += 1
        self.modificado = True
        self._terminar_recalculo(desde, calculo, revisar_autointersecciones)
        if self.estado_en(i).uniones:
            self._seguir_pieza(i)
        if op.TIPO == "componente" and op.p.get("activar") and op.id in self.estado_final.componentes:
            self.activar_componente(op.id)        # ASM-18 «Activate»: lo que se cree después entra en él
        sdk.emitir("paso_agregado", self, op)
        self._avisar_parametros(antes)
        return self.resultados[i]

    def _traer_aspectos_de_insercion(self, op):
        """ASM-23: «Insertar componente» trae también el acabado, el aspecto del diseño y los aspectos por cara del otro
        diseño: viven en sus `propiedades`, no en el paso. Sus cuerpos entran como `<paso>.c1`, `.c2`… en el orden del
        diseño insertado (lo que hace `OpInsertarDiseno.ejecutar`)."""
        receta = op.TIPO == "insertar_diseno" and op.p.get("receta")
        if not receta or not receta.get("propiedades"):
            return
        from . import aspectos_doc
        otro = Documento.desde_dict(receta)
        aspectos_doc.traer(self, otro, {c.id: f"{op.id}.c{k}" for k, c in enumerate(otro.estado_final.cuerpos.values(), 1)})

    def exigir_editable(self, op_id):
        """P-404: un paso congelado (falta su plugin) no se edita."""
        op = self.operacion(op_id)
        if isinstance(op, OpCongelada):
            raise ErrorDocumento(f"«{op.nombre}» está congelado: {op.motivo}")
        if isinstance(op, OpQuitada):       # B-1740
            raise ErrorDocumento(f"«{op.nombre}» no se edita: {op.motivo} ya no está en OmniCAD.")

    def plugins_usados(self):
        """P-450: {id: {"version": texto}} de los plugins que usan sus pasos: la versión activa o, si falta, la
        guardada con el archivo. Sin rutas ni secretos: el diseño viaja con ESTO, no con el código."""
        usados = {}
        for op in self.operaciones:
            if es_tipo_plugin(op.TIPO):
                nombre = op.TIPO[len("plugin_"):].partition("__")[0]
                version = sdk.version_de_plugin(nombre) or self.plugins_guardados.get(nombre, {}).get("version")
                usados[nombre] = {"version": version} if version else {}
        return usados

    def plugins_faltantes(self):
        """P-450: [(id, versión con la que se guardó o None)] de los plugins cuyos pasos quedaron congelados."""
        ids = sorted({o.plugin for o in self.operaciones if isinstance(o, OpCongelada)} - set(sdk.PENDIENTES_CARGA))
        return [(i, self.plugins_guardados.get(i, {}).get("version")) for i in ids]

    def aviso_congelados(self):
        """El aviso de apertura si hay pasos de plugins que no están, o ""."""
        faltan = [i for i, _v in self.plugins_faltantes()]
        return (f"⚠ Falta el plugin {', '.join(faltan)}: pasos congelados (Archivo › Administrar plugins…)"
                if faltan else "")

    def aviso_otra_version(self):
        """B-2470: el aviso (un renglón) de un diseño que se ve como lo calculó otra versión, o ""."""
        if self.calculado_con is None:
            return ""
        version = self.calculado_con[0]
        con = version if version != VERSION else "otra copia"
        if n := self.piezas_distintas:
            return f"⚠ {n} {'pieza cambió' if n == 1 else 'piezas cambiaron'} desde {con}."
        return f"Se ve como se guardó ({con})."

    def aviso_quitados(self):
        """B-1740: el aviso de apertura si hay pasos de un tipo que ya no existe (chapa metálica), o ""."""
        pasos = [o for o in self.operaciones if isinstance(o, OpQuitada)]
        if not pasos:
            return ""
        cuales = f"{len(pasos)} pasos quedan" if len(pasos) > 1 else f"{pasos[0].nombre} queda"
        return f"⚠ OmniCAD ya no tiene {' y '.join(sorted({o.motivo for o in pasos}))}: {cuales} sin calcular."

    def reemplazar(self, op_id, nueva, revisar_autointersecciones=True, aparte=False, confirmar=False):
        """Edita un paso: la nueva versión conserva el id (las referencias siguen valiendo). `aparte`: como en `agregar`.
        `confirmar`: la persona vio lo elegido y lo acepta (Aceptar en la ventana; por la API no se confirma)."""
        self.exigir_editable(op_id)
        if revisar_autointersecciones:      # una vista previa (False) se arma sobre lo que se ve
            self.actualizar_calculo()
        i = self.indice(op_id)
        nueva.id = op_id
        self._fijar_ocultos(nueva)
        anterior = self.operaciones[i]
        # SOLIDO-29: la receta vieja avisaba de algo que no aplicaba; si la edición pasa a las reglas de hoy, se dice
        # B-2162 / B-1077: lo mismo con la «Dirección» calculada como antes
        cambia = ((anterior.p.get("version_solevacion") == 1 and nueva.p.get("version_solevacion") != 1
                   and NO_APLICADO in self.resultados[i].mensaje)
                  or (anterior.p.get("version_solevacion") != nueva.p.get("version_solevacion")
                      and DIRECCION_VIEJA in self.resultados[i].mensaje))
        # SOLIDO-35: con rieles, o con línea central y perfiles intermedios (B-2286, B-2287), las reglas de hoy pueden
        # dar otra forma (B-1967, B-1964, B-2139); sin editar no cambia
        antes_de = anterior.p.get("version_solevacion")
        renueva = (antes_de in (1, 2, 3, 4, 5, 6)
                   and nueva.p.get("version_solevacion") == nueva.PARAMS.get("version_solevacion")      # la de hoy
                   and bool((nueva.p.get("carriles") and antes_de < 6)
                            or (nueva.p.get("linea_central") and len(nueva.p.get("secciones") or ()) > 2)))
        if isinstance(anterior, OpBoceto) and isinstance(nueva, OpBoceto):      # H13: el editor ya lo hace; esto cubre la API
            valores = self.parametros.valores()
            fijar_cotas_borradas(nueva.boceto, {k.nombre: (valores[k.nombre], "deg" if k.tipo == "angulo" else "mm")
                                                for k in anterior.boceto.cotas.values() if k.nombre in valores})
        tabla, contador = self._tabla_cotas(self.operaciones[:i] + [nueva] + self.operaciones[i + 1:])
        desde = min(i, self._primer_afectado(tabla))
        self.completar_referencias(desde, nueva)
        if confirmar and "puede haber tomado" in (self.resultados[i].mensaje or ""):
            self._reanclar(nueva, i)
        self._sellar_historia(nueva, i)
        cambio = {"tipo": "reemplazar", "indice": i, "operacion": nueva.a_dict()}
        # P-444: sin booleanas en lo que se recalcula (todo barato, `_barata`) no hay caída nativa que aislar: fijar un
        # componente tras 150 pasos esperaba 1,5-3,5 s al proceso aparte para unos milisegundos de matrices.
        barato = not aparte and nueva.TIPO in ("componente", "lienzo") and self._solo_primitivas(desde)    # B-48: el resto se ensaya
        calculo = (None if barato and not self._tarda_por_si([nueva])
                   else self._prevuelo_cambio(cambio, aparte=aparte or self._tarda_por_si([nueva])))
        self._guardar_para_deshacer()
        self.operaciones[i] = nueva
        antes = self.parametros.a_lista()
        self.parametros, self._contador_cotas = tabla, contador
        self.modificado = True
        self._terminar_recalculo(desde, calculo, revisar_autointersecciones)
        # B-2497: un paso de antes no empieza a seguir por editarlo; un boceto que cambia de cara se decide de nuevo
        if nueva.seguir is not None or (self.estado_en(i).uniones and _redefinido(nueva, anterior)):
            self._seguir_pieza(i)
        sdk.emitir("paso_editado", self, nueva)
        self._avisar_parametros(antes)
        aviso = ("La pieza cambió: se aplican las reglas de hoy." if cambia
                 else "Ahora usa las reglas de hoy: revisá la forma." if renueva else "")
        r = self.resultados[i]      # el aviso del paso no tapa que cambió; si la cuenta corrió aparte, ya lo trae
        if aviso and r.estado in ("ok", "aviso") and not (r.mensaje or "").startswith(aviso):
            self.resultados[i] = ResultadoPaso("aviso", f"{aviso} {r.mensaje or ''}".rstrip())
        return self.resultados[i]

    def pegar(self, receta, usa=()):
        """Ctrl+V del timeline (SC9): copia el paso de `receta` con un id y un nombre nuevos («X (1)»), en el puesto
        donde el timeline inserta un paso nuevo (el marcador). Equivale a copiar y pegar una operación en Fusion.
        `usa`: los pasos que usaba el original (su `dependencias()`: la copia recién hecha no los conoce). Si usa algo
        que no está antes del marcador, avisa y no pega nada."""
        nueva = operacion_desde_dict(dict(receta))
        if isinstance(nueva, OpCongelada):      # su foto nombra los cuerpos del paso original: la copia los pisaría
            raise ErrorDocumento(f"«{nueva.nombre}» está congelado, no se pega: {nueva.motivo}")
        faltan = sorted((set(nueva.dependencias()) | set(usa)) - {o.id for o in self.operaciones[:self.marcador]})
        if faltan:
            que = ", ".join(faltan)
            if any(i in {o.id for o in self.operaciones} for i in faltan):
                raise ErrorDocumento(f"«{nueva.nombre}» usa {que}, que queda después del marcador: no se pegó. "
                                     "Rodá el marcador al final.")
            raise ErrorDocumento(f"«{nueva.nombre}» usa {que}, que no está en este documento: no se pegó.")
        contador, nueva.id = self._contador, self.nuevo_id()
        nombres = {o.nombre for o in self.operaciones}
        n = 1
        while f"{nueva.nombre} ({n})" in nombres:
            n += 1
        nueva.nombre = f"{nueva.nombre} ({n})"
        if original := next((k for k, o in enumerate(self.operaciones) if o.id == receta.get("id")), None):
            self.completar_referencias(original)
            self._completadas[nueva.id] = self._completadas.get(receta.get("id"))
        try:
            self.agregar(nueva)
        except Exception:      # B-900: al repetir tras calcular aparte, la copia lleva el mismo id que lo calculado
            self._contador = contador
            raise
        return nueva

    def set_propiedad(self, ids_cuerpos, clave, valor):
        """Aspecto, material, nombre u opacidad de uno o más cuerpos (None borra la sustitución)."""
        if clave == "nombre":
            exigir_nombre(valor)
        self._guardar_para_deshacer()
        for cid in ids_cuerpos:
            props = self.propiedades.setdefault(cid, {})
            if valor is None:
                props.pop(clave, None)
            else:
                props[clave] = valor
            if not props:
                del self.propiedades[cid]
        self.modificado = True
        if clave == "nombre":
            self._renombrar_cuerpos(ids_cuerpos, valor)
        self._notificar()

    def set_propiedades(self, cambios):
        """Varias propiedades de varios ids con UNA sola instantánea de deshacer (`set_propiedad` toma una por
        llamada y, con decenas de cuerpos y una imagen embebida, cada una cuesta): {id: {clave: valor | None}}.
        No sirve para «nombre» (renombrar recalcula): para eso, `set_propiedad`."""
        if any("nombre" in claves for claves in cambios.values()):
            raise ErrorDocumento("set_propiedades no cambia nombres: usá set_propiedad.")
        self._guardar_para_deshacer()
        for cid, claves in cambios.items():
            props = self.propiedades.setdefault(cid, {})
            for clave, valor in claves.items():
                if valor is None:
                    props.pop(clave, None)
                else:
                    props[clave] = valor
            if not props:
                del self.propiedades[cid]
        self.modificado = True
        self._notificar()

    # ------------------------------------------------------------ datos de plugins (P-406)
    def datos_de_plugin(self, plugin, cuerpo=None):
        """Copia de lo que `plugin` guardó en el documento, o en el cuerpo con id `cuerpo`; {} si no guardó nada."""
        de = self.datos_plugins.get(plugin, {})
        datos = de.get("documento", {}) if cuerpo is None else de.get("cuerpos", {}).get(cuerpo, {})
        return json.loads(json.dumps(datos))

    def formato_de_datos_de_plugin(self, plugin):
        """P-519: número de formato con que `plugin` guardó sus datos en este documento (1 si el archivo no trae número)."""
        return self.datos_plugins.get(plugin, {}).get("formato", 1)

    def fijar_datos_de_plugin(self, plugin, datos, cuerpo=None, formato=None):
        """Reemplaza lo que `plugin` tiene guardado en el documento o en el cuerpo `cuerpo`; {} lo borra. Es un paso
        de deshacer. `datos`: un dict que entre en JSON. `formato`: el número de formato de los datos del plugin
        (P-519); sin él se conserva el que tenía."""
        nuevo = _json_de_plugin(datos)
        if cuerpo is not None:      # con documento (un evento) nadie lo validó: texto y de un cuerpo que existe ({} limpia un huérfano)
            if type(cuerpo) is not str:
                raise ErrorDocumento(f"El cuerpo de los datos de un plugin es su id (texto), llegó {type(cuerpo).__name__}.")
            if nuevo and cuerpo not in self.estado_final.cuerpos:
                raise ErrorDocumento(f"No existe el cuerpo «{cuerpo}».")
        antes = self.datos_de_plugin(plugin, cuerpo)
        formato_antes = self.formato_de_datos_de_plugin(plugin)
        formato = formato_antes if formato is None else formato
        if json.dumps(nuevo, sort_keys=True) == json.dumps(antes, sort_keys=True) and formato == formato_antes:
            return                      # `1 == True`: se compara el JSON
        self._guardar_para_deshacer()
        de = dict(self.datos_plugins.get(plugin, {}))
        if cuerpo is None:
            de["documento"] = nuevo
        else:
            de["cuerpos"] = {**de.get("cuerpos", {}), cuerpo: nuevo}
        de["formato"] = formato
        self.datos_plugins = datos_plugins_de({"datos_plugins": {**self.datos_plugins, plugin: de}})   # quita lo vacío
        self.modificado = True
        self._notificar()

    def migrar_datos_de_plugin(self, plugin, transformar, formato):
        """P-519: pasa TODOS los datos de `plugin` (documento y cuerpos) al formato `formato` en un solo paso de
        deshacer. `transformar(datos, cuerpo)` recibe una copia (`cuerpo` es None en los del documento) y devuelve el
        dict nuevo. Si algo falla no se cambia nada. Devuelve False si el plugin no tiene datos guardados."""
        de = self.datos_plugins.get(plugin)
        if not de:
            return False
        copia = json.loads(json.dumps(de))
        nuevo = {}
        if copia.get("documento"):
            nuevo["documento"] = _json_de_plugin(transformar(copia["documento"], None))
        if copia.get("cuerpos"):
            nuevo["cuerpos"] = {cid: _json_de_plugin(transformar(d, cid)) for cid, d in copia["cuerpos"].items()}
        nuevo["formato"] = formato
        self._guardar_para_deshacer()
        self.datos_plugins = datos_plugins_de({"datos_plugins": {**self.datos_plugins, plugin: nuevo}})
        self.modificado = True
        self._notificar()
        return True

    def _nombres_cuerpos(self):
        """{id de cuerpo: nombre} de los cuerpos renombrados en el navegador."""
        return {cid: p["nombre"] for cid, p in self.propiedades.items() if p.get("nombre")}

    def _poner_nombres(self, estado, nombres):
        """Una sola fuente de verdad para el nombre: `Cuerpo.nombre` refleja el renombre (como en Fusion, donde el
        nombre del navegador ES el del cuerpo). El nombre sigue guardado en `propiedades`: la receta no cambia."""
        for cid, nombre in nombres.items():
            c = estado.cuerpos.get(cid)
            if c is not None:
                c.nombre = nombre

    def _renombrar_cuerpos(self, ids_cuerpos, valor):
        if valor:                   # el nombre nuevo va a todos los estados ya calculados, sin recalcular geometría
            nombres = self._nombres_cuerpos()
            for estado in self._estados:
                self._poner_nombres(estado, nombres)
            for m in self._memo.values():      # los estados de la memoria son estos mismos: quedan al día
                m["nombres"] = nombres
            return
        # Se quitó el renombre: el nombre original lo pone la operación que creó el cuerpo (op3.c1 → op3).
        indices = [i for i, o in enumerate(self.operaciones) for cid in ids_cuerpos if cid.split(".c")[0] == o.id]
        self.recalcular(min(indices, default=0))

    def propiedad(self, cid, clave, defecto=None):
        """Propiedad `clave` del cuerpo `cid`; el aspecto, el acabado y el material se heredan del original si
        el cuerpo es una copia sin valor propio (`operaciones.propiedades_cuerpo`)."""
        if clave in HEREDABLES:
            cuerpo = self.estado_final.cuerpos.get(cid)
            if cuerpo is not None:
                return propiedades_cuerpo(self.propiedades, cuerpo).get(clave, defecto)
        return self.propiedades.get(cid, {}).get(clave, defecto)

    def agregar_analisis(self, tipo, params, nombre=None):
        """Guarda un análisis en el navegador (Sección1, Cebra1…). Devuelve su nombre."""
        self._guardar_para_deshacer()
        if nombre is None:
            base = {"seccion": "Sección", "cebra": "Cebra", "mapa_entorno": "Mapa de entorno",
                    "desmoldeo": "Desmoldeo", "curvatura": "Curvatura", "peine": "Peine de curvatura",
                    "isocurva": "Isocurva", "accesibilidad": "Accesibilidad",
                    "radio_minimo": "Radio mínimo", "centro_masa": "Centro de masa", "desviacion": "Desviación"}.get(tipo, tipo)
            n = 1
            while f"{base}{n}" in self.analisis:
                n += 1
            nombre = f"{base}{n}"
        self.analisis[nombre] = {"tipo": tipo, "params": params, "visible": True}
        self.modificado = True
        self._notificar()
        return nombre

    def aplicar_configuracion(self, datos, activa=None):
        """Guarda la tabla de configuraciones y activa una fila: sus parámetros y supresiones se aplican de
        una vez (un solo deshacer y un solo recálculo)."""
        datos = dict(datos)
        activa = activa if activa is not None else datos.get("activa", "")
        fila = next((f for f in datos.get("filas", []) if f["nombre"] == activa), None)
        tabla = TablaParametros.desde_lista(self.parametros.a_lista())
        supresiones = {}
        if fila is not None:
            for col, valor in zip(datos.get("columnas", []), fila["valores"], strict=False):
                if col["tipo"] == "parametro" and col["nombre"] in tabla and str(valor).strip():
                    tabla.modificar(col["nombre"], str(valor).strip())
                elif col["tipo"] == "suprimir":
                    supresiones[col["op"]] = str(valor).strip().lower() in ("sí", "si", "1", "true", "x", "s")
        tabla.valores()                                # valida antes de tocar el documento
        self.completar_referencias()
        operaciones = self._cotas_desde_parametros(tabla)
        receta = self.a_dict()
        receta["configuraciones"] = dict(datos, activa=activa)
        receta["parametros"] = tabla.a_lista()
        receta["operaciones"] = [o.a_dict() for o in operaciones]
        for op in receta["operaciones"]:
            if op["id"] in supresiones:
                op["suprimida"] = supresiones[op["id"]]
        calculo = self._prevuelo_receta(receta)
        self._guardar_para_deshacer()
        self.configuraciones = dict(datos, activa=activa)
        desde = self._primer_afectado(tabla)
        antes, suprimidos = self.parametros.a_lista(), []
        self.operaciones = operaciones
        self.parametros = tabla
        for i, op in enumerate(self.operaciones):
            if op.id in supresiones and op.suprimida != supresiones[op.id]:
                op.suprimida = supresiones[op.id]
                suprimidos.append(op)
                desde = min(desde, i)
        self.modificado = True
        self._terminar_recalculo(desde, calculo)
        for op in suprimidos:
            sdk.emitir("paso_suprimido", self, op)
        self._avisar_parametros(antes)

    def editar_analisis(self, nombre, params):
        """Cambia las opciones de un análisis guardado (clic derecho › Editar): sigue en su lugar y con su nombre."""
        self._guardar_para_deshacer()
        self.analisis[nombre]["params"] = params
        self.modificado = True
        self._notificar()

    def quitar_analisis(self, nombre):
        if nombre in self.analisis:
            self._guardar_para_deshacer()
            del self.analisis[nombre]
            self.modificado = True
            self._notificar()

    def alternar_analisis(self, nombre):
        if nombre in self.analisis:
            self.analisis[nombre]["visible"] = not self.analisis[nombre].get("visible", True)
            self.modificado = True
            self._notificar()

    def renombrar(self, op_id, nombre):
        exigir_nombre(nombre)
        self._guardar_para_deshacer()
        self.operacion(op_id).nombre = nombre
        for estado in self._estados:       # B-1137: componentes y uniones guardan el nombre en el estado: sin recalcular
            for tabla in (estado.componentes, estado.uniones):
                if op_id in tabla:
                    tabla[op_id] = dict(tabla[op_id], nombre=nombre)
        self.modificado = True
        self._notificar()

    def suprimir(self, op_id, suprimida=True):
        self.actualizar_calculo()
        i = self.indice(op_id)
        self.completar_referencias(i)
        calculo = self._prevuelo_cambio({"tipo": "suprimir", "indice": i, "suprimida": suprimida})
        self._guardar_para_deshacer()
        op = self.operaciones[i]
        cambia, op.suprimida = op.suprimida != suprimida, suprimida
        self.modificado = True
        self._terminar_recalculo(i, calculo)
        if cambia:
            sdk.emitir("paso_suprimido", self, op)

    def eliminar(self, op_id):
        self.eliminar_varios([op_id])

    def _nombre_visible(self, op):
        """B-1152: el nombre que ve la persona en el navegador: el del cuerpo que crea el paso (si lo renombró), no el del paso."""
        cuerpos = self.estado_final.cuerpos
        creados = [c.nombre for cid, c in cuerpos.items() if cid.split(".c")[0] == op.id and c.nombre]
        # «Cuerpo3» es el automático (nadie lo renombró): ahí se nombra el paso, que es lo que se eligió en el timeline
        return creados[0] if len(creados) == 1 and not re.fullmatch(r"Cuerpo\d+", creados[0]) else op.nombre

    def eliminar_varios(self, ids):
        """Fusion: elegir varios pasos del timeline y Delete. Borra toda la selección en UN paso de deshacer; un paso
        que usa otro también elegido no cuenta como dependiente. Si queda uno fuera de la selección, rechaza y lo nombra."""
        ids = list(dict.fromkeys(ids))
        if not ids:
            raise ErrorDocumento("Indicá al menos un paso para eliminar.")
        self.actualizar_calculo()
        idx = sorted(self.indice(x) for x in ids)
        elegidos = set(ids)
        deps = [d for x in ids for d in self.dependientes(x) if d.id not in elegidos]
        if deps:
            raise ErrorDocumento("No se puede eliminar: la usan "
                                 + ", ".join(dict.fromkeys(self._nombre_visible(d) for d in deps)) + ".")
        quedan = [o for o in self.operaciones if o.id not in elegidos]
        tabla, contador = self._tabla_cotas(quedan)
        desde = min(idx[0], self._primer_afectado(tabla))
        self.completar_referencias(desde)
        calculo = self._prevuelo_cambio({"tipo": "eliminar", "indice": idx[0], "ids": ids})
        self._guardar_para_deshacer()
        quitados = [self.operaciones[i] for i in idx]
        self.operaciones[:] = quedan
        self._duraciones[:] = [d for j, d in enumerate(self._duraciones) if j not in idx]   # alineadas con los pasos que quedan
        for g in self.grupos:
            g["pasos"] = [j for j in g["pasos"] if j not in elegidos]
        self.grupos = [g for g in self.grupos if g["pasos"]]
        antes = self.parametros.a_lista()
        self.parametros, self._contador_cotas = tabla, contador
        self.marcador -= sum(1 for i in idx if i < self.marcador)
        self.modificado = True
        self._terminar_recalculo(desde, calculo)
        for op in quitados:
            sdk.emitir("paso_borrado", self, op)
        self._avisar_parametros(antes)

    # ------------------------------------------------------------ carpetas del timeline (SC9)
    def grupo(self, grupo_id):
        """La carpeta `grupo_id` (Fusion: Timeline Group); ErrorDocumento si no existe."""
        g = next((x for x in self.grupos if x["id"] == grupo_id), None)
        if g is None:
            raise ErrorDocumento(f"No existe el grupo '{grupo_id}'.")
        return g

    def grupo_de(self, op_id):
        """La carpeta que contiene a un paso; None si está suelto."""
        return next((g for g in self.grupos if op_id in g["pasos"]), None)

    def agrupar(self, ids, nombre=None):
        """Fusion: elegir varias operaciones y Create Group. Los pasos pasan a una carpeta nueva, nombrada y en el
        orden del timeline; si uno estaba en otra carpeta, pasa a esta. No toca el recálculo ni el orden (la carpeta
        no es un paso)."""
        ids = list(dict.fromkeys(ids))
        falta = [i for i in ids if i not in {o.id for o in self.operaciones}]
        if falta:
            raise ErrorDocumento(f"No existe la operación '{falta[0]}'.")
        if len(ids) < 2:
            raise ErrorDocumento("Agrupar necesita al menos dos pasos del timeline.")
        ids.sort(key=self.indice)
        self._guardar_para_deshacer()
        for g in self.grupos:
            g["pasos"] = [j for j in g["pasos"] if j not in set(ids)]
        n = 1
        while any(g["id"] == f"g{n}" for g in self.grupos):
            n += 1
        viejos = [g for g in self.grupos if g["pasos"]]
        base = f"Grupo {len(viejos) + 1}"
        self.grupos = viejos + [{"id": f"g{n}", "nombre": str(nombre or base).strip() or base,
                                 "pasos": ids, "plegado": False}]
        self.modificado = True
        self._notificar()
        return self.grupo(f"g{n}")

    def renombrar_grupo(self, grupo_id, nombre):
        """Fusion: Rename sobre un grupo del timeline."""
        g = self.grupo(grupo_id)
        nombre = str(nombre).strip()
        if not nombre:
            raise ErrorDocumento("El nombre del grupo está vacío.")
        self._guardar_para_deshacer()
        g["nombre"] = nombre
        self.modificado = True
        self._notificar()

    def plegar_grupo(self, grupo_id, plegado=None):
        """El botón +/− de la carpeta (Fusion: expand / collapse). None la alterna. Es solo cómo se muestra: no gasta
        un paso de deshacer (una instantánea con un STEP importado pesa cientos de MB y desalojaría cambios reales)."""
        g = self.grupo(grupo_id)
        g["plegado"] = not g["plegado"] if plegado is None else bool(plegado)
        self.modificado = True
        self._notificar()

    def desagrupar(self, grupo_id):
        """Fusion: Edit Group › Expand: borra la carpeta y deja sus pasos sueltos, en el mismo orden."""
        g = self.grupo(grupo_id)
        self._guardar_para_deshacer()
        self.grupos = [x for x in self.grupos if x is not g]
        self.modificado = True
        self._notificar()

    def puede_mover(self, op_id, nuevo_indice):
        """Como TimelineObject.canReorder: un paso no puede quedar antes de lo que usa ni después de quien lo usa."""
        i = self.indice(op_id)
        nuevo_indice = max(0, min(nuevo_indice, len(self.operaciones) - 1))
        op = self.operaciones[i]
        resto = self.operaciones[:i] + self.operaciones[i + 1:]
        antes = {o.id for o in resto[:nuevo_indice]}
        if not op.dependencias() <= antes:
            return False, "Quedaría antes de una operación que necesita."
        if any(op.id in o.dependencias() for o in resto[:nuevo_indice]):
            return False, "Quedaría después de una operación que depende de ella."
        return True, ""

    def mover(self, op_id, nuevo_indice):
        ok, motivo = self.puede_mover(op_id, nuevo_indice)
        if not ok:
            raise ErrorDocumento(motivo)
        self.actualizar_calculo()
        i = self.indice(op_id)
        nuevo_indice = max(0, min(nuevo_indice, len(self.operaciones) - 1))
        self.completar_referencias(min(i, nuevo_indice))
        receta = self.a_dict()
        paso = receta["operaciones"].pop(i)
        receta["operaciones"].insert(nuevo_indice, paso)
        calculo = self._prevuelo_receta(receta)
        self._guardar_para_deshacer()
        en_fin = self.marcador == len(self.operaciones)
        op = self.operaciones.pop(i)
        self.operaciones.insert(nuevo_indice, op)
        if en_fin:
            self.marcador = len(self.operaciones)
        self.modificado = True
        self._terminar_recalculo(min(i, nuevo_indice), calculo)

    def mover_marcador(self, posicion):
        posicion = max(0, min(posicion, len(self.operaciones)))
        if posicion == self.marcador:
            return
        if posicion > self.marcador:        # retroceder no calcula nada: no hace falta rehacer lo de otra versión
            self.actualizar_calculo()
        self.completar_referencias(min(self.marcador, posicion))
        receta = dict(self.a_dict(), marcador=posicion)
        calculo = self._prevuelo_receta(receta)
        anterior = self.marcador
        self.marcador = posicion
        self._terminar_recalculo(min(anterior, posicion), calculo)

    # ------------------------------------------------------------ parámetros
    def _tabla_cotas(self, operaciones, conocidos=None, parametros=None):
        """Prepara los parámetros de modelo (Fusion: d1, d2…) antes de editar el historial.

        La expresión vive en la cota o en el paso; la tabla comparte su evaluador y detección de ciclos con los
        parámetros de usuario. Solo al validar todo se nombran las cotas nuevas de las operaciones entrantes. Un paso
        de una receta vieja recibe acá sus nombres, sin cambiar nada más.
        """
        if conocidos is None:
            conocidos = {c.nombre for o in self.operaciones if isinstance(o, OpBoceto)
                         for c in o.boceto.cotas.values() if c.nombre}
        fuente = self.parametros if parametros is None else parametros
        datos = [p.a_dict() for p in fuente if p.nombre not in conocidos and p.op is None]
        modelo = {(p.op, p.clave): p for p in fuente if p.op is not None}
        ocupados = {p["nombre"] for p in datos}
        cotas = [(o, c) for o in operaciones if isinstance(o, OpBoceto) for c in o.boceto.cotas.values()]
        reservados = ocupados | conocidos | {c.nombre for _, c in cotas if c.nombre} | {p.nombre for p in modelo.values()}
        contador = self._contador_cotas
        asignaciones = []
        nombres = {}                 # (op, id de cota) → nombre, para las cotas ligadas (chaflán de distancias iguales)
        for op, cota in cotas:
            nombre = cota.nombre
            if not nombre:
                contador += 1
                while f"d{contador}" in reservados:
                    contador += 1
                nombre = f"d{contador}"
                reservados.add(nombre)
            validar_nombre(nombre)
            if nombre.startswith("d") and nombre[1:].isascii() and nombre[1:].isdigit():
                contador = max(contador, int(nombre[1:]))
            if nombre in ocupados:
                raise ErrorExpresion(f"Ya existe el parámetro '{nombre}': dos cotas no pueden compartir nombre.")
            ocupados.add(nombre)
            previo = fuente.obtener(nombre).a_dict() if nombre in fuente else {}
            nombres[(id(op), cota.id)] = nombre
            ligada = None if cota.referencia else nombres.get((id(op), cota.datos.get("igual_a")))
            expresion = repr(op.boceto.medir(cota)) if cota.referencia else ligada or cota.expresion
            datos.append({"nombre": nombre, "expresion": expresion,
                          "tipo": ANGULO if cota.tipo == "angulo" else LONGITUD, "comentario": previo.get("comentario", ""),
                          **({"favorito": True} if previo.get("favorito") else {})})
            asignaciones.append((cota, nombre, ligada))
        pedidos = []                 # «alto=15 mm» en un campo: (paso, clave, expresión sin el nombre)
        for op in operaciones:
            for clave in op.claves_modelo():
                previo = modelo.get((op.id, clave))
                pedido, expresion = separar_nombre(op.p[clave])
                if pedido:
                    validar_nombre(pedido)
                    if pedido in ocupados or (pedido in reservados and (previo is None or previo.nombre != pedido)):
                        raise ErrorExpresion(f"Ya existe el parámetro '{pedido}'.")
                    pedidos.append((op, clave, expresion))
                nombre = pedido or (previo.nombre if previo else None)
                if nombre is None and not Documento.parametros_de_pasos:
                    continue             # H-68: preferencia apagada; los que ya existían o se nombran a mano siguen
                if nombre is None:
                    contador += 1
                    while f"d{contador}" in reservados:
                        contador += 1
                    nombre = f"d{contador}"
                reservados.add(nombre)
                ocupados.add(nombre)
                datos.append({"nombre": nombre, "expresion": str(expresion), "tipo": tipo_de_clave(clave, expresion),
                              "comentario": previo.comentario if previo else "", "op": op.id, "clave": clave,
                              **({"favorito": True} if pedido or (previo and previo.favorito) else {})})
        quitados = (conocidos | {p.nombre for p in modelo.values()}) - ocupados
        for nombre in sorted(quitados):
            usuarios = {p["nombre"] for p in datos if nombre in nombres_usados(p["expresion"])}
            usuarios.update(o.nombre for o in operaciones if any(nombre in nombres_usados(e) for e in o.expresiones()))
            if usuarios:
                raise ErrorExpresion(f"No se puede borrar '{nombre}': lo usan {', '.join(sorted(usuarios))}.")
        tabla = TablaParametros.desde_lista(datos)
        for cota, nombre, ligada in asignaciones:
            cota.nombre = nombre
            if "igual_a" in cota.datos:          # se liga una sola vez, al nombrarse: después es una expresión más
                del cota.datos["igual_a"]
                if ligada:
                    cota.expresion = ligada
        for op, clave, expresion in pedidos:
            op.p[clave] = expresion
        self._medir_referencias(tabla, cotas)
        return tabla, contador

    def cierra_circulo(self, boceto, op_id=None):
        """B-2033: True si con `boceto` en el paso `op_id` (None: un boceto nuevo) `agregar` o `reemplazar` van a
        rechazar una referencia circular. No cambia el documento."""
        bocetos = [boceto, *(o.boceto for o in self.operaciones if isinstance(o, OpBoceto))]
        if not (any(c.referencia for b in bocetos for c in b.cotas.values())       # sin esto, cada edición pagaba la tabla
                and any(nombres_usados(c.expresion) for c in boceto.cotas.values() if not c.referencia)):
            return False
        op = OpBoceto(op_id or "nuevo", "Boceto", boceto=boceto.copia())
        try:
            self._tabla_cotas([o for o in self.operaciones if o.id != op.id] + [op])
        except ReferenciaCircular:
            return True
        except (ErrorExpresion, ErrorBoceto):
            pass                # otro problema: lo dice Terminar
        return False

    @staticmethod
    def _medir_referencias(tabla, cotas):
        """Resuelve los dN de referencia en orden de dependencia geométrica, sin alterar las recetas.

        Una medida depende de las cotas driving de sus grupos del solver. Esto permite citarla en
        otros grupos/bocetos y detecta el ciclo si intenta gobernar la misma geometría que mide.
        """
        referencias = {c.nombre: (o.boceto, c) for o, c in cotas if c.referencia}
        if not referencias:
            return
        from ..restricciones.solver import _grupos, cotas_que_gobiernan, resolver

        grupos = {id(b): _grupos(b) for b, _ in referencias.values()}
        resueltos, en_curso = {}, set()

        def cita_referencia(expresion):
            return any(n in referencias or n in tabla and cita_referencia(tabla.obtener(n).expresion)
                       for n in nombres_usados(expresion))

        def valor(nombre):
            if nombre in resueltos:
                return resueltos[nombre]
            if nombre in en_curso:
                raise ReferenciaCircular(f"Referencia circular en el parámetro '{nombre}' (cota de referencia).")
            en_curso.add(nombre)
            if nombre in referencias:
                b, c = referencias[nombre]
                necesarias = cotas_que_gobiernan(b, c, lambda k: cita_referencia(k.expresion), grupos[id(b)])
                valores = {i: valor(k.nombre) for i, k in necesarias.items()}
                copia = b.copia()
                copia.cotas = {i: copia.cotas[i] for i in necesarias}
                resolver(copia, valores)
                resultado = copia.medir(c)
            else:
                p = tabla.obtener(nombre)
                deps = {n: valor(n) for n in nombres_usados(p.expresion) if n in tabla}
                resultado = evaluar(p.expresion, p.tipo, deps)
            en_curso.remove(nombre)
            resueltos[nombre] = resultado
            return resultado

        for nombre in referencias:
            valor(nombre)
        for nombre in referencias:
            tabla.obtener(nombre).expresion = repr(resueltos[nombre])
        tabla.valores()

    def _cotas_desde_parametros(self, tabla):
        """Copias de los bocetos cuyas cotas se editaron desde la tabla, sin tocar la receta anterior."""
        operaciones = list(self.operaciones)
        for i, op in enumerate(operaciones):
            if not isinstance(op, OpBoceto):
                continue
            cambios = {}
            for cota in op.boceto.cotas.values():
                if cota.nombre not in tabla:
                    raise ErrorExpresion(f"No se puede borrar '{cota.nombre}': lo usa su cota de boceto. "
                                         "Borrá la cota con delete_sketch_entities.")
                expresion = tabla.obtener(cota.nombre).expresion
                if cota.referencia:
                    if expresion != self.parametros.obtener(cota.nombre).expresion:
                        raise ErrorBoceto("La cota de referencia no se puede editar.")
                    continue
                if expresion != cota.expresion:
                    cambios[cota.id] = expresion
            if cambios:
                nueva = op.copia()
                for cid, expresion in cambios.items():
                    nueva.boceto.cotas[cid].expresion = expresion
                operaciones[i] = nueva
        indice = {o.id: i for i, o in enumerate(operaciones)}
        for p in tabla:
            i = indice.get(p.op)
            if i is not None and str(operaciones[i].p.get(p.clave)) != p.expresion:
                self.exigir_editable(p.op)
                operaciones[i] = operaciones[i].copia()
                operaciones[i].p[p.clave] = p.expresion
        return operaciones

    def parametros_usados(self):
        """{nombre de parámetro: [pasos que lo usan]}: las expresiones del timeline y lo que cada paso leyó al calcularse
        (P-636: los radios de cada conjunto de un empalme, por ejemplo, no salen en `expresiones()`)."""
        usos, tabla = {}, {p.nombre for p in self.parametros}
        for i, op in enumerate(self.operaciones):
            nombres = {n for expr in op.expresiones() for n in nombres_usados(expr)}
            if i < len(self._usados):
                nombres |= self._usados[i] & tabla
            for nombre in nombres:
                usos.setdefault(nombre, set()).add(op.nombre)
        return usos

    def renombrar_parametro(self, viejo, nuevo):
        """Cambia el nombre de un parámetro y lo actualiza donde se lo cita: otros parámetros, pasos, cotas, textos y
        configuraciones (B-140, `Parameters in Fusion` § Edit parameters). Un solo deshacer; el modelo no cambia."""
        tabla = TablaParametros.desde_lista(self.parametros.a_lista())
        tabla.renombrar(viejo, nuevo)
        operaciones, desde = list(self.operaciones), len(self.operaciones)
        for i, op in enumerate(operaciones):
            nueva = op.copia()
            if nueva.renombrar_parametro(viejo, nuevo, i < len(self._usados) and viejo in self._usados[i]):
                operaciones[i], desde = nueva, min(desde, i)
        conocidos = {c.nombre for o in (*self.operaciones, *operaciones) if isinstance(o, OpBoceto) for c in o.boceto.cotas.values()}
        tabla, contador = self._tabla_cotas(operaciones, conocidos, tabla)
        antes = self.parametros.a_lista()
        self._guardar_para_deshacer()
        if self.configuraciones:        # tabla nueva, sin tocar la de la foto para volver atrás (B-1989)
            self.configuraciones = {**self.configuraciones, "columnas": [
                {**c, "nombre": nuevo} if c["tipo"] == "parametro" and c["nombre"] == viejo else c
                for c in self.configuraciones.get("columnas", [])]}
        self.operaciones, self.parametros, self._contador_cotas = operaciones, tabla, contador
        self.modificado = True
        self.recalcular(desde)
        self._avisar_parametros(antes)

    def _exigir_cotas_pedidas(self, operaciones, tabla):
        """B-2087: la tabla no deja una cota que diría «0», tampoco por un parámetro que ella cita (0, negativa o enorme
        se aceptan y el recálculo avisa). Solo se miran las que cambian de valor: una ya guardada así no frena al resto."""
        antes, nuevos = self.parametros.valores(), tabla.valores()      # una vez: por cota costaba el cuadrado
        for op in operaciones:
            if not isinstance(op, OpBoceto):
                continue
            for c in op.boceto.cotas.values():
                if not c.referencia and c.nombre in antes and nuevos.get(c.nombre) != antes[c.nombre]:
                    try:
                        exigir_no_diminuta(c.tipo, tabla.evaluar(c.nombre))
                    except ErrorBoceto as e:
                        raise ErrorExpresion(str(e)) from e

    def aplicar_parametros(self, tabla):
        """Aplica la tabla (UserParameters de Fusion). En documentos grandes con OpenCascade calcula en un hijo
        y recibe su resultado completo: una caída nativa allí no cierra la aplicación ni se repite en el padre.
        """
        tabla.valores()  # valida antes de tocar el documento
        self.actualizar_calculo()
        perdido = next((p for p in self.parametros if p.op is not None and p.nombre not in tabla), None)
        operaciones = self._cotas_desde_parametros(tabla)
        tabla, _ = self._tabla_cotas(operaciones, parametros=tabla)
        self._exigir_cotas_pedidas(operaciones, tabla)
        faltan = {n: pasos for n, pasos in self.parametros_usados().items() if n in self.parametros and n not in tabla}
        if faltan:
            detalle = "; ".join(f"«{n}» (lo usa {', '.join(sorted(p))})" for n, p in sorted(faltan.items()))
            raise ErrorDocumento(f"No se puede quitar ni renombrar un parámetro en uso: {detalle}.")
        if perdido:
            raise ErrorExpresion(f"No se puede borrar '{perdido.nombre}': es un valor del paso «{self.operacion(perdido.op).nombre}». "
                                 "Para sacarlo, borrá el paso.")
        desde = self._primer_afectado(tabla)
        desde = min([desde] + [i for i, op in enumerate(operaciones) if op is not self.operaciones[i]])   # editado desde la tabla
        self.completar_referencias(desde, *(o for o in operaciones if o not in self.operaciones))
        calculo = self._prevuelo_parametros(tabla)
        antes = self.parametros.a_lista()
        self._guardar_para_deshacer()
        self.operaciones = operaciones
        self.parametros = tabla
        self.modificado = True
        self._terminar_recalculo(desde, calculo)
        self._avisar_parametros(antes)

    def _prevuelo_corresponde(self, reactivados=0, aparte=False, desde=0, quitados=()):
        """True si un cambio del historial tiene que ensayarse antes en un proceso aparte (B-48). `aparte`: siempre.
        También si es un documento chico pero lo que hay que recalcular desde `desde` tarda (B-331): en el hilo de la
        ventana congelaba 4-11 s; en el proceso aparte la ventana sigue repintando. `quitados`: índices de pasos que el
        cambio borra o suprime: su duración no se vuelve a pagar (borrar la última extrusión de 145 s no recalcula nada);
        tampoco cuentan los pasos ya suprimidos, salvo el que se está reactivando (`desde`)."""
        from ..nucleo import aislado

        # B-914: en uno grande, `_cache` solo viene de la caché local (`proyecto.abrir`), que ya pasó el ensayo aparte
        return (not aislado.EN_HIJO and not self._cache
                and (aparte or self._tarda_por_si(self.operaciones[desde:self.marcador])
                     or sum(not op.suprimida for op in self.operaciones[:self.marcador]) + reactivados
                     >= aislado.UMBRAL_PREVUELO_PARAMETROS
                     or sum(d for j, d in enumerate(self._duraciones[:len(self.operaciones)])
                            if j >= desde and j not in quitados and (j == desde or not self.operaciones[j].suprimida))
                     >= aislado.UMBRAL_COSTO_AISLAR_S))

    def _tarda_por_si(self, pasos):
        """P-396: hay ventana y algún paso tarda por algo propio (`CALCULO_APARTE`, un motor externo): al proceso aparte."""
        return self.al_esperar is not None and any(op.CALCULO_APARTE for op in pasos)

    def _solo_primitivas(self, desde):
        """FL-5: lo que `recalcular` calcularía desde `desde` son solo pasos baratos (`_barata`), o nada (deshacer lo
        último): va en la ventana aunque el documento sea grande. Sin booleanas no hay caída nativa que aislar, y el
        ensayo aparte llevaba cada caja de 2 ms a 50-200 ms con 100-300 pasos (300 cajas: 58 s).
        shortcut: el trabajador se pone al día en el próximo paso que se le manda (la primera unión tras 140 cajas, 1,5 s);
        se arregla con el prevuelo incremental que FL-5 deja pendiente."""
        desde = max(0, min(desde, len(self._estados), len(self.resultados), len(self._usados), len(self._duraciones)))
        return all(_barata({"tipo": op.TIPO, "params": op.p, "suprimida": op.suprimida})
                   for op in self.operaciones[desde:self.marcador])

    def _receta_barata(self, datos):
        """FL-5: la receta propuesta es la actual hasta un paso y después solo primitivas como cuerpo nuevo (deshacer o
        rehacer una caja), sin tocar parámetros que lean los pasos que quedan: no hace falta ensayarla aparte."""
        actual, ops = self.a_dict(), datos["operaciones"]
        k = 0
        while k < min(len(ops), self.marcador) and ops[k] == actual["operaciones"][k]:
            k += 1
        antes = {p["nombre"]: p for p in actual["parametros"]}
        despues = {p.get("nombre"): p for p in datos.get("parametros") or [] if isinstance(p, dict)}
        cambiados = {n for n in antes.keys() | despues.keys() if antes.get(n) != despues.get(n)}
        fijos = (actual.keys() | datos.keys()) - {"operaciones", "marcador", "contador", "parametros", "contador_cotas"}
        return (all(_barata(d) for d in ops[k:datos.get("marcador", len(ops))])
                and not cambiados & set().union(*self._usados[:k])
                and all(datos.get(c) == actual.get(c) for c in fijos))

    def _nuevo_aparte(self, op):
        """`nuevos_aparte` True: todo paso nuevo va aparte; "costosos" (execute_code, que ya tiene la ventana tomada y
        repite pasos en un bucle): solo los de `TIPOS_COSTOSOS`, cuyo cálculo en la ventana la congelaba (B-1066)."""
        return self.nuevos_aparte is True or (bool(self.nuevos_aparte) and op.TIPO in TIPOS_COSTOSOS)

    def _pasos_con_efectos_propios(self, pasos):
        """Hay un boceto con proyecciones o textos paramétricos: al calcular deja en el propio paso (`rehechas`, `perdidas`,
        `_textos_parametricos`) lo que el proceso aparte no trae de vuelta (la silueta rehecha perdía sus ids). Con 60 pasos o
        más el hueco ya existía; el criterio de costo no lo agranda."""
        return any(getattr(getattr(op, "boceto", None), "proyecciones", None) or getattr(op, "_textos_parametricos", None)
                   for op in pasos)

    def _prevuelo_parametros(self, tabla):
        """Calcula sin modificar el documento ni deshacer; omite documentos chicos y el propio hijo."""
        if not self._prevuelo_corresponde():
            return
        return self._solicitar_calculo("prevuelo_parametros", {"receta": self.a_dict(), "parametros": tabla.a_lista()})

    def _prevuelo_receta(self, datos, aparte=False):
        """Calcula una receta propuesta antes de mover el historial o consumir una entrada de deshacer. `aparte`: aunque el
        documento sea chico (B-1066, `apply_recipe` en vivo); una receta de solo primitivas baratas igual se queda aquí."""
        operaciones = datos.get("operaciones", [])
        if not isinstance(operaciones, list) or not all(isinstance(o, dict) for o in operaciones):
            return None                 # la validación habitual informa el dato mal formado
        marcador = datos.get("marcador", len(operaciones))
        if not isinstance(marcador, int):
            return None
        activos = sum(not o.get("suprimida", False) for o in operaciones[:max(0, marcador)])
        anteriores = sum(not o.suprimida for o in self.operaciones[:self.marcador])
        if self._prevuelo_corresponde(max(0, activos - anteriores), aparte) and not self._receta_barata(datos):
            return self._solicitar_calculo("recalcular_documento", {"receta": datos})

    def _prevuelo_cambio(self, cambio, previa=False, aparte=False):
        """Calcula el cambio y, si se pide, su previa en un hijo. Si cae, el documento no se toca."""
        i = cambio["indice"]
        suprimida = (cambio["operacion"].get("suprimida", False) if cambio["tipo"] in ("reemplazar", "agregar")
                     else cambio.get("suprimida", True))
        # Se protege también el documento que alcanza el umbral al agregar o reactivar un paso.
        reactivada = (not suprimida if cambio["tipo"] == "agregar" else
                      i < self.marcador and self.operaciones[i].suprimida and not suprimida)
        quitados = ({self.indice(x) for x in cambio.get("ids") or [self.operaciones[i].id]} if cambio["tipo"] == "eliminar"
                    else {i} if cambio["tipo"] == "suprimir" and suprimida else ())
        if not self._prevuelo_corresponde(int(reactivada), aparte, i, quitados):
            return
        datos = {"receta": self.a_dict(), "cambio": cambio}
        firma = hashlib.sha256(json.dumps(datos, sort_keys=True).encode("utf-8")).digest()
        clase = TIPOS_OPERACION.get(cambio.get("operacion", {}).get("tipo"))
        memorizable = clase is not None and clase.MEMORIZABLE and all(op.MEMORIZABLE for op in self.operaciones)
        # Una previa no revisó autointersecciones: Aceptar necesita ejecutar ese paso con el indicador prendido.
        if (memorizable and (previa or not clase.REVISA_AUTOINTERSECCIONES)
                and self._ultimo_prevuelo is not None and firma == self._ultimo_prevuelo[0]):
            return self._ultimo_prevuelo[1]
        calculo = self._solicitar_calculo("prevuelo_cambio", dict(datos, previa=previa))
        self._ultimo_prevuelo = (firma, calculo) if memorizable and previa else None
        return calculo

    def _solicitar_calculo(self, tarea, datos):
        hecho = next((c for t, d, c in self._precalculo or () if (t, d) == (tarea, datos)), None)
        if hecho is not None:
            return hecho
        if self.diferir_calculo and (not self._precalculo or self._transacciones):
            raise CalculoDiferido(tarea, datos)
        return self.calcular_aparte(tarea, datos, self.al_esperar)

    def calcular_aparte(self, tarea, datos, esperar=None):
        """Calcula en el proceso aparte; la ventana lo llama desde otro hilo con lo que trajo `CalculoDiferido` (FL-3b)."""
        from ..nucleo import aislado
        from .calculo_aislado import _leer_calculo

        if self._esperando_hijo:        # un timer de la ventana, mientras esperamos al hijo, no lanza un segundo cálculo
            raise ErrorDocumento("Ya hay un cálculo en un proceso aparte: esperá a que termine.")
        self._esperando_hijo = True
        try:
            salida = aislado.correr_json(tarea, datos, aislado.TOPE_PREVUELO_PARAMETROS, esperar)
            try:
                return _leer_calculo(salida)
            except ValueError:      # B-503: lo que el padre guardó del trabajador quedó desparejo: que mande todo de nuevo
                aislado.marca_recibida = None
                if tarea == "prevuelo_cambio":
                    datos = dict(datos, perfiles_diferidos=False)   # FL-31: reintento por el camino BREP
                return _leer_calculo(aislado.correr_json(tarea, datos, aislado.TOPE_PREVUELO_PARAMETROS, esperar))
        except (aislado.TareaAislada, ValueError, ErrorGeometria, OSError) as e:
            if isinstance(e, aislado.LecturaColgada):     # B-1863: el aviso solo, en un renglón
                raise ErrorDocumento("El lector no terminó de leerlo y se cortó.") from e
            if isinstance(e, (PermissionError, aislado.ArchivoTrabado)) or isinstance(e.__cause__, PermissionError):
                raise ErrorDocumento("No se pudo calcular: un archivo temporal estaba ocupado. Probá de nuevo.") from e
            if isinstance(e, OSError) or isinstance(e.__cause__, OSError):     # B-562 (regla 14): sin la ruta
                raise ErrorDocumento("No se pudo calcular en el proceso aparte. Probá de nuevo.") from e
            raise ErrorDocumento(f"El cálculo aislado falló: {e}. No se aplicó el resultado y OmniCAD sigue andando.") from e
        finally:
            self._esperando_hijo = False

    def _terminar_recalculo(self, desde, calculo, revisar_autointersecciones=True):
        """`revisar_autointersecciones` False: el recálculo de una vista previa (en un proceso aparte), que no analiza."""
        if calculo is None:
            self._sin_revisar = not revisar_autointersecciones
            try:
                self.recalcular(desde)
            finally:
                self._sin_revisar = False
        else:
            self._aplicar_calculo(calculo)

    def _aplicar_calculo(self, calculo):
        """Adopta el resultado ya calculado; no ejecuta operaciones del kernel en este proceso."""
        receta = calculo["receta"]
        self.parametros = TablaParametros.desde_lista(receta["parametros"])
        self._contador_cotas = receta.get("contador_cotas", 0)
        self._contador = receta["contador"]
        self.marcador = receta["marcador"]
        # en un envío parcial, lo que no cambió ya llega como el mismo objeto; «conservadas»: la ventana lo hizo en otro hilo
        if not (calculo["parcial"] or calculo.get("conservadas")):
            self._conservar_formas(self._estados, calculo["estados"], self._huellas_formas)
        else:
            self._huellas_formas.clear()        # no retener formas que este envío dejó fuera de los pasos
        self._estados = calculo["estados"]
        self.resultados = [ResultadoPaso(estado, mensaje) for estado, mensaje in calculo["resultados"]]
        self._usados, self._valores, self._duraciones = calculo["usados"], calculo["valores"], calculo["duraciones"]
        for op, usados, efectos in zip(self.operaciones, calculo["dependencias"], calculo["efectos_boceto"], strict=True):
            op._usados = set(usados)
            if isinstance(op, OpBoceto):
                op.rehechas, op.perdidas, op._textos_parametricos = efectos
        self._memo.clear()
        self._previa = self._ultimo_prevuelo = None
        self.calculado_con, self.piezas_distintas = None, 0      # B-2470: lo calculó el hijo, con este código
        self._notificar()
        self._avisar_recalculo()

    @staticmethod
    def _conservar_formas(viejos, nuevos, huellas=None):
        """P-43: un cuerpo que vuelve del cálculo aislado idéntico al que ya estaba en ese paso conserva la forma
        anterior; así el visor (que cachea por forma) no vuelve a mallar los cuerpos que no cambiaron. Solo se
        comparte tras cotejar todo el contenido BREP, nunca por caja, volumen ni id del cuerpo. FL-3c: `huellas`
        (id(forma) → (forma, huella)) es la del documento, que sobrevive entre ediciones: las formas viejas ya
        conservadas no se serializan otra vez (300 ms por edición en el llavero)."""
        from ..nucleo import consultas, intercambio
        if huellas is None:
            huellas = {}     # id(forma) → (forma, huella): la forma viva evita que se reutilice su id

        def huella(forma):
            guardada = huellas.get(id(forma))
            if guardada is None:
                guardada = huellas[id(forma)] = (forma, intercambio.huella_visual(forma))
            return guardada[1]

        for viejo, nuevo in zip(viejos, nuevos, strict=False):
            for cid, c in nuevo.cuerpos.items():
                original = viejo.cuerpos.get(cid)
                if (original is not None and c.forma is not original.forma
                        and consultas.es_forma(c.forma) and consultas.es_forma(original.forma)
                        and huella(c.forma) == huella(original.forma)):
                    c.forma = original.forma
        vivas = {id(c.forma) for e in nuevos for c in e.cuerpos.values()}
        for k in [k for k in huellas if k not in vivas]:     # las formas que ya no están en ningún paso, afuera
            del huellas[k]

    def _primer_afectado(self, tabla):
        """Índice del primer paso que leyó un parámetro cuyo valor cambia con `tabla` (Fusion también
        recalcula solo lo que depende del cambio). Si ningún paso lo leyó, len(operaciones): nada que rehacer."""
        if self._valores is None:
            return 0
        try:
            nuevos = tabla.valores()
        except ErrorExpresion:
            nuevos = {}
        viejos = self._valores
        cambiados = {n for n in viejos.keys() | nuevos.keys() if viejos.get(n) != nuevos.get(n)}
        for i, usados in enumerate(self._usados):
            if usados & cambiados:
                return i
        return len(self._usados)

    # ------------------------------------------------------------ cálculo
    def previsualizar(self, op, indice=None, en_vivo=False, aproximada=False):
        """Ver `_previsualizar`. B-2366: lo recién elegido anota su historia como al Aceptar (`_sellar_historia`), o la
        previa de una cara de un cuerpo girado avisaba «puede haber tomado otra». `op` queda como llegó."""
        original = op.p
        if not isinstance(op, OpBoceto):    # sellar cambia solo `op.p`, por una copia
            self._sellar_historia(op, self.marcador if indice is None else indice)
        try:
            return self._previsualizar(op, indice, en_vivo, aproximada)
        finally:
            op.p = original

    def _previsualizar(self, op, indice, en_vivo, aproximada):
        """Ejecuta `op` sobre una COPIA del estado en `indice` (por defecto, el marcador) sin tocar el
        documento: es la vista previa de los diálogos de comando. Devuelve (estado, avisos); los errores
        de la operación se propagan para que el diálogo los muestre. `en_vivo`: una previa que se repite (arrastrar
        una asa) corre en este proceso aunque el documento pase el umbral del proceso aparte (P-42); aceptar se ensaya aislado."""
        # Solo un consumidor visual puede pedir una aproximación. No pasa por el
        # prevuelo de cambios ni por la memoria que se reutiliza al aceptar.
        aproximada = aproximada and getattr(op, "PREVIA_APROXIMADA", False)
        if aproximada:
            self._previa = None
        indice = self.marcador if indice is None else indice
        entrada = self.estado_en(indice)
        tabla = self.parametros
        self._fijar_ocultos(op)
        if isinstance(op, OpBoceto):
            operaciones = [op if o.id == op.id else o for o in self.operaciones]
            if not any(o.id == op.id for o in self.operaciones):
                operaciones.insert(indice, op)
            tabla, _ = self._tabla_cotas(operaciones)
        posicion = next((i for i, o in enumerate(self.operaciones) if o.id == op.id), None)
        if posicion is not None:
            self.completar_referencias(posicion, op)
        cambio = {"tipo": "agregar" if posicion is None else "reemplazar",
                  "indice": indice if posicion is None else posicion, "operacion": op.a_dict()}
        if posicion is not None and posicion != indice:
            cambio["indice_previa"] = indice
        calculo = None if en_vivo or aproximada or op.TIPO == "lienzo" else self._prevuelo_cambio(cambio, previa=True)
        if calculo is not None:
            previa = calculo["previa"]
            if previa is None:
                raise ErrorDocumento("El cálculo aislado no entregó la vista previa.")
            from ..nucleo import consultas, intercambio
            # La revisión de una forma intacta es la del padre: el transporte BREP no obliga
            # a remallarla ni pierde sus referencias de selección (P-43). Solo se comparte tras
            # cotejar todo el contenido, nunca por caja/volumen ni por el id del cuerpo.
            for cid, c in previa["estado"].cuerpos.items():
                original = entrada.cuerpos.get(cid)
                if (original is not None and c.forma is not original.forma
                        and consultas.es_forma(c.forma) and consultas.es_forma(original.forma)
                        and intercambio.huella_visual(c.forma) == intercambio.huella_visual(original.forma)):
                    c.forma = original.forma
            op._usados = set(previa["usados"])
            return previa["estado"], list(previa["avisos"])
        try:
            valores = tabla.valores()
        except ErrorExpresion:
            valores = {}
        # la imagen de un Lienzo o Calcomanía pasada a texto en cada actualización pesaba más que rehacer el paso (B-2365)
        receta, m = (None if aproximada or op.TIPO == "lienzo" else _receta(op)), self._previa
        # La misma previa otra vez (el temporizador del diálogo con los mismos valores): no se vuelve a calcular.
        if (m is not None and receta is not None and op.MEMORIZABLE and m["receta"] == receta and m["entrada"] is entrada
                and all(valores.get(n, _FALTA) == v for n, v in m["valores"].items())):
            op._usados = set(m["op_usados"])
            return m["salida"], list(m["resultado"])
        estado = entrada.copia()
        estado.anotar_lecturas()
        ctx = Contexto(valores, op.id not in self._sin_partir)
        ctx.historia = self._historia(indice, valores)
        ctx.previa_aproximada = aproximada
        if self.al_calcular is not None:
            self.al_calcular(op)
        inicio = time.perf_counter()
        try:
            op.calcular(estado, ctx)
        except Exception:
            if not aproximada:
                raise
            logging.getLogger(__name__).exception("Falló la previa aproximada: se calcula la exacta")
            return self.previsualizar(op, indice, en_vivo=True)     # vía rápida: otra copia del estado, sin su error
        finally:
            lecturas = estado.cerrar_lecturas()
        if op.TIPO == "derivacion" and op.p["parametros"]:
            op.copiar_parametros(self.parametros)
        if receta is not None:      # para la próxima previa igual y para el recálculo al aceptar (`_de_previa`)
            self._previa = {"receta": receta, "entrada": entrada, "salida": estado,
                            "lecturas": lecturas, "resultado": list(ctx.avisos), "usados": frozenset(ctx.usados),
                            "valores": {n: valores.get(n, _FALTA) for n in ctx.usados},
                            "duracion": time.perf_counter() - inicio, "op_usados": set(op._usados),
                            "revisiones": ctx.revisiones}
        return estado, ctx.avisos

    def _de_previa(self, op, estado, valores, revisar=False):
        """El paso tal como lo calculó la última vista previa, si es la misma operación sobre el mismo estado: al
        aceptar un comando no se vuelve a calcular la booleana o el empalme que ya mostró la previa. `revisar`
        (REN-14): corre sobre la forma de la previa el análisis de autointersecciones que ella no hizo; si falla, el paso
        queda en error como en el cálculo completo, sin repetir el análisis."""
        m, self._previa = self._previa, None
        if (m is None or not op.MEMORIZABLE or m["entrada"] is not estado
                or _receta(op) != m["receta"] or any(valores.get(n, _FALTA) != v for n, v in m["valores"].items())
                or (revisar and m["revisiones"] is None)):
            return None
        op._usados = set(m["op_usados"])
        salida, avisos = m["salida"], list(m["resultado"])
        ctx = Contexto(valores)
        ctx.revisar_autointersecciones = True
        try:
            for revision in m["revisiones"] if revisar else ():
                revision(ctx)
        except ErrorOperacion as e:
            salida, resultado = None, ResultadoPaso("error", str(e))
        else:
            avisos += ctx.avisos
            resultado = ResultadoPaso("aviso", " ".join(avisos)) if avisos else ResultadoPaso("ok")
        self._memo[op.id] = dict(m, op=op, salida=salida, resultado=resultado, nombres=self._nombres_cuerpos(),
                                 revisado=revisar)
        return estado if salida is None else salida, resultado, m["usados"], m["duracion"]

    @registrar_calculo
    def recalcular(self, desde=0):
        # B-2470: recalcular una parte de lo que calculó otra versión mezclaría las dos: se rehace entero
        entero = (self.calculado_con is not None and desde < self.marcador      # retroceder el marcador no calcula nada
                  and not getattr(self, "_sin_revisar", False))
        if entero:
            desde = 0
            self.olvidar_memoria()
            self._previa = self._ultimo_prevuelo = None
        self.completar_referencias(desde)
        if not self._solo_primitivas(desde) and self._prevuelo_corresponde(desde=desde):
            self._aplicar_calculo(self._solicitar_calculo("recalcular_documento", {
                "receta": self.a_dict(), "sin_memoria": self._calcular_todo}))
            self._calcular_todo = False
            return
        self._calcular_todo = False
        registro = registro_uso.activo
        if registro is not None:
            inicio_registro, tiempos_registro = time.perf_counter(), []
        desde = max(0, min(desde, len(self._estados), len(self.resultados)))
        desde = min(desde, len(self._usados), len(self._duraciones))
        del self._estados[desde:]
        del self.resultados[desde:]
        del self._usados[desde:]
        del self._duraciones[desde:]
        try:
            valores = self.parametros.valores()
        except ErrorExpresion as e:
            valores = {}
            log.warning("Parámetros inválidos: %s", e)
        self._valores = valores
        nombres = self._nombres_cuerpos()
        estado = self.estado_en(desde)
        repetidos = self._pasos_repetidos() if self._cache else set()
        sin_revisar = getattr(self, "_sin_revisar", False)
        from ..nucleo.aislado import avanzar
        for i in range(desde, len(self.operaciones)):
            avanzar(i, len(self.operaciones))      # FL-3c: en el trabajador, para la barra de la ventana
            op = self.operaciones[i]
            # B-358: todo cálculo real del paso analiza sus autointersecciones (no la previa, que es para mirar rápido):
            # así un cambio de parámetro, deshacer o rehacer vuelve a avisar, o reusa un resultado que ya traía el aviso
            revisar = op.REVISA_AUTOINTERSECCIONES and not sin_revisar
            if registro is not None:
                antes_registro = [(c.tipo, c.forma) for c in estado.cuerpos.values()]
                inicio_paso = time.perf_counter()
            usados = frozenset()
            duracion = 0.0
            guardado = self._de_cache(i, op, estado) if (i < self.marcador and not op.suprimida
                                                          and op.id not in repetidos) else None
            if i >= self.marcador:
                self.resultados.append(ResultadoPaso("retrocedida"))
            elif op.suprimida:
                self.resultados.append(ResultadoPaso("suprimida"))
            elif guardado is not None:
                estado, resultado, usados, duracion = guardado
                self.resultados.append(resultado)
            elif (memo := self._de_memo(op, estado, valores, revisar)
                          or self._de_previa(op, estado, valores, revisar)) is not None:
                estado, resultado, usados, duracion = memo
                self.resultados.append(resultado)
            else:
                entrada, receta = estado, _receta(op)
                nuevo = estado.copia()
                nuevo.anotar_lecturas()
                ctx = Contexto(valores, op.id not in self._sin_partir)
                ctx.revisar_autointersecciones = revisar
                ctx.historia = self._historia(i, valores)
                usados = ctx.usados
                if self.al_calcular is not None:
                    self.al_calcular(op)
                inicio = time.perf_counter()
                try:
                    op.calcular(nuevo, ctx)
                    if op.TIPO == "derivacion" and op.p["parametros"]:
                        tabla = op.copiar_parametros(self.parametros)
                        nuevos_valores = tabla.valores()
                        self.parametros = tabla
                        valores.clear()
                        valores.update(nuevos_valores)
                    estado = nuevo
                    if ctx.avisos:
                        self.resultados.append(ResultadoPaso("aviso", " ".join(ctx.avisos)))
                    else:
                        self.resultados.append(ResultadoPaso("ok"))
                except (ErrorOperacion, ErrorGeometria, ErrorExpresion, ErrorBoceto, ErrorReferencia) as e:
                    self.resultados.append(ResultadoPaso("error", str(e)))
                except Exception as e:  # noqa: BLE001 — un fallo del kernel no debe tumbar la app
                    log.error("Error inesperado en %s:\n%s", op.id, traceback.format_exc())
                    self.resultados.append(ResultadoPaso("error", f"Error inesperado: {e}"))
                finally:
                    lecturas = nuevo.cerrar_lecturas()
                duracion = time.perf_counter() - inicio
                if receta is not None:
                    self._memo[op.id] = {"op": op, "receta": receta, "entrada": entrada,
                                         "salida": estado if estado is nuevo else None, "lecturas": lecturas,
                                         "resultado": self.resultados[-1], "usados": frozenset(usados),
                                         "valores": {n: valores.get(n, _FALTA) for n in usados},
                                         "duracion": duracion, "op_usados": set(op._usados), "nombres": nombres,
                                         "revisado": revisar}
            self._poner_nombres(estado, nombres)   # antes del paso siguiente: la copia de «Placa» sale «Placa (copia)»
            self._estados.append(estado)
            self._usados.append(usados)
            self._duraciones.append(duracion)
            if registro is not None and i < self.marcador and not op.suprimida:
                ms = (time.perf_counter() - inicio_paso) * 1000
                datos_uso = {"paso": op.id, "nombre": op.nombre, "tipo_op": op.TIPO, "duracion_ms": ms,
                             "exito": self.resultados[-1].estado != "error",
                             "mensaje": self.resultados[-1].mensaje,
                             "cuerpos": [c.nombre for c in estado.cuerpos.values()][:32]}
                registro.emitir("op_ejecutada", datos_uso, medidas=(antes_registro,
                    [(c.tipo, c.forma) for c in estado.cuerpos.values()]))
                tiempos_registro.append({"paso": op.id, "duracion_ms": ms})
                if self.resultados[-1].estado in ("error", "aviso"):
                    registro.emitir("error", {"origen": "operacion", "paso": op.id,
                        "tipo_op": op.TIPO, "categoria": self.resultados[-1].estado,
                        "mensaje": self.resultados[-1].mensaje})
        vigentes = {id(op) for op in self.operaciones}
        self._memo = {k: m for k, m in self._memo.items() if id(m["op"]) in vigentes}
        self._previa = None
        if entero:
            self.calculado_con, self.piezas_distintas = None, 0
        self._notificar()
        self._avisar_recalculo()

        if registro is not None:
            registro.emitir("recalculo", {"duracion_ms": (time.perf_counter() - inicio_registro) * 1000,
                "lentos": sorted(tiempos_registro, key=lambda d: d["duracion_ms"], reverse=True)[:5]})

    # ------------------------------------------------------------ memoria por paso (P7 de docs/plan_rust.md)
    def _avisar_recalculo(self):
        """Evento «recalculo_terminado» de los plugins: cuántos pasos hay y cuántos fallaron."""
        if not sdk._MANEJADORES.get("recalculo_terminado"):     # sin oyentes no se cuenta nada (corre en cada cambio)
            return
        sdk.emitir("recalculo_terminado", self, {
            "pasos": len(self.operaciones), "errores": sum(r.estado == "error" for r in self.resultados)})

    def recargar_plugin(self, nombre):
        """P-407: rehace los pasos de ese plugin con sus clases nuevas (`sdk_recarga`) y recalcula desde el primero."""
        prefijo = f"plugin_{nombre}__"
        nuevos = {i: operacion_desde_dict(_migrar(op.a_dict())) for i, op in enumerate(self.operaciones)    # congelados
                  if op.TIPO.startswith(prefijo)}
        self._previa = self._ultimo_prevuelo = None      # la última previa salió del código viejo
        for i, op in nuevos.items():
            self.operaciones[i] = op
        if nuevos:
            self.recalcular(min(nuevos))

    def olvidar_memoria(self):
        """El próximo `recalcular` ejecuta todos los pasos («Calcular todo» de Fusion: Compute All)."""
        self._memo.clear()
        self._calcular_todo = True

    def _de_memo(self, op, estado, valores, revisar=False):
        """El último resultado del paso, si con `estado` y `valores` daría lo mismo: misma operación (mismo objeto y
        receta), mismos parámetros leídos y lo que leyó del estado sin cambios. Así, editar un paso no
        recalcula los posteriores que no dependen de él. (estado, resultado, parámetros leídos, duración) o None."""
        m = self._memo.get(op.id)
        nombres = self._nombres_cuerpos()
        if (m is None or m["op"] is not op or not op.MEMORIZABLE
                or (revisar and not m.get("revisado")) or self._renombre_le_importa(m, nombres)
                # P-424: el permiso de un archivo se puede dar desde otro paso: ese error no se recuerda
                or (m["resultado"].mensaje or "").startswith("No se leyó «")):
            return None
        if any(valores.get(n, _FALTA) != v for n, v in m["valores"].items()) or _receta(op) != m["receta"]:
            return None
        viejo = m["entrada"]
        if set(vars(viejo)) != set(vars(estado)):
            return None
        for nombre, antes in vars(viejo).items():
            if nombre == "operaciones":     # referencia al documento, no estado del modelo: deshacer la reemplaza
                continue
            ahora = getattr(estado, nombre)
            if nombre not in m["lecturas"]:     # contador de cuerpos, grupos rígidos: tienen que ser iguales
                if not _igual(ahora, antes):
                    return None
                continue
            leidas = m["lecturas"][nombre]
            if leidas is TODAS and list(ahora) != list(antes):
                return None
            for k in (antes if leidas is TODAS else leidas):
                if (k in ahora) != (k in antes) or (k in antes and not _mismo_valor(ahora[k], antes[k])):
                    return None
        op._usados = set(m["op_usados"])
        nuevo = self._aplicar_memo(m, estado)
        # La entrada y la salida de ahora valen igual (mismas lecturas, mismo cambio) y así la memoria no retiene los
        # estados viejos (con sus formas) de cálculos anteriores.
        m["entrada"], m["salida"], m["nombres"] = estado, (nuevo if m["salida"] is not None else None), nombres
        return nuevo, m["resultado"], m["usados"], m["duracion"]

    @staticmethod
    def _renombre_le_importa(m, nombres):
        """¿Cambió el nombre de un cuerpo que el paso leyó o cambió? Los renombres viven en los estados guardados; el de
        un cuerpo ajeno no invalida su memoria (con un solo renombre, si no, se recalculaba todo el historial)."""
        cambiados = {c for c in m["nombres"].keys() | nombres.keys() if m["nombres"].get(c) != nombres.get(c)}
        if not cambiados:
            return False
        leidas, entrada, salida = m["lecturas"].get("cuerpos"), m["entrada"], m["salida"]
        if leidas is TODAS or cambiados & leidas:
            return True
        return salida is not None and any(c in salida.cuerpos and not (c in entrada.cuerpos and _mismo_valor(
            salida.cuerpos[c], entrada.cuerpos[c])) for c in cambiados)

    @staticmethod
    def _aplicar_memo(m, estado):
        """`estado` con lo que el paso cambió en su último cálculo (de su entrada a su salida)."""
        viejo, salida = m["entrada"], m["salida"]
        if salida is None:                      # terminó en error: no tocó el estado
            return estado
        nuevo = estado.copia()
        for nombre, antes in vars(viejo).items():
            despues = getattr(salida, nombre)
            if nombre not in m["lecturas"]:
                setattr(nuevo, nombre, despues)
                continue
            d = getattr(nuevo, nombre)
            for k in antes:
                if k not in despues:
                    d.pop(k, None)
            for k, v in despues.items():
                if k not in antes or not _mismo_valor(v, antes[k]):
                    d[k] = v.copia() if isinstance(v, Cuerpo) else dict(v) if nombre == "componentes" else v
        return nuevo

    # ------------------------------------------------------------ caché de pasos lentos (abrir sin recalcular)
    def pasos_para_cache(self, minimo=None, *, solo_teselados=False):
        """Lo que el proyecto guarda para abrir sin recalcular (`proyecto.guardar`): [(datos, formas)] de los pasos
        activos que tardaron al menos `minimo` segundos (por defecto `_SEGUNDOS_CACHE`), terminaron bien (ok o
        aviso) y solo cambiaron cuerpos sólidos o superficies. `datos` es JSON; `formas`, las formas de los cuerpos
        que el paso creó o cambió, en el orden de `datos["cuerpos"]`."""
        minimo = _SEGUNDOS_CACHE if minimo is None else minimo
        pasos = []
        for i in range(min(self.marcador, len(self._estados), len(self._duraciones))):
            op, resultado = self.operaciones[i], self.resultados[i]
            if op.suprimida or resultado.estado not in ("ok", "aviso"):
                continue
            if solo_teselados:
                if op.TIPO not in _PASOS_DE_MALLA:
                    continue
            elif self._duraciones[i] < minimo:
                continue
            despues = self.estado_en(i + 1)
            cambios = _cambios_de_cuerpos(self.estado_en(i), despues, solo_mallas=solo_teselados)
            if cambios is None:
                continue
            cuerpos, formas = cambios
            pasos.append(({"indice": i, "op": op.id, "estado": resultado.estado, "mensaje": resultado.mensaje,
                           "usados": sorted(self._usados[i]), "dependencias": sorted(op._usados),
                           "contador": despues.contador_cuerpos, "duracion": self._duraciones[i],
                           "cuerpos": cuerpos}, formas))
        return pasos

    def _pasos_repetidos(self):
        """Pasos cuya herramienta repite un patrón de operaciones (`pasos_repetidos()` de OpPatron y
        OpMultitransformar): se calculan aunque estén en la caché, que guarda los cuerpos y no la herramienta."""
        salida = set()
        for op in self.operaciones:
            pasos = getattr(op, "pasos_repetidos", None)
            if pasos is not None and not op.suprimida:
                salida |= set(pasos())
            elif es_tipo_plugin(op.TIPO) and not op.suprimida:     # un plugin que repite un paso elegido
                salida |= {x["id"] for v in op.p.values() for x in (v if isinstance(v, list) else [v])
                           if isinstance(x, dict) and x.get("tipo") == "operacion" and isinstance(x.get("id"), str)}
        # Un origen externo o el código de un plugin pueden cambiar con la misma receta.
        for i, op in enumerate(self.operaciones):
            if (op.TIPO == "derivacion" or es_tipo_plugin(op.TIPO)) and not op.suprimida:
                salida.update(o.id for o in self.operaciones[i:])
                break
        return salida

    def _de_cache(self, i, op, estado):
        """El paso i tomado de la caché del proyecto que se está abriendo, sin ejecutarlo: (estado, resultado,
        parámetros que leyó, duración). None si no está guardado o no cuadra con `estado` (entonces se ejecuta)."""
        guardado = self._cache.get(i)
        if guardado is None:
            return None
        datos, formas = guardado
        try:
            if datos["op"] != op.id or datos["estado"] not in ("ok", "aviso"):
                return None
            nuevo = estado.copia()
            cuerpos, propias = {}, iter(formas)
            for cid, m in datos["cuerpos"]:
                if m is None:
                    cuerpos[cid] = nuevo.cuerpos[cid]
                else:
                    cuerpos[cid] = Cuerpo(cid, m["nombre"], next(propias), m["op_id"], m["tipo"], m["apariencia"],
                                          m["material"], m["componente"], m.get("origen", ()))
            if next(propias, None) is not None:
                return None
            nuevo.cuerpos = cuerpos
            nuevo.contador_cuerpos = int(datos["contador"])
            resultado = ResultadoPaso(datos["estado"], str(datos["mensaje"]))
            usados, duracion, dependencias = set(datos["usados"]), float(datos["duracion"]), set(datos["dependencias"])
        except (KeyError, TypeError, ValueError, StopIteration):
            return None
        op._usados = dependencias       # lo que fija `ejecutar`: sin esto se podría mover o borrar lo que usa el paso
        return nuevo, resultado, usados, duracion

    # ------------------------------------------------------------ comentarios (panel COMENTARIOS)
    def agregar_comentario(self, texto):
        from datetime import datetime
        self.comentarios.append({"texto": str(texto), "fecha": datetime.now().strftime("%d/%m/%Y %H:%M")})
        self.modificado = True
        self._notificar()

    def borrar_comentario(self, indice):
        if 0 <= indice < len(self.comentarios):
            del self.comentarios[indice]
            self.modificado = True
            self._notificar()

    # ------------------------------------------------------------ serialización (receta)
    def firma_diseno(self):
        """P-431: huella de lo que cambia el modelo (parámetros, pasos y marcador). No mira vistas, comentarios ni unidades."""
        return hash(json.dumps([self.parametros.a_lista(), self.marcador, [o.a_dict() for o in self.operaciones]],
                               sort_keys=True, default=str))

    def a_dict(self):
        version = 2 if any(getattr(o, "boceto", None) is not None and o.boceto.objetos for o in self.operaciones) else 1
        return {"version_receta": version, "nombre": self.nombre,
                "parametros": self.parametros.a_lista(), "marcador": self.marcador,
                "contador": self._contador, "operaciones": [o.a_dict() for o in self.operaciones],
                "sin_partir": sorted(self._sin_partir),
                **({"contador_cotas": self._contador_cotas} if self._contador_cotas else {}),
                "vistas": self.vistas, "propiedades": self.propiedades, "analisis": self.analisis,
                "configuraciones": self.configuraciones,
                **({"grupos": self.grupos} if self.grupos else {}),
                **({"plugins": self.plugins_guardados} if self.plugins_guardados else {}),
                **({"datos_plugins": self.datos_plugins} if self.datos_plugins else {}),
                "espacios": self.espacios, "comentarios": self.comentarios,
                **({"unidades": self.unidades} if self.unidades != UNIDADES_DEFECTO else {}),
                **({"instrucciones": self.instrucciones} if self.instrucciones else {})}

    @staticmethod
    def congelables(receta):
        """P-404: la receta leída de un archivo, con foto vacía en cada paso de un plugin que no está y no la trae, para
        que abra igual. Solo al abrir: una receta aplicada a mano (apply_recipe, run_operation) sigue pidiendo el plugin."""
        def paso(d):
            if isinstance(d, dict) and es_tipo_plugin(d.get("tipo")) and "congelado" not in d:
                try:
                    clase_operacion(d["tipo"])
                except ErrorOperacion:
                    return {**d, "congelado": {}}
            return d

        return {**receta, "operaciones": [paso(d) for d in receta.get("operaciones", [])]}

    def anotar_congelados(self, datos):
        """P-404: en la receta que se guarda (`datos`, de `a_dict`), la foto de cada paso de plugin, para que el archivo
        abra y se vea igual sin él. Los ya congelados traen la suya."""
        antes_textos, textos = getattr(self, "_textos_foto", {}), {}     # el autoguardado no repite el BREP

        def forma_a_dict(forma):
            if hasattr(forma, "a_dict"):      # malla
                return {"malla": forma.a_dict()}
            textos[id(forma)] = antes_textos.get(id(forma)) or (forma, intercambio.brep_a_texto(forma))
            return {"brep": textos[id(forma)][1]}

        usados = self.plugins_usados()
        self.plugins_guardados = usados
        datos.pop("plugins", None)
        if usados:
            datos["plugins"] = usados
        for i, (op, d) in enumerate(zip(self.operaciones, datos["operaciones"], strict=True)):
            if not es_tipo_plugin(op.TIPO) or isinstance(op, OpCongelada):
                continue
            foto = {"etiqueta": op.ETIQUETA, "expresiones": list(op.EXPRESIONES),
                    "dependencias": sorted(op.dependencias())}
            resultado = self.resultados[i] if i < len(self.resultados) else None
            if op.suprimida or i >= self.marcador or resultado is None:
                foto["sin_calcular"] = True
            elif (resultado.estado == "error" and sdk._aviso_de_archivos(op)
                  and self._fotos_abiertas.get(op.id, (None,))[0] == _receta(op)):
                d["congelado"] = self._fotos_abiertas[op.id][1]     # B-1110: frenado por el permiso de archivo: vale la foto buena
                continue
            elif resultado.estado == "error":
                foto["error"] = resultado.mensaje
            else:
                try:
                    hecho = _foto_congelado(self.estado_en(i), self.estado_en(i + 1), op.id, forma_a_dict)
                except Exception:  # noqa: BLE001 — la foto es un extra: nunca impide guardar
                    log.exception("No se pudo fotografiar «%s»", op.nombre)
                    continue
                if hecho is None:
                    log.warning("«%s» cambia algo que no se sabe guardar: sin su plugin no se verá.", op.nombre)
                    continue
                foto |= hecho
            d["congelado"] = foto
        self._textos_foto = textos

    @staticmethod
    def plugins_de(datos):
        """P-450: {id: {"version": texto}} de una receta; un archivo ajeno: lo que no sirve se ignora."""
        guardados = datos.get("plugins")
        if not isinstance(guardados, dict):
            return {}
        return {n: {"version": v["version"]} if isinstance(v, dict) and isinstance(v.get("version"), str)
                and len(v["version"]) <= 64 else {} for n, v in list(guardados.items())[:64] if sdk._id_valido(n)}

    @staticmethod
    def unidades_de(datos):
        """Las unidades de pantalla de una receta; un archivo viejo o ajeno: lo que no sirve se ignora (puede venir
        una lista, un número…) y queda mm/g."""
        unidades = dict(UNIDADES_DEFECTO)
        guardadas = datos.get("unidades")
        guardadas = guardadas if isinstance(guardadas, dict) else {}
        for magnitud, validas in (("longitud", LONGITUDES), ("masa", MASAS)):
            valor = guardadas.get(magnitud)
            if isinstance(valor, str) and valor in validas:
                unidades[magnitud] = valor
        return unidades

    @staticmethod
    def instrucciones_de(datos):
        """Las instrucciones de una receta: texto de un archivo ajeno, así que lo que no es texto se ignora y se corta
        al tope (un .omnicad con un megabyte ahí no infla el prompt)."""
        texto = datos.get("instrucciones")
        return texto.strip()[:TOPE_INSTRUCCIONES] if isinstance(texto, str) else ""

    def _anotar_letras(self):
        """H2: una receta vieja guarda las letras sin «texto» (`perfiles.referencia`). Las que al abrir calzan exactas con
        una letra de hoy lo reciben, y desde ahí siguen al texto; la pieza no cambia. Las que no calzan quedan igual."""
        for op in self.operaciones:
            for valor in op.p.values():
                for ref in valor if isinstance(valor, list) else [valor]:
                    if not isinstance(ref, dict) or "texto" in ref or ref.get("centroide") is None \
                            or problema_perfil(ref):
                        continue
                    bid = ref.get("boceto") or op.p.get("boceto")
                    br = self.estado_final.bocetos.get(bid) if isinstance(bid, str) else None
                    if br is None or len(ref["firma"]) != 1 or not es_de_texto(ref["firma"], br):
                        continue                        # antes de buscar: un boceto puede tener miles de perfiles
                    perfil = next((p for p in br.perfiles if p.firma == frozenset(ref["firma"])
                                   and math.dist(p.centroide_uv, ref["centroide"]) < 1e-6), None)
                    if perfil and (texto := referencia(perfil, br).get("texto")):
                        ref["texto"] = texto

    @classmethod
    def desde_dict(cls, datos, cache=None, *, _calculo=None):
        """Documento desde una receta. `cache` ({índice de paso: (datos, formas)}, lo que guardó `pasos_para_cache`
        con ESTA misma receta) evita recalcular esos pasos; se usa solo para esta carga: después, editar recalcula."""
        version = datos.get("version_receta", 1)
        if version > VERSION_RECETA:
            raise ErrorDocumento(f"La receta es de una versión más nueva ({version}) que la soportada ({VERSION_RECETA}).")
        doc = cls()
        doc.nombre = datos.get("nombre", "Sin título")
        doc.vistas = dict(datos.get("vistas", {}))
        doc.espacios = dict(datos.get("espacios", {}))
        doc.comentarios = [dict(c) for c in datos.get("comentarios", [])]
        doc.unidades = cls.unidades_de(datos)
        doc.instrucciones = cls.instrucciones_de(datos)
        doc.plugins_guardados = cls.plugins_de(datos)
        # B-643: un archivo con un paso repetido idéntico (mismo id y mismos datos) se abre sin el repetido, con aviso.
        originales = datos.get("operaciones", [])
        marcador = datos.get("marcador", len(originales))
        ops, vistos, nuevo_marcador = [], set(), 0
        for k, d in enumerate(originales):
            clave = json.dumps(d, sort_keys=True, default=str)
            if clave not in vistos:
                vistos.add(clave)
                ops.append(d)
                nuevo_marcador += k < marcador      # B-592: el marcador sigue en el mismo paso
        doc.avisos_apertura = []
        if quitados := len(originales) - len(ops):
            datos = {**datos, "operaciones": ops, "marcador": nuevo_marcador}
            cache, _calculo = None, None       # la caché y el ensayo eran de la receta con el repetido
            que = "un paso repetido: se quitó" if quitados == 1 else f"{quitados} pasos repetidos: se quitaron"
            doc.avisos_apertura.append(f"⚠ El archivo tenía {que}. Guardalo para que quede arreglado.")
        doc._cache = cache or {}
        try:
            doc._cargar(datos, _calculo)
        finally:
            doc._cache = {}
        doc._anotar_letras()
        doc._origen = {o.id: doc.estado_en(i) for i, o in enumerate(doc.operaciones[:doc.marcador])     # REF-3
                       if doc.resultados[i].estado in ("ok", "aviso") and not es_tipo_plugin(o.TIPO) and _tiene_viejas(o)}
        for d in datos.get("operaciones", []):     # B-1110: la foto buena de un paso que hoy queda frenado se conserva al guardar
            op = next((o for o in doc.operaciones if o.id == d.get("id")), None)
            if op and es_tipo_plugin(op.TIPO) and not isinstance(op, OpCongelada) and d.get("congelado"):
                doc._fotos_abiertas[op.id] = (_receta(op), d["congelado"])
        doc.modificado = bool(doc.avisos_apertura)
        return doc
