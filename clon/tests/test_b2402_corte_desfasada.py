"""B-2402: cortar un cuerpo vaciado de contorno spline sacaba material de más (o media pared) sin avisar: el kernel
interseca mal la cara desfasada de la pared interior. Se hace además con esa cara como B-spline; vale el resultado de
siempre si coincide (un empalme posterior sigue entrando) y si no, el de la B-spline."""
import gzip
import io
import math
from pathlib import Path

import pytest
from OCP.BRep import BRep_Builder
from OCP.BRepBuilderAPI import (
    BRepBuilderAPI_Copy,
    BRepBuilderAPI_MakeEdge,
    BRepBuilderAPI_MakeFace,
    BRepBuilderAPI_MakeVertex,
    BRepBuilderAPI_MakeWire,
)
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepGProp import BRepGProp
from OCP.BRepTools import BRepTools
from OCP.gp import gp_Pnt
from OCP.TopoDS import TopoDS_Shape

from omnicad import api
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import referencias as refs
from omnicad.nucleo import solidos_modificar as sm

# Riñón de 51 × 60 con el que se vio la falla (media vuelta; la otra es su espejo) y uno chico para el empalme.
MEDIO = [[30, 0], [29.842, 3.057], [29.37, 6.085], [28.589, 9.056], [27.511, 11.94], [26.146, 14.707], [24.509, 17.324],
         [22.616, 19.758], [20.482, 21.975], [18.128, 23.946], [15.579, 25.648], [12.86, 27.067], [10.006, 28.203],
         [7.052, 29.059], [4.036, 29.642], [0.993, 29.949], [-2.048, 29.963], [-5.063, 29.649], [-8.028, 28.956],
         [-10.908, 27.837], [-13.648, 26.266], [-16.156, 24.248], [-18.301, 21.839], [-19.933, 19.137],
         [-20.921, 16.263], [-21.203, 13.339], [-20.833, 10.463], [-20.011, 7.694], [-19.05, 5.045], [-18.289, 2.495],
         [-18, 0]]
GRANDE = MEDIO + [[x, -y] for x, y in MEDIO[-2:0:-1]]
CHICO = [[-20, 0], [-16, 11], [-4, 12], [2, 6], [10, 9], [19, 7], [18, -8], [4, -12], [-14, -11]]


def brep_de_prueba(nombre):
    forma = TopoDS_Shape()
    with gzip.open(Path(__file__).parent / "datos" / f"{nombre}.brep.gz") as archivo:
        BRepTools.Read_s(forma, io.BytesIO(archivo.read()), BRep_Builder())
    return forma


def llamar(s, nombre, **args):
    r = api.llamar(s, nombre, args)
    assert r["ok"], r
    return r


def cuerpo(s):
    (c,) = s.doc.estado_final.cuerpos.values()
    return c


def vaciado(contorno, boca=">Z"):
    """El contorno extruido 10 mm y vaciado 1 mm, abierto por `boca`."""
    s = api.Sesion()
    llamar(s, "create_sketch", plane="XY")
    llamar(s, "draw_spline", points=contorno, closed=True)
    llamar(s, "extrude", sketch=s.doc.operaciones[-1].id, distance=10)
    llamar(s, "shell", body=cuerpo(s).nombre, faces=[boca], thickness=1)
    return s


def extruir_circulo(s, y, operacion):
    """Cilindro de radio 1,5 a lo largo de X (atraviesa las dos paredes), a la altura `y`."""
    llamar(s, "create_sketch", plane="YZ")
    llamar(s, "draw_circle", center_x=y, center_y=5.03, radius=1.5)
    llamar(s, "extrude", sketch=s.doc.operaciones[-1].id, distance=80, direction="symmetric", operation=operacion)


@pytest.mark.parametrize("y, comun", [(-8, 14.82), (-1.4, 14.22)])      # antes del arreglo: 7,47 y 7,07
def test_la_booleana_no_pierde_media_pared(y, comun):
    forma = cuerpo(vaciado(GRANDE)).forma
    herramienta = geo.cilindro(1.5, 60, (-23, y, 5.03), (1, 0, 0))       # la costura, hacia +Z
    assert geo.volumen(geo.booleano(forma, herramienta, "intersecar")) == pytest.approx(comun, abs=0.05)


