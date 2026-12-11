"""Plugin de ejemplo «torre» (SDK 1.24): una extrusión que se ajusta desde la vista con la flecha, el anillo, un asa
propia y botones flotantes, y una estrella de boceto con su asa (docs/plugins/README.md › «Manipuladores propios»)."""
import math

from omnicad import sdk

plugin = sdk.Plugin(1, sdk_minimo="1.24", descripcion="Extrusión con asas propias y una estrella que se estira.")
_SEPARACION = 15.0      # mm entre la flecha y el asa «Esquina», para que no se pisen
_TOPE = 30.0            # grados de inclinación


@plugin.operacion
class Torre(sdk.Compuesta):
    """Un perfil extruido con su inclinación. Equivale en Fusion a Crear › Extruir con ángulo de salida."""
    TIPO = "plugin_torre__torre_v1"
    ETIQUETA, ICONO = "Torre", "T"
    PARAMS = {"perfil": [], "alto": "20 mm", "conicidad": "0 deg", "lados": "un_lado", "comparar": True}
    EXPRESIONES = ("alto", "conicidad")

    def pasos(self, v, estado):
        return [{"tipo": "extrusion", "params": {       # `v` trae las expresiones como se escribieron
            "perfiles": v["perfil"], "distancia": v["alto"], "conicidad": v["conicidad"], "direccion": v["lados"]}}]


def _posicion_esquina(valores):
    """La esquina: a un lado según cuánto se abre la pared y arriba según el alto."""
    return (_SEPARACION + valores["alto"] * math.tan(math.radians(valores["conicidad"])), valores["alto"])


def _mover_esquina(xy, valores):
    """Un solo arrastre escribe dos campos: el alto y la inclinación."""
    alto = max(xy[1], 1.0)
    grados = math.degrees(math.atan2(xy[0] - _SEPARACION, alto))
    return {"alto": alto, "conicidad": max(-_TOPE, min(_TOPE, grados))}


def _rombo(punto, _valores):
    x, y, z = punto
    return (sdk.Polilinea(((x - 2, y, z), (x, y, z + 2), (x + 2, y, z), (x, y, z - 2)), cerrada=True, ancho=3.0,
                          color="aviso"),)


def vista(valores, estado):
    """La torre recta en fantasma (para comparar), la guía de la esquina y un cartel fijo en la pantalla."""
    if not valores["perfil"] or not valores["alto"] or valores["alto"] <= 0:
        return ()
    caras, plano = sdk.resolver_perfiles(valores["perfil"], estado)
    centros = [plano.a_uv(sdk.geo.centro_masa(c, superficie=True)) for c in caras]
    centro = tuple(sum(eje) / len(centros) for eje in zip(*centros, strict=True))     # donde nace la flecha
    dibujos = [sdk.Rotulo((-16, -16), "Tirá de la flecha o del rombo", color="guia", pantalla=True),  # abajo a la derecha
               *sdk.en_plano(plano, sdk.Circunferencia(centro, _SEPARACION, color="guia"))]
    if valores["comparar"] and valores["conicidad"]:
        recta = sdk.geo.extruir(caras, plano.normal, valores["alto"], valores["lados"] == "simetrico")
        dibujos += [sdk.fantasma(recta, color="guia"), sdk.silueta(recta, color="guia")]
    return tuple(dibujos)


# Botones flotantes y no campos repetidos (sdk.EnVista): cada dato queda en un solo lugar, la tarjeta.
_PARED = tuple(sdk.BotonVista("perfil", texto, {"conicidad": angulo}, grupo="Pared")
               for texto, angulo in (("Recta", "0 deg"), ("Inclinada", "-12 deg")))
plugin.comando(Torre, [
    ("perfil", "Perfil", "perfiles"),
    ("alto", "Alto", "longitud", {"asa": (
        sdk.Flecha("perfil"),
        sdk.AsaPropia("perfil", guia="plano", direccion=(0, -1, 0),    # plano XZ: para perfiles sobre el XY
                      donde=_posicion_esquina, mover=_mover_esquina, dibujos=_rombo, agarre=12.0))}),
    ("conicidad", "Inclinación", "angulo", {"minimo": -_TOPE, "maximo": _TOPE, "visor": _PARED,
                                            "asa": sdk.AnilloAngulo("perfil", minimo=-_TOPE, maximo=_TOPE)}),
    ("lados", "Lados", "opciones", {"opciones": {"un_lado": "Un lado", "simetrico": "Los dos"}}),
    ("comparar", "Comparar con recta", "casilla"),
], icono="extruir", ayuda="Extruye un perfil; la flecha, el anillo y la esquina lo ajustan.", pestana="SÓLIDO",
    grupo="CREAR", contexto=("perfil",), vista=vista)


@plugin.boceto("estrella", "Estrella", [("radio", "Radio", "longitud", {"minimo": 2, "maximo": 200}),
                                        ("puntas", "Puntas", "entero", {"minimo": 3, "maximo": 24})],
               puntos=1, icono="poligono", ayuda="Marcá el centro, estirá la punta y confirmá con Enter.",
               valores={"radio": 10.0, "puntas": 5},
               asas=(sdk.AsaBoceto("radio", posicion=lambda puntos, v: (puntos[0][0] + v["radio"], puntos[0][1]),
                                   valor=lambda xy, puntos, v: math.dist(xy, puntos[0])),))
def estrella(trazo, puntos, valores):
    (x, y), r, n = puntos[0], valores["radio"], valores["puntas"]
    vertices = [trazo.punto((x + radio * math.cos(i * math.pi / n), y + radio * math.sin(i * math.pi / n)))
                for i, radio in enumerate([r, r / 2] * n)]
    for a, b in zip(vertices, vertices[1:] + vertices[:1], strict=True):
        trazo.linea(a, b)
