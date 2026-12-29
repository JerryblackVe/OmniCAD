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
from OCP.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Surface
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeVertex, BRepBuilderAPI_Transform
from OCP.BRepClass3d import BRepClass3d_SolidClassifier
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.GeomAbs import GeomAbs_BSplineSurface, GeomAbs_Cylinder, GeomAbs_Plane
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
from OCP.gp import gp_Ax2, gp_Ax3, gp_Dir, gp_Lin, gp_Pnt, gp_Trsf
from OCP.IntCurvesFace import IntCurvesFace_ShapeIntersector
from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_IN, TopAbs_OUT, TopAbs_VERTEX
from OCP.TopExp import TopExp
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS

from . import consultas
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
    mensaje = "⚠ La rosca no admite ese desfase"      # el que ve la persona en Desfase de cara (≤ 45 letras)


class Limite(SinVia):
    """Un límite de la geometría: el mensaje dice qué hacer."""

    def __init__(self, motivo, mensaje):
        super().__init__(motivo)
        self.mensaje = mensaje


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
                # cerca de una punta falta el par y el más cercano es el de otra vuelta: no cuenta
                if abs(c[0] - a) < (b - a) / 2 and abs((c[1] - c[0]) - (b - a)) < 1e-4:
                    pasos.append((c[0] - a) * math.tau / giro)
    if len(pasos) < 3:
        raise SinVia("sin paso medible")
    avance = float(np.median(pasos))
    paso, mano = abs(avance), 1.0 if avance > 0 else -1.0
    if paso < 0.05 or np.ptp(pasos) > 1e-3 * paso:
        raise SinVia("paso irregular")
    # la fase se corre con el error del paso medido, que crece con el largo (una tuerca con caras: 1,6·10⁻⁴ en 20 mm)
    anchos, fases, tolerancia = [], [], 1e-4 + 1e-5 * (zb - za)
    for r in (r1, r2):
        medidos = [(b - a, (a + b) / 2 - mano * paso * angulo / math.tau) for angulo in angulos for a, b in huecos(r, angulo)]
        if not medidos:
            raise SinVia("sin un surco entero para medir")
        ancho, fase = medidos[0]
        if any(abs(w - ancho) > 1e-4 or abs(math.remainder(f - fase, paso)) > tolerancia for w, f in medidos):
            raise SinVia("surco irregular o de varias entradas")
        anchos.append(ancho)
        fases.append(fase)
    if abs(math.remainder(fases[1] - fases[0], paso)) > tolerancia:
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


def _perfil(m, h):
    """(fondo, cresta, ancho(r)) del surco corrido `h` hacia adentro de sí mismo (h > 0 agrega material, h < 0 lo saca).
    Si los flancos se cruzan antes del fondo o de la cresta, el filete termina en punta ahí."""
    paso, interna = m["paso"], m["interna"]
    hacia = -1.0 if interna else 1.0                         # del fondo del surco hacia la cresta, el signo en radio
    fondo = (m["rb"] if interna else m["ra"]) + hacia * h
    cresta = (m["ra"] if interna else m["rb"]) + hacia * h

    def ancho(r):    # el flanco corrido h en su normal (con la inclinación de la hélice)
        return _ancho(r, m) - 2 * h * math.sqrt(1 + m["pendiente"] ** 2 / 4 + (paso / (math.tau * r)) ** 2)

    fino = 0.002 * paso
    for _ in range(3):        # el ancho no es del todo lineal en r (la inclinación): se ajusta un par de veces
        if ancho(fondo) < fino:
            fondo += (fino - ancho(fondo)) / m["pendiente"]
        if ancho(cresta) > paso - fino:
            cresta += (paso - fino - ancho(cresta)) / m["pendiente"]
    if (cresta - fondo) * hacia < 0.05 * paso or not fino / 2 < ancho(cresta) < paso:
        raise Limite("el desfase consume el filete", "⚠ Desfase grande para la rosca: probá menos")
    return fondo, cresta, ancho


