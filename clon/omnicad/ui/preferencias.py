# -*- coding: utf-8 -*-
"""
Preferencias del usuario (persistentes con QSettings) y su diálogo, con la misma organización
que el de Fusion 360: árbol de categorías a la izquierda, una línea de descripción arriba,
filas "etiqueta: control" y los botones Restablecer / Aplicar / Aceptar / Cancelar.

Solo se ofrecen opciones que OmniCAD cumple de verdad. Las categorías de Fusion que
dependen de la nube o de licencias (Tokens, Red, Recopilación de datos…) no se copian.
"""
import functools
import json
import sys
import threading
import unicodedata
from pathlib import Path

from PySide6.QtCore import QEvent, QIODevice, QSaveFile, QSettings, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QFont, QFontDatabase
from PySide6.QtWidgets import (QBoxLayout, QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QFormLayout, QFrame,
                               QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QProgressBar, QPushButton, QScrollArea, QSlider, QSpinBox,
                               QInputDialog, QMenu, QMessageBox, QStackedWidget, QToolButton, QToolTip, QTreeWidget, QTreeWidgetItem, QVBoxLayout,
                               QSizePolicy, QWidget)
from shiboken6 import isValid

from .formulario import NumeroDecimal, Seccion, recordar_en_experto     # B-202: acepta «0.25» y «0,25»
from .. import NOMBRE_APP
from .. import registro_uso
from ..asistente import config as config_asistente
from ..asistente import modelos
from ..asistente.mensajes import AVISO_SOLO_OPENCODE, detalle, para_mostrar
from ..asistente.proveedores.agente_local import (AGENTES, SIN_MEMORIA, AgenteLocal,
                                                   codex_de_la_store, ejecutable, opencode_ayuda)
from ..api import espacio_trabajo as espacio
from ..api.errores import ErrorAPI
from ..asistente.proveedores.base import ErrorProveedor
from ..nucleo.render_cpu import ENTORNOS
from ..timeline.documento import TOPE_INSTRUCCIONES
from . import colores_boceto, estilo_asas, temas
from . import pagina_apariencia as visual
from .pagina_atajos import PaginaAtajos
from .pagina_cinta import CatalogoCinta, PaginaCinta
from .selector_temas import SelectorTemas

NOMBRE_ANTERIOR = "FusionClone"      # nombre del programa hasta el 2026-10-09: sus preferencias se migran una vez

DEFECTOS = {
    "general/tema": temas.DEFECTO,            # ui/temas.py: oscuro_moderno, claro_moderno, … o usuario:<archivo>
    # Apariencia (Preferencias › Apariencia): tipografía y colores de texto por encima del tema elegido
    "interfaz/modo": "simple",                # UX-16: simple (menos botones en la cinta) o experto
    "interfaz/fuente": "Segoe UI",            # vacío no vale: siempre hay una fuente para la interfaz
    "interfaz/tamano_pct": 100,               # 80 a 150, de a 5: 100 es el 9pt de siempre
    "interfaz/perfil": "personalizado",       # normal, lectura_comoda o personalizado (ver PERFILES)
    **dict.fromkeys(temas.COLORES_VENTANAS, ""),
    **temas.LETRAS_EXTRA,
    **temas.COLORES_VISOR,
    "boceto/fuente_cotas": "",                # vacío = la fuente de la interfaz
    "boceto/tamano_cotas_pct": 0,             # 0 sigue a la app; se conservan los porcentajes guardados (70 a 200)
    "boceto/grosor_lineas_pct": 100,          # 50 a 300: grosor de las líneas del boceto (100 = siempre)
    "boceto/grosor_cotas_pct": 100,           # 50 a 300: grosor de la línea de medida (100 = siempre)
    # Ayudas de dibujo del boceto (ui/editor_boceto.py › AJUSTES_INFERENCIA); lo mismo en api/herramientas_preferencias.py
    "boceto/barra_abierta": True, "boceto/barra_tamano": "mediana",
    "boceto/inferencias": True, "boceto/restricciones_auto": True, "boceto/sensibilidad_px": 8,
    "boceto/guias_inferencia": True, "boceto/indicadores_inferencia": True, "boceto/etiquetas_inferencia": True,
    "boceto/inf_medio": True, "boceto/inf_interseccion": True, "boceto/inf_tangente": True,
    "boceto/inf_perpendicular": True, "boceto/inf_curva": True, "boceto/inf_alineacion": True,
    "boceto/inf_horizontal_vertical": True, "boceto/inf_paralela": True, "boceto/inf_igual": True,
    "mover_facil/frenar": True,              # «Frenar al tocar» de Mover fácil: queda como se dejó
    "medir/secundarias": "ninguno",          # Unidades secundarias de Medir: quedan para la próxima medición
    "general/raton": "fusion",               # como Fusion: medio desplaza, Mayús+medio orbita
    "general/invertir_zoom": False,
    "general/camara": "perspectiva",
    "general/tipo_orbita": "libre",
    "general/auto_mirar_boceto": True,
    "modelo/parametros_pasos": True,         # H-68: cada medida de una operación nueva crea su parámetro (d1, d2…)
    "general/animar_vistas": True,           # transición de 150 ms al cambiar de vista (ViewCube, Ajustar, boceto)
    "general/tamano_viewcube": "automatico",
    "inicio/vista": "cuadricula",               # pantalla de Inicio: cuadrícula o lista
    "inicio/orden": "apertura",                 # apertura (orden de recientes), modificacion, nombre, tipo, tamano
    "inicio/orden_desc": True,                  # descendente para fechas/tamaño; ascendente para nombre/tipo
    "general/espacio_repite": False,         # Fusion «Spacebar Repeats Last Command»: la barra espaciadora repite
    "general/info_herramientas": True,
    "general/autoguardado_min": 1,
    "general/puente_agentes": False,         # MCP en vivo: apagado por defecto (ui/puente.py)
    "general/puente_codigo": False,          # execute_code en vivo (corre Python en la interfaz)
    "general/registro_uso": False,           # telemetría exclusivamente local y optativa
    "general/avisar_versiones": True,        # P-731: una consulta por día a las Releases de GitHub
    # Registro de uso (Preferencias › Registro de uso): los rangos y valores de fábrica viven en
    # omnicad/registro_uso/__init__.py (FABRICA y RANGOS), que es la misma fuente que ve la API.
    "registro/detallado": False,
    "registro/captura_error": False,
    "registro/retencion_dias": 7,
    "impresion/holgura_mm": 0.2,          # P-156: holgura de impresión 3D por lado (la placa de calibración la fija)
    "impresion/pared_min_mm": 0.8,        # P-262b: pared más fina que se puede imprimir (Voronoi orgánico)
    "registro/tope_total_mb": 150,
    "registro/tope_capturas_mb": 50,
    "registro/disco_libre_min_gb": 2.0,
    "registro/memoria_cada_s": 30,
    "navegador/no_desplegar_al_seleccionar": False,   # al elegir en el visor, no abrir ni desplazar el navegador
    # Asistente IA (ui/asistente.py), definidas en asistente/config.py › DEFECTOS. La clave de API NO se guarda acá.
    **{f"asistente/{k}": v for k, v in config_asistente.DEFECTOS.items()},
    "atajos/diseno": "extruir,empalme_3d",   # caja de herramientas (S): los que Fusion trae fijados
    "atajos/boceto": "",
    "atajos/barra": "",                      # comandos fijados en la barra de arriba (menú «Más» ⋮)
    "atajos/teclas": "{}",                   # combinaciones cambiadas por el usuario (JSON clave → combinación)
    "cinta/personal": "{}",                  # botones de cada sección de la cinta (JSON «PESTAÑA/GRUPO» → claves; P-164)
    "cinta/catalogo": "{}",                  # herramientas ocultas y dónde se sugieren (JSON clave → datos; P-394)
    "cinta/iconos": "",                      # paquete de íconos de un plugin para los botones de fábrica ("" = los de fábrica; P-397)
    "material/aspecto": "acero",
    "graficos/preset": "personalizar",
    "graficos/detalle": "automatico",        # teselado: automatico (según el tamaño de cada pieza), bajo, medio, alto
    "graficos/dinamico": True,               # Fusion «Dynamic»: menos efectos al navegar si baja de fps_minimo
    "graficos/fps_minimo": 30,               # Fusion «Minimum framerate during navigation (FPS)»
    "graficos/limite_fps": 0,                # 0 = sin límite; 30 o 15 ahorran batería
    "graficos/luces": "una",                 # iluminación del visor: una (la de siempre) o tres (tres puntos)
    "graficos/tamano_planos": "normal",
    "graficos/indicador_giro": True,         # cruz en el centro de giro mientras se orbita (como Fusion)
    "graficos/sin_placa": False,             # B-488: Windows, lo lee ui/sin_placa.py al arrancar
    **estilo_asas.DEFECTOS,                  # P-149: color, tamaño y opacidad de asas y superposiciones del visor
    **colores_boceto.DEFECTOS,               # colores del boceto y el lienzo (ui/colores_boceto.py)
    "unidades/precision": 3,
    "unidades/precision_angular": 1,
    "unidades/ocultar_ceros": True,
    # efectos de lienzo: se editan en Preferencias › Gráficos y en la barra de navegación (misma clave)
    "vista/efecto_cupula": True,
    "vista/efecto_suelo": False,
    "vista/efecto_sombra_suelo": False,
    "vista/efecto_reflejo": False,
    "vista/efecto_aa": True,
    # estado de la interfaz (barra de navegación y paneles; no aparece en el diálogo)
    "vista/estilo_visual": "sombreado_aristas",
    "vista/entorno": "tema",
    "vista/rejilla": True,
    "vista/rejilla_bloqueada": False,
    "vista/forzar_rejilla": False,
    "vista/rejilla_fija": "",
    "vista/incremental": False,             # P-202: Desplazamiento incremental de las asas
    "vista/incremento_lineal": 5.0,         # mm (Fusion: 5,00 mm, P-207)
    "vista/incremento_angular": 5.0,        # grados (Fusion: 5,0°)
    "vista/desfase_suelo": False,
    "vista/barra_explorar_abierta": True,          # P-659: Ver adentro, Separar y Solo esto, desplegada o en su solapa
    "vista/barra_abierta": True,              # P-648: la barra de vista, desplegada o replegada en su solapa
    "vista/vis_planos_origen": True,
    "vista/vis_ejes_origen": True,
    "vista/vis_punto_origen": True,
    "vista/vis_planos_usuario": True,
    "vista/vis_bocetos": True,
    "vista/vis_nombres_planos_construccion": True,
    "vista/vis_nombres_planos_origen": True,
    "vista/panel_datos": False,             # Fusion arranca con el panel de datos cerrado
    "vista/posicion_panel_comando": "",     # «derecha,arriba» en px: dónde dejó la persona los paneles de comando; vacío = el de siempre
    "timeline/color_componente": False,     # engranaje del timeline › «Muestra de color por componente»
}
EFECTOS = ("cupula", "suelo", "sombra_suelo", "reflejo", "aa")
# Valores predefinidos de gráficos. Fusion trae Rendimiento, Calidad y Personalizar; «Equilibrado» lo pidió el usuario
# (2026-10-09). Cada uno fija todo junto: efectos, detalle de las piezas y «Dinámico». El límite de cuadros no: es
# para ahorrar batería y lo elige cada uno. Tocar cualquiera de estas claves pasa a «Personalizar».
_EFECTOS_BASE = {"vista/efecto_suelo": False, "vista/efecto_sombra_suelo": False,
                 "vista/efecto_reflejo": False}
PRESETS = {
    "rendimiento": {**_EFECTOS_BASE, "vista/efecto_aa": False, "graficos/detalle": "bajo", "graficos/dinamico": True},
    "equilibrado": {**_EFECTOS_BASE, "vista/efecto_aa": True, "graficos/detalle": "automatico",
                    "graficos/dinamico": True},
    "calidad": {**_EFECTOS_BASE, "vista/efecto_suelo": True, "vista/efecto_sombra_suelo": True, "vista/efecto_aa": True,
                "graficos/detalle": "alto", "graficos/dinamico": False},
}
PERFILES = temas.PERFILES
# Teselado por nivel de detalle: (deflexión en mm, ángulo en radianes). Deflexión None = automática según el tamaño
# de cada pieza (ui/visor3d.deflexion_automatica). El ángulo manda en las piezas redondas: con 0.3 rad, «bajo» y
# «automático» daban los mismos 17244 triángulos en el modelo del bench (2026-10-09).
DETALLES = {"automatico": (None, 0.3), "bajo": (0.2, 0.6), "medio": (0.05, 0.3), "alto": (0.01, 0.2)}
MAX_RECIENTES = 15


def migrar_ajustes(nuevos, viejos):
    """Copia las preferencias guardadas con el nombre anterior, solo si las nuevas todavía están vacías."""
    if nuevos.allKeys() or not viejos.allKeys():
        return False
    for clave in viejos.allKeys():
        valor = viejos.value(clave)
        if clave == "general/raton" and valor == "fusionclone":
            valor = "omnicad"
        nuevos.setValue(clave, valor)
    nuevos.sync()
    return True


class Preferencias:
    """Acceso tipado a QSettings. `ajustes` permite usar un .ini temporal en las pruebas."""

    def __init__(self, ajustes=None):
        if ajustes is None:
            ajustes = QSettings(NOMBRE_APP, NOMBRE_APP)
            migrar_ajustes(ajustes, QSettings(NOMBRE_ANTERIOR, NOMBRE_ANTERIOR))
        self.q = ajustes
        temas.configurar_lienzo(self)

    def __getitem__(self, clave):
        defecto = DEFECTOS[clave]
        if clave == "asistente/proveedor" and not self.q.contains(clave):
            defecto = config_asistente.proveedor_por_defecto()      # P-261: el primer CLI instalado
        valor = self.q.value(clave, defecto)
        if isinstance(defecto, bool):
            return valor if isinstance(valor, bool) else str(valor).lower() in ("true", "1")
        if isinstance(defecto, (int, float)):
            try:
                return type(defecto)(valor)
            except (TypeError, ValueError):
                return defecto
        return str(valor)

    def __setitem__(self, clave, valor):
        if clave not in DEFECTOS:
            raise KeyError(clave)
        self.q.setValue(clave, valor)
        if clave in temas.COLORES_VISOR:
            temas.configurar_lienzo(self)

    def restablecer(self):
        for clave in DEFECTOS:
            if not clave.startswith("vista/") or clave.startswith("vista/efecto_"):
                self.q.remove(clave)
        self.q.remove("apariencia/predeterminada")
        temas.configurar_lienzo(self)

    def apariencia_inicial(self):
        """Se llama una vez al abrir la ventana, nunca al consultar preferencias desde otra herramienta."""
        texto = self.q.value("apariencia/predeterminada", "", type=str)
        if texto:
            try:
                cambios = espacio.leer_apariencia(json.loads(texto))
            except (ErrorAPI, ValueError, RecursionError):
                return
            for k, v in cambios.items():
                if self[k] != v:
                    self[k] = v

    # ------------------------------------------------------------ proyectos recientes (panel de datos)
    def recientes(self):
        valor = self.q.value("recientes", [])
        if isinstance(valor, str):
            valor = [valor] if valor else []
        return [str(v) for v in valor or []]

    def agregar_reciente(self, ruta):
        lista = [r for r in self.recientes() if r.lower() != str(ruta).lower()]
        self.q.setValue("recientes", [str(ruta)] + lista[:MAX_RECIENTES - 1])

    def quitar_reciente(self, ruta):
        self.q.setValue("recientes", [r for r in self.recientes() if r.lower() != str(ruta).lower()])
        self.alternar_favorito(ruta, False)      # fuera de recientes, fuera de favoritos

    # Favoritos de proyectos (pantalla de Inicio): misma lista normalizada que los recientes.
    @staticmethod
    def _clave_ruta(ruta):
        return Path(ruta).as_posix().lower()

    def favoritos(self):
        valor = self.q.value("recientes/favoritos", [])
        if isinstance(valor, str):
            valor = [valor] if valor else []
        return [str(v) for v in valor or []]

    def es_favorito(self, ruta):
        clave = self._clave_ruta(ruta)
        return any(self._clave_ruta(r) == clave for r in self.favoritos())

    def alternar_favorito(self, ruta, nuevo=None):
        """Marca o desmarca un favorito sin tocar el archivo; devuelve el estado nuevo."""
        clave = self._clave_ruta(ruta)
        lista = self.favoritos()
        esta = any(self._clave_ruta(r) == clave for r in lista)
        if nuevo is None:
            nuevo = not esta
        lista = [r for r in lista if self._clave_ruta(r) != clave]
        if nuevo:
            lista = [str(ruta)] + lista
        self.q.setValue("recientes/favoritos", lista)
        return nuevo


