# -*- coding: utf-8 -*-
"""Cinta personalizable (P-164), sin Qt: cuántos botones grandes lleva cada sección de la cinta y en qué orden, más la
sección «FAVORITAS» que cada persona llena (como «Pin to toolbar» de Fusion). Lo usan la página «Cinta» de Preferencias y
las herramientas `get_ribbon` / `set_ribbon_section` / `reset_ribbon`.

Lo elegido se guarda en la preferencia `cinta/personal` (JSON «PESTAÑA/GRUPO» → lista de claves de comando); una sección
que no está ahí queda como de fábrica.

Catálogo (P-394): la clave de comando es el ID estable de cada herramienta, nativa o de plugin
(`plugin_<ID>__<nombre>`). La preferencia `cinta/catalogo` guarda, por herramienta, si está oculta y en qué contextos
de las sugerencias aparece. Ocultar no desregistra: siguen el atajo, el buscador, la API y editar sus pasos.
"""
import json

from .atajos import de_plugin
from .catalogo_atajos import CATALOGO as COMANDOS
from .catalogo_cinta import SECCIONES

# P-570: «Patrón» lo reemplaza el plugin de fábrica Patrones PRO. Estos comandos siguen registrados (editar los pasos viejos,
# la API, el MCP y la CLI) pero ya no se ofrecen: ni cinta, ni buscador, ni lista de la cinta o de los atajos. P-572: «Patrón
# circular» (el de Superficie › Crear) también.
OCULTOS_DE_FABRICA = frozenset({"patron_rectangular_3d", "patron_circular_3d", "patron_ruta", "patron_puntos",
                                "multitransformar"})
MAXIMO_BOCETO = 14
MAXIMO = 8          # botones grandes por sección: con más, la cinta no entra en una pantalla de 1024 px

# Comandos sugeridos según lo elegido (PL5), por contexto y en orden de prioridad. «cara_plana» además de «cara».
SUGERIDOS = {
    "cara_plana": ("extruir_cara",),
    "cara": ("pulsar_tirar", "desfase", "vaciado", "aspecto", "medir"),
    "arista": ("empalme_3d", "chaflan_3d", "desfase", "medir"),
    "perfil": ("extruir", "revolucion"),
    "cuerpo": ("mover_copiar", "aspecto", "material_fisico", "quitar"),
}
CONTEXTOS = tuple(SUGERIDOS)
EXTRAS = 2          # lugares de la tira que pueden tomar las herramientas agregadas (plugins o elegidas)
NO_OCULTABLES = ("sk_terminar", "sk_terminar_auto")          # sin ellas no se sale del boceto


# UX-16, modo simple: cada sección deja un botón grande (el de uso más común, el primero de fábrica) salvo estas; así una
# pestaña lleva 12 como mucho. El resto sigue en el menú de cada grupo. shortcut: BOCETO conserva crear y modificar enteros
# (P-187, a la vista como en Fusion; las restricciones van en la barra de abajo, B-2340).
SIMPLE = {
    **{s: SECCIONES[s] for s in ("BOCETO/CREAR", "BOCETO/MODIFICAR")},
    "SÓLIDO/CREAR": ["extruir", "revolucion", "agujero", "boceto"],
    "SÓLIDO/MODIFICAR": ["empalme_3d", "mover_copiar", "mover_facil"],
    "SUPERFICIE/CREAR": ["boceto", "sup_extruir", "sup_revolucion", "parche"],
    "SUPERFICIE/MODIFICAR": ["recortar_sup", "coser"],
    "MALLA/CREAR": ["insertar_malla", "malla_teselar"],
    "MALLA/PREPARAR": ["reparar_malla", "limpiar_malla"],
    "PLÁSTICO/CREAR": ["boceto", "saliente"],
    "PLÁSTICO/MODIFICAR": ["vaciado", "empalme_3d"],
    "UTILIDADES/COMPLEMENTOS": ["plugins", "secuencias", "macro_grabar"],
}


def de_modo(seccion, simple):
    """Los botones grandes de fábrica de la sección en el modo de la interfaz (`interfaz/modo`)."""
    base = SECCIONES.get(seccion, [])
    return list(SIMPLE.get(seccion, base[:1]) if simple else base)


def maximo(seccion):
    """Botones grandes que admite la sección: MAXIMO, o los de fábrica si son más (P-187). BOCETO tiene dos grupos
    anchos (B-2340): lleva MAXIMO_BOCETO, así a los de fábrica se les puede anclar más."""
    tope = MAXIMO_BOCETO if seccion.startswith("BOCETO/") else MAXIMO
    return max(tope, len(SECCIONES.get(seccion, ())))


