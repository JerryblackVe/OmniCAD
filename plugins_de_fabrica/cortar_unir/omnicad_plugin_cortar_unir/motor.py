"""Motor de «Cortar y unir»: corta una pieza con un plano cualquiera y le arma conectores que se imprimen sin soportes.

Solo OCP y numpy (sin omnicad): se prueba aparte del plugin. Convención: marco local (u, v, n) con n = normal del corte;
la parte A queda del lado -n y la B del lado +n. Para imprimir, cada parte se apoya con su cara de corte hacia ARRIBA
(A como está; B girada 180°), así los conectores solo tienen voladizos de FLANCO grados desde la vertical.
Origen de los números: docs/plan_plugin_uniones.md (Fase 0, evidencias/cortar_unir_fase0)."""
import math
from dataclasses import dataclass, field

import numpy as np
from OCP.Bnd import Bnd_Box
from OCP.BRep import BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Surface
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common, BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon, BRepBuilderAPI_Transform
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.BRepGProp import BRepGProp, BRepGProp_Face
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder, BRepPrimAPI_MakePrism
from OCP.GCPnts import GCPnts_QuasiUniformDeflection
from OCP.GeomAbs import GeomAbs_Plane
from OCP.GProp import GProp_GProps
from OCP.gp import gp_Ax1, gp_Ax2, gp_Dir, gp_Pnt, gp_Trsf, gp_Vec
from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_SOLID
from OCP.TopExp import TopExp_Explorer
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS

FLANCO = 30.0           # grados desde la vertical de los flancos de cola de milano (fijo: es lo que evita los soportes)
TOPE_VOLADIZO = 45.0    # grados desde la vertical; más pide soporte (Prusa y Fab Lab Melbourne, plan §3)
TOPE_PROFUNDIDAD = 0.6  # la profundidad no pasa del 60 % del espesor detrás de la cara (plan §8)
MAX_CONECTORES = 12
VERSION_CALCULO = 2     # un paso guardado con la 1 se calcula como antes (`PARAMS_AL_ABRIR` en `__init__`)
MAX_MEDIDA = 500.0           # mm: un ancho o una profundidad mayor no es un conector y tumba el cálculo
ANCHO_MIN = 1.0         # mm: más fino no se imprime ni se coloca
PARED_MIN = 1.2         # mm de material que queda entre un conector y el borde de la sección (nunca se perfora la cáscara)
TIPOS = {
    "clavija_suelta": "Tarugo suelto",
    "clavija_integral": "Perno fijo",
    "iman": "Imán con bolsillo",
    "cruz": "Llave en cruz",
    "lengueta": "Lengüeta y ranura",
    "llave_suelta": "Mariposa suelta",
    "riel": "Riel de milano",
    "bayoneta": "Bayoneta",
    "encastre": "Encastre con dedos",
    "propio": "Conector propio",
}
QUE_ES = {
    "clavija_suelta": "Se imprime aparte",
    "clavija_integral": "Sale de la pieza",
    "iman": "Bolsillos para imanes",
    "cruz": "Aparte; no deja girar",
    "lengueta": "Sale de la pieza; alinea",
    "llave_suelta": "Aparte; traba sola",
    "riel": "Sale de la pieza; desliza",
    "bayoneta": "Sale de la pieza; gira y traba",
    "encastre": "Sale de la pieza; hace clic",
    "propio": "Tu propio cuerpo, aparte",
}
_MARGEN_RIEL = 2.0      # mm libres a cada lado del riel dentro de la sección


class ErrorMotor(ValueError):
    """Algo que la persona puede corregir (medida que no entra, sección muy chica…): el mensaje va tal cual a la tarjeta."""


@dataclass
class Resultado:
    """Qué hay que hacerle a la pieza: `semi` se corta de la original (queda A), `unir_A` se le suma, `cortar_A` se le
    resta; `B` es la otra mitad ya con sus huecos; `sueltas` son piezas aparte. `A` y `B` son las formas finales."""
    semi: object
    B: object
    A: object
    unir_A: object = None
    cortar_A: object = None
    sueltas: list = field(default_factory=list)       # [(nombre, forma)]
    avisos: list = field(default_factory=list)
    centros: list = field(default_factory=list)       # puntos globales de cada conector (para dibujarlos)
    cortar_B: object = None                           # los huecos de B (al unir dos piezas se cortan sobre su cuerpo)


# ------------------------------------------------------------------ utilidades de OCP
def volumen(s):
    p = GProp_GProps()
    BRepGProp.VolumeProperties_s(s, p)
    return p.Mass()


def es_valida(s):
    return BRepCheck_Analyzer(s).IsValid()


def n_solidos(s):
    e, n = TopExp_Explorer(s, TopAbs_SOLID), 0
    while e.More():
        n, _ = n + 1, e.Next()
    return n


def coma(x, decimales=1):
    """Número para un mensaje, con coma decimal."""
    return f"{x:.{decimales}f}".replace(".", ",")


def caja(forma):
    """((x0, y0, z0), (x1, y1, z1)) de una forma (`Bnd_Box.Get` falla en OCP 8.0.1.1: se leen las esquinas)."""
    b = Bnd_Box()
    BRepBndLib.AddOptimal_s(forma, b, False, False)
    return np.array(b.CornerMin().Coord()), np.array(b.CornerMax().Coord())


def _unit(v):
    v = np.asarray(v, float)
    n = np.linalg.norm(v)
    if n < 1e-12:
        raise ErrorMotor("La dirección del corte es nula.")
    return v / n


def marco(p, n, ref=(1.0, 0.0, 0.0)):
    """(p, u, v, n): base derecha con n como eje y u lo más cerca posible de `ref`."""
    n = _unit(n)
    u = np.asarray(ref, float) - float(np.dot(ref, n)) * n
    if np.linalg.norm(u) < 1e-6:
        u = np.array([0.0, 1.0, 0.0]) - n[1] * n
    u = _unit(u)
    return np.asarray(p, float), u, np.cross(n, u), n


def _girado(fr):
    """El mismo marco con u y v cambiados (u' = v, v' = -u): el riel corre a lo largo del otro lado."""
    p, u, v, n = fr
    return p, v, -u, n


