"""P-78: la rosca modelada tira menos cortes que no sacan nada.

Con el surco en 0°, M40x3×30 y M12×1,75×12 hacían 3 y 4 cortes de ~0,4 s; ahora el respaldo es girar el CUERPO 229°
(acierta y la rosca conserva su fase): 2 cortes. La rosca larga corta sus dos mitades por separado en vez de unirlas
(M20x2.5×100: la unión sola tardaba 5,7 s)."""
import pytest
from OCP.BRepClass3d import BRepClass3d_SolidClassifier
from OCP.gp import gp_Pnt
from OCP.TopAbs import TopAbs_IN, TopAbs_OUT

from omnicad.nucleo import geometria as geo
from omnicad.nucleo import solidos_crear as sc


@pytest.fixture
def cortes(monkeypatch):
    contador = {"n": 0}
    original = sc.BRepAlgoAPI_Cut

    class Contado(original):
        def Build(self, *a):
            contador["n"] += 1
            return super().Build(*a)

    monkeypatch.setattr(sc, "BRepAlgoAPI_Cut", Contado)
    monkeypatch.setattr(sc, "_rosca_directa", lambda *a: None)     # B-461: se cuentan los cortes del camino de siempre
    sc._surco_en_origen.cache_clear()
    yield contador
    sc._surco_en_origen.cache_clear()


@pytest.mark.parametrize("designacion, diametro, alto, volumen", [
    ("M40x3", 40, 30, 33976.47),       # antes: 3 cortes (dos vacíos)
    ("M12x1.75", 12, 12, 1107.54),     # antes: 4 cortes (y la fase corrida 61°)
])
def test_p78_si_0_grados_falla_el_respaldo_acierta(cortes, designacion, diametro, alto, volumen):
    forma = sc.rosca(geo.cilindro(diametro / 2, alto), None, designacion=designacion, clase="6g")
    assert cortes["n"] == 2
    assert geo.es_valida(forma)
    assert geo.volumen_exacto(forma, 1e-6) == pytest.approx(volumen, rel=1e-5)


def test_p78_mover_la_costura_del_cilindro_no_corre_la_fase(cortes):
    forma = sc.rosca(geo.cilindro(20, 30), designacion="M40x3", clase="6g")
    clasificador = BRepClass3d_SolidClassifier(forma)
    # Sobre +Y, el surco exterior está centrado a medio paso y a paso entero queda el filete.
    for altura, esperado in ((13.5, TopAbs_OUT), (15.0, TopAbs_IN)):
        clasificador.Perform(gp_Pnt(0, 19, altura), 1e-7)
        assert clasificador.State() == esperado


def test_p78_la_rosca_larga_corta_las_mitades_sin_unirlas(cortes, monkeypatch):
    uniones = []
    booleano = geo.booleano
    monkeypatch.setattr(geo, "booleano", lambda a, b, op, *r, **k: (uniones.append(op) if op == "unir" else None)
                        or booleano(a, b, op, *r, **k))
    forma = sc.rosca(geo.cilindro(10, 100), None, designacion="M20x2.5", clase="6g")
    assert geo.es_valida(forma)
    assert geo.volumen_exacto(forma, 1e-6) == pytest.approx(26495.18, rel=1e-5)
    assert cortes["n"] == 1            # B-461: las dos mitades en una pasada (el barrido entero sale incompleto: B-371)
    assert uniones == ["unir"]         # solo los dos torneados; los surcos no se unen


