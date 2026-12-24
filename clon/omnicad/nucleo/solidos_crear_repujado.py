"""Sólidos › Crear: repujado."""
from typing import TYPE_CHECKING
import numpy as np
from . import geometria as geo
import math
from .solidos_crear_occ import _registrar_tema
from .solidos_crear_comun import (
    _aristas_de, _cara, _caras_de, _engrosar_lamina, _explorar, _lista, _normal_superficie, _poligono, _trasladar,
    _unificar, _unir, _unit, _validar, _xyz,
)
from .solidos_crear_extrusion import _prisma

if TYPE_CHECKING:
    from .solidos_crear_occ import (
        BRepAdaptor_Curve, BRepAdaptor_Surface, BRepAlgoAPI_Common, BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse,
        BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakeWire, BRepClass_FaceClassifier, BRepLib,
        BRepTools, Geom2dAPI_Interpolate, Geom2d_Line, Geom2d_TrimmedCurve, GeomAbs_Cone, GeomAbs_Cylinder, GeomAbs_Line,
        HArray1_gp_Pnt2d, ShapeFix_Face, TopAbs_FACE, TopAbs_IN, TopAbs_ON, TopAbs_REVERSED,
        TopAbs_SOLID, TopAbs_WIRE, TopoDS, gp_Dir2d, gp_Pnt, gp_Pnt2d, gp_Vec,
    )


# ================================================================ 6. repujado
def repujado(cuerpo, caras_perfil, cara_objetivo, profundidad, *, tipo="relieve", envolver=True, adaptar=True,
             cadena_tangente=False, desfase_h=0.0, desfase_v=0.0, giro=0.0, invertir=False, envuelto=None):
    """Repujado (Emboss) de Fusion [SLD-EMBOSS] sobre un cuerpo (ver `repujado_en_cuerpos`): `cara_objetivo` es una
    cara o una LISTA de caras del cuerpo. Devuelve el cuerpo resultante."""
    return repujado_en_cuerpos([(cuerpo, cara_objetivo)], caras_perfil, profundidad, tipo=tipo, envolver=envolver,
                               adaptar=adaptar, cadena_tangente=cadena_tangente, desfase_h=desfase_h,
                               desfase_v=desfase_v, giro=giro, invertir=invertir, envuelto=envuelto)[0]


