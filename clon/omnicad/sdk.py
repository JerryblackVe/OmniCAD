"""SDK de plugins: herramientas, operaciones (también compuestas), tarjetas, bocetos, visor, formatos, eventos; sin Qt.

Guía completa para personas e IA: docs/plugins/README.md. `VERSION_API` cambia solo si se rompe algo; `VERSION_SDK`
sube su segundo número con cada función nueva compatible (un plugin la pide con `Plugin(2, sdk_minimo="1.1")`)."""
import base64
import contextvars
import json
import logging
import math
import numbers
import os
import re
import shutil
import sys
import threading
import time
from collections import Counter
from contextlib import contextmanager, suppress
from copy import deepcopy
from email.parser import Parser
from dataclasses import asdict, dataclass, fields
from importlib import import_module
from importlib.metadata import entry_points
from pathlib import Path
from tempfile import NamedTemporaryFile
from types import SimpleNamespace
from zipfile import ZipFile

import numpy as np

from . import RECURSOS, carpeta_datos, sdk_boceto, sdk_firmas_whl, sdk_formatos_archivo, sdk_interfaz, sdk_macros, sdk_paquetes, sdk_trabajos, sdk_vista
from .sdk_acciones import Accion, descripcion as _descripcion_accion, herramienta_de_accion, llamar  # noqa: F401
from .sdk_boceto import AsaBoceto, Trazo  # noqa: F401
from .sdk_interfaz import Boton, Grafico, Imagen, Tabla  # noqa: F401
from .sdk_vista import (BotonVista, Circunferencia, EnVista, Fantasma, MallaDeCampo, Marcas, Medida, MiniaturaVista,  # noqa: F401
                        Polilinea, ProgresoVista, Relleno, Rotulo, Silueta, Vector, a_pantalla, en_plano, en_ventana, fantasma,
                        rayo_contra_cuerpos, silueta, simplificar_trazo)

VERSION_API = 2
VERSION_SDK = "1.92"
GRUPO_ENTRADA = "omnicad.plugins"
_LOG = logging.getLogger(__name__)
_NOMBRE = re.compile(r"[a-z][a-z0-9_]{0,23}\Z")
COMANDOS_VISUALES = {}  # tipo de operación → (clase, campos, icono, ayuda)
UBICACIONES = {}        # tipo de operación → («PESTAÑA/GRUPO» o None, contextos de sugerencia)
VISTAS = {}             # tipo de operación o acción → vista(valores, estado) -> dibujos (SDK 1.14)
BOCETOS = {}            # plugin_<id>__<nombre> → sdk_boceto.ComandoBoceto (SDK 1.14)
SIGUIENTES = {}         # tipo de operación → tipo del comando que se abre al aceptar su tarjeta (SDK 1.55)
MENUS = {}              # plugin_<id>__<nombre> → {plugin, titulo, seccion, herramientas}: submenús de la cinta (SDK 1.38)
ICONOS = {}             # plugin_<id>__<nombre> → {plugin, titulo, iconos}: paquetes de íconos de la cinta (SDK 1.39)
CLIC_DERECHO = {}       # plugin_<id>__<nombre> → lugares del clic derecho donde sale la herramienta (SDK 1.58)
ESTILOS_VISUALES = {}     # plugin_<id>__<nombre> → {plugin, titulo, params}: estilos del menú Estilo visual (SDK 1.60)
LUGARES_CLIC_DERECHO = ("paso", "navegador", "boceto", "fondo")   # timeline, navegador, dibujo de un boceto, vista vacía
# Tipos de selección (cada uno es también un filtro del visor) y cómo se los nombra en los mensajes.
_NOMBRES_SELECCION = {
    "cara": "una cara", "arista": "una arista", "vertice": "un vértice", "cuerpo": "un cuerpo",
    "cara_plana": "una cara plana", "perfil": "un perfil", "curva_boceto": "una curva", "plano": "un plano",
    "eje": "un eje", "punto": "un punto", "operacion": "una operación", "componente": "un componente",
    "boceto": "un boceto entero",
}
REFERENCIAS_VISUALES = frozenset(_NOMBRES_SELECCION)
SELECCIONES_MULTIPLES = {
    "caras": "cara", "aristas": "arista", "vertices": "vertice", "cuerpos": "cuerpo", "caras_planas": "cara_plana",
    "perfiles": "perfil", "curvas_boceto": "curva_boceto", "planos": "plano", "ejes": "eje", "puntos": "punto",
    "operaciones": "operacion", "componentes": "componente", "bocetos": "boceto",
}
_TIPOS_EXPRESION = ("longitud", "angulo", "escalar")
TIPOS_CAMPO = (*_TIPOS_EXPRESION, "entero", "casilla", "texto", "opciones", *_NOMBRES_SELECCION,
               *SELECCIONES_MULTIPLES, "archivo", "color", "deslizador", "rango", "celdas", "repetible", "calculado")
# modo de «ampliar» → (qué elige un clic, valor de "expand" en MCP y CLI, en qué tipos de geometría sirve)
_AMPLIAR = {"cadena": ("la cadena tangente", "chain", ("arista", "cara", "curva_boceto")),
            "tipo": ("todo lo del mismo tipo", "type", ("arista", "cara")),
            "radio": ("todo lo del mismo radio", "radius", ("arista", "cara")),
            "tamaño": ("todo lo del mismo tamaño", "size", ("arista", "cara"))}
_TOPE_MOTIVO = 80
_EXTRAS = ("ayuda", "opciones", "minimo", "maximo", "opcional", "asa", "visible_si", "modo", "filtro", "decimales",
           "ampliar", "lista", "habilitado_si", "motivo", "calcular", "visor", "columnas", "filas", "iconos", "por_fila", "oculto", "paso",
           "a_la_vista", "muestras",
           "grupo", "etiqueta_si", "grupo_hint", "etiqueta_arriba", "al_lado", "campos", "inicial_de", "expresion")
# SDK 1.84: tipo de campo → tipos de valor de una preferencia que puede darle su valor inicial
_INICIAL_DE = {**dict.fromkeys(_TIPOS_EXPRESION, (int, float, str)), "entero": (int,), "casilla": (bool,), "texto": (str,), "color": (str,),
               "opciones": (str,)}
_COLOR = re.compile(r"#[0-9a-fA-F]{6}\Z")
CAMPOS_VISIBLES = 5   # protocolo UX: el resto va a «Más opciones»
_TOPE_CAMPOS = 15      # por tarjeta, o por paso si la tarjeta lleva pasos (SDK 1.55)
_TOPE_PASOS = 4
_TOPE_NOMBRE_PASO = 30
_TOPE_LADO_CELDAS = 16  # columnas y filas de un campo «celdas»: la tarjeta dibuja un botón por celda
_TOPE_FILAS_REPETIBLE = 16   # filas de un campo «repetible» (SDK 1.74) y subcampos por fila
_TOPE_SUBCAMPOS = 5
_SUBTIPOS_SELECCION = ("arista", "vertice", "cara", "cara_plana", "eje", "plano", "punto", "curva_boceto")   # SDK 1.86
_SUBTIPOS = (*_TIPOS_EXPRESION, "entero", "casilla", "texto", "opciones", *_SUBTIPOS_SELECCION)
_TOPE_ICONO = 65536  # PNG cuadrado, hasta 128 px; no se leen rutas ni URLs
_TOPE_MOSAICO = 12   # opciones de un campo «opciones» con «iconos» (SDK 1.41)
_POR_FILA = (2, 12)  # SDK 1.80: íconos por fila del mosaico (defecto 6)
_TOPE_TEXTO = 1000
TIPOS_PREFERENCIA = ("secreto", "lista", "carpeta")     # SDK 1.54: `preferencia(tipo=...)`
_TOPE_OPCIONES_PREFERENCIA = 50
MASCARA_SECRETO = "********"      # lo que se muestra en lugar de un secreto guardado; mandarlo de vuelta no lo cambia
_TOPE_CAPAS = 20      # capas de dibujos por plugin y documento
_TOPE_REQUIERE = 8    # plugins de los que uno puede depender
_NUMEROS_VERSION = re.compile(r"\d+(\.\d+)*")
_TOPE_CABECERA = 65536   # de METADATA solo se lee la cabecera (versión y resumen)
_TOPE_RESUMEN = 300      # letras de la descripción que muestra la tarjeta del plugin
EVENTOS = ("documento_abierto", "documento_guardado", "paso_agregado", "paso_editado",
           "paso_borrado", "paso_suprimido", "cambio_deshecho", "cambio_rehecho", "parametro_cambiado",
           "seleccion_cambiada", "documento_cerrado",                                              # desde SDK 1.10
           "tarjeta_abierta", "tarjeta_cambiada", "tarjeta_aceptada", "tarjeta_cancelada",        # desde SDK 1.14
           "boceto_abierto", "boceto_cambiado", "boceto_cerrado",
           "puntero", "tecla",        # desde SDK 1.22: el manejador devuelve True si se queda con el evento
           "arranque", "antes_de_guardar", "exportado", "recalculo_terminado")                       # desde SDK 1.48
_ULTIMO_EVENTO = {}      # id del plugin → el evento cuyo manejador está corriendo (guardar con el documento solo vale en un gesto)
EVENTOS_DE_GESTO = ("puntero", "tecla")


@contextmanager
def en_evento(plugin_id, evento):
    """Marca que el manejador de `evento` de ese plugin está corriendo; al volver se restaura el anterior (así una acción,
    que no es un evento, no hereda el último evento que pasó)."""
    anterior = _ULTIMO_EVENTO.get(plugin_id)
    _ULTIMO_EVENTO[plugin_id] = evento
    try:
        yield
    finally:
        if anterior is None:
            _ULTIMO_EVENTO.pop(plugin_id, None)
        else:
            _ULTIMO_EVENTO[plugin_id] = anterior
_MANEJADORES = {evento: [] for evento in EVENTOS}   # evento → [(id del plugin, función)]; «temporizador:N» se suma al declararlo
_ULTIMO_TEMPORIZADOR = {}   # (evento, id del plugin, función) → reloj (time.monotonic) de la última vez que corrió
_TOPE_TEMPORIZADOR = (1, 86400)   # segundos entre avisos: de uno por segundo a uno por día
CARGADOS = {}        # id → Plugin registrado en este proceso
ERRORES_CARGA = {}   # id → motivo legible por el que no se cargó
_PREFERENCIAS = "plugins_preferencias.json"


@dataclass(frozen=True)
class Asa:
    """Un asa en la vista, ligada al campo de la tarjeta que la lleva en sus extras: {"asa": sdk.Flecha("perfiles")}.
    Arrastrarla escribe en el campo y teclear la mueve; {"asa": (a, b)} le pone varias (SDK 1.24). `ancla`: de dónde sale: la clave de un campo de selección de la
    misma tarjeta (el centro de lo elegido), un punto fijo (x, y, z) en mm o, desde SDK 1.87, una función `ancla(valores) -> (x, y, z)`
    que lo calcula con lo que hay en la tarjeta (el hueco entre copias, el borde de una cara…); si falla o no da tres números,
    el asa no se dibuja. Con ella la dirección es un vector (o una función en un `AsaPropia`) y no va `sobre_resultado`."""
    ancla: str | tuple

    def a_dict(self):
        d = {"tipo": type(self).__name__, **asdict(self)}
        return {**d, "ancla": "calculada"} if callable(self.ancla) else d


@dataclass(frozen=True)
class Flecha(Asa):
    """Flecha de distancia (la de Extruir en Fusion), en un campo «longitud»."""
    direccion: str | tuple = "normal"     # "normal" o "eje" de lo elegido, o un vector (x, y, z)
    factor: float = 1.0                   # mm que corre la punta por mm del valor (0.5 si el valor es el total de dos lados)
    minimo: float | None = None
    maximo: float | None = None
    sobre_resultado: bool = False         # la punta queda sobre la cara nueva del resultado de la previa (SDK 1.28)


@dataclass(frozen=True)
class AsaRadial(Asa):
    """Punto redondo que se tira desde el eje: un radio (factor 1) o un diámetro (0.5), en un campo «longitud»."""
    eje: str | tuple = "normal"
    factor: float = 1.0
    minimo: float | None = 0.0            # un tope en 0 es estricto: nunca queda en 0
    maximo: float | None = None


@dataclass(frozen=True)
class Angulo(Asa):
    """Arco con asa alrededor de `eje` (el ángulo de Revolución), en un campo «angulo». `inicio`: dirección del 0°."""
    eje: str | tuple = "normal"
    inicio: tuple | None = None
    minimo: float = -360.0
    maximo: float = 360.0


@dataclass(frozen=True)
class AnilloAngulo(Angulo):
    """Como `Angulo`, dibujado como el anillo de la inclinación de Extruir (la caja sale al pasar el mouse)."""


@dataclass(frozen=True)
class CajaValor(Asa):
    """Solo la caja de valor flotando en el ancla, sin nada que arrastrar."""


GUIAS_DE_ASA = ("recta", "plano", "giro")
_CODIGO_DE_ASA = ("donde", "mover", "dibujos")


@dataclass(frozen=True)
class AsaPropia(Asa):
    """Un asa armada por el plugin (SDK 1.24): sus dibujos, por dónde se arrastra y qué campos escribe. La medida es lo
    que da el arrastre: mm sobre la recta («recta»), (x, y) mm desde el ancla en el plano («plano») o grados alrededor
    de la dirección («giro»). En «plano» y «giro» el 0° / eje x es el X proyectado (el Y si la normal es X).
    `direccion_de` (SDK 1.67): clave de otro campo de selección de donde sale la dirección de la guía recta
    (el ancla sigue siendo la de `ancla`); si ese campo está vacío, manda `direccion` como vector.
    `direccion` (SDK 1.75) también puede ser una función `direccion(valores) -> (x, y, z)`: la dirección sale de lo que hay en
    la tarjeta (p. ej. la perpendicular a otra); si falla o no da un vector no nulo, el asa no se dibuja. Con ella no
    van `direccion_de` ni «normal» / «eje»."""
    guia: str = "recta"
    direccion: str | tuple = "normal"   # «recta»: por dónde corre; «plano» y «giro»: la normal; o una función (SDK 1.75)
    direccion_de: str | None = None     # campo de selección que marca la dirección (SDK 1.67)
    donde: object = None                # donde(valores) → medida actual; None: el valor del campo
    mover: object = None                # mover(medida, valores) → {campo: valor} (número, «texto» o «celdas»); None: {su campo: medida}
    dibujos: object = None              # dibujos(punto, valores) → dibujos de `sdk`; None: un disco.
    #                                   # `valores` trae `_mm_por_pixel` (SDK 1.68) para tamaños de pantalla constantes
    radio: float = 20.0                 # mm del círculo de «giro»
    agarre: float = 10.0                # px de tolerancia para tocarla
    minimo: float | None = None
    maximo: float | None = None
    enganche: str = ""                  # «plano»: campo de selección cuyas caras dan puntos de enganche (SDK 1.28)

    def a_dict(self):
        return {"tipo": "AsaPropia", **{f.name: "calculada" if f.name in ("direccion", "ancla") and callable(getattr(self, f.name))
                                        else getattr(self, f.name) for f in fields(self) if f.name not in _CODIGO_DE_ASA}}


@dataclass(frozen=True)
class Triada(Asa):
    """Tríada de Mover/copiar (SDK 1.28) en un campo «longitud», el desplazamiento en X: `y` y `z` son los campos de los
    otros dos, y `giros` los tres campos «angulo» de los anillos (() = sin anillos). Se dibuja en `ancla` + (X, Y, Z)."""
    y: str = ""
    z: str = ""
    giros: tuple = ()


_CAMPOS_DE_ASA = {Flecha: ("longitud",), AsaRadial: ("longitud",), Angulo: ("angulo",), AnilloAngulo: ("angulo",),
                  CajaValor: _TIPOS_EXPRESION, AsaPropia: (*_TIPOS_EXPRESION, "entero", "deslizador", "rango"),
                  Triada: ("longitud",)}
_ESCRIBE_MOVER = (*_CAMPOS_DE_ASA[AsaPropia], "texto", "celdas")      # P-527: lo que puede escribir el `mover` de un asa


def _ejes_de_plano(normal):
    n = np.asarray(normal, float)
    n = n / np.linalg.norm(n)
    x = np.array((1.0, 0, 0) if abs(n[0]) < 0.99 else (0, 1.0, 0))
    u = x - n * (x @ n)
    u = u / np.linalg.norm(u)
    return u, np.cross(n, u)


def _medida(asa, x):
    """La medida de un asa propia, validada: un número, o (x, y) si la guía es «plano»."""
    if asa.guia == "plano":
        if isinstance(x, (tuple, list, np.ndarray)) and len(x) == 2:
            return tuple(_numero_de_asa(v) for v in x)
        raise ValueError("en la guía «plano» la medida es (x, y) en mm")
    return _numero_de_asa(x)


def _numero_de_asa(x):
    if isinstance(x, numbers.Real) and not isinstance(x, bool) and math.isfinite(x):
        return float(x)
    raise ValueError(f"se esperaba un número finito, no {x!r}")


def medida_de_asa(asa, clave, valores):
    """Dónde está el asa con esos valores (los evaluados de la tarjeta)."""
    return _medida(asa, asa.donde(dict(valores)) if asa.donde else valores[clave])


def coordenadas_de_asa(asa, ancla, direccion, punto):
    """El `punto` del plano de un asa «plano» o «giro», como (x, y) mm desde el ancla."""
    d = np.asarray(punto, float) - np.asarray(ancla, float)
    u, v = _ejes_de_plano(direccion)
    return float(d @ u), float(d @ v)


def punto_de_asa(asa, ancla, direccion, medida):
    """El punto 3D del asa a esa medida, desde `ancla` y a lo largo (o alrededor) de `direccion`."""
    ancla = np.asarray(ancla, float)
    if asa.guia == "recta":
        d = np.asarray(direccion, float)
        return ancla + d / np.linalg.norm(d) * medida
    u, v = _ejes_de_plano(direccion)
    if asa.guia == "plano":
        return ancla + u * medida[0] + v * medida[1]
    a = math.radians(medida)
    return ancla + asa.radio * (math.cos(a) * u + math.sin(a) * v)


def escrituras_de_asa(asa, clave, medida, valores, campos):
    """{campo: número} al arrastrar el asa hasta `medida`; la usan la ventana y la herramienta para agentes. Aplica los
    topes del asa («recta» y «giro») y solo deja escribir campos de la misma tarjeta: números, enteros, «texto» y «celdas»."""
    medida = _medida(asa, medida)
    if asa.guia != "plano":
        medida = max(asa.minimo, medida) if asa.minimo is not None else medida
        medida = min(asa.maximo, medida) if asa.maximo is not None else medida
    nuevos = asa.mover(medida, dict(valores)) if asa.mover else {clave: medida}
    tipos = {c[0]: c[2] for c in campos}
    if not isinstance(nuevos, dict) or not nuevos:
        raise ValueError("«mover» devuelve {campo: valor}")
    salida = {}
    for k, x in nuevos.items():
        if tipos.get(k) not in _ESCRIBE_MOVER:
            raise ValueError(f"«mover» solo escribe campos numéricos, «entero», «deslizador», «rango», «texto» o «celdas» de la tarjeta, no «{k}»")
        if tipos[k] == "texto":
            if not isinstance(x, str):
                raise ValueError(f"«{k}» es un «texto»: «mover» tiene que devolver un str, no {x!r}")
            salida[k] = x
        elif tipos[k] == "celdas":
            extras = next(partes_campo(c)[3] for c in campos if c[0] == k)
            salida[k] = celdas_validas(x, extras["columnas"], extras["filas"])
        else:
            salida[k] = _escritura_de_campo(tipos[k], partes_campo(next(c for c in campos if c[0] == k))[3], x)
    return salida


def _escritura_de_campo(tipo, extras, x):
    """Lo que `mover` escribe en un campo: un «deslizador» queda dentro de sus topes y con sus decimales; un «rango» es
    [desde, hasta] (desde ≤ hasta), cada uno igual; un «entero», redondeado; el resto, el número."""
    if tipo not in ("deslizador", "rango"):
        x = _numero_de_asa(x)
        return round(x) if tipo == "entero" else x
    decimales = extras.get("decimales", 0)
    if tipo == "rango":
        if not isinstance(x, (tuple, list)) or len(x) != 2:
            raise ValueError("en un «rango», «mover» devuelve [desde, hasta]")
        par = [_escritura_de_campo("deslizador", extras, v) for v in x]
        if par[0] > par[1]:
            raise ValueError("en un «rango», «desde» no pasa de «hasta»")
        return par
    x = min(max(_numero_de_asa(x), extras["minimo"]), extras["maximo"])
    return round(x, decimales) if decimales else int(round(x))


def id_de_tipo(tipo):
    """El id del plugin dueño de `plugin_<id>__<nombre>`: los ids no llevan «__» pero el nombre puede (se corta en el primero)."""
    return tipo.removeprefix("plugin_").partition("__")[0]


def _id_valido(nombre):
    return (isinstance(nombre, str) and _NOMBRE.fullmatch(nombre) is not None
            and "__" not in nombre and not nombre.endswith("_"))


def _entradas():
    yield from ((punto, None) for punto in entry_points(group=GRUPO_ENTRADA))
    yield from sdk_paquetes.entradas_locales(carpeta_datos() / "plugins", GRUPO_ENTRADA, _id_valido)


def instalar_plugin(ruta, nombre=None, *, con_autorizados=True):
    """Guarda un paquete local de confianza, sin activarlo. Con `nombre` (P-450: el plugin que falta a un diseño),
    rechaza el archivo si es de otro plugin. `con_autorizados=False`: un id tildado sin rueda no cuenta como ocupado
    (lo usa `sdk_fabrica`, B-1329)."""
    if "OMNICAD_PLUGINS" in os.environ:
        raise ValueError("La variable OMNICAD_PLUGINS tiene prioridad")
    if nombre is not None and (otro := sdk_paquetes.inspeccionar(Path(ruta), GRUPO_ENTRADA, _id_valido).name) != nombre:
        raise ValueError(f"Ese archivo es el plugin «{otro}», no «{nombre}»")
    from . import sdk_gestor_nativo    # importa este módulo: va acá para no hacer un ciclo
    # Un permiso antiguo para un paquete ausente no debe activar otro recién instalado; un .omplugin ya ocupa su ID.
    return sdk_paquetes.instalar(ruta, carpeta_datos() / "plugins", GRUPO_ENTRADA, _id_valido,
                                 lambda: set(plugins_instalados()) | (set(autorizados()) if con_autorizados else set())
                                 | sdk_gestor_nativo.ids())


