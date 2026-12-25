"""B-2296: un vaciado casi macizo pasaba el control: la cara a quitar no se abría y tapaba los puntos macizos.
B-2297: al quitar la punta de un perno más fino que la pared, el hueco quedaba subido al perno. Volúmenes de Fusion."""
import pytest
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon
from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder, BRepPrimAPI_MakePrism
from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt, gp_Vec

from omnicad.nucleo import geometria as geo
from omnicad.nucleo import solidos_modificar as sm


def _caras_a_la_altura(forma, z):
    return [c for c in geo.caras(forma) if all(abs(p[2] - z) < 1e-6 for p in geo.caja_envolvente(c))]


@pytest.mark.parametrize("guardado", [False, True])
def test_b2296_casi_macizo_no_pasa(monkeypatch, guardado):
    """El núcleo devuelve la placa casi llena (una ranura en la cara quitada): entra el vaciado por niveles; lo
    guardado queda como estaba, con aviso."""
    placa = geo.caja(60, 40, 2)
    abajo = geo.caja_envolvente(placa)[0][2]
    x, y = geo.caja_envolvente(placa)[0][:2]
    casi_maciza = geo.booleano(placa, geo.caja(10, 10, 0.5, origen=(x + 25, y + 15, abajo)), "cortar")
    monkeypatch.setattr(sm, "_vaciar_como_salga", lambda *_a, **_k: casi_maciza)
    avisos = []
    r = sm.vaciado(placa, _caras_a_la_altura(placa, abajo), espesor_interior=1.3, avisos=avisos,
                   esquina_viva=not guardado)
    if guardado:
        assert r.IsSame(casi_maciza) and "Quedó un lado macizo: editá el paso." in avisos
    else:
        assert geo.volumen_exacto(r) == pytest.approx(4800 - 57.4 * 37.4 * 0.7, rel=1e-6) and not avisos


@pytest.mark.parametrize("espesor,volumen", [
    (0.5, 1273.494), (0.9, 2062.223), (1.0, 2230.411), (1.2, 2534.627), (1.4, 2798.192), (1.6, 3023.777)])
def test_b2297_la_punta_del_perno_no_abre_el_hueco(espesor, volumen):
    contorno = BRepBuilderAPI_MakePolygon(gp_Pnt(0, 0, 0), gp_Pnt(90, 0, 0), gp_Pnt(90, 7, 0), True).Wire()
    cuna = BRepPrimAPI_MakePrism(BRepBuilderAPI_MakeFace(contorno, True).Face(), gp_Vec(0, 0, 12)).Shape()
    perno = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(80, 3, 12), gp_Dir(0, 0, 1)), 0.8, 3).Shape()
    pieza = sm._unificar(geo.booleano(cuna, perno, "unir"))
    avisos = []
    r = sm.vaciado(pieza, _caras_a_la_altura(pieza, 15), espesor_interior=espesor, avisos=avisos)
    assert geo.es_valida(r) and len(geo.solidos(r)) == 1
    assert geo.volumen_exacto(r) == pytest.approx(volumen, rel=1e-4) and not avisos


@pytest.mark.parametrize("saliente", ["perno", "nervio"])
@pytest.mark.parametrize("con_la_base", [False, True])
def test_b2297_la_punta_no_cambia_nada(saliente, con_la_base):
    """Elegir la punta de un saliente fino da lo mismo que no elegirla, sola o junto con otra cara."""
    def vaciar(punta):
        caja = geo.caja(40, 30, 20)
        (x, y, z), (_x, _y, alto) = geo.caja_envolvente(caja)
        if saliente == "perno":
            encima = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(x + 20, y + 15, alto), gp_Dir(0, 0, 1)), 1, 8).Shape()
        else:
            encima = geo.caja(12, 1.5, 8, origen=(x + 10, y + 14, alto))
        pieza = sm._unificar(geo.booleano(caja, encima, "unir"))
        caras = (_caras_a_la_altura(pieza, z) if con_la_base else []) + (
            _caras_a_la_altura(pieza, alto + 8) if punta else [])
        return geo.volumen_exacto(sm.vaciado(pieza, caras, espesor_interior=2))
    assert vaciar(True) == pytest.approx(vaciar(False), rel=1e-6)
