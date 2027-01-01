# -*- coding: utf-8 -*-
"""
Revisar geometría e impresión 3D (INSPECCIONAR › Revisar geometría) y Reparar.

Replica las FUNCIONES de (escritas desde cero sobre OpenCascade y numpy, sin copiar código):
  - FreeCAD Part › Check Geometry, Set Tolerance y Refine Shape (F2 de `docs/brechas_freecad.md`);
  - la caja de herramientas de impresión 3D de Blender (3D Print Toolbox: sólido cerrado, intersecciones,
    espesor, voladizos, aristas filosas y «Hacer manifold»; B2 de `docs/referencia/brechas_blender.md`);
  - ShowEdges y ThicknessAnalysis de Rhino (aristas abiertas y no manifold, espesor; RH13 de `docs/referencia/brechas_rhino.md`).
Fusion 360 no tiene un comando equivalente para sólidos (lo más cercano es MALLA › Reparar, que acá se reusa).

Funciones puras, sin Qt ni timeline. Reciben una forma OCC o una `nucleo.malla.Malla`:
  - `revisar(forma)` → validez del kernel (con el detalle de qué falla), estanqueidad, aristas libres y no
    manifold, autointersecciones, tolerancias, caras degeneradas, cáscaras y sólidos;
  - `revisar_impresion(forma, espesor_minimo, angulo_voladizo, angulo_filoso)` → espesor mínimo (rayos hacia
    adentro desde la malla), zonas en voladizo, aristas filosas, volumen, área y caja;
  - `simular_impresion(vertices, caras)` → impresión capa por capa (islas, puentes, voladizos, estabilidad), con
    `triangulos_en_zonas` para pintarlo y `mejor_orientacion`; `orden_de_armado` → orden y dirección de montaje;
  - `reparar(forma, tolerancia=…)` → forma arreglada (coser, tolerancias, ShapeFix y refinar);
  - `resumen(informe)` → líneas de texto para mostrar el informe.
Cada problema es {"tipo", "gravedad" ("error" | "aviso"), "mensaje", "punto" (x, y, z) o None} y, si es una
arista o un borde, "segmentos" (pares de puntos 2Kx3, como GL_LINES) para resaltarlo en la vista; los que miden
algo traen "valor" (mm o mm²).
"""
import math
import time

import numpy as np
from .. import nativo


def _iniciar_opencascade():
    global BOPAlgo_ArgumentAnalyzer, BOPAlgo_CheckStatus, BRepAdaptor_Curve, BRepBuilderAPI_Copy
    global BRepBuilderAPI_MakeVertex, BRepCheck_Analyzer, BRepCheck_Face, BRepCheck_Shell, BRepCheck_Status
    global BRepCheck_Wire, BRepExtrema_DistShapeShape, BRepGProp, BRep_Tool, GProp_GProps
    global IndexedDataMap_TopoDS_Shape_List_TopoDS_Shape_TopTools_ShapeMapHasher
    global IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher, ShapeFix_Shape, ShapeFix_ShapeTolerance
    global TopAbs_COMPOUND, TopAbs_EDGE, TopAbs_FACE, TopAbs_SHELL, TopAbs_SOLID, TopAbs_VERTEX, TopAbs_WIRE
    global TopExp, TopoDS, TopoDS_Edge, TopoDS_Shape, _NOMBRE_TIPO, gp_Pnt
    global BRepAdaptor_Surface, GeomAbs_Circle, GeomAbs_Cylinder, GeomAbs_Line, GeomAbs_Sphere
    from OCP.BOPAlgo import BOPAlgo_ArgumentAnalyzer, BOPAlgo_CheckStatus
    from OCP.BRep import BRep_Tool
    from OCP.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Surface
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Copy, BRepBuilderAPI_MakeVertex
    from OCP.BRepCheck import BRepCheck_Analyzer, BRepCheck_Face, BRepCheck_Shell, BRepCheck_Status, BRepCheck_Wire
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape
    from OCP.BRepGProp import BRepGProp
    from OCP.GeomAbs import GeomAbs_Circle, GeomAbs_Cylinder, GeomAbs_Line, GeomAbs_Sphere
    from OCP.GProp import GProp_GProps
    from OCP.OCP.collections import (IndexedDataMap_TopoDS_Shape_List_TopoDS_Shape_TopTools_ShapeMapHasher,
                                     IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher)
    from OCP.ShapeFix import ShapeFix_Shape, ShapeFix_ShapeTolerance
    from OCP.TopAbs import (TopAbs_COMPOUND, TopAbs_EDGE, TopAbs_FACE, TopAbs_SHELL, TopAbs_SOLID, TopAbs_VERTEX,
                            TopAbs_WIRE)
    from OCP.TopExp import TopExp
    from OCP.TopoDS import TopoDS, TopoDS_Edge, TopoDS_Shape
    from OCP.gp import gp_Pnt
    _NOMBRE_TIPO = {TopAbs_VERTEX: "vértice", TopAbs_EDGE: "arista", TopAbs_WIRE: "contorno", TopAbs_FACE: "cara",
                    TopAbs_SHELL: "cáscara", TopAbs_SOLID: "sólido", TopAbs_COMPOUND: "compuesto"}


_iniciar_opencascade()

from . import aislado
from . import analisis as an
from . import geometria as geo
from . import malla as ml

TOLERANCIA_ALTA = 0.01        # mm: una tolerancia de vértice, arista o cara mayor que esto se avisa
LARGO_DIMINUTO = 1e-4         # mm: aristas más cortas (restos de booleanas o de un STEP mal exportado)
_AREA_DEGENERADA = 1e-12      # fracción de diagonal² por debajo de la cual una cara es degenerada (área ~0)
PLAZO_AUTOINTERSECCION = 10.0  # s por cuerpo para buscar autointersecciones en un proceso aparte (formas libres)
PRESUPUESTO_AUTOINTERSECCION = 30.0  # s en total para varios cuerpos seguidos (quien itera arma `hasta`)
_AGOTADAS = {}                # (hash(forma), partir) → (forma, tope, instante) de los análisis que agotaron el plazo
_MAX_AGOTADAS = 16
VENCE_AGOTADA = 300.0         # s: pasado este tiempo se vuelve a intentar (el tope pudo agotarse por una PC cargada)
MAX_PROBLEMAS = 200           # problemas que se devuelven con su ubicación (los conteos son siempre completos)
MUESTRAS_ESPESOR = 2000       # rayos para medir el espesor (triángulos elegidos al azar, pesados por área)
_COS_ENFRENTADAS = math.cos(math.radians(45))   # caras de una pared: normales a menos de 45° de opuestas
_COS_PARALELAS = math.cos(math.radians(10))     # …y a menos de 10°: pared pareja, no un filo ni una cresta de rosca
_AREA_FINA = 40.0               # mm² de pared fina que ya se notan aunque las caras no sean paralelas
_PARES_POR_TANDA = 1_000_000  # rayos × triángulos por tanda en el cálculo del espesor (8 MB por arreglo)
_PARES_TOTALES = 400_000_000  # tope de rayos × triángulos: con mallas enormes se usan menos rayos
_RAYOS_POR_TANDA = 16         # rayos vecinos (orden de Morton) que comparten la caja de búsqueda

# Qué quiere decir cada estado de BRepCheck (los que usa el detalle de una cara o una cáscara inválida).
_ESTADOS = {
    "BRepCheck_SelfIntersectingWire": "el contorno se cruza a sí mismo",
    "BRepCheck_IntersectingWires": "dos contornos de la cara se cruzan",
    "BRepCheck_InvalidImbricationOfWires": "un agujero queda fuera del contorno exterior",
    "BRepCheck_BadOrientationOfSubshape": "hay partes con la orientación invertida",
    "BRepCheck_BadOrientation": "orientación inválida",
    "BRepCheck_NotClosed": "el contorno no está cerrado",
    "BRepCheck_NotConnected": "partes desconectadas",
    "BRepCheck_EmptyWire": "contorno vacío",
    "BRepCheck_EmptyShell": "cáscara vacía",
    "BRepCheck_RedundantEdge": "arista repetida",
    "BRepCheck_RedundantWire": "contorno repetido",
    "BRepCheck_RedundantFace": "cara repetida",
    "BRepCheck_InvalidMultiConnexity": "una arista une más de dos caras",
    "BRepCheck_UnorientableShape": "no se puede orientar",
    "BRepCheck_InvalidWire": "contorno inválido",
    "BRepCheck_InvalidImbricationOfShells": "cáscaras mal anidadas",
    "BRepCheck_EnclosedRegion": "región encerrada inválida",
}


# ---------------------------------------------------------------- utilidades
def _np(p):
    return np.array([p.X(), p.Y(), p.Z()], float)


def _tupla(v):
    return tuple(float(c) for c in v)


def _n(x):
    """Número corto con coma decimal (para los mensajes)."""
    return f"{float(x):.4g}".replace(".", ",")


def _unicas(forma, tipo):
    mapa = IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher()
    TopExp.MapShapes_s(forma, tipo, mapa)
    return [mapa.FindKey(i) for i in range(1, mapa.Size() + 1)]


def _problema(tipo, gravedad, mensaje, punto=None, segmentos=None, valor=None):
    p = {"tipo": tipo, "gravedad": gravedad, "mensaje": mensaje, "punto": None if punto is None else _tupla(punto)}
    if segmentos is not None:
        p["segmentos"] = np.asarray(segmentos, float).reshape(-1, 3)
    if valor is not None:
        p["valor"] = float(valor)
    return p


def _exigir_forma(forma):
    if not isinstance(forma, TopoDS_Shape) or forma.IsNull():
        raise geo.ErrorGeometria("No hay forma para revisar: cuerpo vacío.")
    if next(geo._explorar(forma, TopAbs_VERTEX), None) is None:      # sin vértices no hay geometría (la caja exacta costaba 0,4 s)
        raise geo.ErrorGeometria("La forma está vacía: sin geometría.")


def _diagonal_caja(caja):
    return float(np.linalg.norm(np.subtract(caja[1], caja[0]))) if caja else 0.0


def _medio_arista(arista):
    try:
        c = BRepAdaptor_Curve(arista)
        return _np(c.Value(0.5 * (c.FirstParameter() + c.LastParameter())))
    except Exception:  # noqa: BLE001 — arista sin curva 3D: el promedio de sus vértices
        pts = [_np(BRep_Tool.Pnt_s(TopoDS.Vertex(v))) for v in _unicas(arista, TopAbs_VERTEX)]
        return np.mean(pts, axis=0) if pts else None


def _segmentos_arista(arista, deflexion):
    pol = geo.polilinea_arista(arista, deflexion)
    if len(pol) < 2:
        return None
    return np.repeat(np.asarray(pol, float), 2, axis=0)[1:-1]


def _punto_en(forma):
    """Punto SOBRE la forma cercano a su centro (el centro de masa de una cara curva cae fuera de ella)."""
    caja = geo.caja_envolvente(forma)
    if caja is None:
        return None
    p = (np.array(caja[0]) + np.array(caja[1])) / 2
    try:
        props = geo.propiedades_superficie(forma)
        if props.Mass() > 1e-15:
            p = _np(props.CentreOfMass())
        d = BRepExtrema_DistShapeShape(BRepBuilderAPI_MakeVertex(gp_Pnt(*map(float, p))).Vertex(), forma)
        if d.IsDone() and d.NbSolution():
            return _np(d.PointOnShape2(1))
    except Exception:  # noqa: BLE001 — sin proyección vale el centro
        pass
    return p


