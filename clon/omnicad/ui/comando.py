# -*- coding: utf-8 -*-
"""
Diálogos de comando al estilo de Fusion 360.

En Fusion cada comando (Extruir, Empalme, Agujero…) abre un panel flotante sobre el lienzo con
filas de SELECCIÓN ("Seleccionar" → se elige en la vista 3D), medidas con expresiones, listas de
opciones y casillas; el modelo muestra una VISTA PREVIA en vivo y Aceptar agrega el paso al
timeline. Acá:
  - `Comando` describe un comando de forma declarativa: sus campos, cómo arma la operación del
    timeline (`construir`) y cómo leer una operación existente para editarla (`desde_op`).
  - `PanelComando` es el panel: arma los widgets, maneja la selección en el visor (filtros,
    resalte, avance automático al siguiente campo) y pide la vista previa al documento.
Las selecciones se guardan como referencias serializables (`timeline.entidades`), así la
operación sigue apuntando a "su" cara o arista al recalcular.
"""
import html
import os
import re
import logging
import time
from contextvars import ContextVar

from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QAccessible, QColor, QKeySequence, QPainter
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QButtonGroup, QCheckBox, QComboBox, QFrame, QGridLayout,
                               QHBoxLayout, QHeaderView, QLabel, QLayout, QLineEdit, QMenu, QPlainTextEdit, QPushButton, QScrollArea,
                               QSizePolicy, QSlider, QSpinBox, QStyle, QStyleOptionButton, QTabBar, QTableWidget, QTableWidgetItem, QToolButton, QVBoxLayout,
                               QWidget)

from ..timeline.documento import ErrorDocumento
from ..timeline.operaciones import VERSIONES_QUE_SE_RENUEVAN
from ..timeline.parametros import ANGULO, ESCALAR, LONGITUD, SIN_DIMENSION, ErrorExpresion, acotar, evaluar
from .. import deshabilitado, registro_uso, sdk
from ..registro_uso.ganchos import aviso as registrar_aviso
from ..registro_uso.ganchos import error as registrar_error
from . import formato, preajustes_ui, tarjeta_simple, temas
from .campo_expresion import CampoExpresion
from .campo_medida import en_pantalla
from .formulario import (ANCHO_ETIQUETA, ANCHOS, NumeroDecimal, NumeroEntero, Seccion, armar_cabecera, describir_ref, recordar_en_experto,
                         describir_seleccion, fila_mensaje, poner_mensaje, texto_filtros, un_renglon)
from .iconos import icono
from .tipos_cuerpo import icono_cuerpo


# Vista previa «lo último gana» (P-41): cuánto se espera antes del próximo cálculo sigue a lo que costó el último.
PREVIA_CUADRO_MS, PREVIA_ESPERA_MAX_MS = 12, 220
# Operaciones cuya previa pasa de ~40 ms sobre un cuerpo de muchas caras (docs/auditorias/previa-comandos-*.md): se
# calculan en un proceso aparte para que la ventana no se congele. Sobre cuerpos chicos siguen en el proceso (< 33 ms).
TIPOS_PESADOS, CARAS_PESADAS = ("vaciado", "empalme", "chaflan", "primitiva", "patron", "multitransformar",
                                "desfase_cara", "engrosar", "sup_desfase"), 64
# FL-1: toda otra previa que toca el kernel también va aparte, salvo la que con los mismos datos (sin contar los valores
# tecleados) tardó menos de esto la última vez. Las pruebas (y quien quiera, como escape) la piden en la ventana con
# OMNICAD_PREVIA_EN_VENTANA=1.
PREVIA_EN_VENTANA_MS = 30
# Planos, ejes y puntos de construcción: cuentas de geometría, sin booleanas ni mallas. Su previa siempre va en la ventana
# (instantánea); el proceso aparte rehacía el documento entero para mostrar un plano (B-759: «Calculando…» eterno).
# Lienzo y Calcomanía tampoco, y además la previa aparte solo trae mallas de cuerpos: la imagen no se veía (B-2364).
TIPOS_LIVIANOS = ("plano", "eje", "punto", "lienzo")
PREVIA_APARTE = os.environ.get("OMNICAD_PREVIA_EN_VENTANA") != "1"
ANCHO_VENTANA_CHICA, ANCHO_TARJETA_CHICA = 1100, 300     # B-1200: bajo ese ancho de ventana, la tarjeta de Mover mide 300 px
# Comandos cuya sección «Más opciones» quedó abierta (se recuerda mientras dure la sesión: no hace falta reabrirla cada vez).
_SECCIONES_ABIERTAS = set()
# B-973: «-», «+», «.» o «-.» solos son un número a medio escribir, no un error de sintaxis (en el campo con el foco)
_A_MEDIO_TECLEAR = re.compile(r"\s*[-+]?\.?\s*")


def _firma_previa(op):
    """Lo que decide cuánto cuesta la previa de `op`, salvo los valores tecleados (FL-1)."""
    # una imagen embebida (31 MB) por su hash: `repr` la copiaba en cada actualización (B-2365)
    return op.TIPO, repr({k: hash(v) if isinstance(v, str) and len(v) > 4096 else v
                          for k, v in op.p.items() if k not in op.EXPRESIONES})


def _magnitud_previa(ctx, op):
    """B-438: el mayor valor tecleado de `op` (mm o grados): la firma no lo mira, pero un valor mucho más grande que el
    de la última previa rápida puede tardar mucho más (desfase de superficie de 1000 mm: 2 s en la ventana)."""
    mayor = 0.0
    for k in op.EXPRESIONES:
        try:
            mayor = max(mayor, abs(float(ctx.evaluar(op.p[k]))))
        except Exception:  # noqa: BLE001 — un valor a medio escribir no cuenta
            pass
    return mayor


def _ids_cuerpo(p):
    """Ids de los cuerpos que nombra una operación: claves `cuerpo` (referencias a aristas y caras), `cuerpos` y `objetivo`."""
    ids, pila = set(), [p]
    while pila:
        x = pila.pop()
        if isinstance(x, dict):
            for k, v in x.items():
                if k in ("cuerpo", "cuerpos", "objetivo") and isinstance(v, str):
                    ids.add(v)
                elif k in ("cuerpos", "objetivo") and isinstance(v, list):
                    ids.update(e for e in v if isinstance(e, str))
                if isinstance(v, (dict, list)):
                    pila.append(v)
        elif isinstance(x, list):
            pila.extend(e for e in x if isinstance(e, (dict, list)))
    return ids


log = logging.getLogger(__name__)

class ErrorComando(ValueError):
    """Faltan datos para armar la operación (se muestra en el panel, no es un error del modelo)."""


class ErrorArchivo(ErrorComando):
    """El archivo elegido no se puede leer o no sirve: es un error, no algo que falte elegir (B-1693)."""


class ErrorSeleccion(ErrorComando):
    """La selección no sirve para el campo indicado."""

    def __init__(self, campo, mensaje):
        super().__init__(mensaje)
        self.campo = campo


def _texto_seguro(funcion, valores, defecto=""):
    """Texto de una función de tarjeta (`grupo`/`grupo_hint`/`etiqueta_si`): si tira, vale el defecto."""
    try:
        texto = funcion(valores)
    except Exception:      # noqa: BLE001 — una función de comando que falla no tumba el panel
        return defecto
    return texto if isinstance(texto, str) else defecto


# ---------------------------------------------------------------- campos
class Campo:
    """Un control del panel. Jerarquía (docs/auditorias/ui_paneles_2026-10-31.md): los campos son imprescindibles o
    frecuentes por defecto y van a la vista; `avanzado=True` los manda a la sección plegable «Más opciones» (solo lo poco
    frecuente: nunca lo necesario para completar la operación). `seccion` los pone en una sección plegable con ese título
    (la «Configuración de la forma» del Agujero): abierta por defecto, salvo que el título esté en `Comando.PLEGADAS`.
    `pestana` los lleva a otra pestaña del panel (la «Análisis» de Barrido). `grupo` los junta bajo un subtítulo;
    `visible_si` los muestra solo en el modo que corresponde; `etiqueta_si(valores)` cambia la etiqueta según el modo
    (p. ej. «Extensión total» o «Separación entre instancias»); `motivo_si(valores)` lo deja en gris y devuelve por qué
    (None: habilitado). `grupo` también puede ser una función `grupo(valores) -> str` (el subtítulo cambia con el
    modo) y `grupo_hint(valores) -> str` pone un texto chico a la derecha del subtítulo. `etiqueta_arriba` pone la
    etiqueta sobre el control en vez de a la izquierda, y `al_lado` comparte la fila con el campo siguiente."""

    def __init__(self, clave, etiqueta, defecto=None, visible_si=None, ayuda="", grupo=None, avanzado=False,
                 etiqueta_si=None, seccion=None, pestana=None, motivo_si=None, grupo_hint=None,
                 etiqueta_arriba=False, al_lado=False):
        self.clave, self.etiqueta, self.defecto, self.visible_si, self.ayuda = clave, etiqueta, defecto, visible_si, ayuda
        self.grupo, self.avanzado, self.etiqueta_si, self.seccion, self.pestana = grupo, avanzado, etiqueta_si, seccion, pestana
        self.motivo_si = motivo_si
        self.grupo_hint, self.etiqueta_arriba, self.al_lado = grupo_hint, etiqueta_arriba, al_lado


class Seleccion(Campo):
    """Fila "Seleccionar": `filtros` es un subconjunto de visor3d.FILTROS; maximo=None = sin límite. `texto_boton` fija el
    texto del botón vacío (sin él, dice qué tipos acepta). `oculta`: se elige en el lienzo sin fila en el panel (Medir).
    `sin_resalte`: lo elegido no se pinta de azul (los análisis: el resalte taparía lo que pintan). `filtros_si(valores)`:
    lo que se puede elegir en la vista según el modo (Extruir sólida no toma curvas sueltas); sin él, `filtros`.
    `desvio(valores, hit, ctx)`: a qué campo pasa lo que se toca y no cumple la condición de este, como `(clave,
    otros_valores)`, o None si entra acá (Extruir: una cara de otro plano es el «Hasta objeto», B-338). Entra sola en
    ese campo, reemplazando lo que tenía (si ese otro campo admite varios, se suma: B-340); tocarla otra vez la saca."""

    lazo = False      # varios de aristas, vértices o caras planas: la ventana y el lazo también los toman (plugins)
    cuerpo_primero = False   # B-2576: admite cuerpos y caras, y un clic toma el cuerpo (la cara: mantener apretado)
    toma_clics = False   # B-2575: optativo que define la operación: se activa al aparecer y recibe el clic de su tipo
    destino = None    # SDK 1.86: función(hit) de una fila de un «repetible»; lo tocado va ahí y no a `valores`

    def __init__(self, clave, etiqueta, filtros, minimo=1, maximo=1, texto_boton="", oculta=False, sin_resalte=False,
                 filtros_si=None, desvio=None, solo_contorno=False, **kw):
        super().__init__(clave, etiqueta, [], **kw)
        self.solo_contorno = solo_contorno   # B-2395: lo elegido se marca sin relleno (taparía la imagen)
        self.filtros, self.minimo, self.maximo, self.texto_boton = set(filtros), minimo, maximo, texto_boton
        self.oculta, self.sin_resalte, self.filtros_si, self.desvio = oculta, sin_resalte, filtros_si, desvio


class ListaSeleccion(Seleccion):
    """Selección que se ve como tabla con + y ✕ (Perfiles y Raíles de Solevación). `celda(panel, i, n)`: el widget de la
    segunda columna de la fila i de n. La fila elegida queda en `valores["fila_<clave>"]`."""
    ancho_completo = True

    def __init__(self, clave, etiqueta, filtros, minimo=1, maximo=None, celda=None, **kw):
        super().__init__(clave, etiqueta, filtros, minimo, maximo, **kw)
        self.celda = celda


class Expresion(Campo):
    """`rango`: intervalo abierto; `validar(valor)`: regla numérica del núcleo. Ambos marcan el campo en rojo."""

    def __init__(self, clave, etiqueta, defecto="10 mm", tipo=LONGITUD, rango=None, en_esquema=False, validar=None,
                 vacio_ok=False, **kw):
        super().__init__(clave, etiqueta, defecto, **kw)
        self.vacio_ok = vacio_ok           # B-1450: vacío es válido (el paso usa su valor por defecto): ni rojo ni bloquea Aceptar
        self.tipo, self.rango, self.validar = tipo, rango, validar
        self.en_esquema = en_esquema       # FU-2: su caja va sobre el dibujo de un `Personalizado` posterior (sin fila propia)


class Opciones(Campo):
    """Lista desplegable. `opciones`: dict clave → texto (o (texto, ícono)). `motivo_opcion_si(valores, opción)` deja
    esa sola opción en gris y devuelve por qué (None: habilitada)."""

    def __init__(self, clave, etiqueta, opciones, defecto=None, motivo_opcion_si=None, **kw):
        super().__init__(clave, etiqueta, defecto if defecto is not None else next(iter(opciones)), **kw)
        self.opciones = opciones
        self.motivo_opcion_si = motivo_opcion_si


class OpcionesVivas(Opciones):
    """Lista desplegable que depende de otros valores: `listar(valores)` da el dict de opciones y se vuelve a pedir con
    cada cambio (Designación según el Tamaño: un campo por tamaño serían miles)."""

    def __init__(self, clave, etiqueta, listar, defecto="", **kw):
        super().__init__(clave, etiqueta, {}, defecto, **kw)
        self.listar = listar


class Botones(Opciones):
    """Fila de íconos excluyentes (Tipo de agujero, Operación de Combinar…): el mismo valor que `Opciones`, un botón por
    opción y su nombre en el tooltip. `opciones`: dict clave → (texto, ícono). Con `lado` mayor y `por_fila` se ve como un
    mosaico de miniaturas que baja de renglón (SDK 1.41, «iconos» de un campo de plugin)."""

    def __init__(self, clave, etiqueta, opciones, defecto=None, lado=20, por_fila=None, **kw):
        super().__init__(clave, etiqueta, opciones, defecto, **kw)
        self.lado, self.por_fila = lado, por_fila


class Casilla(Campo):
    def __init__(self, clave, etiqueta, defecto=False, **kw):
        super().__init__(clave, etiqueta, defecto, **kw)


class Alternar(Casilla):
    """Booleano que se ve como un botón con ícono que queda apretado («Cambiar dirección» de Nervio y Red). Con
    `icono_marcado`, apretado cambia de ícono y de nombre: es un modo que se cierra con Terminado («Definir punto de giro»)."""

    def __init__(self, clave, etiqueta, icono_boton, defecto=False, icono_marcado=None, **kw):
        super().__init__(clave, etiqueta, defecto, **kw)
        self.icono_boton, self.icono_marcado = icono_boton, icono_marcado


def entero_de(evaluar, texto, minimo, maximo):
    """P-684: lo que da la cuenta `texto` (`evaluar(texto, tipo)`), si es un entero entre `minimo` y `maximo`; si no,
    ValueError con el motivo en un renglón."""
    try:
        x = evaluar(texto, ESCALAR)
    except ErrorExpresion as exc:
        raise ValueError(str(exc)) from exc
    if abs(x - round(x)) > 1e-9:
        raise ValueError("tiene que dar un número entero")
    if not minimo <= round(x) <= maximo:
        raise ValueError(f"tiene que dar de {minimo} a {maximo}")
    return round(x)


class Entero(Campo):
    """Control entero con `validar(valor)` opcional, igual que Expresion."""

    def __init__(self, clave, etiqueta, defecto=1, minimo=1, maximo=10000, validar=None, expresion=False, **kw):
        super().__init__(clave, etiqueta, defecto, **kw)
        self.minimo, self.maximo = minimo, maximo
        self.validar = validar
        self.expresion = expresion      # P-684: además de un número acepta cuentas y parámetros


class Deslizador(Entero):
    """Número y deslizador sincronizados (Repetición, Opacidad, Isocurvas del análisis); con `decimales`, no entero.
    `sufijo`: la unidad detrás del número («deg»)."""

    def __init__(self, clave, etiqueta, defecto=1, minimo=1, maximo=10000, decimales=0, sufijo="", **kw):
        super().__init__(clave, etiqueta, defecto, minimo, maximo, **kw)
        self.decimales, self.sufijo = decimales, sufijo


class DosTopes(Campo):
    """Dos números y un deslizador con dos topes (Ángulo de desmoldeo y Tolerancia): el valor es [mínimo, máximo] y un
    tope no cruza al otro."""

    def __init__(self, clave, etiqueta, defecto=(0.0, 1.0), minimo=0.0, maximo=1.0, decimales=1, sufijo="", **kw):
        super().__init__(clave, etiqueta, list(defecto), **kw)
        self.minimo, self.maximo, self.decimales, self.sufijo = minimo, maximo, decimales, sufijo


class Texto(Campo):
    def __init__(self, clave, etiqueta, defecto="", **kw):
        super().__init__(clave, etiqueta, defecto, **kw)


class Porcentaje(Entero):
    """Opacidad con casilla de activación y deslizador sincronizado con su número."""
    def __init__(self, clave, etiqueta, defecto=100, **kw):
        super().__init__(clave, etiqueta, defecto, 0, 100, **kw)


class Personalizado(Campo):
    """Campo con un widget propio: `crear(panel)` devuelve el widget y es quien avisa los cambios con
    `panel._cambiar(clave, valor)`. `ancho_completo` lo extiende sobre las dos columnas (sin etiqueta).
    `es_accion`: un botón que actúa sobre otros campos; no es un campo más que llenar (tope de UX-5)."""

    def __init__(self, clave, etiqueta, crear, defecto=None, ancho_completo=False, es_accion=False, **kw):
        super().__init__(clave, etiqueta, defecto, **kw)
        self.crear, self.ancho_completo, self.es_accion = crear, ancho_completo, es_accion


def _resumen(texto):
    """P-146: de un detalle largo, solo el primer tramo (antes de « · ») y sin lo que va entre paréntesis antes de los dos puntos."""
    return re.sub(r" \(.*\)(?=:)", "", texto.split(" · ")[0])


class Info(Campo):
    """Texto de solo lectura calculado con `funcion(valores, ctx) -> str` (resultados de medir…)."""

    def __init__(self, clave, etiqueta, funcion, compacta=False, tenue=False, **kw):
        super().__init__(clave, etiqueta, None, **kw)
        self.funcion = funcion
        self.tenue = tenue              # nota en gris (no es un aviso)
        self.compacta = compacta        # P-146: en el panel solo el primer tramo (antes de « · »); el resto va al tooltip
        self.ancho_completo = not etiqueta          # sin etiqueta el texto ocupa las dos columnas


# ---------------------------------------------------------------- contexto y comando
class ContextoComando:
    """Lo que un comando necesita saber: el documento, la ventana, la operación que se edita (o None)
    y el estado del modelo ANTES del paso (como Fusion al editar una feature)."""

    def __init__(self, doc, ventana=None, op=None):
        self.doc, self.ventana, self.op = doc, ventana, op
        self.indice = doc.indice(op.id) if op is not None else doc.marcador
        self.estado = doc.estado_en(self.indice)
        self.parametros = doc.parametros

    def evaluar(self, expr, tipo=LONGITUD):
        if tipo == ESCALAR:
            valor, dimension = evaluar(expr, tipo, self.parametros.valores(), con_dimension=True)
            if dimension not in (None, SIN_DIMENSION):
                raise ErrorExpresion("Este valor no lleva unidad: escribí solo el número.")
            return valor
        return self.parametros.evaluar(expr, tipo, estricto=tipo != ESCALAR)     # lo que se teclea, como en Fusion

    def nuevo_id(self):
        return self.op.id if self.op is not None else self.doc.nuevo_id()