def a_global(fr):
    p, u, v, n = fr
    t = gp_Trsf()
    t.SetValues(u[0], v[0], n[0], p[0], u[1], v[1], n[1], p[1], u[2], v[2], n[2], p[2])
    return t


def mover(forma, t):
    return BRepBuilderAPI_Transform(forma, t, True).Shape()


def _girar_180_x():
    t = gp_Trsf()
    t.SetRotation(gp_Ax1(gp_Pnt(0, 0, 0), gp_Dir(1, 0, 0)), math.pi)
    return t


def _girar_y_90():
    t = gp_Trsf()
    t.SetRotation(gp_Ax1(gp_Pnt(0, 0, 0), gp_Dir(0, 1, 0)), math.pi / 2)
    return t


def _unir(a, b):
    return BRepAlgoAPI_Fuse(a, b).Shape()


def _cortar(a, b):
    return BRepAlgoAPI_Cut(a, b).Shape()


def _comun(a, b):
    return BRepAlgoAPI_Common(a, b).Shape()


def _compuesto(formas):
    """Une una lista de formas disjuntas (o superpuestas) en una sola; None si no hay."""
    formas = [f for f in formas if f is not None]
    if not formas:
        return None
    total = formas[0]
    for f in formas[1:]:
        total = _unir(total, f)
    return total


def lo_que_toca(herramienta, pieza):
    """Los sólidos de `herramienta` (un conector cada uno) que tocan `pieza`, en una sola forma; None si ninguno."""
    suyos, e = [], TopExp_Explorer(herramienta, TopAbs_SOLID)
    while e.More():
        d = BRepExtrema_DistShapeShape(e.Current(), pieza)
        if d.IsDone() and d.Value() < 1e-6:
            suyos.append(e.Current())
        e.Next()
    return _compuesto(suyos)


# ------------------------------------------------------------------ el corte
def semiespacio(fr, lado):
    """Caja enorme del lado +n del plano (en el marco local: z >= 0)."""
    caja_ = BRepPrimAPI_MakeBox(gp_Pnt(-lado, -lado, 0), gp_Pnt(lado, lado, lado)).Shape()
    return mover(caja_, a_global(fr))


def cortar_con_plano(forma, fr):
    """(A, B, semi): A = lado -n, B = lado +n. Equivale a Dividir cuerpo con un plano, con OCP (R1 de la Fase 0)."""
    lo, hi = caja(forma)
    lado = 4.0 * float(np.linalg.norm(hi - lo)) + 10.0 + float(np.linalg.norm(np.asarray(fr[0]) - (lo + hi) / 2))
    semi = semiespacio(fr, lado)
    return _cortar(forma, semi), _comun(forma, semi), semi


def caras_de_corte(forma, fr, tol=1e-4):
    """Las caras planas de `forma` que están sobre el plano del corte (la sección que dejó el corte)."""
    p, _u, _v, n = fr
    salida, e = [], TopExp_Explorer(forma, TopAbs_FACE)
    while e.More():
        cara = TopoDS.Face(e.Current())
        sup = BRepAdaptor_Surface(cara)
        if sup.GetType() == GeomAbs_Plane:
            pl = sup.Plane()
            d, loc = pl.Axis().Direction(), pl.Location()
            normal = np.array([d.X(), d.Y(), d.Z()])
            if abs(abs(float(normal @ n)) - 1.0) < 1e-6 and abs(float((np.array(loc.Coord()) - p) @ n)) < tol:
                salida.append(cara)
        e.Next()
    return salida


def _seccion(A0, B0, fr):
    """Las caras del corte que las dos partes tienen en común: un conector solo se apoya donde hay material de A y de B."""
    salida = []
    for ca in caras_de_corte(A0, fr):
        for cb in caras_de_corte(B0, fr):
            e = TopExp_Explorer(BRepAlgoAPI_Common(ca, cb).Shape(), TopAbs_FACE)
            while e.More():
                salida.append(TopoDS.Face(e.Current()))
                e.Next()
    return salida


def _segmentos(cara, fr):
    """Segmentos (N, 4) = (u1, v1, u2, v2) de todos los bordes de la cara, en el marco local."""
    p, u, v, _n = fr
    segs, e = [], TopExp_Explorer(cara, TopAbs_EDGE)
    while e.More():
        curva = BRepAdaptor_Curve(TopoDS.Edge(e.Current()))
        muestreo = GCPnts_QuasiUniformDeflection(curva, 0.2)
        if muestreo.IsDone() and muestreo.NbPoints() >= 2:
            pts = [muestreo.Value(i) for i in range(1, muestreo.NbPoints() + 1)]
        else:
            pts = [curva.Value(curva.FirstParameter()), curva.Value(curva.LastParameter())]
        q = np.array([[pt.X(), pt.Y(), pt.Z()] for pt in pts]) - p
        uv = np.stack([q @ u, q @ v], axis=1)
        segs.extend(np.hstack([uv[:-1], uv[1:]]))
        e.Next()
    return np.array(segs)


def _dentro_y_distancia(segs, pu, pv):
    """Para cada punto (pu, pv): si está dentro de la sección (par-impar) y su distancia al borde."""
    dentro = np.zeros(pu.shape, bool)
    dist = np.full(pu.shape, np.inf)
    for x1, y1, x2, y2 in segs:
        # B-2557: donde cierra un círculo los extremos difieren en 1e-14 y un punto a esa altura contaba dos cruces
        cruza = (round(y1, 7) > pv) != (round(y2, 7) > pv)
        if abs(y2 - y1) > 1e-12:
            dentro ^= cruza & (pu < x1 + (pv - y1) * (x2 - x1) / (y2 - y1))
        dx, dy = x2 - x1, y2 - y1
        t = np.clip(((pu - x1) * dx + (pv - y1) * dy) / (dx * dx + dy * dy + 1e-18), 0.0, 1.0)
        dist = np.minimum(dist, np.hypot(pu - (x1 + t * dx), pv - (y1 + t * dy)))
    return dentro, dist


