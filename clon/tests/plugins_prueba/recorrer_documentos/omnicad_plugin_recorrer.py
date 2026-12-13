"""Ejemplo de campos «carpeta» y «varios» y de `sdk.recorrer_documentos` (SDK 1.44).

- Acción «contar»: elegís una carpeta y cuenta los cuerpos de cada .omnicad que hay adentro (sin tocarlos).
- Acción «marcar»: elegís varios archivos, les agrega una caja a cada uno y los guarda.
Cada documento se abre en una sesión propia: el diseño abierto en la ventana no se toca."""
from omnicad import sdk

plugin = sdk.Plugin(sdk.VERSION_API, sdk_minimo="1.44", descripcion="Recorre los documentos de una carpeta o una lista.")


@plugin.accion("contar", "Contar cuerpos de una carpeta", [("carpeta", "Carpeta", "archivo", {"modo": "carpeta"})],
               ayuda="Cuenta los cuerpos de cada documento de la carpeta.", valores={"carpeta": ""})
def contar(sesion, v):
    return {"documentos": sdk.recorrer_documentos(v["carpeta"], lambda s, ruta: len(s.doc.estado_final.cuerpos))}


@plugin.accion("marcar", "Agregar una caja a varios documentos",
               [("archivos", "Documentos", "archivo", {"modo": "varios", "filtro": "OmniCAD (*.omnicad)"})],
               ayuda="Agrega una caja de 10 mm a cada documento elegido y lo guarda.", valores={"archivos": []})
def marcar(sesion, v):
    def caja(s, ruta):
        sdk.llamar(s, "create_box", {"length": "10 mm", "width": "10 mm", "height": "10 mm"})
    return {"documentos": sdk.recorrer_documentos(v["archivos"], caja, guardar=True)}
