"""Plugin de ejemplo «pilar»: controles flotantes y dibujos en la vista, una herramienta de boceto, una capa que queda y
avisos de la tarjeta y del boceto (docs/plugins/README.md › «La vista y el boceto»)."""
import logging

from omnicad import sdk
from omnicad.sdk import ErrorOperacion, Operacion, aplicar_resultado, geo

_LOG = logging.getLogger(__name__)
plugin = sdk.Plugin(1, sdk_minimo="1.14", descripcion="Un pilar que se ajusta desde la vista y una cruz de centro.")


@plugin.operacion
class Pilar(Operacion):
    """Cilindro vertical apoyado en el origen. Equivale en Fusion a Crear › Cilindro."""
    TIPO = "plugin_pilar__pilar_v1"
    ETIQUETA, ICONO = "Pilar", "I"
    PARAMS = {"alto": "20 mm", "radio": "5 mm", "guias": True}
    EXPRESIONES = ("alto", "radio")

    def ejecutar(self, estado, ctx):
        alto, radio = ctx.evaluar(self.p["alto"]), ctx.evaluar(self.p["radio"])
        if alto <= 0 or radio <= 0:
            raise ErrorOperacion("El alto y el radio tienen que ser mayores que cero.")
        aplicar_resultado(estado, ctx, self.id, geo.cilindro(radio, alto, (0, 0, 0), (0, 0, 1)), "nuevo")


def vista(valores, estado):
    """Lo que se ve mientras la tarjeta está abierta: la tapa y la medida del alto."""
    alto, radio = valores["alto"], valores["radio"]
    if not valores["guias"] or not alto or not radio or alto <= 0 or radio <= 0:
        return ()
    return (sdk.Circunferencia((0, 0, alto), radio, color="acento"),
            sdk.Medida((radio, 0, 0), (radio, 0, alto), f"{alto:g} mm", color="guia"))


plugin.comando(Pilar, [
    ("alto", "Alto", "longitud", {"visor": (sdk.EnVista((0, 0, 0)),
                                            sdk.BotonVista((0, 0, 0), "Volver a 20", {"alto": "20 mm"}))}),
    ("radio", "Radio", "longitud"),
    ("guias", "Ver guías", "casilla", {"visor": sdk.EnVista((0, 0, 0))}),
], icono="cilindro", ayuda="Crea un pilar redondo en el origen.", pestana="SÓLIDO", grupo="CREAR", vista=vista)


@plugin.boceto("cruz", "Cruz de centro", [("radio", "Radio", "longitud", {"minimo": 0.5, "maximo": 200})],
               puntos=1, icono="circulo", ayuda="Dibuja un círculo con su cruz de centro.", valores={"radio": 5.0})
def cruz(trazo, puntos, valores):
    (x, y), r = puntos[0], valores["radio"]
    centro = trazo.punto((x, y))
    trazo.circulo(centro, r)
    trazo.restriccion("horizontal", trazo.linea((x - 1.5 * r, y), (x + 1.5 * r, y), construccion=True))
    trazo.restriccion("vertical", trazo.linea((x, y - 1.5 * r), (x, y + 1.5 * r), construccion=True))


@plugin.accion("eje", "Mostrar el eje", [("alto", "Alto del eje", "longitud")], icono="eje",
               ayuda="Dibuja el eje Z hasta el alto pedido; no cambia el diseño.", valores={"alto": "30 mm"})
def mostrar_eje(sesion, valores):
    alto = sesion.doc.parametros.evaluar(valores["alto"])
    plugin.mostrar(sesion.doc, "eje", (sdk.Polilinea(((0, 0, 0), (0, 0, alto)), discontinua=True, color="aviso"),
                                       sdk.Rotulo((0, 0, alto), "Eje del pilar")))
    return {"height_mm": alto}


@plugin.evento("boceto_cerrado")
def avisar(doc, detalle):
    _LOG.info("pilar: se cerró un boceto (%s)", detalle["resultado"])
