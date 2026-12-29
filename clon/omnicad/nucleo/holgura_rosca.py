"""B-2439: «Dejar holgura» (Combinar › Cortar) sobre una rosca modelada, sin desfasar el sólido helicoidal con el
kernel (26–60 s y falla). Una rosca es un helicoide: su desfase exacto es el mismo surco con los flancos corridos `h`
en su normal y el fondo y la cresta corridos `h` en radio. La rosca se reconoce en la geometría (sirve para un cuerpo
importado o modificado después de roscarlo): se rellena el surco, se agranda el cuerpo liso y el tramo roscado se
cambia por una varilla o tuerca armada cara por cara. Todo se mide antes y después; ante la duda, `SinVia`."""
import math

import numpy as np
from OCP.BOPAlgo import BOPAlgo_GlueShift
from OCP.BRep import BRep_Tool
from OCP.BRepAlgoAPI import BRepAlgoAPI_Fuse
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeVertex, BRepBuilderAPI_Transform
from OCP.BRepClass3d import BRepClass3d_SolidClassifier
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.GeomAbs import GeomAbs_BSplineSurface, GeomAbs_Cylinder
from OCP.gp import gp_Ax2, gp_Ax3, gp_Dir, gp_Lin, gp_Pnt, gp_Trsf
from OCP.IntCurvesFace import IntCurvesFace_ShapeIntersector
from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_IN, TopAbs_OUT, TopAbs_VERTEX
from OCP.TopExp import TopExp
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS

from . import geometria as geo
from . import solidos_crear as sc
from .solidos_crear_roscas import List_TopoDS_Shape


class HolguraEnRosca(geo.ErrorGeometria):
    """La rosca se reconoce pero no se puede agrandar con la medida comprobada: el mensaje dice qué hacer (P-158)."""

    def __init__(self):
        super().__init__("⚠ Editá la Rosca y tildá Holgura.")


class SinVia(Exception):
    """El atajo no aplica o no pasó el control. `es_rosca`: se reconoció una rosca helicoidal."""

    es_rosca = False


def _v(p):
    return np.array([p.X(), p.Y(), p.Z()])


def _roscas(solido):
    """[(origen, eje, caras helicoidales)]: las caras B-spline que tocan un cilindro, agrupadas por el eje de este."""
    caras = geo.caras(solido)
    helicoidales = [c for c in caras if BRepAdaptor_Surface(c).GetType() == GeomAbs_BSplineSurface]
    if not helicoidales:
        return []
    vecinas = geo.IndexedDataMap_TopoDS_Shape_List_TopoDS_Shape_TopTools_ShapeMapHasher()     # arista → sus caras
    TopExp.MapShapesAndAncestors_s(solido, TopAbs_EDGE, TopAbs_FACE, vecinas)
    grupos = []       # (origen, eje, caras): uno por eje, son pocos
    for cara in helicoidales:
        for otra in (TopoDS.Face(f) for a in geo._explorar(cara, TopAbs_EDGE)
                     for f in geo.lista_occ(vecinas.FindFromKey(a))):
            sup = BRepAdaptor_Surface(otra)
            if sup.GetType() != GeomAbs_Cylinder:
                continue
            eje = sup.Cylinder().Axis()
            o, z = _v(eje.Location()), _v(eje.Direction())
            z = -z if z[np.argmax(np.abs(z))] < 0 else z
            o = o - z * float(o @ z)                       # el punto del eje más cercano al origen
            g = next((g for g in grupos if np.linalg.norm(g[0] - o) < 1e-6 and np.linalg.norm(g[1] - z) < 1e-9), None)
            if g is None:
                grupos.append(g := (o, z, []))
            g[2].append(cara)
            break
    return [(o, z, tramo) for o, z, todas in grupos for tramo in _tramos(o, z, todas)]


def _tramos(o, z, caras):
    """Las caras de un mismo eje separadas en roscas: dos tramos que no se tocan (un espárrago) son dos."""
    def alturas(cara):
        return [float((_v(BRep_Tool.Pnt_s(TopoDS.Vertex(v))) - o) @ z) for v in geo._explorar(cara, TopAbs_VERTEX)]

    tramos, tope = [], -math.inf
    for h, i in sorted(((alturas(c), i) for i, c in enumerate(caras)), key=lambda x: min(x[0])):
        if min(h) > tope + 1e-3:
            tramos.append([])
        tramos[-1].append(caras[i])
        tope = max(tope, *h)
    return tramos