def _cuadricula(segs, celdas=90):
    """Puntos de una rejilla sobre la sección, si están dentro (par-impar) y su distancia al borde."""
    u0, v0 = segs[:, [0, 2]].min(), segs[:, [1, 3]].min()
    u1, v1 = segs[:, [0, 2]].max(), segs[:, [1, 3]].max()
    h = max(u1 - u0, v1 - v0, 1e-6) / celdas
    gu = u0 + h * (np.arange(int((u1 - u0) / h) + 1) + 0.5)
    gv = v0 + h * (np.arange(int((v1 - v0) / h) + 1) + 0.5)
    pu, pv = (a.ravel() for a in np.meshgrid(gu, gv))
    dentro, dist = _dentro_y_distancia(segs, pu, pv)
    return pu, pv, dentro, dist, (u0, v0, u1, v1)


def _dos_puntos(pu, pv, dentro, dist, minimo, separacion, centro):
    """Los dos puntos de la sección que maximizan min(distancia al borde, separación / 2); None si no entran. La
    distancia al borde se topa en `tope` (más lejos del borde no mejora nada) y, a igualdad, gana el par más centrado
    en `centro`: así sale simétrico y no el primero que encontró la búsqueda."""
    idx = np.flatnonzero(dentro & (dist >= minimo))
    if len(idx) < 2:
        return None
    if len(idx) > 450:
        idx = idx[:: math.ceil(len(idx) / 450)]
    x, y, d = pu[idx], pv[idx], dist[idx]
    sep = np.hypot(x[:, None] - x[None, :], y[:, None] - y[None, :])
    tope = 2.0 * minimo
    puntaje = np.minimum(np.minimum(np.minimum(d[:, None], d[None, :]), tope), sep / 2.0)
    medio = np.hypot((x[:, None] + x[None, :]) / 2 - centro[0], (y[:, None] + y[None, :]) / 2 - centro[1])
    puntaje = puntaje - 1e-3 * medio
    puntaje[sep < separacion] = -1e9
    i, j = np.unravel_index(int(np.argmax(puntaje)), puntaje.shape)
    if puntaje[i, j] < -1e8:
        return None
    return [(float(x[i]), float(y[i])), (float(x[j]), float(y[j]))]


# ------------------------------------------------------------------ los conectores (en el marco local, z = n)
def _prisma(pts_vz, largo):
    """Perfil (v, z) extruido a lo largo de x, centrado en x = 0."""
    pol = BRepBuilderAPI_MakePolygon()
    for v, z in pts_vz:
        pol.Add(gp_Pnt(-largo / 2.0, float(v), float(z)))
    pol.Close()
    return BRepPrimAPI_MakePrism(BRepBuilderAPI_MakeFace(pol.Wire()).Face(), gp_Vec(largo, 0, 0)).Shape()


def _medidas_milano(w, d, g, flanco=FLANCO):
    """(k, tw, gh, tope): k = tan(flanco); tw = ancho de la punta del riel; gh = corrimiento horizontal que da g medido
    perpendicular al flanco; tope = media-anchura de la ranura en su fondo (z = d + g)."""
    k = math.tan(math.radians(flanco))
    tw = w + 2 * d * k
    gh = g / math.cos(math.radians(flanco))
    return k, tw, gh, w / 2 + gh + (d + g) * k


def riel(w, d, largo, flanco=FLANCO):
    """Riel de cola de milano: ancho w pegado a la cara de corte (z = 0), más ancho en la punta (z = d)."""
    _k, tw, _gh, _tope = _medidas_milano(w, d, 0.0, flanco)
    return _prisma([(-w / 2, 0), (w / 2, 0), (tw / 2, d), (-tw / 2, d)], largo)


def ranura(w, d, g, largo, flanco=FLANCO, espejo=False):
    """Hueco del riel con holgura g por lado (medida perpendicular al flanco) y g en el fondo. `espejo`: hacia -z."""
    _k, _tw, gh, tope = _medidas_milano(w, d, g, flanco)
    s = -1.0 if espejo else 1.0
    return _prisma([(-(w / 2 + gh), 0), (w / 2 + gh, 0), (tope, s * (d + g)), (-tope, s * (d + g))], largo + 2 * g)


def llave(w, d, largo, flanco=FLANCO):
    """Llave «mariposa»: dos colas de milano unidas por el cuello (z = 0)."""
    _k, tw, _gh, _tope = _medidas_milano(w, d, 0.0, flanco)
    return _prisma([(-tw / 2, -d), (tw / 2, -d), (w / 2, 0), (tw / 2, d), (-tw / 2, d), (-w / 2, 0)], largo)


def _cilindro(r, z0, z1):
    """Cilindro de radio r sobre el eje z, de z0 a z1."""
    return BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(0, 0, float(z0)), gp_Dir(0, 0, 1)), float(r), float(z1 - z0)).Shape()


# ------------------------------------------------------------------ voladizo (ángulo desde la vertical)
def _triangulos(forma, deflexion=0.05):
    """(T (N, 3, 3), normales (N, 3)) de la malla de la forma, con la orientación de cada cara."""
    BRepMesh_IncrementalMesh(forma, deflexion, False, 0.2, True)
    tris, e = [], TopExp_Explorer(forma, TopAbs_FACE)
    while e.More():
        cara = TopoDS.Face(e.Current())
        loc = TopLoc_Location()
        tri = BRep_Tool.Triangulation_s(cara, loc)
        if tri is not None:
            t = loc.Transformation()
            inv = cara.Orientation().name == "TopAbs_REVERSED"
            for i in range(1, tri.NbTriangles() + 1):
                a, b, c = tri.Triangle(i).Get()
                pts = [tri.Node(k).Transformed(t) for k in (a, b, c)]
                if inv:
                    pts[1], pts[2] = pts[2], pts[1]
                tris.append([[q.X(), q.Y(), q.Z()] for q in pts])
        e.Next()
    T = np.array(tris)
    nrm = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0])
    ln = np.linalg.norm(nrm, axis=1)
    ok = ln > 1e-12
    return T[ok], nrm[ok] / ln[ok, None]


def voladizo_herramienta(forma, hueco, z_excluido):
    """Peor ángulo desde la vertical que ese conector le deja a la pieza que lo lleva, ya en posición de impresión (+z
    arriba). Saliente (riel, espiga, clavija): caras que miran hacia abajo. Hueco (ranura, agujero): caras de la
    herramienta que miran hacia arriba son techos de la pieza. `z_excluido`: plano de apoyo o de apertura, no cuenta."""
    T, nrm = _triangulos(forma)
    nz = nrm[:, 2] if hueco else -nrm[:, 2]
    en_plano = np.all(np.abs(T[:, :, 2] - z_excluido) < 1e-6, axis=1)
    mask = (nz > 1e-9) & ~en_plano
    if not mask.any():
        return 0.0
    return float(np.degrees(np.arcsin(np.clip(nz[mask], -1, 1))).max())


