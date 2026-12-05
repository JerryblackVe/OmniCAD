"""La operación nativa modifica el cuerpo y se deshace en un paso."""
import pytest

from omnicad import api
from omnicad.nucleo import geometria as geo


def llamar(sesion, nombre, **args):
    resultado = api.llamar(sesion, nombre, args)
    assert resultado["ok"], resultado
    return resultado["result"]


def test_voronoi_api_deshacer():
    sesion = api.Sesion()
    llamar(sesion, "create_box", length=10, width=10, height=10, name="Cubo", anchor="corner")
    llamar(sesion, "create_voronoi", body="Cubo", point_count=5, regularity=0)
    (cuerpo,) = sesion.doc.estado_final.cuerpos.values()
    assert geo.es_valida(cuerpo.forma)
    assert 0 < geo.volumen(cuerpo.forma) < 1000
    llamar(sesion, "undo")
    (cuerpo,) = sesion.doc.estado_final.cuerpos.values()
    assert geo.volumen(cuerpo.forma) == pytest.approx(1000)


def test_voronoi_api_invalido():
    sesion = api.Sesion()
    llamar(sesion, "create_box", length=10, width=10, height=10, name="Cubo", anchor="corner")
    for args in ({"point_count": 0}, {"thickness": -1}, {"points": [[1, 1, 1]] * 3}):
        assert not api.llamar(sesion, "create_voronoi", dict(body="Cubo", **args))["ok"]
    (cuerpo,) = sesion.doc.estado_final.cuerpos.values()
    assert geo.volumen(cuerpo.forma) == pytest.approx(1000)


def test_voronoi_marca_la_seleccion_faltante():
    from omnicad.ui.comando import ErrorSeleccion
    from omnicad.ui.comandos.celosia import Celosia
    with pytest.raises(ErrorSeleccion, match="Seleccioná un cuerpo sólido") as err:
        Celosia().construir({}, None)
    assert err.value.campo == "cuerpo"


def test_previa_voronoi_sobre_cuerpo_modificado():
    from omnicad.timeline.operaciones import Contexto
    from omnicad.timeline.ops_voronoi import OpVoronoi
    sesion = api.Sesion()
    llamar(sesion, "create_box", length=10, width=10, height=10, name="Cubo", anchor="corner")
    (cuerpo,) = sesion.doc.estado_final.cuerpos.values()
    cuerpo.forma = geo.booleano(cuerpo.forma, geo.caja(4, 4, 12, (3, 3, -1)), "cortar")
    volumen = geo.volumen(cuerpo.forma)
    op = OpVoronoi("voronoi_prueba", "Voronoi", cuerpo=cuerpo.id, cantidad=8)
    dibujo = op.datos_previa(sesion.doc.estado_final, Contexto(sesion.doc.parametros.valores()))
    assert len(dibujo["puntos"]) == 8
    assert len(dibujo["aristas"]) > 0
    assert geo.es_valida(cuerpo.forma)
    assert geo.volumen(cuerpo.forma) == pytest.approx(volumen)



def test_manipulador_voronoi_conserva_los_puntos_y_el_cuerpo():
    from omnicad.ui.comando import ContextoComando
    from omnicad.ui.comandos.celosia import Celosia
    sesion = api.Sesion()
    llamar(sesion, "create_box", length=10, width=10, height=10, name="Cubo", anchor="corner")
    (cuerpo,) = sesion.doc.estado_final.cuerpos.values()
    comando = Celosia()
    puntos = [[1., 1., 1.], [9., 1., 1.], [1., 9., 1.], [1., 1., 9.]]
    v = {"cuerpo": [{"ref": {"tipo": "cuerpo", "cuerpo": cuerpo.id}}], "patron": "voronoi", "modo": "automatico",
         "cantidad": 4, "regularidad": 65, "semilla": 42, "espesor": "0.8 mm", "puntos": ""}
    comando._firma_generados = comando._firma_auto(v)
    comando._generados = puntos
    asas = comando.manipuladores(ContextoComando(sesion.doc), v)
    assert len(asas) == 4
    cambio = asas[0].al_mover([2., 2., 2.])
    assert cambio["modo"] == "manual"
    assert comando._leer_puntos(cambio["puntos"]) == [[2., 2., 2.], *puntos[1:]]
    assert not asas[0].al_mover([11., 1., 1.])
    assert not asas[0].al_mover(puntos[1])
    assert puntos[0] == [1., 1., 1.]
    assert geo.volumen(cuerpo.forma) == pytest.approx(1000)
    assert geo.es_valida(cuerpo.forma)


