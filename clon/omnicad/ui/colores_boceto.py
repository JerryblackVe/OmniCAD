# -*- coding: utf-8 -*-
"""
Colores configurables del lienzo y del boceto (Preferencias › Colores del boceto y el lienzo): la ÚNICA tabla de
colores de fábrica de lo que el lienzo dibuja a mano (geometría, cotas, restricciones, ventanas de selección,
avisos y ejes). Sin Qt: lo leen los mixins del editor de boceto (`editor_boceto_*`), `patron_boceto`,
`objetos_vectoriales`, `visor3d` (rectángulo de selección y etiqueta de Medir) y `manipuladores` (ejes de la tríada).

Claves de preferencias: `lienzo/<grupo>_color` («#rrggbb» o vacío = el de fábrica). Cada grupo tiene un color de
fábrica para fondo oscuro y otro para fondo claro cuando el valor histórico dependía del fondo; el elegido por la
persona vale en los dos modos y conserva la transparencia de fábrica del grupo.

La selección y el resalte de cotas NO viven acá: salen del acento del tema (`temas.color("acento")`), que ya se
elige en Preferencias › Apariencia. Los materiales de las piezas tampoco: son el aspecto de cada cuerpo (panel
Aspecto), no un color de interfaz.
"""

# grupo → (título, de fábrica sobre fondo oscuro, de fábrica sobre fondo claro, transparencia de fábrica, sección, qué es)
GRUPOS = {
    # --- Cotas y medidas
    "cota": ("Número de la medida", "#e7ebf0", "#1f2937", 255, "Cotas y medidas",
             "El valor escrito sobre la línea de medida."),
    "cota_linea": ("Línea de la medida", "#e7ebf0", "#1f2937", 255, "Cotas y medidas",
                   "Si no elegís un color, usa el del número."),
    "cota_referencia": ("Cota de referencia (línea)", "#8c8c92", "#8c8c92", 255, "Cotas y medidas",
                        "La línea de una cota de referencia (el número conserva el color de cota)."),
    "caja_activa": ("Caja de valor activa", "#0078d7", "#0078d7", 255, "Cotas y medidas",
                    "El borde y el texto seleccionado de la cajita donde se escribe una medida."),
    "caja_borde": ("Caja de valor (borde)", "#96969c", "#96969c", 255, "Cotas y medidas",
                   "El borde de las cajitas de valor que no están activas."),
    "caja_fondo": ("Caja de valor (fondo)", "#ffffff", "#ffffff", 255, "Cotas y medidas",
                   "El fondo de las cajitas de valor; también es el texto sobre la selección de la activa."),
    "caja_texto": ("Caja de valor (texto)", "#1e1e22", "#1e1e22", 255, "Cotas y medidas",
                   "El número dentro de una cajita de valor inactiva."),
    "candado": ("Candado de cota bloqueada", "#505058", "#505058", 255, "Cotas y medidas",
                "El candadito junto a una cota que no se puede mover."),
    # --- Geometría
    "libre": ("Geometría sin restringir", "#5aa0ff", "#195ac8", 255, "Geometría del boceto",
              "Curvas y puntos todavía sin restringir; también es la vista previa mientras se dibuja."),
    "restringida": ("Geometría restringida", "#f5f5f5", "#141414", 255, "Geometría del boceto",
                    "Curvas y puntos ya definidos por las restricciones (y el cursor de texto)."),
    "fija": ("Geometría fija", "#46c864", "#46c864", 255, "Geometría del boceto",
             "Puntos fijados a mano (verde)."),
    "construccion": ("Geometría de construcción", "#cdcdd2", "#f0963c", 255, "Geometría del boceto",
                     "Líneas de construcción y diagonales guía de las herramientas."),
    "proyectada": ("Geometría proyectada", "#aa5ae6", "#aa5ae6", 255, "Geometría del boceto",
                   "Curvas y puntos traídos del modelo 3D."),
    "simetria": ("Eje de simetría", "#ff8c00", "#ff8c00", 255, "Geometría del boceto",
                 "El eje sobre el que se refleja en la herramienta Simetría y sus vistas previas."),
    "hover": ("Al pasar el mouse", "#ffaa28", "#ffaa28", 255, "Geometría del boceto",
              "Lo que se agarraría al hacer clic: curvas, símbolos, manijas y objetos bajo el cursor."),
    "recorte": ("Vista previa de recorte", "#e63c3c", "#e63c3c", 255, "Geometría del boceto",
                "La línea punteada de la herramienta Recortar."),
    "transform_previa": ("Vista previa al transformar", "#ff8c00", "#ff8c00", 255, "Geometría del boceto",
                         "El marco fantasma con el resultado mientras se mueve, gira o escala con el marco."),
    "marco": ("Marco de transformación", "#0096ff", "#0096ff", 255, "Geometría del boceto",
              "El marco punteado y sus manijas al transformar una selección."),
    "manija": ("Manija del marco (relleno)", "#ffffff", "#ffffff", 255, "Geometría del boceto",
               "El relleno de las manijas del marco (la que está bajo el cursor va en «Al pasar el mouse»)."),
    "direcciones": ("Guías de dirección del patrón", "#ff8c00", "#ff8c00", 255, "Geometría del boceto",
                    "Las flechas y líneas de dirección de los patrones rectangular y circular."),
    "guia_objetos": ("Guías de objetos vectoriales", "#e6781e", "#e6781e", 255, "Geometría del boceto",
                     "Las guías verticales y horizontales de los objetos SVG/DXF importados."),
    "marco_control": ("Marco de control", "#9696a0", "#9696a0", 255, "Geometría del boceto",
                      "Los marcos punteados de splines y cónicas y las líneas entre símbolos de restricción."),
    # --- Restricciones
    "conflicto": ("Conflicto", "#e12d2d", "#e12d2d", 255, "Restricciones",
                  "Dos reglas que no se pueden cumplir juntas."),
    "simbolo": ("Trazo del símbolo", "#4a4a4a", "#4a4a4a", 255, "Restricciones",
                "La marca que va dentro de cada recuadro."),
    "restriccion_fondo": ("Símbolo de restricción (fondo)", "#fafafa", "#fafafa", 235, "Restricciones",
                          "El fondo claro de la cajita de cada restricción (el símbolo se dibuja encima)."),
    "restriccion_conflicto_fondo": ("Símbolo en conflicto (fondo)", "#ffcdd8", "#ffcdd8", 235, "Restricciones",
                                    "El fondo rosado de la cajita de una restricción en conflicto."),
    "casilla_borde": ("Casilla de patrón (borde)", "#969ba5", "#6e6e6e", 255, "Restricciones",
                      "El borde de las casillitas de las copias de un patrón."),
    "casilla_relleno": ("Casilla de patrón (relleno)", "#3a3f4b", "#fafafa", 230, "Restricciones",
                        "El relleno de las casillitas de las copias de un patrón."),
    # --- Lienzo
    "fondo_lienzo": ("Fondo del lienzo 2D", "#fafafc", "#fafafc", 255, "Lienzo y fondos",
                     "El fondo cuando el boceto se edita sin el visor 3D (con visor manda el fondo de la vista)."),
    "fondo_dibujo": ("Fondo del espacio Dibujo", "#a3a3a3", "#a3a3a3", 255, "Lienzo y fondos",
                     "El área fuera de la hoja en el espacio de trabajo Dibujo (la hoja sigue blanca)."),
    "previa_dibujo": ("Vista previa en Dibujo", "#1f7fd0", "#1f7fd0", 255, "Lienzo y fondos",
                      "El color con el que el espacio Dibujo muestra lo que se va a crear antes de aceptar."),
    "rejilla": ("Rejilla del lienzo 2D", "#bec3cd", "#bec3cd", 255, "Lienzo y fondos",
                "Las líneas principales de la grilla del lienzo 2D (las demás son este color mezclado con el fondo)."),
    "eje_x_lienzo": ("Eje X del origen (lienzo 2D)", "#d24646", "#d24646", 255, "Lienzo y fondos",
                     "La línea horizontal del origen en el lienzo 2D."),
    "eje_y_lienzo": ("Eje Y del origen (lienzo 2D)", "#3ca046", "#3ca046", 255, "Lienzo y fondos",
                     "La línea vertical del origen en el lienzo 2D."),
    "numeros": ("Números de la rejilla", "#8c929e", "#50555f", 255, "Lienzo y fondos",
                "Los números de referencia sobre los ejes del boceto."),
    "coordenadas": ("Coordenadas del cursor", "#50505a", "#50505a", 255, "Lienzo y fondos",
                    "El texto «(x; y)» que sigue al cursor en el lienzo 2D."),
    "halo": ("Halo de los trazos", "#191c22", "#191c22", 170, "Lienzo y fondos",
             "El contorno oscuro bajo cada trazo y punto: hace legible cualquier color sobre cualquier fondo."),
    "ventana_relleno": ("Selección por ventana (relleno)", "#ed7800", "#ed7800", 70, "Lienzo y fondos",
                        "El rectángulo naranja al arrastrar de izquierda a derecha (elige lo de adentro)."),
    "ventana_borde": ("Selección por ventana (borde)", "#8c96b4", "#8c96b4", 255, "Lienzo y fondos",
                      "El borde del rectángulo de selección por ventana (y el del zoom)."),
    "ventana_cruce": ("Selección por cruce (relleno)", "#c1bf00", "#c1bf00", 70, "Lienzo y fondos",
                      "El rectángulo al arrastrar de derecha a izquierda (elige lo que toca)."),
    "rotulo_fondo": ("Cartel de ayuda (fondo)", "#1e1e24", "#ffffff", 215, "Lienzo y fondos",
                     "El fondo del cartelito con el nombre de la inferencia, junto al cursor."),
    "rotulo_texto": ("Cartel de ayuda (texto)", "#ebebf0", "#1e1e28", 255, "Lienzo y fondos",
                     "El texto del cartelito de la inferencia."),
    # --- Avisos y etiquetas
    "aviso_fondo": ("Aviso del lienzo (fondo)", "#141e2d", "#141e2d", 220, "Avisos y etiquetas",
                    "El fondo de la nota flotante del Desfase."),
    "aviso_texto": ("Aviso del lienzo (texto)", "#c8e1ff", "#c8e1ff", 255, "Avisos y etiquetas",
                    "El texto de la nota flotante del Desfase."),
    "aviso_error_fondo": ("Aviso de error (fondo)", "#5c2a2d", "#5c2a2d", 235, "Avisos y etiquetas",
                          "El fondo de la nota cuando algo no se pudo mover."),
    "aviso_error_texto": ("Aviso de error (texto)", "#ffbebe", "#ffbebe", 255, "Avisos y etiquetas",
                          "El texto de la nota de error del Desfase."),
    "etiqueta_fondo": ("Etiqueta de medida 3D (fondo)", "#282c2c", "#282c2c", 225, "Avisos y etiquetas",
                       "El fondo del rótulo con el valor de una medida sobre la vista 3D."),
    "etiqueta_texto": ("Etiqueta de medida 3D (texto)", "#ffffff", "#ffffff", 255, "Avisos y etiquetas",
                       "El texto del rótulo de una medida 3D."),
    "etiqueta_borde": ("Etiqueta de medida 3D (borde)", "#f29a1f", "#f29a1f", 255, "Avisos y etiquetas",
                       "El borde del rótulo de una medida 3D."),
    # --- Ejes del visor
    "triada_x": ("Eje X de la tríada", "#e0302a", "#e0302a", 255, "Ejes del visor",
                 "La flecha roja de Mover/copiar (eje X)."),
    "triada_y": ("Eje Y de la tríada", "#2fa335", "#2fa335", 255, "Ejes del visor",
                 "La flecha verde de Mover/copiar (eje Y)."),
    "triada_z": ("Eje Z de la tríada", "#2b6fe0", "#2b6fe0", 255, "Ejes del visor",
                 "La flecha azul de Mover/copiar (eje Z)."),
}
for _grupo, _titulo, _color, _seccion, _que in (
    ("solido", "Pieza sin pintar", "#b8b8ba", "Piezas", "Solo piezas sin material ni color propio."),
    ("superficie", "Superficies", "#edc785", "Piezas", "Superficies sin pintar."),
    ("malla", "Mallas", "#a8b8bd", "Piezas", "Modelos de triángulos sin pintar."),
    ("perfil", "Interior del boceto", "#10b981", "Piezas", "Relleno de las formas cerradas en 3D."),
    ("luz", "Color de la luz", "#ffffff", "Iluminación", "La luz que cae sobre la pieza."),
    ("ambiente", "Luz de fondo", "#4c4c50", "Iluminación", "La luz que llega a las caras en sombra."),
    ("sombra", "Sombra", "#000000", "Iluminación", "La sombra debajo de las piezas."),
    ("plano", "Planos y guías", "#f2a84c", "Ejes del visor", "Planos, ejes y puntos de construcción."),
    ("origen", "Punto de origen", "#ffffff", "Ejes del visor", "Punto en el centro de la cuadrícula."),
    ("tinta_dibujo", "Líneas del plano", "#000000", "Planos", "Líneas y rellenos al editar la hoja."),
    ("texto_dibujo", "Texto del plano", "#000000", "Planos", "Números y palabras al editar la hoja."),
    ("seleccion_dibujo", "Selección del plano", "#10b981", "Planos", "Al elegir una vista o una nota."),
    ("cota_fondo", "Fondo del número", "#ffffff", "Cotas y medidas", "Se adapta al fondo para que se lea el número."),
    ("borde_simbolo", "Borde del recuadro", "#e12d2d", "Restricciones", "Contorno de los símbolos del boceto."),
    ("cubo_texto", "Texto del cubo", "#4a515b", "Cubo de orientación", "Nombres de las caras del cubo."),
    ("cubo_cara", "Cara del cubo", "#eef0f4", "Cubo de orientación", "Fondo de los nombres del cubo."),
    ("cubo_flechas", "Flechas del cubo", "#c3c8d0", "Cubo de orientación", "Las flechas para girar la vista."),
    ("icono_azul", "Piezas", "#4a9be0", "Íconos", "Tonos azules de las piezas en la cinta."),
    ("icono_naranja", "Herramientas", "#ef9a2a", "Íconos", "Marcas naranjas de las herramientas."),
    ("icono_verde", "Boceto", "#2fa84f", "Íconos", "Marcas verdes de los íconos."),
    ("icono_violeta", "Construcción", "#553a91", "Íconos", "Marcas violetas de los íconos."),
    ("icono_sup", "Superficies", "#f2bd78", "Íconos", "Superficies de los íconos."),
    ("icono_malla", "Mallas", "#9ccbc5", "Íconos", "Mallas de los íconos."),
    ("icono_rojo", "Marcas rojas", "#d64545", "Íconos", "Marcas rojas de la cinta."),
    ("icono_trazo", "Trazos", "#4d4d4d", "Íconos", "Líneas oscuras de los íconos."),
):
    GRUPOS[_grupo] = (_titulo, _color, _color, 255, _seccion, _que)
