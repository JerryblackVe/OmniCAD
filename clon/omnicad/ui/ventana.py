# -*- coding: utf-8 -*-
"""
Ventana principal de OmniCAD.

Disposición copiada de las capturas de Fusion 360 que pasó el usuario:
  - columna izquierda: panel de datos ("Mis datos recientes");
  - arriba: barra de la aplicación (datos, archivo, guardar, deshacer/rehacer, pestaña del documento,
    ayuda y preferencias) y la cinta con pestañas y grupos desplegables;
  - centro: lienzo 3D oscuro con el navegador flotante, el ViewCube y la barra de navegación;
  - abajo: el timeline paramétrico.
Los bocetos se dibujan DENTRO de la vista 3D, como en Fusion: "Crear boceto" pide elegir un plano de
origen, un plano de construcción o una cara plana; la cámara mira ese plano, aparece la pestaña
BOCETO y la paleta de boceto, y "Terminar boceto" guarda el paso en el timeline. Al editar un boceto
se muestra el modelo como estaba en ese punto del timeline.
Esta capa no hace geometría: arma operaciones con los diálogos y se las pasa al Documento.
"""
import functools
import gc
import logging
import tempfile
import threading
import time
from collections import Counter
from pathlib import Path

import numpy as np
from shiboken6 import isValid

from PySide6.QtCore import QEvent, QObject, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QActionGroup, QCursor, QGuiApplication, QIcon, QInputEvent, QKeySequence, QPixmap
from PySide6.QtWidgets import (QAbstractButton, QApplication, QDialog, QFileDialog, QHBoxLayout, QInputDialog, QMainWindow, QMenu,
                               QMessageBox, QStackedWidget, QToolButton, QTreeWidget, QVBoxLayout, QWidget)

from .. import (NOMBRE_APP, RECURSOS, VERSION, deshabilitado, sdk, sdk_comandos_nativos, sdk_fabrica, sdk_formatos_archivo,
                sdk_interfaz, sdk_vista)
from ..ejemplo import crear_documento_ejemplo
from .. import informes_error
from ..api import cinta_personal
from ..api.nombres_simples import DESPUES, nombre_simple
from . import navegador_boceto
from . import vista_plugins
from .aviso_version import AvisoVersion
from .entrada_plugins import EntradaPlugins
from .mas_comando import FiltroMas, _normal, leer_barra, leer_teclas
from .panel_plugins import BarrasPlugins
from .sugerencias import TiraSugerencias, comandos_sugeridos, filas_clic_derecho, tipos_de_seleccion
from ..io_archivos import abrir_externo, proyecto, puente_fusion
from ..io_archivos import exportar as ex
from ..nucleo import aislado
from ..nucleo import geometria as geo
from ..nucleo import render_cpu as rc
from ..nucleo.analisis import colores_grupos_malla
from ..nucleo.malla import caja_columnas
from ..restricciones import Boceto
from ..timeline import entidades as ent
from ..timeline.aspectos_doc import colores_componentes
from ..timeline import capas_boceto
from ..timeline.documento import CalculoDiferido, Documento, ErrorDocumento
from ..timeline.operaciones import OpBoceto, OpCongelada, OpImportarSTEP, OpQuitada, propiedades_cuerpo
from ..timeline.ops_ensamblar import familia
from ..timeline.ops_insertar import calcomanias_vigentes
from . import basura, colores_boceto, dialogos_formato, estilo_asas, formato, temas
from .medidas import NOMBRES as _NOMBRES_ENTIDAD
from .arrastre_componente import ArrastreComponente
from .avisos import AvisoFlotante
from .cinta import Cinta
from .comando import ContextoComando, PanelComando, hits_al_dia
from .formulario import un_renglon
from .guardar_archivo import confirmar_reemplazo, pedir_ruta
from .comandos import CATALOGO, comando_para
from .dialogo_parametros import DialogoParametros
from .dialogos import DialogoIncrementos, DialogoRecuperados, DialogoRejilla
from .iconos import DIBUJOS, icono
from .modo_boceto import ModoBoceto
from .navegador import ORIGEN, Navegador
from .panel_datos import PanelDatos
from .pantalla_inicio import PantallaInicio
from .panel_timeline import PanelTimeline
from .pestanas_documentos import LADO_MINIATURA, Pestana, PestanasDocumentos, misma_ruta
from .preferencias import DETALLES, EFECTOS, PERFILES, PRESETS, DialogoPreferencias, Preferencias
from . import menu_vista
from .barra_vista import BarraNavegacion, crear_acciones as crear_acciones_vista
from .superposiciones import AreaVisor
from .visor3d import ENTORNOS, ESTILOS, Visor3D, es_malla

log = logging.getLogger(__name__)
FILTRO_PROYECTO = "Proyectos OmniCAD (*.omnicad *.fclone)"     # .fclone: proyectos del nombre anterior
# Archivo › Abrir: además del proyecto, los formatos que Fusion abre con «Abrir desde mi equipo».
FILTRO_ABRIR = ";;".join([     # sin los formatos de plugin: el diálogo usa filtro_abrir()
    "Todos los archivos que se pueden abrir (*.omnicad *.fclone *.f3d *.f3z *.step *.stp *.iges *.igs *.stl *.obj "
    "*.3mf *.ply *.dxf *.brep *.brp)", FILTRO_PROYECTO, "Fusion 360 (*.f3d *.f3z)", "STEP (*.step *.stp)",
    "IGES (*.iges *.igs)", "Mallas (*.stl *.obj *.3mf *.ply)", "DXF (*.dxf)", "BREP de OpenCascade (*.brep *.brp)"])


def filtro_de_plugins():
    """Los formatos de plugin que se abren e insertan, como filtros de un diálogo de archivo."""
    etiquetas = sdk_formatos_archivo.etiquetas("importar")
    return [f"{nombre} (*{ext})" for ext, nombre in etiquetas.items()]


def filtro_abrir():
    """FILTRO_ABRIR con los formatos de plugin, también dentro de «Todos los archivos que se pueden abrir»."""
    extras = "".join(f" *{ext}" for ext in sdk_formatos_archivo.etiquetas("importar"))
    todos, resto = FILTRO_ABRIR.split(";;", 1)
    return ";;".join([todos[:-1] + extras + ")", resto, *filtro_de_plugins()])
# P-256: lo único que desde Inicio no vuelve antes al diseño (no lo toca, o ya lleva a su pestaña al hacer algo).
LIBRES_EN_INICIO = frozenset(("nuevo", "abrir", "recuperados", "ejemplo", "salir", "preferencias", "panel_datos",
                             "acerca", "reportar", "plugins", "pestana_siguiente", "pestana_anterior", "pantalla_completa"))
VISIBILIDAD_INICIAL = {"todo": True, "origen": False, "planos": True, "cuerpos": True, "bocetos": True,
                       "calcomanias": True}
CLAVES_VISIBILIDAD = ("planos_origen", "ejes_origen", "punto_origen", "planos_usuario", "bocetos",
                      "nombres_planos_construccion", "nombres_planos_origen")
NOMBRES_TECLAS = (("Ctrl", "Control"), ("Shift", "Mayúsculas"), ("Del", "Suprimir"), ("Space", "Espacio"))


# Lo que se puede elegir con un clic sin comando abierto (Fusion: caras, aristas, vértices, perfiles…).
FILTRO_SELECCION = {"vertice", "arista", "cara", "cuerpo", "perfil", "curva_boceto", "plano", "eje", "punto"}


def texto_atajo(secuencia):
    """'Ctrl+Shift+S' → 'Control+Mayúsculas+S', como lo escribe Fusion en sus menús."""
    texto = QKeySequence(secuencia).toString(QKeySequence.PortableText)
    for qt, es in NOMBRES_TECLAS:
        texto = texto.replace(qt, es)
    return texto