# Antes del arreglo sacaba 356 mm³ en vez de 14, con 5 caras y sin avisar; el Auditor lo ve a 0,1 µm de diferencia.
@pytest.mark.parametrize("y", [0.11, 0.1101])
def test_extruir_cortar_en_la_costura_de_la_spline_no_se_come_la_pared(y, monkeypatch):
    s = vaciado(GRANDE, "<Z")
    original, llegaron = geo._booleana, []

    def espia(objetivo, *args, **kwargs):
        llegaron.append(geo._tiene_cara_desfasada(objetivo))
        return original(objetivo, *args, **kwargs)

    monkeypatch.setattr(geo, "_booleana", espia)
    extruir_circulo(s, y, "cut")
    assert llegaron[0] is False         # la pared llega a la booleana ya convertida a B-spline
    forma = cuerpo(s).forma
    assert geo.es_valida(forma)
    assert len(geo.caras(forma)) == 7        # las 5 de la pieza y las paredes de los dos agujeros


def test_un_corte_que_ya_salia_bien_queda_igual_y_el_empalme_entra():
    s = vaciado(CHICO)
    extruir_circulo(s, -3, "cut")
    forma = cuerpo(s).forma
    assert geo._tiene_cara_desfasada(forma)      # la geometría de siempre, no la de la B-spline
    aristas = refs.subformas(forma, "arista")
    piso = max((k for k, a in enumerate(aristas, 1) if abs(refs.firma_arista(a)["medio"][2] - 1) < 1e-6),
               key=lambda k: refs.firma_arista(aristas[k - 1])["largo"])
    llamar(s, "fillet", edges=[f"{cuerpo(s).nombre}/E{piso}"], radius=0.4)      # sobre la B-spline: «el radio no entra»
    assert geo.es_valida(cuerpo(s).forma)


def test_una_conversion_que_sale_rota_no_se_usa(monkeypatch):
    """La herramienta que cose el Vaciado con empalme (B-2352) sale inválida al pasarla a B-spline: la booleana va con la
    original. Antes daba un error crudo del núcleo («Infinite parameter»)."""
    ovalo = [[round(40 * math.cos(math.pi * k / 6), 3), round(25 * math.sin(math.pi * k / 6), 3)] for k in range(12)]
    s = api.Sesion()
    llamar(s, "create_sketch", plane="XY")
    llamar(s, "draw_spline", points=ovalo, closed=True)
    llamar(s, "extrude", sketch=s.doc.operaciones[-1].id, distance=10)
    aristas = llamar(s, "find_edges", body=cuerpo(s).nombre, selector=">Z")["result"]["edges"]
    llamar(s, "fillet", edges=[a["id"] for a in aristas], radius=0.8)
    forma = cuerpo(s).forma
    tapa = max(geo.caras(forma), key=lambda c: geo.centro_masa(c, True)[2])
    original = geo._booleana

    def espia(objetivo, herramienta, *args, **kwargs):
        BRepBuilderAPI_Copy(objetivo), BRepBuilderAPI_Copy(herramienta)      # con la conversión rota revienta acá
        return original(objetivo, herramienta, *args, **kwargs)

    monkeypatch.setattr(geo, "_booleana", espia)
    resultado = sm._cascara_sin_rizos(forma, [tapa], 2.0)
    assert resultado is not None and geo.es_valida(resultado) and len(geo.caras(resultado)) == 7


def test_un_resultado_que_no_quita_lo_que_debe_no_pasa():
    """Quitar 0 o la mitad entra en el rango de volumen: lo desmienten los rayos."""
    caja = geo.caja(10, 10, 10)
    x, y, z = geo.centro_masa(caja)

    def agujero(radio, corrido=0.0):
        return geo.cilindro(radio, 30, (x - 15, y + corrido, z), (1, 0, 0))

    corte = {r: geo.booleano(caja, agujero(r), "cortar") for r in (2, 1.4)}      # el de 1,4 saca la mitad
    assert geo._rayos_desmienten(caja, agujero(2), "cortar", caja)
    assert not geo._rayos_desmienten(caja, agujero(2, 40), "cortar", caja)       # no se cruzan
    assert geo._rayos_desmienten(caja, agujero(2), "cortar", corte[1.4])
    assert not geo._rayos_desmienten(caja, agujero(2), "cortar", corte[2])
    comun = geo.booleano(caja, agujero(1.4), "intersecar")
    assert geo._rayos_desmienten(caja, agujero(2), "intersecar", comun)