for _eje, _cubo, _vista in zip("xyz", ("#d23c3c", "#3fa34d", "#2f5fd0"), ("#db4242", "#52b852", "#4c73f2"), strict=True):
    for _lugar, _valor, _nombre in (("cubo", _cubo, "Ejes del cubo"), ("vista", _vista, "Ejes de la vista")):
        GRUPOS[f"{_lugar}_{_eje}"] = (f"Eje {_eje.upper()}", _valor, _valor, 255, _nombre, _nombre)
GRUPOS.update({
    "aristas": ("Bordes visibles", "#e0e6f0", "#1a1c21", 255, "Piezas", "Las líneas del contorno."),
    "ocultas": ("Bordes ocultos", "#b2bacc", "#4c525c", 255, "Piezas", "Las líneas punteadas de atrás."),
    "suelo": ("Color del suelo", "#333842", "#dbdee3", 255, "Iluminación", "El plano debajo de las piezas."),
    "texto_vista": ("Nombres y escala", "#ffffff", "#101418", 255, "Ejes del visor", "Nombres de planos y regla en 3D."),
})
SECCIONES = tuple(dict.fromkeys(v[4] for v in GRUPOS.values()))


def clave(grupo):
    return f"lienzo/{grupo}_color"


def _defectos():
    return {clave(g): "" for g in GRUPOS}


