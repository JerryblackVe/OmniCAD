# -*- coding: utf-8 -*-
"""
Sistema de temas de la interfaz: colores como datos, hoja de estilo (QSS) generada y temas del usuario.

  - Un tema es un dict de «tokens» de color (`#rrggbb`): superficies, textos, bordes, estados, menús, la vista 3D.
  - Hay diez temas incluidos (`INCLUIDOS`); el de fábrica es `identidad`. «clasico» conserva el aspecto de las
    primeras versiones (medido de las capturas de Fusion que pasó el usuario). Además se puede elegir «Tema del
    sistema» (`SISTEMA`): el claro u oscuro que tenga el sistema operativo, como «Match Device Theme» de Fusion.
  - El QSS sale de UNA plantilla (`PLANTILLA_QSS`) y de los tokens: ningún color suelto en otro lado de la
    interfaz. Los widgets que dibujan a mano (navegador, menú radial, visor 3D) leen `activo()` al pintar.
  - Temas del usuario: archivos `.json` en la carpeta de temas (`carpeta_temas()`): `{"nombre": ..., "base": ...,
    "colores": {...}}`. Los colores que falten se toman de la base. Un archivo inválido se ignora y se avisa.
  - Cambiar de tema es inmediato: `activar()` + `aplicar_a_app()`; quien necesita reaccionar (el visor 3D) se
    anota con `observar()`.

Este módulo no importa Qt al cargarse (solo `aplicar_a_app` y `paleta` lo hacen, al usarse).
"""
import json
import os
import re
from functools import lru_cache
from pathlib import Path
from string import Template

from .. import carpeta_datos

DEFECTO = "identidad"
SISTEMA = "sistema"                       # «Tema del sistema»: el claro u oscuro que tiene el sistema (el «Match
                                          # Device Theme» de Fusion). No está en INCLUIDOS: se resuelve al vuelo.
PREFIJO_USUARIO = "usuario:"
VAR_CARPETA = "OMNICAD_TEMAS_DIR"        # reemplaza la carpeta de temas del usuario (pruebas, capturas)
MIN_CONTRASTE = 4.5                       # WCAG AA para texto normal
OPACIDAD_INACTIVO = 0.35                  # B-1006: un ícono deshabilitado es su versión gris a esta opacidad
FONDO_VISOR = "interfaz/fondo_visor"
GRILLA_VISOR = "interfaz/grilla_visor"
COLORES_VISOR = dict.fromkeys((FONDO_VISOR, GRILLA_VISOR), "")

_MUESTRAS_VISOR = (
    ("Gris", "#e0e0e0", "#383838"), ("Pizarra", "#cbd5e1", "#364152"),
    ("Azul", "#caddf1", "#203955"), ("Verde", "#d4e4da", "#263f38"),
    ("Arena", "#e8decc", "#4c3e32"), ("Malva", "#e8dceb", "#493649"),
)


def muestras_fondo():
    oscuro = luminancia(color("visor_arriba")) < 0.18
    return [("Del tema", "")] + [(nombre, noche if oscuro else dia) for nombre, dia, noche in _MUESTRAS_VISOR]


def icono_muestra(color):
    from PySide6.QtGui import QColor, QIcon, QPixmap

    muestra = QPixmap(LADO_MUESTRA_COLOR, LADO_MUESTRA_COLOR)
    muestra.fill(QColor(color))
    return QIcon(muestra)


_colores_visor = (None, None)
_al_cambiar_lienzo = []


def observar_lienzo(funcion):
    _al_cambiar_lienzo.append(funcion)


def configurar_lienzo(valores):
    global _colores_visor
    nuevos = tuple(normalizar_color(valores[k]) for k in COLORES_VISOR)
    if nuevos != _colores_visor:
        _colores_visor = nuevos
        for refrescar in _al_cambiar_lienzo:
            refrescar()


def colores_lienzo():
    fondo, grilla = _colores_visor
    return _colores_lienzo(fondo or color("visor_arriba"), grilla)


@lru_cache(maxsize=32)
def _colores_lienzo(fondo, grilla):
    oscuro = luminancia(fondo) < 0.179
    if not grilla:      # automática: el fondo corrido un 30 % hacia blanco o negro; se ve, pero suave como en Fusion
        f = [int(fondo[i:i + 2], 16) for i in (1, 3, 5)]
        extremo = 255 if oscuro else 0
        grilla = "#" + "".join(f"{round(c + (extremo - c) * _GRILLA_AUTO):02x}" for c in f)
    return fondo, grilla, oscuro


_GRILLA_AUTO = 0.30

# Orden y significado de los tokens (también es la lista de claves válidas de un tema de usuario).
DESCRIPCION_COLORES = {
    "fondo": "barra superior, cinta de comandos y línea de tiempo",
    "panel": "panel de datos y páginas de diálogos",
    "panel_cabecera": "cabeceras de paneles (Navegador)",
    "tarjeta": "tarjetas de la lista de proyectos recientes",
    "entrada": "campos de texto, listas y árboles",
    "boton": "botones normales",
    "flotante": "paneles flotantes sobre la vista (comandos, comentarios, paleta de boceto, avisos)",
    "flotante_cabecera": "cabecera de los paneles flotantes",
    "texto": "texto normal",
    "texto_tenue": "texto secundario (notas, fechas, estado)",
    "texto_inactivo": "texto de lo que está desactivado",
    "enlace": "enlaces y texto de lo elegido en un comando",
    "borde": "bordes de paneles y botones",
    "borde_suave": "separadores finos",
    "acento": "color de marca (subrayado de pestañas, selección)",
    "hover": "fondo al pasar el ratón por un botón",
    "hover_borde": "borde al pasar el ratón por un botón",
    "activo": "fondo de un botón marcado",
    "activo_borde": "borde de un botón marcado",
    "seleccion": "fondo de lo elegido en listas y árboles",
    "seleccion_borde": "borde de lo elegido",
    "seleccion_texto": "texto de lo elegido",
    "boton_primario": "fondo del botón principal (Aceptar)",
    "boton_primario_hover": "fondo del botón principal al pasar el ratón",
    "boton_primario_texto": "texto del botón principal",
    "menu_fondo": "menús desplegables",
    "menu_borde": "borde de los menús",
    "menu_hover": "fila resaltada de un menú",
    "menu_separador": "línea separadora de los menús",
    "tooltip_fondo": "globos de ayuda",
    "tooltip_texto": "texto de los globos de ayuda",
    "error": "texto de errores",
    "aviso": "texto de avisos",
    "ok": "texto de lo que salió bien",
    "campo_error": "fondo de un campo con un valor inválido",
    "nav_fila": "fila del Navegador flotante",
    "nav_flecha": "flechitas de plegado del Navegador",
    "visor_arriba": "fondo de la vista 3D (parte de arriba)",
    "visor_abajo": "fondo de la vista 3D (parte de abajo)",
    "rejilla": "líneas de la rejilla de la vista 3D",
}
CLAVES_COLOR = tuple(DESCRIPCION_COLORES)