def leer(texto):
    """{sección: [claves]} de la preferencia; un JSON roto, secciones que no existen, comandos que no existen, repetidos
    o más de MAXIMO se ignoran."""
    try:
        datos = json.loads(texto or "{}")
    except (ValueError, RecursionError):
        return {}
    if not isinstance(datos, dict):
        return {}
    salida = {}
    for seccion, claves in datos.items():
        if seccion in SECCIONES and isinstance(claves, list):
            limpias = list(dict.fromkeys(c for c in claves if isinstance(c, str) and existe(c)))
            salida[seccion] = limpias[:maximo(seccion)]
    return salida


def efectivas(personal):
    """{sección: [claves vigentes]} de todas las secciones."""
    return {s: list(personal.get(s, base)) for s, base in SECCIONES.items()}


def diferencias(efectiva):
    """Lo que hay que guardar: solo las secciones que difieren de fábrica."""
    return {s: c for s, c in efectiva.items() if c != SECCIONES[s]}


def titulo(clave):
    return COMANDOS[clave][0] if clave in COMANDOS else "Comando de plugin"


def validar(seccion, claves):
    """La lista limpia para `seccion`, o un texto con el motivo si no sirve."""
    if seccion not in SECCIONES:
        return "No existe la sección «%s»." % seccion
    if not isinstance(claves, list) or not all(isinstance(c, str) for c in claves):
        return "Las herramientas van en una lista de claves de comando."
    malas = [c for c in claves if not existe(c)]
    if malas:
        return "No existe el comando «%s»." % malas[0]
    if len(set(claves)) != len(claves):
        return "Hay herramientas repetidas."
    if len(claves) > maximo(seccion):
        return "Una sección lleva como mucho %d botones." % maximo(seccion)
    return None


def existe(clave):
    return clave in COMANDOS and clave not in OCULTOS_DE_FABRICA or de_plugin(clave)


def leer_catalogo(texto):
    """{clave: {"visible": False, "contextos": [...]}} de `cinta/catalogo`; lo roto o desconocido se ignora."""
    try:
        datos = json.loads(texto or "{}")
    except (ValueError, RecursionError):
        return {}
    salida = {}
    for clave, d in datos.items() if isinstance(datos, dict) else ():
        if not existe(clave) or not isinstance(d, dict):
            continue
        limpio = {}
        if d.get("visible") is False and clave not in NO_OCULTABLES:
            limpio["visible"] = False
        if isinstance(d.get("contextos"), list):
            limpio["contextos"] = [c for c in CONTEXTOS if c in d["contextos"]]
        if limpio:
            salida[clave] = limpio
    return salida


def ocultas(catalogo):
    return {clave for clave, d in catalogo.items() if d.get("visible") is False}


def de_plugins():
    """{clave: (sección declarada o None, contextos declarados)} de los comandos de plugin cargados."""
    from ..sdk import UBICACIONES
    return UBICACIONES


def menus_de_plugins():
    """{clave: {plugin, titulo, seccion, herramientas}} de los submenús que declaran los plugins (SDK 1.38)."""
    from ..sdk import MENUS
    return MENUS


def clic_derecho(lugar, catalogo):
    """Claves de las herramientas de plugin que piden el clic derecho de `lugar` (SDK 1.58), sin las ocultas."""
    from ..sdk import CLIC_DERECHO
    fuera = ocultas(catalogo)
    return [c for c, lugares in CLIC_DERECHO.items() if lugar in lugares and c not in fuera]


def lugares_de(clave):
    """En qué lugares del clic derecho declaró el plugin su herramienta (SDK 1.58)."""
    from ..sdk import CLIC_DERECHO
    return list(CLIC_DERECHO.get(clave, ()))


def contextos_de(clave, catalogo):
    """En qué contextos se sugiere la herramienta: lo elegido por la persona, o lo de fábrica (o lo que declara el plugin)."""
    propios = catalogo.get(clave, {}).get("contextos")
    if propios is not None:
        return list(propios)
    declarados = de_plugins().get(clave, (None, ()))[1]
    return [c for c in CONTEXTOS if clave in SUGERIDOS[c] or c in declarados]


def sugeridos(tipos, catalogo):
    """(de fábrica, agregadas): las claves que aplican a los `tipos` elegidos, sin repetir y sin las ocultas."""
    fuera = ocultas(catalogo)
    candidatas = list(dict.fromkeys([*de_plugins(), *catalogo]))
    base, extras = [], []
    for contexto in CONTEXTOS:
        if contexto not in tipos:
            continue
        base += [c for c in SUGERIDOS[contexto] if contexto in contextos_de(c, catalogo)]
        extras += [c for c in candidatas if c not in SUGERIDOS[contexto] and contexto in contextos_de(c, catalogo)]
    base = [c for c in dict.fromkeys(base) if c not in fuera]
    return base, [c for c in dict.fromkeys(extras) if c not in fuera and c not in base]


def a_texto(personal):
    return json.dumps(personal, sort_keys=True, ensure_ascii=False)
