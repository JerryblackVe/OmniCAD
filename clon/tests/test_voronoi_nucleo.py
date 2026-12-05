import numpy as np
import pytest
from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.BRepGProp import BRepGProp
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
from OCP.GProp import GProp_GProps
from OCP.collections import List_TopoDS_Shape
from OCP.gp import gp_Pnt

from omnicad.ejemplo import crear_documento_ejemplo
from omnicad.nucleo import geometria as geo
from omnicad.nucleo.voronoi import aristas_voronoi, caja, datos_previa, estructura, generar_puntos


def volumen(cuerpo):
    propiedades = GProp_GProps()
    BRepGProp.VolumeProperties_s(cuerpo, propiedades)
    return propiedades.Mass()


def contiene(resultado, cuerpo):
    """Mide lo que queda fuera sin usar sólidos solapados en la misma booleana."""
    for pieza in geo.solidos(resultado):
        corte = BRepAlgoAPI_Cut(pieza, cuerpo)
        assert corte.IsDone()
        fuera = corte.Shape()
        assert fuera.IsNull() or volumen(fuera) == pytest.approx(0, abs=1e-7)


def test_puntos_reproducibles_y_aristas():
    cuerpo = BRepPrimAPI_MakeBox(10., 10., 10.).Shape()
    puntos = generar_puntos(cuerpo, 8, 42)
    assert np.array_equal(puntos, generar_puntos(cuerpo, 8, 42))
    segmentos = aristas_voronoi(puntos, *caja(cuerpo))
    assert segmentos.shape[1:] == (2, 3)
    assert np.all(np.linalg.norm(segmentos[:, 1] - segmentos[:, 0], axis=1) > 0)
    assert np.allclose(segmentos, aristas_voronoi(puntos, *caja(cuerpo)))


def test_estructura_valida_en_cuerpo_modificado():
    caja_base = BRepPrimAPI_MakeBox(10., 10., 10.).Shape()
    corte = BRepPrimAPI_MakeBox(gp_Pnt(5., 5., -1.), 6., 6., 12.).Shape()
    cuerpo = BRepAlgoAPI_Cut(caja_base, corte).Shape()
    anterior = volumen(cuerpo)
    resultado = estructura(cuerpo, generar_puntos(cuerpo, 5, 42), 0.8)
    assert BRepCheck_Analyzer(resultado).IsValid()
    assert 0 < volumen(resultado) < anterior
    assert volumen(cuerpo) == pytest.approx(anterior)
    contiene(resultado, cuerpo)


def _una_pieza(resultado):
    """Fusiona las piezas del compuesto: si la red está unida queda un solo sólido."""
    piezas = geo.solidos(resultado)
    argumentos, herramientas = List_TopoDS_Shape(), List_TopoDS_Shape()
    argumentos.Append(piezas[0])
    for pieza in piezas[1:]:
        herramientas.Append(pieza)
    fusion = BRepAlgoAPI_Fuse()
    fusion.SetArguments(argumentos)
    fusion.SetTools(herramientas)
    fusion.Build()
    assert fusion.IsDone()
    return fusion.Shape()


def _placa_del_ejemplo():
    return next(iter(crear_documento_ejemplo().estado_final.cuerpos.values())).forma


@pytest.mark.parametrize("hacer", [lambda: BRepPrimAPI_MakeBox(40., 40., 40.).Shape(), _placa_del_ejemplo],
                         ids=["cubo_40", "placa_ejemplo"])
def test_valores_por_defecto_dan_una_red_unida_que_toca_todas_las_caras(hacer):
    """B-1013: con 5 puntos el cubo quedaba en 9 barras sueltas de 71 mm³ lejos de las caras."""
    cuerpo = hacer()
    # Valores por defecto de OpVoronoi.PARAMS: 5 puntos, semilla 42, regularidad 65, espesor 0,8 mm.
    resultado = estructura(cuerpo, generar_puntos(cuerpo, 5, 42, .65), .8)
    assert geo.es_valida(resultado)
    red = _una_pieza(resultado)
    assert len(geo.solidos(red)) == 1
    for cara in geo.caras(cuerpo):
        assert BRepExtrema_DistShapeShape(red, cara).Value() < 1e-6
    assert 150 < volumen(red) < volumen(cuerpo) / 10  # rota: 71 mm³ en el cubo


def test_puntos_duplicados():
    with pytest.raises(geo.ErrorGeometria, match="repetidos"):
        aristas_voronoi([[1, 1, 1]] * 3, [0, 0, 0], [10, 10, 10])