def _area(forma):
    return abs(geo.propiedades_superficie(forma).Mass())


# ---------------------------------------------------------------- topología B-rep
def _caras_de(vecinas, i):
    """Caras distintas que comparten la arista i del mapa arista → caras (una costura aparece dos veces)."""
    unicas = []
    for f in geo.lista_occ(vecinas.FindFromIndex(i)):
        if not any(f.IsSame(g) for g in unicas):
            unicas.append(f)
    return unicas


def _topologia(forma):
    """Aristas libres (de una sola cara, sin contar las costuras de caras periódicas), no manifold (más de dos
    caras), sueltas (sin cara), cáscaras abiertas y sólidos de una forma B-rep."""
    vecinas = IndexedDataMap_TopoDS_Shape_List_TopoDS_Shape_TopTools_ShapeMapHasher()
    TopExp.MapShapesAndAncestors_s(forma, TopAbs_EDGE, TopAbs_FACE, vecinas)
    libres, no_manifold, sueltas, dobles = [], [], 0, []
    for i in range(1, vecinas.Size() + 1):
        arista = TopoDS.Edge(vecinas.FindKey(i))
        if BRep_Tool.Degenerated_s(arista):
            continue
        caras = _caras_de(vecinas, i)
        if not caras:
            sueltas += 1
        elif len(caras) == 1:
            if not BRep_Tool.IsClosed_s(arista, TopoDS.Face(caras[0])):
                libres.append(arista)
        elif len(caras) > 2:
            no_manifold.append((arista, len(caras)))
        else:
            dobles.append((i, arista))
    cascaras = [TopoDS.Shell(s) for s in _unicas(forma, TopAbs_SHELL)]
    abiertas = [s for s in cascaras if BRepCheck_Shell(s).Closed(True) != BRepCheck_Status.BRepCheck_NoError]
    solidos = geo.solidos(forma)
    return {"vecinas": vecinas, "libres": libres, "no_manifold": no_manifold, "sueltas": sueltas, "dobles": dobles,
            "cascaras": cascaras, "abiertas": abiertas, "solidos": solidos,
            "cerrado": bool(solidos) and not libres and not abiertas}


def es_estanca(forma):
    """True si el cuerpo es estanco: B-rep con sólidos, sin aristas libres ni cáscaras abiertas; malla cerrada y
    orientada (cada arista entre dos triángulos que la recorren en sentidos opuestos)."""
    if isinstance(forma, ml.Malla):
        return forma.es_cerrada()
    _exigir_forma(forma)
    return _topologia(forma)["cerrado"]


# ---------------------------------------------------------------- validez (BRepCheck con detalle)
def _textos_estados(estados):
    textos = []
    for s in estados:
        if s == BRepCheck_Status.BRepCheck_NoError:
            continue
        t = _ESTADOS.get(s.name, s.name.replace("BRepCheck_", ""))
        if t not in textos:
            textos.append(t)
    return textos


def _estados_cara(cara):
    """Estados de BRepCheck propios de una cara y de sus contornos (los que OCP deja leer de a uno)."""
    estados = []
    try:
        bf = BRepCheck_Face(cara)
        estados += [bf.IntersectWires(True), bf.ClassifyWires(True), bf.OrientationOfWires(True)]
        for w in _unicas(cara, TopAbs_WIRE):
            bw = BRepCheck_Wire(TopoDS.Wire(w))
            estados += [bw.Closed(True), bw.Closed2d(cara, True), bw.Orientation(cara, True),
                        bw.SelfIntersect(cara, TopoDS_Edge(), TopoDS_Edge(), True)]
    except Exception:  # noqa: BLE001 — una cara muy rota puede hacer fallar el chequeo detallado
        pass
    return estados


def _detalle_validez(forma, caras, topo):
    """Problemas que explican por qué BRepCheck marca la forma como inválida: caras (contornos que se cruzan,
    agujeros afuera, aristas fuera de tolerancia), cáscaras mal orientadas y sólidos mal armados."""
    problemas = []
    for cara in caras:
        cara = TopoDS.Face(cara)
        try:
            if BRepCheck_Analyzer(cara).IsValid():
                continue
        except Exception as e:  # noqa: BLE001 — B-323: BRepCheck puede lanzar; se dice en qué cara en vez de perder el informe
            problemas.append(_problema("cara_invalida", "error", f"BRepCheck falló al revisar esta cara ({e}).",
                                       _punto_en(cara)))
            continue
        textos = _textos_estados(_estados_cara(cara))
        detalle = ", ".join(textos) if textos else "aristas o vértices fuera de tolerancia (la curva no coincide " \
                                                     "con la superficie)"
        problemas.append(_problema("cara_invalida", "error", f"Cara inválida: {detalle}.", _punto_en(cara)))
    for cascara in topo["cascaras"]:
        try:
            orient = BRepCheck_Shell(cascara).Orientation(True)
        except Exception:  # noqa: BLE001
            continue
        textos = _textos_estados([orient])
        if textos:
            problemas.append(_problema("cascara_invalida", "error", f"Cáscara inválida: {', '.join(textos)}.",
                                       _punto_en(cascara)))
    if not problemas:
        for solido in topo["solidos"]:
            try:
                if BRepCheck_Analyzer(solido).IsValid():
                    continue
                texto = "Sólido inválido: las cáscaras están mal armadas o anidadas."
            except Exception as e:  # noqa: BLE001 — B-355 (B-323): BRepCheck también puede lanzar a nivel sólido
                texto = f"BRepCheck falló al revisar este sólido ({e})."
            problemas.append(_problema("solido_invalido", "error", texto, _punto_en(solido)))
    if not problemas:
        problemas.append(_problema("invalido", "error", "El kernel marca la forma como inválida (sin más detalle).",
                                   _punto_en(forma)))
    return problemas


# ---------------------------------------------------------------- autointersecciones
def _punto_comun(formas):
    if len(formas) >= 2:
        try:
            d = BRepExtrema_DistShapeShape(formas[0], formas[1])
            if d.IsDone() and d.NbSolution():
                return (_np(d.PointOnShape1(1)) + _np(d.PointOnShape2(1))) / 2
        except Exception:  # noqa: BLE001
            pass
    return _punto_en(formas[0]) if formas else None


def _analizador_autointersecciones(forma, paralelo=False):
    analizador = BOPAlgo_ArgumentAnalyzer()
    analizador.SetShape1(forma)
    analizador.SelfInterMode = True
    analizador.SetRunParallel(paralelo)
    analizador.Perform()
    return analizador


def _es_redondeo_de_esquina(cara_esfera, esfera, cara_cilindro, cilindro):
    """B-475: True si la cara esférica y la cilíndrica solo pueden tocarse en el arco que comparten. Con el mismo radio y
    el centro sobre el eje, las dos superficies se tocan únicamente en el círculo del centro (la distancia de un punto de
    la esfera al eje es r·sen θ). Basta entonces que la cara cilíndrica (bordes: rectas paralelas al eje y arcos
    perpendiculares) quede de un solo lado de ese círculo y que sus arcos sobre él sean aristas de la cara esférica."""
    eje = cilindro.Axis()
    origen, d = np.array(eje.Location().Coord()), np.array(eje.Direction().Coord())
    centro = np.array(esfera.Location().Coord()) - origen
    altura = centro @ d
    if abs(cilindro.Radius() - esfera.Radius()) > 1e-7 or np.linalg.norm(centro - altura * d) > 1e-7:
        return False
    de_la_esfera = list(geo._explorar(cara_esfera, TopAbs_EDGE))
    lados, compartidas = set(), False
    for a in geo._explorar(cara_cilindro, TopAbs_EDGE):
        curva = BRepAdaptor_Curve(TopoDS.Edge(a))
        if curva.GetType() == GeomAbs_Line and abs(np.dot(curva.Line().Direction().Coord(), d)) > 1 - 1e-12:
            continue
        if curva.GetType() != GeomAbs_Circle or abs(np.dot(curva.Circle().Axis().Direction().Coord(), d)) < 1 - 1e-12:
            return False
        h = (np.array(curva.Circle().Location().Coord()) - origen) @ d - altura
        if abs(h) > 1e-7:
            lados.add(h > 0)
        elif any(a.IsSame(b) for b in de_la_esfera):
            compartidas = True
        else:
            return False
    return compartidas and len(lados) < 2


def _sin_esquinas_redondeadas(forma):
    """B-475: dos compuestos que juntos cubren todos los pares de caras de `forma` menos esfera–cilindro, o None. Solo si
    TODO par esfera–cilindro que se puede tocar es el redondeo de una esquina (no puede cruzarse): esos pares tangentes
    eran el 80-95 % del análisis de un empalme en todas las aristas (131 → 14 ms en una caja, r39). Solo para caras sueltas
    (lo que arma el control del empalme): con sólidos, BOPAlgo además ve uno metido dentro de otro."""
    if geo.solidos(forma):
        return None
    caras = [(c, BRepAdaptor_Surface(c)) for c in geo.caras(forma)]
    esferas = [(c, s.Sphere()) for c, s in caras if s.GetType() == GeomAbs_Sphere]
    cilindros = [(c, s.Cylinder(), geo.caja_aproximada(c)) for c, s in caras if s.GetType() == GeomAbs_Cylinder]
    if not esferas or not cilindros:
        return None
    for cara_e, esfera in esferas:
        caja = geo.caja_aproximada(cara_e)
        for cara_c, cilindro, caja_c in cilindros:
            if geo.cajas_se_tocan(caja, caja_c, 1e-3) and not _es_redondeo_de_esquina(cara_e, esfera, cara_c, cilindro):
                return None
    return tuple(geo.compuesto([c for c, s in caras if s.GetType() != tipo])
                 for tipo in (GeomAbs_Sphere, GeomAbs_Cylinder))


def _autointersecciones(forma, limite, *, partir=False):
    """(cantidad, problemas, completo) del análisis de autointersección de BOPAlgo_ArgumentAnalyzer (el que usa
    FreeCAD en Check Geometry › «Run BOP check»)."""
    if partir:
        division = geo._dividir_para_malla(forma)
        if division is not None:
            try:
                # P-210: probar el mismo BOP sobre el lateral subdividido. Si hay un hallazgo o fallo, contar y
                # ubicar en el original: las costuras agregadas no son entidades del cuerpo que se revisa.
                if not _analizador_autointersecciones(division[0]).HasFaulty():
                    return 0, [], True
            except Exception:  # noqa: BLE001 — si el análisis de la copia falla, se usa el original
                pass
    try:
        mitades = _sin_esquinas_redondeadas(forma)
        # solo vale el «limpio»: con un hallazgo se cuenta y ubica sobre la forma entera, como siempre
        if mitades and not any(_analizador_autointersecciones(m).HasFaulty() for m in mitades):
            return 0, [], True
    except Exception:  # noqa: BLE001 — vía rápida (B-453): si falla, el análisis entero
        pass
    # B-1062: en una forma libre el análisis en paralelo es ~5 veces más rápido; si no llega a completarse
    # (la cadena de una rosca lo aborta), se repite en serie como siempre.
    paralelo = geo.PARALELO and geo.es_forma_libre(forma)
    resultado = _contar_autointersecciones(_analizador_autointersecciones(forma, paralelo), limite)
    if paralelo and not resultado[2]:
        resultado = _contar_autointersecciones(_analizador_autointersecciones(forma), limite)
    if resultado[0] and _cruce_solo_por_costura(forma):
        return 0, [], True
    return resultado


