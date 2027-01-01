"""Sólidos › Crear: solevacion."""
from typing import TYPE_CHECKING
import numpy as np
from . import geometria as geo
from . import revision as rv
import math
from .solidos_crear_occ import _registrar_tema
from .solidos_crear_comun import (_alambre, _aristas_de, _caras_de, _es_cerrado, _explorar, _lista, _pnt, _punto_en, _recortar_alambre,
                                  _unit, _validar, _xyz)
from .solidos_crear_repujado import _normal_orientada
from .superficies import _sin_mover_la_pared

if TYPE_CHECKING:
    from .solidos_crear_occ import (
        BRepAdaptor_Curve, BRepAdaptor_Surface, BRepBuilderAPI_Copy, BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakeVertex, BRepClass_FaceClassifier, BRepGProp, BRepLib, BRepOffsetAPI_MakePipeShell,
        BRepOffsetAPI_ThruSections, BRepTools, BRep_Builder, BRep_Tool, ElCLib, GProp_GProps, GeomAPI_Interpolate,
        GeomAbs_Line, GeomAbs_Plane, GeomLib_IsPlanarSurface, Geom_Circle, Geom_Line, Geom_Plane, HArray1_gp_Pnt,
        ShapeAnalysis_CanonicalRecognition, TopAbs_FACE, TopAbs_IN, TopAbs_ON, TopAbs_VERTEX, TopAbs_WIRE,
        TopLoc_Location, TopoDS, _CURVAS_LIBRES, _SUPERFICIES_LIBRES, gp_Ax2, gp_Ax3, gp_Circ, gp_Dir, gp_Lin, gp_Pln,
        gp_Pnt, gp_Vec,
    )


# ================================================================ 4. solevado
def _seccion(s):
    """('vertice', TopoDS_Vertex) | ('alambre', exterior, [interiores])."""
    if isinstance(s, (tuple, list, np.ndarray)) and len(s) == 3 and all(np.isscalar(c) for c in s):
        return ("vertice", BRepBuilderAPI_MakeVertex(_pnt(s)).Vertex())
    if s.ShapeType() == TopAbs_VERTEX:
        return ("vertice", TopoDS.Vertex(s))
    if s.ShapeType() == TopAbs_FACE:
        cara = TopoDS.Face(s)
        exterior = BRepTools.OuterWire_s(cara)
        interiores = [TopoDS.Wire(w) for w in _explorar(cara, TopAbs_WIRE) if not w.IsSame(exterior)]
        return ("alambre", exterior, interiores)
    return ("alambre", _alambre(s), [])


# Cuánto (mm) puede apartarse una cara o arista libre de su plano, recta o círculo para pasarla a esa forma exacta.
_TOL_CANONICA = 1e-6


def _plano_canonico(cara, tol):
    """(Geom_Plane, ubicación) de una cara libre que es plana, con la normal de su superficie (así la cara no se da
    vuelta), o None."""
    loc = TopLoc_Location()
    sup = BRep_Tool.Surface_s(cara, loc)
    prueba = GeomLib_IsPlanarSurface(sup, tol)
    if not prueba.IsPlanar():
        return None
    pln = prueba.Plan()
    u0, u1, v0, v1 = BRepTools.UVBounds_s(cara)
    p, du, dv = gp_Pnt(), gp_Vec(), gp_Vec()
    sup.D1((u0 + u1) / 2, (v0 + v1) / 2, p, du, dv)
    normal = du.Crossed(dv)
    if normal.Magnitude() < 1e-12:          # punto singular: no se sabe el sentido
        return None
    if normal.Dot(gp_Vec(pln.Axis().Direction())) < 0:
        pln = gp_Pln(gp_Ax3(pln.Location(), pln.Axis().Direction().Reversed(), pln.XAxis().Direction()))
    return Geom_Plane(pln), loc


def _curva_canonica(arista, tol):
    """(curva, a, z) de una arista libre que es recta o arco: Geom_Line o Geom_Circle recorrida de a a z en el mismo
    sentido que la original, o None."""
    ad = BRepAdaptor_Curve(arista)
    f, l = ad.FirstParameter(), ad.LastParameter()
    p0, p1 = ad.Value(f), ad.Value(l)
    cerrada = p0.Distance(p1) <= tol
    rec = ShapeAnalysis_CanonicalRecognition(arista)
    if not cerrada and rec.IsLine(tol, gp_Lin()):
        return Geom_Line(p0, gp_Dir(gp_Vec(p0, p1))), 0.0, p0.Distance(p1)
    circ = gp_Circ()
    if not rec.IsCircle(tol, circ):
        return None
    q = ad.Value(f + (l - f) * (0.25 if cerrada else 0.5))          # un punto intermedio da el sentido
    if any(circ.Distance(x) > 10 * tol for x in (p0, q, p1)):
        return None

    def avance(x):
        return (ElCLib.Parameter_s(circ, x) - ElCLib.Parameter_s(circ, p0)) % (2 * math.pi)
    if avance(q) > (math.pi if cerrada else avance(p1)):            # va al revés que el eje del círculo
        eje = circ.Position()
        circ = gp_Circ(gp_Ax2(eje.Location(), eje.Direction().Reversed(), eje.XDirection()), circ.Radius())
    a = ElCLib.Parameter_s(circ, p0)
    return Geom_Circle(circ), a, a + (2 * math.pi if cerrada else avance(p1))


def _canonizar(forma, tol=_TOL_CANONICA):
    """Pasa a plano las caras B-spline/Bézier planas y a recta o círculo las aristas que lo son, como las entrega
    Fusion. ThruSections (también el reglado) deja todo B-spline aunque las secciones sean polígonos o círculos:
    sin plano no hay normal para bocetar ni ubicar agujeros, y sin círculo la rosca, los agujeros, las uniones y
    las fijaciones no ven las aristas. Trabaja sobre una copia y, si quedara inválida, devuelve la forma tal cual."""
    if forma is None or geo.esta_vacia(forma):
        return forma
    copia = BRepBuilderAPI_Copy(forma).Shape()
    b = BRep_Builder()
    cambio = False
    for cara in _caras_de(copia):            # primero las caras: en un plano las pcurvas se calculan solas
        if BRepAdaptor_Surface(cara).GetType() not in _SUPERFICIES_LIBRES:
            continue
        plano = _plano_canonico(cara, tol)
        if plano is not None:
            b.UpdateFace(cara, plano[0], plano[1], BRep_Tool.Tolerance_s(cara))
            cambio = True
    for arista in _aristas_de(copia):        # repetidas (una por cara): la segunda vez ya no es libre
        if BRep_Tool.Degenerated_s(arista) or BRepAdaptor_Curve(arista).GetType() not in _CURVAS_LIBRES:
            continue
        canonica = _curva_canonica(arista, tol)
        if canonica is None:
            continue
        curva, a, z = canonica
        b.UpdateEdge(arista, curva, TopLoc_Location(), BRep_Tool.Tolerance_s(arista))
        b.Range(arista, a, z, True)
        b.SameParameter(arista, False)
        b.SameRange(arista, False)
        BRepLib.SameParameter_s(arista, tol)    # rehace las pcurvas de las caras libres al rango nuevo
        cambio = True
    if not cambio:
        return forma
    BRepLib.UpdateTolerances_s(copia)
    return copia if geo.es_valida(copia) else forma


def _tangentes_empalman(w, grados=1.0):
    """True si el alambre cerrado `w` pasa de una arista a la siguiente sin quiebre (tangente continua)."""
    from OCP.BRepTools import BRepTools_WireExplorer
    from OCP.TopAbs import TopAbs_REVERSED
    extremos = []
    exp = BRepTools_WireExplorer(TopoDS.Wire(w))
    while exp.More():
        e = exp.Current()
        c = BRepAdaptor_Curve(e)
        pa, pz = c.FirstParameter(), c.LastParameter()
        ta, tz = gp_Vec(), gp_Vec()
        c.D1(pa, gp_Pnt(), ta)
        c.D1(pz, gp_Pnt(), tz)
        if e.Orientation() == TopAbs_REVERSED:
            ta, tz = tz.Reversed(), ta.Reversed()
        if ta.Magnitude() < 1e-12 or tz.Magnitude() < 1e-12:
            return False
        extremos.append((ta, tz))
        exp.Next()
    return all(extremos[i][1].Angle(extremos[(i + 1) % len(extremos)][0]) < math.radians(grados)
               for i in range(len(extremos)))


def _una_arista_lisa(w, tol=1e-3, desplazamiento=0.0, _validar=True):
    """El alambre cerrado `w` como UNA arista B-spline periódica interpolada por longitud de arco; None si se aparta
    del original más que `tol` mm. `desplazamiento` (0..1) mueve la costura sin cambiar el contorno."""
    from OCP.BRepAdaptor import BRepAdaptor_CompCurve
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeWire
    from OCP.GeomAPI import GeomAPI_ProjectPointOnCurve
    cc = BRepAdaptor_CompCurve(TopoDS.Wire(w), True)       # parámetro = longitud de arco
    a, z = cc.FirstParameter(), cc.LastParameter()
    k = int(min(600, max(120, z - a)))
    while True:
        arreglo = HArray1_gp_Pnt(1, k)
        for i in range(k):
            u = (a + (z - a) * ((desplazamiento + i / k) % 1.0) if desplazamiento
                 else a + (z - a) * i / k)               # igual que antes cuando no se mueve la costura
            arreglo.SetValue(i + 1, cc.Value(u))
        ip = GeomAPI_Interpolate(arreglo, True, 1e-7)
        ip.Perform()
        bien = ip.IsDone()
        if bien:
            curva = ip.Curve()
            if _validar:
                for i in range(4 * k + 1):                 # el ajuste no puede cambiar el contorno
                    proyeccion = GeomAPI_ProjectPointOnCurve(cc.Value(a + (z - a) * i / (4 * k)), curva)
                    if not proyeccion.NbPoints() or proyeccion.LowerDistance() > tol:
                        bien = False
                        break
        if bien:
            return BRepBuilderAPI_MakeWire(BRepBuilderAPI_MakeEdge(curva).Edge()).Wire()
        if k >= 1200:
            return None
        k = min(1200, 2 * k)


def _rejilla(base, cortes):
    """Fracciones (0..1, sin repetir) donde se toman los puntos de una sección: `base` a paso parejo y, junto a cada
    corte (donde la curvatura da un salto: recta → arco), puntos cada vez más juntos. Ahí es donde el spline se aparta
    del contorno, y con pocos puntos extra ahí hace falta menos de la mitad de los nudos (el kernel tarda más cuantos
    más nudos tiene la pared)."""
    h = 1.0 / base
    fracciones = {round(i * h, 9) for i in range(base)}
    for c in cortes:
        for m in range(1, 5):
            fracciones.update(round((c + signo * h / 2**m) % 1.0, 9) for signo in (-1, 1))
        fracciones.add(round(c % 1.0, 9))
    return sorted(f for f in fracciones if f < 1.0)


