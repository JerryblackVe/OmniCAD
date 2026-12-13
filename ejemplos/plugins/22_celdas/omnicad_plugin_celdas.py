"""Ejemplo del campo «celdas» (SDK 1.40): una rejilla de 6 × 4 donde un clic prende o apaga cada celda y una losa
se levanta en cada celda prendida. El valor es [[columna, fila], …] contando desde 0; `sdk.celdas_validas` lo comprueba."""
from omnicad import sdk

COLUMNAS, FILAS = 6, 4

plugin = sdk.Plugin(sdk.VERSION_API, sdk_minimo="1.40", descripcion="Una losa en cada celda elegida de una rejilla.")


@plugin.operacion
class Losas(sdk.Compuesta):     # la caja la hace la primitiva nativa: nada de geometría propia
    TIPO = "plugin_celdas__losas_v1"
    ETIQUETA, ICONO = "Losas en celdas", "L"
    PARAMS = {"celdas": [[0, 0], [1, 0], [1, 1]], "lado": "20 mm", "alto": "5 mm"}
    EXPRESIONES = ("lado", "alto")

    def pasos(self, v, estado):
        try:
            celdas = sdk.celdas_validas(v["celdas"], COLUMNAS, FILAS)     # por MCP y CLI puede llegar cualquier cosa
        except ValueError as exc:
            raise sdk.ErrorOperacion(str(exc), campo="celdas") from exc
        if not celdas:
            raise sdk.ErrorOperacion("Elegí al menos una celda", campo="celdas")
        return [{"tipo": "primitiva", "params": {
            "forma": "caja", "caja_centrada": True, "ancho": v["lado"], "largo": v["lado"], "alto": v["alto"],
            "x": f"{c + 0.5} * ({v['lado']})", "y": f"{f + 0.5} * ({v['lado']})", "z": "0"}} for c, f in celdas]


plugin.comando(Losas, [
    ("celdas", "Celdas", "celdas", {"columnas": COLUMNAS, "filas": FILAS,
                                    "ayuda": "Un clic prende o apaga una celda; la fila de abajo es la primera."}),
    ("lado", "Lado de la celda", "longitud"),
    ("alto", "Alto", "longitud"),
], icono="caja", ayuda="Levanta una losa en cada celda que prendas de la rejilla.", pestana="SÓLIDO", grupo="CREAR")
