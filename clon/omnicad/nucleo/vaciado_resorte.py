"""B-2167: Vaciado de un resorte (bobina cilíndrica) de más de una vuelta y media, que el kernel no sabe desfasar.

El desfase de una superficie helicoidal es otra superficie helicoidal: el hueco es la sección del resorte (un corte por
el eje) corrida `espesor` por la normal de la superficie, y barrida por la misma hélice. La pared sale pareja, igual que
la que da el kernel con 1 vuelta."""

import math

import numpy as np

from . import geometria as geo

_NO = "Resorte: no se pudo vaciar con ese espesor."


def _importar():
    global BRepAdaptor_Curve, BRepAdaptor_Surface, BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace
    global BRepBuilderAPI_MakeWire, BRepPrimAPI_MakePrism, GeomAPI_Interpolate, HArray1_gp_Pnt
    global gp_Pnt, gp_Vec, BRepGProp_Face, BRepTools
    from OCP.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Surface
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakeWire
    from OCP.BRepGProp import BRepGProp_Face
    from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism
    from OCP.BRepTools import BRepTools
    from OCP.GeomAPI import GeomAPI_Interpolate
    from OCP.gp import gp_Pnt, gp_Vec
    from OCP.OCP.collections import HArray1_gp_Pnt


def _helice_de(laterales, origen):
    """(dirección del eje, punto del eje, avance por radián con signo) si todas las caras `laterales` son del mismo
    movimiento helicoidal; None si no. Cada normal n en p cumple ω·(p × n) + m·n = 0 (Pottmann, reconocimiento de
    superficies cinemáticas)."""
    filas = []
    for cara in laterales:
        u0, u1, v0, v1 = BRepTools.UVBounds_s(cara)
        props = BRepGProp_Face(cara)
        for u in np.linspace(u0, u1, 24):
            for v in np.linspace(v0, v1, 48):
                p, n = gp_Pnt(), gp_Vec()
                props.Normal(float(u), float(v), p, n)
                if n.Magnitude() > 1e-9:
                    n = np.array(n.Coord()) / n.Magnitude()
                    filas.append((*np.cross(np.array(p.Coord()) - origen, n), *n))
    if not filas:
        return None
    a = np.array(filas)
    centro_momentos = a[:, 3:]
    # Se minimiza el residuo con |ω| = 1: m sale de ω por cuadrados mínimos.
    paso_m = -np.linalg.pinv(centro_momentos) @ a[:, :3]
    resto = a[:, :3] + centro_momentos @ paso_m
    _, s, vt = np.linalg.svd(resto, full_matrices=False)
    w = vt[-1]
    m = paso_m @ w
    escala = max(1.0, float(np.abs(a[:, :3]).max()))
    if s[-1] / math.sqrt(len(a)) > 1e-5 * escala:
        return None
    return w, np.cross(w, m), float(w @ m)


def _girar(q, eje, centro, angulo, avance):
    """`q` girado `angulo` alrededor del eje y corrido `avance · angulo` a lo largo de él (el movimiento del resorte)."""
    v = q - centro
    paralelo = (v @ eje) * eje
    radial = v - paralelo
    return (centro + paralelo + radial * math.cos(angulo) + np.cross(eje, radial) * math.sin(angulo)
            + eje * avance * angulo)


def _perfil(tapa, t, eje, punto, avance):
    """Contorno del hueco en el plano de `tapa` (que pasa por el eje): cada arista corrida `t` hacia adentro por la
    normal de la superficie que barre, traída de vuelta al plano y recortada contra sus vecinas."""
    medio = np.array(geo.centro_masa(tapa, superficie=True))
    e_r = medio - punto - ((medio - punto) @ eje) * eje
    e_r /= np.linalg.norm(e_r)
    e_t = np.cross(eje, e_r)

    def corrido(curva, s):
        p, d = gp_Pnt(), gp_Vec()
        curva.D1(float(s), p, d)
        p = np.array(p.Coord())
        normal = np.cross(np.array(d.Coord()), np.cross(eje, p - punto) + avance * eje)
        normal /= np.linalg.norm(normal)
        if normal @ (p - medio) < 0:
            normal = -normal
        q = p - t * normal
        angulo = math.atan2(float((q - punto) @ e_t), float((q - punto) @ e_r))
        q = _girar(q, eje, punto, -angulo, avance)
        return np.array([(q - punto) @ e_r, (q - punto) @ eje])       # (radio, altura) en el plano de la tapa

    aristas = []
    explorador = _explorar_en_orden(tapa)
    for arista, invertida in explorador:
        curva = BRepAdaptor_Curve(arista)
        s0, s1 = curva.FirstParameter(), curva.LastParameter()
        if invertida:
            s0, s1 = s1, s0
        aristas.append((curva, s0, s1))
    def recta(curva, a, b):
        p0, p1, medio_ = (np.array(curva.Value(float(s)).Coord()) for s in (a, b, (a + b) / 2))
        return np.linalg.norm((p0 + p1) / 2 - medio_) < 1e-5

    if len(aristas) == 1:
        curva, s0, s1 = aristas[0]
        tramos = [np.array([corrido(curva, s) for s in np.linspace(s0, s1, 97)[:-1]])]
    else:
        if not all(recta(*x) for x in aristas):
            raise geo.ErrorGeometria(_NO)
        # Los rectos se prolongan para poder cortar cada uno con el siguiente, y se vuelven a muestrear entre cortes.
        largos = [np.array([corrido(c, s) for s in np.linspace(a - (b - a), b + (b - a), 601)]) for c, a, b in aristas]
        cortes = [_corte(largos[i - 1], largos[i]) for i in range(len(largos))]
        tramos = []
        for i, (c, a, b) in enumerate(aristas):
            desde, hasta = cortes[i][1], cortes[(i + 1) % len(aristas)][0]
            if not desde < hasta:
                raise geo.ErrorGeometria(_NO)
            base, largo = a - (b - a), 3 * (b - a) / 600
            tramos.append(np.array([corrido(c, base + largo * k) for k in np.linspace(desde, hasta, 25)]))
    return tramos, e_r


