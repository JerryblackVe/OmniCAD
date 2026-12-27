# -*- coding: utf-8 -*-
"""B-2411: Vaciado por niveles de un contorno de spline no deja escalones de micrones (el STL salía abierto)."""
import pytest

from omnicad import api
from omnicad.io_archivos import exportar as ex
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import malla as ml
from omnicad.nucleo import vaciado_niveles as vn

GOTA = [[0, 40], [12, 30], [20, 10], [16, -8], [0, -14]]


@pytest.mark.parametrize("boca", [">Z", "<Z"])
def test_gota_vaciada_sale_limpia_y_cerrada(boca):
    s = api.Sesion()

    def hacer(herramienta, **args):
        r = api.llamar(s, herramienta, args)
        assert r["ok"], r

    hacer("create_sketch", plane="XY", name="S")
    for puntos in (GOTA, [[-x, y] for x, y in reversed(GOTA)]):
        hacer("draw_spline", points=puntos, closed=False, sketch="S")
    hacer("extrude", sketch="S", distance=10)
    cuerpo = next(iter(s.doc.estado_final.cuerpos))
    hacer("shell", body=cuerpo, faces=[boca], thickness=2)
    forma = s.doc.estado_final.cuerpos[cuerpo].forma
    assert geo.es_valida(forma)
    assert min(geo.area(c) for c in geo.caras(forma)) > 0.05                # antes: 28 caritas de 0,001 a 0,02 mm²
    assert geo.volumen_exacto(forma) == pytest.approx(5591.06, rel=1e-3)
    m = ml.desde_brep(forma, refinamiento="medio")
    assert ex._cierra(m.vertices, m.caras)
    hacer("edit_feature", feature=s.doc.operaciones[-1].nombre, params={"espesor_interior": "2.5"})     # editar el paso
    forma = s.doc.estado_final.cuerpos[cuerpo].forma
    m = ml.desde_brep(forma, refinamiento="medio")
    assert ex._cierra(m.vertices, m.caras)


def test_un_relieve_de_005_en_la_boca_se_conserva():
    """La boca es 0,05 mm más angosta que el resto de arriba de z = 5: el hueco tiene que seguir ese escalón."""
    pieza = geo.booleano(geo.caja(40, 40, 10), geo.caja(0.05, 40, 5, origen=(39.95, 0, 5)), "cortar")
    tapa = next(c for c in geo.caras(pieza) if geo.caja_envolvente(c)[0][2] > 10 - 1e-6)
    vaciada = vn.vaciar(pieza, [tapa], 2)
    hueco = 36 * 36 * 1 + 35.95 * 36 * 7           # de z = 2 a 3, ancho entero; de 3 a 10, con el relieve
    assert geo.volumen_exacto(vaciada) == pytest.approx(geo.volumen_exacto(pieza) - hueco, abs=0.05)
