# -*- coding: utf-8 -*-
"""Atajos de teclado de la ventana (P-165), sin Qt: los usan la página «Atajos de teclado» de Preferencias y las
herramientas `list_shortcuts` / `set_shortcut` / `reset_shortcuts`. Equivale a «Change Keyboard Shortcut» de Fusion.

Lo elegido se guarda en la preferencia `atajos/teclas` (JSON clave → combinación, solo lo que difiere de fábrica;
"" = sin atajo), la misma que usa «Más › Cambiar atajo de teclado» de la ventana.
"""
import json
import re

from collections.abc import Mapping

from . import catalogo_atajos

# P-478: teclas que solo valen con la tarjeta Mover/copiar abierta (no son comandos de la ventana, por eso no están en
# `catalogo_atajos`): clave -> (título, combinación de fábrica). `MoverCopiar.tecla` las lee de acá.
TARJETA = {"mover_x_mas": ("Mover/copiar: mover +X", "Right"), "mover_x_menos": ("Mover/copiar: mover -X", "Left"),
           "mover_y_mas": ("Mover/copiar: mover +Y", "Up"), "mover_y_menos": ("Mover/copiar: mover -Y", "Down"),
           "mover_z_mas": ("Mover/copiar: mover +Z", "PgUp"), "mover_z_menos": ("Mover/copiar: mover -Z", "PgDown")}

# P-671: los comandos de la ventana de RENDERIZAR, sin tecla de fábrica («Aspecto» usa la de Diseño).
RENDER = {f"render_{clave}": (f"Render: {titulo}", "") for clave, titulo in (
    ("escena", "configuración de escena"), ("lienzo", "renderizar en el lienzo"),
    ("config_lienzo", "configuración del lienzo"), ("capturar", "capturar imagen"), ("renderizar", "renderizar"),
    ("foto", "foto de la pieza"), ("galeria", "galería de renders"), ("terminar", "terminar"),
    ("vista_iso", "vista isométrica"), ("vista_frente", "vista de frente"), ("vista_arriba", "vista de arriba"),
    ("vista_derecha", "vista de la derecha"))}
PROPIAS = {**TARJETA, **RENDER}          # las que no salen de la ventana de Diseño


class _Catalogo(Mapping):
    """Los comandos de la ventana más las teclas de tarjeta y de Render, siempre al día (el SDK agrega al primero)."""

    def __getitem__(self, clave):
        return PROPIAS[clave] if clave in PROPIAS else catalogo_atajos.CATALOGO[clave]

    def __iter__(self):
        yield from catalogo_atajos.CATALOGO
        yield from PROPIAS

    def __len__(self):
        return len(catalogo_atajos.CATALOGO) + len(PROPIAS)


CATALOGO = _Catalogo()

_MODIFICADORES = ("Meta", "Ctrl", "Alt", "Shift")          # el orden en que Qt los escribe
_ALIAS = {"control": "Ctrl", "ctrl": "Ctrl", "alt": "Alt", "shift": "Shift", "mayus": "Shift", "meta": "Meta",
          "escape": "Esc", "esc": "Esc", "delete": "Del", "del": "Del", "supr": "Del", "insert": "Ins", "ins": "Ins",
          "pageup": "PgUp", "pgup": "PgUp", "pagedown": "PgDown", "pgdown": "PgDown", "return": "Return",
          "enter": "Enter", "space": "Space", "espacio": "Space", "tab": "Tab", "backspace": "Backspace",
          "up": "Up", "down": "Down", "left": "Left", "right": "Right", "home": "Home", "end": "End"}
_TECLA = re.compile(r"^(F([1-9]|1[0-9]|2[0-4])|[A-Z0-9]|[`~!@#$%^&*()\-_=+\[\]{};:'\",.<>/?\\|])$")