# ------------------------------------------------------------------ diálogo
class _EtiquetaFila(QLabel):
    """Etiqueta de una fila del formulario: pide el ancho de su texto (hasta un tope) y solo parte la línea si no
    entra. Así la fila nunca queda más baja que su texto, con la letra del tamaño que sea (un QLabel con ajuste de
    línea normal da un ancho mínimo chico y una altura de una sola línea, y el texto sale cortado)."""
    TOPE = 300

    def __init__(self, texto):
        super().__init__(texto)
        self.setWordWrap(True)
        self.setAlignment(Qt.AlignRight | Qt.AlignVCenter)

    def minimumSizeHint(self):
        ancho = min(self.fontMetrics().horizontalAdvance(self.text()) + 6, self.TOPE)
        return QSize(ancho, self.heightForWidth(ancho))

    sizeHint = minimumSizeHint


class CampoInstrucciones(QPlainTextEdit):
    """Texto multilínea con tope de caracteres y contador debajo (`self.contador`): lo que pasa del tope (un pegado
    enorme) se corta y el contador lo dice. Instrucciones del Asistente: las propias y las de cada proyecto."""

    def __init__(self, texto="", ayuda=""):
        super().__init__(placeholderText=ayuda, tabChangesFocus=True)
        self.tope = TOPE_INSTRUCCIONES
        self.contador = QLabel(objectName="contador_instrucciones")
        temas.poner_rol(self.contador, "tenue")
        self.setMinimumHeight(80)
        self.textChanged.connect(self._contar)
        self.setPlainText(texto)

    def _contar(self):
        texto, cortado = self.toPlainText(), False
        if len(texto) > self.tope:
            cursor = self.textCursor()
            posicion = min(cursor.position(), self.tope)
            self.setPlainText(texto[:self.tope])       # vuelve a llamar a _contar, ya dentro del tope
            cursor.setPosition(posicion)
            self.setTextCursor(cursor)
            cortado = True
        self.contador.setText(f"{len(self.toPlainText())} / {self.tope} caracteres"
                              + (" · se cortó lo que sobraba" if cortado else ""))

    def texto(self):
        return self.toPlainText().strip()


class CampoNumero(QLineEdit):
    """Número con unidad para las opciones del registro: acepta «15», «2,5», «150 MB». Fuera de rango el campo
    se pone en rojo y el tooltip dice el rango; el diálogo nunca guarda un valor inválido."""

    def __init__(self, opcion, actual, unidad=""):
        super().__init__(str(actual))
        self.opcion, self.unidad = opcion, unidad
        self.setObjectName("numero_" + opcion)
        self.setFixedWidth(110)
        self.setPlaceholderText(f"{registro_uso.RANGOS[opcion][0]} a {registro_uso.RANGOS[opcion][1]} {unidad}".strip())
        self.textChanged.connect(self._validar)
        self._validar()

    def valor(self):
        return registro_uso.parse_numero(self.text())

    def valido(self):
        v = self.valor()
        minimo, maximo = registro_uso.RANGOS[self.opcion]
        if v is None or not minimo <= v <= maximo:
            return False
        if isinstance(registro_uso.FABRICA[self.opcion], int) and v != int(v):
            return False
        if self.opcion != "tope_capturas_mb":
            return True
        total = self.parentWidget().findChild(CampoNumero, "numero_tope_total_mb") if self.parentWidget() else None
        return not (total and total.valor() is not None and v > total.valor())   # las capturas no pasan del total

    def _validar(self):
        minimo, maximo = registro_uso.RANGOS[self.opcion]
        unidad = f" {self.unidad}" if self.unidad else ""
        v = self.valor()
        en_rango = v is not None and minimo <= v <= maximo
        if self.valido():
            self.setStyleSheet("")
            self.setToolTip(f"Entre {minimo} y {maximo}{unidad}.")
            if self.opcion == "tope_capturas_mb":
                self.setToolTip(self.toolTip() + " Nunca mayor que el tope total.")
        else:
            self.setStyleSheet(f"background: {temas.color('campo_error')};")
            motivo = ("no puede pasar del tope total." if en_rango and self.opcion == "tope_capturas_mb" else
                      f"tiene que estar entre {minimo} y {maximo}{unidad}.")
            self.setToolTip(f" Fuera de rango: {motivo}")


def _combo(opciones, actual):
    c = QComboBox()
    for clave, texto in opciones:
        c.addItem(texto, clave)
    i = c.findData(actual)
    c.setCurrentIndex(max(i, 0))
    c.setMinimumWidth(220)
    # el ancho no lo fija el ítem más largo: con letra grande el diálogo tiene que entrar en una ventana chica
    c.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    c.setMinimumContentsLength(18)
    return c


# Fuentes de lectura fácil: si están instaladas, van primero en su grupo (no se instala ni se copia ninguna).
FACILES = ("atkinsonhyperlegible", "opendyslexic")


def _es_lectura_facil(familia):
    clave = familia.lower().replace(" ", "").replace("-", "")
    return any(nombre in clave for nombre in FACILES)


_ULTIMAS_RUTAS_CLI = None   # REN-08: lo que halló la última búsqueda de CLI (la apertura siguiente lo muestra al instante)


@functools.cache
def _se_lee_en_latin(familia):
    """REN-08: `writingSystems` cuesta ~1,5 ms por familia (370 familias: 0,6 s por apertura); la respuesta no cambia."""
    sistemas = QFontDatabase.writingSystems(familia)
    return not sistemas or QFontDatabase.WritingSystem.Latin in sistemas


def _agregar_familia(c, familia):
    """Agrega la familia a la lista con su nombre escrito en su propia tipografía, para ver la forma de la letra.
    Las que no tienen letras latinas (símbolos) quedan con la fuente de la interfaz: con la suya no se leería el nombre."""
    c.addItem(familia, familia)
    if _se_lee_en_latin(familia):
        c.setItemData(c.count() - 1, QFont(familia), Qt.ItemDataRole.FontRole)


def _combo_fuentes(actual, vacio=None, familias=None):
    """Fuentes instaladas. Una guardada que ya no está se muestra igual (y queda elegida).
    Con `vacio`, el primer ítem es esa etiqueta con valor '' (p. ej. «La de la interfaz»).
    Las de lectura fácil (Atkinson Hyperlegible, OpenDyslexic) van primero, en su grupo."""
    familias = list(QFontDatabase.families()) if familias is None else list(familias)
    faciles = [f for f in familias if _es_lectura_facil(f)]
    resto = [f for f in familias if not _es_lectura_facil(f)]
    c = QComboBox()
    if vacio is not None:
        c.addItem(vacio, "")
    if actual and actual not in familias:
        c.addItem(f"{actual} (no instalada)", actual)
    if faciles:
        c.addItem("Lectura fácil", None)
        c.model().item(c.count() - 1).setEnabled(False)
        for familia in faciles:
            _agregar_familia(c, familia)
        c.insertSeparator(c.count())
    for familia in resto:
        _agregar_familia(c, familia)
    c.setCurrentIndex(max(c.findData(actual), 0))
    c.setMinimumWidth(220)
    c.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    c.setMinimumContentsLength(18)
    # una lista tan alta como la pantalla no sirve: lista con barra de desplazamiento y 14 filas a la vez
    c.setMaxVisibleItems(14)
    c.setProperty("lista_corta", True)      # FL-8c: la regla vive en temas.py; un setStyleSheet por combo costaba ~900 ms con 185 familias
    return c



# Los selectores de color viven en campo_color.py (separado para que este archivo no siga creciendo);
# se re-exportan acá porque el diálogo y pagina_asas.py los leen como `preferencias.*`.
from .campo_color import PALETA_ASAS, CampoColor, CampoColorLienzo  # noqa: F401

# (página, padre, título en el árbol, descripción, [(clave, etiqueta, tipo, opciones)])
_MOTIVO_UNICA = {"Idioma del usuario": "OmniCAD está solo en español por ahora.",
                 "Orientación de modelado por defecto": "Por ahora solo Z hacia arriba (Y hacia arriba: pendiente)."}