def voladizos_de(pz):
    """{nombre: ángulo máximo desde la vertical} de las herramientas de unas `conectores.Piezas`: el saliente de A, los
    bolsillos de A y de B (B girada 180°) y la pieza suelta parada sobre su base."""
    giro, salida = _girar_180_x(), {}
    if pz.unir_A is not None:
        salida["conector en A"] = voladizo_herramienta(pz.unir_A, False, 0.0)
    if pz.cortar_A is not None:
        salida["hueco en A"] = voladizo_herramienta(pz.cortar_A, True, 0.0)
    if pz.cortar_B is not None:
        salida["hueco en B"] = voladizo_herramienta(mover(pz.cortar_B, giro), True, 0.0)
    if pz.suelta is not None:
        salida["pieza suelta (parada)"] = voladizo_herramienta(pz.suelta, False, float(caja(pz.suelta)[0][2]))
    return salida


def voladizos_conectores(tipo, ancho, prof, holgura, flanco=FLANCO):
    """{nombre: ángulo máximo desde la vertical} de cada cara de cada conector de `tipo`, con la pieza apoyada con la cara
    de corte arriba. Es la verificación «sin soportes» (el plan §5, punto 7): se calcula sobre el conector, no se supone."""
    w, d, g = float(ancho), float(prof), float(holgura)
    giro, parado = _girar_180_x(), _girar_y_90()
    largo = max(40.0, 4 * w)
    if tipo == "propio":
        raise ErrorMotor("El conector propio se revisa al cortar, con su cuerpo.")
    if tipo in conectores.PUNTUALES:
        return voladizos_de(conectores.construir(tipo, w, d, g))
    if tipo == "riel":
        return {"riel en A": voladizo_herramienta(riel(w, d, largo, flanco), False, 0.0),
                "ranura en B": voladizo_herramienta(mover(ranura(w, d, g, largo, flanco), giro), True, 0.0)}
    if tipo == "llave_suelta":
        k = llave(w, d, largo, flanco)
        zmin = caja(mover(k, parado))[0][2]
        return {"ranura en A": voladizo_herramienta(ranura(w, d, g, largo, flanco, espejo=True), True, 0.0),
                "ranura en B": voladizo_herramienta(mover(ranura(w, d, g, largo, flanco), giro), True, 0.0),
                "llave (parada)": voladizo_herramienta(mover(k, parado), False, zmin)}
    raise ErrorMotor(f"Tipo de unión desconocido: {tipo}")


def sin_soportes(tipo, ancho, prof, holgura, flanco=FLANCO):
    """(True si ningún conector pasa de 45°, el peor ángulo, detalle por conector)."""
    detalle = voladizos_conectores(tipo, ancho, prof, holgura, flanco)
    peor = max(detalle.values())
    return peor <= TOPE_VOLADIZO + 1e-6, peor, detalle


# ------------------------------------------------------------------ dividir y unir
def _espesor(parte, fr):
    """Cuánto mide la parte a lo largo de la normal del corte."""
    lo, hi = caja(mover(parte, a_global(fr).Inverted()))
    return float(hi[2] - lo[2])


def _validar(tipo, ancho, prof, holgura, cantidad, distancia=0.0):
    if tipo not in TIPOS:
        raise ErrorMotor(f"Tipo de unión desconocido: {tipo}")
    if not ancho >= ANCHO_MIN:
        raise ErrorMotor(f"El ancho mínimo es {ANCHO_MIN:g} mm.")
    if not distancia >= 0:
        raise ErrorMotor("La separación no puede ser negativa.")
    if not prof > 0:
        raise ErrorMotor("La profundidad tiene que ser mayor que 0.")
    if ancho > MAX_MEDIDA or prof > MAX_MEDIDA:
        raise ErrorMotor(f"El ancho y la profundidad llegan a {MAX_MEDIDA:g} mm.")
    if not holgura >= 0:
        raise ErrorMotor("La holgura no puede ser negativa.")
    if holgura > ancho / 2:
        raise ErrorMotor(f"Holgura muy grande: máximo {coma(ancho / 2, 2)} mm.")
    if not 1 <= cantidad <= MAX_CONECTORES:
        raise ErrorMotor(f"La cantidad de conectores va de 1 a {MAX_CONECTORES}.")


def _distancia_a_pared(segs, x, y):
    """(distancia al borde de la sección, ángulo en grados del lado más cercano) de un punto del marco local."""
    x1, y1, x2, y2 = segs.T
    dx, dy = x2 - x1, y2 - y1
    t = np.clip(((x - x1) * dx + (y - y1) * dy) / (dx * dx + dy * dy + 1e-18), 0.0, 1.0)
    d = np.hypot(x - (x1 + t * dx), y - (y1 + t * dy))
    i = int(np.argmin(d))
    return float(d[i]), math.degrees(math.atan2(dy[i], dx[i]))


def _repartir(pu, pv, dentro, dist, minimo, separacion, centro, cantidad):
    """Hasta `cantidad` puntos de la sección lejos del borde y entre sí. Con 2 son los de `_dos_puntos`; con 1, el más
    centrado y lejos del borde; con más, los dos de siempre y después cada vez el más lejos de los ya elegidos."""
    if cantidad == 2:
        return _dos_puntos(pu, pv, dentro, dist, minimo, separacion, centro)
    idx = np.flatnonzero(dentro & (dist >= minimo))
    if len(idx) == 0:
        return None
    if len(idx) > 450:
        idx = idx[:: math.ceil(len(idx) / 450)]
    x, y, d = pu[idx], pv[idx], np.minimum(dist[idx], 2.0 * minimo)
    mejor = int(np.argmax(d - 1e-3 * np.hypot(x - centro[0], y - centro[1])))
    elegidos = (_dos_puntos(pu, pv, dentro, dist, minimo, separacion, centro) if cantidad > 2 else None) or \
        [(float(x[mejor]), float(y[mejor]))]
    while len(elegidos) < cantidad:
        lejos = np.min([np.hypot(x - ex, y - ey) for ex, ey in elegidos], axis=0)
        if not (lejos >= separacion).any():
            break
        i = int(np.argmax(np.where(lejos >= separacion, lejos + 0.01 * d, -1.0)))
        elegidos.append((float(x[i]), float(y[i])))
    return elegidos


