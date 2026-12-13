"""Ejemplo de «iconos» en un campo «opciones» (SDK 1.41): la tarjeta muestra la forma como un mosaico de miniaturas
(con el nombre en el tooltip) en vez de una lista de texto. Cada ícono es el nombre de uno de OmniCAD o un PNG cuadrado
(`bytes`, hasta 128 px). Para MCP y CLI el valor sigue siendo la clave de la opción: "caja", "cilindro", "esfera"."""
from omnicad import sdk

plugin = sdk.Plugin(sdk.VERSION_API, sdk_minimo="1.41", descripcion="Una forma básica elegida con miniaturas.")


@plugin.operacion
class Forma(sdk.Compuesta):     # la geometría la hace la primitiva nativa
    TIPO = "plugin_mosaico__forma_v1"
    ETIQUETA, ICONO = "Forma con miniaturas", "F"
    PARAMS = {"forma": "caja", "medida": "20 mm"}
    EXPRESIONES = ("medida",)

    def pasos(self, v, estado):
        medidas = {"caja": {"ancho": v["medida"], "largo": v["medida"], "alto": v["medida"]},
                   "cilindro": {"radio": f"({v['medida']}) / 2", "alto": v["medida"]},
                   "esfera": {"radio": f"({v['medida']}) / 2"}}
        if v["forma"] not in medidas:       # por MCP y CLI puede llegar cualquier cosa
            raise sdk.ErrorOperacion(f"Forma desconocida: {v['forma']!r} (caja, cilindro o esfera)", campo="forma")
        return [{"tipo": "primitiva", "params": {"forma": v["forma"], **medidas[v["forma"]]}}]


plugin.comando(Forma, [
    ("forma", "Forma", "opciones", {"opciones": {"caja": "Caja", "cilindro": "Cilindro", "esfera": "Esfera"},
                                     "iconos": {"caja": "caja", "cilindro": "cilindro", "esfera": "esfera"}}),
    ("medida", "Medida", "longitud"),
], icono="caja", ayuda="Elegí la forma con su miniatura y la medida.", pestana="SÓLIDO", grupo="CREAR")