def _interpolada(w, rejilla, tol=1e-3, desplazamiento=0.0, _validar=True):
    """B-1184: el alambre cerrado `w` como UNA arista B-spline periódica de grado 3 que pasa por los puntos de `rejilla`
    (fracciones de su largo); None si se aparta del original más que `tol` mm. Con la misma `rejilla`, dos secciones
    quedan con los mismos nudos y ThruSections no los compatibiliza: la pared sale con ~90 polos y no con 4527 de
    grado 14, y el vaciado de la tina círculo → ranura baja de ~14 s a ~3 s (medido, Windows)."""
    from OCP.BRepAdaptor import BRepAdaptor_CompCurve
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeWire
    from OCP.GeomAPI import GeomAPI_ProjectPointOnCurve
    from OCP.OCP.collections import HArray1_double
    cc = BRepAdaptor_CompCurve(TopoDS.Wire(w), True)       # parámetro = longitud de arco
    a, z = cc.FirstParameter(), cc.LastParameter()
    k = len(rejilla)
    arreglo = HArray1_gp_Pnt(1, k)
    parametros = HArray1_double(1, k + 1)                  # periódica: un parámetro más que puntos (el de cierre)
    for i, t in enumerate(rejilla):
        arreglo.SetValue(i + 1, cc.Value(a + (z - a) * ((desplazamiento + t) % 1.0)))
        parametros.SetValue(i + 1, t)
    parametros.SetValue(k + 1, 1.0)
    ip = GeomAPI_Interpolate(arreglo, parametros, True, 1e-7)
    ip.Perform()
    if not ip.IsDone():
        return None
    curva = ip.Curve()
    if _validar:
        for i in range(4 * k + 1):                         # el ajuste no puede cambiar el contorno
            proyeccion = GeomAPI_ProjectPointOnCurve(cc.Value(a + (z - a) * i / (4 * k)), curva)
            if not proyeccion.NbPoints() or proyeccion.LowerDistance() > tol:
                return None
    return BRepBuilderAPI_MakeWire(BRepBuilderAPI_MakeEdge(curva).Edge()).Wire()


def _cortes_de(w, desplazamiento):
    """Fracciones (ya desplazadas) donde el alambre `w` cambia de curvatura de golpe: los empalmes entre sus aristas."""
    from OCP.BRepAdaptor import BRepAdaptor_CompCurve
    from OCP.GeomAbs import GeomAbs_C2
    from OCP.OCP.collections import Array1_double
    cc = BRepAdaptor_CompCurve(TopoDS.Wire(w), True)
    a, z = cc.FirstParameter(), cc.LastParameter()
    n = cc.NbIntervals(GeomAbs_C2)
    nudos = Array1_double(1, n + 1)
    cc.Intervals(nudos, GeomAbs_C2)
    return [((nudos.Value(i) - a) / (z - a) - desplazamiento) % 1.0 for i in range(2, n + 1)]


def _comunes(alambres, cuentas, normal, desplazamiento, validar):
    """B-1184: las secciones de `_secciones_lisas` con los mismos nudos; `alambres` si alguna no sirve."""
    orientadas = []
    for (t, w), n in zip(alambres, cuentas, strict=True):
        if n > 1:
            otra = geo.plano_de_cara(BRepBuilderAPI_MakeFace(w, True).Face()).normal
            if float(np.dot(normal, otra)) < 0:
                w = TopoDS.Wire(w.Reversed())             # una sola curva ya no deja que ThruSections corrija el sentido
            if not _tangentes_empalman(w):
                return alambres
        orientadas.append((t, w, n))
    cortes = [t for _, w, n in orientadas if n > 1 for t in _cortes_de(w, desplazamiento)]
    base = 30
    while base <= 960:
        rejilla = _rejilla(base, cortes)
        nuevas = [(t, _interpolada(w, rejilla, desplazamiento=desplazamiento if n > 1 else 0.0, _validar=validar))
                  for t, w, n in orientadas]
        if all(w is not None for _, w in nuevas):
            return nuevas
        base *= 2
    return alambres


def _secciones_lisas(alambres, desplazamiento=0.0, _validar=True, comun=False):
    """B-845: círculo (1 arista) → ranura (4 aristas empalmadas). ThruSections parte el lateral en una cara por arista
    y cada una se parametriza distinto: quedan pliegues de hasta 11° entre caras y OpenCascade no puede desfasar ese
    cuerpo (Vaciado, Desfase y Engrosar fallaban). Si una sección es una sola arista y las demás son contornos
    cerrados SIN quiebres, esas se pasan a una arista lisa: el lateral sale en una sola cara continua, como en Fusion."""
    if any(t != "alambre" for t, _ in alambres):
        return alambres
    cuentas = [len(geo._aristas_unicas(w)) for _, w in alambres]
    if min(cuentas) != 1 or max(cuentas) == 1 or not all(w.Closed() for _, w in alambres):
        return alambres
    try:
        referencia = next(w for (_, w), n in zip(alambres, cuentas, strict=True) if n == 1)
        normal = geo.plano_de_cara(BRepBuilderAPI_MakeFace(referencia, True).Face()).normal
        if comun:
            return _comunes(alambres, cuentas, normal, desplazamiento, _validar)
        nuevas = []
        for (t, w), n in zip(alambres, cuentas, strict=True):
            if n > 1:
                otra = geo.plano_de_cara(BRepBuilderAPI_MakeFace(w, True).Face()).normal
                if float(np.dot(normal, otra)) < 0:
                    w = TopoDS.Wire(w.Reversed())         # una sola curva ya no deja que ThruSections corrija el sentido
                lisa = (_una_arista_lisa(w, desplazamiento=desplazamiento, _validar=_validar)
                        if _tangentes_empalman(w) else None)
                if lisa is None:
                    return alambres
                w = lisa
            nuevas.append((t, w))
        return nuevas
    except Exception:  # noqa: BLE001 — cualquier fallo de la conversión conserva la solevación anterior
        return alambres


def _loft(alambres, solido, reglada, cerrada, compatibilizar=True, _suavizar=True,
          _tolerancia_volumen=None, _revisar_anterior=False, version=3):
    comun = solido and len(alambres) == 2           # B-1184: pared liviana solo donde se midió que vacía y desfasa bien
    lisas = _secciones_lisas(alambres, comun=comun) if _suavizar else alambres
    if lisas is alambres:
        return _loft_directo(alambres, solido, reglada, cerrada, compatibilizar, version)
    tol = (0.005 if len(alambres) == 2 else 0.0) if _tolerancia_volumen is None else _tolerancia_volumen
    anterior = None
    medidas = {}
    if solido and tol:
        anterior = _loft(alambres, solido, reglada, cerrada, compatibilizar, _suavizar=False, version=version)
        if _revisar_anterior and _plegada(anterior):
            return anterior                         # B-243: una variante lisa no puede ocultar un loft ya plegado
        v0 = geo.volumen_exacto(anterior)

    def probar(desplazamiento, validar=False):
        """Candidata con otra costura, y su desviación contra el loft anterior."""
        try:
            suaves = _secciones_lisas(alambres, desplazamiento, _validar=validar, comun=comun)
            if suaves is alambres:
                medidas[desplazamiento] = (None, float("inf"))
                return None, None
            candidata = _loft_directo(suaves, solido, reglada, cerrada, False)
            if geo.esta_vacia(candidata) or not geo.es_valida(candidata):
                return None, None
            v1 = geo.volumen_exacto(candidata)
            if v1 <= 0:
                return None, None
            delta = (v1 - v0) / max(abs(v0), 1.0)
            medidas[desplazamiento] = (candidata, delta)
            return candidata, delta
        except Exception:  # noqa: BLE001 — otra costura o el loft anterior siguen disponibles
            medidas[desplazamiento] = (None, float("inf"))
            return None, None

    def elegir(desplazamiento):
        """Solo la ganadora paga la comprobación completa del contorno."""
        candidata, delta = probar(desplazamiento)
        if candidata is None or abs(delta) > tol:
            return None
        candidata, delta = probar(desplazamiento, validar=True)
        return candidata if candidata is not None and abs(delta) <= tol else None

    for ajuste in ((False, True) if len(alambres) == 2 else (False,)):
        try:
            candidata = _loft_directo(lisas, solido, reglada, cerrada, ajuste, version)
            if geo.esta_vacia(candidata) or not geo.es_valida(candidata):
                continue
            if not solido or not tol:
                return candidata
            v1 = geo.volumen_exacto(candidata)
            delta = (v1 - v0) / max(abs(v0), 1.0)
            if not ajuste:
                medidas[0.0] = (candidata, delta) if v1 > 0 else (None, float("inf"))
            if v1 > 0 and abs(delta) <= tol:
                return candidata
        except Exception:  # noqa: BLE001 — se prueba la otra compatibilidad y, si tampoco sirve, la construcción anterior
            pass
    if solido and tol:
        for j in range(1, 8):
            candidata = elegir(j / 8)
            if candidata is not None:
                return candidata
        # La mejor costura puede caer entre dos muestras (B-243 pide 0,1 %): refinar solo su entorno.
        for _ in range(8):
            if not medidas:
                break
            d = min(medidas, key=lambda x: abs(medidas[x][1]))
            izquierda = max((x for x in medidas if x < d), default=d - 1 / 8)
            derecha = min((x for x in medidas if x > d), default=d + 1 / 8)
            for otra in ((d + izquierda) / 2, (d + derecha) / 2):
                if otra in medidas:
                    continue
                candidata = elegir(otra)
                if candidata is not None:
                    return candidata
    if anterior is not None:
        return anterior
    return _loft_directo(alambres, solido, reglada, cerrada, compatibilizar, version)


def _arranque_y_sentido(w):
    """(arranque respecto del centro, vector de área) de un contorno cerrado: dónde cae su costura y para dónde gira."""
    from OCP.TopoDS import TopoDS

    from .superficies import _muestras
    p = _muestras(TopoDS.Wire(w), 200)
    p = p - p.mean(axis=0)
    return p[0], np.cross(p, np.roll(p, -1, axis=0)).sum(axis=0)


def _costuras_seguidas(alambres):
    """¿Se puede solevar sin el ajuste de compatibilidad? Contornos cerrados con la misma cantidad de aristas, que giran
    para el mismo lado y con cada arranque a menos de 90° del anterior; si no, la pared se retorcería."""
    contornos = [f for t, f in alambres if t != "vertice"]
    if not all(_es_cerrado(w) for w in contornos) or len({len(_aristas_de(w)) for w in contornos}) != 1:
        return False
    marcas = [_arranque_y_sentido(w) for w in contornos]
    return all(a @ b > 0 and u @ v > 0 for (a, u), (b, v) in zip(marcas, marcas[1:], strict=False))


def _area_y_hueco(puntos):
    """(área, hueco) de un contorno cerrado (n, 3). El hueco es cuánto (%) le falta para llenar su envolvente convexa, en su plano medio. Estirar o
    girar el contorno no lo cambia, así que una pared bien hecha conserva en cada corte el de sus perfiles."""
    from scipy.spatial import ConvexHull
    p = puntos - puntos.mean(axis=0)
    p = p @ np.linalg.svd(p, full_matrices=False)[2][:2].T
    area = abs(p[:, 0] @ np.roll(p[:, 1], -1) - p[:, 1] @ np.roll(p[:, 0], -1)) / 2
    return area, 100 * (1 - area / ConvexHull(p).volume)