class Comando:
    def tecla(self, panel, e):
        """Tecla pulsada en el visor con la tarjeta abierta; True si la usó (P-455)."""
        return False

    def deshacer_gesto(self, panel):
        """Ctrl+Z con la tarjeta abierta: True si el comando volvió un paso propio y sigue abierto."""
        return False

    def antes_de_suprimir(self, panel):
        """Supr con la tarjeta abierta: los cuerpos que «Suprimir» tiene que traer elegidos ([]: ninguno, como
        siempre) o None si hay que quedarse en la tarjeta."""
        return []

    CLAVE = ""
    TITULO = ""
    ICONO = ""
    CLASE_OP = None          # para editar: la ventana busca el comando por el TIPO de la operación
    VIVA = False             # P-603: la tarjeta aplica cada cambio al momento y solo se cierra («Cerrar»); ver `confirmar`
    PREVIA = True            # mostrar la vista previa del resultado
    PREVIA_SOBRE = ()        # claves de campos de selección que muestran la previa al pasar el cursor (Preview On Hover)
    OFRECE_PLANOS = False    # B-2378: sin cuerpos, su campo de plano muestra los planos de origen
    CAMPO_PLANO = "plano"    # la clave de ese campo
    TEXTO_ACEPTAR = "Aceptar"
    ERROR_APAGA_ACEPTAR = True    # P-566, B-1522: si la previa da error con estos valores, Aceptar queda gris (falla igual al aceptar)
    ERROR_EN_UN_RENGLON = False   # UX-9: el error del panel se acorta a 1 renglón y el texto entero queda en el tooltip
    SIN_OP = False           # comandos que no agregan un paso al timeline (aspecto, medir…): usan `aplicar`
    # PL2 (Plasticity: teclas de opción a la vista): lo que hace cada tecla MIENTRAS el comando está
    # abierto, p. ej. {"Mayús": "simétrico", "Ctrl": "copiar"}; el panel lo muestra en el pie.
    MODIFICADORES = {}
    ANCHO_PANEL = None       # "simple" | "normal" | "ancho" (ui/formulario.ANCHOS); None = según la cantidad de campos
    PESTANA_PRINCIPAL = "Operación"     # título de la primera pestaña si el comando tiene campos con `pestana`
    INFO = None              # {"titulo", "texto", "consejos", "articulo"}: el botón «i» abre ese `ui/panel_info.PanelInfo`
    PLEGADAS = ()            # títulos de las secciones (`Campo.seccion`) que arrancan cerradas
    AYUDA = ""               # una o dos frases: se ven con el botón «?» de la cabecera (no ocupan el panel)
    # (clave del campo de modo, {valor: (título, ícono)}): la cabecera sigue al modo elegido (Patrón rectangular → circular)
    TITULOS_MODO = None

    def titulo_icono(self, valores):
        """(título, ícono) de la cabecera para estos valores: el del modo elegido si el comando tiene `TITULOS_MODO`."""
        if self.TITULOS_MODO:
            clave, tabla = self.TITULOS_MODO
            if valores.get(clave) in tabla:
                return tabla[valores[clave]]
        return self.TITULO, self.ICONO

    falta = None        # (mensaje, tipo): `construir` armó el paso para que se vea, pero todavía no se puede aceptar

    def titulo_de_edicion(self, titulo, valores):
        """La cabecera al editar un paso."""
        return f"EDITAR {titulo.upper()}"

    def campos(self, ctx):
        return []

    def verificar(self, ctx):
        """Mensaje si el comando no se puede usar ahora (p. ej. no hay cuerpos); None si se puede."""
        return None

    def construir(self, v, ctx):
        raise NotImplementedError

    def desde_op(self, op, ctx):
        return dict(op.p)

    def nombre_nuevo(self, ctx):
        """Nombre del paso nuevo como en Fusion: Empalme1, Empalme2…"""
        base = self.TITULO.split(" ")[0] if self.CLASE_OP is None else self.CLASE_OP.ETIQUETA.split(" ")[0]
        usados = {o.nombre for o in ctx.doc.operaciones}
        n = 1
        while f"{base}{n}" in usados:
            n += 1
        return f"{base}{n}"

    def crear_op(self, clase, v, ctx, /, **params):        # B-2480: un campo de plugin puede llamarse «v» o «ctx»
        """Arma la operación nueva o la versión editada (conserva id, nombre y supresión)."""
        if ctx.op is not None:          # una versión de cálculo se conserva: editar no le cambia el cálculo a una receta vieja (salvo las que se renuevan)
            # Aceptar sin tocar nada no renueva: el paso guardado vuelve tal cual (la pieza cambiaba hasta un 12 % sin avisar)
            if (any(ctx.op.p.get(k) != clase.PARAMS[k] for k in VERSIONES_QUE_SE_RENUEVAN if k in clase.PARAMS)
                    and _sin_tocar(getattr(ctx, "al_abrir", None), v)):
                return ctx.op.copia()
            versiones = {k: v for k, v in ctx.op.p.items() if k.startswith("version_") and k not in VERSIONES_QUE_SE_RENUEVAN and k in clase.PARAMS}
            nueva = clase(ctx.op.id, ctx.op.nombre, ctx.op.suprimida, **{**versiones, **params})
            nueva.reparar_curvas = ctx.op.reparar_curvas     # B-2517: sin cambios, la receta queda igual
            return nueva
        return clase(ctx.doc.nuevo_id(), self.nombre_nuevo(ctx), **params)

    def al_cerrar(self, ctx):
        """Limpieza al cerrar el panel (capas de análisis, colores…)."""

    def resaltes_extra(self, panel):
        """Dibujos que se suman al resalte de lo elegido (lo elegido dentro de las filas de un «repetible», SDK 1.86)."""
        return ()

    def al_elegir(self, panel, clave):
        """Clic en la vista que completó un campo de selección (el centro de un cilindro empieza a dibujar el diámetro)."""

    def analizar_previa(self, v, ctx, estado, visor):
        """Vista previa lista: la pestaña Análisis la pinta (ver `comunes.con_analisis`)."""

    def fila_seleccion(self, panel, clave, texto, detalle, vacio, items, iconos):
        """Lo que muestra la fila de selección `clave`; un comando la reescribe si lo elegido se nombra de otra forma."""
        return texto, detalle, vacio, items, iconos

    def ref_del_navegador(self, panel, ident):
        """Referencia propia del comando para lo tocado en el navegador, o None (se usa la de siempre)."""
        return None

    def sin_resalte_de(self, valores, clave):
        """True si, con estos valores, lo elegido en `clave` no se resalta en la vista."""
        return False

    def dibujo_ayuda(self, v):
        """P-462: clave del dibujito que acompaña a la ayuda «?» según los valores (ver `ui/ayuda_dibujos`), o None."""
        return None

    def previa_lista(self, panel, estado):
        """Vista previa lista, también en cada cuadro de un arrastre: el comando puede ajustar sus valores."""

    def al_tocar_paso(self, panel, op_id):
        """Clic en un paso del timeline con el panel abierto (Simetría y Patrón eligen operaciones así)."""
        panel.elegir_boceto(op_id)

    def preparar_panel(self, panel):
        """Conecta controles dependientes después de crear todos los campos."""

    def al_reordenar(self, panel, clave, nueva):
        """Antes de que las filas de `clave` queden como `nueva` (▲▼, ✕ o clic sobre algo ya elegido)."""

    def al_cambiar(self, panel, clave):
        """Gancho después de cambiar el valor de `clave` (a mano, con un asa o por código): permite ajustar otros
        campos o refrescar un widget propio. No debe cambiar `clave` otra vez sin cuidar la recursión."""

    def aplicar(self, v, ctx):
        """Para los comandos SIN_OP: lo que hace Aceptar."""

    def mostrar(self, v, ctx):
        """Para los comandos SIN_OP: lo que se ve en la vista mientras el diálogo está abierto."""

    def sobre_listo(self, valores):
        """¿Alcanza lo elegido para mostrar la previa de lo que está bajo el cursor? (solo con `PREVIA_SOBRE`)."""
        return True

    def ajustar_hit(self, campo, hit, ctx, visor):
        """Gancho al elegir algo en la vista: puede devolver el hit corregido (p. ej. enganchado al centro de la
        cara). None = sin cambios."""
        return None

    def grupo_de(self, campo, hit, valores, ctx):
        """Gancho al elegir algo: si el clic debe elegir (o quitar) varios a la vez, devuelve sus selecciones
        (p. ej. la cadena tangente de una curva). None = solo lo tocado."""
        return None

    def manipuladores(self, ctx, v):
        """Manipuladores en la vista (`ui/manipuladores.py`: Flecha, Angulo, Triada…) para los valores `v`.
        El panel los recalcula cada vez que cambia un valor; [] = sin manipuladores."""
        return []

    def seleccion_en_previa(self, valores, estado):
        """Con `oculta_seleccion`: lo que se resalta de lo elegido sobre la previa ([primitivas]; None = nada).
        P. ej. lo que quedó de la cara en la rosca modelada (P-145)."""
        return None

    def adaptar_seleccion(self, ctx, seleccion):
        """Lo elegido antes de abrir el comando, antes de repartirlo entre sus campos."""
        return seleccion

    def previa_arrastre(self, panel, op):
        """Vista previa barata con un asa agarrada, sin calcular el paso. True = ya está a la vista."""
        return False

    def previa_vista(self, ctx, v, op):
        """Dibujo extra de la vista previa ([primitivas] de `visor.set_capa`), p. ej. el agujero en rojo.
        Se calcula junto con la vista previa del modelo (no en cada movimiento del ratón)."""
        return None

    def texto_error(self, texto, valores):
        """El error del cálculo dicho con los controles de esta tarjeta (p. ej. «destildá «Modelado»»)."""
        return texto

    def oculta_seleccion(self, valores):
        """True si, con estos valores, la vista previa reemplaza lo elegido (p. ej. la rosca modelada) y el resalte de
        la selección taparía su material: el panel lo quita mientras dure la previa."""
        return False

    # True: con la previa a la vista se eligen los vértices de los cuerpos como estaban (los que crea la previa no se
    # pueden guardar como referencia). Lo demás se sigue eligiendo sobre la previa, que es lo que tapa.
    VERTICES_DE_ANTES = False


# Las mallas del visor mientras una tarjeta lee la operación que se edita: los `desde_op` no las tienen a mano (VEL-22)
_mallas_de_edicion = ContextVar("mallas_de_edicion", default=None)


def hit_desde_ref(ref, estado, mallas=None):
    """Selección (como la que arma el visor al hacer clic) a partir de una referencia guardada: sirve
    para mostrar lo elegido al editar una operación y para la preselección. `mallas`: {id de cuerpo: triángulos} ya
    teselados por el visor; con ellos un cuerpo no se vuelve a teselar solo para resaltarlo (B-883)."""
    import numpy as np

    from ..nucleo import geometria as geo
    from ..timeline import entidades as ent
    from .visor3d import _segmentos, es_curva_construccion, teselar_cuerpo
    hit = {"ref": ref, "tipo": ref.get("tipo"), "dibujo": []}
    try:
        e = ent.resolver(ref, estado)
    except Exception:  # noqa: BLE001 — la referencia perdida se muestra igual (sin resalte)
        return hit
    hit.update(forma=e.forma, cuerpo=e.cuerpo, plano=e.plano, es_linea=e.tipo != "curva_boceto" or e.eje is not None)
    if e.punto is not None:
        hit["punto"] = e.punto       # la medida de un vértice o punto es su posición
    if e.tipo == "curva_boceto":
        hit["construccion"] = es_curva_construccion(e.boceto.boceto, ref["curva"])
    try:
        if e.tipo == "cuerpo":
            tris = (mallas or _mallas_de_edicion.get() or {}).get(ref.get("cuerpo"))
            hit["dibujo"] = [("tris", teselar_cuerpo(e.forma, 0.1)[0] if tris is None else tris, None, 0.35)]
        elif e.tipo in ("cara", "perfil", "componente") and e.forma is not None:
            tris = geo.teselar(e.forma)[0]
            mapa = getattr(e.boceto, "mapa", None) if e.tipo == "perfil" else None
            if mapa is not None:                     # perfil de un boceto sobre una cara curva (P-76): resaltado sobre la cara
                from ..nucleo.envolver import envolver_triangulos
                tris = envolver_triangulos(tris, mapa, caja=getattr(e.boceto, "caja_hoja", None))
            hit["dibujo"] = [("tris", tris, None, 0.45)]
        elif e.tipo in ("arista", "curva_boceto") and e.forma is not None:
            hit["dibujo"] = [("lineas", _segmentos([geo.polilinea_arista(e.forma)]), None, 3.5)]
        elif e.punto is not None:
            hit["dibujo"] = [("puntos", np.array([e.punto], float), None, 9)]
        elif e.tipo == "eje":
            p, d = e.eje
            hit["dibujo"] = [("lineas", np.array([p - d * 60, p + d * 60]), None, 3.5)]
        elif e.tipo == "plano":
            pl, L = e.plano, 40.0
            q = [pl.a_3d(-L, -L), pl.a_3d(L, -L), pl.a_3d(L, L), pl.a_3d(-L, L)]
            hit["dibujo"] = [("tris", np.array([q[0], q[1], q[2], q[0], q[2], q[3]]), None, 0.35)]
    except Exception:  # noqa: BLE001
        pass
    return hit


def hit_de_subforma(ref, sub, puntos):
    """Lo mismo que `hit_desde_ref` para una arista o un vértice cuya subforma (y sus puntos) ya se tienen: el recuadro
    no los vuelve a buscar por la firma, uno por uno, entre todos los del cuerpo."""
    import numpy as np

    from ..nucleo import referencias as refs
    from .visor3d import _segmentos

    if ref["tipo"] == "arista":
        extra, dibujo = {}, ("lineas", _segmentos([puntos]), None, 3.5)
    else:
        punto = refs.punto_de_vertice(sub)
        extra, dibujo = {"punto": punto}, ("puntos", np.array([punto], float), None, 9)
    return {"ref": ref, "tipo": ref["tipo"], "dibujo": [dibujo], "forma": sub, "cuerpo": ref["cuerpo"], "plano": None,
            "es_linea": True, **extra}


def _con_forma(hit, estado):
    """La selección con su forma OCC (los perfiles que elige el visor no la traen): para las medidas."""
    if hit.get("forma") is not None or hit.get("tipo") not in ("perfil", "cara", "arista", "curva_boceto"):
        return hit
    from ..timeline import entidades as ent
    try:
        return dict(hit, forma=ent.resolver(hit["ref"], estado).forma)
    except Exception:  # noqa: BLE001
        return hit


def _origen_de(ref, estado):
    """El objeto del que salen el resalte y la medida de `ref` en `estado` (None si no está): si es otro, se rearma."""
    if ref.get("cuerpo"):
        cuerpo = estado.cuerpos.get(ref["cuerpo"])
        return None if cuerpo is None else cuerpo.forma
    if ref.get("boceto"):
        return estado.bocetos.get(ref["boceto"])
    if ref.get("tipo") in ("plano", "eje", "punto"):
        return {"plano": estado.planos, "eje": estado.ejes, "punto": estado.puntos}[ref["tipo"]].get(ref.get("id"))
    return estado        # componente o paso del timeline: salen de varios cuerpos


def _mismo_lugar(hit, nuevo):
    """True si la cara, arista o vértice de `nuevo` sigue donde estaba el de `hit` (misma caja envolvente)."""
    from ..nucleo import geometria as geo
    if hit.get("forma") is None or nuevo["forma"] is None:
        return False
    a, b = geo.caja_envolvente(hit["forma"]), geo.caja_envolvente(nuevo["forma"])
    return all(abs(x - y) <= 1e-6 for p, q in zip(a, b, strict=True) for x, y in zip(p, q, strict=True))


def hits_al_dia(hits, antes, ahora, mallas=None, estricto=False):
    """B-2157: `hits` elegidos sobre el estado `antes`, vistos en `ahora`: lo que no cambió queda tal cual, lo que cambió
    se rearma (resalte y forma nuevos) y lo que ya no existe se saca. Devuelve la MISMA lista si nada cambió.
    `estricto` (selección sin comando): una cara, arista o vértice que no sigue en su lugar se suelta. La referencia tolera
    cambios para que las operaciones sigan andando y puede caer en otra cara (la de enfrente), que el usuario no eligió."""
    salida, cambio = [], False
    for h in hits:
        if _origen_de(h["ref"], antes) is _origen_de(h["ref"], ahora):
            salida.append(h)
            continue
        cambio = True
        nuevo = hit_desde_ref(h["ref"], ahora, mallas)
        # sin «forma»: la referencia ya no se encuentra
        if "forma" in nuevo and not (estricto and nuevo["tipo"] in ("cara", "arista", "vertice") and not _mismo_lugar(h, nuevo)):
            salida.append(nuevo)
    return salida if cambio else hits


def buscar_misma(lista, hit, estado):
    """Lo de `lista` que es lo mismo que `hit`, o None: la misma referencia o la misma subforma del cuerpo en `estado`.
    Lo tocado sobre una previa que cambia el cuerpo (Unir) trae otra firma para la misma cara del modelo (B-338).
    `hit` se resuelve una vez; lo elegido ya trae su forma (resolver cada uno costaba ~3 ms)."""
    r = hit["ref"]
    pelada = lambda x: {k: v for k, v in x.items() if k not in ("texto", "entorno", "normales")} if isinstance(x, dict) else x  # noqa: E731 — H2: con o sin «texto» es la misma letra
    igual = next((h for h in lista if pelada(h["ref"]) == pelada(r)), None)
    if igual is not None or not isinstance(r, dict) or r.get("cuerpo") is None:   # una ref de texto («Destino A») no tiene subforma
        return igual
    clave = (r.get("tipo"), r.get("cuerpo"))
    candidatos = [h for h in lista if isinstance(h["ref"], dict) and (h["ref"].get("tipo"), h["ref"].get("cuerpo")) == clave]
    if not candidatos:
        return igual
    from ..timeline import entidades as ent
    try:
        real = ent.resolver(r, estado).forma
    except Exception:  # noqa: BLE001 — una referencia que no se resuelve es otra cosa
        return None
    return next((h for h in candidatos if (f := _con_forma(h, estado).get("forma")) is not None and f.IsSame(real)), None)


def hits(refs_lista, estado):
    from ..timeline.entidades import perfiles_al_dia
    # H2: al editar un paso, las letras de un texto que cambió entran como las calcula el timeline
    return [hit_desde_ref(r, estado) for r in perfiles_al_dia(refs_lista, estado)[0] if r]


def hits_cuerpos(ids, estado):
    """Selecciones de cuerpo a partir de sus ids (un id suelto o una lista): lo mismo que elige el usuario."""
    if isinstance(ids, str):
        ids = [ids] if ids else []
    return hits([{"tipo": "cuerpo", "cuerpo": c} for c in ids], estado)


def acepta(filtros, hit):
    """¿La selección `hit` sirve para un campo con estos filtros? (misma regla que el visor)."""
    t, ref = hit.get("tipo"), hit.get("ref") or {}
    firma = ref.get("firma")
    geom = firma.get("geom") if isinstance(firma, dict) else None
    if t == "cara":
        if "solo_cilindros" in filtros and geom != "cilindro":       # B-2445: Rosca
            return False
        return "cara" in filtros or (bool(filtros & {"cara_plana", "plano"}) and hit.get("plano") is not None) or \
            ("eje" in filtros and geom in ("cilindro", "cono"))
    if t == "arista":
        return "arista" in filtros or (bool(filtros & {"arista_lineal", "eje"}) and geom == "linea") or \
            ("arista_circular" in filtros and geom == "circulo")
    if t == "vertice":
        return bool(filtros & {"vertice", "punto"})
    if t == "punto_boceto":
        return "punto" in filtros or "punto_boceto" in filtros
    if t == "curva_boceto":        # B-131: donde va una línea no entra otra curva
        if "sin_construccion" in filtros and hit.get("construccion"):
            return False
        return "curva_boceto" in filtros or ("eje" in filtros and hit.get("es_linea", True))
    return t in filtros


def preseleccion(campos, seleccion):
    """Reparte lo que el usuario ya tenía elegido entre los campos de selección del comando, en orden
    (en Fusion, elegir primero y llamar al comando después llena sus selecciones)."""
    valores, restantes = {}, list(seleccion or [])
    defectos = {c.clave: c.defecto for c in campos}
    for c in campos:
        if not isinstance(c, Seleccion) or not restantes:
            continue
        filtros = set(c.filtros_si(defectos)) if c.filtros_si else c.filtros       # B-265: el modo de arranque manda
        compatibles = [h for h in restantes if acepta(filtros, h)]
        if c.maximo is not None:
            compatibles = compatibles[:c.maximo]
        if compatibles:
            valores[c.clave] = [dict(h, origen=h.get("origen", "previa")) for h in compatibles]
            restantes = [h for h in restantes if all(h is not x for x in compatibles)]
    return valores


def refs(v, clave):
    """Referencias de un campo de selección (lista de dicts)."""
    return [h["ref"] for h in v.get(clave, [])]


def ref1(v, clave):
    lista = refs(v, clave)
    return lista[0] if lista else None


def exigir(v, clave, texto):
    if not v.get(clave):
        raise ErrorComando(texto)
    return v[clave]


# ---------------------------------------------------------------- widgets
class _ComboSinRueda(QComboBox):
    """B-1415: la rueda sobre el combo no cambia el valor: pasa al desplazador del panel."""

    def wheelEvent(self, e):
        e.ignore()

    def keyPressEvent(self, e):
        if e.modifiers() & Qt.ControlModifier and e.key() in (Qt.Key_Z, Qt.Key_Y):   # B-2465: Ctrl+Z / Ctrl+Y no son para buscar en la lista: suben a la tarjeta
            e.ignore()
        else:
            super().keyPressEvent(e)


