"""B-2425: sobre un vaciado de contorno spline el kernel dejaba sin cortar una pared (o una astilla) según hacia dónde
caía la costura de la herramienta, sin avisar. La pared que crea el Vaciado queda marcada para contraprobarla por rayos,
un rayo que cruza el resultado una cantidad impar de veces cuenta como malo y, si desmienten, se prueba con la costura
de la herramienta girada."""
import gzip
import io
from pathlib import Path

import pytest
from OCP.BRep import BRep_Builder
from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder
from OCP.BRepTools import BRepTools
from OCP.gp import gp_Ax2, gp_Dir, gp_Lin, gp_Pnt
from OCP.IntCurvesFace import IntCurvesFace_ShapeIntersector
from OCP.TopoDS import TopoDS_Shape

from omnicad import api
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import solidos_modificar as sm

# Media raqueta (la otra es su espejo): contorno cóncavo cuyo vaciado por niveles arma la pared con cilindros.
RAQUETA = [[0, 160], [30, 150], [45, 125], [40, 95], [20, 75], [12, 60], [11, 35], [12, 10], [0, 0]]


def queda(forma, eje, a, b, radio=1.5, n=40):
    """mm³ de material dentro del agujero, por rayos a lo largo de `eje`; falla si un rayo cruza impar veces (rota)."""
    rayo = IntCurvesFace_ShapeIntersector()
    rayo.Load(forma, 1e-7)
    i, j = (k for k in range(3) if k != eje)
    total = 0.0
    for p in range(n):
        for q in range(n):
            u, v = a - radio + 2 * radio * (p + 0.37) / n, b - radio + 2 * radio * (q + 0.61) / n
            if (u - a) ** 2 + (v - b) ** 2 >= (0.99 * radio) ** 2:
                continue
            punto = [0.0, 0.0, 0.0]
            punto[i], punto[j] = u, v
            rayo.Perform(gp_Lin(gp_Pnt(*punto), gp_Dir(*(float(k == eje) for k in range(3)))), -1e9, 1e9)
            w = sorted(rayo.WParameter(k) for k in range(1, rayo.NbPnt() + 1))
            assert len(w) % 2 == 0, (u, v, w)
            total += sum(w[1::2]) - sum(w[::2])
    return total * (2 * radio / n) ** 2


@pytest.mark.lento
def test_el_vaciado_de_una_spline_no_deja_media_pared_sin_cortar(monkeypatch):
    s = api.Sesion()
    assert api.llamar(s, "create_sketch", {"plane": "XY"})["ok"]
    for puntos in (RAQUETA, [[-x, y] for x, y in reversed(RAQUETA)]):
        assert api.llamar(s, "draw_spline", {"points": puntos})["ok"]
    assert api.llamar(s, "extrude", {"sketch": s.doc.operaciones[-1].id, "distance": 10})["ok"]
    (c,) = s.doc.estado_final.cuerpos.values()

    def no_sale(*_, **__):
        raise geo.ErrorGeometria("no sale")

    monkeypatch.setattr(sm, "_vaciar_como_salga", no_sale)       # va por niveles: la pared son cilindros y planos
    forma = sm.vaciado(c.forma, [], espesor_interior=1.0)
    assert not geo._tiene_cara_desfasada(forma) and geo._hay_que_contraprobar(forma)
    assert geo._hay_que_contraprobar(geo.trasladar(forma, (5, 0, 0)))       # la marca sigue tras Mover
    herramienta = geo.cilindro(1.5, 400, (-200, 19.84, 5), (1, 0, 0))     # la costura, hacia +Z
    assert queda(forma, 0, 19.84, 5) > 12                                  # dos paredes de 1 mm
    corte = geo.booleano(forma, herramienta, "cortar")
    assert queda(corte, 0, 19.84, 5) < 0.05                                # antes: media pared, 7 mm³
    assert geo._hay_que_contraprobar(corte)                                # el corte siguiente también se controla
    otro = geo.booleano(corte, geo.cilindro(1.5, 400, (-200, 106.99, 5), (1, 0, 0)), "cortar")
    assert queda(otro, 0, 106.99, 5) < 0.05 and queda(otro, 0, 19.84, 5) < 0.05


@pytest.mark.lento
def test_una_astilla_que_los_rayos_salteaban_por_impar_no_sale_callada():
    """Guitarra (spline, empalme 0,8, vaciada 2 mm) girada 90° en Y: quedaban 1,24 de 30,7 mm³ en el agujero."""
    forma = TopoDS_Shape()
    with gzip.open(Path(__file__).parent / "datos" / "b2425_guitarra_girada.brep.gz") as archivo:
        BRepTools.Read_s(forma, io.BytesIO(archivo.read()), BRep_Builder())
    eje = gp_Ax2(gp_Pnt(5.03, -200, -8.8), gp_Dir(0, 1, 0), gp_Dir(1, 0, 0))       # la costura que fallaba
    corte = geo.booleano(forma, BRepPrimAPI_MakeCylinder(eje, 1.5, 400).Shape(), "cortar")
    assert geo.es_valida(corte)
    assert queda(corte, 1, 5.03, -8.8) < 0.05


@pytest.mark.lento
def test_un_corte_bueno_no_se_desmiente_por_cruces_que_el_lector_pierde_en_la_desfasada():
    """Guitarra vaciada 1 mm, sin girar: sobre la pared desfasada (cortada o no) el lector de rayos pierde cruces lejos del
    agujero; se comparaba contra la pieza convertida y un corte limpio salía «no da un resultado creíble»."""
    forma = TopoDS_Shape()
    with gzip.open(Path(__file__).parent / "datos" / "b2425_guitarra_pared.brep.gz") as archivo:
        BRepTools.Read_s(forma, io.BytesIO(archivo.read()), BRep_Builder())
    eje = gp_Ax2(gp_Pnt(-14.37, -60, 5.03), gp_Dir(0, 1, 0))
    corte = geo.booleano(forma, BRepPrimAPI_MakeCylinder(eje, 1.5, 120).Shape(), "cortar")
    assert geo.es_valida(corte)
    assert queda(geo._sin_desfasadas(corte), 1, -14.37, 5.03) < 0.05


def test_girar_la_costura_no_cambia_la_herramienta_y_solo_gira_las_de_revolucion():
    cilindro = geo.cilindro(2, 10, (1, 2, 3), (1, 1, 0))
    girado = geo._girar_costura(cilindro, 100)
    assert girado is not None and not girado.IsSame(cilindro)
    assert abs(geo.volumen(girado) - geo.volumen(cilindro)) < 1e-6
    assert all(abs(p - q) < 1e-6 for a, b in zip(geo.caja_envolvente(girado), geo.caja_envolvente(cilindro), strict=True)
               for p, q in zip(a, b, strict=True))
    assert geo._girar_costura(geo.caja(2, 3, 4), 100) is None