def _fila(segs, centro, eje, cantidad, distancia, minimo):
    """`cantidad` puntos en fila a `distancia` entre centros, centrada en `centro` y a lo largo del eje 0 (u) o 1 (v); se
    descartan los que quedan fuera de la sección o a menos de `minimo` del borde."""
    paso = (np.arange(cantidad) - (cantidad - 1) / 2) * distancia
    pu = centro[0] + (paso if eje == 0 else 0 * paso)
    pv = centro[1] + (paso if eje == 1 else 0 * paso)
    dentro, dist = _dentro_y_distancia(segs, pu, pv)
    return [(float(x), float(y)) for x, y, d, l in zip(pu, pv, dentro, dist, strict=True) if d and l >= minimo - 1e-6]


def _cabe(herramienta, parte):
    """True si el hueco cabe entero en el material de `parte` (no sale por una pared ni cae en un hueco de la pieza)."""
    if herramienta is None:
        return True
    return volumen(_comun(herramienta, parte)) >= volumen(herramienta) * (1 - 1e-3)


def _cabe_con_fondo(herramienta, parte, hondo):
    """Como `_cabe`, pero además deja PARED_MIN de material bajo el fondo del hueco (`hondo` = ese corrimiento, hacia adentro)."""
    if herramienta is None:
        return True
    return _cabe(herramienta, parte) and _cabe(mover(herramienta, _traslacion(hondo)), parte)   # sin unirlas: más rápido


def _afuera(parte, fr):
    """[(cara, caja)] de las caras de `parte` que no son la del corte: contra ellas se mide la pared."""
    corte = caras_de_corte(parte, fr)
    salida, e = [], TopExp_Explorer(parte, TopAbs_FACE)
    while e.More():
        cara = e.Current()
        e.Next()
        if not any(cara.IsSame(c) for c in corte):
            b = Bnd_Box()
            BRepBndLib.Add_s(cara, b)
            salida.append((cara, b))
    return salida


def _pared(hueco, afuera):
    """Distancia real del hueco a la cara de afuera más cercana (infinito si ninguna está a menos de PARED_MIN)."""
    if hueco is None:
        return math.inf
    zona = Bnd_Box()
    BRepBndLib.Add_s(hueco, zona)
    zona.Enlarge(PARED_MIN)
    minima = math.inf
    for cara, b in afuera:
        if not zona.IsOut(b):               # solo las caras cercanas: la distancia exacta es lo caro
            d = BRepExtrema_DistShapeShape(hueco, cara)
            if d.IsDone():
                minima = min(minima, d.Value())
    return minima


def dividir(forma, punto, normal, tipo, ancho, prof, holgura, cantidad=2, puntos=(), conector=None, invertir=False,
             distancia=0.0, version=VERSION_CALCULO):
    """Parte `forma` por el plano (punto, normal) y le pone conectores `tipo`. Devuelve un `Resultado`; si algo no entra
    lanza `ErrorMotor` con el motivo y la medida máxima. Equivale en Fusion a Dividir cuerpo más las uniones a mano.
    `cantidad` y `puntos` (lugares 3D elegidos; con ellos manda la persona) valen para los conectores puntuales;
    `conector` es la forma del cuerpo propio; `invertir` pone el saliente en la otra parte; `distancia` (mm entre
    centros, 0 = automática) pone los `cantidad` conectores en una fila a lo largo del lado más largo de la sección."""
    ancho, prof, holgura, cantidad, distancia = _numeros(tipo, ancho, prof, holgura, cantidad, distancia)
    lo, hi = caja(forma)
    if ancho > float(np.max(hi - lo)):                  # antes de armar nada: un ancho así no entra en ninguna sección
        raise ErrorMotor(f"No entra: el ancho máximo es {float(np.max(hi - lo)):.0f} mm.")
    fr = marco(punto, -_unit(normal) if invertir else normal)
    A0, B0, semi = cortar_con_plano(forma, fr)
    if n_solidos(A0) == 0 or n_solidos(B0) == 0:
        if caras_de_corte(forma, fr):      # P-697: recién elegida, una cara de la pieza no corta nada
            raise ErrorMotor("Es una cara de la pieza: mové la flecha adentro.")
        raise ErrorMotor("El plano no corta la pieza: movelo adentro.")
    caras = _seccion(A0, B0, fr)
    if not caras:
        raise ErrorMotor("No hallo la sección: probá otra posición.")
    return _conectar(A0, B0, semi, fr, caras, tipo, ancho, prof, holgura, cantidad, puntos, conector, distancia, version)


def _numeros(tipo, ancho, prof, holgura, cantidad, distancia):
    """Los cinco valores ya como números y validados."""
    try:
        ancho, prof, holgura, cantidad, distancia = (float(v) for v in (ancho, prof, holgura, cantidad, distancia))
    except (TypeError, ValueError):
        raise ErrorMotor("Los valores tienen que ser números.") from None
    if not all(math.isfinite(v) for v in (ancho, prof, holgura, cantidad, distancia)):
        raise ErrorMotor("Los valores tienen que ser números finitos.")
    cantidad = int(cantidad)
    _validar(tipo, ancho, prof, holgura, cantidad, distancia)
    return ancho, prof, holgura, cantidad, distancia


def _area(cara):
    p = GProp_GProps()
    BRepGProp.SurfaceProperties_s(cara, p)
    return p.Mass()


def _planos(forma):
    """{(normal hacia afuera, distancia al origen): punto} de las caras planas, sin repetir."""
    salida, e = {}, TopExp_Explorer(forma, TopAbs_FACE)
    while e.More():
        cara = TopoDS.Face(e.Current())
        e.Next()
        if BRepAdaptor_Surface(cara).GetType() != GeomAbs_Plane:
            continue
        punto, normal = gp_Pnt(), gp_Vec()
        gf = BRepGProp_Face(cara)
        u0, u1, v0, v1 = gf.Bounds()
        gf.Normal((u0 + u1) / 2, (v0 + v1) / 2, punto, normal)
        n = _unit(np.array([normal.X(), normal.Y(), normal.Z()]))
        o = np.array([punto.X(), punto.Y(), punto.Z()])
        salida.setdefault((*(np.round(n, 5) + 0.0), round(float(n @ o), 3) + 0.0), (o, n))
    return salida