def _cruce_solo_por_costura(forma):
    """B-1059: BOPAlgo cuenta como cruce una cara que se cierra sobre sí misma (el solevado cerrado de 4 círculos
    radiales es UNA cara tipo toro y toca su propia costura). Partida en caras sencillas no hay cruces: era costura.
    Un cruce real sigue marcado en la copia partida; solo se paga cuando ya hubo un hallazgo."""
    try:
        from OCP.ShapeUpgrade import ShapeUpgrade_ShapeDivideClosed      # local: solo cuando ya hubo un hallazgo
        division = ShapeUpgrade_ShapeDivideClosed(forma)
        division.Perform()
        partida = division.Result()
        if len(geo.caras(partida)) <= len(geo.caras(forma)):
            return False                                   # no había nada que partir: el hallazgo es real
        return not _analizador_autointersecciones(partida).HasFaulty()
    except Exception:  # noqa: BLE001 — si no se puede partir, el hallazgo queda como estaba
        return False


def _contar_autointersecciones(analizador, limite):
    if not analizador.HasFaulty():
        return 0, [], True
    cantidad, problemas, completo = 0, [], True
    for r in analizador.GetCheckResult():
        estado = r.GetCheckStatus()
        if estado != BOPAlgo_CheckStatus.BOPAlgo_SelfIntersect:
            completo = completo and estado != BOPAlgo_CheckStatus.BOPAlgo_OperationAborted
            continue
        cantidad += 1
        if len(problemas) < limite:
            formas = list(r.GetFaultyShapes1())
            entre = " y ".join(_NOMBRE_TIPO.get(f.ShapeType(), "forma") for f in formas[:2]) or "formas"
            problemas.append(_problema("autointerseccion", "error", f"Autointersección entre {entre}.",
                                       _punto_comun(formas)))
    return cantidad, problemas, completo


_POLOS_EN_HIJO = 2000    # FL-15: un barrido con empalme suma ~600 polos (0,5 s); una rosca modelada 6400-8500 (17-26 s)


def _pocos_polos(forma):
    """Todas las caras libres son B-spline (o el desfase de una, como deja el vaciado), ninguna el filete reglado de una
    rosca, y entre todas no pasan de `_POLOS_EN_HIJO` polos. B-620: una reglada que no enrosca (una solevación reglada,
    una extrusión de spline de un .f3d) se analiza en el trabajador: aparte abría otro proceso por cuerpo (1,4 s contra
    0,27 s en la VPS, varios segundos en Windows; la previa de un Vaciado de 2 cuerpos tardaba ~19 s)."""
    from .solidos_modificar import _es_filete     # local: solidos_modificar carga medio núcleo
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.GeomAbs import GeomAbs_BSplineSurface, GeomAbs_OffsetSurface
    total = 0
    for c in geo.caras(forma):
        sup = BRepAdaptor_Surface(c)
        if sup.GetType() in geo._ANALITICAS:
            continue
        if sup.GetType() == GeomAbs_OffsetSurface:
            sup = sup.BasisSurface()
        if sup.GetType() != GeomAbs_BSplineSurface:
            return False
        b = sup.BSpline()
        if min(b.NbUPoles(), b.NbVPoles()) == 2 and _es_filete(c):
            return False        # B-570: la hélice reglada de una rosca modelada (B-386): BOPAlgo puede no terminar
        total += b.NbUPoles() * b.NbVPoles()
        if total > _POLOS_EN_HIJO:
            return False
    return True


def _autointersecciones_seguras(forma, limite, plazo, *, partir=False):
    """Igual que `_autointersecciones`, pero las formas con caras libres (B-spline: roscas modeladas, solevados) van a
    un proceso aparte con tope de `plazo` segundos: ahí el análisis puede no terminar nunca y congelaba la ventana
    (T-01 de la prueba de tortura). Si pasa el tope no hay conteo (None) y queda un aviso. La misma forma que ya pasó
    un tope igual o mayor no se vuelve a esperar (T-21: una rosca modelada necesita más de 300 s; el tope entero se
    perdía en cada revisión)."""
    if not geo.es_forma_libre(forma):
        return _autointersecciones(forma, limite)
    if aislado.EN_HIJO and not aislado.EN_VACIADO and (geo._apta_para_integral_fina(forma) or _pocos_polos(forma)):
        # B-462: ya en el proceso aparte, una forma libre chica se analiza ahí (otro proceso más costaba ~1,5-2 s por
        # paso al abrir, recalcular o editar un documento: FL-15); las de muchos polos (roscas modeladas, T-01) siguen
        # aisladas. Si el análisis falla acá, va al proceso aparte como siempre.
        try:
            return _autointersecciones(forma, limite)
        except Exception:  # noqa: BLE001 — vía rápida: si falla, el camino de siempre
            pass
    if aislado.EN_PREVIA:       # B-644: igual que un tope agotado, pero sin esperarlo (5 s por paso del arrastre)
        return None, [], False
    clave = hash(forma), partir
    previo = _AGOTADAS.get(clave)
    if previo is not None and time.monotonic() - previo[2] > VENCE_AGOTADA:
        previo = None
    try:
        if previo is not None and previo[0].IsSame(forma) and plazo <= previo[1]:
            raise aislado.TiempoAgotado(f"ya pasó de {previo[1]:.3g} s en una revisión anterior de este cuerpo"
                                        .replace(".", ","))
        cantidad, problemas, completo = aislado.correr("autointersecciones", forma, plazo, limite=limite, partir=partir)
    except aislado.TareaAislada as e:
        if isinstance(e, aislado.TiempoAgotado) and plazo > 0 and (previo is None or plazo > previo[1]):
            _AGOTADAS[clave] = (forma, plazo, time.monotonic())       # guarda la forma: su dirección no se reutiliza mientras esté
            while len(_AGOTADAS) > _MAX_AGOTADAS:
                del _AGOTADAS[next(iter(_AGOTADAS))]
        aviso = _problema("autointerseccion_omitida", "aviso", f"No se revisaron las autointersecciones: {e}. "
                          "Pasa con roscas modeladas y superficies B-spline muy densas; se puede desactivar esta "
                          "revisión para no esperar.")
        if e.motivo:
            aviso["corte"] = e.motivo
        return None, [aviso], False
    return cantidad, [{**p, "punto": None if p["punto"] is None else tuple(p["punto"])} for p in problemas], completo


def exigir_sin_corte(problemas, accion):
    """B-2056: para quien rechaza sin conteo: si la revisión se cortó por tiempo o memoria, el error dice eso."""
    if problemas and problemas[0].get("corte"):
        raise geo.ErrorRecursos(f"{accion}: {problemas[0]['corte']}.")


def _cruce_solo_por_tolerancia(forma, plazo):
    """B-2037: en una pared desfasada los vértices quedan más finos (1e-7) que sus aristas y BOPAlgo marca cruces que no
    existen (la L que gira, vaciada 1 mm: 2; con malla de 0,005 mm, 0). Si con 0,1 µm de tolerancia desaparecen todos,
    era ruido. Un análisis cortado no alcanza para decirlo."""
    try:
        copia = BRepBuilderAPI_Copy(forma).Shape()
        ShapeFix_ShapeTolerance().LimitTolerance(copia, 1e-4)
        cantidad, _, completo = _autointersecciones_seguras(copia, 1, plazo)
        return completo and cantidad == 0
    except Exception:  # noqa: BLE001 — sin la copia, el hallazgo queda como estaba
        return False


# ---------------------------------------------------------------- revisar (B-rep)
def _revisar_brep(forma, autointersecciones, tolerancia_maxima, max_problemas, plazo):
    _exigir_forma(forma)
    caja = geo.caja_envolvente(forma)
    diag = _diagonal_caja(caja) or 1.0
    deflexion = max(diag / 400.0, 1e-4)
    caras = _unicas(forma, TopAbs_FACE)
    aristas = _unicas(forma, TopAbs_EDGE)
    vertices = _unicas(forma, TopAbs_VERTEX)
    topo = _topologia(forma)
    try:
        valido, fallo = geo._brepcheck_estable(forma), None  # B-903: revisar corre el chequeo completo, sin la caché de es_valida
    except Exception as e:  # noqa: BLE001 — B-323: ni el reintento en serie pudo; el informe sigue, cara por cara
        valido, fallo = False, e
    # Cada tipo de problema se arma (con su ubicación) hasta `max_problemas` veces: los demás no entrarían en la
    # lista final, que conserva el orden dentro de cada gravedad; los conteos son siempre completos.
    problemas = [] if valido else _detalle_validez(forma, caras, topo)
    if fallo is not None:
        problemas.insert(0, _problema("invalido", "error", f"BRepCheck falló al revisar la forma ({fallo}); sigue el "
                                      "detalle cara por cara.", _punto_en(forma)))
    for arista in topo["libres"][:max_problemas]:
        problemas.append(_problema("arista_libre", "error" if topo["solidos"] else "aviso",
                                   "Arista libre (abierta): borde de una sola cara.", _medio_arista(arista),
                                   _segmentos_arista(arista, deflexion)))
    for arista, n in topo["no_manifold"][:max_problemas]:
        problemas.append(_problema("arista_no_manifold", "error", f"Arista no manifold: la comparten {n} caras.",
                                   _medio_arista(arista), _segmentos_arista(arista, deflexion), valor=n))
    n_auto, completo = None, True
    if autointersecciones:
        try:
            partir = valido and topo["cerrado"] and forma.ShapeType() == TopAbs_SOLID and len(caras) == 3
            n_auto, extra, completo = _autointersecciones_seguras(forma, max_problemas, plazo, partir=partir)
            if n_auto and completo and _cruce_solo_por_tolerancia(forma, plazo):
                n_auto, extra = 0, []
            problemas += extra
        except Exception:  # noqa: BLE001 — el análisis booleano puede fallar en formas muy rotas
            n_auto, completo = None, False
    degeneradas = [c for c in caras if _area(c) <= _AREA_DEGENERADA * diag * diag]
    for cara in degeneradas[:max_problemas]:
        problemas.append(_problema("cara_degenerada", "error", "Cara degenerada: su área es casi cero.",
                                   _punto_en(cara)))
    diminutas = [(a, geo.longitud(a)) for a in map(TopoDS.Edge, aristas) if not BRep_Tool.Degenerated_s(a)]
    diminutas = [(a, largo) for a, largo in diminutas if largo < LARGO_DIMINUTO]
    for a, largo in diminutas[:max_problemas]:
        problemas.append(_problema("arista_diminuta", "aviso", f"Arista diminuta: {_n(largo)} mm.", _medio_arista(a),
                                   valor=largo))
    tol_v = [BRep_Tool.Tolerance_s(TopoDS.Vertex(v)) for v in vertices]
    tol_a = [BRep_Tool.Tolerance_s(TopoDS.Edge(a)) for a in aristas]
    tol_c = [BRep_Tool.Tolerance_s(TopoDS.Face(c)) for c in caras]
    altas = 0
    for nombre, lista, tolerancias, punto in (
            ("vértice", vertices, tol_v, lambda s: _np(BRep_Tool.Pnt_s(TopoDS.Vertex(s)))),
            ("arista", aristas, tol_a, lambda s: _medio_arista(TopoDS.Edge(s))),
            ("cara", caras, tol_c, _punto_en)):
        for s, t in zip(lista, tolerancias, strict=True):
            if tolerancia_maxima is not None and t > tolerancia_maxima:
                if altas < max_problemas:
                    problemas.append(_problema("tolerancia_alta", "aviso", f"Tolerancia de {nombre} alta: {_n(t)} mm.",
                                               punto(s), valor=t))
                altas += 1
    solidos = topo["solidos"]
    sobran = lambda n: max(0, n - max_problemas)  # noqa: E731 — problemas contados que no se armaron
    errores = sobran(len(topo["no_manifold"])) + sobran(len(degeneradas)) + (n_auto or 0) - sum(
        p["tipo"] == "autointerseccion" for p in problemas)
    avisos = sobran(len(diminutas)) + sobran(altas)
    if solidos:
        errores += sobran(len(topo["libres"]))
    else:
        avisos += sobran(len(topo["libres"]))
    informe = _cerrar_informe({
        "tipo_cuerpo": "brep", "valido": valido, "cerrado": topo["cerrado"], "solidos": len(solidos),
        "cascaras": len(topo["cascaras"]), "cascaras_abiertas": len(topo["abiertas"]), "caras": len(caras),
        "aristas": len(aristas), "vertices": len(vertices), "aristas_libres": len(topo["libres"]),
        "aristas_no_manifold": len(topo["no_manifold"]), "aristas_sueltas": topo["sueltas"],
        "autointersecciones": n_auto, "autointersecciones_completo": completo,
        "caras_degeneradas": len(degeneradas), "aristas_diminutas": len(diminutas), "tolerancias_altas": altas,
        "tolerancias": {"vertice": max(tol_v, default=0.0), "arista": max(tol_a, default=0.0),
                        "cara": max(tol_c, default=0.0)},
        "volumen": geo.volumen(forma) if solidos else None, "area": geo.area(forma), "caja": caja,
    }, problemas, max_problemas, errores, avisos)
    # B-173: BRepCheck no ve autointersecciones. Las aristas no manifold de una tangencia siguen valiendo (B-107).
    informe["valido"] = valido and not n_auto
    return informe