PAGINAS = [
    ("general", None, "General", "Preferencias que controlan el comportamiento general de la interfaz de usuario", [
        (None, "Idioma del usuario", "combo", [("es", "Español | Español")]),
        (None, "Orientación de modelado por defecto", "combo", [("z", "Z hacia arriba")]),
        ("interfaz/modo", "Modo de la interfaz", "combo",
         [("simple", "Simple: cinta con lo de uso común"), ("experto", "Experto: cinta completa")]),
        ("general/autoguardado_min", "Intervalo de guarda automática (minutos)", "entero", (1, 60)),
        ("general/info_herramientas", "Mostrar información de herramientas", "check", None),
        ("general/avisar_versiones", "Avisar cuando haya una versión nueva", "check", None),
        ("navegador/no_desplegar_al_seleccionar", "Al seleccionar en el visor, no desplegar el navegador", "check", None),
        ("general/raton", "Configuración del ratón (encuadre, zoom, órbita)", "combo",
         [("omnicad", "OmniCAD (izquierdo: órbita)"), ("fusion", "Fusion (Mayús + medio: órbita)"),
          ("alias", "Alias (Mayús + Alt + izquierdo: órbita)"),
          ("inventor", "Inventor (F2/F3/F4 + izquierdo: encuadre, zoom, órbita)"),
          ("powermill", "PowerMill (medio: órbita, Mayús + medio: encuadre)"),
          ("solidworks", "SOLIDWORKS (medio: órbita, Ctrl + medio: encuadre)"),
          ("tinkercad", "Tinkercad (derecho: órbita)")]),
        ("general/camara", "Tipo de cámara por defecto", "combo",
         [("perspectiva", "Perspectiva"), ("ortografica", "Ortográfica"),
          ("persp_orto_caras", "Perspectiva con caras ortográficas")]),
        ("general/tipo_orbita", "Tipo de órbita por defecto", "combo",
         [("libre", "Órbita libre"), ("restringida", "Órbita restringida")]),
        ("general/auto_mirar_boceto", "Mirar automáticamente el boceto al crearlo o editarlo", "check", None),
        ("general/invertir_zoom", "Invertir dirección de zoom", "check", None),
        (None, "Espacio de trabajo", "acciones_espacio", None),
    ]),
    # IMPECABLE (crítica 28/40, P1): lo que se toca poco sale de General y queda bajo su misma rama, a un clic.
    ("avanzado", "general", "Avanzado", "Ajustes de vista y de agentes IA que se tocan poco; lo de cada día está en General", [
        ("general/animar_vistas", "Animar las transiciones de vista (ViewCube, Ajustar, mirar al boceto)", "check", None),
        ("general/espacio_repite", "La barra espaciadora repite el último comando", "check", None),
        ("modelo/parametros_pasos", "Crear un parámetro (d1, d2…) por cada medida de una operación nueva", "check", None),
        ("general/puente_agentes", "Permitir que agentes IA controlen OmniCAD (MCP en vivo)", "check", None),
        ("general/puente_codigo", "Permitir también execute_code en vivo (congela la app mientras corre: como mucho 100 s)",
         "check", None),
    ]),
    ("atajos", None, "Atajos de teclado", "Elegí un comando y pulsá su tecla. Si otro comando ya la usa, se marca en "
     "rojo y no se guarda", [
        ("atajos/teclas", "", "pagina_atajos", None)]),
    ("cinta", None, "Cinta", "Elegí qué botones lleva cada sección de la cinta y en qué orden: arrastrá con el mouse. "
     "«FAVORITAS» es tu sección: soltá ahí tus herramientas preferidas", [
        ("cinta/iconos", "Íconos de la cinta", "iconos", None),
        ("cinta/personal", "", "pagina_cinta", None)]),
    ("registro", None, "Registro de uso", "Todo lo que guarda el registro LOCAL de uso (nada sale de esta PC). "
     "Los cambios rigen al aceptar, sin reiniciar", [
        ("general/registro_uso", "Registro de uso", "check", None),
        ("registro/detallado", "Registro detallado (para reportar bugs)", "check", None),
        ("registro/captura_error", "Captura del visor en cada error", "check", None),
        ("registro/retencion_dias", "Días que se guarda", "numero", (1, 90, "días")),
        ("registro/tope_total_mb", "Tope total", "numero", (20, 2000, "MB")),
        ("registro/tope_capturas_mb", "Tope de capturas", "numero", (0, 500, "MB")),
        ("registro/disco_libre_min_gb", "Espacio libre mínimo en disco", "numero", (0.5, 50, "GB")),
        ("registro/memoria_cada_s", "Cadencia de la medición de memoria", "numero", (5, 300, "s")),
        (None, "Estado", "estado_registro", None),
        (None, "Carpeta del registro", "acciones_registro", None),
    ]),
    ("apariencia", None, "Apariencia", "Elegí cómo querés ver OmniCAD", []),
    ("mis_temas", "apariencia", "Mis temas", "Elegí un tema o guardá tu propia apariencia", [
        (None, "Guardar, importar o exportar apariencia", "acciones_tema", None),
        ("general/tema", "Tema de la interfaz", "tema", None),
    ]),
    ("letras", "apariencia", "Letras y tamaños", "Elegí dónde cambiar el tipo de letra y el tamaño", visual.filas("letras")),
    ("ventanas", "apariencia", "Ventanas y botones", "Colores de los menús, los paneles y los botones", visual.filas("ventanas")),
    ("vista_3d", "apariencia", "Vista 3D", "Fondo, cuadrícula, piezas y luces de la vista 3D", visual.filas("vista_3d")),
    ("colores_boceto", "apariencia", "Bocetos y medidas", "Líneas, medidas y símbolos del boceto", visual.filas("colores_boceto")),
    ("asas", "apariencia", "Selección y herramientas", "Elegí una flecha, una medida o una parte del ejemplo", [
        (None, "Asas y superposiciones", "pagina_asas", None)]),
    ("planos", "apariencia", "Planos y dibujos", "Colores que ves al preparar una hoja", visual.filas("planos")),
    ("boceto", None, "Ayudas de boceto", "Ayudas al dibujar: guías de alineación, capturas y restricciones automáticas. "
     "Ctrl mantenido las apaga un momento; Espacio alterna entre ayudas; Flecha arriba bloquea la guía activa", [
        ("boceto/barra_tamano", "Barra de Boceto: tamaño", "combo",
         [("chica", "Chica"), ("mediana", "Mediana"), ("grande", "Grande")]),
        ("boceto/barra_abierta", "Barra de Boceto a la vista", "check", None),
        ("boceto/inferencias", "Ayudas de dibujo (inferencias)", "check", None),
        ("boceto/restricciones_auto", "Dejar restricciones al confirmar (coincidente, horizontal, tangente…)",
         "check", None),
        ("boceto/sensibilidad_px", "Sensibilidad de captura (píxeles)", "entero", (3, 20)),
        ("boceto/guias_inferencia", "Mostrar guías punteadas", "check", None),
        ("boceto/indicadores_inferencia", "Mostrar indicadores (punto medio, intersección…)", "check", None),
        ("boceto/etiquetas_inferencia", "Mostrar una etiqueta que explica la ayuda activa", "check", None),
        ("boceto/inf_medio", "Capturar el punto medio", "check", None),
        ("boceto/inf_interseccion", "Capturar intersecciones", "check", None),
        ("boceto/inf_tangente", "Capturar tangencias", "check", None),
        ("boceto/inf_perpendicular", "Capturar perpendiculares", "check", None),
        ("boceto/inf_curva", "Capturar sobre las curvas", "check", None),
        ("boceto/inf_alineacion", "Alinear con puntos existentes", "check", None),
        ("boceto/inf_horizontal_vertical", "Horizontal y vertical desde el punto anterior", "check", None),
        ("boceto/inf_paralela", "Paralela, perpendicular y colineal a una línea cercana", "check", None),
        ("boceto/inf_igual", "Largo o radio igual al de otra línea o círculo cercano", "check", None),
    ]),
    ("graficos", None, "Gráficos", "Preferencias que se utilizan para controlar la visualización de gráficos", [
        ("graficos/preset", "Valor predefinido de gráficos", "combo",
         [("rendimiento", "Rendimiento"), ("equilibrado", "Equilibrado"), ("calidad", "Calidad"),
          ("personalizar", "Personalizar")]),
        ("graficos/detalle", "Nivel de detalle de las piezas", "combo",
         [("automatico", "Automático (según el tamaño de cada pieza)"), ("bajo", "Bajo (más rápido)"),
          ("medio", "Medio"), ("alto", "Alto (más fino)")]),
        ("graficos/dinamico", "Dinámico (menos efectos al girar si la vista se pone lenta)", "check", None),
        ("graficos/fps_minimo", "Velocidad mínima de cuadros al navegar (FPS)", "combo",
         [(n, str(n)) for n in (15, 20, 30, 45, 60)]),
        ("graficos/limite_fps", "Límite de cuadros por segundo", "combo",
         [(0, "Sin límite"), (60, "60"), (30, "30 (ahorro de batería)"), (15, "15 (máximo ahorro de batería)")]),
        ("graficos/tamano_planos", "Tamaño de planos", "combo",
         [("chico", "Chico"), ("normal", "Normal"), ("grande", "Grande")]),
        ("graficos/indicador_giro", "Mostrar el centro de giro al orbitar", "check", None),
        ("vista/entorno", "Luz de la vista", "combo",       # B-2533: sin los cuatro que se veían igual que Fotomatón
         [("tema", "Normal (la del tema)")] +
         [(k, ENTORNOS[k][0]) for k in ("luz_suave", "luz_calida", "luz_fria", "brillos_marcados",
                                        "estudio_neutro", "campo", "plaza", "cielo_oscuro", "fotomaton")]),
        ("vista/desfase_suelo", "Poner el suelo debajo de la pieza", "check", None),
        ("vista/barra_abierta", "Barra de vista desplegada", "check", None),
        ("vista/barra_explorar_abierta", "Barra «Explorar» desplegada (al lado del cubo)", "check", None),
        ("vista/efecto_aa", "Anti-aliasing", "check", None),
        *([("graficos/sin_placa", "Dibujar sin la placa de video (más lento; al volver a abrir)", "check", None)]
          if sys.platform == "win32" else []),
    ]),
    ("valores", None, "Visualización de unidad y valor", "Preferencias que controlan cómo se muestran las unidades y los valores", [
        ("unidades/precision", "Precisión general", "combo",
         [(n, "0" if n == 0 else "0." + "123456"[:n]) for n in range(6)]),
        ("unidades/precision_angular", "Precisión angular", "combo",
         [(n, "0" if n == 0 else "0." + "123"[:n]) for n in range(4)]),
        ("unidades/ocultar_ceros", "Ocultar ceros finales", "check", None),
    ]),
    ("firmantes", None, "Firmantes de confianza", "Quién firma los plugins en los que confiás: sus plugins se muestran "
     "«de confianza» en Archivo › Administrar plugins. Agregá solo claves que te dio su autor por otro canal", [
        (None, "Firmantes de confianza", "firmantes", None),
    ]),
    ("impresion", None, "Impresión 3D", "Agranda los agujeros y achica los tornillos para que encajen al imprimir. "
     "Probá la placa de calibración y poné el valor del agujero que mejor encaja", [
        ("impresion/holgura_mm", "Holgura de impresión (mm por lado)", "decimal", (0.0, 1.0)),
        ("impresion/pared_min_mm", "Pared mínima imprimible (mm)", "decimal", (0.0, 1.0)),
    ]),
    ("unidades", None, "Unidades por defecto", "Unidades por defecto de cada espacio de trabajo", []),
    ("diseno", "unidades", "Diseño", "Unidades por defecto del espacio de trabajo Diseño", [
        (None, "Unidad de longitud por defecto", "combo", [("mm", "Milímetro (mm)")]),
        (None, "Unidad de ángulo", "combo", [("grado", "Grado (°)")]),
    ]),
    ("asistente", None, "Asistente IA", "Con qué IA habla el Asistente. La clave de API se pega en el Asistente "
     "(va al llavero del sistema) o sale de una variable de entorno: OmniCAD nunca la muestra", [
        (None, "Ayuda", "ayuda_pagina",
         "El Asistente usa una IA instalada en esta PC (OmniCAD la busca sola) o una API con tu clave. "
         "Elegí el proveedor y tocá «Probar conexión»."),
        ("asistente/proveedor", "Proveedor", "combo", [(k, v[0]) for k, v in config_asistente.PROVEEDORES.items()]),
        ("asistente/modelo", "Modelo", "modelo", None),
        ("asistente/variante", "Esfuerzo", "esfuerzo", None),        # B-1049: justo debajo de Modelo
        (None, "En esta PC", "estado_clis", None),
        (None, "Clave de API", "estado_clave", None),
        ("asistente/tope_usd", "Tope de gasto por pedido (0 = sin tope)", "decimal", (0.0, 100.0)),
        ("asistente/permisos", "Permisos", "combo", [("cada_paso", "Preguntar en cada paso"),
                                                     ("una_vez", "Preguntar una vez por pedido"),
                                                     ("nunca", "No preguntar")]),
        (None, "Conexión", "probar", None),
        ("asistente/modo", "Modo por defecto", "combo",
         [("explicar", "Explicar"), ("mostrar", "Mostrar"), ("guiar", "Guiar"), ("hacer", "Hacer")]),
        ("asistente/base_url", "Dirección del servidor (base_url)", "texto", None),
        ("asistente/ruta_claude_code", "Ruta de Claude Code", "ruta_cli", None),
        ("asistente/ruta_codex", "Ruta de Codex", "ruta_cli", None),
        ("asistente/ruta_opencode", "Ruta de OpenCode", "ruta_cli", None),
        ("asistente/imagenes", "Mandar imágenes del visor al modelo", "check", None),
        ("asistente/ver_herramientas", "Mostrar las herramientas que usa la IA", "check", None),
        ("asistente/instrucciones", "Instrucciones propias (valen para todos los chats)", "texto_largo", None),
    ]),
]


# UX-5: a la vista quedan 5 campos (proveedor, modelo, esfuerzo, tope y permisos); el resto, en «Más opciones». El modo
# por defecto va adentro (B-1049): el panel del Asistente tiene el suyo a la vista.
AVANZADAS_ASISTENTE = ("asistente/modo", "asistente/base_url", "asistente/ruta_claude_code", "asistente/ruta_codex",
                       "asistente/ruta_opencode", "asistente/imagenes", "asistente/ver_herramientas",
                       "asistente/instrucciones")
CLAVES_GRAFICOS = tuple(clave for pagina, *_r, filas in PAGINAS if pagina == "graficos"
                        for clave, *_x in filas if clave) + espacio.VISTA
# Preferencias › Registro de uso: tooltip corto y una línea de ayuda bajo la fila, para todas las opciones.
AYUDAS_REGISTRO = {
    "general/registro_uso": ("Guarda en esta PC qué comandos usaste y por qué falló algo. No se envía nada.",
                             "Encendido: se anotan comandos, clics, errores y medidas en la carpeta del registro."),
    "registro/detallado": ("Para reportar bugs: guarda también el texto libre de los diálogos.",
                           "Apagado, el texto que escribís se guarda solo como su longitud."),
    "registro/captura_error": ("Captura chica del visor (640 px de ancho) cada vez que aparece un error.",
                               "Tiene efecto solo con el registro detallado encendido."),
    "registro/retencion_dias": ("Días que se guarda la información antes de borrarse lo más viejo.",
                                 "1 a 90 días; de fábrica 7."),
    "registro/tope_total_mb": ("Cuánto puede ocupar todo el registro en el disco.",
                                "20 a 2000 MB; de fábrica 150. Si lo achicás por debajo de lo que ocupa, se poda ya."),
    "registro/tope_capturas_mb": ("Cuánto pueden ocupar las capturas dentro del tope total.",
                                   "0 a 500 MB; de fábrica 50; nunca mayor que el tope total."),
    "registro/disco_libre_min_gb": ("Con menos espacio libre que este, el registro se pausa y avisa.",
                                     "0,5 a 50 GB; de fábrica 2."),
    "registro/memoria_cada_s": ("Cada cuántos segundos se mide la memoria (también se mide si salta un 5 %).",
                                 "5 a 300 segundos; de fábrica 30."),
}
# LOOP V2 (clarify): ayuda por campo en las claves sensibles de General y Avanzado, con el mismo mecanismo que Registro.
AYUDAS_GENERAL = {
    "general/avisar_versiones": ("Una vez por día, al abrir, mira si hay una versión nueva. No manda nada tuyo.",
                                 "Una vez por día mira en la página de OmniCAD. No manda nada tuyo."),
    "general/autoguardado_min": ("Cada cuánto se guarda una copia de recuperación del diseño.",
                                 "Si OmniCAD se cierra sin guardar, el diseño se recupera desde la última copia automática."),
    "general/espacio_repite": ("La barra espaciadora repite el último comando en vez de abrir Boceto sobre la cara.",
                               "Encendida, Espacio repite el último comando y deja de ser «Boceto sobre la cara»."),
    "general/puente_agentes": ("Un programa externo (agente de IA) puede controlar OmniCAD mientras está abierto.",
                               "Apagado por defecto. Encendelo solo si sabés qué programa se va a conectar."),
    "general/puente_codigo": ("Código externo puede correr Python en la interfaz en vivo.",
                              "Apagado por defecto. Encendido, la interfaz se congela mientras el código corre (como mucho 100 s)."),
}
_OPCION_REGISTRO = {clave: opcion for opcion, clave in registro_uso.CLAVES_PREFS.items()}
CLAVES_REGISTRO = tuple(["general/registro_uso"] + list(registro_uso.CLAVES_PREFS.values()))
CLAVES_ASAS = estilo_asas.CLAVES      # Asas y superposiciones: al instante, como Gráficos y Apariencia
CLAVES_LIENZO = colores_boceto.CLAVES  # Colores del boceto y el lienzo: al instante, como Asas
# Apariencia al instante (como Gráficos): cada cambio se escribe y se ve; Cancelar vuelve a lo que había.
CLAVES_APARIENCIA = ("interfaz/perfil", "interfaz/fuente", "interfaz/tamano_pct", *temas.COLORES_VENTANAS,
                     *temas.LETRAS_EXTRA, "boceto/fuente_cotas",
                     "boceto/tamano_cotas_pct", "boceto/grosor_lineas_pct", "boceto/grosor_cotas_pct",
                     *temas.COLORES_VISOR)


def _combo_temas(actual):
    """Combo con los temas incluidos y los del usuario."""
    lista, _avisos = temas.disponibles()
    c = _combo([(clave, nombre + (" (propio)" if propio else "")) for clave, nombre, propio in lista], actual)
    if c.findData(actual) < 0 and actual:                    # tema guardado que ya no existe: se ve, y cae al de fábrica
        c.addItem(f"{actual} (no se encuentra)", actual)
        c.setCurrentIndex(c.count() - 1)
    return c


class _ControlesPerezosos(dict):
    """REN-08: `controles[clave]` arma la página que tiene esa clave si todavía no se armó (las demás páginas
    se arman al mostrarse). `get`, `in`, `items` y `values` ven solo lo ya armado."""

    def __init__(self, dialogo):
        super().__init__()
        self._dialogo = dialogo

    def __missing__(self, clave):
        self._dialogo._armar_de_clave(clave)
        return dict.__getitem__(self, clave)


