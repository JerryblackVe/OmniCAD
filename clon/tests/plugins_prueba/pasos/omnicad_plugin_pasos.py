"""Ejemplo de tarjetas en pasos y encadenadas (SDK 1.52): «Cajita» tiene dos pasos («Medidas» y «Tapa»; cada uno muestra sus
cinco campos y el resto en «Más opciones») y al aceptarla se abre «Tapa de cajita» con el ancho y el largo ya puestos."""
from omnicad.sdk import ErrorOperacion, Operacion, Plugin, geo

plugin = Plugin(2, sdk_minimo="1.52", descripcion="Una caja en dos pasos y su tapa encadenada.")


@plugin.operacion
class Cajita(Operacion):
    """Caja hueca de ancho × largo × alto con paredes y fondo, y un agujero opcional en el fondo."""
    TIPO = "plugin_pasos__cajita_v1"
    ETIQUETA, ICONO = "Cajita", "C"
    PARAMS = {"ancho": "60 mm", "largo": "40 mm", "alto": "20 mm", "pared": "2 mm", "fondo": "2 mm", "agujero": "0 mm",
              "agujero_x": "30 mm", "con_tapa": False, "tapa_alto": "4 mm", "holgura": "0.2 mm"}
    EXPRESIONES = ("ancho", "largo", "alto", "pared", "fondo", "agujero", "agujero_x", "tapa_alto", "holgura")

    def ejecutar(self, estado, ctx):
        ancho, largo, alto, pared, fondo, agujero, x, tapa, holgura = (
            ctx.evaluar(self.p[c]) for c in ("ancho", "largo", "alto", "pared", "fondo", "agujero", "agujero_x",
                                             "tapa_alto", "holgura"))
        if min(ancho, largo, alto, pared, fondo) <= 0 or 2 * pared >= min(ancho, largo) or fondo >= alto:
            raise ErrorOperacion("Las medidas tienen que ser mayores que cero y las paredes dejar un hueco.")
        huecos = [geo.caja(ancho - 2 * pared, largo - 2 * pared, alto, (pared, pared, fondo))]
        if agujero > 0:
            huecos.append(geo.cilindro(agujero / 2, fondo + 2, (x, largo / 2, -1)))
        estado.nuevo_cuerpo(self.id, geo.cortar_varias(geo.caja(ancho, largo, alto), huecos))
        if self.p["con_tapa"]:
            estado.nuevo_cuerpo(self.id, geo.caja(ancho - 2 * holgura, largo - 2 * holgura, tapa, (holgura, holgura, alto)))


@plugin.operacion
class TapaDeCajita(Operacion):
    """Una tapa lisa de ancho × largo × alto, apoyada en el plano de la base."""
    TIPO = "plugin_pasos__tapa_v1"
    ETIQUETA, ICONO = "Tapa de cajita", "T"
    PARAMS = {"ancho": "60 mm", "largo": "40 mm", "tapa_alto": "4 mm"}
    EXPRESIONES = ("ancho", "largo", "tapa_alto")

    def ejecutar(self, estado, ctx):
        ancho, largo, alto = (ctx.evaluar(self.p[c]) for c in ("ancho", "largo", "tapa_alto"))
        if min(ancho, largo, alto) <= 0:
            raise ErrorOperacion("Las medidas tienen que ser mayores que cero.")
        estado.nuevo_cuerpo(self.id, geo.caja(ancho, largo, alto))


plugin.comando(Cajita, [
    ("ancho", "Ancho", "longitud", {"paso": "Medidas"}),
    ("largo", "Largo", "longitud", {"paso": "Medidas"}),
    ("alto", "Alto", "longitud", {"paso": "Medidas"}),
    ("pared", "Pared", "longitud", {"paso": "Medidas"}),
    ("fondo", "Fondo", "longitud", {"paso": "Medidas"}),
    # Los dos siguientes van a «Más opciones» del paso (cinco a la vista por paso).
    ("agujero", "Agujero en el fondo", "longitud", {"paso": "Medidas", "ayuda": "0 = sin agujero."}),
    ("agujero_x", "Posición del agujero", "longitud", {"paso": "Medidas"}),
    ("con_tapa", "Agregar tapa", "casilla", {"paso": "Tapa"}),
    ("tapa_alto", "Alto de la tapa", "longitud", {"paso": "Tapa", "visible_si": {"con_tapa": True}}),
    ("holgura", "Holgura", "longitud", {"paso": "Tapa", "visible_si": {"con_tapa": True}}),
], icono="caja", ayuda="Crea una caja hueca en dos pasos; al aceptar se abre su tapa.", siguiente=TapaDeCajita)

plugin.comando(TapaDeCajita, [
    ("ancho", "Ancho", "longitud"),
    ("largo", "Largo", "longitud"),
    ("tapa_alto", "Alto", "longitud"),
], icono="caja", ayuda="Crea una tapa lisa.")