def version_de_plugin(nombre):
    """P-450: versión del plugin `nombre` si está activo (Python) o instalado (nativo); None si falta o no la dice."""
    if nombre in CARGADOS:
        return CARGADOS[nombre].version
    from . import sdk_gestor_nativo
    registro = sdk_gestor_nativo.instalados().get(nombre)
    return registro["manifest"].get("version") if registro else None


def plugins_editables():
    """Solo ruedas locales, únicas, desactivadas y no importadas en este proceso."""
    if "OMNICAD_PLUGINS" in os.environ:
        return set()
    entradas = [(p, ruta) for p, ruta in _entradas() if _id_valido(p.name)]
    cantidades = Counter(p.name for p, _ in entradas)
    activos = set(autorizados())
    return {p.name for p, ruta in entradas if ruta is not None and cantidades[p.name] == 1
            and p.name not in activos and p.module.split(".", 1)[0] not in sys.modules}


def actualizar_plugin(nombre, ruta):
    """Reemplaza una rueda local desactivada sin importarla ni autorizarla."""
    if nombre not in plugins_editables():
        raise ValueError("Desactivá el plugin y reiniciá primero")
    return sdk_paquetes.instalar(ruta, carpeta_datos() / "plugins", GRUPO_ENTRADA, _id_valido,
                                 plugins_editables, actualizar=nombre)


def eliminar_plugin(nombre):
    """Elimina únicamente la rueda local desactivada que eligió la persona. Un plugin que se cargó en esta sesión sigue
    con su proceso aparte vivo (y con la rueda abierta): se cierra antes de borrar. True si se borró; False si Windows
    todavía la tiene en uso y queda para el próximo arranque (B-1225)."""
    if nombre not in plugins_editables():
        raise ValueError("Desactivá el plugin y reiniciá primero")
    _cerrar_anfitrion(nombre)
    _olvidar_aislamiento(nombre)
    ruta = carpeta_datos() / "plugins" / f"{nombre}.whl"
    sdk_firmas_whl.ruta_firma(ruta).unlink(missing_ok=True)      # P-516: la firma era de esa rueda
    return sdk_paquetes.borrar_o_diferir(ruta)


def _olvidar_aislamiento(nombre):
    """B-1319: un plugin nuevo con el mismo id no hereda la carpeta de trabajo ni el perfil de Windows del anterior."""
    shutil.rmtree(carpeta_datos() / "plugins_trabajo" / nombre, ignore_errors=True)
    from . import sdk_aislamiento_nativo, sdk_contenedor_windows
    sdk_aislamiento_nativo.olvidar_archivos(nombre)
    sdk_contenedor_windows.borrar_perfil(nombre)


def plugins_instalados():
    """IDs y cantidad de entradas instaladas, sin importar código de plugins."""
    return dict(sorted(Counter(p.name for p, _ruta in _entradas()
                               if _id_valido(p.name)).items()))


def autorizados():
    """Autorización para el próximo arranque; la variable explícita tiene prioridad."""
    if "OMNICAD_PLUGINS" in os.environ:
        nombres = (nombre.strip() for nombre in os.environ["OMNICAD_PLUGINS"].split(","))
        return tuple(dict.fromkeys(nombre for nombre in nombres if nombre))
    try:
        with (carpeta_datos() / "plugins.json").open(encoding="utf-8") as archivo:
            nombres = json.loads(archivo.read(65537))
        if not isinstance(nombres, list) or not all(_id_valido(n) for n in nombres):
            raise ValueError("Lista de plugins inválida")
        return tuple(dict.fromkeys(nombres))
    except FileNotFoundError:
        return ()
    except (OSError, ValueError):
        _LOG.exception("No se pudo leer la lista de plugins")
        return ()


def guardar_autorizados(nombres):
    """Persiste una selección explícita; nunca importa ni ejecuta los paquetes."""
    if "OMNICAD_PLUGINS" in os.environ:
        raise ValueError("La variable OMNICAD_PLUGINS tiene prioridad")
    nombres = tuple(nombres)
    if not all(_id_valido(n) for n in nombres):
        raise ValueError("ID de plugin inválido")
    instalados = plugins_instalados()
    if any(instalados.get(n) != 1 for n in nombres):
        raise ValueError("Plugin ausente o duplicado")
    antes = set(autorizados())
    _escribir_json(carpeta_datos() / "plugins.json", sorted(set(nombres)))
    _aprobar_los_nuevos(nombres, antes)


def _aprobar_los_nuevos(nombres, antes):
    """Tildar un plugin que no estaba tildado lo aprueba con lo que su código declara (también si su rueda cambió: destildar
    y volver a tildar es aprobarlo de nuevo a propósito; el botón «Aprobar…» de su tarjeta hace lo mismo sin destildar). Uno que ya estaba tildado nunca se renueva solo."""
    from . import sdk_aprobaciones
    rutas = {punto.name: ruta for punto, ruta in _entradas() if ruta is not None}
    for nombre in nombres:
        if nombre in rutas:
            if nombre in antes:
                sdk_aprobaciones.aprobar_si_falta(nombre, rutas[nombre])
            else:
                sdk_aprobaciones.aprobar(nombre, rutas[nombre])


def _escribir_json(ruta, datos):
    """Reemplazo atómico: un corte a mitad no deja el archivo a medias."""
    ruta.parent.mkdir(parents=True, exist_ok=True)
    temporal = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=ruta.parent,
                                delete=False) as archivo:
            temporal = Path(archivo.name)
            json.dump(datos, archivo, ensure_ascii=False)
        os.replace(temporal, ruta)
    finally:
        if temporal is not None:
            temporal.unlink(missing_ok=True)


def _version(texto):
    partes = texto.split(".") if isinstance(texto, str) else ()
    if len(partes) != 2 or not all(p.isdigit() for p in partes):
        raise ValueError(f"Versión de SDK inválida: {texto!r} (formato «1.1»)")
    return tuple(int(p) for p in partes)


# P-517 · Lo que ofrece esta OmniCAD (SDK 1.57): nombre de la capacidad → versión del SDK en la que apareció. Un plugin
# que pueda vivir sin algo lo consulta con `ofrece(...)` y se degrada, en vez de exigir `sdk_minimo` y no cargar.
CAPACIDADES = {
    "ubicaciones": "1.6", "herramientas_compuestas": "1.11", "campos_archivo": "1.12", "motor_externo": "1.15",
    "datos_en_archivo": "1.16", "enganches": "1.19", "tarjetas_avanzadas": "1.20", "camara": "1.21",
    "puntero_y_teclado": "1.22", "clic_derecho_y_barras": "1.23", "asas_propias": "1.24",
    "tarjeta_en_manifiesto": "1.30", "herramientas_de_otro_plugin": "1.34", "macros": "1.36",
    "personalizar_interfaz": "1.39", "paneles_vivos": "1.42", "trabajos_largos": "1.43", "carpetas_y_varios": "1.44",
    "previa_aproximada": "1.45", "campo_oculto": "1.46", "capacidades": "1.51", "cuerpo_por_orden": "1.52",
    "geo_cara_chaflan_empalme": "1.53", "preferencias_avanzadas": "1.54",
    "pasos_de_tarjeta": "1.55", "tarjetas_encadenadas": "1.55",
    "topes_ampliados": "1.56", "importar_con_informe": "1.57",
    "exportar_con_opciones": "1.57", "clic_derecho_en_la_interfaz": "1.58",
    "datos_con_formato": "1.59",
    "estilo_visual_de_plugin": "1.60", "visible_si_funcion": "1.61", "grupos_de_tarjeta": "1.62",
    "campos_al_lado": "1.63", "control_desplazado": "1.64", "deslizador_con_tope": "1.65",
    "operaciones_en_seleccion": "1.66", "asa_direccion_de": "1.67", "dibujos_tamano_pantalla": "1.68",
    "geo_rotar_transformar": "1.69", "geo_ruta": "1.70", "geo_dividir_cuerpo": "1.71",
    "previa_en_prueba_de_agente": "1.72", "componentes_y_bocetos_en_seleccion": "1.73",
    "campo_repetible": "1.74", "asa_direccion_calculada": "1.75",
    "estado_previo_en_evento": "1.76", "vista_con_botones_y_pantalla": "1.77",
    "geo_mapa_de_cara": "1.78", "malla_de_campo": "1.79", "mosaico_por_fila": "1.80",
    "color_libre_en_dibujos": "1.81", "dibujos_con_alfa": "1.81", "rotulo_con_letra_y_fondo": "1.81",
    "capas_fijas": "1.81", "trazo_simplificado": "1.81", "rayo_contra_cuerpos": "1.81",
    "guardar_datos_en_gesto": "1.82", "geo_mapa_de_cara_curva": "1.83",
    "valor_inicial_de_preferencia": "1.84", "rayo_con_normal": "1.85",
    "botones_de_texto_y_muestras": "1.85", "guardar_preferencias_propias": "1.85",
    "repetible_con_seleccion": "1.86", "asa_ancla_calculada": "1.87",
    "geo_muestrear_cara": "1.88", "geo_compuesto": "1.88",
    "tarjeta_viva": "1.89",
    "herramientas_de_paso": "1.90", "params_al_abrir": "1.90",
    "copias_con_origen": "1.91",
    "entero_con_expresion": "1.92",
}


def ofrece(capacidad):
    """True si esta OmniCAD tiene la capacidad (`capacidades()` las lista). Un nombre que no conoce da False: así un
    plugin nuevo corre en una OmniCAD vieja sin romperse."""
    desde = CAPACIDADES.get(capacidad)
    return desde is not None and _version(desde) <= _version(VERSION_SDK)


def capacidades():
    """Todas las capacidades que conoce esta OmniCAD, cada una con True o False según este SDK."""
    return {nombre: ofrece(nombre) for nombre in CAPACIDADES}


def _valor_preferencia(defecto, valor, extra=None):
    """El valor convertido al tipo del valor por defecto, o ValueError si no corresponde. `extra`: lo que declaró
    `preferencia(tipo=...)`: una «lista» solo admite sus opciones y una «carpeta» una que exista (o vacío)."""
    if type(defecto) is bool or type(defecto) is str:
        if type(valor) is not type(defecto) or (type(valor) is str and len(valor) > _TOPE_TEXTO):
            raise ValueError
        tipo = (extra or {}).get("tipo")
        if (tipo == "lista" and valor not in extra["opciones"]) or (
                tipo == "carpeta" and valor and not (os.path.isabs(valor) and os.path.isdir(valor))):
            raise ValueError
        return valor
    if type(valor) is bool or not isinstance(valor, (int, float)) or (type(defecto) is int and type(valor) is not int):
        raise ValueError
    if not -_TOPE_NUMERO <= valor <= _TOPE_NUMERO:     # fuera quedan NaN, inf y lo que no entra en un QSpinBox
        raise ValueError
    return type(defecto)(valor)


_TOPE_NUMERO = 1_000_000_000          # una preferencia numérica: finita y dentro de ±1e9
_TOPE_ARCHIVO_PREFERENCIAS = 1 << 20     # el archivo es común a todos los plugins: nadie puede dejarlo ilegible
_TOPE_PREFERENCIAS_PLUGIN = 1 << 16      # y ninguno se lleva más que esto
_TOPE_CLAVES_PREFERENCIAS = 100
_CERROJO_PREFERENCIAS = threading.RLock()


def _leer_preferencias(estricto=False):
    """Todo lo guardado; {} si no hay archivo. Si no se puede leer, {} para mostrar y, con `estricto` (antes de
    escribir), ValueError: reescribirlo borraría las preferencias y los secretos de todos."""
    try:
        with (carpeta_datos() / _PREFERENCIAS).open(encoding="utf-8") as archivo:
            texto = archivo.read(_TOPE_ARCHIVO_PREFERENCIAS + 1)
        if len(texto) <= _TOPE_ARCHIVO_PREFERENCIAS and isinstance(datos := json.loads(texto), dict):
            return datos
        _LOG.error("Las preferencias de plugins pasan el tope o no son un objeto")
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, RecursionError):
        _LOG.exception("No se pudieron leer las preferencias de plugins")
    if estricto:
        raise ValueError("No se pudieron leer las preferencias guardadas: no se cambia nada para no borrarlas")
    return {}


def preferencias_de(nombre, todas=None):
    """{clave: valor} de un plugin cargado: lo guardado si sigue siendo válido, si no el valor por defecto."""
    plugin = _cargado(nombre)
    guardadas = (_leer_preferencias() if todas is None else todas).get(nombre)
    guardadas = guardadas if isinstance(guardadas, dict) else {}
    resultado = {}
    for clave, (_etiqueta, defecto, _ayuda) in plugin._preferencias.items():
        try:
            resultado[clave] = _valor_preferencia(defecto, guardadas[clave], plugin._pref_tipos.get(clave))
        except (KeyError, ValueError):
            resultado[clave] = defecto
    return resultado


def _esperaba(clave, defecto, extra):
    tipo = (extra or {}).get("tipo")
    if tipo == "lista":
        return f"«{clave}» es una de estas opciones: {', '.join(extra['opciones'])}"
    if tipo == "carpeta":
        return f"«{clave}» espera el camino completo de una carpeta que exista (o vacío para ninguna)"
    if tipo == "secreto":     # nunca el valor: ni el nuevo ni el guardado salen en un mensaje
        return f"«{clave}» espera un texto"
    return f"«{clave}» espera {type(defecto).__name__}, como {defecto!r}"


def tipo_preferencia(plugin, clave):
    """«secreto», «lista», «carpeta» o el nombre del tipo del valor por defecto («bool», «int», «float», «str»)."""
    extra = plugin._pref_tipos.get(clave)
    return extra["tipo"] if extra else type(plugin._preferencias[clave][1]).__name__


def guardar_preferencias(nombre, valores):
    """Valida contra lo declarado y guarda; devuelve las preferencias resultantes."""
    plugin = _cargado(nombre)
    if not isinstance(valores, dict):
        raise ValueError("Las preferencias van como {clave: valor}")
    with _CERROJO_PREFERENCIAS:      # leer, cambiar y escribir sin que otro guardado se meta en el medio
        todas = _leer_preferencias(estricto=True)
        nuevas = preferencias_de(nombre, todas)
        for clave, valor in valores.items():
            if clave not in plugin._preferencias:
                raise ValueError(f"El plugin {nombre} no tiene la preferencia «{clave}»; tiene: "
                                 f"{', '.join(plugin._preferencias) or 'ninguna'}")
            defecto, extra = plugin._preferencias[clave][1], plugin._pref_tipos.get(clave)
            if extra and extra["tipo"] == "secreto" and valor == MASCARA_SECRETO:
                continue      # lo que mostraron las pantallas y la API en lugar del secreto: no lo pisa
            try:
                nuevas[clave] = _valor_preferencia(defecto, valor, extra)
            except ValueError:
                raise ValueError(_esperaba(clave, defecto, extra)) from None
        if len(json.dumps(nuevas, indent=2)) > _TOPE_PREFERENCIAS_PLUGIN:
            raise ValueError(f"Las preferencias de {nombre} pasan de {_TOPE_PREFERENCIAS_PLUGIN // 1024} KB")
        if todas.get(nombre) == nuevas:
            return nuevas
        todas[nombre] = nuevas     # shortcut: el secreto queda en texto plano en este archivo de la carpeta del usuario; llavero del sistema si hace falta
        if len(json.dumps(todas, indent=2)) > _TOPE_ARCHIVO_PREFERENCIAS:
            raise ValueError("Las preferencias de todos los plugins pasan de 1 MB: no se guardó")
        _escribir_json(carpeta_datos() / _PREFERENCIAS, todas)
    return nuevas


def _cargado(nombre):
    if nombre not in CARGADOS:
        motivo = ERRORES_CARGA.get(nombre)
        raise ValueError(f"El plugin {nombre} no está activo" + (f": {motivo}" if motivo else ""))
    return CARGADOS[nombre]


def _numeros(version):
    """«1.2.0rc1» → (1, 2, 0): los números del principio; () si no empieza con uno."""
    coincide = _NUMEROS_VERSION.match(version or "")
    return tuple(int(n) for n in coincide.group().split(".")) if coincide else ()


def _es_mas_vieja(version, minima):
    a, b = _numeros(version), _numeros(minima)
    largo = max(len(a), len(b))
    return a + (0,) * (largo - len(a)) < b + (0,) * (largo - len(b))


def _cargar_aislado(nombre, ruta):
    """P-516: un plugin Python de la carpeta de plugins corre en su propio proceso, con los permisos aprobados de esta
    rueda y límites de memoria, CPU y tiempo (`sdk_proceso`). Los entry points de pip siguen en proceso."""
    from . import sdk_aprobaciones, sdk_proceso
    permisos = sdk_aprobaciones.permisos_vigentes(nombre, ruta)
    return sdk_proceso.cargar_aislado(nombre, ruta, permisos, lambda: _preferencias_del_hijo(nombre))


def _preferencias_del_hijo(nombre):
    if nombre in CARGADOS:
        return preferencias_de(nombre)
    guardadas = _leer_preferencias().get(nombre)
    return guardadas if isinstance(guardadas, dict) else {}


def _adelantar_aislados(permitidos, entradas):
    """Cada plugin .whl tarda ~1,7 s en arrancar su proceso (importa OmniCAD): con varios, se lanzan de a 4 a la vez para
    que los tiempos no se sumen. Devuelve {id: futuro}; `_cargar_plugins` recoge cada uno (y su error, si lo hubo)."""
    from concurrent.futures import ThreadPoolExecutor
    nombres = [n for n in permitidos if _id_valido(n) and sum(p.name == n for p, _r in entradas) == 1
               and any(p.name == n and r is not None for p, r in entradas)]
    if len(nombres) < 2:
        return {}
    rutas = {p.name: r for p, r in entradas}
    for n in nombres:
        _cerrar_anfitrion(n)
    pool = ThreadPoolExecutor(max_workers=min(4, os.cpu_count() or 2), thread_name_prefix="plugin-arranque")
    futuros = {n: pool.submit(_cargar_aislado, n, rutas[n]) for n in nombres}
    pool.shutdown(wait=False)
    return futuros


DIFERIR_SIN_MANIFIESTO = False   # B-2155: la ventana lo prende antes de cargar; la CLI, el MCP y las pruebas esperan
PENDIENTES_CARGA = {}            # id → rueda que quedó para después de abrir la ventana (`calentar` y recargar)
TOPE_PRIMER_ARRANQUE = 300.0     # s: recién instalado, el antivirus revisa cada DLL; más que esto es un plugin colgado


def _diferir(permitidos, entradas):
    """B-2155: aparta las ruedas sin manifiesto guardado (primer arranque o recién actualizado), que obligarían a esperar su
    proceso con la portada puesta. Devuelve las que sí se cargan ahora."""
    from . import sdk_aprobaciones, sdk_manifiestos
    for punto, ruta in entradas:
        if ruta is None or punto.name not in permitidos:
            continue
        try:
            if sdk_manifiestos.leer(punto.name, sdk_aprobaciones.huella(ruta)) is None:
                PENDIENTES_CARGA[punto.name] = ruta
        except OSError:
            pass                 # rueda ilegible: que falle por el camino de siempre, con su motivo
    return tuple(n for n in permitidos if n not in PENDIENTES_CARGA)


def calentar(nombre, ruta):
    """B-2155: arranca una vez el plugin apartado, sin registrar nada, para dejar su manifiesto guardado. Sin Qt: se llama
    desde un hilo; después recargar lo registra sin esperar a su proceso. Devuelve los ids que declaró con `requiere`."""
    from . import sdk_aprobaciones, sdk_proceso
    plugin = sdk_proceso.cargar_aislado(nombre, ruta, sdk_aprobaciones.permisos_vigentes(nombre, ruta),
                                        lambda: _preferencias_del_hijo(nombre), TOPE_PRIMER_ARRANQUE)
    plugin._anfitrion.cerrar()
    return tuple(plugin._requiere)


def botones(nombre):
    """B-2155: lo que la cinta necesita de los botones de un plugin ya registrado, para ponerlos en gris antes de cargarlo."""
    salida = {}
    for clave, (clase, _campos, icono, ayuda) in COMANDOS_VISUALES.items():
        if not clave.startswith(f"plugin_{nombre}__"):
            continue
        dato = {"titulo": clase.ETIQUETA, "ayuda": ayuda}
        if isinstance(icono, str):
            dato["icono"] = icono
        else:
            dato["png"] = base64.b64encode(icono).decode("ascii")
        if clave in UBICACIONES:
            donde, contextos = UBICACIONES[clave]
            dato["donde"], dato["contextos"] = donde, list(contextos)
        salida[clave] = dato
    return salida


def _guardar_botones(nombre):
    try:
        _escribir_json(carpeta_datos() / "botones" / f"{nombre}.json", botones(nombre))
    except (OSError, TypeError, ValueError):
        _LOG.warning("No se pudieron guardar los botones de %s", nombre, exc_info=True)


def poner_en_espera(nombre):
    """B-2155: anota en la cinta los botones de un plugin pendiente (los de la última vez o, recién instalado, los que trae
    OmniCAD para los de fábrica) y los devuelve como {clave: (título, ícono)}. Recargar los reemplaza por los de verdad."""
    try:
        try:
            datos = json.loads((carpeta_datos() / "botones" / f"{nombre}.json").read_text(encoding="utf-8"))
        except FileNotFoundError:
            datos = json.loads((RECURSOS / "botones_de_fabrica.json").read_text(encoding="utf-8")).get(nombre, {})
        puestos = {}
        for clave, dato in datos.items():
            if not clave.startswith(f"plugin_{nombre}__"):
                continue
            icono = dato["icono"] if "icono" in dato else base64.b64decode(dato["png"])
            COMANDOS_VISUALES[clave] = (SimpleNamespace(ETIQUETA=str(dato["titulo"])), (), icono, str(dato["ayuda"]))
            if "donde" in dato:
                UBICACIONES[clave] = (dato["donde"], tuple(dato["contextos"]))
            puestos[clave] = (str(dato["titulo"]), icono)
        return puestos
    except (OSError, ValueError, KeyError, TypeError, AttributeError):     # archivo roto: sin botones grises, nada más
        _LOG.warning("No se pudieron leer los botones de %s", nombre, exc_info=True)
        return {}


def _cerrar_anfitrion(nombre):
    """Cierra el proceso de la versión que se va a reemplazar (recarga) o que no llegó a registrarse."""
    anterior = CARGADOS.get(nombre)
    host = getattr(anterior, "_anfitrion", None)
    if host is not None:
        host.cerrar()


