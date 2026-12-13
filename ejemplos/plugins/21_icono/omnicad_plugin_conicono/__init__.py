"""Plugin de ejemplo «conicono»: lo único que muestra es el ícono propio (docs/plugins/README.md › Ícono propio).
El ícono es el archivo `icono.svg` (o `icono.png`) que está al lado de este: no hay que declararlo en ningún lado."""
from omnicad.sdk import Plugin

plugin = Plugin(1, sdk_minimo="1.8", descripcion="Un plugin con su propio ícono en la lista de Plugins.")


@plugin.herramienta("saludar", "Devuelve un saludo: el plugin existe para mostrar su ícono.")
def saludar(sesion):
    """Sin parámetros."""
    return {"message": "Hola desde un plugin con ícono propio"}
