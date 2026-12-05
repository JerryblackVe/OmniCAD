"""Voronoi 3D: barras de aristas celulares dentro de un sólido, en milímetros."""
from itertools import combinations

import numpy as np

from . import motor as _motor


def _iniciar_opencascade():
    global BRep_Builder, BRep_Tool, BRepAlgoAPI_Common, BRepAlgoAPI_Section, BRepAdaptor_Curve
    global BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon, BRepBuilderAPI_MakeWire
    global BRepOffsetAPI_MakePipe, BRepBndLib, BRepClass3d_SolidClassifier, BRepPrimAPI_MakeCylinder
    global BRepPrimAPI_MakeSphere, Bnd_Box, TopAbs_IN, TopoDS_Compound, List_TopoDS_Shape, gp_Ax2, gp_Circ, gp_Dir
    global gp_Lin, gp_Pnt, gp_Vec, IntCurvesFace_ShapeIntersector
    from OCP.BRep import BRep_Builder, BRep_Tool
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Common, BRepAlgoAPI_Section
    from OCP.BRepAdaptor import BRepAdaptor_Curve
    from OCP.BRepBuilderAPI import (BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon,
                                    BRepBuilderAPI_MakeWire)
    from OCP.BRepOffsetAPI import BRepOffsetAPI_MakePipe
    from OCP.BRepBndLib import BRepBndLib
    from OCP.BRepClass3d import BRepClass3d_SolidClassifier
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder, BRepPrimAPI_MakeSphere
    from OCP.Bnd import Bnd_Box
    from OCP.TopAbs import TopAbs_IN
    from OCP.TopoDS import TopoDS_Compound
    from OCP.collections import List_TopoDS_Shape
    from OCP.gp import gp_Ax2, gp_Circ, gp_Dir, gp_Lin, gp_Pnt, gp_Vec
    from OCP.IntCurvesFace import IntCurvesFace_ShapeIntersector


if _motor.motor_activo() == "opencascade":
    _iniciar_opencascade()

from . import geometria as geo


def caja(cuerpo):
    limites = Bnd_Box()
    BRepBndLib.AddOptimal_s(cuerpo, limites, False, False)
    if limites.IsVoid():
        raise geo.ErrorGeometria("El cuerpo está vacío.")
    p0, p1 = limites.CornerMin(), limites.CornerMax()
    return np.array([p0.X(), p0.Y(), p0.Z()]), np.array([p1.X(), p1.Y(), p1.Z()])


def _interior(clasificador, punto):
    clasificador.Perform(gp_Pnt(*map(float, punto)), 1e-7)
    return clasificador.State() == TopAbs_IN


def _mover_punto(cuerpo, puntos, indice, destino):
    """Copia los sitios y mueve uno si sigue dentro y no coincide con otro."""
    nuevos = np.array(puntos, dtype=float, copy=True)
    destino = np.asarray(destino, float)
    if destino.shape != (3,) or not np.isfinite(destino).all():
        return None
    if not _interior(BRepClass3d_SolidClassifier(cuerpo), destino):
        return None
    minimo, maximo = caja(cuerpo)
    escala = float(np.max(maximo - minimo))
    otros = np.delete(nuevos, indice, axis=0)
    if np.any(np.linalg.norm(otros - destino, axis=1) <= 1e-8 * escala):
        return None
    nuevos[indice] = destino
    return nuevos