class DialogoPreferencias(QDialog):
    aplicado = Signal()
    tema_elegido = Signal(str)         # vista previa: tema elegido o bajo el ratón
    apariencia_cambiada = Signal()     # vista previa: fuente o tamaño de la interfaz ya escritos en prefs
    graficos_cambiados = Signal()      # vista previa: Preferencias › Gráficos ya escritas en prefs (al instante)
    asas_cambiadas = Signal()          # vista previa: Preferencias › Asas y superposiciones ya escritas en prefs
    colores_cambiados = Signal()       # vista previa: Preferencias › Colores del boceto y el lienzo ya escritas en prefs
    conexion_probada = Signal(str)     # Asistente IA › Probar conexión: el resultado, desde el hilo de la prueba
    modelos_listos = Signal(object, object)   # Asistente IA › Modelo: (pedido, resultado), desde el hilo que los lista
    rutas_listas = Signal(object)      # Asistente IA › rutas de los CLI: {tipo: ruta o None}, desde el hilo que las busca

    def __init__(self, prefs, parent=None, inicial="general"):
        super().__init__(parent)
        self.setObjectName("dlg_preferencias")
        self.setWindowTitle("Preferencias")
        pantalla = self.screen().availableGeometry() if self.screen() else None
        # P-157: nada se corta a 1024×700: la ventana nunca es más grande que el espacio libre de la pantalla
        self.resize(min(1060, pantalla.width() - 16) if pantalla else 1060, min(680, pantalla.height() - 48) if pantalla else 680)
        self.prefs = prefs
        self.crear_proveedor = config_asistente.crear_proveedor   # los tests ponen el proveedor falso
        self._pedido_modelos = None    # Asistente IA › Modelo: el último pedido de lista (los viejos se descartan)
        self._modelos = {"modelos": [], "fabrica": "", "variantes": {}, "motivo": ""}   # la última lista que llegó
        # B-1049: cada proveedor guarda su modelo y su esfuerzo; al cambiar de proveedor no pasan al otro
        self._elegidos = {}            # {proveedor: (modelo, esfuerzo)} de los que se dejaron en este diálogo
        self._proveedor_visto = None
        self._esfuerzo_deseado = ""    # el que eligió la persona; la lista lo muestra si el modelo lo acepta
        self.modelos_listos.connect(self._modelos_listos)
        self.rutas_listas.connect(self._rutas_listas)
        self._rutas = _ULTIMAS_RUTAS_CLI   # {tipo: ruta del CLI o None}; None hasta que un hilo la encuentra
        self._buscando_rutas = False
        self.seccion_mas = None        # Asistente IA › «Más opciones» (UX-5)
        self.controles = _ControlesPerezosos(self)   # clave → widget (solo de las páginas ya armadas)
        self._pendientes = {}          # índice de la pila → (filas, descripción) de las páginas sin armar
        self._indice_de_clave = {}     # clave → índice de su página
        self.aviso_tema = None         # QLabel bajo las tarjetas de temas: contraste, avisos y confirmaciones
        self.aviso_apariencia = QLabel(objectName="aviso_apariencia", wordWrap=True)
        temas.poner_rol(self.aviso_apariencia, "error")
        self.aviso_apariencia.hide()
        self.paginas_visuales = {}
        self._predeterminado = prefs.q.value("apariencia/predeterminada", "", type=str)
        self._antes_del_propio = None
        self._copia_restablecer = None     # B-1173: copia de todo antes de «Restablecer todo» (borrador)

        self.arbol = QTreeWidget(objectName="arbol_preferencias")   # UX-PREF: tarjeta del árbol de páginas
        self.arbol.setHeaderHidden(True)
        self.arbol.setIndentation(14)
        self.arbol.setFixedWidth(min(320, round(270 * prefs["interfaz/tamano_pct"] / 100)))
        self.cabecera = QLabel(objectName="cabecera_pref", alignment=Qt.AlignCenter, wordWrap=True)
        self.pila = QStackedWidget(objectName="pagina_pref")
        self.desplazador = QScrollArea(widgetResizable=True, frameShape=QFrame.Shape.NoFrame,
                                       objectName="contenido_preferencias")   # UX-PREF: tarjeta del contenido
        self.desplazador.setAttribute(Qt.WA_StyledBackground, True)
        self.desplazador.setWidget(self.pila)
        self.desplazador.viewport().installEventFilter(self)
        items = {}
        self._items = items
        self._indice_busqueda = []
        for _clave, nombre, _propio in temas.disponibles()[0]:     # B-965: «oscuro» lleva a su tema (primero en la lista)
            self._indexar("mis_temas", f"Tema · {nombre}", "", "general/tema")
        for pagina, padre, titulo, descripcion, filas in PAGINAS:
            it = QTreeWidgetItem([titulo])
            indice = self.pila.count()
            it.setData(0, Qt.UserRole, (indice, descripcion))
            (items[padre].addChild(it) if padre else self.arbol.addTopLevelItem(it))
            items[pagina] = it
            self.pila.addWidget(QWidget())                  # REN-08: la página se arma la primera vez que se muestra
            self._pendientes[indice] = (pagina, filas, descripcion)
            self._indexar(pagina, titulo, descripcion)
            for clave, etiqueta, tipo, opciones in filas:
                if clave:
                    self._indice_de_clave[clave] = indice
                if tipo == "pagina_asas":
                    self._indice_de_clave.update(dict.fromkeys(CLAVES_ASAS, indice))
                    for grupo, (nombre, *_, ayuda) in estilo_asas.GRUPOS.items():
                        self._indexar(pagina, nombre, ayuda, estilo_asas.clave(grupo, "color"))
                if etiqueta:
                    zona = next((n for n, grupo in visual.GRUPOS.get(pagina, {}).items()
                                 if any(k == clave for k, *_ in grupo)), "")
                    ayuda = colores_boceto.GRUPOS[opciones][-1] if tipo == "lienzo" else ""
                    self._indexar(pagina, f"{zona} · {etiqueta}" if zona else etiqueta, ayuda, clave)
        self.arbol.expandAll()
        self._resaltada = None                  # etiqueta de la fila que marcó el buscador
        self.buscar = QLineEdit(objectName="buscar_preferencias", placeholderText="Buscar en preferencias…",
                                clearButtonEnabled=True)
        self.coincidencias = QComboBox(accessibleName="Ajustes encontrados")
        self.coincidencias.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.coincidencias.hide()
        self.coincidencias.activated.connect(self._mostrar_coincidencia)
        self.buscar.textChanged.connect(self._buscar)
        # Gráficos al instante: cada cambio se escribe y se ve en la vista; Cancelar vuelve a lo que había.
        self._sincronizando = False
        self._recordar_confirmados()
        colores_boceto.aplicar(prefs)
        estilo_asas.aplicar(prefs)
        self.arbol.currentItemChanged.connect(self._ir)
        if inicial == "material":
            self.ir_a_ajuste("vista_3d", "material/aspecto")
        else:
            self.arbol.setCurrentItem(items.get(inicial, items["general"]))

        cuerpo = QHBoxLayout()
        izq = QVBoxLayout()
        # LOOP V2: el buscador vive adentro de la tarjeta del árbol, no flotando arriba de ella.
        caja_arbol = QWidget(objectName="contenedor_arbol_preferencias")
        col_arbol = QVBoxLayout(caja_arbol)
        col_arbol.setContentsMargins(6, 6, 6, 6)
        col_arbol.setSpacing(6)
        col_arbol.addWidget(self.buscar)              # F16: buscador arriba del árbol de preferencias
        col_arbol.addWidget(self.coincidencias)
        col_arbol.addWidget(self.arbol, 1)
        izq.addWidget(caja_arbol, 1)
        cuerpo.addLayout(izq)
        derecha = QVBoxLayout()
        derecha.addWidget(self.cabecera)
        derecha.addWidget(self.desplazador, 1)
        derecha.addWidget(self.aviso_apariencia)
        cuerpo.addLayout(derecha, 1)

        self.b_restablecer = QPushButton("Restablecer todo…")
        self.b_restablecer.setToolTip("Restablece todas las preferencias, incluidos los atajos y la cinta.")
        self.b_aplicar = QPushButton("Aplicar", objectName="boton_secundario")   # IMPECABLE P3: misma caja que Cancelar en las tarjetas
        self.b_aceptar = QPushButton("Aceptar", objectName="boton_primario")
        self.b_cancelar = QPushButton("Cancelar", objectName="boton_secundario")
        self.b_restablecer.clicked.connect(self._confirmar_restablecer)
        self.b_aplicar.clicked.connect(self._aplicar)
        self.b_aceptar.clicked.connect(self._aceptar)
        self.b_cancelar.clicked.connect(self.reject)
        self.b_aceptar.setDefault(True)
        self.b_aplicar.setEnabled(False)
        self.b_aplicar.setToolTip("Todavía no cambiaste nada.")       # P-157: lo grisado dice por qué
        # Barra de espera: al cambiar un tema o color, la ventana tarda en repintar todo (0,3-1 s);
        # sin esto no se sabe si hay que esperar. Se muestra al instante y la oculta la ventana al terminar.
        self.espera = QWidget()
        fila_espera = QHBoxLayout(self.espera)
        fila_espera.setContentsMargins(0, 0, 0, 0)
        fila_espera.setSpacing(6)
        texto_espera = QLabel("Aplicando…")
        temas.poner_rol(texto_espera, "tenue")
        self.barra_espera = QProgressBar(minimum=0, maximum=0, textVisible=False, accessibleName="Aplicando el cambio",
                                         toolTip="Aplicando el cambio en la ventana…")
        self.barra_espera.setFixedWidth(150)
        fila_espera.addWidget(texto_espera)
        fila_espera.addWidget(self.barra_espera)
        self.espera.setVisible(False)
        for senal in (self.tema_elegido, self.apariencia_cambiada, self.graficos_cambiados,
                      self.asas_cambiadas, self.colores_cambiados):
            senal.connect(lambda *_a: self.mostrar_espera(True))
        botones = QHBoxLayout()
        botones.setContentsMargins(2, 8, 2, 6)
        botones.addWidget(self.b_restablecer)
        botones.addWidget(self.espera)
        botones.addStretch(1)
        for b in (self.b_aplicar, self.b_cancelar, self.b_aceptar):
            botones.addWidget(b)
        pie = QWidget(objectName="pie_preferencias")       # UX-PREF: banda del pie, como en las tarjetas
        pie.setLayout(botones)

        lay = QVBoxLayout(self)
        lay.addLayout(cuerpo, 1)
        lay.addWidget(pie)

    def eventFilter(self, objeto, evento):
        if evento.type() == QEvent.Resize and objeto is self.desplazador.viewport():
            self._ajustar_temas()
        return super().eventFilter(objeto, evento)

    def _ajustar_temas(self):
        if not hasattr(self, "selector_temas") or not hasattr(self, "_botones_tema"):
            return
        if getattr(self, "_ajustando_temas", False):
            return
        self._ajustando_temas = True
        try:
            ancho = self.desplazador.viewport().width() - 44
            self.selector_temas.ajustar(ancho)
            fila = self._botones_tema
            n = min(3, fila.count())
            if n:
                minimo = sum((fila.itemAt(i).widget().sizeHint().width() if fila.itemAt(i).widget() else 0)
                             for i in range(n)) + (n - 1) * fila.spacing()
                direccion = QBoxLayout.LeftToRight if minimo <= ancho else QBoxLayout.TopToBottom
                if fila.direction() != direccion:
                    fila.setDirection(direccion)
        finally:
            self._ajustando_temas = False

    def _armar(self, indice):
        """REN-08: arma la página `indice` si todavía no se armó y engancha sus controles de vista previa."""
        pendiente = self._pendientes.pop(indice, None)
        if pendiente is None:
            return
        antes = set(self.controles)
        vacia = self.pila.widget(indice)
        actual = self.pila.currentIndex()
        self.pila.removeWidget(vacia)
        vacia.deleteLater()
        pagina, filas, descripcion = pendiente
        if pagina in visual.GRUPOS:
            contenido = visual.PaginaApariencia(pagina, self)
            self.paginas_visuales[pagina] = contenido
        else:
            contenido = self._pagina(filas, descripcion)
        contenido.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.pila.insertWidget(indice, contenido)
        if actual == indice:
            self.pila.setCurrentIndex(indice)
        for k in set(self.controles) - antes:
            c = self.controles[k]
            if k in CLAVES_GRAFICOS:
                (c.currentIndexChanged if isinstance(c, QComboBox) else c.toggled).connect(
                    lambda *_a, k=k: self._grafico_cambiado(k))
            elif k in CLAVES_APARIENCIA:
                if isinstance(c, QComboBox):
                    if k == "interfaz/perfil":
                        c.currentIndexChanged.connect(self._perfil_cambiado)
                    else:
                        c.currentIndexChanged.connect(lambda *_a, k=k: self._apariencia_cambiada(k))
                elif isinstance(c, QSlider):
                    c.valueChanged.connect(lambda *_a, k=k: self._apariencia_cambiada(k))
            elif k in CLAVES_ASAS:
                (c.cambiado if isinstance(c, CampoColor) else c.valueChanged).connect(self._asas_cambiado)
            elif k in CLAVES_LIENZO:
                c.cambiado.connect(self._colores_cambiado)
        if pagina in visual.GRUPOS or pagina == "mis_temas":
            self._refrescar_muestras()
            self._ajustar_temas()

    def _armar_de_clave(self, clave):
        if clave in self._indice_de_clave:
            self._armar(self._indice_de_clave[clave])

    def _armar_todas(self):
        for indice in list(self._pendientes):
            self._armar(indice)

    @staticmethod
    def _normalizar(texto):
        return "".join(c for c in unicodedata.normalize("NFD", texto.casefold()) if not unicodedata.combining(c))

    def _indexar(self, pagina, titulo, descripcion, clave=None):
        texto = self._normalizar(f"{titulo} {descripcion} {clave or ''}").replace("_", " ")
        self._indice_busqueda.append((pagina, clave, titulo, texto))

    def _buscar(self, texto):
        palabras = self._normalizar(texto).replace("_", " ").split()
        self._resaltar(None)
        self.coincidencias.clear()
        paginas = set()
        if palabras:
            for pagina, clave, titulo, indice in self._indice_busqueda:
                if all(p in indice for p in palabras):
                    paginas.add(pagina)
                    self.coincidencias.addItem(titulo, (pagina, clave))
            # Qt no permite elegir un hijo si su rama está desactivada.
            paginas.update(padre for pagina, padre, *_ in PAGINAS if padre and pagina in paginas)
        for pagina, it in self._items.items():
            it.setDisabled(bool(palabras) and pagina not in paginas)
        self.coincidencias.setVisible(bool(palabras))
        if paginas:
            tenia_foco = self.buscar.hasFocus()
            self._mostrar_coincidencia(0)
            if tenia_foco:      # seguir escribiendo la búsqueda no debe cambiar de campo
                self.buscar.setFocus(Qt.OtherFocusReason)
                # Armar la página a veces suelta el foco en un evento diferido: se devuelve al terminar la tanda.
                QTimer.singleShot(0, self, self._restaurar_foco_buscar)
        elif palabras:
            self.coincidencias.addItem("Sin resultados")

    def _restaurar_foco_buscar(self):
        self.activateWindow()
        self.buscar.setFocus(Qt.OtherFocusReason)

    def _mostrar_coincidencia(self, indice):
        if datos := self.coincidencias.itemData(indice):
            self.ir_a_ajuste(*datos, enfocar=False)

    def ir_a_ajuste(self, pagina, clave, enfocar=True):
        if enfocar:
            self.buscar.clear()
        self.arbol.setCurrentItem(self._items[pagina])
        if clave and pagina in self.paginas_visuales:
            self.paginas_visuales[pagina].elegir(clave, enfocar)
            self._resaltar(self.controles[clave])
        elif clave in CLAVES_ASAS:
            self.pagina_asas.elegir(clave)
        elif clave and (control := self.controles.get(clave)) and control.parentWidget():
            self.desplazador.ensureWidgetVisible(control)
            self._resaltar(control)

    def _resaltar(self, control):
        """B-965: marca la etiqueta de la fila a la que llevó el buscador (una sola a la vez)."""
        if self._resaltada is not None and isValid(self._resaltada):
            temas.poner_rol(self._resaltada, "")
        formulario = control.parentWidget().layout() if control is not None else None
        self._resaltada = formulario.labelForField(control) if isinstance(formulario, QFormLayout) else None
        if self._resaltada is not None:
            temas.poner_rol(self._resaltada, "hallado")

    def _pagina(self, filas, descripcion):
        w = QWidget()
        form = QFormLayout(w)
        form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        form.setFormAlignment(Qt.AlignHCenter | Qt.AlignTop)
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(10)
        form.setContentsMargins(20, 20, 20, 20)
        if not filas:
            form.addRow(QLabel("Elegí una subcategoría en el árbol de la izquierda.", wordWrap=True))
        principal = form
        for clave, etiqueta, tipo, opciones in filas:
            form = principal
            if clave in AVANZADAS_ASISTENTE:
                if self.seccion_mas is None:
                    self.seccion_mas, cuerpo = Seccion("Más opciones"), QWidget()
                    avanzado = QFormLayout(cuerpo)
                    avanzado.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
                    avanzado.setContentsMargins(0, 4, 0, 0)
                    self.seccion_mas.grilla.addWidget(cuerpo, 0, 0, 1, 2)
                    principal.addRow(self.seccion_mas)
                    recordar_en_experto(self.seccion_mas, self.prefs, "asistente")
                form = avanzado
            actual = self.prefs[clave] if clave else None
            texto = _EtiquetaFila(etiqueta)           # F3: con letra grande la etiqueta crece sin cortarse
            if tipo == "numero":
                _minimo, _maximo, unidad = opciones
                c = CampoNumero(_OPCION_REGISTRO[clave], actual, unidad)
                c.textChanged.connect(self._cambio)
                form.addRow(texto, c)
                self._ayuda(clave, c, form)
                self.controles[clave] = c
                continue
            if tipo == "pagina_cinta":
                c = PaginaCinta(getattr(self.parent(), "acciones", None))
                c.setValue(actual)                                 # B-1172: sin esto, Aceptar guardaba lo de fábrica
                c.catalogo.setValue(self.prefs["cinta/catalogo"])
                c.cambiado.connect(self._cambio)
                form.addRow(c)
                self.controles[clave] = c
                self.controles["cinta/catalogo"] = c.catalogo      # la misma página edita las dos claves
                continue
            if tipo == "pagina_atajos":
                c = PaginaAtajos()
                c.setValue(actual)
                c.cambiado.connect(self._cambio)
                form.addRow(c)
                self.controles[clave] = c
                continue
            if tipo == "estado_registro":
                self.estado_registro = QLabel(wordWrap=True, objectName="estado_registro_uso")
                temas.poner_rol(self.estado_registro, "tenue")
                self._refrescar_estado_registro()
                form.addRow(self.estado_registro)
                continue
            if tipo == "acciones_registro":
                form.addRow(texto, self._acciones_registro())
                continue
            if tipo == "acciones_tema":
                form.addRow(self._acciones_tema())
                continue
            if tipo == "firmantes":                    # P-579: se guarda en el acto, no con Aceptar
                from .pagina_firmantes import PaginaFirmantes
                form.addRow(PaginaFirmantes(ayuda=False))
                continue
            if tipo == "acciones_espacio":
                form.addRow(texto, self._acciones_espacio())
                continue
            if tipo == "fuente":
                c = _combo_fuentes(actual)
                c.currentIndexChanged.connect(self._cambio)
                form.addRow(texto, c)
                self.controles[clave] = c
                continue
            if tipo == "fuente_cotas":
                c = _combo_fuentes(actual, "Igual que la app")
                c.currentIndexChanged.connect(self._cambio)
                form.addRow(texto, c)
                self.controles[clave] = c
                continue
            if tipo == "porcentaje":
                minimo, maximo = opciones
                c = QSlider(Qt.Horizontal, minimum=minimo, maximum=maximo, singleStep=5, pageStep=10,
                            tickPosition=QSlider.TickPosition.TicksBelow, tickInterval=max(1, (maximo - minimo) // 5))
                c.setValue(int(actual))
                c.setMinimumWidth(180)
                valor = QSpinBox(objectName="tamano_texto", minimum=minimo, maximum=maximo,
                                 singleStep=c.singleStep(), suffix=" %", value=c.value(),
                                 accessibleName=etiqueta, keyboardTracking=False)
                valor.valueChanged.connect(c.setValue)
                c.valueChanged.connect(valor.setValue)
                c.valueChanged.connect(self._cambio)
                fila = QHBoxLayout()
                fila.addWidget(c, 1)
                fila.addWidget(valor)
                form.addRow(texto, fila)
                self.controles[clave] = c
                continue
            if tipo == "color":
                c = CampoColor(clave.split("interfaz/color_")[-1], actual, etiqueta)
                texto.setToolTip(temas.DESCRIPCION_COLORES[c.token].capitalize())
                c.cambiado.connect(self._cambio)
                c.cambiado.connect(lambda *_a, k=clave: self._apariencia_cambiada(k))
                form.addRow(texto, c)
                self.controles[clave] = c
                continue
            if tipo == "color_lienzo":
                c = CampoColorLienzo(clave, actual, etiqueta)
                c.cambiado.connect(self._cambio)
                c.cambiado.connect(lambda k=clave: self._apariencia_cambiada(k))
                form.addRow(texto, c)
                self.controles[clave] = c
                self._ayuda(clave, c, form)
                continue
            if tipo == "pagina_asas":                 # P-149: vista previa, ajustes globales y «Avanzado» (ui/pagina_asas.py)
                from .pagina_asas import PaginaAsas
                self.pagina_asas = PaginaAsas(self.prefs)
                self.pagina_asas.restablecer.clicked.connect(self._restablecer_asas)
                self.controles.update(self.pagina_asas.controles)
                form.addRow(self.pagina_asas)
                continue
            if tipo == "lienzo":
                texto.setToolTip(colores_boceto.GRUPOS[opciones][-1])
                c = CampoColor(clave, actual, etiqueta, colores_boceto.fabrica_rgb(opciones))
                c.cambiado.connect(self._cambio)
                self.controles[clave] = c
                form.addRow(texto, c)
                continue
            if tipo == "tema":
                c = _combo_temas(actual)
                c.setEnabled(False)  # Solo guarda el valor; las tarjetas visibles reciben el teclado.
                c.currentIndexChanged.connect(self._cambio)
                c.currentIndexChanged.connect(self._tema_cambiado)
                self.selector_temas = SelectorTemas(c)
                self.selector_temas.tema_pasando.connect(self.tema_elegido.emit)
                self.selector_temas.tema_salio.connect(lambda combo=c: self.tema_elegido.emit(combo.currentData()))
                self.aviso_tema = QLabel(objectName="aviso_tema", wordWrap=True)
                temas.poner_rol(self.aviso_tema, "tenue")
                caja = QVBoxLayout()
                caja.addWidget(self.selector_temas)
                caja.addWidget(self.aviso_tema)
                form.addRow(caja)                       # las tarjetas ocupan todo el ancho; su título es el de la página
                self.controles[clave] = c
                self._mostrar_aviso_tema(c.currentData())
                continue
            if tipo == "combo":
                c = _combo(opciones, actual)
                if clave == "boceto/tamano_cotas_pct" and 70 <= actual <= 200 and c.findData(actual) < 0:
                    c.addItem(f"{actual} %", actual)    # porcentaje exacto del antiguo deslizador
                    c.setCurrentIndex(c.count() - 1)
                if clave == "vista/entorno" and c.findData(actual) < 0 and actual in ENTORNOS:   # una luz de antes sigue
                    c.addItem(ENTORNOS[actual][0], actual)
                    c.setCurrentIndex(c.count() - 1)
                c.setEnabled(len(opciones) > 1)
                if len(opciones) == 1:          # P-157: lo grisado dice por qué
                    motivo = _MOTIVO_UNICA.get(etiqueta, "Hoy hay una sola opción.")
                    c.setToolTip(motivo)
                    texto.setToolTip(motivo)
                c.currentIndexChanged.connect(self._cambio)
            elif tipo == "iconos":                    # P-397: los paquetes de íconos que traen los plugins
                from .. import sdk
                c = _combo([("", "De fábrica"), *((k, f"{p['titulo']} ({p['plugin']})") for k, p in sdk.ICONOS.items())], actual)
                if c.findData(actual) < 0 and actual:        # paquete guardado cuyo plugin ya no está: se ve y cae al de fábrica
                    c.addItem(f"{actual} (no se encuentra)", actual)
                    c.setCurrentIndex(c.count() - 1)
                c.setToolTip("Cambia los íconos de los botones de la cinta con un paquete que trae un plugin.")
                c.currentIndexChanged.connect(self._cambio)
            elif tipo == "check":
                c = QCheckBox()
                c.setChecked(bool(actual))
                c.toggled.connect(self._cambio)
            elif tipo == "texto":
                c = QLineEdit(actual, clearButtonEnabled=True)
                c.setMinimumWidth(220)
                c.textChanged.connect(self._cambio)
            elif tipo == "ruta_cli":
                c = QLineEdit(actual, clearButtonEnabled=True)
                c.setMinimumWidth(220)
                c.setToolTip("Se detecta sola. Escribila solo si OmniCAD no lo encuentra.")
                c.textChanged.connect(self._cambio)
                c.textChanged.connect(self._poner_rutas)
                c.editingFinished.connect(self._pedir_modelos)
            elif tipo == "estado_clis":
                self.estado_clis = QLabel("buscando…", objectName="estado_clis", wordWrap=True)
                form.addRow(texto, self.estado_clis)
                continue
            elif tipo == "ayuda_pagina":                  # UX-13
                self.b_ayuda = QToolButton(text="?", toolTip=opciones)
                self.b_ayuda.setAccessibleName("Ayuda del Asistente IA")
                self.b_ayuda.clicked.connect(
                    lambda _=False, b=self.b_ayuda: QToolTip.showText(b.mapToGlobal(b.rect().bottomLeft()), b.toolTip(), b))
                fila = QHBoxLayout()
                fila.addStretch(1)
                fila.addWidget(self.b_ayuda)
                form.addRow(fila)
                continue
            elif tipo in ("modelo", "editable"):     # lista de opciones, pero se puede escribir cualquier otra
                c = QComboBox(editable=True, insertPolicy=QComboBox.NoInsert, minimumWidth=220,
                              sizeAdjustPolicy=QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
                c.setMinimumContentsLength(18)
                c.addItem("de fábrica", "")
                c.lineEdit().setPlaceholderText("de fábrica")
                c.setEditText(actual)
                c.currentTextChanged.connect(self._cambio)
                if tipo == "modelo":
                    c.currentTextChanged.connect(self._llenar_variantes)
                    self.b_modelos = QToolButton(text="↻", toolTip="Volver a buscar los programas y sus modelos.")
                    self.b_modelos.clicked.connect(self._buscar_de_nuevo)
                    self.estado_modelos = QLabel(objectName="estado_modelos", wordWrap=True)   # un motivo largo no ensancha
                    temas.poner_rol(self.estado_modelos, "tenue")
                    fila = QHBoxLayout()
                    for control, estirar in ((c, 1), (self.b_modelos, 0)):
                        fila.addWidget(control, estirar)
                    form.addRow(texto, fila)
                    form.addRow("", self.estado_modelos)       # renglón propio: el aviso entra en uno
                    self.controles[clave] = c
                    continue
            elif tipo == "esfuerzo":                  # B-1049: los esfuerzos del modelo elegido, nada a mano
                c = QComboBox(minimumWidth=220, toolTip="Cuánto piensa la IA antes de responder. La lista sale del "
                                                        "modelo elegido.")
                c.addItem("de fábrica", "")
                self._esfuerzo_deseado = actual
                # al llenarla van las señales tapadas: un cambio de índice es de la persona
                c.currentIndexChanged.connect(lambda _i, c=c: setattr(self, "_esfuerzo_deseado", c.currentData() or ""))
                c.currentIndexChanged.connect(self._cambio)
            elif tipo == "decimal":
                c = (NumeroDecimal(suffix=" mm", decimals=2, singleStep=0.05) if clave.startswith("impresion/")
                     else NumeroDecimal(suffix=" USD", decimals=2, singleStep=0.1))
                c.setRange(*opciones)
                c.setValue(float(actual))
                c.setFixedWidth(120)
                c.valueChanged.connect(self._cambio)
            elif tipo == "estado_clave":
                self.estado_clave = QLabel(objectName="estado_clave", wordWrap=True)
                form.addRow(texto, self.estado_clave)
                self.controles["asistente/proveedor"].currentIndexChanged.connect(self._estado_clave)
                continue
            elif tipo == "probar":
                form.addRow(texto, self._probar_conexion())
                continue
            elif tipo == "texto_largo":
                c = CampoInstrucciones(actual, ayuda="Por ejemplo: «Explicame paso a paso», «Todo es para imprimir en "
                                                     "PLA: paredes de 2 mm como mínimo». No pueden saltear los modos, "
                                                     "la tarjeta Aplicar ni el tope de gasto.")
                c.setMinimumWidth(220)
                c.setMaximumHeight(140)
                c.textChanged.connect(self._cambio)
                caja = QVBoxLayout()
                caja.addWidget(c)
                caja.addWidget(c.contador)
                form.addRow(texto, caja)
                self.controles[clave] = c
                continue
            else:
                c = QSpinBox()
                c.setRange(*opciones)
                c.setValue(int(actual))
                c.setFixedWidth(90)
                c.valueChanged.connect(self._cambio)
            form.addRow(texto, c)
            if clave:
                self.controles[clave] = c
                self._ayuda(clave, c, form)
        if any(f[2] == "estado_clave" for f in filas):      # con todos sus campos armados (los de «Más opciones» también)
            self._estado_clave()
            self._resumir_mas()
        return w

    # ------------------------------------------------------------ registro de uso
    def _ayuda(self, clave, control, form):
        """Tooltip corto, qué es (F1) y una línea de ayuda debajo de la fila."""
        texto = AYUDAS_REGISTRO.get(clave) or AYUDAS_GENERAL.get(clave)
        if texto is None:
            return
        control.setToolTip(texto[0])
        control.setWhatsThis(f"<b>{texto[0]}</b><br>{texto[1]}")
        etiqueta = QLabel(texto[1], wordWrap=True)
        temas.poner_rol(etiqueta, "tenue")
        form.addRow(etiqueta)

    def _acciones_registro(self):
        caja = QVBoxLayout()
        botones = {}
        for texto, tooltip, nombre_ranura in (
                ("Abrir carpeta", "Muestra en el explorador la carpeta donde queda el registro.",
                 "_abrir_carpeta_registro"),
                ("Borrar registros viejos ahora", "Poda lo más viejo y lo que pase los topes. La sesión que estás "
                 "usando no se borra.", "_podar_ahora"),
                ("Volver a valores de fábrica", "Deja todas las opciones del registro en sus valores de fábrica; "
                 "se guardan al aceptar.", "_registro_fabrica")):
            b = QPushButton(texto)
            b.setToolTip(tooltip)
            b.clicked.connect(getattr(self, nombre_ranura))
            botones[texto] = b
            caja.addWidget(b, 0, Qt.AlignLeft)
        (self.b_abrir_carpeta_registro, self.b_podar_registro,
         self.b_fabrica_registro) = (botones["Abrir carpeta"], botones["Borrar registros viejos ahora"],
                                     botones["Volver a valores de fábrica"])
        return caja

    def _estado_registro(self):
        """La línea de estado, en criollo: espacio usado, sesiones, pausa por disco y carpeta."""
        from ..registro_uso import almacen
        usados, sesiones = registro_uso.inventario()
        pausado = (registro_uso.activo.estado()["paused_low_disk"] if registro_uso.activo
                   else almacen.pausado_por_disco())
        return (f"Ocupa {usados / 2**20:.1f} MB · {sesiones} {'sesión' if sesiones == 1 else 'sesiones'} · "
                + ("pausado: queda poco espacio libre en disco" if pausado else "sin pausar")
                + f" · {registro_uso.carpeta()}")

    def _refrescar_estado_registro(self):
        if getattr(self, "estado_registro", None) is not None:
            self.estado_registro.setText(self._estado_registro())

    def _abrir_carpeta_registro(self):
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        registro_uso.carpeta().mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(registro_uso.carpeta())))

    def _podar_ahora(self):
        respuesta = QMessageBox.question(self, "Borrar registros viejos",
                                         "Se borra lo más viejo del registro (y lo que pase los topes). "
                                         "La sesión en curso no se toca. ¿Continuar?")
        if respuesta == QMessageBox.Yes:
            registro_uso.podar()
            self._refrescar_estado_registro()

    def _registro_fabrica(self):
        for clave in CLAVES_REGISTRO:
            self._poner(clave, DEFECTOS[clave])
        self._cambio()

    # ------------------------------------------------------------ apariencia
    def _perfil_cambiado(self, *_):
        """Elegir un perfil pone sus valores en los controles; después se escriben y se ve en el acto."""
        if self._sincronizando:
            return
        perfil = self.controles["interfaz/perfil"].currentData()
        if perfil in PERFILES:
            self._sincronizando = True
            try:
                for clave, valor in PERFILES[perfil].items():
                    self._poner(clave, valor)
            finally:
                self._sincronizando = False
        self._apariencia_cambiada()

    def _apariencia_cambiada(self, clave=None):
        """Vista previa como el tema: escribe las claves de Apariencia y la ventana reaplica el estilo en el acto."""
        if self._sincronizando:
            return
        valores = self._valores()
        if clave in PERFILES["normal"]:
            perfil = self.prefs["interfaz/perfil"]
            if perfil in PERFILES and any(valores[k] != v for k, v in PERFILES[perfil].items()):
                self._sincronizando = True           # tocar una clave del perfil lo pasa a «Personalizado»
                try:
                    valores["interfaz/perfil"] = "personalizado"
                    self._poner("interfaz/perfil", valores["interfaz/perfil"])
                finally:
                    self._sincronizando = False
        for k in valores.keys() & CLAVES_APARIENCIA:
            if self.prefs[k] != valores[k]:
                self.prefs[k] = valores[k]
        self._refrescar_muestras()
        self.apariencia_cambiada.emit()

    def tema_actual(self):
        combo = self.controles.get("general/tema")
        return combo.currentData() if combo else self.prefs["general/tema"]

    def _refrescar_muestras(self):
        """Resuelve el color antes del repintado diferido de la ventana. Solo toca las páginas abiertas."""
        base = temas.resolver(self.tema_actual())[0]
        valores = {t: self.prefs[k] for k, t in temas.COLORES_VENTANAS.items()}
        aplicables, rechazos = temas.colores_texto(base["colores"], valores)
        self.paleta = {**base["colores"], **aplicables}
        self.fondo = temas.fondo_efectivo(self.prefs[temas.FONDO_VISOR], self.prefs[temas.GRILLA_VISOR],
                                         self.paleta, base.get("base"))
        rechazados = {token for token, _valor, _detalle in rechazos}
        for k, campo in self.controles.items():
            if k in temas.COLORES_VENTANAS:
                campo._rechazado = campo.token in rechazados
                campo.base = base["colores"][campo.token]
                campo.refrescar()
            elif k in temas.COLORES_VISOR:
                campo.refrescar((*self.fondo, self.paleta["visor_arriba"]))
            elif k in colores_boceto.DEFECTOS:
                g = k.split("/")[1].removesuffix("_color")
                campo.fabrica = colores_boceto.automatico(g, self.fondo[2], self.fondo[0])
                campo.refrescar()
        for pagina in self.paginas_visuales.values():
            pagina.mini.update()
        nombres = {"texto": "del texto", "texto_tenue": "del texto secundario", "acento": "del acento"}
        mas = "claro" if temas.luminancia(base["colores"]["panel"]) < 0.18 else "oscuro"
        aviso = ""
        if rechazos:
            t = rechazos[0][0]
            aviso = (f"⚠ El color {nombres[t]} se lee mal. Probá uno más {mas}." if t in nombres else
                     "⚠ Poco contraste. Se usa el color del tema.")
        self.aviso_apariencia.setText(aviso)
        self.aviso_apariencia.setVisible(bool(aviso))

    def _restablecer_apariencia(self):
        self._predeterminado = ""
        self._antes_del_propio = None
        self._poner_apariencia({k: DEFECTOS[k] for k in (*espacio.APARIENCIA, "general/tema")})
        self._mostrar_aviso_tema(temas.DEFECTO, "Apariencia de fábrica. Aceptá para conservarla.")

    # ------------------------------------------------------------ temas
    def _acciones_tema(self):
        self._botones_tema = fila = QHBoxLayout()
        guardar = QPushButton("Guardar como nuevo…", autoDefault=False)
        guardar.clicked.connect(lambda: self._guardar_tema())
        self.guardar_cambios = QPushButton("Guardar cambios", autoDefault=False)
        self.guardar_cambios.clicked.connect(lambda: self._guardar_tema(actualizar=True))
        mas = QPushButton("Más opciones", autoDefault=False)
        menu = QMenu(mas)
        mas.setMenu(menu)
        menu.addAction("Usar como predeterminado", self._hacer_predeterminado)
        self.volver = menu.addAction("Volver a mi predeterminado", self._volver_predeterminado)
        self.volver.setEnabled(bool(self._predeterminado))
        menu.addSeparator()
        menu.addAction("Exportar apariencia…", lambda: self._guardar_config_json())
        menu.addAction("Importar apariencia…", lambda: self._cargar_config_json())
        menu.addAction("Abrir carpeta de temas", self._abrir_carpeta_temas)
        menu.addSeparator()
        self.b_restablecer_apariencia = menu.addAction("Restablecer apariencia de fábrica", self._restablecer_apariencia)
        for b in (guardar, self.guardar_cambios, mas):
            fila.addWidget(b)
        fila.addStretch(1)
        return fila

    # ------------------------------------------------------------ asistente IA
    def _estado_clave(self, *_):
        """Si la variable de la clave del proveedor elegido está definida (sin mostrarla) y los valores de fábrica."""
        proveedor = self.controles["asistente/proveedor"].currentData()
        _nombre, variable, modelo, base_url = config_asistente.PROVEEDORES[proveedor]
        agente = proveedor in config_asistente.AGENTES_LOCALES
        self._cambiar_elegidos(proveedor)
        self.controles["asistente/modelo"].lineEdit().setPlaceholderText(f"de fábrica: {modelo or 'el que use el CLI'}")
        if self.arbol.currentItem() is self._items["asistente"]:     # perezoso: solo con la página a la vista
            self._pedir_modelos()
        self.controles["asistente/base_url"].setPlaceholderText(
            "no se usa" if agente else f"de fábrica: {base_url or 'la de Anthropic'}")
        self._buscar_rutas()
        self._poner_rutas()
        if agente:
            texto, rol = (f"No hace falta: {AGENTES[proveedor][0]} usa tu suscripción con su propio inicio de sesión. "
                          "OmniCAD no ve ni guarda tu cuenta; si no está logueado, abrí una terminal y "
                          f"corré «{AGENTES[proveedor][1]}».", "tenue")
            if proveedor == "opencode":        # P-655: sin cuenta solo hay gratis, que no se pueden usar desde acá
                texto = ("No hace falta: OpenCode usa las cuentas que conectaste en él. Para sumar una, abrí una terminal, "
                         "corré «opencode» y escribí /connect. OmniCAD no ve ni guarda tu cuenta.")
        elif variable is None:
            texto, rol = "No hace falta: el servidor local no pide clave.", "tenue"
        elif config_asistente.origen_clave(proveedor) == "entorno":
            texto, rol = f"✓ La variable {variable} está definida.", "ok"
        elif config_asistente.clave_definida(proveedor):
            texto, rol = "✓ Hay una clave guardada desde el Asistente.", "ok"
        else:
            texto, rol = f"✗ Falta la clave: pegala en el Asistente o definí {variable} y reabrí OmniCAD.", "error"
        self.estado_clave.setText(texto)
        temas.poner_rol(self.estado_clave, rol)

    def _cambiar_elegidos(self, proveedor):
        """B-1049: deja el modelo y el esfuerzo del proveedor anterior y pone los del nuevo (o los que tenía guardados)."""
        anterior, self._proveedor_visto = self._proveedor_visto, proveedor
        if anterior is None or anterior == proveedor:
            return
        self._elegidos[anterior] = (self._valores()["asistente/modelo"], self._esfuerzo_deseado)
        self._modelos = {"modelos": [], "fabrica": "", "variantes": {}, "motivo": ""}   # la del anterior no sirve
        modelo, self._esfuerzo_deseado = self._elegidos.get(proveedor) or (
            self.prefs[f"asistente/modelo_{proveedor}"], self.prefs[f"asistente/variante_{proveedor}"])
        self.controles["asistente/modelo"].setEditText(modelo)
        self._llenar_variantes()

    def _resumir_mas(self):
        """UX-5: con «Más opciones» cerrada se ve qué tiene puesto adentro (nada si está todo de fábrica)."""
        valores = self._valores()
        nombres = {"asistente/modo": "modo", "asistente/base_url": "servidor propio",
                   "asistente/ruta_claude_code": "ruta propia", "asistente/ruta_codex": "ruta propia",
                   "asistente/ruta_opencode": "ruta propia", "asistente/imagenes": "sin imágenes",
                   "asistente/ver_herramientas": "ver herramientas", "asistente/instrucciones": "instrucciones"}
        puestos = [n for k, n in nombres.items() if k in valores and valores[k] != DEFECTOS[k]]
        self.seccion_mas.set_resumen(" · ".join(dict.fromkeys(puestos)))

    def _buscar_rutas(self):
        """Detecta los CLI (P-261) al armar la página y al elegir proveedor. REN-08: puede tardar ~1 s (Codex de la
        Store pregunta a PowerShell): va en un hilo y el diálogo no se espera."""
        if self._buscando_rutas:
            return
        self._buscando_rutas = True

        emitir = self.rutas_listas.emit      # B-1591: el hilo no guarda `self` (un QDialog)

        def buscar():
            rutas = {tipo: ejecutable(tipo) for tipo in config_asistente.AGENTES_LOCALES}
            try:
                emitir(rutas)
            except RuntimeError:             # se cerró Preferencias mientras buscaba
                pass

        threading.Thread(target=buscar, daemon=True, name="rutas_cli").start()

    def _poner_rutas(self, *_):
        """Muestra lo detectado (lo escrito a mano manda) y deja en gris los programas que no están; mientras se busca
        se ve lo que halló la apertura anterior, o «buscando…»."""
        combo = self.controles["asistente/proveedor"]
        resumen = []
        for tipo in config_asistente.AGENTES_LOCALES:
            campo = self.controles[f"asistente/ruta_{tipo}"]
            detectada = (self._rutas or {}).get(tipo)
            campo.setPlaceholderText(detectada or
                                     ("buscando…" if self._rutas is None else "no se encontró en esta PC"))
            if self._rutas is None:
                continue
            nombre = AGENTES[tipo][0]
            escrita = campo.text().strip()
            hay = bool(ejecutable(tipo, escrita) if escrita else detectada)
            resumen.append(f"{'✓' if hay else '✗'} {nombre}")
            i = combo.findData(tipo)
            combo.setItemText(i, config_asistente.PROVEEDORES[tipo][0] if hay else
                              f"{nombre} — No disponible: no instalado")
            combo.model().item(i).setEnabled(hay)
        if resumen:
            self.estado_clis.setText(" · ".join(resumen))

    def _rutas_listas(self, rutas):
        global _ULTIMAS_RUTAS_CLI
        self._buscando_rutas = False
        self._rutas = _ULTIMAS_RUTAS_CLI = rutas
        self._poner_rutas()
        combo = self.controles["asistente/proveedor"]
        # quien nunca eligió y no lo tocó: el primero detectado (recién acá se sabe del Codex de la Store)
        if (not self.prefs.q.contains("asistente/proveedor")
                and combo.currentData() == self.prefs["asistente/proveedor"]):
            combo.setCurrentIndex(combo.findData(config_asistente.proveedor_por_defecto(rutas)))

    def _buscar_de_nuevo(self):
        codex_de_la_store.cache_clear()          # por si se instaló con Preferencias abierto
        opencode_ayuda.cache_clear()             # B-2618: «de nuevo» pregunta de verdad
        self._buscar_rutas()
        self._pedir_modelos(refrescar=True)

    def _pedir_modelos(self, refrescar=False):
        """Pide en un hilo los modelos del proveedor elegido (IA-10): el diálogo no se congela mientras el CLI o la
        API responden; si ya están en memoria, se ponen en el acto."""
        v = self._valores()
        proveedor = v["asistente/proveedor"]
        pedido = (proveedor, v.get(f"asistente/ruta_{proveedor}", ""), v["asistente/base_url"])
        self._pedido_modelos = pedido
        self.estado_modelos.setText("cargando modelos…")
        temas.poner_rol(self.estado_modelos, "tenue")
        self.b_modelos.setEnabled(False)

        emitir = self.modelos_listos.emit      # B-1591: el hilo no guarda `self`

        def listar():
            resultado = modelos.modelos_disponibles(*pedido, refrescar=refrescar)
            try:
                emitir(pedido, resultado)
            except RuntimeError:                 # se cerró Preferencias mientras listaba
                pass

        threading.Thread(target=listar, daemon=True, name="modelos").start()

    def _modelos_listos(self, pedido, resultado):
        if pedido != self._pedido_modelos:       # llegó la lista de un proveedor que ya no está elegido
            return
        self.b_modelos.setEnabled(True)
        self._modelos = resultado
        c = self.controles["asistente/modelo"]
        texto = c.currentText()
        c.blockSignals(True)                     # llenar la lista no es un cambio de la persona (Aplicar no se prende)
        c.clear()
        c.addItem(f"de fábrica: {resultado['fabrica'] or 'el que use el CLI'}", "")
        c.lineEdit().setPlaceholderText(c.itemText(0))      # Codex: el de su config, que recién ahora se sabe
        for m in resultado["modelos"]:
            c.addItem(m, m)
        from .asistente_partes import poner_en_gris
        poner_en_gris(c, resultado.get("no_van") or [])
        c.setEditText(texto)
        c.blockSignals(False)
        no_van = len(resultado.get("no_van") or [])
        n = len(resultado["modelos"]) - no_van
        motivo = "" if n else "conectá una cuenta en OpenCode" if no_van else resultado["motivo"]
        texto = f"✗ {para_mostrar(motivo)}" if motivo else f"{n} modelo{'s' * (n != 1)}"
        if motivo and pedido[0] in config_asistente.AGENTES_LOCALES:    # 1 renglón; el detalle, al pasar el mouse
            if SIN_MEMORIA.search(motivo):          # B-1053: Windows no pudo lanzar el CLI
                motivo = "falta memoria, cerrá programas y tocá ↻"
            elif len(motivo) > 43:
                motivo = AGENTES[pedido[0]][0] + (" no está en la ruta escrita" if motivo.startswith("no se encuentra")
                                                  else " no respondió bien")
            texto = f"✗ No disponible: {motivo}"
        self.estado_modelos.setText(texto)
        completo = resultado["motivo"]
        self.estado_modelos.setToolTip("\n".join(t for t in (para_mostrar(completo), detalle(completo)) if t) or
                                       (AVISO_SOLO_OPENCODE if no_van and not n else ""))
        temas.poner_rol(self.estado_modelos, "error" if motivo else "tenue")
        self._llenar_variantes()

    def _llenar_variantes(self, *_):
        """B-1049: los esfuerzos que acepta el modelo elegido (o el de fábrica) de este proveedor; gris si no tiene."""
        resultado = self._modelos
        modelo = self._valores()["asistente/modelo"] or resultado["fabrica"].split(" · ")[0]
        esfuerzos = resultado["variantes"].get(modelo) or []
        deseado = self._esfuerzo_deseado
        if not resultado["modelos"]:             # la lista no llegó (o falló): se respeta lo guardado
            esfuerzos = [deseado] if deseado else []
        c = self.controles["asistente/variante"]
        antes = c.currentData()
        c.blockSignals(True)
        c.clear()
        sin = bool(resultado["modelos"]) and not esfuerzos
        c.addItem("Este modelo no tiene esfuerzo" if sin else "de fábrica", "")
        for esfuerzo in esfuerzos:
            c.addItem(esfuerzo, esfuerzo)
        c.setCurrentIndex(max(c.findData(deseado), 0))
        c.setEnabled(not sin)
        c.blockSignals(False)
        if c.currentData() != antes:
            self._cambio()

    def _probar_conexion(self):
        fila = QHBoxLayout()
        self.b_probar = QPushButton("Probar conexión")
        self.b_probar.setToolTip("Manda un pedido mínimo al proveedor con los valores de esta página (gasta unos "
                                 "pocos tokens).")
        self.b_probar.clicked.connect(self.probar_conexion)
        self.resultado_conexion = QLabel(objectName="resultado_conexion", wordWrap=True)
        self.conexion_probada.connect(self._conexion_probada)
        fila.addWidget(self.b_probar)
        fila.addWidget(self.resultado_conexion, 1)
        return fila

    def probar_conexion(self):
        """Pide «OK» al modelo en un hilo aparte (la red no congela el diálogo)."""
        opencode_ayuda.cache_clear()             # B-2618: la prueba pregunta de verdad
        v = self._valores()
        try:
            proveedor = self.crear_proveedor({k: v[f"asistente/{k}"] for k in config_asistente.CLAVES})
        except ErrorProveedor as e:
            self._conexion_probada(f"✗ {e}")
            return
        self.b_probar.setEnabled(False)
        self.resultado_conexion.setText("Probando…")
        # La ruta va en la ayuda: sin espacios no se parte y ensancha todo el diálogo.
        self.resultado_conexion.setToolTip(str(proveedor.ruta) if isinstance(proveedor, AgenteLocal) else "")
        temas.poner_rol(self.resultado_conexion, "tenue")

        emitir = self.conexion_probada.emit      # B-1591: el hilo no guarda `self`

        def probar():
            if isinstance(proveedor, AgenteLocal):   # P-655: un pedido de verdad, no solo que el programa esté
                try:
                    anduvo, texto = proveedor.probar()
                except Exception as e:  # noqa: BLE001 — ErrorProveedor o cualquier falla rara: se muestra igual
                    anduvo, texto = False, str(e)
                comando = AGENTES[proveedor.tipo][1]
                emitir(f"✓ Conectó: el modelo respondió «{texto[:40]}»." if anduvo else
                       f"✗ {para_mostrar(texto, proveedor.nombre, comando)}\t{detalle(texto)}")
                return
            try:
                r = proveedor.responder("", [{"rol": "usuario", "contenido": [
                    {"tipo": "texto", "texto": "Respondé solo OK."}]}], [])
                emitir(f"✓ Conectó: el modelo respondió «{r.texto.strip()[:40]}».")
            except Exception as e:  # noqa: BLE001 — ErrorProveedor y cualquier falla rara se muestran igual
                emitir(f"✗ {para_mostrar(str(e))}\t{detalle(str(e))}")

        threading.Thread(target=probar, daemon=True, name="probar_conexion").start()

    def _conexion_probada(self, texto):
        self.b_probar.setEnabled(True)
        texto, _tab, tecnico = texto.partition("\t")        # B-2618: el detalle, al pasar el mouse
        self.resultado_conexion.setText(texto)
        if tecnico:
            self.resultado_conexion.setToolTip(tecnico)
        temas.poner_rol(self.resultado_conexion, "ok" if texto.startswith("✓") else "error")

    def _tema_cambiado(self, *_):
        if self._sincronizando:
            return
        clave = self.controles["general/tema"].currentData()
        if clave.startswith(temas.PREFIJO_USUARIO):
            try:
                datos = espacio.cargar_archivo(self._ruta_tema(clave))
                if "preferencias" in datos:
                    cambios = espacio.leer_apariencia(datos)
                    cambios["general/tema"] = clave
                    if self._antes_del_propio is None:
                        self._antes_del_propio = {k: self.prefs[k] for k in espacio.APARIENCIA}
                    self._poner_apariencia(cambios)
                    return
            except (OSError, ErrorAPI):
                self._recargar_temas(self.prefs["general/tema"])
                self._mostrar_aviso_tema(self.tema_actual(), "⚠ No se pudo leer el tema.")
                return
        if self._antes_del_propio is not None:
            cambios, self._antes_del_propio = self._antes_del_propio, None
            self._poner_apariencia({**cambios, "general/tema": clave})
            return
        self._mostrar_aviso_tema(clave)
        self.tema_elegido.emit(clave)              # la ventana aplica el tema en el acto: lo que sigue ya lo ve
        self._refrescar_muestras()

    def _mostrar_aviso_tema(self, clave, extra=""):
        """Texto bajo las tarjetas: lo que no cierra del tema elegido (contraste, archivos ignorados) y `extra`."""
        tema, avisos = temas.resolver(clave)
        self.guardar_cambios.setEnabled(tema["usuario"] and clave == tema["clave"])
        self.guardar_cambios.setToolTip("Actualiza el tema que guardaste." if self.guardar_cambios.isEnabled()
                                        else "Primero guardá una copia con «Guardar como nuevo».")
        self.volver.setEnabled(bool(self._predeterminado))
        partes = [extra] if extra else ["Se aplica al instante, sin reiniciar."]
        bajos = temas.contraste_bajo(tema["colores"])
        if bajos:
            partes.append("⚠ Algunos textos de este tema se leen mal sobre su fondo.")
        partes += [f"⚠ {a}" for a in avisos]
        self.aviso_tema.setText("\n".join(partes))
        self.aviso_tema.setToolTip("\n".join(f"{t} sobre {f}: {r:.1f}:1 (mínimo {temas.MIN_CONTRASTE}:1)"
                                             for t, f, r in bajos))

    def _abrir_carpeta_temas(self):
        carpeta = temas.carpeta_temas(crear=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(carpeta)))
        return carpeta

    def _exportar_plantilla(self):
        combo = self.controles["general/tema"]
        clave = combo.currentData()
        try:
            ruta = temas.exportar_plantilla(temas.ruta_plantilla_nueva(temas.carpeta_temas(crear=True)), clave)
        except OSError as e:
            self._mostrar_aviso_tema(clave, f"⚠ No se pudo guardar la plantilla: {e.strerror or e}")
            return None
        self._recargar_temas(clave)
        self._mostrar_aviso_tema(clave, f"Plantilla guardada: {ruta}. Editala y reabrí Preferencias para elegirla.")
        return ruta

    def _recargar_temas(self, clave):
        """El combo y las tarjetas incluyen los temas de la carpeta y dejan elegido `clave` (sin disparar la vista previa)."""
        combo = self.controles["general/tema"]
        combo.blockSignals(True)
        nuevo = _combo_temas(clave)
        combo.clear()
        for i in range(nuevo.count()):
            combo.addItem(nuevo.itemText(i), nuevo.itemData(i))
        combo.setCurrentIndex(max(combo.findData(clave), 0))
        combo.blockSignals(False)
        self.selector_temas.recargar()

    # ------------------------------------------------------------ espacio de trabajo (P-397)
    def _acciones_espacio(self):
        caja = QVBoxLayout()
        exportar = QPushButton("Exportar espacio de trabajo…")
        exportar.setToolTip("Guarda en un archivo tu tema, fuente y colores, cinta, herramientas ocultas y atajos, para "
                            "llevarlos a otra PC o pasárselos a otra persona.")
        exportar.clicked.connect(lambda: self._exportar_espacio())
        importar = QPushButton("Importar espacio de trabajo…")
        importar.setToolTip("Reemplaza tu tema, fuente y colores, cinta, herramientas ocultas y atajos por los de un "
                            "archivo exportado.")
        importar.clicked.connect(lambda: self._importar_espacio())
        self.aviso_espacio = QLabel(wordWrap=True, objectName="aviso_espacio")
        temas.poner_rol(self.aviso_espacio, "tenue")
        for w in (exportar, importar):
            caja.addWidget(w, 0, Qt.AlignLeft)
        caja.addWidget(self.aviso_espacio)
        self.b_exportar_espacio, self.b_importar_espacio = exportar, importar
        return caja

    def _exportar_espacio(self, ruta=None):
        if ruta is None:
            ruta, _ = QFileDialog.getSaveFileName(self, "Exportar espacio de trabajo", "espacio_de_trabajo.json",
                                                  "Espacio de trabajo (*.json)")
        if not ruta or not self._aplicar():          # lo que está en pantalla es lo que se exporta
            return None
        try:
            texto = json.dumps(espacio.exportar(self.prefs.q), ensure_ascii=False, indent=2, sort_keys=True)
            Path(ruta).write_text(texto, encoding="utf-8")
        except OSError as e:
            self.aviso_espacio.setText(f"⚠ No se pudo guardar: {e.strerror or e}")
            return None
        self.aviso_espacio.setText(f"✓ Guardado: {ruta}")
        return ruta

    def _importar_espacio(self, ruta=None):
        if ruta is None:
            ruta, _ = QFileDialog.getOpenFileName(self, "Importar espacio de trabajo", "", "Espacio de trabajo (*.json)")
        if not ruta:
            return None
        try:
            cambios, avisos, propio = espacio.leer(espacio.cargar_archivo(Path(ruta)))
            espacio.aplicar(self.prefs.q, cambios, propio)
        except (ErrorAPI, OSError) as e:
            self.aviso_espacio.setText(f"⚠ {getattr(e, 'mensaje', None) or e.strerror or e}")
            return None
        if propio and "general/tema" in self.controles:
            self._recargar_temas(self.prefs["general/tema"])
        self._cargar()
        self.b_aplicar.setEnabled(False)
        self.aplicado.emit()
        self._recordar_confirmados()
        self.aviso_espacio.setText("\n".join(["✓ Espacio de trabajo aplicado.", *[f"⚠ {a}" for a in avisos]]))
        return cambios

    def _ir(self, item, _anterior=None):
        if item is None:
            return
        indice, descripcion = item.data(0, Qt.UserRole)
        self._armar(indice)
        if item.childCount() and not PAGINAS[indice][4]:
            item = item.child(0)                         # "Unidades por defecto" → su única subpágina
            indice, descripcion = item.data(0, Qt.UserRole)
            self._armar(indice)
        self.pila.currentWidget().setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.pila.setCurrentIndex(indice)
        self.pila.currentWidget().setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
        self.desplazador.verticalScrollBar().setValue(0)
        self.aviso_apariencia.setVisible(bool(self.aviso_apariencia.text()) and item.parent() is self._items["apariencia"])
        self.cabecera.setText(descripcion)
        if item is self._items.get("registro"):
            self._refrescar_estado_registro()
        if item is self._items["asistente"]:
            self._pedir_modelos()

    def _hay_invalidos(self):
        """Un campo numérico fuera de rango bloquea guardar: Aplicar queda apagado."""
        return any(isinstance(c, (CampoNumero, PaginaAtajos, PaginaCinta)) and not c.valido() for c in self.controles.values())

    def _cambio(self, *_):
        if self._sincronizando:
            return
        if self.seccion_mas is not None and "asistente/instrucciones" in dict.keys(self.controles):
            self._resumir_mas()
        for c in self.controles.values():
            if isinstance(c, CampoNumero):
                c._validar()                       # una regla cruzada (capturas ≤ total) se ve al instante
        invalido = self._hay_invalidos()
        self.b_aplicar.setEnabled(not invalido)
        self.b_aplicar.setToolTip(self._motivo_invalido() if invalido else "Todavía no cambiaste nada.")

    def _motivo_invalido(self):
        """Por qué no se puede guardar, en el mismo texto para Aplicar (globo) y Aceptar (aviso)."""
        pagina = self.controles.get("atajos/teclas")
        if isinstance(pagina, PaginaAtajos) and not pagina.valido():
            return pagina.motivo()
        return "Hay campos en rojo: el rango está en su aviso."

    # ------------------------------------------------------------ gráficos (al instante)
    def _poner(self, clave, valor):
        c = self.controles[clave]
        if isinstance(c, QComboBox):
            i = c.findData(valor)
            if i < 0:                               # un valor que la lista no tiene (p. ej. fuente no instalada)
                c.addItem(f"{valor} %" if clave == "boceto/tamano_cotas_pct" else
                          ENTORNOS.get(valor, (str(valor),))[0] if clave == "vista/entorno" else str(valor), valor)
                i = c.count() - 1
            c.setCurrentIndex(i)
        elif isinstance(c, CampoNumero):
            c.setText(str(valor))
        elif isinstance(c, (QSlider, QSpinBox, QDoubleSpinBox)):
            c.setValue(valor)
        elif isinstance(c, (CampoColor, CampoColorLienzo)):
            c.setValue(valor)
        else:
            c.setChecked(bool(valor))

    def _grafico_cambiado(self, clave):
        """Elegir un valor predefinido pone sus valores en los demás controles; tocar uno de esos controles pasa a
        «Personalizar» (como Fusion). Después se escribe todo y la vista lo muestra en el acto."""
        if self._sincronizando:
            return
        self._sincronizando = True
        try:
            valores = self._valores()
            preset = valores.get("graficos/preset", self.prefs["graficos/preset"])
            if clave == "graficos/preset" and preset in PRESETS:
                valores.update(PRESETS[preset])
            elif preset in PRESETS and clave in PRESETS[preset] and valores[clave] != PRESETS[preset][clave]:
                valores["graficos/preset"] = "personalizar"
            for k in valores.keys() & CLAVES_GRAFICOS:
                if k in self.controles:
                    self._poner(k, valores[k])
                if self.prefs[k] != valores[k]:
                    self.prefs[k] = valores[k]
        finally:
            self._sincronizando = False
        if "vista_3d" in self.paginas_visuales:
            self.paginas_visuales["vista_3d"].mini.update()
        self.graficos_cambiados.emit()

    def _asas_cambiado(self, *_):
        """Asas y superposiciones al instante: se escribe lo de la página y el visor lo muestra en el acto."""
        if self._sincronizando:
            return
        valores = self._valores()
        for k in CLAVES_ASAS:
            self.prefs[k] = valores[k]
        estilo_asas.aplicar(self.prefs)
        self.pagina_asas.refrescar()                 # la vista previa de la página, al instante
        self._cambio()
        self.asas_cambiadas.emit()

    def _restablecer_asas(self):
        self._sincronizando = True
        try:
            for k in CLAVES_ASAS:
                self._poner(k, DEFECTOS[k])
        finally:
            self._sincronizando = False
        self.pagina_asas.sincronizar_globales()
        self._asas_cambiado()
        self.b_aplicar.setEnabled(True)

    def _colores_cambiado(self, *_):
        """Colores del boceto y el lienzo al instante: se escriben en prefs y el lienzo los muestra en el acto."""
        if self._sincronizando:
            return
        valores = self._valores()
        for k in valores.keys() & CLAVES_LIENZO:
            if self.prefs[k] != valores[k]:
                self.prefs[k] = valores[k]
        colores_boceto.aplicar(self.prefs)
        self._refrescar_muestras()
        self.colores_cambiados.emit()

    def _poner_apariencia(self, cambios):
        """Una sola actualización, también si todavía no se visitó ninguna de las otras páginas."""
        preset = self.prefs["graficos/preset"]
        if any(k in cambios and cambios[k] != v for k, v in PRESETS.get(preset, {}).items()):
            cambios = {**cambios, "graficos/preset": "personalizar"}
        self._sincronizando = True
        try:
            for k, v in cambios.items():
                if k != "general/tema" and self.prefs[k] != v:
                    self.prefs[k] = v
                if k in self.controles:
                    self._poner(k, v)
        finally:
            self._sincronizando = False
        estilo_asas.aplicar(self.prefs)
        colores_boceto.aplicar(self.prefs)
        if hasattr(self, "pagina_asas"):
            self.pagina_asas.sincronizar_globales()
            self.pagina_asas.refrescar()
        self._cambio()
        self._refrescar_muestras()
        self._mostrar_aviso_tema(self.tema_actual())
        self.graficos_cambiados.emit()
        self.tema_elegido.emit(self.tema_actual())
        self.colores_cambiados.emit()
        self.asas_cambiadas.emit()

    def _datos_apariencia(self):
        valores = {k: self.prefs[k] for k in espacio.APARIENCIA}
        return espacio.exportar_apariencia({**valores, "general/tema": self.tema_actual()})

    @staticmethod
    def _ruta_tema(clave):
        # Solo se admiten archivos de la lista local, nunca rutas recibidas en un JSON.
        if clave not in temas.temas_usuario()[0]:
            raise OSError("No se encontró el tema.")
        return temas.carpeta_temas() / (clave.removeprefix(temas.PREFIJO_USUARIO) + ".json")

    @staticmethod
    def _escribir_json(ruta, datos):
        archivo = QSaveFile(str(ruta))
        contenido = json.dumps(datos, ensure_ascii=False, indent=2).encode("utf-8")
        if (len(contenido) > espacio.TOPE_BYTES or not archivo.open(QIODevice.WriteOnly)
                or archivo.write(contenido) != len(contenido) or not archivo.commit()):
            raise OSError(archivo.errorString())

    def _guardar_tema(self, nombre=None, actualizar=False):
        clave = self.tema_actual()
        tema = temas.resolver(clave)[0]
        try:
            if actualizar:
                ruta, nombre = self._ruta_tema(clave), tema["nombre"]
            else:
                if nombre is None:
                    nombre, ok = QInputDialog.getText(self, "Guardar como nuevo", "Nombre del tema")
                    if not ok:
                        return
                nombre = nombre.strip()
                if not nombre or len(nombre) > 60:
                    self._mostrar_aviso_tema(clave, "⚠ Escribí un nombre de 1 a 60 letras.")
                    return
                ruta = temas.ruta_plantilla_nueva(temas.carpeta_temas(crear=True))
            datos = self._datos_apariencia()
            self._escribir_json(ruta, {"nombre": nombre, "base": tema.get("base", temas.DEFECTO),
                                      "colores": tema["colores"], "preferencias": datos["preferencias"]})
        except (ErrorAPI, OSError):
            self._mostrar_aviso_tema(clave, "⚠ No se pudo guardar el tema.")
            return
        nueva = temas.PREFIJO_USUARIO + ruta.stem
        self._recargar_temas(nueva)
        self._cambio()
        self.tema_elegido.emit(nueva)
        self._mostrar_aviso_tema(nueva, f"Guardado: {nombre}")
        return ruta

    def _hacer_predeterminado(self):
        try:
            self._predeterminado = json.dumps(self._datos_apariencia())
        except ErrorAPI:
            self._mostrar_aviso_tema(self.tema_actual(), "⚠ Revisá los valores de tu apariencia.")
            return
        self._cambio()
        self._mostrar_aviso_tema(self.tema_actual(), "Al aceptar, esta será tu apariencia al abrir OmniCAD.")

    def _volver_predeterminado(self):
        try:
            self._poner_apariencia(espacio.leer_apariencia(json.loads(self._predeterminado)))
        except (ErrorAPI, ValueError, RecursionError):
            self._mostrar_aviso_tema(self.tema_actual(), "⚠ No se pudo leer la apariencia predeterminada.")

    def _guardar_config_json(self, ruta=None):
        if ruta is None:
            ruta, _ = QFileDialog.getSaveFileName(self, "Exportar apariencia", "apariencia.json", "Apariencia (*.json)")
        if ruta:
            try:
                self._escribir_json(ruta, self._datos_apariencia())
            except (ErrorAPI, OSError):
                self._mostrar_aviso_tema(self.tema_actual(), "⚠ No se pudo guardar la apariencia.")
                return
            self._mostrar_aviso_tema(self.tema_actual(), "Apariencia exportada.")
            return ruta

    def _cargar_config_json(self, ruta=None):
        if ruta is None:
            ruta, _ = QFileDialog.getOpenFileName(self, "Importar apariencia", "", "Apariencia (*.json)")
        if ruta:
            try:
                cambios = espacio.leer_apariencia(espacio.cargar_archivo(Path(ruta)))
            except (ErrorAPI, OSError):
                self._mostrar_aviso_tema(self.tema_actual(), "⚠ El archivo no contiene una apariencia válida.")
                return
            self._poner_apariencia(cambios)
            self._mostrar_aviso_tema(self.tema_actual(), "Apariencia importada. Aceptá para conservarla.")
            return cambios

    def _recordar_confirmados(self):
        self._originales = {k: self.prefs[k] for k in (*CLAVES_GRAFICOS, *CLAVES_APARIENCIA,
                                                       *CLAVES_ASAS, *CLAVES_LIENZO)}

    def mostrar_espera(self, visible):
        """Barra «Aplicando…» del pie. Al mostrarla tiene red de seguridad: si nadie la oculta en 5 s, se va sola."""
        self.espera.setVisible(visible)
        if visible:
            QTimer.singleShot(5000, self, lambda: self.mostrar_espera(False))

    def _deshacer_restablecer(self):
        q = self.prefs.q
        q.clear()
        for k, v in self._copia_restablecer.items():
            q.setValue(k, v)
        self._copia_restablecer = None
        temas.configurar_lienzo(self.prefs)
        colores_boceto.aplicar(self.prefs)
        estilo_asas.aplicar(self.prefs)
        for aviso in (self.colores_cambiados, self.asas_cambiadas, self.graficos_cambiados, self.apariencia_cambiada):
            aviso.emit()
        self.tema_elegido.emit(self.prefs["general/tema"])

    def reject(self):
        if self._copia_restablecer is not None:
            self._deshacer_restablecer()
        cambiadas = {k for k, v in self._originales.items() if self.prefs[k] != v}
        for k in cambiadas:
            self.prefs[k] = self._originales[k]
        colores_boceto.aplicar(self.prefs)
        estilo_asas.aplicar(self.prefs)
        for claves, aviso in ((CLAVES_LIENZO, self.colores_cambiados), (CLAVES_ASAS, self.asas_cambiadas),
                              (CLAVES_GRAFICOS, self.graficos_cambiados), (CLAVES_APARIENCIA, self.apariencia_cambiada)):
            if cambiadas.intersection(claves):
                aviso.emit()
        super().reject()

    def valores(self):
        self._armar_todas()
        return self._valores()

    def _valores(self):
        """Los valores de los controles ya armados (los de las páginas sin armar siguen siendo los de `prefs`)."""
        salida = {}
        for clave, c in self.controles.items():
            if isinstance(c, QComboBox) and c.isEditable():   # lo escrito; «de fábrica: …» es vacío
                texto = c.currentText().strip()
                salida[clave] = c.itemData(c.findText(texto)) if c.findText(texto) >= 0 else texto
            elif isinstance(c, QComboBox):
                salida[clave] = c.currentData()
            elif isinstance(c, QCheckBox):
                salida[clave] = c.isChecked()
            elif isinstance(c, CampoNumero):
                salida[clave] = c.valor()
            elif isinstance(c, QLineEdit):
                salida[clave] = c.text().strip()
            elif isinstance(c, CampoInstrucciones):
                salida[clave] = c.texto()
            elif isinstance(c, (PaginaAtajos, PaginaCinta)):
                salida[clave] = c.value()
            else:
                salida[clave] = c.value()
        if "asistente/variante" in salida:          # B-1049: lo que cada proveedor tiene elegido
            elegidos = {**self._elegidos, salida["asistente/proveedor"]: (salida["asistente/modelo"],
                                                                         salida["asistente/variante"])}
            for p in config_asistente.PROVEEDORES:
                modelo, esfuerzo = elegidos.get(p) or (self.prefs[f"asistente/modelo_{p}"],
                                                        self.prefs[f"asistente/variante_{p}"])
                salida[f"asistente/modelo_{p}"], salida[f"asistente/variante_{p}"] = modelo, esfuerzo
        return salida

    def _cargar(self):
        """Una importación o un restablecimiento no debe disparar previas a medio cargar."""
        self._sincronizando = True
        try:
            self._cargar_controles()
        finally:
            self._sincronizando = False
        self._antes_del_propio = None
        colores_boceto.aplicar(self.prefs)
        estilo_asas.aplicar(self.prefs)
        if hasattr(self, "pagina_asas"):
            self.pagina_asas.sincronizar_globales()
            self.pagina_asas.refrescar()
        if "general/tema" in self.controles:
            self._mostrar_aviso_tema(self.tema_actual())
            self.tema_elegido.emit(self.tema_actual())
        self._refrescar_muestras()

    def _cargar_controles(self):
        for clave, c in self.controles.items():
            valor = self.prefs[clave]
            if isinstance(c, QComboBox) and c.isEditable():
                c.setEditText(valor)
            elif clave in espacio.APARIENCIA or clave == "vista/entorno":     # una luz que la lista no tiene sigue
                self._poner(clave, valor)
            elif isinstance(c, QComboBox):
                c.setCurrentIndex(max(c.findData(valor), 0))
            elif isinstance(c, QCheckBox):
                c.setChecked(bool(valor))
            elif isinstance(c, CampoNumero):
                c.setText(str(valor))
            elif isinstance(c, QLineEdit):
                c.setText(valor)
            elif isinstance(c, CampoInstrucciones):
                c.setPlainText(valor)
            elif isinstance(c, (PaginaAtajos, PaginaCinta, CatalogoCinta)):
                c.setValue(valor)
            elif isinstance(c, QDoubleSpinBox):
                c.setValue(float(valor))
            else:
                c.setValue(int(valor))

    def _aplicar(self):
        if self._hay_invalidos():
            QMessageBox.warning(self, "No se guardó nada", f"{self._motivo_invalido()} No se guardó nada.")
            return False
        for clave, valor in self._valores().items():
            self.prefs[clave] = valor
        if self._predeterminado:
            self.prefs.q.setValue("apariencia/predeterminada", self._predeterminado)
        else:
            self.prefs.q.remove("apariencia/predeterminada")
        self.b_aplicar.setEnabled(False)
        self._copia_restablecer = None
        self.aplicado.emit()
        self._recordar_confirmados()
        self._refrescar_estado_registro()
        return True

    def _aceptar(self):
        if self._aplicar():
            self.accept()

    def _confirmar_restablecer(self):
        if QMessageBox.question(self, "Restablecer todo",
                                "Se llevan a fábrica todas tus preferencias, atajos y cinta. Lo ves ahora, pero "
                                "no vale hasta Aplicar o Aceptar; con Cancelar todo vuelve como estaba. ¿Continuar?",
                                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes:
            self._restablecer()

    def _restablecer(self):
        """Borrador (B-1173): se ve el cambio, pero Cancelar recupera TODO lo anterior (copia completa)."""
        if self._copia_restablecer is None:
            q = self.prefs.q
            self._copia_restablecer = {k: q.value(k) for k in q.allKeys()}
        self.prefs.restablecer()
        self._predeterminado = ""
        self._antes_del_propio = None
        self._elegidos.clear()
        self._esfuerzo_deseado = self.prefs["asistente/variante"]
        self._cargar()
        self.b_aplicar.setEnabled(True)