def _tema(nombre, **colores):
    faltan = set(CLAVES_COLOR) - set(colores)
    sobran = set(colores) - set(CLAVES_COLOR)
    assert not faltan and not sobran, (nombre, faltan, sobran)
    return {"nombre": nombre, "colores": colores}


INCLUIDOS = {
    # Identidad de marca pedida (2026-12-14): fondo oscuro #20262E, principal #007F78,
    # correcto #16A34A, advertencia #D97706. Enlace, error, aviso y hover llevan derivados claros del
    # mismo tono para legibilidad sobre fondo oscuro (contraste ≥ 4,5, lo verifica test_temas).
    "identidad": _tema(
        "Identidad",
        fondo="#20262e", panel="#171d24", panel_cabecera="#28313b", tarjeta="#252e37", entrada="#232c35",
        boton="#2d3742", flotante="#141a21", flotante_cabecera="#222932",
        texto="#f1f5f9", texto_tenue="#a7b8cc", texto_inactivo="#71808f", enlace="#2ec4b6",
        borde="#3a4656", borde_suave="#2b3542", acento="#007f78", hover="#2a3542", hover_borde="#3d4c5e",
        activo="#173f3b", activo_borde="#007f78", seleccion="#123b38", seleccion_borde="#0e9488",
        seleccion_texto="#ffffff", boton_primario="#007f78", boton_primario_hover="#008276",
        boton_primario_texto="#ffffff", menu_fondo="#1e242d", menu_borde="#3a4656", menu_hover="#2a3542",
        menu_separador="#333f4e", tooltip_fondo="#141a21", tooltip_texto="#f1f5f9", error="#f87171",
        aviso="#d97706", ok="#16a34a", campo_error="#5b2429", nav_fila="#232c35", nav_flecha="#8fa3b8",
        visor_arriba="#161d25", visor_abajo="#212a34", rejilla="#5e7a9b"),
    # Gris carbón con acento naranja (referencia 1 de docs/diseno/referencia_4_temas.webp).
    "oscuro_moderno": _tema(
        "Oscuro moderno",
        fondo="#1c232c", panel="#161d26", panel_cabecera="#232c37", tarjeta="#212a35", entrada="#202934",
        boton="#2a3441", flotante="#151c24", flotante_cabecera="#1d2631",
        texto="#e8ecf1", texto_tenue="#9aa5b4", texto_inactivo="#5d6877", enlace="#5aa9ff",
        borde="#36424f", borde_suave="#28323d", acento="#ff7d0a", hover="#28323e", hover_borde="#3b4756",
        activo="#3b2c20", activo_borde="#ff7d0a", seleccion="#40301f", seleccion_borde="#ff7d0a",
        seleccion_texto="#ffffff", boton_primario="#ff7d0a", boton_primario_hover="#ff9233",
        boton_primario_texto="#1a1206", menu_fondo="#1a212a", menu_borde="#36424f", menu_hover="#2b3541",
        menu_separador="#3a4654", tooltip_fondo="#0f1419", tooltip_texto="#e8ecf1", error="#ff8a80",
        aviso="#ffc857", ok="#6fdc8c", campo_error="#5c2a2d", nav_fila="#232c37", nav_flecha="#8b97a8",
        visor_arriba="#15202e", visor_abajo="#202b3e", rejilla="#6f8cb8"),
    # Blanco con acento azul (referencia 2).
    "claro_moderno": _tema(
        "Claro moderno",
        fondo="#f1f5f9", panel="#f8fafb", panel_cabecera="#e9eef3", tarjeta="#ffffff", entrada="#ffffff",
        boton="#eef2f6", flotante="#fbfcfd", flotante_cabecera="#eef2f6",
        texto="#1f2933", texto_tenue="#5b6573", texto_inactivo="#a3acb8", enlace="#1a63d1",
        borde="#cdd5de", borde_suave="#e1e7ee", acento="#2f80ed", hover="#e6eef8", hover_borde="#c2d6ee",
        activo="#d9e8fb", activo_borde="#8bb4ee", seleccion="#d9e8fb", seleccion_borde="#8bb4ee",
        seleccion_texto="#14202e", boton_primario="#1d6ae5", boton_primario_hover="#1858c0",
        boton_primario_texto="#ffffff", menu_fondo="#ffffff", menu_borde="#cdd5de", menu_hover="#edf2f8",
        menu_separador="#d5dce5", tooltip_fondo="#2b3340", tooltip_texto="#f4f6f8", error="#c62828",
        aviso="#8a5a00", ok="#1b6e20", campo_error="#ffd9d9", nav_fila="#ffffff", nav_flecha="#7b8794",
        visor_arriba="#e6ebf0", visor_abajo="#f2f5f8", rejilla="#7d8ea3"),
    # Azul marino con acento azul (referencia 3).
    "azul_profesional": _tema(
        "Azul profesional",
        fondo="#0c2540", panel="#081f38", panel_cabecera="#12304f", tarjeta="#102c49", entrada="#0f2c4c",
        boton="#16355a", flotante="#081f38", flotante_cabecera="#0e2a47",
        texto="#e6eef8", texto_tenue="#9db4cf", texto_inactivo="#5c7391", enlace="#6db3ff",
        borde="#1f4a78", borde_suave="#173a5f", acento="#268afe", hover="#15385f", hover_borde="#24578c",
        activo="#1a4a7e", activo_borde="#268afe", seleccion="#1c4b80", seleccion_borde="#268afe",
        seleccion_texto="#ffffff", boton_primario="#268afe", boton_primario_hover="#4aa0ff",
        boton_primario_texto="#04101e", menu_fondo="#0b2441", menu_borde="#1f4a78", menu_hover="#16406b",
        menu_separador="#244d7a", tooltip_fondo="#041525", tooltip_texto="#e6eef8", error="#ff8a80",
        aviso="#ffc857", ok="#6fdc8c", campo_error="#5c2a35", nav_fila="#12304f", nav_flecha="#8fb0d6",
        visor_arriba="#10294a", visor_abajo="#163a62", rejilla="#4a8fe8"),
    # Beige claro con acento naranja (referencia 4).
    "minimalista": _tema(
        "Minimalista",
        fondo="#f7f3ed", panel="#f9f5f0", panel_cabecera="#efe9df", tarjeta="#fffdf9", entrada="#fffdf9",
        boton="#f1ebe2", flotante="#fbf8f2", flotante_cabecera="#efe9df",
        texto="#2b2620", texto_tenue="#6d6558", texto_inactivo="#b0a89a", enlace="#a94f00",
        borde="#d8cfc2", borde_suave="#e8e0d3", acento="#fd8101", hover="#f2e9dc", hover_borde="#e2d3bd",
        activo="#fbe3c8", activo_borde="#fd8101", seleccion="#fbe3c8", seleccion_borde="#fd8101",
        seleccion_texto="#2b2620", boton_primario="#fd8101", boton_primario_hover="#ff9a33",
        boton_primario_texto="#2b1700", menu_fondo="#fffdf9", menu_borde="#d8cfc2", menu_hover="#f5ecdf",
        menu_separador="#ddd3c4", tooltip_fondo="#38312a", tooltip_texto="#f7f3ed", error="#b3261e",
        aviso="#8a5a00", ok="#1b6e20", campo_error="#ffd9d0", nav_fila="#fffdf9", nav_flecha="#9a8b76",
        visor_arriba="#f1ebe2", visor_abajo="#f9f5ef", rejilla="#9a8b76"),
    # El aspecto de las primeras versiones: cinta gris clara y lienzo azul pizarra.
    "clasico": _tema(
        "Clásico",
        fondo="#f5f5f5", panel="#eeeeee", panel_cabecera="#f5f5f5", tarjeta="#f7f7f7", entrada="#ffffff",
        boton="#f0f0f0", flotante="#ffffff", flotante_cabecera="#f0f0f0",
        texto="#3c3c3c", texto_tenue="#6a6a6a", texto_inactivo="#a8a8a8", enlace="#0b6bcb",
        borde="#c8c8c8", borde_suave="#dcdcdc", acento="#0696d7", hover="#e6f1fa", hover_borde="#c5dff2",
        activo="#d6eaf8", activo_borde="#9cc9ea", seleccion="#cfe6f7", seleccion_borde="#9cc9ea",
        seleccion_texto="#3c3c3c", boton_primario="#0577b0", boton_primario_hover="#046a9c",
        boton_primario_texto="#ffffff", menu_fondo="#ffffff", menu_borde="#c8c8c8", menu_hover="#f2f2f2",
        menu_separador="#6e6e6e", tooltip_fondo="#4a4a4a", tooltip_texto="#ffffff", error="#b00020",
        aviso="#7a6000", ok="#1b6e20", campo_error="#ffd9d9", nav_fila="#f5f5f5", nav_flecha="#d6d9de",
        visor_arriba="#2d323f", visor_abajo="#2d323f", rejilla="#9ea8bd"),
}