def test_regularidad_mejora_distribucion():
    from scipy.spatial import cKDTree
    cuerpo = BRepPrimAPI_MakeBox(10., 10., 10.).Shape()
    aleatorios = generar_puntos(cuerpo, 25, 42)
    regulares = generar_puntos(cuerpo, 25, 42, 1.0)
    assert np.array_equal(regulares, generar_puntos(cuerpo, 25, 42, 1.0))
    def distancia_minima(puntos):
        return cKDTree(puntos).query(puntos, k=2)[0][:, 1].min()
    assert distancia_minima(regulares) > distancia_minima(aleatorios)


def test_regularidad_concava():
    from OCP.BRepClass3d import BRepClass3d_SolidClassifier
    from OCP.TopAbs import TopAbs_IN
    caja_base = BRepPrimAPI_MakeBox(10., 10., 10.).Shape()
    corte = BRepPrimAPI_MakeBox(gp_Pnt(3., 3., -1.), 8., 8., 12.).Shape()
    cuerpo = BRepAlgoAPI_Cut(caja_base, corte).Shape()
    clasificador = BRepClass3d_SolidClassifier(cuerpo)
    puntos = generar_puntos(cuerpo, 25, 42, 1.0)
    for punto in puntos:
        clasificador.Perform(gp_Pnt(*map(float, punto)), 1e-7)
        assert clasificador.State() == TopAbs_IN
    assert len(puntos) == 25


@pytest.mark.parametrize('regularidad', [-1, 1.1, float('nan')])
def test_regularidad_invalida(regularidad):
    cuerpo = BRepPrimAPI_MakeBox(10., 10., 10.).Shape()
    with pytest.raises(geo.ErrorGeometria, match='Regularidad'):
        generar_puntos(cuerpo, 5, regularidad=regularidad)


def test_previa_recorta_cuerpo_con_hueco():
    from OCP.BRepClass3d import BRepClass3d_SolidClassifier
    from OCP.TopAbs import TopAbs_IN
    from omnicad.nucleo.voronoi import previa_aristas
    base = BRepPrimAPI_MakeBox(10., 10., 10.).Shape()
    hueco = BRepPrimAPI_MakeBox(gp_Pnt(3., 3., -1.), 4., 4., 12.).Shape()
    cuerpo = BRepAlgoAPI_Cut(base, hueco).Shape()
    puntos = generar_puntos(cuerpo, 20, 42)
    segmentos = previa_aristas(cuerpo, puntos)
    assert len(segmentos) > 0
    clasificador = BRepClass3d_SolidClassifier(cuerpo)
    for a, b in segmentos:
        for t in (.01, .5, .99):
            p = a + t * (b - a)
            clasificador.Perform(gp_Pnt(*map(float, p)), 1e-7)
            assert clasificador.State() == TopAbs_IN


def test_union_nodos_diez_puntos():
    cuerpo = BRepPrimAPI_MakeBox(10., 10., 10.).Shape()
    resultado = estructura(cuerpo, generar_puntos(cuerpo, 10, 42), .8)
    assert BRepCheck_Analyzer(resultado).IsValid()
    assert 0 < volumen(resultado) < volumen(cuerpo)


def test_datos_previa_no_modifica_solido_con_hueco():
    from omnicad.nucleo.voronoi import datos_previa, previa_aristas
    base = BRepPrimAPI_MakeBox(10., 10., 10.).Shape()
    hueco = BRepPrimAPI_MakeBox(gp_Pnt(3., 3., -1.), 4., 4., 12.).Shape()
    cuerpo = BRepAlgoAPI_Cut(base, hueco).Shape()
    puntos = generar_puntos(cuerpo, 15, 42, .65)
    anterior = volumen(cuerpo)
    dibujo = datos_previa(cuerpo, puntos, .8)
    assert np.array_equal(dibujo["puntos"], puntos)
    # Primero los ejes interiores; después los bordes de las celdas sobre la piel (B-1013).
    interiores = previa_aristas(cuerpo, puntos).reshape(-1, 3)
    assert np.array_equal(dibujo["aristas"][:len(interiores)], interiores)
    assert len(dibujo["aristas"]) > len(interiores)
    assert volumen(cuerpo) == pytest.approx(anterior)
    assert BRepCheck_Analyzer(cuerpo).IsValid()
    with pytest.raises(geo.ErrorGeometria, match="espesor"):
        datos_previa(cuerpo, puntos, 0)


