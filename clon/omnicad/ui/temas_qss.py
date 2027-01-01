# -*- coding: utf-8 -*-
"""Hoja de estilo de la app: la plantilla QSS y su generación desde los tokens del tema.

Separado de `temas.py` (datos de temas, contraste y estado activo) para que ese archivo no crezca sin techo:
acá vive solo la plantilla y `generar_qss`. `temas.py` re-exporta estos nombres, así que quien llamaba a
`temas.generar_qss` o `temas.PLANTILLA_QSS` no cambia. `rgb_f`/`normalizar_color` y los radios se leen de
`temas` al generar (importación diferida por atributo, sin ciclo al importar).
"""
import re
from string import Template

from . import temas


# ---------------------------------------------------------------- hoja de estilo
# Tipografía base: la fuente y el porcentaje de la interfaz (Preferencias › Apariencia). El 9pt de siempre es el 100 %.
TIPOGRAFIA_DEFECTO = {"fuente": "Segoe UI", "tamano_pct": 100, "fuente_cotas": "", "tamano_cotas_pct": 0}
# Cada tamaño de letra de la plantilla con su valor al 100 %; el porcentaje lo escala.
_TAMANOS_QSS = {"fs9": (9, "pt"), "fs8": (8, "pt"), "px10": (10, "px"), "px11": (11, "px"),
                "px13": (13, "px"), "px14": (14, "px"), "fs11": (11, "pt"), "fs14": (14, "pt")}
