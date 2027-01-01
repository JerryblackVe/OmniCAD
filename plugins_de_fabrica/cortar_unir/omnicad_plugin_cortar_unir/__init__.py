"""Cortar y unir: parte una pieza con un plano o una línea de boceto y le pone conectores que se imprimen sin soportes.
«Unir dos piezas» pone los mismos conectores entre dos piezas que ya se tocan.

Cada comando es una tarjeta y un solo paso del timeline. La geometría vive en `motor.py` (solo OCP y numpy)."""
from importlib import resources
from typing import Literal

import numpy as np
from omnicad import sdk
from omnicad.sdk import ErrorOperacion, Operacion, aplicar_resultado

from . import conectores, motor

plugin = sdk.Plugin(2, sdk_minimo="1.91", descripcion="Parte una pieza grande en dos y le pone conectores que se "
                                                     "imprimen sin soportes con el corte hacia arriba (tarugos, imanes, colas de milano y más).")

HOLGURA_FABRICA = 0.1        # mm por lado cuando la persona no calibró su impresora (plan §4)
_SALIENTE = ("clavija_integral", "lengueta", "bayoneta", "encastre", "riel")     # los que tienen lado «macho»: se pueden intercambiar
_ETIQUETAS = {"iman": ("Diámetro del imán", "Espesor del imán"), "lengueta": ("Grosor de la lengüeta", "Alto de la lengüeta"),
              "propio": ("Ancho del conector", "Mitad del alto")}
_CORTE = ("plano", "curva_boceto")
Expr = float | str          # un número en mm o una expresión con parámetros (como las herramientas de la app)


def _icono(nombre):
    return resources.files(__package__).joinpath("iconos", nombre + ".png").read_bytes()


# ------------------------------------------------------------------ lo que la operación necesita del documento
def _pieza(estado, valor):
    """(id, cuerpo) de la pieza a cortar: la elegida o, si no hay ninguna, el único sólido del documento."""
    ref = valor.get("cuerpo") if isinstance(valor, dict) else valor
    if not ref:
        solidos = [k for k, c in estado.cuerpos.items() if c.tipo == "solido"]
        if len(solidos) != 1:
            raise ErrorOperacion("Elegí la pieza a cortar", campo="pieza")
        ref = solidos[0]
    cuerpo = estado.cuerpos.get(ref)
    if cuerpo is None or cuerpo.tipo != "solido":
        raise ErrorOperacion("Elegí un cuerpo sólido para cortar", campo="pieza")
    return ref, cuerpo


def _puntos(estado, valor):
    """Los puntos 3D que la persona eligió para colocar los conectores (vacío = que se repartan solos)."""
    return [np.array(e.punto, float) for e in sdk.resolver_seleccion(valor, estado, "puntos")] if valor else []


def _solido(estado, valor, campo, falta):
    """(id, cuerpo) del sólido elegido en `campo`."""
    ref = valor.get("cuerpo") if isinstance(valor, dict) else valor
    cuerpo = estado.cuerpos.get(ref) if ref else None
    if cuerpo is None or cuerpo.tipo != "solido":
        raise ErrorOperacion(falta, campo=campo)
    return ref, cuerpo


def _dos_piezas(estado, a, b):
    ida = _solido(estado, a, "pieza_a", "Elegí la pieza A")
    idb = _solido(estado, b, "pieza_b", "Elegí la pieza B")
    if ida[0] == idb[0]:
        raise ErrorOperacion("Elegí dos piezas distintas", campo="pieza_b")
    return ida, idb


def _conector(estado, tipo, valor, *piezas):
    """La forma del cuerpo elegido como conector propio (solo con ese tipo de unión); no puede ser una de `piezas`."""
    if tipo != "propio":
        return None
    ref = valor.get("cuerpo") if isinstance(valor, dict) else valor
    cuerpo = estado.cuerpos.get(ref) if ref else None
    if cuerpo is None or cuerpo.tipo != "solido":
        raise ErrorOperacion("Elegí el cuerpo que va de conector.", campo="conector")
    if ref in piezas:
        raise ErrorOperacion("El conector no puede ser la pieza que unís.", campo="conector")
    return cuerpo.forma