@pytest.mark.parametrize("y", [-1.4])
def test_un_comun_por_la_mitad_no_pasa_callado(y):
    """Trébol vaciado cerrado: la B-spline y la de siempre daban los mismos 7,09 mm³ de 14,25, sin aviso."""
    angulos = [2 * math.pi * k / 16 for k in range(16)]
    trebol = [[round((30 + 6 * math.cos(3 * a)) * math.cos(a), 3), round((30 + 6 * math.cos(3 * a)) * math.sin(a), 3)]
              for a in angulos]
    s = api.Sesion()
    llamar(s, "create_sketch", plane="XY")
    llamar(s, "draw_spline", points=trebol, closed=True)
    llamar(s, "extrude", sketch=s.doc.operaciones[-1].id, distance=10)
    llamar(s, "shell", body=cuerpo(s).nombre, faces=[], thickness=1)
    r = api.llamar(s, "create_sketch", {"plane": "YZ"})
    assert r["ok"], r
    llamar(s, "draw_circle", center_x=y, center_y=5.03, radius=1.5)
    r = api.llamar(s, "extrude", {"sketch": s.doc.operaciones[-1].id, "distance": 80, "direction": "symmetric",
                                  "operation": "intersect"})
    if r["ok"]:      # o sale bien (los dos trozos) o avisa con un error
        trozos = [c.forma for c in s.doc.estado_final.cuerpos.values()]
        assert sum(geo._volumen_gk(geo._sin_desfasadas(f)) for f in trozos) == pytest.approx(14.25, abs=0.2)


@pytest.mark.parametrize("hueco, sana", [(0.02, True), (1.0, False)])
def test_un_vertice_apenas_fuera_de_tolerancia_se_holga(hueco, sana):
    """El lazo de una pared desfasada deja el contorno de un corte bueno con un salto de centésimas (engranaje vaciado)."""
    esquinas = [(0, 0), (10, 0), (10, 10), (0, 10)]
    v = [BRepBuilderAPI_MakeVertex(gp_Pnt(a, b, 0)).Vertex() for a, b in esquinas]
    aristas = [BRepBuilderAPI_MakeEdge(v[i], v[(i + 1) % 4]).Edge() for i in range(4)]
    cara = BRepBuilderAPI_MakeFace(BRepBuilderAPI_MakeWire(*aristas).Wire(), True).Face()
    BRep_Builder().UpdateVertex(v[0], gp_Pnt(0, hueco, 0), 1e-7)
    assert not BRepCheck_Analyzer(cara).IsValid()
    assert BRepCheck_Analyzer(geo._holgar_lazos(cara)).IsValid() is sana
    assert not BRepCheck_Analyzer(cara).IsValid()       # la entrada no se toca


def varilla(x, y, z, radio, largo):
    return geo.cilindro(radio, largo, (x, y, z - largo / 2), (0, 0, 1))


# Un boceto de 8 círculos y Extruir: con una sola grilla para toda la herramienta (400 mm) daba por bueno que faltaran
# 4 de 8 agujeros de radio 1,5, o 1 de 8 de radio 4.
@pytest.mark.parametrize("radio, largo", [(1.5, 400), (4, 400), (1.5, 12)])
def test_varios_agujeros_en_una_operacion_no_se_pierde_ninguno(radio, largo):
    placa = geo.caja(200, 150, 10)
    z = geo.centro_masa(placa)[2]
    x0, y0, _ = geo.caja_envolvente(placa)[0]
    varillas = [varilla(x0 + x, y0 + y, z, radio, largo) for x in (20, 70, 130, 180) for y in (20, 130)]
    todas = geo.compuesto(varillas)
    assert not geo._rayos_desmienten(placa, todas, "cortar", geo.booleano(placa, todas, "cortar"))
    for faltan in (1, 4):
        sin = geo.booleano(placa, geo.compuesto(varillas[faltan:]), "cortar")
        assert geo._rayos_desmienten(placa, todas, "cortar", sin), faltan