def _explorar_en_orden(tapa):
    from OCP.BRepTools import BRepTools_WireExplorer
    from OCP.TopAbs import TopAbs_REVERSED
    ex = BRepTools_WireExplorer(BRepTools.OuterWire_s(tapa), tapa)
    while ex.More():
        yield ex.Current(), ex.Orientation() == TopAbs_REVERSED
        ex.Next()


def _corte(a, b):
    """Índices (con fracción) donde se cortan las poligonales `a` y `b`."""
    da, db = np.diff(a, axis=0), np.diff(b, axis=0)
    r = b[:-1][None, :, :] - a[:-1][:, None, :]
    den = da[:, None, 0] * db[None, :, 1] - da[:, None, 1] * db[None, :, 0]
    with np.errstate(divide="ignore", invalid="ignore"):
        u = (r[..., 0] * db[None, :, 1] - r[..., 1] * db[None, :, 0]) / den
        v = (r[..., 0] * da[:, None, 1] - r[..., 1] * da[:, None, 0]) / den
    hay = np.argwhere((u >= 0) & (u <= 1) & (v >= 0) & (v <= 1))
    if not len(hay):
        raise geo.ErrorGeometria(_NO)
    i, j = hay[0]
    return i + float(u[i, j]), j + float(v[i, j])


def _alambre(tramos, e_r, eje, punto):
    """Alambre 3D por los puntos (radio, altura) de `tramos`, una spline por tramo (cerrada si es uno solo)."""
    alambre = BRepBuilderAPI_MakeWire()
    cerrado = len(tramos) == 1
    for tramo in tramos:
        puntos = HArray1_gp_Pnt(1, len(tramo))
        for i, (r, z) in enumerate(tramo, 1):
            puntos.SetValue(i, gp_Pnt(*(punto + r * e_r + z * eje)))
        curva = GeomAPI_Interpolate(puntos, cerrado, 1e-7)
        curva.Perform()
        if not curva.IsDone():
            raise geo.ErrorGeometria(_NO)
        alambre.Add(BRepBuilderAPI_MakeEdge(curva.Curve()).Edge())
    return alambre.Wire()


