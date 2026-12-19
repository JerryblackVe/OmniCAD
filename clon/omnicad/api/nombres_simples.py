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
}


def nombre_simple(clave):
    """Nombre cotidiano del comando `clave`, o «» si no tiene."""
    return NOMBRES.get(clave, "")
