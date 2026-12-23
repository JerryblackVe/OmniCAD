# -*- coding: utf-8 -*-
"""REF-2 (B-2022): lo que REF-1 todavía elegía mal SIN avisar. Entre entidades iguales (las instancias de un patrón)
otra cae donde estaba la referida, y un cuerpo girado cuyas caras además vienen en otro orden no se reconocía."""
import math
import random

import numpy as np
import pytest
from OCP.BRep import BRep_Builder
from OCP.TopoDS import TopoDS_Shell, TopoDS_Solid

from omnicad.nucleo import geometria as geo
from omnicad.nucleo import referencias as refs
from omnicad.restricciones.boceto import Boceto
from omnicad.timeline import operaciones as ops
from omnicad.timeline.documento import Documento
from omnicad.timeline.ops_modificar import OpChaflan, OpEmpalme, OpVaciado
from omnicad.timeline.ops_solido import OpAgujero, OpPatron


def _resolver(forma, ref):
    avisos = []
    with refs.anotar_dudas(avisos):
        return refs.resolver(forma, ref), avisos


def _vieja(forma, sub):
    ref = refs.referencia("c", sub, forma)
    del ref["entorno"]
    return ref


def _centro(sub):
    f = refs.firma(sub)
    return np.round(f.get("centro", f.get("medio")), 3) + 0.0


# ------------------------------------------------------------------ entre iguales manda el número de instancia
def _tacos(paso):
    """Placa con un taco cilíndrico en x = -20 repetido 3 veces cada `paso` mm."""
    doc = Documento()
    doc.agregar(ops.OpPrimitiva(doc.nuevo_id(), forma="caja", ancho="100", largo="20", alto="4", x="-50", y="-10"))
    taco = ops.OpPrimitiva(doc.nuevo_id(), forma="cilindro", radio="3", alto="6", x="-20", y="0", z="4",
                           operacion="unir")
    doc.agregar(taco)
    doc.agregar(OpPatron(doc.nuevo_id(), objeto="operaciones", pasos=[taco.id], forma_patron="rectangular",
                         dir1={"tipo": "eje", "id": "X"}, n1=3, d1=f"{paso} mm", distribucion="espaciado"))
    return doc


def _entidad(doc, tipo, centro):
    (cid, cuerpo), = doc.estado_final.cuerpos.items()
    sub = next(s for s in refs.subformas(cuerpo.forma, tipo) if np.allclose(_centro(s), centro, atol=1e-3))
    return refs.referencia(cid, sub, cuerpo.forma)


def _empalme(doc):
    return OpEmpalme(doc.nuevo_id(), aristas=[_entidad(doc, "arista", (0, 0, 10))], radio="1 mm")


def _chaflan(doc):
    return OpChaflan(doc.nuevo_id(), aristas=[_entidad(doc, "arista", (0, 0, 10))], distancia="1 mm")


def _agujero(doc):
    return OpAgujero(doc.nuevo_id(), puntos_cara=[{"cara": _entidad(doc, "cara", (0, 0, 10)), "punto": [0, 0, 10]}],
                     diametro="2 mm", extension="distancia", profundidad="3 mm", punta="plana")


def _vaciado(doc):
    return OpVaciado(doc.nuevo_id(), caras=[_entidad(doc, "cara", (0, 0, 10))], espesor_interior="0.5 mm")


def _boceto_en_cara(doc):
    return ops.OpBoceto(doc.nuevo_id(), "cara", plano="cara", cara=_entidad(doc, "cara", (0, 0, 10)), boceto=Boceto())


