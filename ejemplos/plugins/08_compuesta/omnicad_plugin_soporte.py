"""Plugin de ejemplo «soporte»: una herramienta compuesta que junta Extruir, Empalme y Agujero en un solo paso
editable, sin programar geometría (docs/plugins/README.md › «Herramientas compuestas»)."""
from omnicad import sdk

plugin = sdk.Plugin(1, sdk_minimo="1.11", descripcion="Levanta un soporte con esquinas redondas y un agujero.")


@plugin.operacion
class Soporte(sdk.Compuesta):
    """Levanta un perfil dibujado en el piso (plano XY), redondea sus aristas verticales y le abre un agujero
    pasante en el centro. Todo es un paso: al cambiar una medida o el boceto se rehace entero.

    Por MCP y CLI, run_operation recibe el perfil como {"sketch": "Boceto1", "profile": 0}."""
    TIPO = "plugin_soporte__soporte_v1"
    ETIQUETA, ICONO = "Soporte", "S"
    PARAMS = {"perfil": None, "alto": "10 mm", "radio": "4 mm", "diametro": "6 mm"}
    EXPRESIONES = ("alto", "radio", "diametro")

    def pasos(self, v, estado):
        _caras, plano = sdk.resolver_perfiles(v["perfil"], estado)
        if abs(plano.normal[2]) < 0.999:     # «>Z» y «|Z» de abajo suponen que sube por Z
            raise sdk.ErrorOperacion("Dibujá el perfil en el piso (plano XY).")
        return [
            {"tipo": "extrusion", "params": {"perfiles": [v["perfil"]], "distancia": v["alto"]}},
            {"tipo": "empalme", "params": {"aristas": {"edges": "|Z"}, "radio": v["radio"]}},
            {"tipo": "agujero", "params": {"posiciones": [{"faces": ">Z"}], "diametro": v["diametro"],
                                           "extension": "todo", "objetivos": ["$cuerpo"]}},
        ]


plugin.comando(Soporte, [
    ("perfil", "Perfil", "perfil", {"ayuda": "Una región cerrada con esquinas, de un boceto del piso (XY)."}),
    ("alto", "Alto", "longitud", {"asa": sdk.Flecha("perfil")}),
    ("radio", "Radio de las esquinas", "longitud"),
    ("diametro", "Diámetro del agujero", "longitud"),
], icono="extruir", ayuda="Levanta el perfil, redondea las esquinas y abre un agujero.",
   pestana="SÓLIDO", grupo="CREAR", contexto=("perfil",))
