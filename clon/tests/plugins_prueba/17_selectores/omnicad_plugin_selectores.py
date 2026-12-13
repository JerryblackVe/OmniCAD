"""Ejemplo de los selectores del SDK 1.20: un clic toma toda la cadena tangente o todos los círculos iguales, la lista
muestra lo elegido (con ✕ y ▲▼), un «rango» con dos topes deja fuera aristas por su largo y queda en gris, con su
motivo, mientras la casilla está apagada."""
from omnicad import sdk

plugin = sdk.Plugin(sdk.VERSION_API, sdk_minimo="1.20", descripcion="Redondea cadenas de aristas y círculos iguales.")


@plugin.operacion
class Redondeo(sdk.Compuesta):     # el redondeo lo hace el Empalme nativo: nada de geometría propia
    TIPO = "plugin_selectores__redondeo_v1"
    ETIQUETA = "Redondear elegidas"
    PARAMS = {"aristas": [], "circulos": [], "radio": "1 mm", "filtrar": False, "largo": [0, 100]}
    EXPRESIONES = ("radio",)

    def pasos(self, v, estado):
        todas = v["aristas"] + v["circulos"]          # dos campos distintos pueden traer la misma arista
        elegidas = [r for i, r in enumerate(todas) if r not in todas[:i]]
        entidades = sdk.resolver_seleccion(elegidas, estado, "aristas")
        if v["filtrar"]:
            desde, hasta = v["largo"]
            elegidas = [r for r, e in zip(elegidas, entidades, strict=True) if desde <= sdk.geo.longitud(e.forma) <= hasta]
            if not elegidas:
                raise sdk.ErrorOperacion("Ninguna arista tiene ese largo: cambiá el rango", campo="largo")
        return [{"tipo": "empalme", "params": {"aristas": elegidas, "radio": v["radio"],
                                               "cadena_tangente": False}}]     # la cadena ya se eligió


plugin.comando(Redondeo, [
    ("aristas", "Redondear", "aristas", {"ampliar": "cadena", "lista": True,
                                         "ayuda": "Un clic toma toda la cadena tangente."}),
    ("radio", "Radio", "longitud"),
    ("circulos", "Círculos iguales", "aristas", {"ampliar": "radio", "opcional": True,
                                                 "ayuda": "Un clic toma todos los círculos de ese radio."}),
    ("filtrar", "Filtrar por largo", "casilla"),
    ("largo", "Largo (mm)", "rango", {"minimo": 0, "maximo": 500, "habilitado_si": {"filtrar": True},
                                      "motivo": "marcá «Filtrar por largo»",
                                      "ayuda": "Solo se redondean las aristas de este largo."}),
], icono="caja", ayuda="Redondea cadenas de aristas y círculos iguales, eligiéndolos de un clic.",
    pestana="SÓLIDO", grupo="MODIFICAR")