PLANTILLA_QSS = Template("""
* { font-family: "$fuente"; font-size: $fs9; color: $texto; }
*:disabled { color: $texto_inactivo; }
QMainWindow, #barra_app, #cinta, #barra_timeline { background: $fondo; }
QToolTip { background: $tooltip_fondo; color: $tooltip_texto; border: 0; padding: 6px 8px; }

QMenu { background: $menu_fondo; border: 1px solid $menu_borde; padding: 2px 0; }
QMenu::item { padding: 4px 28px 4px 26px; }
QMenu::item:selected { background: $menu_hover; }
QMenu::item:disabled { color: $texto_inactivo; }
QMenu::separator { height: 1px; background: $menu_separador; margin: 2px 4px; }
QMenu::icon { padding-left: 4px; }
QMenu::right-arrow { width: 8px; height: 8px; }

QToolButton { border: 1px solid transparent; border-radius: 6px; background: transparent; padding: 1px; }
QLineEdit, QComboBox { border-radius: 6px; }
QDialogButtonBox { button-layout: 3; }
QPushButton { border-radius: 6px; background: $entrada; border: 1px solid $borde; color: $texto; padding: 4px 12px; }
QPushButton:hover { background: $hover; border-color: $hover_borde; }
QPushButton:pressed { background: $seleccion; }
QPushButton:disabled { color: $texto_inactivo; border-color: $borde_suave; background: transparent; }
QLineEdit:focus, QComboBox:focus, QPushButton:focus { border-color: $acento; }
QGroupBox { border-radius: 8px; }
QListWidget, QTreeWidget { border-radius: 8px; }
QToolButton:hover { background: $hover; border-color: $hover_borde; }
QToolButton:checked { background: $activo; border-color: $activo_borde; }
QToolButton::menu-indicator { image: none; width: 0; }
QCheckBox { spacing: 6px; }
QCheckBox::indicator { width: 14px; height: 14px; border: 1px solid $borde; border-radius: 3px; background: $entrada; }
QCheckBox::indicator:checked { background: $acento; border-color: $acento; }
QCheckBox::indicator:focus { border-color: $acento; }
QCheckBox::indicator:disabled { border-color: $borde_suave; background: transparent; }
QProgressBar { background: $entrada; border: 1px solid $borde; border-radius: 6px; }
QProgressBar::chunk { background: $acento; border-radius: 5px; }

QScrollBar:vertical { background: transparent; width: 12px; margin: 0; }
QScrollBar:horizontal { background: transparent; height: 12px; margin: 0; }
QScrollBar::handle:vertical { background: $texto_inactivo; min-height: 24px; border-radius: 4px; margin: 2px; }
QScrollBar::handle:horizontal { background: $texto_inactivo; min-width: 24px; border-radius: 4px; margin: 2px; }
QScrollBar::handle:hover { background: $texto_tenue; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; border: 0; background: transparent; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }

#cinta { background: $panel_cabecera; border: 1px solid $borde; border-radius: ${radio_grande}px; margin: 8px 10px 4px 10px; }
#grupo_cinta { background: ${flotante_40}; border: 1px solid $borde_suave; border-radius: 10px; }
#grupo_cinta[destacado="true"] { border-color: $acento; background: $seleccion; }
#menu_grupo_flotante { background: $flotante; border: 1px solid $borde; border-radius: 10px; }
#boton_fila_menu { text-align: left; padding: 4px 8px; border-radius: 6px; border: 0; background: transparent; }
#boton_fila_menu:hover { background: $hover; }
#boton_fila_menu:pressed { background: $seleccion; }
#boton_fila_menu:disabled { color: $texto_tenue; }   /* LOOP V1: texto_inactivo sobre flotante daba 4,32:1 (< 4,5) */
#boton_cinta:pressed { background: $seleccion; }
#atajo_menu_grupo { color: $texto_tenue; }
#mas_fila_grupo { border-radius: 4px; padding: 0 5px; }
#sep_menu_grupo { background: $borde; margin: 8px 6px; }
#sep_menu_grupo_v { background: $borde; margin: 2px 0; }
#pestana { border: 1px solid transparent; border-bottom: 2px solid transparent; border-radius: 8px; padding: 4px 14px 3px 14px;
           font-size: $fs9; letter-spacing: 0.3px; }
#pestana[compacta="true"] { padding: 4px 5px 3px 5px; }      /* B-535: ventana angosta, nombres enteros */
#pestana:hover { background: $hover; border-color: $hover_borde; border-bottom: 2px solid $borde; }
#pestana:checked { background: $seleccion; border: 1px solid $seleccion_borde; border-bottom: 2px solid $acento; }
#titulo_grupo { font-size: $fs8; padding: 0 6px; border-radius: 0; }
#titulo_grupo[apretado="true"] { padding: 0 1px; }
#boton_cinta { font-size: $fs8; padding: 3px 4px 1px 4px; border-radius: 4px; }
#listo_reorg { font-size: $fs8; padding: 0 10px; border-radius: 4px; border: 1px solid $boton_primario;
               background: $boton_primario; color: $boton_primario_texto; }      /* P-421: termina de reorganizar */
#listo_reorg:hover { background: $boton_primario_hover; }
#zona_reorg { border: 1px dashed $acento; border-radius: 4px; }
#espacio_trabajo { border: 1px solid $boton_primario; border-radius: 10px; background: $boton_primario;
                   color: $boton_primario_texto; font-size: $fs9; font-weight: 600; padding: 0 14px; }
#espacio_trabajo:hover { background: $boton_primario_hover; }  /* relleno con el acento, como en docs/diseno/ */
#caja_herramientas { background: $flotante; border: 1px solid $borde; border-radius: 6px; }
#controles_vista { background: $flotante; border: 1px solid $borde; border-radius: 6px; }
#tira_sugerencias, #barras_plugins { background: $flotante; border: 1px solid $borde; border-radius: 6px; }
#tira_sugerencias QToolButton, #barras_plugins QToolButton { padding: 3px 8px; }
#menu_cubo { background: $fondo; border: 1px solid $borde; border-radius: ${radio_grande}px; }
#menu_cubo QToolButton { background: transparent; color: $texto; border: 1px solid transparent;
    border-radius: ${radio_mediano}px; min-width: 60px; padding: 5px; font-size: $fs9; }
#menu_cubo QToolButton:hover { background: $hover; }
#menu_cubo QToolButton:checked { background: $seleccion; border-color: $acento; }
#menu_cubo QToolButton:disabled { color: $texto_tenue; background: transparent; }
#tarjeta_cubo { background: $flotante; border: 1px solid $borde; border-radius: ${radio_grande}px; }
#tarjeta_cubo QLabel { font-size: $px13; }
#tarjeta_cubo QLabel#pista_cubo, #tarjeta_cubo QLabel#tecla_cubo { color: $texto_tenue; }
#tarjeta_cubo QLabel#tecla_cubo { background: $hover; border-radius: ${radio_mediano}px; padding: 1px 6px; }
#tarjeta_cubo QPushButton { background: $hover; color: $texto; border: 1px solid transparent; font-size: $px13;
    border-radius: ${radio_mediano}px; padding: 4px 10px; min-width: 0; }
#tarjeta_cubo QPushButton#chip_cubo { border-radius: ${radio_grande}px; }
#tarjeta_cubo QPushButton:hover { background: $seleccion; }
#tarjeta_cubo QPushButton#chip_cubo:checked { background: $seleccion; border-color: $acento; }
#tarjeta_cubo QSlider { min-width: 150px; }
#tarjeta_cubo QSlider::groove:horizontal { height: 6px; background: $entrada; border-radius: 3px; }
#tarjeta_cubo QSlider::sub-page:horizontal { background: $acento; border-radius: 3px; }
#tarjeta_cubo QSlider::handle:horizontal { width: 14px; margin: -4px 0; background: $acento; border-radius: 7px; }
#titulo_caja { font-size: $fs8; letter-spacing: 0.4px; color: $texto_tenue; }
#atajos_caja, #simples_caja, #resultados_caja { background: transparent; border: 0; }
#atajos_caja::item, #simples_caja::item { border-radius: 4px; padding: 2px; }
#atajos_caja::item:hover, #simples_caja::item:hover { background: $hover; }
#atajos_caja::item:selected, #simples_caja::item:selected { background: transparent; color: $texto; }
#resultados_caja::item { border-radius: 3px; }
#resultados_caja::item:selected { background: $menu_hover; }
#vacio_caja, #atajo_teclado { color: $texto_tenue; }
#chinche:checked { background: $activo; border-color: $activo_borde; }

/* P-255: pestañas de documento. Contraste de cada par: pestanas_documentos.PARES_CONTRASTE (test por tema). */
QTabBar#pestanas_docs { background: transparent; }
QTabBar#pestanas_docs::tab { background: transparent; color: $texto_tenue; border: 0; border-bottom: 2px solid transparent;
                             padding: 0 6px; margin-right: 1px; min-width: 24px; }
QTabBar#pestanas_docs::tab:hover { background: $hover; color: $texto; }
QTabBar#pestanas_docs::tab:selected { background: $entrada; color: $texto; border-bottom-color: $acento; }
QTabBar#pestanas_docs::tab:disabled { color: $texto_inactivo; }
#punto_sin_guardar { background: transparent; border: 0; }
#punto_sin_guardar[visible_punto="true"] { background: $acento; border: 1px solid $texto_tenue; border-radius: 4px; }
#cerrar_pestana { padding: 0 3px; color: $texto_tenue; }
#cerrar_pestana:hover { color: $texto; }
#pestana_mas { padding: 0 6px; font-size: $fs9; }

#panel_datos { background: $panel; }
#panel_datos QListWidget { background: $panel; border: 0; }
#panel_datos QListWidget::item { background: $tarjeta; border: 1px solid $borde_suave; margin: 4px 8px; }
#panel_datos QListWidget::item:selected { background: $seleccion; border-color: $seleccion_borde; }
#panel_datos #miniatura { background: $entrada; }

#barra_asistente { background: $panel_cabecera; border-bottom: 1px solid $borde; border-top-left-radius: ${radio_grande}px; border-top-right-radius: ${radio_grande}px; }
#barra_asistente QToolButton { padding: 3px 6px; }
#cuerpo_asistente { background: $panel; border: 1px solid $borde; border-bottom-left-radius: ${radio_grande}px; border-bottom-right-radius: ${radio_grande}px; }
#cuerpo_asistente QScrollArea, #cuerpo_asistente QScrollArea > QWidget > QWidget { background: transparent; }
#ia_asistente { border-bottom: 1px solid $borde; padding-bottom: 6px; }
#cuerpo_asistente QComboBox { border: 1px solid $borde; border-radius: ${radio_mediano}px; background: $entrada; padding: 3px 8px; }
#campo_asistente, #campo_clave { border: 1px solid $borde; border-radius: ${radio_mediano}px; background: $entrada; }
#campo_asistente:focus, #campo_clave:focus { border-color: $acento; }
#campo_clave { padding: 5px 8px; }
#chip_asistente { border-radius: ${radio_mediano}px; padding: 3px 10px; }
#chip_asistente:checked { background: $activo; border-color: $acento; }
#mensaje_ia { background: $entrada; border: 1px solid $borde_suave; border-radius: 10px; padding: 7px 9px; margin-right: 24px; }
#mensaje_usuario { background: $activo; border-radius: 10px; padding: 7px 9px; margin-left: 48px; }
#sugerencia_asistente { border-radius: ${radio_mediano}px; }
#tarjeta_ia { background: $tarjeta; border: 1px solid $borde; border-radius: 10px; }
#fila_ia { border-top: 1px solid $borde_suave; padding-top: 4px; }
#linea_asistente { background: $borde; }

#navegador { background: $panel; border: 1px solid $borde; border-radius: ${radio_grande}px; }
#cabecera_navegador { background: $panel_cabecera; border: 0; border-bottom: 1px solid $borde;
                     border-top-left-radius: ${radio_grande}px; border-top-right-radius: ${radio_grande}px; }
#filtro_navegador { border-radius: 6px; margin: 2px 6px 0 6px; }
#cabecera_navegador QLabel { font-size: $fs8; letter-spacing: 0.3px; }
#arbol_navegador { background: transparent; border: 0; border-bottom-left-radius: ${radio_grande}px;
                    border-bottom-right-radius: ${radio_grande}px; }

#barra_navegacion { background: $fondo; border: 1px solid $borde; border-radius: ${radio_grande}px; }
#barra_navegacion QToolButton { padding: 2px; }
#separador_barra { background: $borde; }

/* Mover fácil: los botones y el número junto al asa. */
#barra_facil { background: $flotante; border: 1px solid $borde; border-radius: ${radio_grande}px; }
#barra_facil QToolButton { background: $boton; color: $texto; border: 1px solid $borde; border-radius: ${radio_mediano}px;
                           padding: 6px 7px; }
#barra_facil QToolButton:hover { background: $hover; border-color: $hover_borde; }
#barra_facil QToolButton:checked { background: $seleccion; border-color: $acento; }
#barra_facil QToolButton:disabled { color: $texto_inactivo; }
#barra_facil QToolButton#boton_que { background: $boton_primario; color: $boton_primario_texto; font-weight: 600; }
#barra_facil QToolButton#boton_que:hover { background: $boton_primario_hover; }
#barra_facil QToolButton#boton_juntar:checked { background: $boton_primario; color: $boton_primario_texto; }
#numero_facil { background: $flotante; color: $texto; border: 2px solid $aviso; border-radius: ${radio_mediano}px;
                font-weight: 600; padding: 2px 6px; selection-background-color: $boton_primario;
                selection-color: $boton_primario_texto; }
#boton_otro_eje { background: $flotante; color: $texto; border: 1px solid $aviso; border-radius: ${radio_mediano}px;
                  padding: 2px 8px; font-weight: 600; }
#boton_apoyar_aviso { background: $boton_primario; color: $boton_primario_texto; border: 0;
                      border-radius: ${radio_mediano}px; padding: 2px 10px; font-weight: 600; }
#boton_otro_eje:hover { background: $hover; }
#boton_apoyar_aviso:hover { background: $boton_primario_hover; }

/* P-672: barra de vista, sus tres tarjetas y el cartel de la herramienta activa (muestra aprobada). */
#barra_vista { background: $flotante; border: 1px solid $borde; border-radius: ${radio_grande}px; }
#barra_vista QToolButton { background: transparent; color: $texto; border: 1px solid transparent;
                           border-radius: ${radio_mediano}px; padding: 5px 1px 3px 1px; font-size: $px13; }
#barra_vista QToolButton:hover { background: $hover; border-color: $hover_borde; }
#barra_vista QToolButton:checked { background: $seleccion; border-color: $acento; }
#barra_vista QToolButton::menu-indicator { image: none; width: 0; }
#separador_vista { background: $borde; border: 0; min-width: 1px; max-width: 1px; }
#cartel_vista { background: $flotante; border: 1px solid $borde; border-radius: ${radio_grande}px; }
#cartel_vista QLabel { font-size: $px14; }
#cartel_vista #tecla_cartel { background: $boton; border-radius: ${radio_chico}px; padding: 1px 6px; }
QMenu#menu_vista { background: transparent; border: 0; padding: 0; }
#tarjeta_vista { background: $flotante; border: 1px solid $borde; border-radius: ${radio_grande}px; }
#tarjeta_vista QLabel, #tarjeta_vista QCheckBox { background: transparent; }
#titulo_vista { font-weight: 600; font-size: $px14; }
#subtitulo_vista { color: $texto_tenue; font-weight: 600; margin-top: 4px; }
#pista_fila { color: $texto_tenue; }
#tarjeta_vista #fila_vista QLabel, #tarjeta_vista QCheckBox { font-size: $px14; }
#tarjeta_vista QCheckBox { padding: 4px 2px; spacing: 10px; }
#tarjeta_vista #ficha_vista, #tarjeta_vista #chip_vista, #tarjeta_vista #valor_vista { background: $boton; color: $texto; border: 2px solid transparent; }
#tarjeta_vista #ficha_vista { border-radius: ${radio_mediano}px; padding: 6px 4px 4px 4px; }
#tarjeta_vista #chip_vista { border-radius: ${radio_grande}px; padding: 2px 10px; min-height: 20px; }
#tarjeta_vista #valor_vista { border-radius: ${radio_mediano}px; padding: 2px 10px; }
#tarjeta_vista #ficha_vista:hover, #tarjeta_vista #chip_vista:hover, #tarjeta_vista #valor_vista:hover { background: $hover; }
#tarjeta_vista #ficha_vista:checked, #tarjeta_vista #chip_vista:checked { border-color: $acento; }
#tarjeta_vista #valor_vista::menu-indicator { image: none; width: 0; }
#fila_vista { background: transparent; border: 1px solid transparent; border-radius: ${radio_mediano}px;
              padding: 0; text-align: left; }
#fila_vista:hover, #fila_vista:focus { background: $hover; border-color: $hover_borde; }
#fila_vista:checked { background: $seleccion; border-color: $acento; }

#barra_boceto { background: $fondo; border: 1px solid $borde; border-radius: ${radio_grande}px; }
#barra_boceto QToolButton { background: transparent; color: $texto; border: 1px solid transparent;
                            border-radius: 6px; padding: 1px 3px; }
#barra_boceto QToolButton[tamano="chica"] { font-size: $fs8; }
#barra_boceto QToolButton[tamano="grande"] { font-size: $fs11; }
#barra_boceto QToolButton:hover { background: $hover; border-color: $hover_borde; }
#barra_boceto QToolButton:focus { border-color: $hover_borde; }
#barra_boceto QToolButton:checked { background: $seleccion; border-color: $acento; }
#barra_boceto QToolButton:disabled { color: $texto_tenue; }
#solapa_boceto { background: $fondo; color: $texto; border: 1px solid $acento; border-radius: 6px; padding: 1px 12px; }
#solapa_boceto:hover, #solapa_boceto:focus { background: $hover; }

#barra_timeline QListWidget { background: transparent; border: 0; }
#barra_timeline QListWidget QScrollBar:horizontal { height: 4px; }
#barra_timeline QListWidget QScrollBar::handle:horizontal { margin: 0; border-radius: 2px; }
#barra_timeline QListWidget::item { border-radius: 2px; }
#barra_timeline QListWidget::item:selected { background: $seleccion; }
#estado_timeline { color: $texto_tenue; }
#aviso_franja { background: $fondo; color: $texto; border: 1px solid $borde; border-radius: 6px; padding: 0 8px; }
#selector_unidades { color: $texto; background: $entrada; border: 1px solid $borde; padding: 2px 8px; border-radius: 4px; }
#selector_unidades:hover { background: $hover; border-color: $hover_borde; }

#contenedor_arbol_preferencias { background: $panel; border: 1px solid $borde; border-radius: 10px; }
#arbol_preferencias { background: transparent; border: 0; }
#buscar_preferencias { margin: 0 0 4px 0; }
#contenido_preferencias { background: $panel; border: 1px solid $borde; border-radius: ${radio_grande}px; }
#pie_preferencias { border-top: 1px solid $borde_suave; margin-top: 6px; }
#dlg_preferencias QTreeWidget::item { padding: 4px 2px; }
#dlg_preferencias QTreeWidget::item:selected { background: $seleccion; color: $seleccion_texto; }
#cabecera_pref { border: 1px solid $borde; background: $flotante; padding: 3px; }
#pagina_pref { border: 1px solid $borde; background: $flotante; }
#boton_secundario { background: $entrada; border: 1px solid $borde; color: $texto; border-radius: 6px;
                     padding: 5px 14px; }
#boton_secundario:hover { background: $hover; border-color: $hover_borde; }
#boton_secundario:disabled { color: $texto_inactivo; border-color: $borde_suave; background: transparent; }
#boton_primario { background: $boton_primario; color: $boton_primario_texto; border: 1px solid $boton_primario;
                  padding: 4px 14px; }
#boton_primario:hover { background: $boton_primario_hover; }
#boton_primario:disabled { background: $flotante_cabecera; color: $texto_tenue; border: 1px dashed $borde_suave; }

#panel_comando { background: $flotante; border: 1px solid $borde; border-radius: ${radio_mediano}px; }
#cabecera_comando { background: $flotante_cabecera; border-bottom: 1px solid $borde_suave; }
#titulo_comando { font-weight: 600; letter-spacing: 0.3px; }
#icono_cmd { background: $seleccion; border-radius: 6px; }
#pie_comando { color: $texto_tenue; padding: 3px 8px 5px 8px; }
#banner_simple { background: $flotante_cabecera; border-radius: ${radio_mediano}px; margin: 4px 8px 0 8px; }
#panel_comando QLabel#etiqueta_cmd { color: $texto; }
#seleccion_cmd { text-align: left; padding: 5px 8px; border: 1px solid $borde; background: $entrada; border-radius: 6px; }
#seleccion_cmd[activa="true"] { border: 1px solid $acento; background: $activo; color: $texto; }
#seleccion_cmd[lleno="true"] { color: $texto; }
#seleccion_cmd[error_aspecto="true"] { border-color: $error; }
#muestras_aspecto::item { border: 2px solid transparent; border-radius: 6px; }
#muestras_aspecto::item:selected { background: transparent; border-color: $seleccion_borde; }
#chips_aspecto::tab { background: $entrada; border: 1px solid $borde; border-radius: 4px; padding: 4px 6px; margin-right: 4px; }
#chips_aspecto::tab:hover { background: $hover; }
#chips_aspecto::tab:selected { background: $seleccion; border-color: $seleccion_borde; color: $seleccion_texto; }
#referencia_cmd { border: 1px solid $acento; background: $activo; }
#paleta_boceto QScrollArea, #paleta_boceto QScrollArea > QWidget > QWidget { background: transparent; }
QComboBox[lista_corta="true"] { combobox-popup: 0; }
#panel_comando QLineEdit, #panel_comando QComboBox { padding: 4px 8px; border-radius: 6px; }
#panel_comando QPushButton { border-radius: 6px; border: 1px solid $borde; background: $entrada; padding: 5px 14px; }
#panel_comando #boton_primario { background: $boton_primario; color: $boton_primario_texto; border: 1px solid $boton_primario; }
#panel_comando #boton_primario:disabled { background: $flotante_cabecera; color: $texto_tenue; border: 1px dashed $borde_suave; }
#panel_comando QLineEdit[error_aspecto="true"] { border-color: $error; background: $campo_error; }
#panel_comando QScrollArea, #panel_comando QScrollArea > QWidget > QWidget { background: transparent; }
#panel_flotante QScrollArea, #panel_flotante QScrollArea > QWidget > QWidget { background: transparent; }
#mensaje_comando { color: $error; }
#aviso_comando { color: $aviso; }
#grupo_cmd { color: $texto_tenue; font-weight: 600; border-bottom: 1px solid $borde_suave; padding-top: 4px; }
#grupo_hint { color: $texto_tenue; font-size: $fs9; padding-top: 4px; }
#seccion_cmd { border: none; background: transparent; font-weight: 600; text-align: left; padding: 3px 0; }
#seccion_cmd:hover { color: $enlace; }
#resumen_seccion { color: $texto_tenue; padding-left: 18px; }
#opcion_cmd { border: 1px solid transparent; background: transparent; padding: 3px 6px; border-radius: 6px; }
#opcion_cmd:hover { background: $activo; }
#opcion_cmd:checked { border: 1px solid $enlace; background: $activo; }
#opcion_texto { border: 1px solid $borde; background: transparent; padding: 3px 6px; border-radius: 6px; }
#opcion_texto:hover { background: $activo; }
#opcion_texto:checked { border: 2px solid $enlace; background: $activo; }
#alternar_cmd { border: 1px solid $borde; border-radius: 3px; background: transparent; padding: 2px; }
#alternar_cmd:hover { background: $activo; }
#alternar_cmd:checked { border: 1px solid $enlace; background: $activo; }
#pestanas_cmd::tab { padding: 3px 10px; }
#pestanas_cmd::tab:selected { font-weight: 600; border-bottom: 2px solid $acento; }

#panel_comentarios { background: $flotante; border: 1px solid $borde; border-radius: ${radio_mediano}px; }
#panel_comentarios QLabel { color: $texto_tenue; font-size: $px10; letter-spacing: 0.5px; }
#panel_comentarios QToolButton { border: none; color: $texto_tenue; font-size: $px13; padding: 0 4px; }
#panel_comentarios QListWidget { border: none; border-top: 1px solid $borde_suave; font-size: $px11; }

#paleta_boceto { background: $fondo; border: 1px solid $borde; border-radius: ${radio_grande}px; }
#paleta_boceto QLabel { font-size: $fs9; }
#entrada_valor { background: $entrada; border: 1px solid $acento; border-radius: 2px; }
#entrada_valor QLineEdit { border: 0; padding: 1px 3px; min-width: 70px; }

#panel_flotante { background: $flotante; border: 1px solid $borde; border-radius: ${radio_mediano}px; }
#titulo_panel { background: $flotante_cabecera; border-bottom: 1px solid $borde_suave; }
#titulo_panel QLabel { font-weight: 600; letter-spacing: 0.4px; }
#panel_flotante QGroupBox { font-weight: 600; }
#galeria_render { background: $fondo; border-top: 1px solid $borde; }
#galeria_render QListWidget { background: transparent; border: 0; }

#pantalla_inicio, #inicio_scroll, #inicio_contenido { background: $panel; border: 0; }
#inicio_titulo { font-size: $fs14; font-weight: 600; }
#inicio_nombre { font-weight: 600; }
#inicio_nombre_grande { font-size: $fs11; font-weight: 600; }
/* borde de abajo más grueso: sombra suave sin pasar el texto por un efecto gráfico (que lo pone borroso) */
#tarjeta_inicio { background: $tarjeta; border: 1px solid $borde_suave; border-bottom: 3px solid $borde_suave;
                  border-radius: ${radio_grande}px; }
#tarjeta_galeria { background: $tarjeta; border: 1px solid $borde_suave; border-bottom: 3px solid $borde_suave;
                   border-radius: ${radio_grande}px; }
#galeria_titulo { font-weight: 600; }
/* P-492: la lista de Plugins son tarjetas; la elegida lleva el borde de acento */
#dlg_plugins QListWidget { background: transparent; border: 0; }
#dlg_plugins QListWidget::item, #dlg_plugins QListWidget::item:selected { background: transparent; }
#tarjeta_plugin { background: $tarjeta; border: 1px solid $borde_suave; border-bottom: 3px solid $borde_suave;
                  border-radius: ${radio_grande}px; }
#tarjeta_plugin[actual="true"] { border-color: $acento; }
#tarjeta_inicio[pulsable="true"]:hover { border-color: $acento; }
#tarjeta_inicio[pulsable="true"]:focus { border: 2px solid $acento; }
#inicio_unidad { background: $entrada; color: $texto; border: 1px solid $borde;
                 border-radius: ${radio_mediano}px; padding: 2px 10px; }
#inicio_unidad:hover { background: $hover; border-color: $hover_borde; }
#inicio_unidad:checked { background: $seleccion; color: $seleccion_texto; border-color: $seleccion_borde; }
#inicio_fav { background: transparent; border: 0; color: $texto_tenue; font-size: $fs14; padding: 0 2px; }
#inicio_fav[favorito="true"] { color: $acento; }
#pantalla_inicio[arrastrando="true"] { border: 2px dashed $acento; }
#inicio_banner { background: $flotante; border: 1px solid $borde; border-radius: ${radio_mediano}px; }
#inicio_secundario { background: transparent; border: 0; color: $texto_tenue; padding: 4px 8px; }
#inicio_secundario:hover { color: $texto; }
#inicio_buscar { background: $entrada; border: 1px solid $borde; border-radius: ${radio_mediano}px;
                 padding: 4px 8px; placeholder-text-color: $texto_tenue; }  /* sin esto Qt lo atenúa al 50 % */
#inicio_buscar:focus { border-color: $acento; }
#inicio_filtro { background: $entrada; border: 1px solid $borde; border-radius: ${radio_mediano}px;
                 padding: 3px 12px; }
#inicio_filtro:hover { background: $hover; border-color: $hover_borde; }
#inicio_filtro:checked { background: $seleccion; color: $seleccion_texto; border-color: $seleccion_borde; }
#pantalla_inicio #boton_primario { border-radius: ${radio_mediano}px; padding: 6px 18px; font-weight: 600; }

/* P-731: tarjeta de versión nueva */
#tarjeta_version { background: $flotante; border: 1px solid $boton_primario; border-radius: ${radio_grande}px; }
#tarjeta_version QLabel { background: transparent; font-size: $fs11; }
#tarjeta_version #titulo_version { font-size: $fs14; font-weight: 700; }
#tarjeta_version QPushButton { font-size: $fs11; padding: 8px 16px; border-radius: ${radio_mediano}px; }
#tarjeta_version #boton_primario { font-weight: 700; }
#tarjeta_version #enlace_version { background: transparent; border: 1px solid transparent; color: $enlace; padding-left: 0; text-align: left; }
#tarjeta_version #enlace_version:focus { border-color: $enlace; }
#AvisoFlotante { background: $flotante; border: 1px solid $borde; border-radius: 2px; }
#AvisoFlotante QLabel { background: transparent; }
#AvisoFlotante QToolButton { border: none; color: $texto_tenue; font-size: $px14; }
#lista_radial { background: $menu_fondo; border: 1px solid $menu_borde; }
#lista_radial #linea_radial { border: none; border-top: 1px solid $borde_suave; margin: 3px 6px 0 6px; }

QLabel[rol="tenue"] { color: $texto_tenue; }
QLabel[rol="titulo"] { font-weight: bold; }
QLabel[rol="hallado"] { background: $seleccion; border: 1px solid $acento; padding: 1px 4px; }
QLabel[rol="encabezado"] { font-size: $fs8; letter-spacing: 0.4px; color: $texto_tenue; }
QLabel[rol="seccion"] { font-weight: 600; padding-top: 4px; border-bottom: 1px solid $borde_suave; }
QLabel[rol="error"] { color: $error; }
QLabel[rol="aviso"] { color: $aviso; }
QLabel[rol="ok"] { color: $ok; }
#indicador_agente[rol="esperando"] { color: $texto_tenue; padding: 0 10px; }
#indicador_agente[rol="conectado"] { color: $ok; padding: 0 8px; font-weight: bold; }
""")


