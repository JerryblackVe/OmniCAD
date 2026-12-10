"""Plugin de ejemplo «historial» (SDK 1.10): anota lo que pasa en el diseño y lo muestra (docs/plugins/README.md)."""
from collections import deque

from omnicad.sdk import Plugin

plugin = Plugin(1, sdk_minimo="1.10", descripcion="Lista lo último que pasó en el diseño.")
HECHOS = deque(maxlen=50)


def _anotar(evento, texto):
    HECHOS.append({"event": evento, "detail": texto})


@plugin.evento("seleccion_cambiada")        # solo en la ventana; `elegidos` es lo mismo que get_selection
def al_elegir(doc, elegidos):
    _anotar("seleccion_cambiada", f"Elementos elegidos: {len(elegidos)}")


@plugin.evento("paso_borrado")
def al_borrar(doc, paso):
    _anotar("paso_borrado", f"Borraste «{paso.nombre}»")


@plugin.evento("paso_suprimido")
def al_suprimir(doc, paso):
    _anotar("paso_suprimido", f"«{paso.nombre}» quedó {'suprimido' if paso.suprimida else 'activo'}")


@plugin.evento("cambio_deshecho")
def al_deshacer(doc, _nada):
    _anotar("cambio_deshecho", "Deshiciste un cambio")


@plugin.evento("cambio_rehecho")
def al_rehacer(doc, _nada):
    _anotar("cambio_rehecho", "Rehiciste un cambio")


@plugin.evento("parametro_cambiado")
def al_cambiar_parametro(doc, nombre):
    valor = next((p.expresion for p in doc.parametros if p.nombre == nombre), None)
    _anotar("parametro_cambiado", f"Parámetro «{nombre}» {'quitado' if valor is None else f'= {valor}'}")


@plugin.evento("documento_cerrado")
def al_cerrar(doc, ruta):
    _anotar("documento_cerrado", f"Se cerró «{doc.nombre}»")


@plugin.herramienta("ultimos", "Lo último que pasó en el diseño (hasta 50 avisos, el más nuevo al final).")
def ultimos(sesion):
    """
    """
    return {"events": list(HECHOS)}


@plugin.panel("resumen", "Qué pasó", icono="lista_materiales", ayuda="Lista lo último que pasó en el diseño.")
def resumen(sesion):
    return "\n".join(h["detail"] for h in HECHOS) or "Todavía no pasó nada."