def _exigir_pared(solido, m, d):
    """Desfase: la rosca corrida `d` no puede atravesar la pared (la de una tuerca o la de un eje hueco)."""
    interna, o, z = m["interna"], m["o"], m["z"]
    fondo = _perfil(m, d)[0]
    if interna:       # la cara recta (cilindro coaxial o cara plana paralela al eje) más cercana por fuera, en su tramo
        pared = math.inf
        for cara in geo.caras(solido):
            radio, sup = _radio_coaxial(cara, m), BRepAdaptor_Surface(cara)
            if radio is None and sup.GetType() == GeomAbs_Plane:
                plano = sup.Plane()
                n = _v(plano.Axis().Direction())
                radio = abs(float((_v(plano.Location()) - o) @ n)) if abs(float(n @ z)) < 1e-9 else None
            if radio is not None and radio > m["rb"] + 0.05:
                alturas = [float((_v(BRep_Tool.Pnt_s(TopoDS.Vertex(v))) - o) @ z) for v in geo._explorar(cara, TopAbs_VERTEX)]
                if min(alturas) < m["zb"] - 1e-3 and max(alturas) > m["za"] + 1e-3:
                    pared = min(pared, radio)
        queda, maximo = pared - fondo, pared - m["rb"]
    else:
        pared = max((r for r in _radios_coaxiales(solido, o, z) if r < m["ra"] - 1e-3), default=0.0)
        queda, maximo = fondo - pared, m["ra"] - pared
    if pared and queda < 0.02:
        maximo = math.floor((maximo - 0.02) * 10) / 10
        raise Limite("la rosca atraviesa la pared", f"⚠ Pared fina: usá hasta {maximo:g} mm".replace(".", ","))


def _rehacer(cuerpo, liso, m, h, puntas=True):
    """El tramo roscado de `cuerpo` (el liso ya agrandado) cambiado por la pieza roscada armada cara por cara
    (`_varilla_roscada`, sin booleanas entre hélices): el surco corrido `h` hacia adentro de sí mismo, en su fase.
    `puntas`: las puntas de la rosca también se corren (todo el cuerpo se agrandó)."""
    paso, interna, o, z = m["paso"], m["interna"], m["o"], m["z"]
    fondo, cresta, ancho = _perfil(m, h)
    desde, hasta = ((alto + fuera * (h if _extremo(liso, m, alto, fuera) else -h)) if puntas else alto
                    for alto, fuera in ((m["za"], -1.0), (m["zb"], 1.0)))
    largo, base = hasta - desde, o + z * desde
    r_in, r_out = sorted((fondo, cresta))
    # la arista redondeada de cada extremo (sin correr las puntas, solo el ruido numérico)
    redondeo = 4 * cresta * h ** 2 if puntas else 1e-6 * geo.volumen_exacto(cuerpo, _EPS)
    # el tramo que se cambia: en un agujero llega medio paso adentro de la pared; si es más fina (o tiene caras o un
    # chaflán más cerca), menos
    anchos = (paso / 2, paso / 10, paso / 100) if interna else (0.0,)
    pared = min((r for r in _radios_coaxiales(cuerpo, o, z) if r > r_out + 1e-3), default=math.inf) if interna else 0.0
    for margen in anchos:
        fuera = min(r_out + margen, (r_out + pared) / 2) if interna else cresta
        cilindro = geo.cilindro(fuera, largo, base=tuple(base), eje=tuple(z))
        vacio = geo.booleano(cilindro, cuerpo, "cortar")
        hueco, sobra = 0.0, 0.0 if geo.esta_vacia(vacio) else geo.volumen_exacto(vacio)
        if interna:
            sobra -= math.pi * cresta ** 2 * largo      # el agujero mismo
        if abs(sobra) <= redondeo:
            break
    else:       # lo único que puede faltar es un hueco coaxial (un eje hueco)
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


