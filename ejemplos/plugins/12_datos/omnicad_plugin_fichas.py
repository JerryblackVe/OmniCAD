"""Plugin de ejemplo «fichas»: anota datos en una pieza y en el diseño, y viajan dentro del archivo
(docs/plugins/README.md › «Datos dentro del archivo»)."""
from omnicad import sdk

plugin = sdk.Plugin(1, sdk_minimo="1.16", descripcion="Anota las piezas; las notas se guardan dentro del archivo.")


@plugin.accion("anotar", "Anotar pieza", [
    ("pieza", "Pieza", "cuerpo"),
    ("nota", "Nota", "texto"),
    ("obra", "Obra", "texto", {"ayuda": "Nombre de la obra o del cliente; vale para todo el diseño."}),
], ayuda="Guarda una nota en la pieza elegida. Una nota vacía la borra.", valores={"nota": "", "obra": ""})
def anotar(sesion, valores):
    """Los datos de la pieza y los del diseño van aparte; los dos entran en deshacer."""
    nota = valores["nota"].strip()
    plugin.guardar_datos(sesion, {"nota": nota} if nota else {}, cuerpo=valores["pieza"])
    if obra := valores["obra"].strip():
        plugin.guardar_datos(sesion, {"obra": obra})
    return {"pieza": valores["pieza"], "nota": nota}


@plugin.panel("resumen", "Fichas", ayuda="Muestra la obra y las notas guardadas en el diseño.")
def resumen(sesion):
    lineas = [f"Obra: {plugin.datos(sesion).get('obra', 'sin anotar')}"]
    for cuerpo in sesion.doc.estado_final.cuerpos.values():
        if nota := plugin.datos(sesion, cuerpo.id).get("nota"):
            lineas.append(f"{cuerpo.nombre}: {nota}")
    return "\n".join(lineas)