def _nombre_libre(usados, base):
    """`base`, o `base 2`, `base 3`… si ese nombre ya lo tiene otro cuerpo; lo anota en `usados`."""
    nombre, n = base, 2
    while nombre in usados:
        nombre, n = f"{base} {n}", n + 1
    usados.add(nombre)
    return nombre


def _plano_de_corte(estado, valor):
    """(punto, normal) del plano de corte: un plano o cara plana tal cual; una línea recta de boceto da el plano que la
    contiene y es perpendicular al boceto."""
    ent = sdk.resolver_seleccion(valor, estado, _CORTE)[0]
    if ent.tipo != "curva_boceto":
        return np.array(ent.plano.origen, float), np.array(ent.plano.normal, float)
    if ent.eje is None:
        raise ErrorOperacion("Elegí una línea recta del boceto.", campo="corte")
    punto, direccion = (np.array(v, float) for v in ent.eje)
    normal = np.cross(direccion, np.array(ent.plano.normal, float))
    largo = np.linalg.norm(normal)
    if largo < 1e-9:
        raise ErrorOperacion("La línea no sirve para cortar: probá otra", campo="corte")
    return punto, normal / largo


@plugin.operacion
class CortarUnir(Operacion):
    """Parte una pieza en dos por un plano y los une con clavijas o colas de milano. Equivale en Fusion a Dividir cuerpo
    más los conectores modelados a mano."""
    TIPO = "plugin_cortar_unir__cortar_unir_v1"
    ETIQUETA, ICONO = "Cortar y unir", "U"
    PARAMS = {"corte": None, "tipo": "clavija_suelta", "ancho": "8 mm", "profundidad": "8 mm",
              "holgura": f"{HOLGURA_FABRICA} mm", "pieza": "", "posicion": "0 mm", "cantidad": 2, "puntos": [],
              "conector": "", "invertir": False, "distancia": "0 mm", "version_calculo": motor.VERSION_CALCULO}
    PARAMS_AL_ABRIR = {"version_calculo": 1}       # un paso guardado sin la clave se calcula como antes
    EXPRESIONES = ("ancho", "profundidad", "holgura", "posicion", "distancia")

    def dependencias(self):
        pieza = self.p.get("pieza")
        pieza = pieza.get("cuerpo") if isinstance(pieza, dict) else pieza
        conector = self.p.get("conector")
        conector = conector.get("cuerpo") if isinstance(conector, dict) else conector
        propias = {c.split(".c")[0] for c in (pieza, conector) if c}
        return (super().dependencias() | propias | sdk.dependencias_de(self.p.get("corte"))
                | sdk.dependencias_de(self.p.get("puntos")))

    def ejecutar(self, estado, ctx):
        pid, pieza = _pieza(estado, self.p["pieza"])
        punto, normal = _plano_de_corte(estado, self.p["corte"])
        punto = punto + normal * _medida(ctx, self.p, "posicion")
        try:
            res = motor.dividir(pieza.forma, punto, normal, self.p["tipo"], _medida(ctx, self.p, "ancho"),
                                _medida(ctx, self.p, "profundidad"), _medida(ctx, self.p, "holgura"), self.p["cantidad"],
                                _puntos(estado, self.p["puntos"]), _conector(estado, self.p["tipo"], self.p["conector"], pid),
                                self.p["invertir"], _medida(ctx, self.p, "distancia"), self.p["version_calculo"])
        except motor.ErrorMotor as exc:
            raise ErrorOperacion(str(exc)) from exc
        pedazos = aplicar_resultado(estado, ctx, self.id, res.semi, "cortar", objetivo=pid)     # queda la parte A
        for pedazo in pedazos:          # B-2556: si quedó partida (una U), cada pedazo es un cuerpo y lleva lo suyo
            for herramienta, operacion in ((res.unir_A, "unir"), (res.cortar_A, "cortar")):
                if herramienta is not None and len(pedazos) > 1:
                    herramienta = motor.lo_que_toca(herramienta, estado.cuerpos[pedazo].forma)
                if herramienta is not None:
                    aplicar_resultado(estado, ctx, self.id, herramienta, operacion, objetivo=pedazo)
        # el plugin corre en otro proceso: los nombres se dan al crear el cuerpo, no después
        usados = {c.nombre for _k, c in estado.cuerpos.items()}
        estado.nuevo_cuerpo(self.id, res.B, nombre=_nombre_libre(usados, f"{pieza.nombre} (parte B)"), copia_de=pid)
        _sueltas(estado, self.id, res, usados)
        for aviso in res.avisos:
            ctx.aviso(aviso)


