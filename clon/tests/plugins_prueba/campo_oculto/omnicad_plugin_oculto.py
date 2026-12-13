"""Ejemplo del extra `oculto` (SDK 1.46): campos que nunca se dibujan en la tarjeta pero viven en la receta, y un asa propia
cuyo `mover` escribe, además de la longitud, un «texto» y unas «celdas» ocultas. Es la pieza que le faltaba a un plugin con
estado propio (cuadrícula, Gridfinity): lo que el usuario no tiene que ver ni teclear se guarda sin valores de mentira."""
from omnicad import sdk

COLUMNAS, FILAS = 4, 2

plugin = sdk.Plugin(sdk.VERSION_API, sdk_minimo="1.46", descripcion="Losas en celdas que escribe un asa, sin campos a la vista.")


@plugin.operacion
class Losas(sdk.Compuesta):     # la caja la hace la primitiva nativa: nada de geometría propia
    TIPO = "plugin_oculto__losas_v1"
    ETIQUETA, ICONO = "Losas con asa", "L"
    PARAMS = {"lado": "20 mm", "celdas": [[0, 0]], "marca": ""}
    EXPRESIONES = ("lado",)

    def pasos(self, v, estado):
        try:
            celdas = sdk.celdas_validas(v["celdas"], COLUMNAS, FILAS)
        except ValueError as exc:
            raise sdk.ErrorOperacion(str(exc), campo="celdas") from exc
        if not celdas:
            raise sdk.ErrorOperacion("Arrastrá el asa para elegir cuántas losas", campo="celdas")
        return [{"tipo": "primitiva", "params": {
            "forma": "caja", "caja_centrada": True, "ancho": v["lado"], "largo": v["lado"], "alto": "5 mm",
            "x": f"{c + 0.5} * ({v['lado']})", "y": f"{f + 0.5} * ({v['lado']})", "z": "0"}} for c, f in celdas]


def _donde(valores):
    return valores["lado"]


def _mover(medida, valores):
    """Un solo arrastre escribe tres campos: el lado, un texto que lo anota y las celdas que cubre (una por cada 20 mm)."""
    lado = max(medida, 5.0)
    cuantas = max(1, min(COLUMNAS * FILAS, round(lado / 20)))
    return {"lado": lado, "marca": f"{cuantas} losas", "celdas": [[i % COLUMNAS, i // COLUMNAS] for i in range(cuantas)]}


plugin.comando(Losas, [
    ("lado", "Lado de la celda", "longitud", {"asa": sdk.AsaPropia((0, 0, 0), direccion=(1, 0, 0), donde=_donde, mover=_mover)}),
    ("celdas", "Celdas", "celdas", {"columnas": COLUMNAS, "filas": FILAS, "oculto": True}),     # nadie las ve ni las teclea
    ("marca", "Nota", "texto", {"oculto": True}),
], icono="caja", ayuda="Arrastrá el asa: cuanto más lejos, más losas.", pestana="SÓLIDO", grupo="CREAR")