@pytest.mark.parametrize("crear", [_empalme, _chaflan, _agujero, _vaciado, _boceto_en_cara])
def test_al_cambiar_el_paso_del_patron_sigue_en_su_instancia(crear):
    """El 3.er taco pasa de x = 0 a x = 20, y en x = 0 cae el 2.º: tomarlo por el lugar era cambiar de taco callado."""
    doc = _tacos(10)
    op = crear(doc)
    assert doc.agregar(op).estado == "ok"
    patron = next(o for o in doc.operaciones if o.TIPO == "patron")
    doc.reemplazar(patron.id, OpPatron(patron.id, **{**patron.p, "d1": "20 mm"}))
    resultado = doc.resultados[-1]
    assert resultado.estado == "aviso" and f"Revisá «{op.nombre}»: puede haber tomado otra" in resultado.mensaje
    assert "\n" not in resultado.mensaje and len(resultado.mensaje) < 80
    cuerpo, = doc.estado_final.cuerpos.values()
    if op.TIPO == "boceto":
        sub, _ = _resolver(cuerpo.forma, op.p["cara"])
        assert np.allclose(_centro(sub), (20, 0, 10))
    elif op.TIPO != "agujero":      # el agujero va en su punto, que no sigue al patrón: alcanza con el aviso
        tapas = {round(float(_centro(c)[0])): geo.area(c) for c in refs.subformas(cuerpo.forma, "cara")
                 if abs(_centro(c)[2] - 10) < 1e-3}
        entera = math.pi * 9
        assert tapas.get(-20, 0) == pytest.approx(entera) and tapas.get(0, 0) == pytest.approx(entera)
        assert tapas.get(20, 0) < entera - 1     # la operación quedó en el 3.er taco


# ------------------------------------------------------------------ girado y con las caras en otro orden
def _permutar(forma, semilla):
    caras = refs.subformas(forma, "cara")
    random.Random(semilla).shuffle(caras)
    b, hoja, solido = BRep_Builder(), TopoDS_Shell(), TopoDS_Solid()
    b.MakeShell(hoja)
    for c in caras:
        b.Add(hoja, c)
    b.MakeSolid(solido)
    b.Add(solido, hoja)
    return solido


def _escalon():
    return geo.booleano(geo.caja(40, 40, 10, (-20, -20, -10)), geo.caja(12, 12, 10, (4, 4, 0)), "unir")


def _descentrada():
    return geo.booleano(geo.caja(30, 30, 10, (-15, -15, -5)), geo.cilindro(3, 30, (8, 0, -15)), "cortar")


def _medida(sub):
    """Qué entidad es, sin depender de la costura: su centro de masa y su tamaño."""
    f = refs.firma(sub)
    return (*np.round(f.get("centro", f.get("medio")), 3) + 0.0, round(f.get("area", f.get("largo")), 3))


@pytest.mark.parametrize("cuerpo", [_escalon, _descentrada])
@pytest.mark.parametrize("giro", [((0, 0, 1), 90), ((0, 0, 1), 180), ((0, 1, 0), 180)], ids=["z90", "z180", "y180"])
def test_girado_y_reordenado_nunca_elige_otra_en_silencio(cuerpo, giro):
    forma = cuerpo()
    eje, grados = giro
    c, s = math.cos(math.radians(grados)), math.sin(math.radians(grados))
    x, y, z = eje
    m = np.eye(4)
    m[:3, :3] = (np.eye(3) * c + s * np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]]) + (1 - c) * np.outer(eje, eje))
    girada = geo.transformar(forma, m)
    for semilla in (1, 2):
        despues = _permutar(girada, semilla)
        for tipo in ("cara", "arista"):
            movidas = refs.subformas(girada, tipo)      # el giro conserva el orden: la k es la misma
            for k, sub in enumerate(refs.subformas(forma, tipo)):
                res, avisos = _resolver(despues, refs.referencia("c", sub, forma))
                assert res is None or _medida(res) == _medida(movidas[k]) or avisos


def test_la_misma_geometria_en_otro_orden_no_avisa():
    """Combinar al revés o reordenar pasos cambia el orden de las caras y nada más: es la que está en su lugar."""
    forma = _descentrada()
    for semilla in (1, 2, 3):
        despues = _permutar(forma, semilla)
        for tipo in ("cara", "arista"):
            for sub in refs.subformas(forma, tipo):
                res, avisos = _resolver(despues, refs.referencia("c", sub, forma))
                assert _medida(res) == _medida(sub) and not avisos


# ------------------------------------------------------------------ agujeros iguales
def _placa(posiciones):
    forma = geo.caja(100, 40, 6, (-50, -20, -3))
    for x, y in posiciones:
        forma = geo.booleano(forma, geo.cilindro(3, 20, (x, y, -10)), "cortar")
    return forma


