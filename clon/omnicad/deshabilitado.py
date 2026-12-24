# -*- coding: utf-8 -*-
"""Lo que hoy no funciona y por eso se ve en gris con «No disponible: <motivo>» (P-169). Sin Qt: la ventana, la cinta, los
paneles y la API leen esta misma lista.

Regla (Gerardo, 2026-11-16): toda función que falla en el uso común (un bug Abierto que rompe o pierde trabajo, o algo
que no hace nada) queda deshabilitada hasta que funcione y esté probada. Se deshabilita lo más chico posible: la opción,
no el comando entero.

Cómo se agrega una entrada: `"clave": ("motivo en 1 renglón, sin jerga", "B-123")`. La clave es:
  - `"extruir"`: un comando de la ventana (clave de `ui/comandos/`, la misma de la cinta y de los menús);
  - `"extruir.simetrico"`: un campo de su panel (`Campo.clave`);
  - `"extruir.tipo.dos_lados"`: una opción de un campo `Opciones`/`Botones` (la clave de la opción);
  - `"nombre_de_herramienta"`: una herramienta de la API/MCP/CLI (`api.llamar` la rechaza con `FEATURE_DISABLED`).
El ID es el del bug abierto en `docs/seguimiento/`. La entrada se QUITA en el mismo commit que cierra ese bug
(`tests/test_deshabilitado.py` falla si el ID ya no está en el seguimiento).
"""

DESHABILITADO: dict[str, tuple[str, str]] = {
    # Editor de materiales del Aspecto: se guardan, pero ni el visor ni el render los dibujan.
    "aspecto.relieve": ("el relieve aún no se dibuja", "B-1183"),
    "aspecto.corte": ("el corte aún no se dibuja", "B-1183"),
    # un par de restricción (no es comando ni campo): lo lee `Boceto._exigir_disponible`. Permanente, como Fusion (B-690 cerrado).
    # Nuevo componente (ASM-18): la tarjeta todavía no los pide; el MCP y la CLI sí (`create_component`).
    "nuevo_componente.externo": ("el componente externo se crea desde el MCP o la CLI, no desde la tarjeta", "ASM-24"),
    "restriccion.linea_spline": ("una línea y una spline no admiten Perpendicular; sin punto en común tampoco Tangente", "B-690"),
}

# Ítems de la cinta y de los menús que nunca tuvieron comando (`_i("Texto")` sin clave): ya salen en gris y acá dicen por qué.
# La clave es el texto del ítem; el ID es la fila de `docs/seguimiento/` (también vale `despues.md`) y la entrada se quita
# cuando el comando existe y tiene su clave.
SIN_COMANDO: dict[str, tuple[str, str]] = {
    "Crear forma": ("todavía no se puede crear una forma libre", "P-25i"),
    "Crear placa de circuito impreso": ("la placa de circuito no está hecha", "P-25i"),
    "Administrar materiales": ("los materiales se cambian desde Aspecto", "P-25d"),
    "Crear reglas de configuración": ("las reglas de configuración no están hechas", "CFG-1"),
    "Edición directa": ("la edición directa de mallas no está hecha", "MAL-2"),
    "Alinear": ("alinear mallas no está hecho", "MAL-2"),
    "Extruir textura": ("extruir textura no está hecho", "MAL-2"),
    "Desplazar al grupo": ("los grupos dentro de grupos no están hechos", "P-23c3"),
    "Copiar": ("copiar cuerpos con sus referencias no está hecho", "P-23c2"),
    "Cortar": ("cortar cuerpos con sus referencias no está hecho", "P-23c2"),
}


# P-588: en Boceto 3D lo que ahí no existe sale en gris. No es un bug (no lleva ID), es el modo; qué existe lo dice
# `ui/triada3d.EN_3D`.
EN_BOCETO_3D = "No disponible en Boceto 3D"

# B-2136: dibujando con el procesador (PC sin placa o «Dibujar sin la placa de video») el lienzo de RENDERIZAR no anda.
# Depende de la máquina, no es un bug con ID: lo pone `ui/render.py` al fallar. «Renderizar…» sigue andando (CPU).
SIN_PLACA_DE_VIDEO = "No disponible: sin placa de video no se puede renderizar en el lienzo."


def entrada(clave):
    """(motivo, id de bug) de lo deshabilitado, o None si anda."""
    return DESHABILITADO.get(clave)


def motivo_sin_comando(texto, defecto=None):
    """«No disponible: <motivo>» de un ítem gris sin comando (por su texto), o `defecto` si no figura."""
    e = SIN_COMANDO.get(texto)
    return f"No disponible: {e[0]}" if e else defecto


def motivo(clave):
    """«No disponible: <motivo>» para el tooltip, o None si anda."""
    e = DESHABILITADO.get(clave)
    return f"No disponible: {e[0]}" if e else None