def _medir(solido, o, z, caras):
    """El perfil del surco medido sobre el sólido, con rectas paralelas al eje: paso, mano, ancho en dos radios y
    fase; los radios y el tramo salen de los vértices de las caras helicoidales."""
    puntos = np.array([_v(BRep_Tool.Pnt_s(TopoDS.Vertex(v))) for c in caras for v in geo._explorar(c, TopAbs_VERTEX)])
    alturas = (puntos - o) @ z
    radios = np.linalg.norm(puntos - o - np.outer(alturas, z), axis=1)
    za, zb, r_a, r_b = alturas.min(), alturas.max(), radios.min(), radios.max()
    if r_b - r_a < 1e-2 or zb - za < 1e-2:
        raise SinVia("no es un filete")
    x = np.cross(z, (1.0, 0.0, 0.0) if abs(z[0]) < 0.9 else (0.0, 1.0, 0.0))
    x /= np.linalg.norm(x)
    y = np.cross(z, x)
    cortador = IntCurvesFace_ShapeIntersector()
    cortador.Load(solido, 1e-7)

    def huecos(r, angulo):
        """Los tramos vacíos enteros dentro de (za, zb) sobre la recta a radio `r` y ángulo `angulo`."""
        p = o + r * (math.cos(angulo) * x + math.sin(angulo) * y)
        cortador.Perform(gp_Lin(gp_Pnt(*p), gp_Dir(*z)), -1e5, 1e5)
        cortes = []
        for t in sorted(cortador.WParameter(i) for i in range(1, cortador.NbPnt() + 1)):
            if not cortes or t - cortes[-1] > 1e-6:
                cortes.append(t)
        base = float((p - o) @ z)
        cortes = [base + t for t in cortes]
        if len(cortes) % 2:
            return []
        return [(a, b) for a, b in zip(cortes[1::2], cortes[2::2], strict=False) if a > za + 1e-4 and b < zb - 1e-4]

    r1, r2 = r_a + 0.3 * (r_b - r_a), r_a + 0.7 * (r_b - r_a)
    giro, pasos = 0.15, []
    angulos = [k * math.tau / 8 for k in range(8)]
    for angulo in angulos:
        uno, dos = huecos(r1, angulo), huecos(r1, angulo + giro)
        for a, b in uno:
            if dos:
                c = min(dos, key=lambda h: abs(h[0] - a))
                if abs((c[1] - c[0]) - (b - a)) < 1e-4:
                    pasos.append((c[0] - a) * math.tau / giro)
    if len(pasos) < 3:
        raise SinVia("sin paso medible")
    avance = float(np.median(pasos))
    paso, mano = abs(avance), 1.0 if avance > 0 else -1.0
    if paso < 0.05 or np.ptp(pasos) > 1e-3 * paso:
        raise SinVia("paso irregular")
    anchos, fases = [], []
    for r in (r1, r2):
        medidos = [(b - a, (a + b) / 2 - mano * paso * angulo / math.tau) for angulo in angulos for a, b in huecos(r, angulo)]
        if not medidos:
            raise SinVia("sin un surco entero para medir")
        ancho, fase = medidos[0]
        if any(abs(w - ancho) > 1e-4 or abs(math.remainder(f - fase, paso)) > 1e-4 for w, f in medidos):
            raise SinVia("surco irregular o de varias entradas")
        anchos.append(ancho)
        fases.append(fase)
    if abs(math.remainder(fases[1] - fases[0], paso)) > 1e-4:
        raise SinVia("perfil asimétrico")
    # los vértices de las caras B-spline yerran ~5·10⁻⁵: el anillo tiene que coincidir con el cilindro exacto
    for r in _radios_coaxiales(solido, o, z):
        r_a, r_b = r if abs(r - r_a) < 1e-3 else r_a, r if abs(r - r_b) < 1e-3 else r_b
    pendiente = (anchos[1] - anchos[0]) / (r2 - r1)      # ancho que gana el surco por mm de radio
    if abs(pendiente) < 0.05:
        raise SinVia("flancos rectos")
    return {"o": o, "z": z, "x": x, "za": za, "zb": zb, "ra": r_a, "rb": r_b, "paso": paso, "mano": mano,
            "interna": pendiente < 0, "fase": fases[0], "r1": r1, "w1": anchos[0], "pendiente": pendiente}