def agregar_punto(cuerpo, puntos, origen, direccion):
    """Agrega un sitio en el primer tramo interior del rayo de la vista."""
    puntos = np.asarray(puntos, float)
    if len(puntos) >= 200:
        return None
    origen, direccion = np.asarray(origen, float), np.asarray(direccion, float)
    if origen.shape != (3,) or direccion.shape != (3,) or not np.isfinite([origen, direccion]).all():
        return None
    norma = np.linalg.norm(direccion)
    if norma <= 1e-12:
        return None
    direccion = direccion / norma
    minimo, maximo = caja(cuerpo)
    largo = float(np.linalg.norm(maximo - minimo))
    alcance = float(np.linalg.norm((minimo + maximo) / 2 - origen)) + largo
    intersector = IntCurvesFace_ShapeIntersector()
    intersector.Load(cuerpo, 1e-7)
    intersector.Perform(gp_Lin(gp_Pnt(*map(float, origen)), gp_Dir(*map(float, direccion))), 0., alcance)
    if not intersector.IsDone():
        return None
    cortes = sorted([0., alcance] + [intersector.WParameter(i) for i in range(1, intersector.NbPnt() + 1)])
    clasificador = BRepClass3d_SolidClassifier(cuerpo)
    for a, b in zip(cortes[:-1], cortes[1:], strict=True):
        if b - a <= 1e-7:
            continue
        destino = origen + direccion * ((a + b) / 2)
        if _interior(clasificador, destino):
            if np.any(np.linalg.norm(puntos - destino, axis=1) <= 1e-8 * largo):
                return None
            return np.vstack((puntos, destino))
    return None


def quitar_punto(puntos, proyectados, visibles, cursor, tolerancia=12.):
    """Elimina el sitio visible más cercano al clic, sin bajar de tres."""
    puntos = np.asarray(puntos, float)
    if len(puntos) <= 3:
        return None
    distancias = np.linalg.norm(np.asarray(proyectados, float) - np.asarray(cursor, float), axis=1)
    distancias[~np.asarray(visibles, bool)] = np.inf
    i = int(np.argmin(distancias))
    if not np.isfinite(distancias[i]) or distancias[i] > tolerancia:
        return None
    return np.delete(puntos, i, axis=0)


def generar_puntos(cuerpo, cantidad, semilla=0, regularidad=0.0):
    """Puntos interiores reproducibles. Regularidad entre 0 y 1.

    Relajación de Lloyd aproximada sobre muestras interiores; en cuerpos
    cóncavos se conserva el punto anterior si el centro cae fuera.
    """
    from scipy.spatial import cKDTree
    if type(cantidad) is not int or not 3 <= cantidad <= 200:
        raise geo.ErrorGeometria("Cantidad de puntos: entre 3 y 200.")
    if type(semilla) is not int or not 0 <= semilla < 2**32:
        raise geo.ErrorGeometria("Semilla no válida.")
    if not np.isfinite(regularidad) or not 0 <= regularidad <= 1:
        raise geo.ErrorGeometria("Regularidad: entre 0 y 1.")
    minimo, maximo = caja(cuerpo)
    if np.any(maximo <= minimo):
        raise geo.ErrorGeometria("El cuerpo no tiene volumen.")
    rng = np.random.default_rng(semilla)
    clasificador = BRepClass3d_SolidClassifier(cuerpo)
    puntos = []
    for p in rng.uniform(minimo, maximo, (cantidad * 100, 3)):
        if _interior(clasificador, p):
            puntos.append(p)
            if len(puntos) == cantidad:
                break
    if len(puntos) != cantidad:
        raise geo.ErrorGeometria("No se pudieron distribuir los puntos.")
    puntos = np.asarray(puntos)
    if regularidad == 0:
        return puntos
    # Muestreo acotado: no se recalcula la geometría OCC por iteración.
    muestras = np.asarray([p for p in rng.uniform(minimo, maximo, (cantidad * 40, 3))
                          if _interior(clasificador, p)])
    if not len(muestras):
        return puntos
    for _ in range(5):
        grupos = cKDTree(puntos).query(muestras)[1]
        cantidades = np.bincount(grupos, minlength=cantidad)
        sumas = np.zeros_like(puntos)
        np.add.at(sumas, grupos, muestras)
        for i in np.flatnonzero(cantidades):
            centro = sumas[i] / cantidades[i]
            nuevo = puntos[i] + regularidad * (centro - puntos[i])
            if _interior(clasificador, nuevo):
                puntos[i] = nuevo
    return puntos


