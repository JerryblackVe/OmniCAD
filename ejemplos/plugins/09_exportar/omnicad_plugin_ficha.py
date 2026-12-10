"""Plugin de ejemplo «ficha»: guarda el volumen de unas piezas en un archivo elegido (docs/plugins/README.md ›
«Campos de archivo, color, deslizador y calculado»). El separador solo se ve en CSV y el color, al marcar «Pintar»."""
import csv
from pathlib import Path

from omnicad import sdk

plugin = sdk.Plugin(1, sdk_minimo="1.12", descripcion="Guarda las medidas de unas piezas en un archivo.")


def resumen(valores, estado):
    """El texto del campo «calculado»: se rehace con cada cambio de la tarjeta."""
    piezas = len(valores["cuerpos"])
    return f"{piezas} {'pieza' if piezas == 1 else 'piezas'} en formato {valores['formato'].upper()}"


@plugin.accion("exportar", "Exportar medidas", [
    ("cuerpos", "Piezas", "cuerpos"),
    ("formato", "Formato", "opciones", {"opciones": {"csv": "Tabla (CSV)", "txt": "Texto"}}),
    ("separador", "Separador", "opciones", {"opciones": {";": "Punto y coma", ",": "Coma"},
                                            "visible_si": {"formato": "csv"}}),
    ("archivo", "Archivo", "archivo", {"modo": "guardar", "filtro": "Tabla o texto (*.csv *.txt)"}),
    ("resumen", "Resumen", "calculado", {"calcular": resumen}),
    ("decimales", "Decimales", "deslizador", {"minimo": 0, "maximo": 4}),
    ("pintar", "Pintar piezas", "casilla"),
    ("color", "Color", "color", {"visible_si": {"pintar": True}}),
], icono="caja", ayuda="Guarda el volumen de cada pieza en un archivo.",
    valores={"formato": "csv", "separador": ";", "archivo": "", "decimales": 1, "pintar": False, "color": "#3b82f6"})
def exportar(sesion, valores):
    """Primero los cambios al diseño y al final el archivo: la acción puede correr más de una vez."""
    medidas = sdk.llamar(sesion, "get_physical_properties", {"bodies": valores["cuerpos"]})["bodies"]
    if valores["pintar"]:
        sdk.llamar(sesion, "set_appearance", {"bodies": valores["cuerpos"], "color": valores["color"]})
    filas = [(m["name"], f"{m['volume'] or 0:.{valores['decimales']}f}") for m in medidas]
    with Path(valores["archivo"]).open("w", encoding="utf-8", newline="") as salida:
        if valores["formato"] == "csv":
            tabla = csv.writer(salida, delimiter=valores["separador"])
            tabla.writerows([("pieza", "volumen_mm3"), *filas])
        else:
            salida.writelines(f"{nombre}: {volumen} mm³\n" for nombre, volumen in filas)
    return {"file": valores["archivo"], "bodies": len(filas)}
