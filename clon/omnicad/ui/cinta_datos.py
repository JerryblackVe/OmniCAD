# -*- coding: utf-8 -*-
"""Datos de la cinta: grupos compartidos entre pestañas y las pestañas mismas (solo datos, sin Qt de widgets).

Separado de `cinta.py` para que ese archivo no pase las 1000 líneas; `cinta.py` re-exporta estos nombres
y todo el resto de la app los sigue leyendo como `cinta.*`.
"""
from . import temas
from .cinta_boceto import GRUPOS_BOCETO
from .cinta_items import SEP, _i, _sub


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
ESPACIO_GRUPOS = temas.ESPACIO_2   # aire entre grupos-tarjeta desde la escala de temas (8 px), sin valores sueltos
HOLGURA_CINTA = 8         # la suma de los sizeHint de los grupos queda hasta ~17 px corta frente al layout real

FAVORITAS = ("SÓLIDO", "FAVORITAS")      # P-164: la sección que cada persona llena desde Preferencias › Cinta
PESTANAS = [("SÓLIDO", SOLIDO), ("SUPERFICIE", SUPERFICIE), ("MALLA", MALLA), ("CHAPA", CHAPA),
            ("PLÁSTICO", PLASTICO), ("ADMINISTRAR", ADMINISTRAR), ("UTILIDADES", UTILIDADES)]
ESPACIOS = ["DISEÑO", "DISEÑO GENERATIVO", "RENDERIZAR", "ANIMACIÓN", "SIMULACIÓN", "FABRICACIÓN", "DIBUJO", "ELECTRÓNICA"]