def aristas_voronoi(puntos, minimo, maximo, caras=None):
    """Recorta las aristas verdaderas de las celdas a una caja ampliada.

    No incorpora las aristas artificiales de la caja. Las caras se
    calculan como semiespacios equidistantes entre puntos generadores.
    Si se pasa la lista `caras`, le agrega cada cara entre dos celdas
    como polígono ordenado (array Kx3, en milímetros).
    """
    from scipy.spatial import HalfspaceIntersection, QhullError
    puntos = np.asarray(puntos, dtype=float)
    minimo, maximo = np.asarray(minimo, float), np.asarray(maximo, float)
    if (puntos.ndim != 2 or puntos.shape[1] != 3 or not 3 <= len(puntos) <= 200
            or not np.isfinite(puntos).all()):
        raise geo.ErrorGeometria("Puntos Voronoi no válidos.")
    if minimo.shape != (3,) or maximo.shape != (3,) or not np.isfinite([minimo, maximo]).all():
        raise geo.ErrorGeometria("Límites no válidos.")
    escala = float(np.max(maximo - minimo))
    if not np.isfinite(escala) or escala <= 0 or np.any(maximo <= minimo):
        raise geo.ErrorGeometria("Límites no válidos.")
    sitios = (puntos - minimo) / escala
    if np.any(sitios < 0) or np.any(sitios > (maximo - minimo) / escala):
        raise geo.ErrorGeometria("Hay puntos fuera de los límites.")
    if len(np.unique(np.round(sitios, 9), axis=0)) != len(sitios):
        raise geo.ErrorGeometria("Hay puntos repetidos.")
    lo = np.full(3, -.2)
    hi = (maximo - minimo) / escala + .2
    limites = np.column_stack((np.vstack((np.eye(3), -np.eye(3))), np.r_[-hi, lo]))
    segmentos = {}
    for i, sitio in enumerate(sitios):
        otros = np.delete(sitios, i, axis=0)
        normal = otros - sitio
        normal /= np.linalg.norm(normal, axis=1)[:, None]
        medio = (otros + sitio) / 2
        planos = np.column_stack((normal, -np.einsum("ij,ij->i", normal, medio)))
        try:
            vertices = HalfspaceIntersection(np.vstack((planos, limites)), sitio).intersections
        except QhullError as exc:
            raise geo.ErrorGeometria("No se pudieron calcular las celdas.") from exc
        activos = np.abs(vertices @ planos[:, :3].T + planos[:, 3]) < 1e-8
        if caras is not None:
            # Cada cara una sola vez: desde la celda de índice menor (a >= i es la celda a + 1).
            for a in np.flatnonzero(activos.sum(axis=0) >= 3):
                if a < i:
                    continue
                v = np.unique(np.round(vertices[activos[:, a]], 9), axis=0)
                if len(v) >= 3:
                    u = np.cross(normal[a], v[1] - v[0])
                    w = np.cross(normal[a], u)
                    angulo = np.arctan2((v - v.mean(0)) @ w, (v - v.mean(0)) @ u)
                    caras.append(v[np.argsort(angulo)] * escala + minimo)
        # Solo caras que comparten al menos un vértice.
        parejas = set()
        for fila in activos:
            parejas.update(combinations(np.flatnonzero(fila), 2))
        for a, b in sorted(parejas):
            if np.linalg.norm(np.cross(normal[a], normal[b])) < 1e-9:
                continue
            v = vertices[activos[:, a] & activos[:, b]]
            if len(v) < 2:
                continue
            direccion = np.cross(normal[a], normal[b])
            orden = v @ direccion
            extremo = v[[orden.argmin(), orden.argmax()]]
            if np.linalg.norm(extremo[1] - extremo[0]) < 1e-8:
                continue
            clave = tuple(sorted(map(tuple, np.round(extremo, 8))))
            segmentos[clave] = extremo * escala + minimo
    if not segmentos:
        raise geo.ErrorGeometria("No hay aristas Voronoi en 3D.")
    return np.array(list(segmentos.values()))