def _metadatos_de_paquete(punto, ruta):
    """(versión, resumen) del paquete del plugin, leídos de su METADATA sin importarlo; None donde no se pueden leer."""
    try:
        if ruta is None:
            dist = punto.dist
            return dist.version, dist.metadata.get("Summary")
        with ZipFile(ruta) as zip_:
            meta = next(n for n in zip_.namelist() if n.count("/") == 1 and n.endswith(".dist-info/METADATA"))
            with zip_.open(meta) as archivo:      # solo la cabecera: el archivo es de otro
                cabecera = Parser().parsestr(archivo.read(_TOPE_CABECERA).decode("utf-8", "replace"), headersonly=True)
        return cabecera["Version"], cabecera["Summary"]
    except Exception:    # noqa: BLE001 — sin versión, solo falla quien pide una mínima
        return None, None


def _version_de_paquete(punto, ruta):
    """Versión del paquete del plugin (METADATA de la rueda o del paquete instalado); None si no se puede leer."""
    return _metadatos_de_paquete(punto, ruta)[0]


def detalles_plugins():
    """{id: {version, descripcion, icono}} de los plugins Python instalados, de su METADATA y sin importar su código
    (P-492); `icono` es ('png' | 'svg', bytes) o None (P-494)."""
    from . import sdk_iconos
    detalles = {}
    for punto, ruta in _entradas():
        if _id_valido(punto.name):
            version, resumen = _metadatos_de_paquete(punto, ruta)
            detalles[punto.name] = {"version": version, "descripcion": " ".join((resumen or "").split())[:_TOPE_RESUMEN],
                                    "icono": sdk_iconos.de_rueda(punto, ruta)}
    return detalles


def _comprobar_dependencia(nombre, minima):
    """SDK 1.34: ValueError con qué hacer si el plugin `nombre` no está activo o es más viejo que `minima`."""
    if nombre not in CARGADOS:
        motivo = ERRORES_CARGA.get(nombre)
        raise ValueError(f"Necesita el plugin «{nombre}»" + (f", que no cargó: {motivo}" if motivo else
                                                           ": instalalo y activalo en Archivo › Administrar plugins"))
    version = CARGADOS[nombre].version
    if minima is not None and (version is None or _es_mas_vieja(version, minima)):
        raise ValueError(f"Necesita el plugin «{nombre}» {minima} o más nuevo; tiene {version or 'una versión sin leer'}")


def _validar_requiere(plugin, nombre, catalogo):
    """Al cargar: cada plugin que necesita está activo, es lo bastante nuevo y tiene las herramientas que usa."""
    for dependencia, (herramientas, minima) in plugin._requiere.items():
        if dependencia == nombre:
            raise ValueError("Un plugin no puede necesitarse a sí mismo")
        _comprobar_dependencia(dependencia, minima)
        for herramienta in herramientas:
            if f"plugin_{dependencia}__{herramienta}" not in catalogo:
                raise ValueError(f"El plugin «{dependencia}» no tiene la herramienta «{herramienta}»")


def _con_dependencias_primero(preparados):
    """Los IDs a cargar con lo que necesitan antes (el orden de la lista autorizada es alfabético). Un ciclo no se
    carga: cada uno queda en ERRORES_CARGA con el camino."""
    orden, ciclos = [], set()

    def visitar(nombre, camino):
        if nombre in orden or nombre in ciclos:
            return
        if nombre in camino:
            miembros = camino[camino.index(nombre):]
            for miembro in miembros:
                ciclos.add(miembro)
                ERRORES_CARGA[miembro] = "Dependencia circular: " + " → ".join((*miembros, nombre))
            return
        for dependencia in preparados[nombre][0]._requiere:
            if dependencia in preparados:
                visitar(dependencia, [*camino, nombre])
        if nombre not in ciclos:
            orden.append(nombre)

    for nombre in preparados:
        visitar(nombre, [])
    return orden


def emitir(evento, doc, detalle, solo=None):
    """Avisa a los plugins (a `solo`, si se nombra uno). Un manejador que falla se anota y nunca corta la operación
    de OmniCAD."""
    manejadores = _MANEJADORES.get(evento)
    if not manejadores:
        return
    from .nucleo import aislado
    if aislado.EN_HIJO:   # el proceso aparte recalcula; el aviso ya lo da la ventana o la sesión
        return
    for nombre, funcion in list(manejadores):
        if solo is not None and nombre != solo:
            continue
        try:
            with en_evento(nombre, evento):
                funcion(doc, detalle)
        except Exception:
            _LOG.exception("El plugin %s falló en el evento %s", nombre, evento)


def migrar_datos_del_documento(doc, solo=None):
    """SDK 1.59: pasa los datos que cada plugin cargado guardó en `doc` al formato actual de ese plugin
    (`Plugin.datos_version`), con sus `@migrar_datos` encadenadas y en un solo paso de deshacer por plugin. Corre al
    abrir un archivo, antes del evento `documento_abierto`, y con `migrate_plugin_data`. Devuelve
    {plugin: {"from", "to", "state": "migrated" | "newer" | "error", "message"}}; lo que ya está al día no figura.
    Un plugin que falla o que es más viejo que el archivo no toca nada y no corta nada."""
    from .nucleo import aislado
    resultado = {}
    if aislado.EN_HIJO:
        return resultado
    for nombre in sorted(doc.datos_plugins):
        plugin = CARGADOS.get(nombre)
        if plugin is None or solo not in (None, nombre):
            continue
        actual, meta = doc.formato_de_datos_de_plugin(nombre), plugin._datos_version
        if actual == meta:
            continue
        info = {"from": actual, "to": actual}
        resultado[nombre] = info
        if actual > meta:
            info.update(state="newer", message=f"Los datos de «{nombre}» están en el formato {actual} y este plugin llega "
                                               f"al {meta}: se dejaron como estaban. Actualizá el plugin.")
            continue
        pasos, cadena, v = {d: (h, f) for d, h, f in plugin._migraciones}, [], actual
        while v < meta and v in pasos:
            v, funcion = pasos[v]
            cadena.append(funcion)
        if v != meta:
            info.update(state="error", message=f"«{nombre}» no sabe pasar sus datos del formato {v} al {meta}: falta su migración.")
            continue

        def pasar(datos, cuerpo, cadena=cadena):
            for funcion in cadena:
                datos = funcion(datos, cuerpo)
            return datos

        try:
            doc.migrar_datos_de_plugin(nombre, pasar, meta)
        except Exception as e:      # un plugin ajeno: la migración falló y el archivo queda como estaba
            _LOG.exception("El plugin %s falló al migrar sus datos", nombre)
            info.update(state="error", message=f"La migración de los datos de «{nombre}» falló: {e}")
        else:
            info.update(to=meta, state="migrated")
    return resultado


def avisos_de_apertura(hechos):
    """P-535: lo que `migrar_datos_del_documento` hizo al abrir, como avisos de 1 renglón para la persona:
    (lo que cambió el archivo y hay que guardar, lo que se dejó como estaba)."""
    cambios = [f"⚠ «{n}»: datos pasados al formato {i['to']}. Guardá el archivo." for n, i in hechos.items()
               if i["state"] == "migrated"]
    iguales = [f"⚠ «{n}» es más viejo que el archivo: actualizalo." if i["state"] == "newer"
               else f"⚠ «{n}» no pudo pasar sus datos: quedan como estaban." for n, i in hechos.items()
               if i["state"] != "migrated"]
    return cambios, iguales


def fijar_datos(doc, plugin, datos, cuerpo=None):
    """Guarda los datos de `plugin` en `doc` con el formato actual del plugin si está cargado (antes pasa lo viejo que
    hubiera, para no mezclar dos formatos). `ValueError` si los datos guardados son de un formato más nuevo o no se
    pudieron migrar."""
    cargado = CARGADOS.get(plugin)
    if cargado is None:
        return doc.fijar_datos_de_plugin(plugin, datos, cuerpo)
    malo = migrar_datos_del_documento(doc, solo=plugin).get(plugin)
    if malo and malo["state"] != "migrated":
        raise ValueError(malo["message"])
    return doc.fijar_datos_de_plugin(plugin, datos, cuerpo, cargado._datos_version)


def latido(doc, forzar=False, ahora=None):
    """Corre los `@plugin.temporizador(segundos)` que ya les toca (todos con `forzar`); devuelve cuántos corrieron. La
    ventana lo llama cada segundo; un agente, con la herramienta fire_plugin_timers. El primer latido arranca el reloj
    de cada uno: nada corre en el mismo instante en que se carga."""
    from .nucleo import aislado
    if aislado.EN_HIJO:
        return 0
    ahora = time.monotonic() if ahora is None else ahora
    corridos = 0
    for evento in [e for e in _MANEJADORES if e.startswith("temporizador:")]:
        segundos = float(evento.split(":", 1)[1])
        for nombre, funcion in list(_MANEJADORES[evento]):
            clave = (evento, nombre, id(funcion))
            if not forzar and ahora - _ULTIMO_TEMPORIZADOR.setdefault(clave, ahora) < segundos:
                continue
            _ULTIMO_TEMPORIZADOR[clave] = ahora
            corridos += 1
            try:
                with en_evento(nombre, evento):
                    funcion(doc, None)
            except Exception:
                _LOG.exception("El plugin %s falló en el temporizador de %s s", nombre, evento.split(":", 1)[1])
    return corridos


def partes_campo(campo):
    """(clave, etiqueta, tipo, extras) de un campo de 3 o 4 elementos."""
    return (*campo[:3], dict(campo[3]) if len(campo) == 4 else {})


def pasos_de(campos):
    """SDK 1.55: [(nombre del paso, [claves de sus campos])] en el orden en que aparecen, o [] si la tarjeta no lleva pasos
    (extra «paso» de cada campo). Los campos «oculto» no están en ningún paso."""
    pasos = {}
    for clave, _etiqueta, _tipo, extras in map(partes_campo, campos):
        if "paso" in extras:
            pasos.setdefault(extras["paso"], []).append(clave)
    return list(pasos.items())


def _campos_visibles(campos, valores):
    """Claves de los campos que se ven con estos valores (extra «visible_si»): cada condición mira un campo anterior,
    que además tiene que estar a la vista. Desde SDK 1.61 la condición también puede ser una función
    `visible_si(valores) -> bool` (las selecciones llegan como hits de la tarjeta o como refs ya guardadas)."""
    a_la_vista = set()
    for clave, _etiqueta, _tipo, extras in map(partes_campo, campos):
        condicion = extras.get("visible_si")
        if callable(condicion):
            try:
                visible = bool(condicion(valores))
            except Exception:      # una función de plugin que falla solo oculta su campo
                visible = False
            if visible:
                a_la_vista.add(clave)
        elif all(k in a_la_vista and valores.get(k) in (v if isinstance(v, (tuple, list)) else (v,))
                 for k, v in (condicion or {}).items()):
            a_la_vista.add(clave)
    return a_la_vista


def motivos_deshabilitado(campos, valores):
    """{clave: motivo} de los campos que se ven en gris con estos valores (extra «habilitado_si»): la condición mira un
    campo anterior, que además tiene que estar a la vista y habilitado."""
    visibles, grises = _campos_visibles(campos, valores), {}
    for clave, _etiqueta, _tipo, extras in map(partes_campo, campos):
        if not all(k in visibles and k not in grises and valores.get(k) in (v if isinstance(v, (tuple, list)) else (v,))
                   for k, v in extras.get("habilitado_si", {}).items()):
            grises[clave] = extras["motivo"]
    return grises


def _campos_activos(campos, valores):
    """Claves de los campos que cuentan: a la vista y sin gris. Los demás corren con su valor de fábrica."""
    return _campos_visibles(campos, valores) - motivos_deshabilitado(campos, valores).keys()


def _ruta_de_archivo(valor, modo, etiqueta):
    """La ruta lista para usar de un campo «archivo»: completa y que existe («guardar»: que exista su carpeta). Si no,
    ValueError en un renglón."""
    if not valor:
        raise ValueError(f"Elegí {'una carpeta' if modo == 'carpeta' else 'un archivo'}: {etiqueta}")
    try:
        ruta = Path(valor).expanduser()
        if not ruta.is_absolute():
            raise ValueError(f"{etiqueta}: poné la ruta completa")
        if modo == "carpeta":
            existe = ruta.is_dir()
        else:
            existe = ruta.is_file() if modo in ("abrir", "varios") else ruta.parent.is_dir() and not ruta.is_dir()
    except (OSError, RuntimeError) as exc:      # nombre demasiado largo, «~» sin carpeta personal
        raise ValueError(f"{etiqueta}: esa ruta no sirve") from exc
    if not existe:
        raise ValueError(f"{etiqueta}: {'esa carpeta' if modo in ('carpeta', 'guardar') else 'ese archivo'} no existe")
    return str(ruta)


TOPE_VARIOS = 200     # archivos de un campo «varios» y de un recorrido de documentos


def _rutas_de_archivos(valor, etiqueta):
    """Las rutas de un campo «varios»: una lista de archivos que existen, hasta TOPE_VARIOS. ValueError en un renglón."""
    if not isinstance(valor, (list, tuple)) or not all(isinstance(r, str) for r in valor):
        raise ValueError(f"{etiqueta}: una lista de rutas de archivos")
    if len(valor) > TOPE_VARIOS:
        raise ValueError(f"{etiqueta}: hasta {TOPE_VARIOS} archivos")
    return [_ruta_de_archivo(r, "varios", etiqueta) for r in valor]


# P-424: rutas de campos «archivo» elegidas en esta PC (a mano o por un agente). Un paso que trae otra, porque vino con
# el diseño, no se calcula: el plugin no la lee ni se consulta (una ruta de red ya filtra al preguntar si existe).
def _lista_permitidos():
    return Path(os.environ.get("OMNICAD_ARCHIVOS_PERMITIDOS") or carpeta_datos() / "plugins_archivos.json")


def _permitidos():
    try:
        datos = json.loads(_lista_permitidos().read_text(encoding="utf-8"))
    except (OSError, ValueError):     # sin lista o rota: nada permitido
        return []
    return datos if isinstance(datos, list) else []


def _clave_ruta(ruta):
    return os.path.normcase(os.path.normpath(ruta))     # solo texto: no toca el disco ni la red


def _archivo_permitido(ruta):
    return isinstance(ruta, str) and ruta != "" and _clave_ruta(ruta) in _permitidos()


# B-1320: la ruta que pasa un plugin no la eligió la persona: no entra a la lista (que es una sola para todos los plugins).
_DESDE_PLUGIN = contextvars.ContextVar("desde_plugin", default=False)


def _permitir_archivo(ruta):
    if _DESDE_PLUGIN.get():
        return
    clave = _clave_ruta(ruta)
    try:
        _escribir_json(_lista_permitidos(), [*[r for r in _permitidos() if r != clave][-999:], clave])
    except OSError:
        _LOG.exception("No se pudo anotar el archivo elegido")


def _contenedor():
    """El módulo que abre archivos al plugin confinado, o None si no hay confinamiento (macOS, Windows sin AppContainer)."""
    if sys.platform not in ("win32", "linux"):
        return None
    from . import sdk_aislamiento_nativo as aislamiento
    if sys.platform == "linux":       # B-2109
        return aislamiento
    if not aislamiento.usa_appcontainer():
        return None
    from . import sdk_contenedor_windows as contenedor
    return contenedor


def abrir_para_vista(ruta, plugin=None):
    """P-551: la persona acaba de elegir `ruta` en el diálogo de un campo «archivo» (su consentimiento, igual que Aceptar):
    se le abre al plugin confinado, solo para leer, para que su `vista` la lea antes de Aceptar. Solo ese archivo y solo
    si ya quedó en la lista de elegidos; crear uno nuevo para guardar sigue siendo al Aceptar."""
    if (contenedor := _contenedor()) is not None and _archivo_permitido(ruta):
        try:
            contenedor.permitir_archivo(ruta, False, plugin)
        except OSError:
            _LOG.exception("No se pudo abrir al plugin el archivo elegido")


def _abrir_elegidos(campos, valores, plugin=None):
    """B-1220: el sistema confina a los plugins y no los deja leer ni escribir lo de la persona. Lo que ella eligió en
    un campo «archivo» (el filtro es el mismo de siempre: `_archivo_permitido`) se le abre a él, ese archivo y no su
    carpeta; las carpetas no se abren. Un archivo nuevo para guardar se crea vacío: devuelve los que creó, para
    borrarlos si la acción falla."""
    creados = []
    # B-2118: una ruta que pasa un plugin (a la acción de otro) no la eligió la persona para ese: no se le abre nada nuevo.
    # shortcut: en Windows, un pedido así tampoco reabre uno que otro programa volvió a guardar (hay que elegirlo de nuevo).
    if _DESDE_PLUGIN.get() or (contenedor := _contenedor()) is None:
        return creados
    for campo in campos:
        clave, _etiqueta, tipo, extras = partes_campo(campo)
        modo = extras.get("modo")
        elegido = valores.get(clave) if tipo == "archivo" and modo != "carpeta" else None
        for ruta in elegido if isinstance(elegido, list) else [elegido]:
            if isinstance(ruta, str) and _archivo_permitido(ruta):
                try:
                    if contenedor.permitir_archivo(ruta, modo == "guardar", plugin):
                        creados.append(ruta)
                except OSError:
                    _LOG.exception("No se pudo abrir al plugin el archivo elegido")
    return creados


def _campos_archivo(tipo):
    if tipo == "derivacion":     # B-1109: lee el proyecto de origen como un plugin lee su archivo
        return ["archivo"]
    declarado = COMANDOS_VISUALES.get(tipo)
    return [c[0] for c in declarado[1] if c[2] == "archivo"] if declarado else []


def paso_lee_archivo(tipo, params, nivel=0):
    """B-1320: ¿este paso lee un archivo de la persona? Sí si un campo «archivo» viene lleno; `insertar_diseno` además
    recalcula la receta que lleva adentro, y ahí puede ir una derivación (se mira hasta 8 niveles; más hondo, sí)."""
    if not isinstance(tipo, str) or not isinstance(params, dict):
        return False
    if any(params.get(c) for c in _campos_archivo(tipo)):
        return True
    receta = params.get("receta") if tipo == "insertar_diseno" else None
    pasos = receta.get("operaciones") if isinstance(receta, dict) else None
    if not isinstance(pasos, list):
        return False
    return nivel >= 8 or any(isinstance(o, dict) and paso_lee_archivo(o.get("tipo"), o.get("params"), nivel + 1)
                             for o in pasos)


def _permitir_archivos(tipo, params):
    """Las rutas que alguien pasó en la llamada (agente, CLI) quedan elegidas."""
    for clave in _campos_archivo(tipo):
        for ruta in params.get(clave) if isinstance(params.get(clave), list) else [params.get(clave)]:
            if isinstance(ruta, str) and ruta:
                _permitir_archivo(ruta)


def recorrer_documentos(origen, funcion, guardar=False, patron="*.omnicad"):
    """P-507: abre uno por uno los documentos de `origen` (una carpeta, o una lista de rutas) y llama
    `funcion(sesion, ruta)` con una sesión propia: el diseño abierto en la ventana no se toca. Con `guardar=True`
    guarda cada documento en su mismo archivo. Uno que falla no frena a los demás. Devuelve, por documento,
    {"path", "ok", "result"} o {"path", "ok": False, "error"}; hasta TOPE_VARIOS documentos (si hay más, un último renglón lo avisa)."""
    return _recorrer(_rutas_de_origen(origen, patron), funcion, guardar, _abrir_sesion, _guardar_sesion, _cerrar_sesion)


_TOPE_PREGUNTA = {"texto": 200, "opciones": 6, "opcion": 40}


def _validar_pregunta(texto, opciones, defecto):
    """Los argumentos de `preguntar`, comprobados igual en OmniCAD y en el plugin aislado. Devuelve (texto, [opciones])."""
    if not isinstance(texto, str) or not texto.strip() or len(texto) > _TOPE_PREGUNTA["texto"]:
        raise ValueError(f"preguntar: el texto va de 1 a {_TOPE_PREGUNTA['texto']} letras")
    if (not isinstance(opciones, (list, tuple)) or not 2 <= len(opciones) <= _TOPE_PREGUNTA["opciones"]
            or not all(isinstance(o, str) and 1 <= len(o) <= _TOPE_PREGUNTA["opcion"] for o in opciones)
            or len(set(opciones)) != len(opciones)):
        raise ValueError(f"preguntar: de 2 a {_TOPE_PREGUNTA['opciones']} opciones distintas, de hasta "
                         f"{_TOPE_PREGUNTA['opcion']} letras cada una")
    if defecto is not None and defecto not in opciones:
        raise ValueError("preguntar: el valor por defecto tiene que ser una de las opciones")
    return texto.strip(), list(opciones)


def preguntar(sesion, texto, opciones=("Sí", "No"), defecto=None):
    """SDK 1.49: le pregunta algo a la persona en mitad de una acción (confirmar, elegir una de 2 a 6 opciones) y
    devuelve la opción elegida (`str`), o `None` si cerró el cuadro sin elegir. Sin persona (MCP, CLI, trabajos): usa lo
    que el agente dejó con `answer_plugin_questions` para ESA pregunta; si no, `defecto` (y lo anota en los avisos); si
    tampoco hay, falla con NEEDS_ANSWER diciendo qué se preguntó, para que el agente conteste y repita."""
    from .api.errores import error
    texto, opciones = _validar_pregunta(texto, opciones, defecto)
    previas = getattr(sesion, "respuestas_plugins", None) or {}
    if texto in previas:
        if previas[texto] not in opciones:
            raise error("INVALID_ARGUMENTS", f"La respuesta guardada para «{texto}» no es una de {opciones}.",
                        "Volvé a dejarla con answer_plugin_questions.")
        return previas[texto]
    preguntador = getattr(sesion, "preguntar_al_usuario", None)
    if preguntador is not None:
        return preguntador(texto, opciones, defecto)
    if defecto is None:
        raise error("NEEDS_ANSWER", f"El plugin pregunta «{texto}» y nadie puede contestar ahora. Opciones: {opciones}.")
    sesion.avisar(f"Pregunta sin persona: «{texto}» → «{defecto}» (por defecto)")
    return defecto


def _rutas_de_origen(origen, patron="*.omnicad"):
    """Las rutas a recorrer: los archivos de una carpeta que existe (ordenados) o la lista tal cual."""
    if isinstance(origen, (str, Path)):
        carpeta = Path(origen).expanduser()
        if not carpeta.is_absolute() or not carpeta.is_dir():
            raise ValueError("Elegí una carpeta que exista (ruta completa)")
        return sorted(str(r) for r in carpeta.glob(patron) if r.is_file())
    return [str(r) for r in origen]


