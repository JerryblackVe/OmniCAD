"""Conectores puntuales de «Cortar y unir»: cada uno es una función `(ancho, profundidad, holgura, extra) -> Piezas` que
arma sus herramientas en el marco local del conector (origen sobre el corte, z = normal; la parte A queda en z < 0 y la
B en z > 0). `motor.dividir` las copia a cada lugar y se las aplica a las partes.

Para imprimir sin soportes, lo que se revuelve (chaflanes, ganchos, bayoneta) usa `ANG_REV` desde la vertical, no 45°:
la malla de una superficie curva se pasa unas centésimas de grado del ángulo real y el tope es 45°."""
import math
from dataclasses import dataclass

import numpy as np
from OCP.BRepBuilderAPI import BRepBuilderAPI_GTransform, BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeRevol
from OCP.gp import gp_Ax1, gp_Dir, gp_GTrsf, gp_Pnt, gp_Trsf

from . import motor as m

ANG_REV = 38.0          # grados desde la vertical de las superficies de revolución
FONDO_EXTRA = 0.5       # mm: el agujero del tarugo es más hondo que la espiga para que las partes cierren del todo
ARCO_LENGUETA, GIRO_BAYONETA = 24.0, 30.0       # grados que ocupa cada leva de la bayoneta y cuánto se gira para trabar


@dataclass
class Piezas:
    """Lo que un conector le hace a las partes. `suelta` es una pieza aparte; `radio` es lo que
    ocupa desde su centro hacia los lados (para dejar la pared mínima); `orientado`: su largo sigue a la pared."""
    unir_A: object = None
    cortar_A: object = None
    cortar_B: object = None
    suelta: object = None
    nombre: str = ""
    radio: float = 0.0
    orientado: bool = False
    avisos: tuple = ()


# ------------------------------------------------------------------ formas
def _giro_z(grados):
    t = gp_Trsf()
    t.SetRotation(gp_Ax1(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1)), math.radians(grados))
    return t


def _revolucion(pts_rz, grados=360.0, desde=0.0):
    """Perfil (r, z) girado alrededor del eje z; `desde` es el ángulo donde empieza."""
    pol = BRepBuilderAPI_MakePolygon()
    for r, z in pts_rz:
        pol.Add(gp_Pnt(float(r), 0.0, float(z)))
    pol.Close()
    cara = BRepBuilderAPI_MakeFace(pol.Wire()).Face()
    sol = BRepPrimAPI_MakeRevol(cara, gp_Ax1(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1)), math.radians(grados)).Shape()
    return sol if desde == 0 else m.mover(sol, _giro_z(desde))


def _expandir(pts, g):
    """Polígono convexo (r, z) agrandado `g` por cada lado (cada recta se corre g hacia afuera y se vuelven a cruzar)."""
    p = np.array(pts, float)
    if np.sum(p[:, 0] * np.roll(p[:, 1], -1) - np.roll(p[:, 0], -1) * p[:, 1]) < 0:      # sentido antihorario
        p = p[::-1]
    rectas = []
    for a, b in zip(p, np.roll(p, -1, axis=0), strict=True):
        e = (b - a) / np.linalg.norm(b - a)
        rectas.append((a + np.array([e[1], -e[0]]) * g, e))
    salida = []
    for (p1, e1), (p2, e2) in zip(rectas[-1:] + rectas[:-1], rectas, strict=True):
        s = np.linalg.solve(np.array([e1, -e2]).T, p2 - p1)[0]
        salida.append(tuple(p1 + s * e1))
    return salida


def _pasador(r, z0, z1, ch, bajo=True, alto=True):
    """Cilindro de radio r de z0 a z1 con chaflán `ch` (radial) en las puntas que se pidan, a ANG_REV de la vertical."""
    cv = ch / math.tan(math.radians(ANG_REV))
    pts = [(0, z0)] + ([(r - ch, z0), (r, z0 + cv)] if bajo else [(r, z0)])
    pts += [(r, z1 - cv), (r - ch, z1)] if alto else [(r, z1)]
    return _revolucion(pts + [(0, z1)])


