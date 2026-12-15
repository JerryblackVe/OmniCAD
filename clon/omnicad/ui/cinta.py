# -*- coding: utf-8 -*-
"""
Cinta de comandos al estilo de Fusion 360: selector de espacio de trabajo ("DISEÑO ▾"), pestañas
(SÓLIDO, SUPERFICIE, MALLA, CHAPA, PLÁSTICO, ADMINISTRAR, UTILIDADES) y, en cada pestaña, grupos
con botones grandes y un título desplegable ("CREAR ▾", "MODIFICAR ▾", …).

La estructura de los menús reproduce la que se ve en las capturas de Fusion que pasó el usuario; los
íconos fijos de cada grupo son los del video de Fusion 2026 (p. ej. SÓLIDO › CREAR: Extruir, Revolución,
Agujero, Patrón rectangular y Crear boceto).
Regla de honestidad: un comando que OmniCAD no implementa aparece GRISADO (igual que Fusion
muestra los que no están disponibles); nunca un botón activo que no hace nada. Los comandos
reales son QAction compartidas que crea la ventana y se buscan por clave.
"""
from PySide6.QtCore import QEvent, QMimeData, QObject, QPoint, QSize, Qt, Signal
from PySide6.QtGui import QAction, QDrag, QKeySequence, QPainter, QShortcut
from PySide6.QtWidgets import (QApplication, QFrame, QHBoxLayout, QLabel, QLayout, QMenu, QProxyStyle, QSizePolicy, QStackedWidget,
                               QStyle, QStyleOptionToolButton, QToolButton, QVBoxLayout, QWidget)

from .. import NOMBRE_APP, VERSION, deshabilitado
from ..api import cinta_personal as cp
from .cinta_boceto import GRUPOS_BOCETO
from .cinta_items import SEP, _i, _sub
from .iconos import icono

# ------------------------------------------------------------------ grupos compartidos entre pestañas
CONFIGURAR = ("CONFIGURAR", ["configurar"],
              [_i("Configurar", "configurar"), _i("Mostrar tabla de configuración", "mostrar_configuracion"),
               _i("Crear reglas de configuración")])
CONSTRUIR = ("CONSTRUIR", ["plano_desfase"], [
    _i("Sistema de coordenadas de usuario (SCU)", "scu"), SEP,
    _i("Plano de desfase", "plano_desfase"), _i("Plano en el ángulo", "plano_angulo"),
    _i("Plano tangente", "plano_tangente"), _i("Plano medio", "plano_medio"),
    _i("Plano perpendicular", "plano_perpendicular"), _i("Plano a través de dos aristas", "plano_dos_aristas"),
    _i("Plano a través de tres puntos", "plano_tres_puntos"), _i("Plano en ruta", "plano_ruta"), SEP,
    _i("Eje a través de cilindro/cono/toroide", "eje_cilindro"), _i("Eje perpendicular a la cara", "eje_perpendicular"),
    _i("Eje a través de dos planos", "eje_dos_planos"), _i("Eje a través de dos puntos", "eje_dos_puntos"),
    _i("Eje a través de arista", "eje_arista"), SEP,
    _i("Punto en vértice", "punto_vertice"), _i("Punto a través de dos aristas", "punto_dos_aristas"),
    _i("Punto a través de tres planos", "punto_tres_planos"),
    _i("Punto en el centro de círculo/esfera/toroide", "punto_centro"), _i("Punto en arista y plano", "punto_arista_plano"),
    _i("Punto a lo largo de la ruta", "punto_ruta")])
INSPECCIONAR = ("INSPECCIONAR", ["medir", "seccion"], [
    _i("Medir", "medir"), _i("Propiedades", "propiedades"), _i("Interferencia", "interferencia"), _i("Barrido de parámetros", "barrido_parametros"),
    _i("Revisar geometría", "revisar_geometria"),
    _i("Reparar cuerpo", "reparar_cuerpo"), SEP,
    _i("Análisis de curvatura en peine", "curvatura_peine"), _i("Análisis cebra", "cebra"),
    _i("Análisis de mapas de entorno", "mapa_entorno"), _i("Análisis de ángulo de desmoldeo", "angulo_desmoldeo"),
    _i("Análisis del mapa de curvatura", "mapa_curvatura"), _i("Análisis de la isocurva", "isocurva"),
    _i("Análisis de accesibilidad", "accesibilidad"), _i("Análisis de radio mínimo", "radio_minimo"),
    _i("Análisis de sección", "seccion"), _i("Mapa de desviación", "mapa_desviacion"), _i("Centro de masa", "centro_masa"), _i("Sustainability Insights", "sustentabilidad"), SEP,
    _i("Buscar componentes similares", "buscar_similares"), _i("Mostrar colores de componente", "colores_componente"),
    _i("Mostrar grupos de caras de malla", "ver_grupos_caras")])
INSERTAR = ("INSERTAR", ["insertar_diseno", "lienzo", "fijacion"], [
    _i("Calcomanía", "calcomania"), _i("Lienzo", "lienzo"), _i("Insertar SVG", "insertar_svg"), _i("Vectorizar imagen", "vectorizar_imagen"),
    _i("Insertar archivos DXF", "insertar_dxf"),
    _i("Insertar malla", "insertar_malla"),
    _i("Insertar STEP…", "importar_step"), SEP, _i("Insertar fijador", "fijacion"), _i("Placa de holguras", "calibracion_holguras"),
    _i("Duplicar con uniones", "duplicar_con_uniones"),
    _i("Insertar componente", "insertar_diseno"), _i("Insertar derivación", "insertar_derivacion")])
ENSAMBLAR = ("ENSAMBLAR", ["union"], [
    _i("Insertar componente", "insertar_diseno"), _i("Nuevo componente", "nuevo_componente"),
    _i("Duplicar con uniones", "duplicar_con_uniones"), _i("Restricción de componentes", "restriccion_componentes"), SEP,
    _i("Unión", "union"), _i("Unión conforme a obra", "union_construida"), _i("Grupo rígido", "grupo_rigido"),
    _i("Origen de la unión", "origen_union"), SEP,
    _i("Uniones de animación", "accionar_uniones"), _i("Vínculo de movimiento", "vinculo_movimiento"),
    _i("Estudio de movimiento", "estudio_movimiento"), SEP,
    _i("Activar conjuntos de contactos", "contactos_activar", ico="conjunto_contacto"),
    _i("Nuevo conjunto de contactos", "contactos_nuevo"),
    _i("Activar todos los contactos", "contactos_todos", ico="conjunto_contacto"),
    _i("Desactivar todos los contactos", "contactos_desactivar", ico="conjunto_contacto"), SEP,
    _i("Fijar / liberar componente", "fijar_componente"),
    _i("Anclar / desanclar componente", "anclar_componente"), _i("Editar posición inicial", "posicion_inicial"),
    _i("Capturar posición", "capturar_posicion"), _i("Revertir posición", "revertir_posicion")])
SELECCIONAR = ("SELECCIONAR", ["seleccionar"], [
    _i("Seleccionar", "seleccionar"), _i("Selección en ventana", "sel_ventana"),
    _i("Selección de forma libre", "sel_libre"), _i("Selección de pintura", "sel_pintura"), SEP,
    _sub("Herramientas de selección", [_i("Seleccionar todo", "seleccionar_todo"),
                                       _i("Invertir selección", "invertir_seleccion"),
                                       _i("Seleccionar por nombre", "seleccion_nombre"),
                                       _i("Seleccionar por tamaño", "seleccion_tamano"),
                                       _i("Seleccionar por límite", "seleccion_limite"),
                                       _i("Semilla y límite", "seleccion_semilla"),
                                       _i("Crear conjunto de selección", "conjunto_seleccion"),
                                       _i("Elegir conjunto de selección", "elegir_conjunto")]),
    _sub("Prioridad de selección", [_i("Prioridad de cuerpo", "prioridad_cuerpo"), _i("Prioridad de cara", "prioridad_cara"),
                                    _i("Prioridad de arista", "prioridad_arista"),
                                    _i("Prioridad de componente", "prioridad_componente")]),
    _sub("Filtros de selección", [_i("Caras", "filtro_caras"), _i("Aristas", "filtro_aristas"),
                                  _i("Vértices", "filtro_vertices"), _i("Cuerpos", "filtro_cuerpos"),
                                  _i("Perfiles y curvas de boceto", "filtro_bocetos"),
                                  _i("Planos, ejes y puntos", "filtro_construccion")], ico="filtro_seleccion")])