def _variante(base, nombre, **cambios):
    """Un tema incluido hecho sobre otro: cambia solo los colores dados (P-166)."""
    return _tema(nombre, **{**INCLUIDOS[base]["colores"], **cambios})


# P-166: cuatro temas más (nueve incluidos y el del sistema: diez tarjetas en Preferencias › Apariencia).
INCLUIDOS.update({
    # Gris neutro con acento verde.
    "grafito": _variante(
        "oscuro_moderno", "Grafito",
        fondo="#202225", panel="#1a1b1e", panel_cabecera="#2a2c30", tarjeta="#26282c", entrada="#25272b",
        boton="#30333a", flotante="#18191c", flotante_cabecera="#222428", borde="#3d4046", borde_suave="#2f3136",
        acento="#3fb950", hover="#2c2f34", hover_borde="#44474e", activo="#1f3a27", activo_borde="#3fb950",
        seleccion="#24402c", seleccion_borde="#3fb950", boton_primario="#3fb950", boton_primario_hover="#56cc67",
        boton_primario_texto="#06130a", menu_fondo="#1c1d20", menu_borde="#3d4046", menu_hover="#2d3036",
        menu_separador="#43464d", nav_fila="#2a2c30", visor_arriba="#1b1d20", visor_abajo="#2a2d33", rejilla="#8a93a0"),
    # Noche con acento violeta.
    "violeta": _variante(
        "oscuro_moderno", "Violeta",
        fondo="#241f33", panel="#1b1728", panel_cabecera="#2c2640", tarjeta="#2a2439", entrada="#282238",
        boton="#352e4b", flotante="#171322", flotante_cabecera="#231d34", texto_tenue="#a59fc0", enlace="#b79cff",
        borde="#4a4066", borde_suave="#383050", acento="#a970ff", hover="#312a47", hover_borde="#54497a",
        activo="#3b2b63", activo_borde="#a970ff", seleccion="#3f2f6b", seleccion_borde="#a970ff",
        boton_primario="#a970ff", boton_primario_hover="#bd8fff", boton_primario_texto="#12081f",
        menu_fondo="#1e1930", menu_borde="#4a4066", menu_hover="#332b4d", menu_separador="#54497a", nav_fila="#2c2640",
        visor_arriba="#171326", visor_abajo="#2a2342", rejilla="#8f86b8"),
    # Negro con letras blancas y acento amarillo: el que más se lee (baja visión).
    "alto_contraste": _variante(
        "oscuro_moderno", "Alto contraste",
        fondo="#000000", panel="#000000", panel_cabecera="#141414", tarjeta="#0a0a0a", entrada="#000000",
        boton="#1a1a1a", flotante="#000000", flotante_cabecera="#141414", texto="#ffffff", texto_tenue="#d0d0d0",
        texto_inactivo="#7a7a7a", enlace="#7fd4ff", borde="#ffffff", borde_suave="#6a6a6a", acento="#ffd400",
        hover="#262626", hover_borde="#ffd400", activo="#3a3000", activo_borde="#ffd400", seleccion="#3a3000",
        seleccion_borde="#ffd400", boton_primario="#ffd400", boton_primario_hover="#ffe44d",
        boton_primario_texto="#000000", menu_fondo="#000000", menu_borde="#ffffff", menu_hover="#262626",
        menu_separador="#8a8a8a", tooltip_fondo="#ffffff", tooltip_texto="#000000", aviso="#ffd400",
        campo_error="#5c0000", nav_fila="#0a0a0a", nav_flecha="#d0d0d0", visor_arriba="#000000", visor_abajo="#1a1a1a",
        rejilla="#9a9a9a"),
    # Claro con verde agua.
    "menta": _variante(
        "claro_moderno", "Menta",
        fondo="#eef6f4", panel="#f6fbfa", panel_cabecera="#e1eeeb", tarjeta="#ffffff", entrada="#ffffff",
        boton="#e8f2f0", flotante="#f9fdfc", flotante_cabecera="#e8f2f0", texto="#1d2b29", texto_tenue="#51625f",
        texto_inactivo="#9db0ac", enlace="#00695c", borde="#c3d6d2", borde_suave="#dbe8e5", acento="#00a38c",
        hover="#dcefeb", hover_borde="#b5d6cf", activo="#c9ebe4", activo_borde="#5cbfae", seleccion="#c9ebe4",
        seleccion_borde="#5cbfae", seleccion_texto="#10201e", boton_primario="#00796b",
        boton_primario_hover="#00695c", boton_primario_texto="#ffffff", menu_fondo="#ffffff", menu_borde="#c3d6d2",
        menu_hover="#e6f3f0", menu_separador="#cfe0dc", tooltip_fondo="#26403c", tooltip_texto="#f1f8f6",
        nav_fila="#ffffff", nav_flecha="#7a918c", visor_arriba="#e1ecea", visor_abajo="#f2f8f7", rejilla="#7b9791"),
})