def _radios_coaxiales(solido, o, z):
    """Los radios de las caras cilíndricas sobre el eje (o, z)."""
    radios = []
    for cara in geo.caras(solido):
        sup = BRepAdaptor_Surface(cara)
        if sup.GetType() == GeomAbs_Cylinder:
            eje = sup.Cylinder().Axis()
            if (np.linalg.norm(np.cross(_v(eje.Direction()), z)) < 1e-9
                    and np.linalg.norm(np.cross(_v(eje.Location()) - o, z)) < 1e-6):
                radios.append(sup.Cylinder().Radius())
    return radios


def _ancho(r, m):
    return m["w1"] + m["pendiente"] * (r - m["r1"])


def _anillo(o, z, r_menor, r_mayor, desde, alto):
    base = tuple(o + z * desde)
    return geo.booleano(geo.cilindro(r_mayor, alto, base=base, eje=tuple(z)),
                        geo.cilindro(r_menor, alto, base=base, eje=tuple(z)), "cortar")


def _extremo(liso, m, alto, fuera):
    """True si más allá de la punta del surco (hacia `fuera`: ±1) no hay material (rosca abierta); False si hay tope."""
    r = (m["ra"] + m["rb"]) / 2
    y = np.cross(m["z"], m["x"])
    estados = set()
    for k in range(8):
        a = (k + 0.5) * math.tau / 8
        p = m["o"] + m["z"] * (alto + fuera * 1e-3) + r * (math.cos(a) * m["x"] + math.sin(a) * y)
        estados.add(BRepClass3d_SolidClassifier(liso, gp_Pnt(*p), 1e-7).State())
    if estados == {TopAbs_OUT}:
        return True
    if estados == {TopAbs_IN}:
        return False
    raise SinVia("la punta de la rosca termina a medias")


def _pieza_roscada(m, desde, largo, cresta, r_in, w_in, r_out, w_out, hueco, tuerca):
    """La varilla (o la tuerca) roscada de `_varilla_roscada` entre `desde` y `desde + largo` sobre el eje, en la fase
    de la rosca medida. Según dónde caen las puntas de los flancos sale inválida: entonces se arma más larga y se
    recorta con planos."""
    paso, interna, o, z = m["paso"], m["interna"], m["o"], m["z"]
    volumen = sc._volumen_surco(*((cresta, r_out) if interna else (r_in, cresta)), r_in, w_in, r_out, w_out, largo, paso)
    volumen = math.pi * largo * abs((tuerca or cresta) ** 2 - (cresta if interna else hueco) ** 2) - volumen
    for extra in (0.0, 0.13 * paso, 0.37 * paso, 0.61 * paso):
        abajo = desde - extra
        pieza = sc._varilla_roscada(cresta, largo + 2 * extra, paso, r_in, w_in, r_out, w_out, hueco, tuerca)
        if m["mano"] < 0:
            espejo = gp_Trsf()
            espejo.SetMirror(gp_Ax2(gp_Pnt(), gp_Dir(0.0, 1.0, 0.0)))
            pieza = BRepBuilderAPI_Transform(pieza, espejo, True).Shape()
        # el surco de la varilla está centrado en z = −paso/2 sobre su +X (el de la tuerca, en −paso): se la gira
        fi = m["mano"] * math.tau * math.remainder(abajo + (0.0 if interna else paso / 2) - m["fase"], paso) / paso
        x = math.cos(fi) * m["x"] + math.sin(fi) * np.cross(z, m["x"])
        lugar = gp_Trsf()
        lugar.SetDisplacement(gp_Ax3(), gp_Ax3(gp_Pnt(*(o + z * abajo)), gp_Dir(*z), gp_Dir(*x)))
        pieza = pieza.Moved(TopLoc_Location(lugar))
        if extra:
            tramo = geo.cilindro(tuerca or cresta, largo, base=tuple(o + z * desde), eje=tuple(z))
            pieza = geo.booleano(pieza, tramo, "intersecar")
        if geo.es_valida(pieza) and abs(geo.volumen_exacto(pieza, _EPS) - volumen) <= 1e-5 * volumen + 1e-6:
            return pieza
    raise SinVia("no se pudo armar el tramo roscado")