def repujado_en_cuerpos(objetivos, caras_perfil, profundidad, *, tipo="relieve", envolver=True, adaptar=True,
                        cadena_tangente=False, desfase_h=0.0, desfase_v=0.0, giro=0.0, invertir=False, envuelto=None,
                        recto=False, usadas=None):
    """Repujado (Emboss) de Fusion [SLD-EMBOSS]: "relieve" agrega material, "grabado" lo quita. La profundidad
    negativa SIEMPRE graba (Deboss), sin importar el «tipo» elegido (Fusion: «Negative values create a Deboss
    effect»; no se invierte dos veces). `objetivos` = [(cuerpo, cara o lista de caras)]; devuelve los cuerpos
    resultantes en el mismo orden (sin cambios el que no recibe nada).

    Caras planas: el texto se PROYECTA en su lugar sobre las caras elegidas y se REPARTE entre ellas, como en
    Fusion: cada cara recibe solo la parte que le cae encima (aunque las caras sean de cuerpos distintos o estén a
    distinta altura); lo que cae fuera de ellas se pierde y una cara tapada por otra elegida más afuera no recibe lo
    que queda debajo. Si no cae sobre ninguna, error. Perfiles NO paralelos a la cara (p. ej. un costado): con
    `adaptar` (por defecto) se giran para mirar hacia afuera, se centran en la zona y se achican hasta entrar.
    Cara cilíndrica (envolver por defecto): el boceto (en un plano paralelo al eje) se enrolla sobre el cilindro
    conservando las longitudes (arco = distancia en el boceto) y se le da espesor radial.
    `envuelto` (el boceto está sobre la hoja de su cara curva, P-76; es el ancla [u, v] de la hoja): envuelve sin pedir
    `envolver` también en un CONO. Con `recto` (P-607, Extruir en forma «Recto») no se envuelve: ver `_recto_en_cara`.
    Otras caras curvas (esfera, forma libre; cono sin `envuelto`): el boceto se proyecta según su normal sobre la cara, del lado
    que lo mira, y se engrosa según la normal de la cara (`_proyectar_en_cara`).
    `cadena_tangente` agrega caras conectadas tangencialmente, pero esas caras agregadas reciben solo lo que les cae
    encima (su proyección toca la caja del perfil): un cuadro en el medio de la tapa no se copia en los costados ni en
    los empalmes de al lado. La alineación gira alrededor del centro de los perfiles y después desplaza en los ejes
    locales horizontal/vertical (mm); `giro` va en grados.
    `invertir` cambia la dirección normal sin cambiar el efecto elegido (unión o corte).
    `usadas`: lista donde dejar (índice del cuerpo, herramienta, «unir» o «cortar»), lo que repite un patrón."""
    # Fusion (Emboss reference › Depth): profundidad negativa SIEMPRE graba, sin importar «tipo» (no se invierte dos veces).
    es_relieve = profundidad > 0 and tipo == "relieve"
    profundidad = abs(profundidad)
    geo.exigir_longitud(profundidad, "La profundidad del repujado")
    if tipo not in ("relieve", "grabado"):
        raise geo.ErrorGeometria(f"Efecto de repujado desconocido: {tipo}")
    perfiles = _caras_de(caras_perfil)
    if not perfiles:
        raise geo.ErrorGeometria("Elegí al menos un perfil para repujar.")
    if not all(math.isfinite(x) for x in (desfase_h, desfase_v, giro)):
        raise geo.ErrorGeometria("⚠ Alineación del repujado: valor inválido.")
    # La cadena agrega caras que el usuario no eligió: solo reciben lo que les cae encima, así que se descarta la
    # cara cuya caja proyectada sobre el plano del perfil no lo toca (planos perpendiculares, empalmes lejos, etc.).
    # shortcut: la caja de todos los perfiles se mide en el plano del primero (como el alineado y el envoltorio);
    # si alguna vez se mezclan perfiles de bocetos en planos distintos, proyectar cada perfil en el suyo.
    pl_perfil = geo.plano_de_cara(perfiles[0])
    caja_perfil = _caja_2d(perfiles, pl_perfil) if cadena_tangente else None
    caras = []
    for i, (cuerpo, cs) in enumerate(objetivos):
        for c in _lista(cs):
            if cadena_tangente:
                from .solidos_modificar import caras_tangentes
                cadena = caras_tangentes(cuerpo, c)
            else:
                cadena = [c]
            for k, cara in enumerate(cadena):
                if k and not _cajas_se_tocan(_caja_2d([cara], pl_perfil), caja_perfil):
                    continue
                if not any(j == i and cara.IsSame(otra) for j, otra in caras):
                    caras.append((i, TopoDS.Face(cara)))
    if not caras:
        raise geo.ErrorGeometria("Elegí la cara sobre la que va el repujado.")
    sentido = (1.0 if es_relieve else -1.0) * (-1.0 if invertir else 1.0)
    from .envolver import se_desenrolla
    herramientas = [[] for _ in objetivos]
    grupos = []                                       # caras planas con la misma normal: una sola zona
    for k, (i, cara) in enumerate(caras, 1):
        pl = geo.plano_de_cara(cara)
        if pl is not None:
            grupo = next((g for g in grupos if float(g[0][2].normal @ pl.normal) > 1 - 1e-6), None)
            if grupo is None:
                grupos.append([(i, cara, pl)])
            else:
                grupo.append((i, cara, pl))
            continue
        donde = f" (cara {k})" if len(caras) > 1 else ""
        cilindro = BRepAdaptor_Surface(cara).GetType() == GeomAbs_Cylinder
        desarrollable = bool(envuelto) and se_desenrolla(cara)       # el boceto está en su hoja: cono o extrusión (P-609)
        if cilindro and not (envolver or cadena_tangente or envuelto):
            # B-848: 1 renglón en español simple (UX-9), sin hablar en código; la casilla la tilda el diálogo.
            raise geo.ErrorGeometria("Marcá «Envolver en la cara»" + donde + ".")
        pl_perfil = geo.plano_de_cara(perfiles[0])
        alineados = _alinear_repujado(perfiles, pl_perfil, desfase_h, desfase_v, giro)
        prof, efecto = -profundidad if invertir else profundidad, "relieve" if es_relieve else "grabado"
        if recto and envuelto:
            herramientas[i].append(_recto_en_cara(alineados, cara, objetivos[i][0], sentido * profundidad, envuelto))
            continue
        herramientas[i].append(_envolver_en_cara(alineados, cara, prof, efecto, recortar=cadena_tangente, ancla=envuelto)
                               if cilindro or desarrollable else _proyectar_en_cara(alineados, cara, pl_perfil, prof, efecto))
    for grupo in grupos:
        for i, h in _repujado_en_grupo(perfiles, grupo, sentido * profundidad, adaptar, desfase_h, desfase_v, giro):
            herramientas[i].append(h)
    herramientas = [[h for h in hs if not geo.esta_vacia(h)] for hs in herramientas]
    if not any(herramientas):
        raise geo.ErrorGeometria("Perfiles fuera de las caras: movelos encima.")
    operacion = "unir" if es_relieve else "cortar"
    if usadas is not None:
        usadas += [(i, geo.compuesto(hs), operacion) for i, hs in enumerate(herramientas) if hs]
    return [_validar(_unificar(_aplicar_a_cuerpo(cuerpo, hs, operacion)), "Repujado") if hs else cuerpo
            for (cuerpo, _), hs in zip(objetivos, herramientas, strict=True)]


