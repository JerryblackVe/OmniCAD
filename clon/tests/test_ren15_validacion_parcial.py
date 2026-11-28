# -*- coding: utf-8 -*-
"""REN-15: la booleana valida solo lo que cambió (caras nuevas; en una cara de muchos contornos, los nuevos y los viejos
que tocan) y la extrusión ya no revisa entera la placa en cada edición. Riesgo: un «válido» falso; acá el veredicto por
partes se compara con el completo."""
import pytest
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeWire
from OCP.gp import gp_Ax2, gp_Circ, gp_Dir, gp_Pnt

from omnicad.nucleo import geometria as geo


@pytest.fixture(scope="module")
def placa():
    """Placa de 150×150×10 con 210 agujeros de radio 2 (la cara de arriba pasa los 200 contornos)."""
    caja = geo.caja(150, 150, 10, (0, 0, 0))
    cilindros = [geo.cilindro(2, 20, (5 + 10 * (k % 14), 5 + 10 * (k // 14), -5)) for k in range(14 * 15)]
    return geo.booleano(caja, geo.unir_todos(cilindros), "cortar")


def _arriba(forma):
    return max(geo.caras(forma), key=lambda c: geo._contar(c, geo.TopAbs_WIRE))


def _con_contorno(cara, x, y, r):
    """La cara con un círculo más (z = 10), como lo dejaría una booleana."""
    borde = BRepBuilderAPI_MakeEdge(gp_Circ(gp_Ax2(gp_Pnt(x, y, 10), gp_Dir(0, 0, -1)), r)).Edge()
    nueva, b, it = cara.EmptyCopied(), geo.BRep_Builder(), geo.TopoDS_Iterator(cara)
    while it.More():
        b.Add(nueva, it.Value())
        it.Next()
    b.Add(nueva, BRepBuilderAPI_MakeWire(borde).Wire())
    return nueva


@pytest.mark.parametrize("x, y, r", [(7, 5, 2), (5, 5, 1), (75, 157, 2), (10, 10, 1)])
def test_el_veredicto_por_partes_es_el_completo_en_una_cara_de_muchos_contornos(placa, x, y, r):
    # cruza un agujero, adentro de un agujero, cruza el borde de afuera, libre entre agujeros (válida)
    cara = _con_contorno(_arriba(placa), x, y, r)
    assert geo._contar(cara, geo.TopAbs_WIRE) > geo._MAX_CONTORNOS_REVISADOS
    assert geo._es_valida_tras_booleana(cara, (placa,)) == geo._brepcheck_estable(cara)


def test_la_union_sobre_la_placa_queda_valida_sin_volver_a_revisarla(placa, monkeypatch):
    assert geo.es_valida(placa)
    union = geo.booleano(placa, geo.caja(20, 20, 5, (60, 60, 10)), "unir")
    assert geo._brepcheck_estable(union)
    revisadas = []
    original = geo._brepcheck_estable
    monkeypatch.setattr(geo, "_brepcheck_estable", lambda f: revisadas.append(f) or original(f))
    assert geo.es_valida(union) and not revisadas
    monkeypatch.setattr(geo, "VALIDACION", "completa")       # OMNICAD_VALIDACION=completa: siempre entero
    assert geo.es_valida(union) and len(revisadas) == 1


def test_la_union_revisa_solo_los_contornos_nuevos_de_la_cara_de_arriba(placa, monkeypatch):
    # `unificar_caras` copia el cuerpo: sin las aristas intactas de su historial, los 211 contornos parecían nuevos
    revisadas, original = [], geo._cara_reducida
    monkeypatch.setattr(geo, "_cara_reducida", lambda c, v: revisadas.append(r := original(c, v)) or r)
    geo.booleano(placa, geo.caja(4, 4, 5, (73, 73, 10)), "unir")       # entre agujeros: exterior + el contorno nuevo
    assert [geo._contar(r, geo.TopAbs_WIRE) for r in revisadas] == [2]


def test_una_forma_cambiada_en_sitio_se_vuelve_a_revisar(monkeypatch):
    # B-39 cubre la pcurva movida (`UpdateEdge`); `ShapeFix_ShapeTolerance` cambia la tolerancia sin avisar a OCC
    from OCP.ShapeFix import ShapeFix_ShapeTolerance
    forma = geo.caja(10, 10, 10, (0, 0, 0))
    assert geo.es_valida(forma)
    revisadas, original = [], geo._brepcheck_estable
    monkeypatch.setattr(geo, "_brepcheck_estable", lambda f: revisadas.append(f) or original(f))
    assert geo.es_valida(forma) and not revisadas
    ShapeFix_ShapeTolerance().SetTolerance(forma, 0.5)
    geo.es_valida(forma)
    assert len(revisadas) == 1


def test_una_entrada_rota_no_deja_nada_anotado():
    rota = _con_contorno(_arriba(geo.booleano(geo.caja(30, 30, 10, (0, 0, 0)), geo.cilindro(2, 20, (5, 5, -5)),
                                              "cortar")), 6, 5, 2)
    resultado = geo.TopoDS_Compound()          # una forma que nadie revisó (`caja` ya revisa la suya)
    geo.BRep_Builder().MakeCompound(resultado)
    assert not geo.es_valida(rota)
    geo._recordar_valida(resultado, (rota,))
    assert resultado not in geo._VALIDAS


def test_comparar_anota_el_valido_por_partes_que_el_completo_desmiente(placa, monkeypatch):
    mala = _con_contorno(_arriba(placa), 7, 5, 2)
    monkeypatch.setattr(geo, "VALIDACION", "comparar")
    monkeypatch.setattr(geo, "DISCREPANCIAS", [])
    monkeypatch.setattr(geo, "_cara_reducida", lambda c, v: c.EmptyCopied())       # una revisión por partes ciega
    assert not geo._es_valida_tras_booleana(mala, (placa,))
    assert len(geo.DISCREPANCIAS) == 1
    geo.DISCREPANCIAS.clear()       # fabricada a propósito: que el control de conftest no la cuente


def test_comparar_no_encuentra_diferencias_en_booleanas_reales(placa, monkeypatch):
    """Lo que corre cada noche con la suite: unir, cortar e intersecar sobre la placa, por partes y entero."""
    monkeypatch.setattr(geo, "VALIDACION", "comparar")
    monkeypatch.setattr(geo, "DISCREPANCIAS", [])
    for herramienta, operacion in ((geo.caja(20, 20, 5, (60, 60, 10)), "unir"),
                                   (geo.cilindro(3, 30, (7, 5, -5)), "cortar"),
                                   (geo.caja(40, 40, 30, (-10, -10, -5)), "intersecar")):
        assert geo.es_valida(geo.booleano(placa, herramienta, operacion))
    assert geo.DISCREPANCIAS == []


def test_b885_un_contorno_viejo_de_otra_entrada_se_revisa(placa):
    """B-885: un círculo que viene de la otra entrada y cruza un agujero de la placa: los dos son «viejos», pero de
    entradas distintas, así que nadie los revisó juntos; el veredicto por partes debe ser el completo (inválido)."""
    cara = _con_contorno(_arriba(placa), 7, 5, 2)
    it = geo.TopoDS_Iterator(cara)
    while it.More():
        circulo = it.Value()            # el último contorno es el círculo agregado
        it.Next()
    assert not geo._brepcheck_estable(cara)
    assert not geo._es_valida_tras_booleana(cara, (placa, circulo))


def test_b885_las_aristas_intactas_de_la_unificacion_guardan_su_entrada(placa):
    """B-885 por el camino real: las copias que deja `_unificar_caras` llegan con el índice de su entrada; si se
    repartían a todas, el círculo de la otra entrada volvía a contar como viejo y el cruce pasaba como válido."""
    cara = _con_contorno(_arriba(placa), 7, 5, 2)
    contornos = list(geo._explorar(cara, geo.TopAbs_WIRE))
    intactas = [(0, a) for w in contornos[:-1] for a in geo._explorar(w, geo.TopAbs_EDGE)]
    intactas += [(1, a) for a in geo._explorar(contornos[-1], geo.TopAbs_EDGE)]
    otras = (geo.caja(1, 1, 1, (0, 0, 0)), geo.caja(1, 1, 1, (5, 0, 0)))      # entradas sin aristas en común
    assert not geo._es_valida_tras_booleana(cara, otras, intactas)
    _, copias = geo._booleana(placa, geo.caja(4, 4, 5, (73, 73, 10)), "unir", con_historial=True)
    assert {c[0] for c in copias if isinstance(c, tuple)} == {0, 1}


def test_b885_con_el_exterior_de_las_dos_entradas_un_cruce_entre_ellas_se_revisa(placa):
    """B-885: el borde de afuera mezcla aristas de las dos entradas; el agujero de una y el círculo de la otra que lo
    cruza no se revisaron nunca juntos."""
    cara = _con_contorno(_arriba(placa), 7, 5, 2)
    contornos = list(geo._explorar(cara, geo.TopAbs_WIRE))
    exterior = geo.BRepTools.OuterWire_s(geo.TopoDS.Face(cara))
    intactas = [(0, a) for w in contornos[:-1] for a in geo._explorar(w, geo.TopAbs_EDGE)]
    intactas += [(1, a) for a in geo._explorar(contornos[-1], geo.TopAbs_EDGE)]
    intactas.append((1, next(geo._explorar(exterior, geo.TopAbs_EDGE))))
    otras = (geo.caja(1, 1, 1, (0, 0, 0)), geo.caja(1, 1, 1, (5, 0, 0)))
    assert not geo._es_valida_tras_booleana(cara, otras, intactas)


def test_b886_una_tolerancia_cambiada_debajo_de_la_maxima_se_vuelve_a_revisar(monkeypatch):
    """B-886: la caché comparaba solo la tolerancia máxima de cada tipo; bajar la de una arista no la movía."""
    from OCP.ShapeFix import ShapeFix_ShapeTolerance
    forma = geo.caja(10, 10, 10, (0, 0, 0))
    ShapeFix_ShapeTolerance().SetTolerance(forma, 0.5)
    assert geo.es_valida(forma)
    revisadas, original = [], geo._brepcheck_estable
    monkeypatch.setattr(geo, "_brepcheck_estable", lambda f: revisadas.append(f) or original(f))
    arista = next(geo._explorar(forma, geo.TopAbs_EDGE))
    ShapeFix_ShapeTolerance().SetTolerance(arista, 0.1, geo.TopAbs_EDGE)
    geo.es_valida(forma)
    assert len(revisadas) == 1
