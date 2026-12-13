"""Plugin de prueba «encaje_prueba» (P-498): ¿alcanza el SDK actual para un plugin de cajas modulares?

Dos piezas, sin tocar el SDK: una acción que dibuja una cuadrícula de celdas (cada celda, un perfil) y una herramienta
compuesta que levanta un pie en cada celda elegida. Medidas del pie: sistema Gridfinity (MIT, Zack Freedman),
solo las dimensiones: celda de 42 mm, holgura de 0,25 mm por lado, pie de 0,8 + 1,8 + 2,15 mm y radio de 3,75 mm."""
from omnicad import sdk
from omnicad.nucleo import geometria as geo

plugin = sdk.Plugin(1, sdk_minimo="1.11", descripcion="Cuadrícula de celdas y pie modular (prueba de P-498).")


@plugin.accion("cuadricula", "Cuadrícula de celdas", [
    ("columnas", "Columnas", "entero", {"minimo": 1, "maximo": 20}),
    ("filas", "Filas", "entero", {"minimo": 1, "maximo": 20}),
    ("paso", "Lado de la celda", "longitud"),
], icono="rectangulo", ayuda="Dibuja un boceto en el piso con una celda cuadrada por casillero.",
    valores={"columnas": 6, "filas": 5, "paso": "42 mm"})
def cuadricula(sesion, valores):
    """Un rectángulo por celda con lados compartidos: cada región cerrada es un perfil elegible."""
    paso = sesion.doc.parametros.evaluar(valores["paso"])
    entidades = [{"type": "rectangle", "corner1": [c * paso, f * paso], "corner2": [(c + 1) * paso, (f + 1) * paso]}
                 for f in range(valores["filas"]) for c in range(valores["columnas"])]
    boceto = sdk.llamar(sesion, "sketch_from_spec", {"plane": "XY", "entities": entidades})
    return {"sketch": boceto["sketch"]["id"], "profiles": boceto["profiles"]}


@plugin.operacion
class Pie(sdk.Compuesta):
    """Un pie modular en cada celda elegida (perfiles de un boceto del piso): caja de 41,5 mm con las esquinas redondas
    y la base achaflanada en dos tramos (0,8 abajo, 2,15 arriba, 1,8 recto entre los dos). Las celdas son rectángulos:
    de otra forma, el pie sale del tamaño de su caja envolvente.

    Por MCP y CLI, run_operation recibe los perfiles como [{"sketch": "Boceto1", "profile": 0}]."""
    TIPO = "plugin_encaje_prueba__pie_v1"
    ETIQUETA, ICONO = "Pie modular", "P"
    PARAMS = {"perfiles": [], "holgura": "0.25 mm", "radio": "3.75 mm", "base": "0.8 mm", "pared": "1.8 mm",
              "tope": "2.15 mm"}
    EXPRESIONES = ("holgura", "radio", "base", "pared", "tope")

    def pasos(self, v, estado):
        caras, plano = sdk.resolver_perfiles(v["perfiles"], estado)
        if abs(plano.normal[2]) < 0.999:
            raise sdk.ErrorOperacion("Dibujá las celdas en el piso (plano XY).")
        ocupados, pasos = set(), []     # shortcut: calcula los ids de cuerpo que dará la app («op.cN»); si cambia, usar «$cuerpo»

        def nuevo():
            k = len(ocupados) + 1
            while f"{self.id}.c{k}" in ocupados:
                k += 1
            ocupados.add(f"{self.id}.c{k}")
            return f"{self.id}.c{k}"

        for cara in caras:
            (x0, y0, _), (x1, y1, _) = geo.caja_envolvente(cara)
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
            tope_x, tope_y = (f"{x1 - x0:.9g} mm - 2 * ({v['holgura']})", f"{y1 - y0:.9g} mm - 2 * ({v['holgura']})")
            medio_x, medio_y = (f"{t} - 2 * ({v['tope']})" for t in (tope_x, tope_y))
            abajo, arriba = f"({v['base']}) + ({v['pared']})", f"({v['radio']}) - ({v['tope']})"
            caja = {"tipo": "primitiva", "params": {"forma": "caja", "caja_centrada": True, "x": f"{cx:.9g} mm",
                                                    "y": f"{cy:.9g} mm"}}
            pasos += [  # tramo de abajo: pared recta con el chaflán de 0,8 mm
                dict(caja, params=dict(caja["params"], ancho=medio_x, largo=medio_y, alto=abajo, z="0")),
                {"tipo": "empalme", "params": {"aristas": {"edges": "|Z", "body": "$cuerpo"}, "radio": arriba}},
                {"tipo": "chaflan", "params": {"aristas": {"edges": "<Z", "body": "$cuerpo"}, "distancia": v["base"]}},
                # tramo de arriba: del ancho del medio al ancho del tope. Un chaflán que se come toda la altura de la pared
                # no lo calcula el kernel («distancia muy grande»): se hace el doble de alto y se corta lo que sobra.
                dict(caja, params=dict(caja["params"], ancho=tope_x, largo=tope_y, alto=f"2 * ({v['tope']})", z=abajo)),
                {"tipo": "empalme", "params": {"aristas": {"edges": "|Z", "body": "$cuerpo"}, "radio": v["radio"]}},
                {"tipo": "chaflan", "params": {"aristas": {"edges": "<Z", "body": "$cuerpo"}, "distancia": v["tope"]}},
                dict(caja, params=dict(caja["params"], ancho=f"({tope_x}) + 2 mm", largo=f"({tope_y}) + 2 mm",
                                       alto=v["tope"], z=f"{abajo} + ({v['tope']})", operacion="cortar",
                                       objetivo="$cuerpo")),
            ]
            a, b = nuevo(), nuevo()
            ocupados.discard(b)
            pasos.append({"tipo": "combinar", "params": {"objetivo": a, "herramientas": [b], "operacion": "unir"}})
        return pasos


plugin.comando(Pie, [
    ("perfiles", "Celdas", "perfiles", {"ayuda": "Las celdas de un boceto del piso (XY) donde va un pie."}),
    ("holgura", "Holgura por lado", "longitud"),
    ("radio", "Radio de las esquinas", "longitud"),
], icono="extruir", ayuda="Levanta un pie modular en cada celda elegida.",
   pestana="SÓLIDO", grupo="CREAR", contexto=("perfil",))