def _seccion(cuerpo, poligonos):
    """Aristas donde los polígonos planos cortan la piel del sólido."""
    compuesto = TopoDS_Compound()
    constructor = BRep_Builder()
    constructor.MakeCompound(compuesto)
    for poligono in poligonos:
        contorno = BRepBuilderAPI_MakePolygon()
        for p in poligono:
            contorno.Add(gp_Pnt(*map(float, p)))
        contorno.Close()
        cara = BRepBuilderAPI_MakeFace(contorno.Wire(), True)
        if cara.IsDone():
            constructor.Add(compuesto, cara.Face())
    argumentos, herramienta = List_TopoDS_Shape(), List_TopoDS_Shape()
    argumentos.Append(compuesto)
    herramienta.Append(cuerpo)
    seccion = BRepAlgoAPI_Section()
    seccion.SetArguments(argumentos)
    seccion.SetTools(herramienta)
    seccion.SetRunParallel(geo.PARALELO)
    seccion.SetNonDestructive(True)
    seccion.Build()
    if not seccion.IsDone():
        raise geo.ErrorGeometria("No se pudo recortar la red al sólido.")
    return geo._aristas_unicas(seccion.Shape())


def curvas_borde(cuerpo, caras, interiores, radio):
    """Aristas donde las caras de las celdas cortan la piel del sólido, más las del sólido.

    Son los bordes de las celdas recortadas por el cuerpo: unen las barras
    interiores entre sí y con todas las caras (B-1013). Un detalle que cae
    entero en una celda (un agujero, un pilar) se une con un corte plano.
    """
    from scipy.spatial import cKDTree
    # Las aristas propias del cuerpo también son bordes de celda: unen la red
    # alrededor de agujeros y vaciados. Las costuras de las caras cerradas no.
    costuras = [a for c in geo.caras(cuerpo) for a in geo._aristas_unicas(c)
                if BRep_Tool.IsClosed_s(a, c)]
    curvas = _seccion(cuerpo, caras) + [
        a for a in geo._aristas_unicas(cuerpo) if not any(a.IsSame(c) for c in costuras)]
    # Puntos cada `radio` sobre cada tramo, con la pieza a la que pertenecen.
    partes = [np.asarray(interiores, float).reshape(-1, 2, 3)] + [aristas_borde([a], radio) for a in curvas]
    tramos = np.concatenate(partes)
    pieza = np.concatenate([np.arange(len(partes[0]))] + [
        np.full(len(t), len(partes[0]) + k) for k, t in enumerate(partes[1:])])
    puntos, duenos = [], []
    for (a, b), k in zip(tramos, pieza, strict=True):
        n = max(2, int(np.linalg.norm(b - a) / radio) + 2)
        puntos.append(a + np.linspace(0, 1, n)[:, None] * (b - a))
        duenos.append(np.full(n, k))
    puntos, duenos = np.concatenate(puntos), np.concatenate(duenos)
    padre = list(range(int(pieza.max()) + 1))

    def raiz(k):
        while padre[k] != k:
            padre[k] = padre[padre[k]]
            k = padre[k]
        return k
    for i, j in cKDTree(puntos).query_pairs(radio):
        padre[raiz(duenos[i])] = raiz(duenos[j])
    grupo = np.array([raiz(k) for k in duenos])
    principal = np.bincount(grupo).argmax()
    arbol = cKDTree(puntos[grupo == principal])
    alto = float(np.linalg.norm(np.subtract(*caja(cuerpo))))
    tiras = []
    for g in set(grupo.tolist()) - {principal}:
        distancia, cerca = arbol.query(puntos[grupo == g])
        q = puntos[grupo == g][distancia.argmin()]
        m = puntos[grupo == principal][cerca[distancia.argmin()]]
        d = (m - q) / max(distancia.min(), 1e-9)
        e = np.eye(3)[np.abs(d).argmin()]
        e = (e - (e @ d) * d) / np.linalg.norm(e - (e @ d) * d) * alto
        q, m = q - d * radio, m + d * radio
        tiras.append(np.array([q - e, m - e, m + e, q + e]))
    return curvas + (_seccion(cuerpo, tiras) if tiras else [])


