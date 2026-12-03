"""Plugin de ejemplo «placa»: una operación del timeline con su tarjeta (docs/plugins/README.md)."""
import math

from omnicad.nucleo import geometria as geo
from omnicad.sdk import Plugin
from omnicad.timeline.operaciones import ErrorOperacion, Operacion

plugin = Plugin(1, sdk_minimo="1.1", descripcion="Placa rectangular con una fila de agujeros.")


@plugin.operacion
class Placa(Operacion):
    """Placa de ancho × largo × espesor con N agujeros en fila sobre el eje X. No hay equivalente directo en Fusion:
    es lo que se haría con Extruir y un Patrón rectangular de agujeros."""
    TIPO = "plugin_placa__placa_v1"      # plugin_<id>__<nombre>; si cambia el significado, creá placa_v2
    ETIQUETA, ICONO = "Placa con agujeros", "P"
    PARAMS = {"ancho": "60 mm", "largo": "40 mm", "espesor": "5 mm", "agujeros": 3, "diametro": "6 mm",
              "forma": "redondo", "margen": "8 mm"}
    EXPRESIONES = ("ancho", "largo", "espesor", "diametro", "margen")

    def ejecutar(self, estado, ctx):
        ancho, largo, espesor = (ctx.evaluar(self.p[c]) for c in ("ancho", "largo", "espesor"))
        diametro, margen, n = ctx.evaluar(self.p["diametro"]), ctx.evaluar(self.p["margen"]), self.p["agujeros"]
        if min(ancho, largo, espesor, diametro) <= 0:
            raise ErrorOperacion("Las medidas tienen que ser mayores que cero.")
        if not 1 <= n <= 50 or diametro >= largo or 2 * margen >= ancho:
            raise ErrorOperacion("Los agujeros no entran en la placa: achicá el diámetro, el margen o la cantidad.")
        paso = (ancho - 2 * margen) / (n - 1) if n > 1 else 0
        if n > 1 and paso <= diametro:
            raise ErrorOperacion("Los agujeros se tocan: bajá la cantidad o el diámetro.")
        placa = geo.caja(ancho, largo, espesor)
        xs = [margen + i * paso for i in range(n)] if n > 1 else [ancho / 2]
        if self.p["forma"] == "cuadrado":
            huecos = [geo.caja(diametro, diametro, espesor + 2, (x - diametro / 2, largo / 2 - diametro / 2, -1))
                      for x in xs]
        else:
            huecos = [geo.cilindro(diametro / 2, espesor + 2, (x, largo / 2, -1)) for x in xs]
        estado.nuevo_cuerpo(self.id, geo.cortar_varias(placa, huecos))


plugin.comando(Placa, [
    ("ancho", "Ancho", "longitud"),
    ("largo", "Largo", "longitud"),
    ("espesor", "Espesor", "longitud"),
    ("agujeros", "Cantidad de agujeros", "entero", {"minimo": 1, "maximo": 50}),
    ("diametro", "Diámetro", "longitud", {"ayuda": "Lado del agujero si es cuadrado."}),
    # Desde el sexto campo van a «Más opciones».
    ("forma", "Forma del agujero", "opciones", {"opciones": {"redondo": "Redondo", "cuadrado": "Cuadrado"}}),
    ("margen", "Margen", "longitud", {"ayuda": "Distancia del borde al centro del primer agujero."}),
], icono="caja", ayuda="Crea una placa con una fila de agujeros.")


def volumen_esperado(ancho=60, largo=40, espesor=5, agujeros=3, diametro=6, forma="redondo"):
    """Para probar el ejemplo: volumen que debería dar la placa."""
    hueco = diametro ** 2 if forma == "cuadrado" else math.pi * diametro ** 2 / 4
    return (ancho * largo - agujeros * hueco) * espesor