def _abrir_sesion(ruta):
    from .api.sesion import Sesion
    sesion = Sesion()
    try:
        sesion.abrir(ruta)
    except BaseException:
        sesion.doc.cerrar()
        raise
    return sesion


def _guardar_sesion(sesion):
    sesion.guardar(sobrescribir=True)


def _cerrar_sesion(sesion):
    sesion.doc.cerrar()


def _recorrer(rutas, funcion, guardar, abrir, guardar_sesion, cerrar):
    """El recorrido de `recorrer_documentos`; el plugin aislado le pasa `abrir`, `guardar_sesion` y `cerrar` que
    piden todo a OmniCAD (las sesiones viven allá)."""
    from .api.errores import ErrorAPI
    resultados = []
    for ruta in rutas[:TOPE_VARIOS]:
        sesion = None
        try:
            sesion = abrir(ruta)
            resultado = funcion(sesion, ruta)
            if guardar:
                guardar_sesion(sesion)
            resultados.append({"path": ruta, "ok": True, "result": resultado})
        except Exception as exc:      # un documento roto o una falla del plugin no corta el recorrido
            mensaje = exc.mensaje if isinstance(exc, ErrorAPI) else (str(exc) or type(exc).__name__)
            resultados.append({"path": ruta, "ok": False, "error": mensaje[:200]})
        finally:
            if sesion is not None:
                cerrar(sesion)
    if len(rutas) > TOPE_VARIOS:         # que no quede callado: la carpeta tenía más
        resultados.append({"path": "", "ok": False, "error": f"Solo se recorrieron los primeros {TOPE_VARIOS} "
                           f"documentos (hay {len(rutas)})."})
    return resultados


def _aviso_de_ruta(ruta):
    """El renglón que frena la lectura de una ruta que nadie eligió en esta PC; None si puede leerse (o está vacía)."""
    if ruta in ("", None) or _archivo_permitido(ruta):
        return None
    nombre = str(ruta).replace("\\", "/").rsplit("/", 1)[-1]      # también las rutas de Windows vistas desde Linux
    nombre = nombre if len(nombre) <= 16 else nombre[:15] + "…"
    return f"No se leyó «{nombre}»: vino con el diseño, elegilo."


def _aviso_de_archivos(op):
    """El renglón que frena un paso con una ruta que nadie eligió en esta PC; None si puede calcularse."""
    for clave in _campos_archivo(op.TIPO):
        if aviso := _aviso_de_ruta(op.p.get(clave)):
            return aviso
    return None


def _nota_campo(tipo, extras):
    """Qué espera un campo, para un agente (MCP y CLI)."""
    nota = "/".join(tipo) if isinstance(tipo, (tuple, list)) else tipo
    if tipo == "opciones":
        nota += ": " + " | ".join(extras["opciones"])
    elif tipo == "color":
        nota += " «#rrggbb»"
    elif tipo == "deslizador":
        nota += f": {'número' if extras.get('decimales') else 'entero'} de {extras['minimo']} a {extras['maximo']}"
    elif tipo == "archivo":
        modo = extras.get("modo")
        nota += ": " + {"guardar": "ruta completa donde guardar", "carpeta": "ruta completa de una carpeta que existe",
                        "varios": f"lista de rutas completas de archivos que existen (hasta {TOPE_VARIOS})"
                        }.get(modo, "ruta completa de un archivo que existe")
    elif tipo == "celdas":
        nota += (f" [[columna, fila], …]: las celdas elegidas de una rejilla de {extras['columnas']} × {extras['filas']}, "
                 f"desde [0, 0] hasta [{extras['columnas'] - 1}, {extras['filas'] - 1}]")
    elif tipo == "repetible":
        nota += (f" [fila, …]: de {extras.get('minimo', 0)} a {extras.get('maximo', 8)} filas, cada una un objeto con "
                 + ", ".join(f"{c[0]} ({_nota_campo(c[2], partes_campo(c)[3])})" for c in extras["campos"]))
    elif tipo in _SUBTIPOS_SELECCION:
        nota += ": la referencia guardada, como la muestra get_timeline" + ("" if extras.get("opcional") else " (obligatoria)")
    elif tipo == "rango":
        nota += f" [desde, hasta]: {'números' if extras.get('decimales') else 'enteros'} de {extras['minimo']} a " \
                f"{extras['maximo']}"
    if modo := extras.get("ampliar"):
        nota += f"; en la ventana un clic elige {_AMPLIAR[modo][0]} (acá, la forma corta con \"expand\": \"{_AMPLIAR[modo][1]}\")"
    if extras.get("oculto"):
        nota += "; oculto en la tarjeta (lo escriben las asas, los botones de la vista y los eventos)"
    if condicion := extras.get("visible_si"):
        nota += "; solo si " + _texto_condicion(condicion)
    if condicion := extras.get("habilitado_si"):
        nota += f"; habilitado solo si {_texto_condicion(condicion)} (si no: {extras['motivo']})"
    return nota


def _texto_condicion(condicion):
    if callable(condicion):       # SDK 1.61: la condición es una función del plugin; no se puede mostrar como texto
        return "lo permiten los demás valores (la decide el plugin)"
    return " y ".join(f"{k} = {v!r}" for k, v in condicion.items())


def _nota_de_tarjeta(tipo_operacion, clave):
    """`_nota_campo` de un parámetro cuya tarjeta pide un formato propio; None si no hace falta."""
    for campo in (COMANDOS_VISUALES.get(tipo_operacion) or (None, ()))[1]:
        nombre, _etiqueta, tipo, extras = partes_campo(campo)
        if nombre == clave and (tipo in ("archivo", "color", "deslizador", "rango", "celdas", "repetible")
                                or {"visible_si", "habilitado_si", "ampliar", "iconos", "oculto"} & extras.keys()):
            return _nota_campo(tipo, extras)
    return None


def asas_de(campos):
    """[(clave, asa)] de los campos de una tarjeta; un campo puede llevar varias (SDK 1.24)."""
    return tuple((c[0], asa) for c in campos if len(c) == 4 and "asa" in c[3]
                 for asa in (c[3]["asa"] if isinstance(c[3]["asa"], tuple) else (c[3]["asa"],)))


def asas_declaradas(tipo_operacion):
    """Las asas de la tarjeta de un plugin, como `asas_de`; () si no tiene."""
    return asas_de((COMANDOS_VISUALES.get(tipo_operacion) or (None, ()))[1])


def _es_numero(x):
    return type(x) in (int, float) and math.isfinite(x)


def _es_punto(x):
    return isinstance(x, (tuple, list)) and len(x) == 3 and all(map(_es_numero, x))


def _validar_asa(donde, asa, tipo, campos):
    """El descriptor entero, al cargar: un dato mal puesto no llega a la vista."""
    if type(asa) not in _CAMPOS_DE_ASA:
        raise ValueError(f"{donde}: «asa» es sdk.{', sdk.'.join(c.__name__ for c in _CAMPOS_DE_ASA)}")
    if tipo not in _CAMPOS_DE_ASA[type(asa)]:
        raise ValueError(f"{donde}: {type(asa).__name__} va en un campo «{'» o «'.join(_CAMPOS_DE_ASA[type(asa)])}»")
    datos = asdict(asa)
    elegida = isinstance(asa.ancla, str)
    if callable(asa.ancla):                                  # SDK 1.87: el plugin calcula el punto con los valores de la tarjeta
        if getattr(asa, "sobre_resultado", False):
            raise ValueError(f"{donde}: «sobre_resultado» no va con un «ancla» calculada")
    elif not (any(c[0] == asa.ancla and tipos_seleccion(c[2]) for c in campos) if elegida else _es_punto(asa.ancla)):
        raise ValueError(f"{donde}: «ancla» es un campo de selección de la tarjeta, un punto (x, y, z) o una función")
    for nombre in ("direccion", "eje"):
        valor = datos.get(nombre, (0, 0, 1))
        if nombre == "direccion" and callable(valor):          # SDK 1.75: sale de los valores de la tarjeta
            if not isinstance(asa, AsaPropia) or asa.direccion_de is not None:
                raise ValueError(f"{donde}: una «direccion» calculada solo va en un sdk.AsaPropia y sin «direccion_de»")
            continue
        if not (elegida and valor in ("normal", "eje") or _es_punto(valor) and any(valor)):
            raise ValueError(f"{donde}: «{nombre}» es «normal» o «eje» (con el ancla en una selección) o un vector "
                             "(x, y, z) no nulo")
    if datos.get("inicio") is not None and not _es_punto(datos["inicio"]):
        raise ValueError(f"{donde}: «inicio» es un vector (x, y, z) o None")
    if not _es_numero(datos.get("factor", 1)) or not datos.get("factor", 1):
        raise ValueError(f"{donde}: «factor» es un número distinto de 0")
    minimo, maximo = datos.get("minimo"), datos.get("maximo")
    sin_tope = None if isinstance(asa, Angulo) else (None,)      # el arco necesita sus dos topes
    if "minimo" in datos and not all(_es_numero(x) or sin_tope and x is None for x in (minimo, maximo)):
        raise ValueError(f"{donde}: «minimo» y «maximo» son números")
    if minimo is not None and maximo is not None and minimo >= maximo:
        raise ValueError(f"{donde}: «minimo» tiene que ser menor que «maximo»")
    tipos = {c[0]: c[2] for c in campos}
    if isinstance(asa, Triada):
        if any(tipos.get(k) != "longitud" for k in (asa.y, asa.z)):
            raise ValueError(f"{donde}: «y» y «z» son campos «longitud» de la tarjeta")
        if not isinstance(asa.giros, (tuple, list)) or len(asa.giros) not in (0, 3) \
                or any(tipos.get(k) != "angulo" for k in asa.giros):
            raise ValueError(f"{donde}: «giros» son tres campos «angulo» de la tarjeta, o ()")
    if isinstance(asa, Flecha) and not isinstance(asa.sobre_resultado, bool):
        raise ValueError(f"{donde}: «sobre_resultado» es True o False")
    if isinstance(asa, AsaPropia):
        if asa.enganche and not (asa.guia == "plano"
                                 and any(c[0] == asa.enganche and tipos_seleccion(c[2]) for c in campos)):
            raise ValueError(f"{donde}: «enganche» es un campo de selección de la tarjeta y pide la guía «plano»")
        if asa.guia not in GUIAS_DE_ASA:
            raise ValueError(f"{donde}: «guia» es {', '.join(GUIAS_DE_ASA)}")
        if asa.direccion_de is not None and not any(
                c[0] == asa.direccion_de and tipos_seleccion(c[2]) for c in campos):
            raise ValueError(f"{donde}: «direccion_de» es un campo de selección de la tarjeta")
        if any(x is not None and not callable(x) for x in (asa.donde, asa.mover, asa.dibujos)):
            raise ValueError(f"{donde}: «donde», «mover» y «dibujos» son funciones o None")
        if tipo == "rango" and not (asa.donde and asa.mover):
            raise ValueError(f"{donde}: en un campo «rango» el asa pide «donde» (devuelve la medida) y «mover» "
                             "(devuelve {campo: [desde, hasta]})")
        if asa.guia == "plano" and not (asa.donde and asa.mover and minimo is None is maximo):
            raise ValueError(f"{donde}: la guía «plano» pide «donde» y «mover», y no usa «minimo» ni «maximo»")
        if not (_es_numero(asa.radio) and asa.radio > 0 and _es_numero(asa.agarre) and 0 < asa.agarre <= 60):
            raise ValueError(f"{donde}: «radio» es mayor que 0 mm y «agarre» va de 0 a 60 px")


def tipos_seleccion(tipo):
    """(tipos de geometría, ¿varios?) de un tipo de campo de selección: uno ("perfil", "perfiles") o varios a la vez en
    una tupla (("perfil", "cara_plana")), todos en singular o todos en plural. None si no es de selección."""
    nombres = tipo if isinstance(tipo, (tuple, list)) else (tipo,)
    if not nombres or not all(isinstance(n, str) for n in nombres):
        return None
    if all(n in REFERENCIAS_VISUALES for n in nombres):
        return tuple(nombres), False
    if all(n in SELECCIONES_MULTIPLES for n in nombres):
        return tuple(SELECCIONES_MULTIPLES[n] for n in nombres), True
    return None


def nombre_seleccion(tipos):
    """«un perfil o una cara plana»."""
    return " o ".join(_NOMBRES_SELECCION[t] for t in tipos)


def _es_del_tipo(entidad, ref, tipo):
    """La misma regla con la que el visor deja elegir, sobre la referencia ya resuelta."""
    if tipo == "operacion":
        return entidad.tipo == "operacion"
    if tipo == "cara_plana":
        return entidad.tipo == "cara" and entidad.plano is not None
    if tipo == "plano":
        return entidad.tipo == "plano" or entidad.tipo == "cara" and entidad.plano is not None
    if tipo == "eje":     # eje, arista o línea rectas, o la cara de un cilindro o cono
        return (entidad.eje is not None
                or entidad.tipo == "cara" and ref["firma"]["geom"] in ("cilindro", "cono"))
    if tipo == "punto":   # punto, punto de boceto o vértice
        return entidad.punto is not None
    return entidad.tipo == tipo


def sellar_curvas(valor, estado):
    """Anota en cada curva de boceto elegida cuántas veces se partió. Si después se parte, `resolver_seleccion` pide
    elegirla de nuevo en vez de quedarse con el tramo que conservó el número. La anotación que ya está no se pisa."""
    if isinstance(valor, list):
        return [sellar_curvas(v, estado) for v in valor]
    if isinstance(valor, dict) and valor.get("tipo") == "curva_boceto" and "partida" not in valor:
        br = estado.bocetos.get(valor.get("boceto"))
        if br is not None:
            return dict(valor, partida=br.boceto.partidas.get(valor.get("curva"), 0))
    return valor


def curvas_para_editar(refs, estado):
    """Lo que vuelve a un campo al editar el paso: sin la anotación (queda igual a lo que da un clic, que así la saca)
    y sin las curvas que se partieron, que hay que elegir otra vez."""
    return [{k: v for k, v in r.items() if k != "partida"} for r in refs
            if "partida" not in r or sellar_curvas({k: v for k, v in r.items() if k != "partida"}, estado) == r]


def resolver_seleccion(valor, estado, tipo):
    """Para `ejecutar`: las entidades (`.forma`, `.plano`, `.eje`, `.punto`) de lo que guardó un campo de selección,
    en su orden. `tipo`: el mismo que se declaró en la tarjeta. Una referencia borrada, de otro tipo o que ya no se
    sabe cuál es, es un `ErrorOperacion`: nunca se toma otra en su lugar."""
    from .timeline import entidades as ent
    from .timeline.operaciones import ErrorOperacion

    seleccion = tipos_seleccion(tipo)
    if seleccion is None:
        raise ValueError(f"{tipo!r} no es un tipo de selección")
    tipos, varios = seleccion
    refs = valor if isinstance(valor, list) else [] if valor in (None, "") else [valor]
    if "cuerpo" in tipos:     # los campos «cuerpo» y «cuerpos» guardan el id solo
        refs = [{"tipo": "cuerpo", "cuerpo": r} if isinstance(r, str) else r for r in refs]
    refs, avisos = ent.perfiles_al_dia(refs, estado)          # H2: una letra que cambió no vale por otra
    if avisos:
        raise ErrorOperacion(avisos[0])
    unicas = [r for i, r in enumerate(refs) if r not in refs[:i]]
    if not unicas:
        raise ErrorOperacion(f"Elegí {nombre_seleccion(tipos)}")
    if not varios and len(unicas) > 1:
        raise ErrorOperacion(f"Elegí solo {nombre_seleccion(tipos)}")
    try:
        salida = ent.resolver_todas(unicas, estado)
    except ent.ErrorReferencia as exc:
        raise ErrorOperacion(str(exc)) from exc
    if len(salida) != len(unicas):
        raise ErrorOperacion("Dos elegidos son hoy el mismo: volvé a elegirlos")
    for ref, entidad in zip(unicas, salida, strict=True):
        if not any(_es_del_tipo(entidad, ref, t) for t in tipos):
            raise ErrorOperacion(f"Se esperaba {nombre_seleccion(tipos)}")
        if ref["tipo"] in ("cara", "arista", "vertice") and ent.dudosa(ref, entidad, estado):
            raise ErrorOperacion("La pieza cambió y no sé cuál era: volvé a elegir")
        if "partida" in ref and ref["partida"] != entidad.boceto.boceto.partidas.get(ref["curva"], 0):
            raise ErrorOperacion("La curva se partió: volvé a elegirla")
        if entidad.tipo == "perfil":
            # El resolvedor nativo re-vincula por parecido y solo lo anota en el registro: acá es un error.
            if entidad.forma is None or not set(ref["firma"]) <= entidad.perfil.firma:
                raise ErrorOperacion("El perfil cambió en el boceto: volvé a elegirlo")
            if ref.get("centroide") is None and sum(p.firma == entidad.perfil.firma for p in entidad.boceto.perfiles) > 1:
                raise ErrorOperacion("Hay varios perfiles iguales: volvé a elegirlo")
    return salida


def rearmar_referencia(ref, estado):
    """`ref` (arista o cara) rearmada sobre el modelo de `estado`: un clic en la vista previa trae la firma de la
    previa y el paso, al ejecutarse sobre el modelo, no la encuentra. Si no se puede rearmar, queda igual."""
    if not isinstance(ref, dict) or ref.get("tipo") not in ("arista", "cara") or ref.get("cuerpo") not in estado.cuerpos:
        return ref
    from .nucleo import referencias as refs
    from .timeline import entidades as ent
    from .timeline.operaciones import ErrorOperacion

    try:
        sub = ent.resolver_todas([ref], estado)[0].forma
        return refs.referencia(ref["cuerpo"], sub, estado.cuerpos[ref["cuerpo"]].forma)
    except (ErrorOperacion, KeyError, IndexError):
        return ref


def ampliar_seleccion(ref, estado, modo):
    """Lo que entra al elegir `ref` en un campo con «ampliar» (y la forma corta con "expand" de MCP y CLI): su cadena
    tangente («cadena»: aristas, caras o curvas de boceto) o todas las aristas o caras del mismo cuerpo que son del mismo
    tipo de geometría y además, con «radio» o «tamaño», de igual radio o de igual largo o área. Lo tocado va primero,
    rearmado sobre `estado` (un clic en la vista previa trae otra firma); [ref] si no hay con qué ampliar."""
    tipo = ref.get("tipo")
    if tipo == "curva_boceto" and modo == "cadena":
        from .restricciones.auto_candidatos import cadena_tangente_de
        br = estado.bocetos.get(ref.get("boceto"))
        cadena = cadena_tangente_de(br.boceto, ref["curva"], incluir_construccion=False) if br else []
        otras = [{"tipo": tipo, "boceto": ref["boceto"], "curva": c} for c in cadena if c != ref["curva"]]
        return [ref, *otras]
    if tipo not in ("arista", "cara"):
        return [ref]
    from .nucleo import referencias as refs
    from .nucleo import solidos_modificar as sm
    from .timeline import entidades as ent

    sub = ent.resolver_todas([ref], estado)[0].forma
    forma = estado.cuerpos[ref["cuerpo"]].forma
    if modo == "cadena":
        grupo = sm.aristas_cadena_tangente(forma, sub) if tipo == "arista" else sm.caras_en_cadena(forma, [sub])
    else:
        firma = refs.firma_arista if tipo == "arista" else refs.firma_cara
        mia = firma(sub)
        medida = {"tipo": None, "radio": "radio", "tamaño": "largo" if tipo == "arista" else "area"}[modo]

        def igual(f):
            if f["geom"] != mia["geom"] or medida and (medida not in f or medida not in mia):
                return False
            return medida is None or math.isclose(f[medida], mia[medida], rel_tol=1e-4, abs_tol=1e-6)

        grupo = [s for s in refs.subformas(forma, tipo)       # una arista degenerada (el polo de una esfera) no cuenta
                 if not (tipo == "arista" and refs.es_degenerada(s)) and igual(firma(s))]
    # shortcut: una referencia por elemento y resolverlas crece al cuadrado (600 aristas ≈ 1,5 s); mapa compartido si molesta
    return [refs.referencia(ref["cuerpo"], s, forma) for s in (sub, *(s for s in grupo if not s.IsSame(sub)))]


def resolver_perfiles(valor, estado):
    """Para `ejecutar`: (caras, plano) de uno o varios perfiles del MISMO boceto (campo «perfil» o «perfiles»).
    `caras` son caras de OpenCascade y `plano.normal` la normal del boceto (hacia donde se extruye)."""
    from .timeline.operaciones import ErrorOperacion

    entidades = resolver_seleccion(valor, estado, "perfiles")
    if len({e.boceto.op_id for e in entidades}) > 1:
        raise ErrorOperacion("Los perfiles tienen que ser del mismo boceto")
    return [e.forma for e in entidades], entidades[0].plano


def seleccion_declarada(tipo_operacion, clave):
    """El tipo de selección con el que la tarjeta de un plugin declaró `clave`; None si no hay."""
    for campo in (COMANDOS_VISUALES.get(tipo_operacion) or (None, ()))[1]:
        if campo[0] == clave and tipos_seleccion(campo[2]):
            return campo[2]
    return None


def celdas_validas(valor, columnas, filas):
    """SDK 1.40, campo «celdas»: las celdas elegidas como las guarda el paso, ordenadas y sin repetir: [[columna, fila], …]
    contando desde 0. Lanza ValueError (en español) si algo no es una celda de la rejilla; sirve en `ejecutar` y `pasos`
    para validar lo que llega por MCP o CLI."""
    if not isinstance(valor, (list, tuple)) or not all(
            isinstance(c, (list, tuple)) and len(c) == 2 and all(type(n) is int for n in c) for c in valor):
        raise ValueError("Las celdas son una lista de [columna, fila], con números enteros")
    if fuera := next((c for c in valor if not (0 <= c[0] < columnas and 0 <= c[1] < filas)), None):
        raise ValueError(f"La celda {list(fuera)} está fuera de la rejilla de {columnas} × {filas} (se cuenta desde 0)")
    return sorted([c, f] for c, f in set(map(tuple, valor)))