def _alisar(solido, medidas):
    """El sólido sin las roscas: cada surco rellenado. `SinVia` si en el tramo hay algo más que la rosca."""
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
            raise Limite("hay algo más que la rosca en su tramo", "⚠ Rosca cortada: desfasá antes de cortarla")
    liso = geo.unificar_caras(liso)
    solidos = geo.solidos(liso)
    if len(solidos) != 1:
        raise SinVia("el cuerpo sin rosca quedó en partes")
    return solidos[0]


def agrandar_roscado(solido, h, agrandar_liso):
    """El sólido roscado agrandado `h` mm por lado. `agrandar_liso(cuerpo, h)` agranda el cuerpo sin la rosca.
    None si no tiene caras de rosca; `SinVia` si las tiene y el atajo no se pudo hacer con la medida comprobada."""
    medidas = []
    try:
        grupos = _roscas(solido)
        if not grupos:
            return None
        medidas += [_medir(solido, o, z, caras) for o, z, caras in grupos]
        liso = _alisar(solido, medidas)
        resultado = agrandar_liso(liso, h)
        for m in medidas:
            resultado = _rehacer(resultado, liso, m, h)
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


def _es_de_rosca(cara, caras, m):
    """True si `cara` es un flanco de la rosca, o el cilindro de su fondo o cresta."""
    if any(cara.IsSame(c) for c in caras):
        return True
    sup = BRepAdaptor_Surface(cara)
    if sup.GetType() != GeomAbs_Cylinder:
        return False
    radio = _radio_coaxial(cara, m)
    if radio is None or min(abs(radio - m["ra"]), abs(radio - m["rb"])) > 1e-3:
        return False
    aristas = [a for c in caras for a in geo._explorar(c, TopAbs_EDGE)]
    return any(a.IsSame(b) for b in geo._explorar(cara, TopAbs_EDGE) for a in aristas)


def _normal_en(cara, p):
    """La normal hacia afuera de `cara` en el punto más cercano a `p`."""
    proy = GeomAPI_ProjectPointOnSurf(gp_Pnt(*map(float, p)), BRep_Tool.Surface_s(cara))
    return sc._normal_orientada(cara, *proy.LowerDistanceParameters())[1]


def _la_misma_cara(cara, liso, normal_de):
    """La cara de `liso` que sigue a `cara` (misma superficie, pasando por uno de sus puntos), o None."""
    tipo = BRepAdaptor_Surface(cara).GetType()
    p = normal_de(cara)[0]
    if not consultas.punto_en_cara(cara, p, 1e-6):     # el centro de una corona cae en su hueco
        tris = geo.teselar_por_cara(cara)[0][1]
        areas = np.linalg.norm(np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0]), axis=1)
        proy = GeomAPI_ProjectPointOnSurf(gp_Pnt(*map(float, tris[areas.argmax()].mean(0))), BRep_Tool.Surface_s(cara))
        p = _v(proy.NearestPoint())
    punto = BRepBuilderAPI_MakeVertex(gp_Pnt(*map(float, p))).Vertex()
    for otra in geo.caras(liso):
        if BRepAdaptor_Surface(otra).GetType() != tipo:
            continue
        d = BRepExtrema_DistShapeShape(punto, otra)
        if d.IsDone() and d.Value() < 1e-5 and float(np.dot(_normal_en(cara, p), _normal_en(otra, p))) > 0.99:
            return otra
    return None


def _radio_coaxial(cara, m):
    """El radio de `cara` si es un cilindro sobre el eje de la rosca `m`; si no, None."""
    sup = BRepAdaptor_Surface(cara)
    if sup.GetType() != GeomAbs_Cylinder:
        return None
    eje = sup.Cylinder().Axis()
    if (np.linalg.norm(np.cross(_v(eje.Direction()), m["z"])) > 1e-9
            or np.linalg.norm(np.cross(_v(eje.Location()) - m["o"], m["z"])) > 1e-6):
        return None
    return sup.Cylinder().Radius()