# «De dónde viene esta cara»: el paso que creó lo elegido va en amarillo fuerte y los que lo modificaron en suave. Son
# iguales en todos los temas (un resaltado tiene que verse igual en claro y en oscuro): con texto oscuro y borde ámbar
# se leen sobre cualquier fondo del timeline y del navegador.
ORIGEN = {"creo": "#ffd400", "modifico": "#fff1a8", "texto": "#1a1206", "borde": "#9a6b00"}

# Pares (texto, fondo) que tienen que dar al menos MIN_CONTRASTE para que todo se lea.
PARES_CONTRASTE = (
    ("texto", "fondo"), ("texto", "panel"), ("texto", "panel_cabecera"), ("texto", "tarjeta"),
    ("texto", "entrada"), ("texto", "boton"), ("texto", "flotante"), ("texto", "flotante_cabecera"),
    ("texto_tenue", "fondo"), ("texto_tenue", "panel"), ("texto_tenue", "tarjeta"), ("texto_tenue", "flotante"),
    ("enlace", "panel"), ("enlace", "flotante"), ("texto", "hover"), ("texto", "activo"),
    ("seleccion_texto", "seleccion"), ("texto", "menu_fondo"), ("texto", "menu_hover"),
    ("boton_primario_texto", "boton_primario"), ("boton_primario_texto", "boton_primario_hover"),
    ("tooltip_texto", "tooltip_fondo"), ("error", "panel"), ("error", "flotante"), ("error", "fondo"),
    ("aviso", "panel"), ("aviso", "flotante"), ("aviso", "fondo"), ("ok", "panel"), ("ok", "flotante"),
    ("ok", "fondo"), ("texto", "campo_error"), ("texto", "nav_fila"),
)


class ErrorTema(ValueError):
    """Un archivo de tema que no se puede usar (JSON roto, no es un objeto…)."""


# ---------------------------------------------------------------- colores y contraste
_HEX = re.compile(r"#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})")


def normalizar_color(valor):
    """'#ABC' / '#AABBCC' → '#aabbcc'. Cualquier otra cosa → None."""
    if not isinstance(valor, str) or not _HEX.fullmatch(valor.strip()):
        return None
    v = valor.strip().lower()
    return "#" + "".join(c * 2 for c in v[1:]) if len(v) == 4 else v


@lru_cache(maxsize=64)
def rgb_f(color):
    """'#rrggbb' → (r, g, b) en 0..1 (lo que usa el visor OpenGL)."""
    return tuple(int(color[i:i + 2], 16) / 255 for i in (1, 3, 5))