def test_unir_mira_lo_que_la_herramienta_saca_de_costado():
    pieza = geo.caja(10, 10, 10)
    x, y, z = geo.centro_masa(pieza)
    vara = varilla(x + 6, y, z, 2, 40)                         # su largo es Z; sobresale por X
    assert geo._rayos_desmienten(pieza, vara, "unir", geo.booleano(pieza, geo.cilindro(2, 10, (x + 3, y, z - 5)), "unir"))
    assert not geo._rayos_desmienten(pieza, vara, "unir", geo.booleano(pieza, vara, "unir"))


def test_una_herramienta_de_solidos_pisados_se_lee_como_su_union():
    pieza = geo.caja(20, 10, 10)
    x, y, z = geo.centro_masa(pieza)
    dos = [varilla(x - 1, y, z, 3, 30), varilla(x + 1, y, z, 3, 30)]
    bueno = geo.booleano(geo.booleano(pieza, dos[0], "cortar"), dos[1], "cortar")
    assert not geo._rayos_desmienten(pieza, geo.compuesto(dos), "cortar", bueno)


def test_cuatro_circulos_de_un_boceto_sobre_un_ovalo_vaciado():
    ovalo = [[20 * math.cos(math.pi + k * math.pi / 5), 12 * math.sin(math.pi + k * math.pi / 5)] for k in range(10)]
    volumen = {}
    for operacion in ("cut", "intersect"):
        s = vaciado(ovalo)
        volumen["antes"] = sum(geo._volumen_gk(geo._sin_desfasadas(c.forma)) for c in s.doc.estado_final.cuerpos.values())
        llamar(s, "create_sketch", plane="YZ")
        for y in (-7.5, -2.5, 2.5, 7.5):
            llamar(s, "draw_circle", center_x=y, center_y=5.03, radius=1.2)
        llamar(s, "extrude", sketch=s.doc.operaciones[-1].id, profile="all", distance=80, direction="symmetric",
               operation=operacion)
        volumen[operacion] = sum(geo._volumen_gk(geo._sin_desfasadas(c.forma)) for c in s.doc.estado_final.cuerpos.values())
    assert volumen["cut"] + volumen["intersect"] == pytest.approx(volumen["antes"], abs=0.05)
    assert volumen["intersect"] > 30      # los cuatro cruzan las dos paredes de 1 mm


# La primera booleana deja la pared como B-spline; la segunda ya no veía desfasadas y sacaba 401 mm³ en vez de 14, «válida»
# y sin aviso. La forma es la que dejó el primer corte del caso del Auditor (trébol; Combinar con dos cilindros).
def test_un_segundo_corte_sobre_la_pared_ya_convertida_tambien_se_comprueba():
    forma = brep_de_prueba("b2402_pared_convertida")
    assert not geo._tiene_cara_desfasada(forma) and len(geo.caras(forma)) == 7
    assert geo._tiene_pared_convertida(forma)                      # la marca sobrevive a la booleana y al BREP
    antes = geo._volumen_gk(forma)
    corte = geo.booleano(forma, geo.cilindro(1.5, 92, (-46, 0.14, 5.03), (1, 0, 0)), "cortar")
    assert geo.es_valida(corte) and len(geo.caras(corte)) == 9
    assert antes - geo._volumen_gk(corte) == pytest.approx(14.15, abs=0.1)


def volumen_malla(forma):
    return geo._por_malla(forma, BRepGProp.VolumeProperties_s, geo._CONTROL_RELATIVO, True, 0.2).Mass()


# B-2413: cortes de a uno sobre el vaciado ya cortado. El segundo agregaba material sin aviso y la app informaba la mitad
# del volumen (o negativo). Los dos órdenes: la falla dependía de cuál iba primero.
@pytest.mark.parametrize("orden", [1, -1], ids=["directo", "inverso"])
def test_cortes_sucesivos_quitan_cada_uno_su_agujero_y_el_volumen_es_el_de_la_pieza(orden):
    angulos = [2 * math.pi * k / 16 for k in range(16)]
    trebol = [[round((30 + 6 * math.cos(3 * a)) * math.cos(a), 3), round((30 + 6 * math.cos(3 * a)) * math.sin(a), 3)]
              for a in angulos]
    s = vaciado(trebol)
    assert geo.volumen(cuerpo(s).forma) == pytest.approx(4696.3, rel=0.001)    # exacto: A + 9·L − 9·π de la spline
    antes = volumen_malla(cuerpo(s).forma)
    for y in (0.14, -4, 4.5, 9)[::orden]:
        llamar(s, "create_sketch", plane="YZ")
        llamar(s, "draw_circle", center_x=y, center_y=5.03, radius=1.5)
        llamar(s, "extrude", sketch=s.doc.operaciones[-1].id, distance=90, direction="symmetric", operation="cut")
        forma = cuerpo(s).forma
        queda = volumen_malla(forma)
        assert 9 < antes - queda < 20, (y, antes, queda)          # dos paredes de 1 mm y radio 1,5
        assert geo.volumen(forma) == pytest.approx(queda, rel=0.01), y
        antes = queda


