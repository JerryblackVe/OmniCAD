"""Plugin de ejemplo «notas»: datos con número de formato y migración al abrir un archivo viejo
(docs/plugins/README.md › «Datos dentro del archivo»).

Historia de sus datos (la de cualquier plugin que cambia lo que guarda):
  formato 1: {"nota": "texto"}
  formato 2: {"texto": "texto"}                          (la clave se renombró)
  formato 3: {"texto": "texto", "donde": "documento" | id de la pieza}   (hoy)
Un archivo guardado con el formato 1 o 2 se pasa al 3 solo al abrirlo, en un solo paso de deshacer.
"""
from omnicad import sdk

plugin = sdk.Plugin(2, sdk_minimo="1.59", descripcion="Notas en el diseño y en las piezas, con sus datos versionados.")
plugin.datos_version(3)


@plugin.migrar_datos(1, 2)
def de_1_a_2(datos, cuerpo):
    """Recibe una copia de lo guardado (`cuerpo` es None en el diseño, o el id de la pieza) y devuelve el dict nuevo."""
    return {"texto": datos.get("nota", "")}


@plugin.migrar_datos(2, 3)
def de_2_a_3(datos, cuerpo):
    return {**datos, "donde": "documento" if cuerpo is None else cuerpo}


@plugin.accion("anotar", "Anotar", [("texto", "Nota", "texto"), ("pieza", "Pieza (vacío: el diseño)", "texto")],
               ayuda="Guarda una nota en el diseño o en una pieza.", valores={"texto": "", "pieza": ""})
def anotar(sesion, valores):
    pieza = valores["pieza"].strip() or None
    donde = "documento" if pieza is None else sesion.cuerpo(pieza).id
    plugin.guardar_datos(sesion, {"texto": valores["texto"], "donde": donde}, cuerpo=pieza)
    return {"donde": donde}