def _ajustar_cresta(cuerpo, liso, m, cresta, posibles):
    """El cilindro del tramo roscado de `cuerpo` llevado al radio de la cresta que se va a rehacer. Hoy puede estar en
    cualquiera de los radios `posibles`: sacar lo que ya no está o agregar lo que ya está no cambia nada."""
    meter, sobra = 0.02 * m["paso"], 0.05 * m["paso"]
    for lejos in (min(posibles), max(posibles)):
        if abs(lejos - cresta) < 1e-9:
            continue
        saca = (lejos > cresta) != m["interna"]
        desde, hasta = (m[k] + f * sobra if saca and _extremo(liso, m, m[k], f) else m[k]
                        for k, f in (("za", -1.0), ("zb", 1.0)))
        if saca and m["interna"]:
            herramienta = geo.cilindro(cresta, hasta - desde, base=tuple(m["o"] + m["z"] * desde), eje=tuple(m["z"]))
        else:
            r_menor, r_mayor = (cresta, lejos + meter) if lejos > cresta else (lejos - meter, cresta)
            herramienta = _anillo(m["o"], m["z"], r_menor, r_mayor, desde, hasta - desde)
        cuerpo = geo.booleano(cuerpo, herramienta, "cortar" if saca else "unir")
    return cuerpo


def _hay_helice(o, z, caras):
    """True si algún borde de `caras` es una hélice sobre el eje: es una rosca aunque no se pueda medir (partida por
    ranuras), y ahí el desfase del kernel tarda 20 s para fallar."""
    for arista in (TopoDS.Edge(a) for c in caras for a in geo._explorar(c, TopAbs_EDGE)):
        curva = BRepAdaptor_Curve(arista)
        p = np.array([_v(curva.Value(t)) - o for t in np.linspace(curva.FirstParameter(), curva.LastParameter(), 9)])
        alto = p @ z
        radial = p - np.outer(alto, z)
        radios = np.linalg.norm(radial, axis=1)
        if np.ptp(radios) > 1e-3 or np.ptp(alto) < 1e-2:
            continue
        x = radial[0] / radios[0]
        giro = np.unwrap(np.arctan2(radial @ np.cross(z, x), radial @ x))
        if np.ptp(giro) > 0.1 and np.abs(np.polyval(np.polyfit(giro, alto, 1), giro) - alto).max() < 1e-3:
            return True
    return False


def aristas_de_filete(forma):
    """B-2468: (aristas, caras) de las roscas modeladas, en mapas de OCC: las caras del filete y las aristas que quedan
    adentro (hélices y uniones entre ellas). Las que tocan otra cara (las de las tapas) no entran."""
    filete = geo.IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher()
    roscas = [g for g in _roscas(forma) if _hay_helice(*g)]
    caras = geo.IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher()      # flancos y los cilindros que los tocan
    if not roscas:
        return filete, caras
    vecinas = geo.IndexedDataMap_TopoDS_Shape_List_TopoDS_Shape_TopTools_ShapeMapHasher()      # arista → sus caras
    TopExp.MapShapesAndAncestors_s(forma, TopAbs_EDGE, TopAbs_FACE, vecinas)

    def al_lado(cara):
        return [TopoDS.Face(f) for a in geo._explorar(cara, TopAbs_EDGE) for f in geo.lista_occ(vecinas.FindFromKey(a))]
    for o, z, tramo in roscas:
        for cara in tramo:
            caras.Add(cara)
            for otra in al_lado(cara):
                if _radio_coaxial(otra, {"o": o, "z": z}):
                    caras.Add(otra)
    for i in range(1, vecinas.Size() + 1):
        if all(caras.Contains(f) for f in geo.lista_occ(vecinas.FindFromIndex(i))):
            filete.Add(vecinas.FindKey(i))
    return filete, caras


def parte_de_rosca(solido, caras):
    """True si `caras` toma parte de una rosca modelada y no toda: al desfasarlas se mueve entera (B-2461)."""
    try:
        todas = geo.caras(solido)
        for o, z, tramo in _roscas(solido):
            eje = {"o": o, "z": z}     # medir lanza rayos contra todo el sólido: solo si lo elegido puede ser de esta rosca
            if not any(_radio_coaxial(c, eje) or any(c.IsSame(f) for f in tramo) for c in caras):
                continue
            m = _medir(solido, o, z, tramo)
            elegidas = sum(_es_de_rosca(c, tramo, m) for c in caras)
            if elegidas and elegidas < sum(_es_de_rosca(c, tramo, m) for c in todas):
                return True
    except Exception:  # noqa: BLE001 — es un dato de la tarjeta: lo que no se puede medir lo informa el desfase
        pass
    return False