class _FilaBotones(QWidget):
    """La fila de `Botones`. Habla como el QComboBox que reemplaza (`findData`, `setCurrentIndex`, `currentData`,
    `currentIndexChanged`), así el panel, los preajustes y las pruebas la usan igual que a un desplegable."""
    currentIndexChanged = Signal(int)

    def __init__(self, opciones, parent=None, lado=20, por_fila=None):
        super().__init__(parent)
        self._claves, self._textos = list(opciones), [t[0] if isinstance(t, tuple) else t for t in opciones.values()]
        por_fila = por_fila or max(len(opciones), 1)
        fila = QGridLayout(self)
        fila.setContentsMargins(0, 0, 0, 0)
        fila.setSpacing(2)
        self.grupo = QButtonGroup(self)
        for i, t in enumerate(opciones.values()):
            b = QToolButton(objectName="opcion_cmd" if isinstance(t, tuple) else "opcion_texto", checkable=True, toolTip=self._textos[i], accessibleName=self._textos[i])
            if isinstance(t, tuple):
                b.setIcon(icono(t[1]))
                b.setIconSize(QSize(lado, lado))
            else:                       # P-580: opciones sin ícono, el nombre escrito en el botón
                b.setText(t)
            self.grupo.addButton(b, i)
            fila.addWidget(b, i // por_fila, i % por_fila)
        fila.setColumnStretch(por_fila, 1)
        self.grupo.idToggled.connect(lambda i, marcado: marcado and self.currentIndexChanged.emit(i))

    def count(self):
        return len(self._claves)

    def findData(self, clave):
        return self._claves.index(clave) if clave in self._claves else -1

    def findText(self, texto):
        return self._textos.index(texto) if texto in self._textos else -1

    def itemData(self, i):
        return self._claves[i]

    def itemText(self, i):
        return self._textos[i]

    def currentIndex(self):
        return self.grupo.checkedId()

    def currentData(self):
        return self._claves[self.grupo.checkedId()] if self.grupo.checkedId() >= 0 else None

    def currentText(self):
        return self._textos[self.grupo.checkedId()] if self.grupo.checkedId() >= 0 else ""

    def setCurrentIndex(self, i):
        self.grupo.button(i).setChecked(True)

    def boton(self, clave):
        return self.grupo.button(self.findData(clave))


class _DeslizadorDoble(QWidget):
    """Barra con dos topes arrastrables, en un rango [minimo, maximo]. `movido(i, valor)` al arrastrar el tope i."""
    movido = Signal(int, float)
    MARGEN = 6

    def __init__(self, minimo, maximo, parent=None):
        super().__init__(parent)
        self.minimo, self.maximo, self.valores, self._activo = float(minimo), float(maximo), [float(minimo), float(maximo)], None
        self.setFixedHeight(20)
        self.setMinimumWidth(80)

    def x_de(self, i):
        util = max(self.width() - 2 * self.MARGEN, 1)
        return self.MARGEN + util * (self.valores[i] - self.minimo) / (self.maximo - self.minimo)

    def _valor_en(self, x):
        util = max(self.width() - 2 * self.MARGEN, 1)
        return self.minimo + min(max((x - self.MARGEN) / util, 0.0), 1.0) * (self.maximo - self.minimo)

    def poner(self, a, b):
        self.valores = [float(a), float(b)]
        self.update()

    def mousePressEvent(self, e):
        x = e.position().x()
        self._activo = min((0, 1), key=lambda i: abs(self.x_de(i) - x))
        self.mouseMoveEvent(e)

    def mouseMoveEvent(self, e):
        if self._activo is None:
            return
        i, v = self._activo, self._valor_en(e.position().x())
        v = min(v, self.valores[1]) if i == 0 else max(v, self.valores[0])
        self.movido.emit(i, v)

    def mouseReleaseEvent(self, _e):
        self._activo = None

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        y = self.height() / 2
        tema = self.palette()
        p.setPen(tema.mid().color())
        p.drawLine(QPointF(self.MARGEN, y), QPointF(self.width() - self.MARGEN, y))
        x0, x1 = self.x_de(0), self.x_de(1)
        p.setPen(QColor(tema.text().color()))
        p.drawLine(QPointF(x0, y), QPointF(x1, y))
        p.setBrush(tema.text())
        for x in (x0, x1):
            p.drawRoundedRect(QRectF(x - 2, y - 7, 4, 14), 1, 1)


class _FilaDosTopes(QWidget):
    """Los dos números arriba y el deslizador doble abajo. `cambiado(mínimo, máximo)` con cada cambio."""
    cambiado = Signal(float, float)

    def __init__(self, campo, valor, parent=None):
        super().__init__(parent)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(2)
        fila = QHBoxLayout()
        fila.setContentsMargins(0, 0, 0, 0)
        self.numero_a, self.numero_b = (NumeroDecimal(decimals=campo.decimales, minimum=campo.minimo, maximum=campo.maximo,
                                                       suffix=f" {campo.sufijo}" if campo.sufijo else "") for _ in range(2))
        fila.addWidget(self.numero_a)
        fila.addStretch(1)
        fila.addWidget(self.numero_b)
        v.addLayout(fila)
        self.doble = _DeslizadorDoble(campo.minimo, campo.maximo)
        v.addWidget(self.doble)
        self.poner(valor)
        self.numero_a.valueChanged.connect(lambda n: self._cambiar(0, n))
        self.numero_b.valueChanged.connect(lambda n: self._cambiar(1, n))
        self.doble.movido.connect(self._cambiar)

    def poner(self, valor):
        """Sin avisar: lo pide `PanelComando.set_valores`."""
        for w, x in ((self.numero_a, valor[0]), (self.numero_b, valor[1])):
            w.blockSignals(True)
            w.setValue(x)
            w.blockSignals(False)
        self.doble.poner(*valor)

    def _cambiar(self, i, n):
        a, b = self.numero_a.value(), self.numero_b.value()
        a, b = (min(n, b), b) if i == 0 else (a, max(n, a))
        self.poner((a, b))
        self.cambiado.emit(a, b)


class _BotonElidido(QPushButton):
    """Botón cuyo texto se corta con «…» al ancho disponible: un nombre largo nunca ensancha el panel."""

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self._completo, self._elidir = "", False

    def poner(self, texto, elidir):
        self._completo, self._elidir = texto, elidir
        self._pintar()

    def _pintar(self):
        if self._elidir and self.width() > 60:
            op = QStyleOptionButton()
            self.initStyleOption(op)
            # B-1582: el ancho útil lo da el estilo (con ancho fijo de margen, el «…» quedaba fuera del botón)
            util = QWidget.style(self).subElementRect(QStyle.SE_PushButtonContents, op, self).width() - self.iconSize().width() - 6
            fm = self.fontMetrics()
            partes = [self._completo]
            if fm.horizontalAdvance(self._completo) > util:
                partes = self._completo.split(" · ", 1)       # el cuerpo baja a un segundo renglón y se lee
                if self._completo.startswith("Elegir "):      # B-2080: lo que se pide se lee entero, en renglones
                    partes = [""]
                    for palabra in self._completo.split():
                        junto = f"{partes[-1]} {palabra}".strip()
                        if partes[-1] and fm.horizontalAdvance(junto) > util:
                            partes.append(palabra)
                        else:
                            partes[-1] = junto
            # B-282: cada renglón se corta al final, nunca el rasgo que distingue lo elegido; el nombre entero, en el tooltip
            self.setText("\n".join(fm.elidedText(p, Qt.ElideRight, util) for p in partes))
        else:
            self.setText(self._completo)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self._elidir:
            self._pintar()


class _FilaLista(QWidget):
    """`ListaSeleccion`: etiqueta arriba, una fila por elemento y debajo + (elegir más), ✕ (quitar la fila) y ▲▼ (reordenar)."""
    activar = Signal(object)
    limpiar = Signal(object)
    quitar = Signal(object, int)
    mover = Signal(object, int, int)

    def __init__(self, campo, panel):
        super().__init__()
        self.campo, self.panel, self._items = campo, panel, None
        caja = QVBoxLayout(self)
        caja.setContentsMargins(0, 0, 0, 0)
        caja.setSpacing(2)
        caja.addWidget(QLabel(campo.etiqueta))
        self.tabla = QTableWidget(0, 2 if campo.celda else 1, objectName="lista_seleccion", showGrid=False,
                                  selectionBehavior=QAbstractItemView.SelectRows, selectionMode=QAbstractItemView.SingleSelection,
                                  editTriggers=QAbstractItemView.NoEditTriggers)
        self.tabla.horizontalHeader().hide()
        self.tabla.verticalHeader().hide()
        self.tabla.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.tabla.setFixedHeight(32)          # VENT-24: vacía, un renglón
        self.tabla.itemSelectionChanged.connect(self._fila_elegida)
        caja.addWidget(self.tabla)
        pie = QHBoxLayout()
        pie.setSpacing(2)
        self.mas = QToolButton(text="+", checkable=True, toolTip="Agregar")
        self.mas.clicked.connect(lambda: self.activar.emit(self))
        self.menos = QToolButton(text="✕", toolTip="Quitar la fila elegida")
        self.menos.clicked.connect(lambda: self._con_fila(lambda i: self.quitar.emit(self, i)))
        self.arriba = QToolButton(text="▲", toolTip="Subir la fila elegida")
        self.arriba.clicked.connect(lambda: self._con_fila(lambda i: self.mover.emit(self, i, i - 1)))
        self.abajo = QToolButton(text="▼", toolTip="Bajar la fila elegida")
        self.abajo.clicked.connect(lambda: self._con_fila(lambda i: self.mover.emit(self, i, i + 1)))
        for b in (self.mas, self.menos, self.arriba, self.abajo):
            pie.addWidget(b)
        pie.addStretch(1)
        caja.addLayout(pie)

    def _con_fila(self, accion):
        if self.tabla.currentRow() >= 0:
            accion(self.tabla.currentRow())

    def _fila_elegida(self):
        self.panel._cambiar(f"fila_{self.campo.clave}", self.tabla.currentRow())

    def set_estado(self, n, activa, _descripcion="", _detalle="", vacio="", items=(), iconos_items=()):
        self.mas.setChecked(activa)
        self.tabla.setToolTip(vacio)
        items = list(items) or [f"Elemento {i + 1}" for i in range(n)]
        firma = (items, tuple(iconos_items))
        if firma == self._items:
            return
        self._items = firma
        self.tabla.blockSignals(True)
        self.tabla.setRowCount(n)
        for i, texto in enumerate(items):
            item = QTableWidgetItem(texto)
            if i < len(iconos_items) and iconos_items[i]:
                item.setIcon(icono(iconos_items[i]))
            self.tabla.setItem(i, 0, item)
            if self.campo.celda:
                self.tabla.setCellWidget(i, 1, self.campo.celda(self.panel, i, n))
        self.tabla.resizeRowsToContents()
        filas = sum(self.tabla.rowHeight(i) for i in range(min(n, 3)))      # hasta 3 a la vista; más, con barra adentro
        self.tabla.setFixedHeight(filas + 2 * self.tabla.frameWidth() if n else 32)
        self.tabla.blockSignals(False)


class _Etiqueta(QLabel):
    """Rótulo de un campo. B-548: un clic en él enfoca su campo y selecciona el valor, así lo que se teclea va ahí y no
    se pierde ni cae en el campo anterior."""
    campo_w = None

    def mousePressEvent(self, e):
        w = self.campo_w
        if w is not None and w.isEnabled() and w.focusPolicy() & Qt.ClickFocus:
            w.setFocus(Qt.MouseFocusReason)
            if hasattr(w, "selectAll"):
                w.selectAll()
        super().mousePressEvent(e)


class _FilaSeleccion(QWidget):
    """Fila «Seleccionar». Sin descripción (paneles de boceto) dice «N seleccionados»; con ella (paneles de comando)
    muestra qué es lo elegido («Cara +Z · Caja1», «3 aristas · Caja1»), con el detalle en el tooltip y, si hay
    varios, un menú ▾ para revisarlos y quitar uno a uno. ✕ limpia todo."""
    activar = Signal(object)
    limpiar = Signal(object)
    quitar = Signal(object, int)         # (fila, posición del elemento que se quita)

    def __init__(self, campo, parent=None):
        super().__init__(parent)
        self.campo = campo
        self._items = []
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(2)
        self.boton = _BotonElidido(objectName="seleccion_cmd")
        self.boton.setIcon(icono("seleccionar"))
        self.boton.setIconSize(QSize(14, 14))
        self.boton.setCursor(Qt.PointingHandCursor)
        self.boton.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)        # el texto no ensancha el panel
        self.boton.clicked.connect(lambda: self.activar.emit(self))
        self.revisar = QToolButton(text="▾", popupMode=QToolButton.InstantPopup)
        self.revisar.setToolTip("Revisar lo elegido y quitar elementos uno a uno")
        self.menu = QMenu(self.revisar)
        self.revisar.setMenu(self.menu)
        self.menu.aboutToShow.connect(self._armar_menu)
        self.borrar = QToolButton(text="✕")
        self.borrar.setToolTip("Borrar la selección")
        self.borrar.clicked.connect(lambda: self.limpiar.emit(self))
        h.addWidget(self.boton, 1)
        h.addWidget(self.revisar)
        h.addWidget(self.borrar)
        self.set_estado(0, False)

    def _armar_menu(self):
        self.menu.clear()
        for i, texto in enumerate(self._items):
            accion = self.menu.addAction(f"Quitar: {texto}")
            if i < len(self._iconos_items) and self._iconos_items[i]:
                accion.setIcon(icono(self._iconos_items[i]))
            accion.triggered.connect(lambda _=False, i=i: self.quitar.emit(self, i))

    def set_estado(self, n, activa, descripcion="", detalle="", vacio="", items=(), iconos_items=()):
        """`descripcion`/`detalle`/`vacio`/`items` los pasa el panel de comando; sin ellos queda el texto simple."""
        propio = bool(descripcion) or (n == 0 and bool(vacio))
        if n == 0 and getattr(self.campo, "texto_boton", ""):
            texto_vacio = self.campo.texto_boton
        elif n == 0 and len(vacio) > 26:                  # una lista larga de tipos no entra en el botón: queda en el tooltip
            texto_vacio = "Elegir en la vista"
        else:
            texto_vacio = vacio
        texto = descripcion or (texto_vacio if n == 0 and vacio else (
            "Seleccionar" if n == 0 else (f"{n} seleccionado" if n == 1 else f"{n} seleccionados")))
        self._items = list(items)
        self._iconos_items = tuple(iconos_items)
        claves = set(self._iconos_items)
        self.boton.setIcon(icono(next(iter(claves)) if len(claves) == 1 and None not in claves else "seleccionar"))
        self.boton.setToolTip(detalle or vacio)
        self.boton.poner(texto, propio)
        if self.boton.property("activa") != activa or self.boton.property("lleno") != (n > 0):
            self.boton.setProperty("activa", activa)
            self.boton.setProperty("lleno", n > 0)
            estilo = self.boton.style()
            estilo.unpolish(self.boton)
            estilo.polish(self.boton)
        self.borrar.setVisible(n > 0)
        self.revisar.setVisible(n > 1 and bool(descripcion))


def tramo_previa(modo, d1, d2, medida, invertir):
    """(a, b): de dónde a dónde, sobre la normal del perfil, va el prisma de la previa rápida de Extruir. La misma regla
    que el núcleo (`extruir_avanzado`, `_extrusion_basica`): en «Dos lados» cada distancia es una magnitud (B-205)."""
    if modo == "simetrica":
        b = abs(d1) * (1 if medida == "mitad" else 0.5)
        a = -b
    elif modo == "dos_lados":
        a, b = -abs(d2), abs(d1)
    else:
        a, b = 0, d1
    return (-a, -b) if invertir else (a, b)


def tramo_revolucion(p, a1, a2):
    """(inicio, fin) en grados de la previa barata de Revolución, con la regla de `OpRevolucion.ejecutar`: «Dos lados»
    toma cada ángulo como magnitud y «Simétrica» reparte el ángulo a cada lado."""
    if p.get("extension") == "completa":
        return 0.0, 360.0
    modo = p.get("direccion", "un_lado")
    a, b = (-a1 / 2, a1 / 2) if modo == "simetrica" else (-abs(a2), abs(a1)) if modo == "dos_lados" else (0.0, a1)
    if abs(b - a) <= 1e-9 or abs(b - a) > 360.0 + 1e-9:
        from ..nucleo import geometria as geo
        raise geo.ErrorGeometria("Ángulo de revolución: entre 0° y 360°.")
    return a, b


class _Filas(dict):
    """B-545: `widgets` y `etiquetas` del panel. La fila de un campo oculto al abrir se arma recién cuando se muestra o
    alguien la pide (`[]`, `get`, recorrerlos): Agujero tiene 65 campos y al abrir se ven 12. Para quien lo usa, es el
    dict de siempre con todas las claves, en el orden de los campos."""

    def __init__(self, panel):
        super().__init__()
        self._panel = panel

    def __missing__(self, clave):
        if clave not in self._panel._pendientes:
            raise KeyError(clave)
        self._panel._armar_fila(clave)
        return dict.__getitem__(self, clave)

    def __contains__(self, clave):
        return dict.__contains__(self, clave) or clave in self._panel._pendientes

    def get(self, clave, defecto=None):
        return self[clave] if clave in self else defecto

    def __iter__(self):
        return iter([c.clave for c in self._panel.campos if c.clave in self])

    def __len__(self):
        return len(list(iter(self)))

    def keys(self):
        return list(iter(self))

    def values(self):
        return [self[k] for k in self]

    def items(self):
        return [(k, self[k]) for k in self]


def _hojas_foco(w):
    """`w` y sus hijos que toman el foco, en el orden del Tab (una fila compuesta: botones, lista, campo)."""
    hojas = [w] if w.focusPolicy() != Qt.NoFocus else []
    x = w.nextInFocusChain()
    while x is not w and w.isAncestorOf(x):
        if x.focusPolicy() != Qt.NoFocus:
            hojas.append(x)
        x = x.nextInFocusChain()
    return hojas


def _nombrar_hojas(w, etiqueta):
    """H-124: cada control que toma el foco y no tiene nombre para Qt (cajas, listas, botones de ícono) lo toma de la
    etiqueta del campo; los botones sueltos de una fila compuesta le suman su tooltip («Cuerpos: Quitar»)."""
    for i, h in enumerate(_hojas_foco(w) if etiqueta else ()):      # sin etiqueta (un panel propio): lleva sus nombres
        ifaz = QAccessible.queryAccessibleInterface(h)
        if isinstance(h, QLabel) or (ifaz is not None and ifaz.text(QAccessible.Name)):
            continue                     # un texto informativo ya se lee solo
        extra = h.toolTip() if i and h is not w else ""
        h.setAccessibleName(f"{etiqueta}: {extra}" if extra else etiqueta)


_PEREZOSOS = (Expresion, Opciones, Casilla, Entero, Texto, Info)     # B-545: los que pueden esperar a mostrarse


def _cuantos(valor):
    """Cuántos objetos tiene una selección: lista de hits, un hit suelto o nada."""
    return len(valor) if isinstance(valor, (list, tuple)) else int(bool(valor))


def _sin_tocar(al_abrir, v):
    """¿Los campos siguen como al abrir? Lo elegido que no se tocó es el mismo objeto, así que no se comparan formas."""
    try:
        return al_abrir is not None and bool(al_abrir == v)
    except (ValueError, TypeError):      # otra elección con arrays dentro: no se puede comparar, o sea cambió
        return False