def _sub_ok(c, x):
    """¿`x` es un valor válido del subcampo `c` de un campo «repetible»?"""
    _clave, _etiqueta, tipo, extras = partes_campo(c)
    if tipo in _TIPOS_EXPRESION:
        return type(x) in (str, int, float) and (x != "" if isinstance(x, str) else True)
    if tipo == "entero":
        return type(x) is int and extras.get("minimo", 0) <= x <= extras.get("maximo", 100000)
    if tipo == "casilla":
        return type(x) is bool
    if tipo == "texto":
        return isinstance(x, str) and len(x) <= 200
    if tipo in _SUBTIPOS_SELECCION:         # la referencia guardada (la que muestra get_timeline); sin elegir solo si es opcional
        return x is None and bool(extras.get("opcional")) or isinstance(x, dict) and isinstance(x.get("tipo"), str)
    return isinstance(x, str) and x in extras["opciones"]          # «opciones»


def nueva_fila(extras):
    """La fila nueva de un campo «repetible»: el «defecto» de cada subcampo."""
    return {c[0]: partes_campo(c)[3]["defecto"] for c in extras["campos"]}


def repetible_valido(valor, extras):
    """SDK 1.74, campo «repetible»: las filas como las guarda el paso, [{subcampo: valor}, …] (una copia). Lanza ValueError
    (en español) si hay más o menos filas que el tope, si una fila no es exactamente un objeto con sus subcampos o si algún
    valor no corresponde a su tipo; sirve en `ejecutar` para validar lo que llega por MCP o CLI. Las expresiones llegan
    como se escribieron: evaluá cada una con `ctx.evaluar`."""
    campos = extras["campos"]
    minimo, maximo = extras.get("minimo", 0), extras.get("maximo", 8)
    if not isinstance(valor, (list, tuple)) or not minimo <= len(valor) <= maximo:
        raise ValueError(f"Van de {minimo} a {maximo} filas")
    salida = []
    for i, fila in enumerate(valor, 1):
        claves = [c[0] for c in campos]
        if not isinstance(fila, dict) or set(fila) != set(claves):
            raise ValueError(f"La fila {i} es un objeto con {', '.join(claves)}")
        if malo := next((c for c in campos if not _sub_ok(c, fila[c[0]])), None):
            if malo[2] in _SUBTIPOS_SELECCION and fila[malo[0]] is None:
                raise ValueError(f"La fila {i}: elegí {_NOMBRES_SELECCION[malo[2]]} en «{malo[1]}»")
            raise ValueError(f"La fila {i}: valor inválido en «{malo[1]}» ({malo[0]}): {fila[malo[0]]!r}")
        salida.append(deepcopy({k: fila[k] for k in claves}))
    return salida


def repetible_evaluado(valor, extras, evaluar):
    """Las filas de un «repetible» como las recibe la `vista` o un evento del plugin: sus longitudes, ángulos y escalares ya
    en mm y grados con `evaluar(expresión, "longitud" | "angulo" | "escalar")` (None donde no vale)."""
    unidades = {c[0]: c[2] for c in extras["campos"] if c[2] in _TIPOS_EXPRESION}
    return [{k: evaluar(v, unidades[k]) if k in unidades else v for k, v in fila.items()} for fila in valor]


def es_valor_plano(tipo_operacion, clave):
    """¿La tarjeta de un plugin declaró `clave` como «rango» ([desde, hasta]) o «celdas»? Son números, no referencias."""
    return any(c[0] == clave and c[2] in ("rango", "celdas", "repetible") for c in (COMANDOS_VISUALES.get(tipo_operacion) or (None, ()))[1])


class _Panel:
    """Lo que la tarjeta y los catálogos necesitan de un panel declarado (ocupa el lugar de la clase de operación)."""

    def __init__(self, titulo, funcion):
        self.ETIQUETA, self.funcion = titulo, funcion


class Plugin:
    """Declara herramientas y operaciones antes de registrarlas en OmniCAD."""

    def __init__(self, version_api: int, *, sdk_minimo=None, descripcion=""):
        if sdk_minimo is not None:
            _version(sdk_minimo)
        if not isinstance(descripcion, str):
            raise ValueError("La descripción del plugin es un texto")
        self.version_api, self.sdk_minimo, self.descripcion = version_api, sdk_minimo, descripcion.strip()
        self.id = None          # lo pone OmniCAD al cargarlo
        self.version = None     # la del paquete (pyproject.toml); la lee OmniCAD al cargarlo
        self._requiere = {}     # id del plugin → (herramientas que usa, versión mínima o None)
        self._herramientas = {}
        self._operaciones = []
        self._comandos = {}
        self._siguientes = {}   # SDK 1.55: clase de comando → comando (clase o TIPO) que se abre al aceptarlo
        self._paneles = {}
        self._barras = {}
        self._contextos = {}   # panel o acción → contexto declarado
        self._acciones = {}
        self._vivas = {}         # SDK 1.89: nombre → botones de las acciones con la tarjeta viva
        self._trabajos = {}      # SDK 1.43: nombre → título de las acciones que lanzan un trabajo largo
        self._bocetos = {}
        self._vistas = {}      # nombre de acción o clase → función
        self._ubicaciones = {}
        self._temas = {}       # nombre → (título, base, colores)
        self._menus = {}       # nombre → (título, pestaña, grupo, herramientas)
        self._clic_derecho = {}   # herramienta → lugares
        self._estilos = {}        # SDK 1.60: nombre → (título, params del estilo visual)
        self._datos_version = 1   # SDK 1.59: número de formato de los datos que este plugin guarda en el archivo
        self._migraciones = []    # SDK 1.59: (formato de origen, formato de destino, función)
        self._iconos = {}      # nombre → (título, {clave de comando de fábrica: ícono})
        self._eventos = []
        self._preferencias = {}
        self._pref_tipos = {}    # SDK 1.54: clave → {"tipo": "secreto"|"lista"|"carpeta", "opciones": [...]} (solo las que no son simples)
        self._formatos = {}

    @property
    def preferencias(self):
        """{clave: valor}: lo que guardó la persona o el valor por defecto (antes de cargar, los valores por defecto)."""
        if self.id in CARGADOS:
            return preferencias_de(self.id)
        return {clave: defecto for clave, (_e, defecto, _a) in self._preferencias.items()}

    def guardar_preferencias(self, valores):
        """SDK 1.85: guarda opciones propias ya declaradas (p. ej. lo último que se eligió); devuelve las resultantes."""
        return guardar_preferencias(self._id_cargado(), valores)

    def preferencia(self, clave, etiqueta, defecto, *, ayuda="", tipo=None, opciones=None):
        """Declara una opción persistente (bool, int, float o str) que se edita en Archivo › Administrar plugins › Preferencias
        y con `set_plugin_settings`. SDK 1.54, `tipo` (el valor por defecto es siempre un `str`): «secreto» (clave o
        token: se escribe tapado y nunca se muestra en la API; el plugin lo lee igual con `preferencias`), «lista»
        (una de `opciones`, hasta 50 textos; el valor por defecto es una de ellas) o «carpeta» (una carpeta que exista;
        vacío = ninguna)."""
        if not _id_valido(clave) or clave in self._preferencias:
            raise ValueError(f"Clave de preferencia inválida o repetida: {clave!r}")
        if type(defecto) in (int, float) and not -_TOPE_NUMERO <= defecto <= _TOPE_NUMERO:
            raise ValueError(f"Preferencia «{clave}»: el valor por defecto tiene que ser finito y estar entre ±1e9")
        if len(self._preferencias) >= _TOPE_CLAVES_PREFERENCIAS:
            raise ValueError(f"Un plugin declara como mucho {_TOPE_CLAVES_PREFERENCIAS} preferencias")
        if type(defecto) not in (bool, int, float, str) or not isinstance(etiqueta, str) or not etiqueta.strip():
            raise ValueError(f"Preferencia «{clave}»: falta la etiqueta o el valor no es bool, int, float ni str")
        if not isinstance(ayuda, str):
            raise ValueError(f"Preferencia «{clave}»: la ayuda es un texto")
        if tipo is not None:
            if tipo not in TIPOS_PREFERENCIA or type(defecto) is not str:
                raise ValueError(f"Preferencia «{clave}»: `tipo` es {', '.join(TIPOS_PREFERENCIA)} y su valor por defecto un texto")
            extra = {"tipo": tipo}
            if tipo == "lista":
                if (not isinstance(opciones, (list, tuple)) or not 1 <= len(opciones) <= _TOPE_OPCIONES_PREFERENCIA
                        or not all(isinstance(o, str) and 0 < len(o) <= _TOPE_TEXTO for o in opciones)
                        or len(set(opciones)) != len(opciones) or defecto not in opciones):
                    raise ValueError(f"Preferencia «{clave}»: `opciones` son de 1 a {_TOPE_OPCIONES_PREFERENCIA} textos "
                                     "distintos y el valor por defecto es uno de ellos")
                extra["opciones"] = list(opciones)
            elif opciones is not None:
                raise ValueError(f"Preferencia «{clave}»: `opciones` solo va con tipo «lista»")
            if tipo == "carpeta" and defecto:
                raise ValueError(f"Preferencia «{clave}»: el valor por defecto de una carpeta es vacío")
            self._pref_tipos[clave] = extra
        elif opciones is not None:
            raise ValueError(f"Preferencia «{clave}»: `opciones` solo va con tipo «lista»")
        self._preferencias[clave] = (etiqueta.strip(), defecto, ayuda)

    def evento(self, nombre):
        """Declara `funcion(doc, detalle)` para un evento de `EVENTOS` (detalle según el evento: la tabla de
        docs/plugins/README.md › «Eventos»)."""
        if nombre not in EVENTOS:
            raise ValueError(f"Evento desconocido {nombre!r}; eventos: {', '.join(EVENTOS)}")

        def declarar(funcion):
            if not callable(funcion):
                raise ValueError("El manejador del evento debe ser una función")
            self._eventos.append((nombre, funcion))
            return funcion

        return declarar

    def temporizador(self, segundos):
        """SDK 1.48: declara `funcion(doc, None)`, que corre cada `segundos` (de 1 a 86400) mientras OmniCAD está abierto,
        también sin diseño (`doc` puede ser un diseño vacío). Para tareas cortas: corre en el hilo de la ventana."""
        if isinstance(segundos, bool) or not isinstance(segundos, (int, float)) \
                or not _TOPE_TEMPORIZADOR[0] <= segundos <= _TOPE_TEMPORIZADOR[1]:
            raise ValueError(f"temporizador: los segundos van de {_TOPE_TEMPORIZADOR[0]} a {_TOPE_TEMPORIZADOR[1]}")

        def declarar(funcion):
            if not callable(funcion):
                raise ValueError("El manejador del temporizador debe ser una función")
            self._eventos.append((f"temporizador:{segundos:g}", funcion))
            return funcion

        return declarar

    def panel(self, nombre, titulo, *, icono="caja", ayuda, contexto=()):
        """Declara `funcion(sesion)`: un panel en la cinta y la herramienta MCP/CLI con su nombre. Devuelve un texto o,
        desde SDK 1.23, una lista de textos, `sdk.Tabla`, `sdk.Grafico` y `sdk.Imagen`. `contexto` (SDK 1.23): al
        elegir qué sale en el clic derecho, como en `comando`.

        SDK 1.42: el panel también puede devolver `sdk.Boton(texto, accion)` y `sdk.Tabla(..., al_elegir=accion)`, que
        corren una `@plugin.accion` del mismo plugin (un paso de deshacer); después el panel se vuelve a calcular, y
        también cuando cambia el diseño. Un agente llama a esa acción como herramienta."""
        if not _id_valido(nombre) or nombre in self._paneles:
            raise ValueError(f"Nombre de panel inválido o repetido: {nombre!r}")

        def declarar(funcion):
            self._paneles[nombre] = (titulo, funcion, icono, ayuda)
            self._contextos[nombre] = contexto
            return funcion

        return declarar

    def boceto(self, nombre, titulo, campos=(), *, puntos=2, icono="caja", ayuda, valores=None, asas=None):
        """Declara `funcion(trazo, puntos, valores)`: una herramienta de boceto. Se usa con el mouse dentro del boceto
        (con el mismo enganche y vista previa que las nativas) y es la herramienta MCP/CLI `plugin_<id>__<nombre>`.

        `puntos`: cuántos clics pide; None, los que se quieran (Enter o doble clic termina); 0, actúa sobre lo elegido
        (`trazo.elegidos`). `campos`: (clave, etiqueta, tipo[, extras]) de tipo longitud, angulo, escalar, entero,
        casilla u opciones, con su valor en `valores`. `trazo` (`sdk.Trazo`) crea geometría, restricciones y cotas;
        si la función falla, el boceto queda como estaba. SDK 1.19: `trazo.candidato(punto)` dice a qué engancha
        (y si es persistente) y `trazo.enganchar(punto)` da el id de un punto atado ahí.

        SDK 1.24: con `asas` (una tupla de `sdk.AsaBoceto`, puede ser vacía) el comando queda en vista previa después
        de los clics: los puntos puestos y las asas se arrastran, y Enter o doble clic lo confirma."""
        if not _id_valido(nombre) or nombre in self._bocetos:
            raise ValueError(f"Nombre de comando de boceto inválido o repetido: {nombre!r}")
        if puntos is not None and (type(puntos) is not int or not 0 <= puntos <= 20):
            raise ValueError("«puntos» es un número de 0 a 20, o None")

        def declarar(funcion):
            self._bocetos[nombre] = (titulo, funcion, tuple(tuple(c) for c in campos), dict(valores or {}), puntos,
                                     icono, ayuda, asas)
            return funcion

        return declarar

    def mostrar(self, doc, nombre, dibujos, fija=False):
        """Deja a la vista en `doc` la capa `nombre` con estos dibujos (`sdk.Polilinea`, `sdk.Medida`…); con () la
        quita. No es geometría: no se elige ni se guarda con el diseño. SDK 1.81: con `fija=True` la capa sigue aunque
        cambie el diseño (anotaciones); se quita con () o al desactivar o desinstalar el plugin. «✕ Quitar dibujos» no la toca."""
        if self.id is None:
            raise ValueError("`mostrar` se usa con el plugin ya cargado (desde una herramienta, un evento…)")
        if not _id_valido(nombre):
            raise ValueError(f"Nombre de capa inválido: {nombre!r}")
        propias = f"plugin_{self.id}__"
        usadas = {n for n in sdk_vista.capas(doc) if n.startswith(propias)}
        if len(usadas | {propias + nombre}) > _TOPE_CAPAS:
            raise ValueError(f"Hasta {_TOPE_CAPAS} capas por plugin")
        sdk_vista.poner_capa(doc, propias + nombre, dibujos, fija)

    def barra(self, nombre, titulo, botones, *, icono="caja", ayuda):
        """SDK 1.23: una barra de botones sobre la vista. `botones`: hasta 12 nombres: acciones o paneles de este
        plugin, tipos de sus operaciones o claves de comandos nativos («extruir»). Se cierra con su ✕ y se vuelve a
        abrir desde UTILIDADES › COMPLEMENTOS; para los agentes es la herramienta `plugin_<id>__<nombre>`."""
        if not _id_valido(nombre) or nombre in self._barras:
            raise ValueError(f"Nombre de barra inválido o repetido: {nombre!r}")
        self._barras[nombre] = (titulo, botones, icono, ayuda)

    def accion(self, nombre, titulo, campos=(), *, icono="caja", ayuda, valores=None, vista=None, contexto=None,
               viva=False, botones=()):
        """Declara `funcion(sesion, valores)`: un botón con tarjeta que NO crea un paso de timeline y usa las
        herramientas de la app con `sdk.llamar`; todo queda en un solo paso de deshacer. También es la herramienta
        MCP/CLI `plugin_<id>__<nombre>`. `campos` como en `comando` (sin asas) y `valores`: {clave: valor de fábrica}
        de los campos que no son de selección. `vista` y `contexto` (SDK 1.23): como en `comando`.
        `viva` (SDK 1.89): la tarjeta queda abierta; la función corre al abrirla y con cada cambio, cada vez es su propio
        paso de deshacer, y abajo hay un solo «Cerrar». `botones` ((clave, texto), solo con `viva`) van dentro de la
        tarjeta: la función recibe la clave tocada en `valores["boton"]` ("" si fue un campo). La clave «deshacer» la
        atiende la app (deshace lo hecho desde que se abrió) sin llamar a la función."""
        if not _id_valido(nombre) or nombre in self._acciones:
            raise ValueError(f"Nombre de acción inválido o repetido: {nombre!r}")
        botones = tuple(tuple(b) for b in botones)
        if botones and not viva:
            raise ValueError(f"Acción «{nombre}»: «botones» necesita «viva=True»")
        if not _botones_validos(botones):
            raise ValueError(f"Acción «{nombre}»: hasta 6 botones (clave sin repetir, texto de hasta 30 letras)")
        if viva and any(c[0] == "boton" for c in campos):
            raise ValueError(f"Acción «{nombre}»: con «viva», ningún campo puede llamarse «boton»")

        def declarar(funcion):
            self._acciones[nombre] = (titulo, funcion, tuple(tuple(c) for c in campos), icono, ayuda,
                                      dict(valores or {}))
            if viva:
                self._vivas[nombre] = botones
            if vista is not None:
                self._vistas[nombre] = vista
            self._contextos[nombre] = contexto
            return funcion

        return declarar

    def trabajo(self, nombre, titulo, campos=(), *, icono="caja", ayuda, valores=None):
        """SDK 1.43: un trabajo largo con avance y cancelar. Como `accion` (botón con tarjeta, herramienta MCP/CLI
        `plugin_<id>__<nombre>`), pero la función es `funcion(trabajo, valores)`, corre en un hilo SIN sesión ni
        documento y devuelve un dict (hasta 1 MiB de JSON). Dentro, `trabajo.avance(fraccion, texto)` dice cómo va
        (0 a 1) y corta si la persona canceló; `trabajo.cancelado` lo mira sin cortar. Lanzarlo devuelve {"job": id}:
        `get_plugin_job` da el avance y el resultado, `cancel_plugin_job` lo cancela. Aplicarlo al diseño es otra
        `@plugin.accion`. Los campos no pueden ser de selección: el diseño no es seguro entre hilos."""
        if any(tipos_seleccion(c[2]) or c[2] == "cuerpo" for c in campos):
            raise ValueError(f"Trabajo «{nombre}»: no corre sobre el diseño, sus campos no pueden ser de selección")

        def declarar(funcion):
            def lanzar(sesion, v):
                t = sdk_trabajos.iniciar(self._id_cargado(), nombre, titulo, funcion, v)
                return {"job": t.id, "state": t.estado}

            self.accion(nombre, titulo, campos, icono=icono, ayuda=ayuda, valores=valores)(lanzar)
            self._trabajos[nombre] = titulo
            return funcion

        return declarar

    @staticmethod
    def _doc_y_cuerpo(sesion, cuerpo):
        """(`documento`, `cuerpo` por id) de una sesión o de un documento de evento: `datos`/`guardar_datos` comparten
        esta resolución sesión-o-documento (con documento, `cuerpo` ya es el id)."""
        doc = getattr(sesion, "doc", sesion)
        if cuerpo is not None and doc is not sesion:
            cuerpo = sesion.cuerpo(cuerpo).id
        return doc, cuerpo

    def datos(self, sesion, cuerpo=None):
        """SDK 1.16: lo que este plugin guardó dentro del archivo, en el documento o en un cuerpo (id o nombre); {} si
        no guardó nada. Es una copia: cambiarla no guarda (para eso, `guardar_datos`). `sesion` puede ser también el
        documento que recibe un evento; ahí `cuerpo` es el id."""
        doc, cuerpo = self._doc_y_cuerpo(sesion, cuerpo)
        return doc.datos_de_plugin(self._id_cargado(), cuerpo)

    def guardar_datos(self, sesion, datos, cuerpo=None):
        """SDK 1.16: reemplaza lo que este plugin tiene guardado en el documento o en el cuerpo `cuerpo` (id o nombre);
        `{}` lo borra. `datos`: un dict que entre en JSON, de hasta 1 MiB. Es un paso de deshacer, viaja con el archivo
        y se conserva aunque el plugin no esté. Se usa en herramientas y acciones, nunca en `ejecutar`. `sesion` puede
        ser también el documento que recibe un evento (como en `datos`); ahí `cuerpo` es el id, y cada guardado es un
        paso de deshacer: sirve al terminar un gesto (p. ej. el `soltar` de un trazo), no en cada `arrastrar`. SDK
        1.82: con el documento solo vale desde los eventos `puntero` y `tecla`; desde otro (`paso_agregado`,
        `documento_abierto`, `cambio_deshecho`…) falla con `ValueError`, porque ahí el guardado suma un paso de deshacer
        de más, deja el archivo recién abierto como modificado o pierde el rehacer."""
        doc, cuerpo = self._doc_y_cuerpo(sesion, cuerpo)
        evento = _ULTIMO_EVENTO.get(self._id_cargado())
        if doc is sesion and evento is not None and evento not in EVENTOS_DE_GESTO:
            raise ValueError(f"Con el documento solo se guarda al terminar un gesto (puntero o tecla), no desde «{evento}».")
        fijar_datos(doc, self._id_cargado(), datos, cuerpo)

    def datos_version(self, numero):
        """SDK 1.59: el número de formato (entero desde 1) con que este plugin guarda sus datos en el archivo. Se anota
        junto a los datos; un archivo sin número se lee como formato 1. Al abrir un archivo con datos de un formato más
        viejo, OmniCAD los pasa a este con las `@plugin.migrar_datos` en un solo paso de deshacer. Sin declararlo es 1."""
        if not isinstance(numero, int) or isinstance(numero, bool) or numero < 1:
            raise ValueError(f"datos_version: un entero desde 1, llegó {numero!r}")
        self._datos_version = numero

    def migrar_datos(self, desde, hasta):
        """SDK 1.59: declara `funcion(datos, cuerpo)` que pasa los datos guardados del formato `desde` al `hasta` (las
        dos, enteros con `desde < hasta`). `datos` es una copia de lo guardado en el documento (`cuerpo` es None) o en un
        cuerpo (`cuerpo` es su id) y devuelve el dict nuevo. Se encadenan: 1→2 y 2→3 llevan un archivo viejo al 3. Si
        una falla no se cambia nada y `migrate_plugin_data` dice por qué. Hay que cubrir cada formato hasta
        `datos_version`, o el plugin no carga."""
        if any(not isinstance(n, int) or isinstance(n, bool) or n < 1 for n in (desde, hasta)) or hasta <= desde:
            raise ValueError(f"migrar_datos: dos enteros desde 1 con desde < hasta, llegó ({desde!r}, {hasta!r})")
        if any(d == desde for d, _h, _f in self._migraciones):
            raise ValueError(f"migrar_datos: ya hay una migración desde el formato {desde}")

        def declarar(funcion):
            if not callable(funcion):
                raise ValueError("migrar_datos: la migración debe ser una función")
            self._migraciones.append((desde, hasta, funcion))
            return funcion

        return declarar

    def _id_cargado(self):
        if self.id is None:
            raise ValueError("El plugin todavía no está cargado: no tiene datos")
        return self.id

    def requiere(self, plugin, herramientas, *, version_minima=None):
        """SDK 1.34: declara que este plugin usa estas herramientas (nombres cortos, sin `plugin_<id>__`) de otro
        plugin, con `version_minima` («1.2») si hace falta. Al cargar se comprueba que el otro esté activo, sea esa
        versión o más nueva y tenga esas herramientas; si no, este plugin no carga y `list_plugins` dice qué falta.
        Se usa con `plugin.llamar`. Activar este plugin no activa el otro: lo decide la persona."""
        if not _id_valido(plugin) or plugin in self._requiere or len(self._requiere) >= _TOPE_REQUIERE:
            raise ValueError(f"ID de plugin inválido, repetido o más de {_TOPE_REQUIERE} dependencias: {plugin!r}")
        herramientas = (herramientas,) if isinstance(herramientas, str) else tuple(herramientas)
        if not herramientas or not all(isinstance(h, str) and _NOMBRE.fullmatch(h) and "__" not in h
                                       for h in herramientas):
            raise ValueError(f"«{plugin}»: declará de 1 a más nombres de herramienta válidos")
        if version_minima is not None and not (isinstance(version_minima, str)
                                               and _NUMEROS_VERSION.fullmatch(version_minima)):
            raise ValueError(f"«{plugin}»: la versión mínima va como «1.2» o «1.2.3»")
        self._requiere[plugin] = (tuple(dict.fromkeys(herramientas)), version_minima)

    def llamar(self, sesion, plugin, herramienta, args=None):
        """SDK 1.34: llama la herramienta `herramienta` de un plugin que este declaró con `requiere` y devuelve su
        resultado; si falla, lanza `ErrorAPI` como `sdk.llamar`. Usar solo lo declarado es una regla de este SDK, no una
        caja de seguridad: un plugin Python corre con los permisos de OmniCAD. Se usa en herramientas, acciones y
        paneles, no en `ejecutar` ni en eventos."""
        from .api.errores import error
        declarado = self._requiere.get(plugin)
        if declarado is None or herramienta not in declarado[0]:
            raise error("INVALID_ARGUMENTS", f"Este plugin no declaró que usa «{herramienta}» de «{plugin}».",
                        "Agregá `plugin.requiere(\"" + str(plugin) + "\", [\"" + str(herramienta) + "\"])`.")
        try:
            _comprobar_dependencia(plugin, declarado[1])
        except ValueError as exc:
            raise error("PLUGIN_NOT_LOADED", str(exc)) from None
        return llamar(sesion, f"plugin_{plugin}__{herramienta}", args)

    def operacion(self, clase):
        """Declara una subclase de Operacion con TIPO estable y prefijado."""
        self._operaciones.append(clase)
        return clase

    def comando(self, clase, campos, *, icono, ayuda, pestana=None, grupo=None, contexto=None, vista=None, siguiente=None):
        """Declara la tarjeta nativa de una operación propia, sin importar Qt.

        Cada campo es (clave, etiqueta, tipo) o (clave, etiqueta, tipo, extras), con extras
        «ayuda», «opciones» (tipo opciones), «minimo»/«maximo» (tipos entero y deslizador), «opcional»
        (selección o archivo: se puede aceptar sin elegir y queda el vacío de `PARAMS`) y «asa»
        (longitud, ángulo o escalar: `Flecha`, `AsaRadial`, `Angulo`, `AnilloAngulo`, `Triada` o `CajaValor`; `AsaPropia`
        también en un campo `entero`, `deslizador` o `rango`; en un «rango» pide «donde» y «mover», que escribe
        [desde, hasta]).
        SDK 1.12: «visible_si» ({campo anterior: valor o valores}; SDK 1.61: también una función
        `visible_si(valores) -> bool`, para condiciones sobre selecciones); SDK 1.62: «grupo» (subtítulo que
        junta campos seguidos; también puede ser una función `grupo(valores) -> str`) y
        «etiqueta_si» (función `etiqueta_si(valores) -> str`); SDK 1.63: «grupo_hint» (texto chico a la derecha
        del subtítulo), «etiqueta_arriba» (la etiqueta sobre el control) y «al_lado» (dos campos en la misma fila);
        tipo «archivo» («filtro» y, en
        acciones, «modo»: "guardar"), «color», «deslizador» («decimales») y «calculado», que no es un
        parámetro: muestra el texto de «calcular»(valores, estado). Hasta 15 campos:
        los primeros cinco se ven y el resto va a «Más opciones». Los parámetros sin campo
        conservan el valor por defecto o ya guardado. Icono: nombre nativo o bytes PNG cuadrados.

        `pestana` y `grupo` (juntos, p. ej. «SÓLIDO», «CREAR») suman el comando al menú de ese grupo de la cinta.
        `contexto`: al elegir qué se lo sugiere (`CONTEXTOS` de `api/cinta_personal`: «perfil», «cara»…); sin
        declararlo sale del primer campo de selección obligatorio; `()` no lo sugiere nunca.

        SDK 1.14: `vista`(valores, estado) -> lista de dibujos (`sdk.Polilinea`, `sdk.Circunferencia`, `sdk.Medida`…)
        que se pintan mientras la tarjeta está abierta, con los números ya calculados; y «visor» (`sdk.EnVista` o
        `sdk.BotonVista`, `sdk.MiniaturaVista` o `sdk.ProgresoVista`, uno o varios) pone ese campo, un botón, una imagen
        o una barra de avance flotando en la vista (SDK 1.64: `desplazamiento=(dx, dy)` en píxeles corre la caja
        desde el ancla, para que no tape lo elegido; SDK 1.65: `maximo` topa el deslizador flotante aunque el
        campo admita más).

        SDK 1.55 · Pasos: el extra «paso» (un nombre de hasta 30 letras) agrupa campos en pasos de un asistente; la tarjeta
        muestra un paso por vez, con los cinco campos a la vista de siempre en cada uno y el resto en «Más opciones».
        Hasta 15 campos por paso y 4 pasos. O todos los campos llevan «paso» o ninguno (salvo los «oculto»). MCP y CLI
        siguen mandando todos los campos juntos: los pasos solo ordenan la tarjeta (`describe_plugin_card` los lista).
        `siguiente`: otro comando de este plugin (su clase o su TIPO) que se abre al aceptar este, con los valores de
        los campos que se llamen y sean del mismo tipo en los dos; Esc corta el encadenado. No se admiten ciclos.
        """
        if clase in self._comandos:
            raise ValueError("Comando repetido en el plugin")
        if siguiente is not None:
            self._siguientes[clase] = siguiente
        self._comandos[clase] = (tuple(tuple(campo) for campo in campos), icono, ayuda)
        self._ubicaciones[clase] = (pestana, grupo, contexto)
        if vista is not None:
            self._vistas[clase] = vista

    def herramienta(self, nombre, descripcion, *, modifica=False):
        """Declara una función con sesión, anotaciones y docstring de la API."""
        if not isinstance(nombre, str) or not _NOMBRE.fullmatch(nombre):
            raise ValueError("Nombre de herramienta inválido")

        def declarar(funcion):
            if nombre in self._herramientas:
                raise ValueError("Herramienta repetida en el plugin")
            self._herramientas[nombre] = (descripcion, modifica, funcion)
            return funcion

        return declarar

    def tema(self, nombre, titulo, colores, *, base="oscuro_moderno"):
        """SDK 1.37: suma un tema de color de toda la interfaz. La persona lo elige en Preferencias › Apariencia (junto a
        los de fábrica, con el nombre del plugin) o con `set_theme`; si quita el plugin, vuelve al de fábrica.

        `colores` es {nombre del color: "#rrggbb"} (los nombres son los de `list_themes`); lo que no se declara sale de
        `base`, uno de los temas de fábrica. Un color que no existe, un valor que no es «#rrggbb» o un texto que se lee
        mal sobre su fondo (contraste menor que 4,5) hacen que el plugin no cargue, con el motivo.
        """
        if not isinstance(nombre, str) or not _NOMBRE.fullmatch(nombre):
            raise ValueError("Nombre de tema inválido")
        if nombre in self._temas:
            raise ValueError("Tema repetido en el plugin")
        if not isinstance(titulo, str) or not titulo.strip() or len(titulo.strip()) > 40:
            raise ValueError("El título del tema es un texto de 1 a 40 letras")
        if not isinstance(colores, dict) or not colores:
            raise ValueError("Un tema declara al menos un color: {nombre: \"#rrggbb\"}")
        self._temas[nombre] = (titulo.strip(), base, dict(colores))

    def menu(self, nombre, titulo, herramientas, *, pestana="UTILIDADES", grupo="COMPLEMENTOS"):
        """SDK 1.38: junta botones de este plugin en un submenú con tu título dentro del menú de un grupo de la cinta
        (por defecto UTILIDADES › COMPLEMENTOS), en vez de dejarlos sueltos.

        `herramientas`: comandos (la clase o su TIPO), acciones, paneles o barras de este plugin, por el nombre con que
        los declaraste. Uno solo va en un submenú. `pestana` y `grupo` tienen que ser una sección de la cinta (las
        mismas que acepta `comando`). La persona puede ocultar cada herramienta y el submenú se achica o desaparece;
        `list_tool_catalog` dice en qué submenú está cada una.
        """
        if not isinstance(nombre, str) or not _NOMBRE.fullmatch(nombre):
            raise ValueError("Nombre de menú inválido")
        if nombre in self._menus:
            raise ValueError("Menú repetido en el plugin")
        if not isinstance(titulo, str) or not titulo.strip() or len(titulo.strip()) > 40:
            raise ValueError("El título del menú es un texto de 1 a 40 letras")
        if not isinstance(herramientas, (list, tuple)) or not herramientas:
            raise ValueError("Un menú lleva al menos una herramienta")
        self._menus[nombre] = (titulo.strip(), pestana, grupo, tuple(herramientas))

    def estilo_visual(self, nombre, params, *, titulo=None):
        """SDK 1.60: suma un estilo visual con nombre al menú Estilo visual de la vista (y a `set_visual_style(plugin_style=...)`
        de MCP y CLI). Al elegirlo se guarda con el archivo: el estilo, el entorno y los efectos quedan como si los hubieras
        puesto uno por uno, y deshacer lo saca. Sin sombreadores propios: solo lo que la app ya sabe dibujar.

        `params`: {"style", "environment", "shadows", "reflections", "ambient_occlusion", "ground_plane"} (todo opcional,
        los mismos nombres y valores que `set_visual_style`; al menos uno). `titulo`: lo que se lee en el menú (1 a 40 letras).
        """
        if not isinstance(nombre, str) or not _NOMBRE.fullmatch(nombre):
            raise ValueError("Nombre de estilo visual inválido")
        if nombre in self._estilos:
            raise ValueError("Estilo visual repetido en el plugin")
        titulo = nombre.replace("_", " ").capitalize() if titulo is None else titulo
        if not isinstance(titulo, str) or not titulo.strip() or len(titulo.strip()) > 40:
            raise ValueError("El título del estilo visual es un texto de 1 a 40 letras")
        if not isinstance(params, dict):
            raise ValueError("Los parámetros del estilo visual son un dict")
        self._estilos[nombre] = (titulo.strip(), dict(params))

    def clic_derecho(self, herramienta, lugares):
        """SDK 1.58: suma una herramienta de este plugin al menú del clic derecho de otros lugares de la interfaz, además
        de la cinta: la persona la lanza sin ir a buscar su botón.

        `herramienta`: comando, acción, panel o barra de este plugin (la clase o su TIPO / nombre). `lugares`: de
        `"paso"` (un paso o una carpeta del timeline), `"navegador"` (un elemento del navegador), `"boceto"` (el dibujo
        de un boceto en edición y su organización) y `"fondo"` (la vista vacía, sin nada bajo el cursor). La herramienta
        abre su tarjeta como desde la cinta. La persona puede ocultarla (`set_tool_visibility`) y `list_tool_catalog`
        la lista en `right_click`. Para el clic derecho de lo elegido (cara, arista, perfil, cuerpo) sigue el
        `contexto` de cada herramienta.
        """
        if herramienta in self._clic_derecho:
            raise ValueError("Herramienta repetida en el clic derecho del plugin")
        if (not isinstance(lugares, (list, tuple)) or not lugares
                or any(lugar not in LUGARES_CLIC_DERECHO for lugar in lugares)):
            raise ValueError(f"Clic derecho: «lugares» es una lista de {', '.join(LUGARES_CLIC_DERECHO)}")
        self._clic_derecho[herramienta] = tuple(dict.fromkeys(lugares))

    def iconos(self, nombre, titulo, mapa):
        """SDK 1.39: un paquete de íconos que la persona elige en Preferencias › Cinta (o con `set_icon_pack`) y que
        cambia los de los botones de fábrica de OmniCAD; los demás quedan como están.

        `mapa`: {clave de un comando de fábrica: ícono}, con las claves de `list_tool_catalog`. El ícono es el nombre de
        uno de OmniCAD o un PNG cuadrado de hasta 128 px y 64 KB (bytes), igual que en `comando`. Un nombre que OmniCAD
        no conoce deja el ícono de fábrica de ese botón.
        """
        if not isinstance(nombre, str) or not _NOMBRE.fullmatch(nombre):
            raise ValueError("Nombre de paquete de íconos inválido")
        if nombre in self._iconos:
            raise ValueError("Paquete de íconos repetido en el plugin")
        if not isinstance(titulo, str) or not titulo.strip() or len(titulo.strip()) > 40:
            raise ValueError("El título del paquete es un texto de 1 a 40 letras")
        if not isinstance(mapa, dict) or not mapa:
            raise ValueError("Un paquete de íconos lleva al menos un ícono")
        self._iconos[nombre] = (titulo.strip(), dict(mapa))

    def formato(self, extension, etiqueta, *, importar=None, exportar=None, opciones_exportar=None):
        """SDK 1.9: suma un formato de archivo a Abrir, Insertar y Exportar, y a MCP y CLI (`sdk_formatos_archivo`).

        `importar(datos: bytes)` devuelve `(vértices, triángulos)` en mm, o una forma de OpenCascade o una lista. SDK 1.57:
        también `{"cuerpos": [{"forma", "nombre", "color", "grupo"}], "informe": [{"severidad", "mensaje", "grupo"}]}`
        (nombres, colores, árbol de componentes e informe de importación).
        `exportar(cuerpos)` recibe una lista de `CuerpoExportado` y devuelve bytes o texto. SDK 1.57:
        `opciones_exportar={"unidades": {"etiqueta": "Unidades", "tipo": "opciones", "opciones": {...}, "defecto": "mm"}}`
        (tipos: casilla, entero, numero, texto, opciones) hace que `exportar(cuerpos, opciones)` reciba lo elegido.
        """
        if extension in self._formatos:
            raise ValueError("Formato repetido en el plugin")
        self._formatos[extension] = sdk_formatos_archivo.declarar(extension, etiqueta, importar, exportar,
                                                                  opciones_exportar)