COMPARTIDOS = [CONFIGURAR, CONSTRUIR, INSPECCIONAR, INSERTAR, ENSAMBLAR, SELECCIONAR]

# ------------------------------------------------------------------ pestañas
# Menú CREAR de SÓLIDO; PLÁSTICO reutiliza todo y le suma sus comandos después de Repujado (PLA-6).
_COMIENZO_CREAR = [
    _i("Crear boceto", "boceto"), _i("Crear forma", ico="crear_forma"), _i("Derivar", "insertar_derivacion"), _i("Reconocer funciones", "reconocer_funciones"), SEP,
    _i("Extruir", "extruir"), _i("Revolución", "revolucion"), _i("Barrido", "barrido"),
    _i("Solevación", "solevacion"), _i("Nervio", "nervio"), _i("Red", "red"), _i("Repujado", "repujado")]
_FIN_CREAR = [
    SEP,
    _i("Agujero", "agujero"), _i("Rosca", "rosca"), SEP,
    _i("Prisma rectangular", "caja"), _i("Cilindro", "cilindro"), _i("Esfera", "esfera"), _i("Toroide", "toroide"),
    _i("Bobina", "bobina"), _i("Tubería", "tuberia"), _i("Engranaje", "engranaje"), _i("Eje", "eje_escalonado"),
    SEP,
    _sub("Patrón", [_i("Patrón rectangular", "patron_rectangular_3d"), _i("Patrón circular", "patron_circular_3d"),
                    _i("Patrón en trayectoria", "patron_ruta"), _i("Patrón en puntos", "patron_puntos"),
                    _i("Multitransformación", "multitransformar")]),
    _i("Simetría", "simetria_3d"), SEP,
    _i("Engrosar", "engrosar"), _i("Llenado de contorno", "relleno_contorno"),
    _i("Sólido delimitador", "cuerpo_envolvente"), _i("Volumen de fluido", "volumen_fluido"), SEP,
    _i("Crear operación base", "operacion_base"), _sub("Crear placa de circuito impreso", []),
    _i("Origen de la unión", "origen_union")]
SOLIDO = [
    ("CREAR", ["extruir", "revolucion", "agujero", "patron_rectangular_3d", "boceto"],
     _COMIENZO_CREAR + [_i("Celosía", "celosia")] + _FIN_CREAR),
    ("MODIFICAR", ["empalme_3d", "vaciado", "combinar", "dividir_cuerpo", "mover_copiar"], [
        _i("Pulsar/Tirar", "pulsar_tirar"), _i("Empalme", "empalme_3d"), _i("Chaflán", "chaflan_3d"),
        _i("Quitar empalmes", "quitar_empalmes"), SEP,
        _i("Vaciado", "vaciado"), _i("Desmoldeo", "desmoldeo"), _i("Escala", "escala_3d"), _i("Combinar", "combinar"),
        _i("Desfase", "desfase"), _i("Reemplazar cara", "reemplazar_cara"), _i("Editar cara", "editar_cara"), _i("Dividir cara", "dividir_cara"),
        _i("Dividir cuerpo", "dividir_cuerpo"), _i("División de silueta", "division_silueta"),
        _i("Entramado volumétrico", "reticula_volumetrica"), SEP,
        _i("Mover/copiar", "mover_copiar"), _i("Alinear", "alinear"), _i("Apoyar en el plano", "apoyar"), _i("Repartir", "repartir"), _i("Suprimir", "suprimir"), _i("Quitar", "quitar"),
        SEP, _sub("Simplificar", [_i("Eliminar caras", "eliminar_caras"), _i("Eliminar operaciones", "eliminar_operaciones"),
                                  _i("Reemplazar con primitivas", "reemplazar_primitivas")]), SEP,
        _i("Material físico", "material_fisico"), _i("Aspecto", "aspecto"), _i("Administrar materiales", ico="administrar_materiales"), SEP,
        _i("Cambiar parámetros", "parametros"), _i("Calcular todo", "calcular"), SEP,
        _i("Lista de materiales", "lista_materiales")]),
] + COMPARTIDOS


def _crear_y_modificar(crear, modificar):
    """Pestañas de otros entornos: el boceto es común a todos; el resto no está implementado."""
    return [("CREAR", ["boceto"] + [(t, i) for t, i in crear[:2]], [_i("Crear boceto", "boceto"), SEP] +
             [_i(t, ico=i) for t, i in crear]),
            ("MODIFICAR", [(modificar[0], "combinar")], [_i(t) for t in modificar])] + COMPARTIDOS


SUPERFICIE = [
    ("CREAR", ["boceto", "sup_extruir", "sup_revolucion", "parche", "sup_desfase"], [
        _i("Crear boceto", "boceto"), SEP,
        _i("Extruir", "sup_extruir"), _i("Revolución", "sup_revolucion"), _i("Barrido", "sup_barrido"),
        _i("Solevación", "sup_solevacion"), _i("Parche", "parche"), _i("Reglada", "reglada"),
        _i("Desfase", "sup_desfase"), SEP,
        _sub("Patrón", [_i("Patrón circular", "patron_circular_3d")]), _i("Simetría", "simetria_3d"), SEP,
        _i("Engrosar", "engrosar"), SEP,
        _i("Caja", "sup_caja"), _i("Cilindro", "sup_cilindro"), _i("Esfera", "sup_esfera"), _i("Toroide", "sup_toroide"),
        _i("Bobina", "sup_bobina"), _i("Tubería", "sup_tuberia")]),
    ("MODIFICAR", ["recortar_sup", "extender_sup", "coser", "engrosar"], [
        _i("Pulsar/Tirar", "pulsar_tirar"), _i("Empalme", "sup_empalme"), SEP,
        _i("Recortar", "recortar_sup"), _i("Destrimar", "destrimar"), _i("Extender", "extender_sup"),
        _i("Coser", "coser"), _i("Descoser", "descoser"), _i("Invertir normal", "invertir_normal"),
        _i("Escala", "escala_3d"), _i("Engrosar", "engrosar"), SEP,
        _i("Cara de desfase", "desfase_cara"), _i("Reemplazar cara", "reemplazar_cara"),
        _i("Dividir cara", "dividir_cara"), _i("Dividir cuerpo", "dividir_cuerpo"), SEP,
        _i("Mover/copiar", "mover_copiar"), _i("Alinear", "alinear"), _i("Apoyar en el plano", "apoyar"), _i("Repartir", "repartir"), _i("Suprimir", "suprimir"), SEP,
        _i("Aspecto", "aspecto"), _i("Cambiar parámetros", "parametros"), _i("Calcular todo", "calcular")]),
] + COMPARTIDOS
CHAPA = [
    ("CREAR", ["boceto", "pestana", "pestana_contorno", "dobladillo"], [
        _i("Crear boceto", "boceto"), SEP, _i("Pestaña", "pestana"), _i("Pestaña de contorno", "pestana_contorno"),
        _i("Pestaña solevada", ico="pestana_solevada"), _i("Dobladillo", "dobladillo"), SEP, _i("Convertir a chapa", "convertir_chapa")]),
    ("MODIFICAR", ["plegar", "desplegar", "patron_plano"], [
        _i("Plegar", "plegar"), _i("Desplegar", "desplegar"), _i("Volver a plegar caras", "replegar"),
        _i("Desgarro", "desgarro"), _i("Unir plegando", "unir_plegando"), _i("Cierre de esquina", ico="cierre_esquina"), SEP,
        _i("Patrón plano", "patron_plano"), _i("Activar patrón plano", "activar_patron_plano"),
        _i("Exportar patrón plano a DXF", "exportar_dxf_chapa"), SEP,
        _i("Reglas de chapa", "reglas_chapa")]),
] + COMPARTIDOS
PLASTICO = [
    ("CONFIGURACIÓN", ["asignar_regla_plastico"], [
        _i("Asignar regla de plástico", "asignar_regla_plastico"),
        _i("Administrar reglas de plástico", "reglas_plastico")]),
    ("CREAR", ["boceto", "saliente", "grampa", "labio", "apoyo", "nervio", "red", "patron_geometrico"], _COMIENZO_CREAR + [
        _i("Saliente de fijación", "saliente"), _i("Grampa de fijación", "grampa", ico="encaje_presion"),
        _i("Labio", "labio"), _i("Apoyo", "apoyo"), _i("Patrón geométrico", "patron_geometrico"), SEP,
        _i("Celosía", "celosia")] + _FIN_CREAR),
    ("MODIFICAR", ["vaciado", "desmoldeo", "empalme_3d"], [
        _i("Vaciado", "vaciado"), _i("Desmoldeo", "desmoldeo"), _i("Empalme", "empalme_3d"),
        _i("Chaflán", "chaflan_3d")]),
    ("REVISAR", ["consejos_diseno"], [_i("Consejos de diseño", "consejos_diseno")]),
] + COMPARTIDOS
MALLA = [
    ("CREAR", ["insertar_malla", "malla_teselar"], [
        _i("Insertar malla", "insertar_malla"), _i("Malla de cuerpo B-Rep", "malla_teselar"),
        _i("Crear boceto de sección de malla", "seccion_malla")]),
    ("PREPARAR", ["reparar_malla", "limpiar_malla", "grupos_caras"], [
        _i("Reparar", "reparar_malla"), _i("Limpiar", "limpiar_malla"), _i("Generar grupos de caras", "grupos_caras"),
        _i("Combinar grupos de caras", "combinar_grupos_caras"), _i("Crear grupo de caras", "crear_grupo_caras")]),
    ("MODIFICAR", ["reducir_malla", "remallar", "cortar_plano", "combinar_mallas", "convertir_malla"], [
        _i("Edición directa"), _i("Remallar", "remallar"), _i("Reducir", "reducir_malla"),
        _i("Corte de plano", "cortar_plano"), _i("Vaciado", "vaciado_malla"), _i("Combinar", "combinar_mallas"),
        _i("Suavizar", "suavizar_malla"), _i("Invertir normal", "invertir_normal_malla"), _i("Borrar y rellenar", "borrar_rellenar_malla"),
        _i("Alinear", ico="alinear_malla"), _i("Extruir textura"), _i("Separar", "separar_malla"), _i("Escalar malla", "escalar_malla"),
        SEP, _i("Convertir malla", "convertir_malla")]),
] + COMPARTIDOS + [
    ("EXPORTAR", ["exportar_malla"], [_i("Guardar como malla…", "exportar_malla"),
                                      _i("Exportar STL…", "exportar_stl"), _i("Exportar OBJ…", "exportar_obj")])]
