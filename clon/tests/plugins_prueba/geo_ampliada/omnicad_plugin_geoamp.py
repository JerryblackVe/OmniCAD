"""Plugin de ejemplo «geoamp»: usa `geo.booleano` y `geo.caja_envolvente` (SDK 1.47, docs/plugins/README.md)."""
from omnicad.sdk import Plugin, geo

plugin = Plugin(2, sdk_minimo="1.47", descripcion="Combina dos cajas con una booleana y mide su caja envolvente.")


@plugin.herramienta("combinar", "Une, corta o interseca dos cajas de 20 mm y devuelve su volumen y su caja envolvente.")
def combinar(sesion, operacion: str = "unir", desplazamiento: float = 10.0):
    """operacion: unir, cortar o intersecar.
    desplazamiento: cuánto se corre la segunda caja sobre X, en mm."""
    a = geo.caja(20, 20, 20)
    b = geo.caja(20, 20, 20, (desplazamiento, 0, 0))
    resultado = geo.booleano(a, b, operacion)
    minimo, maximo = geo.caja_envolvente(resultado)
    return {"volume_mm3": geo.volumen(resultado), "min": list(minimo), "max": list(maximo)}