def admitir_campos(clase):
    """B-2480: un campo del plugin puede llamarse como un argumento propio del paso («nombre», «id», «suprimida»):
    va a `p`, y el nombre, el id y la supresión del paso quedan los suyos."""
    base = clase.__init__
    if getattr(base, "admite_campos", False):      # el plugin aislado lo pide en cada llamada: una sola envoltura
        return

    def __init__(self, id, nombre=None, suprimida=False, /, **params):
        propios = {k: params.pop(k) for k in ("id", "nombre", "suprimida", "self") if k in params and k in self.PARAMS}
        nombre, suprimida = params.pop("nombre", nombre), params.pop("suprimida", suprimida)
        base(self, id, nombre, suprimida, **params)
        self.p.update(propios)

    __init__.admite_campos = True
    clase.__init__ = __init__


def _registrar_operaciones(plugin, nombre, operaciones):
    if not plugin._operaciones:
        return
    if operaciones is None:
        raise ValueError("Registro de operaciones no disponible")
    tipos = operaciones.TIPOS_OPERACION
    prefijo = f"plugin_{nombre}__"
    for clase in plugin._operaciones:
        if (not isinstance(clase, type) or not issubclass(clase, operaciones.Operacion)
                or clase.ejecutar is operaciones.Operacion.ejecutar):
            raise ValueError(f"{clase!r}: no es una subclase de Operacion con su propio ejecutar()")
        tipo = clase.TIPO
        if (not isinstance(tipo, str) or not tipo.startswith(prefijo)
                or not _id_valido(tipo[len(prefijo):]) or tipo in tipos):
            raise ValueError(f"{clase.__name__}: TIPO {tipo!r} inválido o repetido; debe ser «{prefijo}<nombre>»")
        if (not isinstance(clase.PARAMS, dict) or not all(isinstance(k, str) for k in clase.PARAMS)
                or not set(clase.EXPRESIONES) <= clase.PARAMS.keys()
                or not isinstance(clase.ETIQUETA, str) or not clase.ETIQUETA.strip()):
            raise ValueError(f"{clase.__name__}: PARAMS debe ser un dict, EXPRESIONES claves de PARAMS y ETIQUETA "
                             "un texto")
        json.dumps(clase.PARAMS, allow_nan=False)
        admitir_campos(clase)
        tipos[tipo] = clase