def _tamano(base, unidad, pct):
    """Valor de un tamaño de letra escalado por el porcentaje, sin decimales de más (9pt al 100 %)."""
    return f"{round(base * pct / 100, 2):g}{unidad}"


def _con_alfa(color, porcentaje):
    """'#rrggbb' + porcentaje de opacidad (0-100) → 'rgba(r, g, b, a)' para la plantilla."""
    r, g, b = (round(c * 255) for c in temas.rgb_f(temas.normalizar_color(color)))
    return f"rgba({r}, {g}, {b}, {round(porcentaje * 2.55)})"


def generar_qss(colores, tipografia=None):
    """Hoja de estilo de la aplicación para un dict de tokens COMPLETO. Falta un token → KeyError.
    `tipografia` (opcional) lleva «fuente» y «tamano_pct»: los tamaños de letra de la plantilla salen de ahí."""
    tip = {**TIPOGRAFIA_DEFECTO, **(tipografia or {})}
    valores = dict(colores)
    valores["flotante_40"] = _con_alfa(valores["flotante"], 40)   # la tarjeta de grupo va translúcida sobre la barra
    valores["radio_grande"], valores["radio_mediano"] = temas.RADIO_GRANDE, temas.RADIO_MEDIANO
    valores["radio_chico"] = temas.RADIO_CHICO
    # el nombre va entre comillas en la hoja de estilo: se sacan las comillas y el control (una fuente del API no
    # puede inyectar reglas en el QSS)
    valores["fuente"] = re.sub(r'["\\\x00-\x1f]', "", str(tip["fuente"] or TIPOGRAFIA_DEFECTO["fuente"])).strip()
    pct = float(tip["tamano_pct"] or 100)
    for token, (base, unidad) in _TAMANOS_QSS.items():
        valores[token] = _tamano(base, unidad, pct)
    qss = PLANTILLA_QSS.substitute(valores)
    # Solo las excepciones: con «Igual que la app» se conserva la jerarquía de la plantilla.
    for rol, selector in SELECTORES_LETRA.items():
        familia = tip.get("fuente_" + rol)
        porcentaje = tip.get("tamano_" + rol)
        if familia or porcentaje:
            familia = re.sub(r'[";\\\x00-\x1f]', "", familia or valores["fuente"])
            base = 14 if rol == "titulos" else 9
            qss += f'\n{selector} {{ font-family: "{familia}"; font-size: {_tamano(base, "pt", porcentaje or pct)}; }}'
    return qss