@plugin.operacion
class UnirPiezas(Operacion):
    """Pone conectores entre dos piezas que se tocan en una cara plana. Equivale en Fusion a modelar a mano el perno y
    su agujero en cada cuerpo."""
    TIPO = "plugin_cortar_unir__unir_piezas_v1"
    ETIQUETA, ICONO = "Unir dos piezas", "U"
    PARAMS = {"pieza_a": "", "pieza_b": "", "tipo": "clavija_suelta", "ancho": "8 mm", "profundidad": "8 mm",
              "holgura": f"{HOLGURA_FABRICA} mm", "cantidad": 2, "puntos": [], "conector": "", "invertir": False,
              "distancia": "0 mm", "version_calculo": motor.VERSION_CALCULO}
    PARAMS_AL_ABRIR = {"version_calculo": 1}
    EXPRESIONES = ("ancho", "profundidad", "holgura", "distancia")

    def dependencias(self):
        refs = (self.p.get(k) for k in ("pieza_a", "pieza_b", "conector"))
        cuerpos = (r.get("cuerpo") if isinstance(r, dict) else r for r in refs)
        return (super().dependencias() | {c.split(".c")[0] for c in cuerpos if c}
                | sdk.dependencias_de(self.p.get("puntos")))

    def ejecutar(self, estado, ctx):
        con_saliente, con_hueco = _dos_piezas(estado, self.p["pieza_a"], self.p["pieza_b"])
        if self.p["invertir"]:
            con_saliente, con_hueco = con_hueco, con_saliente
        try:
            res = motor.unir_piezas(con_saliente[1].forma, con_hueco[1].forma, self.p["tipo"], _medida(ctx, self.p, "ancho"),
                                    _medida(ctx, self.p, "profundidad"), _medida(ctx, self.p, "holgura"), self.p["cantidad"],
                                    _puntos(estado, self.p["puntos"]), _conector(estado, self.p["tipo"], self.p["conector"], con_saliente[0], con_hueco[0]),
                                    _medida(ctx, self.p, "distancia"), self.p["version_calculo"])
        except motor.ErrorMotor as exc:
            raise ErrorOperacion(str(exc)) from exc
        for herramienta, operacion, objetivo in ((res.unir_A, "unir", con_saliente[0]), (res.cortar_A, "cortar", con_saliente[0]),
                                                 (res.cortar_B, "cortar", con_hueco[0])):
            if herramienta is not None:
                aplicar_resultado(estado, ctx, self.id, herramienta, operacion, objetivo=objetivo)
        _sueltas(estado, self.id, res, {c.nombre for _k, c in estado.cuerpos.items()})
        for aviso in res.avisos:
            ctx.aviso(aviso)


def _medida(ctx, p, clave):
    """P-688: la medida `clave` ya evaluada; si no es un número, el error dice en qué campo."""
    try:
        return ctx.evaluar(p[clave])
    except Exception:      # noqa: BLE001  (expresión vacía o con un nombre que no existe)
        raise ErrorOperacion(f"{_NOMBRES_MEDIDA[clave]}: escribí un número o un parámetro.", campo=clave) from None


_NOMBRES_MEDIDA = {"ancho": "Ancho", "profundidad": "Profundidad", "holgura": "Holgura", "posicion": "Posición",
                   "distancia": "Separación"}