def _cerrar_informe(informe, problemas, max_problemas, errores_sin_armar=0, avisos_sin_armar=0):
    """Ordena los problemas (errores primero, sin cambiar el orden dentro de cada gravedad), deja los primeros
    `max_problemas` y cuenta todos: los armados más los que se contaron sin armar (más allá del tope por tipo)."""
    orden = {"error": 0, "aviso": 1}
    problemas = sorted(problemas, key=lambda p: orden.get(p["gravedad"], 2))
    informe["problemas"] = problemas[:max_problemas]
    informe["errores"] = sum(1 for p in problemas if p["gravedad"] == "error") + errores_sin_armar
    informe["avisos"] = sum(1 for p in problemas if p["gravedad"] == "aviso") + avisos_sin_armar
    informe["truncado"] = informe["errores"] + informe["avisos"] > len(informe["problemas"])
    return informe


# ---------------------------------------------------------------- revisar (malla)
def _grupos_aristas(aristas, n_vertices):
    """Índices de `aristas` (Kx2 de vértices) agrupados por cadenas conectadas (un agujero, un borde)."""
    if not len(aristas):
        return []
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    grafo = coo_matrix((np.ones(len(aristas)), (aristas[:, 0], aristas[:, 1])), shape=(n_vertices, n_vertices))
    _, etiqueta = connected_components(grafo, directed=False)
    por_arista = etiqueta[aristas[:, 0]]
    return [np.flatnonzero(por_arista == e) for e in np.unique(por_arista)]


def _problemas_aristas_malla(v, aristas, tipo, gravedad, texto):
    """Un problema por cadena de aristas conectadas, con el centro y los segmentos para resaltarla."""
    salida = []
    for grupo in _grupos_aristas(aristas, len(v)):
        pares = aristas[grupo]
        segmentos = v[pares].reshape(-1, 3)
        n = len(grupo)
        salida.append(_problema(tipo, gravedad, texto.format(n=n, s="" if n == 1 else "s"), segmentos.mean(0),
                                segmentos, valor=n))
    return salida


def _revisar_malla(m, max_problemas):
    v, c = m.vertices, m.caras
    if not len(c):
        raise geo.ErrorGeometria("La malla está vacía: sin triángulos.")
    info = ml.analizar(m)
    topo = ml._Topo(c, len(v))
    problemas = []
    libres = topo.aristas[topo.cuenta == 1]
    problemas += _problemas_aristas_malla(v, libres, "arista_libre", "error",
                                          "Borde abierto: {n} arista{s} de un solo triángulo.")
    no_manifold = topo.aristas[topo.cuenta > 2]
    problemas += _problemas_aristas_malla(v, no_manifold, "arista_no_manifold", "error",
                                          "No manifold: {n} arista{s} compartida{s} por más de dos triángulos.")
    _f1, _f2, mismo, ids = topo.pares()
    invertidas = topo.aristas[np.unique(ids[mismo])] if mismo.any() else np.zeros((0, 2), np.int64)
    problemas += _problemas_aristas_malla(v, invertidas, "normales_invertidas", "error",
                                          "Normales invertidas: {n} arista{s} entre triángulos de orientación "
                                          "opuesta.")
    diag = ml._diagonal(v) or 1.0
    degenerados = np.flatnonzero((c[:, 0] == c[:, 1]) | (c[:, 1] == c[:, 2]) | (c[:, 0] == c[:, 2])
                                 | (m.areas_caras() <= (1e-9 * diag) ** 2))
    centros = m.triangulos().mean(1)
    for k in degenerados[:max_problemas]:
        problemas.append(_problema("cara_degenerada", "error", "Triángulo degenerado: área casi cero.", centros[k]))
    volumen = info["volumen"]
    if info["cerrada"] and volumen < 0:
        problemas.append(_problema("volumen_negativo", "error", "Las normales apuntan hacia adentro (volumen "
                                   "negativo).", v[np.unique(c)].mean(0)))
    caja = m.caja()
    valido = not len(no_manifold) and not len(degenerados) and not len(invertidas) and not (
        info["cerrada"] and volumen < 0)
    return _cerrar_informe({
        "tipo_cuerpo": "malla", "valido": valido, "cerrado": bool(info["cerrada"]), "solidos": None,
        "cascaras": info["cascaras"], "cascaras_abiertas": int((~ml._cascaras(c, len(v))[1]).sum()),
        "caras": len(c), "aristas": len(topo.aristas), "vertices": len(v), "aristas_libres": len(libres),
        "aristas_no_manifold": len(no_manifold), "aristas_sueltas": 0, "autointersecciones": None,
        "autointersecciones_completo": False, "caras_degeneradas": len(degenerados), "aristas_diminutas": 0,
        "tolerancias_altas": 0, "tolerancias": None, "normales_invertidas": len(invertidas),
        "volumen_negativo": bool(info["cerrada"] and volumen < 0),
        "volumen": abs(volumen) if info["cerrada"] else None, "area": info["area"], "caja": caja,
    }, problemas, max_problemas, max(0, len(degenerados) - max_problemas))


def revisar(forma, *, autointersecciones=True, tolerancia_maxima=TOLERANCIA_ALTA, max_problemas=MAX_PROBLEMAS,
            hasta=None):
    """Revisar geometría (FreeCAD Part › Check Geometry; Rhino ShowEdges): diagnóstico de un cuerpo.

    `forma`: forma OCC (sólido, superficie, compuesto) o `nucleo.malla.Malla`. Devuelve un dict con:
    "valido" (BRepCheck y sin autointersecciones; en mallas: sin no manifold, degenerados ni normales invertidas), "cerrado" (estanco),
    conteos ("solidos", "cascaras", "cascaras_abiertas", "caras", "aristas", "vertices", "aristas_libres",
    "aristas_no_manifold", "autointersecciones" —None si no se revisaron o en mallas—, "caras_degeneradas",
    "aristas_diminutas", "tolerancias_altas"), "tolerancias" máximas {"vertice", "arista", "cara"} (None en
    mallas), "volumen" (None si no es cerrado), "area", "caja" y "problemas" (los primeros `max_problemas`,
    errores primero; "truncado" dice si había más; "errores" y "avisos" los cuentan a todos).
    `autointersecciones=False` saltea BOPAlgo_ArgumentAnalyzer (lo más lento en piezas grandes). Con caras libres
    (B-spline) corre en un proceso aparte con tope de `PLAZO_AUTOINTERSECCION` s, o hasta el instante `hasta`
    (time.monotonic) si es antes: así revisar muchos cuerpos seguidos no se come minutos. Si no termina, queda
    "autointersecciones" en None y un aviso "autointerseccion_omitida".
    `tolerancia_maxima` (mm): tolerancias mayores se avisan; None no las avisa.
    """
    if int(max_problemas) < 0:
        raise geo.ErrorGeometria("Cantidad máxima de problemas: negativa.")
    if isinstance(forma, ml.Malla):
        return _revisar_malla(forma, int(max_problemas))
    plazo = PLAZO_AUTOINTERSECCION if hasta is None else min(PLAZO_AUTOINTERSECCION, hasta - time.monotonic())
    return _revisar_brep(forma, bool(autointersecciones), tolerancia_maxima, int(max_problemas), plazo)