def cada_4_px(q):
    """Una polilínea en pantalla (K×2) con un punto cada 4 px o menos; sin un `linspace` por tramo (B-2614: 150 ms)."""
    d = np.diff(q, axis=0)
    n = (np.minimum(np.hypot(*d.T), 16000) // 4).astype(int) + 2
    i = np.repeat(np.arange(len(n)), n)
    t = (np.arange(len(i)) - (np.cumsum(n) - n)[i]) / (n - 1)[i]
    return q[i] + d[i] * t[:, None]


def dentro_del_poligono(puntos, poligono):
    """Qué puntos (N×2) caen dentro del polígono (M×2), con la regla par-impar (rayo hacia +x). Reemplaza a
    `matplotlib.path.Path.contains_points`: matplotlib no es una dependencia de OmniCAD (llegaba por vtk) y la app
    instalada no lo trae."""
    p = np.asarray(puntos, float).reshape(-1, 2)
    q = np.asarray(poligono, float).reshape(-1, 2)
    x, y = p[:, :1], p[:, 1:]
    x1, y1 = q[:, 0], q[:, 1]
    x2, y2 = np.roll(x1, -1), np.roll(y1, -1)
    cruza = (y1 > y) != (y2 > y)                    # el lado atraviesa la horizontal del punto
    with np.errstate(divide="ignore", invalid="ignore"):
        x_corte = x1 + (y - y1) * (x2 - x1) / (y2 - y1)
    return (cruza & (x < x_corte)).sum(axis=1) % 2 == 1


ICONOS_ANALISIS = {"seccion": "seccion", "cebra": "cebra", "mapa_entorno": "mapa_entorno", "desmoldeo": "angulo_desmoldeo",
                   "curvatura": "mapa_curvatura", "peine": "curvatura_peine", "isocurva": "isocurva",
                   "accesibilidad": "accesibilidad", "radio_minimo": "radio_minimo", "centro_masa": "centro_masa",
                   "desviacion": "mapa_desviacion"}


class _FiltroInfoHerramientas(QObject):
    """
    Preferencias → 'Mostrar información de herramientas' apagada: se tragan los tooltips de comandos, no los de pestañas.
    Se instala SOLO en botones y menús, y solo mientras la opción está apagada: un filtro Python
    sobre toda la aplicación interceptaba también los eventos del QOpenGLWidget y su
    initializeGL fallaba (glGetString → GL_INVALID_OPERATION, visto en la prueba de humo).
    """

    def eventFilter(self, obj, evento):
        # El nombre de una pestaña elidida es navegación, no ayuda de comandos.
        return evento.type() == QEvent.ToolTip and obj.objectName() != "pestana"


def pie_ayuda(tecla):
    """B-1181: el pie de los globos nombra la tecla que «Ayuda del comando» tiene ahora; sin tecla, no promete ninguna."""
    if not tecla:
        return ""
    return f"<br><br><i>Pulse {QKeySequence(tecla).toString()} para obtener más ayuda.</i>"


class _FiltroEspera(QObject):
    """Mientras un hijo calcula por la ventana (B-48), el teclado y el mouse no tocan el documento; Esc o el «Cancelar»
    del panel o de la barra de abajo dejan de esperar (B-418: un cálculo que no contesta no deja la ventana tomada). La
    cámara sí se mueve (P-173): rueda y arrastres de órbita, encuadre y zoom en el visor, sin elegir ni menú al soltar."""

    def __init__(self, ventana):
        super().__init__(ventana)
        self.ventana, self.cancelado = ventana, False

    def eventFilter(self, obj, evento):
        if not isinstance(evento, QInputEvent):
            return False
        t, ventana, visor = evento.type(), self.ventana, self.ventana.visor
        if ventana.entrada_plugins.guardar_en_espera(evento):
            return True
        if t in (QEvent.Wheel, QEvent.MouseButtonPress, QEvent.MouseButtonDblClick):
            if ventana.childAt(ventana.mapFromGlobal(evento.globalPosition().toPoint())) is visor and (t == QEvent.Wheel or (
                    evento.button() != Qt.LeftButton or visor.modo in (None, "orbita", "encuadre", "zoom"))
                    and visor.accion_raton(evento.button(), evento.modifiers())):
                return False
        elif t in (QEvent.MouseMove, QEvent.MouseButtonRelease) and visor._accion is not None:
            visor._presion = None           # al soltar no elige ni abre el menú: fue un arrastre de la cámara
            return False
        elif t == QEvent.ShortcutOverride:
            evento.accept()                 # aceptado, los atajos de la ventana (Supr, Ctrl+Z…) no se disparan
        elif t in (QEvent.KeyPress, QEvent.MouseButtonRelease):
            # P-259: Deshacer descarta el paso que se calcula (como Cancelar); Guardar guarda al terminar
            if t == QEvent.KeyPress:
                clave = QKeySequence(evento.keyCombination())
                accion = next((a for a in self._acciones() if a.shortcut() == clave), None)
            else:
                boton = ventana.childAt(ventana.mapFromGlobal(evento.globalPosition().toPoint()))
                accion = boton.defaultAction() if isinstance(boton, QToolButton) else None
            if accion is ventana.acciones.get("deshacer") and ventana.panel is not None:   # un deshacer aparte sigue
                self.cancelado = True
            elif accion is not None and accion is ventana.acciones.get("guardar"):
                ventana._guardar_al_terminar = True
                ventana.mensaje("Se guarda apenas termine el cálculo.", 5000)
        # el clic llega antes a la QWindow que al botón (y ahí se descarta): se mira qué hay bajo el puntero
        if t == QEvent.KeyPress and evento.key() == Qt.Key_Escape or t == QEvent.MouseButtonRelease and ventana.childAt(
                ventana.mapFromGlobal(evento.globalPosition().toPoint())) in (
                ventana.timeline.cancelar_espera, getattr(ventana.panel, "boton_cancelar", None)):
            self.cancelado = True
        return True

    def _acciones(self):
        return [a for a in (self.ventana.acciones.get(c) for c in ("deshacer", "guardar")) if a is not None]


def _mostrar_avance(espera):
    """FL-3c: la barra de un cálculo aparte muestra los pasos que lleva el trabajador; sin dato sigue en «ocupado»."""
    avance = aislado.avance()
    if avance and avance[0] < avance[1] and (espera.maximum(), espera.value()) != (avance[1], avance[0]):
        espera.setRange(0, avance[1])
        espera.setValue(avance[0])        # nunca el total: con él, QProgressDialog se cierra solo


def _clave_cara(forma, ref):
    import json
    return id(forma), json.dumps(ref, sort_keys=True, default=str)


def _malla_cara_pintada(ref, estado, forma):
    """(forma del cuerpo, vértices, normales) de una cara con aspecto propio; sin Qt (también corre en otro hilo)."""
    from ..nucleo import render_cpu as rc
    try:
        v, n = geo.teselar(ent.resolver(ref, estado).forma, rc.deflexion_para(forma))
        return forma, np.asarray(v, np.float32), np.asarray(n, np.float32)
    except Exception:  # noqa: BLE001 — una cara que se perdió (la geometría cambió) no se pinta
        return forma, None, None


def _mallas_caras_pintadas(doc, estado):
    """FL-3e: las de `VentanaPrincipal._malla_caras` para las caras pintadas de `estado`, armadas en el hilo de Abrir (en
    ABANICO EMILIA resolver y teselar sus caras trababa la ventana 1,2 s). Si algo falla, nada: la ventana las arma como antes."""
    from ..timeline import aspectos_doc
    try:
        return {_clave_cara(estado.cuerpos[cid].forma, ref):
                _malla_cara_pintada(ref, estado, estado.cuerpos[cid].forma)
                for cid, ref, _rgb in aspectos_doc.caras_con_aspecto(doc, estado)}
    except Exception:  # noqa: BLE001 — caché: cae al camino normal
        return {}


class _EspacioEnBotones(QObject):
    """B-420: con el foco en un botón o una casilla, la barra espaciadora es del botón (marcar, pulsar) y no del atajo global
    «Boceto sobre la cara elegida» / «Repetir». Un botón no acepta solo ese `ShortcutOverride`; se instala solo en el botón que
    recibe el foco (un filtro sobre toda la aplicación rompió el GL, ver `_FiltroInfoHerramientas`)."""

    def eventFilter(self, obj, evento):
        if evento.type() == QEvent.ShortcutOverride and evento.key() == Qt.Key_Space and not evento.modifiers():
            evento.accept()
        return False


def imagen_ayuda(clave):
    """HTML de la imagen «antes → después» del comando (`scripts/ayuda_imagenes.py`), o "" si no tiene."""
    ruta = RECURSOS / "ayuda" / f"{clave}.png"
    return f"<br><img src='{ruta.as_uri()}'>" if ruta.exists() else ""


class _FiltroAyuda(QObject):
    """Ctrl+/ sobre un comando de un menú abierto muestra su ayuda (los menús abiertos se quedan con el teclado,
    así que el atajo de la ventana no llega)."""

    def __init__(self, ventana):
        super().__init__(ventana)
        self.ventana = ventana

    def eventFilter(self, obj, evento):
        if (evento.type() == QEvent.KeyPress and isinstance(obj, QMenu) and obj.activeAction()
                and self._es_tecla_ayuda(evento)):
            self.ventana.ayuda_comando(obj.activeAction())
            return True
        return False

    def _es_tecla_ayuda(self, evento):
        """B-1181: la tecla que tiene ahora «Ayuda del comando» (reasignada o sin tecla); Mayús y el teclado numérico no cuentan."""
        tecla = self.ventana.acciones["ayuda_comando"].shortcut()
        if tecla.isEmpty():
            return False
        c = tecla[0]
        teclas = (c.key(), Qt.Key_division) if c.key() == Qt.Key_Slash else (c.key(),)
        ruido = Qt.ShiftModifier | Qt.KeypadModifier
        return evento.key() in teclas and (evento.modifiers() & ~ruido) == (c.keyboardModifiers() & ~ruido)


def _previa_aparte():
    from . import comando             # se lee al usarlo: los tests lo cambian con monkeypatch
    return comando.PREVIA_APARTE


def _precargar_scipy():
    """FL-8b: scipy se carga en un hilo aparte al abrir la ventana. Si no, la paga el hilo de la ventana la primera vez
    que se usa: el solver del primer boceto que se cierra (`least_squares`, 2,3 a 3,3 s en Windows) y la primera vista
    animada (`slerp`)."""
    import scipy.optimize  # noqa: F401
    import scipy.sparse.csgraph  # noqa: F401
    import scipy.spatial.transform  # noqa: F401
    # B-440: también fontTools y las tablas que lee el primer texto (~130 ms en el hilo de la ventana al salir del boceto)
    import fontTools.pens.boundsPen  # noqa: F401
    import fontTools.ttLib.tables.otTables  # noqa: F401
    from fontTools.ttLib.tables import G_P_O_S_, _c_m_a_p, _g_l_y_f, _h_m_t_x, _k_e_r_n  # noqa: F401


PLAZO_PREVIA_PREFERENCIAS_MS = 150     # FL-8: espera al último cambio de Preferencias antes de repintar la vista previa


def _casi_igual(a, b, tol=1e-9):
    """REN-10: dos recetas iguales salvo el ruido (1e-15 mm) que deja el solver al resolver otra vez un boceto intacto."""
    if isinstance(a, float) or isinstance(b, float):
        return isinstance(a, (int, float)) and isinstance(b, (int, float)) and abs(a - b) <= tol
    if isinstance(a, dict):
        return isinstance(b, dict) and a.keys() == b.keys() and all(_casi_igual(a[k], b[k], tol) for k in a)
    if isinstance(a, (list, tuple)):
        return isinstance(b, (list, tuple)) and len(a) == len(b) and all(_casi_igual(x, y, tol) for x, y in zip(a, b, strict=True))
    return a == b


def _plugins_activados():
    """Los plugins que cargan al arrancar: los `.whl` autorizados y los `.omplugin` autorizados con su tarjeta."""
    return {*sdk.autorizados(), *sdk_comandos_nativos.activos()}


class VentanaPrincipal(QMainWindow):
    _autoguardado_listo = Signal(object, object)    # (destino, error) desde el hilo del autoguardado
    _malla_guardada = Signal(object, int, object)    # (contexto, triángulos, error) desde el hilo de Guardar como malla
    inicio_mostrado = Signal()                      # P-255: la casa de las pestañas puso a la vista la pantalla Inicio
    capas_de_plugin = Signal()                      # SDK 1.14: un plugin cambió lo que dibuja en este documento

    def __init__(self, doc=None, prefs=None):
        super().__init__()
        basura.recoger_solo_en_el_hilo_de_qt()     # B-1057: antes que nada; puede haber hilos de una ventana anterior
        self._autoguardado_listo.connect(self._al_autoguardar)
        self._malla_guardada.connect(self._al_guardar_malla)
        self._guardando_malla = False
        self.resize(1600, 950)
        self._filtro_info = _FiltroInfoHerramientas(self)
        self.prefs = prefs or Preferencias()
        self.prefs.apariencia_inicial()
        self._tema_aplicado = None          # tokens del tema que ya están en la aplicación
        self._previa_pendiente = []         # FL-8: cambios de Preferencias por aplicar [(clave, función, args)]
        self._dlg_previa = None             # diálogo de Preferencias abierto: ahí vive la barra «Aplicando…»
        self._t_previa = QTimer(self, singleShot=True, interval=PLAZO_PREVIA_PREFERENCIAS_MS)
        self._t_previa.timeout.connect(self._aplicar_previa)
        self._avisos_tema = self.aplicar_tema()     # antes de crear los widgets: nacen con el estilo del tema
        QGuiApplication.styleHints().colorSchemeChanged.connect(self._al_cambiar_esquema)
        self.doc = None
        self._pestanas = []                 # P-255: [Pestana] en el orden de la barra; `_indice_doc` es la del documento a la vista
        self._indice_doc = 0
        self.dlg_parametros = None
        self.ocultos = set()
        self.vis = dict(VISIBILIDAD_INICIAL)
        self._camara_aplicada = None
        self._entorno_aplicado = None
        self._preset_aplicado = None
        self._asas_aplicadas = None         # P-149: las claves de estilo de asas ya aplicadas (para redibujar solo si cambian)
        self._lienzo_aplicado = None        # colores del boceto/lienzo ya aplicados (mismo criterio)
        self._perfil_aplicado = None        # «interfaz/perfil» que ya está en las preferencias
        self._eleccion = None               # "boceto" | "plano": qué se está eligiendo en la vista
        self.prefs_colores_componente = False   # INSPECCIONAR › Mostrar colores de componente (Mayús+N)
        self._analisis_perdidos = set()         # análisis que ya avisaron que perdieron su referencia (B-2345)
        self.prefs_grupos_caras = False         # INSPECCIONAR › Mostrar grupos de caras de malla (Mayús+F)
        self.panel = None                   # diálogo de comando abierto (PanelComando)
        self._guardar_al_terminar = False   # P-259: Ctrl+S mientras se calcula aparte
        self._mallas_aparte = None          # FL-3b: mallas hechas en el hilo de `_cambio_aparte`, mientras se aplican
        self._espera = _FiltroEspera(self)
        self._espacio_en_botones = _EspacioEnBotones(self)
        QApplication.instance().focusChanged.connect(self._foco_en_boton)
        self._autoguardado_fallo = None     # último error del autoguardado ya avisado en la barra
        self._previa_aspecto = {}           # lo que el panel Aspecto muestra sin haberlo aplicado: {"cuerpos": {id: rgb},
        self._malla_caras = {}              # "caras": [(id de cuerpo, referencia, rgb)]}; mallas de caras con aspecto propio
        self.caja = None                    # caja de herramientas (tecla S), se crea al primer uso
        self._estado_previa = None          # vista previa del comando abierto
        self._indice_boceto = None          # paso del boceto que se edita (vista "retrocedida")
        self._limpia = None                 # P-477: lo que había antes de la inspección limpia (None: no está activa)
        self.acciones = {}
        self._crear_acciones()
        self.modo_boceto = ModoBoceto(self)
        self.acciones.update(self.modo_boceto.acciones)
        self.modo_boceto.terminado.connect(self._boceto_terminado)

        self.visor = Visor3D()
        self.area = AreaVisor(self.visor)
        vista_plugins.escuchar(self)
        self.entrada_plugins = EntradaPlugins(self)      # mouse y teclado hacia los plugins (SDK 1.22)
        self.entrada_plugins.vigilar(self.visor)
        self.visor.arrastre = self.arrastre = ArrastreComponente(self)
        from .vectores_en_vista import VectoresEnVista
        self.vectores = VectoresEnVista(self)
        try:                                        # dónde dejó la persona los paneles de comando (vacío: el de siempre)
            derecha, arriba = self.prefs["vista/posicion_panel_comando"].split(",")
            self.area.posicion_panel = (int(derecha), int(arriba))
        except ValueError:
            pass
        self.area.al_mover_panel = self._guardar_posicion_panel
        self.area.viewcube.al_elegir_tamano = self._guardar_tamano_viewcube
        self.area.viewcube.al_elegir_camara = lambda clave: self.cambiar_vista("camara", clave)
        self.area.viewcube.al_guardar_vistas = self._guardar_vistas_viewcube
        self.area.viewcube.al_ajustar = lambda: self.acciones["ajustar"].trigger()
        self.navegador = Navegador()
        # B-756: seguir el fondo que se dibuja, no el entorno de iluminación guardado.
        self.navegador.arbol.entorno_oscuro = lambda: self.visor.config.fondo_oscuro()
        from . import acciones_navegador
        self.navegador.menu_elemento = lambda item: acciones_navegador.menu(self, item)
        self.navegador.menu_boceto = lambda item: navegador_boceto.menu(self, item)
        self.navegador.partes_boceto = lambda oid: navegador_boceto.partes(self, oid)
        self.navegador.filas_plugins = self._filas_plugins      # P-513: clic derecho de plugins (SDK 1.58)
        self.navegador.arbol.on_dejar_en_grupo = lambda o, d: navegador_boceto._mover_desde_arbol(self, o, d)
        self.navegador.arbol.on_dejar_cuerpos = lambda ids, g: acciones_navegador.mover_cuerpos(self, ids, g)
        self.area.anclar_arriba_izq(self.navegador)
        self.barra_nav = BarraNavegacion(self.visor, self)
        self.area.set_barra(self.barra_nav)
        self.area.menu_vista = self.menu_vista = menu_vista.MenuVista(self)          # P-645
        self.tira = TiraSugerencias(self.acciones)          # PL5: comandos sugeridos según lo elegido
        self.area.set_tira(self.tira)
        self.barras = BarrasPlugins(self.acciones)           # P-430: barras de botones de los plugins
        self.barras.cerrada.connect(lambda tipo: self._ver_barra(tipo, False))
        self.area.set_barras(self.barras)
        self.navegador.ojo.connect(self._ojo)
        self.navegador.seleccionado.connect(self._propiedades)
        self.navegador.seleccion_cambiada.connect(self._seleccion_desde_navegador)
        self.navegador.editar.connect(self.editar_operacion)
        self.navegador.vista_nueva.connect(self._vista_nueva)
        self.navegador.vista_ir.connect(self._vista_ir)
        self.navegador.vista_renombrar.connect(self._vista_renombrar)
        self.navegador.vista_borrar.connect(self._vista_borrar)
        self.navegador.accion.connect(self._accion_navegador)
        self.navegador.renombrado.connect(self._renombrar_desde_navegador)
        self.visor.plano_elegido.connect(self._plano_elegido)
        self.visor.cara_no_admitida.connect(
            lambda: self.area.mostrar_aviso("En esta cara curva todavía no se puede dibujar"))
        self.area.selector_plano.elegido.connect(self._plano_por_nombre)
        self.visor.eleccion_cancelada.connect(self._esc_eleccion)
        self.visor.eleccion_cancelada.connect(lambda: setattr(self, "_herramienta_pendiente", None))
        self.visor.entidad_elegida.connect(self._clic_en_vista)
        self.visor.clic_vacio.connect(lambda: self._seleccionar([]) if self.panel is None else None)
        self.visor.menu_contextual.connect(self._menu_vista)
        self.visor.aviso.connect(self._al_fallar_imagen)
        self.visor.gesto_radial.connect(self._gesto_radial)
        self.visor.seleccion_otra.connect(self._seleccion_otra)
        self._menu_radial = None
        self._herramienta_pendiente = None  # herramienta de boceto elegida en el menú radial antes del plano
        self.visor.seleccion_region.connect(self._seleccion_region)
        self.visor.entidad_pintada.connect(self._entidad_pintada)
        self.seleccion = []                 # lo elegido en la vista sin comando abierto (preselección)
        self._estado_seleccion = None       # B-2157: el modelo sobre el que se armó `seleccion`
        self._seleccion_avisada = ("", [])  # lo último dicho a los plugins («seleccion_cambiada»)
        self._ultimo_comando = None         # para «Repetir» del menú contextual
        self.visor.set_filtro(FILTRO_SELECCION)
        for grupo in ("caras", "aristas", "vertices", "cuerpos", "bocetos", "construccion"):
            self.acciones[f"filtro_{grupo}"].setChecked(True)

        self.timeline = PanelTimeline()
        self.timeline.filas_plugins = self._filas_plugins
        self.timeline.estado.setAlignment(Qt.AlignRight | Qt.AlignVCenter)   # el texto abraza el borde junto al engranaje
        self.timeline.estado.installEventFilter(self)
        # B-2340: sin segunda franja. Lo que Qt o un plugin mande a la barra de estado sale en la del Historial.
        self.statusBar().hide()
        self.statusBar().messageChanged.connect(lambda t: t and self.mensaje(t, 7000))
        self.timeline.editar.connect(self.editar_operacion)
        self.timeline.tocado.connect(lambda i: self.panel is not None and self.panel.comando.al_tocar_paso(self.panel, i))
        self.timeline.renombrar.connect(self._renombrar)
        self.timeline.suprimir.connect(lambda i, v: self._cambio_aparte(lambda: self.doc.suprimir(i, v)))    # B-900
        self.timeline.suprimir_varios.connect(self._suprimir_varios)
        self.timeline.configurar.connect(self._configurar_paso)
        self.timeline.buscar_ventana.connect(self._buscar_pasos_en_ventana)
        self.timeline.crear_conjunto.connect(self._crear_conjunto_de_pasos)
        # B-896: borrar pasos calcula aparte en otro hilo (FL-3b), como Supr
        self.timeline.eliminar.connect(lambda i: self._cambio_aparte(lambda: self.doc.eliminar(i)))
        self.timeline.eliminar_varios.connect(self._eliminar_varios)
        self.timeline.mover.connect(lambda i, n: self._cambio_aparte(lambda: self.doc.mover(i, n)))
        self.timeline.marcador.connect(lambda n: self._cambio_aparte(lambda: self.doc.mover_marcador(n)))
        self.timeline.buscar_navegador.connect(self.buscar_en_navegador)
        self.timeline.animar_union.connect(self.animar_union)
        self.timeline.color_componente_cambiado.connect(self._guardar_color_componente)
        # Carpetas del timeline y copiar/pegar pasos (SC9): una carpeta no es un paso, solo ordena la vista.
        self.timeline.agrupar.connect(lambda ids: self._intentar(lambda: self.doc.agrupar(ids)))
        self.timeline.desagrupar.connect(lambda i: self._intentar(lambda: self.doc.desagrupar(i)))
        self.timeline.plegar.connect(lambda i, p: self._intentar(lambda: self.doc.plegar_grupo(i, p)))
        self.timeline.renombrar_grupo.connect(
            lambda i, n: self._intentar(lambda: self.doc.renombrar_grupo(i, n)))
        self.timeline.pegar.connect(lambda r, u: self._cambio_aparte(lambda: self.doc.pegar(r, u)))
        self._crear_menu_unidades()

        self.panel_datos = PanelDatos(self.prefs)
        self.panel_datos.abrir.connect(self._abrir_reciente)
        self.panel_datos.cerrar.connect(lambda: self.acciones["panel_datos"].trigger())   # trigger, no setChecked: solo trigger emite triggered (B-289)
        self.cinta = Cinta(self.acciones, simple=self.prefs["interfaz/modo"] != "experto")
        self.cinta.cambio_personal.connect(self._guardar_cinta)
        self.cinta.aviso.connect(self.mensaje)
        self._espacios = {}                 # espacio de trabajo → su ventana (DIBUJO, RENDERIZAR, ANIMACIÓN)
        for nombre, clave in (("DIBUJO", "dibujo"), ("RENDERIZAR", "render"), ("ANIMACIÓN", "animacion")):
            a = self.cinta.acciones_espacio[nombre]
            if self._clase_espacio(clave) is not None:
                a.setEnabled(True)      # el tooltip de ayuda ya viene de la cinta para todos
                a.triggered.connect(lambda _=False, c=clave: self.abrir_espacio(c))

        derecha = QVBoxLayout()
        derecha.setContentsMargins(0, 0, 0, 0)
        derecha.setSpacing(0)
        derecha.addWidget(self._crear_barra_app())
        self.trabajo = QWidget()            # P-255: cinta, vista y timeline; la casa de las pestañas lo cambia por Inicio
        t = QVBoxLayout(self.trabajo)
        t.setContentsMargins(0, 0, 0, 0)
        t.setSpacing(0)
        t.addWidget(self.cinta)
        t.addWidget(self.area, 1)
        t.addWidget(self.timeline)
        self.pagina_inicio = QWidget(objectName="pagina_inicio")    # lugar de la pantalla Inicio: `_preparar_inicio`
        self.inicio = None
        QVBoxLayout(self.pagina_inicio).setContentsMargins(0, 0, 0, 0)
        self.paginas = QStackedWidget()
        self.paginas.addWidget(self.trabajo)
        self.paginas.addWidget(self.pagina_inicio)
        self._aviso_inicio = None
        self.paginas.currentChanged.connect(lambda _i: self._avisos_al_diseno())
        derecha.addWidget(self.paginas, 1)
        central = QWidget()
        h = QHBoxLayout(central)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        h.addWidget(self.panel_datos)
        h.addLayout(derecha, 1)
        self.setCentralWidget(central)

        self._texto_estado = ""
        self._t_mensaje = QTimer(self, singleShot=True)
        self._t_mensaje.timeout.connect(lambda: self._mostrar_estado(self._info_sel or self._texto_estado))
        # B-901: la recolección completa (~80 ms con un documento grande) se hace al quedar quieta, y lo que sobrevive
        # se congela: las automáticas, en medio de un cambio, solo recorren lo nuevo
        self._t_basura = QTimer(self, singleShot=True, interval=2000)
        self._t_basura.timeout.connect(self._juntar_basura)
        self._t_miniatura = QTimer(self, singleShot=True, interval=1500)     # P-255: la miniatura de la pestaña, ya quieta
        self._t_miniatura.timeout.connect(self._poner_miniatura)
        self._info_sel = ""                 # medidas de lo elegido ("1 Perfil | Área: …"), abajo a la derecha
        self._avisos_vistos = None          # avisos/errores del timeline ya anunciados con el aviso flotante
        self.temporizador = QTimer(self)
        self.temporizador.timeout.connect(self.autoguardar)
        self._t_plugins = QTimer(self, interval=1000)      # SDK 1.48: los @plugin.temporizador(segundos)
        self._t_plugins.timeout.connect(lambda: sdk.latido(self.doc))
        self._t_plugins.start()
        self.puente = None                  # puente para agentes IA (MCP en vivo): ui/puente.py
        self._puente_sesion = False         # encendido con --puente solo para esta sesión
        self._pref_puente = None            # valor de la preferencia la última vez que se aplicó
        self.asistente = None               # panel del Asistente IA (ui/asistente.py), se crea al abrirlo
        self.aviso_version = AvisoVersion(self)     # P-731: la busca OmniCAD.py, no las pruebas
        self._vista_inicial()
        self.aplicar_preferencias()
        QTimer.singleShot(1000, self, lambda: threading.Thread(target=_precargar_scipy, daemon=True).start())
        from .comentarios import PanelComentarios
        self.comentarios = PanelComentarios()
        self.area.anclar_abajo_izq(self.comentarios)
        self._filtro_ayuda = _FiltroAyuda(self)
        self._filtro_mas = FiltroMas(self)
        for menu in self.findChildren(QMenu):
            menu.installEventFilter(self._filtro_ayuda)
            menu.installEventFilter(self._filtro_mas)
        from .trabajos_plugins import BarraTrabajos      # P-506: avance y cancelar de los trabajos largos de plugins
        self.trabajos_plugins = BarraTrabajos(self)
        fila_timeline = self.timeline.layout()
        fila_timeline.insertWidget(fila_timeline.indexOf(self.timeline.espera), self.trabajos_plugins)
        self.set_documento(doc or Documento())
        from .registro_uso import RegistroVentana
        self.registro_uso = RegistroVentana(self)
        if self.prefs["general/registro_uso"]:
            # Esperar al primer show: recién entonces hay tamaño final y contexto de OpenGL.
            QTimer.singleShot(0, self, lambda: self.registro_uso.configurar(True))
        if self._avisos_tema:
            self.mensaje(self._avisos_tema[0], 10000)
        # Los informes de error (P20) anotan los últimos pasos del timeline al fallar.
        informes_error.poner_contexto(
            lambda: [f"{op.id} {op.nombre}" for op in self.doc.operaciones[-informes_error.MAX_PASOS:]])

    # ------------------------------------------------------------ acciones (comandos)
    def _pie_ayuda(self):
        """El pie de los globos según la tecla efectiva de «Ayuda del comando» (la de fábrica mientras se arma la ventana)."""
        a = self.acciones.get("ayuda_comando")
        return pie_ayuda(a.shortcut().toString() if a is not None else "Ctrl+/")

    def _poner_atajo(self, a, atajo):
        """Fija la combinación de una acción hecha por `_accion` y rehace su texto de menú y su globo."""
        clave, texto, ayuda = a.property("clave"), a.property("titulo"), a.property("ayuda")
        a.setShortcut(QKeySequence(atajo or ""))
        a.setText(f"{texto}\t{texto_atajo(atajo)}" if atajo else texto)
        no = deshabilitado.motivo(clave)               # P-169: lo que no funciona queda en gris con su motivo
        simple = nombre_simple(clave)                  # P-495: el nombre cotidiano, al lado del de experto
        a.setToolTip(f"<b>{texto}</b>" + (f"<br>También: <b>{simple}</b>" if simple else "") +
                     (f"<br><b>{no}</b>" if no else "") + (f"<br>{ayuda}" if ayuda else "") +
                     (f"<br>{texto_atajo(atajo)}" if atajo else "") +
                     (imagen_ayuda(clave) + self._pie_ayuda() if ayuda else ""))

    def aplicar_iconos(self, paquete=None):
        """P-397 (SDK 1.39): los íconos de la cinta con el paquete elegido en Preferencias (o los de fábrica si `paquete` es
        vacío o ya no existe); el botón que el paquete no nombra, o nombra con un ícono que no se puede dibujar, no cambia."""
        from .comandos.plugins import _icono_comando
        paquete = self.prefs["cinta/iconos"] if paquete is None else paquete
        iconos = (sdk.ICONOS.get(paquete) or {}).get("iconos", {})
        simple = self.prefs["interfaz/modo"] != "experto"
        for clave, a in self.acciones.items():
            if (fabrica := a.property("ico_fabrica")) is None:       # no nació en `_accion`
                continue
            if simple:                                               # P-497: en modo simple, el dibujo del resultado
                fabrica = DESPUES.get(clave, fabrica)
            ico = iconos.get(clave)
            if isinstance(ico, str) and ico not in DIBUJOS:
                ico = None
            elif isinstance(ico, bytes):
                ico = _icono_comando(f"icopack_{paquete}__{clave}", ico)     # por paquete: dos paquetes no comparten el dibujo guardado
            a.setIcon(icono(ico or fabrica) if ico or fabrica else QIcon())

    def aplicar_teclas(self):
        """Pone a cada comando la combinación elegida en «Más» › Cambiar atajo (o la de fábrica). Una elegida que ya
        usa otro comando (preferencia editada a mano, o una versión nueva que le dio esa tecla a otro) no se aplica:
        dos comandos con la misma tecla hacen que Qt no dispare ninguno."""
        teclas = leer_teclas(self.prefs)
        defectos = {c: a.property("atajo_defecto") for c, a in self.acciones.items()}
        if self.prefs["general/espacio_repite"]:
            # Fusion «Spacebar Repeats Last Command»: la barra espaciadora repite el último comando y deja de ser de
            # «Boceto sobre la cara elegida» (apagado, la tecla queda libre para esa otra asignación, como en Fusion).
            defectos["repetir"], defectos["boceto_cara"] = "Space", ""
        propias = {c: a for c, a in self.acciones.items() if a.property("atajo_defecto") is not None}
        efectivos = {c: teclas.get(c, defectos[c]) for c in propias}
        usos = Counter((c.startswith("sk_"), _normal(s)) for c, s in efectivos.items() if _normal(s))
        for clave, a in propias.items():
            efectivo = efectivos[clave]
            if clave in teclas and _normal(efectivo) and usos[(clave.startswith("sk_"), _normal(efectivo))] > 1:
                efectivo = a.property("atajo_defecto")
            if a.shortcut() != QKeySequence(efectivo):
                self._poner_atajo(a, efectivo)
        pie = self._pie_ayuda()
        if pie != getattr(self, "_pie_vigente", pie_ayuda("Ctrl+/")):      # B-1181: cambió la tecla de la ayuda: rehacer los globos
            for a in self.acciones.values():
                if a.property("ayuda"):
                    self._poner_atajo(a, a.shortcut().toString())
        self._pie_vigente = pie

    def contexto_atajos(self):
        """Qué lista de la caja de herramientas (tecla S) usa «Fijar en atajos» ahora."""
        return "boceto" if self.modo_boceto.activo else "diseno"

    def refrescar_barra_fijados(self):
        """Los botones fijados con «Más» › Fijar en la barra, a la derecha de Rehacer."""
        lay = self._lay_fijados
        while lay.count():
            lay.takeAt(0).widget().deleteLater()
        for clave in leer_barra(self.prefs):
            if clave in self.acciones:
                lay.addWidget(self._boton(self.acciones[clave]))

    def _accion(self, clave, texto, funcion, atajo=None, ayuda=None, ico=None, marcable=False):
        a = QAction(texto, self)
        if ico:
            a.setIcon(icono(ico))
        a.setProperty("clave", clave)
        a.setProperty("titulo", texto)
        a.setProperty("ayuda", ayuda or "")
        a.setProperty("atajo_defecto", atajo or "")          # el de fábrica: «Más» › Cambiar atajo puede volver a él
        a.setProperty("ico_fabrica", ico or "")              # el ícono de fábrica: un paquete de íconos lo cambia y lo devuelve
        self._poner_atajo(a, atajo)
        a.setCheckable(marcable)
        if deshabilitado.entrada(clave):
            a.setEnabled(False)
        if clave not in LIBRES_EN_INICIO:      # antes que `funcion`: nada le pasa a un diseño que no se ve
            a.triggered.connect(lambda _=False: self._volver_al_diseno())
        a.triggered.connect(funcion)
        self.addAction(a)                   # así el atajo funciona aunque el menú esté cerrado
        self.acciones[clave] = a
        return a

    def _accion_de_comando(self, clave, clase):
        if clave == "suprimir":
            funcion = self._tecla_suprimir
        elif getattr(clase, "EXTENSIONES", ()):
            funcion = lambda _=False, c=clase: self._insertar_archivo(c)  # noqa: E731
        else:
            funcion = lambda _=False, c=clase: self.ejecutar_comando(c())  # noqa: E731
        self._accion(clave, clase.TITULO, funcion, getattr(clase, "ATAJO", None), getattr(clase, "AYUDA", None),
                     clase.ICONO)

    def _accion_de_formatos(self):
        return self._accion("insertar_de_plugin", "Insertar archivo de plugin…", self.insertar_de_plugin, None,
                            "Suma a este diseño un archivo de un formato que agrega un plugin.", "insertar_diseno")

    def _crear_acciones(self):
        A = self._accion
        A("nuevo", "Nuevo diseño", self.nuevo, "Ctrl+N")
        A("abrir", "Abrir…", self.abrir, "Ctrl+O", "Abrir un proyecto .omnicad")
        if filtro_de_plugins():        # solo con un plugin que agregue un formato que se lea
            self._accion_de_formatos()
        A("cerrar_pestana", "Cerrar diseño", lambda: self.cerrar_pestana(), "Ctrl+W",
          "Cierra la pestaña del diseño a la vista; si tiene cambios, pregunta si guardarlos")
        A("pestana_siguiente", "Pestaña siguiente", lambda: self._pestana_vecina(1), "Ctrl+Tab",
          "Pasa al diseño abierto de la pestaña de la derecha")
        A("pestana_anterior", "Pestaña anterior", lambda: self._pestana_vecina(-1), "Ctrl+Shift+Tab",
          "Pasa al diseño abierto de la pestaña de la izquierda")
        A("recuperados", "Recuperar documentos…", self.verificar_autoguardado_huerfano, None,
          "Abre «Documentos recuperados»: las copias de autoguardado con cambios sin guardar, con su "
          "fecha y carpeta; se pueden abrir o suprimir (la copia, nunca el proyecto).")
        A("guardar", "Guardar", self.guardar, "Ctrl+S", "Guardar el proyecto", "guardar")
        A("guardar_como", "Guardar como…", self.guardar_como, "Ctrl+Shift+S")
        A("exportar", "Exportar…", lambda: self.exportar(None), None,
          "Exportar los cuerpos a STL, OBJ, 3MF, PLY, glTF/GLB (con colores), STEP, IGES o BREP", "exportar")
        A("exportar_stl", "Exportar STL…", lambda: self.exportar("stl"), None, "Malla triangulada para impresión 3D", "exportar")
        A("exportar_obj", "Exportar OBJ…", lambda: self.exportar("obj"), None, "Malla triangulada", "exportar")
        A("impresion3d", "Impresión en 3D…", lambda: self.exportar("stl"), None,
          "Exporta los cuerpos a STL para abrirlos en el laminador", "impresion3d")
        A("captura", "Capturar imagen…", self.capturar_imagen, None, "Guardar la vista actual como PNG", "captura")
        A("ejemplo", "Cargar modelo de ejemplo", self.cargar_ejemplo, None,
          "Abre el modelo de ejemplo (placa con aro) para probar los comandos.")
        A("salir", "Salir", self.close, "Ctrl+Q")
        A("deshacer", "Deshacer", self._deshacer, "Ctrl+Z", None, "deshacer")
        A("rehacer", "Rehacer", self._rehacer, "Ctrl+Y", None, "rehacer")
        A("propiedades", "Propiedades", self._propiedades_de_seleccion, None,
          "Propiedades del cuerpo o componente elegido: material, masa, volumen, área, centro de masa y caja envolvente.")
        A("contactos_activar", "Activar conjuntos de contactos", lambda: self._modo_contactos("sets"), None,
          "Prende el análisis de contacto de los conjuntos: sus componentes no pueden atravesarse al accionar una unión.", "conjunto_contacto")
        A("contactos_todos", "Activar todos los contactos", lambda: self._modo_contactos("all"), None,
          "Prende el análisis de contacto entre todos los componentes, haya o no conjuntos.", "conjunto_contacto")
        A("contactos_desactivar", "Desactivar todos los contactos", lambda: self._modo_contactos("none"), None,
          "Apaga el análisis de contacto de todos los componentes.", "conjunto_contacto")
        A("boceto", "Crear boceto", self.crear_boceto, "B", "Elegí un plano de origen, un plano de construcción o "
          "una cara plana y dibujá sobre él en la vista 3D. Los contornos cerrados se pueden extruir o revolucionar.",
          "boceto")
        for clave, clase in CATALOGO.items():
            self._accion_de_comando(clave, clase)
        # caja, cilindro, esfera y toroide: comandos con panel de `comandos/primitivas.py` (ya están en CATALOGO)
        A("parametros", "Cambiar parámetros", self.parametros, "Ctrl+P",
          "Parámetros de usuario con nombre, expresión y unidad. Todo el modelo se recalcula.", "parametros")
        A("calcular", "Calcular todo", self.calcular_todo, "Ctrl+B", "Vuelve a calcular todo el timeline.", "calcular")
        A("colores_componente", "Mostrar colores de componente", self._colores_componente, "Shift+N",
          "Pinta cada componente con un color distinto para distinguirlos. Oculta los materiales físicos y los aspectos.",
          "colores_componente", True)
        A("ver_grupos_caras", "Mostrar grupos de caras de malla", self._grupos_caras, "Shift+F",
          "Pinta los grupos de caras de los cuerpos de malla. Oculta los colores de los componentes, los materiales físicos y "
          "los aspectos.", "grupos_caras", True)
        A("importar_step", "Insertar STEP…", self.importar_step, None, "Inserta un archivo STEP como un paso del timeline.",
          "importar")
        A("lista_materiales", "Lista de materiales", self.lista_materiales, None,
          "Componentes y cuerpos con cantidad, material y masa; se exporta a CSV.", "lista_materiales")
        A("configurar", "Tabla de configuración", self.configurar, None,
          "Variantes del diseño: cada fila cambia parámetros y suprime pasos.", "configuracion_tabla")
        A("mostrar_configuracion", "Mostrar tabla de configuración", self.configurar, None,
          "Abre la tabla de configuraciones del diseño.", "configuracion_tabla")
        A("macro_grabar", "Grabar macro", self.macro_grabar, None,
          "Graba lo que hacés en el timeline y lo guarda como un botón propio (UTILIDADES › COMPLEMENTOS).",
          "macro_grabar")
        A("secuencias", "Secuencias de comandos y complementos…", self.secuencias, "Shift+S",
          "Ejecuta scripts de Python sobre el diseño.", "secuencias")
        A("biblioteca_roscas", "Administrar biblioteca de roscas", self.biblioteca_roscas, None,
          "Consulta las roscas ISO y unificadas disponibles.", "rosca")
        A("operacion_base", "Crear operación base", self.operacion_base, None,
          "Congela cuerpos elegidos (sin historial).", "operacion_base")
        A("nuevo_dibujo", "Nuevo dibujo desde el diseño", lambda: self.abrir_espacio("dibujo"), None,
          "Abre el espacio DIBUJO: vistas 2D, cotas y exportación a PDF/DXF.", "dibujo")
        A("insertar_diseno", "Insertar componente", self.insertar_diseno, None,
          "Inserta otro diseño de OmniCAD (.omnicad) como componente.", "insertar_componente")
        A("estudio_movimiento", "Estudio de movimiento", self._estudio_movimiento, None,
          "Anima una unión en todo su recorrido.", "estudio_movimiento")
        A("insertar_malla", "Insertar malla…", self.insertar_malla, None,
          "Inserta un archivo STL, OBJ, 3MF o PLY como cuerpo de malla.", "insertar_malla")
        A("exportar_malla", "Guardar como malla…", self.exportar_malla,
          None, "Guarda cuerpos como STL, OBJ o 3MF con unidades, estructura y refinado.", "exportar_malla")
        A("seleccionar", "Seleccionar", self.accion_seleccionar, None,
          "Vuelve a seleccionar: sale de la herramienta de boceto activa (línea, círculo…) y de los modos de "
          "navegación (órbita, encuadre, zoom) y de selección por región.", "seleccionar")
        A("caja_herramientas", "Caja de herramientas", self.abrir_caja_herramientas, "S",
          "Buscá y usá cualquier comando, y fijá los que más usás (en un boceto, con su propia lista).", "chinche")
        A("repetir", "Repetir el último comando", self.repetir_ultimo, "Shift+R",
          "Vuelve a abrir el último comando usado (lo mismo que «Repetir» del menú radial).")
        A("boceto_cara", "Boceto sobre la cara elegida", self.boceto_sobre_cara_elegida, "Space",
          "Con una cara plana ya elegida, arranca el boceto directamente en ella, sin pasar por la "
          "elección del plano (como «Boceto sobre cara»).")
        A("ayuda_comando", "Ayuda del comando", lambda: self.ayuda_comando(), "Ctrl+/",
          "Con el ratón sobre un comando de la cinta o de un menú, muestra su ayuda.")
        A("renombrar", "Renombrar", lambda: self.navegador.renombrar_en_linea(), "F2",
           "Renombra en el navegador el elemento elegido.")
        A("alternar_visibilidad", "Mostrar/ocultar", self._alternar_visibilidad_elegida, "V",
          "Muestra u oculta los cuerpos y bocetos elegidos.")
        A("ajustar", "Ajustar", self._ajustar_vista, "F6", "Encuadra el boceto activo, el vector seleccionado o todo el modelo.", "ajustar")
        for clave, texto, ayuda in (("iso", "Vista inicial (isométrica)", "Vuelve la cámara a la vista inicial."),
                                    ("frente", "Frente", "Mira el modelo de frente."),
                                    ("arriba", "Superior", "Mira el modelo desde arriba."),
                                    ("derecha", "Derecha", "Mira el modelo desde la derecha.")):
            A(f"vista_{clave}", texto, lambda _=False, c=clave: self.visor.animar_vista(lambda: self.visor.vista(c)), None, ayuda)
        # SELECCIONAR (en Fusion 1, 2 y 3 son los modos de selección por región)
        A("sel_ventana", "Selección en ventana", lambda: self._modo_seleccion("sel_ventana"), "1",
          "Arrastrá un rectángulo: de izquierda a derecha elige lo que queda adentro; al revés, lo que toca.",
          "seleccion_ventana")
        A("sel_libre", "Selección de forma libre", lambda: self._modo_seleccion("sel_libre"), "2",
          "Dibujá un lazo alrededor de lo que querés elegir.", "seleccion_libre")
        A("sel_pintura", "Selección de pintura", lambda: self._modo_seleccion("sel_pintura"), "3",
          "Arrastrá sobre las caras o cuerpos para irlos sumando.", "seleccion_pintura")
        A("seleccionar_todo", "Seleccionar todo", self._seleccionar_todo, "Ctrl+A", "Elige todos los cuerpos visibles.")
        A("invertir_seleccion", "Invertir selección", self._invertir_seleccion, None, "Elige los cuerpos no elegidos.")
        A("seleccion_nombre", "Seleccionar por nombre…", self._seleccion_nombre, None, "Elige cuerpos por su nombre.")
        A("seleccion_tamano", "Seleccionar por tamaño…", self._seleccion_tamano, None,
          "Elige cuerpos cuya caja envolvente está entre dos tamaños.")
        A("seleccion_limite", "Seleccionar por límite…", self._seleccion_limite, None,
          "Elige lo que queda dentro o fuera de una caja, un cilindro o una esfera centrada en el cuerpo elegido.")
        A("seleccion_semilla", "Semilla y límite", self._seleccion_semilla, None,
          "Elegí los objetos límite y, al final, la cara semilla: elige las caras que hay entre ellos.")
        A("conjunto_seleccion", "Crear conjunto de selección…", self._crear_conjunto_seleccion, None,
          "Guarda lo elegido con un nombre en el diseño.")
        A("elegir_conjunto", "Elegir conjunto de selección…", self._elegir_conjunto_seleccion, None,
          "Vuelve a elegir un conjunto de selección guardado.")
        for clave, texto, ayuda in (("cuerpo", "Prioridad de cuerpo",
                                     "Al hacer clic, elige primero el cuerpo entero."),
                                    ("cara", "Prioridad de cara",
                                     "Al hacer clic, elige primero la cara bajo el cursor."),
                                    ("arista", "Prioridad de arista",
                                     "Al hacer clic, elige primero la arista bajo el cursor."),
                                    ("componente", "Prioridad de componente",
                                     "Al hacer clic, elige primero el componente entero.")):
            A(f"prioridad_{clave}", texto, lambda _=False, c=clave: self._prioridad(c), None, ayuda, None, True)
        for clave, texto, ayuda in (("caras", "Caras", "Mostrar las caras como elegibles."),
                                    ("aristas", "Aristas", "Mostrar las aristas como elegibles."),
                                    ("vertices", "Vértices", "Mostrar los vértices como elegibles."),
                                    ("cuerpos", "Cuerpos", "Mostrar los cuerpos como elegibles."),
                                    ("bocetos", "Perfiles y curvas de boceto",
                                     "Mostrar los perfiles y curvas de boceto como elegibles."),
                                    ("construccion", "Planos, ejes y puntos",
                                     "Mostrar los planos, ejes y puntos como elegibles.")):
            A(f"filtro_{clave}", texto, lambda activo, c=clave: self._filtro_seleccion(c, activo), None, ayuda,
              None, True)
        A("preferencias", "Preferencias…", self.preferencias, None, "Preferencias de OmniCAD", "engranaje")
        A("plugins", "Administrar plugins…", self.gestionar_plugins, None, "Instalá o activá plugins de confianza.", "plugins")
        A("asistente", "Asistente IA", self.mostrar_asistente, "Ctrl+Shift+A",
          "Panel de chat con IA: explica, muestra, guía o hace el modelo con vos. Proveedor y modelo en "
          "Preferencias › Asistente IA.", "asistente", True)
        A("acerca", f"Acerca de {NOMBRE_APP}", self.acerca_de, None,
          "Versión, kernel de geometría y licencia de OmniCAD.")
        A("reportar", "Reportar problema…", self.reportar_problema, None,
          "Abre la página de issues de GitHub con el informe del último error ya cargado (sin datos "
          "personales); vos lo revisás y lo mandás. Antes de enviar podés borrar lo que quieras.")
        A("panel_datos", "Panel de datos", self._mostrar_panel_datos, None,
          "Mostrar u ocultar el panel de datos (proyectos recientes)", "datos", True)
        for clave, texto, ayuda in (("ver_navegador", "Navegador", "Mostrar u ocultar el navegador de cuerpos."),
                                    ("ver_viewcube", "ViewCube", "Mostrar u ocultar el ViewCube de la esquina."),
                                    ("ver_barra_nav", "Barra de navegación",
                                     "Mostrar u ocultar la barra de navegación de la vista."),
                                    ("ver_timeline", "Timeline",
                                     "Mostrar u ocultar el timeline paramétrico de abajo.")):
            A(clave, texto, lambda activo, c=clave: self._mostrar_elemento(c, activo), None, ayuda, None, True)
        crear_acciones_vista(self)
        A("inspeccion_limpia", "Inspección limpia", self._alternar_limpia, None,
          "Oculta la rejilla y los paneles para ver solo la pieza. Esc o este mismo botón lo deja como estaba.", None, True)
        for modo, clave, nombre, globo in menu_vista.BOTONES:          # P-645: los tres botones al lado del cubo
            A(clave, nombre, lambda activa=False, m=modo: self.menu_vista.poner(m if activa else None), None, globo,
              clave, True)

    def _boton(self, accion, ico_tam=18):
        b = QToolButton()
        b.setDefaultAction(accion)
        b.setIconSize(QSize(ico_tam, ico_tam))
        b.setToolButtonStyle(Qt.ToolButtonIconOnly)
        return b

    def _crear_barra_app(self):
        barra = QWidget(objectName="barra_app")
        barra.setAttribute(Qt.WA_StyledBackground, True)
        h = QHBoxLayout(barra)
        h.setContentsMargins(6, 4, 6, 0)
        h.setSpacing(2)
        h.addWidget(self._boton(self.acciones["panel_datos"]))

        m = QMenu(self)
        m.setToolTipsVisible(True)
        for clave in ("nuevo",):
            m.addAction(self.acciones[clave])
        a = m.addAction("Añadir a ensamblaje")
        a.setEnabled(False)
        for clave in ("abrir", "insertar_de_plugin", "recuperados", None, "guardar", "guardar_como", "cerrar_pestana",
                      "exportar", None, "nuevo_dibujo", "impresion3d", "captura", None, "ejemplo"):
            if clave is None:
                m.addSeparator()
            elif clave in self.acciones:
                m.addAction(self.acciones[clave])
        m.addSeparator()
        vista = m.addMenu("Vista")
        for clave in ("panel_datos", "ver_navegador", "ver_viewcube", "ver_barra_nav", "ver_timeline"):
            vista.addAction(self.acciones[clave])
        m.addSeparator()
        m.addAction(self.acciones["plugins"])
        m.addAction(self.acciones["salir"])
        m.aboutToShow.connect(lambda: self.acciones["recuperados"].setEnabled(
            bool(proyecto.pendientes_de_recuperacion(self.prefs.recientes()))))
        self.menu_archivo = m
        archivo = QToolButton()
        archivo.setIcon(icono("archivo"))
        archivo.setIconSize(QSize(18, 18))
        archivo.setText(" ▾")
        archivo.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        archivo.setToolTip("<b>Archivo</b>")
        archivo.setPopupMode(QToolButton.InstantPopup)
        archivo.setMenu(m)
        archivo.setMinimumWidth(archivo.sizeHint().width())   # sin esto la flecha «▾» se corta (P9)
        h.addWidget(archivo)
        for clave in ("guardar", "deshacer", "rehacer"):
            h.addWidget(self._boton(self.acciones[clave]))
        self._lay_fijados = QHBoxLayout()              # comandos fijados con «Más» › Fijar en la barra
        self._lay_fijados.setSpacing(2)
        h.addLayout(self._lay_fijados)
        h.addSpacing(10)
        self.pestanas = PestanasDocumentos()
        self.pestanas.elegida.connect(self._al_elegir_pestana)
        self.pestanas.cerrar_pedido.connect(self.cerrar_pestana)
        self.pestanas.nuevo_pedido.connect(self.nuevo)
        h.addWidget(self.pestanas, 1)
        h.addSpacing(10)
        ayuda = QToolButton()
        ayuda.setIcon(icono("ayuda"))
        ayuda.setIconSize(QSize(18, 18))
        ayuda.setToolTip("<b>Ayuda</b>")
        ayuda.setPopupMode(QToolButton.InstantPopup)
        menu_ayuda = QMenu(self)
        menu_ayuda.addAction(self.acciones["asistente"])
        menu_ayuda.addSeparator()
        menu_ayuda.addAction(self.acciones["acerca"])
        menu_ayuda.addSeparator()
        menu_ayuda.addAction(self.acciones["reportar"])
        menu_ayuda.aboutToShow.connect(lambda: self.acciones["reportar"].setEnabled(
            informes_error.ultimo() is not None))
        ayuda.setMenu(menu_ayuda)
        h.addWidget(ayuda)
        h.addWidget(self._boton(self.acciones["preferencias"]))
        return barra

    # ------------------------------------------------------------ paneles y preferencias
    def _vista_inicial(self):
        p, c = self.prefs, self.visor.config
        self.acciones["panel_datos"].setChecked(p["vista/panel_datos"])
        self.panel_datos.setVisible(p["vista/panel_datos"])
        for clave in ("ver_navegador", "ver_viewcube", "ver_barra_nav", "ver_timeline"):
            self.acciones[clave].setChecked(True)
        c.estilo_visual = p["vista/estilo_visual"] if p["vista/estilo_visual"] in ESTILOS else "sombreado_aristas"
        c.entorno = p["vista/entorno"] if p["vista/entorno"] in ENTORNOS else "tema"
        c.rejilla, c.rejilla_bloqueada, c.desfase_suelo = (p["vista/rejilla"], p["vista/rejilla_bloqueada"],
                                                           p["vista/desfase_suelo"])
        try:
            mayor, sub = p["vista/rejilla_fija"].split(",")
            c.rejilla_fija = (float(mayor), int(sub))
        except ValueError:
            c.rejilla_fija = None
        c.incremental = bool(p["vista/incremental"])
        c.incrementos = (float(p["vista/incremento_lineal"]), float(p["vista/incremento_angular"]))
        c.visibilidad = {k: p[f"vista/vis_{k}"] for k in CLAVES_VISIBILIDAD}
        self.barra_nav.set_estilo(c.estilo_visual)

    def _al_cambiar_esquema(self, *_a):
        """«Tema del sistema»: el sistema pasó a claro u oscuro. Método de la ventana (y no un lambda) para que Qt
        suelte la conexión cuando la ventana se destruye."""
        self.aplicar_tema()

    def aplicar_tema(self, clave=None):
        """Preferencias › General › Tema: activa `clave` (o el guardado) en la aplicación entera —QSS, paleta y fondo
        de la vista 3D— sin reiniciar. Devuelve los avisos (un archivo de tema inválido se ignora, no rompe nada)."""
        avisos = temas.activar(clave or self.prefs["general/tema"])
        for a in avisos:
            log.warning("tema: %s", a)
        temas.activar_tipografia(temas.tipografia_de(self.prefs))
        temas.activar_grosores(temas.grosores_de(self.prefs))
        temas.aplicar_colores_texto({t: self.prefs[k] for k, t in temas.COLORES_VENTANAS.items()})
        aplicado = (dict(temas.activo()), temas.tipografia(), temas.grosores())
        if aplicado != self._tema_aplicado:
            self._tema_aplicado = aplicado
            self.setUpdatesEnabled(False)                  # repintar una sola vez al final: la mitad de tiempo (FL-8)
            try:
                temas.aplicar_a_app(QApplication.instance())
            finally:
                self.setUpdatesEnabled(True)
            if hasattr(self, "area"):                      # ya hay ventana armada: repintar lo que pinta a mano
                self.navegador.ajustar_ancho()
                for v in self.area.visores:
                    v.refrescar_apariencia()
                for arbol in self.findChildren(QTreeWidget):
                    arbol.viewport().update()
                self.timeline.repintar_iconos()
                cinta = getattr(self, "cinta", None)
                if cinta is not None:                      # la tipografía nueva cambia el ancho de los botones
                    cinta.ajustar_textos()
                modo = getattr(self, "modo_boceto", None)
                if modo is not None and modo.lienzo is not None:
                    modo.lienzo.update()                   # cotas y etiquetas dibujadas a mano con la fuente nueva
                self.area.viewcube.update()
                if getattr(self, "panel", None) and self.panel.manipuladores:
                    self.panel.manipuladores.redibujar()
        return avisos

    def aplicar_preferencias(self, tema_previo=None):
        p, c = self.prefs, self.visor.config
        # Perfil de lectura: elegir uno cambia los tamaños; tocar una de esas claves pasa a
        # «Personalizado» (mismo patrón que los valores predefinidos de Gráficos).
        perfil = p["interfaz/perfil"]
        if perfil != self._perfil_aplicado:
            if perfil in PERFILES and self._perfil_aplicado is not None:
                for clave, valor in PERFILES[perfil].items():
                    p[clave] = valor
            self._perfil_aplicado = perfil
        elif perfil in PERFILES and any(p[clave] != valor for clave, valor in PERFILES[perfil].items()):
            p["interfaz/perfil"] = self._perfil_aplicado = "personalizado"
        if hasattr(self, "registro_uso"):
            self.registro_uso.aplicar_valores()            # los topes y modos rigen al aceptar, sin reiniciar
            if p["general/registro_uso"] != self.registro_uso.preferencia:
                self.registro_uso.preferencia = p["general/registro_uso"]
                self.registro_uso.configurar(p["general/registro_uso"])
        avisos = self.aplicar_tema(tema_previo)
        if avisos and self.isVisible():
            self.mensaje(avisos[0], 10000)
        self.temporizador.start(p["general/autoguardado_min"] * 60_000)
        c.esquema_raton, c.invertir_zoom = p["general/raton"], p["general/invertir_zoom"]
        c.animar_vistas = p["general/animar_vistas"]
        Documento.parametros_de_pasos = p["modelo/parametros_pasos"]
        modo = getattr(self, "modo_boceto", None)
        if modo is not None and modo.lienzo is not None:      # ayudas de dibujo: valen al instante en el boceto abierto
            from .editor_boceto import ajustes_inferencia
            modo.lienzo.ajustes_inf = ajustes_inferencia(p)
            modo.lienzo.update()
        c.aspecto, c.tipo_orbita = p["material/aspecto"], p["general/tipo_orbita"]
        if p["general/camara"] != self._camara_aplicada:     # solo si cambió: no pisa la cámara elegida a mano
            self._camara_aplicada = p["general/camara"]
            c.camara = self._camara_aplicada
        # Valor predefinido de gráficos: elegir uno fija todo junto; tocar una de sus claves pasa a "Personalizar".
        preset = p["graficos/preset"]
        if preset != self._preset_aplicado:
            if preset in PRESETS and self._preset_aplicado is not None:
                for clave, valor in PRESETS[preset].items():
                    p[clave] = valor
            self._preset_aplicado = preset
        elif preset in PRESETS and any(p[clave] != valor for clave, valor in PRESETS[preset].items()):
            p["graficos/preset"] = self._preset_aplicado = "personalizar"
        c.efectos = {k: p[f"vista/efecto_{k}"] for k in EFECTOS}
        c.desfase_suelo = p["vista/desfase_suelo"]
        luz, antes = p["vista/entorno"], self._entorno_aplicado
        self._entorno_aplicado = luz         # solo lo que cambió en Preferencias: no pisa la luz de un estilo del documento
        if luz != antes and luz != c.entorno and luz in ENTORNOS:
            if antes is None:
                c.entorno = luz
            else:
                self.cambiar_vista("entorno", luz)     # como desde la barra: el estilo de un plugin deja de mandar
        c.dinamico, c.fps_minimo, c.limite_fps = p["graficos/dinamico"], p["graficos/fps_minimo"], p["graficos/limite_fps"]
        c.luces, c.indicador_giro = p["graficos/luces"], p["graficos/indicador_giro"]
        c.tamano_planos = p["graficos/tamano_planos"]
        self.aplicar_teclas()
        if getattr(self, "cinta", None) is not None:
            catalogo = cinta_personal.leer_catalogo(p["cinta/catalogo"])
            self.cinta.personalizar(cinta_personal.leer(p["cinta/personal"]), simple=p["interfaz/modo"] != "experto",
                                    ocultas=cinta_personal.ocultas(catalogo))
            self.tira.catalogo = catalogo
            self.aplicar_iconos(p["cinta/iconos"])
            self._actualizar_sugerencias()
            self._instalar_filtros_cinta()
        self.refrescar_barra_fijados()
        if self.asistente is not None:
            self.asistente.actualizar_cabecera()
        teselado, angular = DETALLES.get(p["graficos/detalle"], DETALLES["automatico"])
        if (teselado, angular) != (c.teselado, c.angular):
            c.teselado, c.angular = teselado, angular
            for v in self.area.visores:
                v.invalidar_teselado()
            if self.doc is not None:
                self._refrescar_visibilidad()
        aislado.MALLAR = c.teselado, c.angular      # B-337: el proceso aparte malla con el detalle del visor
        self.area.viewcube.set_tamano(p["general/tamano_viewcube"])
        self.area.reubicar()
        if {k: p[k] for k in estilo_asas.CLAVES} != self._asas_aplicadas:     # también al arrancar y con «Restablecer»
            self._aplicar_estilo_asas()
        if {k: p[k] for k in colores_boceto.CLAVES} != self._lienzo_aplicado:
            self._aplicar_colores_boceto()
        self._info_herramientas(p["general/info_herramientas"])
        self.timeline.poner_color_componente(p["timeline/color_componente"])
        formato.configurar(p["unidades/precision"], p["unidades/precision_angular"], p["unidades/ocultar_ceros"])
        for v in self.area.visores:
            v.update()
        self._aplicar_puente()

    def _aplicar_colores_boceto(self):
        """Colores del boceto y el lienzo ya escritos en prefs: se aplican y todo lo dibujado a mano se repinta."""
        anteriores = self._lienzo_aplicado or {}
        colores_boceto.aplicar(self.prefs)
        self._lienzo_aplicado = {k: self.prefs[k] for k in colores_boceto.CLAVES}
        if any(v != anteriores.get(k, "") for k, v in self._lienzo_aplicado.items() if k.startswith("lienzo/icono_")):
            from . import iconos
            iconos.vaciar_cache()
            self.timeline.repintar_iconos()
            self.update()
        for v in self.area.visores:
            v.refrescar_apariencia()
        self.area.viewcube.update()
        if self.panel and self.panel.manipuladores:
            self.panel.manipuladores.redibujar()
        from .dibujo import VistaHoja
        for vista in self.findChildren(VistaHoja):
            vista.refrescar_apariencia()
        lienzo = getattr(getattr(self, "modo_boceto", None), "lienzo", None)
        if lienzo is not None:
            lienzo._cache_cotas = lienzo._cache_glifos = lienzo._capa_clave = None
            lienzo.update()

    def _aplicar_estilo_asas(self):
        """P-149: color, tamaño y opacidad de asas y superposiciones; lo ya dibujado se rehace con el estilo nuevo."""
        estilo_asas.aplicar(self.prefs)
        self._asas_aplicadas = {k: self.prefs[k] for k in estilo_asas.CLAVES}
        if self.panel is not None:
            if self.panel.manipuladores is not None:
                self.panel.manipuladores.redibujar()
            self._refrescar_visibilidad()                  # el cuerpo nuevo de la vista previa
        for v in self.area.visores:
            v.update()

    # ------------------------------------------------------------ puente para agentes IA (MCP en vivo)
    def encender_puente(self):
        """`OmniCAD.py --puente`: lo enciende en esta sesión aunque la preferencia esté apagada."""
        self._puente_sesion = True
        return self._aplicar_puente()

    def _aplicar_puente(self):
        """Prende o apaga el puente según la preferencia (o --puente), sin reiniciar. Si el usuario cambia la
        preferencia en el diálogo, su elección manda sobre --puente."""
        pref = self.prefs["general/puente_agentes"]
        if self._pref_puente is not None and pref != self._pref_puente:
            self._puente_sesion = False
        self._pref_puente = pref
        if pref or self._puente_sesion:
            if self.puente is None:
                from .puente import PuenteAgentes
                self.puente = PuenteAgentes(self)
            if not self.puente.activo and not self.puente.iniciar():
                self.mensaje("No se pudo encender el puente para agentes IA (puertos ocupados o carpeta sin permiso).", 8000)
            return self.puente.activo
        if self.puente is not None:
            self.puente.detener()
        return False

    # ------------------------------------------------------------ opciones de la barra de navegación
    def valor_vista(self, clave):
        c = self.visor.config
        if clave.startswith("efecto:"):
            return c.efectos.get(clave.split(":")[1], False)
        if clave == "visibilidad:todas":
            return all(c.visibilidad.values())
        if clave.startswith("visibilidad:"):
            return c.visibilidad.get(clave.split(":")[1], False)
        return {"estilo_visual": c.estilo_visual, "entorno": c.entorno, "preset": self.prefs["graficos/preset"],
                "camara": c.camara, "desfase_suelo": c.desfase_suelo, "rejilla": c.rejilla,
                "rejilla_bloqueada": c.rejilla_bloqueada, "forzar_rejilla": self.prefs["vista/forzar_rejilla"],
                "incremental": c.incremental, "vistas_multiples": self.area.multiples, "tipo_orbita": c.tipo_orbita}.get(clave)

    def cambiar_vista(self, clave, valor):
        p, c = self.prefs, self.visor.config
        if clave == "estilo_visual":
            c.estilo_visual = p["vista/estilo_visual"] = valor
        elif clave == "entorno":
            c.entorno = p["vista/entorno"] = self._entorno_aplicado = valor
            self.navegador.arbol.viewport().update()
        elif clave == "preset":
            p["graficos/preset"] = valor
            self.aplicar_preferencias()
        elif clave.startswith("efecto:"):
            p[f"vista/efecto_{clave.split(':')[1]}"] = bool(valor)
            self.aplicar_preferencias()
        elif clave.startswith("visibilidad:"):
            k = clave.split(":")[1]
            for clave_v in (CLAVES_VISIBILIDAD if k == "todas" else (k,)):
                c.visibilidad[clave_v] = p[f"vista/vis_{clave_v}"] = bool(valor)
        elif clave == "camara":
            c.camara = valor
        elif clave == "desfase_suelo":
            c.desfase_suelo = p["vista/desfase_suelo"] = bool(valor)
        elif clave == "rejilla":
            c.rejilla = p["vista/rejilla"] = bool(valor)
        elif clave == "rejilla_bloqueada":
            c.paso_bloqueado = self.visor.paso_rejilla() if valor else None
            c.rejilla_bloqueada = p["vista/rejilla_bloqueada"] = bool(valor)
        elif clave == "forzar_rejilla":
            p["vista/forzar_rejilla"] = bool(valor)
            if self.modo_boceto.activo:
                self.modo_boceto.set_forzar(bool(valor))
        elif clave == "incremental":
            c.incremental = p["vista/incremental"] = bool(valor)
        elif clave == "vistas_multiples":
            if valor and self.modo_boceto.activo:
                self.mensaje("Las vistas múltiples no se usan mientras se edita un boceto.")
                return
            self.area.set_vistas_multiples(bool(valor), self._preparar_vista)
            self._refrescar_visibilidad()
        elif clave == "tipo_orbita":
            c.tipo_orbita = p["general/tipo_orbita"] = valor
        if clave in ("estilo_visual", "entorno") or clave.startswith("efecto:"):
            self._soltar_estilo_de_plugin(clave, valor)
        for v in self.area.visores:
            v.update()

    def _soltar_estilo_de_plugin(self, clave, valor):
        """B-1232: lo que la persona elige a mano después del estilo de un plugin pasa a ser lo que guarda el documento,
        sin el marcador del plugin (si no, al reabrir vuelve el estilo del plugin)."""
        datos = dict(self.doc.espacios.get("visor") or {})
        estilo = dict(datos.get("estilo") or {})
        if not estilo.pop("plugin", None):
            return
        from ..nucleo.render_estilos import ESTILOS as ESTILOS_API
        if clave == "estilo_visual":
            estilo["estilo"] = {v: k for k, v in ESTILOS_API.items()}[valor]
        elif clave == "entorno":
            estilo["entorno"] = valor
        elif (efecto := {"sombra_suelo": "sombras", "reflejo": "reflejos", "suelo": "suelo"}.get(clave[7:])):
            estilo["efectos"] = {**(estilo.get("efectos") or {}), efecto: bool(valor)}
        self.doc.espacios["visor"] = self._visor_aplicado = {**datos, "estilo": estilo}   # B-1234: la vista ya lo muestra
        self.doc.modificado = True

    def estilo_de_plugin(self, clave):
        """Aplica un estilo visual de un plugin (SDK 1.60): queda en el documento (con deshacer) como con `set_visual_style`."""
        from .. import api
        ses = self._sesion_api()
        ses.al_cambiar_espacios = self.releer_espacios
        r = api.llamar(ses, "set_visual_style", {"plugin_style": clave})
        if not r["ok"]:
            self.mensaje(r["mensaje"], 10000)

    def _preparar_vista(self, visor, vista):
        visor.forzar_orto = True
        visor.vista(vista)
        self.entrada_plugins.vigilar(visor)
        self.barra_nav.vigilar(visor)

    def pantalla_completa(self):
        if self.isFullScreen():
            self.showMaximized()
        else:
            self.showFullScreen()

    def parametros_rejilla(self):
        c = self.visor.config
        dlg = DialogoRejilla(c.rejilla_fija, self)
        if dlg.exec():
            c.rejilla_fija = dlg.valor()
            self.prefs["vista/rejilla_fija"] = ",".join(map(str, c.rejilla_fija)) if c.rejilla_fija else ""
            for v in self.area.visores:
                v.update()

    def rejilla_automatica(self):
        """Rejilla › Tamaño de los cuadros › Automático: ni fijo ni bloqueado, cambia con el zoom."""
        self.visor.config.rejilla_fija = None
        self.prefs["vista/rejilla_fija"] = ""
        self.cambiar_vista("rejilla_bloqueada", False)

    def definir_incrementos(self):
        """Rejilla y forzados › Definir incrementos (P-202): el salto lineal y el angular del Desplazamiento incremental."""
        c = self.visor.config
        dlg = DialogoIncrementos(*c.incrementos, parent=self)
        if dlg.exec():
            c.incrementos = dlg.valor()
            self.prefs["vista/incremento_lineal"], self.prefs["vista/incremento_angular"] = c.incrementos

    def leer_camara(self):
        """P-428: la cámara que se ve, el tamaño de la vista en píxeles y el cursor sobre ella (None si está afuera)."""
        v = self.visor
        pos = v.mapFromGlobal(QCursor.pos())
        return {"camara": rc.camara(v.R, v.objetivo, v.distancia, v.fov, v.ortografica), "ancho": v.width(),
                "alto": v.height(), "cursor": [pos.x(), pos.y()] if v.rect().contains(pos) else None}

    def poner_camara(self, cam, de_frente=False):
        """P-428: encuadrar o mirar una cara desde un plugin o un agente. Sin animación, para que leerla justo
        después dé el destino; no toca el modo de proyección elegido por la persona. `de_frente`: como «Mirar a»."""
        v = self.visor
        v._cancelar_animacion()
        v._poner_camara(cam)
        v._orto_cara = v._orto_cara or de_frente
        for visor in self.area.visores:
            visor.update()

    def _alternar_limpia(self, activa):
        """Botón del menú de visualización: no se entra con un comando o un boceto abiertos."""
        if activa and (self.panel is not None or self.modo_boceto.activo):
            self.acciones["inspeccion_limpia"].setChecked(False)
            self.aviso_flotante("Terminá el comando o el boceto primero.", "info")
            return
        self.inspeccion_limpia(activa)

    def inspeccion_limpia(self, activa):
        """P-477: oculta la rejilla y los paneles (datos, navegador, cinta, timeline, comentarios y barras sugeridas) y
        deja la selección vacía para ver solo la pieza; quedan la barra de navegación y el ViewCube. Al salir vuelven
        la cámara, la selección, la rejilla y cada panel como estaban. Devuelve si quedó activa."""
        from ..api.errores import error
        if activa == (self._limpia is not None):
            return activa
        v, c = self.visor, self.visor.config
        paneles = [getattr(self, n) for n in self._PANELES_LIMPIA]
        if activa:
            if self.panel is not None or self.modo_boceto.activo:
                raise error("APP_BUSY", "Terminá el comando o el boceto antes de la inspección limpia.")
            self.menu_vista.salir()
            v.terminar_animacion()
            self._limpia = {"doc": self.doc, "rejilla": c.rejilla, "seleccion": self.leer_seleccion(),
                            "paneles": [not w.isHidden() for w in paneles],
                            "camara": (v.R.copy(), v.objetivo.copy(), v.distancia, c.camara, v._orto_cara)}
            c.rejilla = False
            for w in paneles:
                w.hide()
            self._seleccionar([])
            self.aviso_flotante("Inspección limpia: Esc para salir", "info")
        else:
            antes, self._limpia = self._limpia, None
            self.area.toast.hide()                      # el «Esc para salir» ya no hace falta
            c.rejilla = antes["rejilla"]
            if antes["doc"] is self.doc:                # otra pestaña tiene su propia cámara y su propia selección
                v.terminar_animacion()
                v.R, v.objetivo, v.distancia, c.camara, v._orto_cara = antes["camara"]
                if antes["seleccion"] and self.panel is None and not self.modo_boceto.activo:
                    self.seleccionar_entidades(antes["seleccion"])
            for w, visible in zip(paneles, antes["paneles"], strict=True):
                w.setVisible(visible)
        self.acciones["inspeccion_limpia"].setChecked(activa)
        self._actualizar_sugerencias()
        for visor in self.area.visores:
            visor.update()
        return activa

    _PANELES_LIMPIA = ("panel_datos", "navegador", "cinta", "timeline", "comentarios")

    def mirar_a(self):
        """Barra de navegación › Mirar a: en un boceto mira su plano; si no, la barra pide elegir."""
        if self.modo_boceto.activo:
            self.visor.animar_vista(lambda: self.visor.mirar_a_plano(self.modo_boceto.plano))
            return True
        return False

    def _info_herramientas(self, mostrar):
        destinos = self.findChildren(QToolButton) + self.findChildren(QMenu) + [self.timeline.lista.viewport(),
                                                                               self.area.viewcube]
        for w in destinos:
            w.removeEventFilter(self._filtro_info)
            if not mostrar:
                w.installEventFilter(self._filtro_info)

    def mostrar_asistente(self, visible=True):
        """Abre o cierra el panel del Asistente IA, suelto o pegado a la derecha (se crea la primera vez)."""
        if self.asistente is None:
            if not visible:
                return
            from .asistente import PanelAsistente
            self.asistente = PanelAsistente(self)
            self.asistente.cerrado.connect(lambda: self.acciones["asistente"].setChecked(False))
            self.addDockWidget(Qt.RightDockWidgetArea, self.asistente)
            self.asistente.poner_suelta(self.prefs["asistente/ventana_suelta"])
        self.acciones["asistente"].setChecked(visible)
        self.asistente.setVisible(visible)
        if visible:
            if self.asistente.isFloating():          # es otra ventana: sin esto el foco no llega al campo
                self.asistente.activateWindow()
            self.asistente.campo.setFocus()

    def ofrecer_plugins(self, doc):
        """P-450: el diseño abierto usa plugins que no están activos: una tarjeta ofrece instalar o activar el primero
        y, si quedó listo, abre Plugins con él tildado. Se repite mientras falten y la persona avance."""
        from .dialogo_plugins import DialogoPluginFaltante
        for _ in range(len(doc.plugins_faltantes())):
            if not (faltan := doc.plugins_faltantes()):
                return
            tarjeta = DialogoPluginFaltante(faltan, self)
            if not tarjeta.exec() or not tarjeta.instalado:
                return
            self.gestionar_plugins(marcar=tarjeta.instalado)
            if doc.plugins_faltantes()[:1] == faltan[:1]:      # no lo activó: no se insiste
                return

    def gestionar_plugins(self, _marcado=False, marcar=None):
        from .dialogo_plugins import DialogoPlugins
        antes = _plugins_activados()
        dlg = DialogoPlugins(self, marcar)
        dlg.exec()
        if _plugins_activados() != antes:      # también un .omplugin recién autorizado con su tarjeta (P-442)
            self._aplicar_activados(antes)
        if dlg.tarea:            # «Correr tarea…»: sobre la ventana, para que el resultado se vea y Ctrl+Z ande
            from .dialogo_tarea_nativa import DialogoTareaNativa
            DialogoTareaNativa(dlg.tarea, self.doc, self).exec()

    def _aplicar_activados(self, antes):
        """P-407: lo recién activado se carga ya; para quitar uno hay que volver a abrir. Se avisa (UX-19)."""
        ahora, fallos = _plugins_activados(), []
        for nombre in sorted(ahora):
            if nombre not in antes:
                try:
                    self.recargar_plugin(nombre)
                except (ValueError, OSError) as exc:
                    fallos.append(" ".join(str(exc).split())[:150])
        if fallos:
            QMessageBox.warning(self, NOMBRE_APP, "\n".join(fallos))
        if antes - set(ahora):
            docs = {id(d): d for d in (self.doc, *(p.doc for p in self._pestanas))}.values()
            for doc in docs:        # B-2153: desactivado o desinstalado, sus dibujos (también los fijos) se van ya
                for nombre in antes - set(ahora):
                    sdk_vista.quitar_capas_de(doc, nombre)
            QMessageBox.information(self, NOMBRE_APP, "Para quitarlo, cerrá OmniCAD y volvé a abrirlo.")
        elif not fallos:
            self.mensaje("✓ Plugin activado: está en UTILIDADES › COMPLEMENTOS")

    def preguntar_plugin(self, texto, opciones, defecto=None):
        """P-509 · `sdk.preguntar`: un cuadro con un botón por opción; devuelve la elegida o None si lo cerraron."""
        caja = QMessageBox(QMessageBox.Question, NOMBRE_APP, texto, QMessageBox.NoButton, self)
        botones = {caja.addButton(o, QMessageBox.ActionRole): o for o in opciones}
        if defecto is not None:
            caja.setDefaultButton(next(b for b, o in botones.items() if o == defecto))
        caja.exec()
        return botones.get(caja.clickedButton())

    def recargar_plugin(self, nombre, ruta=None, aceptados=()):
        """P-407 (ver `recarga_plugins`): lo usan Archivo › Administrar plugins y, para agentes, la herramienta reload_plugin."""
        from . import recarga_plugins
        return recarga_plugins.recargar(self, nombre, ruta, aceptados)

    def preferencias(self, _marcado=False, pagina="general"):
        dlg = DialogoPreferencias(self.prefs, self, pagina)
        dlg.aplicado.connect(self._aplicar_ahora)           # Aplicar: en el acto
        # Vista previa antes de Aplicar: una sola vez por tanda de cambios (FL-8): arrastrar un control o pasar por las
        # tarjetas de temas repintaba toda la aplicación en cada paso (0,3-1 s cada uno).
        dlg.tema_elegido.connect(lambda clave: self._pedir_previa("tema", self.aplicar_tema, clave))
        dlg.apariencia_cambiada.connect(lambda: self._pedir_previa("tema", self.aplicar_tema, dlg.tema_actual()))
        dlg.graficos_cambiados.connect(lambda: self._pedir_previa("preferencias", self.aplicar_preferencias, dlg.tema_actual()))
        dlg.asas_cambiadas.connect(lambda: self._pedir_previa("asas", self._aplicar_estilo_asas))
        dlg.colores_cambiados.connect(lambda: self._con_espera(self._aplicar_colores_boceto))
        dlg.rejected.connect(self._cancelar_previa)         # Cancelar: vuelve al tema guardado
        self._dlg_previa = dlg
        try:
            dlg.exec()
        finally:
            self._dlg_previa = None

    def _con_espera(self, funcion, *args):
        """Corre lo pesado con la barra «Aplicando…» visible: se repinta la barra antes (el resto se congela)."""
        dlg = self._dlg_previa
        if dlg is None:
            return funcion(*args)
        dlg.mostrar_espera(True)
        dlg.barra_espera.repaint()
        try:
            return funcion(*args)
        finally:
            dlg.mostrar_espera(False)

    def _pedir_previa(self, clave, funcion, *args):
        """El control ya se movió; lo pesado (repintar con el tema y la tipografía nuevos) se hace al terminar la tanda."""
        self._previa_pendiente = [p for p in self._previa_pendiente if p[0] != clave] + [(clave, funcion, args)]
        self._t_previa.start()

    def _aplicar_previa(self):
        pendientes, self._previa_pendiente = self._previa_pendiente, []
        for _clave, funcion, args in pendientes:
            self._con_espera(funcion, *args)

    def _aplicar_ahora(self):
        """Aplicar: lo pendiente (p. ej. el estilo de las asas) se aplica ahora, y después todo lo guardado."""
        self._t_previa.stop()
        self._aplicar_previa()
        self._con_espera(self.aplicar_preferencias)

    def _cancelar_previa(self):
        self._t_previa.stop()
        graficos = any(k in ("preferencias", "asas") for k, *_ in self._previa_pendiente)
        self._previa_pendiente = []
        # reject() ya repuso las preferencias y avisó qué grupos cambiaron.
        if graficos:
            self._con_espera(self.aplicar_preferencias)
        else:
            self._con_espera(self.aplicar_tema)

    def ayuda_comando(self, accion=None):
        """Ctrl+/ como en Fusion: la ayuda del comando que está bajo el ratón (botón de la cinta o fila de un
        menú), con su descripción, dónde está y su atajo."""
        if accion is None:
            from PySide6.QtGui import QCursor
            w = QApplication.widgetAt(QCursor.pos())
            while w is not None and accion is None:
                if isinstance(w, QMenu):
                    accion = w.activeAction()
                elif isinstance(w, QToolButton):
                    accion = w.defaultAction()
                w = w.parentWidget()
        if accion is None or not accion.text():
            tecla = self.acciones["ayuda_comando"].shortcut().toString()
            QMessageBox.information(self, "Ayuda", "Pasá el ratón sobre un comando de la cinta o de un menú y "
                                    + (f"pulsá {tecla} para ver su ayuda." if tecla else "elegí «Ayuda del comando»."))
            return None
        nombre = accion.text().split("\t")[0]
        texto = (accion.toolTip() or f"<b>{nombre}</b>").replace(self._pie_ayuda(), "")
        if not accion.isEnabled():
            texto += "<br><br><i>Ahora no está disponible (puede pedir algo elegido o estar fuera de este entorno).</i>"
        caja = QMessageBox(self)
        caja.setWindowTitle(f"Ayuda: {nombre}")
        caja.setTextFormat(Qt.RichText)
        caja.setText(texto)
        if not accion.icon().isNull():
            caja.setIconPixmap(accion.icon().pixmap(48, 48))
        caja.setStandardButtons(QMessageBox.Ok)
        caja.open()
        self._caja_ayuda = caja
        return caja

    def _crear_menu_unidades(self):
        """Menú de «Unidades: mm, g ▾» en la barra de abajo: las unidades con que el documento MUESTRA las medidas
        (medir, propiedades, lista de materiales, globos de los campos). Se guardan con el proyecto. El modelo sigue
        en mm y g y los campos de entrada toman mm si se escribe un número solo: para otra unidad, «2 in» o «5 cm».
        La precisión es la misma preferencia que Preferencias › Visualización de unidad y valor."""
        m = QMenu(self)
        m.setToolTipsVisible(True)
        nota = ("Cómo se muestran las medidas de este documento. Los campos siguen tomando milímetros si escribís un "
                "número solo; para otra unidad escribila: 2 in, 5 cm.")
        self._acciones_unidad = {}
        for titulo, magnitud, unidades in (
                ("Longitud", "longitud", [("mm", "Milímetro (mm)"), ("cm", "Centímetro (cm)"), ("m", "Metro (m)"),
                                          ("in", "Pulgada (in)"), ("ft", "Pie (ft)")]),
                ("Masa", "masa", [("g", "Gramo (g)"), ("kg", "Kilogramo (kg)"), ("lb", "Libra (lb)")])):
            m.addAction(titulo).setEnabled(False)                  # el título del grupo (addSection no se ve con el tema)
            grupo = QActionGroup(m)
            for u, texto in unidades:
                a = m.addAction(texto)
                a.setCheckable(True)
                a.setToolTip(nota)
                a.triggered.connect(lambda _=False, magnitud=magnitud, u=u: self.elegir_unidad(magnitud, u))
                grupo.addAction(a)
                self._acciones_unidad[(magnitud, u)] = a
        m.addSeparator()
        precision = m.addMenu("Precisión")
        grupo = QActionGroup(precision)
        for n in range(6):
            a = precision.addAction("0" if n == 0 else "0." + "123456"[:n])
            a.setCheckable(True)
            a.setData(n)
            a.triggered.connect(lambda _=False, n=n: self._pref_unidades("unidades/precision", n))
            grupo.addAction(a)
        ceros = m.addAction("Ocultar ceros finales")
        ceros.setCheckable(True)
        ceros.triggered.connect(lambda v: self._pref_unidades("unidades/ocultar_ceros", bool(v)))
        m.addSeparator()
        m.addAction("Preferencias de unidades…").triggered.connect(lambda: self.preferencias(pagina="valores"))

        def sincronizar():                  # Preferencias puede haberlas cambiado desde la última vez
            self._actualizar_unidades()
            for a in grupo.actions():
                a.setChecked(a.data() == self.prefs["unidades/precision"])
            ceros.setChecked(bool(self.prefs["unidades/ocultar_ceros"]))
        m.aboutToShow.connect(sincronizar)
        self.menu_unidades = m
        self.timeline.unidades.setMenu(m)

    def abrir_caja_herramientas(self):
        """Tecla S: la caja de herramientas junto al ratón (atajos de boceto si hay un boceto abierto)."""
        from .caja_herramientas import CajaHerramientas
        if self.caja is None:
            self.caja = CajaHerramientas(self.acciones, self.prefs, self)
        pos = self.caja.pos_raton()
        if not self.rect().contains(pos):
            pos = self.rect().center()
        self.caja.abrir("boceto" if self.modo_boceto.activo else "diseno", pos)

    def _guardar_color_componente(self, activo):
        self.prefs["timeline/color_componente"] = activo

    def _pref_unidades(self, clave, valor):
        self.prefs[clave] = valor
        self.aplicar_preferencias()

    def elegir_unidad(self, magnitud, unidad):
        """«Unidades» de la barra de abajo: cambia cómo muestra las medidas el documento (`Documento.fijar_unidades`)."""
        self._intentar(lambda: self.doc.fijar_unidades(**{magnitud: unidad}))
        from .medidas import texto_medidas
        self.info_seleccion(texto_medidas(self.seleccion, self._estado_visible()))    # lo elegido, en la unidad nueva

    def _actualizar_unidades(self):
        """Lleva las unidades del documento al formato de pantalla, al botón de la barra y a sus casillas."""
        u = self.doc.unidades
        formato.configurar_unidades(u["longitud"], u["masa"])
        self.timeline.unidades.setText(f"Unidades: {u['longitud']}, {u['masa']}  ▾")
        if not isValid(self.menu_unidades) or not all(isValid(a) for a in self._acciones_unidad.values()):
            self._crear_menu_unidades()         # B-591: Qt ya borró el menú (o sus acciones); un QAction muerto cortaba `_actualizar`
        for (magnitud, unidad), a in self._acciones_unidad.items():
            a.setChecked(u[magnitud] == unidad)

    def _mostrar_panel_datos(self, visible):
        self.panel_datos.setVisible(visible)
        self.prefs["vista/panel_datos"] = bool(visible)

    def _mostrar_elemento(self, clave, visible):
        {"ver_navegador": self.navegador, "ver_viewcube": self.area.viewcube, "ver_barra_nav": self.barra_nav,
         "ver_timeline": self.timeline}[clave].setVisible(visible)
        if clave == "ver_barra_nav":
            self.area.reubicar()       # el cartel se va con la barra y las tarjetas recuperan el lugar

    def _instalar_filtros_cinta(self):
        # B-770: al reconstruir una página, sus menús son nuevos.
        if hasattr(self, "_filtro_mas"):
            for menu in self.cinta.findChildren(QMenu):
                menu.installEventFilter(self._filtro_ayuda)
                menu.installEventFilter(self._filtro_mas)

    def _guardar_cinta(self, personal):
        """Guarda lo que se soltó en la cinta (P-187): solo las secciones que difieren de fábrica."""
        self.prefs["cinta/personal"] = cinta_personal.a_texto(cinta_personal.diferencias(cinta_personal.efectivas(personal)))
        self._instalar_filtros_cinta()

    def _al_fallar_imagen(self, texto):
        """El visor no pudo dibujar una imagen: se dice abajo, y la tarjeta abierta se rehace (ver `Lienzo.construir`)."""
        self.mensaje(texto)
        if self.panel is not None:
            self.panel._programar()

    def mensaje(self, texto, ms=5000):
        """Aviso temporal en la barra del timeline (Fusion no tiene barra de estado)."""
        self._t_mensaje.start(ms)          # antes: con el reloj andando, `_mostrar_estado` sabe que es un aviso
        self._mostrar_estado(texto)

    def mensaje_suave(self, texto, ms=5000):
        """Como `mensaje`, pero sin pisar otro que todavía se ve (avisos que nadie pidió)."""
        if not self._t_mensaje.isActive():
            self.mensaje(texto, ms)

    def info_seleccion(self, texto):
        """Medidas de lo elegido abajo a la derecha, como Fusion ("1 línea de boceto | Longitud: 123.698 mm").
        Con texto vacío vuelve el resumen del documento."""
        self._info_sel = texto or ""
        if self._info_sel:
            self._t_mensaje.stop()              # elegir algo es lo último que hizo el usuario: manda sobre un aviso
        if not self._t_mensaje.isActive():
            self._mostrar_estado(self._info_sel or self._texto_estado)

    def aviso_flotante(self, texto, nivel="advertencia", detalle=None):
        """Aviso abajo a la derecha de la vista ("1 advertencia(s)" + texto + "Más información"). En Inicio la vista está
        tapada: sale ahí y queda hasta cerrarlo o pasar a un diseño (B-2107)."""
        if self.paginas.currentWidget() is not self.pagina_inicio:
            return self.area.toast.mostrar(texto, nivel, detalle)
        aviso = self._aviso_inicio
        if aviso is None:
            aviso = self._aviso_inicio = AvisoFlotante(self.pagina_inicio)
            self.pagina_inicio.layout().addWidget(aviso, 0, Qt.AlignRight)
        elif not aviso.isHidden():      # dos al arrancar: «Más información» cuenta los dos
            detalle = f"{aviso._detalle}\n\n{detalle or texto}"
        aviso.mostrar(texto, nivel, detalle, fijo=True)

    def _avisos_al_diseno(self):
        """B-2107: el aviso que no se cerró en Inicio sigue en el diseño que se abre."""
        aviso = self._aviso_inicio
        if aviso is not None and not aviso.isHidden() and self.paginas.currentWidget() is self.trabajo:
            aviso.hide()
            self.area.toast.mostrar(aviso.texto.text(), aviso._nivel, aviso._detalle)

    def avisar_plugins(self):
        """Al abrir: un plugin activo que no cargó (antes solo faltaban sus botones) o uno de fábrica sin actualizar."""
        def nombres(ids):
            return f"«{ids[0]}»" if len(ids) == 1 else f"{len(ids)} plugins"
        if fallos := sorted(sdk.ERRORES_CARGA):
            texto = f"No cargó {nombres(fallos)}: ver Archivo › Administrar plugins"
            detalle = "\n".join(f"{n}: {sdk.ERRORES_CARGA[n]}" for n in fallos)
        elif nuevos := [n for n in sorted(sdk_fabrica.PENDIENTES) if sdk_fabrica.pide_permisos(n)]:
            texto = f"Actualizar {nombres(nuevos)} pide tu permiso"
            detalle = "Archivo › Administrar plugins › Actualizar… (si está activo, destildalo y reiniciá)."
        else:
            return
        self.aviso_flotante(texto[:60], detalle=detalle)

    def _anunciar_avisos(self):
        """Cuando un paso del timeline pasa a tener aviso o error, lo anuncia con el aviso flotante."""
        if self.modo_boceto.activo:         # B-695: al teclear un texto los pasos posteriores pasan por estados a medias
            return
        actuales = {(i, r.estado, r.mensaje) for i, r in enumerate(self.doc.resultados) if r.estado in ("aviso", "error")}
        nuevos = sorted(actuales - (self._avisos_vistos or set()))
        primera = self._avisos_vistos is None
        self._avisos_vistos = actuales
        if nuevos and not primera:
            i, estado, texto = nuevos[-1]
            nombre = self.doc.operaciones[i].nombre if i < len(self.doc.operaciones) else ""
            self.aviso_flotante(texto or "El paso no se pudo calcular.", "error" if estado == "error" else "advertencia",
                                f"{nombre}: {texto}" if nombre else texto)

    def _mostrar_estado(self, texto):
        etiqueta = self.timeline.estado
        etiqueta.setToolTip(texto)
        medidas = etiqueta.fontMetrics()
        ancho = min(560, etiqueta.contentsRect().width())
        if medidas.horizontalAdvance(texto) > ancho and texto == self._texto_estado:
            texto = texto.replace("cuerpo(s)", "cuerpo" if len(self.doc.estado_final.cuerpos) == 1 else "cuerpos")
            texto = texto.replace("paso(s)", "paso" if len(self.doc.operaciones) == 1 else "pasos")
        entero = etiqueta.toolTip()
        # B-2340: un aviso que no entra sale entero en la franja; abajo queda el resumen, no el aviso cortado
        aviso = (self._t_mensaje.isActive() and entero != self._texto_estado
                 and medidas.horizontalAdvance(texto) > ancho)
        self.timeline.avisar_en_franja(entero if aviso else "")
        if aviso:
            texto = self._texto_estado
        etiqueta.setText(medidas.elidedText(texto, Qt.ElideRight, ancho))

    def _foco_en_boton(self, _antes, ahora):
        if isinstance(ahora, QAbstractButton) and not ahora.property("espacio_propio"):
            ahora.installEventFilter(self._espacio_en_botones)
            ahora.setProperty("espacio_propio", True)

    def eventFilter(self, objeto, evento):
        if objeto is self.timeline.estado and evento.type() == QEvent.Resize:
            self._mostrar_estado(objeto.toolTip())
        return super().eventFilter(objeto, evento)

    # ------------------------------------------------------------ documento
    def _calculando(self, op):
        """Aviso en la barra del timeline antes de ejecutar un paso: una booleana grande tarda segundos y la ventana
        no atiende eventos mientras tanto, así que se pinta ya (sin bucle de eventos)."""
        texto = f"Calculando {op.nombre}…"
        ya_pintado = self.timeline.estado.toolTip() == texto       # repintar cuesta ~15 ms: no en cada vista previa seguida
        self.mensaje(texto, 30000)
        if not ya_pintado:
            self.timeline.estado.repaint()
        QTimer.singleShot(0, self, self._fin_calculo)      # corre al volver al bucle de eventos: terminó de calcular

    def _fin_calculo(self):
        """El aviso de `_calculando` no espera sus 30 s: una vista previa o Cancelar no pasan por `_actualizar` (B-135)."""
        if self.doc._esperando_hijo:                       # `_esperando_calculo` atiende eventos con el hijo calculando
            QTimer.singleShot(100, self, self._fin_calculo)
        elif self.timeline.estado.toolTip().startswith("Calculando"):
            self._t_mensaje.stop()
            self._mostrar_estado(self._info_sel or self._texto_estado)

    def _esperando_calculo(self, segundos):
        """Un hijo calcula por la ventana (B-48): pasado 1 s lo dice con los segundos y la deja repintar y atender
        al sistema (sin teclado ni mouse, para no tocar el documento a mitad de un cambio). Esc o Cancelar lo cortan."""
        if segundos >= 1:
            self.mensaje(f"Calculando en un proceso aparte… {int(segundos)} s (Esc cancela)", 1500)
        app = QApplication.instance()
        app.installEventFilter(self._espera)
        try:
            app.processEvents()
        finally:
            app.removeEventFilter(self._espera)
        if self._espera.cancelado:
            self._espera.cancelado = False
            raise aislado.Cancelado("lo cancelaste")

    def set_documento(self, doc):
        """Muestra `doc` en la pestaña actual, en lugar del que tenía (pruebas, puente, recuperar). Para abrirlo aparte,
        en su pestaña: `abrir_en_pestana`."""
        anterior = self.doc
        if not self._pestanas:
            self._indice_doc = self.pestanas.agregar(doc.nombre, doc.modificado, doc.ruta)
            self._pestanas.append(Pestana(doc))
        else:
            self._pestanas[self._indice_doc] = Pestana(doc)
        self.paginas.setCurrentWidget(self.trabajo)
        self.pestanas.poner_actual(self._indice_doc)
        self._mostrar_documento(doc)
        if anterior is not None and all(p.doc is not anterior for p in self._pestanas):
            anterior.cerrar()

    def _mostrar_documento(self, doc, pestana=None):
        """Pone `doc` a la vista. Con `pestana` vuelve a su cámara y a lo que tenía elegido (sin recalcular nada)."""
        if self.doc is not None:
            self.menu_vista.salir()
        self.visor.guardadas = {}                        # VEL-22: las del documento anterior no se arrastran
        if self.area.toast.accion:      # B-2470: «Calcular todo» era del documento anterior
            self.area.toast.hide()
        if self.doc is not None and self._actualizar in self.doc._oyentes:
            self.doc.desuscribir(self._actualizar)       # queda abierto en su pestaña: sus cambios no repintan este
        if self.dlg_parametros is not None:
            self.dlg_parametros.close()
        if self.modo_boceto.activo:
            self._cerrar_panel_de_boceto()
            self.modo_boceto.cancelar()
        self._cancelar_eleccion()
        self.doc = doc
        self._rotulo_macro()
        from . import comando
        if comando.PREVIA_APARTE:       # FL-9: las previas van al trabajador: que tenga el documento armado antes de la primera
            # P-225: el texto de un STEP que el trabajador ya tiene no viaja otra vez (`aislado._receta_liviana`)
            aislado.precalentar(doc.a_dict(), doc)
        elif not doc._prevuelo_corresponde():        # un documento chico no necesita el trabajador: su memoria se libera
            aislado.cerrar_trabajador()
        doc.al_calcular = self._calculando
        doc.al_esperar = self._esperando_calculo
        self._avisos_vistos = None
        ocultos = doc.propiedad("__navegador__", "ocultos", [])
        self.ocultos = set(ocultos) if isinstance(ocultos, list) and all(isinstance(i, str) for i in ocultos) else set()
        self._consumidos = {}               # B-755: {id de la extrusión: bocetos que ocultó al aceptarla}
        self.seleccion = []                 # B-2157: la del documento anterior no se busca (ni se mide) en este
        self.vis = dict(VISIBILIDAD_INICIAL)
        doc.suscribir(self._actualizar)
        self._actualizar()
        self._seleccionar([])           # lo elegido era del documento anterior (y la tira de sugeridos con ello)
        camara_guardada = False
        try:                            # B-1235: estilo, entorno, efectos y cámara que guarda el documento
            self.aplicar_estado_visor()
            camara_guardada = bool(self._visor_aplicado.get("camara"))
        except (AttributeError, KeyError, TypeError, ValueError):     # archivo ajeno con datos rotos: se abre igual
            self.mensaje("La vista guardada en el archivo está dañada: se muestra la vista normal.", 8000)
        if hasattr(self, "comentarios"):
            self.comentarios.set_documento(doc)
        if self.asistente is not None:
            self.asistente.revisar_instrucciones()
        if pestana is None or pestana.camara is None:
            if not camara_guardada:     # con cámara guardada no se encuadra encima
                QTimer.singleShot(0, self.visor, self.visor.encuadrar)
            return
        self.visor._poner_camara(pestana.camara)
        self.visor._orto_cara = pestana.orto_cara
        self.visor.update()
        try:
            self._seleccionar(hits_al_dia(pestana.seleccion, pestana.estado_seleccion, self._estado_visible(),
                                          self.mallas_visor(), estricto=True) if pestana.seleccion else [])
        except (KeyError, ValueError, AttributeError):  # lo elegido ya no existe: queda sin elegir
            self._seleccionar([])

    # ------------------------------------------------------------ pestañas de documento (P-255)
    def _refrescar_pestana(self):
        if self._pestanas:
            self.pestanas.refrescar(self._indice_doc, self.doc.nombre, self.doc.modificado, self.doc.ruta)

    def _poner_miniatura(self):
        if self._pestanas and self.visor.isVisible() and self.paginas.currentWidget() is self.trabajo:
            imagen = self.visor.grabFramebuffer()
            lado = min(imagen.width(), imagen.height())     # el cuadrado del medio, donde está la pieza encuadrada
            imagen = imagen.copy((imagen.width() - lado) // 2, (imagen.height() - lado) // 2, lado, lado).scaled(
                2 * LADO_MINIATURA, 2 * LADO_MINIATURA, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            self.pestanas.poner_miniatura(self._indice_doc, QIcon(QPixmap.fromImage(imagen)))

    def _guardar_estado_pestana(self):
        p = self._pestanas[self._indice_doc]
        p.por_autoguardar = bool(p.doc.modificado)     # atrás no cambia: un autoguardado más alcanza
        p.camara, p.orto_cara = self.visor._camara(), self.visor._orto_cara
        p.seleccion, p.estado_seleccion = list(self.seleccion), self._estado_seleccion
        p.mallas = dict(self.visor._cache)

    def _al_elegir_pestana(self, i):
        if i >= 0:
            self.cambiar_pestana(i)
        elif not self.mostrar_inicio():
            self.pestanas.poner_actual(self._indice_doc)

    def mostrar_inicio(self):
        """La casa: la pantalla Inicio en lugar de la cinta, la vista y el timeline. El documento sigue abierto.
        False si un boceto no se pudo terminar."""
        self._cerrar_viva()
        if not self._salir_de_boceto():
            return False
        self.menu_vista.salir()
        self._preparar_inicio()
        self.paginas.setCurrentWidget(self.pagina_inicio)
        self.pestanas.poner_actual(-1)
        self.inicio_mostrado.emit()
        return True

    def _preparar_inicio(self):
        """La pantalla Inicio (P-256), al día. Se arma la primera vez que se pide: no suma tiempo al arranque."""
        en_uso = [proyecto.ruta_autoguardado(p.doc) for p in self._pestanas]    # lo abierto no es «recuperable»
        if self.inicio is not None:
            self.inicio.recargar(en_uso)
            return
        self.inicio = i = PantallaInicio(self.prefs, en_uso=en_uso)
        i.nuevo.connect(self._nuevo_desde_inicio)
        i.abrir.connect(self.abrir)
        i.importar.connect(self.abrir)                  # «Abrir» ya acepta STEP, STL, .f3d y DXF, en su pestaña
        i.abrir_ruta.connect(self._abrir_reciente)
        i.continuar.connect(self._abrir_reciente)
        i.recuperar.connect(self._recuperar_desde_inicio)
        i.secundario.connect(self._secundario_desde_inicio)
        i.aviso.connect(lambda texto: self.mensaje(texto, 8000))
        i.recientes_cambiados.connect(lambda: self.panel_datos.recargar())
        self.pagina_inicio.layout().addWidget(i)

    def _volver_al_diseno(self):
        if self.paginas.currentWidget() is self.pagina_inicio:
            self.cambiar_pestana(self._indice_doc)

    def _nuevo_desde_inicio(self, unidad):
        self._cerrar_viva()
        if self._salir_de_boceto():
            doc = Documento()
            doc.fijar_unidades(longitud=unidad)
            doc.modificado = False                      # elegir la unidad no es un cambio que haya que guardar
            self.abrir_en_pestana(doc, reemplazar_vacio=False)

    def _secundario_desde_inicio(self, clave):
        """Accesos secundarios de Inicio: destinos reales de la ventana, sin salir de ella."""
        if clave == "preferencias":
            self.preferencias(pagina="general")
        elif clave == "atajos":
            self.preferencias(pagina="atajos")
        elif clave == "plugins":
            self.gestionar_plugins()
        elif clave == "acerca":
            self.acerca_de()

    def _recuperar_desde_inicio(self):
        self.verificar_autoguardado_huerfano()
        self._preparar_inicio()                         # lo abierto o suprimido deja de ofrecerse

    def cambiar_pestana(self, i):
        """Pone a la vista el documento `i` con su deshacer, su cámara, su selección y sus mallas, sin recalcularlo.
        False si no se pudo (un boceto que no terminó)."""
        if not 0 <= i < len(self._pestanas):
            return False
        if i != self._indice_doc:
            self._cerrar_viva()
        if i != self._indice_doc and not self._salir_de_boceto():
            self.pestanas.poner_actual(self._indice_doc)
            return False
        self.paginas.setCurrentWidget(self.trabajo)
        self.pestanas.poner_actual(i)
        if i == self._indice_doc:
            return True
        self._guardar_estado_pestana()
        self._indice_doc, p = i, self._pestanas[i]
        self.visor._cache.update(p.mallas)
        self._mostrar_documento(p.doc, p)
        return True

    def _pestana_vecina(self, paso):
        if self._pestanas:
            self.cambiar_pestana((self._indice_doc + paso) % len(self._pestanas))

    def abrir_en_pestana(self, doc, reemplazar_vacio=True):
        """`doc` en una pestaña nueva, que queda a la vista. Con `reemplazar_vacio`, un «Sin título» sin tocar deja su
        lugar (abrir un archivo al arrancar no deja una pestaña vacía atrás)."""
        self._cerrar_viva()
        actual = self._pestanas[self._indice_doc].doc if self._pestanas else None
        if actual is None or (reemplazar_vacio and not actual.modificado and not actual.operaciones and not actual.ruta):
            self.set_documento(doc)
            return
        self._guardar_estado_pestana()
        self._pestanas.append(Pestana(doc))
        self._indice_doc = self.pestanas.agregar(doc.nombre, doc.modificado, doc.ruta)
        self.paginas.setCurrentWidget(self.trabajo)
        self.pestanas.poner_actual(self._indice_doc)
        self._mostrar_documento(doc)

    def cerrar_pestana(self, i=None, descartar=False):
        """× de una pestaña (Ctrl+W: la actual). Con cambios la pone a la vista y pregunta Guardar / No guardar / Cancelar;
        con `descartar` (agentes) no pregunta y borra su autoguardado. Cerrar la última deja un diseño nuevo."""
        i = self._indice_doc if i is None else i
        if not 0 <= i < len(self._pestanas):
            return False
        doc = self._pestanas[i].doc
        if not descartar and doc.modificado and not self.cambiar_pestana(i):
            return False
        if i == self._indice_doc:
            self._cerrar_viva()
        if i == self._indice_doc and not self._salir_de_boceto():
            return False
        if descartar:
            proyecto.borrar_autoguardado(doc)
        elif i == self._indice_doc and not self._confirmar_descartar():
            return False
        if len(self._pestanas) == 1:
            self.set_documento(Documento())
            return True
        del self._pestanas[i]
        self.pestanas.quitar(i)
        if i < self._indice_doc:
            self._indice_doc -= 1
        elif i == self._indice_doc:
            self._indice_doc = j = min(i, len(self._pestanas) - 1)
            self.visor._cache.update(self._pestanas[j].mallas)
            self._mostrar_documento(self._pestanas[j].doc, self._pestanas[j])
            self.paginas.setCurrentWidget(self.trabajo)
        self.pestanas.poner_actual(-1 if self.paginas.currentWidget() is self.pagina_inicio else self._indice_doc)
        doc.cerrar()
        return True

    def listar_pestanas(self):
        """Las pestañas para los agentes (`list_document_tabs`)."""
        return {"tabs": [{"index": i, "name": p.doc.nombre, "path": p.doc.ruta, "modified": bool(p.doc.modificado),
                          "steps": len(p.doc.operaciones), "active": i == self._indice_doc}
                         for i, p in enumerate(self._pestanas)],
                "home_visible": self.paginas.currentWidget() is self.pagina_inicio}

    def abrir_pestana(self, ruta=None):
        """`open_document_tab`: un proyecto en su pestaña (o la suya si ya está abierto), o sin `ruta` un diseño nuevo.
        Sin diálogos: un archivo que no abre lanza su error y lo informa la herramienta."""
        abierta = next((i for i, p in enumerate(self._pestanas) if misma_ruta(p.doc.ruta, ruta)), None)
        if ruta is None:
            self.abrir_en_pestana(Documento(), reemplazar_vacio=False)
        elif abierta is not None:
            self.cambiar_pestana(abierta)
        else:
            self._abierto(proyecto.abrir(ruta, self._esperando_calculo, trabajador=_previa_aparte()), ruta, ruta, None)
        return self.listar_pestanas()

    def _actualizar_deshacer(self):
        """Dentro del boceto valen el Deshacer y el Rehacer del editor (historial propio): quedan activos siempre, no
        según el documento (que en un boceto nuevo todavía no tiene nada que deshacer ni rehacer)."""
        en_boceto = getattr(self, "modo_boceto", None) is not None and self.modo_boceto.activo
        self.acciones["deshacer"].setEnabled(en_boceto or self.doc.puede_deshacer() or self.arrastre.mostrado)
        self.acciones["rehacer"].setEnabled(en_boceto or self.doc.puede_rehacer())

    def _ajustar_vista(self):
        lz = self.modo_boceto.lienzo if self.modo_boceto.activo else self.vectores.activo
        ajustar = lz.encuadrar if lz is not None and (self.modo_boceto.activo or lz.objetos.seleccion()) else self.visor.encuadrar
        self.visor.animar_vista(ajustar)

    def _juntar_basura(self):
        if QApplication.mouseButtons() != Qt.NoButton:      # arrastrando: después
            self._t_basura.start()
            return
        gc.unfreeze()
        gc.collect()
        gc.freeze()

    def pintar_capas_de_plugin(self):
        vista_plugins.pintar_capas_documento(self.visor, self.doc)

    def _actualizar(self):
        self._t_basura.start()
        if getattr(self.doc, "_aviso_version", False) and self.doc.calculado_con is None:      # B-2470: ya se rehízo
            self.doc._aviso_version = False
            if self.area.toast.accion:
                self.area.toast.hide()
            self.mensaje("Se calculó todo el diseño con esta versión.", 8000)
        self._actualizar_unidades()
        if self.panel is not None and not self.modo_boceto.activo and self.panel.al_cambiar_documento():
            self._estado_previa = self.panel.ctx.estado        # la previa vieja no tapa el modelo nuevo
        estado = self.doc.estado_final
        self.arrastre.sincronizar()
        self._refrescar_visibilidad()
        vista_plugins.pintar_capas_documento(self.visor, self.doc)
        self.timeline.actualizar(self.doc)
        modificado = " *" if self.doc.modificado else ""
        self.setWindowTitle(f"{self.doc.nombre}{modificado} — {NOMBRE_APP} {VERSION}")
        self._refrescar_pestana()
        self._t_miniatura.start()
        self._actualizar_deshacer()
        errores = sum(1 for r in self.doc.resultados if r.estado == "error")
        avisos = sum(1 for r in self.doc.resultados if r.estado == "aviso")
        texto = f"{len(estado.cuerpos)} cuerpo(s) · {len(self.doc.operaciones)} paso(s)"
        if errores:
            texto += f" · ⚠ {errores} con error"
        if avisos:
            texto += f" · {avisos} con aviso"
        self._texto_estado = texto
        if hasattr(self, "comentarios") and self.comentarios.doc is self.doc:
            self.comentarios.actualizar()
            self.area.reubicar()
        if self.timeline.estado.toolTip().startswith("Calculando"):
            self._t_mensaje.stop()              # terminó: el aviso de `_calculando` no espera sus 30 s
        if self.seleccion:          # B-2157: resalte y medida de lo elegido, del modelo que quedó
            estado_elegido = self._estado_visible()
            hits = hits_al_dia(self.seleccion, self._estado_seleccion, estado_elegido, self.mallas_visor(), estricto=True)
            self._estado_seleccion = estado_elegido
            if hits is not self.seleccion:
                self._seleccionar(hits, nueva=False)
        if not self._t_mensaje.isActive():
            self._mostrar_estado(self._info_sel or texto)
        self._anunciar_avisos()
        if self.seleccion:
            self._resaltar_origen()         # lo elegido puede venir ahora de otro paso (o ya no existir)

    def _estado_visible(self, previa=True):
        """Mientras se edita un boceto, el modelo se ve como estaba en ese paso (como Fusion). Con un
        comando abierto se ve su vista previa."""
        if previa and self._estado_previa is not None:
            return self._estado_previa
        if self.modo_boceto.activo and self._indice_boceto is not None:
            return self.doc.estado_en(self._indice_boceto)
        return self.doc.estado_final

    def _ocultos_efectivos(self, estado):
        ocultos = set(self.ocultos)
        if not (self.vis["todo"] and self.vis["cuerpos"]):
            ocultos |= set(estado.cuerpos)
        if not (self.vis["todo"] and self.vis["bocetos"]):
            ocultos |= set(estado.bocetos)
        comps_ocultos = set().union(*(familia(estado, k) for k in self.ocultos if k in estado.componentes))
        ocultos |= {cid for cid, c in estado.cuerpos.items() if c.componente and c.componente in comps_ocultos}
        return ocultos | self.menu_vista.escondidos          # P-645: «Solo esto», sin tocar lo que ocultó la persona

    def _refrescar_visibilidad(self):
        self.menu_vista.revisar()
        if self.ocultos:
            self.doc.propiedades.setdefault("__navegador__", {})["ocultos"] = sorted(self.ocultos)
        elif "__navegador__" in self.doc.propiedades:
            datos = self.doc.propiedades["__navegador__"]
            datos.pop("ocultos", None)
            if not datos:
                del self.doc.propiedades["__navegador__"]
        estado, c = self._estado_visible(), self.visor.config
        estado_nav = self._estado_visible(previa=False)     # B-269: la previa solo se muestra en el visor.
        base = self.vis["todo"] and self.vis["origen"]
        c.origen = {clave.strip("_"): base and clave not in self.ocultos for clave, _, _ in ORIGEN}
        construccion = self.vis["todo"] and self.vis["planos"]
        nombres = {o.id: o.nombre for o in self.doc.operaciones}      # renombrar no recalcula: el nombre vigente está en el paso
        c.planos_usuario = [(ident, nombres.get(ident, pl.nombre), pl) for ident, pl in estado.planos.items()
                            if construccion and ident not in self.ocultos]
        c.medidas = estado.medidas
        c.ejes_usuario = [(ident, nombre, (p, d)) for ident, (p, d, nombre) in estado.ejes.items()
                          if construccion and ident not in self.ocultos]
        c.puntos_usuario = [(ident, nombre, p) for ident, (p, nombre) in estado.puntos.items()
                            if construccion and ident not in self.ocultos]
        activo = self.modo_boceto.datos.get("op") if self.modo_boceto.activo else None
        excluir = (activo.id,) if activo is not None else ()
        ocultos = frozenset(self._ocultos_efectivos(estado))
        excluir += self.vectores.sincronizar(estado, ocultos)
        sin_imagen = []
        vigentes = calcomanias_vigentes(self.doc, estado, sin_imagen)  # cada calcomanía con su cuerpo (copias incluidas)
        if sin_imagen and sin_imagen != getattr(self, "_aviso_sin_imagen", None):
            self.aviso_flotante(sin_imagen[0])                  # B-2391: una vez, no en cada refresco
        self._aviso_sin_imagen = sin_imagen
        c.lienzos = [(ident, datos) for ident, datos in vigentes if self.vis["todo"]
                     and ident.split("@")[0] not in self.ocultos
                     and (not datos.get("calcomania") or (self.vis["calcomanias"] and datos["cuerpo"] not in ocultos))]
        muestras = colores_componentes(self.doc, estado)
        apariencias = self._aspectos_visibles(estado, muestras)
        nuevos_previa = {}
        if self._estado_previa is not None and self.panel is not None:       # P-39: el cuerpo nuevo de la previa va azul
            nuevos_previa = {cid: estilo_asas.opacidad("previa") for cid in estado.cuerpos
                             if cid not in self.panel.ctx.estado.cuerpos}      # P-149: su color y opacidad son preferencias
            apariencias = {**apariencias, **{cid: estilo_asas.rgb("previa") for cid in nuevos_previa}}
        caras = self._caras_pintadas(estado, ocultos)
        # P-38: un boceto terminado que ningún paso usa muestra su perfil celeste y su construcción punteada
        libres = capas_boceto.libres(self.doc, estado)
        capas = {k: c for k in estado.bocetos if (c := capas_boceto.elegidas(self.doc, k))}      # P-23e2
        con_cotas = [br for k, br in estado.bocetos.items() if capas.get(k, {}).get("cotas") and k not in ocultos
                     and k not in excluir]
        comp_activo = self.doc.componente_activo()      # ASM-9
        opacidad, opacidad_base = self._opacidades_aspecto(estado, comp_activo)
        for v in self.area.visores:
            v.opacidad = {**opacidad, **nuevos_previa}
            v.bocetos_libres, v.capas_bocetos = libres, capas
            v.set_modelo(estado, ocultos, excluir, apariencias)
            v.set_cotas_bocetos(con_cotas)
            v.set_caras_pintadas(caras)
            v.set_opacidad_caras_aspecto(self._opacidad_caras_aspecto, opacidad_base)
        if self.panel is None or not self.panel.comando.SIN_OP:
            self.aplicar_analisis(estado)
        self.menu_vista.pintar()
        titulo = self.doc.nombre if self.doc.ruta else "(Sin guardar)"
        self.navegador.analisis = [(f"analisis:{n}", n, a.get("visible", True), ICONOS_ANALISIS.get(a["tipo"], "seccion"))
                                   for n, a in self.doc.analisis.items()]
        self.navegador.muestras = ({k: "#%02x%02x%02x" % rgb for k, rgb in (muestras if estado_nav is estado else colores_componentes(self.doc, estado_nav)).items()}
                                   if self.prefs_colores_componente or self.timeline.color_componente else {})
        from .tipos_cuerpo import detalle_cuerpo
        filas_cuerpos = {c.id: (c.id, self.nombre_cuerpo(c), c.tipo, detalle_cuerpo(c))
                         for c in estado_nav.cuerpos.values()}
        self.navegador.componente_activo = comp_activo
        self.navegador.componentes = [
            (k, comp["nombre"] + ("  (activo)" if k == comp_activo else "") + ("  (anclado)" if comp.get("anclado") else ""),
             comp.get("fijo", False),
             [filas_cuerpos[c.id] for c in estado_nav.cuerpos.values() if c.componente == k], comp.get("padre") or "")
            for k, comp in estado_nav.componentes.items()]
        self.navegador.uniones = [(k, u["nombre"]) for k, u in estado_nav.uniones.items()]
        nombres = {o.id: o.nombre for o in self.doc.operaciones}     # el nombre vigente: renombrar no recalcula el estado
        self.navegador.lienzos = [(k, nombres.get(k, d["nombre"]), k not in self.ocultos)
                                  for k, d in estado_nav.lienzos.items() if not d.get("calcomania")]
        self.navegador.calcomanias = [(k, nombres.get(k, d["nombre"])) for k, d in (vigentes if estado_nav is estado else calcomanias_vigentes(self.doc, estado_nav))
                                      if "@" not in k and d.get("calcomania")]
        from ..api.herramientas_navegador import datos_navegador
        organizacion = datos_navegador(self.doc)
        organizacion["conjuntos"].update({f"sel:{n}": {"nombre": n, "miembros": []}      # los de SELECCIONAR (SOL-36)
                                          for n in self.doc.espacios.get("conjuntos_seleccion") or {}})
        self.navegador.organizacion = organizacion
        por_paso = {o.id: r.estado for o, r in zip(self.doc.operaciones, self.doc.resultados, strict=True)
                    if r.estado in ("aviso", "error")}
        self.navegador.estados = {**{k.id: por_paso[k.op_id] for k in estado_nav.cuerpos.values() if k.op_id in por_paso},
                                  **{b.op_id: por_paso[b.op_id] for b in estado_nav.bocetos.values() if b.op_id in por_paso}}
        bocetos_nav = dict(estado_nav.bocetos)
        en_edicion = {}                         # el boceto abierto muestra el estado del editor, no el guardado
        if self.modo_boceto.activo:
            op = self.modo_boceto.datos.get("op")
            if op is not None and op.id in self.doc.estado_final.bocetos:
                bocetos_nav[op.id] = self.doc.estado_final.bocetos[op.id]
                en_edicion[op.id] = (self.modo_boceto.lienzo.resultado if self.modo_boceto.boceto.curvas else None)
        from .navegador import estado_boceto
        self.navegador.actualizar(titulo, [filas_cuerpos[k.id] for k in estado_nav.cuerpos.values()
                                           if not k.componente],
                                  [(b.op_id, nombres.get(b.op_id, b.nombre),
                                    *estado_boceto(en_edicion[b.op_id] if b.op_id in en_edicion
                                                   else b.solver if b.boceto.curvas else None,
                                                   self.modo_boceto.lienzo.b if b.op_id in en_edicion else b.boceto))
                                   for b in bocetos_nav.values()], self.ocultos, self.vis,
                                  [(i, nombres.get(i, pl.nombre), "plano_desfase") for i, pl in estado_nav.planos.items()] +
                                  [(i, nombres.get(i, n), "eje_arista") for i, (_p, _d, n) in estado_nav.ejes.items()] +
                                  [(i, nombres.get(i, n), "punto_vertice") for i, (_p, n) in estado_nav.puntos.items()],
                                  list(self.doc.vistas))

    def propiedades_analisis(self, estado):
        """Las propiedades del documento con lo que la vista no muestra (ojo, componente o carpeta Cuerpos ocultos), para
        que un análisis no corte ni pinte lo oculto (B-311; B-357: también la previa de los comandos)."""
        return dict(self.doc.propiedades, __navegador__={"ocultos": sorted(self._ocultos_efectivos(estado))})

    def aplicar_analisis(self, estado=None):
        """Dibuja los análisis visibles del navegador (sección, cebra, curvatura…) sobre el modelo."""
        from . import analisis_vista
        estado = self._estado_visible() if estado is None else estado
        propiedades = self.propiedades_analisis(estado)
        resultados, centros, perdidos = [], [], set()
        # con el historial retrocedido o en un paso anterior, la referencia todavía no existe: no es que falte
        entero = self.doc.marcador >= len(self.doc.operaciones) and estado is self.doc.estado_final
        for nombre, a in [*self.menu_vista.analisis(), *self.doc.analisis.items()]:    # P-645: entra en los 4 cortes
            if not a.get("visible", True):
                continue
            try:
                resultados.append(analisis_vista.calcular(a["tipo"], a["params"], estado, propiedades))
                if a["tipo"] == "centro_masa" and resultados[-1]["capas"]:
                    centros.append((nombre, np.asarray(resultados[-1]["capas"][0][1][0], float)))
            except Exception as e:  # noqa: BLE001 — un análisis cuya referencia se perdió no rompe la vista
                log.warning("Análisis %s: %s", nombre, e)
                if entero and isinstance(e, ent.ErrorReferencia):   # B-2345: antes desaparecía sin decir nada; una vez
                    perdidos.add((id(self.doc), nombre))
                    if (id(self.doc), nombre) not in self._analisis_perdidos:
                        self.aviso_flotante(f"«{nombre}» no se ve: falta lo que usaba. Editalo.")
        if entero:
            self._analisis_perdidos = perdidos
        datos = analisis_vista.combinar(resultados)
        if self.prefs_grupos_caras:
            datos["mallas"].update({c.id: colores_grupos_malla(c.forma) for c in estado.cuerpos.values() if c.tipo == "malla"})
        analisis_vista.aplicar(self.visor, datos)
        self.visor.centros_masa = centros

    def _apariencias(self, estado):
        """Color de cada cuerpo según Aspecto o, si no tiene, según su Material físico (como Fusion)."""
        from ..nucleo.analisis import TABLA_MATERIALES
        propiedades = self._previa_aspecto.get("propiedades", self.doc.propiedades)
        salida = {}
        for cid, c in estado.cuerpos.items():
            props = propiedades_cuerpo(propiedades, c)
            if props.get("apariencia"):
                salida[cid] = tuple(props["apariencia"])
            elif props.get("material") in TABLA_MATERIALES:
                salida[cid] = TABLA_MATERIALES[props["material"]]["color"]
        salida.update({cid: tuple(rgb) for cid, rgb in self._previa_aspecto.get("cuerpos", {}).items()
                       if cid in estado.cuerpos})
        return salida

    def _aspectos_visibles(self, estado, muestras):
        if self.prefs_grupos_caras:
            return {}
        apariencias = self._apariencias(estado)
        if self.prefs_colores_componente:
            apariencias.update({cid: tuple(x / 255 for x in muestras[c.componente])
                                for cid, c in estado.cuerpos.items() if c.componente in muestras})
        return apariencias

    def _opacidades_aspecto(self, estado, comp_activo):
        base, opacidad = {}, {}
        familia_activa = familia(estado, comp_activo) if comp_activo else ()
        previa = self._previa_aspecto.get("opacidad", {})
        propiedades = self._previa_aspecto.get("propiedades", self.doc.propiedades)
        for cid, c in estado.cuerpos.items():
            props = propiedades_cuerpo(propiedades, c)
            local = props.get("opacidad", 1.0)
            if comp_activo and c.componente not in familia_activa:
                local = min(local, 0.25)
            if local != 1.0:
                base[cid] = local
            alfa = local * previa.get(cid, 1 - (props.get("acabado") or {}).get("transparencia", 0))
            if alfa != 1.0:
                opacidad[cid] = alfa
        return opacidad, base

    def _refrescar_previa_aspecto(self):
        """Solo cambia las muestras visibles: no rearma el navegador ni vuelve a mallar cuerpos."""
        estado = self._estado_visible()
        ocultos = self._ocultos_efectivos(estado)
        colores = self._aspectos_visibles(estado, colores_componentes(self.doc, estado))
        opacidad, base = self._opacidades_aspecto(estado, self.doc.componente_activo())
        caras = self._caras_pintadas(estado, ocultos)
        for visor in self.area.visores:
            visor.set_colores_aspecto(colores)
            visor.opacidad = opacidad
            visor.set_caras_pintadas(caras)
            visor.set_opacidad_caras_aspecto(self._opacidad_caras_aspecto, base)

    def _caras_pintadas(self, estado, ocultos):
        """[(id de cuerpo, vértices, normales, color)] de las caras con aspecto propio (las guardadas y la vista previa
        del panel Aspecto) de los cuerpos visibles. La malla de cada una se guarda por (forma del cuerpo, referencia)."""
        from ..timeline import aspectos_doc
        previa = [p for p in self._previa_aspecto.get("caras", []) if p[0] in estado.cuerpos]
        reemplazadas = {(cid, _clave_cara(None, ref)[1]) for cid, ref, _rgb in previa}
        reemplazadas.update(self._previa_aspecto.get("quitar_caras", ()))
        propias = [p for p in aspectos_doc.caras_con_aspecto(self.doc, estado)
                    if not reemplazadas or (p[0], _clave_cara(None, p[1])[1]) not in reemplazadas]
        salida, usadas = [], set()
        opacidades = {}
        guardadas = {(cid, _clave_cara(None, ref)[1]): c.get("acabado") or {}
                     for cid in {p[0] for p in propias}
                     for ref, c in aspectos_doc.caras_propias(self.doc.propiedades[cid])}
        nuevas = self._previa_aspecto.get("opacidad_caras", {})
        for cid, ref, rgb in propias + previa:
            if cid in ocultos:
                continue
            forma = estado.cuerpos[cid].forma
            clave = _clave_cara(forma, ref)
            usadas.add(clave)
            if clave not in self._malla_caras:
                self._malla_caras[clave] = _malla_cara_pintada(ref, estado, forma)
            _f, v, n = self._malla_caras[clave]
            if v is not None and len(v):
                salida.append((cid, v, n, tuple(float(x) for x in rgb)))
                k = (cid, clave[1])
                opacidades[id(v)] = (ref, nuevas.get(k, 1 - guardadas.get(k, {}).get("transparencia", 0)))
        for clave in [k for k in self._malla_caras if k not in usadas]:      # lo que ya no se usa no se retiene
            del self._malla_caras[clave]
        self._opacidad_caras_aspecto = opacidades
        return salida

    def nombre_cuerpo(self, cuerpo):
        return self.doc.propiedad(cuerpo.id, "nombre") or cuerpo.nombre

    # ------------------------------------------------------------ ensamblajes: animar e insertar
    def animar_union(self, op_id, desde=None, hasta=None, segundos=3.0):
        """Anima una unión sin recalcular el modelo (como «Animar unión» del navegador de Fusion): mueve el
        dibujo de los cuerpos de sus componentes alrededor (o a lo largo) del eje de la unión."""
        from ..timeline.ops_ensamblar import MOVIMIENTOS, movimiento
        self.menu_vista.salir()
        if not self.arrastre.decidir():
            return
        estado = self.doc.estado_final
        u = estado.uniones.get(op_id)
        if u is None:
            self.mensaje("Esa unión no está calculada (¿suprimida o después del marcador?).")
            return
        giros, desliz = MOVIMIENTOS[u["tipo"]]
        if not giros and not desliz:
            self.mensaje("Una unión rígida no tiene movimiento para animar.")
            return
        cuerpos = [c for c, cu in estado.cuerpos.items() if (cu.componente or "") in u["componentes"]]
        F = np.asarray(u["marco"], float)
        tam = max((np.linalg.norm(np.subtract(*reversed(geo.caja_envolvente(estado.cuerpos[c].forma))))
                   for c in cuerpos), default=50.0)
        desde = 0.0 if desde is None else desde
        hasta = (360.0 if giros else tam) if hasta is None else hasta
        clave = "giro" if giros else "desliz"
        inicio = time.perf_counter()

        def paso():
            t = (time.perf_counter() - inicio) / segundos
            if t >= 1.0 or not self.isVisible():
                self._t_anim.stop()
                self.visor.transformaciones = {}
                self.visor.update()
                return
            fase = t if giros else (0.5 - abs(t - 0.5)) * 2      # el deslizamiento va y vuelve
            valores = dict.fromkeys(giros + desliz, 0.0)
            valores[clave] = desde + (hasta - desde) * fase
            m = F @ movimiento(u["tipo"], valores, u["eje_giro"], u["eje_desliz"]) @ np.linalg.inv(F)
            self.visor.transformaciones = dict.fromkeys(cuerpos, m)
            self.visor.update()

        if not hasattr(self, "_t_anim"):
            self._t_anim = QTimer(self, interval=33)
        try:
            self._t_anim.timeout.disconnect()
        except (RuntimeError, TypeError):
            pass
        self._t_anim.timeout.connect(paso)
        self._t_anim.start()

    def _estudio_movimiento(self):
        """ENSAMBLAR › Estudio de movimiento: el panel con todas las uniones (ASM-14, `ui/estudio_movimiento.py`)."""
        from ..timeline.ops_ensamblar import MOVIMIENTOS
        from .estudio_movimiento import PanelEstudioMovimiento
        if not self.arrastre.decidir():
            return
        if not any(any(MOVIMIENTOS[u["tipo"]]) for u in self.doc.estado_final.uniones.values()):
            QMessageBox.information(self, NOMBRE_APP, "Todavía no hay uniones con movimiento para animar.")
            return
        previo = getattr(self, "_panel_estudio", None)
        if previo is not None and previo.isVisible():
            previo.close()
        self._panel_estudio = PanelEstudioMovimiento(self)
        self._panel_estudio.show()

    # ------------------------------------------------------------ otros espacios de trabajo
    @staticmethod
    def _clase_espacio(clave):
        """Ventana de cada espacio de trabajo (si el módulo existe)."""
        try:
            if clave == "dibujo":
                from .dibujo import VentanaDibujo
                return VentanaDibujo
            if clave == "render":
                from .render import VentanaRender
                return VentanaRender
            if clave == "animacion":
                from .animacion import VentanaAnimacion
                return VentanaAnimacion
        except Exception as e:  # noqa: BLE001 — un espacio roto no tiene que impedir abrir el diseño
            log.warning("Espacio de trabajo %s no disponible: %s", clave, e)
            return None
        return None

    def abrir_espacio(self, clave, vista_base=True):
        """Abre (o trae al frente) DIBUJO, RENDERIZAR o ANIMACIÓN para el diseño actual. Lo que se hace en
        esas ventanas se guarda con el proyecto (`doc.espacios`)."""
        self._cerrar_viva()
        self.menu_vista.salir()
        if not self._salir_de_boceto():
            return None
        if not self.doc.estado_final.cuerpos:
            QMessageBox.information(self, NOMBRE_APP, "El diseño todavía no tiene cuerpos.")
            return None
        v = self._espacios.get(clave)
        if v is None or v.doc is not self.doc:
            clase = self._clase_espacio(clave)
            v = clase(self.doc, self)
            datos = self.doc.espacios.get(clave)
            if datos and hasattr(v, "desde_dict"):
                try:
                    v.desde_dict(datos)
                except (KeyError, ValueError, TypeError) as e:
                    log.warning("No se pudo restaurar %s: %s", clave, e)
            if hasattr(v, "cambiado") and hasattr(v, "a_dict"):
                v.cambiado.connect(lambda c=clave, w=v: self._guardar_espacio(c, w))
            self._espacios[clave] = v
            if clave == "dibujo" and not datos and vista_base:
                QTimer.singleShot(0, lambda: v.comando("vista_base"))   # Fusion pide la vista base al crear el plano
        v.show()
        v.raise_()
        v.activateWindow()
        return v

    def _espacio_render(self):
        v = self._espacios.get("render")
        return v if v is not None and v.doc is self.doc else None

    def render_por_placa(self, **pedido):
        """Lo que `render_image` con engine="gpu" le pide a la ventana: dibuja con el lienzo de Renderizar, que tiene que
        estar abierto (abrirlo solo le cambiaría la pantalla a la persona), y el render queda en su Galería."""
        from ..api.errores import error
        v = self._espacio_render()
        if v is None or not v.isVisible():
            raise error("APP_NOT_RUNNING", "Para renderizar por placa de video tiene que estar abierto Renderizar "
                        "en OmniCAD.", "Pedile a la persona que lo abra, o usá engine='cpu'.")
        if not v.lienzo.gl_disponible():
            raise error("ENGINE_NOT_AVAILABLE", "Esta computadora no tiene placa de video utilizable.")
        v._vista()      # el diseño pudo cambiar recién y el lienzo se recarga más tarde
        return v.renderizar(motor="gl", callado=True, **pedido)

    def galeria_render(self):
        v = self._espacio_render()
        return [] if v is None else v.renders

    def _guardar_posicion_panel(self, pos):
        """Dónde dejó la persona los paneles de comando (None: vuelven al lugar de siempre)."""
        self.prefs["vista/posicion_panel_comando"] = ",".join(map(str, pos)) if pos else ""

    def _guardar_vistas_viewcube(self):
        """El Inicio y las vistas de cara que se eligieron en el menú del ViewCube viven en el documento, como las de la API."""
        datos = dict(self.doc.espacios.get("visor") or {})
        for clave, valor in (("home", self.visor.home), ("vistas_cara", dict(self.visor.vistas_cara))):
            if valor:
                datos[clave] = valor
            else:
                datos.pop(clave, None)
        self.doc.espacios["visor"] = datos
        self.doc.modificado = True

    def _guardar_tamano_viewcube(self, clave):
        """Tamaño elegido en el menú del clic derecho del ViewCube: queda en las preferencias (como Fusion)."""
        self.prefs["general/tamano_viewcube"] = clave
        self.area.reubicar()

    def _guardar_espacio(self, clave, ventana):
        self.doc.espacios[clave] = ventana.a_dict()
        self.doc.modificado = True
        self._actualizar_deshacer()       # B-2520: un archivo recién abierto tenía Deshacer apagado

    def releer_espacios(self):
        """Cada espacio abierto vuelve a leer `doc.espacios` si cambió por fuera (una herramienta del agente,
        deshacer o rehacer): si no, su copia vieja pisaría el cambio la próxima vez que se guarde (MCP-0c)."""
        self.aplicar_estado_visor()
        for clave, w in list(self._espacios.items()):
            datos = self.doc.espacios.get(clave)
            if datos and w.doc is self.doc and hasattr(w, "desde_dict") and datos != w.a_dict():
                w.desde_dict(datos)

    def aplicar_estado_visor(self):
        """Lo que un agente deja en `doc.espacios["visor"]` (set_visual_style, set_view, set_grid) se ve en la ventana;
        al borrarlo (clear o deshacer) vuelve a lo que eligió la persona en las preferencias. Solo se toca lo que
        cambió: no pisa la cámara que la persona movió. La oclusión ambiental solo existe en las imágenes de la API."""
        from ..nucleo.render_estilos import ESTILOS as ESTILOS_API
        datos = self.doc.espacios.get("visor")
        datos = datos if isinstance(datos, dict) else {}
        previo, self._visor_aplicado = getattr(self, "_visor_aplicado", {}), datos
        c, p = self.visor.config, self.prefs
        estilo = datos.get("estilo") or {}
        if estilo != (previo.get("estilo") or {}):
            c.estilo_visual = p["vista/estilo_visual"] if p["vista/estilo_visual"] in ESTILOS else "sombreado_aristas"
            c.entorno = p["vista/entorno"] if p["vista/entorno"] in ENTORNOS else "tema"
            c.efectos = {k: p[f"vista/efecto_{k}"] for k in EFECTOS}
            if estilo.get("estilo") in ESTILOS_API:
                c.estilo_visual = ESTILOS_API[estilo["estilo"]]
            if estilo.get("entorno") in ENTORNOS:
                c.entorno = estilo["entorno"]
            self.navegador.arbol.viewport().update()
            for clave_api, clave in (("sombras", "sombra_suelo"), ("reflejos", "reflejo"), ("suelo", "suelo")):
                if clave_api in (estilo.get("efectos") or {}):
                    c.efectos[clave] = bool(estilo["efectos"][clave_api])
            self.barra_nav.set_estilo(c.estilo_visual)
        visibles = datos.get("visibilidad") or {}
        if visibles != (previo.get("visibilidad") or {}):
            c.visibilidad = {k: bool(visibles.get(k, p[f"vista/vis_{k}"])) for k in CLAVES_VISIBILIDAD}
        rejilla = datos.get("rejilla") or {}
        if rejilla != (previo.get("rejilla") or {}):
            c.rejilla = bool(rejilla["mostrar"]) if "mostrar" in rejilla else p["vista/rejilla"]
            c.incremental = bool(rejilla.get("incremental", p["vista/incremental"]))     # P-202: set_grid (MCP/CLI)
            c.incrementos = (float(rejilla.get("incremento_lineal", p["vista/incremento_lineal"])),
                             float(rejilla.get("incremento_angular", p["vista/incremento_angular"])))
        self.visor.home, self.visor.vistas_cara = datos.get("home"), dict(datos.get("vistas_cara") or {})
        cam = datos.get("camara")
        if cam and cam != previo.get("camara"):
            self.visor.R = np.asarray(cam["R"], float).reshape(3, 3)     # reshape: otra forma falla acá, no al dibujar
            self.visor.objetivo = np.asarray(cam["objetivo"], float).reshape(3)
            self.visor.distancia = float(cam["distancia"])
            c.camara = "ortografica" if cam.get("ortografica") else "perspectiva"
        for v in self.area.visores:
            v.update()

    # ------------------------------------------------------------ ADMINISTRAR / CONFIGURAR / UTILIDADES
    def lista_materiales(self):
        from .administrar import DialogoListaMateriales
        if not self._salir_de_boceto():
            return
        DialogoListaMateriales(self.doc, self, nombre_de=self.nombre_cuerpo).exec()

    def configurar(self):
        from .administrar import DialogoConfiguraciones
        if not self._salir_de_boceto():
            return
        dlg = DialogoConfiguraciones(self.doc, self)
        if dlg.exec():
            self._intentar(lambda: self.doc.aplicar_configuracion(dlg.datos()))
            if self.doc.configuraciones.get("activa"):
                self.mensaje(f"Configuración activa: {self.doc.configuraciones['activa']}", 5000)

    def _rotulo_macro(self):
        """P-447: la grabación es de cada documento; el botón dice «Parar macro» solo en el que está grabando."""
        from .. import sdk_macros as mac
        boton = getattr(self, "acciones", {}).get("macro_grabar")
        if boton is not None:
            self._texto_macro(boton, "Parar macro" if mac.grabando(self.doc) else "Grabar macro")

    @staticmethod
    def _texto_macro(boton, texto):
        """El botón de la cinta muestra `iconText`, no `text`: se cambian los dos."""
        from .cinta import etiqueta_boton
        boton.setText(texto)
        boton.setIconText(etiqueta_boton(texto))

    def macro_grabar(self, _marcado=False):
        """P-447: un solo botón. Empieza a grabar; al tocarlo otra vez pide el nombre y deja la macro como un botón."""
        from .. import sdk_macros as mac
        boton = self.acciones["macro_grabar"]
        if not mac.grabando(self.doc):
            mac.iniciar(self.doc)
            self._texto_macro(boton, "Parar macro")
            self.mensaje("● Grabando: hacé tus pasos y tocá «Parar macro».", 8000)
            return
        if not mac.pasos_grabados(self.doc):
            mac.cancelar(self.doc)
            self._texto_macro(boton, "Grabar macro")
            self.mensaje("No hiciste ningún paso: no se grabó nada.")
            return
        pregunta = "Nombre del botón:"
        while True:
            titulo, ok = QInputDialog.getText(self, "Parar macro", pregunta)
            if not ok:
                self.mensaje("Sigue grabando: tocá «Parar macro» cuando termines.")
                return                                       # sigue grabando: nada se pierde
            if titulo.strip():
                break
            pregunta = "⚠ Falta el nombre. Nombre del botón:"   # B-1164: sin nombre no se cierra ni se calla
        try:
            nombre = mac.nombre_libre(titulo, mac.leer())
            mac.terminar(self.doc, nombre, titulo.strip()[:60])
        except ValueError as e:
            self.mensaje(f"⚠ No se pudo guardar la macro: {e}", 8000)
            return
        self._texto_macro(boton, "Grabar macro")                 # ya quedó guardada: lo que sigue no la pierde
        try:
            self.recargar_plugin(mac.ID)
        except ValueError as e:
            self.mensaje(f"⚠ La macro quedó guardada, pero su botón no se pudo armar: {e}", 8000)
            return
        self.mensaje(f"✓ Macro «{titulo.strip()}» guardada: está en UTILIDADES › COMPLEMENTOS")

    def secuencias(self):
        from .administrar import DialogoScripts
        DialogoScripts(self).exec()

    def biblioteca_roscas(self):
        from .administrar import DialogoRoscas
        DialogoRoscas(self).exec()

    def operacion_base(self):
        """Crear operación base: los cuerpos elegidos quedan como un paso fijo (B-rep guardado), sin depender
        de los pasos anteriores (modelado directo dentro de un diseño paramétrico)."""
        from .comandos.modificar import _cuerpos as ids_de
        cuerpos = ids_de(self.seleccion) if self.seleccion else []
        if not cuerpos:
            QMessageBox.information(self, NOMBRE_APP, "Elegí en la vista los cuerpos (clic en uno; Ctrl+clic para más) "
                                    "y volvé a usar «Crear operación base».")
            return
        from ..timeline.operaciones import OpOperacionBase
        estado = self.doc.estado_final
        self._seleccionar([])
        op = OpOperacionBase.desde_cuerpos(self.doc.nuevo_id(), [estado.cuerpos[c] for c in cuerpos])
        self._cambio_aparte(lambda: self._agregar(op))      # B-892: el cálculo aparte en otro hilo, como Aceptar

    def _insertar_archivo(self, clase):
        """INSERTAR › DXF / SVG / imagen / lienzo: primero el archivo, después el diálogo para ubicarlo en un plano
        (con un boceto abierto, DXF, SVG e imagen van a ESE boceto: ver `ejecutar_comando`)."""
        ext = clase.EXTENSIONES
        ruta, _ = QFileDialog.getOpenFileName(self, clase.TITULO, "", f"{ext[0].upper()} (" +
                                              " ".join(f"*.{e}" for e in ext) + ")")
        if ruta:
            self.ejecutar_comando(clase(), valores={"archivo": ruta})

    def guardar_boceto_dxf(self, op_id):
        from ..io_archivos.boceto_archivos import aviso_polilineas, primitivas_dxf_de_boceto
        from ..io_archivos.dxf import ErrorDXF, escribir_dxf
        br = self.doc.estado_final.bocetos.get(op_id)
        if br is None:
            return
        ruta, _ = QFileDialog.getSaveFileName(self, "Guardar como DXF", f"{br.nombre}.dxf", "DXF (*.dxf)")
        if not ruta:
            return
        try:
            prims = primitivas_dxf_de_boceto(br.boceto, incluir_construccion=True)
            escribir_dxf(ruta, prims, capas={"CONSTRUCCION": {"color": 30, "tipo": "trazos"}})
            self.mensaje(f"Boceto guardado en {ruta}", 5000)
            if aviso := aviso_polilineas(prims):
                self.aviso_flotante(aviso)
        except (ErrorDXF, OSError) as e:
            QMessageBox.critical(self, "No se pudo guardar", str(e))

    def guardar_boceto_svg(self, op_id):
        """Boceto → SVG en milímetros (corte láser, vinilo); la construcción va en un grupo aparte."""
        from ..io_archivos.svg import ErrorSVG, escribir_svg
        br = self.doc.estado_final.bocetos.get(op_id)
        if br is None:
            return
        ruta, _ = QFileDialog.getSaveFileName(self, "Guardar como SVG", f"{br.nombre}.svg", "SVG (*.svg)")
        if not ruta:
            return
        try:
            construccion = [c.id for c in br.boceto.curvas.values() if c.construccion]
            escribir_svg(ruta, br.boceto.geometria(incluir_construccion=True), construccion)
            self.mensaje(f"Boceto guardado en {ruta}", 5000)
        except (ErrorSVG, OSError) as e:
            QMessageBox.critical(self, "No se pudo guardar", str(e))

    def insertar_diseno(self):
        from ..timeline.ops_ensamblar import OpInsertarDiseno
        if not self._salir_de_boceto():
            return
        ruta, _ = QFileDialog.getOpenFileName(self, "Insertar componente", "", FILTRO_PROYECTO)
        if not ruta:
            return
        try:
            otro = proyecto.abrir(ruta)
        except (proyecto.ErrorProyecto, OSError, ValueError, KeyError) as e:
            QMessageBox.critical(self, "No se pudo insertar", str(e))
            return
        op = OpInsertarDiseno(self.doc.nuevo_id(), f"Insertar {Path(ruta).stem}", archivo=Path(ruta).stem,
                              receta=otro.a_dict())
        self._cambio_aparte(lambda: self._agregar(op))      # B-892

    def _colores_componente(self, activo):
        self.prefs_colores_componente = self.timeline.colores_en_lienzo = bool(activo)
        self.timeline.actualizar(self.doc)
        self._refrescar_visibilidad()

    def _grupos_caras(self, activo):
        self.prefs_grupos_caras = bool(activo)
        self._refrescar_visibilidad()

    def _ojo(self, clave):
        if clave.startswith(("bo:", "bg:", "bc:")):       # objeto o curva suelta del boceto en edición
            navegador_boceto.alternar_visible(self, clave)
            return
        if clave.startswith("analisis:"):
            self.doc.alternar_analisis(clave.split(":", 1)[1])
            return
        if clave.startswith("grupo:"):
            from .acciones_navegador import elementos
            ids = elementos(self, clave)
            if self.ocultos.issuperset(ids):
                self.ocultos.difference_update(ids)
            else:
                self.ocultos.update(ids)
            self._refrescar_visibilidad()
            return
        especiales = {"__raiz__": "todo", "__origen__": "origen", "__planos__": "planos", "__cuerpos__": "cuerpos",
                      "__bocetos__": "bocetos", "__calcomanias__": "calcomanias"}
        if clave in especiales:
            self.vis[especiales[clave]] = not self.vis[especiales[clave]]
        elif clave in self.ocultos:
            self.ocultos.discard(clave)
        else:
            self.ocultos.add(clave)
        self._refrescar_visibilidad()

    # ------------------------------------------------------------ selección sin comando (preselección)
    # selección por región, prioridades y filtros (grupo SELECCIONAR)
    PRIORIDAD_FILTROS = {"cuerpo": {"cuerpo"}, "cara": {"cara"}, "arista": {"arista"}, "componente": {"cuerpo"}}
    FILTROS_GRUPO = {"caras": {"cara"}, "aristas": {"arista"}, "vertices": {"vertice"}, "cuerpos": {"cuerpo"},
                     "bocetos": {"perfil", "curva_boceto"}, "construccion": {"plano", "eje", "punto"}}

    def filtro_actual(self):
        """Filtro de selección sin comando: la prioridad manda; si no hay, los filtros marcados."""
        prioridad = getattr(self, "prioridad_seleccion", None)
        if prioridad:
            return set(self.PRIORIDAD_FILTROS[prioridad])
        activos = getattr(self, "grupos_filtro", None)
        if activos is None:
            return set(FILTRO_SELECCION)
        return set().union(*(self.FILTROS_GRUPO[g] for g in activos)) or {"cuerpo"}

    def _aplicar_filtro(self):
        if self.panel is None:
            self.visor.set_filtro(self.filtro_actual())

    def _prioridad(self, clave):
        actual = getattr(self, "prioridad_seleccion", None)
        self.prioridad_seleccion = None if actual == clave else clave
        for c in self.PRIORIDAD_FILTROS:
            self.acciones[f"prioridad_{c}"].setChecked(self.prioridad_seleccion == c)
        self._aplicar_filtro()

    def _filtro_seleccion(self, grupo, activo):
        if getattr(self, "grupos_filtro", None) is None:
            self.grupos_filtro = set(self.FILTROS_GRUPO)
        (self.grupos_filtro.add if activo else self.grupos_filtro.discard)(grupo)
        self._aplicar_filtro()

    def accion_seleccionar(self, _=False):
        """SELECCIONAR › Seleccionar (como la flecha de Fusion): deja de dibujar y vuelve a elegir. Dentro de un
        boceto sale de la herramienta activa (antes solo salía de órbita, encuadre y zoom y la herramienta de
        boceto seguía dibujando); afuera, también corta la elección de plano pendiente."""
        self.visor.set_modo(None)
        if self.modo_boceto.activo:
            self.modo_boceto.herramienta("seleccionar")
        else:
            self._cancelar_eleccion()

    def _modo_seleccion(self, modo):
        if self.panel is not None:              # H-72: con un comando abierto, la herramienta elige para su campo
            if self.modo_boceto.activo:
                return
        elif self.modo_boceto.activo:
            self.modo_boceto.herramienta("seleccionar")   # B-687: el boceto elige geometría arrastrando la ventana
            return
        elif not self._salir_de_boceto():
            return
        self.visor.set_modo(None if self.visor.modo == modo else modo)
        self.visor.setFocus()

    def mallas_visor(self):
        """{id de cuerpo: triángulos que el visor ya tiene, se vea o no}: con ellos `hit_desde_ref` no vuelve a mallar
        (B-883, B-515, VEL-22)."""
        cache = self.visor._cache
        return {cid: cache[id(c.forma)][1] for cid, c in self._estado_visible().cuerpos.items() if id(c.forma) in cache}

    def _hits_cuerpos(self, ids, estado=None):
        from .comando import hit_desde_ref
        estado = self._estado_visible() if estado is None else estado
        mallas = self.mallas_visor()
        return [hit_desde_ref({"tipo": "cuerpo", "cuerpo": c}, estado, mallas) for c in ids]

    def _subformas_en_region(self, tipos, poligono, cruce, estado):
        """Las aristas, vértices y caras (de `tipos`) dentro del polígono: la ventana y el lazo de un campo de plugin."""
        from ..nucleo import geometria as geo
        from ..nucleo import referencias as refs
        from .comando import hit_de_subforma, hit_desde_ref

        def candidatos(cuerpo, forma):     # (subforma, sus puntos, si es una línea)
            for s in refs.subformas(forma, "arista") if "arista" in tipos else ():
                yield s, geo.polilinea_arista(s), True
            for s in refs.subformas(forma, "vertice") if "vertice" in tipos else ():
                yield s, [refs.punto_de_vertice(s)], False
            if "cara_plana" in tipos:
                lista, tris, indice = self.visor._datos_pick(cuerpo)
                for i, cara in enumerate(lista):
                    if geo.plano_de_cara(cara) is not None:
                        yield cara, tris[indice == i].reshape(-1, 3), False

        hits = []
        for m in self.visor._mallas:
            if m["id"] in self.visor.cuerpos_de_previa or m["id"] not in estado.cuerpos:
                continue
            forma = estado.cuerpos[m["id"]].forma
            todas = [(s, pts, linea) for s, pts, linea in (candidatos(m["id"], forma) if not es_malla(forma) else ())
                     if len(pts)]
            if not todas:
                continue
            # B-2614: todas las candidatas se proyectan y se prueban juntas, no una por una
            p, ok = self.visor.puntos_pantalla(np.concatenate([np.asarray(pts, float) for _, pts, _ in todas]))
            tramos, i = [], 0
            for _, pts, linea in todas:
                q = p[i:i + len(pts)][ok[i:i + len(pts)]]
                i += len(pts)
                if cruce and linea and len(q) > 1:     # un punto cada 4 px: se puede cortar un tramo sin tocar sus puntas
                    q = cada_4_px(q)
                tramos.append(q)
            junto, paso = np.concatenate(tramos), max(1, 500_000 // len(poligono))     # por partes: el lazo tiene cientos de lados
            dentro = np.concatenate([dentro_del_poligono(junto[k:k + paso], poligono) for k in range(0, len(junto), paso)]
                                    or [np.zeros(0, bool)])
            caja, mapas, i = geo.caja_envolvente(forma), {}, 0     # una vez por cuerpo, no por subforma elegida
            for (s, pts, _), q in zip(todas, tramos, strict=True):
                suyo = dentro[i:i + len(q)]
                i += len(q)
                if not (len(suyo) and (suyo.any() if cruce else suyo.all())):
                    continue
                tipo = refs.tipo_topologico(s)
                mapa = mapas[tipo] if tipo in mapas else mapas.setdefault(tipo, refs.mapa_de_subformas(forma, tipo))
                ref = refs.referencia(m["id"], s, forma, caja, mapa)
                hits.append(hit_desde_ref(ref, estado) if tipo == "cara" else hit_de_subforma(ref, s, pts))
        return hits

    def _seleccion_region(self, poligono, cruce):
        """Selección en ventana o de forma libre: cuerpos dentro del polígono, o lo que deje el filtro si excluye los
        cuerpos (aristas, caras, vértices). Con un comando abierto (H-72) va al campo activo."""
        campo = self.panel.activa if self.panel is not None else None
        estado = self.panel.ctx.estado if self.panel is not None else self._estado_visible()
        filtro = self.filtro_actual() if campo is None else campo.filtros
        cuerpos = campo is not None or "cuerpo" in filtro      # sin comando, el filtro puede excluirlos («solo aristas»)
        caras = "cara" in filtro and (campo is not None or not cuerpos or getattr(self, "prioridad_seleccion", None) == "cara")
        finos = set()      # aristas, vértices y caras planas: se eligen ellas, no el cuerpo
        if campo is None and not cuerpos:
            finos = filtro & {"arista", "vertice"}
        elif campo is not None and campo.lazo:
            finos = filtro & ({"arista", "vertice"} if caras else {"arista", "vertice", "cara_plana"})
        nuevos = self._subformas_en_region(finos, poligono, cruce, estado) if finos else []
        for m in self.visor._mallas if caras or (cuerpos and not finos) else []:
            if m["id"] in self.visor.cuerpos_de_previa or m["id"] not in estado.cuerpos:
                continue                              # lo que solo existe en la vista previa no se elige
            if caras:
                lista, tris, indice = self.visor._datos_pick(m["id"])
                for i, cara in enumerate(lista):
                    pts = tris[indice == i].reshape(-1, 3)
                    s, ok = self.visor.puntos_pantalla(pts)
                    dentro = dentro_del_poligono(s[ok], poligono) if ok.any() else np.zeros(0, bool)
                    if len(dentro) and (dentro.any() if cruce else dentro.all()):
                        from ..nucleo import referencias as refs
                        from .comando import hit_desde_ref
                        nuevos.append(hit_desde_ref(refs.referencia(m["id"], cara, estado.cuerpos[m["id"]].forma),
                                                    estado))
                continue
            v = m["v"][:: max(1, len(m["v"]) // 400)]
            s, ok = self.visor.puntos_pantalla(v)
            dentro = dentro_del_poligono(s[ok], poligono) if ok.any() else np.zeros(0, bool)
            if len(dentro) and (dentro.any() if cruce else dentro.all()):
                nuevos.append(m["id"])
        if cuerpos and not caras and not finos:
            nuevos = self._hits_cuerpos(self._expandir_componentes(nuevos))
        if "perfil" in (campo.filtros if campo is not None else self.visor.filtro or ()):
            nuevos += self._perfiles_en_region(poligono, cruce, estado)     # B-268: la caja elige perfiles (Fusion)
        if self.panel is not None:
            self.panel.elegir_varias(nuevos)
            return
        aditivo = bool(QApplication.keyboardModifiers() & (Qt.ControlModifier | Qt.ShiftModifier))
        refs_previas = [h["ref"] for h in self.seleccion]
        self._seleccionar((self.seleccion if aditivo else []) +
                          [h for h in nuevos if not aditivo or h["ref"] not in refs_previas])

    def _perfil_unico(self):
        """El único perfil de los bocetos visibles (sin los huecos de las letras) como selección, o [] si hay 0 o varios."""
        from ..timeline.operaciones import OpExtrusion
        from .comando import hit_desde_ref
        usados = {o.p.get("boceto") for o in self.doc.operaciones}      # Fusion esconde el boceto que ya se usó
        todos = [(br, p) for br in self.visor._bocetos_visibles() if br.op_id not in usados for p in br.perfiles
                 if id(p) not in self.visor._huecos_texto(br)]
        if len(todos) != 1:
            return []
        br, perfil = todos[0]
        hit = hit_desde_ref({"tipo": "perfil", "boceto": br.op_id, **OpExtrusion.referencia_perfil(perfil, br)},
                            self._estado_visible())
        return [dict(hit, origen="previa")]

    def _perfiles_en_region(self, poligono, cruce, estado):
        """Perfiles de los bocetos visibles con todos sus puntos dentro de la ventana (o alguno, en la de cruce). Los huecos
        de las letras no: son aire."""
        from ..timeline.operaciones import OpExtrusion
        from .comando import hit_desde_ref
        hits = []
        for br in self.visor._bocetos_visibles():
            huecos = self.visor._huecos_texto(br)
            for perfil in br.perfiles:
                if id(perfil) in huecos:
                    continue
                s, ok = self.visor.puntos_pantalla(self.visor._tris_de_perfil(perfil, br).reshape(-1, 3))
                dentro = dentro_del_poligono(s[ok], poligono) if ok.any() else np.zeros(0, bool)
                if len(dentro) and (dentro.any() if cruce else dentro.all()):
                    hits.append(hit_desde_ref({"tipo": "perfil", "boceto": br.op_id,
                                               **OpExtrusion.referencia_perfil(perfil, br)}, estado))
        return hits

    def _expandir_componentes(self, ids):
        if getattr(self, "prioridad_seleccion", None) != "componente":
            return ids
        estado = self._estado_visible()
        comps = {estado.cuerpos[c].componente for c in ids if estado.cuerpos[c].componente}
        return list(dict.fromkeys(ids + [c for c, cu in estado.cuerpos.items() if cu.componente in comps]))

    def _entidad_pintada(self, hit):
        if self.panel is not None:
            self.panel.elegir_varias([hit])
            return
        if all(h["ref"] != hit["ref"] for h in self.seleccion):
            self._seleccionar(self.seleccion + [hit])

    def _seleccionar_todo(self):
        if self.modo_boceto.activo:
            lienzo = self.modo_boceto.lienzo
            lienzo.seleccion = lienzo.ids_seleccionables()
            lienzo.cambio.emit()
            lienzo._notificar_seleccion()
            lienzo.update()
            return
        if self.panel is None:
            self._seleccionar(self._hits_cuerpos([m["id"] for m in self.visor._mallas]))

    def _invertir_seleccion(self):
        if self.modo_boceto.activo:
            lienzo = self.modo_boceto.lienzo
            todos = lienzo.ids_seleccionables()
            elegidos = set(lienzo.seleccion)
            lienzo.seleccion = [i for i in todos if i not in elegidos]
            lienzo.cambio.emit()
            lienzo._notificar_seleccion()
            lienzo.update()
            return
        elegidos = {h["ref"].get("cuerpo") for h in self.seleccion if h["tipo"] == "cuerpo"}
        self._seleccionar(self._hits_cuerpos([m["id"] for m in self.visor._mallas if m["id"] not in elegidos]))

    def _seleccion_nombre(self):
        estado = self._estado_visible()
        nombres = {self.nombre_cuerpo(c): c.id for c in estado.cuerpos.values()}
        if not nombres:
            return
        texto, ok = QInputDialog.getText(self, "Seleccionar por nombre", "Nombre (o parte, * = todos):")
        if ok:
            t = texto.strip().lower().replace("*", "")
            self._seleccionar(self._hits_cuerpos([cid for n, cid in nombres.items() if t in n.lower()]))

    def _seleccion_tamano(self):
        minimo, ok = QInputDialog.getDouble(self, "Seleccionar por tamaño", "Tamaño mínimo (diagonal, mm):", 0, 0, 1e6, 2)
        if not ok:
            return
        maximo, ok = QInputDialog.getDouble(self, "Seleccionar por tamaño", "Tamaño máximo (diagonal, mm):", 1000, 0,
                                            1e6, 2)
        if not ok:
            return
        estado = self._estado_visible()
        ids = []
        for m in self.visor._mallas:
            v = m["v"]
            diag = float(np.linalg.norm(np.ptp(caja_columnas(v), axis=0))) if len(v) else 0.0
            if minimo <= diag <= maximo and m["id"] in estado.cuerpos:
                ids.append(m["id"])
        self._seleccionar(self._hits_cuerpos(ids))

    def _sesion_api(self):
        from .. import api
        ses = api.Sesion(self.doc)
        ses.seleccionar_cuerpos = self.seleccionar_cuerpos
        return ses

    def _seleccion_libre(self):
        """¿Se puede cambiar la selección? Con un comando abierto o un boceto activo no (`seleccionar_entidades` lo rechaza)."""
        if self.panel is not None or self.modo_boceto.activo:
            self.mensaje("Terminá el comando o el boceto antes de cambiar la selección.")
            return False
        return True

    def _cuerpo_elegido(self):
        for h in self.seleccion:
            if h["ref"].get("cuerpo"):
                return h["ref"]["cuerpo"]
        self.mensaje("Elegí primero un cuerpo: es el centro del límite.")
        return None

    def _seleccion_limite(self):
        from .. import api
        from ..api import selectores as sl
        cuerpo = self._cuerpo_elegido() if self._seleccion_libre() else None
        if cuerpo is None:
            return
        formas = {"Caja": "box", "Cilindro (eje X)": "cylinder", "Esfera": "sphere"}
        nombre, ok = QInputDialog.getItem(self, "Seleccionar por límite", "Forma del límite:", list(formas), 0, False)
        if not ok:
            return
        args = {"shape": formas[nombre], "center": cuerpo}
        medidas = {"box": (("x_size", "Largo en X"), ("y_size", "Largo en Y"), ("z_size", "Largo en Z")),
                   "cylinder": (("length", "Largo sobre X"), ("radius", "Radio")), "sphere": (("radius", "Radio"),)}
        for clave, texto in medidas[args["shape"]]:
            valor, ok = QInputDialog.getDouble(self, "Seleccionar por límite", f"{texto} (mm):", 50, 0.001, 1e6, 3)
            if not ok:
                return
            args[clave] = valor
        modo, ok = QInputDialog.getItem(self, "Seleccionar por límite", "Seleccionar:",
                                        ["Dentro del límite", "Dentro y los que lo cruzan", "Fuera del límite"], 0, False)
        if not ok:
            return
        args.update(selection="outside" if modo.startswith("Fuera") else "inside", intersected="cruzan" in modo)
        tipo, ok = QInputDialog.getItem(self, "Seleccionar por límite", "Objetos:", ["Cuerpos", "Caras", "Aristas"], 0, False)
        if not ok:
            return
        args["kind"] = {"Cuerpos": "body", "Caras": "face", "Aristas": "edge"}[tipo]
        ses = self._sesion_api()
        r = api.llamar(ses, "select_by_boundary", args)
        if not r["ok"]:
            self.mensaje(r["mensaje"])
            return
        r = r["result"]
        if args["kind"] == "body":
            self._seleccionar(self._hits_cuerpos(r["bodies"]))
        else:
            ids = r["faces"] if args["kind"] == "face" else r["edges"]
            kind = "cara" if args["kind"] == "face" else "arista"
            self.seleccionar_entidades([sl.referencia(*sl.resolver_id(ses, i, kind)) for i in ids])
        self.mensaje(f"{len(r['bodies'] + r['faces'] + r['edges'])} elegidos.")

    def _seleccion_semilla(self):
        if not self._seleccion_libre():
            return
        from ..nucleo import solidos_modificar as sm
        from ..nucleo import referencias as refs
        from ..timeline import entidades as ent
        estado = self._estado_visible()
        elegidos = [h["ref"] for h in self.seleccion if h["ref"].get("tipo") in ("cara", "arista")]
        if len(elegidos) < 2 or elegidos[-1]["tipo"] != "cara":
            self.mensaje("Elegí los objetos límite (caras o aristas) y, al final, la cara semilla.")
            return
        resueltos = [ent.resolver(r, estado) for r in elegidos]
        cuerpo = estado.cuerpo(elegidos[-1]["cuerpo"])
        semilla = resueltos[-1].forma
        caras = [e.forma for r, e in zip(elegidos[:-1], resueltos, strict=False) if r["tipo"] == "cara" and r["cuerpo"] == cuerpo.id]
        aristas = [e.forma for r, e in zip(elegidos[:-1], resueltos, strict=False) if r["tipo"] == "arista" and r["cuerpo"] == cuerpo.id]
        try:
            vistas = sm.caras_entre_semilla_y_limite(cuerpo.forma, semilla, caras, aristas)
        except Exception as e:  # noqa: BLE001  (un error de OCC no tiene que escaparse del slot)
            self.mensaje(f"No se pudo calcular la selección: {e}")
            return
        self.seleccionar_entidades([refs.referencia(cuerpo.id, f, cuerpo.forma) for f in vistas])
        self.mensaje(f"{len(vistas)} caras elegidas.")

    def _crear_conjunto_seleccion(self):
        if not self.seleccion:
            self.mensaje("Elegí algo antes de guardar el conjunto.")
            return
        nombre, ok = QInputDialog.getText(self, "Crear conjunto de selección", "Nombre:")
        nombre = nombre.strip()
        if not ok or not nombre:
            return
        conjuntos = self.doc.espacios.setdefault("conjuntos_seleccion", {})
        actuales = conjuntos.get(nombre, [])
        conjuntos[nombre] = actuales + [h["ref"] for h in self.seleccion if h["ref"] not in actuales]
        self.doc.modificado = True
        self._refrescar_visibilidad()
        self.mensaje(f"Conjunto «{nombre}»: {len(conjuntos[nombre])} objetos.")

    def _elegir_conjunto_seleccion(self):
        if not self._seleccion_libre():
            return
        conjuntos = self.doc.espacios.get("conjuntos_seleccion") or {}
        if not conjuntos:
            self.mensaje("Todavía no hay conjuntos de selección.")
            return
        nombre, ok = QInputDialog.getItem(self, "Elegir conjunto de selección", "Conjunto:", list(conjuntos), 0, False)
        if ok:
            self.seleccionar_entidades(conjuntos[nombre])

    def _seleccionar(self, hits, nueva=True):
        """`nueva=False`: la misma selección puesta al día tras un cambio del modelo; no abre el navegador ni pisa el aviso."""
        self.seleccion = list(hits)
        self._estado_seleccion = self._estado_visible()
        claves = [h["ref"].get("cuerpo") or h["ref"].get("boceto") or h["ref"].get("id")
                  for h in self.seleccion]
        revelar = nueva and not self.prefs["navegador/no_desplegar_al_seleccionar"]
        self.navegador.seleccionar(claves, revelar=revelar)
        if claves and revelar and self._limpia is None:
            self.acciones["ver_navegador"].setChecked(True)
            self.navegador.show()
        prims = [p for h in self.seleccion for p in self.menu_vista.dibujo(h)]
        self.visor.set_capa("preseleccion", prims)
        from .medidas import texto_medidas
        texto = texto_medidas(self.seleccion, self._estado_seleccion)
        if nueva:
            self.info_seleccion(texto)
        else:
            self._info_sel = texto          # lo muestra `_actualizar`, si no hay un aviso a la vista
        self._actualizar_sugerencias()
        self._resaltar_origen()
        if self.asistente is not None:
            self.asistente.actualizar_seleccion()   # la ficha de lo elegido (IA-13)
        QTimer.singleShot(0, self, self._avisar_seleccion)

    def _avisar_seleccion(self):
        """«seleccion_cambiada» de los plugins: fuera del clic y una sola vez por cambio real (P-395)."""
        refs = self.leer_seleccion()
        marca = (self.doc.token if refs else "", refs)
        if marca != self._seleccion_avisada:
            self._seleccion_avisada = marca
            sdk.emitir("seleccion_cambiada", self.doc, [dict(r) for r in refs])

    def seleccionar_cuerpos(self, ids):
        """Selección en vivo por API, por el mismo camino que el clic del visor."""
        from ..api.errores import error
        if self.panel is not None or self.modo_boceto.activo:
            raise error("APP_BUSY", "Terminá el comando o el boceto antes de cambiar la selección.")
        self._seleccionar(self._hits_cuerpos(ids))

    def leer_seleccion(self):
        """Referencias de lo elegido ahora (get_selection)."""
        return [h["ref"] for h in self.seleccion]

    def seleccionar_entidades(self, refs, modo="replace"):
        """Elige por referencia caras, aristas, perfiles o cuerpos (select_entities), como el clic del visor:
        `modo` replace cambia la selección, add suma a la actual y remove la resta."""
        from ..api.errores import error
        if self.panel is not None or self.modo_boceto.activo:
            raise error("APP_BUSY", "Terminá el comando o el boceto antes de cambiar la selección.")
        actuales = self.leer_seleccion()
        if modo == "add":
            refs = actuales + [r for r in refs if r not in actuales]
        elif modo == "remove":
            refs = [r for r in actuales if r not in refs]
        from .comando import hit_desde_ref
        estado = self._estado_visible()
        mallas = self.mallas_visor()
        self._seleccionar([hit_desde_ref(r, estado, mallas) for r in refs])

    def capturar_visor(self, ancho=None, alto=None):
        """(PNG, ancho, alto) de la vista 3D tal como se ve ahora (capture_viewport); con ancho y alto la reescala."""
        from PySide6.QtCore import QBuffer, QIODevice
        self.visor.terminar_animacion()
        imagen = self.visor.grabFramebuffer()
        if imagen.isNull():                       # el contexto GL todavía no dibujó (ventana recién abierta u oculta)
            imagen = self.visor.grab().toImage()
        if imagen.isNull():
            from ..api.errores import error
            raise error("APP_BUSY", "La vista 3D todavía no tiene imagen: esperá a que la ventana termine de abrir.")
        if ancho and alto and (ancho, alto) != (imagen.width(), imagen.height()):
            imagen = imagen.scaled(ancho, alto, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        buf = QBuffer()
        buf.open(QIODevice.WriteOnly)
        imagen.save(buf, "PNG")
        return bytes(buf.data()), imagen.width(), imagen.height()

    def mostrar_elementos(self, ids, visible):
        from .acciones_navegador import mostrar
        mostrar(self, ids, visible)

    def vista_boceto(self, clave, accion, visible=None):
        from .acciones_navegador import vista_boceto
        return vista_boceto(self, clave, accion, visible)

    def vista_calcomania(self, clave, accion, imagen=None):
        from .acciones_navegador import vista_calcomania
        return vista_calcomania(self, clave, accion, imagen)

    def buscar_en_ventana(self, ids):
        from .acciones_navegador import buscar_en_ventana
        return buscar_en_ventana(self, ids)

    def _alternar_visibilidad_elegida(self):
        claves = [it.data(0, Qt.UserRole) for it in self.navegador.arbol.selectedItems()]
        if claves:
            from .acciones_navegador import elementos
            ids = list(dict.fromkeys(i for k in claves for i in elementos(self, k)))
            self.mostrar_elementos(ids, any(i in self.ocultos for i in ids))

    def _seleccion_desde_navegador(self, claves):
        if self.modo_boceto.activo and self.panel is None:
            navegador_boceto.seleccionar(self, claves)
            return
        if self.panel is not None or self.modo_boceto.activo:
            return
        if len(claves) == 1 and claves[0] in self.vectores.capas:
            from ..restricciones import objetos
            lz = self.vectores.capas[claves[0]]
            self.vectores.seleccionar(claves[0], objetos.raices(lz.b))
            return
        from .comando import hit_desde_ref
        estado = self._estado_visible()
        hits = self._hits_cuerpos([k for k in claves if k in estado.cuerpos])
        hits += [hit_desde_ref({"tipo": "boceto", "boceto": k}, estado)
                 for k in claves if k in estado.bocetos]
        self._seleccionar(hits)

    def _actualizar_sugerencias(self):
        """La tira de comandos sugeridos (PL5): solo con algo elegido y sin un comando ni un boceto abiertos."""
        libre = self.panel is None and not self.modo_boceto.activo and self._limpia is None
        self.tira.mostrar_para(tipos_de_seleccion(self.seleccion) if libre else set(),
                               self._botones_relieve() if libre else ())
        self.barras.mostrar(libre, self.prefs.q, cinta_personal.ocultas(self.tira.catalogo))
        self.area.reubicar()

    def _botones_relieve(self):
        """P-76 F2: con un perfil de un boceto sobre una cara curva elegido, la tira ofrece «Relieve» y «Grabado» (abren el
        Repujado con ese perfil y esa cara, envuelto, para ver la previa)."""
        perfiles = [h for h in self.seleccion if h.get("tipo") == "perfil"]
        if not perfiles:
            return ()
        estado = self.doc.estado_final
        envuelto = next((br.envuelto for h in perfiles if (br := estado.bocetos.get((h.get("ref") or {}).get("boceto")))
                         is not None and br.envuelto), None)
        if envuelto is None or "repujado" not in self.acciones:
            return ()
        icono = self.acciones["repujado"].icon()
        return [(clave, titulo, icono, f"{titulo} sobre la cara curva, con vista previa.",
                 lambda _=False, t=tipo: self._repujar_envuelto(t, perfiles, envuelto["cara"]))
                for clave, titulo, tipo in (("relieve_envuelto", "Relieve", "relieve"), ("grabado_envuelto", "Grabado", "grabado"))]

    def _repujar_envuelto(self, tipo, perfiles, cara):
        from .comando import hit_desde_ref
        from .comandos.crear import Repujado
        self.ejecutar_comando(Repujado(), valores={"tipo": tipo, "perfiles": perfiles, "envolver": True,
                                                    "caras": [hit_desde_ref(cara, self.doc.estado_final)]})

    def _ver_barra(self, tipo, visible=None):
        """P-430: abre o cierra la barra de un plugin (None: al revés de como está) y lo recuerda."""
        if visible is None:
            visible = tipo in sdk_interfaz.barras_ocultas(self.prefs.q)
        sdk_interfaz.ver_barra(self.prefs.q, tipo, visible)
        self._actualizar_sugerencias()
        if visible and not self.barras.isVisible():
            self.aviso_flotante("La barra se ve al cerrar la tarjeta")

    def _clic_en_vista(self, hit):
        if self.panel is not None and hit is not None and hit.get("perfil_debajo"):
            self.aviso_flotante("Ese clic fue a un trazo, no a la región rellena: acercá la vista o hacé clic más "
                                "adentro del relleno.", "info")
        if self.panel is not None or self.modo_boceto.activo:
            return
        mods = QApplication.keyboardModifiers()
        # una letra de un texto elige el texto entero (sin los huecos), así pasa completo a Extruir o Repujado
        grupo = (self.visor.hits_texto(hit) if hit is not None and hit.get("tipo") == "perfil" else None) or [hit]
        if hit is not None and hit.get("tipo") == "cuerpo" and getattr(self, "prioridad_seleccion", None) == "componente":
            grupo = self._hits_cuerpos(self._expandir_componentes([hit["cuerpo"]]))      # el componente entero
        if mods & (Qt.ControlModifier | Qt.ShiftModifier):
            refs = [h["ref"] for h in grupo]
            if any(h["ref"] == hit["ref"] for h in self.seleccion):
                self._seleccionar([h for h in self.seleccion if h["ref"] not in refs])
            else:
                self._seleccionar(self.seleccion + [h for h in grupo if all(x["ref"] != h["ref"] for x in self.seleccion)])
        else:
            self._seleccionar(grupo)

    def _tecla_suprimir(self):
        """Supr: con algo elegido lo borra enseguida (como Fusion); si no, abre el diálogo Suprimir.
        Dentro del boceto borra lo elegido del boceto, sin salir."""
        if self.modo_boceto.activo:
            self.modo_boceto.lienzo.borrar_seleccion()
        elif self.panel is None and self.timeline.lista.hasFocus() and self.timeline.elegidos():
            self._eliminar_varios(self.timeline.elegidos())          # B-366: Supr en el timeline borra los pasos elegidos
        elif self.seleccion and self.panel is None:
            self.suprimir_seleccion()
        else:
            ids = self.panel.comando.antes_de_suprimir(self.panel) if self.panel is not None else []
            if ids is not None:
                self.abrir_suprimir(ids)

    def abrir_suprimir(self, ids):
        from .comandos.modificar import Suprimir
        self.ejecutar_comando(Suprimir(), valores={"objetos": self._hits_cuerpos(ids)} if ids else None)

    def suprimir_seleccion(self):
        if self.panel is not None or self.modo_boceto.activo:
            return
        borrables = [h for h in self.seleccion if h["tipo"] in ("cuerpo", "cara")]
        if borrables:
            from .comandos.modificar import Suprimir
            from .comando import ContextoComando
            from .. import api
            sel, self.seleccion = borrables, []
            self._seleccionar([])

            def borrar():
                sesion = api.Sesion(self.doc)
                try:
                    # si un borrado va aparte después de otro que ya quedó, vuelve todo atrás (y con los mismos ids al repetir)
                    with sesion.transaccion():
                        sesion.tolerar_errores = True       # un paso en rojo queda y se avisa como antes
                        Suprimir().aplicar({"objetos": sel}, ContextoComando(self.doc, self))
                except RuntimeError as e:
                    QMessageBox.warning(self, NOMBRE_APP, str(e))
            self._cambio_aparte(borrar)     # B-894: el cálculo va en otro hilo (FL-3b) y Supr se repite al terminar

    # ------------------------------------------------------------ menú radial (marking menu de Fusion)
    def repetir_ultimo(self):
        """Shift+R (PL2, Plasticity: teclas de opción a la vista): repite el último comando, el mismo
        ítem «Repetir» del menú radial. Dentro del boceto repite la última herramienta de boceto, sin salir."""
        if self.modo_boceto.activo:
            h = self.modo_boceto.lienzo.ultima_herramienta
            if h is None:
                self.mensaje("Todavía no hay una herramienta de boceto para repetir.")
            else:
                self.modo_boceto.herramienta(h)
            return
        if self._ultimo_comando is None:
            self.mensaje("Todavía no hay un comando para repetir.")
            return
        self.ejecutar_comando(self._ultimo_comando())

    def _items_radial(self):
        """Los 8 comandos del primer nivel, en el orden de la referencia de Fusion (horario desde arriba):
        Repetir, Pulsar/Tirar, Rehacer, Agujero, Boceto ▸, Mover/copiar, Deshacer, Suprimir. Con un comando
        o una herramienta de boceto activos, a la derecha queda Aceptar y a la izquierda Cancelar."""
        from .menu_radial import ItemRadial as I
        acc = self.acciones

        def de_accion(clave):
            a = acc[clave]
            motivo = {"deshacer": "No hay nada para deshacer", "rehacer": "No hay nada para rehacer"}.get(
                clave, "Terminá el boceto primero" if self.modo_boceto.activo else "")      # B-2227
            return I(a.text().split("\t")[0], a.trigger, a.icon(), a.isEnabled(), motivo=motivo)

        ultimo = self._ultimo_comando
        if self.modo_boceto.activo:
            from .editor_boceto import HERRAMIENTAS
            h = self.modo_boceto.lienzo.ultima_herramienta
            accion = self.modo_boceto.acciones.get(f"sk_{h}")
            repetir = I(f"Repetir {HERRAMIENTAS.get(h, (h,))[0]}" if h else "Repetir", self.repetir_ultimo if h else None,
                        accion.icon() if accion else None, h is not None and (accion is None or accion.isEnabled()),
                        motivo=accion.toolTip() if accion is not None else "Todavía no hay nada que repetir")
        else:
            repetir = I(f"Repetir {ultimo.TITULO}" if ultimo else "Repetir", (lambda: self.ejecutar_comando(ultimo()))
                        if ultimo else None, icono(ultimo.ICONO) if ultimo else None, ultimo is not None,
                        motivo="Todavía no hay nada que repetir")
        items = [repetir, de_accion("pulsar_tirar"), de_accion("rehacer"), de_accion("agujero"),
                 I("Boceto", None, icono("boceto"), True, sub=self._items_radial_boceto()), de_accion("mover_copiar"),
                 de_accion("deshacer"), I("Suprimir", self._tecla_suprimir, icono("suprimir"))]
        if self.modo_boceto.activo:                      # B-2379: en el boceto es su «Mover/copiar», como «Repetir»
            a = self.modo_boceto.acciones["sk_mover"]
            items[5] = I(a.text().split("\t")[0], a.trigger, a.icon(), a.isEnabled(), motivo=a.toolTip())
        if self.panel is not None:
            panel = self.panel
            items = [None] * 8
            items[2] = I("Aceptar", panel.aceptar, icono("terminar"))
            items[6] = I("Cancelar", panel.cancelar, icono("cancelar"))
            clase = type(panel.comando)          # B-468: como Fusion, «Repetir <comando>»: acepta este y abre otro igual
            items[0] = I(f"Repetir {clase.TITULO}", lambda: panel.aceptar() or (self.panel is None and self.ejecutar_comando(clase())),
                         icono(clase.ICONO), panel.boton_ok.isEnabled(), motivo="Completá la tarjeta primero")
        elif self.modo_boceto.activo and self.modo_boceto.lienzo.herramienta != "seleccionar":
            lienzo = self.modo_boceto.lienzo
            items[2] = I("Aceptar", lienzo.aceptar_herramienta, icono("terminar"))
            items[6] = I("Cancelar", lienzo.cancelar, icono("cancelar"))
        return items

    def _items_radial_boceto(self):
        """Segundo nivel (comandos de boceto), como Fusion: Terminar boceto, Rectángulo de 2 puntos, Spline,
        Proyectar, Línea, Desfase, Cota de boceto y Círculo de centro y diámetro."""
        from .menu_radial import ItemRadial as I
        mb = self.modo_boceto

        def herramienta(clave):     # en el boceto, en gris como en la cinta; fuera, pide el plano y queda activa
            a = mb.acciones[clave]
            return I(a.text().split("\t")[0], lambda: self._herramienta_boceto(clave), a.icon(), a.isEnabled() or not mb.activo,
                     motivo=a.toolTip())

        return [I("Terminar boceto", mb.terminar, icono("terminar"), mb.activo, motivo="No hay un boceto abierto"),
                herramienta("sk_rectangulo"),
                herramienta("sk_spline_ajuste"), herramienta("sk_proyectar"), herramienta("sk_linea"),
                herramienta("sk_desfase"), herramienta("sk_cota"), herramienta("sk_circulo")]

    def _herramienta_boceto(self, clave):
        """Herramienta de boceto desde el menú radial: fuera del boceto primero pide el plano (como Fusion)."""
        if self.modo_boceto.activo:
            self.modo_boceto.acciones[clave].trigger()
        else:
            self.crear_boceto()
            self._herramienta_pendiente = clave

    def _apoyar_en_plano(self, clase):
        """Clic derecho › Apoyar en el plano: apoya los cuerpos elegidos en Z = 0 y lo deja hecho."""
        estado = self.doc.estado_final
        ids = list(dict.fromkeys(h["ref"].get("cuerpo") for h in self.seleccion if h["ref"].get("cuerpo")))
        valores = {"cuerpos": self._hits_cuerpos([c for c in ids if c in estado.cuerpos], estado)} if ids else None   # cara, arista o cuerpo: su cuerpo
        panel = self.ejecutar_comando(clase(), valores=valores)
        if panel is not None:
            panel.aceptar()

    def _filas_plugins(self, lugar):
        """P-513: filas de las herramientas de plugin que piden el clic derecho de `lugar` (SDK 1.58)."""
        return filas_clic_derecho(lugar, self.acciones, self.tira.catalogo)

    def _contexto_radial(self, fondo=False):
        """Lista de debajo del menú radial: comandos según lo elegido, vista, aislar y espacios de trabajo. `fondo`:
        el clic cayó en la vista vacía."""
        from .comandos import CATALOGO
        filas = []
        tipos = tipos_de_seleccion(self.seleccion)
        if "cara" in tipos and any(h.get("plano") is not None for h in self.seleccion):
            filas.append(("Crear boceto", self._boceto_en_seleccion))
        for clave in comandos_sugeridos(tipos, CATALOGO, maximo=None, catalogo=self.tira.catalogo):
            clase = CATALOGO[clave]
            filas.append((clase.TITULO, lambda c=clase: self.ejecutar_comando(c()), getattr(clase, "ATAJO", "") or ""))
        if "apoyar" in CATALOGO and self.doc.estado_final.cuerpos:   # con lo elegido, o con todo si no hay nada
            filas.append((CATALOGO["apoyar"].TITULO, lambda c=CATALOGO["apoyar"]: self._apoyar_en_plano(c)))
        if self.modo_boceto.activo:                     # B-739: la manija de una spline, a un clic del botón derecho
            manija = self.modo_boceto.acciones["sk_manija"]
            filas.append(("Manija de spline", lambda: self._herramienta_boceto("sk_manija"), "",
                          manija.isEnabled(), manija.toolTip()))
        if self.seleccion:
            filas.append(("Borrar la selección", lambda: self._seleccionar([])))
        if filas:
            filas.append(None)
        cuerpos = [h["ref"].get("cuerpo") for h in self.seleccion if h["tipo"] == "cuerpo"]
        if len(cuerpos) == 1:
            filas.append(("Aislar", lambda c=cuerpos[0]: self._accion_navegador("aislar", c)))
        if cuerpos:
            filas.append(("Propiedades", self._propiedades_de_seleccion))
        if self.ocultos:
            filas.append(("Anular aislamiento", lambda: self._accion_navegador("desaislar", None)))
        filas += [("Mirar a", lambda: self.barra_nav.modos["mirar"].setChecked(True)),
                  ("Ajustar", self.acciones["ajustar"].trigger, "F6")]
        modos = getattr(self.barra_nav, "modos", {})
        for clave, texto in (("encuadre", "Encuadre"), ("zoom", "Zoom"), ("orbita", "Órbita")):
            if clave in modos:
                filas.append((texto, modos[clave].trigger))
        lugar = "boceto" if self.modo_boceto.activo else "fondo" if fondo else None
        if lugar and (propias := self._filas_plugins(lugar)):
            filas += [None, *propias]
        filas.append(None)
        filas += [("Renderizar", lambda: self.abrir_espacio("render")),
                  ("Animación", lambda: self.abrir_espacio("animacion")),
                  ("Dibujo", lambda: self.abrir_espacio("dibujo"))]
        return filas

    def _menu_vista(self, hit, pos_global):
        """Clic derecho en la vista: el menú radial de Fusion con la lista de contexto debajo."""
        if (hit is not None and self.panel is None and not self.modo_boceto.activo
                and all(h["ref"] != hit["ref"] for h in self.seleccion)):
            self._seleccionar([hit])
        filas = []
        if self.panel is not None and self.panel.comando.CLAVE == "aspecto":
            panel = self.panel
            if panel.comando.puede_quitar_color(panel, hit):
                filas.append(("Quitar color propio", lambda: panel.comando.quitar_color(panel, hit)))
        return self.abrir_menu_radial(pos_global, filas, fondo=hit is None)

    def abrir_menu_radial(self, pos_global, filas=(), fondo=False):
        from .menu_radial import MenuRadial
        contexto = list(filas) if self.panel is not None else self._filas_origen(pos_global) + self._contexto_radial(fondo)
        menu = MenuRadial(self._items_radial(), contexto, self)
        menu.abrir(pos_global)
        self._menu_radial = menu
        return menu

    def _gesto_radial(self, indice):
        """Clic derecho + arrastrar hacia un comando + soltar: lo ejecuta sin mostrar el menú."""
        item = self._items_radial()[indice]
        if item is not None and item.activo and item.funcion is not None and not item.sub:
            item.funcion()

    # ------------------------------------------------------------ "Seleccionar otro" (pulsación larga)
    # La tabla de verdad es medidas.NOMBRES (singular y plural); acá quedan solo los singulares.
    NOMBRES_ENTIDAD = {k: v[0] for k, v in _NOMBRES_ENTIDAD.items()}

    def nombre_entidad(self, hit):
        """Texto para la lista de "Seleccionar otro": "Cara (Cuerpo1)", "Plano XY", "Perfil (Boceto1)"…"""
        tipo, ref = hit["tipo"], hit["ref"]
        base = self.NOMBRES_ENTIDAD.get(tipo, tipo)
        cuerpo = self._estado_visible().cuerpos.get(hit.get("cuerpo")) if hit.get("cuerpo") else None
        if tipo == "cuerpo":
            return self.nombre_cuerpo(cuerpo) if cuerpo is not None else base
        if ref.get("id") in ("XY", "XZ", "YZ", "X", "Y", "Z", "O"):
            return f"{base} {ref['id']}" if ref["id"] != "O" else "Origen"
        if ref.get("boceto"):
            try:
                return f"{base} ({self.doc.operaciones[self.doc.indice(ref['boceto'])].nombre})"
            except Exception:  # noqa: BLE001 — un boceto que ya no existe: solo el tipo
                return base
        if ref.get("id") is not None:
            try:
                return self.doc.operaciones[self.doc.indice(ref["id"])].nombre
            except Exception:  # noqa: BLE001
                return base
        return f"{base} ({self.nombre_cuerpo(cuerpo)})" if cuerpo is not None else base

    def _seleccion_otra(self, entidades, pos_global):
        """Lista de lo que hay bajo el cursor; al pasar por cada fila se resalta en la vista y el clic lo
        elige (vale también dentro de un comando, para tomar una cara o un plano tapados)."""
        m = QMenu(self)
        m.addSection("Seleccionar otro")
        for h in entidades:
            dibujo = [(prim[0], prim[1], estilo_asas.rgb("resaltado"), prim[3]) for prim in (h.get("dibujo") or [])]
            a = m.addAction(self.nombre_entidad(h))
            a.hovered.connect(lambda dib=dibujo: self.visor.set_capa("seleccion_otra", dib))
            a.triggered.connect(lambda _=False, h=h: self.visor.entidad_elegida.emit(h))
        m.aboutToHide.connect(lambda: self.visor.set_capa("seleccion_otra", None))
        m.popup(pos_global)
        self._menu_otro = m
        return m

    def _boceto_en_seleccion(self):
        hit = next((h for h in self.seleccion if h["tipo"] == "cara" and h.get("plano") is not None), None)
        if hit is None:
            return
        self._seleccionar([])
        if self._salir_de_boceto():
            self._iniciar_boceto(self._boceto_nuevo(hit["plano"], hit["ref"]), hit["plano"],
                                 {"op": None, "plano": "cara", "marco": hit["plano"].marco(), "cara": hit["ref"]})

    def _accion_navegador(self, accion, clave):
        """Menú contextual del navegador (como el de Fusion sobre cuerpos, bocetos y construcción)."""
        from .comandos.modificar import Aspecto, MaterialFisico, MoverCopiar, Quitar, Suprimir
        estado = self.doc.estado_final
        if accion in ("elegir_conjunto", "actualizar_conjunto") and clave.startswith("sel:"):
            conjuntos = self.doc.espacios.get("conjuntos_seleccion") or {}
            if clave[4:] in conjuntos and self._seleccion_libre():
                if accion == "elegir_conjunto":
                    self.seleccionar_entidades(conjuntos[clave[4:]])
                elif self.seleccion:
                    conjuntos[clave[4:]] = [h["ref"] for h in self.seleccion]
                    self.doc.modificado = True
                    self._refrescar_visibilidad()
                    self.mensaje(f"Conjunto «{clave[4:]}»: {len(conjuntos[clave[4:]])} objetos.")
                else:
                    self.mensaje("Elegí algo antes de actualizar el conjunto.")
            return
        if accion == "elegir_conjunto":
            from ..api.herramientas_navegador import datos_navegador
            ids = datos_navegador(self.doc)["conjuntos"].get(clave, {}).get("miembros", [])
            self._seleccion_desde_navegador([i for i in ids if i in estado.cuerpos or i in estado.bocetos])
            return
        if accion == "renombrar_cuerpo" and clave in estado.cuerpos:
            nombre, ok = QInputDialog.getText(self, "Renombrar", "Nombre:", text=self.nombre_cuerpo(estado.cuerpos[clave]))
            if ok and nombre.strip():
                self.doc.set_propiedad([clave], "nombre", nombre.strip())
        elif accion.startswith("opacidad:"):
            from .acciones_navegador import llamar
            llamar(self, "set_body_opacity", opacity=int(accion.split(":")[1]),
                   bodies=None if clave == "__raiz__" else [clave])
        elif accion == "buscar_ventana":
            self.buscar_en_ventana(list(estado.cuerpos) if clave == "__raiz__" else [clave])
        elif accion == "exportar_malla" and clave in estado.componentes:      # B-946: solo lo suyo, con subcomponentes
            suyos = {c for c, cu in estado.cuerpos.items() if cu.componente in familia(estado, clave)}
            if suyos:
                self.exportar_malla(elegidos=suyos)
            else:
                self.mensaje("Ese componente no tiene cuerpos para guardar.")
        elif accion in ("exportar_malla", "exportar"):
            from .acciones_navegador import elementos
            self._seleccion_desde_navegador([] if clave == "__raiz__" else elementos(self, clave))
            self.acciones[accion].trigger()
        elif accion == "aislar":
            self.ocultos |= {c for c in estado.cuerpos if c != clave}
            self.ocultos.discard(clave)
            self._refrescar_visibilidad()
        elif accion == "desaislar":
            self.ocultos -= set(estado.cuerpos)
            self._refrescar_visibilidad()
        elif accion == "propiedades":
            from .acciones_navegador import propiedades
            propiedades(self, [clave])
        elif accion in ("renombrar_paso",):
            self._renombrar(clave)
        elif accion == "buscar_timeline":
            self.timeline.resaltar(clave)
        elif accion == "borrar_paso":
            self._cambio_aparte(lambda: self.doc.eliminar(clave))      # B-896
        elif accion == "boceto_dxf":
            self.guardar_boceto_dxf(clave)
        elif accion == "boceto_svg":
            self.guardar_boceto_svg(clave)
        elif accion == "animar_union":
            self.animar_union(clave)
        elif accion == "accionar_union":
            from .comandos.ensamblar import AccionarUniones
            self.ejecutar_comando(AccionarUniones(), valores={"union": clave})
        elif accion == "activar_componente":
            self.doc.activar_componente(clave)       # no recalcula ni entra en el deshacer: solo avisa al documento
        elif accion == "fijar_componente":
            from ..api.herramientas_boceto import nombre_nuevo
            from ..timeline.ops_ensamblar import es_fijo, paso_de_fijar
            nueva, es_nuevo = paso_de_fijar(self.doc, clave, not es_fijo(estado, clave), nombre_nuevo)   # B-1138: cualquier componente
            self._cambio_aparte(lambda: self._agregar(nueva) if es_nuevo else self._reemplazar(nueva))     # B-892
        elif accion in ("anclar_componente", "posicion_inicial_componente"):       # menú del navegador (ASM-15)
            from .comando import hits_cuerpos
            from .comandos.ensamblar import AnclarComponente, PosicionInicial
            comps = familia(estado, clave)          # B-1147: un padre que solo tiene subcomponentes también
            cuerpos = [c for c, cu in estado.cuerpos.items() if cu.componente in comps][:1]
            if not cuerpos:
                self.mensaje("Ese componente no tiene cuerpos.")
            elif accion == "anclar_componente":
                anclado = bool(estado.componentes.get(clave, {}).get("anclado"))
                self.ejecutar_comando(AnclarComponente(), valores={"cuerpos": hits_cuerpos(cuerpos, estado),
                                                                   "anclado": not anclado, "componente": clave})
            else:
                self.ejecutar_comando(PosicionInicial(), valores={"cuerpos": hits_cuerpos(cuerpos, estado),
                                                                  "componente": clave})
        elif accion == "aislar_componente":
            comps = familia(estado, clave)       # aislar un padre deja ver su subensamblaje entero
            self.ocultos |= {c for c, cu in estado.cuerpos.items() if cu.componente not in comps}
            self.ocultos -= {c for c, cu in estado.cuerpos.items() if cu.componente in comps}
            self._refrescar_visibilidad()
        elif accion == "analisis_editar":
            from .comandos.inspeccionar import ANALISIS_POR_TIPO
            nombre = clave.split(":", 1)[1]
            comando = ANALISIS_POR_TIPO[self.doc.analisis[nombre]["tipo"]]()
            comando.editando = nombre
            self.ejecutar_comando(comando, valores=comando.desde_params(self.doc.analisis[nombre]["params"], ContextoComando(self.doc, self)))
        elif accion == "ciclar_color":
            self.doc.set_propiedad([clave], "ciclo_color", int(self.doc.propiedades.get(clave, {}).get("ciclo_color", 0)) + 1)
        elif accion == "analisis_borrar":
            self.doc.quitar_analisis(clave.split(":", 1)[1])
        elif accion == "analisis_ojo":
            self.doc.alternar_analisis(clave.split(":", 1)[1])
        elif accion in ("mover", "aspecto", "material", "quitar", "suprimir"):
            clase = {"mover": MoverCopiar, "aspecto": Aspecto, "material": MaterialFisico, "quitar": Quitar,
                     "suprimir": Suprimir}[accion]
            ids = list(estado.cuerpos) if clave == "__raiz__" else [clave]
            self.ejecutar_comando(clase(), valores={"objetos" if accion in ("aspecto", "suprimir") else "cuerpos":
                                                      self._hits_cuerpos(ids, estado)})

    def claves_navegador_de(self, op_id):
        """Claves del navegador de lo que crea el paso `op_id` (su boceto, plano, unión, componente o cuerpos); si
        no crea nada propio (empalme, vaciado…), los cuerpos que modifica."""
        estado = self.doc.estado_final
        propias = [op_id] + [k for k in list(estado.planos) + list(estado.ejes) + list(estado.puntos) +
                             list(estado.lienzos) if str(k).split("_")[0] == op_id]
        propias += [c.id for c in estado.cuerpos.values() if c.op_id == op_id]
        if any(self.navegador.item(k) is not None for k in propias):
            return propias
        try:
            deps = self.doc.operacion(op_id).dependencias()
        except Exception:  # noqa: BLE001 — sin dependencias legibles no hay a qué apuntar
            deps = set()
        return [c.id for c in estado.cuerpos.values() if c.op_id in deps]

    # ------------------------------------------------------------ «De dónde viene esta cara»
    MAX_ORIGENES = 12       # con una selección enorme (Seleccionar todo) no se calcula el origen de cada cosa

    def origenes_de_seleccion(self):
        """Origen (`timeline.origen.origen_de`) de cada cara, arista, vértice o cuerpo elegidos de los que se pueda saber.
        Con un comando o un boceto abiertos no hay selección libre: no se resalta nada."""
        if self.panel is not None or self.modo_boceto.activo:
            return []
        from ..timeline.origen import origen_de
        return [o for h in self.seleccion[:self.MAX_ORIGENES] if (o := origen_de(self.doc, h["ref"])) is not None]

    def _resaltar_origen(self):
        """Pinta en amarillo, en el timeline y el navegador, los pasos de los que viene lo elegido: el que lo creó fuerte
        y los que lo modificaron suave. Con «no desplegar» activo, además marca el cuerpo elegido y, si está dentro de
        una rama cerrada, la fila visible más cercana. Con nada elegido (o sin origen) saca el resaltado."""
        origenes = self.origenes_de_seleccion()
        creo = list(dict.fromkeys(o["creo"] for o in origenes if o["creo"]))
        modificaron = [m for m in dict.fromkeys(m for o in origenes for m in o["modificaron"]) if m not in creo]
        self.timeline.resaltar_origen(creo, modificaron)
        cuerpos = {o["cuerpo"] for o in origenes if o["cuerpo"]}
        estado = self.doc.estado_final

        def claves(ops):
            """Claves del navegador de los pasos `ops`: entre los CUERPOS, solo los de lo elegido (un paso puede crear
            varios: un STEP importado, un patrón); las filas que no son cuerpos (boceto, plano, unión) quedan igual."""
            return [k for op in ops for k in self.claves_navegador_de(op)
                    if k not in estado.cuerpos or k in cuerpos]

        ubicacion = ()
        if self.prefs["navegador/no_desplegar_al_seleccionar"] and self.panel is None and not self.modo_boceto.activo:
            ubicacion = [h["ref"].get("cuerpo") or h["ref"].get("boceto") or h["ref"].get("id")
                         for h in self.seleccion]
        self.navegador.resaltar_origen(claves(creo), claves(modificaron), ubicacion)

    def _filas_origen(self, pos_global):
        """Filas del menú de clic derecho sobre una cara, arista, vértice o cuerpo elegido: «Ir a la operación que la
        creó» y «Editar la operación» (con varias operaciones, esta abre una lista con cada una)."""
        if len(self.seleccion) != 1:
            return []
        origenes = self.origenes_de_seleccion()
        if not origenes:
            return []
        o = origenes[0]
        esto = {"cara": "esta cara", "arista": "esta arista", "vertice": "este vértice",
                "cuerpo": "este cuerpo"}[self.seleccion[0]["ref"]["tipo"]]
        pasos = [o["creo"], *o["modificaron"]]
        editar = (lambda: self.editar_operacion(o["creo"])) if len(pasos) == 1 else (
            lambda: self._lista_origen(pasos, o["creo"], pos_global))
        return [(f"Ir a la operación que creó {esto}", lambda: self.ir_a_operacion(o["creo"])),
                (f"Editar la operación de {esto}" + ("…" if len(pasos) > 1 else ""), editar), None]

    def _lista_origen(self, pasos, creo, pos_global):
        """Lista de los pasos de los que viene lo elegido (el que lo creó primero): elegir uno lo edita."""
        m = QMenu(self)
        m.addSection("Operaciones de esta selección")
        for op_id in pasos:
            op = self.doc.operacion(op_id)
            m.addAction(f"{op.nombre} — {'la creó' if op_id == creo else 'la modificó'}",
                        lambda i=op_id: self.editar_operacion(i))
        m.popup(pos_global)
        self._menu_origen = m
        return m

    def ir_a_operacion(self, op_id):
        """«Ir a la operación»: elige el paso en el timeline (lo trae a la vista) y despliega su elemento en el
        navegador, sin elegirlo (elegirlo cambiaría la selección de la vista y se perdería el resaltado)."""
        self.timeline.resaltar(op_id)
        for k in self.claves_navegador_de(op_id):
            if self.navegador.revelar(k):
                break

    def buscar_en_navegador(self, op_id):
        """Timeline › «Buscar en navegador» (Fusion: Find in Browser): despliega el navegador hasta el elemento
        del paso y lo deja elegido. Devuelve la clave encontrada (o None)."""
        clave = next((k for k in self.claves_navegador_de(op_id) if self.navegador.item(k) is not None), None)
        if clave is None:
            op = self.doc.operacion(op_id)
            self.mensaje(f"«{op.nombre}» no tiene un elemento en el navegador (¿suprimido o después del marcador?).")
            return None
        if not self.navegador.isVisible():
            self.acciones["ver_navegador"].setChecked(True)
            self._mostrar_elemento("ver_navegador", True)
        if self.navegador.arbol.isHidden():
            self.navegador.b_plegar.click()          # el navegador estaba plegado: se despliega
        self.navegador.revelar(clave)
        self.navegador.arbol.setCurrentItem(self.navegador.item(clave))
        self.navegador.ajustar_alto()
        return clave

    def _elegido_en_navegador(self, ident):
        """Con un comando abierto, elegir en el navegador también selecciona (como en Fusion)."""
        from .comando import Seleccion, hit_desde_ref
        if self.panel is None or self.panel.activa is None:
            return False
        estado = self.panel.ctx.estado
        filtros = self.panel.activa.filtros
        if "perfil" in filtros and self.panel.elegir_boceto(ident):
            return True
        if (ref := self.panel.comando.ref_del_navegador(self.panel, ident)) is not None:
            pass
        elif ident in estado.cuerpos and "cuerpo" in filtros:
            ref = {"tipo": "cuerpo", "cuerpo": ident}
        elif ident in estado.componentes and "componente" in filtros:
            ref = {"tipo": "componente", "componente": ident}
        elif ident in estado.bocetos and filtros & {"boceto", "plano"}:
            ref = {"tipo": "boceto", "boceto": ident}
        elif (ident in estado.planos or ident.strip("_").upper() in ("XY", "XZ", "YZ")) and "plano" in filtros:
            ref = {"tipo": "plano", "id": ident if ident in estado.planos else ident.strip("_").upper()}
        elif (ident in estado.ejes or ident.strip("_").upper() in ("X", "Y", "Z")) and "eje" in filtros:
            ref = {"tipo": "eje", "id": ident if ident in estado.ejes else ident.strip("_").upper()}
        elif (ident in estado.puntos or ident == "__o__") and "punto" in filtros:
            ref = {"tipo": "punto", "id": ident if ident in estado.puntos else "O"}
        else:
            return False
        assert isinstance(self.panel.activa, Seleccion)
        self.panel._elegida(hit_desde_ref(ref, estado, self.mallas_visor()))
        return True

    def _modo_contactos(self, modo):
        """ENSAMBLAR › Activar conjuntos de contactos / Activar todos / Desactivar todos."""
        from .. import api
        r = api.llamar(self._sesion_api(), "set_contact_mode", {"mode": modo})
        textos = {"sets": "Contactos activados para los conjuntos.", "all": "Contactos activados entre todos los componentes.",
                  "none": "Contactos desactivados."}
        self.mensaje(textos[modo] if r["ok"] else f"Contactos: {r['mensaje']}", 5000)

    def _propiedades_de_seleccion(self):
        """INSPECCIONAR › Propiedades y la fila del menú radial: el cuerpo elegido en la vista o en el navegador."""
        ids = [h["ref"].get("cuerpo") for h in self.seleccion if h["tipo"] == "cuerpo"] or \
              [h["ref"].get("componente") for h in self.seleccion if h["tipo"] == "componente"]
        ids = [i for i in ids if i]
        if not ids:
            self.mensaje("Propiedades: elegí un cuerpo o un componente.", 5000)
            return
        from .acciones_navegador import propiedades
        propiedades(self, ids)

    def _propiedades(self, ident):
        if self._elegido_en_navegador(ident):
            return
        estado = self.doc.estado_final
        cuerpo = estado.cuerpos.get(ident)
        if cuerpo:
            n = formato.numero
            if cuerpo.tipo == "malla":
                self.mensaje(f"{cuerpo.nombre}: volumen {n(formato.longitud(cuerpo.forma.volumen(), 3), miles=True)} {formato.sufijo(3)} · "
                             f"área {n(formato.longitud(cuerpo.forma.area(), 2), miles=True)} {formato.sufijo(2)} · "
                             "malla válida", 10000)
                return
            volumen = (f"volumen {n(formato.longitud(geo.volumen(cuerpo.forma), 3), miles=True)} {formato.sufijo(3)} · "
                       if cuerpo.tipo != "superficie" else "")
            tipo = "superficie válida" if cuerpo.tipo == "superficie" else "sólido válido"
            self.mensaje(f"{cuerpo.nombre}: {volumen}"
                         f"área {n(formato.longitud(geo.area(cuerpo.forma), 2), miles=True)} {formato.sufijo(2)} · "
                         f"{tipo if geo.es_valida(cuerpo.forma) else '⚠ geometría inválida'}", 10000)
        elif ident in estado.bocetos:
            b = estado.bocetos[ident]
            nombre = {o.id: o.nombre for o in self.doc.operaciones}.get(ident, b.nombre)     # B-273: el vigente
            self.mensaje(f"{nombre}: {len(b.perfiles)} perfil(es) cerrado(s). Doble clic para editarlo; clic lento o F2 para renombrarlo.", 8000)

    def _intentar(self, funcion, al_rechazar=None):
        """Hace `funcion`; si el documento no la toma avisa (o le pasa el motivo a `al_rechazar`) y devuelve False."""
        try:
            funcion()
            return True
        except (ErrorDocumento, ValueError) as e:
            if isinstance(e.__cause__, aislado.Cancelado):      # Esc o Cancelar en plena espera: el comando también se cierra
                self.mensaje("Cálculo cancelado: el documento quedó como estaba.", 5000)
                panel = self.panel
                if panel is not None:
                    QTimer.singleShot(0, panel, panel.cancelar)
                return False
            from ..registro_uso.ganchos import error
            error(e, origen="ui")
            if al_rechazar is not None:
                al_rechazar(str(e))
            elif self.panel is not None:    # B-503 (regla 14): con un comando abierto, un renglón en su panel, sin cuadro
                self.panel._mostrar(str(e), tipo="error")
            else:
                QMessageBox.warning(self, NOMBRE_APP, str(e))
            return False

    def _agregar(self, op, aparte=False):
        res = self.doc.agregar(op, aparte=aparte)
        self._informar(op, res)

    def _reemplazar(self, op, aparte=False):
        res = self.doc.reemplazar(op.id, op, aparte=aparte, confirmar=True)
        self._informar(op, res)

    def _informar(self, op, res):
        if res.estado in ("error", "aviso"):
            prefijo = "Aviso en " if res.estado == "aviso" else ""
            texto = " ".join(f"{prefijo}{op.nombre}: {res.mensaje}".splitlines())
            if len(texto) > 45:
                texto = texto[:44] + "…"
            if res.estado == "error":
                QMessageBox.warning(self, "La operación tiene un error", texto)
            else:
                self.mensaje(texto, 8000)
        else:
            indice = self.doc.indice(op.id)
            cuerpos = [c for c in self.doc.estado_en(indice + 1).cuerpos.values() if c.op_id == op.id]
            nombre = self.nombre_cuerpo(cuerpos[0]) if len(cuerpos) == 1 else op.nombre
            if len(nombre) > 37:
                nombre = nombre[:36] + "…"
            self.mensaje(f"{nombre}: listo.", 4000)

    def _renombrar_desde_navegador(self, tipo, clave, nombre):
        """Nombre nuevo escrito en el lugar en el navegador (doble clic o F2)."""
        from .acciones_navegador import renombrar_varios
        if renombrar_varios(self, tipo, clave, nombre):
            return
        if tipo == "objeto_boceto":
            navegador_boceto.renombrar(self, clave, nombre)
        elif tipo == "cuerpo":
            self._intentar(lambda: self.doc.set_propiedad([clave], "nombre", nombre))
        else:
            self._intentar(lambda: self.doc.renombrar(clave.split("_")[0], nombre))

    def _suprimir_varios(self, ids, suprimir):
        """Timeline › «Suprimir N pasos» (varios elegidos con Ctrl): un solo paso de deshacer."""
        from .acciones_navegador import llamar
        r = llamar(self, "suppress_feature", feature=list(ids), suppressed=suprimir)
        if r["ok"] and r["avisos"]:
            self.mensaje(" ".join(r["avisos"]), 10000)

    def _eliminar_varios(self, ids):
        """Timeline › «Eliminar N pasos» y Supr con pasos elegidos (B-366): un solo paso de deshacer."""
        from .acciones_navegador import llamar
        self._cambio_aparte(lambda: llamar(self, "delete_feature", feature=list(ids)))     # B-896: el cálculo, en otro hilo

    def _configurar_paso(self, op_id):
        """Timeline › «Configurar» (Fusion: Configure › Suppression): suma la columna «Suprimir» del paso a la tabla."""
        from .acciones_navegador import llamar
        op = self.doc.operacion(op_id)
        if any(c.get("op") == op_id for c in self.doc.configuraciones.get("columnas", [])):
            self.mensaje(f"«{op.nombre}» ya está en la tabla de configuraciones.")
        elif llamar(self, "manage_configurations", action="add_column",
                    column={"type": "suppress", "feature": op_id})["ok"]:
            self.mensaje(f"Se sumó «Suprimir {op.nombre}» a la tabla de configuraciones.")

    def _buscar_pasos_en_ventana(self, ids):
        """Timeline › «Buscar en la ventana» (Fusion: Find in Window): elige y encuadra los cuerpos que crearon los pasos."""
        try:
            cuerpos = self._sesion_api().cuerpos_de_pasos(ids)
        except Exception as e:  # noqa: BLE001 — el error de la API trae su mensaje claro
            self.mensaje(str(getattr(e, "mensaje", e)), 8000)
            return
        self.buscar_en_ventana(cuerpos)

    def _crear_conjunto_de_pasos(self, ids):
        """Timeline › «Crear conjunto de selección…»: guarda los cuerpos de los pasos bajo el nombre que se escribe."""
        from .acciones_navegador import llamar
        usados = {c["name"] for c in llamar(self, "manage_selection_sets", action="list")["result"]["sets"]}
        n = len(usados) + 1
        while f"Conjunto {n}" in usados:
            n += 1
        nombre, ok = QInputDialog.getText(self, "Crear conjunto de selección", "Nombre:", text=f"Conjunto {n}")
        if ok and nombre.strip():
            r = llamar(self, "manage_selection_sets", action="create", name=nombre.strip(), steps=list(ids))
            if r["ok"]:
                self.mensaje(f"Conjunto «{nombre.strip()}» guardado ({r['result']['count']} en total).")

    def _renombrar(self, op_id):
        op = self.doc.operacion(op_id)
        nombre, ok = QInputDialog.getText(self, "Renombrar", "Nombre:", text=op.nombre)
        if ok and nombre.strip():
            self.doc.renombrar(op_id, nombre.strip())

    def _deshacer(self):
        # B-429: con un comando abierto el primer Ctrl+Z lo cancela y no toca el timeline; una tarjeta viva (P-603) sigue
        if self.panel is not None and not self.panel.comando.VIVA:
            if not self.panel.comando.deshacer_gesto(self.panel):   # Mover fácil vuelve un gesto y sigue
                self.panel.cancelar()
            return
        if self.modo_boceto.activo:
            self.modo_boceto.lienzo.deshacer()
        elif not self.arrastre.deshacer():
            # deshacer también revierte doc.espacios (guiones de animación)
            self._cambio_aparte(lambda: self._deshacer_doc(self.doc.deshacer))

    def _rehacer(self):
        if self.modo_boceto.activo:
            self.modo_boceto.lienzo.rehacer()
            return
        self._cambio_aparte(lambda: self._deshacer_doc(self.doc.rehacer))

    def _deshacer_doc(self, accion):
        """Deshacer o rehacer en el documento (también revierte doc.espacios, los guiones de animación). B-755: la extrusión
        que se va vuelve a mostrar el boceto que ocultó al aceptarla; la que vuelve lo oculta otra vez."""
        antes = {o.id for o in self.doc.operaciones}
        accion()
        self.releer_espacios()
        despues, ocultos = {o.id for o in self.doc.operaciones}, set(self.ocultos)
        for op_id, usados in self._consumidos.items():
            if op_id in antes - despues:
                self.ocultos -= usados
            elif op_id in despues - antes:
                self.ocultos |= usados
        if self.ocultos != ocultos:
            self._refrescar_visibilidad()

    def _cambio_aparte(self, funcion, al_terminar=None, mallas_previa=None, al_fallar=None, al_rechazar=None):
        """FL-3b: hace `funcion` (Aceptar, editar, deshacer, rehacer) como `_intentar`. Si su cálculo va al proceso aparte,
        lo hace en otro hilo con una barra y Cancelar abajo (P-173: la cámara se mueve, el documento no se toca); Cancelar
        o Esc dejan el documento como estaba. Al terminar repite `funcion` (o llama a `al_terminar`), que adopta lo
        calculado. Devuelve None mientras el cálculo sigue.
        `mallas_previa` ({id de cuerpo: (v, n, seg)}): las de la previa de esta misma operación, ya hechas.
        `al_fallar`: se llama si el cálculo aparte se cancela o falla (el documento quedó como estaba).
        `al_rechazar`: ver `_intentar`."""
        doc = self.doc
        if doc.calculado_con:      # B-2470: se va a rehacer todo: la malla de una previa sobre lo viejo no vale
            mallas_previa = None
        # B-897: lo ya calculado aparte en esta acción; al repetir, el cambio siguiente también se difiere (dentro de una
        # transacción: `_solicitar_calculo`), con un tope por si lo calculado no coincide nunca
        previos, mallas_previas = list(doc._precalculo or ()), self._mallas_aparte or {}
        doc.diferir_calculo = len(previos) < 4
        # B-899: al repetir, la ventana se redibuja una vez al final, no con cada cambio ni al volver atrás si otro se difiere
        avisos, antes, pendiente, hecho = bool(previos) and not doc.diferir_avisos, doc.estado_final, None, None
        doc.diferir_avisos = doc.diferir_avisos or avisos
        try:
            hecho = self._intentar(funcion, al_rechazar)
        except CalculoDiferido as d:
            pendiente = d
        else:
            if hecho and mallas_previa and (final := doc.estado_final) is not None:
                # B-907: calculado en la ventana (mover, FL-5), el cuerpo de la previa tampoco se vuelve a mallar (B-337)
                final._mallas_hijo = {**mallas_previa, **vars(final).get("_mallas_hijo", {})}
            return hecho
        finally:
            doc.diferir_calculo = False
            if avisos:
                doc.diferir_avisos, avisar, doc._aviso_diferido = False, doc._aviso_diferido, False
                if avisar and (pendiente is None or doc.estado_final is not antes):    # volvió a la foto: ya está a la vista
                    self._intentar(doc._notificar)
        resultado = {}

        def cortar(_segundos=0):
            # B-836: lo marcó el filtro con Esc o el «Cancelar» de la barra; el hilo corta en vez de esperar a otro trabajador
            if self._espera.cancelado:
                raise aislado.Cancelado("lo cancelaste")

        def trabajo():
            try:
                calculo = doc.calcular_aparte(pendiente.tarea, pendiente.datos, cortar)
                # también en este hilo: reconocer los cuerpos que no cambiaron y mallar los demás (20 cubos: 140 ms)
                if not calculo["parcial"]:
                    Documento._conservar_formas(doc._estados, calculo["estados"], doc._huellas_formas)
                    calculo["conservadas"] = True
                marcador = calculo["receta"]["marcador"]
                final = calculo["estados"][marcador - 1] if marcador else None
                # mallar acá retiene el GIL: el filete de una M20 × 60 trababa la ventana 1,5 s; la previa ya trajo su malla
                # y el hijo, la de los cuerpos nuevos (B-337)
                hechas = {**vars(final).pop("_mallas_hijo", {}), **(mallas_previa or {})} if final else {}
                resultado["mallas"] = {id(c.forma): self.visor.datos_cuerpo(c.forma, hechas.get(c.id))
                                       for c in (final.cuerpos.values() if final else ()) if id(c.forma) not in self.visor._cache}
                resultado["calculo"] = calculo
            except Exception as e:  # noqa: BLE001 — se informa en el hilo de la ventana
                resultado["error"] = e

        barra, app = self.timeline.barra_espera, QApplication.instance()
        barra.setRange(0, 0)
        hilo, reloj, cancelada = basura.hilo(trabajo), QTimer(self, interval=20), []

        def mirar():
            if self._espera.cancelado and not cancelada:
                cancelada.append(True)
                cancelar()
            if hilo.is_alive():
                _mostrar_avance(barra)
                return
            reloj.stop()
            reloj.deleteLater()
            app.removeEventFilter(self._espera)
            self._espera.cancelado = False
            self.timeline.espera.hide()
            self._fin_calculo()                     # saca el «Calculando…» de abajo (no si dice «cancelado»)
            QTimer.singleShot(0, self._guardar_pendiente)      # después de adoptar lo calculado (P-259)
            if cancelada or doc is not self.doc or not self.isVisible():     # cerrar la ventana también descarta
                if self.panel is not None:      # como Esc en la espera (B-418c): el comando también se cierra
                    self.panel.cancelar()
                if al_fallar is not None:
                    al_fallar()
                return
            if "error" in resultado:
                def fallar():
                    raise resultado["error"]
                try:
                    self._intentar(fallar, al_rechazar)
                finally:
                    if al_fallar is not None:
                        al_fallar()
                return
            self._mallas_aparte = {**mallas_previas, **resultado["mallas"]}
            self.visor.precargar(self._mallas_aparte)
            doc._precalculo = previos + [(pendiente.tarea, pendiente.datos, resultado["calculo"])]
            try:
                (al_terminar or (lambda: self._cambio_aparte(funcion)))()
            finally:
                doc._precalculo = self._mallas_aparte = None

        def cancelar():
            aislado.cerrar_trabajador(repuesto=False)    # corta el cálculo aparte (REN-05: el repuesto queda); lo que traiga el hilo se descarta
            self.mensaje("Cálculo cancelado: el documento quedó como estaba.", 5000)

        reloj.timeout.connect(mirar)
        self._espera.cancelado = False      # antes de arrancar: el hilo (cortar) lo mira apenas nace
        hilo.start()
        app.installEventFilter(self._espera)
        self.mensaje("Calculando en un proceso aparte… (Esc cancela)", 30000)
        self.timeline.espera.show()
        reloj.start()
        return None

    def _guardar_pendiente(self):
        """P-259: el Guardar pedido mientras se calculaba aparte, cuando ya no queda otro cálculo en espera."""
        if self._guardar_al_terminar and not self.timeline.espera.isVisible():
            self._guardar_al_terminar = False
            self.guardar()

    def _salir_de_boceto(self):
        """Antes de otro comando: termina el boceto activo (como Fusion), cancela la elección de plano y
        el diálogo de comando abierto."""
        self._cancelar_eleccion()
        if self.panel is not None:
            self.panel.cancelar()
        return self.modo_boceto.terminar() if self.modo_boceto.activo else True

    # ------------------------------------------------------------ diálogos de comando (estilo Fusion)
    def ejecutar_comando(self, comando, op=None, valores=None):
        """Abre el diálogo del comando sobre el lienzo. Con `op` edita ese paso del timeline."""
        if getattr(comando, "BARRA", None) is not None:      # P-430: una barra de plugin no abre tarjeta
            return self._ver_barra(comando.CLAVE)
        self.menu_vista.salir()
        if not self.arrastre.decidir(comando if op is None else None):
            return None
        if op is None and self.modo_boceto.activo:
            if getattr(comando, "EN_BOCETO_ABIERTO", False):
                return self._comando_en_boceto(comando, valores)
            from .comandos.insertar_en_boceto import InsertarEnBoceto, admite
            if admite(comando):                # Insertar SVG / DXF / imagen: al boceto abierto, sin cambiar de plano
                return self._comando_en_boceto(InsertarEnBoceto(comando, self.modo_boceto.lienzo), valores)
        # Mover fácil: pedir otra herramienta no descarta lo movido (se acepta antes, como con Supr)
        antes_de_otra = getattr(self.panel.comando, "antes_de_cambiar", None) if self.panel is not None else None
        if antes_de_otra is not None and not antes_de_otra(self.panel, comando):
            if not self.timeline.espera.isHidden():     # se acepta con cálculo aparte: lo pedido abre al terminar
                self.panel.aceptado.connect(
                    lambda _: QTimer.singleShot(0, self, lambda: self.ejecutar_comando(comando, op, valores)))
            return None
        if op is not None:      # lo recién aceptado pudo reemplazar ese mismo paso: se edita el que quedó
            op = next((o for o in self.doc.operaciones if o.id == op.id), op)
        if not self._salir_de_boceto():
            return None
        ctx = ContextoComando(self.doc, self, op)
        motivo = comando.verificar(ctx)
        if motivo:
            QMessageBox.information(self, NOMBRE_APP, motivo)
            return None
        if op is None and valores is None and self.seleccion:
            from .comando import preseleccion
            valores = preseleccion(comando.campos(ctx), comando.adaptar_seleccion(ctx, self.seleccion)) or None
        if op is None and getattr(comando, "PERFIL_UNICO", False) and not (valores or {}).get("perfiles"):
            unico = self._perfil_unico()
            if unico:                              # B-471: Fusion toma solo el perfil cuando es el único a la vista
                valores = dict(valores or {}, perfiles=unico)
        self._seleccionar([])
        self.area.toast.hide()          # B-2594: el aviso de lo anterior parecería de esta operación
        self._ultimo_comando = type(comando) if op is None else self._ultimo_comando
        self.area.set_vistas_multiples(False)
        if op is not None:                     # al editar se ve el modelo como estaba antes de ese paso
            self._estado_previa = ctx.estado
            antes = dict(self.visor._cache)
            self._refrescar_visibilidad()
            self.visor.guardadas = {**antes, **self.visor._cache}   # VEL-22: cerrar y reabrir no vuelve a mallar
        panel = PanelComando(comando, ctx, self.visor, valores, self.area)
        panel.confirmar = lambda nueva: self._comando_aceptado(nueva, op is not None, panel._previa_aparte)
        panel.previa.connect(self._previa_comando)
        panel.aceptado.connect(self._comando_cerrado)
        panel.cancelado.connect(self._comando_cerrado)
        self.panel = panel
        self.visor.ventana_libre = False
        self.area.set_panel(panel)
        panel.show()
        self.area.reubicar()
        # B-581: el pie (Aceptar) queda donde abrió, sin esperar a asentarse: un aviso temprano ya no lo empuja (B-421)
        panel.pie_y, panel._tam_padre = panel.y() + panel.height(), self.area.size()
        self._actualizar_sugerencias()              # P-430: con la tarjeta abierta no hay barras de plugin
        self.visor.setFocus()
        return panel

    def _comando_en_boceto(self, comando, valores=None):
        """Panel de un comando que trabaja DENTRO del boceto abierto (Insertar SVG/DXF/imagen): el boceto sigue
        abierto, el panel queda arriba de su paleta y al aceptar el cambio entra en el boceto (no en el timeline)."""
        self._cancelar_eleccion()
        if self.panel is not None:
            self.panel.cancelar()
        self.modo_boceto.herramienta("seleccionar")     # una herramienta a medio usar no queda colgada debajo
        ctx = ContextoComando(self.doc, self, None)
        panel = PanelComando(comando, ctx, self.visor, valores, self.area)
        panel.aceptado.connect(lambda _op: self._comando_cerrado())
        panel.cancelado.connect(self._comando_cerrado)
        self.panel = panel
        self.visor.ventana_libre = False
        self.area.set_panel(panel)
        self.modo_boceto.lienzo.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.modo_boceto.suspender_objetos(True)
        panel.show()
        self.area.reubicar()
        self.visor.setFocus()
        return panel

    def _cerrar_viva(self):
        """P-603: al cambiar de documento o de espacio de trabajo, una tarjeta viva se cierra como con «Cerrar»."""
        if self.panel is not None and self.panel.comando.VIVA:
            self.panel.aceptar()

    def _cerrar_panel_de_boceto(self):
        """Si el panel abierto trabaja dentro del boceto (Insertar SVG…), se cancela: el boceto se cierra."""
        if self.panel is not None and getattr(self.panel.comando, "EN_BOCETO_ABIERTO", False):
            self.panel.cancelar()

    def _previa_comando(self, estado):
        if self.panel is None or (estado is None and getattr(self.panel, "cerrando", False)):
            return          # P-122: el panel se cierra y `_comando_cerrado` redibuja una sola vez, con el estado nuevo
        self._estado_previa = estado if estado is not None else self.panel.ctx.estado
        self._refrescar_visibilidad()

    def _comando_cerrado(self, aceptada=None):
        panel, self.panel = self.panel, None
        if (panel is not None and getattr(panel.comando, "EN_BOCETO_ABIERTO", False)
                and self.modo_boceto.activo):
            self.modo_boceto.lienzo.setAttribute(Qt.WA_TransparentForMouseEvents, False)
            self.modo_boceto.suspender_objetos(False)
        self.visor.ventana_libre, self.visor.ventana_en_comando = True, False
        self.visor.set_filtro(self.filtro_actual())
        self._estado_previa = None
        self.area.set_panel(None)
        if panel is not None:
            panel.deleteLater()
        self._refrescar_visibilidad()
        self._actualizar_sugerencias()
        if isinstance(aceptada, OpBoceto) and aceptada.boceto.objetos and not self.modo_boceto.activo:
            from ..restricciones import objetos
            self.vectores.seleccionar(aceptada.id, objetos.raices(aceptada.boceto))

    def _comando_aceptado(self, op, edicion, aparte=False):
        """Aplica el cambio; el panel se cierra solo cuando devuelve True. `aparte`: su previa fue a un proceso aparte por
        pesada; el paso también se calcula allá, con la ventana viva (B-306)."""
        if op is None:
            return True
        panel, previa, mallas = self.panel, self._estado_previa, None
        # solo un paso nuevo al final: al editar o con el marcador atrás, la previa no es el estado final (pasos posteriores)
        # una previa aproximada tampoco sirve: su malla no es la de la forma final
        if (not edicion and not op.PREVIA_APROXIMADA and self.doc.marcador == len(self.doc.operaciones)
                and panel is not None and previa is not None and panel._previa_ok and not getattr(panel, "_previa_rapida", False)
                and panel.ultima_op is not None and panel.ultima_op.a_dict() == op.a_dict()):
            # la previa al día de esta operación ya está mallada (en la ventana o aparte); no la gruesa ni la de prismas
            cache, gruesas = self.visor._cache, self.visor._previa_gruesa
            del_hijo = getattr(previa, "_mallas_gruesas", ())        # REN-13: la gruesa del proceso aparte
            mallas = {cid: datos[1:4] for cid, c in previa.cuerpos.items()
                      if not es_malla(c.forma) and id(c.forma) not in gruesas and cid not in del_hijo
                      and (datos := cache.get(id(c.forma)))}
        def ver(visible):
            # P-259: mientras se calcula aparte la tarjeta y sus asas se van; vuelven si falla, con su renglón de error
            if panel is not None and not panel.cerrando:
                panel.setVisible(visible)
                if panel.manipuladores is not None:
                    panel.manipuladores.ocultar(not visible)
        def aplicar():
            from .. import api

            sesion = api.Sesion(self.doc)
            with sesion.transaccion():
                sesion.tolerar_errores = True   # solo se rechaza el paso que se está aceptando, no los posteriores
                res = (self.doc.reemplazar(op.id, op, aparte=aparte, confirmar=True) if edicion
                       else self.doc.agregar(op, aparte=aparte))
                if res.estado == "error":    # B-503/B-1061: no confirmar ni perder el historial de Rehacer
                    raise ErrorDocumento(res.mensaje)
            self._informar(op, res)

        hecho = self._cambio_aparte(aplicar,
                                    None if panel is None else panel.aceptar, mallas, lambda: ver(True))
        if not hecho:
            ver(hecho is not None)
        if not hecho:
            return hecho                # None: se calcula aparte y el panel vuelve a Aceptar al terminar (FL-3b)
        if not edicion and op.TIPO == "extrusion":      # B-755: como Fusion, el boceto que la extrusión consumió se oculta
            usados = {r["boceto"] for r in op.p.get("perfiles") or [] if r.get("boceto")} | {op.p.get("boceto")}
            usados &= set(self.doc.estado_final.bocetos)
            if usados:
                self.ocultos |= usados
                self._consumidos[op.id] = usados
                self._refrescar_visibilidad()
        return True

    # ------------------------------------------------------------ vistas guardadas
    def _vista_nueva(self):
        nombre, ok = QInputDialog.getText(self, "Nueva vista con nombre", "Nombre:",
                                          text=f"Vista {len(self.doc.vistas) + 1}")
        if ok and nombre.strip():
            v = self.visor
            self.doc.vistas[nombre.strip()] = {"objetivo": [float(x) for x in v.objetivo], "distancia": v.distancia,
                                               "R": v.R.tolist(), "camara": v.config.camara}
            self.doc.modificado = True
            self._actualizar()

    def _vista_ir(self, nombre):
        d = self.doc.vistas.get(nombre)
        if d:
            v = self.visor
            v.objetivo, v.distancia, v.R = np.array(d["objetivo"], float), float(d["distancia"]), np.array(d["R"], float)
            v.config.camara = d.get("camara", v.config.camara)
            v.update()

    def _vista_renombrar(self, nombre):
        nuevo, ok = QInputDialog.getText(self, "Renombrar vista", "Nombre:", text=nombre)
        if ok and nuevo.strip() and nuevo.strip() not in self.doc.vistas:
            self.doc.vistas[nuevo.strip()] = self.doc.vistas.pop(nombre)
            self.doc.modificado = True
            self._actualizar()

    def _vista_borrar(self, nombre):
        self.doc.vistas.pop(nombre, None)
        self.doc.modificado = True
        self._actualizar()

    def calcular_todo(self):
        inicio = time.perf_counter()

        def calcular():
            self.doc.olvidar_memoria()            # «Calcular todo» ejecuta de verdad cada paso
            self.doc.recalcular(0)
            self.mensaje(f"Calculado todo: {len(self.doc.operaciones)} paso(s) en {time.perf_counter() - inicio:.2f} s")
            return True

        self._cambio_aparte(calcular)      # B-2470: uno grande, en otro hilo, con barra y Esc

    # ------------------------------------------------------------ crear / editar operaciones
    def _elegir_plano(self, proposito, aviso):
        if not self.arrastre.decidir():
            return
        if not self._salir_de_boceto():
            return
        self._eleccion = proposito
        self.area.set_vistas_multiples(False)
        self._camara_previa = None
        if self.visor._caja_escena() is None:            # P-468: sin nada que mirar, la cámara vuelve al origen (Esc la devuelve)
            self._camara_previa = self.visor._camara()
            self.visor.encuadrar()
        self.visor.set_modo("elegir_plano")
        self.visor.setFocus()
        self.area.mostrar_aviso(aviso)
        self.area.mostrar_selector_plano(True)

    def _plano_por_nombre(self, ref):
        """P-468: Superior / Frontal / Lateral elegido con su botón: igual que un clic sobre ese plano."""
        if self._eleccion is None and self.panel is not None:        # B-2378: lo pide la tarjeta abierta
            self.panel.elegir_plano_origen(ref)
            return
        self._plano_elegido({"ref": ref, "plano": geo.Plano(ref), "marco": None, "tris": None})

    def _esc_eleccion(self):
        """Esc al elegir un plano: vuelve la cámara que había antes de la elección (P-468)."""
        previa, self._camara_previa = getattr(self, "_camara_previa", None), None
        if previa is not None:
            self.visor._poner_camara(previa)
        self._cancelar_eleccion()

    def _cancelar_eleccion(self):
        self.area.mostrar_selector_plano(False)
        if self._eleccion is not None:
            self._eleccion = None
            self.area.mostrar_aviso("")
            if self.visor.modo == "elegir_plano":
                self.visor.set_modo(None)

    def crear_boceto(self):
        self._elegir_plano("boceto", "Elegí un plano o una cara   (Esc: cancelar)")

    def _boceto_nuevo(self, plano, cara, ancla=None):
        """Boceto vacío. Sobre una cara arranca con sus aristas proyectadas y asociadas a ella (Fusion: Auto Project
        Edges): si la cara cambia, esas aristas la siguen. Sobre una cara curva (`ancla`) arranca vacío: el plano es su hoja."""
        b = Boceto()
        if cara is not None and ancla is None:
            try:
                prims, puntos = ent.proyectar_entidad(ent.resolver(cara, self.doc.estado_final), plano)
            except ent.ErrorReferencia:
                return b
            # "auto": Fusion no dibuja el contorno de la cara (solo el celeste del perfil); sigue siendo geometría real
            b.agregar_proyeccion(prims, puntos, origen={"modo": "project", "refs": [cara], "auto": True})
        return b

    def boceto_sobre_cara_elegida(self):
        """Espacio (PL3, Plasticity: plano de trabajo con una tecla): con una cara plana ya
        elegida, arranca el boceto sobre ella sin pasar por la elección del plano."""
        for h in self.seleccion:
            if h.get("tipo") == "cara" and h.get("plano") is not None:
                self._iniciar_boceto(self._boceto_nuevo(h["plano"], h.get("cara_ref")), h["plano"],
                                     {"op": None, "plano": h["ref"], "marco": h["marco"],
                                      "cara": h.get("cara_ref")})
                return
        self.mensaje("Elegí primero una cara plana: Espacio arranca el boceto sobre ella.")

    def _plano_elegido(self, hit):
        proposito = self._eleccion
        self._cancelar_eleccion()
        if proposito == "boceto":
            self._iniciar_boceto(self._boceto_nuevo(hit["plano"], hit.get("cara_ref"), hit.get("ancla")), hit["plano"],
                                 {"op": None, "plano": hit["ref"], "marco": hit["marco"], "cara": hit.get("cara_ref"),
                                  "ancla": hit.get("ancla")})
        elif proposito and proposito.startswith("redefinir:"):
            from .acciones_navegador import llamar
            params = {"plano": hit["ref"], "marco": hit.get("marco"), "cara": hit.get("cara_ref"), "ancla": hit.get("ancla")}
            llamar(self, "edit_feature", feature=proposito.split(":", 1)[1], params=params)

    def _nombre_nuevo(self, clase, base):
        """Nombres como los de Fusion: Boceto1, Boceto2…, Plano1…"""
        usados = {o.nombre for o in self.doc.operaciones}
        n = sum(1 for o in self.doc.operaciones if isinstance(o, clase)) + 1
        while f"{base}{n}" in usados:
            n += 1
        return f"{base}{n}"

    def _iniciar_boceto(self, boceto, plano, datos, indice=None, mirar=None):
        self._indice_boceto = indice
        self.modo_boceto.iniciar(boceto, plano, datos,
                                 mirar=self.prefs["general/auto_mirar_boceto"] if mirar is None else mirar)
        self.modo_boceto.set_forzar(self.prefs["vista/forzar_rejilla"])
        self._refrescar_visibilidad()
        self._actualizar_deshacer()
        self._actualizar_sugerencias()              # dentro del boceto no hay tira de sugerencias
        pendiente, self._herramienta_pendiente = self._herramienta_pendiente, None
        if pendiente in self.modo_boceto.acciones:
            self.modo_boceto.acciones[pendiente].trigger()

    def _boceto_terminado(self, boceto, datos):
        """H1: si el boceto no llega al documento (rechazo o falla), se vuelve al editor con todo como estaba."""
        reabrir, self.modo_boceto.reabrir = self.modo_boceto.reabrir, None
        motivo = []
        volver = functools.partial(self._volver_al_boceto, reabrir, motivo)
        pasos, completo = len(self.doc.operaciones), False
        try:
            self._guardar_boceto(boceto, datos, volver, motivo)
            completo = True
        finally:        # falla inesperada (la informa Qt); si un paso nuevo ya entró, reabrir lo duplicaría
            if not completo and len(self.doc.operaciones) == pasos:
                motivo.append("No se guardó el boceto: falla inesperada.")
                volver()

    def _guardar_boceto(self, boceto, datos, volver, motivo):
        self._cerrar_panel_de_boceto()
        self._indice_boceto = None
        self._actualizar_deshacer()
        self._actualizar_sugerencias()
        op = datos.get("op")
        pasos = datos.get("pasos_texto", [])   # B-1664: lo que cambiar el contenido de un texto ya dejó en Deshacer
        if op is None and not boceto.puntos and not any(boceto.geo3d.values()):
            self.mensaje("El boceto quedó vacío: no se agregó al timeline.")
            self._refrescar_visibilidad()
            return
        if (op is not None
                and _casi_igual(OpBoceto(op.id, op.nombre, op.suprimida, boceto=boceto, **op.p).a_dict(), op.a_dict())
                # Terminar un boceto que avisaba confirma la cara que muestra: se reemplaza igual (REF-4)
                and "puede haber tomado" not in (self.doc.resultados[self.doc.indice(op.id)].mensaje or "")):
            self.doc.agrupar_deshacer(0, pasos)
            self._refrescar_visibilidad()   # REN-10: sin cambios no se recalcula el timeline (GRANDE: 1256 ms en frío)
            return
        textos = [c for c in boceto.curvas.values() if c.tipo == "texto" and c.parametro_texto is None
                  and (op is None or c.id not in op.boceto.curvas)]
        from .. import api
        from ..api.herramientas_boceto import (alturas_sueltas, ligar_parametro_texto, nombres_de_cotas_cambiados,
                                               parametros_de_textos, renombrar_cotas, soltar_parametros_texto,
                                               sincronizar_alturas_texto)
        sesion = api.Sesion(self.doc)
        antes = {} if op is None else parametros_de_textos(op.boceto)
        sueltos = [t for t in antes if t not in boceto.curvas] or alturas_sueltas(boceto)
        renombra = op is not None and nombres_de_cotas_cambiados(op.boceto, boceto)     # H14
        nueva = (OpBoceto(datos.get("id") or self.doc.nuevo_id(), self._nombre_nuevo(OpBoceto, "Boceto"), plano=datos["plano"],
                          marco=datos.get("marco"), cara=datos.get("cara"), ancla=datos.get("ancla"), boceto=boceto) if op is None
                 else OpBoceto(op.id, op.nombre, op.suprimida, boceto=boceto, **op.p))
        cambiar = (lambda: self._agregar(nueva)) if op is None else (lambda: self._reemplazar(nueva))
        como_estaban = [(t, t.texto, t.parametro_texto, t.parametro_altura, t.altura_expr)
                        for t in boceto.curvas.values() if t.tipo == "texto"]
        def en_un_paso():
            for t, *antes_del_intento in como_estaban:    # B-1745: el cálculo aparte la repite; ligar los cambia
                t.texto, t.parametro_texto, t.parametro_altura, t.altura_expr = antes_del_intento
            with sesion.transaccion():    # los parámetros y el boceto: un solo deshacer
                sesion.tolerar_errores = True
                for t in textos:
                    ligar_parametro_texto(self.doc, t, t.texto)
                sincronizar_alturas_texto(self.doc, boceto)
                if renombra:
                    renombrar_cotas(self.doc, op.boceto, boceto)
                cambiar()
                if op is not None:
                    soltar_parametros_texto(self.doc, antes, boceto)

        con_parametros = bool(textos or sueltos or renombra)

        def guardar(hacer=en_un_paso if con_parametros else cambiar):
            hacer()
            self.doc.agrupar_deshacer(0, [*pasos, *self.doc._deshacer[-1:]])   # B-1664: texto y boceto, un solo paso

        cambio = []
        self.doc.suscribir(oyente := lambda: cambio.append(True))
        try:
            self._guardar_o_volver(guardar, volver, motivo, reintentar=con_parametros)
        finally:
            self.doc.desuscribir(oyente)
        if not cambio:          # P-124: si el documento avisó, `_actualizar` ya redibujó con el estado nuevo
            self._refrescar_visibilidad()


    def _guardar_o_volver(self, cambiar, volver, motivo, reintentar=False):
        """El boceto entra al documento (B-880: cálculo y rearmado aparte, como Aceptar de un comando; trababa la ventana
        2,35 s) o se vuelve al editor. Es un método y no una función local que se llame a sí misma: eso deja un ciclo que
        retiene la ventana, y si lo suelta el recolector en otro hilo la app se cae (B-1057)."""
        otra_vez = functools.partial(self._guardar_o_volver, cambiar, volver, motivo, reintentar)
        def al_fallar():
            if reintentar and motivo:    # B-1745: falló el cálculo aparte (Cancelar no deja motivo): como antes, en la ventana
                motivo.clear()
                if self._intentar(cambiar, al_rechazar=motivo.append):
                    return
            volver()
        if self._cambio_aparte(cambiar, al_terminar=otra_vez, al_fallar=al_fallar, al_rechazar=motivo.append) is False:
            volver()

    def _volver_al_boceto(self, reabrir, motivo):
        """H1: el documento no tomó el boceto: se vuelve al editor con todo como estaba."""
        if reabrir():
            self._avisar_rechazo(motivo[0] if motivo else "Cálculo cancelado: no se guardó el boceto.")

    def _avisar_rechazo(self, motivo):
        """H1: por qué no se guardó el boceto, en un renglón; entero en «Más información»."""
        self.modo_boceto.rechazo = motivo
        self.modo_boceto.lienzo.marcar_rechazadas(motivo)      # B-1663: en rojo la cota que cita
        corto = motivo if len(motivo) <= 60 else motivo[:59].rstrip() + "…"
        self.aviso_flotante(corto, "error", f"{motivo}\n\nEl boceto sigue abierto, con todo como estaba.")

    def crear_primitiva(self, forma):
        """Prisma rectangular, cilindro, esfera o toroide: abre su comando con panel (`comandos/primitivas.py`)."""
        return self.ejecutar_comando(CATALOGO[forma]())

    def editar_operacion(self, op_id):
        if not self._salir_de_boceto():
            return
        op = self.doc.operacion(op_id)
        if isinstance(op, OpCongelada):          # P-404
            QMessageBox.information(self, NOMBRE_APP, f"No se edita: falta el plugin «{op.plugin}» (Archivo › Administrar plugins…).")
            return
        if isinstance(op, OpQuitada):            # B-1740
            QMessageBox.information(self, NOMBRE_APP, f"No se edita: {op.motivo} ya no está en OmniCAD.")
            return
        if self.doc.indice(op_id) >= self.doc.marcador:
            # Lo que está después del marcador no se calculó: los cuerpos y bocetos que usa no existen
            # todavía y el diálogo mostraría opciones equivocadas (Fusion también avanza el marcador).
            QMessageBox.information(self, NOMBRE_APP, f"«{op.nombre}» está después del marcador del timeline. "
                                    "Mové el marcador a la derecha de este paso para editarlo.")
            return
        clase = None if isinstance(op, OpBoceto) else comando_para(op)
        if clase is not None:
            self.ejecutar_comando(clase(), op=op)
            return
        if isinstance(op, OpBoceto):
            br = self.doc.estado_final.bocetos.get(op.id)
            if br is None:
                QMessageBox.information(self, NOMBRE_APP, f"«{op.nombre}» está suprimido o tiene un error de plano: "
                                        "activalo o corregí su plano de referencia para editarlo.")
                return
            from ..api.herramientas_boceto import actualizar_alturas_texto, adoptar_resuelto
            from ..restricciones.boceto import ACOMODO
            boceto = op.rehacer_en(op.boceto.copia())     # con las siluetas rehechas (H-77)
            if boceto.acomodo < ACOMODO:    # guardado sin los acomodos nuevos: arranca de lo que se ve, así no se mueve
                adoptar_resuelto(boceto, br, self)
            actualizar_alturas_texto(boceto, br)
            # La receta guarda fórmulas; el editor arranca en las matrices ya evaluadas que muestra el visor.
            for oid, objeto in boceto.objetos.items():
                if oid in br.boceto.objetos:
                    objeto["matriz"] = [list(fila) for fila in br.boceto.objetos[oid]["matriz"]]
            self._iniciar_boceto(boceto, br.plano, {"op": op}, self.doc.indice(op.id))
        elif isinstance(op, OpImportarSTEP):
            QMessageBox.information(self, NOMBRE_APP, f"Importación de «{op.p['archivo']}»: no tiene parámetros editables.")

    def parametros(self):
        """No modal: el modelo se ve detrás y se actualiza con cada cambio (PAR-7)."""
        if self.dlg_parametros is None:
            self.dlg_parametros = DialogoParametros(self.doc, self)
            self.dlg_parametros.aplicado.connect(self._parametros_aplicados)
            self.dlg_parametros.finished.connect(self._parametros_cerrados)
        self.dlg_parametros.show()
        self.dlg_parametros.raise_()

    def _parametros_aplicados(self):
        if self.modo_boceto.activo:              # las cotas del boceto activo usan los parámetros nuevos
            self.modo_boceto.lienzo.resolver()

    def _parametros_cerrados(self):
        self.dlg_parametros = None
        self._actualizar_deshacer()

    # ------------------------------------------------------------ archivos
    def _preguntar(self, texto, botones, detalle="", titulo=NOMBRE_APP):
        """Pregunta con botones en español, en el orden dado. Devuelve el índice del botón elegido; Esc o cerrar
        la ventana eligen el ÚLTIMO (la salida segura: Cancelar) y el primero es el que responde a Enter."""
        caja = QMessageBox(QMessageBox.Icon.Question, titulo, texto, QMessageBox.StandardButton.NoButton, self)
        if detalle:
            caja.setInformativeText(detalle)
        roles = [QMessageBox.ButtonRole.AcceptRole] + [QMessageBox.ButtonRole.ActionRole] * (len(botones) - 2) \
            + [QMessageBox.ButtonRole.RejectRole]
        puestos = [caja.addButton(t, r) for t, r in zip(botones, roles, strict=True)]
        caja.setDefaultButton(puestos[0])
        caja.setEscapeButton(puestos[-1])
        caja.exec()
        elegido = caja.clickedButton()
        return puestos.index(elegido) if elegido in puestos else len(puestos) - 1

    def _confirmar_descartar(self):
        """«¿Guardar los cambios?» (Guardar / No guardar / Cancelar, como Fusion). True si se puede seguir con
        el documento actual descartado o guardado; «No guardar» borra también su copia de autoguardado."""
        if not self.doc.modificado:
            return True
        r = self._preguntar(f"¿Guardar los cambios de «{self.doc.nombre}»?", ("Guardar", "No guardar", "Cancelar"),
                            "Si no los guardás, se pierden.")
        if r == 0:
            return self.guardar()
        if r == 1:
            proyecto.borrar_autoguardado(self.doc)
            return True
        return False

    def nuevo(self):
        self._cerrar_viva()
        if self._salir_de_boceto():
            self.abrir_en_pestana(Documento(), reemplazar_vacio=False)

    def abrir(self):
        self._cerrar_viva()
        if not self._salir_de_boceto():
            return
        ruta, _ = QFileDialog.getOpenFileName(self, "Abrir", "", filtro_abrir())
        if ruta:
            self.abrir_ruta(ruta, aparte=True)

    def _abrir_reciente(self, ruta):
        if self._salir_de_boceto():
            self.abrir_ruta(ruta, aparte=True)

    def abrir_ruta(self, ruta, preguntar=True, aparte=False):
        """Abre un proyecto o un archivo de otro programa. Con un autoguardado más nuevo pregunta cuál abrir; con
        `preguntar=False` (la app arrancó con el puente para agentes: un diálogo modal lo dejaría en APP_BUSY) abre
        el guardado, deja la copia donde está y avisa en la barra. `aparte` (lo que abre la persona): un proyecto se arma
        en otro hilo, con su recálculo en el proceso aparte; la ventana sigue viva con una barra y Cancelar y el documento
        llega después (FL-3). Sin `aparte` (pruebas, guiones), vuelve con el documento ya abierto.
        Cada archivo va en su pestaña; si ya está abierto, solo se pasa a la suya (P-255)."""
        abierta = next((i for i, p in enumerate(self._pestanas) if misma_ruta(p.doc.ruta, ruta)), None)
        if abierta is not None:
            self.cambiar_pestana(abierta)
            return
        if abrir_externo.es_externo(ruta):
            self._abrir_externo(ruta, aparte)
            return
        try:
            pendiente = proyecto.autoguardado_pendiente(ruta)
            origen, descartar = ruta, False
            if pendiente and not preguntar:
                self.mensaje(f"«{Path(ruta).stem}» tiene un autoguardado más nuevo: Archivo › Recuperar documentos… "
                             "(o recover_document).", 15000)
            elif pendiente:
                # Esc o cerrar = Cancelar: descartar la copia pide un botón con ese nombre, nunca un «No» suelto.
                r = self._preguntar(f"«{Path(ruta).stem}» tiene un autoguardado más nuevo, con cambios que no se "
                                    "llegaron a guardar.", ("Abrir el autoguardado", "Abrir el guardado y descartar "
                                                            "la copia", "Cancelar"), titulo="Recuperar")
                if r == 2:
                    return
                origen, descartar = (pendiente, False) if r == 0 else (ruta, True)
            copia = pendiente if descartar else None
            if aparte:
                self._abrir_en_hilo(origen, ruta, copia)
                return
            self._abierto(proyecto.abrir(origen, self._esperando_calculo, trabajador=_previa_aparte()), origen, ruta, copia)
        except (proyecto.ErrorProyecto, OSError, ValueError, KeyError) as e:
            QMessageBox.critical(self, "No se pudo abrir", str(e))

    def _abierto(self, doc, origen, ruta, copia):
        if copia:                                  # eligió el guardado: recién ahora, con el guardado ya abierto,
            proyecto.suprimir_copia(copia)         # se descarta la copia (si no abría, la copia era lo único que quedaba)
        doc.ruta, doc.nombre = str(ruta), Path(ruta).stem
        doc.modificado = origen != ruta or bool(getattr(doc, "avisos_apertura", None))
        self.abrir_en_pestana(doc)
        self._recordar(ruta)
        # B-643 (paso repetido quitado), P-424 (archivo sin leer) o P-404 (pasos congelados); los dos últimos no marcan
        # el documento como cambiado
        sin_leer = next((x.mensaje for x in doc.resultados if (x.mensaje or "").startswith("No se leyó «")), None)
        avisos = [*(getattr(doc, "avisos_apertura", None) or []), *(getattr(doc, "avisos_plugins", None) or [])]
        if aviso := (avisos or [sin_leer or doc.aviso_congelados() or doc.aviso_quitados()])[0]:
            self.mensaje(aviso, 15000)
        if aviso := doc.aviso_otra_version():      # B-2470: queda hasta cerrarlo o calcular
            doc._aviso_version = True
            self.area.toast.mostrar(aviso, "advertencia" if doc.piezas_distintas else "info", fijo=True,
                                    accion=("Calcular todo (Ctrl+B)", self.calcular_todo))
        if doc.plugins_faltantes():
            QTimer.singleShot(0, lambda: self.ofrecer_plugins(doc))      # P-450: con la pestaña ya a la vista
        ruta_mallas = vars(doc).pop("_mallas_por_guardar", None)
        if ruta_mallas is not None:                    # B-914e: las que se ven, para que la próxima apertura no malle
            cuerpos = {cid: c for cid, c in doc.estado_final.cuerpos.items() if not es_malla(c.forma)}
            mallas = {cid: datos[1:4] for cid, c in cuerpos.items()
                      if (datos := self.visor._cache.get(id(c.forma))) is not None}
            threading.Thread(target=proyecto.guardar_mallas_local, args=(ruta_mallas, mallas, cuerpos),
                             daemon=True).start()

    def _abrir_en_hilo(self, origen, ruta, copia):
        """FL-3: arma el proyecto en otro hilo (el recálculo va al proceso aparte, que no toma el GIL) mientras la ventana
        repinta; la barra es modal (sin tocar el documento a medio abrir) y Cancelar o Esc dejan el documento de antes."""
        vista = []

        def fabricar(cortar):
            # REN-16: guardado con otra versión: se ve enseguida tal como se guardó, sin tocarlo, mientras se verifica.
            # FL-25: las dos cosas a la vez (la previa en su propio proceso): en fila, la verificación esperaba a la previa
            terminada = threading.Event()

            def esperar_previa(segundos):
                cortar(segundos)
                if terminada.is_set():
                    raise aislado.Cancelado("ya está verificado")

            def armar_previa():
                try:
                    previa = proyecto.abrir_sin_verificar(origen, esperar_previa)
                    if previa is not None and not terminada.is_set():
                        vista.append((previa, self._mallas_de(previa)))
                except aislado.Cancelado:
                    pass

            hilo_previa = basura.hilo(armar_previa)
            hilo_previa.start()
            try:
                doc = proyecto.abrir(origen, aparte=True, trabajador=_previa_aparte())
            finally:
                terminada.set()
                hilo_previa.join()
            caras.update(_mallas_caras_pintadas(doc, doc.estado_final))
            return doc, doc.estado_final

        caras = {}

        def llegar(doc):
            self._malla_caras.update(caras)      # FL-3e: armadas en el hilo; `_caras_pintadas` saca las que no use
            self._abierto(doc, origen, ruta, copia)

        self._trabajar_aparte(f"Abriendo «{Path(ruta).stem}»…", f"Apertura de «{Path(ruta).stem}»", fabricar, llegar,
                              (proyecto.ErrorProyecto, OSError, ValueError, KeyError), vista=vista)

    def _mallas_de(self, estado):
        """Las mallas de los cuerpos de `estado` para el visor, con las que hizo el hijo (una vez: no pisan otro detalle).
        Se arman fuera del hilo de la ventana: mallar acá retiene el GIL (un cuerpo de un STEP: 28 s, B-337)."""
        hechas = vars(estado).pop("_mallas_hijo", {}) if estado else {}
        return {id(c.forma): self.visor.datos_cuerpo(c.forma, hechas.get(c.id))
                for c in (estado.cuerpos.values() if estado else ())}

    def _trabajar_aparte(self, texto, nombre, fabricar, llegar, errores, titulo_error="No se pudo abrir", vista=None, aviso=False):
        """FL-3 / B-337: `fabricar(cortar)` corre en otro hilo y devuelve (resultado, estado a mallar); sus mallas se hacen
        allí también y entran a la caché del visor antes de `llegar(resultado)`, que corre en el hilo de la ventana. La barra
        es modal; Cancelar o Esc cortan el proceso aparte (`cortar()` levanta `Cancelado` en el hilo: lo usa de `esperar`)
        y no se llama a `llegar`. Errores de `errores` salen en un cuadro; la ventana nunca se queda sin atender.
        `vista` (REN-16): lista donde `fabricar` deja (estado, mallas) para mostrar mientras sigue; la barra modal impide
        tocarlo, y si no llega el resultado el visor vuelve al documento de antes. `aviso` (P-410): el error sale en 1
        renglón como aviso en la vista (con «Más información») en vez de un cuadro."""
        from PySide6.QtWidgets import QProgressDialog
        resultado, cancelado, mostrada = {}, threading.Event(), []

        def fallo(e):
            if aviso:
                self.aviso_flotante(un_renglon(f"{titulo_error}: {e}"), "error", f"{titulo_error}: {e}")
            else:
                QMessageBox.critical(self, titulo_error, str(e))

        def cortar(_segundos=0):
            if cancelado.is_set():
                raise aislado.Cancelado("lo cancelaste")

        def trabajo():
            try:
                valor, estado = fabricar(cortar)
                # mallar en el hilo de la ventana tardaba más de 1 s con el sustituto de motor_impreso (B-337)
                resultado["mallas"] = self._mallas_de(estado)
                resultado["valor"] = valor
            except Exception as e:  # noqa: BLE001 — se informa en el hilo de la ventana
                resultado["error"] = e

        espera = QProgressDialog(texto, "Cancelar", 0, 0, self)
        espera.setWindowTitle(NOMBRE_APP)
        espera.setWindowModality(Qt.WindowModal)
        espera.setMinimumDuration(0)
        hilo, reloj = basura.hilo(trabajo), QTimer(espera, interval=50)

        def mirar():
            if vista:
                estado, mallas = vista.pop()
                mostrada.append(estado)
                self.visor.precargar(mallas)
                self.visor.set_modelo(estado)
                self.visor.encuadrar()
                espera.setLabelText("Se ve como se guardó; verificando…")
            if hilo.is_alive():
                _mostrar_avance(espera)
                return
            reloj.stop()
            cancelada = espera.wasCanceled()
            espera.canceled.disconnect(cancelar)     # close() también emite canceled: cerraba el trabajador vivo
            espera.close()
            espera.deleteLater()
            if mostrada and (cancelada or "error" in resultado):
                self._refrescar_visibilidad()       # REN-16: mostró el modelo sin verificar: vuelve el de antes
            if cancelada:
                return
            if "error" in resultado:
                fallo(resultado["error"])
                return
            try:
                self.visor.precargar(resultado["mallas"])
                llegar(resultado["valor"])
            except errores as e:
                fallo(e)

        def cancelar():
            cancelado.set()
            aislado.cerrar_trabajador(repuesto=False)    # corta el recálculo aparte (REN-05: el repuesto queda); lo que traiga el hilo se descarta
            self.mensaje(f"{nombre} cancelada: sigue el documento de antes.", 5000)

        espera.canceled.connect(cancelar)
        reloj.timeout.connect(mirar)
        hilo.start()
        reloj.start()
        espera.show()

    def _abrir_externo(self, ruta, aparte=False):
        """STEP, IGES, mallas, DXF o .f3d/.f3z como documento nuevo (sin ruta: Guardar pide dónde). `aparte` (lo que abre la
        persona): lo que no es de Fusion se lee y se malla en otro hilo con barra y Cancelar (B-337)."""
        unidades = "mm"
        if abrir_externo.pide_unidades(ruta):
            unidades, ok = QInputDialog.getItem(self, "Abrir malla", "Unidades del archivo:",
                                                list(abrir_externo.UNIDADES_MALLA), 0, False)
            if not ok:
                return
        es_fusion = Path(ruta).suffix.lower() in puente_fusion.EXTENSIONES
        try:
            if es_fusion:
                doc, avisos = self._esperando(
                    "Leyendo el archivo de Fusion…",
                    lambda avance: abrir_externo.documento_desde_archivo(ruta, unidades, avance), con_avance=True)
            elif aparte:
                self._abrir_externo_en_hilo(ruta, unidades)
                return
            else:
                QApplication.setOverrideCursor(Qt.WaitCursor)
                try:
                    doc, avisos = abrir_externo.documento_desde_archivo(ruta, unidades, esperar=self._esperando_calculo)
                finally:
                    QApplication.restoreOverrideCursor()
        except puente_fusion.ErrorPuenteFusion as e:
            QMessageBox.warning(self, "No se pudo abrir el archivo de Fusion", str(e))
            return
        except (abrir_externo.ErrorAbrir, OSError, ValueError) as e:
            QMessageBox.critical(self, "No se pudo abrir", str(e))
            return
        self._externo_abierto(ruta, doc, avisos)

    def _externo_abierto(self, ruta, doc, avisos):
        self.abrir_en_pestana(doc)
        self._recordar(ruta)
        if dialogos_formato.hay_para_mostrar(getattr(doc.operaciones[0], "p", {}).get("informe")):
            avisos = [a for a in avisos if a != doc.resultados[0].mensaje]   # ese aviso ya lo cuenta el informe de abajo
        if avisos:
            QMessageBox.information(self, f"Abierto: {Path(ruta).name}", "\n\n".join(avisos))
        self._informe_de_importacion(doc.operaciones[:1], Path(ruta).name)

    def _abrir_externo_en_hilo(self, ruta, unidades):
        """B-337: un STEP, IGES, malla, DXF o .brep grande se lee en el proceso aparte, se recibe y se malla en otro hilo y la
        ventana sigue viva con la barra (Cancelar o Esc dejan el documento de antes)."""
        def fabricar(cortar):
            doc, avisos = abrir_externo.documento_desde_archivo(ruta, unidades, esperar=cortar)
            return (doc, avisos), doc.estado_final

        self._trabajar_aparte(f"Abriendo «{Path(ruta).name}»…", f"Apertura de «{Path(ruta).name}»", fabricar,
                              lambda r: self._externo_abierto(ruta, *r), (OSError, ValueError))

    def _esperando(self, texto, funcion, con_avance=False):
        """Corre `funcion` en otro hilo mostrando un aviso de espera (la ventana no se congela). Devuelve su
        resultado o relanza su excepción. Con `con_avance`, `funcion(avance)` recibe una función de un texto que
        cambia el aviso mientras corre (la etapa en que va)."""

        from PySide6.QtCore import QEventLoop
        from PySide6.QtWidgets import QProgressDialog
        resultado = {}

        def trabajo():
            try:
                resultado["valor"] = funcion(lambda t: resultado.__setitem__("texto", t)) if con_avance else funcion()
            except Exception as e:  # noqa: BLE001 — se relanza en el hilo de la interfaz
                resultado["error"] = e

        espera = QProgressDialog(texto, None, 0, 0, self)
        espera.setWindowTitle(NOMBRE_APP)
        espera.setWindowModality(Qt.WindowModal)
        espera.setMinimumDuration(300)
        hilo = basura.hilo(trabajo)
        hilo.start()
        while hilo.is_alive():           # el hilo de Python no tiene bucle de Qt: se espera atendiendo la interfaz
            if resultado.get("texto") not in (None, texto):
                texto = resultado["texto"]
                espera.setLabelText(texto)
            QApplication.processEvents(QEventLoop.AllEvents, 50)
            hilo.join(0.05)
        espera.close()
        if "error" in resultado:
            raise resultado["error"]
        return resultado["valor"]

    def _recordar(self, ruta):
        self.prefs.agregar_reciente(str(Path(ruta).resolve()))
        self.panel_datos.recargar()

    def guardar(self):
        if not self._salir_de_boceto():
            return False
        if not self.doc.ruta:
            return self.guardar_como()
        return self._guardar_en(self.doc.ruta)

    def guardar_como(self):
        ruta, _ = pedir_ruta(self, "Guardar proyecto", f"{self.doc.nombre}.omnicad", FILTRO_PROYECTO)
        return self._guardar_en(ruta) if ruta else False

    def _guardar_en(self, ruta):
        # El documento toma el nombre del archivo ANTES de escribir, para que el manifiesto guarde el mismo nombre.
        nombre_anterior, self.doc.nombre = self.doc.nombre, Path(ruta).stem
        copia_anterior = proyecto.ruta_autoguardado(self.doc)   # junto a la ruta de antes (o la del «Sin título»)
        final = None
        try:
            with self.menu_vista.sin_vista():                 # P-645: la miniatura, con la pieza entera
                miniatura = self.visor.captura_png()
            final = proyecto.guardar(self.doc, ruta, miniatura)
            self.doc.ruta = str(final)
            self.doc.modificado = False
            self._guardado(final, copia_anterior)
            self.mensaje(f"Guardado en {final}", 5000)
            return True
        except (OSError, RuntimeError) as e:
            if final is None:                         # no llegó a escribir: vuelve el nombre de antes
                self.doc.nombre = nombre_anterior
            QMessageBox.critical(self, "No se pudo guardar", str(e))
            return False

    def _guardado(self, final, copia_anterior):
        """Lo que sigue a un guardado que salió bien, lo haya hecho la persona o un agente por el puente: las copias
        de autoguardado (la de antes y la de la ruta nueva) ya no valen, y el título, el «*» y los recientes
        se ponen al día."""
        proyecto.esperar_autoguardado()               # un autoguardado en curso no puede reescribir la copia después
        try:
            copia_anterior.unlink(missing_ok=True)
        except OSError as e:                          # un archivo bloqueado no puede hacer fallar un guardado que salió bien
            log.warning("No se pudo borrar el autoguardado %s: %s", copia_anterior, e)
        proyecto.borrar_autoguardado(self.doc)
        self._actualizar()
        self._recordar(final)

    def autoguardar(self):
        """La receta se lee acá; el ZIP se escribe en un hilo (con un proyecto grande trababa la ventana) y el
        resultado vuelve por `_autoguardado_listo`, que Qt entrega en el hilo de la ventana. P-255: los de todas las
        pestañas con cambios; la miniatura, solo la del que está a la vista."""
        if self.puente is not None and getattr(self.puente.sesion, "latido", None) is not None:
            return      # B-16: corre execute_code (su latido procesa eventos): no guardar un estado a medio aplicar
        for p in self._pestanas:
            doc = p.doc
            if not doc.modificado or (doc is not self.doc and not p.por_autoguardar):
                continue
            p.por_autoguardar = False
            try:
                miniatura = None
                if doc is self.doc:
                    with self.menu_vista.sin_vista():
                        miniatura = self.visor.captura_png()
                proyecto.autoguardar_en_hilo(doc, self._autoguardado_listo.emit,     # B-1592: el hilo no guarda `self`
                                             miniatura)
            except (OSError, RuntimeError) as e:      # al leer la receta o crear la carpeta, antes del hilo
                self._al_autoguardar(None, e)

    def _al_autoguardar(self, destino, error):
        if error is None:
            self._autoguardado_fallo = None
            self.mensaje(f"Autoguardado {time.strftime('%H:%M')} → {destino.name}", 4000)
            return
        log.warning("Autoguardado falló: %s", error)
        if str(error) != self._autoguardado_fallo:                          # se avisa una vez, no cada minuto
            self._autoguardado_fallo = str(error)
            self.mensaje(f"⚠ No se pudo autoguardar: {error}. Guardá el proyecto a mano.", 10000)

    def verificar_autoguardado_huerfano(self, solo_avisar=False):
        """«Documentos recuperados» al arrancar y desde Archivo (pendiente 21, como Fusion 360): la
        tabla con TODAS las copias de autoguardado pendientes (huérfanos y de proyectos recientes), con
        nombre, fecha de recuperación y carpeta; botones Abrir, Suprimir y Cerrar. Sin pendientes no
        abre nada. Las copias que quedan siguen accesibles por Archivo › Recuperar documentos.
        `solo_avisar` (la app arrancó con el puente para agentes): en vez del diálogo, que es modal y dejaba al puente
        respondiendo APP_BUSY hasta que alguien hiciera clic (T-15 de la prueba de tortura), un mensaje en la barra."""
        propias = {proyecto.ruta_autoguardado(p.doc) for p in self._pestanas}   # la copia de lo abierto no es «recuperable»
        filas = [f for f in proyecto.pendientes_de_recuperacion(self.prefs.recientes())
                 if Path(f["backup"]) not in propias]
        if not filas:
            return
        if solo_avisar:
            self.mensaje(f"Hay {len(filas)} documento(s) recuperable(s): Archivo › Recuperar documentos… "
                         "(o list_recoverable_documents).", 15000)
            return
        caja = DialogoRecuperados(filas, self)
        caja.exec()
        fila = caja.resultado
        if fila is None:
            return
        try:
            # Huérfano: documento «Recuperado» sin ruta. Con proyecto original: guardar a mano pisa SU archivo.
            doc = proyecto.abrir_recuperado(fila["backup"], fila.get("project"))
        except (proyecto.ErrorProyecto, OSError, ValueError) as e:
            QMessageBox.critical(self, "No se pudo recuperar", str(e))
            return
        if self._salir_de_boceto():         # P-255: en su pestaña; el que estaba abierto queda en la suya
            self.abrir_en_pestana(doc)

    def exportar_malla(self, *, elegidos=None):
        from .guardar_malla import DialogoGuardarMalla
        cuerpos = list(self.doc.estado_final.cuerpos.values())
        if not cuerpos:
            QMessageBox.information(self, NOMBRE_APP, "No hay cuerpos para exportar.")
            return
        if elegidos is None:
            elegidos = {h["ref"].get("cuerpo") for h in self.seleccion} - {None}
        nombres = {c.id: self.doc.propiedades.get(c.id, {}).get("nombre", c.nombre) for c in cuerpos}
        caja = DialogoGuardarMalla(cuerpos, elegidos, nombres, self)
        if not caja.exec():
            return
        opciones = caja.opciones()
        formato = opciones["formato"]
        extension = "stl" if formato.startswith("stl_") else formato
        utilidad = caja.aplicacion_elegida() if caja.tipo() == "utilidad" else ""
        if utilidad:                      # como en Fusion: sin «Guardar como», va a una carpeta temporal y se abre
            carpeta = Path(tempfile.gettempdir()) / "OmniCAD_impresion"
            carpeta.mkdir(exist_ok=True)
            ruta = str(carpeta / f"{self.doc.nombre}.{extension}")
        else:
            ruta, _ = pedir_ruta(self, "Guardar como malla", f"{self.doc.nombre}.{extension}",
                                 f"{ex.FORMATOS_MALLA[formato]} (*.{extension})")
        if not ruta:
            return
        try:
            cuerpos = caja.cuerpos_elegidos()
            rutas = ex.rutas_malla(cuerpos, ruta, formato=formato, estructura=opciones["estructura"])
            # Con un solo archivo, `pedir_ruta` ya preguntó por él, pero no por el `.mtl` de un OBJ.
            existentes = [a for r in rutas for a in ex.archivos_de_malla(r)
                          if a.exists() and (opciones["estructura"] == "uno_por_cuerpo" or a != r)]
            if existentes and not utilidad and not confirmar_reemplazo(self, existentes):
                return
        except (geo.ErrorGeometria, ex.ErrorExportacion, RuntimeError, OSError) as e:
            QMessageBox.critical(self, "No se pudo guardar la malla", str(e))
            return
        if self._guardando_malla:
            self.mensaje("Ya se está guardando otra malla: esperá a que termine.", 4000)
            return
        # B-902: teselar y escribir tarda segundos con piezas pesadas; en el hilo de la ventana la dejaba congelada.
        # `exportar_malla` trabaja sobre una copia de cada cuerpo (como el recuento del diálogo, B-882).
        self._guardando_malla = True
        self.mensaje("Guardando la malla…", 120000)
        avisos = []
        contexto = (rutas, utilidad, ruta, [c.id for c in cuerpos], formato, avisos)
        emitir = self._malla_guardada.emit      # B-1591: el hilo no guarda `self`

        def guardar():
            try:
                n, error = ex.exportar_malla(cuerpos, ruta, avisos=avisos, **opciones), None
            except Exception as e:      # cualquier falla (también MemoryError): si no, `_guardando_malla` quedaría trabado
                n, error = 0, e
            try:
                emitir(contexto, n, error)
            except RuntimeError:        # la ventana ya se cerró y se destruyó
                pass
        threading.Thread(target=guardar, daemon=True, name="guardar_malla").start()

    def _al_guardar_malla(self, contexto, n, error):
        """Fin de Guardar como malla, ya en el hilo de la ventana (lo emite `_malla_guardada`)."""
        self._guardando_malla = False
        rutas, utilidad, ruta, ids, formato, avisos = contexto
        huecos = "".join(f"⚠ {a}. " for a in avisos)     # B-2411: primero, para que no se corte
        try:
            if error is not None:
                raise error
            sdk.emitir("exportado", self.doc, {"ruta": str(Path(ruta).resolve()), "formato": formato, "cuerpos": ids})
            if utilidad:
                ex.abrir_en_utilidad(ex.resolver_utilidad(utilidad), rutas)
                self.mensaje(f"{huecos}{len(rutas)} archivo(s), {n} triángulos → abiertos en {Path(utilidad).stem}",
                             12000 if huecos else 6000)
                return
            self.mensaje(f"{huecos}Guardados {len(rutas)} archivo(s), {n} triángulos → {ruta}",
                         12000 if huecos else 6000)
        except Exception as e:
            QMessageBox.critical(self, "No se pudo guardar la malla", str(e))

    def exportar(self, formato_salida=None):
        cuerpos = list(self.doc.estado_final.cuerpos.values())
        if not cuerpos:
            QMessageBox.information(self, NOMBRE_APP, "No hay cuerpos para exportar.")
            return
        if isinstance(formato_salida, (list, tuple)):
            formatos = list(formato_salida)
        else:
            formatos = [formato_salida] if formato_salida else list(ex.formatos())
        filtros = ";;".join(f"{ex.formatos()[f]} (*.{f})" for f in formatos)
        ruta, _ = pedir_ruta(self, "Exportar", f"{self.doc.nombre}.{formatos[0]}", filtros)
        if not ruta:
            return
        sufijo = Path(ruta).suffix.lower().lstrip(".")
        afuera = ""
        if ex.lleva_solo_visibles(sufijo):            # B-942: mallas y formatos de plugin llevan solo lo visible
            from .guardar_malla import ocultos_de_ventana
            ocultos = ocultos_de_ventana(self, cuerpos)
            visibles = [c for c in cuerpos if c.id not in ocultos]
            if not visibles:
                QMessageBox.information(self, NOMBRE_APP, "No hay cuerpos visibles para exportar.")
                return
            afuera = f"; {len(cuerpos) - len(visibles)} oculto(s) quedaron afuera" if len(visibles) < len(cuerpos) else ""
            cuerpos = visibles
        mtl = [a for a in ex.archivos_de_malla(ruta)[1:] if a.exists()]
        if mtl and not confirmar_reemplazo(self, mtl):
            return
        opciones = None
        formato_plugin = sdk_formatos_archivo.de(ruta, "exportar")
        if formato_plugin and formato_plugin.opciones:      # P-511: el plugin pidió opciones: se preguntan antes de escribir
            dialogo = dialogos_formato.DialogoOpcionesExportacion(formato_plugin, self)
            if dialogo.exec() != QDialog.Accepted:
                return
            opciones = dialogo.valores()
        avisos = []
        try:
            n = ex.exportar(cuerpos, ruta, self.doc.propiedades, self.doc.estado_final.componentes, opciones, avisos)
            sdk.emitir("exportado", self.doc, {"ruta": str(Path(ruta).resolve()), "formato": sufijo,
                                               "cuerpos": [c.id for c in cuerpos]})
            extra = f" ({n} triángulos)" if isinstance(n, int) else ""
            omitidas = (ex.cuerpos_de_malla(cuerpos)
                        if sufijo in ("step", "stp", "iges", "igs", "brep", "brp") else [])
            aviso = (f"; {len(omitidas)} de malla quedaron afuera (los formatos B-rep no las guardan: "
                     "convertilas antes)") if omitidas else ""
            huecos = "".join(f"⚠ {a}. " for a in avisos)
            self.mensaje(f"{huecos}Exportado {len(cuerpos)} cuerpo(s) a {ruta}{extra}{aviso}{afuera}",
                         12000 if huecos else 6000)
        except (ex.ErrorExportacion, RuntimeError, OSError) as e:
            QMessageBox.critical(self, "No se pudo exportar", str(e))

    def capturar_imagen(self):
        ruta, _ = QFileDialog.getSaveFileName(self, "Capturar imagen", f"{self.doc.nombre}.png", "Imagen PNG (*.png)")
        if ruta:
            self.visor.terminar_animacion()
            ok = self.visor.grabFramebuffer().save(ruta, "PNG")
            self.mensaje(f"Imagen guardada en {ruta}" if ok else "No se pudo guardar la imagen", 5000)

    def importar_step(self):
        if not self._salir_de_boceto():    # como Insertar componente y malla: el STEP no entra con un boceto abierto
            return
        ruta, _ = QFileDialog.getOpenFileName(self, "Insertar STEP", "", "STEP (*.step *.stp)")
        if not ruta:
            return
        try:
            # B-337: aquí solo la cabecera; el lector de OpenCascade no suelta el GIL (minutos con un STEP grande), así que
            # la lectura entera va al proceso aparte y el recibo y las mallas a otro hilo (FL-3b), con barra y Cancelar.
            texto = ex.leer_texto_step(ruta, validar=False)
        except (ex.ErrorExportacion, OSError) as e:
            QMessageBox.critical(self, "No se pudo importar", str(e))
            return
        doc, lugar = self.doc, self.doc.marcador
        op = OpImportarSTEP(doc.nuevo_id(), f"Importar {Path(ruta).name}", archivo=Path(ruta).name, contenido=texto)

        def insertar():
            return self._agregar(op, aparte=True)

        def adoptar():
            estado = doc._precalculo[-1][2]["resultados"][lugar][0]
            if estado == "error":                   # un STEP ilegible avisa y no deja un paso rojo
                # B-692: el mensaje del kernel trae la copia temporal; mostrar el archivo elegido y el motivo.
                QMessageBox.critical(self, "No se pudo importar",
                                     f"No se pudo leer «{Path(ruta).name}»: el archivo STEP está dañado.")
            else:
                self._cambio_aparte(insertar)

        self._cambio_aparte(insertar, adoptar)

    def insertar_de_plugin(self):
        """Archivo › Insertar archivo de plugin: suma a este diseño lo que el plugin lea del archivo."""
        if not self._salir_de_boceto():
            return
        ruta, _ = QFileDialog.getOpenFileName(self, "Insertar archivo de plugin", "", ";;".join(filtro_de_plugins()))
        if not ruta:
            return
        doc, nombre = self.doc, Path(ruta).name
        op_id = doc.nuevo_id()

        def llegar(op):
            if doc is self.doc:        # mientras leía se abrió otro archivo: el paso era para el de antes
                self._cambio_aparte(lambda: self._agregar(op))
                self._informe_de_importacion([op], nombre)

        self._trabajar_aparte(f"Insertando «{nombre}»…", f"Inserción de «{nombre}»",
                              lambda cortar: (abrir_externo.operacion_para_insertar(ruta, op_id, esperar=cortar), None),
                              llegar, (OSError, ValueError), "No se pudo insertar", aviso=True)

    def _informe_de_importacion(self, pasos, nombre):
        """P-511: si el plugin dejó avisos o errores al leer `nombre`, abre su informe (con Copiar y Guardar…)."""
        for op in pasos:
            dialogos_formato.mostrar_informe(self, getattr(op, "p", {}).get("informe", []), nombre)

    def insertar_malla(self):
        from ..nucleo import malla
        from ..timeline.ops_malla import OpInsertarMalla
        if not self._salir_de_boceto():
            return
        ruta, _ = QFileDialog.getOpenFileName(self, "Insertar malla", "", "Mallas (*.stl *.obj *.3mf *.ply)")
        if not ruta:
            return
        unidades, ok = QInputDialog.getItem(self, "Insertar malla", "Unidades del archivo:",
                                            ["mm", "cm", "m", "pulgadas", "pies"], 0, False)
        if not ok:
            return
        try:
            m = malla.leer(ruta, unidades=unidades) if not ruta.lower().endswith(".3mf") else malla.leer(ruta)
        except (malla.geo.ErrorGeometria, OSError, ValueError) as e:
            QMessageBox.critical(self, "No se pudo insertar", str(e))
            return
        op = OpInsertarMalla(self.doc.nuevo_id(), f"Insertar {Path(ruta).name}", archivo=Path(ruta).stem,
                             datos=m.a_dict())
        self._cambio_aparte(lambda: self._agregar(op))      # B-892

    def cargar_ejemplo(self):
        if self._salir_de_boceto():
            self.abrir_en_pestana(crear_documento_ejemplo())

    def acerca_de(self):
        QMessageBox.about(self, f"Acerca de {NOMBRE_APP}",
                          f"<b>{NOMBRE_APP} {VERSION}</b><br>CAD 3D paramétrico libre, inspirado en el flujo de trabajo "
                          f"de Fusion 360. Los íconos y la interfaz están dibujados desde cero; no usa código ni "
                          f"recursos de otros programas.<br><br>"
                          f"Licencia GNU GPL v3.0 o posterior — "
                          f"<a href='https://github.com/JerryblackVe/OmniCAD'>github.com/JerryblackVe/OmniCAD</a><br>"
                          f"Kernel: OpenCascade (cadquery-ocp) · UI: PySide6 · {self.visor.info_gl}")

    def reportar_problema(self):
        """Ayuda › «Reportar problema» (pendiente 20): abre la página de issues de GitHub con el informe
        del último error ya cargado. Nada se manda solo: la persona revisa y envía."""
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        QDesktopServices.openUrl(QUrl(informes_error.url_issue()))

    def keyPressEvent(self, e):
        """B-409: Esc descarta el comando abierto aunque el teclado esté en el visor o el navegador (lo que el visor y los
        controles no usan sube hasta acá; un campo, un modal o una lista abierta ya lo atendieron antes)."""
        if e.key() == Qt.Key_Escape and self.panel is not None:
            self.panel.cancelar()
            e.accept()
            return
        if e.key() == Qt.Key_Escape and self.menu_vista.modo is not None:         # P-645
            self.menu_vista.salir()
            e.accept()
            return
        if e.key() == Qt.Key_Escape and self._limpia is not None:         # P-477
            self.inspeccion_limpia(False)
            e.accept()
            return
        super().keyPressEvent(e)

    def _confirmar_cerrar_todo(self):
        """Al salir: cada pestaña con cambios, a la vista, pregunta lo suyo; Cancelar en una frena la salida."""
        for i in range(len(self._pestanas)):
            if self._pestanas[i].doc.modificado and not (self.cambiar_pestana(i) and self._confirmar_descartar()):
                return False
        return True

    def closeEvent(self, e):
        if self._salir_de_boceto() and self._confirmar_cerrar_todo():
            proyecto.esperar_autoguardado()   # no cortar un ZIP a medio escribir (quedaría el temporal)
            self.aviso_version.cerrando()     # P-731: ya se guardó o descartó: recién acá se abre el instalador
            if self.puente is not None:
                self.puente.detener()         # cierra las conexiones y borra puente.json
            if self.asistente is not None:
                self.asistente.cancelar()     # el hilo del pedido es daemon: no frena el cierre
            self.registro_uso.configurar(False)
            aislado.MALLAR = None
            for p in self._pestanas:
                p.doc.cerrar()
            e.accept()
        else:
            e.ignore()