def _sueltas(estado, op_id, res, usados):
    for n, (nombre, forma) in enumerate(res.sueltas, 1):
        estado.nuevo_cuerpo(op_id, forma, nombre=_nombre_libre(usados, f"{nombre} {n}" if len(res.sueltas) > 1 else nombre))


# ------------------------------------------------------------------ la tarjeta
def _con_plano(valores):
    """La posición solo tiene sentido con un plano: una línea de boceto ya fija dónde se corta."""
    corte = valores.get("corte") or []
    for item in corte if isinstance(corte, list) else [corte]:      # la tarjeta guarda una lista de elegidos
        if isinstance(item, dict) and "curva_boceto" in (item.get("tipo"), (item.get("ref") or {}).get("tipo")):
            return False
    return True


_cache = {}


def _resultado(estado, valores):
    """El corte de la tarjeta (con su memoria de la última cuenta: la vista se vuelve a pedir con cada movimiento)."""
    if not valores.get("corte"):
        return None
    clave = (repr(valores), id(estado))
    if clave not in _cache:
        _cache.clear()
        try:
            pid, pieza = _pieza(estado, valores.get("pieza") or "")
            punto, normal = _plano_de_corte(estado, valores["corte"])
            if valores.get("posicion"):
                punto = punto + normal * valores["posicion"]
            minimo, maximo = motor.caja(pieza.forma)
            medidas = tuple(maximo - minimo)
            if None in (valores["ancho"], valores["profundidad"], valores["holgura"]):
                raise ErrorOperacion("Completá ancho, profundidad y holgura")
            res = motor.dividir(pieza.forma, punto, normal, valores["tipo"], valores["ancho"], valores["profundidad"],
                                valores["holgura"], valores["cantidad"], _puntos(estado, valores["puntos"]),
                                _conector(estado, valores["tipo"], valores["conector"], pid), valores["invertir"],
                                valores.get("distancia") or 0.0)
            _cache[clave] = (res, medidas, None)
        except (ErrorOperacion, motor.ErrorMotor, TypeError) as exc:
            _cache[clave] = (None, None, str(exc))
    return _cache[clave]


def vista(valores, estado):
    """Lo que se ve mientras la tarjeta está abierta: el corte, los centros de los conectores y el estado."""
    hecho = _resultado(estado, valores)
    if hecho is None:
        return (sdk.Rotulo((320, 16), "Elegí un plano del origen, una cara o una línea", color="guia", pantalla=True),)
    return _dibujo(valores, *hecho, ya_cortada=_ya_cortada(estado, valores))


def _ya_cortada(estado, valores):
    """B-2561: la pieza ya pasó por un corte (se conoce por el nombre de sus partes): alguna queda con dos caras de corte."""
    try:
        nombre = _pieza(estado, valores.get("pieza") or "")[1].nombre
    except ErrorOperacion:
        return False
    return "(parte B)" in nombre or any(c.nombre.startswith(f"{nombre} (parte B)") for _k, c in estado.cuerpos.items())


def vista_unir(valores, estado):
    """La previa de «Unir dos piezas»: dónde va cada conector."""
    if not (valores.get("pieza_a") and valores.get("pieza_b")):
        return (sdk.Rotulo((320, 16), "Elegí las dos piezas que se tocan", color="guia", pantalla=True),)
    clave = (repr(valores), id(estado))
    if clave not in _cache:
        _cache.clear()
        try:
            a, b = _dos_piezas(estado, valores["pieza_a"], valores["pieza_b"])
            if valores.get("invertir"):
                a, b = b, a
            if None in (valores["ancho"], valores["profundidad"], valores["holgura"]):
                raise ErrorOperacion("Completá ancho, profundidad y holgura")
            res = motor.unir_piezas(a[1].forma, b[1].forma, valores["tipo"], valores["ancho"], valores["profundidad"],
                                    valores["holgura"], valores["cantidad"], _puntos(estado, valores["puntos"]),
                                    _conector(estado, valores["tipo"], valores["conector"], a[0], b[0]), valores.get("distancia") or 0.0)
            _cache[clave] = (res, None, None)
        except (ErrorOperacion, motor.ErrorMotor, TypeError) as exc:
            _cache[clave] = (None, None, str(exc))
    return _dibujo(valores, *_cache[clave])