def luminancia(color):
    """Luminancia relativa WCAG de un '#rrggbb'."""
    def canal(c):
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (canal(c) for c in rgb_f(color))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def razon_contraste(a, b):
    """Razón de contraste WCAG entre dos colores (1 a 21)."""
    la, lb = sorted((luminancia(a), luminancia(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def contraste_bajo(colores, minimo=MIN_CONTRASTE):
    """[(texto, fondo, razón)] de los pares de `PARES_CONTRASTE` que no llegan al mínimo."""
    return [(t, f, razon_contraste(colores[t], colores[f])) for t, f in PARES_CONTRASTE
            if razon_contraste(colores[t], colores[f]) < minimo]


# Colores de texto que el usuario puede pisar sobre el tema activo (Preferencias › Apariencia).
COLORES_TEXTO = ("texto", "texto_tenue", "acento")
# Fondos contra los que cada uno tiene que conservar el contraste (el acento se mide como el enlace).
FONDOS_TEXTO = {token: tuple(f for t, f in PARES_CONTRASTE if t == token) for token in ("texto", "texto_tenue")}
FONDOS_TEXTO["acento"] = tuple(f for t, f in PARES_CONTRASTE if t == "enlace")


def colores_texto(colores, valores):
    """(aplicables, rechazos) de los colores de texto elegidos sobre `colores`.
    `valores` es {token: '#rrggbb' o ''} (vacío = el del tema). Un color se rechaza si no es '#rrggbb' o si baja de
    MIN_CONTRASTE contra los fondos de su rol; el del propio tema siempre vale (es el que ya se usa).
    rechazos: [(token, valor, [(fondo, razón)] o texto)]."""
    aplicables, rechazos = {}, []
    for token, valor in valores.items():
        if token not in COLORES_TEXTO or not valor:
            continue
        color = normalizar_color(valor)
        if color is None:
            rechazos.append((token, valor, "no es un color #rrggbb"))
            continue
        if color == colores[token]:
            continue
        bajos = [(f, razon_contraste(color, colores[f])) for f in FONDOS_TEXTO[token]
                 if razon_contraste(color, colores[f]) < MIN_CONTRASTE]
        if bajos:
            rechazos.append((token, valor, bajos))
        else:
            aplicables[token] = color
    return aplicables, rechazos


def aplicar_colores_texto(valores):
    """Pisa los tokens de texto del tema ACTIVO con los colores válidos de `valores` (sin tocar el archivo del tema).
    Devuelve los rechazos: lo que no se aplicó sigue con el color del tema."""
    global _activo
    aplicables, rechazos = colores_texto(_activo["colores"], valores)
    if aplicables:
        _activo = {**_activo, "colores": {**_activo["colores"], **aplicables}}
    return rechazos


ALTO_ESPECTRO_ASPECTO = 112
ALTO_MUESTRAS_ASPECTO = 84
LADO_MUESTRA_COLOR = 20
LADO_MUESTRA_ACTUAL_ASPECTO = 44
ALTO_GRILLA_ASPECTO = 104
ALTO_BIBLIOTECA_ASPECTO = 52
ALTO_TONO_ASPECTO = 90
LADO_PREVIA_ASPECTO = 112
ANCHO_COLUMNA_PREVIA_ASPECTO = 120
SEPARACION_EDITOR_ASPECTO = 10
LADO_CUADRO_OPACIDAD = 4

# Radios y espaciado de las tarjetas (UX-2) y medidas de la pantalla de Inicio (P-256).
RADIO_CHICO, RADIO_MEDIANO, RADIO_GRANDE = 4, 8, 12
ESPACIO_1, ESPACIO_2, ESPACIO_3, ESPACIO_4 = 4, 8, 12, 16
ALTO_MINI_INICIO_ACCION = 52
ALTO_MINI_INICIO_ULTIMO = 190
ALTO_MINI_INICIO_RECIENTE = 124
ALTO_MINI_INICIO_EJEMPLO = 60
ANCHO_MINI_INICIO_EJEMPLO = 80

# ---------------------------------------------------------------- hoja de estilo
# Tipografía base: la fuente y el porcentaje de la interfaz (Preferencias › Apariencia). El 9pt de siempre es el 100 %.
TIPOGRAFIA_DEFECTO = {"fuente": "Segoe UI", "tamano_pct": 100, "fuente_cotas": "", "tamano_cotas_pct": 100}
# Cada tamaño de letra de la plantilla con su valor al 100 %; el porcentaje lo escala.
_TAMANOS_QSS = {"fs9": (9, "pt"), "fs8": (8, "pt"), "px10": (10, "px"), "px11": (11, "px"),
                "px13": (13, "px"), "px14": (14, "px"), "fs11": (11, "pt"), "fs14": (14, "pt")}
_tipografia = dict(TIPOGRAFIA_DEFECTO)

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
QLineEdit, QComboBox, QSpinBox { border-radius: 6px; }
QPushButton { border-radius: 6px; }
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QPushButton:focus { border-color: $acento; }
QGroupBox { border-radius: 8px; }
QListWidget, QTreeWidget { border-radius: 8px; }
QToolButton:hover { background: $hover; border-color: $hover_borde; }
QToolButton:checked { background: $activo; border-color: $activo_borde; }
QToolButton::menu-indicator { image: none; width: 0; }

QScrollBar:vertical { background: transparent; width: 12px; margin: 0; }
QScrollBar:horizontal { background: transparent; height: 12px; margin: 0; }
QScrollBar::handle:vertical { background: $texto_inactivo; min-height: 24px; border-radius: 4px; margin: 2px; }
QScrollBar::handle:horizontal { background: $texto_inactivo; min-width: 24px; border-radius: 4px; margin: 2px; }
QScrollBar::handle:hover { background: $texto_tenue; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; border: 0; background: transparent; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }

#cinta { background: $panel_cabecera; border: 1px solid $borde; border-radius: ${radio_grande}px; margin: 8px 10px 4px 10px; }
#grupo_cinta { background: $flotante; border: 1px solid $borde_suave; border-radius: 10px; }
#grupo_cinta[destacado="true"] { border-color: $acento; background: $seleccion; }
#menu_grupo_flotante { background: $flotante; border: 1px solid $borde; border-radius: 10px; }
#boton_fila_menu { text-align: left; padding: 4px 8px; border-radius: 6px; border: 0; background: transparent; }
#boton_fila_menu:hover { background: $hover; }
#boton_fila_menu:pressed { background: $seleccion; }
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
#titulo_caja { font-size: $fs8; letter-spacing: 0.4px; color: $texto_tenue; }
#atajos_caja, #resultados_caja { background: transparent; border: 0; }
#atajos_caja::item { border-radius: 4px; padding: 2px; }
#atajos_caja::item:hover { background: $hover; }
#atajos_caja::item:selected { background: transparent; color: $texto; }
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

#navegador { background: $panel; border: 1px solid $borde; border-radius: ${radio_grande}px; }
#cabecera_navegador { background: $panel_cabecera; border: 0; border-bottom: 1px solid $borde;
                     border-top-left-radius: ${radio_grande}px; border-top-right-radius: ${radio_grande}px; }
#filtro_navegador { border-radius: 6px; margin: 2px 6px 0 6px; }
#cabecera_navegador QLabel { font-size: $fs8; letter-spacing: 0.3px; }
#arbol_navegador { background: transparent; border: 0; border-bottom-left-radius: ${radio_grande}px;
                    border-bottom-right-radius: ${radio_grande}px; }

#barra_navegacion { background: $fondo; border: 1px solid $borde; }
#barra_navegacion QToolButton { padding: 2px; }
#separador_barra { background: $borde; }

#barra_timeline QListWidget { background: transparent; border: 0; }
#barra_timeline QListWidget::item { border-radius: 2px; }
#barra_timeline QListWidget::item:selected { background: $seleccion; }
#estado_timeline { color: $texto_tenue; padding-right: 8px; }
#selector_unidades { color: $texto_tenue; padding: 2px 8px; border-radius: 4px; }
#selector_unidades:hover { color: $texto; }

#arbol_preferencias { background: $panel; border: 1px solid $borde; border-radius: 10px; }
#buscar_preferencias { margin: 0 0 4px 0; }
#contenido_preferencias { background: $panel; border: 1px solid $borde; border-radius: ${radio_grande}px; }
#pie_preferencias { border-top: 1px solid $borde_suave; margin-top: 6px; }
#dlg_preferencias QTreeWidget::item { padding: 4px 2px; }
#dlg_preferencias QTreeWidget::item:selected { background: $seleccion; color: $seleccion_texto; }
#cabecera_pref { border: 1px solid $borde; background: $flotante; padding: 3px; }
#pagina_pref { border: 1px solid $borde; background: $flotante; }
#boton_primario { background: $boton_primario; color: $boton_primario_texto; border: 1px solid $boton_primario;
                  padding: 4px 14px; }
#boton_primario:hover { background: $boton_primario_hover; }
#boton_primario:disabled { background: $flotante_cabecera; color: $texto_tenue; border: 1px solid $borde_suave; }