def _recto_en_cara(perfiles, cara, cuerpo, distancia, ancla):
    """P-607: frente plano y lados paralelos. El dibujo (plano en la hoja tangente en el ancla) pasa sin deformarse al
    plano tangente de la cara bajo su centro y se estira por esa normal hasta `distancia` (positiva sale del cuerpo y une;
    negativa entra y corta), arrancando en la cara. Centrado en el ancla, los dos planos son el mismo."""
    from OCP.BRep import BRep_Tool
    from OCP.Geom import Geom_Line
    from OCP.GeomAPI import GeomAPI_IntCS
    from OCP.gp import gp_Dir
    from .consultas import centroide
    from .envolver import ancla_de_cara, hoja_de_cara

    mapa = hoja_de_cara(cara, ancla)
    hoja = mapa.plano_hoja()
    centro = np.mean([centroide(f) for f in perfiles], axis=0)        # el mismo centro y la misma cuenta que la flecha
    x, y, h = float((centro - hoja.origen) @ hoja.u), float((centro - hoja.origen) @ hoja.v), 1e-4
    if abs(x) > mapa.limite_x:                            # más de media vuelta: como en «Curvo», cae afuera (B-220)
        raise geo.ErrorGeometria("El perfil recto se sale de la cara.")
    punto, x0, x1, y0, y1 = mapa.a_cara([[x, y], [x - h, y], [x + h, y], [x, y - h], [x, y + h]])
    bajo = geo.Plano.desde_marco(punto, np.cross(x1 - x0, y1 - y0), x1 - x0)
    giro = np.column_stack([bajo.u, bajo.v, bajo.normal]) @ np.column_stack([hoja.u, hoja.v, hoja.normal]).T
    perfiles = [TopoDS.Face(geo.transformar(f, np.column_stack([giro, punto - giro @ centro]))) for f in perfiles]
    punto, n = _normal_orientada(cara, *ancla_de_cara(cara, punto))   # hacia afuera del material (en un agujero, al eje)
    superficie = BRep_Tool.Surface_s(cara)
    alturas = [0.0]                                       # cuánto se aparta la cara del plano tangente, bajo el perfil
    for q in (q for f in perfiles for q in np.asarray(geo.teselar(f)[0], float).reshape(-1, 3)):
        cruce = GeomAPI_IntCS(Geom_Line(gp_Pnt(*q), gp_Dir(*n)), superficie)
        ts = [cruce.Parameters(k)[2] for k in range(1, cruce.NbPoints() + 1)] if cruce.IsDone() else []
        if not ts:
            raise geo.ErrorGeometria("El perfil recto se sale de la cara.")
        alturas.append(min(ts, key=abs))
    base, tope = (min(alturas) - 0.5, distancia) if distancia > 0 else (distancia, max(alturas) + 0.5)
    prisma = geo.extruir([_trasladar(f, n * base) for f in perfiles], n, tope - base)
    if distancia < 0:
        return prisma
    # lo de afuera del cuerpo que llega al frente (en una pared fina, lo que cae del otro lado no va)
    frente = [s for s in geo.solidos(geo.booleano(prisma, cuerpo, "cortar"))
              if max((np.asarray(geo.teselar(s)[0], float).reshape(-1, 3) - punto) @ n) >= distancia - 1e-3]
    return geo.compuesto(frente)


def _alinear_repujado(perfiles, plano, desfase_h, desfase_v, giro):
    if not (desfase_h or desfase_v or giro):
        return perfiles
    areas = [geo.area(f) for f in perfiles]
    centro = sum(a * np.array(geo.centro_masa(f, superficie=True))
                 for a, f in zip(areas, perfiles, strict=True)) / sum(areas)
    desplazamiento = plano.u * desfase_h + plano.v * desfase_v
    return [TopoDS.Face(geo.trasladar(geo.rotar(f, centro, plano.normal, giro), desplazamiento)) for f in perfiles]


def _repujado_en_grupo(perfiles, grupo, prof, adaptar, desfase_h, desfase_v, giro):
    """[(índice del cuerpo, herramienta)] para un grupo de caras planas paralelas [(índice, cara, plano)]: el texto
    se ubica una vez para todo el grupo y cada cara recibe lo que le cae encima. Se recorre de la cara más de
    afuera a la más de adentro: lo que queda debajo de una cara elegida más afuera no se repuja."""
    pl0 = grupo[0][2]
    n = np.asarray(pl0.normal, float)
    sobre = _perfiles_en_zona(perfiles, [c for _, c, _ in grupo], pl0, adaptar)
    sobre = _alinear_repujado(sobre, pl0, desfase_h, desfase_v, giro)
    cajas_piezas = [_caja_2d([f], pl0) for f in sobre]

    def altura(pl):
        return float(np.asarray(pl.origen, float) @ n)
    orden = sorted(grupo, key=lambda x: -altura(x[2]))
    cajas = [_caja_2d([c], pl0) for _, c, _ in orden]
    salida = []
    for k, (i, cara, pl) in enumerate(orden):
        dz = altura(pl) - altura(pl0)
        piezas = [f for f, cj in zip(sobre, cajas_piezas, strict=True) if _cajas_se_tocan(cj, cajas[k])]
        if not piezas:
            continue
        if abs(dz) > 1e-9:
            piezas = [_trasladar(f, n * dz) for f in piezas]
        tapan = [j for j in range(k) if altura(orden[j][2]) > altura(pl) + 1e-6 and _cajas_se_tocan(cajas[j], cajas[k])]
        # lo que cae sobre la cara se recorta en 2D (cara contra cara: ~75 veces más rápido que con sólidos) y
        # recién después se le da espesor; si una cara de más afuera la tapa, se le resta su sombra
        limite = cara
        if tapan:
            limite = _booleana_caras([cara], [_trasladar(orden[j][1], n * (altura(pl) - altura(orden[j][2])))
                                              for j in tapan], BRepAlgoAPI_Cut)
        partes = _booleana_caras(piezas, [limite], BRepAlgoAPI_Common) if limite is not None else None
        if partes is not None:
            caras_h = [TopoDS.Face(f) for f in _explorar(partes, TopAbs_FACE)]
            if caras_h:
                salida.append((i, geo.compuesto([_prisma(f, n, prof) for f in caras_h])))
            continue
        # el kernel no pudo en 2D: el recorte con sólidos (más lento)
        prismas = [_prisma(f, n, prof) for f in piezas]
        limite = _prisma(cara, n, prof)
        if tapan:
            alto = 2 * abs(prof)
            sombra = _unir([_prisma(_trasladar(orden[j][1], n * (altura(pl) - altura(orden[j][2]) - alto)), n,
                                    2 * alto) for j in tapan])
            limite = geo.booleano(limite, sombra, "cortar")
        salida.append((i, _comun_rapido(prismas, limite)))
    return salida