def _cara_de_contacto(a, b):
    """(fr, caras) del plano donde las dos piezas se apoyan con más superficie; el eje n sale de `a` hacia `b`."""
    de_b = _planos(b)
    mejor, area_mejor = None, 0.0
    for clave, (o, n) in _planos(a).items():
        if tuple(-x + 0.0 for x in clave) not in de_b:      # solo donde `b` tiene una cara mirando en contra: no O(caras²)
            continue
        fr = marco(o, n)
        caras = _seccion(a, b, fr)
        area = sum(_area(c) for c in caras)
        if area > area_mejor + 1e-6:
            mejor, area_mejor = (fr, caras), area
    return mejor


def unir_piezas(forma_a, forma_b, tipo, ancho, prof, holgura, cantidad=2, puntos=(), conector=None, distancia=0.0,
                version=VERSION_CALCULO):
    """Le pone conectores `tipo` a dos piezas que ya se tocan en una cara plana (no corta nada). El saliente va en
    `forma_a` (`A` del `Resultado`) y el hueco en `forma_b`."""
    ancho, prof, holgura, cantidad, distancia = _numeros(tipo, ancho, prof, holgura, cantidad, distancia)
    if volumen(_comun(forma_a, forma_b)) > 1e-6:
        raise ErrorMotor("Las piezas se superponen: separalas.")
    contacto = _cara_de_contacto(forma_a, forma_b)
    if contacto is None:
        raise ErrorMotor("Las piezas no se tocan en una cara plana.")
    fr, caras = contacto
    return _conectar(forma_a, forma_b, None, fr, caras, tipo, ancho, prof, holgura, cantidad, puntos, conector, distancia,
                     version)


def _ancho_que_entra(caras, fr, pz, ancho):
    """P-688: el ancho (entero, mm) que deja la pared mínima en el punto más holgado de la sección; 0 si ninguno."""
    lugar = 0.0
    for cara in caras:
        segs = _segmentos(cara, fr)
        if len(segs):
            _pu, _pv, dentro, dist, _caja = _cuadricula(segs)
            lugar = max(lugar, float(dist[dentro].max(initial=0.0)))
    return max(int(ancho * (lugar - PARED_MIN) / pz.radio), 0)      # el radio crece en proporción al ancho


def _otro_lugar(caras, fr, pz, cantidad, probar, intentos=60):
    """Recorre la sección probando de a un conector, de lo más holgado y centrado a lo demás, hasta juntar `cantidad`.
    shortcut: `intentos` puntos por cara, separados entre sí; en una sección enorme puede quedar un rincón sin probar."""
    piso, hallados, salidos = pz.radio + PARED_MIN, [], 0
    for cara in caras:
        segs = _segmentos(cara, fr)
        if len(segs) == 0:
            continue
        pu, pv, dentro, dist, (u0, v0, u1, v1) = _cuadricula(segs)
        idx = np.flatnonzero(dentro & (dist >= piso))
        puntaje = np.minimum(dist[idx], 2.0 * piso) - 1e-3 * np.hypot(pu[idx] - (u0 + u1) / 2, pv[idx] - (v0 + v1) / 2)
        paso, probados, aqui = max(pz.radio, 0.1 * max(u1 - u0, v1 - v0)), [], []
        for i in idx[np.argsort(-puntaje, kind="stable")]:
            x, y = float(pu[i]), float(pv[i])
            if len(hallados) >= min(cantidad, MAX_CONECTORES) or len(probados) >= intentos:
                break
            if any(math.hypot(x - a, y - b) < paso for a, b in probados) \
                    or any(math.hypot(x - a, y - b) < 2 * piso for a, b in aqui):
                continue
            probados.append((x, y))
            puestos, salio, _finas = probar(segs, [(x, y)])
            salidos += salio
            if puestos:
                hallados += puestos
                aqui.append((x, y))
    return hallados, salidos


def _riel_en(cara, segs, fr, fr_c, tipo, ancho, prof, holgura, A0, B0):
    """El riel (o la mariposa) corriendo a lo largo del eje u de `fr_c` sobre `cara`: (centro, saliente, hueco en A,
    hueco en B, sueltas); None si la ranura se sale de la pieza y `ErrorMotor` si la sección es angosta."""
    _p, uu, vv, _n = fr_c
    todas = np.concatenate([segs[:, :2], segs[:, 2:]])
    xyz = fr[0] + todas[:, :1] * fr[1] + todas[:, 1:] * fr[2]
    along, perp = (xyz - fr[0]) @ uu, (xyz - fr[0]) @ vv
    largo, ancho_seccion = float(along.max() - along.min()), float(perp.max() - perp.min())
    hace_falta = 2 * _medidas_milano(ancho, prof, holgura)[3] + 2 * _MARGEN_RIEL
    if ancho_seccion < hace_falta:
        raise ErrorMotor(f"No entra: hay {ancho_seccion:.0f} mm y piden {hace_falta:.0f}.")
    centro = fr[0] + uu * float((along.max() + along.min()) / 2) + vv * float((perp.max() + perp.min()) / 2)
    t = a_global((centro, uu, vv, fr[3]))
    huella = mover(BRepPrimAPI_MakePrism(cara, gp_Vec(*(fr[3] * (2 * prof + 4.0)))).Shape(), _traslacion(-fr[3] * (prof + 2.0)))
    ranura_B = _comun(mover(ranura(ancho, prof, holgura, largo + 2.0), t), huella)      # solo dentro de la sección
    ranura_A = _comun(mover(ranura(ancho, prof, holgura, largo + 2.0, espejo=True), t), huella) if tipo != "riel" else None
    if not (_cabe(ranura_B, B0) and _cabe(ranura_A, A0)):
        return None
    if tipo == "riel":
        prisma_seccion = BRepPrimAPI_MakePrism(cara, gp_Vec(*(fr[3] * prof))).Shape()
        return centro, _comun(mover(riel(ancho, prof, largo + 2.0), t), prisma_seccion), None, ranura_B, []
    doble = mover(BRepPrimAPI_MakePrism(cara, gp_Vec(*(fr[3] * 2 * prof))).Shape(), _traslacion(-fr[3] * prof))
    return centro, None, ranura_A, ranura_B, [("Mariposa", _comun(mover(llave(ancho, prof, largo + 2.0), t), doble))]