ADMINISTRAR = [("LISTA DE MATERIALES", ["lista_materiales"], [_i("Lista de materiales", "lista_materiales")])]
UTILIDADES = [
    ("CREAR", ["impresion3d"], [_i("Impresión en 3D…", "impresion3d")]),
    ("COMPLEMENTOS", ["plugins", "secuencias", "macro_grabar"], [_i("Plugins…", "plugins"),
                                                _i("Secuencias de comandos y complementos…", "secuencias"),
                                                _i("Grabar macro", "macro_grabar")]),
    ("UTILIDAD", ["calcular"], [_i("Administrar materiales", ico="administrar_materiales"), _i("Administrar biblioteca de roscas", "biblioteca_roscas"),
                                _i("Calcular todo", "calcular")]),
    INSPECCIONAR, SELECCIONAR]

# Pestaña contextual del entorno de boceto: sus grupos propios están en cinta_boceto.py.
BOCETO = GRUPOS_BOCETO + [CONFIGURAR, INSPECCIONAR, INSERTAR, ENSAMBLAR, SELECCIONAR,
                          ("TERMINAR BOCETO", ["sk_terminar"], [_i("", "sk_terminar"), _i("", "sk_terminar_auto")])]
CONTEXTUALES = [("BOCETO", BOCETO)]

LARGO_RENGLON = 10      # un nombre más largo que esto se parte en dos renglones bajo el ícono
ANCHO_SOLO_ICONO = 38   # botón de la cinta sin texto (ventana angosta)
ESPACIO_GRUPOS = 5        # aire entre grupos-tarjeta (sin línea divisoria); B-495: con más, BOCETO no entraba a 1780 px
HOLGURA_CINTA = 8         # la suma de los sizeHint de los grupos queda hasta ~17 px corta frente al layout real


def etiqueta_boton(texto):
    """Texto bajo el ícono de un botón de la cinta (docs/diseno/referencia_oscuro_moderno.webp): sin el atajo ni
    los puntos suspensivos, partido en el espacio más cercano al medio si es largo («Crear boceto» → «Crear» /
    «boceto»), y siempre en DOS renglones (el segundo puede ir vacío) para que todos los íconos de la fila queden a
    la misma altura."""
    texto = texto.split("\t")[0].replace("…", "").replace("...", "").strip()
    if len(texto) > LARGO_RENGLON and " " in texto:
        corte = min((i for i, c in enumerate(texto) if c == " "), key=lambda i: abs(i - len(texto) / 2))
        return texto[:corte] + "\n" + texto[corte + 1:]
    return texto + "\n "


# ---------------------------------------------------------------- cintas secundarias (DIBUJO, RENDER/ANIMACIÓN)
def accion_secundaria(owner, acciones, no_disponibles, ref):
    """Acción de un ítem de cinta secundaria: la real por clave o, con (texto,), una grisada «no disponible»."""
    if isinstance(ref, str):
        return acciones[ref]
    a = QAction(ref[0], owner)
    a.setEnabled(False)
    a.setToolTip(f"<b>{ref[0]}</b><br>" + deshabilitado.motivo_sin_comando(ref[0], f"No disponible en {NOMBRE_APP} {VERSION}."))
    no_disponibles.append(a)
    return a


class _EstiloMenuGrupo(QProxyStyle):
    """El menú largo se recorre con flechas y rueda sin cambiar de tamaño (si no, Qt lo estira sobre la cinta)."""
    def styleHint(self, pista, opcion=None, widget=None, dato=None):
        if pista == QStyle.SH_Menu_Scrollable:
            return 1
        return super().styleHint(pista, opcion, widget, dato)

    def pixelMetric(self, medida, opcion=None, widget=None):
        # QMenu agranda hacia arriba el menú que se recorre si es más bajo que la pantalla menos este marco, sin pista
        # de estilo que lo apague (qmenu.cpp, scrollMenu): ya abierto, se le declara un marco que no deja crecer.
        if medida == QStyle.PM_MenuDesktopFrameWidth and widget is not None and widget.isVisible():
            return widget.screen().geometry().height()
        return super().pixelMetric(medida, opcion, widget)


class _MenuGrupo(QMenu):
    """B-773/B-1104: el menú cuelga de su botón, alineado a la izquierda, y no sube a tapar la cinta: si no entra
    debajo, llega hasta el borde de la pantalla y se recorre."""
    MINIMO = 160        # con menos sitio abajo (ventana arrastrada al fondo de la pantalla) abre hacia arriba

    estilo = None       # uno para todos: Qt no se queda con el estilo que se le pone a un widget

    def __init__(self, boton):
        super().__init__(boton)
        _MenuGrupo.estilo = _MenuGrupo.estilo or _EstiloMenuGrupo("Fusion")      # el mismo que pone ui/temas.py
        self.setStyle(_MenuGrupo.estilo)

    def _sitio(self, alto):
        """Dónde va un menú de `alto` píxeles: (¿arriba del botón?, alto libre de ese lado)."""
        boton = self.parentWidget()
        area = boton.screen().availableGeometry()
        abajo = area.bottom() + 1 - boton.mapToGlobal(QPoint(0, boton.height())).y()
        if abajo >= min(self.MINIMO, alto):
            return False, abajo
        return True, boton.mapToGlobal(QPoint(0, 0)).y() - area.top() - 2      # Qt corre 2 px un menú pegado al borde

    def sizeHint(self):
        tam = super().sizeHint()
        if tam.height() > self._sitio(tam.height())[1]:
            # QMenu sube solo el menú que no entra, y solo activa el scroll si es más alto que la pantalla: se declara
            # así de alto y showEvent lo recorta al sitio que hay.
            tam.setHeight(self.parentWidget().screen().geometry().height() + 1)
        return tam

    def showEvent(self, evento):
        super().showEvent(evento)
        boton = self.parentWidget()
        area = boton.screen().availableGeometry()
        arriba, libre = self._sitio(self.height())
        alto = min(self.height(), libre)
        origen = boton.mapToGlobal(QPoint(0, 0 if arriba else boton.height()))
        x = max(area.left(), min(origen.x(), area.right() - self.width() + 1))
        self.setGeometry(x, origen.y() - alto if arriba else origen.y(), self.width(), alto)