def _rotulo(y, texto, color):
    """Un texto fijo en pantalla: la app rechaza (y borra toda la previa) los de más de 60 letras."""
    return sdk.Rotulo((320, y), texto if len(texto) <= 60 else texto[:59] + "…", color=color, pantalla=True)


def _dibujo(valores, res, medidas, error, ya_cortada=False):
    if error:
        return (_rotulo(16, error, "error"),)
    sin_soporte = valores["tipo"] != "propio" or not any("soporte" in a for a in res.avisos)    # dividir ya rechazó los demás
    # B-2561: «sin soportes» depende de cómo se apoya cada parte en la cama, y una sola cara puede mirar arriba
    if not sin_soporte:
        estado, color = "No disponible: necesitaría soporte", "error"
    elif ya_cortada:
        estado, color = "La parte con 2 cortes pide soporte en una de esas caras", "aviso"
    else:
        cara = "el corte" if medidas else "la unión"
        estado, color = f"✓ Sin soportes si imprimís cada parte con {cara} arriba", "ok"
    pieza = ("Pieza: %.1f × %.1f × %.1f mm" % medidas).replace(".", ",") if medidas else None
    # P-687: la cantidad es por cada parte del corte; con varias partes se dice como dato
    if pieza and _SIN_PUNTOS(valores) and len(res.centros) > valores["cantidad"]:
        pieza = f"{pieza} · {valores['cantidad']} conectores por parte"[:60]
    dibujos = [sdk.Marcas([tuple(c) for c in res.centros], tamano=9, color="acento"),
               *([sdk.Rotulo((320, 34), pieza, color="guia", pantalla=True)] if pieza else []),
               _rotulo(16, estado, color)]
    conectores = [f for f in (res.unir_A, *(f for _n, f in res.sueltas)) if f is not None]
    dibujos += [sdk.silueta(f, ancho=3, color="aviso") for f in conectores]       # su contorno se ve aunque quede dentro de la pieza
    dibujos += [_rotulo(52 + 18 * k, aviso, "aviso") for k, aviso in enumerate(res.avisos)]
    return tuple(dibujos)


def _mm(valor):
    """B-2570: en la tarjeta el valor llega como texto («8 mm»); None si es una expresión que no se lee acá."""
    try:
        return float(str(valor).lower().replace("mm", "").replace(",", ".").strip())
    except ValueError:
        return None


def _que_es(v):
    """El renglón bajo el mosaico: nombre de la unión elegida y qué es (del imán, la medida del bolsillo)."""
    if v.get("tipo") == "iman":
        ancho, prof, holgura = (_mm(v.get(k)) for k in ("ancho", "profundidad", "holgura"))
        if ancho and prof is not None:
            return ("Bolsillo: %.1f × %.1f mm" % (ancho + 2 * (holgura or 0), prof + (holgura or 0))).replace(".", ",")
    tipo = v.get("tipo")
    return f"{motor.TIPOS[tipo]}: {motor.QUE_ES[tipo].lower()}" if tipo in motor.QUE_ES else ""


def _etiqueta(indice, normal):
    return lambda v: _ETIQUETAS.get(v.get("tipo"), (normal, normal))[indice]


_UNION = {"grupo": "Unión", "grupo_hint": _que_es}                         # el renglón bajo el mosaico
_PUNTUAL = lambda v: v.get("tipo") in conectores.PUNTUALES       # noqa: E731
_SIN_PUNTOS = lambda v: _PUNTUAL(v) and not v.get("puntos")      # noqa: E731  (P-697: con Puntos mandan ellos)