#panel_comando { background: $flotante; border: 1px solid $borde; border-radius: ${radio_mediano}px; }
#cabecera_comando { background: $flotante_cabecera; border-bottom: 1px solid $borde_suave; }
#titulo_comando { font-weight: 600; letter-spacing: 0.3px; }
#icono_cmd { background: $seleccion; border-radius: 6px; }
#pie_comando { color: $texto_tenue; padding: 3px 8px 5px 8px; }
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
#panel_comando QLineEdit, #panel_comando QComboBox, #panel_comando QSpinBox { padding: 4px 8px; border-radius: 6px; }
#panel_comando QPushButton { border-radius: 6px; border: 1px solid $borde; background: $entrada; padding: 5px 14px; }
#panel_comando #boton_primario { background: $boton_primario; color: $boton_primario_texto; border: 1px solid $boton_primario; }
#panel_comando QLineEdit[error_aspecto="true"] { border-color: $error; background: $campo_error; }
#panel_comando QScrollArea, #panel_comando QScrollArea > QWidget > QWidget { background: transparent; }
#panel_flotante QScrollArea, #panel_flotante QScrollArea > QWidget > QWidget { background: transparent; }
#mensaje_comando { color: $error; }
#aviso_comando { color: $aviso; }
#grupo_cmd { color: $texto_tenue; font-weight: 600; border-bottom: 1px solid $borde_suave; padding-top: 4px; }
#seccion_cmd { border: none; background: transparent; font-weight: 600; text-align: left; padding: 3px 0; }
#seccion_cmd:hover { color: $enlace; }
#resumen_seccion { color: $texto_tenue; padding-left: 18px; }
#opcion_cmd { border: 1px solid transparent; background: transparent; padding: 3px 6px; border-radius: 6px; }
#opcion_cmd:hover { background: $activo; }
#opcion_cmd:checked { border: 1px solid $enlace; background: $activo; }
#alternar_cmd { border: 1px solid $borde; border-radius: 3px; background: transparent; padding: 2px; }
#alternar_cmd:hover { background: $activo; }
#alternar_cmd:checked { border: 1px solid $enlace; background: $activo; }
#pestanas_cmd::tab { padding: 3px 10px; }
#pestanas_cmd::tab:selected { font-weight: 600; border-bottom: 2px solid $acento; }

#panel_comentarios { background: $flotante; border: 1px solid $borde; }
#panel_comentarios QLabel { color: $texto_tenue; font-size: $px10; letter-spacing: 0.5px; }
#panel_comentarios QToolButton { border: none; color: $texto_tenue; font-size: $px13; padding: 0 4px; }
#panel_comentarios QListWidget { border: none; border-top: 1px solid $borde_suave; font-size: $px11; }

#paleta_boceto { background: $fondo; border: 1px solid $borde; }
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
#tarjeta_inicio[primaria="true"] { background: $boton_primario; border-color: $boton_primario; }
#tarjeta_inicio[primaria="true"]:hover { background: $boton_primario_hover; border-color: $boton_primario_hover; }
#tarjeta_inicio[primaria="true"]:focus { border: 2px solid $texto; }
#tarjeta_inicio[primaria="true"] QLabel { color: $boton_primario_texto; }
#inicio_unidad { background: transparent; color: $boton_primario_texto; border: 1px solid $boton_primario_texto;
                 border-radius: ${radio_mediano}px; padding: 2px 10px; }
#inicio_unidad:hover { background: $boton_primario_hover; }
#inicio_unidad:checked { background: $tarjeta; color: $texto; border-color: $tarjeta; }
#inicio_buscar { background: $entrada; border: 1px solid $borde; border-radius: ${radio_mediano}px;
                 padding: 4px 8px; placeholder-text-color: $texto_tenue; }  /* sin esto Qt lo atenúa al 50 % */
#inicio_buscar:focus { border-color: $acento; }
#inicio_filtro { background: $entrada; border: 1px solid $borde; border-radius: ${radio_mediano}px;
                 padding: 3px 12px; }
#inicio_filtro:hover { background: $hover; border-color: $hover_borde; }
#inicio_filtro:checked { background: $seleccion; color: $seleccion_texto; border-color: $seleccion_borde; }
#pantalla_inicio #boton_primario { border-radius: ${radio_mediano}px; padding: 6px 18px; font-weight: 600; }

#AvisoFlotante { background: $flotante; border: 1px solid $borde; border-radius: 2px; }
#AvisoFlotante QLabel { background: transparent; }
#AvisoFlotante QToolButton { border: none; color: $texto_tenue; font-size: $px14; }
#lista_radial { background: $menu_fondo; border: 1px solid $menu_borde; }
#lista_radial #linea_radial { border: none; border-top: 1px solid $borde_suave; margin: 3px 6px 0 6px; }

QLabel[rol="tenue"] { color: $texto_tenue; }
QLabel[rol="titulo"] { font-weight: bold; }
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


def generar_qss(colores, tipografia=None):
    """Hoja de estilo de la aplicación para un dict de tokens COMPLETO. Falta un token → KeyError.
    `tipografia` (opcional) lleva «fuente» y «tamano_pct»: los tamaños de letra de la plantilla salen de ahí."""
    tip = {**TIPOGRAFIA_DEFECTO, **(tipografia or {})}
    valores = dict(colores)
    valores["radio_grande"], valores["radio_mediano"] = RADIO_GRANDE, RADIO_MEDIANO
    # el nombre va entre comillas en la hoja de estilo: se sacan las comillas y el control (una fuente del API no
    # puede inyectar reglas en el QSS)
    valores["fuente"] = re.sub(r'["\\\x00-\x1f]', "", str(tip["fuente"] or TIPOGRAFIA_DEFECTO["fuente"])).strip()
    pct = float(tip["tamano_pct"] or 100)
    for token, (base, unidad) in _TAMANOS_QSS.items():
        valores[token] = _tamano(base, unidad, pct)
    return PLANTILLA_QSS.substitute(valores)


def tipografia():
    """La tipografía ACTIVA: fuente y porcentaje de la interfaz, y los del texto del boceto."""
    return dict(_tipografia)


def activar_tipografia(valores=None):
    """Fija la tipografía ACTIVA (la usan qss_activo y qfont_cotas). Sin argumento vuelve a la de fábrica."""
    global _tipografia
    _tipografia = {**TIPOGRAFIA_DEFECTO, **(valores or {})}


def qfont_cotas(tamano=9):
    """QFont de las cotas y etiquetas dibujadas a mano: la fuente elegida (o la de la interfaz) con el tamaño de
    siempre escalado por el porcentaje del boceto. Al 100 % es el mismo QFont("Segoe UI", tamano) de siempre."""
    from PySide6.QtGui import QFont
    f = QFont(_tipografia["fuente_cotas"] or _tipografia["fuente"] or TIPOGRAFIA_DEFECTO["fuente"])
    puntos = tamano * _tipografia["tamano_cotas_pct"] / 100
    if float(puntos).is_integer():
        f.setPointSize(int(puntos))
    else:
        f.setPointSizeF(puntos)
    return f