def grupo_secundario(owner, acciones, no_disponibles, titulo, rapidos, items):
    """Grupo de cinta secundaria (CintaDibujo y CintaEspacio): botones rápidos con ícono solo y menú «Título ▾»."""
    w = QWidget()
    v = QVBoxLayout(w)
    v.setContentsMargins(2, 2, 2, 0)
    v.setSpacing(0)
    botones = QHBoxLayout()
    botones.setSpacing(2)
    for clave in rapidos:
        b = QToolButton()
        b.setDefaultAction(accion_secundaria(owner, acciones, no_disponibles, clave))
        b.setIconSize(QSize(30, 30))
        b.setFixedSize(38, 38)
        b.setToolButtonStyle(Qt.ToolButtonIconOnly)
        botones.addWidget(b)
    v.addLayout(botones)
    t = QToolButton(objectName="titulo_grupo", text=f"{titulo} ▾")
    t.setPopupMode(QToolButton.InstantPopup)
    m = _MenuGrupo(t)
    m.setToolTipsVisible(True)
    for it in items:
        if it == SEP:
            m.addSeparator()
        else:
            m.addAction(accion_secundaria(owner, acciones, no_disponibles, it))
    t.setMenu(m)
    v.addWidget(t, 0, Qt.AlignHCenter)
    return w


FAVORITAS = ("SÓLIDO", "FAVORITAS")      # P-164: la sección que cada persona llena desde Preferencias › Cinta
PESTANAS = [("SÓLIDO", SOLIDO), ("SUPERFICIE", SUPERFICIE), ("MALLA", MALLA), ("CHAPA", CHAPA),
            ("PLÁSTICO", PLASTICO), ("ADMINISTRAR", ADMINISTRAR), ("UTILIDADES", UTILIDADES)]
ESPACIOS = ["DISEÑO", "DISEÑO GENERATIVO", "RENDERIZAR", "ANIMACIÓN", "SIMULACIÓN", "FABRICACIÓN", "DIBUJO", "ELECTRÓNICA"]


class _Pestana(QToolButton):
    """B-535: con la ventana angosta primero se achica el relleno (`Cinta._ajustar_pestanas`) para que todos los nombres
    entren enteros. Solo si ni así entran (`entera` falso) conserva al menos cuatro letras y recorta el final; el tooltip
    guarda siempre el nombre entero."""

    def __init__(self, nombre):
        super().__init__(objectName="pestana", text=nombre, checkable=True, autoExclusive=True)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.setToolTip(nombre)
        self.setAccessibleName(nombre)
        self.entera = True

    def _margen(self):
        opcion = QStyleOptionToolButton()
        self.initStyleOption(opcion)
        opcion.text = ""
        return self.style().sizeFromContents(QStyle.CT_ToolButton, opcion, QSize(0, 0), self).width()

    def ancho_entero(self):
        return self._margen() + self.fontMetrics().horizontalAdvance(self.toolTip()) + 2

    def ajustar(self):
        margen, medidas = self._margen(), self.fontMetrics()
        # el mínimo no obliga a la ventana: con él en el nombre entero, la ventana no bajaría de ~830 px
        self.setMinimumWidth(margen + medidas.horizontalAdvance(self.toolTip()[:4] + "…") + 2)
        if self.entera:
            self.setText(self.toolTip())
        else:
            self.setText(medidas.elidedText(self.toolTip(), Qt.ElideRight, max(0, self.width() - margen)))

    def resizeEvent(self, evento):
        super().resizeEvent(evento)
        self.ajustar()


MIME_COMANDO = "application/x-omnicad-comando"      # lo que arrastra el ⋮ de los menús (mas_comando.FiltroMas)
MIME_ORDEN = "application/x-omnicad-orden"          # un botón del grupo que se está reorganizando (P-421)


class _ZonaSoltar(QWidget):
    """Los botones grandes de un grupo: acepta una herramienta arrastrada desde un menú de la cinta (P-187) y, en modo
    reorganizar, un botón del mismo grupo (P-421). Ambos dicen en qué lugar de la fila se soltaron."""
    soltado = Signal(str, int)      # clave, lugar: viene de un menú
    movido = Signal(str, int)       # clave, lugar: es un botón del grupo

    def __init__(self):
        super().__init__()
        self.setAcceptDrops(True)
        self.setAttribute(Qt.WA_StyledBackground, True)      # `#zona_reorg` de temas.py: el borde del grupo que se reorganiza
        self.setMinimumWidth(24)      # con 0 botones igual hay dónde soltar
        self._marca = None

    def _lugar(self, x):
        """Cuántos botones visibles quedan a la izquierda de `x`: el lugar donde entra lo soltado."""
        botones = [b for b in self.findChildren(QToolButton, "boton_cinta") if not b.isHidden()]
        return sum(b.geometry().center().x() < x for b in botones)

    def _marcar(self, lugar):
        if lugar != self._marca:
            self._marca = lugar
            self.update()

    def dragEnterEvent(self, e):
        if e.mimeData().hasFormat(MIME_COMANDO) or e.mimeData().hasFormat(MIME_ORDEN):
            e.acceptProposedAction()

    def dragMoveEvent(self, e):
        if e.mimeData().hasFormat(MIME_ORDEN):
            self._marcar(self._lugar(e.position().x()))
        e.acceptProposedAction()

    def dragLeaveEvent(self, e):
        self._marcar(None)

    def dropEvent(self, e):
        datos, lugar = e.mimeData(), self._lugar(e.position().x())
        self._marcar(None)
        for mime, senal in ((MIME_COMANDO, self.soltado), (MIME_ORDEN, self.movido)):
            if datos.hasFormat(mime):
                senal.emit(bytes(datos.data(mime)).decode(), lugar)
                e.acceptProposedAction()

    def paintEvent(self, e):
        super().paintEvent(e)
        if self._marca is None:
            return
        botones = [b for b in self.findChildren(QToolButton, "boton_cinta") if not b.isHidden()]
        x = (botones[self._marca].geometry().left() - 1 if self._marca < len(botones)
             else botones[-1].geometry().right() + 1 if botones else 0)
        p = QPainter(self)
        p.fillRect(x - 1, 0, 3, self.height(), self.palette().highlight())


class _Arrastre(QObject):
    """P-421: en modo reorganizar los botones del grupo no ejecutan nada: se arrastran (o se mueven con ← →)."""

    def __init__(self, boton, clave, mover, al_terminar):
        super().__init__(boton)
        self.boton, self.clave, self.mover, self.al_terminar, self.origen = boton, clave, mover, al_terminar, None
        boton.installEventFilter(self)
        boton.setCursor(Qt.OpenHandCursor)
        boton.setFocusPolicy(Qt.StrongFocus)

    def eventFilter(self, _obj, e):
        tipo = e.type()
        if tipo == QEvent.MouseButtonPress and e.button() == Qt.LeftButton:
            self.origen = e.position().toPoint()
            return True
        if tipo == QEvent.MouseMove and self.origen is not None and e.buttons() & Qt.LeftButton:
            if (e.position().toPoint() - self.origen).manhattanLength() >= QApplication.startDragDistance():
                self.origen = None
                datos = QMimeData()
                datos.setData(MIME_ORDEN, self.clave.encode())
                arrastre = QDrag(self.boton)
                arrastre.setMimeData(datos)
                arrastre.setPixmap(self.boton.grab())
                arrastre.exec(Qt.MoveAction)
                self.al_terminar()      # recién ahora: rehacer la cinta con el arrastre andando borraría este botón
            return True
        if tipo == QEvent.MouseButtonRelease:
            self.origen = None
            return True
        if tipo == QEvent.KeyPress and e.key() in (Qt.Key_Left, Qt.Key_Right):
            self.mover(self.clave, -1 if e.key() == Qt.Key_Left else 1)
            return True
        return tipo in (QEvent.MouseButtonDblClick, QEvent.ContextMenu)