def desfasar_roscado(solido, caras, d, normal_de, desfasar_liso):
    """B-2461: Desfase de cara sobre un sólido con rosca modelada. Las roscas con alguna cara elegida se rehacen con
    flancos, fondo y cresta corridos `d` en su normal (`_rehacer`); las demás caras elegidas se desfasan sobre el cuerpo
    sin rosca (`desfasar_liso(liso, caras)`). Devuelve el resultado o None si no hay rosca que medir. `SinVia` si la hay y no sale."""
    medidas, grupos, ajeno = [], [], False
    try:
        grupos = _roscas(solido)
        if not grupos:
            return None
        medidas += [_medir(solido, o, z, tramo) for o, z, tramo in grupos]
        de_rosca = [[c for c in caras if _es_de_rosca(c, tramo, m)]
                    for (_, _, tramo), m in zip(grupos, medidas, strict=True)]
        for m, elegidas in zip(medidas, de_rosca, strict=True):
            if elegidas:
                _exigir_pared(solido, m, d)
        liso = _alisar(solido, medidas)
        otras, puntas = [], [dict(m) for m in medidas]
        for cara in caras:
            if any(cara.IsSame(c) for elegidas in de_rosca for c in elegidas):
                continue
            nueva = _la_misma_cara(cara, liso, normal_de)
            plana = BRepAdaptor_Surface(cara).GetType() == GeomAbs_Plane
            p, n = normal_de(cara)
            en_punta = False
            for i, m in enumerate(medidas):       # la punta de la rosca sigue a la tapa que se mueve
                alto, sentido = float((np.asarray(p, float) - m["o"]) @ m["z"]), float(np.dot(n, m["z"]))
                for k in ("za", "zb"):
                    if plana and abs(abs(sentido) - 1) < 1e-9 and abs(alto - m[k]) < 1e-4:
                        en_punta = True
                        if nueva is not None:
                            puntas[i][k] = m[k] + d * sentido
                        else:                     # la pared donde termina el surco: es de la rosca
                            de_rosca[i].append(cara)
            if nueva is not None:
                otras.append(nueva)
            elif not en_punta:
                raise SinVia("una cara elegida no está en el cuerpo sin rosca")
        ajeno = True                     # sus errores ya traen su mensaje
        resultado = desfasar_liso(liso, otras) if otras else liso
        ajeno = False
        for (_, _, tramo), m, final, elegidas in zip(grupos, medidas, puntas, de_rosca, strict=True):
            h = d if elegidas else 0.0
            # un cuello liso del mismo diámetro que la cresta es, sin la rosca, la misma cara: al desfasarlo se llevó
            # también el tramo roscado
            vieja = m["ra"] if m["interna"] else m["rb"]
            if h or any(abs((_radio_coaxial(c, m) or 0.0) - vieja) < 1e-3 for c in otras):
                resultado = _ajustar_cresta(resultado, liso, final, _perfil(final, h)[1],
                                            (vieja, vieja - d if m["interna"] else vieja + d))
            resultado = _rehacer(resultado, liso, final, h, puntas=False)
        if len(geo.solidos(resultado)) != 1 or not geo.es_valida(resultado):
            raise SinVia("resultado inválido")
    except SinVia as e:
        e.es_rosca = bool(medidas) or any(_hay_helice(*g) for g in grupos)
        raise
    except Exception as e:  # noqa: BLE001 — el atajo nunca muestra su error: va el camino de siempre
        if ajeno and isinstance(e, geo.ErrorGeometria):
            raise
        falla = SinVia(f"{type(e).__name__}: {e}")
        falla.es_rosca = bool(medidas)
        raise falla from e
    return resultado