def paleta(colores):
    """QPalette equivalente: lo que no pinta el QSS (casillas, flechas, scrollbars, diálogos estándar)."""
    from PySide6.QtGui import QColor, QPalette
    c = {k: QColor(v) for k, v in colores.items()}
    p = QPalette()
    R = QPalette
    for rol, clave in ((R.Window, "fondo"), (R.WindowText, "texto"), (R.Base, "entrada"), (R.AlternateBase, "panel"),
                       (R.Text, "texto"), (R.Button, "boton"), (R.ButtonText, "texto"), (R.BrightText, "texto"),
                       (R.Highlight, "seleccion"), (R.HighlightedText, "seleccion_texto"), (R.Link, "enlace"),
                       (R.LinkVisited, "enlace"), (R.ToolTipBase, "tooltip_fondo"), (R.ToolTipText, "tooltip_texto"),
                       (R.PlaceholderText, "texto_tenue"), (R.Mid, "borde"), (R.Midlight, "borde_suave"),
                       (R.Light, "hover"), (R.Dark, "borde"), (R.Shadow, "tooltip_fondo")):
        p.setColor(rol, c[clave])
    for rol in (R.WindowText, R.Text, R.ButtonText):
        p.setColor(R.Disabled, rol, c["texto_inactivo"])
    p.setColor(R.Disabled, R.HighlightedText, c["texto_inactivo"])
    return p


# ---------------------------------------------------------------- temas del usuario
def carpeta_temas(crear=False):
    """Carpeta de los temas del usuario (`OMNICAD_TEMAS_DIR` la reemplaza). Con `crear` se asegura que exista."""
    carpeta = Path(os.environ[VAR_CARPETA]) if os.environ.get(VAR_CARPETA) else carpeta_datos() / "temas"
    if crear:
        carpeta.mkdir(parents=True, exist_ok=True)
    return carpeta


def completar(base, colores):
    """Tokens de `base` (clave de un tema incluido) pisados por los válidos de `colores`.
    Devuelve (colores completos, avisos): las claves desconocidas y los valores que no son '#rrggbb' se ignoran."""
    if base not in INCLUIDOS:
        raise KeyError(base)
    salida, avisos = dict(INCLUIDOS[base]["colores"]), []
    if not isinstance(colores, dict):
        return salida, ["«colores» tiene que ser un objeto {nombre: \"#rrggbb\"}"]
    for clave, valor in colores.items():
        if clave not in DESCRIPCION_COLORES:
            avisos.append(f"el color «{clave}» no existe (se ignora)")
            continue
        color = normalizar_color(valor)
        if color is None:
            avisos.append(f"«{clave}»: «{valor}» no es un color #rrggbb (se usa el de la base)")
            continue
        salida[clave] = color
    return salida, avisos


def tema_desde_dict(datos, clave, nombre_defecto):
    """Valida el contenido de un archivo de tema. Devuelve (tema, avisos) o lanza ErrorTema."""
    if not isinstance(datos, dict):
        raise ErrorTema("el archivo tiene que ser un objeto JSON {\"nombre\": ..., \"base\": ..., \"colores\": {...}}")
    avisos = []
    base = datos.get("base", DEFECTO)
    if base not in INCLUIDOS:
        avisos.append(f"la base «{base}» no existe; se usa «{DEFECTO}» (bases: {', '.join(INCLUIDOS)})")
        base = DEFECTO
    colores, extra = completar(base, datos.get("colores", {}))
    nombre = datos.get("nombre")
    nombre = nombre.strip() if isinstance(nombre, str) and nombre.strip() else nombre_defecto
    return {"clave": clave, "nombre": nombre, "base": base, "colores": colores, "usuario": True}, avisos + extra


def leer_archivo(ruta):
    """Un archivo de tema → (tema, avisos). Lanza ErrorTema si no se puede usar."""
    ruta = Path(ruta)
    try:
        datos = json.loads(ruta.read_text(encoding="utf-8-sig"))
    except OSError as e:
        raise ErrorTema(f"no se pudo leer ({e.strerror or e})") from None
    except ValueError as e:
        raise ErrorTema(f"no es un JSON válido ({e})") from None
    return tema_desde_dict(datos, PREFIJO_USUARIO + ruta.stem, ruta.stem)


# Temas que declaran los plugins (`Plugin.tema`, SDK 1.37): plugin_<id>__<nombre> → tema. Los llena y vacía `sdk`.
PLUGINS = {}


def temas_usuario(carpeta=None):
    """Los temas de la carpeta del usuario: ({clave: tema}, avisos). Un archivo inválido se ignora con un aviso."""
    carpeta = Path(carpeta) if carpeta is not None else carpeta_temas()
    temas, avisos = {}, []
    if not carpeta.is_dir():
        return temas, avisos
    for ruta in sorted(carpeta.glob("*.json"), key=lambda r: r.name.lower()):
        try:
            tema, extra = leer_archivo(ruta)
        except ErrorTema as e:
            avisos.append(f"Tema «{ruta.name}» ignorado: {e}")
            continue
        temas[tema["clave"]] = tema
        avisos += [f"Tema «{ruta.name}»: {a}" for a in extra]
    return temas, avisos


def disponibles(carpeta=None):
    """[(clave, nombre, es_del_usuario)] de los temas elegibles (el del sistema y los incluidos primero) y los avisos
    al leer la carpeta."""
    usuario, avisos = temas_usuario(carpeta)
    lista = [(SISTEMA, "Tema del sistema", False)]
    lista += [(k, t["nombre"], False) for k, t in INCLUIDOS.items()]
    lista += [(k, f"{t['nombre']} ({t['plugin']})", False) for k, t in PLUGINS.items()]
    return lista + [(k, t["nombre"], True) for k, t in usuario.items()], avisos