# ---------------------------------------------------------------- impresión 3D
def _choques(o, d, tri, eps):
    """(t, j) del primer triángulo de `tri` (los arreglos de `_preparar`) que corta cada rayo; (inf, −1) si
    ninguno. En tandas de _PARES_POR_TANDA pares rayo-triángulo."""
    a, e1, e2, N, largo_n, aN, e2xa, axe1 = tri
    t_salida, j_salida = np.full(len(o), np.inf), np.full(len(o), -1, np.int64)
    paso = max(1, _PARES_POR_TANDA // max(len(a), 1))
    for i in range(0, len(o), paso):
        oo, dd = o[i:i + paso], d[i:i + paso]
        det = -(dd @ N.T)
        ok = np.abs(det) > 1e-9 * largo_n
        det = np.where(ok, det, 1.0)
        od = np.cross(oo, dd)
        u = (od @ e2.T - dd @ e2xa.T) / det
        v = (-(od @ e1.T) - dd @ axe1.T) / det
        t = (oo @ N.T - aN) / det
        t = np.where(ok & (u >= -1e-9) & (v >= -1e-9) & (u + v <= 1 + 1e-9) & (t > eps), t, np.inf)
        j = t.argmin(axis=1)
        mejor = t[np.arange(len(j)), j]
        t_salida[i:i + paso] = mejor
        j_salida[i:i + paso] = np.where(np.isfinite(mejor), j, -1)
    return t_salida, j_salida


def _orden_morton(puntos):
    """Orden de los puntos sobre la curva Z (código de Morton de 10 bits por eje): los consecutivos quedan cerca."""
    lo, hi = puntos.min(0), puntos.max(0)
    q = np.floor((puntos - lo) / np.maximum(hi - lo, 1e-300) * 1023).astype(np.int64)
    codigo = np.zeros(len(puntos), np.int64)
    for bit in range(10):
        for eje in range(puntos.shape[1]):
            codigo |= ((q[:, eje] >> bit) & 1) << (3 * bit + eje)
    return np.argsort(codigo, kind="stable")


def _preparar(a, e1, e2):
    N = np.cross(e1, e2)
    return a, e1, e2, N, np.linalg.norm(N, axis=1), np.einsum("ij,ij->i", a, N), np.cross(e2, a), np.cross(a, e1)


def _choques_paralelos(O, D, T, tri, eps, sanos, distancia, indice):
    """Los rayos son puntos en la proyección a lo largo de D: los fallos tampoco necesitan una pasada global."""
    eje = int(np.argmax(np.abs(D[0])))
    otros = [i for i in range(3) if i != eje]
    pendiente = D[0, otros] / D[0, eje]
    origen = T[0, 0]

    def proyectar(p):
        p = p - origen
        return p[..., otros] - p[..., eje, None] * pendiente

    planos, puntos = proyectar(T), proyectar(O)
    lo, hi = planos.min(axis=1), planos.max(axis=1)
    # Incluye los bordes que admite la tolerancia baricéntrica de _choques y el redondeo de la proyección.
    margen = 4e-9 * (hi - lo) + 16 * np.finfo(float).eps * max(np.abs(T).max(), np.abs(O).max())
    lo, hi = (lo - margen).T, (hi + margen).T
    orden = _orden_morton(puntos)
    for i in range(0, len(orden), _RAYOS_POR_TANDA):
        r = orden[i:i + _RAYOS_POR_TANDA]
        a, b = puntos[r].min(0), puntos[r].max(0)
        cand = np.flatnonzero((hi[0] >= a[0]) & (lo[0] <= b[0]) & (hi[1] >= a[1]) & (lo[1] <= b[1]))
        if len(cand):
            t, j = _choques(O[r], D[r], tuple(x[cand] for x in tri), eps)
            ok = j >= 0
            distancia[r[ok]], indice[r[ok]] = t[ok], sanos[cand[j[ok]]]


def primer_choque(origenes, direcciones, triangulos, eps):
    """(t, triángulo) del primer triángulo que corta cada rayo origen + t·dirección con t > eps; (inf, −1) si
    ninguno. `triangulos`: Tx3x3; direcciones unitarias.

    Möller–Trumbore vectorizado con una dirección por rayo (`analisis._rayos_chocan` es el caso de una dirección
    común): los productos mixtos se arman como (rayos x 3) @ (3 x triángulos), sin arreglos de rayos x triángulos
    x 3. Si comparten dirección, se filtra por la proyección de cada triángulo. Si no, la búsqueda va por alcances
    crecientes (diagonal/64, ×4 cada vez): cada tanda de rayos vecinos prueba solo los triángulos cuya caja toca la
    de sus segmentos. Un choque a menos del alcance ya es el más cercano; los demás pasan a la vuelta siguiente."""
    O = np.asarray(origenes, float).reshape(-1, 3)
    D = np.asarray(direcciones, float).reshape(-1, 3)
    T = np.asarray(triangulos, float).reshape(-1, 3, 3)
    distancia, indice = np.full(len(O), np.inf), np.full(len(O), -1, np.int64)
    if not len(O) or not len(T):
        return distancia, indice
    paralelos = len(D) == 1 and np.any(D)
    if len(D) == 1:                                  # como el BVH: una dirección vale para todos los rayos
        D = np.broadcast_to(D, O.shape)
    rs = nativo.disponible()
    if hasattr(rs, "Bvh"):                            # un .pyd viejo no la trae: rige numpy
        return rs.Bvh(np.ascontiguousarray(T)).primer_choque(np.ascontiguousarray(O), np.ascontiguousarray(D),
                                                              eps, 0.0, 1e-9)
    e1, e2 = T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]
    sanos = np.flatnonzero(np.linalg.norm(np.cross(e1, e2), axis=1) > 1e-300)
    if not len(sanos):
        return distancia, indice
    T, e1, e2 = T[sanos], e1[sanos], e2[sanos]
    todos = _preparar(T[:, 0], e1, e2)
    if paralelos:
        _choques_paralelos(O, D, T, todos, eps, sanos, distancia, indice)
        return distancia, indice
    lo_t, hi_t = T.min(axis=1), T.max(axis=1)
    diag = float(np.linalg.norm(hi_t.max(0) - lo_t.min(0))) or 1.0
    pendientes = _orden_morton(O)                     # rayos vecinos en la misma tanda: cajas chicas
    alcance = diag / 64
    while len(pendientes):
        final = alcance > 2 * diag
        quedan = []
        for i in range(0, len(pendientes), _RAYOS_POR_TANDA):
            r = pendientes[i:i + _RAYOS_POR_TANDA]
            o, d = O[r], D[r]
            if final:
                cand, tri = None, todos
            else:
                fin = o + d * alcance
                lo, hi = np.minimum(o, fin).min(0) - eps, np.maximum(o, fin).max(0) + eps
                cand = np.flatnonzero(np.all(hi_t >= lo, axis=1) & np.all(lo_t <= hi, axis=1))
                if not len(cand):
                    quedan.append(r)
                    continue
                tri = tuple(x[cand] for x in todos)
            t, j = _choques(o, d, tri, eps)
            ok = np.isfinite(t) if final else t <= alcance
            distancia[r[ok]] = t[ok]
            indice[r[ok]] = sanos[j[ok] if cand is None else cand[j[ok]]]
            quedan.append(r[~ok])
        pendientes = np.zeros(0, np.int64) if final else np.concatenate(quedan)
        alcance *= 4
    return distancia, indice