def _icono_valido(icono):
    if isinstance(icono, str):
        return _id_valido(icono)
    # Comprueba tamaño y cabecera antes de que Qt intente decodificarlo.
    if (not isinstance(icono, bytes) or not 33 <= len(icono) <= _TOPE_ICONO
            or icono[:16] != b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"):
        return False
    ancho = int.from_bytes(icono[16:20], "big")
    alto = int.from_bytes(icono[20:24], "big")
    return 1 <= ancho == alto <= 128


def _validar_condicion(donde, condicion, anteriores, extra="visible_si"):
    """«visible_si» y «habilitado_si»: {clave de un campo anterior: valor o lista de valores que lo muestran o habilitan}.
    Desde SDK 1.61 «visible_si» también puede ser una función `visible_si(valores) -> bool`."""
    if callable(condicion):
        if extra == "visible_si":
            return
        raise ValueError(f"{donde}: «{extra}» tiene que ser {{campo anterior: valor o valores}}")
    previos = {c[0]: partes_campo(c) for c in anteriores}
    if not isinstance(condicion, dict) or not condicion:
        condicion = {None: None}
    for clave, valores in condicion.items():
        _clave, _etiqueta, tipo, extras = previos.get(clave, (None, None, None, {}))
        valores = valores if isinstance(valores, (tuple, list)) else (valores,)
        if tipo == "casilla":
            posibles = all(type(v) is bool for v in valores)
        elif tipo == "opciones":
            posibles = all(isinstance(v, str) and v in extras["opciones"] for v in valores)
        elif tipo == "entero":
            posibles = all(type(v) is int and extras.get("minimo", 0) <= v <= extras.get("maximo", 100000)
                           for v in valores)
        else:
            posibles = False
        if not valores or not posibles:
            raise ValueError(f"{donde}: «{extra}» es {{campo anterior (casilla, opciones o entero): valor o "
                             "valores posibles de ese campo}")


def _validar_iconos_opciones(donde, opciones, iconos):
    """SDK 1.41, «iconos» de un campo «opciones»: un ícono (nombre o PNG) por cada opción; se ve como un mosaico."""
    if not (isinstance(iconos, dict) and set(iconos) == set(opciones) and all(map(_icono_valido, iconos.values()))):
        raise ValueError(f"{donde}: «iconos» da un ícono (un nombre o un PNG cuadrado de hasta 128 px) para cada opción")
    if len(opciones) > _TOPE_MOSAICO:
        raise ValueError(f"{donde}: con «iconos» las opciones son hasta {_TOPE_MOSAICO} (si no, usá texto)")


def _validar_selector(donde, tipo, extras):
    """«ampliar» y «lista»: solo en campos de selección de varios, y «ampliar» solo con lo que sabe ampliar."""
    if "ampliar" not in extras and "lista" not in extras:
        return
    seleccion = tipos_seleccion(tipo)
    if not seleccion or not seleccion[1]:
        raise ValueError(f"{donde}: «ampliar» y «lista» van en campos de selección de varios (aristas, caras…)")
    if type(extras.get("lista", True)) is not bool:
        raise ValueError(f"{donde}: «lista» es True o False")
    modo = extras.get("ampliar")
    if "ampliar" in extras and not (isinstance(modo, str) and modo in _AMPLIAR and set(seleccion[0]) <= set(_AMPLIAR[modo][2])):
        raise ValueError(f"{donde}: «ampliar» es «cadena» (aristas, caras o curvas_boceto) o «tipo», «radio» o «tamaño» "
                         "(aristas o caras)")


def _validar_subcampos(donde, extras, clase):
    """SDK 1.74: lo que declara un campo «repetible»: «campos» (de 1 a 5 subcampos simples, cada uno con su «defecto») y los
    topes «minimo» y «maximo» de filas (hasta 16). SDK 1.86: un subcampo puede ser de selección (`_SUBTIPOS_SELECCION`)."""
    campos, minimo, maximo = extras.get("campos"), extras.get("minimo", 0), extras.get("maximo", 8)
    if not (type(minimo) is int and type(maximo) is int and 0 <= minimo <= maximo <= _TOPE_FILAS_REPETIBLE):
        raise ValueError(f"{donde}: «minimo» y «maximo» son enteros de filas, de 0 a {_TOPE_FILAS_REPETIBLE}")
    if not (isinstance(campos, (list, tuple)) and 1 <= len(campos) <= _TOPE_SUBCAMPOS):
        raise ValueError(f"{donde}: «repetible» pide «campos»: de 1 a {_TOPE_SUBCAMPOS} subcampos (clave, etiqueta, tipo, extras)")
    vistas = set()
    for c in campos:
        if not (isinstance(c, tuple) and len(c) == 4 and isinstance(c[3], dict) and isinstance(c[0], str) and c[0].isidentifier()
                and isinstance(c[1], str) and c[1].strip() and c[0] not in vistas):
            raise ValueError(f"{donde}: cada subcampo es (clave, etiqueta, tipo, extras) con «clave» única, y sus extras llevan «defecto»")
        vistas.add(c[0])
        _clave, _etiqueta, tipo, sub = partes_campo(c)
        if tipo in _SUBTIPOS_SELECCION:       # SDK 1.86: una arista, un eje… por fila; sin elegir vale None
            if not isinstance(clase, type) or set(sub) - {"defecto", "opcional", "ayuda"} or sub.get("defecto", 0) is not None \
                    or type(sub.get("opcional", False)) is not bool:
                raise ValueError(f"{donde}, subcampo «{c[0]}»: un subcampo de selección va solo en la tarjeta de una operación, "
                                 "con «defecto»: None y, si se quiere, «opcional» y «ayuda»")
            continue
        if tipo not in _SUBTIPOS or set(sub) - {"defecto", "opciones", "minimo", "maximo", "ayuda"} or "defecto" not in sub:
            raise ValueError(f"{donde}, subcampo «{c[0]}»: el tipo es uno de {', '.join(_SUBTIPOS)}; extras: defecto (obligatorio), "
                             "opciones, minimo, maximo y ayuda")
        if tipo == "opciones" and not (isinstance(sub.get("opciones"), dict) and sub["opciones"]
                                       and all(isinstance(k, str) and isinstance(t, str) for k, t in sub["opciones"].items())):
            raise ValueError(f"{donde}, subcampo «{c[0]}»: «opciones» es un diccionario {{clave: texto}}")
        if not _sub_ok(c, sub["defecto"]):
            raise ValueError(f"{donde}, subcampo «{c[0]}»: el «defecto» {sub['defecto']!r} no corresponde al tipo «{tipo}»")


def _validar_campo(clase, campo, anteriores=()):
    """Comprueba un campo contra PARAMS y EXPRESIONES de su operación; el error dice qué corregir."""
    if not isinstance(campo, tuple) or len(campo) not in (3, 4) or len(campo) == 4 and not isinstance(campo[3], dict):
        raise ValueError(f"{clase.__name__}: cada campo es (clave, etiqueta, tipo) o (clave, etiqueta, tipo, extras)")
    clave, etiqueta, tipo, extras = partes_campo(campo)
    donde = f"{clase.__name__}, campo «{clave}»"
    if not isinstance(etiqueta, str) or not etiqueta.strip():
        raise ValueError(f"{donde}: falta la etiqueta")
    if set(extras) - set(_EXTRAS) or not isinstance(extras.get("ayuda", ""), str):
        raise ValueError(f"{donde}: extras admitidos: {', '.join(_EXTRAS)} («ayuda» es un texto)")
    if "oculto" in extras and (
            extras["oculto"] is not True or not isinstance(clase, type) or {"visible_si", "habilitado_si"} & extras.keys()
            or tipo == "calculado" or tipo == "archivo" or tipos_seleccion(tipo)):
        raise ValueError(f"{donde}: «oculto» es True, solo vale en un campo de un comando que no sea de selección, «archivo» "
                         "ni «calculado», y no va con «visible_si» ni «habilitado_si»")
    if "inicial_de" in extras and not (isinstance(extras["inicial_de"], str) and tipo in _INICIAL_DE):
        raise ValueError(f"{donde}: «inicial_de» es la clave de una preferencia del plugin y solo vale en un campo "
                         f"{', '.join(_INICIAL_DE)}")
    if "expresion" in extras and not (extras["expresion"] is True and tipo == "entero"):
        raise ValueError(f"{donde}: «expresion» es True y solo vale en un campo «entero» (acepta cuentas y parámetros)")
    if "paso" in extras and not (
            isinstance(extras["paso"], str) and extras["paso"].strip() and "\n" not in extras["paso"]
            and len(extras["paso"].strip()) <= _TOPE_NOMBRE_PASO and isinstance(clase, type) and "oculto" not in extras):
        raise ValueError(f"{donde}: «paso» es un nombre de 1 a {_TOPE_NOMBRE_PASO} letras, solo en un comando y no en un "
                         "campo «oculto»")
    if "grupo" in extras and not callable(extras["grupo"]) and not (
            isinstance(extras["grupo"], str) and extras["grupo"].strip() and "\n" not in extras["grupo"]
            and len(extras["grupo"].strip()) <= _TOPE_NOMBRE_PASO):
        raise ValueError(f"{donde}: «grupo» es un subtítulo de 1 a {_TOPE_NOMBRE_PASO} letras en un renglón "
                         "o una función `grupo(valores) -> str`")
    if "grupo_hint" in extras and not callable(extras["grupo_hint"]) and not (
            isinstance(extras["grupo_hint"], str) and "\n" not in extras["grupo_hint"]
            and len(extras["grupo_hint"]) <= _TOPE_NOMBRE_PASO):
        raise ValueError(f"{donde}: «grupo_hint» es un texto de hasta {_TOPE_NOMBRE_PASO} letras "
                         "o una función `grupo_hint(valores) -> str`")
    if "etiqueta_si" in extras and not callable(extras["etiqueta_si"]):
        raise ValueError(f"{donde}: «etiqueta_si» es una función `etiqueta_si(valores) -> str`")
    for _extra_bool in ("etiqueta_arriba", "al_lado", "a_la_vista"):
        if _extra_bool in extras and type(extras[_extra_bool]) is not bool:
            raise ValueError(f"{donde}: «{_extra_bool}» es True o False")
    if "visible_si" in extras:
        _validar_condicion(donde, extras["visible_si"], anteriores)
    if "habilitado_si" in extras:
        _validar_condicion(donde, extras["habilitado_si"], anteriores, "habilitado_si")
    motivo = extras.get("motivo")
    if ("habilitado_si" in extras) != ("motivo" in extras) or "motivo" in extras and not (
            isinstance(motivo, str) and motivo.strip() and "\n" not in motivo and len(motivo) <= _TOPE_MOTIVO):
        raise ValueError(f"{donde}: «habilitado_si» va con «motivo», un renglón de hasta {_TOPE_MOTIVO} caracteres")
    _validar_selector(donde, tipo, extras)
    if tipo == "calculado":     # solo se ve: no es un parámetro
        if not isinstance(clave, str) or clave in clase.PARAMS or not callable(extras.get("calcular")):
            raise ValueError(f"{donde}: «calculado» no va en PARAMS ni en «valores» y pide «calcular», una función")
        return clave
    if clave not in clase.PARAMS:
        raise ValueError(f"{donde}: no está en PARAMS")
    if "iconos" in extras and tipo != "opciones":
        raise ValueError(f"{donde}: «iconos» solo vale en un campo «opciones»")
    if "por_fila" in extras and tipo != "opciones":
        raise ValueError(f"{donde}: «por_fila» solo vale en un campo «opciones»")
    if "muestras" in extras and (tipo != "color" or not all(re.fullmatch("#[0-9A-Fa-f]{6}", str(c)) for c in extras["muestras"])):
        raise ValueError(f"{donde}: «muestras» es una lista de colores «#RRGGBB» de un campo «color»")
    if "campos" in extras and tipo != "repetible":
        raise ValueError(f"{donde}: «campos» solo vale en un campo «repetible»")
    if "opcional" in extras and (type(extras["opcional"]) is not bool
                                 or tipo != "archivo" and not tipos_seleccion(tipo)):
        raise ValueError(f"{donde}: «opcional» es True o False y solo vale en campos de selección o archivo")
    defecto, expresion = clase.PARAMS[clave], clave in clase.EXPRESIONES
    if tipo in _TIPOS_EXPRESION:
        valido = expresion and type(defecto) in (str, int, float)
    elif tipo == "entero":
        minimo, maximo = extras.get("minimo", 0), extras.get("maximo", 100000)
        valido = all(type(x) is int for x in (defecto, minimo, maximo)) and minimo <= defecto <= maximo
    elif tipo == "opciones":
        opciones = extras.get("opciones")
        valido = (isinstance(opciones, dict) and opciones and defecto in opciones
                  and all(isinstance(k, str) and isinstance(t, str) and t.strip() for k, t in opciones.items()))
        if valido and "iconos" in extras:
            _validar_iconos_opciones(donde, opciones, extras["iconos"])
        por_fila = extras.get("por_fila", 6)      # SDK 1.80 (mosaico) y 1.85 (botones con nombre)
        if type(por_fila) is not int or not _POR_FILA[0] <= por_fila <= _POR_FILA[1]:
            raise ValueError(f"{donde}: «por_fila» es un entero de {_POR_FILA[0]} a {_POR_FILA[1]} (opciones por fila)")
    elif tipo == "casilla":
        valido = type(defecto) is bool
    elif tipo == "color":
        valido = isinstance(defecto, str) and bool(_COLOR.fullmatch(defecto))
    elif tipo == "deslizador":
        topes = (extras.get("minimo"), defecto, extras.get("maximo"))
        decimales = extras.get("decimales", 0)
        valido = (type(decimales) is int and 0 <= decimales <= 3 and all(map(_es_numero, topes))
                  and (decimales > 0 or all(type(x) is int for x in topes))
                  and -1e6 <= topes[0] <= defecto <= topes[2] <= 1e6 and topes[0] < topes[2])
    elif tipo == "rango":
        decimales = extras.get("decimales", 0)
        pareja = isinstance(defecto, (tuple, list)) and len(defecto) == 2
        topes = (extras.get("minimo"), *(defecto if pareja else (None, None)), extras.get("maximo"))
        valido = (pareja and type(decimales) is int and 0 <= decimales <= 3 and all(map(_es_numero, topes))
                  and (decimales > 0 or all(type(x) is int for x in topes))
                  and -1e6 <= topes[0] <= topes[1] <= topes[2] <= topes[3] <= 1e6 and topes[0] < topes[3])
    elif tipo == "celdas":
        lado = [extras.get("columnas"), extras.get("filas")]
        if not all(type(n) is int and 1 <= n <= _TOPE_LADO_CELDAS for n in lado):
            raise ValueError(f"{donde}: «celdas» pide «columnas» y «filas», enteros de 1 a {_TOPE_LADO_CELDAS}")
        try:
            valido = celdas_validas(defecto, *lado) == [list(c) for c in defecto]     # el defecto ya viene ordenado
        except ValueError:
            valido = False
    elif tipo == "repetible":
        _validar_subcampos(donde, extras, clase)
        try:
            valido = isinstance(defecto, list) and repetible_valido(defecto, extras) == defecto
        except ValueError:
            valido = False
    elif tipo == "archivo":
        modo = extras.get("modo", "abrir")
        if modo == "guardar" and not isinstance(clase, Accion):     # un paso se recalcula muchas veces
            raise ValueError(f"{donde}: «modo»: «guardar» solo vale en una acción")
        if modo in ("carpeta", "varios") and not isinstance(clase, Accion):     # P-507: se eligen desde un botón
            raise ValueError(f"{donde}: «modo»: «{modo}» solo vale en una acción")
        valido = (defecto == [] if modo == "varios" else defecto == "") and modo in ("abrir", "guardar", "carpeta", "varios") \
            and isinstance(extras.get("filtro", ""), str)
    elif tipo == "texto":
        valido = isinstance(defecto, str)
    elif tipo == "cuerpo":
        valido = defecto == ""
    elif seleccion := tipos_seleccion(tipo):
        valido = defecto == [] if seleccion[1] else defecto is None
    else:
        raise ValueError(f"{donde}: tipo {tipo!r} desconocido; tipos: {', '.join(TIPOS_CAMPO)} (varios a la vez: "
                         "una tupla, todos en singular o todos en plural)")
    if not valido or expresion and tipo not in _TIPOS_EXPRESION:
        raise ValueError(f"{donde}: el tipo «{tipo}» no coincide con su valor por defecto {defecto!r} o con "
                         "EXPRESIONES (tabla de tipos en docs/plugins/README.md)")
    return clave


def _validar_inicial_de(plugin, nombre, campos):
    """SDK 1.84: «inicial_de» nombra una preferencia declarada del plugin, del tipo que el campo admite y que no sea un
    secreto ni una carpeta (el valor viaja a la tarjeta y al paso guardado)."""
    for clave, _etiqueta, tipo, extras in map(partes_campo, campos):
        pref = extras.get("inicial_de")
        if pref is None:
            continue
        if pref not in plugin._preferencias:
            raise ValueError(f"{nombre}, campo «{clave}»: «inicial_de» nombra «{pref}», que no es una preferencia de este "
                             f"plugin (tiene: {', '.join(plugin._preferencias) or 'ninguna'})")
        valor, extra = plugin._preferencias[pref][1], plugin._pref_tipos.get(pref, {})
        if type(valor) not in _INICIAL_DE[tipo] or extra.get("tipo") in ("secreto", "carpeta"):
            raise ValueError(f"{nombre}, campo «{clave}»: la preferencia «{pref}» no sirve para un campo «{tipo}» "
                             "(mismo tipo de valor, y no «secreto» ni «carpeta»)")
        opciones = extras.get("opciones")           # lo que la tarjeta nunca podría mostrar se rechaza al cargar
        if tipo == "opciones" and isinstance(opciones, dict) and (
                valor not in opciones or not set(extra.get("opciones", ())) <= set(opciones)):
            raise ValueError(f"{nombre}, campo «{clave}»: la preferencia «{pref}» da valores que el campo no tiene "
                             f"(su valor por defecto y sus opciones son opciones de «{clave}»: {', '.join(opciones)})")
        if tipo == "entero" and not extras.get("minimo", 0) <= valor <= extras.get("maximo", 100000):
            raise ValueError(f"{nombre}, campo «{clave}»: el valor por defecto de «{pref}» ({valor}) cae fuera de "
                             "«minimo» y «maximo» del campo")


def _validar_pasos(nombre, campos):
    """Hasta 15 campos, o hasta 15 por paso y 4 pasos (SDK 1.55); con pasos, todos los campos a la vista llevan uno."""
    ocultos = sum(bool(partes_campo(c)[3].get("oculto")) for c in campos)
    pasos = pasos_de(campos)
    if not pasos:
        if not 1 <= len(campos) <= _TOPE_CAMPOS:
            raise ValueError(f"Comando de {nombre}: entre 1 y {_TOPE_CAMPOS} campos (más, en pasos con el extra «paso»)")
        return
    if len(campos) - ocultos != sum(len(c) for _n, c in pasos):
        raise ValueError(f"Comando de {nombre}: si un campo lleva «paso», todos los que se ven lo llevan")
    nombres = [n.strip() for n, _c in pasos]
    if len(set(nombres)) != len(nombres) or len(pasos) > _TOPE_PASOS or any(len(c) > _TOPE_CAMPOS for _n, c in pasos):
        raise ValueError(f"Comando de {nombre}: hasta {_TOPE_PASOS} pasos con nombres distintos y {_TOPE_CAMPOS} campos por paso")


def _validar_siguientes(plugin, nombre, comandos):
    """{tipo: tipo del siguiente} de los comandos encadenados: el siguiente es otro comando de este plugin, sin ciclos."""
    claves = {str(getattr(c, "TIPO", c)): c.TIPO for c in plugin._comandos}
    resultado = {}
    for clase, siguiente in plugin._siguientes.items():
        tipo = str(getattr(siguiente, "TIPO", siguiente))
        tipo = tipo if tipo in claves else f"plugin_{nombre}__{tipo}"
        if tipo not in claves or tipo == clase.TIPO or tipo not in comandos:
            raise ValueError(f"Comando de {clase.__name__}: «siguiente» es otro comando con tarjeta de este plugin")
        resultado[clase.TIPO] = tipo
    for inicio in resultado:
        visto, actual = {inicio}, resultado.get(inicio)
        while actual is not None:
            if actual in visto:
                raise ValueError(f"Comando de {inicio}: «siguiente» no admite ciclos")
            visto.add(actual)
            actual = resultado.get(actual)
    return resultado


def _validar_comandos(plugin):
    """Valida descripciones sin Qt y devuelve solo declaraciones completas."""
    resultado = {}
    for clase, (campos, icono, ayuda) in plugin._comandos.items():
        nombre = getattr(clase, "__name__", repr(clase))
        if clase not in plugin._operaciones:
            raise ValueError(f"Comando de {nombre}: declará antes la clase con @plugin.operacion")
        _validar_pasos(nombre, campos)
        if not _icono_valido(icono):
            raise ValueError(f"Comando de {nombre}: icono inválido (nombre nativo o PNG cuadrado de hasta 128 px)")
        if not isinstance(ayuda, str) or not ayuda.strip():
            raise ValueError(f"Comando de {nombre}: falta la ayuda")
        claves = [_validar_campo(clase, campo, campos[:i]) for i, campo in enumerate(campos)]
        _validar_inicial_de(plugin, nombre, campos)
        if len(set(claves)) != len(claves):
            raise ValueError(f"Comando de {nombre}: campo repetido")
        tipos_de = {campo[0]: campo[2] for campo in campos}
        asas = asas_de(campos)
        for clave, asa in asas:
            _validar_asa(f"{nombre}, campo «{clave}»", asa, tipos_de[clave], campos)
        if len({(clave, type(asa)) for clave, asa in asas}) != len(asas):
            raise ValueError(f"Comando de {nombre}: un campo no lleva dos asas del mismo tipo")
        sdk_vista.validar_controles(nombre, campos, tipos_seleccion)
        # SDK 1.86: renombrar un parámetro también reescribe las expresiones de las filas de un «repetible»
        clase.FILAS_EXPR = {c[0]: tuple(s[0] for s in partes_campo(c)[3]["campos"] if s[2] in _TIPOS_EXPRESION)
                            for c in campos if c[2] == "repetible"}
        clase.CUENTAS_EXPR = tuple(c[0] for c in campos if partes_campo(c)[3].get("expresion"))     # SDK 1.92
        resultado[clase.TIPO] = (clase, campos, icono, ayuda)
    return resultado


def _validar_ubicaciones(plugin):
    """{tipo: (sección o None, contextos)} de los comandos ya validados."""
    from .api import catalogo_cinta
    resultado = {}
    for clase, (pestana, grupo, contexto) in plugin._ubicaciones.items():
        donde = f"Comando de {clase.__name__}"
        seccion = None
        if pestana is not None or grupo is not None:
            seccion = f"{pestana}/{grupo}"
            if seccion not in catalogo_cinta.SECCIONES or grupo == "FAVORITAS" or pestana == "BOCETO":
                raise ValueError(f"{donde}: no existe la sección «{seccion}» para plugins (pestana y grupo van juntos)")
        resultado[clase.TIPO] = (seccion, _contextos(donde, contexto, plugin._comandos[clase][0]))
    return resultado


def _validar_menus(plugin, nombre, comandos):
    """{plugin_<id>__<menú>: {plugin, titulo, seccion, herramientas}} de los submenús ya con sus herramientas resueltas."""
    from .api import catalogo_cinta
    resultado, usados = {}, {}
    for clave, (titulo, pestana, grupo, herramientas) in plugin._menus.items():
        donde = f"Menú «{clave}»"
        seccion = f"{pestana}/{grupo}"
        if seccion not in catalogo_cinta.SECCIONES or grupo == "FAVORITAS" or pestana == "BOCETO":
            raise ValueError(f"{donde}: no existe la sección «{seccion}» para plugins (pestana y grupo van juntos)")
        tipos = []
        for h in herramientas:
            tipo = str(getattr(h, "TIPO", h))
            if not tipo.startswith("plugin_"):
                tipo = f"plugin_{nombre}__{tipo}"
            if tipo not in comandos:
                raise ValueError(f"{donde}: «{h}» no es un comando, acción, panel ni barra de este plugin")
            if tipo in usados:
                raise ValueError(f"{donde}: «{h}» ya está en el menú «{usados[tipo]}»")
            usados[tipo] = clave
            tipos.append(tipo)
        resultado[f"plugin_{nombre}__{clave}"] = {"plugin": nombre, "titulo": titulo, "seccion": seccion,
                                                  "herramientas": tuple(tipos)}
    return resultado


def _validar_migraciones(plugin, nombre):
    """Cada formato desde el 1 hasta `datos_version` tiene su migración y ninguna se pasa de él (SDK 1.59)."""
    pasos, v = {d: h for d, h, _f in plugin._migraciones}, 1
    while v < plugin._datos_version and v in pasos:
        v = pasos[v]
    if v < plugin._datos_version:
        raise ValueError(f"Datos en el archivo: falta la migración desde el formato {v} (datos_version es "
                         f"{plugin._datos_version})")
    if any(h > plugin._datos_version for h in pasos.values()):
        raise ValueError(f"Datos en el archivo: una migración pasa de datos_version ({plugin._datos_version})")


def _validar_clic_derecho(plugin, nombre, comandos):
    """{plugin_<id>__<herramienta>: lugares} con cada herramienta ya resuelta a un comando, acción, panel o barra."""
    resultado = {}
    for h, lugares in plugin._clic_derecho.items():
        tipo = str(getattr(h, "TIPO", h))
        if not tipo.startswith("plugin_"):
            tipo = f"plugin_{nombre}__{tipo}"
        if tipo not in comandos:
            raise ValueError(f"Clic derecho: «{h}» no es un comando, acción, panel ni barra de este plugin")
        resultado[tipo] = lugares
    return resultado


def _validar_iconos(plugin, nombre):
    """{plugin_<id>__<paquete>: {plugin, titulo, iconos}} con solo comandos de fábrica y íconos que se pueden dibujar."""
    from .api import cinta_personal
    resultado = {}
    for clave, (titulo, mapa) in plugin._iconos.items():
        for comando, ico in mapa.items():
            donde = f"Paquete de íconos «{clave}», «{comando}»"
            if comando not in cinta_personal.COMANDOS or comando.startswith("plugin_"):
                raise ValueError(f"{donde}: no es un comando de fábrica (las claves salen de list_tool_catalog)")
            if not _icono_valido(ico):
                raise ValueError(f"{donde}: el ícono es un nombre de OmniCAD o un PNG cuadrado de hasta 128 px y 64 KB")
        resultado[f"plugin_{nombre}__{clave}"] = {"plugin": nombre, "titulo": titulo, "iconos": dict(mapa)}
    return resultado


def _validar_temas(plugin, nombre):
    """{plugin_<id>__<tema>: tema} de los temas de color: completos, con colores válidos y legibles."""
    from .ui import temas
    resultado = {}
    for clave, (titulo, base, colores) in plugin._temas.items():
        donde = f"Tema «{clave}»"
        if base not in temas.INCLUIDOS:
            raise ValueError(f"{donde}: la base «{base}» no existe (bases: {', '.join(temas.INCLUIDOS)})")
        completos, avisos = temas.completar(base, colores)
        if avisos:
            raise ValueError(f"{donde}: {avisos[0]}")
        if bajos := temas.contraste_bajo(completos):
            texto, fondo, razon = bajos[0]
            raise ValueError(f"{donde}: «{texto}» sobre «{fondo}» se lee mal (contraste {razon:.1f}, mínimo "
                             f"{temas.MIN_CONTRASTE})")
        tipo = f"plugin_{nombre}__{clave}"
        resultado[tipo] = {"clave": tipo, "nombre": titulo, "base": base, "colores": completos, "usuario": False,
                           "plugin": nombre}
    return resultado


_PARAMS_ESTILO = ("style", "environment", "shadows", "reflections", "ambient_occlusion", "ground_plane")


def _validar_estilos(plugin, nombre):
    """{plugin_<id>__<estilo>: {plugin, titulo, params}} con el estilo y el entorno que existen y los efectos como bool."""
    from .nucleo import render_cpu, render_estilos
    resultado = {}
    for clave, (titulo, params) in plugin._estilos.items():
        donde = f"Estilo visual «{clave}»"
        if not params or set(params) - set(_PARAMS_ESTILO):
            raise ValueError(f"{donde}: `params` lleva al menos uno de {', '.join(_PARAMS_ESTILO)}")
        if "style" in params and params["style"] not in render_estilos.ESTILOS:
            raise ValueError(f"{donde}: style es {', '.join(render_estilos.ESTILOS)}")
        if "environment" in params and params["environment"] not in render_cpu.ENTORNOS:
            raise ValueError(f"{donde}: el entorno {params['environment']!r} no existe (entornos: {', '.join(render_cpu.ENTORNOS)})")
        if any(type(v) is not bool for k, v in params.items() if k not in ("style", "environment")):
            raise ValueError(f"{donde}: los efectos son verdadero o falso")
        resultado[f"plugin_{nombre}__{clave}"] = {"plugin": nombre, "titulo": titulo, "params": dict(params)}
    return resultado


def _contextos(donde, contexto, campos):
    """El contexto declarado o, si es None, el del primer campo de selección obligatorio."""
    from .api import cinta_personal
    if contexto is None:
        for campo in campos:
            _clave, _etiqueta, tipo, extras = partes_campo(campo)
            if (seleccion := tipos_seleccion(tipo)) and not extras.get("opcional"):
                return tuple(t for t in seleccion[0] if t in cinta_personal.CONTEXTOS)
        return ()
    if not isinstance(contexto, (tuple, list)) or any(c not in cinta_personal.CONTEXTOS for c in contexto):
        raise ValueError(f"{donde}: «contexto» es una tupla de {', '.join(cinta_personal.CONTEXTOS)}")
    return tuple(contexto)


def _validar_barras(plugin, nombre, ocupados, comandos):
    """{tipo: declaración} de las barras: cada botón es del plugin o un comando nativo."""
    from .api.catalogo_atajos import CATALOGO
    from .api.atajos import de_plugin
    resultado = {}
    for clave, (titulo, botones, icono, ayuda) in plugin._barras.items():
        tipo = f"plugin_{nombre}__{clave}"
        donde = f"Barra «{clave}»"
        if tipo in ocupados or clave in plugin._herramientas:
            raise ValueError(f"{donde}: el nombre ya está en uso")
        if not isinstance(titulo, str) or not titulo.strip():
            raise ValueError(f"{donde}: falta el título")
        if not _icono_valido(icono) or not isinstance(ayuda, str) or not ayuda.strip():
            raise ValueError(f"{donde}: icono inválido o falta la ayuda")
        if not isinstance(botones, (list, tuple)) or not 1 <= len(botones) <= sdk_interfaz.TOPE_BOTONES:
            raise ValueError(f"{donde}: lleva de 1 a {sdk_interfaz.TOPE_BOTONES} botones")
        claves = []
        for boton in botones:
            propia = boton if boton in comandos else f"plugin_{nombre}__{boton}"
            if propia in comandos:
                claves.append(propia)
            elif boton in CATALOGO and not de_plugin(boton):
                claves.append(boton)
            else:
                raise ValueError(f"{donde}: no existe el botón «{boton}»")
        resultado[tipo] = (sdk_interfaz.Barra(titulo.strip(), claves), (), icono, ayuda)
    return resultado


def _validar_paneles(plugin, nombre, ocupados):
    resultado = {}
    for clave, (titulo, funcion, icono, ayuda) in plugin._paneles.items():
        tipo = f"plugin_{nombre}__{clave}"
        if tipo in ocupados:
            raise ValueError(f"Panel «{clave}»: el nombre ya lo usa una operación")
        if not callable(funcion) or not isinstance(titulo, str) or not titulo.strip():
            raise ValueError(f"Panel «{clave}»: falta el título o la función")
        if not _icono_valido(icono) or not isinstance(ayuda, str) or not ayuda.strip():
            raise ValueError(f"Panel «{clave}»: icono inválido o falta la ayuda")
        resultado[tipo] = (_Panel(titulo.strip(), funcion), (), icono, ayuda)
    return resultado


def _validar_acciones(plugin, nombre, ocupados):
    resultado = {}
    for clave, (titulo, funcion, campos, icono, ayuda, valores) in plugin._acciones.items():
        tipo = f"plugin_{nombre}__{clave}"
        donde = f"Acción «{clave}»"
        if tipo in ocupados or clave in plugin._herramientas:
            raise ValueError(f"{donde}: el nombre ya está en uso")
        if not callable(funcion) or not isinstance(titulo, str) or not titulo.strip():
            raise ValueError(f"{donde}: falta el título o la función")
        if not _icono_valido(icono) or not isinstance(ayuda, str) or not ayuda.strip():
            raise ValueError(f"{donde}: icono inválido o falta la ayuda")
        if len(campos) > _TOPE_CAMPOS or any(len(c) not in (3, 4) for c in campos):
            raise ValueError(f"{donde}: hasta {_TOPE_CAMPOS} campos (clave, etiqueta, tipo[, extras])")
        claves = [c[0] for c in campos]
        if len(set(claves)) != len(claves) or set(valores) - set(claves):
            raise ValueError(f"{donde}: campo repetido o un valor sin campo")
        valores = dict(valores)
        for c in campos:     # las selecciones empiezan vacías, como en PARAMS
            if c[0] not in valores and c[2] != "calculado":
                seleccion = tipos_seleccion(c[2])
                if c[2] != "cuerpo" and not seleccion:
                    raise ValueError(f"{donde}, campo «{c[0]}»: falta su valor en «valores»")
                valores[c[0]] = "" if c[2] == "cuerpo" else [] if seleccion[1] else None
        accion = Accion(titulo.strip(), funcion, campos, valores)
        accion.__name__ = donde
        if clave in plugin._vivas:
            if not _botones_validos(plugin._vivas[clave]):     # B-2145: aislado, los botones los manda el hijo
                raise ValueError(f"{donde}: botones inválidos")
            accion.viva, accion.botones = True, plugin._vivas[clave]
        accion.plugin = nombre          # B-1306: a su perfil de aislamiento se le abren los archivos que la persona elige
        for i, c in enumerate(campos):
            if len(c) == 4 and isinstance(c[3], dict) and "asa" in c[3]:
                raise ValueError(f"{donde}: las asas necesitan una operación con vista previa")
            _validar_campo(accion, c, campos[:i])
        _validar_inicial_de(plugin, donde, campos)
        sdk_vista.validar_controles(donde, campos, tipos_seleccion)
        resultado[tipo] = (accion, campos, icono, ayuda)
    return resultado


def _botones_validos(botones):
    """Hasta 6 pares (clave sin repetir, texto de 1 a 30 letras): lo que entra en una tarjeta viva."""
    return (len(botones) <= 6
            and all(len(b) == 2 and _id_valido(b[0]) and isinstance(b[1], str) and 0 < len(b[1].strip()) <= 30 for b in botones)
            and len({b[0] for b in botones}) == len(botones))


def _validar_vistas(plugin, nombre):
    """{tipo: vista(valores, estado)} de los comandos y acciones que la declaran."""
    vistas = {}
    for de, funcion in plugin._vistas.items():
        if not callable(funcion):
            raise ValueError(f"«vista» es una función (valores, estado): {funcion!r}")
        vistas[f"plugin_{nombre}__{de}" if isinstance(de, str) else de.TIPO] = funcion
    return vistas


def _validar_bocetos(plugin, nombre, ocupados):
    resultado = {}
    for clave, (titulo, funcion, campos, valores, puntos, icono, ayuda, asas) in plugin._bocetos.items():
        tipo = f"plugin_{nombre}__{clave}"
        donde = f"Comando de boceto «{clave}»"
        if tipo in ocupados or clave in plugin._herramientas:
            raise ValueError(f"{donde}: el nombre ya está en uso")
        if not callable(funcion) or not isinstance(titulo, str) or not titulo.strip():
            raise ValueError(f"{donde}: falta el título o la función")
        if not _icono_valido(icono) or not isinstance(ayuda, str) or not ayuda.strip():
            raise ValueError(f"{donde}: icono inválido o falta la ayuda")
        if len(campos) > CAMPOS_VISIBLES or set(valores) != {c[0] for c in campos if c}:
            raise ValueError(f"{donde}: hasta {CAMPOS_VISIBLES} campos, cada uno con su valor en «valores»")
        declaracion = sdk_boceto.ComandoBoceto(titulo.strip(), funcion, campos, valores, puntos, icono, ayuda, asas)
        sdk_boceto.validar_campos(declaracion)
        resultado[tipo] = declaracion
    return resultado


def _herramienta_de_panel(declaracion, prefijo):
    def mostrar_panel(sesion):
        """Devuelve lo que muestra el panel del plugin."""
        return sdk_interfaz.resultado_de_panel(declaracion.funcion(sesion), prefijo)
    return mostrar_panel


def _herramienta_de_barra(tipo, declaracion):
    def barra_plugin(sesion, visible: bool | None = None):
        """
        visible: true abre la barra sobre la vista y false la cierra; si falta, solo la describe.
        """
        from .api.errores import error
        from .api.herramientas_preferencias import _ajustes
        ajustes = _ajustes()
        if visible is not None and not sdk_interfaz.ver_barra(ajustes, tipo, visible):
            raise error("FILE_ERROR", "No se pudieron guardar las preferencias.")
        return {"toolbar": tipo, "title": declaracion.ETIQUETA, "tools": list(declaracion.claves),
                "visible": tipo not in sdk_interfaz.barras_ocultas(ajustes)}
    return barra_plugin


def _publicar_comandos(atajos, secciones):
    """Añade los comandos autorizados a los catálogos sin importar Qt."""
    for tipo, (clase, _campos, _icono, _ayuda) in COMANDOS_VISUALES.items():
        atajos[tipo] = (clase.ETIQUETA, "")
    for tipo, declaracion in BOCETOS.items():
        atajos[f"sk_{tipo}"] = (declaracion.ETIQUETA, "")
    if COMANDOS_VISUALES:
        base = secciones["UTILIDADES/COMPLEMENTOS"]
        # El menú contiene todos; solo los primeros tres son botones grandes de fábrica.
        secciones["UTILIDADES/COMPLEMENTOS"] = list(dict.fromkeys([*base, *list(COMANDOS_VISUALES)[:3]]))


def _cargar_plugins(registrar, catalogo, operaciones=None, solo=None):
    """Carga solo los plugins autorizados al arrancar; revierte el registro fallido.

    Un `.whl` corre en su propio proceso (`sdk_proceso`); un plugin que llega como entry point de pip corre dentro de
    OmniCAD sin aislar: esos paquetes deben ser de confianza. La lista vacía no descubre ni importa paquetes. `solo`: el ID que recarga `sdk_recarga`.
    """
    if solo is None:
        try:
            sdk_paquetes.purgar_pendientes(carpeta_datos() / "plugins")    # ruedas que no se pudieron borrar (B-1225); antes de instalar (B-1332)
        except Exception:
            _LOG.exception("No se pudieron borrar las ruedas pendientes")
        try:
            from . import sdk_fabrica
            sdk_fabrica.aprovisionar()      # primer arranque: los plugins de fábrica quedan instalados y activos (P-570)
        except Exception:
            _LOG.exception("No se pudieron poner los plugins de fábrica")
        try:
            from . import sdk_ejecutor_nativo, sdk_gestor_nativo
            sdk_gestor_nativo.limpiar()     # restos de una instalación nativa cortada por una caída
            sdk_ejecutor_nativo.limpiar()   # carpetas de trabajos de un OmniCAD que se cerró
        except Exception:
            _LOG.exception("No se pudieron limpiar los temporales de plugins nativos")
    from . import sdk_comandos_nativos
    nativos = sdk_comandos_nativos.activos()     # .omplugin autorizados con su tarjeta en el manifiesto (P-442)
    macros = sdk_macros.activas()                # macros grabadas por la persona: un plugin interno, solo datos (P-447)
    if solo == sdk_macros.ID and not macros:
        return                                   # la última macro se borró: ya no queda nada que cargar
    permitidos = tuple(dict.fromkeys((*autorizados(), *nativos, *macros))) if solo is None else (solo,)
    if not permitidos:
        return
    try:
        entradas = tuple(_entradas())
    except Exception:
        _LOG.exception("No se pudieron descubrir plugins")
        return
    fechas = {}
    if solo is None and DIFERIR_SIN_MANIFIESTO:
        permitidos = _diferir(permitidos, entradas)
    adelantados = _adelantar_aislados(permitidos, entradas) if solo is None else {}
    preparados = {}     # id → (Plugin, ruta): se importan todos antes de registrar, para cargar primero lo que otro necesita
    for nombre in permitidos:
        try:
            if not _id_valido(nombre):
                raise ValueError("Nombre de plugin inválido")
            if nombre in macros:
                plugin, ruta = sdk_macros.plugin_de(macros[nombre]), None
            elif nombre in nativos:
                plugin, ruta = sdk_comandos_nativos.plugin_de(nombre, nativos[nombre]), None
            else:
                coincidencias = [(punto, ruta) for punto, ruta in entradas if punto.name == nombre]
                if len(coincidencias) != 1:
                    raise ValueError("Plugin ausente o duplicado")
                punto, ruta = coincidencias[0]
                _cerrar_anfitrion(nombre)
                if nombre in adelantados:
                    plugin = adelantados[nombre].result()
                else:
                    plugin = _cargar_aislado(nombre, ruta) if ruta is not None else sdk_paquetes.cargar(punto, ruta)
                if isinstance(plugin, Plugin):
                    plugin.version = _version_de_paquete(punto, ruta)
            if not isinstance(plugin, Plugin):
                raise ValueError("El punto de entrada debe ser un objeto Plugin (plugin = Plugin(2))")
            preparados[nombre] = (plugin, ruta)
        except Exception as exc:
            ERRORES_CARGA[nombre] = str(exc) or type(exc).__name__
            _LOG.warning("No se pudo cargar el plugin %s: %s", nombre, ERRORES_CARGA[nombre])
    for nombre in _con_dependencias_primero(preparados):
        plugin, ruta = preparados[nombre]
        if solo is None and ruta is not None and any(d in PENDIENTES_CARGA for d in plugin._requiere):
            PENDIENTES_CARGA[nombre] = ruta         # B-2155: se registra después de lo que necesita
            continue
        anterior = catalogo.copy()
        tipos = operaciones.TIPOS_OPERACION if operaciones is not None else None
        anteriores = tipos.copy() if tipos is not None else None
        try:
            if plugin.version_api != VERSION_API:
                raise ValueError(f"El plugin usa la API {plugin.version_api!r}; esta OmniCAD tiene la API {VERSION_API}")
            if plugin.sdk_minimo is not None and _version(plugin.sdk_minimo) > _version(VERSION_SDK):
                raise ValueError(f"El plugin necesita el SDK {plugin.sdk_minimo}; esta OmniCAD tiene el {VERSION_SDK}")
            _validar_requiere(plugin, nombre, catalogo)
            if not (plugin._herramientas or plugin._operaciones or plugin._paneles or plugin._acciones or plugin._eventos
                    or plugin._formatos or plugin._bocetos or plugin._barras or plugin._temas
                    or plugin._menus or plugin._iconos or plugin._estilos):
                raise ValueError("Plugin vacío: declará una herramienta, operación, panel, acción, boceto, formato, "
                                 "tema, estilo visual o evento")
            formatos = sdk_formatos_archivo.preparar(plugin, nombre)
            _registrar_operaciones(plugin, nombre, operaciones)
            comandos = _validar_comandos(plugin)
            ubicaciones = _validar_ubicaciones(plugin)
            siguientes = _validar_siguientes(plugin, nombre, comandos)
            comandos.update(_validar_paneles(plugin, nombre, set(comandos) | set(tipos or ())))
            comandos.update(_validar_acciones(plugin, nombre, set(comandos) | set(tipos or ())))
            for clave, contexto in plugin._contextos.items():      # paneles y acciones en el clic derecho (SDK 1.23)
                tipo = f"plugin_{nombre}__{clave}"
                if de := _contextos(f"«{clave}»", contexto, comandos[tipo][1]):
                    ubicaciones[tipo] = (None, de)
            comandos.update(_validar_barras(plugin, nombre, set(comandos) | set(tipos or ()), comandos))
            bocetos = _validar_bocetos(plugin, nombre, set(comandos) | set(tipos or ()))
            vistas = _validar_vistas(plugin, nombre)
            temas_de_color = _validar_temas(plugin, nombre)
            menus = _validar_menus(plugin, nombre, comandos)
            clic_derecho = _validar_clic_derecho(plugin, nombre, comandos)
            estilos = _validar_estilos(plugin, nombre)
            _validar_migraciones(plugin, nombre)
            paquetes = _validar_iconos(plugin, nombre)
            for clave, (descripcion, modifica, funcion) in plugin._herramientas.items():
                # El separador doble evita colisiones entre IDs y nombres de herramienta.
                if "__" in clave or clave.startswith("_"):
                    raise ValueError(f"Herramienta {clave!r}: sin «__» ni «_» al empezar")
                registrar(f"plugin_{nombre}__{clave}", "avanzado", descripcion,
                          modifica=modifica)(funcion)
            for clave, (titulo, _f, _i, _a) in plugin._paneles.items():
                tipo = f"plugin_{nombre}__{clave}"
                registrar(tipo, "avanzado", f"Panel «{titulo}» del plugin {nombre}: devuelve su texto.")(
                    _herramienta_de_panel(comandos[tipo][0], f"plugin_{nombre}__"))
            for clave in plugin._acciones:
                tipo = f"plugin_{nombre}__{clave}"
                accion, _campos, _icono, ayuda = comandos[tipo]
                registrar(tipo, "avanzado", _descripcion_accion(accion, ayuda), modifica=True)(herramienta_de_accion(accion))
            for clave in plugin._barras:
                tipo = f"plugin_{nombre}__{clave}"
                barra = comandos[tipo][0]
                registrar(tipo, "avanzado", f"Barra «{barra.ETIQUETA}» del plugin {nombre}: abre o cierra sus botones.",
                          modifica=True, transaccion=False)(_herramienta_de_barra(tipo, barra))
            for tipo, declaracion in bocetos.items():
                registrar(tipo, "boceto", sdk_boceto.descripcion(declaracion), modifica=True)(
                    sdk_boceto.herramienta_de_boceto(declaracion))
            COMANDOS_VISUALES.update(comandos)
            sdk_formatos_archivo.REGISTRADOS.update(formatos)
            UBICACIONES.update(ubicaciones)
            SIGUIENTES.update(siguientes)
            BOCETOS.update(bocetos)
            VISTAS.update(vistas)
            _temas_ui().PLUGINS.update(temas_de_color)
            MENUS.update(menus)
            CLIC_DERECHO.update(clic_derecho)
            ESTILOS_VISUALES.update(estilos)
            ICONOS.update(paquetes)
            for evento, funcion in plugin._eventos:
                _MANEJADORES.setdefault(evento, []).append((nombre, funcion))
            plugin.id = nombre
            CARGADOS[nombre] = plugin
            ERRORES_CARGA.pop(nombre, None)
            if DIFERIR_SIN_MANIFIESTO and ruta is not None:
                _guardar_botones(nombre)
            emitir("arranque", None, None, solo=nombre)
            if comandos and ruta is not None:
                with suppress(OSError):
                    fechas.update(dict.fromkeys(comandos, ruta.stat().st_mtime_ns))
        except Exception as exc:
            catalogo.clear()
            catalogo.update(anterior)
            if tipos is not None:
                tipos.clear()
                tipos.update(anteriores)
            if host := getattr(plugin, "_anfitrion", None):
                host.cerrar()
            ERRORES_CARGA[nombre] = str(exc) or type(exc).__name__
            _LOG.warning("No se pudo cargar el plugin %s: %s", nombre, ERRORES_CARGA[nombre])
    if fechas:
        # La rueda local se escribe al instalar o actualizar. Solo cambia el orden de presentación.
        recientes = sorted(COMANDOS_VISUALES.items(), key=lambda par: fechas.get(par[0], 0), reverse=True)
        COMANDOS_VISUALES.clear()
        COMANDOS_VISUALES.update(recientes)


def _temas_ui():
    """`ui.temas`, que no importa Qt al cargarse: se pide acá para que `sdk` tampoco lo importe."""
    from .ui import temas
    return temas


# ---------------------------------------------------------------- API pública de geometría y pasos (SDK 1.8, P-405)
# Un plugin importa solo de acá. Las firmas las cuida tests/test_sdk_firmas.py. Se importan al pedirlas porque
# timeline y api importan este módulo.
_GEO = ("caja", "cilindro", "extruir", "cortar_varias", "unir_todos", "trasladar", "volumen", "centro_masa",
        "es_valida", "longitud", "caja_envolvente", "booleano", "desfasar_cara", "solevar",
        "texto_a_caras", "rotar", "transformar", "compuesto", "se_tocan")
_GEO_SDK = ("cara_plana", "chaflan", "empalme", "largo_ruta", "punto_en_ruta", "dividir_cuerpo", "mapa_de_cara",
            "muestrear_cara")     # P-501 · viven en sdk_geo.py
_PUBLICOS = {
    "Operacion": "timeline.operaciones", "ErrorOperacion": "timeline.operaciones",
    "aplicar_resultado": "timeline.operaciones", "dependencias_de": "timeline.entidades",
    "como_plano": "timeline.entidades", "como_eje": "timeline.entidades", "como_punto": "timeline.entidades",
    "error": "api.errores",
    "Compuesta": "sdk_compuesto", "OperacionMotor": "sdk_motor",
}


def __getattr__(nombre):
    if nombre == "geo":
        from .nucleo import geometria
        from . import sdk_geo
        valor = SimpleNamespace(**{n: getattr(geometria, n) for n in _GEO}, **{n: getattr(sdk_geo, n) for n in _GEO_SDK})
    elif nombre in _PUBLICOS:
        valor = getattr(import_module(f".{_PUBLICOS[nombre]}", __package__), nombre)
    else:
        raise AttributeError(f"module {__name__!r} has no attribute {nombre!r}")
    globals()[nombre] = valor
    return valor