# B-2413: en este trozo de un Intersecar sobre el engranaje vaciado, la integral (la fina y la común) daba -6,15e14 mm³.
def test_un_volumen_que_no_entra_en_la_caja_no_se_informa():
    forma = brep_de_prueba("b2413_volumen_imposible")
    assert geo.volumen(forma) == pytest.approx(29.5, abs=0.3)


# B-2413: `volumen` erraba callado. En la flor con la pared ya convertida la integral fina daba 4450 por 4656; en el trébol,
# la malla de 0,01 mm sobre caras desfasadas, 4678 por 4666. Los valores buenos son de mallas de 0,005 a 0,002 mm y de GK.
@pytest.mark.parametrize("nombre, bueno", [("flor_convertida", 4656.5), ("trebol_desfasada", 4665.5), ("trebol_empalme", 4653.5)])
def test_el_volumen_de_un_vaciado_cortado_coincide_con_una_malla_fina(nombre, bueno):
    assert geo.volumen(brep_de_prueba(f"b2413_{nombre}")) == pytest.approx(bueno, rel=0.001)


def test_si_la_malla_de_media_deflexion_no_sale_vale_la_de_siempre(monkeypatch):
    por_malla = geo._por_malla
    monkeypatch.setattr(geo, "_por_malla", lambda forma, funcion, deflexion, relativa, *a:
                        None if not relativa and deflexion < geo._DEFLEXION_MINIMA else por_malla(forma, funcion, deflexion, relativa, *a))
    assert geo.volumen(brep_de_prueba("b2413_trebol_desfasada")) == pytest.approx(4678, abs=1)


# Afinar la malla de una solevación vaciada tardaba de 3 a 9 veces más y ya erraba menos de 0,05 %: solo contornos extruidos.
def test_solo_un_contorno_extruido_se_afina():
    s = api.Sesion()
    for z, radio in ((0, 20), (30, 12), (60, 20)):
        llamar(s, "create_construction_plane", plane="XY", offset=z, name=f"P{z}")
        llamar(s, "create_sketch", plane=f"P{z}", name=f"S{z}")
        llamar(s, "draw_spline", points=[[radio * math.cos(a), 0.6 * radio * math.sin(a)] for a in (0, 1.3, 2.5, 3.8, 5)],
               closed=True)
    llamar(s, "loft", sketches=["S0", "S30", "S60"])
    assert not geo._contorno_extruido(cuerpo(s).forma)
    assert geo._contorno_extruido(brep_de_prueba("b2413_trebol_desfasada"))


def test_en_una_pieza_grande_se_malla_una_sola_vez_en_mm(monkeypatch):
    s = vaciado([[8 * x, 8 * y] for x, y in GRANDE])
    deflexiones = []
    por_malla = geo._por_malla

    def anotar(forma, funcion, deflexion, relativa, *a):
        if not relativa:
            deflexiones.append(deflexion)
        return por_malla(forma, funcion, deflexion, relativa, *a)

    monkeypatch.setattr(geo, "_por_malla", anotar)
    # B-2622: con splines de 300 tramos esta pieza ya se integra por tramos, sin malla; acá se prueba la vía de la malla
    monkeypatch.setattr(geo, "_por_tramos", lambda *a: None)
    forma = BRepBuilderAPI_Copy(cuerpo(s).forma).Shape()         # copia: la del vaciado ya está medida y recordada
    geo.volumen(forma)
    assert deflexiones == [pytest.approx(math.dist(*geo.caja_envolvente(forma)) * geo._DEFLEXION_FINA)]
