"""Plugin de ejemplo «saliente»: operación paramétrica que depende de una cara elegida (docs/plugins/README.md)."""
import logging

from omnicad import sdk
from omnicad.sdk import ErrorOperacion, Operacion, aplicar_resultado, geo

_LOG = logging.getLogger(__name__)
plugin = sdk.Plugin(1, sdk_minimo="1.8", descripcion="Saliente cilíndrico sobre una cara plana.")


@plugin.operacion
class Saliente(Operacion):
    """Cilindro centrado en una cara plana, unido o cortado del mismo cuerpo. Equivale en Fusion a un boceto con un
    círculo en la cara y Extruir (Unir o Cortar)."""
    TIPO = "plugin_saliente__saliente_v1"
    ETIQUETA, ICONO = "Saliente en cara", "S"
    PARAMS = {"cara": None, "diametro": "10 mm", "alto": "5 mm", "operacion": "unir"}
    EXPRESIONES = ("diametro", "alto")

    def dependencias(self):
        # El paso que creó o cambió la cara va antes: así el recálculo sigue al modelo.
        return super().dependencias() | sdk.dependencias_de(self.p["cara"])

    def ejecutar(self, estado, ctx):
        cara = sdk.resolver_seleccion(self.p["cara"], estado, "cara_plana")[0]
        diametro, alto = ctx.evaluar(self.p["diametro"]), ctx.evaluar(self.p["alto"])
        if diametro <= 0 or alto <= 0:
            raise ErrorOperacion("El diámetro y el alto tienen que ser mayores que cero.")
        operacion = self.p["operacion"]
        if operacion not in ("unir", "cortar"):
            raise ErrorOperacion("Operación desconocida: elegí Unir o Cortar.")
        normal = cara.plano.normal if operacion == "unir" else -cara.plano.normal
        centro = geo.centro_masa(cara.forma, superficie=True)
        cilindro = geo.cilindro(diametro / 2, alto, tuple(centro), tuple(normal))
        aplicar_resultado(estado, ctx, self.id, cilindro, operacion, objetivo=cara.cuerpo)


plugin.comando(Saliente, [
    ("cara", "Cara", "cara"),
    ("diametro", "Diámetro", "longitud"),
    ("alto", "Alto", "longitud", {"ayuda": "Hacia afuera al unir; hacia adentro al cortar."}),
    ("operacion", "Operación", "opciones", {"opciones": {"unir": "Unir", "cortar": "Cortar"}}),
], icono="saliente", ayuda="Agrega un cilindro centrado en la cara elegida.")


@plugin.evento("paso_agregado")
def avisar(doc, op):
    if op.TIPO == Saliente.TIPO:
        _LOG.info("saliente: se agregó «%s»", op.nombre)
