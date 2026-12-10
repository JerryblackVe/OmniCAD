"""Plugin de ejemplo «extrusion»: levanta los perfiles de boceto elegidos (docs/plugins/README.md)."""
from omnicad import sdk
from omnicad.nucleo import geometria as geo
from omnicad.timeline import entidades as ent
from omnicad.timeline.operaciones import Operacion, aplicar_resultado

plugin = sdk.Plugin(1, sdk_minimo="1.6", descripcion="Extruye perfiles de boceto en un cuerpo nuevo.")


@plugin.operacion
class ExtruirPerfiles(Operacion):
    """Levanta uno o varios perfiles de un mismo boceto en un cuerpo nuevo. En Fusion: Crear › Extruir.

    Por MCP y CLI, run_operation recibe los perfiles como [{"sketch": "Boceto1", "profile": 0}]; «profile» admite un
    índice, una lista o "largest" (get_sketch lista los perfiles). «distancia» negativa levanta hacia el otro lado."""
    TIPO = "plugin_extrusion__perfiles_v1"
    ETIQUETA, ICONO = "Extruir perfiles", "E"
    PARAMS = {"perfiles": [], "distancia": "10 mm"}
    EXPRESIONES = ("distancia",)

    def dependencias(self):
        # El boceto va antes: al cambiar una cota, el sólido se recalcula.
        return super().dependencias() | ent.dependencias_de(self.p["perfiles"])

    def ejecutar(self, estado, ctx):
        caras, plano = sdk.resolver_perfiles(self.p["perfiles"], estado)
        solido = geo.extruir(caras, plano.normal, ctx.evaluar(self.p["distancia"]))
        aplicar_resultado(estado, ctx, self.id, solido, "nuevo")


plugin.comando(ExtruirPerfiles, [
    ("perfiles", "Perfiles", "perfiles", {"ayuda": "Regiones cerradas de un mismo boceto."}),
    ("distancia", "Distancia", "longitud", {"asa": sdk.Flecha("perfiles")}),     # la flecha de la vista
], icono="extruir", ayuda="Levanta los perfiles de boceto elegidos.",
   pestana="SÓLIDO", grupo="CREAR", contexto=("perfil",))     # junto a Extruir, en la cinta y al elegir un perfil