def _lista_de_formas(formas):
    from OCP.collections import List_TopoDS_Shape
    lista = List_TopoDS_Shape()
    for f in formas:
        lista.Append(f)
    return lista


def _booleana_caras(piezas, herramientas, clase):
    """Booleana 2D entre caras coplanares (`BRepAlgoAPI_Common` o `_Cut`), cada pieza como argumento propio (en un
    compuesto, las que se tocan salían mal). None si el kernel no la resuelve."""
    try:
        op = clase()
        op.SetArguments(_lista_de_formas(piezas))
        op.SetTools(_lista_de_formas(herramientas))
        op.SetRunParallel(geo.PARALELO)
        op.SetNonDestructive(True)   # B-48: no escribir en las entradas
        op.Build()
        if op.IsDone() and not op.Shape().IsNull():
            return op.Shape()
    except Exception:  # noqa: BLE001
        pass
    return None


def _comun_rapido(piezas, limite):
    """Parte de `piezas` (sólidos que pueden tocarse, como los perfiles de un boceto) que cae dentro de `limite`,
    en UNA operación general (cada pieza es un argumento: en un compuesto, las que se tocan salían mal) y sin
    unificar caras: es lo que más tarda con el texto. Si el kernel no la resuelve, une primero las piezas."""
    try:
        op = BRepAlgoAPI_Common()
        op.SetArguments(_lista_de_formas(piezas))
        op.SetTools(_lista_de_formas([limite]))
        op.SetRunParallel(geo.PARALELO)                       # OpenCascade reparte el trabajo en varios núcleos
        op.SetNonDestructive(True)   # B-48: no escribir en las entradas
        op.Build()
        if op.IsDone() and not op.Shape().IsNull():
            return op.Shape()
    except Exception:  # noqa: BLE001
        pass
    return geo.booleano(_unir(piezas), limite, "intersecar")


def _aplicar_a_cuerpo(cuerpo, herramientas, operacion):
    """Une o corta al cuerpo todas las herramientas (sólidos que pueden tocarse) en una sola operación general."""
    solidos = [TopoDS.Solid(x) for h in herramientas for x in _explorar(h, TopAbs_SOLID)]
    if solidos:
        try:
            op = BRepAlgoAPI_Fuse() if operacion == "unir" else BRepAlgoAPI_Cut()
            op.SetArguments(_lista_de_formas([cuerpo]))
            op.SetTools(_lista_de_formas(solidos))
            op.SetRunParallel(geo.PARALELO)
            op.SetNonDestructive(True)   # B-48: no escribir en las entradas
            op.Build()
            if op.IsDone() and not op.Shape().IsNull():
                return geo.unificar_caras(op.Shape())
        except Exception:  # noqa: BLE001
            pass
    return geo.booleano(cuerpo, _unir(herramientas), operacion)


def _estados_en_cara(formas, cara, maximo=4000):
    """Estado (adentro, en el borde, afuera) de los vértices de la malla de `formas` (coplanares con la cara) respecto
    de la cara. Es lo que reemplaza a una booleana para saber si el texto entra: ~13 µs por punto."""
    pts = np.vstack([np.asarray(geo.teselar(f)[0], float).reshape(-1, 3) for f in formas])
    if len(pts) > maximo:
        pts = pts[::len(pts) // maximo + 1]
    return [BRepClass_FaceClassifier(cara, gp_Pnt(*map(float, p)), 1e-6).State() for p in pts]


def _dentro_de_cara(formas, cara):
    return all(e in (TopAbs_IN, TopAbs_ON) for e in _estados_en_cara(formas, cara))


def _matriz_giro(a, b, eje_alterno):
    """Rotación 4x4 que lleva el vector unitario `a` sobre `b` (`eje_alterno` si son opuestos)."""
    c = float(a @ b)
    m = np.identity(4)
    if c > 1 - 1e-9:
        return m
    if c < -1 + 1e-9:
        eje, ang = np.asarray(eje_alterno, float), math.pi
    else:
        eje, ang = np.cross(a, b), math.acos(c)
    eje = eje / np.linalg.norm(eje)
    x, y, z = eje
    k = np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])
    m[:3, :3] = np.identity(3) + math.sin(ang) * k + (1 - math.cos(ang)) * (k @ k)
    return m