def _estrias(forma, r, z0, z1):
    """4 canales finos a lo largo del tarugo: por ahí escapa el pegamento."""
    rg = min(0.4, 0.08 * r)
    canales = [m.mover(m._cilindro(rg, z0 - 1, z1 + 1), m._traslacion((r * math.cos(a), r * math.sin(a), 0)))
               for a in (math.radians(45 + 90 * k) for k in range(4))]
    return m._cortar(forma, m._compuesto(canales))


def _cruz_forma(largo, grosor, z0, z1):
    a, t = largo / 2, grosor / 2
    return m._unir(BRepPrimAPI_MakeBox(gp_Pnt(-a, -t, z0), gp_Pnt(a, t, z1)).Shape(),
                   BRepPrimAPI_MakeBox(gp_Pnt(-t, -a, z0), gp_Pnt(t, a, z1)).Shape())


def _chaflan(w, d):
    return min(1.0, 0.15 * w, 0.3 * d)


# ------------------------------------------------------------------ los conectores
def _tarugo(w, d, g, _extra):
    """Tarugo suelto: chaflán en las dos puntas, canales para el pegamento y agujeros 0,5 mm más hondos (splitSTL)."""
    r, h = w / 2, max(g, FONDO_EXTRA)
    peg = _pasador(r, -d, d, _chaflan(w, d))
    if r >= 3:
        peg = _estrias(peg, r, -d, d)
    return Piezas(cortar_A=m._cilindro(r + g, -(d + h), 0), cortar_B=m._cilindro(r + g, 0, d + h), suelta=peg,
                  nombre="Tarugo", radio=r + g)


def _perno(w, d, g, _extra):
    r, h = w / 2, max(g, FONDO_EXTRA)
    return Piezas(unir_A=_pasador(r, 0, d, _chaflan(w, d), bajo=False), cortar_B=m._cilindro(r + g, 0, d + h),
                  radio=r + g)


def _iman(w, d, g, _extra):
    """Bolsillo para un imán redondo de diámetro `w` y espesor `d` en cada parte (el imán no se imprime)."""
    r = w / 2
    return Piezas(cortar_A=m._cilindro(r + g, -(d + g), 0), cortar_B=m._cilindro(r + g, 0, d + g), radio=r + g)


def _cruz(w, d, g, _extra):
    """Llave en cruz suelta: no deja girar las partes (con un solo conector alcanza)."""
    t = max(1.5, w / 3)
    return Piezas(cortar_A=_cruz_forma(w + 2 * g, t + 2 * g, -(d + g), 0), cortar_B=_cruz_forma(w + 2 * g, t + 2 * g, 0, d + g),
                  suelta=_cruz_forma(w, t, -d, d), nombre="Llave en cruz", radio=w / 2 + g, orientado=True)


def _lengueta(w, d, g, _extra):
    """Lengüeta trapezoidal en A y ranura en B, de grosor `w` y 2 veces `w` de largo: entra en una sección de 20 mm con la medida de fábrica."""
    k = math.tan(math.radians(m.FLANCO))
    avisos = ()
    if 2 * d * k > 0.6 * w:         # la punta no baja de 0,4 de la base: más alta, se achica (así «Aceptar» sin tocar anda)
        d = 0.3 * w / k
        avisos = (f"Alto de la lengüeta: {d:.1f} mm, el máximo con ese ancho.",)
    punta = w - 2 * d * k
    gh = g / math.cos(math.radians(m.FLANCO))
    largo = 2 * w
    mitad = w / 2 + gh - (d + g) * k
    return Piezas(unir_A=m._prisma([(-w / 2, 0), (w / 2, 0), (punta / 2, d), (-punta / 2, d)], largo),
                  cortar_B=m._prisma([(-(w / 2 + gh), 0), (w / 2 + gh, 0), (mitad, d + g), (-mitad, d + g)], largo + 2 * g),
                  radio=w + g, orientado=True, avisos=avisos)    # la mitad de su largo: así la pared mínima vale en toda la lengüeta


