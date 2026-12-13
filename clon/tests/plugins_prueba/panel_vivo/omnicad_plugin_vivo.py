"""Ejemplo del panel vivo y de la tarjeta escrita desde un evento (SDK 1.42).

- Panel «piezas»: lista los cuerpos; un botón agrega una losa y tocar una fila la quita (acciones del mismo plugin,
  un paso de deshacer cada una). El panel se recalcula solo cuando cambia el diseño.
- Comando «losas»: una rejilla de celdas; un clic en la vista (con el gesto del plugin) prende o apaga la celda bajo
  el cursor con `detalle["tarjeta"].escribir(celdas=...)`, y la previa se recalcula."""
from omnicad import sdk

COLUMNAS, FILAS = 6, 4

plugin = sdk.Plugin(sdk.VERSION_API, sdk_minimo="1.42", descripcion="Panel vivo y celdas escritas desde un clic.")


@plugin.operacion
class Losas(sdk.Compuesta):
    TIPO = "plugin_vivo__losas_v1"
    ETIQUETA, ICONO = "Losas vivas", "L"
    PARAMS = {"celdas": [[0, 0]], "lado": "20 mm", "alto": "5 mm"}
    EXPRESIONES = ("lado", "alto")

    def pasos(self, v, estado):
        try:
            celdas = sdk.celdas_validas(v["celdas"], COLUMNAS, FILAS)
        except ValueError as exc:
            raise sdk.ErrorOperacion(str(exc), campo="celdas") from exc
        if not celdas:
            raise sdk.ErrorOperacion("Elegí al menos una celda", campo="celdas")
        return [{"tipo": "primitiva", "params": {
            "forma": "caja", "caja_centrada": True, "ancho": v["lado"], "largo": v["lado"], "alto": v["alto"],
            "x": f"{c + 0.5} * ({v['lado']})", "y": f"{f + 0.5} * ({v['lado']})", "z": "0"}} for c, f in celdas]


plugin.comando(Losas, [
    ("celdas", "Celdas", "celdas", {"columnas": COLUMNAS, "filas": FILAS}),
    ("lado", "Lado de la celda", "longitud"),
    ("alto", "Alto", "longitud"),
], icono="caja", ayuda="Levanta una losa en cada celda que prendas.", pestana="SÓLIDO", grupo="CREAR")


@plugin.accion("agregar", "Agregar una losa", [("lado", "Lado", "longitud")], ayuda="Suma una losa al diseño.",
               valores={"lado": "20 mm"})
def agregar(sesion, v):
    n = len(sesion.doc.estado_final.cuerpos)
    sdk.llamar(sesion, "create_box", {"length": v["lado"], "width": v["lado"], "height": "5 mm", "x": f"{n} * 30"})


@plugin.accion("quitar", "Quitar una losa", [("fila", "Fila", "entero")], ayuda="Quita el cuerpo de esa fila (desde 0).",
               valores={"fila": 0})
def quitar(sesion, v):
    cuerpos = list(sesion.doc.estado_final.cuerpos)
    if v["fila"] >= len(cuerpos):
        raise ValueError("No hay un cuerpo en esa fila")
    sdk.llamar(sesion, "remove_bodies", {"bodies": [cuerpos[v["fila"]]]})


@plugin.panel("piezas", "Piezas", ayuda="Lista las piezas; el botón agrega y tocar una fila la quita.")
def piezas(sesion):
    cuerpos = list(sesion.doc.estado_final.cuerpos)
    return [f"Hay {len(cuerpos)} pieza(s).", sdk.Tabla(["Pieza"], [(c,) for c in cuerpos], al_elegir="quitar"),
            sdk.Boton("Agregar una losa", "agregar", {"lado": "30 mm"})]


def _celda_bajo_el_rayo(detalle, lado):
    """La celda [columna, fila] donde el rayo cruza el plano Z = 0, o None si cae fuera de la rejilla."""
    (ox, oy, oz), (dx, dy, dz) = detalle["rayo"]
    if abs(dz) < 1e-9:
        return None
    t = -oz / dz
    c, f = int((ox + dx * t) // lado), int((oy + dy * t) // lado)
    return [c, f] if 0 <= c < COLUMNAS and 0 <= f < FILAS and ox + dx * t >= 0 and oy + dy * t >= 0 else None


@plugin.evento("puntero")
def al_puntero(doc, detalle):
    """Un clic izquierdo sobre la rejilla prende o apaga esa celda en la tarjeta abierta; True: el clic es nuestro."""
    tarjeta = detalle.get("tarjeta")
    if detalle["tipo"] != "presionar" or tarjeta is None or detalle.get("boton") != "izquierdo" or "rayo" not in detalle:
        return False
    if tarjeta.comando != Losas.TIPO:
        return False
    celda = _celda_bajo_el_rayo(detalle, 20.0)
    if celda is None:
        return False
    celdas = [c for c in tarjeta.valores["celdas"] if c != celda]
    if len(celdas) == len(tarjeta.valores["celdas"]):
        celdas.append(celda)
    tarjeta.escribir(celdas=celdas)
    return True
