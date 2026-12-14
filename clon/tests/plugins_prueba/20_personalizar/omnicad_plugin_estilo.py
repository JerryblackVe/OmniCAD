"""Plugin de ejemplo «estilo»: personaliza OmniCAD sin tocar su código (docs/plugins/README.md › «Personalizar»):
un tema de color, un submenú propio en la cinta, un paquete de íconos y un estilo visual."""
from omnicad import sdk

plugin = sdk.Plugin(2, sdk_minimo="1.60",
                    descripcion="Un tema de color cálido, un submenú con dos acciones, un paquete de íconos y un estilo visual.")

# Los colores que no se nombran salen de la base; «list_themes» y Preferencias › Apariencia lo muestran.
plugin.tema("papel", "Papel cálido", {"fondo": "#f1ebde", "panel": "#f7f2e8", "acento": "#9a4a00"}, base="claro_moderno")


@plugin.accion("caja", "Caja de prueba", [("lado", "Lado", "longitud")], icono="caja",
               ayuda="Crea un cubo del lado pedido.", valores={"lado": "10 mm"})
def caja(sesion, valores):
    return sdk.llamar(sesion, "create_box", {"length": valores["lado"], "width": valores["lado"],
                                             "height": valores["lado"]})


@plugin.accion("esfera", "Esfera de prueba", [("radio", "Radio", "longitud")], icono="esfera",
               ayuda="Crea una esfera del radio pedido.", valores={"radio": "5 mm"})
def esfera(sesion, valores):
    return sdk.llamar(sesion, "create_sphere", {"radius": valores["radio"]})


# Las dos acciones salen juntas en un submenú «Formas de prueba» de UTILIDADES › COMPLEMENTOS.
plugin.menu("formas", "Formas de prueba", ["caja", "esfera"])

# Un paquete de íconos: cambia los de estos botones de fábrica cuando la persona lo elige en Preferencias › Cinta (o con
# `set_icon_pack`). El ícono es un nombre de OmniCAD o un PNG cuadrado (bytes); los botones que no nombra no cambian.
plugin.iconos("formas", "Formas macizas", {"extruir": "cilindro", "revolucion": "engranaje", "vaciado": "esfera"})

# Un estilo visual con nombre: aparece al final del menú Estilo visual de la vista (y en `set_visual_style(plugin_style=...)`)
# y se guarda con el archivo. Son los mismos parámetros de `set_visual_style`; sin sombreadores propios.
plugin.estilo_visual("plano", {"style": "shaded_visible_edges", "environment": "luz_suave", "shadows": False,
                               "reflections": False}, titulo="Plano sin sombras")
