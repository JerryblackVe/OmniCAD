# -*- coding: utf-8 -*-
"""
Topes de los lectores DXF y SVG: el archivo es de otro, así que se cuenta MIENTRAS se expande (bloques y `use`),
no después, y se corta con un error de un renglón (H10).

Medido el 2026-12-22 sobre archivos reales públicos: el más pesado, un mapa SVG de condados de EE. UU. de 780 KB,
trae 52.423 tramos; un detalle de obra DXF, 37.000; mapas y planos, de 2.000 a 10.000. El DXF más grande, 2,7 MB.
"""

TOPE_DXF = 40 * 1024 * 1024      # bytes del archivo
TOPE_SVG = 20 * 1024 * 1024
TOPE_TRAMOS = 100_000            # curvas que salen (cada vértice de una polilínea cuenta como una)
# Caracteres leídos DE NUEVO por bloques y `use`, más 100 por pieza: frena lo que se repite y no dibuja nada. La primera
# pasada no cuenta (la limita el tamaño del archivo). En SVG cada carácter cuesta más: los trazados se vuelven a leer.
TOPE_TRABAJO = {"DXF": 40_000_000, "SVG": 15_000_000}
TOPE_ANIDADO = 32                # bloques del DXF uno dentro de otro


def tramos(prim):
    return len(prim[1]) if prim[0] == "polilinea" else 1


class Cuenta:
    """Lo gastado al leer un archivo; pasado un tope lanza `clase_error`."""
    def __init__(self, clase_error, formato):
        self.clase_error, self.formato = clase_error, formato
        self.tramos = self.trabajo = 0

    def demasiados_tramos(self):
        tope = f"{TOPE_TRAMOS:,}".replace(",", ".")
        return self.clase_error(f"El {self.formato} pasa de {tope} tramos de dibujo: simplificalo o partilo.")

    def gastar(self, tramos=0, trabajo=0):
        self.tramos += tramos
        self.trabajo += trabajo
        if self.tramos > TOPE_TRAMOS:
            raise self.demasiados_tramos()
        if self.trabajo > TOPE_TRABAJO[self.formato]:
            raise self.clase_error(f"El {self.formato} se multiplica demasiado al abrir sus piezas repetidas: "
                                   "simplificalo.")