def normalizar(texto):
    """'control+shift+s' → 'Ctrl+Shift+S' (el texto portable de Qt). None si no es una combinación válida
    (una sola tecla con a lo sumo los modificadores); "" = sin atajo."""
    texto = (texto or "").strip()
    if not texto:
        return ""
    if texto == "+" or texto.endswith("++"):       # la tecla es «+» ('Ctrl++')
        mods, tecla = [m for m in texto[:-1].split("+") if m], "+"
    else:
        *mods, tecla = [p.strip() for p in texto.split("+")]
    if not tecla:
        return None
    nombres = []
    for m in mods:
        n = _ALIAS.get(m.lower())
        if n not in _MODIFICADORES or n in nombres:
            return None
        nombres.append(n)
    tecla = _ALIAS.get(tecla.lower(), tecla.upper() if len(tecla) == 1 else tecla.upper())
    if tecla in ("Ctrl", "Alt", "Shift", "Meta"):
        return None
    if not (tecla in _ALIAS.values() or _TECLA.match(tecla)):
        return None
    return "+".join([m for m in _MODIFICADORES if m in nombres] + [tecla])


def de_plugin(clave):
    """Un comando de plugin no está en los catálogos: lo suyo se conserva aunque esté desactivado (B-951)."""
    return clave.startswith("plugin_")


def ajenas(teclas):
    """Lo de comandos de plugin: no se muestra, pero se vuelve a guardar tal cual."""
    return {c: t for c, t in teclas.items() if de_plugin(c)}


def leer(texto):
    """{clave: combinación} de la preferencia `atajos/teclas`; un JSON roto, ajeno o con valores inválidos se ignora."""
    try:
        datos = json.loads(texto or "{}")
    except (ValueError, RecursionError):
        return {}
    if not isinstance(datos, dict):
        return {}
    return {str(c): n for c, t in datos.items() if (c in CATALOGO or de_plugin(str(c))) and isinstance(t, str)
            and (n := normalizar(t)) is not None}


def efectivos(teclas):
    """{clave: combinación vigente} de los comandos que se ofrecen: la elegida o la de fábrica. Los ocultos de fábrica
    (P-570) no entran: no tienen fila en la página, así que no pueden chocar con nadie (B-1332)."""
    from .cinta_personal import OCULTOS_DE_FABRICA
    return {c: normalizar(teclas.get(c, d)) or "" for c, (_t, d) in CATALOGO.items() if c not in OCULTOS_DE_FABRICA}


def contexto(clave):
    """«boceto» para las herramientas del boceto (sk_*), «diseno» para el resto: dentro del boceto las suyas tapan a las
    del mismo atajo de la ventana (`ModoBoceto._tapar_atajos`), así que solo chocan entre las del mismo contexto."""
    return "boceto" if clave.startswith("sk_") else "diseno"


def choques(efectivo):
    """{clave: [claves que usan su misma combinación en su contexto]} solo de los comandos en choque."""
    por_tecla = {}
    for c, t in efectivo.items():
        if t:
            por_tecla.setdefault((contexto(c), t), []).append(c)
    return {c: [o for o in cs if o != c] for cs in por_tecla.values() if len(cs) > 1 for c in cs}


def titulo(clave):
    return CATALOGO[clave][0]


def area(clave):
    """Dónde vive el comando, para distinguir los de título repetido (H-123): la sección de la cinta («Boceto › Crear»)
    y, si no está en ninguna, por su clave (sk_r_ = restricciones del boceto, _malla, _sup)."""
    from .catalogo_cinta import SECCIONES
    for sec, claves in SECCIONES.items():
        if clave in claves and sec.split("/")[0] in ("BOCETO", "SÓLIDO", "SUPERFICIE", "MALLA"):
            return " › ".join(p.capitalize() for p in sec.split("/"))
    if clave.startswith("sk_r_"):
        return "Boceto › Restricciones"
    return ("Boceto" if clave.startswith("sk_") else "Malla" if clave.endswith("_malla")
            else "Superficie" if clave.endswith("_sup") else "Sólido")


def nombre(clave):
    """El título que se muestra: con su área entre paréntesis solo si otro comando visible se llama igual (H-123)."""
    from .cinta_personal import OCULTOS_DE_FABRICA
    t = titulo(clave).rstrip("…")
    repetido = any(c != clave and c not in OCULTOS_DE_FABRICA and titulo(c).rstrip("…") == t for c in CATALOGO)
    return f"{t} ({area(clave)})" if repetido else t


def diferencias(efectivo):
    """Lo que hay que guardar: solo los comandos cuya combinación difiere de la de fábrica."""
    return {c: t for c, t in efectivo.items() if t != (normalizar(CATALOGO[c][1]) or "")}
