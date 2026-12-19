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
    # P-496, fase 2b: Superficie, Construir e Inspeccionar (una superficie es una «lámina»: sin relleno, como papel)
    "sup_extruir": "Hacer una lámina",
    "sup_revolucion": "Girar una lámina",
    "parche": "Tapar un hueco",
    "sup_desfase": "Lámina a otra distancia",
    "recortar_sup": "Cortar una lámina",
    "extender_sup": "Alargar una lámina",
    "coser": "Pegar láminas",
    "engrosar": "Darle grosor a una lámina",
    "plano_desfase": "Plano a otra distancia",
    "medir": "Medir distancias",
    "seccion": "Ver por dentro",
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
    "sup_extruir": "Estira un dibujo plano y arma una lámina sin relleno, como una pared de papel. Escribí hasta dónde.",
    "sup_revolucion": "Gira un dibujo alrededor de una línea y arma una lámina redonda, como un jarrón de papel. Escribí cuántos grados.",
    "parche": "Tapa un hueco con una lámina que sigue la forma de sus bordes. Elegí el contorno del hueco.",
    "sup_desfase": "Hace una lámina paralela a una cara o a otra lámina. Elegí cuál y escribí la distancia.",
    "recortar_sup": "Corta una lámina con otra (o con un plano) y quita la parte que elijas.",
    "extender_sup": "Alarga el borde libre de una lámina. Elegí el borde y escribí cuánto alargar.",
    "coser": "Pega láminas por sus bordes; si quedan cerradas, forman una pieza con volumen. Elegí las láminas.",
    "engrosar": "Le da grosor a una lámina y la vuelve una pieza sólida. Elegí la lámina y escribí el grosor.",
    "plano_desfase": "Crea un plano a cierta distancia de otro, para dibujar o cortar ahí. Elegí el plano y escribí la distancia.",
    "medir": "Mide la distancia, el largo o el ángulo entre las cosas que elijas. No cambia la pieza.",
    "seccion": "Corta la pieza con un plano solo para mirar por dentro. No cambia la pieza.",
}

# Íconos del modo simple (P-497 y la tarjeta de P-496): clave de comando → nombre de ícono. DESPUES muestra el resultado
# (los de Empalme, Chaflán y Vaciado ya lo mostraban); ANTES, de dónde se parte. Dibujados en `ui/iconos_resultado.py`.
DESPUES = {"extruir": "res_extruir", "revolucion": "res_revolucion", "combinar": "res_combinar",
           "empalme_3d": "empalme_3d", "chaflan_3d": "chaflan_3d", "vaciado": "vaciado", "agujero": "agujero",
           "mover_copiar": "mover_copiar",
           # fase 2b: sin íconos nuevos; cada herramienta usa el suyo de siempre
           **{c: c for c in ("sup_extruir", "sup_revolucion", "parche", "sup_desfase", "recortar_sup", "extender_sup", "coser",
                             "engrosar", "plano_desfase", "medir", "seccion")}}
ANTES = {"extruir": "res_antes_extruir", "revolucion": "res_antes_revolucion", "combinar": "combinar",
         "empalme_3d": "caja", "chaflan_3d": "caja", "vaciado": "caja", "agujero": "caja", "mover_copiar": "caja",
         "sup_extruir": "res_antes_extruir", "sup_revolucion": "res_antes_revolucion"}     # el resto no parte de un dibujo: sin «antes»


def frase_simple(clave):
    """Frase de la tarjeta simple del comando `clave`, o «» si no tiene."""
    return FRASES.get(clave, "")


def nombre_simple(clave):
    """Nombre cotidiano del comando `clave`, o «» si no tiene."""
    return NOMBRES.get(clave, "")
