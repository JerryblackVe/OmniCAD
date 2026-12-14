"""Plugin de ejemplo «mirador»: un botón en el clic derecho de una cara, un panel con tabla, gráfico e imagen y una
barra (docs/plugins/README.md › «Clic derecho, barras y paneles con datos»)."""
import struct
import zlib

from omnicad import sdk

plugin = sdk.Plugin(2, sdk_minimo="1.58", descripcion="Pinta desde el clic derecho y muestra las piezas en un panel.")


@plugin.accion("pintar", "Pintar esta pieza", [
    ("cara", "Cara", "cara"),     # el primer campo de selección decide en qué clic derecho sale
    ("color", "Color", "opciones", {"opciones": {"#d9534f": "Rojo", "#3b82f6": "Azul", "#22c55e": "Verde"}}),
], icono="forma", ayuda="Pinta la pieza de la cara elegida.", valores={"color": "#3b82f6"})
def pintar(sesion, valores):
    cuerpo = valores["cara"]["cuerpo"]
    sdk.llamar(sesion, "set_appearance", {"bodies": [cuerpo], "color": valores["color"]})
    return {"body": cuerpo}


@plugin.panel("piezas", "Mis piezas", icono="caja", ayuda="Cuánto ocupa cada pieza.", contexto=("cuerpo",))
def piezas(sesion):
    cuerpos = sdk.llamar(sesion, "get_scene_info")["bodies"][:20]
    if not cuerpos:
        return "Todavía no hay piezas."
    nombres, volumenes = [c["name"] for c in cuerpos], [round(c["volume"] or 0, 1) for c in cuerpos]
    return [f"Hay {len(cuerpos)} pieza(s).",
            sdk.Tabla(["Pieza", "mm³"], list(zip(nombres, volumenes, strict=True))),
            sdk.Grafico(nombres, volumenes, tipo="area", titulo="Tamaño de cada pieza"),
            sdk.Imagen(_franja(), "Azul: chico · rojo: grande")]


def _franja():
    """Un PNG de 200 × 16 que va del azul al rojo, solo con la biblioteca de Python."""
    fila = b"\x00" + b"".join(bytes((x * 255 // 199, 90, 255 - x * 255 // 199)) for x in range(200))

    def trozo(tipo, datos):
        return struct.pack(">I", len(datos)) + tipo + datos + struct.pack(">I", zlib.crc32(tipo + datos))

    return (b"\x89PNG\r\n\x1a\n" + trozo(b"IHDR", struct.pack(">IIBBBBB", 200, 16, 8, 2, 0, 0, 0))
            + trozo(b"IDAT", zlib.compress(fila * 16)) + trozo(b"IEND", b""))


plugin.barra("herramientas", "Mirador", ["pintar", "piezas", "extruir"], icono="caja",
             ayuda="Tus botones a mano, sobre el dibujo.")
plugin.clic_derecho("piezas", ["paso", "navegador", "boceto", "fondo"])      # SDK 1.58: también fuera de lo elegido