_CAMPOS_CORTAR = [
    ("pieza", "Pieza", "cuerpo", {"opcional": True, "ayuda": "La pieza a cortar. Si hay un solo sólido, no hace falta elegirla."}),
    ("corte", "Corte", _CORTE, {"ayuda": "Un plano o una cara plana, o una línea recta de un boceto."}),
    ("tipo", "Tipo de unión", "opciones", {
        "opciones": motor.TIPOS,
        "iconos": {clave: _icono(clave) for clave in motor.TIPOS},
        "por_fila": 5, "etiqueta_arriba": True,
        "ayuda": "Tarugo, llave en cruz y mariposa son piezas aparte que se imprimen además de las dos partes; el resto "
                 "sale de la pieza. Imán: bolsillos para imanes que comprás. Propio: usás un cuerpo tuyo.", **_UNION}),
    ("ancho", "Ancho", "longitud", {"minimo": 1, "etiqueta_si": _etiqueta(0, "Ancho"),
                                    "ayuda": "Diámetro del tarugo, del perno o del imán; ancho de la cola de milano o largo "
                                             "de la cruz.", **_UNION}),
    ("profundidad", "Profundidad", "longitud", {"minimo": 1, "etiqueta_si": _etiqueta(1, "Profundidad"),
                                                "ayuda": "Cuánto entra el conector en cada parte (del imán, su espesor).",
                                                **_UNION}),
    ("holgura", "Holgura", "longitud", {"minimo": 0, "ayuda": "Espacio por lado para que las piezas encajen (0,10 mm "
                                                             "si no calibraste tu impresora).", **_UNION}),
    ("conector", "Cuerpo conector", "cuerpo", {"opcional": True, "visible_si": {"tipo": "propio"}, "a_la_vista": True,
                                              "ayuda": "El cuerpo que se usa de conector: su eje vertical (Z) es el de "
                                                       "inserción. Se centra sobre el corte y se escala al ancho y la "
                                                       "profundidad. Sigue en la escena: ocultalo.", **_UNION}),
    ("cantidad", "Cantidad", "entero", {"minimo": 1, "maximo": motor.MAX_CONECTORES, "visible_si": _SIN_PUNTOS,
                                        "grupo": "Colocación",
                                        "ayuda": "Cuántos conectores se reparten en la sección (si elegís puntos, "
                                                 "se pone uno en cada punto)."}),
    ("distancia", "Separación entre centros", "longitud", {
        "minimo": 0, "visible_si": lambda v: _SIN_PUNTOS(v) and (v.get("cantidad") or 1) > 1, "grupo": "Colocación",
        "ayuda": "0 = se reparten solos. Con un valor, quedan en fila a esa distancia, centrados en el corte."}),
    ("puntos", "Puntos", "puntos", {"opcional": True, "visible_si": _PUNTUAL, "grupo": "Colocación",
                                    "ayuda": "Opcional: vértices o puntos de boceto sobre el corte donde va cada conector. "
                                             "Los que queden a menos de 1,2 mm del borde se omiten."}),
    ("invertir", "Saliente en la otra parte", "casilla", {
        "visible_si": lambda v: v.get("tipo") in _SALIENTE, "grupo": "Colocación",
        "ayuda": "Cambia qué parte lleva el saliente y cuál el hueco."}),
    ("posicion", "Posición del corte", "longitud", {"visible_si": _con_plano, "asa": sdk.Flecha("corte"),
                                                    "ayuda": "Corre el plano a lo largo de su normal."}),
]
plugin.comando(CortarUnir, _CAMPOS_CORTAR, icono=_icono("paso"), ayuda="Parte una pieza en dos y le pone conectores: sin soportes si imprimís con el corte arriba.",
    pestana="SÓLIDO", grupo="MODIFICAR", contexto=("cuerpo",), vista=vista)

