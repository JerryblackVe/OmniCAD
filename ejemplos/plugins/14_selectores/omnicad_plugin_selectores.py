"""Ejemplo de los selectores del SDK 1.20: un clic toma toda la cadena tangente o todos los círculos iguales, la lista
muestra lo elegido (con ✕ y ▲▼), un «rango» con dos topes deja fuera aristas por su largo y queda en gris, con su
motivo, mientras la casilla está apagada."""
from omnicad import sdk
from omnicad.nucleo import referencias as refs
from omnicad.nucleo import solidos_modificar as sm
from omnicad.timeline import entidades as ent
from omnicad.timeline.operaciones import ErrorOperacion, Operacion

plugin = sdk.Plugin(sdk.VERSION_API, sdk_minimo="1.20", descripcion="Redondea cadenas de aristas y círculos iguales.")


@plugin.operacion
class Redondeo(Operacion):
    TIPO = "plugin_selectores__redondeo_v1"
    ETIQUETA = "Redondear elegidas"
    PARAMS = {"aristas": [], "circulos": [], "radio": "1 mm", "filtrar": False, "largo": [0, 100]}
    EXPRESIONES = ("radio",)

    def dependencias(self):
        return super().dependencias() | ent.dependencias_de(self.p["aristas"] + self.p["circulos"])

    def ejecutar(self, estado, ctx):
        # Dos campos distintos pueden traer la misma arista: se juntan sin repetir antes de resolver.
        elegidas = self.p["aristas"] + [r for r in self.p["circulos"] if r not in self.p["aristas"]]
        entidades = sdk.resolver_seleccion(elegidas, estado, "aristas")
        if self.p["filtrar"]:
            desde, hasta = self.p["largo"]
            entidades = [e for e in entidades if desde <= refs.firma_arista(e.forma)["largo"] <= hasta]
            if not entidades:
                raise ErrorOperacion("Ninguna arista elegida tiene ese largo: cambiá el rango")
        for cuerpo_id in dict.fromkeys(e.cuerpo for e in entidades):
            cuerpo = estado.cuerpo(cuerpo_id)
            grupo = {"aristas": [e.forma for e in entidades if e.cuerpo == cuerpo_id], "tipo": "constante",
                     "radio": ctx.evaluar(self.p["radio"])}
            cuerpo.forma = sm.empalme(cuerpo.forma, [grupo], cadena_tangente=False)   # la cadena ya se eligió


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