def _conectar(A0, B0, semi, fr, caras, tipo, ancho, prof, holgura, cantidad, puntos, conector, distancia, version):
    """Arma los conectores sobre `caras` (el apoyo entre `A0`, lado -n, y `B0`, lado +n)."""
    espesor = min(_espesor(A0, fr), _espesor(B0, fr))
    maximo = min(TOPE_PROFUNDIDAD * espesor, espesor - PARED_MIN - conectores.FONDO_EXTRA)
    if maximo <= 0:
        raise ErrorMotor(f"Una parte mide solo {coma(espesor)} mm: corré el corte.")
    if prof > maximo + 1e-9:
        raise ErrorMotor(f"No entra: profundidad máxima {coma(maximo)} mm.")
    pz = conectores.construir(tipo, ancho, prof, holgura, conector, version) if tipo in conectores.PUNTUALES else None
    if tipo != "propio":
        peor = max((voladizos_de(pz) if pz else voladizos_conectores(tipo, ancho, prof, holgura)).values())
        if peor > TOPE_VOLADIZO + 1e-6:
            raise ErrorMotor(f"No disponible: pediría soporte ({peor:.0f}°).")

    if pz is not None and cantidad > 1 and distancia > 0 and distancia < 2 * pz.radio + PARED_MIN:
        raise ErrorMotor(f"Separación mínima: {coma(2 * pz.radio + PARED_MIN)} mm entre centros.")
    herramientas = {"unir_A": [], "cortar_A": [], "cortar_B": [], "sueltas": []}
    centros, avisos = [], []
    if tipo == "bayoneta" and (cantidad > 1 or len(puntos) > 1):    # para trabarla se gira la pieza sobre ella: solo una
        cantidad, puntos = 1, tuple(puntos)[:1]
        avisos.append("Se puso un solo conector.")
    segs_todas = [sg for sg in (_segmentos(c, fr) for c in caras) if len(sg)]
    if not segs_todas:
        raise ErrorMotor("No hallo la sección: probá otra posición.")
    todas_s = np.concatenate(segs_todas)
    fr_riel = fr if np.ptp(todas_s[:, [0, 2]]) <= np.ptp(todas_s[:, [1, 3]]) else _girado(fr)   # una sola dirección de riel
    sobre = set()           # los puntos elegidos que caen sobre alguna parte de la sección
    elegidos = [((np.asarray(q, float) - fr[0]) @ fr[1], (np.asarray(q, float) - fr[0]) @ fr[2]) for q in puntos]
    afuera_A, afuera_B = (_afuera(A0, fr), _afuera(B0, fr)) if pz is not None else (None, None)
    hubo_fina = hubo_salida = False

    def probar(segs, lugares):
        """(los que entran [(centro, herramientas)], cuántos se salen de la pieza, los de pared fina [(pared, x, y)])."""
        puestos, salidos, finas = [], 0, []
        for x, y in lugares:
            ang = math.radians(_distancia_a_pared(segs, x, y)[1]) if pz.orientado else 0.0
            u2 = fr[1] * math.cos(ang) + fr[2] * math.sin(ang)
            centro = fr[0] + fr[1] * x + fr[2] * y
            t = a_global((centro, u2, np.cross(fr[3], u2), fr[3]))
            fuera = {k: None if f is None else mover(f, t) for k, f in
                     (("unir_A", pz.unir_A), ("cortar_A", pz.cortar_A), ("cortar_B", pz.cortar_B), ("suelta", pz.suelta))}
            if not (_cabe_con_fondo(fuera["cortar_A"], A0, -fr[3] * PARED_MIN)
                    and _cabe_con_fondo(fuera["cortar_B"], B0, fr[3] * PARED_MIN)):
                salidos += 1
                continue
            # B-2558: en una pared inclinada el margen medido sobre la sección no alcanza: se mide en el sólido
            pared = min(_pared(fuera["cortar_A"], afuera_A), _pared(fuera["cortar_B"], afuera_B))
            if pared < PARED_MIN - 1e-3:
                finas.append((pared, x, y))
                continue
            puestos.append((centro, fuera))
        return puestos, salidos, finas

    def poner(puestos):
        libres = max(MAX_CONECTORES - len(centros), 0)
        if len(puestos) > libres:
            avisos.append(f"Se pusieron {MAX_CONECTORES} conectores: es el máximo en total.")
        for centro, fuera in puestos[:libres]:
            centros.append(centro)
            for clave in ("unir_A", "cortar_A", "cortar_B"):
                if fuera[clave] is not None:
                    herramientas[clave].append(fuera[clave])
            if fuera["suelta"] is not None:
                herramientas["sueltas"].append((pz.nombre, fuera["suelta"]))

    for cara in caras:
        segs = _segmentos(cara, fr)
        if len(segs) == 0:
            continue
        pu, pv, dentro, dist, (u0, v0, u1, v1) = _cuadricula(segs)
        if pz is not None:
            margen = max(ancho, pz.radio + PARED_MIN)               # del centro al borde: un diámetro, o la pared mínima
            separacion = max(2.5 * ancho, 2 * pz.radio + 2 * PARED_MIN) if cantidad <= 2 else 2 * pz.radio + 2 * PARED_MIN
            automatico = not elegidos and not (distancia > 0 and cantidad > 1)
            mejor, fina, m, piso = None, False, margen, pz.radio + PARED_MIN
            for _intento in range(8):
                if elegidos:
                    lugares = []
                    for k, (x, y) in enumerate(elegidos, 1):
                        adentro, lejos = (a[0] for a in _dentro_y_distancia(segs, np.array([x]), np.array([y])))
                        if not adentro:
                            continue
                        sobre.add(k)
                        if lejos < pz.radio + PARED_MIN - 1e-6:
                            avisos.append(f"Punto {k} muy cerca del borde: se omitió.")
                        elif any(math.hypot(x - a, y - b) < 2 * pz.radio + PARED_MIN for a, b in lugares):
                            avisos.append(f"El punto {k} toca a otro conector: se omitió.")
                        else:
                            lugares.append((x, y))
                else:
                    centro_s = ((u0 + u1) / 2, (v0 + v1) / 2)
                    eje = 0 if (u1 - u0) >= (v1 - v0) else 1
                    if distancia > 0 and cantidad > 1:
                        lugares = _fila(segs, centro_s, eje, cantidad, distancia, pz.radio + PARED_MIN) or None
                    else:
                        lugares = None
                        parejo = ((u1 - u0) if eje == 0 else (v1 - v0)) / cantidad
                        if version >= 2:        # P-687: primero en fila pareja, centrada: uno va al medio y dos, simétricos
                            pasos = (max(parejo, separacion), separacion)
                        else:                   # un paso de antes: solo con tres o más
                            pasos = (parejo,) if cantidad > 2 and parejo >= separacion else ()
                        for paso in pasos:
                            fila = _fila(segs, centro_s, eje, cantidad, paso, m)
                            if len(fila) == cantidad:
                                lugares = fila
                                break
                        lugares = lugares or _repartir(pu, pv, dentro, dist, m, separacion, centro_s, cantidad)
                if lugares is None:
                    break
                intento = (lugares, *probar(segs, lugares))
                if mejor is None or len(intento[1]) > len(mejor[1]):
                    mejor = intento
                finas = intento[3]
                fina = fina or bool(finas)
                if not fina or not automatico or len(intento[1]) == cantidad:
                    break
                if piso is not None and m > piso:       # pared fina: primero más cerca del borde (hueco interno en el medio)
                    m, piso = piso, None
                    continue
                if finas:                               # y después cada vez más adentro (pared inclinada)
                    lejos = _dentro_y_distancia(segs, np.array([f[1] for f in finas]), np.array([f[2] for f in finas]))[1]
                    m = max(m, float(lejos.max())) + max(1.5 * (PARED_MIN - min(f[0] for f in finas)), 1.0)
                else:
                    m += 2.0
            if mejor is None:
                avisos.append("Una parte de la sección es chica: sin unión.")
                continue
            lugares, puestos, salidos, finas = mejor
            if not elegidos and len(lugares) < cantidad:
                avisos.append(f"En una parte entraron solo {len(lugares)} de {cantidad}.")
            avisos += ["Un conector se salía de la pieza: se omitió."] * salidos
            avisos += ["Conector con menos de 1,2 mm de pared: omitido."] * len(finas)
            hubo_fina = hubo_fina or bool(finas)
            hubo_salida = hubo_salida or bool(salidos)
            poner(puestos)
            continue
        if len(centros) >= MAX_CONECTORES:
            break
        # P-686: si por el lado corto no entra (un cilindro cortado a lo largo), se prueba por el otro
        sentidos = (fr_riel, _girado(fr_riel)) if version >= 2 else (fr_riel,)
        motivo = None
        for fr_c in sentidos:
            try:
                riel_ = _riel_en(cara, segs, fr, fr_c, tipo, ancho, prof, holgura, A0, B0)
            except ErrorMotor as exc:
                if fr_c is sentidos[0]:      # solo el de siempre corta todo; el otro es un intento de más
                    motivo = exc
                continue
            if riel_ is not None:
                break
        else:
            if motivo is not None:
                raise motivo
            avisos.append("Una ranura se salía de la pieza: se omitió.")
            continue
        centro, unir_r, cortar_A, cortar_B, sueltas = riel_
        centros.append(centro)
        for clave, forma in (("unir_A", unir_r), ("cortar_A", cortar_A), ("cortar_B", cortar_B)):
            if forma is not None:
                herramientas[clave].append(forma)
        herramientas["sueltas"] += sueltas
    if version >= 2 and pz is not None and not elegidos and len(caras) > 1 and len(centros) > cantidad:
        avisos.append(f"Son {cantidad} conectores en cada parte del corte.")      # P-687
    if pz is not None and not centros and not elegidos and not (distancia > 0 and cantidad > 1):
        # B-2562: el lugar automático no sirvió en ninguna cara
        encontrados, salidos = _otro_lugar(caras, fr, pz, cantidad, probar)
        hubo_salida = hubo_salida or bool(salidos)
        if encontrados:
            avisos = [a for a in avisos if not a.endswith(("omitió.", "omitido.", "sin unión.")) and "entraron solo" not in a]
            avisos.append("Se buscó otro lugar: el automático no servía.")
            if len(encontrados) < cantidad:
                avisos.append(f"Entraron solo {len(encontrados)} de {cantidad}.")
            poner(encontrados)
    if puntos and pz is None:
        avisos.append("Con este tipo no se usan los puntos.")
    avisos += [f"El punto {k} no está sobre la sección de corte: se omitió." for k in range(1, len(elegidos) + 1)
               if pz is not None and k not in sobre]
    if not centros:
        if elegidos and pz is not None and not sobre:
            raise ErrorMotor("Ningún punto está sobre la sección de corte.")
        if hubo_fina:
            raise ErrorMotor("Menos de 1,2 mm de pared: achicá o usá Puntos.")
        if hubo_salida:
            raise ErrorMotor("No entra: toca un hueco o pared. Usá Puntos.")
        if pz is not None and not elegidos and (hasta := _ancho_que_entra(caras, fr, pz, ancho)) and hasta < ancho:
            raise ErrorMotor(f"No entra: probá un ancho de hasta {hasta} mm.")
        raise ErrorMotor("Sección muy chica: probá un ancho menor." if not avisos else "Sección muy chica: probá otra medida o posición.")
    if pz is not None:
        avisos.extend(pz.avisos)
    unir_A = _compuesto(herramientas["unir_A"])
    cortar_A = _compuesto(herramientas["cortar_A"])
    A = A0 if unir_A is None else _unir(A0, unir_A)
    if cortar_A is not None:
        A = _cortar(A, cortar_A)
    cortar_B = _compuesto(herramientas["cortar_B"])
    B = _cortar(B0, cortar_B)
    return Resultado(semi, B, A, unir_A, cortar_A, herramientas["sueltas"], avisos, centros, cortar_B)


def _traslacion(vec):
    t = gp_Trsf()
    t.SetTranslation(gp_Vec(float(vec[0]), float(vec[1]), float(vec[2])))
    return t


from . import conectores  # noqa: E402  (al final: conectores usa las utilidades de este módulo)