def aristas_borde(curvas, deflexion):
    """Las curvas de borde como tramos rectos (array Nx2x3)."""
    tramos = [np.stack((p[:-1], p[1:]), axis=1) for p in
              (np.asarray(geo.polilinea_arista(a, deflexion), float) for a in curvas) if len(p) >= 2]
    tramos = np.concatenate(tramos) if tramos else np.zeros((0, 2, 3))
    return tramos[np.linalg.norm(tramos[:, 1] - tramos[:, 0], axis=1) > 1e-7]


def _tubo(arista, radio):
    """Tubo macizo de sección circular a lo largo de una arista; None si OCC no lo arma."""
    curva = BRepAdaptor_Curve(arista)
    punto, tangente = gp_Pnt(), gp_Vec()
    curva.D1(curva.FirstParameter(), punto, tangente)
    if tangente.Magnitude() < 1e-9:
        return None
    circulo = BRepBuilderAPI_MakeEdge(gp_Circ(gp_Ax2(punto, gp_Dir(tangente)), radio)).Edge()
    perfil = BRepBuilderAPI_MakeFace(BRepBuilderAPI_MakeWire(circulo).Wire()).Face()
    tubo = BRepOffsetAPI_MakePipe(BRepBuilderAPI_MakeWire(arista).Wire(), perfil)
    if not tubo.IsDone() or not geo.es_valida(tubo.Shape()):
        return None
    return tubo.Shape()


def previa_aristas(cuerpo, puntos, segmentos=None):
    """Ejes de las barras recortados al sólido; no genera el B-rep pesado."""
    if segmentos is None:
        segmentos = aristas_voronoi(puntos, *caja(cuerpo))
    intersector = IntCurvesFace_ShapeIntersector()
    intersector.Load(cuerpo, 1e-7)
    clasificador = BRepClass3d_SolidClassifier(cuerpo)
    if not all(_interior(clasificador, p) for p in puntos):
        raise geo.ErrorGeometria("Hay puntos fuera del sólido.")
    salida = []
    for a, b in segmentos:
        largo = float(np.linalg.norm(b - a))
        direccion = (b - a) / largo
        linea = gp_Lin(gp_Pnt(*map(float, a)), gp_Dir(*map(float, direccion)))
        intersector.Perform(linea, 0., largo)
        if not intersector.IsDone():
            raise geo.ErrorGeometria("No se pudo recortar la previa.")
        cortes = sorted([0., largo] + [float(np.clip(intersector.WParameter(i), 0., largo))
                                      for i in range(1, intersector.NbPnt() + 1)])
        for t0, t1 in zip(cortes[:-1], cortes[1:], strict=True):
            if t1 - t0 > 1e-7 and _interior(clasificador, a + direccion * ((t0 + t1) / 2)):
                salida.append((a + direccion * t0, a + direccion * t1))
    return np.asarray(salida).reshape(-1, 2, 3)


# Límite de trabajo: admite las redes generadas con 150–200 puntos usuales.
MAXIMO_BARRAS = 3000


def malla_previa(aristas, espesor):
    """Tubos de diámetro real sin booleanas; recorte aproximado.

    Los extremos se recortan por sus ejes, no por toda la sección.
    No se usa esta malla para el resultado paramétrico.
    """
    pares = np.asarray(aristas, float).reshape(-1, 2, 3)
    eje = pares[:, 1] - pares[:, 0]
    eje /= np.linalg.norm(eje, axis=1)[:, None]
    bases = np.eye(3)[np.abs(eje).argmin(axis=1)]
    u = np.cross(eje, bases)
    u /= np.linalg.norm(u, axis=1)[:, None]
    v = np.cross(eje, u)
    angulos = np.arange(12) * (2 * np.pi / 12)
    radial = (u[:, None, :] * np.cos(angulos)[None, :, None]
              + v[:, None, :] * np.sin(angulos)[None, :, None]) * (espesor / 2)
    a, b = pares[:, :1] + radial, pares[:, 1:] + radial
    aa, bb = np.roll(a, -1, axis=1), np.roll(b, -1, axis=1)
    ca = np.broadcast_to(pares[:, :1], a.shape)
    cb = np.broadcast_to(pares[:, 1:], b.shape)
    return np.stack((np.stack((a, aa, b), axis=2), np.stack((aa, bb, b), axis=2),
                     np.stack((ca, aa, a), axis=2), np.stack((cb, b, bb), axis=2)),
                    axis=1).reshape(-1, 3, 3)