def test_mover_punto_respeta_hueco_y_no_muta():
    from omnicad.nucleo.voronoi import _mover_punto
    base = BRepPrimAPI_MakeBox(10., 10., 10.).Shape()
    hueco = BRepPrimAPI_MakeBox(gp_Pnt(3., 3., -1.), 4., 4., 12.).Shape()
    cuerpo = BRepAlgoAPI_Cut(base, hueco).Shape()
    puntos = np.array([[1., 1., 1.], [9., 1., 1.], [1., 9., 1.], [1., 1., 9.]])
    originales = puntos.copy()
    nuevos = _mover_punto(cuerpo, puntos, 0, [2., 2., 2.])
    assert np.array_equal(nuevos[0], [2., 2., 2.])
    assert np.array_equal(nuevos[1:], puntos[1:])
    for destino in ([5, 5, 5], [11, 1, 1], puntos[1], [float('nan'), 1, 1]):
        assert _mover_punto(cuerpo, puntos, 0, destino) is None
    assert np.array_equal(puntos, originales)
    assert BRepCheck_Analyzer(cuerpo).IsValid()


def test_agregar_punto_por_rayo_en_cuerpo_modificado():
    from omnicad.nucleo.voronoi import agregar_punto
    base = BRepPrimAPI_MakeBox(10., 10., 10.).Shape()
    hueco = BRepPrimAPI_MakeBox(gp_Pnt(3., 3., -1.), 4., 4., 12.).Shape()
    cuerpo = BRepAlgoAPI_Cut(base, hueco).Shape()
    puntos = np.array([[1., 1., 1.], [9., 1., 1.], [1., 9., 1.]])
    nuevos = agregar_punto(cuerpo, puntos, [2., 2., 20.], [0., 0., -1.])
    assert np.array_equal(nuevos[:3], puntos)
    assert nuevos[-1] == pytest.approx([2., 2., 5.])
    assert agregar_punto(cuerpo, puntos, [5., 5., 20.], [0., 0., -1.]) is None
    assert agregar_punto(cuerpo, nuevos, [2., 2., 20.], [0., 0., -1.]) is None
    assert agregar_punto(cuerpo, np.tile(puntos[0], (200, 1)), [2., 2., 20.], [0., 0., -1.]) is None
    assert volumen(cuerpo) == pytest.approx(840.)
    assert BRepCheck_Analyzer(cuerpo).IsValid()


def test_quitar_punto_por_clic_respeta_minimo_y_visibilidad():
    from omnicad.nucleo.voronoi import quitar_punto
    puntos = np.array([[1., 1., 1.], [9., 1., 1.], [1., 9., 1.], [1., 1., 9.]])
    proyectados = np.array([[10., 10.], [90., 10.], [10., 90.], [10., 10.]])
    visibles = [False, True, True, True]
    nuevos = quitar_punto(puntos, proyectados, visibles, [10., 10.])
    assert np.array_equal(nuevos, puntos[:3])
    assert quitar_punto(nuevos, proyectados[:3], visibles[:3], [90., 10.]) is None
    assert quitar_punto(puntos, proyectados, visibles, [50., 50.]) is None
    assert len(puntos) == 4


def test_malla_previa_respeta_espesor():
    from omnicad.nucleo.voronoi import malla_previa
    aristas = [[0., 0., 0.], [0., 0., 8.]]
    triangulos = malla_previa(aristas, 2.)
    assert triangulos.shape == (48, 3, 3)
    assert np.max(np.linalg.norm(triangulos[..., :2], axis=2)) == pytest.approx(1.)
    assert triangulos[..., 2].min() == 0.
    assert triangulos[..., 2].max() == 8.
    assert np.all(np.linalg.norm(np.cross(triangulos[:, 1] - triangulos[:, 0],
                                           triangulos[:, 2] - triangulos[:, 0]), axis=1) > 0)


@pytest.mark.parametrize('cantidad', [100, 150, 200])
def test_previa_densa_sobre_cuerpo_modificado(cantidad):
    from omnicad.nucleo.voronoi import datos_previa, malla_previa
    base = BRepPrimAPI_MakeBox(10., 10., 10.).Shape()
    hueco = BRepPrimAPI_MakeBox(gp_Pnt(3., 3., -1.), 4., 4., 12.).Shape()
    cuerpo = BRepAlgoAPI_Cut(base, hueco).Shape()
    puntos = generar_puntos(cuerpo, cantidad, 42, .65)
    dibujo = datos_previa(cuerpo, puntos, .8)
    assert len(dibujo['puntos']) == cantidad
    assert len(dibujo['aristas']) > 0
    tris = malla_previa(dibujo['aristas'], dibujo['espesor'])
    assert np.isfinite(tris).all()
    assert len(tris) == len(dibujo['aristas']) // 2 * 48
    assert dibujo['admite_solido']
    assert volumen(cuerpo) == pytest.approx(840.)
    assert BRepCheck_Analyzer(cuerpo).IsValid()


