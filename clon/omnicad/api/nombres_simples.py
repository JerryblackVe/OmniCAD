# -*- coding: utf-8 -*-
"""Nombres cotidianos de los comandos (P-495, «Diseño C» / modo simple), sin Qt.

Cada comando sigue con su nombre de experto (no se quita nada); el nombre cotidiano es un segundo nombre por el que
también se lo encuentra: lo suma el buscador de la caja de herramientas, el globo de la cinta y `search_help`.
"""
NOMBRES = {
    "extruir": "Dar altura",
    "empalme_3d": "Redondear un borde",
    "chaflan_3d": "Biselar",
    "combinar": "Combinar piezas",
    "revolucion": "Girar un dibujo",
    "vaciado": "Dejar hueca la pieza",
    "agujero": "Hacer un agujero",
    "mover_copiar": "Mover o copiar una pieza",
}

# Qué hace cada herramienta, en una frase para un chico de 10 años (la tarjeta simple, P-496); si tiene medida, dice que se
# puede escribir.
FRASES = {
    "extruir": "Estira un dibujo plano hacia arriba y lo vuelve una pieza con altura. Arrastrá la flecha o escribí la medida.",
    "empalme_3d": "Redondea el filo de la pieza. Elegí el borde y escribí cuánto lo querés redondo.",
    "chaflan_3d": "Corta el filo de la pieza en diagonal. Elegí el borde y escribí cuánto cortar.",
    "combinar": "Une dos piezas en una sola, o le saca a una el lugar que ocupa la otra. Elegí las piezas y cómo combinarlas.",
    "revolucion": "Gira un dibujo plano alrededor de una línea y arma una pieza redonda, como un jarrón. Escribí cuántos grados.",
    "vaciado": "Deja la pieza hueca, con paredes finas. Elegí qué cara abrir y escribí el grosor de la pared.",
    "agujero": "Hace un agujero en una cara de la pieza. Hacé clic donde lo querés y escribí el diámetro y la profundidad.",
    "mover_copiar": "Corre la pieza a otro lugar, la gira, o hace una copia. Arrastrá las flechas o escribí cuánto.",
}

# Íconos del modo simple (P-497 y la tarjeta de P-496): clave de comando → nombre de ícono. DESPUES muestra el resultado
# (los de Empalme, Chaflán y Vaciado ya lo mostraban); ANTES, de dónde se parte. Dibujados en `ui/iconos_resultado.py`.
DESPUES = {"extruir": "res_extruir", "revolucion": "res_revolucion", "combinar": "res_combinar",
           "empalme_3d": "empalme_3d", "chaflan_3d": "chaflan_3d", "vaciado": "vaciado", "agujero": "agujero",
           "mover_copiar": "mover_copiar"}
ANTES = {"extruir": "res_antes_extruir", "revolucion": "res_antes_revolucion", "combinar": "combinar",
         "empalme_3d": "caja", "chaflan_3d": "caja", "vaciado": "caja", "agujero": "caja", "mover_copiar": "caja"}


def frase_simple(clave):
    """Frase de la tarjeta simple del comando `clave`, o «» si no tiene."""
    return FRASES.get(clave, "")


def nombre_simple(clave):
    """Nombre cotidiano del comando `clave`, o «» si no tiene."""
    return NOMBRES.get(clave, "")