def test_agregar_y_quitar_puntos_sobre_solido_modificado():
    import numpy as np
    from omnicad.nucleo import voronoi
    base = geo.caja(10, 10, 10)
    cuerpo = geo.booleano(base, geo.caja(4, 4, 12, (3, 3, -1)), "cortar")
    puntos = np.array([[1., 1., 1.], [9., 1., 1.], [1., 9., 1.]])
    nuevos = voronoi.agregar_punto(cuerpo, puntos, [2., 2., 20.], [0., 0., -1.])
    assert np.array_equal(nuevos[:3], puntos)
    assert nuevos[-1] == pytest.approx([2., 2., 5.])
    assert voronoi.agregar_punto(cuerpo, puntos, [5., 5., 20.], [0., 0., -1.]) is None
    assert voronoi.agregar_punto(cuerpo, nuevos, [2., 2., 20.], [0., 0., -1.]) is None
    assert voronoi.agregar_punto(cuerpo, np.tile(puntos[0], (200, 1)), [2., 2., 20.], [0., 0., -1.]) is None
    pantalla = [[10., 10.], [90., 10.], [10., 90.], [10., 10.]]
    reducidos = voronoi.quitar_punto(nuevos, pantalla, [False, True, True, True], [10., 10.])
    assert np.array_equal(reducidos, puntos)
    assert voronoi.quitar_punto(reducidos, pantalla[:3], [False, True, True], [90., 10.]) is None
    assert geo.volumen(cuerpo) == pytest.approx(840.)
    assert geo.es_valida(cuerpo)


def test_previa_aislada_y_fallback_en_cuerpo_modificado(monkeypatch):
    from omnicad.nucleo import voronoi
    from omnicad.timeline.calculo_aislado import leer_previa_visual, previa_visual
    from omnicad.timeline.ops_voronoi import OpVoronoi
    sesion = api.Sesion()
    llamar(sesion, 'create_box', length=10, width=10, height=10, name='Cubo', anchor='corner')
    llamar(sesion, 'create_box', length=4, width=4, height=12, x=3, y=3, z=-1,
           anchor='corner', operation='cut', target='Cubo')
    doc = sesion.doc
    (cuerpo,) = doc.estado_final.cuerpos.values()
    volumen = geo.volumen(cuerpo.forma)
    assert volumen == pytest.approx(840.)
    op = OpVoronoi(doc.nuevo_id(), 'Voronoi', cuerpo=cuerpo.id, cantidad=5, regularidad='0')

    def previa():
        salida = previa_visual(doc.a_dict(), op.a_dict(), doc.marcador, .1, .3, formas=True)
        return leer_previa_visual(salida, doc.estado_final)[0]

    estado = previa()
    assert estado._voronoi_previa['espesor'] == pytest.approx(.8)
    assert len(estado._mallas_previa[cuerpo.id][0]) > 0
    assert geo.volumen(doc.estado_final.cuerpos[cuerpo.id].forma) == pytest.approx(volumen)

    def falla(*args):
        raise RuntimeError('Fallo simulado de la malla rápida')

    monkeypatch.setattr(voronoi, 'malla_previa', falla)
    exacto = previa()
    assert exacto._voronoi_previa is None
    assert geo.es_valida(exacto.cuerpos[cuerpo.id].forma)
    assert 0 < geo.volumen(exacto.cuerpos[cuerpo.id].forma) < volumen
    assert geo.volumen(doc.estado_final.cuerpos[cuerpo.id].forma) == pytest.approx(volumen)


def test_combinar_con_la_red_une_corta_e_interseca():
    """H-120: la red era un compuesto de piezas sueltas y Combinar › Unir y Cortar fallaban."""
    volumenes = {}
    for operacion in ("join", "cut", "intersect"):
        sesion = api.Sesion()
        llamar(sesion, "create_box", length=20, width=20, height=20, name="Cubo")
        llamar(sesion, "create_voronoi", body="Cubo", point_count=5, thickness=1)
        (red,) = sesion.doc.estado_final.cuerpos.values()
        assert len(geo.solidos(red.forma)) == 1
        llamar(sesion, "create_box", length=10, width=10, height=30, x=5, y=5, z=-5, name="Barra")
        llamar(sesion, "boolean_operation", target="Cubo", tools=["Barra"], operation=operacion)
        (cuerpo,) = sesion.doc.estado_final.cuerpos.values()
        assert geo.es_valida(cuerpo.forma) and len(geo.solidos(cuerpo.forma)) == 1
        volumenes[operacion] = geo.volumen(cuerpo.forma)
        volumenes["red"] = geo.volumen(red.forma)
    assert volumenes["cut"] + volumenes["intersect"] == pytest.approx(volumenes["red"], rel=1e-6)
    assert volumenes["join"] == pytest.approx(10 * 10 * 30 + volumenes["cut"], rel=1e-6)