def vaciar(forma, quitadas, ti, te):
    """`forma` vaciada como resorte, o None si no es un resorte (entonces decide quien llama)."""
    _importar()
    from .solidos_crear_roscas import _barrido_helicoidal, _helice
    from .solidos_modificar import _punto_normal
    caras = geo.caras(forma)
    tapas = [c for c in caras if BRepAdaptor_Surface(c).GetType() == 0]      # 0 = plano
    # Un resorte son 2 puntas y 1 a 4 caras barridas; una rosca M8 modelada tiene 57: ni se mide (avisa enseguida).
    if len(geo.solidos(forma)) != 1 or len(tapas) != 2 or not 3 <= len(caras) <= 6:
        return None
    # Las cuentas, con el resorte en el origen: lejos de él el ajuste de la hélice perdía precisión.
    centro_masa = np.array(geo.centro_masa(forma))
    helice = _helice_de([c for c in caras if not any(c.IsSame(t) for t in tapas)], centro_masa)
    if helice is None or abs(helice[2]) < 1e-6:
        return None
    eje, punto, avance = helice
    punto = punto + centro_masa
    if not all(any(q.IsSame(t) for t in tapas) for q in quitadas):
        raise geo.ErrorGeometria("Resorte: quitá solo las puntas.")
    medios = [np.array(geo.centro_masa(t, superficie=True)) for t in tapas]
    if (medios[1] - medios[0]) @ eje < 0:
        tapas, medios = tapas[::-1], medios[::-1]
    alto = float((medios[1] - medios[0]) @ eje)
    radio = float(np.linalg.norm(medios[0] - punto - ((medios[0] - punto) @ eje) * eje))
    paso = abs(avance) * 2 * math.pi
    vueltas = alto / paso
    area = geo.area(tapas[0])
    if abs(area * 2 * math.pi * radio * vueltas - geo.volumen_exacto(forma)) > 1e-3 * geo.volumen_exacto(forma):
        return None
    if te:
        raise geo.ErrorGeometria("Resorte: solo se vacía hacia adentro.")
    # ¿Cabe? La pared no puede pasar del radio de la sección (distancia de su centro al contorno).
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeVertex
    borde = BRepExtrema_DistShapeShape(BRepBuilderAPI_MakeVertex(gp_Pnt(*medios[0])).Vertex(),
                                       BRepTools.OuterWire_s(tapas[0])).Value()
    if ti >= borde * math.cos(math.atan(abs(avance) / radio)):
        raise geo.ErrorGeometria("⚠ Pared muy gruesa: no queda hueco.")
    tramos, e_r = _perfil(tapas[0], ti, eje, punto, avance)
    # El hueco se barre un poco pasado de las dos puntas (`sobra` radianes): ninguna cara queda al ras de una tapa, que
    # es donde la booleana fallaba. Lo que sobra es aire, o lo recorta la losa de la tapa que queda.
    sobra = 0.1 if avance > 0 else -0.1
    antes = tramos
    tramos = [np.array([(r, z - abs(avance) * 0.1) for r, z in tramo]) for tramo in tramos]
    perfil = _alambre(tramos, _girar(punto + e_r, eje, punto, -sobra, 0.0) - punto, eje, punto)
    cara = BRepBuilderAPI_MakeFace(_alambre(antes, e_r, eje, punto), True).Face()
    area_hueco = geo.area(cara)
    centro_hueco = np.array(geo.centro_masa(cara, superficie=True))
    radio_hueco = float(np.linalg.norm(centro_hueco - punto - ((centro_hueco - punto) @ eje) * eje))
    inicio = _girar(punto + e_r, eje, punto, -sobra, 0.0) - punto
    origen = punto + ((medios[0] - punto) @ eje - abs(avance) * 0.1) * eje
    camino = _helice(origen, eje, inicio, radio, paso, alto + abs(avance) * 0.2,
                     "derecha" if avance > 0 else "izquierda")
    hueco = _barrido_helicoidal(perfil, camino)
    lleno = area_hueco * 2 * math.pi * radio_hueco * vueltas
    esperado = lleno
    for tapa, medio in zip(tapas, medios, strict=True):
        if any(tapa.IsSame(q) for q in quitadas):
            continue
        # Tapa que queda: una losa que entra `ti` mm desde ella, chica para no tocar las otras vueltas.
        normal = np.asarray(_punto_normal(tapa)[1], float)
        lado = min(paso / 2, 1.1 * max(float(np.linalg.norm(np.array(q) - medio)) for q in _puntos_borde(tapa)))
        u, v = eje, np.cross(normal, eje)
        afuera = medio + (0.2 * radio + 2.0) * normal
        esquinas = [afuera + lado * (a * u + b * v) for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        poligono = BRepBuilderAPI_MakeWire()
        for p, q in zip(esquinas, esquinas[1:] + esquinas[:1], strict=True):
            poligono.Add(BRepBuilderAPI_MakeEdge(gp_Pnt(*p), gp_Pnt(*q)).Edge())
        losa = BRepPrimAPI_MakePrism(BRepBuilderAPI_MakeFace(poligono.Wire(), True).Face(),
                                     gp_Vec(*(-(0.2 * radio + 2.0 + ti) * normal))).Shape()
        hueco = geo.booleano(hueco, losa, "cortar")
        esperado -= area_hueco * ti
    resultado = geo.booleano(forma, hueco, "cortar")
    # Nunca ok con una pieza mala: lo quitado tiene que ser el volumen del hueco.
    if abs(geo.volumen_exacto(forma) - geo.volumen_exacto(resultado) - esperado) > 5e-3 * lleno:
        raise geo.ErrorGeometria(_NO)
    return resultado


def _puntos_borde(tapa):
    for arista, _ in _explorar_en_orden(tapa):
        curva = BRepAdaptor_Curve(arista)
        for s in np.linspace(curva.FirstParameter(), curva.LastParameter(), 25):
            yield curva.Value(float(s)).Coord()