class PanelComando(QFrame):
    """Panel flotante de un comando. Emite `aceptado(op)` o `cancelado()`."""
    aceptado = Signal(object)
    cancelado = Signal()
    previa = Signal(object)          # estado del modelo para mostrar (o None = volver al normal)
    activada = Signal(object)        # el campo de selección que quedó activo (o None)

    def __init__(self, comando, ctx, visor, valores=None, parent=None):
        super().__init__(parent)
        self.setObjectName("panel_comando")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.comando, self.ctx, self.visor = comando, ctx, visor
        self._uso_inicio = self._uso_cambio = time.perf_counter() if registro_uso.activo is not None else None
        self._uso_cambios = 0
        self._uso_error = ""
        self.campos = comando.campos(ctx)
        self.valores = {c.clave: (list(c.defecto) if isinstance(c.defecto, list) else c.defecto) for c in self.campos}
        if ctx.op is not None:
            mallas = getattr(ctx.ventana, "mallas_visor", None)   # el visor ya muestra `ctx.estado`
            token = _mallas_de_edicion.set(mallas() if mallas else None)
            try:
                self.valores.update(comando.desde_op(ctx.op, ctx))
            finally:
                _mallas_de_edicion.reset(token)
        self.valores.update(preajustes_ui.valores_iniciales(self))          # predeterminado del comando (preajustes)
        if valores:
            self.valores.update(valores)
        for c in self.campos:              # los huecos de la «o» de un texto (de antes o preelegidos) no van
            if isinstance(c, Seleccion) and "perfil" in c.filtros and self.valores.get(c.clave):
                try:
                    self.valores[c.clave] = [h for h in self.valores[c.clave]
                                             if not visor.es_hueco_texto(h, getattr(ctx, "estado", None))]
                except Exception:  # noqa: BLE001 — sin poder mirarlo, queda como estaba
                    pass
        self._pendientes = {}              # B-545: clave → (grilla, fila) de un campo oculto que todavía no se armó
        self._hojas = {}                   # B-545: clave → hojas de foco, tomadas antes de reordenar el Tab
        self.widgets, self.etiquetas, self.filas_sel = _Filas(self), _Filas(self), {}
        self.activa = None
        self.ultima_op = None
        self._previa_ok = False
        self._hay_caras_planas = None      # P-697: ver `_ofrecer_planos`
        self._seleccion_invalida = None
        self._previa_aislada = False    # la primera previa con éxito pasó el ensayo aislado (B-48): las siguientes van en vivo
        self._hijo_previa = self._op_hijo = self._pendiente_hijo = None
        self._t_pedido = 0.0
        self._previa_cortada = False
        # REN-04: lo que tardó la última previa limpia de este panel (s; sin arranque, cola ni corte) y si la que está en
        # curso lo es: estima cuánto le falta a la que sigue
        self._dura_previa, self._previa_limpia = None, False
        self._ms_previa = None          # FL-1: (firma, ms, magnitud B-438) de la última previa, en la ventana o aparte
        self.cerrando = False           # True desde `_cerrar`: la ventana no redibuja el estado viejo antes de cerrar
        self._aplicando = False         # True mientras la propia tarjeta cambia el documento (Aceptar)
        self._previa_aparte = False     # la última previa pedida se calcula en el hijo: aceptar no espera su malla
        self._t_hijo = QTimer(self, interval=16)
        self._t_hijo.timeout.connect(self._recibir_previa)
        # REN-13: la previa aparte llega con malla gruesa; quieta este rato, se pide la fina (como al soltar un asa)
        self._hijo_fino = False
        self._t_fina = QTimer(self, singleShot=True, interval=120)
        self._t_fina.timeout.connect(self._pedir_fina)
        self._prisma_previa = None
        self._previa_rapida = False     # G1: a la vista hay un dibujo movido; al soltar el asa se calcula la forma exacta
        self._prisma_fallo = None       # B-453: firma cuya plantilla barata no se pudo armar (va la previa normal)
        self.confirmar = None       # función(op) de la ventana: aplica y devuelve False si el editor debe seguir abierto

        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        v.setSizeConstraint(QLayout.SetFixedSize)
        self.ancho_panel = ANCHOS[comando.ANCHO_PANEL or ("simple" if len(self.campos) <= 6 else "normal")]
        ventana = getattr(ctx, "ventana", None)
        self.tarjeta_chica = bool(getattr(comando, "TARJETA_SIN_TAPAR", False) and ventana is not None
                                  and ventana.width() < ANCHO_VENTANA_CHICA)
        if self.tarjeta_chica:              # B-1200: en una ventana chica la tarjeta ocupa menos y no tapa la pieza
            self.ancho_panel = min(self.ancho_panel, ANCHO_TARJETA_CHICA)
        if self.tarjeta_chica:      # B-2584: en 300 px no entran etiqueta y control en la misma fila: salían cortados
            for c in self.campos:
                if isinstance(c, Botones):
                    c.etiqueta_arriba = True
        self._por_clave = {c.clave: c for c in self.campos}
        self.boton_preajustes = self.boton_estrella = None
        if preajustes_ui.tiene_preajustes(self):      # UI-4: los preajustes van en la cabecera, no en una fila aparte
            self.boton_preajustes = preajustes_ui.BotonPreajustes(self)
            self.boton_estrella = preajustes_ui.BotonEstrella(self)
        self.boton_ayuda = QToolButton(text="?", checkable=True, toolTip="Qué hace este comando")
        # H-124: Tab empieza en los campos, no en la cabecera (Esc ya cancela); «?» se alcanza con Tab al final y tiene nombre
        self.boton_ayuda.setFocusPolicy(Qt.TabFocus)
        self.boton_ayuda.setAccessibleName(f"Ayuda de {comando.TITULO or 'este comando'}")
        # LOOP (corrección pedida por el usuario): los extras quedan como símbolos solos
        # (★ ⋯ ? ✕); con palabras se veía todo aglomerado en el ancho fijo del panel.
        cab, self.icono_titulo, self.titulo = armar_cabecera(
            self, self.cancelar, [w for w in (self.boton_estrella, self.boton_preajustes, self.boton_ayuda) if w is not None])
        self.boton_ayuda.setVisible(bool(comando.AYUDA))      # con padre: suelto se mostraría como ventana (B-136)
        v.addWidget(cab)
        self._titulo_actual = None
        self._actualizar_titulo()
        self.ayuda = QLabel(comando.AYUDA, objectName="pie_comando", wordWrap=True)
        self.ayuda.setMaximumWidth(self.ancho_panel)
        self.ayuda.hide()
        self.dibujo_ayuda = QLabel(objectName="pie_comando", alignment=Qt.AlignCenter)    # P-462: un dibujo por tipo
        self.dibujo_ayuda.hide()
        self.boton_ayuda.toggled.connect(lambda b: (self.ayuda.setVisible(b), self._poner_dibujo_ayuda(), self._reubicar()))   # ver la ayuda no recalcula nada
        v.addWidget(self.ayuda)
        v.addWidget(self.dibujo_ayuda)
        self.banner_simple = tarjeta_simple.banner(comando.CLAVE) if tarjeta_simple.es_simple(getattr(ctx.ventana, "prefs", None)) else None
        if self.banner_simple is not None:             # P-496: solo en modo simple y solo si la herramienta tiene frase
            if self.tarjeta_chica:
                self.banner_simple.setMaximumWidth(self.ancho_panel)  # su frase se parte en renglones; no ensancha la tarjeta
            v.addWidget(self.banner_simple)

        cuerpo = QWidget()
        marco = QVBoxLayout(cuerpo)
        marco.setContentsMargins(10, 8, 10, 6)
        marco.setSpacing(4)
        self.grilla = self._grilla_nueva()
        marco.addLayout(self.grilla)
        avanzados = [c for c in self.campos if c.avanzado and not c.pestana]
        self.seccion = None
        if avanzados:
            prefs = getattr(ctx.ventana, "prefs", None)       # B-1179: la memoria de «abierto» es solo del modo experto
            recuerda = (prefs is not None and prefs["interfaz/modo"] == "experto" and comando.CLAVE in _SECCIONES_ABIERTAS
                        and not self.tarjeta_chica)
            self.seccion = Seccion("Más opciones", abierta=recuerda or bool(self._resumen_avanzados()))
            self.seccion.plegada.connect(self._seccion_alternada)
            marco.addWidget(self.seccion)
        self.plegables = {}                # título de `Campo.seccion` → Seccion
        self.paginas = {}                  # título de `Campo.pestana` → su página
        marcos = {None: marco}             # pestaña → marco donde se apilan sus grillas y secciones
        libres = {None: self.grilla}       # pestaña → grilla vigente de los campos sueltos
        en_seccion = {None: False}         # pestaña → ¿el campo anterior estaba en una sección plegable?
        self.rotulos = []                  # (rótulo del grupo, [claves]) → se ve si algún campo del grupo se ve
        ultimo = {}                        # por grilla (principal / «Más opciones»): (grupo, claves del rótulo vigente)
        siguiente = {}                     # por grilla: la próxima fila (una fila reservada no cuenta en rowCount)
        self._parejas = {}                 # contenedor → (clave, clave) de los campos «al_lado»
        primeros_par, segundos_par = {}, set()
        for i, c in enumerate(self.campos):
            if not getattr(c, "al_lado", False) or i + 1 >= len(self.campos) or c.clave in segundos_par:
                continue
            sig = self.campos[i + 1]
            if (sig.avanzado, sig.seccion, sig.pestana) != (c.avanzado, c.seccion, c.pestana):
                continue
            if getattr(sig, "en_esquema", False) or sig.grupo not in (None, c.grupo):
                continue
            if isinstance(c, _PEREZOSOS) and not self._visible(c):
                continue
            if isinstance(sig, _PEREZOSOS) and not self._visible(sig):
                continue
            primeros_par[c.clave] = sig
            segundos_par.add(sig.clave)
        for campo in self.campos:
            if campo.clave in segundos_par:            # ya entró en la fila de su par
                continue
            if getattr(campo, "en_esquema", False):        # FU-2: la caja la adopta el dibujo que viene después
                self.etiquetas[campo.clave], self.widgets[campo.clave] = QLabel(campo.etiqueta), self._widget(campo)
                continue
            p = campo.pestana
            if p is not None and p not in self.paginas:
                self.paginas[p] = QWidget()
                marcos[p] = QVBoxLayout(self.paginas[p])
                marcos[p].setContentsMargins(10, 8, 10, 6)
                marcos[p].setSpacing(4)
                libres[p] = self._grilla_nueva()
                marcos[p].addLayout(libres[p])
                en_seccion[p] = False
            if campo.avanzado and p is None:
                grilla = self.seccion.grilla
            elif campo.seccion:
                grilla = self._plegable(campo.seccion, marcos[p]).grilla
                en_seccion[p] = True
            else:
                if en_seccion[p]:              # un campo suelto después de una sección va debajo de ella
                    libres[p] = self._grilla_nueva()
                    marcos[p].insertLayout(self._antes_de_mas_opciones(marcos[p]), libres[p])
                    en_seccion[p] = False
                grilla = libres[p]
            fila = max(grilla.rowCount(), siguiente.get(id(grilla), 0))
            if campo.grupo and (ultimo.get(id(grilla)) or (None,))[0] != campo.grupo:
                titulo_txt = _texto_seguro(campo.grupo, self.valores) if callable(campo.grupo) else campo.grupo
                titulo_lb = QLabel(titulo_txt or "", objectName="grupo_cmd")
                hint_lb = None
                if getattr(campo, "grupo_hint", None) is not None:
                    cont_r = QWidget()
                    hl = QHBoxLayout(cont_r)
                    hl.setContentsMargins(0, 0, 0, 0)
                    hl.setSpacing(8)
                    hint_lb = QLabel("", objectName="grupo_hint")
                    hl.addWidget(titulo_lb)
                    hl.addStretch(1)
                    hl.addWidget(hint_lb)
                    grilla.addWidget(cont_r, fila, 0, 1, 2)
                    mostrar = cont_r
                else:
                    grilla.addWidget(titulo_lb, fila, 0, 1, 2)
                    mostrar = titulo_lb
                claves = [campo.clave]
                if campo.clave in primeros_par:
                    claves.append(primeros_par[campo.clave].clave)
                self.rotulos.append((mostrar, titulo_lb, hint_lb, claves, campo.grupo,
                                     getattr(campo, "grupo_hint", None)))
                ultimo[id(grilla)] = (campo.grupo, claves)
                fila += 1
            elif campo.grupo:
                ultimo[id(grilla)][1].append(campo.clave)
            else:
                ultimo[id(grilla)] = None
            if isinstance(campo, _PEREZOSOS) and not self._visible(campo):
                self._pendientes[campo.clave] = (grilla, fila)      # B-545: se arma al mostrarse o al pedirla
            elif campo.clave in primeros_par:
                self._poner_par(campo, primeros_par[campo.clave], grilla, fila)
            else:
                self._poner_fila(campo, grilla, fila)
            siguiente[id(grilla)] = fila + (2 if getattr(campo, "etiqueta_arriba", False)
                                            and campo.clave not in primeros_par else 1)
        # B-105: en una ventana chica el cuerpo se desplaza con una barra y Aceptar/Cancelar quedan siempre visibles.
        self.desplazador = QScrollArea(widgetResizable=True, frameShape=QFrame.NoFrame)
        self.desplazador.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)     # solo si un widget propio no entra: no se recorta en silencio
        if temas.letra_pct() > 100 and not self.tarjeta_chica:     # B-971: con letra grande, la opción entra entera
            self._ensanchar_para_los_combos(cuerpo)
        self.desplazador.setFixedWidth(self.ancho_panel)
        self.barra_pestanas = None
        if self.paginas:
            self.pagina_principal = cuerpo
            cuerpo = self._armar_pestanas(cuerpo, v)
        self.desplazador.setWidget(cuerpo)
        v.addWidget(self.desplazador)

        # PL2 (Plasticity: teclas de opción a la vista): el pie muestra las teclas de opción del comando (solo si tiene);
        # Enter y Esc ya están en los tooltips de Aceptar y Cancelar.
        teclas = [*(f"{k}: {d}" for k, d in getattr(comando, "MODIFICADORES", {}).items()),
                  "Enter: aceptar", "Esc: cancelar"]
        self.pie_teclas = QLabel("  ·  ".join(teclas), objectName="pie_comando", wordWrap=True)
        self.pie_teclas.setMaximumWidth(self.ancho_panel)
        self.pie_teclas.setVisible(bool(getattr(comando, "MODIFICADORES", {})))
        v.addWidget(self.pie_teclas)

        # Estado: una línea reservada (no salta el panel al aparecer o desaparecer un mensaje); el símbolo y el color dicen
        # de qué clase es: instrucción pendiente, valor inválido, advertencia, cálculo en curso o error.
        zona, self.icono_mensaje, self.mensaje = fila_mensaje(self.ancho_panel, self.fontMetrics().height() + 8)
        self._zona_mensaje = zona
        self._accion_aviso = None
        self.mensaje.linkActivated.connect(self._remedio_del_aviso)
        v.addWidget(zona)
        pie = QHBoxLayout()
        pie.setContentsMargins(10, 4, 10, 8)
        self.boton_info = None
        if comando.INFO:
            self.boton_info = QToolButton(text="i", toolTip="Información de este comando")
            self.boton_info.setFixedSize(16, 16)
            self.boton_info.setStyleSheet("QToolButton { background: #7d8791; color: white; border-radius: 8px; font-weight: bold; }")
            self.boton_info.clicked.connect(self._abrir_info)
            pie.addWidget(self.boton_info)
        pie.addStretch(1)
        self.boton_ok = QPushButton(comando.TEXTO_ACEPTAR, objectName="boton_primario", toolTip="Cerrar (Esc)" if comando.VIVA else "Aceptar (Enter)")
        self.boton_ok.clicked.connect(self.aceptar)
        self.boton_cancelar = QPushButton("Cancelar", toolTip="Cancelar (Esc)")
        self.boton_cancelar.clicked.connect(self.cancelar)
        pie.addWidget(self.boton_cancelar)      # UX-6: Aceptar abajo a la derecha, Cancelar a su izquierda, en todas las tarjetas
        pie.addWidget(self.boton_ok)
        v.addLayout(pie)
        QWidget.setTabOrder(self.boton_cancelar, self.boton_ok)          # P-703: de Cancelar a Aceptar, no a «?»
        QWidget.setTabOrder(self.boton_ok, self.boton_ayuda)             # Tab empieza en los campos: «?» y «⋯» van al final
        if self.boton_preajustes is not None:
            QWidget.setTabOrder(self.boton_ayuda, self.boton_preajustes)

        # B-421: Aceptar y Cancelar quedan donde estaban cuando el panel crece o se achica (un campo que aparece según la
        # Operación): `pie_y` es el borde de abajo asentado, y la ventana lo respeta al ubicar el panel.
        self.pie_y = self._tam_padre = self._y_fijo = None
        self._t_pie = QTimer(self, singleShot=True, interval=250, timeout=self._fijar_pie)
        self._t_previa = QTimer(self, singleShot=True, interval=0)
        self._primera_aparte, self._tecleado = True, False
        self._t_reubicar = QTimer(self, singleShot=True, interval=0, timeout=self._reubicar_ahora)   # B-113: un mensaje de varias líneas asienta su alto recién al volver al bucle de eventos
        self._t_previa.timeout.connect(self._calcular_previa)
        if type(comando).oculta_seleccion is not Comando.oculta_seleccion:     # B-297: la previa reemplaza lo elegido
            self.previa.connect(lambda estado: self.visor.set_capa("seleccion", None if self.cerrando else
                                                                   comando.seleccion_en_previa(self.valores, estado))
                if self.cerrando or estado is not None and comando.oculta_seleccion(self.valores) else self._refrescar_seleccion())
            self.previa.connect(lambda estado: setattr(self.visor, "formas_para_elegir", None if self.cerrando or estado is None
                                                       or not comando.oculta_seleccion(self.valores)
                                                       else {k: c.forma for k, c in self.ctx.estado.cuerpos.items()}))
        if comando.VERTICES_DE_ANTES:
            self.previa.connect(lambda estado: setattr(self.visor, "formas_de_vertices", None if self.cerrando or estado is None
                                                       else {k: c.forma for k, c in self.ctx.estado.cuerpos.items()}))
        self._choque_pendiente = False       # P-460: soltó un asa y falta avisar si choca
        self.manipuladores = None            # GestorManipuladores si el comando tiene asas en la vista
        if (type(comando).manipuladores is not Comando.manipuladores
                or type(comando).previa_vista is not Comando.previa_vista):
            from .manipuladores import GestorManipuladores
            self.manipuladores = GestorManipuladores(self)
        self.visor.entidad_elegida.connect(self._elegida)
        self._sobre_hit = None               # geometría bajo el cursor cuya previa se ve (Preview On Hover); None = la de lo elegido
        if comando.PREVIA_SOBRE:
            self.visor.entidad_sobre.connect(self._sobre)
        self.visor.clic_vacio.connect(self._clic_de_otro_rol)
        self._pos_clic = None
        self.visor.installEventFilter(self)          # P-138: dónde se soltó el clic que el campo activo no tomó
        self._actualizar_visibles()
        self._refrescar_seleccion()
        primera = next((c for c in self.campos if isinstance(c, Seleccion) and self._a_la_vista(c)
                        and not self.valores.get(c.clave)), None)
        self._activar(primera)
        recordar_en_experto(self.seccion, getattr(ctx.ventana, "prefs", None), comando.CLAVE)   # UX-16
        comando.preparar_panel(self)
        if ctx.op is not None:      # cómo quedaron los campos al abrir: ver `Comando.crear_op`
            ctx.al_abrir = {k: list(x) if isinstance(x, list) else x for k, x in self.valores.items()}
        self._programar()
        self._registrar_uso("comando_abierto")
        self._avisar_plugins("tarjeta_abierta")

    # ------------------------------------------------------------ armado

    def _poner_dibujo_ayuda(self):
        """P-462: con la ayuda abierta, el dibujito del tipo de movimiento elegido; sin dibujo, solo el texto."""
        clave = self.comando.dibujo_ayuda(self.valores) if self.boton_ayuda.isChecked() else None
        if clave is None:
            self.dibujo_ayuda.hide()
            return
        from .ayuda_dibujos import dibujo_movimiento
        self.dibujo_ayuda.setPixmap(dibujo_movimiento(clave, self.devicePixelRatioF()))
        self.dibujo_ayuda.show()

    def _tras_cambio(self, clave):
        """Un campo cambió: lo ve el comando y, después, los plugins que escuchan."""
        self.comando.al_cambiar(self, clave)
        if getattr(self, "boton_ayuda", None) is not None and self.boton_ayuda.isChecked() and self.comando.dibujo_ayuda(self.valores) is not None:
            self._poner_dibujo_ayuda()
        valor = self.valores.get(clave)
        if isinstance(valor, list):
            valor = [h.get("ref") if isinstance(h, dict) and "ref" in h else h for h in valor]    # una fila de «repetible» no es un hit
        self._avisar_plugins("tarjeta_cambiada", campo=clave, valor=valor)

    def _avisar_plugins(self, evento, **detalle):
        sdk.emitir(evento, self.ctx.doc, {"comando": self.comando.CLAVE, **detalle})

    def _registrar_uso(self, tipo):
        if registro_uso.activo is None:
            return
        ahora = time.perf_counter()
        valores, libres = {}, []
        for c in self.campos:
            valor = self.valores.get(c.clave)
            if isinstance(c, Expresion):
                try:
                    valor = self.ctx.evaluar(valor, c.tipo)
                except (ErrorExpresion, TypeError, ValueError):
                    pass
            valores[c.clave] = (valor if isinstance(valor, (int, float, bool, str)) else len(valor) if isinstance(valor, list)
                                else valor.get("nombre") if isinstance(valor, dict) else None)   # un aspecto: su nombre
            if isinstance(c, Texto):
                libres.append(c.clave)                        # texto libre: se guarda como largo salvo en detallado
        registro_uso.activo.emitir(tipo, {"comando": self.comando.CLAVE, "valores": valores,
            "duracion_s": ahora - self._uso_inicio if self._uso_inicio is not None else 0,
            "cambios": self._uso_cambios, "editando": self.ctx.op is not None}, libres=libres)

    def _antes_de_mas_opciones(self, marco):
        """Posición de `marco` para agregar algo: «Más opciones» siempre queda al final."""
        i = marco.indexOf(self.seccion) if self.seccion is not None else -1
        return i if i >= 0 else marco.count()

    def _plegable(self, titulo, marco):
        """La sección plegable `titulo`, creada la primera vez que aparece."""
        s = self.plegables.get(titulo)
        if s is None:
            en_uso = any(c.seccion == titulo and isinstance(c, (Casilla, Entero, Expresion))       # B-1387: al editar, a la vista
                         and self.valores.get(c.clave) not in (None, "", c.defecto) for c in self.campos)
            s = self.plegables[titulo] = Seccion(titulo, abierta=titulo not in self.comando.PLEGADAS or en_uso)
            s.plegada.connect(lambda _a: self._reubicar())        # plegar no recalcula: solo cambia lo que se ve
            marco.insertWidget(self._antes_de_mas_opciones(marco), s)
        return s

    def _armar_pestanas(self, principal, v):
        """Barra Operación / Análisis arriba del cuerpo. Devuelve el widget con todas las páginas: se ve solo la de la
        pestaña elegida y el panel se ajusta a ella (un QStackedWidget mediría siempre lo que la más alta)."""
        self.barra_pestanas = QTabBar(objectName="pestanas_cmd", drawBase=False, expanding=False)
        self.barra_pestanas.addTab(self.comando.PESTANA_PRINCIPAL)
        for titulo in self.paginas:
            self.barra_pestanas.addTab(titulo)
        v.addWidget(self.barra_pestanas)
        todas = QWidget()
        lista = QVBoxLayout(todas)
        lista.setContentsMargins(0, 0, 0, 0)
        lista.setSpacing(0)
        for pagina in (principal, *self.paginas.values()):
            lista.addWidget(pagina)
            pagina.setVisible(pagina is principal)
        lista.addStretch(1)
        self.barra_pestanas.currentChanged.connect(self._cambiar_pestana)
        return todas

    def _pestana_actual(self):
        """Título de la pestaña a la vista; None = la principal (Operación)."""
        i = self.barra_pestanas.currentIndex() if self.barra_pestanas is not None else 0
        return None if i <= 0 else self.barra_pestanas.tabText(i)

    def _cambiar_pestana(self, _i):
        actual = self._pestana_actual()
        self.pagina_principal.setVisible(actual is None)
        for titulo, pagina in self.paginas.items():
            pagina.setVisible(titulo == actual)
        self._activar(next((c for c in self.campos if isinstance(c, Seleccion) and self._a_la_vista(c)
                            and not self.valores.get(c.clave)), None))
        self.pie_y, self._y_fijo = None, self.y()     # B-444: al navegar por pestañas la barra queda donde está; el pie se asienta después
        self._t_pie.start()
        self._reubicar()                     # cambiar de pestaña no recalcula: solo cambia lo que se ve

    def _widget(self, campo):
        w = self._widget_base(campo)
        _nombrar_hojas(w, campo.etiqueta)
        self._poner_gris(campo, w)
        base = f"{self.comando.CLAVE}.{campo.clave}"
        if deshabilitado.entrada(base):                    # P-169: el campo entero, en gris con su motivo
            w.setEnabled(False)
            w.setToolTip(deshabilitado.motivo(base))
        self._poner_opciones_grises(campo, w)
        return w

    def _poner_opciones_grises(self, campo, w):
        """Opciones sueltas en gris: las de la lista central (P-169) y las que `motivo_opcion_si` apaga con los valores
        de ahora. Sin esa función, una opción sana no se toca."""
        segun = getattr(campo, "motivo_opcion_si", None)
        for k in getattr(campo, "opciones", ()):
            texto = deshabilitado.motivo(f"{self.comando.CLAVE}.{campo.clave}.{k}")
            if texto is None and segun is not None:
                motivo = segun(self.valores, k)
                texto = f"No disponible: {motivo}" if motivo else None
            if texto is None and segun is None:
                continue
            if isinstance(w, QComboBox):
                i = w.findData(k)
                w.model().item(i).setEnabled(texto is None)
                w.setItemData(i, texto, Qt.ToolTipRole)
            elif isinstance(w, _FilaBotones):
                w.boton(k).setEnabled(texto is None)
                w.boton(k).setToolTip(texto or w.itemText(w.findData(k)))

    def _motivo_gris(self, campo):
        """Por qué el campo está en gris con los valores de ahora (`motivo_si`), o None."""
        return campo.motivo_si(self.valores) if campo.motivo_si is not None else None

    def _poner_gris(self, campo, w, rotulo=None):
        if campo.motivo_si is None:
            return
        motivo = self._motivo_gris(campo)
        texto = f"No disponible: {motivo}" if motivo else campo.ayuda
        for x in (w, rotulo):
            if x is not None:
                x.setEnabled(not motivo)
                x.setToolTip(texto)

    def _widget_base(self, campo):
        val = self.valores.get(campo.clave)
        if isinstance(campo, Seleccion):
            w = _FilaLista(campo, self) if isinstance(campo, ListaSeleccion) else _FilaSeleccion(campo)
            if isinstance(campo, ListaSeleccion):
                w.mover.connect(lambda f, a, b: self._reordenar(f.campo, a, b))
            w.activar.connect(lambda f: self._activar(f.campo))
            w.limpiar.connect(lambda f: self._limpiar(f.campo))
            w.quitar.connect(lambda f, i: self._quitar(f.campo, i))
            self.filas_sel[campo.clave] = w
            return w
        if isinstance(campo, Expresion):
            w = CampoExpresion(str(val), self.ctx, campo.tipo)
            if campo.vacio_ok:
                defecto = str(campo.defecto or "")                 # B-1450: vacío usa este valor
                w.setPlaceholderText(en_pantalla(defecto) if campo.tipo == LONGITUD else defecto)
            w.textChanged.connect(lambda _t, c=campo, w=w: self._cambiar(c.clave, w.text().strip()))
            w.foco_perdido.connect(lambda w=w: self._sin_foco(w))
            return w
        if isinstance(campo, Botones):
            w = _FilaBotones(campo.opciones, lado=campo.lado, por_fila=campo.por_fila)
            w.setCurrentIndex(max(w.findData(val), 0))
            w.currentIndexChanged.connect(lambda _i, c=campo, w=w: self._cambiar(c.clave, w.currentData()))
            return w
        if isinstance(campo, Opciones):
            w = _ComboSinRueda()
            w.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)      # una opción larga no ensancha el panel
            w.setMinimumContentsLength(8)
            if isinstance(campo, OpcionesVivas):
                campo.opciones = campo.listar(self.valores)
            for k, texto in campo.opciones.items():
                if isinstance(texto, tuple):
                    w.addItem(icono(texto[1]), texto[0], k)
                else:
                    w.addItem(texto, k)
            i = w.findData(val)
            w.setCurrentIndex(max(i, 0))
            w.currentIndexChanged.connect(lambda _i, c=campo, w=w: self._cambiar(c.clave, w.currentData()))
            return w
        if isinstance(campo, Alternar):
            w = QToolButton(objectName="alternar_cmd", checkable=True, checked=bool(val), toolTip=campo.etiqueta,
                            accessibleName=campo.etiqueta)
            w.setIcon(icono(campo.icono_boton))
            w.setIconSize(QSize(20, 20))
            w.toggled.connect(lambda b, c=campo: self._cambiar(c.clave, b))
            if campo.icono_marcado:
                def modo(b, w=w, c=campo):
                    w.setIcon(icono(c.icono_marcado if b else c.icono_boton))
                    w.setToolTip("Terminado" if b else c.etiqueta)
                w.toggled.connect(modo)
                modo(bool(val))
            return w
        if isinstance(campo, Casilla):
            w = QCheckBox()
            w.setChecked(bool(val))
            w.toggled.connect(lambda b, c=campo: self._cambiar(c.clave, b))
            return w
        if isinstance(campo, Porcentaje):
            w = QWidget()
            fila = QHBoxLayout(w)
            fila.setContentsMargins(0, 0, 0, 0)
            casilla = QCheckBox()
            casilla.setChecked(bool(self.valores.get("usar_opacidad", True)))
            numero = NumeroEntero(minimum=0, maximum=100)
            deslizador = QSlider(Qt.Horizontal, minimum=0, maximum=100)
            numero.setValue(int(val))
            deslizador.setValue(int(val))
            casilla.toggled.connect(lambda b: self._cambiar("usar_opacidad", b))
            numero.valueChanged.connect(deslizador.setValue)
            deslizador.valueChanged.connect(numero.setValue)
            numero.valueChanged.connect(lambda n: self._cambiar(campo.clave, n))
            for hijo in (casilla, numero, deslizador):
                fila.addWidget(hijo)
            w.numero, w.deslizador, w.casilla = numero, deslizador, casilla
            return w
        if isinstance(campo, Deslizador):
            w = QWidget()
            fila = QHBoxLayout(w)
            fila.setContentsMargins(0, 0, 0, 0)
            escala = 10 ** campo.decimales
            numero = (NumeroDecimal(decimals=campo.decimales, minimum=campo.minimo, maximum=campo.maximo,
                                     suffix=f" {campo.sufijo}" if campo.sufijo else "") if campo.decimales
                      else NumeroEntero(minimum=campo.minimo, maximum=campo.maximo))
            deslizador = QSlider(Qt.Horizontal, minimum=int(campo.minimo * escala), maximum=int(campo.maximo * escala))
            numero.setValue(val)
            deslizador.setValue(round(val * escala))
            numero.valueChanged.connect(lambda n, d=deslizador: d.setValue(round(n * escala)))
            # Solo si cambia: setValue con el mismo valor reescribe el texto («5» → «5.000») y no deja teclear decimales (P-148).
            def _al_deslizar(x, n=numero, dec=campo.decimales):
                if n.value() != (x / escala if dec else x):
                    n.setValue(x / escala if dec else x)
            deslizador.valueChanged.connect(_al_deslizar)
            numero.valueChanged.connect(lambda n, c=campo: self._cambiar(c.clave, n))
            deslizador.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)   # no ensancha el panel: toma lo que sobra
            fila.addWidget(numero)
            fila.addWidget(deslizador, 1)
            w.numero, w.deslizador = numero, deslizador
            return w
        if isinstance(campo, DosTopes):
            w = _FilaDosTopes(campo, val)
            w.cambiado.connect(lambda a, b, c=campo: self._cambiar(c.clave, [a, b]))
            return w
        if isinstance(campo, Entero):
            w = NumeroEntero(minimum=campo.minimo, maximum=campo.maximo)
            if campo.expresion:
                w.evaluar = lambda t, c=campo: entero_de(self.ctx.evaluar, t, c.minimo, c.maximo)
                w.al_escribir = lambda v, c=campo: self._cambiar(c.clave, v)
            w.poner(val)
            w.valueChanged.connect(lambda n, c=campo: self._cambiar(c.clave, n))
            if campo.validar is not None:
                w.lineEdit().textChanged.connect(lambda _t: self._validar_expresiones(solo_reglas=True))
            return w
        if isinstance(campo, Texto):
            w = QLineEdit(str(val or ""))
            w.textChanged.connect(lambda t, c=campo: self._cambiar(c.clave, t))
            return w
        if isinstance(campo, Personalizado):
            return campo.crear(self)
        if isinstance(campo, Info):
            w = QLabel(wordWrap=True)
            w.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            w.setTextInteractionFlags(Qt.TextSelectableByMouse)
            if campo.tenue:
                w.setProperty("rol", "tenue")
            return w
        raise TypeError(campo)

    # ------------------------------------------------------------ cabecera, secciones y estado
    @staticmethod
    def _grilla_nueva():
        g = QGridLayout()
        g.setContentsMargins(0, 0, 0, 0)
        g.setHorizontalSpacing(10)
        g.setVerticalSpacing(5)
        g.setColumnMinimumWidth(0, ANCHO_ETIQUETA)
        g.setColumnStretch(1, 1)
        return g

    def _actualizar_titulo(self):
        """La cabecera sigue a la operación activa: cambia con el modo (Patrón rectangular → circular) y dice si se edita."""
        titulo, ico = self.comando.titulo_icono(self.valores)
        if (titulo, ico) == self._titulo_actual:
            return
        self._titulo_actual = (titulo, ico)
        completo = titulo.upper() if self.ctx.op is None else self.comando.titulo_de_edicion(titulo, self.valores)
        self.titulo.setText(completo)
        self.titulo.setToolTip(completo)
        self.icono_titulo.setPixmap(icono(ico).pixmap(18, 18))
        if not hasattr(self, "desplazador"):       # al armar: la tarjeta se ensancha si ni la palabra más larga entra (B-952)
            self._ensanchar_para_el_titulo(completo)
        # El alto de la tarjeta no ve el de un texto con varios renglones: sin esto el mensaje se encima con los campos.
        self.titulo.setMinimumHeight(0)
        self.titulo.setMinimumHeight(self.titulo.heightForWidth(self.ancho_panel - self._resto_cabecera))

    def _ensanchar_para_el_titulo(self, completo):
        self.titulo.ensurePolished()
        fila = self.titulo.parentWidget().layout()
        otros = [w for w in (fila.itemAt(i).widget() for i in range(fila.count())) if w is not self.titulo and not w.isHidden()]
        margen = fila.contentsMargins()
        resto = (sum(w.sizeHint().width() for w in otros) + fila.spacing() * len(otros) + margen.left() + margen.right() + 4)
        palabra = max(map(self.titulo.fontMetrics().horizontalAdvance, completo.split()), default=0)
        self.ancho_panel = max(self.ancho_panel, resto + palabra)
        self._resto_cabecera = resto

    def _ensanchar_para_los_combos(self, cuerpo):
        """La tarjeta crece (hasta «ancho») lo que pida el desplegable con la opción más larga."""
        resto = ANCHO_ETIQUETA + 30 + 36      # márgenes y separación de la grilla + relleno y flecha del desplegable
        for w in cuerpo.findChildren(_ComboSinRueda):
            w.ensurePolished()               # la letra de la hoja de estilo recién está puesta acá
            for i in range(w.count()):
                icono_w = 0 if w.itemIcon(i).isNull() else w.iconSize().width() + 4
                ancho = w.fontMetrics().horizontalAdvance(w.itemText(i)) + icono_w + resto
                self.ancho_panel = max(self.ancho_panel, min(ANCHOS["ancho"], ancho))
        self.titulo.setMinimumHeight(0)      # el alto del título se había medido con el ancho anterior
        self.titulo.setMinimumHeight(self.titulo.heightForWidth(self.ancho_panel - self._resto_cabecera))

    def showEvent(self, e):
        super().showEvent(e)
        self._t_pie.start()

    def _fijar_pie(self):
        if self._t_reubicar.isActive() or self._t_previa.isActive():    # el alto todavía no se asentó: se vuelve a intentar
            self._t_pie.start()
            return
        if self.isVisible() and self.parent() is not None:
            self.pie_y, self._tam_padre, self._y_fijo = self.y() + self.height(), self.parent().size(), None

    def _reubicar(self):
        """El panel cambió de alto (mensaje, ayuda, sección): que siga entrando en el visor."""
        self._reubicar_ahora()
        self._t_reubicar.start()          # y otra vez cuando el layout ya asentó las alturas que dependen del ancho

    def _reubicar_ahora(self):
        # La zona del mensaje no se achica mientras el panel está abierto: si al irse un mensaje de dos líneas subía
        # Aceptar, un clic en su lugar de antes caía en el vacío (E11, tanda 13: el primer Aceptar «no hizo nada»).
        if self._zona_mensaje.isVisible():           # sin mostrar todavía, su alto no es el real
            self._zona_mensaje.setMinimumHeight(self._zona_mensaje.height())
        frase = self.banner_simple
        if frase is not None and frase.isVisible():   # B-1465: SetFixedSize no mira `heightForWidth`: la frase en 2 renglones encimaba el mensaje
            frase.setMinimumHeight(frase.heightForWidth(frase.width()))
        self.adjustSize()
        if hasattr(self.parent(), "reubicar"):
            self.parent().reubicar()

    def _seccion_alternada(self, abierta):
        (_SECCIONES_ABIERTAS.add if abierta else _SECCIONES_ABIERTAS.discard)(self.comando.CLAVE)
        if abierta:                          # B-1108: se asienta de nuevo bajo el ViewCube en vez de crecer hacia arriba
            self.pie_y = None
            self._t_pie.start()
        self._reubicar()                     # plegar no recalcula la vista previa: solo cambia lo que se ve
        if abierta:
            QTimer.singleShot(0, self, self._mostrar_seccion)

    def _mostrar_seccion(self):
        """Auditoría de Mover M4: en una ventana chica lo que se acaba de abrir quedaba abajo, sin verse."""
        y = self.seccion.mapTo(self.desplazador.widget(), QPoint(0, 0)).y()
        self.desplazador.verticalScrollBar().setValue(y)

    def _texto_valor(self, campo, valor):
        if isinstance(campo, Opciones):
            t = campo.opciones.get(valor, valor)
            return t[0] if isinstance(t, tuple) else str(t)
        return str(valor)

    def _resumen_avanzados(self):
        """Lo que está activo (distinto de su valor por defecto) dentro de «Más opciones»: «Invertir, Conicidad: 5 deg»."""
        partes = []
        for c in self.campos:
            if not c.avanzado or isinstance(c, (Info, Personalizado)) or not self._visible(c):
                continue
            valor = self.valores.get(c.clave)
            if valor == c.defecto or valor in (None, []) or (valor == "" and not isinstance(c, Opciones)):
                continue                    # en una lista, "" es una elección («Sin clase»)
            if isinstance(c, Seleccion):
                partes.append(c.etiqueta)
                continue
            nombre = _texto_seguro(c.etiqueta_si, self.valores, c.etiqueta) if c.etiqueta_si else c.etiqueta
            partes.append((nombre if valor else f"{nombre}: no") if isinstance(c, Casilla) else f"{nombre}: {self._texto_valor(c, valor)}")
        return ", ".join(partes)

    # ------------------------------------------------------------ valores
    def ajustar_alto(self, disponible):
        """B-105: si el panel no entra en el visor, achica el cuerpo con barra; el pie nunca se tapa. B-113: el cuerpo crece
        o se achica con los campos que un cambio de modo muestra u oculta (el alto natural sale del contenido, no del
        alto que dejó la vez anterior)."""
        natural = self.desplazador.widget().sizeHint().height() + 2 * self.desplazador.frameWidth()
        frase = self.banner_simple
        if frase is not None:      # F4, F6: sin lugar, el dibujo con la frase se pliega (queda «?»)
            puesta = 0 if frase.isHidden() else frase.height() + self.layout().spacing()
            alto_frase = frase.heightForWidth(frase.width()) + self.layout().spacing()
            cabe = natural + self.height() - self.desplazador.height() - puesta + alto_frase <= disponible
            if cabe == frase.isHidden():
                # la tarjeta no cambia de ancho: lo que ocupaba la frase lo usan los campos (no salen cortados)
                self.desplazador.setFixedWidth(self.ancho_panel if cabe else max(self.ancho_panel, self.contentsRect().width()))
                frase.setVisible(cabe)
                self.adjustSize()
        otros = self.height() - self.desplazador.height()
        self.desplazador.setFixedHeight(max(40, min(natural, disponible - otros)))
        self.adjustSize()
        interior = self.desplazador.widget().layout()     # sin esto queda acomodado para el alto anterior (Medir: B-1388)
        interior.invalidate()
        interior.activate()

    def _visible(self, campo):
        return campo.visible_si is None or bool(campo.visible_si(self.valores))

    def _a_la_vista(self, campo):
        """Visible, en la pestaña elegida y no escondido en una sección cerrada: la selección no salta sola a un campo que
        la persona no ve."""
        if not self._visible(campo) or self._motivo_gris(campo) or campo.pestana != self._pestana_actual():
            return False
        if campo.seccion and not self.plegables[campo.seccion].abierta:
            return False
        return not campo.avanzado or campo.pestana is not None or self.seccion is None or self.seccion.abierta

    def _poner_fila(self, campo, grilla, fila):
        et = _Etiqueta(_texto_seguro(campo.etiqueta_si, self.valores, campo.etiqueta)
                       if campo.etiqueta_si else campo.etiqueta,
                       objectName="etiqueta_cmd", wordWrap=True)
        if not (self.tarjeta_chica and getattr(campo, "etiqueta_arriba", False)):      # B-2584: arriba, a todo el ancho
            et.ensurePolished()                  # F6: con letra grande una palabra larga no se corta
            et.setFixedWidth(max(ANCHO_ETIQUETA, et.minimumSizeHint().width()))
        if campo.ayuda:
            et.setToolTip(campo.ayuda)
        w = self._widget(campo)
        et.campo_w = w
        if getattr(campo, "ancho_completo", False):
            et.hide()                                       # sin etiqueta: el widget ocupa las dos columnas
            grilla.addWidget(w, fila, 0, 1, 2)
        elif getattr(campo, "etiqueta_arriba", False):
            grilla.addWidget(et, fila, 0, 1, 2)             # la etiqueta sobre el control, a todo el ancho
            grilla.addWidget(w, fila + 1, 0, 1, 2)
        else:
            grilla.addWidget(et, fila, 0, Qt.AlignTop if isinstance(campo, Info) else Qt.AlignVCenter)
            grilla.addWidget(w, fila, 1)
        dict.__setitem__(self.etiquetas, campo.clave, et)
        dict.__setitem__(self.widgets, campo.clave, w)
        return et, w

    def _poner_par(self, primero, segundo, grilla, fila):
        """Dos campos «al_lado» en una fila: cada mitad con su etiqueta arriba y su control."""
        cont = QWidget()
        lay = QHBoxLayout(cont)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        etiquetas = []
        for campo in (primero, segundo):
            mitad = QWidget()
            vb = QVBoxLayout(mitad)
            vb.setContentsMargins(0, 0, 0, 0)
            vb.setSpacing(2)
            et = _Etiqueta(_texto_seguro(campo.etiqueta_si, self.valores, campo.etiqueta)
                           if campo.etiqueta_si else campo.etiqueta,
                           objectName="etiqueta_cmd", wordWrap=True)
            if campo.ayuda:
                et.setToolTip(campo.ayuda)
            w = self._widget(campo)
            et.campo_w = w
            vb.addWidget(et)
            vb.addWidget(w, 0, Qt.AlignTop)
            lay.addWidget(mitad, 1)
            etiquetas.append(et)
            dict.__setitem__(self.etiquetas, campo.clave, et)
            dict.__setitem__(self.widgets, campo.clave, w)
        alto_et = max(et.sizeHint().height() for et in etiquetas)   # etiquetas iguales: controles alineados
        for et in etiquetas:
            et.setFixedHeight(alto_et)
        grilla.addWidget(cont, fila, 0, 1, 2)
        self._parejas[cont] = (primero.clave, segundo.clave)
        return cont

    def _poner_info(self, c):
        try:
            texto = c.funcion(self.valores, self.ctx) or ""
            self.widgets[c.clave].setText(_resumen(texto) if c.compacta else texto)
            self.widgets[c.clave].setToolTip(texto if c.compacta else "")
        except Exception as e:  # noqa: BLE001 — un análisis que falla se informa en el panel
            self.widgets[c.clave].setText(f"⚠ {e}")

    def _armar_fila(self, clave):
        """B-545: la fila de un campo que estaba oculto al abrir, en su lugar de la grilla y del orden de Tab."""
        grilla, fila = self._pendientes.pop(clave)
        campo = self._por_clave[clave]
        et, w = self._poner_fila(campo, grilla, fila)
        vis = self._visible(campo) and not getattr(campo, "oculta", False)
        w.setVisible(vis)
        if not getattr(campo, "ancho_completo", False):
            et.setVisible(vis)
        if isinstance(campo, Info):
            self._poner_info(campo)
        armados = [c.clave for c in self.campos if dict.__contains__(self.widgets, c.clave) and not getattr(c, "en_esquema", False)]
        for k in armados:       # una vez reordenado, la cadena ya no recorre seguidas las hojas de una fila compuesta
            if k not in self._hojas:
                self._hojas[k] = _hojas_foco(dict.__getitem__(self.widgets, k))
        hojas = [h for k in armados for h in self._hojas[k]]
        for a, b in zip(hojas, hojas[1:], strict=False):
            QWidget.setTabOrder(a, b)                   # el Tab sigue el orden de los campos, como si se hubieran armado todos

    def _refrescar_vivas(self):
        for c in self.campos:
            if not isinstance(c, OpcionesVivas) or c.clave in self._pendientes:
                continue
            w, nuevas = self.widgets[c.clave], c.listar(self.valores)
            w.blockSignals(True)
            if nuevas != c.opciones:
                c.opciones = nuevas
                w.clear()
                for k, texto in nuevas.items():
                    if isinstance(texto, tuple):
                        w.addItem(icono(texto[1]), texto[0], k)
                    else:
                        w.addItem(texto, k)
            w.setCurrentIndex(max(w.findData(self.valores.get(c.clave)), 0))
            self.valores[c.clave] = w.currentData()
            w.blockSignals(False)

    def _actualizar_visibles(self):
        self._refrescar_vivas()
        for c in self.campos:
            vis = self._visible(c) and not getattr(c, "oculta", False)
            if not vis and c.clave in self._pendientes:
                continue                                 # B-545: oculto y sin armar, sigue sin armar
            self.widgets[c.clave].setVisible(vis)
            if not getattr(c, "ancho_completo", False) and not getattr(c, "en_esquema", False):
                self.etiquetas[c.clave].setVisible(vis)
            if c.motivo_si is not None:
                self._poner_gris(c, self.widgets[c.clave], dict.get(self.etiquetas, c.clave))
            if getattr(c, "motivo_opcion_si", None) is not None:
                self._poner_opciones_grises(c, self.widgets[c.clave])
            if isinstance(c, Personalizado):
                self.widgets[c.clave].update()             # un dibujo que depende de otros valores (FU-2)
            if c.etiqueta_si is not None:
                texto = _texto_seguro(c.etiqueta_si, self.valores, self.etiquetas[c.clave].text())
                if texto != self.etiquetas[c.clave].text():
                    self.etiquetas[c.clave].setText(texto)
        for mostrar, titulo_lb, hint_lb, claves, grupo_f, hint_f in self.rotulos:
            if callable(grupo_f):
                texto = _texto_seguro(grupo_f, self.valores, titulo_lb.text())
                if texto != titulo_lb.text():
                    titulo_lb.setText(texto)
            if hint_lb is not None:
                htxt = _texto_seguro(hint_f, self.valores, hint_lb.text()) if callable(hint_f) else (hint_f or "")
                if htxt != hint_lb.text():
                    hint_lb.setText(htxt)
            mostrar.setVisible(any(self._visible(self._por_clave[k]) for k in claves) and bool(titulo_lb.text()))
        for cont, (k1, k2) in getattr(self, "_parejas", {}).items():
            # isHidden() (la marca propia): isVisible() daría False en cadena si el contenedor
            # todavía no se mostró, y el par quedaría oculto para siempre
            cont.setVisible(not self.widgets[k1].isHidden() or not self.widgets[k2].isHidden())
        if self.seccion is not None:
            self.seccion.setVisible(any(self._visible(c) for c in self.campos if c.avanzado and not c.pestana))
            self.seccion.set_resumen(self._resumen_avanzados())
        for titulo, s in self.plegables.items():
            s.setVisible(any(self._visible(c) for c in self.campos if c.seccion == titulo))
        self._actualizar_titulo()
        invalido = self._validar_expresiones()
        if invalido is not None and invalido.avanzado and self.seccion is not None and not self.seccion.abierta:
            self.seccion.boton.setChecked(True)          # un valor inválido no se queda escondido en «Más opciones» cerrada
        self._revisar_selecciones_visibles()
        if self.activa is not None and self.activa.filtros_si and self._filtros(self.activa) != self.visor.filtro:
            self._activar(self.activa)              # B-265: el modo cambia qué se elige en la vista
        self._reubicar()          # B-113: si el cambio de modo mostró u ocultó campos, el panel crece o se achica

    def _revisar_selecciones_visibles(self):
        """Al cambiar de modo, las selecciones de campos que dejan de verse dejan de resaltarse en la vista (se conservan
        por si se vuelve al modo anterior) y, si el campo activo se ocultó, la selección pasa al siguiente que falta.
        Un campo en gris cuenta como oculto: no recibe clics."""
        visibles = tuple(c.clave for c in self.campos
                         if isinstance(c, Seleccion) and self._visible(c) and not self._motivo_gris(c))
        anteriores = getattr(self, "_sel_visibles", visibles)
        self._sel_visibles = visibles
        if visibles == anteriores:
            return
        # P-138: un campo obligatorio que aparece vacío (Extensión «Hasta objeto», Inicio «Objeto») se activa, como Agujero
        nuevo = next((c for k in visibles if k not in anteriores and not self.valores.get(k)
                      and self._a_la_vista(c := self._por_clave[k])
                      and (c.minimo > 0 or c.toma_clics and self._seleccion_faltante() is None)), None)
        if nuevo is not None:
            self._activar(nuevo)
        elif self.activa is not None and self.activa.clave not in visibles:
            self._activar(next((self._por_clave[k] for k in visibles
                                if not self.valores.get(k) and self._a_la_vista(self._por_clave[k])), None))
        self._refrescar_seleccion()

    def revisar_enteros(self):
        """B-2092: lo tecleado en un entero marca (o borra) su error y pide la previa."""
        self._validar_expresiones(solo_reglas=True)
        self._programar(tecleo=True)

    def _validar_expresiones(self, solo_reglas=False):
        """Marca en rojo las expresiones inválidas (con el motivo en su tooltip). Devuelve la primera, para llevar a ella.
        `solo_reglas`: al teclear (previa), solo los campos con regla del núcleo (`validar`): los opcionales
        vacíos, como «Límite mínimo», no son un error hasta Aceptar."""
        from ..nucleo import geometria as geo
        primera = None
        if not solo_reglas:
            self.invalidos = set()
        for c in self.campos:
            numerico = isinstance(c, Expresion) or isinstance(c, Entero) and c.validar is not None
            w = dict.get(self.widgets, c.clave)      # sin armar la fila de un campo oculto (B-545)
            if w is not None and not isinstance(c, Expresion):      # B-2092: el campo, o los enteros que lleva dentro
                enteros = [w] if isinstance(w, NumeroEntero) else w.findChildren(NumeroEntero)
                if enteros:
                    malo = (next((m for e in enteros if (m := e.motivo())), None)
                            if self._visible(c) and not self._motivo_gris(c) else None)
                    if malo or w.property("entero_malo"):      # sin tocar el tooltip de un campo sano («No disponible: …»)
                        w.setProperty("entero_malo", bool(malo))
                        w.setStyleSheet(f"background: {temas.color('campo_error')};" if malo else "")
                        w.setToolTip(f"{c.etiqueta}: {malo}" if malo else "")
                    if malo:
                        primera = primera or c
                        self.invalidos.add(c.clave)
                        continue
                    self.invalidos.discard(c.clave)
            if solo_reglas and (not numerico or (c.validar is None and getattr(c, "rango", None) is None)):
                continue
            if solo_reglas:
                self.invalidos.discard(c.clave)
            if numerico and self._motivo_gris(c):      # B-2094: en gris no se puede corregir ni se usa: no bloquea
                self.widgets[c.clave].setStyleSheet("")
                continue
            if numerico and self._visible(c):
                w = self.widgets[c.clave]
                tipo = c.tipo if isinstance(c, Expresion) else ESCALAR
                if getattr(c, "vacio_ok", False) and not w.text().strip():
                    w.setStyleSheet("")
                    w.setToolTip("")
                    self.invalidos.discard(c.clave)
                    continue
                if self._a_medio_teclear(c):
                    w.setStyleSheet("")
                    self.invalidos.add(c.clave)      # sin rojo ni mensaje, pero Aceptar sigue apagado
                    continue
                try:
                    val = acotar(self.ctx.evaluar(w.text(), tipo), tipo)
                    if c.validar is not None:
                        c.validar(val)
                    if isinstance(c, Expresion) and c.rango is not None and not c.rango[0] < val < c.rango[1]:
                        unidad = "°" if c.tipo == ANGULO else ""
                        raise ErrorExpresion(f"Tiene que estar entre {c.rango[0]:g}{unidad} y {c.rango[1]:g}{unidad}, "
                                             f"sin incluirlos.")
                    w.setToolTip(formato.tooltip_valor(val, tipo == ANGULO, tipo == ESCALAR))
                    w.setStyleSheet("")
                except (ErrorExpresion, geo.ErrorGeometria) as e:
                    w.setToolTip(str(e))
                    w.setStyleSheet(f"background: {temas.color('campo_error')};")
                    primera = primera or c
                    self.invalidos.add(c.clave)
        if getattr(self, "boton_ok", None) is not None:
            # B-468: como Fusion, con un valor fuera de rango Aceptar queda apagado. B-444: un campo opcional vacío
            # (sin valor por defecto, como «Límite mínimo») no cuenta: si no, editar una unión dejaba Aceptar gris.
            vacios = {c.clave for c in self.campos if isinstance(c, Expresion) and not c.defecto
                      and not (str(self.valores.get(c.clave) or "") if c.clave in self._pendientes else self.widgets[c.clave].text()).strip()}
            self.boton_ok.setEnabled(self.comando.VIVA or not self.invalidos - vacios)     # «Cerrar» siempre anda
            for c in self.campos if self.invalidos - vacios else ():      # B-2579: sin la cuenta del valor anterior
                if getattr(c, "derivado", False) and (w := dict.get(self.widgets, c.clave)) is not None and "No disponible" not in w.text():
                    w.setText("—")
        return primera

    def _sin_foco(self, w):
        """B-1414: «-» a medio teclear (B-973) deja de serlo al salir del campo: rojo y mensaje, juntos."""
        if not self.cerrando and w.text().strip() and _A_MEDIO_TECLEAR.fullmatch(w.text()):
            self._validar_expresiones()
            self._programar()

    def _mostrar_campo_invalido(self):
        """El mensaje de un valor inválido y su campo quedan juntos: se lleva la vista hasta él."""
        c = self._validar_expresiones()
        enfocado = QApplication.focusWidget()
        if c is not None and not (enfocado is not None and self.desplazador.isAncestorOf(enfocado)):   # tecleando en otro campo, la vista no salta
            self.desplazador.ensureWidgetVisible(self.widgets[c.clave])

    def _cambiar(self, clave, valor):
        if registro_uso.activo is not None:
            self._uso_cambios += 1
            self._uso_cambio = time.perf_counter()
        self.valores[clave] = valor
        self._registrar_uso("comando_editado")
        self._actualizar_visibles()
        self._tras_cambio(clave)
        self._programar(tecleo=True)    # REN-04b: enteros con flechas, listas y casillas también esperan en la 1.ª aparte

    def set_valor(self, clave, valor):
        """Cambia un valor desde afuera (pruebas, manipuladores) y actualiza su widget."""
        w = self.widgets.get(clave)
        campo = next(c for c in self.campos if c.clave == clave)
        if isinstance(campo, Seleccion):
            self.valores[clave] = list(valor)
            self._refrescar_seleccion()
        elif isinstance(w, QLineEdit):
            w.setText(str(valor))
        elif isinstance(w, (QComboBox, _FilaBotones)):
            w.setCurrentIndex(max(w.findData(valor), 0))
        elif isinstance(w, (QCheckBox, QToolButton)):
            w.setChecked(bool(valor))
        elif isinstance(w, NumeroEntero):
            w.poner(valor)
            valor = w.dato()        # B-2574: el freno del asa manda 6.0; se guarda el entero que se ve
        elif isinstance(w, QSpinBox):
            w.setValue(round(float(valor)))
            valor = w.value()
        elif isinstance(campo, (Porcentaje, Deslizador)):
            w.numero.setValue(valor)
        elif isinstance(campo, DosTopes):
            w.poner(valor)
        elif isinstance(campo, Personalizado) and hasattr(w, "poner"):
            w.poner(valor)      # P-527: color, archivo y celdas del SDK también se actualizan al escribirlos desde afuera
        self.valores[clave] = valor if not isinstance(campo, Seleccion) else list(valor)
        self._actualizar_visibles()
        self._tras_cambio(clave)
        self._programar()

    def set_valores(self, nuevos):
        """Cambia varios valores de una vez sin una vista previa por cada uno (al pasar de una fila de una lista a otra):
        los widgets se actualizan sin avisar y al final se recalcula todo una sola vez."""
        for clave, valor in nuevos.items():
            campo = next((c for c in self.campos if c.clave == clave), None)
            w = self.widgets.get(clave)
            self.valores[clave] = list(valor) if isinstance(campo, Seleccion) else valor
            if isinstance(campo, Personalizado) and hasattr(w, "poner"):
                w.poner(valor)      # SDK 1.42: el widget propio se actualiza sin avisar (color, archivo, celdas)
                continue
            if w is None or isinstance(campo, (Seleccion, Personalizado, Info)):
                continue
            if isinstance(campo, Deslizador):
                w.numero.setValue(valor)
                continue
            if isinstance(campo, DosTopes):
                w.poner(valor)
                continue
            w.blockSignals(True)
            try:
                if isinstance(w, QLineEdit):
                    w.setText(str(valor))
                elif isinstance(w, (QComboBox, _FilaBotones)):
                    w.setCurrentIndex(max(w.findData(valor), 0))
                elif isinstance(w, (QCheckBox, QToolButton)):
                    w.setChecked(bool(valor))
                elif isinstance(w, NumeroEntero):
                    w.poner(valor)
                elif isinstance(w, QSpinBox):
                    w.setValue(int(valor))
            finally:
                w.blockSignals(False)
        self._refrescar_seleccion()
        self._actualizar_visibles()
        self._programar()

    # ------------------------------------------------------------ selección en la vista
    def _activar(self, campo):
        self.activa = campo
        self.activada.emit(campo)
        if (self._uso_error or "").startswith("Elegí"):     # B-2113: la guía sigue al campo que se toca
            self._programar()
        if self._sobre_hit is not None:     # otro campo: la previa del cursor ya no corresponde
            self._sobre_hit = None
            self._programar()
        self._pintar_filas()
        self.visor.set_filtro(self._filtros(campo) if campo is not None else None)
        if self.comando.CLAVE == "revolucion" and campo is not None and campo.clave == "eje":
            navegador = getattr(self.ctx.ventana, "navegador", None)
            if navegador is not None:
                navegador.revelar("__x__")  # los ejes ocultos se eligen desde el árbol, sin cambiar su visibilidad
        # H-72: en un campo de varias caras o cuerpos, arrastrar en la vista elige con una ventana (como Fusion)
        self.visor.ventana_en_comando = bool(campo is not None and campo.maximo != 1
                                             and (campo.lazo or set(campo.filtros) & {"cara", "cuerpo", "perfil"}))   # B-268
        # en un campo de varios perfiles, tocar una letra elige el texto entero (como Fusion)
        self.visor.cuerpo_primero = bool(campo is not None and campo.cuerpo_primero)
        self.visor.texto_entero = bool(campo is not None and campo.maximo is None and "perfil" in campo.filtros)

    @property
    def _sobre_activo(self):
        return self._sobre_hit is not None

    def _sobre(self, hit):
        """Preview On Hover (Fusion): con el cursor sobre una geometría válida del campo activo se ve el resultado como si
        se la hubiera elegido, sin elegirla. Mientras dure, todo recálculo de la previa usa esa geometría (`_calcular_previa`).
        Si esa previa falla (geometría que no sirve) no se muestra nada de ella."""
        campo = self.activa
        if self.cerrando or campo is None or campo.clave not in self.comando.PREVIA_SOBRE:
            return
        if hit is None or not self.comando.sobre_listo(self.valores):
            if self._sobre_hit is not None:
                self._sobre_hit = None
                self._calcular_previa()
            return
        self._sobre_hit = hit
        self._t_previa.stop()
        self._calcular_previa()
        if not (self._previa_ok or self._previa_aparte):
            self._sobre_hit = None
            self._calcular_previa()

    def _filtros(self, campo):
        return set(campo.filtros_si(self.valores)) if campo.filtros_si else campo.filtros

    def _pintar_filas(self):
        """Cada fila de selección dice QUÉ tiene (nombre y rasgo de lo elegido) o qué espera (Elegir cara o arista)."""
        for clave, fila in self.filas_sel.items():
            campo, hits = self._por_clave[clave], self.valores.get(clave) or []
            try:
                texto, detalle = describir_seleccion(hits, self.ctx)
                items = [describir_ref(h["ref"], self.ctx) for h in hits]
            except Exception:  # noqa: BLE001 — una referencia que no se puede nombrar no tumba el panel
                texto, detalle, items = (f"{len(hits)} seleccionado(s)" if hits else ""), "", []
            vacio = texto_filtros(campo.filtros, campo.maximo != 1)
            iconos_items = []
            for h in hits:
                ref = h.get("ref")
                cuerpo = (self.ctx.estado.cuerpos.get(ref.get("cuerpo"))
                          if isinstance(ref, dict) and ref.get("tipo") == "cuerpo" else None)
                iconos_items.append(icono_cuerpo(cuerpo.tipo) if cuerpo is not None else None)
            texto, detalle, vacio, items, iconos_items = self.comando.fila_seleccion(
                self, clave, texto, detalle, vacio, items, iconos_items)
            fila.set_estado(len(hits), self.activa is not None and clave == self.activa.clave, texto, detalle, vacio, items,
                            iconos_items)

    def _quitar(self, campo, i):
        """Quita una sola referencia de un campo con varias (menú ▾ de la fila)."""
        lista = list(self.valores.get(campo.clave) or [])
        if 0 <= i < len(lista):
            del lista[i]
            self.comando.al_reordenar(self, campo.clave, lista)
            self.valores[campo.clave] = lista
            self._refrescar_seleccion()
            self._actualizar_visibles()
            self._tras_cambio(campo.clave)
            self._programar()

    def _reordenar(self, campo, i, j):
        """Sube o baja una fila de una `ListaSeleccion`: el orden de los perfiles es el de la solevación."""
        lista = list(self.valores.get(campo.clave) or [])
        if 0 <= j < len(lista):
            lista[i], lista[j] = lista[j], lista[i]
            self.comando.al_reordenar(self, campo.clave, lista)
            self.valores[campo.clave] = lista
            self._refrescar_seleccion()
            self.filas_sel[campo.clave].tabla.selectRow(j)
            self._actualizar_visibles()
            self._tras_cambio(campo.clave)
            self._programar()

    def _limpiar(self, campo):
        if campo.maximo == 1:
            self.comando.al_reordenar(self, campo.clave, [])
        self.valores[campo.clave] = []
        self._refrescar_seleccion()
        self._activar(campo)
        self._tras_cambio(campo.clave)
        self._programar()

    def elegir_boceto(self, op_id):
        """Un boceto elegido en el navegador o el timeline entra entero a un campo de perfiles, con el texto y sin los
        huecos de sus letras (Fusion: Extrude reference, Profiles). False si el campo activo no lo toma."""
        from ..nucleo.perfiles import perfiles_de_boceto
        from ..timeline.operaciones import OpExtrusion
        campo, br = self.activa, self.ctx.estado.bocetos.get(op_id)
        if campo is not None and br is not None and "boceto" in campo.filtros:     # SDK 1.73: el boceto entero, no sus perfiles
            self._elegida(hit_desde_ref({"tipo": "boceto", "boceto": op_id}, self.ctx.estado))
            return True
        if campo is None or br is None or "perfil" not in campo.filtros or campo.maximo is not None:
            return False
        hits = [hit_desde_ref({"tipo": "perfil", "boceto": op_id, **OpExtrusion.referencia_perfil(p, br)}, self.ctx.estado)
                for p in perfiles_de_boceto(br)]
        if hits:                     # si falta alguno entra todo; si ya estaban todos, sale
            faltante = next((h for h in hits if all(x["ref"] != h["ref"] for x in self.valores.get(campo.clave) or [])), hits[0])
            self._elegida(faltante, hits)
        return bool(hits)

    def elegir_operacion(self, op_id):
        """SDK 1.66: un paso tocado en el timeline entra a un campo que acepta operaciones (su resultado)."""
        campo = self.activa
        if campo is None or not getattr(campo, "acepta_operaciones", False):
            return False
        if op_id not in {o.id for o in self.ctx.doc.operaciones[:self.ctx.indice]}:
            self._mostrar("Ese paso está después de este en el timeline.", tipo="aviso")
            return True
        op = next(o for o in self.ctx.doc.operaciones if o.id == op_id)
        self._elegida(hit_desde_ref({"tipo": "operacion", "id": op_id, "nombre": op.nombre}, self.ctx.estado))
        return True

    def elegir_varias(self, hits):
        """Selección en ventana dentro del comando (H-72): suma al campo activo lo que acepta y todavía no tiene."""
        campo = self.activa
        if campo is None:
            return
        tiene = self.valores.get(campo.clave) or []
        nuevos = [h for h in hits if acepta(self._filtros(campo), h) and buscar_misma(tiene, h, self.ctx.estado) is None]
        if campo.maximo is not None:                  # un campo de 1 o 2 no recibe más de lo que admite
            nuevos = nuevos[:max(0, campo.maximo - len(tiene))]
        if nuevos:
            self._elegida(nuevos[0], grupo=nuevos)

    def _elegida(self, hit, grupo=None):
        self._sobre_hit = None              # el clic elige de verdad: la previa pasa a ser la de lo elegido
        campo = self.activa
        if campo is None or not self.isVisible():
            return
        if campo.destino is not None:       # SDK 1.86: una fila de un «repetible» pide una arista, un eje…
            campo.destino(hit)
            return
        try:
            hit = self.comando.ajustar_hit(campo, hit, self.ctx, self.visor) or hit
        except Exception:  # noqa: BLE001 — sin el ajuste, vale lo que se tocó
            pass
        lista = list(self.valores.get(campo.clave) or [])
        repetida = buscar_misma(lista, hit, self.ctx.estado)
        destino = campo.desvio(self.valores, hit, self.ctx) if campo.desvio and grupo is None and repetida is None else None
        if destino is not None:
            clave, otros = destino
            tenia = self.valores.get(clave) or []
            misma = buscar_misma(tenia, hit, self.ctx.estado)
            quedan = [h for h in tenia if h is not misma]
            destino_campo = next((c for c in self.campos if c.clave == clave), None)
            # B-340: un campo de varios que no es este (Repujado: las «Caras») suma lo desviado; si no, lo reemplaza (B-338)
            suma = destino_campo is not None and destino_campo.maximo is None and clave != campo.clave
            self.set_valores(dict(otros, **{clave: [*tenia, hit] if suma else [hit]}) if len(quedan) == len(tenia)
                             else {clave: quedan})
            self._tras_cambio(clave)
            return
        if grupo is None and "perfil" in campo.filtros:
            try:
                if self.visor.es_hueco_texto(hit):     # el hueco de la «o» de un texto es aire: no se elige
                    return
                if campo.maximo is None:
                    grupo = self.visor.hits_texto(hit)
            except Exception:  # noqa: BLE001 — sin el grupo, se elige la letra sola
                grupo = None
        if grupo is None:
            try:
                grupo = self.comando.grupo_de(campo, hit, self.valores, self.ctx)
            except Exception:  # noqa: BLE001 — sin el grupo, se elige lo tocado
                grupo = None
        if grupo:                           # una letra de un texto: entra (o sale) el texto entero
            refs = [h["ref"] for h in grupo]
            if repetida is not None:
                lista = [h for h in lista if h["ref"] not in refs]
            else:
                lista += [h for h in grupo if all(x["ref"] != h["ref"] for x in lista)]
        elif repetida is not None:          # clic sobre algo ya elegido: se quita (como Fusion)
            lista.remove(repetida)
        elif campo.maximo == 1:
            lista = [hit]
        elif campo.maximo is None or len(lista) < campo.maximo:
            lista.append(hit)
        self.comando.al_reordenar(self, campo.clave, lista)
        self.valores[campo.clave] = lista
        self._refrescar_seleccion()
        if campo.maximo is not None and len(lista) >= campo.maximo:
            siguiente = self._siguiente_seleccion(campo) or self._seleccion_faltante()
            self._activar(siguiente if siguiente is not None else campo)
        else:
            self._activar(campo)
        self._actualizar_visibles()
        self._tras_cambio(campo.clave)
        self.comando.al_elegir(self, campo.clave)
        self._programar()

    def _tecla_deshacer(self, e):
        """P-461 y B-2465: Ctrl+Z y Rehacer deshacen y reponen el último arrastre de un asa; el atajo global no los gana
        mientras haya uno. True si la tecla era para la tarjeta."""
        if e.type() not in (QEvent.KeyPress, QEvent.ShortcutOverride) or not self.isVisible() or not self.manipuladores:
            return False
        rehacer = e.matches(QKeySequence.Redo) or (e.key() == Qt.Key_Y and e.modifiers() == Qt.ControlModifier)
        if not (rehacer or e.matches(QKeySequence.Undo)) or not self.manipuladores.puede_deshacer(rehacer):
            return False
        if e.type() == QEvent.ShortcutOverride:
            e.accept()
        else:
            self.manipuladores.deshacer_arrastre(rehacer)
        return True

    def event(self, e):
        if self._tecla_deshacer(e):          # con el foco en un campo de la tarjeta que no usa la tecla
            return True
        return super().event(e)

    def eventFilter(self, obj, e):
        if obj is self.visor and e.type() == QEvent.MouseButtonRelease:
            self._pos_clic = e.position()
        if obj is self.visor and self._tecla_deshacer(e):
            return e.type() == QEvent.KeyPress
        if (obj is self.visor and e.type() == QEvent.KeyPress and e.key() in (Qt.Key_Return, Qt.Key_Enter)
                and self.isVisible()):
            if self.boton_ok.isEnabled():               # B-541: Enter con el foco en la vista acepta, como Fusion
                self._enter()
            return True
        if (obj is self.visor and e.type() == QEvent.KeyPress and self.isVisible()
                and self.comando.tecla(self, e)):       # P-455: flechas del teclado mueven (Mover/copiar)
            return True
        if obj is self.visor and e.type() == QEvent.KeyPress and e.key() == Qt.Key_Tab and self.isVisible():
            self._tab_a_la_tarjeta()                    # P-703: Tab desde la vista entra a la tarjeta
            return True
        return super().eventFilter(obj, e)

    def _tab_a_la_tarjeta(self):
        w = self.nextInFocusChain()
        while w is not self:
            if self.isAncestorOf(w) and w.isVisibleTo(self) and w.isEnabled() and w.focusPolicy() & Qt.TabFocus:
                w.setFocus(Qt.TabFocusReason)
                return
            w = w.nextInFocusChain()

    def elegir_plano_origen(self, ref):
        """El botón «Superior (XY)» y compañía: el plano va a su campo aunque el activo sea otro (P-697)."""
        campo = next((c for c in self.campos if c.clave == self.comando.CAMPO_PLANO), None)
        if campo is not None and campo is not self.activa:
            self._activar(campo)
        self._elegida(hit_desde_ref({"tipo": "plano", "id": ref}, self.ctx.estado))

    def _ofrecer_planos(self, activo=True):
        """B-2378: sin cuerpos ni plano elegido no hay nada que tocar: se ofrecen los planos de origen como en Crear
        boceto (dibujados aunque estén ocultos, y con su botón por nombre). Con caras planas no: las taparían (B-626).
        P-697: una pieza toda curva (una esfera) tampoco tiene qué tocar."""
        pide = (activo and self.comando.OFRECE_PLANOS and self.ctx.op is None
                and not self.valores.get(self.comando.CAMPO_PLANO))
        if pide:
            from ..nucleo import geometria as geo
            from ..nucleo import referencias as refs
            if self._hay_caras_planas is None:        # una vez por tarjeta: recorre las caras de los cuerpos
                self._hay_caras_planas = any(geo.plano_de_cara(cara) is not None for c in self.ctx.estado.cuerpos.values()
                                             if c.tipo != "malla" for cara in refs.subformas(c.forma, "cara"))
            pide = not self._hay_caras_planas
        if pide == self.visor.pide_plano:
            return
        self.visor.pide_plano = pide
        area = getattr(self.ctx.ventana, "area", None)
        if area is not None:
            area.mostrar_selector_plano(pide)
        if pide and self.visor._caja_escena() is None:      # sin nada que mirar, la cámara vuelve al origen (P-468)
            self.visor.encuadrar()
        self.visor.update()

    def _clic_de_otro_rol(self):
        """P-138: un clic que el campo activo no acepta (el visor no eligió nada) va al primer campo de selección que
        sigue, obligatorio, vacío y a la vista, que sí lo acepta: el eje de Revolución, la ruta del Barrido, el plano de
        Simetría. A uno optativo (los «Objetos» de Cortar) no: tocar una cara curva no mete el cuerpo sin querer."""
        campo, pos = self.activa, self._pos_clic
        sels = [c for c in self.campos if isinstance(c, Seleccion) and self._a_la_vista(c)]
        if campo not in sels or pos is None or not self.isVisible() or getattr(self.visor, "_sin_capturar", False):
            return
        for c in sels[sels.index(campo) + 1:]:
            hit = None if self.valores.get(c.clave) or c.minimo < 1 and not c.toma_clics else self.visor.elegir_entidad(pos, self._filtros(c))
            if hit is not None:
                self._activar(c)
                self._elegida(hit)
                return
        filtros = self._filtros(campo)      # B-2134: el campo pide cara plana y se tocó una curva: decirlo
        if "cara_plana" in filtros and "cara" not in filtros and self.visor.elegir_entidad(pos, {"cara"}) is not None:
            self._mostrar("Esa cara es curva: elegí una cara plana", aviso=True)

    def _siguiente_seleccion(self, campo):
        sels = [c for c in self.campos if isinstance(c, Seleccion) and self._a_la_vista(c)]
        if campo not in sels:
            return None
        for c in sels[sels.index(campo) + 1:]:
            if not self.valores.get(c.clave):
                return c
        return None

    def _seleccion_faltante(self):
        """La primera selección obligatoria que quedó vacía, también ANTES del campo lleno (B-623: en
        Dividir cuerpo, la herramienta elegida primero dejaba activa su fila, que acepta cuerpos, y el clic
        del cuerpo se perdía ahí)."""
        return next((c for c in self.campos if isinstance(c, Seleccion) and c.minimo > 0
                     and self._a_la_vista(c) and not self.valores.get(c.clave)), None)

    def _refrescar_seleccion(self):
        self._previa_aislada = False     # otra selección es otra geometría: la próxima previa vuelve a ensayarse aislada
        prims = []
        for c in self.campos:
            if isinstance(c, Seleccion) and self._visible(c) and not c.sin_resalte \
                    and not self.comando.sin_resalte_de(self.valores, c.clave):
                for h in self.valores.get(c.clave) or []:
                    dibujo = h.get("dibujo") or []
                    if c.solo_contorno:
                        from .visor3d import contorno_de_triangulos
                        dibujo = [("lineas", contorno_de_triangulos(p[1]), None, 2) if p[0] == "tris" else p
                                  for p in dibujo]
                    prims.extend(dibujo)
        prims.extend(self.comando.resaltes_extra(self))
        self.visor.set_capa("seleccion", prims)
        self._ofrecer_planos()
        self._pintar_filas()
        self._informar_medidas()

    def _informar_medidas(self):
        """Medidas de lo elegido abajo a la derecha, como Fusion ("1 Perfil | Área: 1341.141 mm^2")."""
        info = getattr(self.ctx.ventana, "info_seleccion", None)
        if info is None:
            return
        lista = [h for c in self.campos if isinstance(c, Seleccion) and self._visible(c)
                 for h in self.valores.get(c.clave) or []]
        try:
            from .medidas import texto_medidas
            texto = texto_medidas([_con_forma(h, self.ctx.estado) for h in lista], self.ctx.estado)
        except Exception:  # noqa: BLE001 — una medida que no se puede calcular no rompe el comando
            texto = ""
        info(texto)

    # ------------------------------------------------------------ vista previa
    def _limpiar_mensaje(self):
        """Cambió un valor o una selección: el aviso de antes ya no vale y se va al instante, sin esperar a la previa
        (que lo vuelve a mostrar si sigue siendo cierto). El «Calculando…» de la previa aparte se queda."""
        if self.mensaje.text() and self.mensaje.property("tipo") != "calculando":
            self.mensaje.setText("")
            self.mensaje.setVisible(False)
            self.icono_mensaje.setVisible(False)
            self._reubicar()

    def _programar(self, tecleo=False):
        self._limpiar_mensaje()
        self._tecleado = tecleo
        gestor = self.manipuladores
        if gestor is not None and gestor.arrastrando and self._t_previa.isActive():
            pass                             # arrastrando un asa: el cálculo ya pedido toma el último valor
        else:
            self._t_previa.start()
        if gestor is not None:
            gestor.actualizar()

    def valores_visibles(self):
        return {c.clave: self.valores.get(c.clave) for c in self.campos if self._visible(c)} | {
            k: v for k, v in self.valores.items() if k not in {c.clave for c in self.campos}}

    def _calcular_previa(self, en_ventana=False):
        inicio = time.perf_counter()
        clave = self.activa.clave if self._sobre_hit is not None and self.activa is not None else None
        elegido = self.valores.get(clave) if clave else None
        if clave:
            self.valores[clave] = [self._sobre_hit]
        esperar = False
        try:
            esperar = self._calcular_previa_ahora(en_ventana)
        finally:
            if clave:
                self.valores[clave] = elegido
            ms = (time.perf_counter() - inicio) * 1000
            if esperar:
                self._t_previa.start(PREVIA_ESPERA_MAX_MS)
            elif not self._previa_aparte:       # REN-04b: lanzar la aparte tarda ~0 ms; su intervalo lo fija `_recibir_previa`
                self._poner_intervalo_previa(ms)
        if self.manipuladores is not None and not self._previa_aparte:      # la aparte avisa al volver
            self.manipuladores.previa_calculada(self._previa_ok)

    def _poner_intervalo_previa(self, ms):
        self._t_previa.setInterval(0 if ms < PREVIA_CUADRO_MS else int(min(ms, PREVIA_ESPERA_MAX_MS)))     # `ms` puede ser inf

    def _a_medio_teclear(self, c):
        w = dict.get(self.widgets, c.clave)      # sin armar la fila de un campo oculto (B-545)
        return (isinstance(c, Expresion) and isinstance(w, QLineEdit) and w.hasFocus() and bool(w.text().strip())
                and _A_MEDIO_TECLEAR.fullmatch(w.text()) is not None)

    def _calcular_previa_ahora(self, en_ventana=False):
        if any(self._a_medio_teclear(c) and self._visible(c) for c in self.campos):
            return False             # B-973: quedan la previa y el mensaje de antes hasta que llegue el número
        if self._seleccion_invalida is not None:
            self._seleccion_invalida.setStyleSheet("")
            self._seleccion_invalida = None
        for c in self.campos:
            if isinstance(c, Info) and c.clave not in self._pendientes:      # B-545: la de una fila sin armar, al armarla
                self._poner_info(c)
        self._previa_ok = False
        self._previa_aparte = False
        if self.comando.VIVA:           # P-603: lo que falta o está mal lo dice al aplicar; acá solo se marca en rojo
            self._validar_expresiones(solo_reglas=True)
            self._previa_ok = True
            return
        if self.comando.SIN_OP:
            invalido = self._validar_expresiones(solo_reglas=True)     # re-enciende Aceptar si los valores sirven (UX-7)
            # Sin `mostrar` propio nadie más dice qué falta (los que lo tienen, como Aspecto, lo dicen con ErrorComando); «Cerrar» no necesita datos
            propio = type(self.comando).mostrar is not Comando.mostrar or self.comando.TEXTO_ACEPTAR == "Cerrar"
            falta = None if propio else next(
                (c for c in self.campos if isinstance(c, Seleccion) and not c.oculta and self._visible(c)
                 and _cuantos(self.valores.get(c.clave)) < c.minimo), None)
            try:
                if invalido is not None:      # B-2092: el motivo no lo tapa el «sin mensaje» de abajo
                    raise ErrorExpresion(self.widgets[invalido.clave].toolTip())
                self.comando.mostrar(self.valores, self.ctx)
                if falta is None:
                    self._mostrar("")
                else:       # UX-7: sin lo obligatorio elegido Aceptar queda gris y dice qué falta
                    self.boton_ok.setEnabled(False)
                    self._mostrar(f"Elegí: {falta.etiqueta}", tipo="instruccion")
            except ErrorComando as e:
                if self.comando.TEXTO_ACEPTAR != "Cerrar":      # UX-7: falta algo por elegir: Aceptar gris y el motivo abajo; «Cerrar» no necesita datos
                    self.boton_ok.setEnabled(False)
                self._mostrar(str(e), tipo="error" if isinstance(e, ErrorArchivo) else
                              "invalido" if isinstance(e, ErrorSeleccion) else "instruccion")
                self._marcar_campo_de(e)      # un valor que no sirve: su campo en rojo
            except ErrorExpresion as e:
                self._mostrar(str(e), tipo="invalido")
                self._mostrar_campo_invalido()
                self.boton_ok.setEnabled(False)
            except Exception as e:  # noqa: BLE001 — el análisis que falla se informa, no tumba la app
                self._mostrar(str(e), tipo="error")
            self._previa_ok = True
            return
        try:
            invalido = self._validar_expresiones(solo_reglas=True)
            if invalido is not None:
                raise ErrorExpresion(self.widgets[invalido.clave].toolTip())
            op = self.comando.construir(self.valores, self.ctx)
        except (ErrorComando, ErrorExpresion) as e:
            self._cancelar_previa_hijo()
            self.ultima_op = None
            if isinstance(e, ErrorSeleccion):
                self._seleccion_invalida = self.filas_sel[e.campo].boton
                self._seleccion_invalida.setStyleSheet(f"background: {temas.color('campo_error')};")
            self.boton_ok.setEnabled(False)       # B-1178: si no se puede crear el paso, Aceptar queda gris (como Fusion)
            self._mostrar(str(e), tipo="error" if isinstance(e, ErrorArchivo) else
                          "invalido" if isinstance(e, (ErrorSeleccion, ErrorExpresion)) else "instruccion")
            if isinstance(e, ErrorExpresion):
                self._mostrar_campo_invalido()
                self.boton_ok.setEnabled(False)       # B-2094: el error de una fila no marca un campo y lo re-encendía
            self._previa_vista(None)
            self.previa.emit(None)
            return
        self.ultima_op = op
        if op is None or not self.comando.PREVIA:
            self._mostrar("")
            self._previa_ok = True
            return
        arrastrando = self.manipuladores is not None and self.manipuladores.arrastrando
        aparte = not en_ventana and (self._hijo_previa is not None or self._previa_pesada(op))
        # G1 (Mover): con el asa agarrada se mueve el dibujo ya hecho; la forma exacta se calcula al soltar
        if arrastrando and self.comando.previa_arrastre(self, op):
            if self._hijo_previa is not None:
                self._pendiente_hijo = op
            self._previa_ok = self._previa_rapida = True
            self._mostrar("")
            return
        self._previa_rapida = False
        # FL-2: el prisma se ve al instante al arrastrar y mientras la forma exacta se calcula aparte, que lo reemplaza
        if arrastrando or aparte:
            try:
                if self._previsualizar_prisma(op, arrastrando) and arrastrando:
                    if self._hijo_previa is not None:
                        self._pendiente_hijo = op     # la respuesta vieja del proceso aparte no tapa el prisma
                    return
            except Exception as e:  # noqa: BLE001 — fuera del arrastre, el error lo dice la forma exacta
                if arrastrando:
                    self._mostrar(str(e), tipo="error")
                    self._previa_vista(None)
                    self.previa.emit(None)
                    return
        if self._hijo_previa is not None:
            self._pendiente_hijo = op     # un solo cálculo activo; nunca se encolan los movimientos intermedios
            self._previa_aparte = True
            return
        if aparte:
            self._previa_aparte = True
            # REN-04: la 1.ª aparte que viene de teclear en un campo espera como las demás: si no, «3» sale antes de «30».
            # Abrir el panel, soltar un asa, Aceptar y el sobrevuelo la calculan ya, como antes.
            if self._primera_aparte and self._tecleado and self.sender() is self._t_previa:
                self._primera_aparte = False
                return True             # _calcular_previa rearma el reloj en 220 ms
            self._iniciar_previa(op)
            return
        try:
            from ..nucleo import geometria as geo
            inicio = time.perf_counter()
            try:
                with geo.en_serie():         # B-293
                    estado, avisos = self.ctx.doc.previsualizar(op, self.ctx.indice,
                                                             en_vivo=self._previa_aislada or op.TIPO in TIPOS_LIVIANOS,
                                                             aproximada=True)
            finally:
                self._ms_previa = _firma_previa(op), (time.perf_counter() - inicio) * 1000, _magnitud_previa(self.ctx, op)
            self._previa_aislada = True
        except Exception as e:  # noqa: BLE001 — se muestra el error del kernel como en Fusion
            self._mostrar(str(e), tipo="error")
            if self.comando.ERROR_APAGA_ACEPTAR:
                self.boton_ok.setEnabled(False)
            self._marcar_campo_de(e)
            self._previa_vista(None)
            self.previa.emit(None)
            return
        self._previa_ok = True
        self._mostrar(" ".join(avisos), tipo="aviso")
        self._previa_vista(op)
        self._previa_lista(estado)
        self._registrar_previa_lista(None, kernel_ms=(time.perf_counter() - inicio) * 1000)
        # FL-1b: también cuenta mallarla en el visor (un barrido: 20 ms de kernel y 0,4 s de malla)
        self._ms_previa = _firma_previa(op), (time.perf_counter() - inicio) * 1000, _magnitud_previa(self.ctx, op)

    def previa_sana(self, cambios, tope_ms=None):
        """¿Sale sana la previa con `cambios` (textos de campos)? Sin mostrar nada; None si es pesada y no se prueba acá.
        B-345: el asa busca así su tope; `tope_ms`: lo que puede tardar una previa medida para probarla en la ventana."""
        from ..nucleo import geometria as geo
        try:
            op = self.comando.construir(dict(self.valores, **cambios), self.ctx)
            if op is None or not self.comando.PREVIA:
                return True
            if self._previa_pesada(op, tope_ms):
                return None
            with geo.en_serie():         # B-293
                self.ctx.doc.previsualizar(op, self.ctx.indice, en_vivo=True)
            return True
        except Exception:  # noqa: BLE001 — cualquier falla (dato o kernel) es «no sana»
            return False

    def _previa_lista(self, estado):
        self._estado_previa = estado
        self.visor.cuerpos_de_previa = frozenset(estado.cuerpos) - frozenset(self.ctx.estado.cuerpos)
        self.previa.emit(estado)
        try:
            self.comando.analizar_previa(self.valores, self.ctx, estado, self.visor)
        except Exception as e:  # noqa: BLE001 — el análisis que falla se informa, no tumba la vista previa
            self._mostrar(f"⚠ {e}", tipo="aviso")
        self._avisar_previa(estado)
        if self._choque_pendiente and not (self.manipuladores is not None and self.manipuladores.arrastrando):
            self.avisar_choque()

    def avisar_choque(self):
        """P-460: al soltar un asa, un renglón avisa si lo movido choca con otro cuerpo (volumen común, como Interferencia).
        Nunca durante el arrastre; el cálculo va una vez por soltada y, si falla, no avisa nada."""
        self._choque_pendiente = False
        estado = getattr(self, "_estado_previa", None)
        if estado is None or not getattr(self.comando, "AVISO_CHOQUE", False):
            return
        try:
            from ..nucleo import analisis as an
            antes = self.ctx.estado.cuerpos
            solidos = {i: c for i, c in estado.cuerpos.items() if getattr(c, "tipo", "solido") == "solido"}
            movidos = {i for i, c in solidos.items() if i not in antes or antes[i].forma is not c.forma}
            choca = {i for p in an.interferencias({i: c.forma for i, c in solidos.items()})
                     for i in (p["a"], p["b"]) if (p["a"] in movidos) != (p["b"] in movidos) and i not in movidos}
            if choca:
                nombres = ", ".join(solidos[i].nombre for i in sorted(choca))
                self._mostrar(f"Choca con {nombres}.", tipo="aviso")
        except Exception:  # noqa: BLE001 — el aviso es una ayuda: si el cálculo falla, no se muestra
            log.debug("aviso de choque", exc_info=True)

    def _registrar_previa_lista(self, etapas, t_recibida=None, kernel_ms=None):
        """Evento «previa_lista» del registro de uso: de quién es cada milisegundo entre pedir la previa y verla. Aparte
        (`etapas` del trabajador): `espera` = cola + receta enviada hasta que el trabajador la toma, `vuelta` = codificar +
        traerla + leerla, `ventana` = dibujarla; en la ventana (`etapas` None) solo `kernel_ms`. B-840."""
        if registro_uso.activo is None:
            return
        ahora = time.time()
        if etapas is None:
            datos = {"aparte": False, "kernel_ms": round(kernel_ms, 1)}
        else:
            datos = {"aparte": True, "total_ms": round((ahora - self._t_pedido) * 1000, 1),
                     "espera_ms": round((etapas["t_ini"] - self._t_pedido) * 1000, 1),
                     "recalculo_ms": round(etapas["recalculo_ms"], 1), "kernel_ms": round(etapas["kernel_ms"], 1),
                     "malla_ms": round(etapas["malla_ms"], 1),
                     "vuelta_ms": round((t_recibida - etapas["t_fin"]) * 1000, 1),
                     "ventana_ms": round((ahora - t_recibida) * 1000, 1)}
        registro_uso.activo.emitir("previa_lista", {"comando": self.comando.CLAVE, **datos})

    def _avisar_previa(self, estado):
        try:
            self.comando.previa_lista(self, estado)
        except Exception as e:  # noqa: BLE001 — si el ajuste falla, la previa sigue sirviendo
            self._mostrar(f"⚠ {e}", tipo="aviso")

    def _previsualizar_prisma(self, op, arrastrando=True):
        """Previa barata de Extruir (P-44) y Revolución (FL-2): la malla del perfil estirada o girada, sin tocar el
        kernel. Con «Cortar» se ve la herramienta en rojo translúcido, como Fusion. `arrastrando`: con el asa agarrada;
        si no, la forma exacta llega enseguida del proceso aparte y la reemplaza (y es ella la que ajusta la operación y
        avisa). False si este paso no tiene previa barata."""
        p = op.p
        if (op.TIPO not in ("extrusion", "revolucion")
                or p.get("operacion") not in ("nuevo", "unir", "cortar")
                or (op.TIPO == "extrusion" and (
                    p.get("tipo") != "solida" or p.get("inicio") != "plano" or p.get("extension") != "distancia"
                    or p.get("extension2") != "distancia" or abs(self.ctx.evaluar(p["conicidad"], ANGULO)) > 1e-9
                    or abs(self.ctx.evaluar(p["conicidad2"], ANGULO)) > 1e-9))
                or (op.TIPO == "revolucion" and (p.get("extension") not in ("angulo", "completa")
                                                 or p.get("tipo") == "delgada"))):       # la pared la arma el kernel
            self._prisma_previa = None
            return False
        from ..nucleo import geometria as geo, render_cpu as rc
        from ..nucleo.malla import Malla, caja_columnas
        from ..timeline.operaciones import Contexto
        import numpy as np

        variables = {"distancia", "distancia2", "direccion", "medida", "simetrica", "invertir", "operacion", "objetivos",
                     "angulo", "angulo2", "extension"}
        firma = (self.ctx.estado, op.TIPO, repr({k: v for k, v in p.items() if k not in variables}),
                 p.get("invertir") if op.TIPO == "revolucion" else None)
        if self._prisma_previa is None or self._prisma_previa[0] != firma:
            if self._prisma_fallo == firma:
                return False
            try:
                plano, caras = op._caras(self.ctx.estado, Contexto(self.ctx.doc.parametros.valores()))
                # FL-2: la malla sale de la triangulación de los perfiles que ya tiene el visor, sin kernel.
                # B-359: siempre cuerpo nuevo; con «Unir» se ven la pieza y la malla juntas y la unión sale del kernel.
                tris = np.concatenate([self.visor._tris_perfil(c) for c in caras])
                if op.TIPO == "extrusion":
                    v, n, seg = rc.prisma_unidad(tris, plano.normal)
                    datos = rc.PrismaVisual(v, n, seg, plano.origen, plano.normal)
                else:
                    datos = (tris, plano.normal, *op.eje_de_giro(self.ctx.estado, plano))
                    v = rc.revolucion_visual(*datos, 0, 1)[0]
            except Exception:  # noqa: BLE001 — B-453/B-458: la previa barata es un atajo; si no puede, va la normal sin su error
                self._prisma_previa, self._prisma_fallo = None, firma
                return False
            estado = self.ctx.estado.copia()
            cid = estado.nuevo_cuerpo(op.id, Malla(v, np.arange(len(v)).reshape(-1, 3)))
            self._prisma_previa = firma, estado, {cid: datos}, self.ctx.estado.copia()
            if self.manipuladores is not None:
                self.manipuladores.actualizar()  # prepara también el apoyo del asa antes del primer movimiento
        _, estado, plantillas, sin_cuerpo = self._prisma_previa
        if op.TIPO == "extrusion":
            d1 = self.ctx.evaluar(p["distancia"])
            modo = "simetrica" if p.get("simetrica") else p["direccion"]
            medida = "total" if p.get("simetrica") else p["medida"]
            d2 = self.ctx.evaluar(p["distancia2"]) if modo == "dos_lados" else None
            geo.exigir_distancias_extrusion(modo, d1, d2, medida)
            a, b = tramo_previa(modo, d1, d2, medida, p.get("invertir"))
            mallas = {cid: prisma.transformar(a, b) for cid, prisma in plantillas.items()}
            cajas = {cid: prisma.caja(a, b) for cid, prisma in plantillas.items()}
        else:
            a2 = self.ctx.evaluar(p["angulo2"], ANGULO) if p.get("direccion") == "dos_lados" else 0.0
            a, b = tramo_revolucion(p, self.ctx.evaluar(p["angulo"], ANGULO), a2)
            mallas = {cid: rc.revolucion_visual(*datos, a, b) for cid, datos in plantillas.items()}
            cajas = {cid: caja_columnas(m[0]) for cid, m in mallas.items()}
        rojo = None
        if p["operacion"] == "cortar":       # la pieza queda como está y encima va la herramienta en rojo
            from .manipuladores import tris_rojos
            rojo = tris_rojos(np.concatenate([v for v, _, _ in mallas.values()]))
            estado, mallas = sin_cuerpo, {}
        estado._mallas_previa = mallas
        estado._cajas_previa = cajas
        for cid, (v, _, _) in mallas.items():
            estado.cuerpos[cid].forma.vertices = v
        if self.manipuladores is not None:
            self.manipuladores.mostrar_previa(rojo)
        if self.visor._estado is not estado:
            if arrastrando:
                self._previa_lista(estado)
            else:
                self.visor.cuerpos_de_previa = frozenset(estado.cuerpos) - frozenset(self.ctx.estado.cuerpos)
                self.previa.emit(estado)
        else:
            self.visor.actualizar_prismas(estado, mallas)
            if arrastrando:
                self._avisar_previa(estado)
        self._previa_ok = True
        if self.mensaje.text():
            self._mostrar("")
        return True

    def _previa_pesada(self, op, tope_ms=None):
        if op.TIPO in ("celosia", "voronoi_3d", "voronoi_organico") and PREVIA_APARTE:
            return True
        if op.TIPO in TIPOS_LIVIANOS:
            return False
        if getattr(op, "CALCULO_APARTE", False):
            return PREVIA_APARTE    # P-396: un motor externo no se espera en el hilo de la ventana
        if getattr(op, "PREVIA_APROXIMADA", False) and op.TIPO != "extrusion":
            return True  # la aproximación de un plugin también puede ser pesada; la de Extruir › Unir sigue la regla FL-1
        if op.TIPO == "rosca" and op.p.get("modelada"):
            return True     # P-78: cortar la hélice tarda segundos aunque el cuerpo sea chico (M20×100: 25-50 s)
        medida = self._ms_previa
        tecleo = tope_ms is None        # el asa (B-454) prueba valores lejanos a propósito, con su propio plazo
        tope_ms = PREVIA_EN_VENTANA_MS if tope_ms is None else tope_ms
        rapida = medida is not None and medida[0] == _firma_previa(op) and medida[1] < tope_ms
        if rapida and tecleo and len(medida) > 2:     # B-438: «1e3 mm» tras «15 mm» no es igual de barata
            rapida = _magnitud_previa(self.ctx, op) <= 5 * max(medida[2], 1.0)
        # FL-1: extruir el texto «EMILIA» con Unir trababa la ventana 4 s por tecla
        aparte = PREVIA_APARTE and not rapida and not self._sobre_caras_planas(op)
        if aparte or op.TIPO not in TIPOS_PESADOS:
            return aparte
        from ..nucleo import geometria as geo
        cuerpos = [self.ctx.estado.cuerpos.get(cid) for cid in _ids_cuerpo(op.p)]   # un id que ya no existe lo informa el camino normal
        # B-306/B-341: desfasar o engrosar una cara libre (el filete de una rosca) tarda de segundos a minutos
        if op.TIPO in ("desfase_cara", "engrosar", "sup_desfase"):
            from ..nucleo.referencias import cara_libre
            if any(c is not None and any(map(cara_libre, geo.caras(c.forma))) for c in cuerpos):
                return True
        return any(c is not None and len(geo.caras(c.forma)) >= CARAS_PESADAS for c in cuerpos)

    def _sobre_caras_planas(self, op):
        """B-608: Empalme o Chaflán sobre cuerpos de pocas caras, todas planas (una caja: 15-25 ms en el kernel), van en
        la ventana aun sin medida: el proceso aparte costaba 1,5 s en la VPS y 9-17 s en Windows (arrancar y rehacer el
        documento). Si algo falla al mirarlo, sigue el camino normal (aparte)."""
        if op.TIPO not in ("empalme", "chaflan"):
            return False
        from ..nucleo import geometria as geo
        try:
            cuerpos = [self.ctx.estado.cuerpos[cid].forma for cid in _ids_cuerpo(op.p)]
            return bool(cuerpos) and all(len(caras := geo.caras(f)) < CARAS_PESADAS
                                         and all(geo.plano_de_cara(c) is not None for c in caras) for f in cuerpos)
        except Exception:  # noqa: BLE001 — vía rápida: ante cualquier duda, el proceso aparte de siempre
            return False

    def _iniciar_previa(self, op, fina=False):
        from ..nucleo.aislado import TOPE_PREVIA, CalculoPendiente, TareaAislada, costo_reinicio
        self._t_fina.stop()
        try:
            self._hijo_previa = CalculoPendiente("previa_visual", tope=TOPE_PREVIA, datos={
                "receta": self.ctx.doc.a_dict(), "operacion": op.a_dict(), "indice": self.ctx.indice,
                "deflexion": None if self.visor.config.teselado is None else self.visor.config.teselado or 0.05, "angular": self.visor.config.angular,
                # FL-1: siempre el B-Rep, como la previa de la ventana: se eligen aristas sobre ella (Empalme), se
                # resaltan caras (P-145) y Extruir mira si se mete en otro cuerpo
                "formas": True, "gruesa": not fina})
            self._op_hijo, self._hijo_fino = op, fina
            # REN-04: limpia = fue directo a un trabajador que ya contestó (sin arranque ni cola) y no viene de un corte.
            # La fina (REN-13) no estima la próxima: tarda más que la gruesa que se pide al cambiar un valor.
            self._previa_limpia = (self._hijo_previa.trabajador is not None and not self._previa_cortada
                                   and costo_reinicio() < float("inf") and not fina)
            self._t_pedido = time.time()
            self._t_hijo.start()
            if not fina:        # la previa gruesa ya está a la vista
                self._mostrar("Calculando vista previa en un proceso aparte…", tipo="calculando")
        except TareaAislada as e:
            self._mostrar(str(e), tipo="aviso")

    def _recibir_previa(self):
        from ..nucleo.aislado import FalloDelCalculo, FalloInterno
        from ..timeline.calculo_aislado import leer_previa_visual
        try:
            salida = self._hijo_previa.sondear()
        except Exception as e:  # noqa: BLE001 — se informa abajo, si no hay un valor más nuevo esperando
            salida = e
        if salida is None:
            self._cortar_previa_vieja()
            return
        if self._previa_limpia and not isinstance(salida, Exception):
            self._dura_previa = time.monotonic() - self._hijo_previa.inicio_calculo
        pendiente = self._pendiente_hijo
        vieja = pendiente is not None and pendiente.a_dict() != self._op_hijo.a_dict()
        rehacer = False
        t_recibida = time.time()
        try:
            if isinstance(salida, Exception):
                raise salida
            if not vieja:       # FL-1: con un valor más nuevo esperando, esta respuesta no se muestra: solo se ve la última
                estado, avisos = leer_previa_visual(salida, self.ctx.estado)
                gruesas = getattr(estado, "_mallas_gruesas", ())
                self._ms_previa = _firma_previa(self._op_hijo), estado._ms_previa, _magnitud_previa(self.ctx, self._op_hijo)
                self._previa_aislada = True     # pasó aislada (B-48): si la próxima va en la ventana, no se ensaya de nuevo
                if not self._hijo_fino:         # REN-04b: la espera sale de lo que tardó el cálculo aparte
                    self._poner_intervalo_previa(estado._ms_previa)
                self._previa_ok = self.ultima_op is not None and self.ultima_op.a_dict() == self._op_hijo.a_dict()
                self._mostrar(" ".join(avisos), tipo="aviso")
                if self._previa_ok:
                    self._previa_vista(self._op_hijo, estado._tris_corte)
                    if self.manipuladores is not None:
                        self.manipuladores.previa_calculada(True)
                self._previa_lista(estado)
                if not self._hijo_fino:         # la espera del usuario terminó con la gruesa
                    self._registrar_previa_lista(estado._etapas, t_recibida)
                if self._previa_ok and gruesas:
                    self._t_fina.start()
        except FalloInterno:
            rehacer = not vieja     # B-455: un bug de la vía aparte no se muestra: la misma previa se rehace en la ventana
        except Exception as e:  # noqa: BLE001 — un hijo caído o vencido: la previa se apaga y el documento queda intacto
            if not vieja:       # el error de un valor viejo tampoco se muestra
                self._previa_ok = False
                # B-306: si el cálculo ya falló con estos valores, Aceptar no lo repite en la ventana (tardaría lo mismo).
                if isinstance(e, FalloDelCalculo) and self.ultima_op is not None:
                    self._previa_aparte = self.ultima_op.a_dict() != self._op_hijo.a_dict()
                if isinstance(e, FalloDelCalculo) and self.comando.ERROR_APAGA_ACEPTAR and self.ultima_op is not None \
                        and self.ultima_op.a_dict() == self._op_hijo.a_dict():     # un valor imposible de los de ahora, no de uno viejo
                    self.boton_ok.setEnabled(False)
                self._mostrar(str(e), tipo="error")
                self.previa.emit(None)
                if self.manipuladores is not None and self.ultima_op is not None and \
                        self.ultima_op.a_dict() == self._op_hijo.a_dict():
                    self.manipuladores.previa_calculada(False)
        self._t_hijo.stop()
        self._hijo_previa = None
        self._previa_cortada = False
        pendiente, self._pendiente_hijo = self._pendiente_hijo, None
        if pendiente is not None and pendiente.a_dict() != self._op_hijo.a_dict():
            self._iniciar_previa(pendiente)
        elif rehacer:
            self._previa_aislada = True     # en la ventana y en vivo: sin volver a mandarla a un proceso aparte
            self._calcular_previa(en_ventana=True)

    def _cortar_previa_vieja(self):
        """Un valor nuevo no espera a un cálculo que se alarga. Un corte por respuesta: rehacer el documento también tarda.
        FL-1: se corta cuando lo que ya esperó iguala lo que cuesta un trabajador nuevo; así nunca se espera más del doble
        de lo justo. Cortar uno que todavía arranca no adelanta nada (el texto «EMILIA»: 2,4 s cortado, 5,6 s el nuevo).
        REN-04: con lo que tardó la última previa limpia del panel se corta solo si lo que le falta supera ese costo; si ya
        tardó más de lo estimado (o no hay estimación), la regla de FL-1."""
        from ..nucleo import aislado
        pendiente = self._pendiente_hijo
        # REN-13: la fina se corta con la misma regla (Bobina: 0,8 s solo de malla, 1,4 s sin el kernel guardado)
        if pendiente is None or self._previa_cortada:
            return
        costo, lleva = aislado.costo_reinicio(), time.monotonic() - self._hijo_previa.inicio
        dura = self._dura_previa
        if dura is not None and lleva < dura:
            esperar = dura - lleva <= costo     # termina antes de lo que tarda en estar listo uno nuevo
        else:
            esperar = lleva < costo
        if esperar:
            return
        self._hijo_previa.cancelar(ya=True)
        self._hijo_previa = self._dura_previa = None      # sin estimación hasta la próxima previa limpia
        self._previa_cortada = True
        self._cancelar_previa_hijo()
        self._iniciar_previa(pendiente)

    def _pedir_fina(self):
        """REN-13: quieta la previa gruesa, la misma operación con la malla fina (el trabajador reusa su kernel)."""
        op = self._op_hijo
        arrastrando = self.manipuladores is not None and self.manipuladores.arrastrando
        if (self._hijo_previa is None and not self.cerrando and not arrastrando and self._previa_ok and op is not None
                and self.ultima_op is not None and self.ultima_op.a_dict() == op.a_dict()):
            self._iniciar_previa(op, fina=True)

    def _cancelar_previa_hijo(self):
        self._t_fina.stop()
        self._t_hijo.stop()
        if self._hijo_previa is not None:
            self._hijo_previa.cancelar()
            self._hijo_previa = None
        self._pendiente_hijo = None

    def _previa_vista(self, op, tris_corte=None):
        """Dibujo extra del comando para la vista previa (el agujero en rojo…)."""
        if self.manipuladores is None:
            return
        prims = None
        if op is not None:
            try:
                if tris_corte is not None and len(tris_corte):
                    from .manipuladores import tris_rojos
                    prims = tris_rojos(tris_corte)
                else:
                    prims = self.comando.previa_vista(self.ctx, self.valores, op)
            except Exception:  # noqa: BLE001 — sin el dibujo extra la vista previa sigue sirviendo
                prims = None
        self.manipuladores.mostrar_previa(prims)

    def _marcar_campo_de(self, error):
        """B-1114: si el error del paso nombra su campo (`ErrorOperacion(..., campo="largo")`), ese campo se pinta como
        uno inválido; se despinta en la próxima previa."""
        clave = getattr(error, "campo", "") or getattr(error.__cause__, "campo", "")
        fila = self.filas_sel.get(clave)
        w = fila.boton if fila is not None else dict.get(self.widgets, clave)
        if w is not None:
            self._seleccion_invalida = w
            w.setStyleSheet(f"background: {temas.color('campo_error')};")

    def _mostrar(self, texto, aviso=False, tipo=None):
        """Estado del panel. `tipo`: instruccion (falta elegir algo), invalido (valor mal escrito), aviso, calculando o error;
        sin `tipo`, `aviso=True` es un aviso y lo demás un error. El símbolo acompaña al color."""
        tipo = tipo or ("aviso" if aviso else "error")
        if getattr(self.comando, "falta", None) and tipo in ("instruccion", "invalido", "aviso"):    # la previa se ve igual; Aceptar, no
            texto, tipo = self.comando.falta
            self.boton_ok.setEnabled(False)
        if tipo == "error":
            texto = self.comando.texto_error(texto, self.valores)
        if (tipo == "instruccion" and texto.startswith(("Elegí: ", "Elegí al menos")) and isinstance(activo := self.activa, Seleccion) and activo.minimo
                and self._visible(activo) and _cuantos(self.valores.get(activo.clave)) < activo.minimo
                # si es el primero que falta, el mensaje ya habla de él y dice más («Elegí: una cara»)
                and activo is not next((c for c in self.campos if isinstance(c, Seleccion) and not c.oculta and self._visible(c)
                                        and _cuantos(self.valores.get(c.clave)) < c.minimo), None)):
            texto = f"Elegí: {activo.etiqueta}"      # B-2113: si al campo activo le falta, se nombra ese y no el primero
        if tipo in ("error", "aviso"):
            texto = texto.lstrip("⚠ ")      # B-611/B-1155: el kernel ya trae su ⚠ y el panel suma su ✖: un solo ícono
        if registro_uso.activo is not None and texto and texto != self._uso_error:
            if tipo in ("error", "invalido"):
                registrar_error(origen="comando", comando=self.comando.CLAVE, mensaje=texto,
                                categoria="EntradaInvalida" if tipo == "invalido" else "ErrorComando")
                registro_uso.activo.emitir("comando_resultado", {"comando": self.comando.CLAVE, "exito": False})
            else:                           # aviso, calculando e instrucción no son fallas (B-332)
                registrar_aviso(origen="comando", comando=self.comando.CLAVE, mensaje=texto)
        self._uso_error = texto
        en_uno = self.comando.ERROR_EN_UN_RENGLON and tipo != "instruccion"    # lo que hay que hacer se lee entero
        corto = un_renglon(texto) if en_uno else texto
        if corto != texto or en_uno:      # y que entre en el ancho del panel: un renglón de verdad
            ancho = self.mensaje.maximumWidth() - 4
            corto = self.mensaje.fontMetrics().elidedText(corto, Qt.ElideRight, ancho) if ancho > 0 else corto
        poner_mensaje(self.icono_mensaje, self.mensaje, corto, tipo)
        self.mensaje.setToolTip(texto if corto != texto else "")
        self._reubicar()                       # el mensaje puede agrandar el panel: que siga entrando en el visor

    def avisar_con_detalle(self, texto, detalle, accion=None, tipo="aviso"):
        """Un aviso con un segundo renglón (P-732 a P-734); con `accion` ese renglón es un remedio de un clic."""
        self._mostrar(texto, tipo=tipo)
        if self.mensaje.text() != texto:        # mandó otro mensaje más urgente (`comando.falta`)
            return
        segundo = html.escape(detalle)
        if accion is not None:
            segundo = f'<a href="#" style="color:{temas.color("acento")}">{segundo}</a>'
        self._accion_aviso = accion
        self.mensaje.setText(f"{html.escape(texto)}<br>{segundo}")
        self._reubicar()

    def _remedio_del_aviso(self, _enlace):
        if self._accion_aviso is not None:
            self._accion_aviso()

    # ------------------------------------------------------------ cierre
    def aceptar(self):
        if self.cerrando:       # B-1031: ver `cancelar`
            return
        if self.manipuladores is not None:     # B-475: en macOS el botón no toma el foco: lo tecleado en la caja va igual
            self.manipuladores.confirmar_cajas()
        if self._sobre_hit is not None:        # con el cursor aún sobre algo, lo que se acepta es lo elegido, no su previa
            self._sobre_hit = None
            self._calcular_previa()
        for _ in range(3):              # la previa puede ajustar un valor (Extruir pasa a Cortar) y pedir otra
            if not self._t_previa.isActive():
                break
            self._t_previa.stop()
            self._calcular_previa()
        if self.comando.VIVA:          # P-603: cada cambio ya se aplicó; «Cerrar» no vuelve a correr nada
            if not self.comando.confirmar(self, self.aceptar):
                return
            try:
                preajustes_ui.recordar_ultimo(self)
            except OSError:
                pass
        elif self.comando.SIN_OP and not (hecho := self._aplicar_sin_op(self.aceptar)):
            return hecho is None        # True: se calcula aparte y Aceptar se repite solo al terminar
        if self.comando.SIN_OP:
            self._registrar_uso("comando_aceptado")
            self._cerrar()
            self._avisar_plugins("tarjeta_aceptada")
            self.aceptado.emit(None)
            return
        if self.ultima_op is None:
            if not self.mensaje.text():
                self._mostrar("Faltan datos.", aviso=True)
            return
        if self.comando.PREVIA and not self._previa_ok and not self._previa_aparte:
            return                           # la operación falla: el mensaje rojo ya lo dice
        # Con la previa aparte en vuelo, caída o vencida, la operación se calcula exacta al aplicarla. La previa se suelta
        # antes (B-418): el cálculo va al trabajador, que la cierra si su pedido se perdió y reintenta el suyo.
        en_vuelo = self._hijo_previa is not None
        self._cancelar_previa_hijo()
        op = self.ultima_op
        if getattr(self.comando, "ESCALA_AL_ACEPTAR", False):   # Lienzo › Calibrar: la previa no reescala, Aceptar sí
            self.comando.aceptando = True
            try:
                op = self.comando.construir(self.valores, self.ctx)
            except (ErrorComando, ErrorExpresion) as e:
                self._mostrar(str(e), aviso=True)
                return
            finally:
                self.comando.aceptando = False
        self._aplicando = True
        try:
            confirmado = True if self.confirmar is None else self.confirmar(op)
        finally:
            self._aplicando = False
        if confirmado is None:          # FL-3b: se calcula aparte; la ventana vuelve a llamar a `aceptar` al terminar
            return
        if not confirmado:
            if en_vuelo:                 # no fue: la previa soltada se pide de nuevo, nunca un «Calculando…» quieto
                self._t_previa.start()
            return
        try:
            preajustes_ui.recordar_ultimo(self)
        except OSError:
            pass                              # no poder recordar los últimos valores no frena el comando
        self._registrar_uso("comando_aceptado")
        if registro_uso.activo is not None:
            registro_uso.activo.emitir("comando_resultado", {"comando": self.comando.CLAVE, "exito": True})
        self._cerrar()
        self.aceptado.emit(op)
        self._avisar_plugins("tarjeta_aceptada")

    def _aplicar_sin_op(self, reintento):
        """Corre `Comando.aplicar` como un solo paso de deshacer. False si falló (el motivo queda en la tarjeta); None si
        el cálculo pasó a segundo plano: en ese caso la ventana llama a `reintento` al terminar."""
        from .. import api
        from ..nucleo.aislado import Cancelado
        fallo, v = [], self.ctx.ventana

        def aplicar():
            sesion = api.Sesion(self.ctx.doc)
            try:
                # si un cambio va aparte después de otro que ya quedó, vuelve todo atrás (y con los mismos ids al repetir)
                with sesion.transaccion():
                    sesion.tolerar_errores = True      # un paso en rojo queda y se avisa como antes (`_informar`)
                    self.comando.aplicar(self.valores, self.ctx)
            except (ErrorComando, ErrorExpresion, ErrorDocumento) as e:
                if isinstance(e.__cause__, Cancelado):
                    raise                   # Esc en plena espera: lo atiende `_intentar` de la ventana
                fallo.append(e)
        # B-893: con la ventana, su cálculo aparte va en otro hilo (FL-3b) y se repite al terminar
        self._aplicando = not self.comando.VIVA      # la viva sigue abierta: su propio cambio también se ve
        try:
            hecho = v._cambio_aparte(aplicar, reintento) if v is not None else aplicar() or True
        finally:
            self._aplicando = False
        if fallo:
            if v is not None:
                v.releer_espacios()          # P-400: la transacción volvió atrás lo que la ventana ya había leído
            self._mostrar(str(fallo[0]), aviso=True)
            self._marcar_campo_de(fallo[0])
            return False
        return True if hecho else None

    def al_cambiar_documento(self):
        """B-2157: el documento cambió desde afuera con la tarjeta abierta (timeline, parámetros, rehacer): lo elegido, su
        resalte, su medida y la previa pasan al modelo nuevo. True si la tarjeta cambió de modelo."""
        if self.cerrando or self._aplicando:
            return False
        doc, op = self.ctx.doc, self.ctx.op
        if op is not None and all(o.id != op.id for o in doc.operaciones):      # se borró el paso que se editaba
            QTimer.singleShot(0, self, self.cancelar)
            return False
        indice = doc.marcador if op is None else doc.indice(op.id)
        estado, antes = doc.estado_en(indice), self.ctx.estado
        if estado is antes:
            return False
        self.ctx.indice, self.ctx.estado = indice, estado
        cambio = False
        for c in self.campos:
            if isinstance(c, Seleccion) and self.valores.get(c.clave):
                hits = hits_al_dia(self.valores[c.clave], antes, estado)
                cambio |= hits is not self.valores[c.clave]
                self.valores[c.clave] = hits
        if cambio:
            self._refrescar_seleccion()
        if self.comando.VIVA:           # tarjeta viva: sin previa que rehacer, y su mensaje queda
            return False
        self._programar()
        return True

    def cancelar(self):
        if self.cerrando:       # B-1031: otro aviso cerraría el panel que la ventana abrió después de este
            return
        self._registrar_uso("comando_cancelado")
        self._cerrar()
        self.cancelado.emit()
        self._avisar_plugins("tarjeta_cancelada")

    def _abrir_info(self):
        """El panel de información del comando: cerrarlo no cancela el comando; se va con él."""
        from .panel_info import PanelInfo
        if getattr(self.comando, "info", None) is None:
            self.comando.info = PanelInfo(self.parent() or self.visor, **self.comando.INFO)
        self.comando.info.show()
        self.comando.info.ubicar_informacion()

    def _cerrar(self):
        self.cerrando = True
        self._ofrecer_planos(False)
        self._t_previa.stop()
        self._cancelar_previa_hijo()
        self._prisma_previa = None
        try:
            self.visor.entidad_elegida.disconnect(self._elegida)
            if self.comando.PREVIA_SOBRE:
                self.visor.entidad_sobre.disconnect(self._sobre)
            self.visor.clic_vacio.disconnect(self._clic_de_otro_rol)
        except (RuntimeError, TypeError):
            pass
        self.visor.removeEventFilter(self)
        self.visor.set_filtro(None)
        self.visor.set_capa("seleccion", None)
        if self.manipuladores is not None:
            self.manipuladores.cerrar()
        info = getattr(self.ctx.ventana, "info_seleccion", None)
        if info is not None:
            info("")
        if self.comando.INFO and getattr(self.comando, "info", None) is not None:
            self.comando.info.deleteLater()
            self.comando.info = None
        self.comando.al_cerrar(self.ctx)
        self.previa.emit(None)
        self.hide()

    def _enter_es_del_control(self):
        """Enter lo atiende el control con foco (lista abierta de un desplegable, tabla, texto de varias líneas, botón)
        en vez de aceptar el comando por accidente. Devuelve True si ya lo resolvió."""
        w = QApplication.focusWidget()
        if isinstance(w, QComboBox) and w.view().isVisible() or isinstance(w, (QAbstractItemView, QPlainTextEdit)):
            return True
        if w is not None and w in (self.boton_cancelar, self.boton_preajustes):
            w.click()                       # Enter sobre «Cancelar» cancela y sobre «⋯» abre el menú (no aceptan); sobre cualquier otro botón sigue aceptando
            return True
        return False

    def _enter(self):
        """Enter acepta; en una tarjeta viva solo confirma lo tecleado y nunca la cierra (P-603)."""
        if self.comando.VIVA:
            self.comando.confirmar(self)
        else:
            self.aceptar()

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Return, Qt.Key_Enter):
            if not self._enter_es_del_control():
                self._enter()
        elif e.key() == Qt.Key_Escape:
            self.cancelar()
        else:
            super().keyPressEvent(e)