def _rehacer(cuerpo, liso, m, h):
    """El tramo roscado de `cuerpo` (el liso ya agrandado) cambiado por la pieza roscada armada cara por cara
    (`_varilla_roscada`, sin booleanas entre hélices): el surco corrido `h` hacia adentro de sí mismo, en su fase."""
    paso, interna, o, z = m["paso"], m["interna"], m["o"], m["z"]
    hacia = -1.0 if interna else 1.0                         # del fondo del surco hacia la cresta, el signo en radio
    fondo = (m["rb"] if interna else m["ra"]) + hacia * h
    cresta = (m["ra"] if interna else m["rb"]) + hacia * h

    def ancho(r):    # el flanco corrido h en su normal (con la inclinación de la hélice)
        return _ancho(r, m) - 2 * h * math.sqrt(1 + m["pendiente"] ** 2 / 4 + (paso / (math.tau * r)) ** 2)

    fino = 0.002 * paso
    if ancho(fondo) < fino:                                   # el surco termina en V antes de llegar al fondo
        fondo += (fino - ancho(fondo)) / m["pendiente"]
    if (cresta - fondo) * hacia < 0.05 * paso or not fino < ancho(cresta) < 0.99 * paso:
        raise SinVia("holgura demasiado grande para la rosca")
    desde, hasta = (alto + fuera * (h if _extremo(liso, m, alto, fuera) else -h)
                    for alto, fuera in ((m["za"], -1.0), (m["zb"], 1.0)))
    largo, base = hasta - desde, o + z * desde
    r_in, r_out = sorted((fondo, cresta))
    fuera = r_out + paso / 2 if interna else cresta         # el tramo que se cambia
    cilindro = geo.cilindro(fuera, largo, base=tuple(base), eje=tuple(z))
    vacio = geo.booleano(cilindro, cuerpo, "cortar")
    hueco, sobra = 0.0, 0.0 if geo.esta_vacia(vacio) else geo.volumen_exacto(vacio)
    if interna:
        sobra -= math.pi * cresta ** 2 * largo      # el agujero mismo
    redondeo = 4 * cresta * h ** 2                  # la arista redondeada de cada extremo
    if abs(sobra) > redondeo:       # lo único que puede faltar es un hueco coaxial (un eje hueco)
        radios = [] if interna else [r for r in _radios_coaxiales(cuerpo, o, z) if r < r_in - 1e-3]
        hueco = next((r for r in radios if abs(sobra - math.pi * r ** 2 * largo) <= 2 * redondeo), 0.0)
        if not hueco:
            raise SinVia("el tramo roscado tiene huecos que no son de la rosca")
    pieza = _pieza_roscada(m, desde, largo, cresta, r_in, ancho(r_in), r_out, ancho(r_out), hueco,
                           fuera if interna else 0.0)
    resto = geo.booleano(cuerpo, cilindro, "cortar")
    if geo.esta_vacia(resto):
        hecho = pieza
    else:       # sin `geo.booleano`: unificaría las caras de una vuelta (ver `_varilla_roscada`)
        pegado, args, herr = BRepAlgoAPI_Fuse(), List_TopoDS_Shape(), List_TopoDS_Shape()
        args.Append(resto)
        herr.Append(pieza)
        pegado.SetArguments(args)
        pegado.SetTools(herr)
        pegado.SetNonDestructive(True)
        pegado.SetGlue(BOPAlgo_GlueShift)        # solo se tocan en caras planas y cilindros: no busca cruces
        pegado.Build()
        if not pegado.IsDone():
            raise SinVia("no se pudo pegar el tramo roscado")
        hecho = pegado.Shape()
    esperado = geo.volumen_exacto(cuerpo, _EPS) - sc._volumen_surco(
        *((cresta, r_out) if interna else (r_in, cresta)), r_in, ancho(r_in), r_out, ancho(r_out), largo, paso)
    if abs(geo.volumen_exacto(hecho, _EPS) - esperado) > redondeo + 1e-5 * esperado:
        raise SinVia("el tramo roscado no dio el volumen de la rosca")
    return hecho


_EPS = 1e-6     # B-249: la integración por defecto yerra en las hélices