def _puntos_2d(formas, pl):
    """Vértices de la malla de `formas` en los ejes u, v del plano `pl` (coordenadas absolutas: el punto 3D de (x, y)
    es `pl.origen + x u + y v`)."""
    pts = np.vstack([np.asarray(geo.teselar(f)[0], float).reshape(-1, 3) for f in formas])
    return np.column_stack([pts @ np.asarray(pl.u, float), pts @ np.asarray(pl.v, float)])


def _caja_2d(formas, pl):
    p = _puntos_2d(formas, pl)
    return p.min(axis=0), p.max(axis=0)


def _cajas_se_tocan(a, b, tol=1e-3):         # cajas de la malla (float32): tolerancia en milésimas
    return bool(np.all(a[0] <= b[1] + tol) and np.all(b[0] <= a[1] + tol))


def _zona_convexa(caras, pl):
    """(A, b, centro) de la envolvente convexa de las caras en u, v: adentro es A x <= b (filas de A unitarias) y
    `centro` es su centro de áreas. Es la zona donde se ubica el texto que se reparte entre las caras."""
    from scipy.spatial import ConvexHull
    pts = _puntos_2d(caras, pl)
    try:
        env = ConvexHull(pts)
        a, b = env.equations[:, :2], -env.equations[:, 2]
        poli = pts[env.vertices]                      # antihorario
        x, y = poli[:, 0], poli[:, 1]
        cruz = x * np.roll(y, -1) - np.roll(x, -1) * y
        area = cruz.sum() / 2
        centro = (np.array([((x + np.roll(x, -1)) * cruz).sum(), ((y + np.roll(y, -1)) * cruz).sum()]) / (6 * area)
                  if abs(area) > 1e-12 else pts.mean(axis=0))
    except Exception:  # noqa: BLE001 — puntos alineados (cara degenerada): la caja
        lo, hi = pts.min(axis=0), pts.max(axis=0)
        a = np.array([[1.0, 0.0], [-1.0, 0.0], [0.0, 1.0], [0.0, -1.0]])
        b = np.array([hi[0], -lo[0], hi[1], -lo[1]])
        centro = (lo + hi) / 2
    return a, b, centro


def _ubicar_en_zona(rel, a, b, preferido):
    """(escala, centro) para el texto de puntos `rel` (relativos a su punto de referencia) dentro de la zona A x <= b:
    la escala es 1 si entra y, si no, el 90 % de la máxima con la que entra (un programa lineal); el centro es el
    más cercano a `preferido` (se mueve lo menos posible, en línea recta) con un margen chico al borde si cabe."""
    from scipy.optimize import linprog, minimize
    soporte = (a @ rel.T).max(axis=1)                 # cuánto se estira el texto hacia cada lado de la zona
    libre = [(None, None), (None, None)]
    r = linprog([0, 0, -1], A_ub=np.column_stack([a, soporte]), b_ub=b, bounds=libre + [(0, None)], method="highs")
    if not r.success or r.x[2] <= 1e-9:
        return 1.0, np.asarray(preferido, float)
    s_max = float(r.x[2])
    escala = 1.0 if s_max >= 1.0 else 0.9 * s_max
    tam = float(np.ptp(b))                            # ~ tamaño de la zona
    p = np.asarray(preferido, float)
    for margen in (0.02 * tam, 0.0):
        tope = b - escala * soporte - margen          # el centro tiene que cumplir A c <= tope
        hay = linprog([0, 0], A_ub=a, b_ub=tope, bounds=libre, method="highs")
        if not hay.success:
            continue
        if np.all(a @ p <= tope + 1e-9):
            return escala, p
        res = minimize(lambda c: float(((c - p) ** 2).sum()), hay.x, jac=lambda c: 2 * (c - p), method="SLSQP",
                       constraints=[{"type": "ineq", "fun": lambda c, t=tope: t - a @ c, "jac": lambda c: -a}])
        ok = res.success and np.all(a @ res.x <= tope + 1e-6)
        return escala, (res.x if ok else hay.x)
    return escala, r.x[:2]