class _FilaMenu(QWidget):
    """Una fila del panel de grupo: dispara su acción (o abre su submenú); el ⋮ aparece al pasar el mouse y
    la fila se puede arrastrar hasta un grupo, como en el menú anterior (P-187)."""

    def __init__(self, cinta, panel, accion, clave, submenu=None):
        super().__init__(objectName="fila_menu_grupo")
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)   # la fila no se estira: el aire va al final de la columna
        self.cinta, self.panel, self.accion, self.clave, self.submenu = cinta, panel, accion, clave, submenu
        self._press = None
        lay = QHBoxLayout(self)
        lay.setContentsMargins(2, 1, 2, 1)
        lay.setSpacing(4)
        self.boton = QToolButton(objectName="boton_fila_menu")
        self.boton.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.boton.setIconSize(QSize(20, 20))
        self.boton.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        texto = accion.text()
        titulo, _, atajo = texto.partition("\t")
        if submenu is None:
            self.boton.setDefaultAction(accion)
            accion.triggered.connect(panel.hide)
            if not atajo and not accion.shortcut().isEmpty():
                atajo = accion.shortcut().toString(QKeySequence.NativeText)
        else:
            self.boton.setIcon(accion.icon())
            self.boton.setToolTip(accion.toolTip())
            self.boton.setEnabled(submenu.isEnabled())
            self.boton.clicked.connect(self._abrir_submenu)
        self.boton.setText(titulo)
        lay.addWidget(self.boton, 1)
        if atajo:
            lay.addWidget(QLabel(atajo, objectName="atajo_menu_grupo"))
        if submenu is not None:
            lay.addWidget(QLabel("▸", objectName="atajo_menu_grupo"))
        self.mas = QToolButton(text="⋮", objectName="mas_fila_grupo", toolTip="Más opciones de este comando")
        self.mas.setVisible(False)
        self.mas.clicked.connect(self._abrir_mas)
        if clave:
            lay.addWidget(self.mas)
        for w in (self, self.boton, self.mas):
            w.installEventFilter(self)

    def _filtro_mas(self):
        return getattr(self.cinta.window(), "_filtro_mas", None)   # self.window() sería el panel, no la ventana

    def _abrir_mas(self):
        fm = self._filtro_mas()
        if fm is None:
            return
        fm._origen = self.panel
        menu = fm.construir_menu(self.accion, self.panel)
        fm.menu_abierto = menu
        menu.aboutToHide.connect(self.panel.hide)
        menu.popup(self.mas.mapToGlobal(QPoint(self.mas.width(), self.mas.height())))

    def _abrir_submenu(self):
        cont = self.boton.rect()
        self.submenu.popup(self.boton.mapToGlobal(QPoint(cont.width(), 0)))

    def eventFilter(self, obj, e):
        tipo = e.type()
        if tipo == QEvent.Enter:
            self.mas.setVisible(bool(self.clave))
        elif tipo == QEvent.Leave and obj is self:
            self.mas.setVisible(False)
        elif obj is self.boton and tipo == QEvent.MouseButtonPress and e.button() == Qt.LeftButton:
            self._press = e.position().toPoint()
        elif obj is self.boton and tipo == QEvent.MouseMove and self._press is not None and e.buttons() & Qt.LeftButton:
            if self.clave and (e.position().toPoint() - self._press).manhattanLength() >= QApplication.startDragDistance():
                self._press = None
                clave, panel = self.clave, self.panel
                panel.hide()
                fm = self._filtro_mas()
                if fm is not None:
                    fm.arrastrar(panel, clave)            # el arrastre del menú anterior (P-187)
                return True
        return super().eventFilter(obj, e)


class _PanelMenuGrupo(QFrame):
    """UX-CINTA: el menú de un grupo como tarjeta flotante en dos columnas, separada por secciones
    (los `SEP` de los ítems), sin scroll. El `QMenu` del botón queda como modelo de acciones."""

    def __init__(self, cinta, boton, items, seccion):
        super().__init__(None, objectName="menu_grupo_flotante")
        self.setWindowFlags(Qt.Popup | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.boton_titulo_widget = boton      # atributo Python (no property de Qt: puede morir al reconstruir la cinta)
        self.cinta, self.seccion = cinta, seccion
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 6, 8, 6)
        lay.setSpacing(2)
        columnas = QHBoxLayout()
        columnas.setSpacing(10)
        lay.addLayout(columnas)
        cols = []
        for i in range(2):
            if i:
                sep_v = QFrame(objectName="sep_menu_grupo_v")   # división entre la lista izquierda y la derecha
                sep_v.setFixedWidth(1)
                columnas.addWidget(sep_v)
            col = QVBoxLayout()
            col.setContentsMargins(0, 0, 0, 0)
            col.setSpacing(1)
            columnas.addLayout(col, 1)
            cols.append(col)
        secciones, actual = [], []
        for it in items:
            if it == SEP:
                secciones.append(actual)
                actual = []
            else:
                actual.append(it)
        secciones.append(actual)
        secciones = [s for s in secciones if s]
        filas = [0, 0]
        for chunk in secciones:                 # cada sección a la columna más corta (equilibrio por filas)
            col = 0 if filas[0] <= filas[1] else 1
            if filas[col]:
                sep = QFrame(objectName="sep_menu_grupo")
                sep.setFixedHeight(1)
                cols[col].addWidget(sep)
                filas[col] += 1
            for it in chunk:
                cols[col].addWidget(self._fila(it))
            filas[col] += len(chunk)
        for col in cols:
            col.addStretch(1)                   # el aire que sobra va al final, no entre filas
        if seccion in cp.SECCIONES:
            sep = QFrame(objectName="sep_menu_grupo")
            sep.setFixedHeight(1)
            lay.addWidget(sep)
            reorg = QToolButton(objectName="boton_fila_menu", text="Reorganizar botones",
                                toolTip="Arrastrá los botones grandes de este grupo para cambiarles el orden.")
            reorg.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
            reorg.clicked.connect(lambda _=False: (self.hide(), cinta.reorganizar(seccion)))
            lay.addWidget(reorg)

    def _fila(self, it):
        if it[0] == "sub":
            sub = QMenu(self)
            sub.setToolTipsVisible(True)
            for s in it[2]:
                if s != SEP:
                    sub.addAction(self.cinta._item(s))
            sub.setEnabled(any(s[2] for s in it[2] if s != SEP))
            accion = self.cinta._accion((it[1], it[3]))
            if not it[2]:
                accion.setToolTip(deshabilitado.motivo_sin_comando(it[1], ""))
            fila = _FilaMenu(self.cinta, self, accion, None, submenu=sub)
            fila.boton.setProperty("submenu", sub)
            return fila
        accion = self.cinta._item(it)
        return _FilaMenu(self.cinta, self, accion, accion.property("clave"))

    def mostrar(self, boton):
        """Debajo del botón, alineado a su izquierda; si no entra, arriba; si no entra en ningún lado,
        pegado al borde inferior (el panel no se recorta: se ve entero)."""
        self.adjustSize()
        area = boton.screen().availableGeometry()
        alto = self.height()
        y_abajo = boton.mapToGlobal(QPoint(0, boton.height())).y()
        y_arriba = boton.mapToGlobal(QPoint(0, 0)).y() - alto
        abajo = area.bottom() + 1 - y_abajo
        arriba = boton.mapToGlobal(QPoint(0, 0)).y() - area.top()
        if alto <= abajo:
            y = y_abajo
        elif alto <= arriba:
            y = y_arriba
        else:                                    # no entra en ningún lado: pegado al borde inferior, entero
            y = max(area.top(), area.bottom() - alto + 1)
        x = max(area.left(), min(boton.mapToGlobal(QPoint(0, 0)).x(), area.right() - self.width() + 1))
        self.move(x, y)
        self.show()
        self.activateWindow()