def test_la_referencia_a_un_agujero_quitado_se_pierde_y_no_salta_a_otro():
    cuatro = [(-20, -10), (20, -10), (-20, 10), (20, 10)]
    antes, despues = _placa(cuatro), _placa(cuatro[:1] + cuatro[2:])
    quitadas = 0
    for tipo in ("cara", "arista"):
        for sub in refs.subformas(antes, tipo):
            if np.allclose(_centro(sub)[:2], (20, -10)) and refs.firma(sub)["geom"] in ("cilindro", "circulo"):
                res, _ = _resolver(despues, refs.referencia("c", sub, antes))
                assert res is None
                quitadas += 1
    assert quitadas == 3


@pytest.mark.parametrize("posiciones", [[(-10, 0), (10, 0)], [(-10, 0), (0, 0), (10, 0)]], ids=["de_2", "de_3"])
def test_si_queda_un_solo_agujero_igual_no_lo_toma_en_silencio(posiciones):
    """Quitado el referido, la firma daba por bueno al único que quedaba."""
    antes, despues = _placa(posiciones), _placa(posiciones[-1:])
    for tipo in ("cara", "arista"):
        for sub in refs.subformas(antes, tipo):
            if refs.firma(sub)["geom"] in ("cilindro", "circulo") and _centro(sub)[0] == -10:
                res, avisos = _resolver(despues, refs.referencia("c", sub, antes))
                assert res is None or avisos


def test_referencia_vieja_al_unico_agujero_que_queda_avisa():
    antes, despues = _placa([(-10, 0), (10, 0)]), _placa([(10, 0)])
    for tipo in ("cara", "arista"):
        for sub in refs.subformas(antes, tipo):
            if refs.firma(sub)["geom"] in ("cilindro", "circulo") and _centro(sub)[0] == -10:
                res, avisos = _resolver(despues, _vieja(antes, sub))
                assert res is None or avisos


def test_un_numero_enorme_en_el_entorno_de_un_archivo_no_rompe():
    forma = _placa([(0, 0)])
    ref = refs.referencia("c", refs.subformas(forma, "cara")[0], forma)
    ref["entorno"][8] = [10 ** 400, 0, 0, "x"]
    assert _resolver(_placa([(5, 0)]), ref)[0] is not None


def _ronda(n):
    """Placa con `n` agujeros iguales repartidos en un círculo."""
    return _placa([(round(15 * math.cos(2 * math.pi * k / n), 6), round(15 * math.sin(2 * math.pi * k / n), 6))
                   for k in range(n)])


def test_repartir_de_nuevo_las_instancias_avisa_aunque_quede_una_en_el_mismo_lugar():
    """De 4 a 6 el agujero de 180° pasa a ser otra instancia; agregar uno más sin mover los demás no avisa."""
    cuatro, seis = _ronda(4), _ronda(6)
    for tipo in ("cara", "arista"):
        for sub in refs.subformas(cuatro, tipo):
            if refs.firma(sub)["geom"] in ("cilindro", "circulo") and _centro(sub)[0] == -15:
                res, avisos = _resolver(seis, refs.referencia("c", sub, cuatro))
                assert res is None or avisos
    fila = [(-20, 0), (-5, 0), (10, 0)]
    antes, despues = _placa(fila), _placa([*fila, (25, 0)])
    for tipo in ("cara", "arista"):
        for sub in refs.subformas(antes, tipo):
            if refs.firma(sub)["geom"] in ("cilindro", "circulo"):
                res, avisos = _resolver(despues, refs.referencia("c", sub, antes))
                assert np.allclose(_centro(res), _centro(sub)) and not avisos


def test_referencia_vieja_en_su_lugar_pero_en_otra_posicion_de_la_lista_avisa():
    """Paso de 10 a 20: en el lugar del 2.º agujero cae otro. La exacta no alcanza si su posición tiene una gemela."""
    antes, despues = _placa([(0, 0), (10, 0), (20, 0)]), _placa([(0, 0), (20, 0), (40, 0)])
    calladas = 0
    for sub in refs.subformas(antes, "cara"):
        if refs.firma(sub)["geom"] == "cilindro":
            res, avisos = _resolver(despues, _vieja(antes, sub))
            otra = res is not None and not np.allclose(_centro(res), _centro(sub)) and not avisos
            calladas += bool(otra)
            if res is not None and _centro(sub)[0] == 20:
                assert avisos
    assert not calladas