def _perfiles_en_zona(perfiles, caras, pl, adaptar):
    """Perfiles apoyados en el plano `pl` del grupo de caras paralelas `caras`. Paralelos al grupo: en su lugar, tal
    cual (se proyectan: cada cara recibe después lo que le cae encima, como en Fusion). No paralelos: con `adaptar`
    se giran para mirar hacia afuera, se centran en la zona (envolvente convexa de las caras) y se achican sin
    deformarse hasta entrar; sin `adaptar`, error."""
    n = np.asarray(pl.normal, float)
    origen = np.asarray(pl.origen, float)
    normales = [_normal_superficie(f) for f in perfiles]
    if all(abs(abs(float(x @ n)) - 1) < 1e-6 for x in normales):
        return [_trasladar(f, n * float((origen - np.array(geo.centro_masa(f, superficie=True))) @ n))
                for f in perfiles]
    if not adaptar:
        raise geo.ErrorGeometria("⚠ Los perfiles no son paralelos a la cara.")
    areas = [geo.area(f) for f in perfiles]           # se gira para mirar hacia afuera (se lee bien desde afuera)
    c0 = sum(x * np.array(geo.centro_masa(f, superficie=True)) for x, f in zip(areas, perfiles, strict=True)) / sum(areas)
    m = np.identity(4)
    m[:3, 3] = c0 - n * float((c0 - origen) @ n)      # el centro, bajado al plano
    traslado = np.identity(4)
    traslado[:3, 3] = -c0
    giro = _matriz_giro(normales[int(np.argmax(areas))], n, pl.v)
    sobre = [geo.transformar(f, m @ giro @ traslado) for f in perfiles]
    a, b, centro_zona = _zona_convexa(caras, pl)
    pts = _puntos_2d(sobre, pl)
    ref = (pts.min(axis=0) + pts.max(axis=0)) / 2
    escala, centro = _ubicar_en_zona(pts - ref, a, b, centro_zona)
    u, v = np.asarray(pl.u, float), np.asarray(pl.v, float)
    r3, c3 = origen + u * ref[0] + v * ref[1], origen + u * centro[0] + v * centro[1]
    una = len(caras) == 1
    for _ in range(30):                               # con una cara no convexa: achica hasta que entre de verdad
        m = np.identity(4)
        m[:3, :3] *= escala
        m[:3, 3] = c3 - escala * r3
        cand = [geo.transformar(f, m) for f in sobre]
        if not una or _dentro_de_cara(cand, caras[0]):
            return cand
        escala *= 0.9
    return cand


def _normal_orientada(cara, u, v):
    sup = BRepAdaptor_Surface(cara)
    p, du, dv = gp_Pnt(), gp_Vec(), gp_Vec()
    sup.D1(u, v, p, du, dv)
    nrm = np.cross(_xyz(du), _xyz(dv))
    if cara.Orientation() == TopAbs_REVERSED:
        nrm = -nrm
    return _xyz(p), _unit(nrm, "normal de la cara")


def _segmento2d(a, b):
    largo = a.Distance(b)
    if largo < 1e-12:
        raise geo.ErrorGeometria("El boceto tiene un segmento de largo nulo.")
    return Geom2d_TrimmedCurve(Geom2d_Line(a, gp_Dir2d(b.X() - a.X(), b.Y() - a.Y())), 0.0, largo)


def _interpolar_2d(puntos):
    arr = HArray1_gp_Pnt2d(1, len(puntos))
    for k, q in enumerate(puntos):
        arr.SetValue(k + 1, gp_Pnt2d(float(q[0]), float(q[1])))
    interp = Geom2dAPI_Interpolate(arr, False, 1e-9)
    interp.Perform()
    return interp.Curve()


def _aristas_envueltas(e, a_xy, mapa, superficie):
    """Arista del boceto llevada a la cara (`mapa`: cilindro, cono o extrusión). `a_xy` lleva un punto 3D del boceto a la hoja
    (mm). Las curvas se interpolan EN mm (la hoja) y no en radianes: el desvío no crece con el radio. En la extrusión (u, v)
    son la misma hoja. En el cilindro las rectas son hélices exactas y la curva en (u, v) es afín a la de la hoja (se escalan sus polos); en el cono se interpola ya en
    (u, v), con más muestras cuanto más ángulo abarca el tramo (también las rectas, que ahí se curvan). Los lazos cerrados
    de una sola arista se parten en 4 (un lazo de una sola arista BSpline deja mal el engrosado)."""
    curva = BRepAdaptor_Curve(e)
    u_a, u_b = curva.FirstParameter(), curva.LastParameter()
    if e.Orientation() == TopAbs_REVERSED:
        u_a, u_b = u_b, u_a
    cilindro = mapa.tipo != "cono"          # cilindro y extrusión: (u, v) es afín a la hoja
    if curva.GetType() == GeomAbs_Line and cilindro:
        tramos = [_segmento2d(*(gp_Pnt2d(*mapa.a_uv(a_xy(_xyz(curva.Value(u))))) for u in (u_a, u_b)))]
    else:
        partes = 4 if curva.Value(u_a).Distance(curva.Value(u_b)) < 1e-7 else 1
        tramos = []
        for i in range(partes):
            t0 = u_a + (u_b - u_a) * i / partes
            t1 = u_a + (u_b - u_a) * (i + 1) / partes
            muestras = 16
            if not cilindro:
                fi = [a_xy(_xyz(curva.Value(t)))[0] for t in (t0, t1)]
                muestras = int(min(128, max(16, 16 + 400 * abs(fi[1] - fi[0]) / max(mapa.radio, 1e-9))))
            hoja = np.array([a_xy(_xyz(curva.Value(t0 + (t1 - t0) * k / muestras))) for k in range(muestras + 1)])
            if cilindro:
                c2d = _interpolar_2d(hoja)
                for k in range(1, c2d.NbPoles() + 1):
                    p = c2d.Pole(k)
                    c2d.SetPole(k, gp_Pnt2d(*mapa.a_uv((p.X(), p.Y()))))
            else:
                c2d = _interpolar_2d(mapa.a_uv(hoja))
            tramos.append(c2d)
    aristas = []
    for c2d in tramos:
        arista = BRepBuilderAPI_MakeEdge(c2d, superficie).Edge()
        BRepLib.BuildCurves3d_s(arista, 1e-6)
        aristas.append(arista)
    return aristas


