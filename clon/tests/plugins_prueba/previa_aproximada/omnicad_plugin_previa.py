"""Plugin de ejemplo «previa»: una operación pesada que dibuja una versión barata mientras se arrastra (SDK 1.45)."""
from omnicad import sdk
from omnicad.sdk import Operacion, aplicar_resultado, geo

plugin = sdk.Plugin(2, sdk_minimo="1.45", descripcion="Una caja cuya previa es más chica que la exacta.")


@plugin.operacion
class CajaConPrevia(Operacion):
    """Crea una caja de 2 mm. Con la previa aproximada de la tarjeta dibuja una de 1 mm (al aceptar, siempre 2 mm)."""
    TIPO = "plugin_previa__caja_v1"
    ETIQUETA, ICONO = "Caja con previa", "P"
    PARAMS = {}
    PREVIA_APROXIMADA = True

    def ejecutar(self, estado, ctx):
        lado = 1 if getattr(ctx, "previa_aproximada", False) else 2     # la receta del README, tal cual
        aplicar_resultado(estado, ctx, self.id, geo.caja(lado, lado, lado), "nuevo")