SELECTORES_LETRA = {
    "paneles": "#panel_comando QLabel, #panel_comando QLineEdit, #panel_comando QComboBox, "
               "#panel_comando QCheckBox, #panel_flotante QLabel, #paleta_boceto QLabel, #paleta_boceto QCheckBox, "
               "#arbol_navegador, QTreeWidget, #panel_datos QLabel, #pagina_pref QLabel, #pagina_pref QComboBox, "
               "#pagina_pref QLineEdit, #panel_comentarios QListWidget",
    "menus": "QMenu, QMenuBar, QPushButton, QToolButton, #boton_cinta, #listo_reorg, #panel_comando QPushButton",
    "titulos": 'QLabel[rol="titulo"], QLabel[rol="encabezado"], #titulo_grupo, #titulo_caja, #inicio_titulo, '
               '#inicio_nombre_grande, #cabecera_navegador QLabel, #cabecera_pref, #titulo_cmd, QGroupBox, '
               '#paleta_boceto QLabel[rol="encabezado"], #panel_comando QLabel[rol="titulo"]',
    "ayudas": 'QToolTip, #AvisoFlotante QLabel, QLabel[rol="ayuda"], QLabel[rol="error"], '
              'QLabel[rol="aviso"], QLabel[rol="tenue"], #paleta_boceto QLabel[rol="ayuda"], #puntos_asistente, '
              '#panel_comando QLabel[rol="ayuda"], #pagina_pref QLabel[rol="tenue"]',
    "vista": "QLabel#etiqueta_cota",
}