def _proyectar_en_cara(perfiles, cara, plano, profundidad, tipo):
    """Repujado sobre una cara que no es plana ni cilíndrica (esfera, cono, forma libre; H-96): el boceto se proyecta
    según su normal sobre la cara, solo del lado que mira al boceto, y lo que cae se engrosa según la normal de la cara
    (afuera el relieve, adentro el grabado)."""
    # shortcut: proyecta en vez de envolver conservando longitudes como Fusion; en piezas chicas frente a la curvatura
    # casi no cambia. Si se nota (texto largo sobre una esfera), mapear en (u, v) como `_envolver_en_cilindro`.
    n = np.asarray(plano.normal, float)
    minimo, maximo = (np.asarray(v, float) for v in geo.caja_envolvente(geo.compuesto([cara, *perfiles])))
    largo = 2 * float(np.linalg.norm(maximo - minimo)) + 1
    # del lado del boceto: hacia donde queda su plano visto desde el centro de la cara (+normal si la corta)
    lado = n if float((np.asarray(plano.origen, float) - geo.centro_masa(cara, superficie=True)) @ n) >= -1e-9 else -n
    herramientas = []
    for f in perfiles:
        partes = _booleana_caras([cara], [_prisma(_trasladar(f, -n * largo), n, 2 * largo)], BRepAlgoAPI_Common)
        if partes is None:
            raise geo.ErrorGeometria("⚠ No se pudo proyectar el boceto en la cara.")
        for parte in _caras_de(partes):
            bu0, bu1, bv0, bv1 = BRepTools.UVBounds_s(parte)
            if float(_normal_orientada(parte, (bu0 + bu1) / 2, (bv0 + bv1) / 2)[1] @ lado) > 0:
                herramientas.append(_engrosar_lamina(parte, profundidad if tipo == "relieve" else -profundidad))
    return _unir(herramientas) if herramientas else geo.compuesto([])