def _bayoneta(w, d, g, _extra, version):
    """Perno con 3 levas que entra por 3 canales con la pieza girada GIRO_BAYONETA° y traba al alinearla. La cara de abajo de cada leva y el techo de
    la ranura de la otra parte son rampas de ANG_REV: no piden soporte."""
    r, t = w / 2, math.tan(math.radians(ANG_REV))
    dr = max(1.0, 0.18 * w)
    rampa = (dr + 0.2) / t
    minimo = (rampa + 1.5) / 0.7
    if d < minimo:
        raise m.ErrorMotor(f"La bayoneta pide al menos {minimo:.0f} mm de profundidad.")
    za = 0.3 * d
    perfil = [(r - 0.2, za), (r + dr, za + rampa), (r + dr, za + rampa + 1.0), (r - 0.2, za + rampa + 1.0)]
    zc = perfil[2][1]
    # P-688: el giro que deja `g` se mide donde la leva es más angosta (la cara del perno), no en su punta
    gt = max(1.0, math.degrees(g / (r if version >= 2 else r + dr)))
    levas = [_revolucion(perfil, ARCO_LENGUETA, 120 * i + GIRO_BAYONETA) for i in range(3)]   # ya giradas: alineada = trabada
    canales = [_revolucion([(0, 0), (r + dr + g, 0), (r + dr + g, zc + g), (0, zc + g)], ARCO_LENGUETA + 2 * gt, 120 * i - gt)
               for i in range(3)]
    ranuras = [_revolucion(_expandir(perfil, g), ARCO_LENGUETA + GIRO_BAYONETA + 2 * gt, 120 * i - gt) for i in range(3)]
    return Piezas(unir_A=m._compuesto([_pasador(r, 0, d, _chaflan(w, d), bajo=False), *levas]),
                  cortar_B=m._compuesto([m._cilindro(r + g, 0, d + g), *canales, *ranuras]), radio=r + dr + g,
                  avisos=(f"Armala girada {GIRO_BAYONETA:.0f}° y alineá.",))


def ancho_ranura_encastre(dr):
    """Ancho de cada ranura entre dedos: lo que cede un dedo (diagonal, 0,71 del ancho) alcanza para que el gancho, que
    sobresale `dr`, pase con 0,2 mm de sobra."""
    return max(1.2, (dr + 0.2) / 0.71)
def _encastre(w, d, g, _extra):
    """Perno con 4 dedos que terminan en un gancho; la otra parte tiene una ranura donde el gancho se traba."""
    if w < 8:
        raise m.ErrorMotor("El encastre pide al menos 8 mm de ancho.")
    r, t = w / 2, math.tan(math.radians(ANG_REV))
    dr = max(0.6, 0.08 * w)
    zc = d - dr
    za = zc - 0.6 - (dr + 0.3) / t
    ranura_z = 0.3 * d
    if za < ranura_z + 1.0:
        raise m.ErrorMotor(f"El encastre pide al menos {(dr + 0.6 + (dr + 0.3) / t + 1.0) / 0.7:.0f} mm de profundidad.")
    perfil = [(r - 0.3, za), (r + dr, zc - 0.6), (r + dr, zc), (r, d), (r - 0.3, d)]
    largo = 2 * (r + dr + 1.0)
    ab = ancho_ranura_encastre(dr) / 2
    cruz = m._unir(BRepPrimAPI_MakeBox(gp_Pnt(-largo / 2, -ab, ranura_z), gp_Pnt(largo / 2, ab, d + 1)).Shape(),
                   BRepPrimAPI_MakeBox(gp_Pnt(-ab, -largo / 2, ranura_z), gp_Pnt(ab, largo / 2, d + 1)).Shape())
    hueco_central = m._cilindro(0.4 * r, ranura_z, d + 1)             # los dedos se doblan hacia adentro al entrar
    perno = m._cortar(m._cortar(m._unir(m._cilindro(r, 0, d), _revolucion(perfil)), cruz), hueco_central)
    return Piezas(unir_A=perno, cortar_B=m._unir(m._cilindro(r + g, 0, d + g), _revolucion(_expandir(perfil, g))),
                  radio=r + dr + g,
                  avisos=("Encastre: mejor en PETG o ABS que en PLA.",))