def _control(resultado, solido, h, medidas_rosca):
    """La separación medida en puntos de cada cara del resultado: nunca menos que `h`; fuera de las puntas de la rosca
    (ahí la arista viva entre la cara del extremo y el flanco queda más lejos), tampoco más que en una esquina viva."""
    original = geo.compuesto(geo.caras(solido))
    geo.teselar(resultado)
    minimo, medidas = math.inf, []
    for cara in geo.caras(resultado):
        lugar = TopLoc_Location()
        malla = BRep_Tool.Triangulation_s(cara, lugar)
        if malla is None:
            raise SinVia("control: cara sin malla")
        n = malla.NbNodes()
        for i in sorted({1 + n * k // 5 for k in (1, 2, 3, 4)} & set(range(1, n + 1))):
            p = malla.Node(i).Transformed(lugar.Transformation())
            d = BRepExtrema_DistShapeShape(BRepBuilderAPI_MakeVertex(p).Vertex(), original)
            if not d.IsDone():
                raise SinVia("control: no se pudo medir")
            minimo = min(minimo, d.Value())
            punta = any(abs(float((_v(p) - m["o"]) @ m["z"]) - alto) < 2 * h
                        for m in medidas_rosca for alto in (m["za"], m["zb"]))
            if not punta:
                medidas.append(d.Value())
    if not medidas or not h - 0.02 <= minimo <= h + 0.02 or max(medidas) > 1.5 * h + 0.02:
        raise SinVia(f"control: separación {minimo:.3f}–{max(medidas, default=0):.3f}")


def agrandar_roscado(solido, h, agrandar_liso):
    """El sólido roscado agrandado `h` mm por lado. `agrandar_liso(cuerpo, h)` agranda el cuerpo sin la rosca.
    None si no tiene caras de rosca; `SinVia` si las tiene y el atajo no se pudo hacer con la medida comprobada."""
    medidas = []
    try:
        grupos = _roscas(solido)
        if not grupos:
            return None
        medidas += [_medir(solido, o, z, caras) for o, z, caras in grupos]
        liso, volumen = solido, geo.volumen_exacto(solido)
        for m in medidas:
            # primero se saca el tramo entero (se lleva las caras helicoidales) y después se rellena con un anillo liso:
            # unir directo sobre la hélice dejaba sólidos inválidos. `meter` se mete en el material; `sobra`, en el aire
            meter, sobra = 0.02 * m["paso"], 0.05 * m["paso"]
            r_menor, r_mayor = (m["ra"], m["rb"] + meter) if m["interna"] else (m["ra"] - meter, m["rb"])
            desde, hasta = (m[k] + f * sobra if _extremo(liso, m, m[k], f) else m[k]     # en una punta abierta, de más
                            for k, f in (("za", -1.0), ("zb", 1.0)))
            saca = (r_menor - sobra, r_mayor) if m["interna"] else (r_menor, r_mayor + sobra)
            liso = geo.booleano(liso, _anillo(m["o"], m["z"], *saca, desde, hasta - desde), "cortar")
            liso = geo.booleano(liso, _anillo(m["o"], m["z"], r_menor, r_mayor, m["za"], m["zb"] - m["za"]), "unir")
            # lo rellenado tiene que ser exactamente el surco: si hay ranuras o agujeros en la rosca, sobra
            surco = sc._volumen_surco(m["ra"], m["rb"], m["ra"], _ancho(m["ra"], m), m["rb"], _ancho(m["rb"], m),
                                      m["zb"] - m["za"], m["paso"])
            antes, volumen = volumen, geo.volumen_exacto(liso)
            if abs(volumen - antes - surco) > 2e-3 * surco:
                raise SinVia("hay algo más que la rosca en su tramo")
        liso = geo.unificar_caras(liso)
        solidos = geo.solidos(liso)
        if len(solidos) != 1:
            raise SinVia("el cuerpo sin rosca quedó en partes")
        resultado = agrandar_liso(solidos[0], h)
        for m in medidas:
            resultado = _rehacer(resultado, solidos[0], m, h)
        if len(geo.solidos(resultado)) != 1 or not geo.es_valida(resultado):
            raise SinVia("resultado inválido")
        _control(resultado, solido, h, medidas)
    except SinVia as e:
        e.es_rosca = bool(medidas)      # sin un helicoide medido no se sabe si es una rosca: va el desfase de siempre
        raise
    except Exception as e:  # noqa: BLE001 — el atajo nunca muestra su error: va el camino de siempre
        falla = SinVia(f"{type(e).__name__}: {e}")
        falla.es_rosca = bool(medidas)
        raise falla from e
    return resultado
