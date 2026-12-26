"""B-2338: el Vaciado de un embudo (círculo → rectángulo) salía o daba error según el proceso: el kernel afilado no puede y
el redondeado, que da siempre lo mismo, se probaba solo si antes salía el plan B, cuyo desfase del cuerpo entero depende de
las direcciones de memoria.

Donde el redondeado tampoco puede queda ese desfase: se prueba su modo estable en otros lugares antes que el que sale al azar."""
import pytest
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakePolygon
from OCP.GeomAbs import GeomAbs_Arc
from OCP.gp import gp_Pnt

from omnicad.nucleo import geometria as geo
from omnicad.nucleo import solidos_crear as sc
from omnicad.nucleo import solidos_modificar as sm
from test_solevacion_lisa import _circulo


@pytest.fixture(autouse=True)
def _en_este_proceso(monkeypatch):
    """Una forma libre se vacía en un proceso aparte, donde los parches de estos tests no llegan."""
    monkeypatch.setattr(sm, "_vaciado_acotado", sm._vaciar)


@pytest.fixture
def sin_plan_b(monkeypatch):
    """El desfase del cuerpo entero sin salir, como le pasaba la mitad de las veces."""
    def falla(*_a):
        raise geo.ErrorGeometria("no salió")
    monkeypatch.setattr(sm, "_desfase_cuerpo", falla)


def _embudo():
    rectangulo = BRepBuilderAPI_MakePolygon()
    for x, y in ((0, 0), (145.2, 0), (145.2, 48.4), (0, 48.4)):     # desde la esquina, como con el mouse
        rectangulo.Add(gp_Pnt(x, y, 114.1))
    rectangulo.Close()
    return sc.solevar([_circulo(25.3, 0), rectangulo.Wire()])


def _tapa(forma):
    return max(geo.caras(forma), key=lambda c: geo.centro_masa(c, True)[2])


def test_sale_aunque_el_plan_b_no_salga(sin_plan_b):
    forma = _embudo()
    resultado = sm.vaciado(forma, [_tapa(forma)], espesor_interior=2.0)
    assert geo.es_valida(resultado) and geo.volumen_exacto(resultado) == pytest.approx(66879.838, rel=1e-4)


def test_en_un_cuerpo_ya_cortado(sin_plan_b):
    entero = _embudo()
    cortado = geo.booleano(entero, geo.caja(300, 200, 50, (-80, -80, 100)), "cortar")
    resultado = sm.vaciado(cortado, [_tapa(cortado)], espesor_interior=2.0)
    assert geo.es_valida(resultado) and len(geo.solidos(resultado)) == 1
    assert 0 < geo.volumen_exacto(resultado) < 66879.838        # la misma pared, más baja


def test_la_misma_pieza_da_siempre_lo_mismo():
    """Sin parches: antes cada copia nueva salía o no (6 procesos de 20)."""
    volumenes = []
    for _ in range(6):
        forma = _embudo()
        volumenes.append(geo.volumen_exacto(sm.vaciado(forma, [_tapa(forma)], espesor_interior=2.0)))
    assert volumenes == pytest.approx([66879.838] * 6, rel=1e-4)


def test_el_desfase_que_no_sale_se_prueba_en_una_copia_movida(monkeypatch):
    hecho, modos = sm._desfase_intento, []

    def falla_dos(forma, distancia, union, interseccion):     # donde está y centrado, como en el vaciado real
        modos.append(interseccion)
        if len(modos) <= 2:
            raise geo.ErrorGeometria("no salió")
        return hecho(forma, distancia, union, interseccion)
    monkeypatch.setattr(sm, "_desfase_intento", falla_dos)
    forma = _embudo()
    hueco = sm._desfase_una_vez(forma, -2.0, GeomAbs_Arc)
    assert geo.es_valida(hueco) and geo.volumen_exacto(hueco) == pytest.approx(411673.1, rel=1e-4)
    (a, b), (c, d) = geo.caja_envolvente(hueco), geo.caja_envolvente(forma)
    assert not any(modos)                      # nunca el modo que sale al azar
    assert all(x > y for x, y in zip(a, c, strict=True)) and all(x < y for x, y in zip(b, d, strict=True))      # volvió a su lugar


def test_un_embudo_sin_redondeado_sale_siempre():
    """193,2 × 44,9 a 36,6 de alto quitando el círculo: el redondeado no puede y el desfase salía 1 vez de 5."""
    for _ in range(6):
        rectangulo = BRepBuilderAPI_MakePolygon()
        for x, y in ((-96.6, -22.45), (96.6, -22.45), (96.6, 22.45), (-96.6, 22.45)):
            rectangulo.Add(gp_Pnt(x, y, 36.6))
        rectangulo.Close()
        forma = sc.solevar([_circulo(32.8, 0), rectangulo.Wire()])
        base = min(geo.caras(forma), key=lambda c: geo.centro_masa(c, True)[2])
        resultado = sm.vaciado(forma, [base], espesor_interior=1.0)
        assert geo.es_valida(resultado) and geo.volumen_exacto(resultado) == pytest.approx(22753.9, rel=1e-4)