def espesores(m, *, muestras=MUESTRAS_ESPESOR, semilla=0):
    """Espesor de pared de una malla cerrada por rayos (como ThicknessAnalysis de Rhino o el espesor de la caja de
    impresión de Blender): desde `muestras` puntos al azar sobre la superficie (repartidos por área; semilla fija,
    el resultado se repite) se tira un rayo hacia adentro (−normal del triángulo) y el espesor es la distancia al
    primer triángulo que corta. Con mallas muy grandes se usan menos rayos (tope de _PARES_TOTALES).

    Devuelve (puntos Sx3, espesores S —nan donde el rayo no corta nada: malla abierta—, triángulo de cada punto S,
    triángulo opuesto S o −1). La precisión es la del teselado: exacta en caras planas."""
    tris = m.triangulos()
    normales = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
    largo = np.linalg.norm(normales, axis=1)
    diag = ml._diagonal(m.vertices) or 1.0
    candidatos = np.flatnonzero(largo > (1e-9 * diag) ** 2)
    if not len(candidatos):
        return np.zeros((0, 3)), np.zeros(0), np.zeros(0, np.int64), np.zeros(0, np.int64)
    s = min(int(muestras), max(200, int(_PARES_TOTALES // max(len(tris), 1))))
    azar = np.random.default_rng(semilla)
    origen = np.sort(azar.choice(candidatos, s, p=largo[candidatos] / largo[candidatos].sum()))
    r1, r2 = np.sqrt(azar.random(s)), azar.random(s)               # punto uniforme dentro del triángulo
    t = tris[origen]
    puntos = (1 - r1)[:, None] * t[:, 0] + (r1 * (1 - r2))[:, None] * t[:, 1] + (r1 * r2)[:, None] * t[:, 2]
    n = normales[origen] / largo[origen, None]
    distancia, opuesto = primer_choque(puntos, -n, tris, 1e-7 * diag)
    return puntos, np.where(np.isfinite(distancia), distancia, np.nan), origen, opuesto


def pared_con_area(cuantas, muestras, area):
    """¿`cuantas` muestras finas, de `muestras` repartidas en `area` mm², son algo más que un filo o una cresta de
    rosca? Unas pocas sueltas no son una pared: hace falta un área que se note. Lo usan la revisión y el visor 3D."""
    return cuantas > 3 and cuantas / muestras * area >= _AREA_FINA


def _zonas_finas(puntos, espesor, umbral, lado):
    """Zonas de pared más fina que `umbral`: las muestras finas a menos de `lado` mm unas de otras forman una
    zona (enlace simple: una pared fina grande queda en una sola, las dos caras de la pared también). [(índice de
    la muestra más fina, índices de las muestras)], de la más fina a la más gruesa."""
    finas = np.flatnonzero(np.nan_to_num(espesor, nan=np.inf) < umbral)
    if not len(finas):
        return []
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    from scipy.spatial import cKDTree
    n = len(finas)
    pares = cKDTree(puntos[finas]).query_pairs(lado, output_type="ndarray").reshape(-1, 2)
    _, zona = connected_components(coo_matrix((np.ones(len(pares)), (pares[:, 0], pares[:, 1])), shape=(n, n)),
                                   directed=False)
    salida = []
    for z in np.unique(zona):
        k = finas[zona == z]
        salida.append((int(k[np.argmin(espesor[k])]), k))
    return sorted(salida, key=lambda x: espesor[x[0]])


def _voladizos(m, angulo_voladizo):
    """[(área, centro, segmentos del contorno)] de las zonas en voladizo: triángulos cuya normal mira hacia
    abajo a menos de (90° − angulo_voladizo) de −Z, sin contar los apoyados en la cama (z mínima); cada zona es
    un grupo de triángulos vecinos."""
    tris = m.triangulos()
    n = m.normales_caras()
    areas = m.areas_caras()
    limite = math.cos(math.radians(90.0 - float(angulo_voladizo)))
    hacia_abajo = -n[:, 2]
    z0 = float(m.vertices[np.unique(m.caras), 2].min())
    tol = 1e-6 * (ml._diagonal(m.vertices) or 1.0) + 1e-9
    en_cama = np.all(tris[:, :, 2] <= z0 + tol, axis=1)
    mascara = (hacia_abajo > limite + 1e-12) & ~en_cama & (areas > 0)
    sel = np.flatnonzero(mascara)
    if not len(sel):
        return []
    etiqueta, _ = ml._cascaras(m.caras[sel], len(m.vertices))
    zonas = []
    for e in np.unique(etiqueta):
        k = sel[etiqueta == e]
        area = float(areas[k].sum())
        centro = (tris[k].mean(1) * areas[k, None]).sum(0) / max(area, 1e-300)
        topo = ml._Topo(m.caras[k], len(m.vertices))
        borde = topo.aristas[topo.cuenta == 1]
        zonas.append((area, centro, m.vertices[borde].reshape(-1, 3)))
    return sorted(zonas, key=lambda z: -z[0])


def _filosas_brep(topo, angulo_filoso):
    """[(arista, ángulo interior)] de las aristas convexas cuyo ángulo interior (el del material entre las dos
    caras) es menor que `angulo_filoso`: filos de cuchillo que una impresora no reproduce."""
    salida = []
    for i, arista in topo["dobles"]:
        caras = _caras_de(topo["vecinas"], i)
        f1, f2 = TopoDS.Face(caras[0]), TopoDS.Face(caras[1])
        try:
            curva = BRepAdaptor_Curve(arista)
            t = 0.5 * (curva.FirstParameter() + curva.LastParameter())
            n1, n2 = an._normal_en(f1, arista, t), an._normal_en(f2, arista, t)
        except Exception:  # noqa: BLE001 — arista sin curva en alguna de las caras
            continue
        if n1 is None or n2 is None:
            continue
        interior = 180.0 - math.degrees(math.acos(float(np.clip(n1 @ n2, -1.0, 1.0))))
        if interior < angulo_filoso and not an._es_concava(arista, topo["vecinas"].FindFromIndex(i)):
            salida.append((arista, interior))
    return salida


def _filosas_malla(m, angulo_filoso):
    """[(par de vértices, ángulo interior)] de las aristas convexas de la malla más agudas que `angulo_filoso`."""
    v, c = m.vertices, m.caras
    topo = ml._Topo(c, len(v))
    f1, f2, mismo, ids = topo.pares()
    if not len(f1):
        return []
    n = m.normales_caras()
    interior = 180.0 - np.degrees(np.arccos(np.clip(np.einsum("ij,ij->i", n[f1], n[f2]), -1.0, 1.0)))
    pares = topo.aristas[ids]
    opuesto = c[f2].sum(1) - pares.sum(1)                   # el vértice de f2 que no está en la arista
    diag = ml._diagonal(v) or 1.0
    convexa = np.einsum("ij,ij->i", n[f1], v[opuesto] - v[pares[:, 0]]) < -1e-9 * diag
    sel = np.flatnonzero(~mismo & convexa & (interior < angulo_filoso))
    return [(pares[k], float(interior[k])) for k in sel]


def revisar_impresion(forma, *, espesor_minimo=0.8, angulo_voladizo=45.0, angulo_filoso=20.0,
                      muestras=MUESTRAS_ESPESOR, max_problemas=MAX_PROBLEMAS):
    """Revisión de impresión 3D (Blender 3D Print Toolbox; Rhino ThicknessAnalysis) de una forma OCC o una Malla.

    - Espesor: rayos hacia adentro desde `muestras` puntos de la malla (la del cuerpo o su teselado); "espesor_minimo"
      es el menor medido y cada zona más fina que `espesor_minimo` (mm) es un problema "espesor_fino". Una zona sin
      ninguna muestra entre caras paralelas y sin área que se note (filo, cresta de rosca) no cuenta ni como mínimo.
    - Voladizos: zonas que miran hacia abajo más allá de `angulo_voladizo` (grados desde la vertical; 45° es lo
      habitual sin soportes), sin contar la cara apoyada en la cama: "area_voladizo" (mm²) y un problema
      "voladizo" (aviso) por zona.
    - Aristas filosas: convexas con ángulo interior menor que `angulo_filoso` (grados): problema "arista_filosa".
    - Abierto: un cuerpo no estanco no se puede imprimir (problema "abierto").
    Devuelve además "cerrado", "volumen", "area", "caja", "imprimible" (estanco y sin zonas finas) y, como
    `revisar`, "problemas" (los primeros `max_problemas`), "truncado", "errores" y "avisos".
    Limitación: el espesor por rayos mide de pared a pared en la dirección de la normal (no la esfera inscrita) y
    su precisión es la del teselado (exacta en caras planas).
    """
    if not espesor_minimo >= 0 or not math.isfinite(espesor_minimo):
        raise geo.ErrorGeometria("Espesor mínimo: debe ser mayor o igual a 0.")
    if not 0 < angulo_voladizo < 90:
        raise geo.ErrorGeometria("Ángulo de voladizo: entre 0° y 90°.")
    if not 0 <= angulo_filoso < 180:
        raise geo.ErrorGeometria("Ángulo de filo: entre 0° y 180°.")
    if int(muestras) < 1:
        raise geo.ErrorGeometria("Muestras: hace falta al menos 1.")
    max_problemas = int(max_problemas)
    if max_problemas < 0:
        raise geo.ErrorGeometria("Cantidad máxima de problemas: negativa.")
    problemas = []
    if isinstance(forma, ml.Malla):
        if not len(forma.caras):
            raise geo.ErrorGeometria("La malla está vacía: sin triángulos.")
        m, tipo_cuerpo = forma, "malla"
        cerrado = m.es_cerrada()
        volumen = abs(m.volumen()) if cerrado else None
        area, caja = m.area(), m.caja()
        todas = _filosas_malla(m, angulo_filoso)
        filosas = [(ang, m.vertices[par]) for par, ang in todas[:max_problemas]]
    else:
        _exigir_forma(forma)
        tipo_cuerpo = "brep"
        topo = _topologia(forma)
        cerrado = topo["cerrado"]
        caja = geo.caja_envolvente(forma)
        deflexion = max(_diagonal_caja(caja) / 400.0, 1e-4)
        volumen = geo.volumen(forma) if topo["solidos"] else None
        area = geo.area(forma)
        m = ml.desde_brep(forma, refinamiento="medio")
        todas = _filosas_brep(topo, angulo_filoso)
        filosas = [(ang, _segmentos_arista(a, deflexion)) for a, ang in todas[:max_problemas]]
    if not cerrado:
        centro = None if caja is None else (np.array(caja[0]) + np.array(caja[1])) / 2
        problemas.append(_problema("abierto", "error", "El cuerpo no es estanco (tiene bordes abiertos): no se puede "
                                   "imprimir así. Usá Reparar o revisá la geometría.", centro))
    puntos, espesor, origen, opuesto = espesores(m, muestras=muestras)
    normales = m.normales_caras()
    # Pegado a una arista aguda (un álabe inclinado cortado a ras) el rayo choca enseguida con la cara vecina, que no
    # mira de frente: eso no es una pared fina (B-76). Cuenta solo si la cara opuesta está a menos de 45° de
    # enfrentada; un filo más agudo que 45° se sigue marcando.
    con = opuesto >= 0
    de_frente = np.ones(len(espesor), bool)
    de_frente[con] = np.einsum("ij,ij->i", normales[origen[con]], normales[opuesto[con]]) < -_COS_ENFRENTADAS
    espesor = np.where(de_frente, espesor, np.nan)
    diag = _diagonal_caja(caja) or 1.0
    # B-2483: un filo o una cresta de rosca dan 0 mm entre caras en ángulo. Una pared fina de verdad tiene alguna
    # muestra entre caras paralelas (a menos de 10°) o, si es en cuña, un área que se nota.
    paralelas = np.zeros(len(espesor), bool)
    paralelas[con] = np.einsum("ij,ij->i", normales[origen[con]], normales[opuesto[con]]) < -_COS_PARALELAS
    zonas_finas = []
    for k, cuales in _zonas_finas(puntos, espesor, espesor_minimo, max(2.0 * espesor_minimo, diag / 50.0, 1e-6)):
        if paralelas[cuales].any() or pared_con_area(len(cuales), len(puntos), area):
            zonas_finas.append(k)
        else:
            espesor[cuales] = np.nan
    medidos = np.isfinite(espesor)
    minimo = float(np.nanmin(espesor)) if medidos.any() else None
    for k in zonas_finas:
        medio = puntos[k] - normales[origen[k]] * espesor[k] / 2          # el centro de la pared
        problemas.append(_problema("espesor_fino", "error", f"Pared de {_n(espesor[k])} mm (mínimo {_n(espesor_minimo)}"
                                   " mm).", medio, valor=espesor[k]))
    zonas = _voladizos(m, angulo_voladizo)
    for area_z, centro, borde in zonas:
        problemas.append(_problema("voladizo", "aviso", f"Voladizo de {_n(area_z)} mm² (más de "
                                   f"{_n(angulo_voladizo)}° desde la vertical): necesita soportes.", centro, borde,
                                   valor=area_z))
    for ang, segs in filosas:
        segs = None if segs is None else np.asarray(segs, float).reshape(-1, 3)
        problemas.append(_problema("arista_filosa", "aviso", f"Arista filosa: ángulo interior de {_n(ang)}°.",
                                   None if segs is None or not len(segs) else segs.mean(0), segs, valor=ang))
    return _cerrar_informe({
        "tipo_cuerpo": tipo_cuerpo, "cerrado": bool(cerrado), "volumen": volumen, "area": area, "caja": caja,
        "espesor_minimo": minimo, "umbral_espesor": float(espesor_minimo), "muestras": len(puntos),
        "zonas_finas": len(zonas_finas), "angulo_voladizo": float(angulo_voladizo),
        "puntos_finos": puntos[np.nan_to_num(espesor, nan=np.inf) < espesor_minimo],
        "espesores_finos": espesor[np.nan_to_num(espesor, nan=np.inf) < espesor_minimo],
        "area_voladizo": float(sum(z[0] for z in zonas)), "zonas_voladizo": len(zonas),
        "angulo_filoso": float(angulo_filoso), "aristas_filosas": len(todas),
        "imprimible": bool(cerrado) and not zonas_finas,
    }, problemas, max_problemas, 0, len(todas) - len(filosas))


# ---------------------------------------------------------------- reparar
def reparar(forma, *, tolerancia=0.01, coser=True, refinar=True, arreglar=True):
    """Reparar (FreeCAD Check Geometry › reparar, Set Tolerance y Refine Shape; «Hacer manifold» de la caja de
    impresión 3D de Blender). Devuelve una forma NUEVA (no toca la de entrada).

    B-rep, en este orden: `coser` (si tiene aristas libres: BRepBuilderAPI_Sewing con `tolerancia`; si queda
    estanco pasa a sólido, como `superficies.coser`), tolerancias (las mayores que `tolerancia` se bajan a
    `tolerancia`: Set Tolerance), `arreglar` (ShapeFix_Shape: orientación de caras, contornos, curvas sobre la
    cara, con `tolerancia` como máximo) y `refinar` (UnifySameDomain: une caras coplanares y aristas colineales).
    `tolerancia` en mm; 0 = sin tope (ShapeFix usa la del kernel y coser 1e-6 mm).
    Malla: `malla.reparar(tipo="coser_y_quitar")` (une vértices a menos de `tolerancia`, corrige degenerados,
    orienta las normales y cierra agujeros).
    """
    tol = float(tolerancia or 0.0)
    if tol < 0 or not math.isfinite(tol):
        raise geo.ErrorGeometria("Tolerancia de reparación: negativa.")
    if isinstance(forma, ml.Malla):
        return ml.reparar(forma, tipo="coser_y_quitar", tolerancia=tol if tol > 0 else None)
    _exigir_forma(forma)
    r = BRepBuilderAPI_Copy(forma).Shape()
    if coser and _topologia(r)["libres"]:
        from . import superficies as sf
        r = sf.coser([r], tol if tol > 0 else 1e-6)["forma"]
    if tol > 0:
        ShapeFix_ShapeTolerance().LimitTolerance(r, 0.0, tol)
    if arreglar:
        arreglo = ShapeFix_Shape(r)
        if tol > 0:
            arreglo.SetPrecision(min(tol, 1e-7))
            arreglo.SetMaxTolerance(tol)
        arreglo.Perform()
        r = arreglo.Shape()
    if refinar:
        r = geo.unificar_caras(r)
    if r is None or r.IsNull() or geo.esta_vacia(r):
        raise geo.ErrorGeometria("La reparación dejó la forma vacía.")
    return r


# ---------------------------------------------------------------- simulación de impresión y armado (visor 3D)
# Orientaciones en la cama: qué gira cada una al modelo (matrices de giro puro, filas = ejes de la cama).
ORIENTACIONES = {
    "parada": ("Como está", ((1, 0, 0), (0, 1, 0), (0, 0, 1))),
    "canto": ("De canto", ((1, 0, 0), (0, 0, -1), (0, 1, 0))),
    "vuelta": ("Dada vuelta", ((1, 0, 0), (0, -1, 0), (0, 0, -1))),
    "espalda": ("Sobre el otro canto", ((1, 0, 0), (0, 0, 1), (0, -1, 0))),
    "izquierda": ("Sobre un costado", ((0, 0, 1), (0, 1, 0), (-1, 0, 0))),
    "derecha": ("Sobre el otro costado", ((0, 0, -1), (0, 1, 0), (1, 0, 0))),
}
_AREA_ZONA = 15.0       # mm²: una zona rugosa o en voladizo más chica no arruina la pieza
_PUENTE_MAX = 16.0      # mm de luz (alcance ≤ la mitad) que una impresora salva sin soportes
_CAPAS_MAX = 400        # tope de capas del análisis (piezas altas: capas más gruesas)


def subdividir(triangulos, lado, tope=300_000):
    """Parte al medio la arista más larga de cada triángulo (Nx3x3) hasta que ninguna pase de `lado` mm o haya
    `tope` triángulos. Sirve para muestrear una superficie y para pintar solo una parte de una cara grande."""
    t = np.asarray(triangulos, float).reshape(-1, 3, 3)
    listos, cuantos = [], 0
    while len(t):
        largos = np.linalg.norm(t - np.roll(t, -1, axis=1), axis=2)       # aristas 01, 12, 20
        k = largos.argmax(1)
        partir = largos[np.arange(len(t)), k] > lado
        listos.append(t[~partir])
        cuantos += int((~partir).sum())
        t, k = t[partir], k[partir]
        if not len(t) or cuantos + 2 * len(t) > tope:
            listos.append(t)
            break
        i = np.arange(len(t))
        a, b, c = t[i, k], t[i, (k + 1) % 3], t[i, (k + 2) % 3]
        m = (a + b) / 2
        t = np.concatenate([np.stack([a, m, c], 1), np.stack([m, b, c], 1)])
    return np.concatenate(listos) if listos else t


def _corte(tris, z):
    """Segmentos (Sx2x2) del corte de una malla cerrada con el plano z."""
    d = tris[:, :, 2] - z
    arriba = d > 0
    n = arriba.sum(1)
    sel = (n == 1) | (n == 2)
    if not sel.any():
        return np.zeros((0, 2, 2))
    t, d, arriba, n = tris[sel], d[sel], arriba[sel], n[sel]
    solo = np.where(n[:, None] == 1, arriba, ~arriba).argmax(1)           # el vértice que quedó solo de su lado
    i = np.arange(len(t))
    puntas = []
    for j in (1, 2):
        o = (solo + j) % 3
        f = d[i, solo] / (d[i, solo] - d[i, o])
        puntas.append(t[i, solo, :2] + f[:, None] * (t[i, o, :2] - t[i, solo, :2]))
    return np.stack(puntas, 1)


def _rellenar(seg, origen, p, forma):
    """Máscara (filas = Y, columnas = X) del interior de los contornos `seg` (regla par-impar) en píxeles de `p` mm."""
    filas, cols = forma
    acum = np.zeros((filas, cols + 1), np.int32)
    s = (seg - origen) / p - 0.5                                          # centros de píxel en enteros
    y0, y1 = s[:, 0, 1], s[:, 1, 1]
    desde = np.ceil(np.minimum(y0, y1)).astype(int)
    cuantas = np.clip(np.ceil(np.maximum(y0, y1)).astype(int) - desde, 0, None)
    if cuantas.sum():
        k = np.repeat(np.arange(len(s)), cuantas)
        fila = desde[k] + np.arange(len(k)) - np.repeat(np.cumsum(cuantas) - cuantas, cuantas)
        x = s[k, 0, 0] + (fila - y0[k]) / (y1[k] - y0[k]) * (s[k, 1, 0] - s[k, 0, 0])
        np.add.at(acum, (np.clip(fila, 0, filas - 1), np.clip(np.ceil(x).astype(int), 0, cols)), 1)
    return (np.cumsum(acum[:, :cols], axis=1) & 1).astype(bool)


def simular_impresion(vertices, caras, *, angulo_voladizo=45.0, hasta=None):
    """Imprime capa por capa (FDM, apoyada en su Z mínima, como está girada) una malla CERRADA.

    De cada capa queda «en el aire» lo que se aleja de la capa de abajo más de lo que permite `angulo_voladizo`;
    según cuánto y cómo apoya es "isla" (no toca nada), "puente" (apoya de los dos lados), "leve" (≤ 55°),
    "rugoso" (≤ 66°) o "grave". Devuelve dict con "capa" (mm del análisis, más gruesa que la de imprimir),
    "zonas" [{clase, z0, z1, alcance, area}], "malas" (las que hay que mirar), "mascaras" para pintarlas,
    "apoyo" (mm²), "apoyo_medidas", "se_cae", "borde", "alto" y "completa" (False si venció `hasta`,
    instante de `time.monotonic`)."""
    from scipy import ndimage
    from scipy.spatial import ConvexHull, QhullError, cKDTree
    v = np.asarray(vertices, float)
    tris = v[np.asarray(caras, int)]
    lo, hi = tris.reshape(-1, 3).min(0), tris.reshape(-1, 3).max(0)
    alto = float(hi[2] - lo[2])
    ancho = float(max(hi[:2] - lo[:2]))
    p = max(float(np.clip(ancho / 700, 0.12, 0.6)), ancho / 1600)         # piezas enormes: la grilla no crece más
    h = max(alto / _CAPAS_MAX, 4 * p, 0.4)
    origen = lo[:2] - 2 * p
    forma = tuple(int(x) for x in np.ceil((hi[:2] - lo[:2]) / p).astype(int)[::-1] + 4)
    paso_h = h * math.tan(math.radians(angulo_voladizo)) + 0.35 * p       # lo que la capa de abajo sostiene
    zmin, zmax = tris[:, :, 2].min(1), tris[:, :, 2].max(1)

    def capa(z):
        seg = _corte(tris[(zmin <= z) & (zmax >= z)], z)
        return seg, _rellenar(seg, origen, p, forma)

    seg_previo, previo = capa(lo[2] + min(h, alto) / 2 + 1e-7)
    apoyo_mascara = previo
    zonas, mascaras, completa = [], [], True
    z = lo[2] + 1.5 * h + 1e-7
    while z < hi[2]:
        if hasta is not None and time.monotonic() > hasta:
            completa = False
            break
        seg, s = capa(z)
        nuevo = np.argwhere(s & ~previo)
        aire = np.zeros(forma, bool)
        if len(nuevo):
            d = np.full(len(nuevo), np.inf)
            if len(seg_previo):
                largo = np.linalg.norm(seg_previo[:, 1] - seg_previo[:, 0], axis=1)
                n = np.ceil(largo / (p / 2)).astype(int) + 1
                k = np.repeat(np.arange(len(n)), n)
                f = (np.arange(len(k)) - np.repeat(np.cumsum(n) - n, n)) / np.maximum(n[k] - 1, 1)
                borde = seg_previo[k, 0] + f[:, None] * (seg_previo[k, 1] - seg_previo[k, 0])
                d = cKDTree(borde).query(origen + (nuevo[:, ::-1] + 0.5) * p)[0]
            aire[tuple(nuevo[d > paso_h].T)] = True
        if aire.any():
            distancia = np.zeros(forma)
            distancia[tuple(nuevo.T)] = d
            etiquetas, _ = ndimage.label(aire, np.ones((3, 3)))
            sostenido = s & ~aire
            cuerpos, _ = ndimage.label(s, np.ones((3, 3)))
            con_apoyo = set(np.unique(cuerpos[sostenido]))
            for i, caja in enumerate(ndimage.find_objects(etiquetas), 1):
                caja = tuple(slice(max(c.start - 3, 0), c.stop + 3) for c in caja)
                comp = etiquetas[caja] == i
                area = float(comp.sum()) * p * p
                if area < 1.0:
                    continue
                alcance = float(distancia[caja][comp].max())
                anillo = ndimage.binary_dilation(comp, iterations=2) & ~comp
                apoyado = anillo & sostenido[caja]
                _, grupos = ndimage.label(apoyado, np.ones((3, 3)))
                if cuerpos[caja][comp][0] not in con_apoyo:
                    clase = "isla"
                elif alcance <= _PUENTE_MAX / 2 and (grupos >= 2 or apoyado.sum() > 0.75 * anillo.sum()):
                    clase = "puente"
                else:
                    grados = math.degrees(math.atan(alcance / h))
                    clase = "leve" if grados <= 55.5 else "rugoso" if grados <= 66.5 else "grave"
                for y in zonas:
                    if y["clase"] == clase and z - y["z1"] <= 3 * h:
                        y.update(z1=z - lo[2], alcance=max(y["alcance"], alcance), area=y["area"] + area)
                        break
                else:
                    zonas.append({"clase": clase, "z0": z - lo[2], "z1": z - lo[2], "alcance": alcance, "area": area})
                if clase in ("isla", "rugoso", "grave"):
                    mascaras.append((float(z), clase, caja, comp))
        previo, seg_previo = s, seg
        z += h
    malas = [z for z in zonas if z["clase"] == "isla" or (z["clase"] in ("rugoso", "grave") and z["area"] >= _AREA_ZONA)]
    # estabilidad: la huella de la primera capa contra el centro de masa (tetraedros con signo)
    t = tris - lo
    vol = np.einsum("ij,ij->i", t[:, 0], np.cross(t[:, 1], t[:, 2]))
    centro = (vol[:, None] * t.sum(1)).sum(0) / (4 * vol.sum()) + lo if abs(vol.sum()) > 1e-9 else (lo + hi) / 2
    pts = origen + (np.argwhere(apoyo_mascara)[:, ::-1] + 0.5) * p
    apoyo = float(len(pts)) * p * p
    se_cae, medidas = True, (0.0, 0.0)
    if len(pts) >= 3:
        try:
            casco = ConvexHull(pts)
            se_cae = bool(np.any(casco.equations[:, :2] @ centro[:2] + casco.equations[:, 2] > p))
            esquinas = pts[casco.vertices]
            anchos = []
            for a in np.linspace(0, math.pi, 90, endpoint=False):         # el rectángulo más angosto de la huella
                u = esquinas @ (math.cos(a), math.sin(a))
                w = esquinas @ (-math.sin(a), math.cos(a))
                anchos.append((np.ptp(u) + p, np.ptp(w) + p))
            angosto, largo = min(anchos, key=lambda x: x[0])
            medidas = (float(largo), float(angosto))
        except QhullError:
            pass
    borde = not se_cae and (alto > 5 * medidas[1] or (apoyo < 150 and alto > 2 * medidas[1]) or (alto > 3 * medidas[1] and apoyo < 600))
    return {"capa": h, "pixel": p, "origen": origen, "zonas": zonas, "malas": malas, "mascaras": mascaras, "apoyo": apoyo,
            "apoyo_medidas": medidas, "se_cae": se_cae, "borde": bool(borde), "alto": alto, "completa": completa}


def triangulos_en_zonas(vertices, caras, sim, tope=8000):
    """Triángulos (Kx3x3, mismas coordenadas) de las caras que miran hacia abajo y caen en una zona mala de `sim`
    (lo que devolvió `simular_impresion` para esa misma malla): es lo que el visor pinta de rojo."""
    from scipy import ndimage
    if not sim["mascaras"]:
        return np.zeros((0, 3, 3))
    tris = np.asarray(vertices, float)[np.asarray(caras, int)]
    n = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
    tris = tris[n[:, 2] < -0.05 * np.linalg.norm(n, axis=1)]
    h, p = sim["capa"], sim["pixel"]
    niveles = [m[0] for m in sim["mascaras"]]
    abajo, arriba = min(niveles) - h, max(niveles)
    tris = tris[(tris[:, :, 2].max(1) >= abajo) & (tris[:, :, 2].min(1) <= arriba)]
    chicos = subdividir(tris, max(1.5, 4 * p), 120_000)
    if not len(chicos):
        return chicos
    chicos = chicos[np.argsort(chicos[:, :, 2].mean(1), kind="stable")]
    centro = chicos.mean(1)
    ij = np.floor((centro[:, :2] - sim["origen"]) / p).astype(int)
    pintar = np.zeros(len(chicos), bool)
    for z, _clase, (sf, sc), comp in sim["mascaras"]:
        gorda = ndimage.binary_dilation(comp, iterations=3)
        i = np.arange(*np.searchsorted(centro[:, 2], (z - h - 0.05, z + 0.05)))
        f, c = ij[i, 1] - sf.start, ij[i, 0] - sc.start
        dentro = (f >= 0) & (c >= 0) & (f < gorda.shape[0]) & (c < gorda.shape[1])
        pintar[i[dentro][gorda[f[dentro], c[dentro]]]] = True
    return chicos[pintar][:tope]


def mejor_orientacion(vertices, caras, *, angulo_voladizo=45.0):
    """Clave de `ORIENTACIONES` con menos área en voladizo (`_voladizos`) y más apoyo; a igualdad, «parada».
    Es la estimación rápida por las normales; la simulación capa por capa dice el resto."""
    v = np.asarray(vertices, float)
    notas = {}
    for clave, (_nombre, giro) in ORIENTACIONES.items():
        g = v @ np.array(giro, float).T
        m = ml.Malla(g, np.asarray(caras, int))
        aire = sum(z[0] for z in _voladizos(m, angulo_voladizo))
        z0 = g[:, 2].min()
        apoyo = float(m.areas_caras()[np.all(m.triangulos()[:, :, 2] <= z0 + 0.05, axis=1)].sum())
        notas[clave] = aire - 0.5 * min(apoyo, 4000) + 0.5 * float(np.ptp(g[:, 2]))
    mejor = min(notas, key=notas.get)
    return "parada" if notas["parada"] <= notas[mejor] + 20 else mejor


def orden_de_armado(mallas, *, hasta=None, finura=250):
    """Orden para armar piezas que están en su lugar final, [(vértices, caras)].

    Desarma de afuera hacia adentro y lo da vuelta: en cada paso sale la pieza que puede irse en línea recta por
    uno de los 6 ejes sin chocar con las que quedan, por el camino más corto; la más voluminosa es la base y no se
    mueve. Devuelve (orden de colocación [índice], {índice: dirección desde la que llega}, {índices trabados}):
    trabada = no salía limpia por ningún eje (rosca, encastre a presión) y se usó el eje que menos choca.
    Límite: no contempla giros ni recorridos en dos tramos. Si vence `hasta` (instante de `time.monotonic`), las
    piezas que faltan salen hacia arriba, de la más alta a la más baja, y quedan marcadas como trabadas.
    `finura`: píxeles de la grilla en la diagonal (menos = más rápido y menos fino; `tope_tris` baja con ella)."""
    tris = [np.asarray(v, float)[np.asarray(c, int)] for v, c in mallas]
    cajas = [(t.reshape(-1, 3).min(0), t.reshape(-1, 3).max(0)) for t in tris]
    if not tris:
        return [], {}, set()
    lo = np.min([c[0] for c in cajas], axis=0)
    diag = float(np.linalg.norm(np.max([c[1] for c in cajas], axis=0) - lo)) or 1.0
    px = diag / finura
    tope_tris = min(250_000 * finura**2 // 250**2, 2_000_000 * finura**2 // 250**2 // len(tris))     # muchas piezas: menos puntos en cada una
    puntos = [subdividir(t, px, tope_tris).reshape(-1, 3) - lo for t in tris]
    n = int(diag / px) + 2
    mapas = {}

    def mapa(i, k, s):          # (mínimo, máximo) de la pieza i avanzando por s·eje k, en la grilla de los otros dos
        if (i, k, s) not in mapas:
            u, v = (a for a in range(3) if a != k)
            celda = (puntos[i][:, u] / px).astype(int) * n + (puntos[i][:, v] / px).astype(int)
            mn, mx = np.full(n * n, np.inf), np.full(n * n, -np.inf)
            np.minimum.at(mn, celda, s * puntos[i][:, k])
            np.maximum.at(mx, celda, s * puntos[i][:, k])
            mapas[i, k, s] = mn.reshape(n, n), mx.reshape(n, n)
        return mapas[i, k, s]

    from scipy import ndimage
    volumen = [abs(float(np.einsum("ij,ij->i", t[:, 0], np.cross(t[:, 1], t[:, 2])).sum())) for t in tris]
    base = int(np.argmax(volumen))
    quedan = list(range(len(tris)))
    salida, direccion, trabadas = [], {}, set()
    ejes = ((2, 1), (2, -1), (0, 1), (0, -1), (1, 1), (1, -1))
    while len(quedan) > 1:
        opciones = []                       # (choque, camino, -altura, pieza, dirección)
        for i in (q for q in quedan if q != base):
            if hasta is not None and time.monotonic() > hasta:
                resto = sorted((q for q in quedan if q != base), key=lambda q: -cajas[q][1][2])
                direccion.update({q: (0.0, 0.0, 1.0) for q in resto})
                return [base] + (salida + resto)[::-1], direccion, trabadas | set(resto)
            for k, s in ejes:
                mn = mapa(i, k, s)[0]
                otros = np.max([mapa(q, k, s)[1] for q in quedan if q != i], axis=0)
                choca = otros > mn + 1.5 * px
                choca = ndimage.binary_opening(choca, np.ones((2, 2)))      # un borde de 1 píxel es redondeo
                frac = float(choca.sum()) / max(int(np.isfinite(mn).sum()), 1)
                tope = max((cajas[q][1][k] if s > 0 else -cajas[q][0][k]) for q in quedan if q != i)
                camino = max(tope - (cajas[i][0][k] if s > 0 else -cajas[i][1][k]), 0.0)
                opciones.append((0.0 if frac <= 0.02 else frac, camino, -float(cajas[i][1][2]), i, (k, s)))
        libres = [o for o in opciones if not o[0]]
        if libres:
            _f, _c, _a, i, (k, s) = min(libres, key=lambda o: (round(o[1] / px), o[2]))
        else:
            _f, _c, _a, i, (k, s) = min(opciones, key=lambda o: (o[0] * (1 if o[4] == (2, 1) else 2), o[1], o[2]))
            trabadas.add(i)
        d = [0.0, 0.0, 0.0]
        d[k] = float(s)
        direccion[i] = tuple(d)
        quedan.remove(i)
        salida.append(i)
    return quedan + salida[::-1], direccion, trabadas


def separacion(puntos, orden, direcciones, hueco):
    """Corrimiento de cada pieza en una vista explotada según `orden_de_armado`: cada una sale por donde se desarma,
    sin pisar a las de antes. `puntos`: los (n×3) de cada pieza."""
    corrida = [np.zeros(3) for _ in puntos]
    if not orden:
        return corrida
    base = puntos[orden[0]]
    fin = {}
    for i in orden[1:]:
        u = np.array(direcciones[i])
        clave = direcciones[i]
        largo = puntos[i] @ u
        tope = fin.get(clave, float((base @ u).max()))
        paso = max(hueco, tope - float(largo.min()) + hueco)
        corrida[i] = u * paso
        fin[clave] = float(largo.max()) + paso
    return corrida


# ---------------------------------------------------------------- texto
def resumen(informe):
    """Líneas de texto (español) que resumen un informe de `revisar` o de `revisar_impresion`."""
    lineas = []
    if "espesor_minimo" in informe:
        lineas.append("Estanco: sí" if informe["cerrado"] else "Estanco: NO (bordes abiertos)")
        e = informe["espesor_minimo"]
        lineas.append(f"Espesor mínimo: {'—' if e is None else _n(e) + ' mm'} (umbral {_n(informe['umbral_espesor'])} "
                      f"mm, {informe['muestras']} muestras); zonas finas: {informe['zonas_finas']}")
        lineas.append(f"Voladizo (> {_n(informe['angulo_voladizo'])}°): {_n(informe['area_voladizo'])} mm² en "
                      f"{informe['zonas_voladizo']} zona(s)")
        lineas.append(f"Aristas filosas (< {_n(informe['angulo_filoso'])}°): {informe['aristas_filosas']}")
        lineas.append("Imprimible: sí" if informe["imprimible"] else "Imprimible: NO")
    else:
        if informe["tipo_cuerpo"] == "malla":
            lineas.append(f"Malla: {informe['caras']} triángulos, {informe['cascaras']} cáscara(s)")
        else:
            lineas.append(f"{informe['solidos']} sólido(s), {informe['cascaras']} cáscara(s), {informe['caras']} "
                          f"caras, {informe['aristas']} aristas")
        lineas.append("Válido: sí" if informe["valido"] else "Válido: NO")
        lineas.append("Estanco: sí" if informe["cerrado"] else "Estanco: NO")
        lineas.append(f"Aristas libres: {informe['aristas_libres']} · no manifold: {informe['aristas_no_manifold']}")
        auto = informe["autointersecciones"]
        lineas.append("Autointersecciones: " + ("no revisadas" if auto is None else str(auto)))
        lineas.append(f"Caras degeneradas: {informe['caras_degeneradas']}")
        if informe.get("normales_invertidas") is not None:
            lineas.append(f"Normales invertidas: {informe['normales_invertidas']}")
        tol = informe.get("tolerancias")
        if tol:
            lineas.append(f"Tolerancia máx.: vértice {_n(tol['vertice'])} · arista {_n(tol['arista'])} · cara "
                          f"{_n(tol['cara'])} mm")
    if informe.get("volumen") is not None:
        lineas.append(f"Volumen: {_n(informe['volumen'])} mm³ · área: {_n(informe['area'])} mm²")
    else:
        lineas.append(f"Área: {_n(informe['area'])} mm²")
    caja = informe.get("caja")
    if caja:
        tam = np.subtract(caja[1], caja[0])
        lineas.append(f"Caja: {_n(tam[0])} × {_n(tam[1])} × {_n(tam[2])} mm")
    return lineas
