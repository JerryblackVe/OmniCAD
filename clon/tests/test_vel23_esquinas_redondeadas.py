"""VEL-23 (B-475): el control de auto-intersecciones de un empalme en todas las aristas no analiza los pares
esfera–cilindro de las esquinas, que solo pueden tocarse en su arco común, y cuenta lo mismo que antes."""
import numpy as np
import pytest
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_Transform
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder, BRepPrimAPI_MakeSphere
from OCP.gp import gp_Ax2, gp_Dir, gp_Pln, gp_Pnt, gp_Trsf, gp_Vec

from omnicad.nucleo import geometria as geo
from omnicad.nucleo import revision
from omnicad.nucleo import solidos_modificar as sm


def _redondeada(radio, lado=(143, 106, 80)):
    caja = BRepPrimAPI_MakeBox(*lado).Shape()
    return sm.empalme(caja, [{"aristas": list(sm._aristas(caja)), "radio": radio}])


def _sueltas(*formas):
    """Sus caras, sin los sólidos: como la zona que arma `_cruza_mas_que`."""
    return geo.compuesto([c for f in formas for c in geo.caras(f)])


def _movida(forma, x, y=0.0, z=0.0):
    t = gp_Trsf()
    t.SetTranslation(gp_Vec(x, y, z))
    return BRepBuilderAPI_Transform(forma, t, True).Shape()


def _entero(forma):
    """El análisis de siempre, sobre la forma entera."""
    return revision._contar_autointersecciones(revision._analizador_autointersecciones(forma), 500)[0]


@pytest.mark.parametrize("radio", [10, 39, 39.999])
def test_empalme_en_todas_las_aristas_no_analiza_la_forma_entera(monkeypatch, radio):
    solido = _redondeada(radio)
    assert geo.es_valida(solido)
    forma = _sueltas(solido)
    assert _entero(forma) == 0
    original, analizadas = revision._analizador_autointersecciones, []

    def anotar(f, *a):
        analizadas.append(len(geo.caras(f)))
        return original(f, *a)

    monkeypatch.setattr(revision, "_analizador_autointersecciones", anotar)
    assert revision._autointersecciones(forma, 5) == (0, [], True)
    assert analizadas == [18, 14]                  # 6 planas + 12 cilindros, y 6 planas + 8 esferas


@pytest.mark.parametrize("corrimiento", [(50, 30, 20), (143, 0, 0), (100, 0, 0)])
def test_dos_redondeadas_que_se_cruzan_cuentan_lo_mismo_que_antes(corrimiento):
    una = _redondeada(20)
    dos = _sueltas(una, _movida(una, *corrimiento))
    cantidad = revision._autointersecciones(dos, 500)[0]
    assert cantidad == revision._contar_autointersecciones(revision._analizador_autointersecciones(dos), 500)[0]
    assert cantidad > 0


def _cara(forma, tipo):
    return next(c for c in geo.caras(forma) if revision.BRepAdaptor_Surface(c).GetType() == tipo)


@pytest.mark.parametrize("centro,radio_cilindro", [
    ((0, 0, 5), 5),      # el cilindro pasa a los dos lados del centro: se tocan en el círculo sin compartir arista
    ((1, 0, 0), 5),      # centro fuera del eje
    ((0, 0, 0), 4),      # otro radio
    ((0, 0, 0), 5),      # de un solo lado, pero sin compartir la arista
])
def test_un_par_que_no_es_redondeo_de_esquina_va_al_analisis_entero(centro, radio_cilindro):
    eje = gp_Ax2(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1))
    cilindro = _cara(BRepPrimAPI_MakeCylinder(eje, radio_cilindro, 10).Shape(), revision.GeomAbs_Cylinder)
    esfera = _cara(BRepPrimAPI_MakeSphere(gp_Pnt(*np.array(centro, float)), 5).Shape(), revision.GeomAbs_Sphere)
    assert revision._sin_esquinas_redondeadas(geo.compuesto([cilindro, esfera])) is None


def test_un_cruce_visto_por_las_mitades_se_cuenta_sobre_la_forma_entera():
    plano = BRepBuilderAPI_MakeFace(gp_Pln(gp_Pnt(71, 0, 0), gp_Dir(1, 0, 0)), -10, 200, -10, 200).Face()
    forma = _sueltas(_redondeada(20), plano)                   # corta las caras planas, lejos de las esquinas
    mitades = revision._sin_esquinas_redondeadas(forma)
    assert mitades and any(revision._analizador_autointersecciones(m).HasFaulty() for m in mitades)
    cantidad = revision._autointersecciones(forma, 500)[0]
    assert cantidad == _entero(forma) > 0


def test_un_solido_metido_dentro_de_otro_va_al_analisis_entero():
    dentro = BRepPrimAPI_MakeBox(gp_Pnt(45, 45, 45), 10, 10, 10).Shape()
    forma = geo.compuesto([_redondeada(20, (100, 100, 100)), dentro])
    assert revision._sin_esquinas_redondeadas(forma) is None
    cantidad = revision._autointersecciones(forma, 500)[0]
    assert cantidad == _entero(forma) > 0