def esquema_sistema():
    """«claro» u «oscuro», como lo tiene el sistema operativo (Qt lo informa en Windows, macOS y GNOME)."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QGuiApplication
    app = QGuiApplication.instance()
    esquema = app.styleHints().colorScheme() if app is not None else Qt.ColorScheme.Unknown
    return "claro" if esquema == Qt.ColorScheme.Light else "oscuro"


def tema_del_sistema():
    """La clave del tema incluido que corresponde al esquema del sistema (el de fábrica si no lo informa)."""
    return "claro_moderno" if esquema_sistema() == "claro" else DEFECTO


def existe(clave, carpeta=None):
    """Si `clave` es un tema elegible en esta PC: el del sistema, uno incluido, uno de un plugin o uno del usuario."""
    return clave == SISTEMA or clave in INCLUIDOS or clave in PLUGINS or clave in temas_usuario(carpeta)[0]


def resolver(clave, carpeta=None):
    """Tema completo de una clave: (tema, avisos). Una clave desconocida cae al tema de fábrica con un aviso."""
    usuario, avisos = temas_usuario(carpeta)
    if clave == SISTEMA:
        base = tema_del_sistema()
        t = INCLUIDOS[base]
        return {"clave": SISTEMA, "nombre": "Tema del sistema", "base": base, "colores": dict(t["colores"]),
                "usuario": False}, avisos
    if clave in INCLUIDOS:
        t = INCLUIDOS[clave]
        return {"clave": clave, "nombre": t["nombre"], "base": clave, "colores": dict(t["colores"]),
                "usuario": False}, avisos
    if clave in PLUGINS:
        return {**PLUGINS[clave], "colores": dict(PLUGINS[clave]["colores"])}, avisos
    if clave in usuario:
        return usuario[clave], avisos
    t = INCLUIDOS[DEFECTO]
    return ({"clave": DEFECTO, "nombre": t["nombre"], "base": DEFECTO, "colores": dict(t["colores"]),
             "usuario": False},
            avisos + [f"No se encontró el tema «{clave}»: se usa «{t['nombre']}»."])


def exportar_plantilla(ruta, clave=None, nombre=None):
    """Escribe un tema como archivo JSON con TODOS sus colores, para que el usuario lo edite y cree el suyo."""
    tema, _ = resolver(clave or clave_activa())
    nombre = nombre or f"Mi tema ({tema['nombre']})"
    contenido = {"nombre": nombre, "base": tema["base"], "colores": tema["colores"]}
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(json.dumps(contenido, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return ruta


def ruta_plantilla_nueva(carpeta=None):
    """Un nombre de archivo libre en la carpeta de temas (mi_tema.json, mi_tema_2.json…)."""
    carpeta = Path(carpeta) if carpeta is not None else carpeta_temas()
    ruta, n = carpeta / "mi_tema.json", 2
    while ruta.exists():
        ruta, n = carpeta / f"mi_tema_{n}.json", n + 1
    return ruta


# ---------------------------------------------------------------- tema activo
_activo = dict(resolver(DEFECTO, Path(os.devnull))[0])          # (el valor de fábrica; la app lo cambia con activar)
_observadores = []


def activo():
    """Los tokens del tema ACTIVO (dict clave → '#rrggbb'). Los widgets que pintan a mano lo leen en cada pintado."""
    return _activo["colores"]


def fila_oscura(colores):
    """True si el fondo de las filas del Navegador (`nav_fila`) de esta paleta es oscuro."""
    return luminancia(colores["nav_fila"]) < 0.18


def colores_navegador(oscuro=None):
    """Paleta legible sobre el lienzo; con otro entorno, conserva su claridad."""
    c = activo()
    if oscuro is not None and fila_oscura(c) != oscuro:
        c = INCLUIDOS["oscuro_moderno" if oscuro else "claro_moderno"]["colores"]
    c = dict(c)
    # Ocultar no desactiva la fila: el texto debe seguir siendo legible.
    c["nav_oculto"] = c["texto_tenue"] if razon_contraste(c["texto_tenue"], c["nav_fila"]) >= MIN_CONTRASTE else c["texto"]
    return c


def color(clave):
    return _activo["colores"][clave]


def clave_activa():
    return _activo["clave"]


def nombre_activo():
    return _activo["nombre"]


def observar(funcion):
    """`funcion()` se llama cada vez que cambia el tema activo (la vista 3D actualiza su fondo)."""
    _observadores.append(funcion)
    return funcion


def activar(clave, carpeta=None):
    """Elige el tema `clave` (incluido o del usuario). Devuelve los avisos (archivos inválidos, tema no encontrado)."""
    global _activo
    tema, avisos = resolver(clave, carpeta)
    _activo = tema
    for f in list(_observadores):
        f()
    return avisos


def poner_rol(widget, rol):
    """Le da a un widget su «rol» de estilo (ver QLabel[rol=...] en la plantilla) y lo repinta con el QSS vigente."""
    widget.setProperty("rol", rol)
    estilo = widget.style()
    estilo.unpolish(widget)
    estilo.polish(widget)


def qss_activo():
    return generar_qss(activo(), _tipografia)


def aplicar_a_app(app):
    """Estilo Fusion (respeta la paleta en todos los widgets) + paleta + QSS del tema activo en la aplicación."""
    from shiboken6 import isValid

    from . import iconos_tema
    iconos_tema.instalar()          # los íconos oscuros se ven sobre un tema oscuro (se fija con el tema de arranque)
    if not getattr(app, "_filtro_radio_tarjetas", None):
        # UX-TARJETAS: el QSS redondea el borde pero no recorta el fondo; la máscara redondeada sí.
        from PySide6.QtCore import QEvent, QObject
        from PySide6.QtGui import QRegion

        radios = {"panel_comando": RADIO_MEDIANO, "panel_flotante": RADIO_MEDIANO, "cinta": RADIO_GRANDE,
                  "navegador": RADIO_GRANDE, "menu_grupo_flotante": 10,
                  "contenido_preferencias": RADIO_GRANDE, "arbol_preferencias": 10}

        def _region_redondeada(ancho, alto, radio):
            # Muestreo fino del arco: con pocos puntos la esquina sale en chaflán, no redonda.
            import math

            from PySide6.QtCore import QPoint

            puntos = []
            for cx, cy, a0 in ((ancho - 1 - radio, 1 + radio, 270), (ancho - 1 - radio, alto - 1 - radio, 0),
                               (1 + radio, alto - 1 - radio, 90), (1 + radio, 1 + radio, 180)):
                for paso in range(16):
                    ang = math.radians(a0 + paso * 90 / 15)
                    puntos.append(QPoint(round(cx + radio * math.cos(ang) + 0.5), round(cy + radio * math.sin(ang) + 0.5)))
            return QRegion(puntos)

        class _FiltroRadio(QObject):
            def eventFilter(self, obj, evento):
                radio = radios.get(obj.objectName()) if evento.type() == QEvent.Resize else None
                if radio and isValid(obj) and obj.width() > 2 * radio and obj.height() > 2 * radio:
                    region = _region_redondeada(obj.width(), obj.height(), radio)
                    if obj.mask() != region:      # sin este corte, setMask redispara Resize y se recursa
                        obj.setMask(region)
                return super().eventFilter(obj, evento)

        app._filtro_radio_tarjetas = _FiltroRadio(app)
        app.installEventFilter(app._filtro_radio_tarjetas)
    # B-928: el QSS genera eventos masivos que cruzan a Python aunque el registro los ignore.
    filtros = tuple(f for f in getattr(app, "_filtros_registro_uso", ()) if isValid(f))
    for filtro in filtros:
        app.removeEventFilter(filtro)
    try:
        if app.style().objectName().lower() != "fusion":
            app.setStyle("Fusion")
        app.setPalette(paleta(activo()))
        app.setStyleSheet(qss_activo())
    finally:
        for filtro in filtros:
            if isValid(filtro) and filtro in app._filtros_registro_uso:
                app.installEventFilter(filtro)