def _envolver_en_cara(perfiles, cara, profundidad, tipo, *, recortar=False, ancla=None):
    """Envuelve los perfiles en una cara cilíndrica (boceto en cualquier plano paralelo al eje), cónica o de extrusión
    (boceto sobre su hoja tangente en `ancla` = [u, v]: `envolver.hoja_de_cara`) conservando las longitudes, y le da espesor
    según la normal de la cara."""
    from .envolver import hoja_de_cara, mapa_de_cara
    sup = BRepAdaptor_Surface(cara)
    cono = sup.GetType() == GeomAbs_Cone
    en_hoja = sup.GetType() != GeomAbs_Cylinder
    um = (sup.FirstUParameter() + sup.LastUParameter()) / 2
    vm = (sup.FirstVParameter() + sup.LastVParameter()) / 2
    p, nrm = _normal_orientada(cara, um, vm)
    herramientas = []
    for f in perfiles:
        nf = _normal_superficie(f)
        c = np.array(geo.centro_masa(f, superficie=True))
        if en_hoja:                                 # la hoja del boceto: su plano es tangente a la cara en el ancla
            pl = geo.plano_de_cara(f)
            mapa = hoja_de_cara(cara, ancla)
            hoja_pl = mapa.plano_hoja()
            if abs(float((pl.origen - hoja_pl.origen) @ hoja_pl.normal)) > 1e-4 or abs(float(hoja_pl.normal @ pl.normal)) < 1 - 1e-6:
                raise geo.ErrorGeometria("⚠ Dibujá el boceto sobre esa cara curva.")

            def a_xy(q, hoja_pl=hoja_pl):         # los ejes son los de la hoja, no los que el plano del perfil trae
                rel = np.asarray(q, float) - hoja_pl.origen
                return float(rel @ hoja_pl.u), float(rel @ hoja_pl.v)
        else:
            mapa0 = mapa_de_cara(cara, p)       # solo para el eje y el radio del cilindro
            o, z, radio = mapa0.origen, mapa0.eje, mapa0.radio
            if abs(float(nf @ z)) > 1e-6:
                raise geo.ErrorGeometria("⚠ El boceto a envolver no es paralelo al eje.")
            er = nf if float((c - o) @ nf) >= 0 else -nf
            et = np.cross(z, er)
            mapa = mapa_de_cara(cara, o + er * radio)       # la hoja toca la cara donde la normal del boceto la corta

            def a_xy(q, o=o, et=et, z=z):
                rel = np.asarray(q, float) - o
                return float(rel @ et), float(rel @ z)
        # B-849: hasta una vuelta completa (2π·r) el contorno se reparte sin dar dos vueltas; más ancho no entra.
        hoja = np.array([a_xy(q) for q in np.asarray(geo.teselar(f)[0], float).reshape(-1, 3)])
        trozos = [f]
        if cono:
            fi = np.arctan2(hoja[:, 0], hoja[:, 1] + mapa._rho0)
            if float(hoja[:, 1].min() + mapa._rho0) <= 0 or float(np.abs(fi).max()) >= math.pi * mapa._seno - 1e-6:
                continue
        elif en_hoja:
            trozos = _recortar_a_extrusion(f, mapa, hoja, profundidad, tipo)
        else:
            ancho = float(hoja[:, 0].max() - hoja[:, 0].min())
            if ancho > 2 * math.pi * mapa.radio + 1e-6:
                raise geo.ErrorGeometria(f"Más ancho que el cilindro (máx. {2 * math.pi * mapa.radio:.1f} mm).")
            # B-220: más lejos que media vuelta de cada lado, alcanzarlo daría la vuelta entera al cilindro y
            # repujaría del otro lado: queda afuera, como un perfil fuera de las caras.
            if float(hoja[:, 0].max()) > mapa.limite_x + 1e-6 or float(hoja[:, 0].min()) < -mapa.limite_x - 1e-6:
                continue
        superficie = mapa.superficie()
        for trozo in trozos:
            exterior = BRepTools.OuterWire_s(trozo)
            envueltos = []
            for w in [exterior] + [TopoDS.Wire(w) for w in _explorar(trozo, TopAbs_WIRE) if not w.IsSame(exterior)]:
                mk = BRepBuilderAPI_MakeWire()
                for e in _aristas_de(w):
                    for arista in _aristas_envueltas(e, a_xy, mapa, superficie):
                        mk.Add(arista)
                if not mk.IsDone():
                    raise geo.ErrorGeometria("⚠ No se envolvió el contorno en la cara.")
                envueltos.append(mk.Wire())
            mf = BRepBuilderAPI_MakeFace(superficie, envueltos[0], True)
            for w in envueltos[1:]:
                mf.Add(w)
            arreglo = ShapeFix_Face(mf.Face())
            arreglo.Perform()
            lamina = arreglo.Face()
            partes = _booleana_caras([lamina], [cara], BRepAlgoAPI_Common) if recortar else lamina
            if partes is None:
                raise geo.ErrorGeometria("⚠ No se pudo recortar el repujado en la cara.")
            for parte in _caras_de(partes):
                bu0, bu1, bv0, bv1 = BRepTools.UVBounds_s(parte)
                p_l, n_l = _normal_orientada(parte, (bu0 + bu1) / 2, (bv0 + bv1) / 2)
                # relieve: hacia afuera del material (en un cilindro: lejos del eje si es macizo, hacia el eje si es agujero)
                if mapa.tipo == "extrusion":
                    hacia = float(n_l @ mapa.normal(mapa.a_hoja(p_l)[0])[0]) > 0
                    sale = tipo == "relieve"
                else:
                    o, z = mapa.origen, mapa.eje
                    hacia = float(n_l @ (p_l - o - z * float((p_l - o) @ z))) > 0       # la lámina mira lejos del eje
                    sale = (tipo == "relieve") == (float(nrm @ (p - o - z * float((p - o) @ z))) > 0)   # macizo o agujero
                herramientas.append(_engrosar_lamina(parte, profundidad if sale == hacia else -profundidad))
    return _unir(herramientas) if herramientas else geo.compuesto([])


def _recortar_a_extrusion(f, mapa, hoja, profundidad, tipo):
    """Los pedazos del perfil `f` que caben en la hoja de una extrusión: abierta, termina en los bordes de la cara; cerrada,
    da la vuelta como el cilindro. `hoja`: sus puntos (x, y). Error claro si la profundidad llega al centro de la curva."""
    x0, x1 = float(hoja[:, 0].min()), float(hoja[:, 0].max())
    desde, hasta = mapa.rango_x
    if mapa.cerrada:
        if x1 - x0 > mapa.largo + 1e-6:
            raise geo.ErrorGeometria(f"Más ancho que la cara (máx. {mapa.largo:.1f} mm).")
        if x0 < desde - 1e-6 or x1 > hasta + 1e-6:
            return []
        trozos = [f]
    elif x1 <= desde or x0 >= hasta:
        return []
    elif x0 < desde - 1e-6 or x1 > hasta + 1e-6:
        hoja_pl = mapa.plano_hoja()
        alto = 2 * float(np.abs(hoja[:, 1]).max()) + 1
        banda = _cara(_poligono([hoja_pl.a_3d(u, v) for u, v in ((desde, -alto), (hasta, -alto), (hasta, alto), (desde, alto))]))
        partes = _booleana_caras([f], [banda], BRepAlgoAPI_Common)
        trozos = [] if partes is None else _caras_de(partes)
    else:
        trozos = [f]
    sentido = 1.0 if tipo == "relieve" else -1.0
    if profundidad < 0:                                    # invertida: va para el otro lado
        sentido, profundidad = -sentido, -profundidad
    maximo = mapa.radio_hacia(max(x0, desde), min(x1, hasta), sentido)
    if profundidad > maximo - 1e-3:
        entra = f"{math.floor((maximo - 0.001) * 10) / 10:.1f}".replace(".", ",")        # hacia abajo: ese número anda
        raise geo.ErrorGeometria(f"Ahí entra hasta {entra} mm.")
    return trozos


_registrar_tema(globals())