DEFECTOS = _defectos()              # valores de fábrica de todas las claves (Preferencias y API los toman de acá)
CLAVES = tuple(DEFECTOS)
_ACTUAL = dict(DEFECTOS)            # lo que está aplicado; `aplicar` lo reemplaza desde las preferencias


def aplicar(prefs):
    """Toma los valores de las preferencias (objeto con `prefs[clave]`)."""
    from .temas import normalizar_color
    for k in CLAVES:
        _ACTUAL[k] = normalizar_color(prefs[k]) or ""


def _hex_rgb(hexa):
    h = hexa.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))


def fabrica(grupo, oscuro=False):
    """El color de fábrica ('#rrggbb') del grupo sobre fondo oscuro o claro."""
    if grupo in ("perfil", "seleccion_dibujo", "icono_trazo"):
        from . import temas
        if grupo == "seleccion_dibujo":
            return temas.color("acento")
        if grupo == "perfil" and temas.base_activa() != temas.DEFECTO:
            return "#8cccff"
        if grupo == "icono_trazo" and temas.luminancia(temas.color("fondo")) < .2:
            return temas.color("texto")
    _t, en_oscuro, en_claro, _a, _s, _q = GRUPOS[grupo]
    return en_oscuro if oscuro else en_claro


def fabrica_rgb(grupo, oscuro=False):
    """El color de fábrica como (r, g, b) de 0 a 1 (la muestra de la paleta en Preferencias)."""
    return _hex_rgb(fabrica(grupo, oscuro))