def _validar_espesor(espesor):
    if not np.isfinite(espesor) or espesor <= 0:
        raise geo.ErrorGeometria("El espesor debe ser positivo.")


def _validar_que_no_llena(nodos, minimo, maximo, radio_nodo):
    """Una esfera que llega a la esquina más lejana de la caja deja el cuerpo igual: no hay red."""
    if len(nodos) and np.any(np.linalg.norm(np.maximum(nodos - minimo, maximo - nodos), axis=1) <= radio_nodo):
        raise geo.ErrorGeometria("Reducí el espesor: las barras llenan todo el cuerpo.")


def datos_previa(cuerpo, puntos, espesor):
    """Ejes recortados y puntos, sin fabricar ni modificar el sólido."""
    _validar_espesor(espesor)
    minimo, maximo = caja(cuerpo)
    caras = []
    segmentos = aristas_voronoi(puntos, minimo, maximo, caras)
    aristas = previa_aristas(cuerpo, puntos, segmentos)
    borde = aristas_borde(curvas_borde(cuerpo, caras, aristas, float(espesor) / 2), float(espesor) / 4)
    aristas = np.concatenate((aristas, borde))
    if not len(aristas):
        raise geo.ErrorGeometria("No hay ejes dentro del sólido.")
    candidatas, nodos = _candidatos(segmentos, minimo, maximo, float(espesor) / 2 * 1.02 + 1e-7)
    _validar_que_no_llena(nodos, minimo, maximo, float(espesor) / 2 * 1.02)
    return {"puntos": np.asarray(puntos, float), "aristas": aristas.reshape(-1, 3),
            "espesor": float(espesor),
            "admite_solido": len(candidatas) + len(borde) <= MAXIMO_BARRAS}


def _candidatos(segmentos, minimo, maximo, margen):
    """Descarta ejes que no tocan la caja ampliada por el radio."""
    lo, hi = minimo - margen, maximo + margen
    a, b = segmentos[:, 0], segmentos[:, 1]
    d = b - a
    t0, t1 = np.zeros(len(a)), np.ones(len(a))
    dentro = np.ones(len(a), dtype=bool)
    for k in range(3):
        mueve = d[:, k] != 0
        dentro &= mueve | ((a[:, k] >= lo[k]) & (a[:, k] <= hi[k]))
        u = np.divide(lo[k] - a[:, k], d[:, k], out=np.zeros(len(a)), where=mueve)
        w = np.divide(hi[k] - a[:, k], d[:, k], out=np.ones(len(a)), where=mueve)
        t0 = np.maximum(t0, np.minimum(u, w))
        t1 = np.minimum(t1, np.maximum(u, w))
    dentro &= t1 >= t0
    nodos = np.unique(np.round(segmentos.reshape(-1, 3), 8), axis=0)
    nodos = nodos[((nodos >= lo) & (nodos <= hi)).all(axis=1)]
    return segmentos[dentro], nodos