def _cortes(forma):
    """(área, hueco) de 48 cortes de la pared lisa (una cara por arista, de punta a punta): los arcos de
    cada corte se empalman por sus puntas."""
    caras = [BRepAdaptor_Surface(c) for c in geo.caras(forma)]
    caras = [s for s in caras if s.GetType() != GeomAbs_Plane]
    cuantos, salida = max(12, 96 // max(len(caras), 1)), []
    for k in np.linspace(0, 1, 50)[1:-1]:
        arcos = []
        for s in caras:
            v = s.FirstVParameter() + k * (s.LastVParameter() - s.FirstVParameter())
            arcos.append(np.array([_xyz(s.Value(float(u), float(v)))
                                   for u in np.linspace(s.FirstUParameter(), s.LastUParameter(), cuantos)]))
        corte = list(arcos.pop(0))
        while arcos:
            _, i, paso = min((np.linalg.norm(a[0 if paso == 1 else -1] - corte[-1]), i, paso)
                             for i, a in enumerate(arcos) for paso in (1, -1))
            corte.extend(arcos.pop(i)[::paso])
        salida.append(_area_y_hueco(np.array(corte)))
    return salida


def _abolladura(forma):
    return max(hueco for _area, hueco in _cortes(forma))


def _estrangulada(forma, secs):
    """¿Algún corte de la pared queda con menos de 3/4 del área del perfil más chico? (B-2039: elipses que giran 90° por paso
    llegaban al 7 %). Solo entre perfiles de una sola arista; si no se puede medir, no."""
    from .superficies import _muestras
    if any(s[0] != "alambre" or len(geo._aristas_unicas(s[1])) != 1 or not _es_cerrado(s[1]) for s in secs):
        return False
    try:
        menor = min(_area_y_hueco(_muestras(TopoDS.Wire(s[1]), 200))[0] for s in secs)
        return min(area for area, _hueco in _cortes(forma)) < 0.75 * menor
    except Exception:  # noqa: BLE001 — sin medida no hay aviso
        return False


ANGOSTADA = "La pared se angosta mucho: girá menos."
ANGOSTADA_POR_LINEA = "La pared se angosta mucho: curvá menos."


def _sin_abolladuras(forma, otra, alambres):
    """¿El ajuste de compatibilidad abolló la pared (`forma`) y sin él (`otra`) sale sana? (B-2035: elipses que giran
    30–45° por paso quedaban hundidas hasta 47 %). Si algo no se puede medir, no."""
    from .superficies import _muestras
    try:
        tope = max(_area_y_hueco(_muestras(TopoDS.Wire(w), 200))[1] for t, w in alambres if t != "vertice") + 0.5
        return _abolladura(forma) > tope >= _abolladura(otra)
    except Exception:  # noqa: BLE001 — queda la forma de siempre
        return False


def _ajustados(alambres):
    """Los perfiles con la misma cantidad de aristas, arranque y sentido (lo que ThruSections hace por dentro). None si
    alguno es un punto o el kernel no puede."""
    from OCP.BRepFill import BRepFill_CompatibleWires
    from OCP.collections import Sequence_TopoDS_Shape
    from OCP.TopoDS import TopoDS
    if any(t == "vertice" for t, _ in alambres):
        return None
    secuencia = Sequence_TopoDS_Shape()
    for _, w in alambres:
        secuencia.Append(w)
    ajuste = BRepFill_CompatibleWires(secuencia)
    ajuste.Perform()
    if not ajuste.IsDone():
        return None
    return [("alambre", TopoDS.Wire(ajuste.Shape().Value(i + 1))) for i in range(len(alambres))]


def _armar_loft(alambres, solido, reglada, cerrada, compatibilizar):
    ts = BRepOffsetAPI_ThruSections(solido, reglada)
    ts.CheckCompatibility(compatibilizar)
    for tipo, forma in alambres:
        (ts.AddVertex if tipo == "vertice" else ts.AddWire)(forma)
    if cerrada:
        ts.AddWire(alambres[0][1])
    ts.Build()
    return ts


def _loft_directo(alambres, solido, reglada, cerrada, compatibilizar=True, version=3):
    ts = _armar_loft(alambres, solido, reglada, cerrada, compatibilizar)
    if not ts.IsDone():
        # B-1961: con perfiles lisos que suman más de 90° de giro el ajuste del kernel no termina; sin él salen bien
        if compatibilizar and _costuras_seguidas(list(alambres) + list(alambres[:1] if cerrada else [])):
            return _loft_directo(alambres, solido, reglada, cerrada, False)
        # SOLIDO-34: en la cerrada el ajuste propio de ThruSections falla al azar (círculo, cuadrado, círculo: según el
        # proceso, hasta 99 de 100 veces). Ajustados aparte y sin ese ajuste sale siempre, y la misma forma. Va último:
        # lo que ya salía por el camino de arriba no cambia.
        if cerrada and compatibilizar and (parejos := _ajustados(alambres)):
            ts = _armar_loft(parejos, solido, reglada, cerrada, False)
        if not ts.IsDone():
            raise geo.ErrorGeometria("Perfiles muy finos o juntos: probá otros.")   # B-1065: causa probable y qué hacer
    forma = ts.Shape()
    # Con distinta cantidad de aristas (rectángulo → círculo) el ajuste es imprescindible: no hay otra versión.
    if not compatibilizar or len({len(geo._aristas_unicas(f)) for t, f in alambres if t != "vertice"}) > 1:
        return forma
    # B-173: el ajuste de compatibilidad del kernel puede correr la costura de un spline cerrado y plegar la pared
    # (3 splines de 86 puntos: 1,87 L en vez de 4 L, y el volumen cambia de signo según el orden). Sin el ajuste sale
    # bien si las costuras ya vienen alineadas. Solo si las dos versiones difieren se paga la revisión del pliegue.
    try:
        otra = _loft_directo(alambres, solido, reglada, cerrada, False)
    except Exception:  # noqa: BLE001 — sin el ajuste el kernel puede fallar (Standard_Failure): queda la primera
        return forma
    medida = geo.volumen_exacto if solido else geo.area      # B-419: en la superficie se pliega igual
    v1, v2 = medida(forma), medida(otra)
    if abs(v1 - v2) <= 1e-6 * max(abs(v1), abs(v2), 1.0):
        return forma
    if (version >= 3 and not reglada and _costuras_seguidas(list(alambres) + list(alambres[:1] if cerrada else []))
            and _sin_abolladuras(forma, otra, alambres) and not _plegada(otra, solido)):
        return otra
    # B-855: sin conteo (frío) no se rechaza (principio de Gerardo: una operación que hoy anda no puede fallar porque
    # la compuerta no llegó a contar): None cuenta como «no plegada», como antes de B-855.
    # B-1066: `otra` solo importa si la primera se pliega; si está sana no se paga su revisión (~2 s en un solevado libre).
    return otra if _plegada(forma, solido) and not _plegada(otra, solido) else forma


def _plegada(forma, solido=True):
    """True si la solevación se da vuelta (volumen ≤ 0) o se autointersecta; False si está sana; None si la revisión no
    terminó (B-855): sin conteo no se sabe, y no se rechaza por eso (None cuenta como «no plegada», como antes)."""
    if solido and geo.volumen_exacto(forma) <= 0:
        return True
    cantidad, _, completo = rv._autointersecciones_seguras(forma, 0, 10)
    if not completo:
        return None
    return bool(cantidad)


def _auxiliar_direccion(w, normal, delta, angulo, signo=1.0):
    """Sección auxiliar de una condición «Dirección»: copia del contorno `w` corrida `delta` según `normal` y escalada
    para que la superficie salga con `angulo` (grados desde el plano de la sección; `signo` -1 la achica)."""
    c = _centro_alambre(w)
    radio = max(1e-6, float(np.linalg.norm(np.subtract(*geo.caja_envolvente(w)[::-1]))) / 2)
    escala = 1.0 + signo * delta / math.tan(math.radians(angulo)) / radio
    if escala <= 0.05:
        raise geo.ErrorGeometria("⚠ Ese ángulo achica la sección a casi nada.")
    m = np.identity(4)
    m[:3, :3] *= escala
    m[:3, 3] = c + np.asarray(normal, float) * delta - escala * c
    return ("alambre", TopoDS.Wire(geo.transformar(w, m)))


def _hacia_afuera_de_la_cara(cara, punto):
    """Dirección unitaria, dentro del plano tangente de `cara`, que sale de ella perpendicular a su borde en `punto`
    (un punto del borde). En una esquina promedia la de las aristas que se juntan ahí."""
    from OCP.GeomAPI import GeomAPI_ProjectPointOnCurve
    from OCP.ShapeAnalysis import ShapeAnalysis_Surface
    superficie = ShapeAnalysis_Surface(BRep_Tool.Surface_s(cara))
    uv = superficie.ValueOfUV(_pnt(punto), 1e-6)
    n = _normal_orientada(cara, uv.X(), uv.Y())[1]
    suma = np.zeros(3)
    for e in _aristas_de(cara):
        if BRep_Tool.Degenerated_s(e) or BRep_Tool.IsClosed_s(e, cara):
            # El polo y la costura de una cara periódica no delimitan su borde real.
            continue
        curva = BRepAdaptor_Curve(e)
        proy = GeomAPI_ProjectPointOnCurve(_pnt(punto), BRep_Tool.Curve_s(e, 0.0, 0.0), curva.FirstParameter(), curva.LastParameter())
        if proy.NbPoints() == 0 or proy.LowerDistance() > 1e-5 * max(1.0, float(np.linalg.norm(punto))):
            continue
        p, t = gp_Pnt(), gp_Vec()
        curva.D1(proy.LowerDistanceParameter(), p, t)
        d = np.cross(n, _unit(_xyz(t), "tangente del borde"))
        d = _unit(d)
        pr = punto + d * 1e-3
        uv_pr = superficie.ValueOfUV(_pnt(pr), 1e-7)
        if BRepClass_FaceClassifier(cara, uv_pr, 1e-7).State() in (TopAbs_IN, TopAbs_ON):
            # Clasificar en UV: la proyección 3D puede caer en el borde recortado y confundir el lado.
            d = -d
        suma += d
    if float(np.linalg.norm(suma)) < 1e-9:
        raise geo.ErrorGeometria("⚠ La sección no toca el borde de la cara.")
    return _unit(suma)


def _auxiliar_tangente(w, cara, delta, sobre_la_superficie=False):
    """Sección auxiliar de una condición «Tangente»: el contorno `w` (sobre el borde de `cara`) corrido `delta` por el plano
    tangente de la cara hacia afuera, para que la superficie siga a la cara. Cada arista se corre por sus puntos
    (rectas: los extremos; curvas: puntos interpolados o su círculo exacto). Con `sobre_la_superficie` (condición «Suave», G2) cada punto
    se proyecta además sobre la superficie que sostiene a la cara, prolongada: dos secciones así (a `delta` y a
    `2 delta`) hacen que la solevación siga la curvatura de la cara, no solo su plano tangente."""
    from OCP.GC import GC_MakeCircle
    from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
    superficie = BRep_Tool.Surface_s(cara) if sobre_la_superficie else None
    nuevas = []
    for e in _aristas_de(w):
        curva = BRepAdaptor_Curve(e)
        a, z = curva.FirstParameter(), curva.LastParameter()
        k = 9 if sobre_la_superficie or curva.GetType() != GeomAbs_Line else 2
        cerrada = BRep_Tool.IsClosed_s(e)
        if cerrada:
            k -= 1                         # la interpolación periódica no repite el primer punto
        pts = []
        for i in range(k):
            q = _xyz(curva.Value(a + (z - a) * i / (k if cerrada else k - 1)))
            p = q + delta * _hacia_afuera_de_la_cara(cara, q)
            if superficie is not None:
                proy = GeomAPI_ProjectPointOnSurf(_pnt(p), superficie)
                if proy.NbPoints() == 0:
                    raise geo.ErrorGeometria("⚠ La cara no llega hasta donde pide «Suave».")
                p = _xyz(proy.NearestPoint())
            pts.append(p)
        if cerrada and isinstance(curva.Curve().Curve(), Geom_Circle):
            circulo = GC_MakeCircle(_pnt(pts[0]), _pnt(pts[k // 4]), _pnt(pts[k // 2]))
            if circulo.IsDone() and all(circulo.Value().Circ().Distance(_pnt(p)) <= _TOL_CANONICA for p in pts):
                # Una sección circular exacta conserva la costura y no ondula como una spline interpolada.
                nuevas.append(BRepBuilderAPI_MakeEdge(circulo.Value()).Edge())
                continue
        if k == 2:
            nuevas.append(BRepBuilderAPI_MakeEdge(_pnt(pts[0]), _pnt(pts[1])).Edge())
        else:
            arreglo = HArray1_gp_Pnt(1, k)
            for i, q in enumerate(pts):
                arreglo.SetValue(i + 1, _pnt(q))
            ip = GeomAPI_Interpolate(arreglo, cerrada, 1e-7)
            ip.Perform()
            if not ip.IsDone():
                raise geo.ErrorGeometria("⚠ No se pudo armar la sección de «Tangente».")
            nuevas.append(BRepBuilderAPI_MakeEdge(ip.Curve()).Edge())
    return ("alambre", _alambre(nuevas))


# B-618: entre dos secciones en planos que se cruzan, la solevación reglada (ThruSections con dos secciones) se mete
# en la tapa; Fusion soleva liso (la superficie sale perpendicular al perfil). Se agregan secciones auxiliares
# perpendiculares, como con la condición «Dirección» a 0°.
_CONDICION_PERPENDICULAR = {"tipo": "direccion", "angulo": 0.0, "peso": 1.0}


def _planos_paralelos(exteriores):
    """True si las dos secciones están en planos paralelos (o no se les puede leer el plano): ahí la solevación reglada
    ya es la de Fusion, un tronco, y no hay que tocarla."""
    try:
        normales = [np.asarray(geo.plano_de_cara(BRepBuilderAPI_MakeFace(w, True).Face()).normal, float)
                    for _t, w in exteriores]
    except Exception:  # sin plano legible (aristas abiertas, alabeadas) queda la solevación de siempre
        return True
    return abs(float(normales[0] @ normales[1])) > 1.0 - 1e-9


def _cruces_de_caras(forma):
    """Autointersecciones que tocan una cara (las de arista sola son uniones tangentes: no cuentan)."""
    n, problemas, _ = rv._autointersecciones_seguras(forma, 1000, 10)
    return None if n is None else sum("cara" in p["mensaje"] for p in problemas)


def _normal_fija_el_final(exteriores):
    """P-181: True si la normal de la tapa del final fija el sentido de su sección auxiliar: `_con_condiciones` la
    orienta hacia el otro perfil, y eso alcanza salvo que sea perpendicular a la cuerda (ahí los dos sentidos son
    posibles). Medido en 15 codos al azar: con la normal orientada, el análisis siempre elegía ese mismo sentido."""
    (_, w0), (_, w1) = exteriores
    cuerda = _unit(_centro_alambre(w0) - _centro_alambre(w1))
    normal = np.asarray(geo.plano_de_cara(BRepBuilderAPI_MakeFace(w1, True).Face()).normal, float)
    return abs(float(cuerda @ normal)) > 0.05   # ~3°: cerca de perpendicular el sentido lo decide el ruido; ahí, el análisis


def _loft_liso(exteriores, solido, reglada, cerrada, version=3):
    """B-618: solevación lisa entre dos secciones en planos que se cruzan. La reglada se mete en la tapa (la superficie
    es tangente al plano de la tapa y la cruza); Fusion soleva liso. Se agregan dos secciones auxiliares perpendiculares
    a los perfiles. P-181: el sentido de la del final lo fija la normal de la tapa orientada hacia el otro perfil, sin
    análisis de autointersecciones (Aceptar igual revisa el paso: `ops_solido._exigir_sin_autointersecciones`); solo si
    esa normal es perpendicular a la cuerda se prueban los dos sentidos y queda el que no se cruza.
    B-855: si un sentido no llegó a contar (frío), no se rechaza por eso: como antes, queda el otro o el de siempre."""
    try:
        fija = _normal_fija_el_final(exteriores)
    except Exception:  # noqa: BLE001 — sin plano o cuerda legible: se decide con el análisis, como antes
        fija = False
    if fija:
        try:
            return _loft(_con_condiciones(exteriores, _CONDICION_PERPENDICULAR, _CONDICION_PERPENDICULAR),
                         solido, reglada, cerrada, _suavizar=False, version=version)
        except geo.ErrorGeometria:
            return None
    for signo in (1.0, -1.0):
        try:
            forma = _loft(_con_condiciones(exteriores, _CONDICION_PERPENDICULAR, _CONDICION_PERPENDICULAR,
                                           signo_fin=signo), solido, reglada, cerrada, _suavizar=False, version=version)
        except geo.ErrorGeometria:
            return None
        if _cruces_de_caras(forma) == 0:
            return forma
    return None


def _con_condiciones(exteriores, inicio, fin, medias=None, signo_fin=1.0):
    """Condiciones de borde (End Conditions) de la primera y la última sección, y «Dirección» en las intermedias
    (`medias`: {posición: condición}). Se agrega, a poca distancia, una sección auxiliar por el lado que corresponda: copia
    corrida y ensanchada o angostada según el ángulo («Dirección») o corrida por el plano tangente de la cara
    («Tangente», `cond["cara"]`) para que la superficie salga con esa dirección. «Suave» (G2) pone dos auxiliares sobre la
    superficie prolongada de la cara (a 0,5 y 1,5 veces la distancia de la tangente), así sigue también su curvatura; con
    otras proporciones la solevación ondula entre las secciones. Es una aproximación: la solevación pasa por las
    secciones auxiliares."""
    exteriores = list(exteriores)
    pedidos = [(0, inicio), (len(exteriores) - 1, fin)] + sorted((int(k), v) for k, v in (medias or {}).items())
    delante, detras = {}, {}                   # secciones auxiliares por posición: después y antes de la sección
    for pos, cond in pedidos:
        if not cond or cond.get("tipo", "libre") == "libre":
            continue
        if not 0 <= pos < len(exteriores):
            raise geo.ErrorGeometria(f"⚠ No hay sección en la posición {pos + 1}.")
        if cond["tipo"] not in ("direccion", "tangente", "suave", "punto_tangente"):
            raise geo.ErrorGeometria(f"Condición de borde desconocida: {cond['tipo']}")
        tipo, w = exteriores[pos]
        if cond["tipo"] == "punto_tangente":         # Point Tangent: cúpula, con las secciones de la superficie
            vecino = exteriores[1] if pos == 0 else exteriores[-2]
            if tipo != "vertice" or pos not in (0, len(exteriores) - 1) or vecino[0] != "alambre":
                raise geo.ErrorGeometria("⚠ «Punto tangente» necesita un perfil punto.")
            from .superficies import _domo, _exigir_peso
            _exigir_peso("punto_tangente", float(cond.get("peso", 1.0)))
            (delante if pos == 0 else detras)[pos] = _domo(_xyz(BRep_Tool.Pnt_s(w)), vecino[1], float(cond.get("peso", 1.0)))
            continue
        if tipo != "alambre":
            raise geo.ErrorGeometria("⚠ La condición de borde necesita un contorno.")
        # P-147d: como Fusion, se mide desde la normal (0 = perpendicular) y da vueltas; acá, desde el plano de la sección
        angulo, peso = (90.0 - float(cond.get("angulo", 0.0))) % 360.0, float(cond.get("peso", 1.0))
        from .superficies import _exigir_peso
        _exigir_peso(cond["tipo"], peso)
        if not 0 < angulo < 180:
            raise geo.ErrorGeometria("El ángulo de despegue va de −90° a 90°.")
        es_extremo = pos in (0, len(exteriores) - 1)
        if cond["tipo"] in ("tangente", "suave") and not es_extremo:
            raise geo.ErrorGeometria(f"⚠ Condición {'Tangente' if cond['tipo'] == 'tangente' else 'Suave'}: solo en los extremos.")
        c = _centro_alambre(w)
        lados = ([(pos + 1, delante)] if pos == 0 else [(pos - 1, detras)] if pos == len(exteriores) - 1
                 else [(pos + 1, delante), (pos - 1, detras)])
        for vecino, destino in lados:
            otro = exteriores[vecino]
            if otro[0] != "alambre":
                raise geo.ErrorGeometria("⚠ La condición de borde necesita un contorno.")
            c2 = _centro_alambre(otro[1])
            delta = peso * 0.15 * float(np.linalg.norm(c2 - c))
            if cond["tipo"] in ("tangente", "suave"):
                cara = cond.get("cara")
                if cara is None:
                    raise geo.ErrorGeometria(f"⚠ Condición {'Tangente' if cond['tipo'] == 'tangente' else 'Suave'}: falta la cara tangente.")
                if cond["tipo"] == "tangente":
                    destino[pos] = [_auxiliar_tangente(w, cara, delta)]
                else:               # G2: dos secciones (a 0,5 y 1,5 pasos) sobre la superficie prolongada de la cara
                    cerca, lejos = (_auxiliar_tangente(w, cara, k * delta, True) for k in (0.5, 1.5))
                    destino[pos] = [cerca, lejos]
                continue
            normal = np.asarray(geo.plano_de_cara(BRepBuilderAPI_MakeFace(w, True).Face()).normal, float)
            if float((c2 - c) @ normal) < 0:
                normal = -normal
            if pos == len(exteriores) - 1:
                normal = normal * signo_fin          # B-618: la normal del final es perpendicular a la cuerda
            destino[pos] = [_auxiliar_direccion(w, normal, delta, angulo,
                                                -1.0 if (not es_extremo and destino is detras) else 1.0)]
    salida = []
    for i, sec in enumerate(exteriores):
        salida += reversed(detras.get(i, []))        # las auxiliares se guardan de la más cercana a la más lejana
        salida.append(sec)
        salida += delante.get(i, [])
    return salida


# Cola de los avisos de reglas que una receta vieja no aplica: al editarla se aplican (`Documento.reemplazar`)
NO_APLICADO = "paso de una versión anterior"


@_sin_mover_la_pared
def solevar(secciones, *, carriles=(), linea_central=None, cerrada=False, solido=True, reglada=False,
            condicion_inicio=None, condicion_fin=None, fusionar_tangentes=False, condiciones_medias=None,
            condicion_exacta=False, avisos=None, version=7, notas=None, avisar_cruces=False):
    """Solevado (Loft) de Fusion [SLD-LOFT-SOLID].

    `condicion_inicio` / `condicion_fin` (End Conditions de la primera y la última sección): {"tipo": "libre"},
    {"tipo": "direccion", "angulo": grados desde la normal de la sección (0 = perpendicular, como Fusion; da vueltas), "peso": 1} o
    {"tipo": "tangente", "cara": TopoDS_Face (la que la superficie sigue; la sección está sobre su borde), "peso": 1}.
    `condiciones_medias`: {posición de una sección intermedia: {"tipo": "direccion", ...}}. Las condiciones se combinan
    con el carril y la línea central (H-91, como la superficie); no con cerrada ni reglada. Con `condicion_exacta`
    Dirección, Tangente y Suave de los extremos fijan la derivada de salida (`superficies._exacta_posible`); sin ella
    (recetas viejas) se aproximan con secciones auxiliares. `fusionar_tangentes` (Tangent Edges › Merge) une
    las caras que quedan tangentes entre sí. Con `avisos` (lista: solo recetas viejas), en vez de fallar o cambiar el
    cuerpo de antes, no hace los agujeros que no se hacían, usa entera la línea central y anota el aviso. `avisar_cruces`
    (paso guardado antes, B-2204): con condición y sin guías, si se autointersecta va a `notas` en vez de fallar.

    secciones: caras (los agujeros se hacen siempre, también con guías y punta; todos los perfiles necesitan la misma
    cantidad), alambres/aristas, o un punto/vértice como primera o última sección. `cerrada` une la última sección con la primera. Con
    `linea_central` se usa MakePipeShell con todas las secciones. Con `carriles` (cualquier cantidad, como Fusion) se comparte
    la construcción de secciones intermedias de la solevación de superficie, conservando las esquinas;
    el sólido se cierra con tapas sobre esas mismas secciones. Los contornos y carriles curvos se aproximan
    por muestras (ver superficies._solevar_con_rieles). Las formas analíticas se recuperan si cumplen la
    tolerancia de _canonizar.
    """
    secs = [_seccion(s) for s in _lista(secciones)]
    if len(secs) < 2:
        raise geo.ErrorGeometria("El solevado necesita al menos dos secciones.")
    if any(s[0] == "vertice" for s in secs[1:-1]):
        raise geo.ErrorGeometria("⚠ El punto solo va al inicio o al final.")
    if cerrada and any(s[0] == "vertice" for s in secs):
        raise geo.ErrorGeometria("⚠ Un solevado cerrado no admite puntos.")
    _exigir_puntos_utiles(secs)
    carriles = _lista(carriles)
    if carriles and linea_central is not None:
        raise geo.ErrorGeometria("⚠ Carriles o línea central, no los dos.")
    exteriores = [(s[0], s[1]) for s in secs]
    cantidades = {len(s[2]) for s in secs if s[0] == "alambre"}
    huecos = solido and any(cantidades)
    if huecos and avisos is not None and (carriles or linea_central is not None or len(cantidades) > 1):
        avisos.append(f"Los agujeros de los perfiles no se hicieron: {NO_APLICADO}.")
        huecos = False              # antes solo se hacían sin guías y con la misma cantidad en todos
    if huecos and len(cantidades) > 1:
        raise geo.ErrorGeometria("Solevado: distinta cantidad de agujeros.")
    if not (carriles or linea_central is not None or cerrada):
        _exigir_ida(exteriores)
    # una receta vieja conserva sus caras (hay pasos que las usan); antes de la 6, con rieles no se unía
    fundir = fusionar_tangentes and avisos is None and (version >= 6 or not carriles)
    # con línea central, solo lo de antes: el barrido del kernel deja la pared unida sin poder vaciarse
    todos = version >= 6 and linea_central is None
    if fundir:
        exteriores = _fundir_tangentes(exteriores, todos)
    condiciones = any(c and c.get("tipo", "libre") != "libre"
                      for c in (condicion_inicio, condicion_fin, *(condiciones_medias or {}).values()))
    if condiciones and cerrada:
        raise geo.ErrorGeometria("Cerrada: sin condición de borde.")      # no tiene perfiles extremos
    if condiciones and reglada:
        raise geo.ErrorGeometria("Tramos rectos: sin condición de borde.")  # un tramo recto no sale con otra dirección
    if reglada and (carriles or linea_central is not None):    # B-1958: la guía ya curva la pared
        if avisos is None:
            raise geo.ErrorGeometria("Tramos rectos: sin rieles ni línea central.")
        avisos.append(f"Tramos rectos no se aplica con rieles ni línea central ({NO_APLICADO}).")
    if cerrada and linea_central is not None:
        raise geo.ErrorGeometria("⚠ Cerrado no va con línea central.")
    from . import superficies as sfc       # H-91: la superficie ya combina las condiciones con rieles y línea central
    exacta = (condicion_exacta and condiciones and not condiciones_medias and linea_central is None
              and sfc._exacta_posible(exteriores, (condicion_inicio, condicion_fin)))
    derivas = []
    if carriles:
        forma = sfc._solevar_con_rieles(exteriores, [_alambre(c) for c in carriles], condicion_inicio, condicion_fin,
                                        condiciones_medias, bool(cerrada), exacta, solido=solido, derivas=derivas,
                                        vieja=avisos is not None, version=version, notas=notas)       # B-2015: la receta vieja, con la forma de antes
    elif linea_central is not None:
        if any(c and c.get("tipo") == "punto_tangente" for c in (condicion_inicio, condicion_fin)):
            raise geo.ErrorGeometria("Punto tangente: sin línea central.")  # las secciones de la cúpula se cruzarían
        if condiciones:
            exteriores = sfc._con_condiciones(exteriores, condicion_inicio, condicion_fin, condiciones_medias)
        from .solidos_crear import _longitud
        espina = _alambre(linea_central)
        try:
            recortada = _linea_hasta_los_perfiles(espina, [(s[0], s[1]) for s in secs])
        except geo.ErrorGeometria:
            if avisos is None:
                raise
            avisos.append(f"La línea central no llega a los perfiles ({NO_APLICADO}): se usó como antes.")
        else:
            if avisos is None:      # una receta vieja la usa entera
                espina = recortada
            elif _longitud(espina) - _longitud(recortada) > 0.01:
                avisos.append(f"La línea central pasa los perfiles ({NO_APLICADO}): se usó entera.")
        cintura = _con_cintura(espina, exteriores) if version >= 6 else None
        if cintura == "recta" and version < 7:
            cintura = None
        forma = _por_linea_central(espina, exteriores, solido, avisos is not None, cintura, version >= 7)
    else:
        forma = (sfc._solevar_coaxial(exteriores, condicion_inicio, condicion_fin, condiciones_medias, solido, avisos is None,
                                      version, notas)
                 if condicion_exacta and not (cerrada or reglada) and not any(s[2] for s in secs if s[0] == "alambre")
                 else None)
        if forma is None and condiciones:
            forma = sfc._cupula(secs, condicion_inicio, condicion_fin, solido)
        if forma is None and exacta:
            forma = sfc._solevar_con_rieles(exteriores, [], condicion_inicio, condicion_fin, None, False, True,
                                            solido=solido, version=version, notas=notas)
        if forma is None:
            if condiciones:         # receta vieja (sin `condicion_exacta`) o perfiles que no se emparejan: auxiliares
                exteriores = _con_condiciones(exteriores, condicion_inicio, condicion_fin, condiciones_medias)
            elif (solido and not reglada and len(exteriores) == 2
                  and all(t == "alambre" for t, _ in exteriores) and not _planos_paralelos(exteriores)):
                forma = _loft_liso(exteriores, solido, reglada, cerrada, version)
            if forma is None:
                # B-243: la condición exige 0,1 %; si el loft anterior ya se pliega no se reemplaza por uno que lo oculte.
                forma = _loft(exteriores, solido, reglada, cerrada,
                              _tolerancia_volumen=0.001 if condiciones and len(secs) == 2 else None,
                              _revisar_anterior=condiciones, version=version)
    if notas is not None and not (reglada or carriles or linea_central is not None) and _estrangulada(forma, exteriores):
        notas.append(ANGOSTADA)
    # B-1956: si el kernel no lo cerró periódico queda un quiebre en el primer perfil; solo entonces se rehace (y sus agujeros).
    periodica = (avisos is None and cerrada and not (reglada or carriles) and len(secs) > 2
                 and not (solido and geo.sin_volumen(forma)) and _anillo_quebrado(forma, exteriores))
    if periodica:
        forma = sfc._solevar_con_rieles(exteriores, [], cerrada=True, solido=solido, version=version, notas=notas)
    cadenas = _cadenas_de_huecos(secs) if huecos else []
    if avisos is not None and huecos and _agujeros_de_otra_forma(secs, cadenas):
        avisos.append("Los agujeros se hacen distinto que en la versión anterior: la pieza cambió.")
    pared = _por_linea_central(espina, exteriores, False, cintura=cintura, revisar=version >= 7) if cadenas and linea_central is not None else None
    # B-2018 (desde la versión 4: lo guardado antes sigue abriendo). Con punta la pared llega a cero a propósito.
    lisas = (_sin_tapas(forma, () if cerrada else (exteriores[0][1], exteriores[-1][1]))
             if cadenas and carriles and version >= 4 and all(s[0] == "alambre" for s in secs) else None)
    for cadena in cadenas:
        if fundir:
            cadena = _fundir_tangentes(cadena, todos)
        if carriles:        # los rieles tocan el exterior: el agujero acompaña su corrimiento
            hueco = sfc._solevar_con_rieles(cadena, [], cerrada=bool(cerrada), solido=True, arrastre=derivas[0], notas=notas,
                                            version=version if version >= 6 else 3)
        elif linea_central is not None:     # sin avisos: una receta vieja no hace agujeros con línea central
            hueco = _por_linea_central(espina, cadena, True, cintura=cintura, revisar=version >= 7)
            lado = _por_linea_central(espina, cadena, False, cintura=cintura, revisar=version >= 7)
            if _se_cruzan(pared, lado):
                raise geo.ErrorGeometria("Con esa línea central la pared se abre.")
            # B-1993: sin cortarse puede quedar finísima (4 → 0,29 mm). Con punta llega a cero a propósito.
            if (notas is not None and ANGOSTADA_POR_LINEA not in notas and all(s[0] == "alambre" for s in secs)
                    and _separacion(pared, lado) < 0.5 * min(_separacion(s[1], h) for s in secs for h in s[2])):
                notas.append(ANGOSTADA_POR_LINEA)
        elif periodica:
            hueco = sfc._solevar_con_rieles(cadena, [], cerrada=True, solido=True, version=version, notas=notas)
        else:
            hueco = _loft(cadena, True, reglada, cerrada, version=version)
        antes, forma = forma, geo.booleano(forma, hueco, "cortar")
        # El agujero que asoma quita menos que su volumen y deja la pared abierta (OCC la da por válida).
        # shortcut: por volumen no ve una rendija que quite menos de 5e-5 del agujero (el ruido medido llega a 2e-5)
        if carriles:
            tope = geo.volumen_exacto(antes) - (1 - 5e-5) * geo.volumen_exacto(hueco)
            if geo.volumen_exacto(forma) > tope:
                # B-2507: con la pared en 0 mm exactos, según el procesador el kernel devuelve la pieza sin cortar. Con
                # tolerancia difusa corta; `pegar` no sirve: daba por bueno un agujero que asoma.
                forma = geo._booleana(antes, hueco, "cortar", fuzzy=1e-6)
                if geo.volumen_exacto(forma) > tope:
                    raise geo.ErrorGeometria("Los rieles abren la pared por el agujero.")
        # el agujero solo acompaña el corrimiento promedio: con rieles opuestos la pared llega a cero sin asomar
        if lisas is not None and _separacion(lisas, _sin_tapas(hueco, () if cerrada else (cadena[0][1], cadena[-1][1]))) < 0.01:
            raise geo.ErrorGeometria("Los rieles dejan la pared en cero.")
    forma = _canonizar(forma)
    if fusionar_tangentes:
        forma = geo.unificar_caras(forma)
    forma = _validar(forma, "Solevado")
    # B-243: un peso alto en la condición de borde pliega la pared sobre sí misma; es_valida no lo ve y Fusion lo rechaza.
    # H-91: con carril o línea central la B-spline es densa y el análisis agota los 10 s sin contar nada; ahí revisa el
    # paso (`ops_solido._exigir_sin_autointersecciones`, B-462).
    # B-855: si el conteo no llega (frío), no se rechaza (una operación que hoy anda no puede fallar porque la compuerta
    # no llegó a contar): el paso deja su aviso de siempre en `ops_solido._exigir_sin_autointersecciones`.
    guiada = bool(carriles) or linea_central is not None
    if condiciones and solido and not guiada and rv._autointersecciones_seguras(forma, 0, 10)[0]:
        if not avisar_cruces:
            raise geo.ErrorGeometria("Solevado: el sólido se autointersecta.")
        notas.append("La solevación se autointerseca.")     # el mismo texto que el control del paso, que no lo repite
    return forma


def _sin_tapas(solido, puntas):
    """Las caras de `solido` menos las tapas: las planas que pasan por el centro de un alambre de `puntas`."""
    centros = [gp_Pnt(*_centro_alambre(w)) for w in puntas]

    def tapa(cara):
        s = BRepAdaptor_Surface(cara)
        return s.GetType() == GeomAbs_Plane and any(s.Plane().Distance(c) < 1e-4 for c in centros)

    return geo.compuesto([c for c in geo.caras(solido) if not tapa(c)])


def _separacion(a, b):
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape
    medida = BRepExtrema_DistShapeShape(a, b)
    return medida.Value() if medida.IsDone() else math.inf      # sin medida no se rechaza


def _fundir_tangentes(perfiles, todos=True):
    """B-1959 (Fusion › Aristas tangentes › Fusionar): cada tramo de aristas tangentes pasa a ser una sola arista y sale
    una cara por tramo y no una por arista; una esquina en cualquier perfil corta el tramo en todos. Perfiles
    proporcionales: la misma curva (a 1e-5 mm). Si no lo son, cada arista ocupa el mismo trozo en todos, así los puntos se
    emparejan como sin fusionar (`_curva_pareja`). Sin `todos` (recetas viejas, línea central), solo los proporcionales.
    Solo con la misma cantidad de aristas en cada perfil (con distinta, unir corría la pared hasta 2 %)."""
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeWire
    from OCP.BRepFill import BRepFill_CompatibleWires
    from OCP.collections import Sequence_TopoDS_Shape
    from OCP.GeomAbs import GeomAbs_C1
    from OCP.GeomConvert import GeomConvert_ApproxCurve, GeomConvert_CompCurveToBSplineCurve

    from .solidos_crear import _longitud
    from .superficies import _tangente_de
    alambres = [f for t, f in perfiles if t == "alambre"]
    cantidades = {len(_aristas_de(w)) for w in alambres}
    if len(alambres) < 2 or len(cantidades) != 1 or min(cantidades) < 2 or not all(_es_cerrado(w) for w in alambres):
        return perfiles
    secuencia = Sequence_TopoDS_Shape()
    for w in alambres:
        secuencia.Append(w)
    alineados = BRepFill_CompatibleWires(secuencia)     # mismo arranque y sentido en todos
    alineados.Perform()
    if not alineados.IsDone():
        return perfiles
    aristas = [_aristas_de(alineados.Shape().Value(i + 1)) for i in range(len(alambres))]
    n = min(cantidades)
    if any(len(a) != n for a in aristas):
        return perfiles
    esquinas = [i for i in range(n) if any(
        float(_tangente_de(a[i - 1], True) @ _tangente_de(a[i], False)) < math.cos(math.radians(0.1)) for a in aristas)]
    medidas = np.array([[_longitud(e) for e in a] for a in aristas])
    fracciones = medidas / medidas.sum(axis=1, keepdims=True)
    proporcional = np.ptp(fracciones, axis=0).max() <= 1e-4
    if len(esquinas) == n or not (todos or proporcional):
        return perfiles
    inicios = esquinas or [0]
    largos = [(inicios[(k + 1) % len(inicios)] - i) % n or n for k, i in enumerate(inicios)]

    def unida(lista):
        junta = None
        for e in lista:
            curva = _bspline_de_arista(e)
            if junta is None:
                junta = GeomConvert_CompCurveToBSplineCurve(curva)
            elif not junta.Add(curva, 1e-4, True):
                raise geo.ErrorGeometria("No se pudo fusionar. Probá Mantener.")
        curva = junta.BSplineCurve()
        if len(lista) > 1:      # la junta exacta es racional con nudos C0 y el Vaciado la rechaza: se ajusta una suave
            ajuste = GeomConvert_ApproxCurve(curva, 1e-6, GeomAbs_C1, 200, 5)
            if not (ajuste.HasResult() and ajuste.MaxError() <= 1e-5):
                raise geo.ErrorGeometria("No se pudo fusionar. Probá Mantener.")
            curva = ajuste.Curve()
        return BRepBuilderAPI_MakeEdge(curva).Edge()

    nuevos = []
    try:
        for a, medida in zip(aristas, medidas, strict=True):
            hacer = BRepBuilderAPI_MakeWire()
            for i, largo in zip(inicios, largos, strict=True):
                tramo = [(i + j) % n for j in range(largo)]
                if proporcional or largo == 1:
                    hacer.Add(unida([a[j] for j in tramo]))
                    continue
                junta = _curva_pareja([a[j] for j in tramo], medida[tramo], fracciones.mean(axis=0)[tramo], not esquinas)
                if junta is None:
                    return perfiles
                hacer.Add(junta)
            nuevos.append(hacer.Wire())
    except geo.ErrorGeometria:
        if not todos:           # receta vieja o línea central: el error de siempre
            raise
        return perfiles         # no se pudo unir: quedan las caras sueltas, como «Mantener»
    siguiente = iter(nuevos)
    return [(t, next(siguiente) if t == "alambre" else f) for t, f in perfiles]


def _curva_pareja(aristas, largos, partes, vuelta, tol=1e-4):
    """Una arista B-spline C1 por `aristas` (tangentes entre sí) en la que la arista `j` ocupa `partes[j]` del parámetro,
    lo mismo en todos los perfiles que se emparejan. En cada unión la velocidad es la media armónica de las dos (con
    `vuelta`, también en el arranque): sin eso la junta queda C0 y el Vaciado la rechaza. None si no llega a `tol`."""
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeWire
    from OCP.collections import Array1_double, Array1_gp_Pnt, Array1_int
    from OCP.Geom import Geom_BSplineCurve
    from scipy.interpolate import CubicHermiteSpline

    alambres = [BRepBuilderAPI_MakeWire(e).Wire() for e in aristas]
    n = len(alambres)
    media = largos / partes                                     # velocidad pareja de cada arista
    antes = np.roll(media, 1)
    en_union = 2.0 * antes * media / (antes + media)
    velocidad = np.r_[en_union, en_union[0]]
    if not vuelta:
        velocidad[0], velocidad[-1] = media[0], media[-1]
    puntas = [(_punto_en(w, 0.0), _punto_en(w, 1.0)) for w in alambres]
    tangentes = [puntas[0][0][1], *(_unit(puntas[j - 1][1][1] + puntas[j][0][1], "el perfil") for j in range(1, n)), puntas[-1][1][1]]
    if vuelta:
        tangentes[0] = tangentes[-1] = _unit(puntas[-1][1][1] + puntas[0][0][1], "el perfil")

    nudos, polos = [0.0], [puntas[0][0][0]]
    for j, (w, largo, parte) in enumerate(zip(alambres, largos, partes, strict=True)):
        avance = CubicHermiteSpline([0.0, 1.0], [0.0, largo], [velocidad[j] * parte, velocidad[j + 1] * parte])
        # los menos nudos que alcancen: con 16 por arista el Vaciado de la pared tardaba hasta 50 s
        desde = 0 if BRepAdaptor_Curve(aristas[j]).GetType() == GeomAbs_Line else 2
        for trozos in (1, 2, 4, 8, 16, 32, 64, 128)[desde:]:
            t = np.linspace(0.0, 1.0, trozos + 1)
            puntos = [_punto_en(w, avance(x) / largo) for x in t]
            derivadas = [tg * float(avance(x, 1)) / parte for (_p, tg), x in zip(puntos, t, strict=True)]
            derivadas[0], derivadas[-1] = tangentes[j] * velocidad[j], tangentes[j + 1] * velocidad[j + 1]
            paso = parte / trozos
            suyos = [[puntos[i][0] + derivadas[i] * paso / 3, puntos[i + 1][0] - derivadas[i + 1] * paso / 3] for i in range(trozos)]
            error = max(float(np.linalg.norm((1 - x) ** 3 * puntos[i][0] + 3 * (1 - x) ** 2 * x * a + 3 * (1 - x) * x**2 * b
                                             + x**3 * puntos[i + 1][0] - _punto_en(w, avance(t[i] + x / trozos) / largo)[0]))
                        for i, (a, b) in enumerate(suyos) for x in (0.25, 0.5, 0.75))
            if error <= tol:
                break
        else:
            return None
        polos += [q for par in suyos for q in par]
        nudos += [nudos[-1] + paso * (i + 1) for i in range(trozos)]
    polos.append(puntas[-1][1][0])
    arreglo, donde, veces = Array1_gp_Pnt(1, len(polos)), Array1_double(1, len(nudos)), Array1_int(1, len(nudos))
    for i, q in enumerate(polos):
        arreglo.SetValue(i + 1, _pnt(q))
    for i, u in enumerate(nudos):
        donde.SetValue(i + 1, float(u))
        veces.SetValue(i + 1, 4 if i in (0, len(nudos) - 1) else 2)
    return BRepBuilderAPI_MakeEdge(Geom_BSplineCurve(arreglo, donde, veces, 3)).Edge()


def _bspline_de_arista(e):
    """La arista como B-spline, recortada a su tramo y en el sentido en que se recorre."""
    from OCP.Geom import Geom_TrimmedCurve
    from OCP.GeomConvert import GeomConvert
    from OCP.TopAbs import TopAbs_REVERSED
    desde, hasta = BRep_Tool.Range_s(e)
    curva = GeomConvert.CurveToBSplineCurve_s(Geom_TrimmedCurve(BRep_Tool.Curve_s(e, 0.0, 1.0), desde, hasta))
    if e.Orientation() == TopAbs_REVERSED:
        curva.Reverse()
    return curva


def _lugar_en_la_linea(puntos, tipo, f):
    """Índice (con decimales) de `puntos` de la línea central donde va el perfil: donde su plano la cruza, y si es un punto
    o no tiene plano, su proyección. None si la línea no llega."""
    from .desfase_aristas import plano_de_aristas
    centro = _xyz(BRep_Tool.Pnt_s(f)) if tipo == "vertice" else _centro_alambre(f)
    try:
        plano = None if tipo == "vertice" else plano_de_aristas(geo._aristas_unicas(f))
    except geo.ErrorGeometria:
        plano = None                               # perfil alabeado o recto
    if plano is None:
        i = int(np.argmin(np.linalg.norm(puntos - centro, axis=1)))
        corta = i in (0, len(puntos) - 1) and float((centro - puntos[i]) @ _unit(
            puntos[i] - puntos[1 if i == 0 else -2], "tangente de la línea central")) > 0.01
        return None if corta else i
    pasos = np.arange(len(puntos))
    d = (puntos - plano.origen) @ plano.normal
    cruces = list(pasos[np.abs(d) <= 0.01])
    cruces += [i + d[i] / (d[i] - d[i + 1]) for i in np.nonzero(d[:-1] * d[1:] < 0)[0]]
    if not cruces:
        return None
    lugares = np.column_stack([np.interp(cruces, pasos, puntos[:, c]) for c in range(3)])
    return cruces[int(np.argmin(np.linalg.norm(lugares - centro, axis=1)))]


def _linea_hasta_los_perfiles(espina, perfiles):
    """B-1954: la línea central guía, no alarga: se usa el tramo entre los perfiles, como Fusion. Cada perfil la cruza con
    su plano; un punto, o un perfil sin plano, se proyecta sobre ella."""
    from .superficies import _muestras
    if _es_cerrado(espina):
        return espina
    puntos = _muestras(espina, 1441)
    hallados = []
    for tipo, f in perfiles:
        lugar = _lugar_en_la_linea(puntos, tipo, f)
        if lugar is None:
            raise geo.ErrorGeometria("La línea central no llega a los perfiles.")
        hallados.append(lugar / (len(puntos) - 1))
    desde, hasta = min(hallados), max(hallados)
    if hasta - desde <= 1e-6:                          # codo corto: el plano solo lo cruza en la otra rama
        raise geo.ErrorGeometria("La línea central no llega a los perfiles.")
    return _recortar_alambre(espina, hasta, desde if desde > 1e-9 else 0.0)


def _anillo_quebrado(forma, perfiles):
    """B-1956: ¿es un anillo (centros que no están en línea: ida y vuelta no lo es) y el kernel lo dejó quebrado?"""
    centros = np.array([_centro_alambre(f) for _t, f in perfiles])
    valores = np.linalg.svd(centros - centros.mean(axis=0), compute_uv=False)
    return bool(len(valores) > 1 and valores[1] > 1e-6 * max(valores[0], 1.0)) and _quiebra(forma)


def _quiebra(forma, grados=5.0):
    """¿Alguna cara se junta consigo misma con un quiebre? Así sale el cerrado que el kernel no armó periódico."""
    for cara in geo.caras(forma):
        superficie = BRep_Tool.Surface_s(cara)
        u0, u1, v0, v1 = BRepTools.UVBounds_s(cara)
        for k in range(8):
            u, v = u0 + (k + 0.5) / 8 * (u1 - u0), v0 + (k + 0.5) / 8 * (v1 - v0)
            for orillas in (((u0, v), (u1, v)), ((u, v0), (u, v1))):
                puntos, normales = [], []
                for a, b in orillas:
                    p, du, dv = gp_Pnt(), gp_Vec(), gp_Vec()
                    superficie.D1(a, b, p, du, dv)
                    puntos.append(p)
                    normales.append(du.Crossed(dv))
                if (puntos[0].Distance(puntos[1]) < 1e-3 and min(n.Magnitude() for n in normales) > 1e-9
                        and normales[0].Angle(normales[1]) > math.radians(grados)):
                    return True
    return False


class _Retorcida(geo.ErrorGeometria):
    """La mezcla de secciones saldría retorcida: es un error, no se cae al barrido del kernel (que la cruza)."""


# B-478: cuánto se acerca la sección a la del extremo a 0, 1/4, 1/2, 3/4 y todo el camino desde el perfil del medio.
# Ajustada a Fusion con r10-r6-r10 y guía curva (2026-12-24): 9175,61 mm³ y siete secciones a menos de 1 %.
_LEY_CINTURA = (0.0, 0.071, 0.404, 0.786, 1.0)


def _con_cintura(espina, perfiles):
    """¿Tres perfiles cerrados y el del medio más chico que los otros dos? Devuelve "curva" (B-478) o "recta" (B-2286) según
    la línea central, los dos casos medidos en Fusion; con otra forma, None y queda lo de siempre."""
    from .superficies import _area_contorno, _muestras
    if len(perfiles) != 3 or not all(t == "alambre" and _es_cerrado(f) for t, f in perfiles) or _es_cerrado(espina):
        return None
    areas = [_area_contorno(_muestras(f, 181)[:-1]) for _t, f in perfiles]
    if areas[1] >= min(areas[0], areas[2]) * (1.0 - 1e-6):
        return None
    puntos = _muestras(espina, 61)
    cuerda = puntos[-1] - puntos[0]
    cuerda /= max(float(np.linalg.norm(cuerda)), 1e-12)
    lejos = (puntos - puntos[0]) - np.outer((puntos - puntos[0]) @ cuerda, cuerda)
    return "curva" if float(np.linalg.norm(lejos, axis=1).max()) > 0.01 else "recta"


def _secciones_giradas(espina, perfiles, por_tramo=16, cintura=None):
    """B-1960: cuando las tangentes de la línea central en dos perfiles seguidos difieren más de 90°, el barrido del
    kernel da vuelta uno (compara los perfiles entre sí y no contra la línea) y la pared se cruza. Devuelve secciones a lo
    largo de la línea, cada una el promedio de los dos perfiles llevados hasta ahí con el marco de la línea (como el
    barrido), para solevarlas; None si el kernel no invierte nada. Con `cintura` se arman siempre y la mezcla no es pareja:
    "curva" sigue `_LEY_CINTURA` (B-478) y "recta" hace que el área siga una spline natural por los tres perfiles (B-2286,
    Fusion: r10-r6-r10 → 7543,67 mm³; esta ley da 7539,8)."""
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeWire
    from OCP.BRepFill import BRepFill_CompatibleWires
    from OCP.collections import Sequence_TopoDS_Shape
    from OCP.Geom import Geom_BSplineCurve
    from OCP.GeomFill import GeomFill_Profiler
    from OCP.OCP.collections import Array1_double, Array1_gp_Pnt, Array1_int
    from OCP.TopoDS import TopoDS

    from scipy.interpolate import CubicSpline, PchipInterpolator

    from .superficies import _area_contorno, _muestras
    if len(perfiles) < 2 or not all(t == "alambre" and _es_cerrado(f) for t, f in perfiles):
        return None
    puntos = _muestras(TopoDS.Wire(espina), 361)     # alcanza para el giro; 1441 sumaba 0,1 s a toda línea central
    lugares = [_lugar_en_la_linea(puntos, t, f) for t, f in perfiles]
    if any(v is None for v in lugares):
        return None
    lugares = [int(round(float(v))) for v in lugares]
    pasos = np.diff(lugares)
    if not (np.all(pasos > 0) or np.all(pasos < 0)):
        return None
    tangentes = np.gradient(puntos, axis=0, edge_order=2)
    tangentes /= np.linalg.norm(tangentes, axis=1, keepdims=True)
    marcos = [np.eye(3)]        # giro mínimo desde el arranque (doble reflexión)
    for i in range(len(puntos) - 1):
        cuerda = puntos[i + 1] - puntos[i]
        uno = np.eye(3) - 2.0 * np.outer(cuerda, cuerda) / (cuerda @ cuerda)
        resto = tangentes[i + 1] - uno @ tangentes[i]
        marcos.append((np.eye(3) - 2.0 * np.outer(resto, resto) / (resto @ resto)) @ uno @ marcos[i])

    def giro(f, lugar):     # para dónde gira el contorno, en el marco del arranque
        return _arranque_y_sentido(f)[1] @ marcos[lugar]

    sentidos = [giro(f, k) for (_t, f), k in zip(perfiles, lugares, strict=True)]
    if not cintura and not any(a @ b < 0 < (a @ tangentes[0]) * (b @ tangentes[0]) for a, b in zip(sentidos, sentidos[1:], strict=False)):
        return None

    secuencia = Sequence_TopoDS_Shape()
    for _t, f in perfiles:
        secuencia.Append(f)
    alineados = BRepFill_CompatibleWires(secuencia)     # la misma cantidad de aristas y arranques enfrentados
    alineados.Perform()
    if not alineados.IsDone():
        return None
    contornos = [[_bspline_de_arista(e) for e in _aristas_de(alineados.Shape().Value(i + 1))]
                 for i in range(len(perfiles))]
    n = len(contornos[0])
    if any(len(c) != n for c in contornos):
        return None

    def de_frente(i):
        """Puntos de cada arista del perfil `i` como se ven con su plano mirando de frente a la línea (giro mínimo), con el
        centro en cero. Sin esto el perfil del otro extremo llega inclinado y «la esquina más cercana» es la de al lado."""
        normal = giro(alineados.Shape().Value(i + 1), lugares[i])
        normal /= math.copysign(float(np.linalg.norm(normal)), float(normal @ tangentes[0]))
        suma = normal + tangentes[0]
        rotar = np.eye(3) + 2.0 * np.outer(tangentes[0], normal) - np.outer(suma, suma) / (1.0 + normal @ tangentes[0])
        q = np.array([[_xyz(c.Value(t)) for t in np.linspace(c.FirstParameter(), c.LastParameter(), 12, endpoint=False)]
                      for c in contornos[i]])
        q = (q - puntos[lugares[i]]) @ marcos[lugares[i]] @ rotar.T
        return q - q.mean(axis=(0, 1))

    def area(q):            # con signo, mirando por la línea
        q = q.reshape(-1, 3)
        return float(np.cross(q, np.roll(q, -1, axis=0)).sum(axis=0) @ tangentes[0]) / 2.0

    primero = None
    for i, contorno in enumerate(contornos):
        sentido = giro(alineados.Shape().Value(i + 1), lugares[i]) @ tangentes[0]
        if primero is None:
            primero, antes = sentido, de_frente(i)
            continue
        if sentido * primero < 0:       # el kernel lo había dado vuelta
            for curva in contorno:
                curva.Reverse()
            contorno.reverse()
        aqui = de_frente(i)
        k = min(range(n), key=lambda k: np.linalg.norm(antes - np.roll(aqui, -k, axis=0), axis=2).sum())
        contornos[i] = contorno[k:] + contorno[:k]
        aqui = np.roll(aqui, -k, axis=0)
        # red (B-2013): retorcida, la sección del medio se angosta (a 90° queda en la mitad)
        lados = math.sqrt(abs(area(antes))) + math.sqrt(abs(area(aqui)))
        if area((antes + aqui) / 2.0) * math.copysign(1.0, area(antes)) < 0.7 * (lados / 2.0) ** 2:
            raise _Retorcida("⚠ La pieza sale retorcida: usá una línea central menos curva.")
        antes = aqui

    aristas = []        # por arista: (grado, nudos, multiplicidades, [(polos locales, pesos) de cada perfil])
    for j in range(n):
        juntas = GeomFill_Profiler()
        for contorno in contornos:
            contorno[j].SetNotPeriodic()
            juntas.AddCurve(contorno[j])
        juntas.Perform(1e-9)
        polos, pesos = Array1_gp_Pnt(1, juntas.NbPoles()), Array1_double(1, juntas.NbPoles())
        nudos, veces = Array1_double(1, juntas.NbKnots()), Array1_int(1, juntas.NbKnots())
        juntas.KnotsAndMults(nudos, veces)
        datos = []
        for i, lugar in enumerate(lugares):
            juntas.Poles(i + 1, polos)
            juntas.Weights(i + 1, pesos)
            local = (np.array([_xyz(polos.Value(m + 1)) for m in range(polos.Length())]) - puntos[lugar]) @ marcos[lugar]
            datos.append((local, np.array([pesos.Value(m + 1) for m in range(pesos.Length())])))
        aristas.append((juntas.Degree(), nudos, veces, datos))

    ley = PchipInterpolator(np.linspace(0.0, 1.0, len(_LEY_CINTURA)), _LEY_CINTURA) if cintura == "curva" else None
    if cintura == "recta":
        areas = [_area_contorno(_muestras(f, 181)[:-1]) for _t, f in perfiles]
        largo = [abs(k - lugares[0]) for k in lugares]
        area_en = CubicSpline(largo, areas, bc_type="natural")
        if area_en(np.linspace(0.0, largo[-1], 101)).min() < 0.5 * min(areas):
            return None             # muy desparejo: la spline estrangula la pieza; queda lo de siempre
        lados = np.sqrt(areas)
        for i, salto in enumerate(np.diff(lados)):
            if abs(salto) < 1e-6 * lados[i]:
                return None         # dos vecinos iguales: no hay mezcla que siga la ley (p. ej. un agujero parejo)
            partes = (np.sqrt(area_en(np.linspace(largo[i], largo[i + 1], 33))) - lados[i]) / salto
            if np.abs(partes - 0.5).max() > 1.0:
                return None         # vecinos casi iguales: la mezcla se saldría de los dos perfiles

    def seccion(tramo, parte, lugar):
        if ley is not None:     # la distancia se cuenta desde el perfil del medio
            parte = float(ley(parte)) if tramo else 1.0 - float(ley(1.0 - parte))
        elif cintura == "recta":    # perfiles semejantes: el lado crece como la raíz del área
            desde, hasta = math.sqrt(areas[tramo]), math.sqrt(areas[tramo + 1])
            parte = (math.sqrt(float(area_en(abs(lugar - lugares[0])))) - desde) / (hasta - desde)
        alambre = BRepBuilderAPI_MakeWire()
        for grado, nudos, veces, datos in aristas:
            (p0, w0), (p1, w1) = datos[tramo], datos[tramo + 1]
            w = (1.0 - parte) * w0 + parte * w1
            p = (1.0 - parte) * p0 + parte * p1     # los polos tal cual: las puntas de dos aristas vecinas siguen juntas
            p = p @ marcos[lugar].T + puntos[lugar]
            polos, pesos = Array1_gp_Pnt(1, len(p)), Array1_double(1, len(p))
            for m, punto in enumerate(p):
                polos.SetValue(m + 1, _pnt(punto))
                pesos.SetValue(m + 1, float(w[m]))
            alambre.Add(BRepBuilderAPI_MakeEdge(Geom_BSplineCurve(polos, pesos, nudos, veces, grado)).Edge())
        # ThruSections sin revisar compatibilidad se cae (segfault) con un contorno abierto o con otra cantidad de aristas
        if not (alambre.IsDone() and len(_aristas_de(alambre.Wire())) == n and _es_cerrado(alambre.Wire())):
            raise geo.ErrorGeometria("⚠ No se pudo solevar con esa línea central.")
        return ("alambre", alambre.Wire())

    salida = []
    for tramo, (a, b) in enumerate(zip(lugares, lugares[1:], strict=False)):
        cortes = np.unique(np.linspace(a, b, por_tramo + 1).round().astype(int))[::1 if b > a else -1]
        salida += [seccion(tramo, (k - a) / (b - a), k) for k in cortes[:-1]]
    return salida + [seccion(len(lugares) - 2, 1.0, lugares[-1])]


def _por_linea_central(espina, perfiles, solido, vieja=False, cintura=None, revisar=False):
    # shortcut: entre perfiles intermedios la mezcla es recta (quiebre suave); una receta vieja queda como estaba
    if not vieja:
        try:
            giradas = _secciones_giradas(espina, perfiles, cintura=cintura)
            if giradas is not None:
                forma = _loft_directo(giradas, solido, False, False, False)
                if not (revisar and len(perfiles) > 2 and not cintura and rv._autointersecciones_seguras(forma, 0, 10)[0]):
                    return forma
                # B-2287: con perfiles intermedios la mezcla puede cruzarse donde el barrido del kernel no
                # shortcut: la previa no cuenta cruces (B-644) y puede mostrar la mezcla cruzada; Aceptar usa el barrido
                otra = _por_linea_central(espina, perfiles, solido, vieja=True)
                return forma if rv._autointersecciones_seguras(otra, 0, 10)[0] else otra
        except _Retorcida:
            raise
        except Exception:  # noqa: BLE001 — si algo falla sigue el barrido del kernel, como antes
            pass
    ps = BRepOffsetAPI_MakePipeShell(espina)
    ps.SetMode(False)
    for _t, f in perfiles:
        ps.Add(f, False, False)
    try:
        ps.Build()
        hecho = ps.IsDone()
    except Exception:  # noqa: BLE001 — OCC lanza Standard_ConstructionError en los casos que no resuelve
        hecho = False
    if not hecho:
        raise geo.ErrorGeometria("⚠ No se pudo solevar con esa línea central.")
    if solido:
        ps.MakeSolid()
    return ps.Shape()


def _cadenas_de_huecos(secs):
    """Una cadena de secciones por agujero. Cada agujero va con su par, sin repetir (el reparto de menor recorrido, medido
    desde el centro de su perfil); un punto de extremo cierra todas las cadenas."""
    from scipy.optimize import linear_sum_assignment
    perfiles = [s for s in secs if s[0] == "alambre"]
    cadenas = [[("alambre", h)] for h in perfiles[0][2]]
    for anterior, siguiente in zip(perfiles, perfiles[1:], strict=False):
        desde = [_centro_alambre(c[-1][1]) - _centro_alambre(anterior[1]) for c in cadenas]
        hasta = [_centro_alambre(h) - _centro_alambre(siguiente[1]) for h in siguiente[2]]
        for i, j in zip(*linear_sum_assignment([[np.linalg.norm(a - b) for b in hasta] for a in desde]), strict=True):
            cadenas[i].append(("alambre", siguiente[2][j]))
    antes = [secs[0]] if secs[0][0] == "vertice" else []
    despues = [secs[-1]] if secs[-1][0] == "vertice" else []
    return [antes + c + despues for c in cadenas]


def _se_cruzan(pared, otra):
    """SOLIDO-29: ¿dos paredes (sin tapas) se cortan? Juntarse en una punta no cuenta: no deja arista."""
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Section
    from OCP.TopAbs import TopAbs_EDGE
    corte = BRepAlgoAPI_Section(pared, otra)
    corte.Build()
    return corte.IsDone() and any(True for _ in geo._explorar(corte.Shape(), TopAbs_EDGE))


def _agujeros_de_otra_forma(secs, cadenas):
    """Antes cada agujero iba al más cercano del perfil siguiente, aunque dos fueran al mismo, y no llegaban a la
    punta: ¿la pieza que se guardó así tenía otras cadenas?"""
    if any(s[0] == "vertice" for s in secs):
        return True
    for cadena in cadenas:
        for i, (_t, elegido) in enumerate(cadena[1:], 1):
            centro = _centro_alambre(cadena[i - 1][1])
            if min(secs[i][2], key=lambda w: np.linalg.norm(_centro_alambre(w) - centro)) is not elegido:
                return True
    return False


def _exigir_puntos_utiles(secs):
    """B-451: un punto como sección solo sirve con un perfil y fuera de su plano. Dos puntos solos, o el centro del
    círculo tomado como punto en el plano del perfil (Fusion también lo elige con el clic cerca del centro), dan un
    solevado plano o un «el kernel no pudo»: se dice qué pasa."""
    from .desfase_aristas import plano_de_aristas
    if all(t == "vertice" for t, *_ in secs):
        raise geo.ErrorGeometria("Solevado: elegí al menos un perfil.")
    if len(secs) != 2:  # con secciones intermedias el conjunto no es plano aunque el punto toque el plano del vecino
        return
    for i in (0, 1):
        if secs[i][0] != "vertice":
            continue
        vecino = secs[1][1] if i == 0 else secs[-2][1]
        if secs[1 if i == 0 else -2][0] == "vertice":
            continue
        try:
            plano = plano_de_aristas(geo._aristas_unicas(vecino))
        except geo.ErrorGeometria:
            continue                                   # perfil alabeado o recto: no hay plano contra el que comparar
        d = float(np.dot(_xyz(BRep_Tool.Pnt_s(secs[i][1])) - plano.origen, plano.normal))
        if abs(d) < 1e-6:
            raise geo.ErrorGeometria("Solevado: punto en el plano del perfil.")


def _exigir_ida(secciones):
    """B-416: secciones que van y vuelven (un centro queda detrás del anterior en el camino de la primera a la última,
    como n, p, m en el antebrazo) pliegan la solevación sobre sí misma; el kernel la arma igual, a veces con volumen
    negativo. Fusion las une en el orden elegido (Reorder): se rechaza y se pide ordenarlas. Un arco (la del medio más
    alta) sigue avanzando: vale."""
    c = [_xyz(BRep_Tool.Pnt_s(f)) if t == "vertice" else _centro_alambre(f) for t, f in secciones]
    eje = c[-1] - c[0]
    avance = [float(np.dot(x - c[0], eje)) for x in c]
    for i in range(len(c) - 1):
        if avance[i + 1] < avance[i] - 1e-9 * float(np.dot(eje, eje)):
            error = geo.ErrorGeometria(f"Solevado: la sección {i + 2} va hacia atrás.")
            error.seccion = i + 2
            raise error


def _centro_alambre(w):
    p = GProp_GProps()
    BRepGProp.LinearProperties_s(w, p)
    return _xyz(p.CentreOfMass())


_registrar_tema(globals())