# mismos campos de unión y colocación que «Cortar y unir», con las dos piezas en lugar de la pieza y el corte
_DE_CORTAR = {c[0]: c for c in _CAMPOS_CORTAR}
plugin.comando(UnirPiezas, [
    ("pieza_a", "Pieza A", "cuerpo", {"ayuda": "La primera pieza: lleva el saliente."}),
    ("pieza_b", "Pieza B", "cuerpo", {"ayuda": "La pieza que la toca en una cara plana: lleva el hueco."}),
    *(_DE_CORTAR[k] for k in ("tipo", "ancho", "profundidad", "holgura", "conector", "cantidad", "distancia", "puntos")),
    ("invertir", "Saliente en la pieza B", "casilla", _DE_CORTAR["invertir"][3]),
], icono=_icono("paso"), ayuda="Pone conectores entre dos piezas que se tocan en una cara plana.",
    pestana="SÓLIDO", grupo="MODIFICAR", contexto=("cuerpo",), vista=vista_unir)


# ------------------------------------------------------------------ MCP y CLI
def _holgura_de_la_persona(sesion):
    """La holgura calibrada de la impresora (Preferencias › Impresión); si no la cambió, la de fábrica del plugin."""
    try:
        dato = sdk.llamar(sesion, "get_print_clearance")       # B-2559: un plugin no puede leer las preferencias
        if dato["clearance_mm"] != dato["default_mm"]:
            return float(dato["clearance_mm"])
    except Exception:       # noqa: BLE001  (un OmniCAD sin esa herramienta: vale la de fábrica)
        pass
    return HOLGURA_FABRICA


_TIPO_REVISABLE = Literal["clavija_suelta", "clavija_integral", "iman", "cruz", "lengueta", "llave_suelta", "riel",
                          "bayoneta", "encastre"]
_TIPO = Literal["clavija_suelta", "clavija_integral", "iman", "cruz", "lengueta", "llave_suelta", "riel", "bayoneta",
                "encastre", "propio"]
_NOMBRES = ("clavija_suelta = tarugo suelto, clavija_integral = perno fijo, iman = bolsillos para imanes, cruz = llave en "
            "cruz suelta, lengueta = lengüeta y ranura, llave_suelta = mariposa suelta, riel = riel de cola de milano, "
            "bayoneta, encastre = encastre con dedos, propio = un cuerpo tuyo como conector")


@plugin.herramienta("split_and_connect", "Parte una pieza con un plano o una línea de boceto y le pone conectores que "
                    f"se imprimen sin soportes con el corte hacia arriba ({_NOMBRES}). Es un solo paso del timeline.", modifica=True)
def split_and_connect(sesion, cut: dict | str, piece: str = "", joint_type: _TIPO = "clavija_suelta",
                      width: Expr = "8 mm", depth: Expr = "8 mm", clearance: Expr | None = None,
                      position: Expr = "0 mm", count: int = 2, points: list | None = None, connector: str = "",
                      swap: bool = False, spacing: Expr = "0 mm"):
    """
    cut: el corte: un plano ("XY", un plano de construcción) o una línea recta de boceto ({"sketch": "Boceto1", "curve": 3}, donde curve es el id de la línea dentro del boceto).
    piece: id o nombre de la pieza; vacío = el único sólido del documento.
    joint_type: el tipo de unión (clavija_suelta, clavija_integral, iman, cruz, lengueta, llave_suelta, riel, bayoneta, encastre o propio).
    width: diámetro del tarugo, el perno o el imán; ancho de la cola de milano o largo de la cruz, en mm.
    depth: cuánto entra el conector en cada parte (del imán, su espesor), en mm.
    clearance: holgura por lado en mm; vacío = la calibrada en Preferencias, o 0,10 mm si no la calibraste.
    position: cuánto se corre el plano a lo largo de su normal, en mm (con una línea de boceto, corre también el plano de esa línea).
    count: cuántos conectores se ponen en la sección, de 1 a 12 (no vale para riel ni mariposa).
    spacing: distancia entre centros en mm; 0 = se reparten solos; con un valor quedan en fila a esa distancia.
    points: puntos elegidos (vértices o puntos de boceto) donde va cada conector; vacío = se reparten solos.
    connector: con joint_type propio, id o nombre del cuerpo que se usa de conector.
    swap: pone el saliente en la otra parte.
    """
    pieza = sesion.cuerpo(piece).id if piece else ""
    holgura = clearance if clearance not in (None, "") else _holgura_de_la_persona(sesion)
    params = {"corte": cut, "tipo": joint_type, "ancho": width, "profundidad": depth, "holgura": holgura,
              "pieza": pieza, "posicion": position, "cantidad": count, "puntos": points or [],
              "conector": sesion.cuerpo(connector).id if connector else "", "invertir": swap, "distancia": spacing}
    return sdk.llamar(sesion, "run_operation", {"type": CortarUnir.TIPO, "params": params})


