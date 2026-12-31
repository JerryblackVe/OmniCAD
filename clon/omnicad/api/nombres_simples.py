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
    "mover_facil": "Mover fácil",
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
    "barrido": "Arrastrar un dibujo por un camino",
    "solevacion": "Unir dibujos en una forma suave",
    "nervio": "Hacer un refuerzo",
    "caja": "Hacer una caja",
    "esfera": "Hacer una pelota",
    "cilindro": "Hacer un tubo macizo",
    "toroide": "Hacer una dona",
    "pulsar_tirar": "Empujar o estirar una cara",
    "dividir_cuerpo": "Partir una pieza en dos",
    "simetria_3d": "Hacer el espejo de una pieza",
    "patron_rectangular_3d": "Repetir en filas y columnas",
    "patron_circular_3d": "Repetir en círculo",
    "rosca": "Hacer una rosca",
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
    "mover_facil": "Tocá una pieza y arrastrala: se pega sola a las otras y frena al tocarlas.",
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
    "barrido": "Arrastra un dibujo plano a lo largo de un camino y arma una pieza, como un caño. Elegí el dibujo y el camino.",
    "solevacion": "Une dos o más dibujos planos con una forma suave que pasa de uno al otro. Elegí los dibujos en orden.",
    "nervio": "Agrega una tira fina que refuerza la pieza por dentro. Elegí el dibujo de la tira y escribí su grosor.",
    "caja": "Arma una caja maciza. Elegí dónde ponerla y escribí el largo, el ancho y la altura.",
    "esfera": "Arma una pelota maciza. Elegí dónde ponerla y escribí el diámetro.",
    "cilindro": "Arma un tubo macizo y redondo. Elegí dónde ponerlo y escribí el diámetro y la altura.",
    "toroide": "Arma una dona. Elegí dónde ponerla y escribí el tamaño del aro y del grosor.",
    "pulsar_tirar": "Empuja o estira una cara de la pieza. Elegí la cara y arrastrá la flecha o escribí cuánto.",
    "dividir_cuerpo": "Parte una pieza en dos con un plano o una superficie. Elegí la pieza y con qué cortarla.",
    "simetria_3d": "Hace el espejo de una pieza respecto de un plano. Elegí la pieza y el plano.",
    "patron_rectangular_3d": "Repite una pieza en filas y columnas. Elegí la pieza y escribí cuántas y cada cuánto.",
    "patron_circular_3d": "Repite una pieza alrededor de un eje, como los agujeros de una rueda. Escribí cuántas copias.",
    "rosca": "Hace una rosca de tornillo en una cara redonda. Elegí la cara y el tipo de rosca.",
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