def _escalar(forma, centro, sxy, sz):
    """`sxy`: un factor para los dos ejes de la base, o (sx, sy)."""
    sx, sy = sxy if isinstance(sxy, tuple) else (sxy, sxy)
    gt = gp_GTrsf()
    for i, (s, c) in enumerate(((sx, centro[0]), (sy, centro[1]), (sz, centro[2])), 1):
        gt.SetValue(i, i, float(s))
        gt.SetValue(i, 4, float(-s * c))
    return BRepBuilderAPI_GTransform(forma, gt, True).Shape()


def _propio(w, d, g, forma, version):
    """Cualquier cuerpo como conector: su eje vertical (Z) es el de inserción. Se centra sobre el corte y se escala para
    que lo más largo de su base mida `w` y su alto `2 d`; los bolsillos son el mismo cuerpo un poco más grande."""
    if forma is None:
        raise m.ErrorMotor("Elegí el cuerpo que va de conector.")
    lo, hi = m.caja(forma)
    centro, e = (lo + hi) / 2, hi - lo
    if min(e) < 1e-6:
        raise m.ErrorMotor("El cuerpo elegido es plano: no sirve de conector.")
    base = max(e[0], e[1])
    suelta = _escalar(forma, centro, w / base, 2 * d / e[2])
    if version < 2:
        grande = _escalar(forma, centro, (w + 2 * g) / base, 2 * (d + g) / e[2])
    else:       # B-2560: la holgura por lado es la misma en los dos ejes de la base, no proporcional a cada lado
        # shortcut: exacta en cajas y cilindros; en lados inclinados varía con la pendiente (exacto sería un desfase OCC)
        sx, sy = (w * e[i] / base + 2 * g for i in (0, 1))
        grande = _escalar(forma, centro, (sx / e[0], sy / e[1]), 2 * (d + g) / e[2])
    avisos = []
    if m.volumen(m._comun(suelta, grande)) < m.volumen(suelta) * (1 - 1e-3):     # con huecos o rincones, escalar no alcanza
        grande = m._compuesto([grande, suelta])
        avisos.append("El conector propio tiene huecos: ahí no hay holgura.")
    mitad = lambda z0, z1: BRepPrimAPI_MakeBox(gp_Pnt(-1e4, -1e4, z0), gp_Pnt(1e4, 1e4, z1)).Shape()      # noqa: E731
    cortar_A, cortar_B = m._comun(grande, mitad(-1e4, 0)), m._comun(grande, mitad(0, 1e4))
    peor = max(m.voladizo_herramienta(cortar_A, True, 0.0), m.voladizo_herramienta(m.mover(cortar_B, m._girar_180_x()), True, 0.0))
    if peor > m.TOPE_VOLADIZO:
        if version >= 2:        # B-2563: queda trabado o sin imprimir; un paso de antes se calcula como estaba
            raise m.ErrorMotor(f"No disponible: el conector pide soporte ({peor:.0f}°).")
        avisos.append(f"El conector propio pide soporte en los bolsillos ({peor:.0f}°).")
    return Piezas(cortar_A=cortar_A, cortar_B=cortar_B, suelta=suelta, nombre="Conector", avisos=tuple(avisos),
                  radio=math.hypot(e[0], e[1]) / 2 * (w + 2 * g) / base)


PUNTUALES = {"clavija_suelta": _tarugo, "clavija_integral": _perno, "iman": _iman, "cruz": _cruz, "lengueta": _lengueta,
             "bayoneta": _bayoneta, "encastre": _encastre, "propio": _propio}


def construir(tipo, ancho, prof, holgura, extra=None, version=m.VERSION_CALCULO):
    extras = (extra, version) if tipo in ("propio", "bayoneta") else (extra,)
    return PUNTUALES[tipo](float(ancho), float(prof), float(holgura), *extras)