class Cinta(QWidget):
    cambio_personal = Signal(dict)      # {«PESTAÑA/GRUPO»: [claves]} tras soltar una herramienta (la ventana lo guarda)
    aviso = Signal(str)
    """Barra de comandos con pestañas. `acciones`: dict clave → QAction de la ventana."""

    def __init__(self, acciones, parent=None, simple=False):
        super().__init__(parent)
        self.setObjectName("cinta")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.acciones = acciones
        self.no_disponibles = []          # acciones grisadas (para pruebas y para la ayuda)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 2, 8, 0)
        lay.setSpacing(10)

        self.espacio = QToolButton(objectName="espacio_trabajo", text="DISEÑO  ▾")
        self.espacio.setFixedSize(108, 62)
        self.espacio.setPopupMode(QToolButton.InstantPopup)
        self.espacio.setToolTip("<b>Espacio de trabajo</b><br>Cambia de pestaña según lo que vayas a hacer: "
                                "diseñar, dibujar planos, renderizar o animar.")
        menu = QMenu(self.espacio)
        self.acciones_espacio = {}
        AYUDAS = {"DISEÑO": "Modelado 3D: bocetos, operaciones y timeline.",
                  "DIBUJO": "Planos 2D con vistas, cotas y lista de piezas.",
                  "RENDERIZAR": "Render de la escena con materiales y entornos.",
                  "ANIMACIÓN": "Explosión y animación del ensamble."}
        for nombre in ESPACIOS:
            a = menu.addAction(nombre)
            self.acciones_espacio[nombre] = a
            a.setToolTip(f"<b>{nombre}</b><br>{AYUDAS.get(nombre, 'Espacio de trabajo.')}")
            if nombre == "DISEÑO":
                a.setCheckable(True)
                a.setChecked(True)
            else:
                a.setEnabled(False)     # la ventana habilita los espacios que existen (DIBUJO, RENDERIZAR…)
        menu.setToolTipsVisible(True)
        self.espacio.setMenu(menu)
        lay.addWidget(self.espacio, 0, Qt.AlignVCenter)

        derecha = QVBoxLayout()
        derecha.setSpacing(0)
        fila = self.fila_pestanas = QHBoxLayout()
        fila.setSpacing(6)
        self.pila = QStackedWidget()
        # Ancho «Ignored»: la ventana puede ser más angosta que la pestaña; ajustar_textos la compacta.
        self.pila.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.pestanas = []
        self._personal = {}               # P-164: «PESTAÑA/GRUPO» → botones elegidos en Preferencias › Cinta
        self._ocultas = set()             # P-394: herramientas que la persona ocultó
        self._movimiento = None           # P-421: (sección, clave, lugar) soltado, a aplicar cuando termina el arrastre
        self._reorg = None                # P-421: «PESTAÑA/GRUPO» que se está reorganizando desde su menú
        self._atajo_listo = QShortcut(QKeySequence(Qt.Key_Escape), self, self.terminar_reorganizar)
        self._atajo_listo.setEnabled(False)
        self.simple = simple              # UX-16: la cinta del modo simple muestra menos botones grandes
        self._paginas = [*PESTANAS, *CONTEXTUALES]       # (nombre, grupos) de cada página de la pila, en su orden
        for i, (nombre, grupos) in enumerate(PESTANAS):
            b = _Pestana(nombre)
            b.clicked.connect(lambda _=False, i=i: self.pila.setCurrentIndex(i))
            fila.addWidget(b, 1)
            self.pestanas.append(b)
            self.pila.addWidget(self._fila_grupos(self._efectivos(nombre, grupos), nombre))
        self.pestanas[0].setChecked(True)
        self.pila.currentChanged.connect(lambda _i: self.ajustar_textos())
        self.contextuales = {}
        for nombre, grupos in CONTEXTUALES:     # pestañas que aparecen solo en su entorno (BOCETO)
            b = _Pestana(nombre)
            indice = self.pila.count()
            b.clicked.connect(lambda _=False, i=indice: self.pila.setCurrentIndex(i))
            b.hide()
            fila.addWidget(b, 1)
            self.pila.addWidget(self._fila_grupos(self._efectivos(nombre, grupos), nombre))
            self.contextuales[nombre] = b
        fila.addStretch(1)
        derecha.addLayout(fila)
        derecha.addWidget(self.pila)
        lay.addLayout(derecha, 1)

    # ------------------------------------------------------------ construcción
    def _accion(self, ref):
        """`ref` es una clave de acción real o (texto, ícono) para un comando no disponible."""
        if isinstance(ref, str):
            return self.acciones[ref]
        texto, ico = ref
        a = QAction(icono(ico) if ico else icono(""), texto, self)
        a.setEnabled(False)
        a.setToolTip(f"<b>{texto}</b><br>" + deshabilitado.motivo_sin_comando(texto, f"No disponible en {NOMBRE_APP} {VERSION}."))
        self.no_disponibles.append(a)
        return a

    def _efectivos(self, pestana, grupos):
        """Los grupos de la pestaña con los botones que la persona eligió (P-164); «FAVORITAS» abre la pestaña SÓLIDO y
        no se ve mientras está vacía. Una clave que ya no existe se ignora."""
        salida = []
        favoritas = [c for c in self._personal.get(f"{FAVORITAS[0]}/{FAVORITAS[1]}", []) if c in self.acciones]
        if pestana == FAVORITAS[0] and favoritas:
            salida.append((FAVORITAS[1], favoritas, [_i(self.acciones[c].property("titulo") or c, c) for c in favoritas]))
        for titulo, rapidos, items in grupos:
            seccion = f"{pestana}/{titulo}"
            menus = [m for m in cp.menus_de_plugins().values() if m["seccion"] == seccion]
            en_menu = {t for m in menus for t in m["herramientas"]}      # SDK 1.38: van en su submenú, no sueltas
            if seccion == "UTILIDADES/COMPLEMENTOS":
                from ..sdk import COMANDOS_VISUALES
                rapidos = [c for c in cp.SECCIONES[seccion] if c in self.acciones]
                items = [_i(self.acciones[c].property("titulo"), c) for c in COMANDOS_VISUALES
                         if c in self.acciones and c not in en_menu] + items
            elegidos = self._personal.get(seccion)
            if elegidos is None and self.simple and seccion in cp.SECCIONES:
                elegidos = cp.de_modo(seccion, True)
            if elegidos is not None:
                rapidos = [c for c in elegidos if c in self.acciones]
            propias = [_i(self.acciones[c].property("titulo"), c) for c, (donde, _ctx) in cp.de_plugins().items()
                       if donde == seccion and c in self.acciones and c not in en_menu]
            for m in menus:
                if hijos := [_i(self.acciones[t].property("titulo"), t) for t in m["herramientas"] if t in self.acciones]:
                    propias.append(("sub", m["titulo"], hijos, None))
            if seccion == "BOCETO/CREAR":
                from ..sdk import BOCETOS
                propias += [_i(d.ETIQUETA, f"sk_{t}") for t, d in BOCETOS.items() if f"sk_{t}" in self.acciones]
            if propias:
                items = [*items, SEP, *propias]
            salida.append((titulo, rapidos, items))
        return [(t, [c for c in r if c not in self._ocultas], self._sin_ocultas(i)) for t, r, i in salida]

    def _sin_ocultas(self, items):
        """El menú de un grupo sin lo oculto: tampoco quedan submenús vacíos ni separadores de más."""
        if not self._ocultas:
            return items
        salida = []
        for it in items:
            if it == SEP:
                if salida and salida[-1] != SEP:
                    salida.append(it)
            elif it[0] == "sub":
                dentro = self._sin_ocultas(it[2])
                if dentro or not it[2]:
                    salida.append((it[0], it[1], dentro, *it[3:]))
            elif it[2] not in self._ocultas:
                salida.append(it)
        return salida[:-1] if salida and salida[-1] == SEP else salida

    def botones(self, seccion):
        """Las claves que la sección muestra ahora: las elegidas por la persona o las de fábrica del modo."""
        return list(self._personal.get(seccion, cp.de_modo(seccion, self.simple)))

    def personalizar(self, personal, simple=None, ocultas=None, todas=False):
        """Pone los botones elegidos en Preferencias › Cinta ({«PESTAÑA/GRUPO»: [claves]}); rehace solo las pestañas que
        cambiaron (todas si cambia el modo o lo oculto, o con `todas`: se recargó un plugin)."""
        antes, self._personal = self._personal, dict(personal)
        cambio_modo = simple is not None and simple != self.simple
        rehacer = todas or cambio_modo or ocultas is not None and ocultas != self._ocultas
        if ocultas is not None:
            self._ocultas = set(ocultas)
        if cambio_modo:
            self.simple = simple
        actual = self.pila.currentIndex()
        for i, (nombre, grupos) in enumerate(self._paginas):
            claves = {k for k in {**antes, **self._personal} if k.startswith(nombre + "/")}
            if not rehacer and all(antes.get(k) == self._personal.get(k) for k in claves):
                continue
            viejo = self.pila.widget(i)
            self.pila.insertWidget(i, self._fila_grupos(self._efectivos(nombre, grupos), nombre))
            self.pila.removeWidget(viejo)
            viejo.deleteLater()
        self.pila.setCurrentIndex(actual)
        self.ajustar_textos()

    def _fila_grupos(self, grupos, pestana=None):
        w = QWidget()
        h = QHBoxLayout(w)
        # Un poco de aire alrededor de la fila de grupos (auditoría P9: toda la cinta iba pegada, con
        # margen 0 en los cuatro lados) y separación mayor entre grupos, como la cinta de Fusion.
        h.setContentsMargins(4, 3, 4, 3)
        h.setSpacing(ESPACIO_GRUPOS)
        for n, (titulo, rapidos, items) in enumerate(grupos):
            h.addWidget(self._grupo(titulo, rapidos, items, pestana))
            h.addStretch(1)          # UX-CINTA: el aire se reparte entre grupos (la fila se adapta a todo el ancho)
            if titulo == "SELECCIONAR":
                self._asistente(h)
        if not any(g[0] == "SELECCIONAR" for g in grupos):
            self._asistente(h)
        return w

    @staticmethod
    def _separador(h):
        sep = QFrame(objectName="separador_grupo")
        sep.setFixedWidth(1)
        h.addWidget(sep)

    def _asistente(self, h):
        """Botón grande del Asistente IA (abre y cierra su panel), siempre a la derecha del grupo SELECCIONAR; la
        pestaña que no lo tiene (ADMINISTRAR) lo lleva al final."""
        h.addWidget(self._grupo(None, ["asistente"], []))
        h.addStretch(1)

    def anclar(self, pestana, titulo, clave, lugar=None):
        """Suelta `clave` como botón grande del grupo, en `lugar` (P-187, como «Pin to toolbar» de Fusion; sin lugar,
        al final); lo guarda la ventana."""
        seccion = f"{pestana}/{titulo}"
        if seccion not in cp.SECCIONES or clave not in self.acciones:
            return
        actual = self.botones(seccion)
        if clave in actual:
            self.aviso.emit("Ya está en la barra.")
        elif len(actual) >= cp.maximo(seccion):
            self.aviso.emit(f"La barra ya tiene {len(actual)} botones: quitá uno en Preferencias › Cinta.")
        else:
            self._guardar(seccion, [*actual[:lugar], clave, *actual[lugar:]] if lugar is not None else [*actual, clave])

    def _guardar(self, seccion, claves):
        nuevo = {**self._personal, seccion: claves}
        self.personalizar(nuevo)
        self.cambio_personal.emit(nuevo)

    # ------------------------------------------------------------ reorganizar desde el menú del grupo (P-421)
    def reorganizar(self, seccion):
        """Los botones del grupo se arrastran para cambiar su orden hasta «Listo» o Esc; guarda lo mismo que Preferencias › Cinta."""
        self._reorg = seccion
        self._atajo_listo.setEnabled(True)
        self.personalizar(self._personal, todas=True)
        self.aviso.emit("Arrastrá los botones para cambiar su orden. Al terminar, tocá Listo o Esc.")

    def terminar_reorganizar(self):
        if self._reorg is not None:
            self._reorg = None
            self._atajo_listo.setEnabled(False)
            self.personalizar(self._personal, todas=True)

    def _aplicar_movimiento(self):
        """Lo que se soltó en la zona, ya terminado el arrastre."""
        movimiento, self._movimiento = self._movimiento, None
        if movimiento:
            self._mover(*movimiento)

    def _mover(self, seccion, clave, lugar):
        """Pone `clave` en `lugar` de la fila de `seccion` (arrastrado, `lugar` cuenta los botones a su izquierda)."""
        claves = self.botones(seccion)
        if clave not in claves:
            return
        desde = claves.index(clave)
        claves.insert(lugar - (lugar > desde), claves.pop(desde))
        if claves != self.botones(seccion):
            self._guardar(seccion, claves)

    def _mover_uno(self, seccion, clave, paso):
        """Con el teclado: ← y → mueven el botón enfocado un lugar."""
        claves = self.botones(seccion)
        if clave in claves and 0 <= claves.index(clave) + paso < len(claves):
            self._mover(seccion, clave, claves.index(clave) + (2 if paso > 0 else -1))
            for b in self.findChildren(QToolButton, "boton_cinta"):
                if b.property("clave") == clave and not b.isHidden():
                    b.setFocus()

    def _grupo(self, titulo, rapidos, items, pestana=None):
        w = QWidget(objectName="grupo_cinta")       # UX-CINTA: cada grupo es su tarjeta flotante
        w.setAttribute(Qt.WA_StyledBackground, True)
        if titulo is None:
            w.setProperty("destacado", True)        # el Asistente va destacado, como en la referencia
        v = QVBoxLayout(w)
        v.setContentsMargins(3, 3, 3, 1)
        v.setSpacing(0)
        zona = _ZonaSoltar()
        seccion = f"{pestana}/{titulo}" if pestana and titulo else None
        reorganizando = seccion is not None and seccion == self._reorg
        if seccion:
            zona.soltado.connect(lambda clave, lugar: self.anclar(pestana, titulo, clave, lugar))
            zona.movido.connect(lambda clave, lugar: setattr(self, "_movimiento", (seccion, clave, lugar)))
        botones = QHBoxLayout(zona)
        botones.setContentsMargins(0, 0, 0, 0)
        botones.setSpacing(2)
        for ref in rapidos:
            a = self._accion(ref)
            a.setIconText(etiqueta_boton(a.text()))     # solo lo usan los botones con texto; los menús usan text()
            b = QToolButton(objectName="boton_cinta")
            b.setDefaultAction(a)
            b.setIconSize(QSize(28, 28))
            b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)     # el ancho lo pone ajustar_textos, ya con la fuente del tema
            if reorganizando and isinstance(ref, str):
                b.setProperty("clave", ref)
                _Arrastre(b, ref, lambda clave, paso: self._mover_uno(seccion, clave, paso), self._aplicar_movimiento)
            botones.addWidget(b)
        v.addWidget(zona)
        t = QToolButton(objectName="titulo_grupo", text=f"{titulo} ▾" if titulo else " ")
        if reorganizando:
            zona.setObjectName("zona_reorg")
            t = QToolButton(objectName="listo_reorg", text="Listo")
            t.setToolTip("Terminar de reorganizar (Esc)")
            t.clicked.connect(self.terminar_reorganizar)
        elif titulo:
            t.setToolTip(titulo)
            t.setProperty("seccion_cinta", f"{pestana}/{titulo}")
            t.setProperty("titulo_completo", t.text())      # B-533: `ajustar_textos` lo pone entero o solo «▾», nunca recortado
            # sin PopupMode: la cara emite clicked (abre el panel); el menú queda solo como modelo de acciones
            menu = self._menu(items, t)
            if seccion in cp.SECCIONES:
                menu.addSeparator()
                menu.addAction("Reorganizar botones", lambda: self.reorganizar(seccion)).setToolTip(
                    "Arrastrá los botones grandes de este grupo para cambiarles el orden.")
            t.setMenu(menu)
            t.clicked.connect(lambda _=False: _PanelMenuGrupo(self, t, items, seccion).mostrar(t))
        else:
            t.setEnabled(False)         # sin título (botón del Asistente): fila vacía para quedar a la altura de sus vecinos
        v.addWidget(t, 0, Qt.AlignHCenter)
        return w

    def _menu(self, items, padre):
        m = _MenuGrupo(padre)
        m.setToolTipsVisible(True)
        for it in items:
            if it == SEP:
                m.addSeparator()
            elif it[0] == "sub":
                sub = m.addMenu(icono(it[3]), it[1]) if it[3] else m.addMenu(it[1])
                sub.setToolTipsVisible(True)
                if not it[2]:
                    sub.menuAction().setToolTip(deshabilitado.motivo_sin_comando(it[1], ""))
                for s in it[2]:
                    sub.addAction(self._item(s))
                # habilitado si tiene algún comando real (las acciones del boceto se activan después)
                sub.setEnabled(any(s[2] for s in it[2] if s != SEP))
            else:
                m.addAction(self._item(it))
        return m

    def _item(self, it):
        _, texto, clave, atajo, ico = it
        if clave:
            return self.acciones[clave]
        a = self._accion((texto, ico))
        if atajo:
            a.setText(f"{texto}\t{atajo}")    # el atajo se muestra como en Fusion pero NO se registra
        return a

    # ------------------------------------------------------------ texto bajo los íconos
    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._ajustar_pestanas()
        self.ajustar_textos()

    def showEvent(self, e):
        super().showEvent(e)
        self._ajustar_pestanas()
        self.ajustar_textos()

    def _ajustar_pestanas(self):
        """B-535: que cada nombre de pestaña se lea entero. Si no entran con el relleno de siempre, el relleno se achica
        (propiedad `compacta` del tema); solo si ni así entran, cada una recorta el final de su nombre."""
        visibles = [b for b in self.pestanas + list(self.contextuales.values()) if not b.isHidden()]
        libre = self.pila.width() - 6 * max(0, len(visibles) - 1)       # 6: separación de la fila de pestañas
        for compacta in (False, True):
            for b in visibles:
                if b.property("compacta") != compacta:
                    b.setProperty("compacta", compacta)
                    b.style().unpolish(b)
                    b.style().polish(b)
            entran = sum(b.ancho_entero() for b in visibles) <= libre
            if entran:
                break
        for b in visibles:
            b.entera = entran
            self.fila_pestanas.setStretchFactor(b, b.ancho_entero())   # cada una recibe lo que necesita su nombre
            b.ajustar()

    def ajustar_textos(self):
        """Con la pestaña visible, elige el modo más completo que entra en el ancho de la cinta: botones con texto
        bajo el ícono; si no, solo ícono; si tampoco, un botón por grupo y el resto en el menú de su título.
        B-495: el ancho de cada modo se mide en cada ajuste sumando los grupos (el `sizeHint` de la página queda
        en caché y no cambia con el estilo de los botones, y el mínimo de un grupo ya compactado falseaba la medida)."""
        pagina = self.pila.currentWidget()
        botones = pagina.findChildren(QToolButton, "boton_cinta") if pagina is not None and self.isVisible() else []
        if not botones:
            return
        grupos = {b.parentWidget() for b in botones}
        titulos = [x for x in pagina.findChildren(QToolButton, "titulo_grupo") if x.property("titulo_completo")]
        for x in titulos:               # se mide con el nombre entero; el recorte (más abajo) se decide con el ancho final
            x.setText(x.property("titulo_completo"))

        def ancho_pagina():
            self._invalidar(pagina)
            lay = pagina.layout()
            m = lay.contentsMargins()
            return (m.left() + m.right() + lay.spacing() * max(0, lay.count() - 1) + HOLGURA_CINTA
                    + sum((it.widget() or it).sizeHint().width() for it in map(lay.itemAt, range(lay.count()))))

        def preparar(con_texto):
            for grupo in grupos:
                grupo.setMinimumWidth(0)
                for b in grupo.findChildren(QToolButton, "boton_cinta"):
                    self._estilo_boton(b, con_texto)
                    b.show()
            return ancho_pagina()

        disponible = self.pila.width()
        if preparar(True) <= disponible or preparar(False) <= disponible:
            self._titulos_enteros(pagina, titulos)
            return
        # Ni solo con íconos entra: se compactan (un botón y el resto en el menú del título) de a un grupo. Cada vuelta
        # elige el grupo más angosto que alcanza para entrar; si ninguno solo alcanza, el más ancho, y sigue.
        # B-495b: aquí se mide con el layout real (`totalSizeHint`), porque con la suma sola los botones se superponían.
        def entra():
            return max(ancho_pagina(), pagina.layout().totalSizeHint().width()) <= disponible

        def compactar(grupo, si):
            if si and grupo.objectName() == "zona_reorg":
                return      # P-421: el grupo que se reorganiza muestra todos sus botones
            for b in grupo.findChildren(QToolButton, "boton_cinta")[1:]:
                b.setVisible(not si)

        pendientes = sorted(grupos, key=lambda g: -g.sizeHint().width())
        primero = pagina.layout().itemAt(0).widget().findChild(QToolButton, "boton_cinta")
        primero = None if primero is None else primero.parentWidget()      # el primer grupo (Crear) se compacta el último
        while pendientes and not entra():
            for grupo in sorted(reversed(pendientes), key=lambda g: g is primero):      # del más angosto al más ancho
                compactar(grupo, True)
                if entra():
                    pendientes.remove(grupo)
                    break
                compactar(grupo, False)
            else:
                compactar(pendientes.pop(0), True)      # ninguno solo alcanza: el más ancho
        for grupo in grupos:        # ni así: el título puede quedar más angosto que su ícono
            grupo.setMinimumWidth(grupo.layout().itemAt(0).minimumSize().width() + 4)
        self._titulos_enteros(pagina, titulos)

    @staticmethod
    def _titulos_enteros(pagina, titulos):
        """B-533: un título que no entra en el ancho de su grupo se queda en «▾» (el nombre entero va en el tooltip); nunca
        un nombre partido al medio («INSP…AR»), que no se entiende."""
        pagina.layout().activate()
        for x in titulos:
            ancho = x.parentWidget().width()
            if x.fontMetrics().horizontalAdvance(x.property("titulo_completo")) + 14 > ancho:
                x.setText("▾")

    @staticmethod
    def _invalidar(pagina):
        for lay in pagina.findChildren(QLayout) + [pagina.layout()]:
            lay.invalidate()
            if lay.parentWidget() is not None:
                lay.parentWidget().updateGeometry()     # B-742: borra el tamaño en caché del grupo y de su zona de botones

    @staticmethod
    def _estilo_boton(b, con_texto):
        # El ancho lo fija el renglón más largo: el sizeHint de QToolButton con texto bajo el ícono sale mucho más
        # ancho que el texto (medido: 77 px para «Extruir», que ocupa 33) y la cinta no entraba en 1586 px.
        if con_texto:
            renglones = b.text().split("\n")
            b.setFixedWidth(max(ANCHO_SOLO_ICONO + 10, max(b.fontMetrics().horizontalAdvance(r) for r in renglones) + 14))
            b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
        else:
            b.setFixedWidth(ANCHO_SOLO_ICONO)
            b.setToolButtonStyle(Qt.ToolButtonIconOnly)

    def pestana_actual(self):
        todas = [n for n, _ in PESTANAS] + [n for n, _ in CONTEXTUALES]
        return todas[self.pila.currentIndex()]

    def mostrar_contextual(self, nombre):
        b = self.contextuales[nombre]
        b.show()
        self._ajustar_pestanas()
        b.click()

    def ocultar_contextual(self, nombre):
        b = self.contextuales[nombre]
        if b.isChecked():
            self.pestanas[0].click()
        b.hide()
        self._ajustar_pestanas()