@plugin.herramienta("connect_bodies", "Pone conectores que se imprimen sin soportes (con la unión hacia arriba) entre dos cuerpos que se tocan en "
                    f"una cara plana ({_NOMBRES}). Es un solo paso del timeline.", modifica=True)
def connect_bodies(sesion, piece_a: str, piece_b: str, joint_type: _TIPO = "clavija_suelta", width: Expr = "8 mm",
                   depth: Expr = "8 mm", clearance: Expr | None = None, count: int = 2, points: list | None = None,
                   connector: str = "", swap: bool = False, spacing: Expr = "0 mm"):
    """
    piece_a: id o nombre del cuerpo que lleva el saliente.
    piece_b: id o nombre del cuerpo que lo toca y lleva el hueco.
    joint_type: el tipo de unión (clavija_suelta, clavija_integral, iman, cruz, lengueta, llave_suelta, riel, bayoneta, encastre o propio).
    width: diámetro del tarugo, el perno o el imán; ancho de la cola de milano o largo de la cruz, en mm.
    depth: cuánto entra el conector en cada parte (del imán, su espesor), en mm.
    clearance: holgura por lado en mm; vacío = la calibrada en Preferencias, o 0,10 mm si no la calibraste.
    count: cuántos conectores se ponen, de 1 a 12 (no vale para riel ni mariposa).
    spacing: distancia entre centros en mm; 0 = se reparten solos; con un valor quedan en fila a esa distancia.
    points: puntos elegidos (vértices o puntos de boceto) donde va cada conector; vacío = se reparten solos.
    connector: con joint_type propio, id o nombre del cuerpo que se usa de conector.
    swap: pone el saliente en la pieza B.
    """
    holgura = clearance if clearance not in (None, "") else _holgura_de_la_persona(sesion)
    params = {"pieza_a": sesion.cuerpo(piece_a).id, "pieza_b": sesion.cuerpo(piece_b).id, "tipo": joint_type,
              "ancho": width, "profundidad": depth, "holgura": holgura, "cantidad": count, "puntos": points or [],
              "conector": sesion.cuerpo(connector).id if connector else "", "invertir": swap, "distancia": spacing}
    return sdk.llamar(sesion, "run_operation", {"type": UnirPiezas.TIPO, "params": params})


@plugin.herramienta("check_joint_printability", "Dice si un conector se imprime sin soportes: el ángulo de cada cara "
                    "contra la vertical con la cara de corte hacia arriba, y el tope de 45°.")
def check_joint_printability(sesion, joint_type: _TIPO_REVISABLE, width: float = 8.0, depth: float = 8.0,
                             clearance: float = HOLGURA_FABRICA):
    """
    joint_type: el tipo de unión (clavija_suelta, clavija_integral, iman, cruz, lengueta, llave_suelta, riel, bayoneta o encastre).
    width: diámetro del tarugo, el perno o el imán; ancho de la cola de milano o largo de la cruz, en mm.
    depth: cuánto entra el conector en cada parte, en mm.
    clearance: holgura por lado en mm.
    """
    try:
        width, depth, clearance, _n, _d = motor._numeros(joint_type, width, depth, clearance, 1, 0)       # mismos topes que al cortar
        ok, peor, detalle = motor.sin_soportes(joint_type, width, depth, clearance)
    except motor.ErrorMotor as exc:
        raise sdk.error("INVALID_ARGUMENTS", str(exc)) from exc
    return {"prints_without_supports": ok, "worst_angle_deg": round(peor, 1), "limit_deg": motor.TOPE_VOLADIZO,
            "angles_deg": {k: round(v, 1) for k, v in detalle.items()}}