def automatico(grupo, oscuro, fondo=None):
    """La línea sigue al número, incluido cuando éste tiene color propio."""
    if grupo == "cota_linea":
        return rgb("cota", oscuro)
    if grupo == "cota_fondo":
        from . import temas
        return _hex_rgb(fondo_cota(fondo or temas.colores_lienzo()[0], hex("cota", oscuro), usar_propio=False))
    return fabrica_rgb(grupo, oscuro)


def fondo_cota(fondo, tinta, usar_propio=True):
    """La pastilla sigue al lienzo, excepto si la medida desaparecería sobre él."""
    from . import temas
    if usar_propio and propio("cota_fondo"):
        fondo = hex("cota_fondo")
    # si hay que cambiarla, primero hacia donde ya va el lienzo: el rojo de un conflicto en un tema claro, sobre blanco
    for candidato in (fondo, temas.extremo_parecido(fondo)):
        if temas.razon_contraste(candidato, tinta) >= temas.MIN_CONTRASTE:
            return candidato
    return temas.contraste_maximo(tinta)


def tinta_simbolo(fondo):
    from . import temas
    tinta = hex("simbolo")
    return tinta if temas.razon_contraste(fondo, tinta) >= temas.MIN_CONTRASTE else temas.contraste_maximo(fondo)


def hex(grupo, oscuro=False):       # noqa: A001 - espejo de estilo_asas.rgb en versión texto
    """El color vigente ('#rrggbb'): el elegido, o el de fábrica según el fondo."""
    if grupo == "cota_linea" and not propio(grupo):
        grupo = "cota"
    return _ACTUAL[clave(grupo)] or fabrica(grupo, oscuro)


def alfa(grupo):
    """La transparencia de fábrica del grupo (el color elegido la conserva)."""
    return GRUPOS[grupo][3]


def rgb(grupo, oscuro=False):
    """El color vigente como (r, g, b) de 0 a 1 (lo que usa el visor OpenGL)."""
    return _hex_rgb(hex(grupo, oscuro))


def propio(grupo):
    """¿El grupo tiene un color elegido (distinto del de fábrica)?"""
    return bool(str(_ACTUAL.get(clave(grupo), "")))