def test_tope_de_barras(monkeypatch):
    from omnicad.nucleo import voronoi
    cuerpo = BRepPrimAPI_MakeBox(10., 10., 10.).Shape()
    puntos = generar_puntos(cuerpo, 20, 42)
    monkeypatch.setattr(voronoi, 'MAXIMO_BARRAS', 10)
    with pytest.raises(geo.ErrorGeometria, match='Demasiadas barras'):
        estructura(cuerpo, puntos, .8)


def test_estructura_con_ciento_cincuenta_puntos():
    cuerpo = BRepPrimAPI_MakeBox(10., 10., 10.).Shape()
    resultado = estructura(cuerpo, generar_puntos(cuerpo, 150, 42, .65), .8)
    assert BRepCheck_Analyzer(resultado).IsValid()
    assert 0 < volumen(resultado) < volumen(cuerpo)


def test_espesor_enorme_avisa_en_la_previa_y_al_aceptar():
    # H-120: antes devolvía el cuerpo igual y Aceptar creaba un paso que no hacía nada.
    cuerpo = BRepPrimAPI_MakeBox(10., 10., 10.).Shape()
    puntos = generar_puntos(cuerpo, 5, 42, .65)
    for funcion in (estructura, datos_previa):
        with pytest.raises(geo.ErrorGeometria, match="llenan todo el cuerpo"):
            funcion(cuerpo, puntos, 1e6)


def test_el_volumen_de_las_barras_no_supera_al_original():
    cuerpo = BRepPrimAPI_MakeBox(10., 10., 10.).Shape()
    with pytest.raises(geo.ErrorGeometria, match="Reducí el espesor"):
        estructura(cuerpo, generar_puntos(cuerpo, 5, 42, .65), 10.)


@pytest.mark.parametrize('tipo', ['cilindro', 'esfera', 'trasladado'])
def test_estructura_en_curvas_y_coordenadas_lejanas(tipo):
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder, BRepPrimAPI_MakeSphere
    if tipo == 'cilindro':
        cuerpo = BRepPrimAPI_MakeCylinder(5., 10.).Shape()
    elif tipo == 'esfera':
        cuerpo = BRepPrimAPI_MakeSphere(5.).Shape()
    else:
        cuerpo = BRepPrimAPI_MakeBox(gp_Pnt(10000., -20000., 30000.), 10., 10., 10.).Shape()
    original = volumen(cuerpo)
    resultado = estructura(cuerpo, generar_puntos(cuerpo, 5, 42, .65), .8)
    assert BRepCheck_Analyzer(resultado).IsValid()
    assert 0 < volumen(resultado) < original
    contiene(resultado, cuerpo)
    assert volumen(cuerpo) == pytest.approx(original)


def test_ejes_candidatos_no_confunden_cajas_con_segmentos():
    from omnicad.nucleo.voronoi import _candidatos
    segmentos = np.array([[[-2., 9., .5], [9., -2., .5]],
                          [[-1., .5, .5], [2., .5, .5]],
                          [[.2, .2, .2], [.8, .8, .8]],
                          [[.5, 2., 0.], [.5, 2., 1.]]])
    elegidos, nodos = _candidatos(segmentos, np.zeros(3), np.ones(3), .1)
    assert np.array_equal(elegidos, segmentos[[1, 2]])
    assert np.array_equal(nodos, segmentos[2])


def test_aristas_son_equidistantes_tres_sitios():
    cuerpo = BRepPrimAPI_MakeBox(10., 10., 10.).Shape()
    puntos = generar_puntos(cuerpo, 50, 42, .65)
    segmentos = aristas_voronoi(puntos, *caja(cuerpo))
    muestras = segmentos.mean(axis=1)
    distancias = np.sort(np.linalg.norm(muestras[:, None] - puntos[None, :], axis=2), axis=1)
    assert np.allclose(distancias[:, 0], distancias[:, 2], rtol=1e-7, atol=1e-7)