def estructura(cuerpo, puntos, espesor):
    """Forma B-rep: barras con nodos redondeados, recortadas al cuerpo.

    Recorta cada pieza contra el cuerpo y devuelve un compuesto, sin fusionar
    las piezas. El volumen del compuesto cuenta los solapes de sus sólidos.
    """
    _validar_espesor(espesor)
    minimo, maximo = caja(cuerpo)
    puntos = np.asarray(puntos, dtype=float)
    caras = []
    segmentos = aristas_voronoi(puntos, minimo, maximo, caras)
    clasificador = BRepClass3d_SolidClassifier(cuerpo)
    if not all(_interior(clasificador, p) for p in puntos):
        raise geo.ErrorGeometria("Hay puntos fuera del sólido.")
    radio = float(espesor) / 2
    # El nodo es apenas mayor que la barra para cubrir toda su sección.
    radio_nodo = radio * 1.02
    segmentos, nodos = _candidatos(segmentos, minimo, maximo, radio_nodo + 1e-7)
    # Sin los bordes de las celdas la red queda en barras sueltas (B-1013).
    # Un tubo sigue la curva exacta: en cuerdas, la barra roza la pared de un agujero.
    tubos, extremos = [], []
    for curva in curvas_borde(cuerpo, caras, previa_aristas(cuerpo, puntos, segmentos), radio):
        tubo = _tubo(curva, radio)
        tramos = aristas_borde([curva], radio / 2)
        if tubo is None:
            segmentos = np.concatenate((segmentos, tramos))
            extremos.append(tramos.reshape(-1, 3))
        elif len(tramos):
            tubos.append(tubo)
            extremos.append(tramos[[0, -1], [0, 1]])
    nodos = np.unique(np.round(np.concatenate([nodos, *extremos]), 8), axis=0)
    if len(segmentos) + len(tubos) > MAXIMO_BARRAS:
        raise geo.ErrorGeometria("Demasiadas barras; reducí los puntos.")
    if not len(segmentos) + len(tubos):
        raise geo.ErrorGeometria("No hay barras dentro del sólido.")
    _validar_que_no_llena(nodos, minimo, maximo, radio_nodo)
    # Acorta cada barra hasta el primer disco cubierto por la esfera del nodo.
    entra = radio * (1.02 ** 2 - 1) ** .5
    piezas = []
    for a, b in segmentos:
        eje = b - a
        largo = float(np.linalg.norm(eje))
        if largo <= 2 * entra:
            continue  # las esferas de sus dos nodos ya cubren el tramo
        direccion = eje / largo
        piezas.append(BRepPrimAPI_MakeCylinder(
            gp_Ax2(gp_Pnt(*map(float, a + direccion * entra)), gp_Dir(*map(float, direccion))),
            radio, largo - 2 * entra).Shape())
    piezas += tubos
    for p in nodos:
        piezas.append(BRepPrimAPI_MakeSphere(gp_Pnt(*map(float, p)), radio_nodo).Shape())
    # Configurar antes de Build: el constructor con dos formas calcula enseguida
    # y puede modificar la topología del cuerpo si no se activa el modo seguro.
    herramienta = List_TopoDS_Shape()
    herramienta.Append(cuerpo)
    solidos = []
    for pieza in piezas:
        argumentos = List_TopoDS_Shape()
        argumentos.Append(pieza)
        comun = BRepAlgoAPI_Common()
        comun.SetArguments(argumentos)
        comun.SetTools(herramienta)
        comun.SetRunParallel(geo.PARALELO)
        comun.SetNonDestructive(True)
        comun.Build()
        if not comun.IsDone():
            raise geo.ErrorGeometria("La estructura no es válida.")
        salida = comun.Shape()
        if not salida.IsNull():
            solidos.append(salida)
    if not solidos:
        raise geo.ErrorGeometria("La estructura no deja material.")
    compuesto = geo.compuesto([s for salida in solidos for s in geo.solidos(salida)])
    if not geo.es_valida(compuesto):
        # Una barra casi tangente a la pared de un agujero deja un recorte
        # inválido de décimas de mm³ (B-1013): se repara o se descarta.
        sanos = [s if geo.es_valida(s) else geo.sanar_forma(s) for s in solidos]
        compuesto = geo.compuesto([s for salida in sanos if geo.es_valida(salida)
                                   for s in geo.solidos(salida)])
    if not geo.es_valida(compuesto):
        raise geo.ErrorGeometria("La estructura no es válida.")
    volumen = geo.volumen_exacto(compuesto)
    if volumen <= 1e-12:
        raise geo.ErrorGeometria("La estructura no deja material.")
    if volumen > geo.volumen_exacto(cuerpo) * (1 + 1e-6):
        raise geo.ErrorGeometria("Reducí el espesor: las barras se solapan demasiado.")
    return compuesto


_motor.registrar(globals(), _iniciar_opencascade)
