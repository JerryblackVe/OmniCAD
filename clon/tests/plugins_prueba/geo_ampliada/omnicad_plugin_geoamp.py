"""Plugin de ejemplo «geoamp»: usa `geo.booleano`, `geo.caja_envolvente` y `geo.desfasar_cara`, `geo.solevar` y `geo.texto_a_caras` (SDK 1.49)."""
from omnicad import sdk
from omnicad.sdk import Operacion, Plugin, aplicar_resultado, geo

plugin = Plugin(2, sdk_minimo="1.49", descripcion="Combina dos cajas con una booleana y mide su caja envolvente.")


@plugin.herramienta("combinar", "Une, corta o interseca dos cajas de 20 mm y devuelve su volumen y su caja envolvente.")
def combinar(sesion, operacion: str = "unir", desplazamiento: float = 10.0):
    """operacion: unir, cortar o intersecar.
    desplazamiento: cuánto se corre la segunda caja sobre X, en mm."""
    a = geo.caja(20, 20, 20)
    b = geo.caja(20, 20, 20, (desplazamiento, 0, 0))
    resultado = geo.booleano(a, b, operacion)
    minimo, maximo = geo.caja_envolvente(resultado)
    return {"volume_mm3": geo.volumen(resultado), "min": list(minimo), "max": list(maximo)}


@plugin.herramienta("letrero", "Letras de un texto extruidas: devuelve su volumen y su caja envolvente.")
def letrero(sesion, texto: str = "OmniCAD", altura: float = 10.0, espesor: float = 2.0):
    """texto: lo que dice el letrero.
    altura: tamaño de la fuente, en mm.
    espesor: cuánto se levantan las letras, en mm."""
    solido = geo.extruir(geo.texto_a_caras(texto, "Arial", altura), (0, 0, 1), espesor)
    minimo, maximo = geo.caja_envolvente(solido)
    return {"volume_mm3": geo.volumen(solido), "min": list(minimo), "max": list(maximo)}


@plugin.operacion
class PerfilConMargen(Operacion):
    """Levanta los perfiles elegidos con un margen alrededor: `margen` > 0 los agranda, < 0 los achica.
    En Fusion: Offset del perfil y después Extruir."""
    TIPO = "plugin_geoamp__perfil_margen_v1"
    ETIQUETA, ICONO = "Perfil con margen", "M"
    PARAMS = {"perfiles": [], "margen": "2 mm", "distancia": "5 mm"}
    EXPRESIONES = ("margen", "distancia")

    def dependencias(self):
        return super().dependencias() | sdk.dependencias_de(self.p["perfiles"])

    def ejecutar(self, estado, ctx):
        caras, plano = sdk.resolver_perfiles(self.p["perfiles"], estado)
        margen = ctx.evaluar(self.p["margen"])
        solido = geo.extruir([geo.desfasar_cara(c, margen) for c in caras], plano.normal,
                             ctx.evaluar(self.p["distancia"]))
        aplicar_resultado(estado, ctx, self.id, solido, "nuevo")