def test_p78_m40_exterior_va_por_la_varilla_sin_corte_helicoidal(monkeypatch):
    """La tapa de `_varilla_roscada` no cerraba en M40x3 (puntas a ~3e-7 mm, más que su tolerancia de 1e-7): la rosca
    caía a 2 cortes helicoidales (~1 s). Sobre un cuerpo ya modificado (unido a una base), sin cortes y con la misma fase."""
    cortes, original = [], sc.BRepAlgoAPI_Cut

    class Contado(original):
        def Build(self, *a):
            cortes.append(1)
            return super().Build(*a)

    monkeypatch.setattr(sc, "BRepAlgoAPI_Cut", Contado)
    sc._surco_en_origen.cache_clear()
    cuerpo = geo.booleano(geo.cilindro(20, 30), geo.caja(60, 60, 5, origen=(-30, -30, -5)), "unir")
    forma = sc.rosca(cuerpo, None, designacion="M40x3", clase="6g")
    assert cortes == []
    assert geo.es_valida(forma)
    assert len(geo.solidos(forma)) == 1
    monkeypatch.setattr(sc, "_rosca_directa", lambda *a: None)
    sc._surco_en_origen.cache_clear()
    normal = sc.rosca(cuerpo, None, designacion="M40x3", clase="6g")     # el corte de siempre, de referencia
    assert geo.volumen_exacto(forma, 1e-6) == pytest.approx(geo.volumen_exacto(normal, 1e-6), rel=2e-5)
    clasificadores = BRepClass3d_SolidClassifier(forma), BRepClass3d_SolidClassifier(normal)
    for altura in (1.5, 13.5, 15.0, 28.5):     # la misma fase: puntos entre fondo y cresta, igual en las dos
        estados = []
        for c in clasificadores:
            c.Perform(gp_Pnt(0, 19, altura), 1e-7)
            estados.append(c.State())
        assert estados[0] == estados[1]


def test_p78b_agujero_m40_va_por_la_tuerca_sin_corte_helicoidal(monkeypatch):
    """P-78b: la interior a derechas también se arma cara por cara (una tuerca pegada en el tubo que se saca): el
    agujero M40x3×30 tardaba ~0,75 s (armar el surco y cortarlo); sobre una caja ya agujereada, sin cortes, con el
    mismo volumen y fase que el corte de siempre, y la previa sigue marcando solo las crestas (no el fondo)."""
    cortes, original = [], sc.BRepAlgoAPI_Cut

    class Contado(original):
        def Build(self, *a):
            cortes.append(1)
            return super().Build(*a)

    monkeypatch.setattr(sc, "BRepAlgoAPI_Cut", Contado)
    sc._surco_en_origen.cache_clear()
    cuerpo = geo.booleano(geo.caja(80, 80, 30, origen=(-40, -40, 0)), geo.cilindro(18.5, 30), "cortar")
    agujero = next(c for c in sc._caras_cilindricas(cuerpo) if abs(sc._radio_cilindro(c) - 18.5) < 1e-6)
    forma = sc.rosca(cuerpo, agujero, designacion="M40x3", clase="6H")
    assert cortes == []
    assert geo.es_valida(forma)
    assert len(geo.solidos(forma)) == 1
    crestas = {round(sc._radio_cilindro(c), 3) for c in sc.caras_sobre_cilindro(forma, agujero)}
    monkeypatch.setattr(sc, "_rosca_directa", lambda *a: None)
    sc._surco_en_origen.cache_clear()
    normal = sc.rosca(cuerpo, agujero, designacion="M40x3", clase="6H")     # el corte de siempre, de referencia
    assert cortes
    assert crestas == {round(sc._radio_cilindro(c), 3) for c in sc.caras_sobre_cilindro(normal, agujero)}
    assert geo.volumen_exacto(forma, 1e-6) == pytest.approx(geo.volumen_exacto(normal, 1e-6), rel=2e-6)
    clasificadores = BRepClass3d_SolidClassifier(forma), BRepClass3d_SolidClassifier(normal)
    for altura in (0.75, 1.5, 13.5, 15.0, 29.25):     # la misma fase: puntos entre cresta y fondo, igual en las dos
        estados = []
        for c in clasificadores:
            c.Perform(gp_Pnt(0, 19.4, altura), 1e-7)
            estados.append(c.State())
        assert estados[0] == estados[1]
