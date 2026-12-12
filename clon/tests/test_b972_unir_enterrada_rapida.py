# -*- coding: utf-8 -*-
"""B-972: Extruir › Unir de una herramienta enterrada en un cuerpo de muchas caras («paleta lucia») tardaba 6 s en la
previa y otro tanto en Aceptar. El atajo B-39 ahora clasifica por rayo (`_ClasificadorRayo`), cada vértice una vez, y
recuerda la respuesta para la misma herramienta sobre el mismo cuerpo (la previa y Aceptar preguntan lo mismo)."""
import random

import pytest
from OCP.gp import gp_Pnt

from omnicad.nucleo import geometria as geo


def _placa_con_agujeros():
    """Cuerpo YA modificado por pasos anteriores (B-453): una placa de 4 mm con dos agujeros pasantes."""
    placa = geo.caja(60, 40, 4)
    for x in (15, 45):
        placa = geo.booleano(placa, geo.cilindro(3, 10, (x, 20, -3)), "cortar")
    return placa


def _espiar_booleana(monkeypatch):
    original, llamadas = geo._booleana, []

    def espia(objetivo, herramienta, operacion, **kw):
        llamadas.append(operacion)
        return original(objetivo, herramienta, operacion, **kw)

    monkeypatch.setattr(geo, "_booleana", espia)
    return llamadas


def test_rayo_coincide_con_el_clasificador_exacto():
    placa = _placa_con_agujeros()
    rayo, exacto = geo._ClasificadorRayo(placa), geo._clasificador(placa)
    azar = random.Random(972)
    puntos = [(azar.uniform(-5, 65), azar.uniform(-5, 45), azar.uniform(-2, 6)) for _ in range(300)]
    puntos += [(30, 20, 4), (0, 0, 0), (60, 20, 2), (15, 20, 2), (18, 20, 2), (30, 20, 2)]   # cara, vértice, agujero
    for x, y, z in puntos:
        p = gp_Pnt(x, y, z)
        rayo.Perform(p, 1e-6)
        exacto.Perform(p, 1e-6)
        assert rayo.State() == exacto.State(), (x, y, z)


def test_union_enterrada_en_cuerpo_modificado_devuelve_el_mismo_cuerpo_y_recuerda(monkeypatch):
    placa = _placa_con_agujeros()
    llamadas = _espiar_booleana(monkeypatch)
    unida = geo.booleano(placa, geo.caja(5, 5, 2, (25, 15, 1)), "unir")
    assert unida is placa and geo.es_valida(unida)
    assert geo.volumen(unida) == pytest.approx(60 * 40 * 4 - 2 * 3.14159265 * 9 * 4, rel=1e-4)
    assert llamadas == ["cortar"]
    llamadas.clear()
    # Aceptar arma la misma herramienta de nuevo (otro BREP, misma geometría): no repite la consulta.
    assert geo.booleano(placa, geo.caja(5, 5, 2, (25, 15, 1)), "unir") is placa
    assert llamadas == []


def test_herramienta_distinta_no_usa_lo_recordado():
    placa = _placa_con_agujeros()
    assert geo.booleano(placa, geo.caja(5, 5, 2, (25, 15, 1)), "unir") is placa
    afuera = geo.caja(5, 5, 2, (25, 15, 3))                                     # asoma 1 mm sobre la placa
    unida = geo.booleano(placa, afuera, "unir")
    assert unida is not placa and geo.es_valida(unida)
    assert geo.volumen(unida) == pytest.approx(geo.volumen(placa) + 25, rel=1e-6)


def _zeta(celdas):
    forma = None
    for i, j in celdas:
        celda = geo.caja(1, 1, 1, (i, j, 0))
        forma = celda if forma is None else geo.booleano(forma, celda, "unir")
    return forma


def test_herramienta_espejada_con_igual_volumen_centro_y_caja_no_usa_lo_recordado():
    """La Z y su espejo tienen el mismo volumen, centro y caja: los vértices y la inercia las separan."""
    base = geo.booleano(geo.caja(5, 5, 3, (-1, -1, -1)), geo.cilindro(0.2, 5, (0.5, 2.5, -1)), "cortar")
    z = _zeta([(0, 0), (1, 0), (1, 1), (1, 2), (2, 2)])
    espejo = _zeta([(2, 0), (1, 0), (1, 1), (1, 2), (0, 2)])                   # pisa el agujero en (0,5; 2,5)
    assert geo.booleano(base, z, "unir") is base
    unida = geo.booleano(base, espejo, "unir")
    assert unida is not base and geo.volumen(unida) > geo.volumen(base) + 0.1


def _apoyada():
    """Una extrusión apoyada en la cara de arriba de la placa que pasa sobre los dos agujeros (el contorno de E11)."""
    return geo.caja(40, 20, 2, (10, 10, 4))


@pytest.mark.parametrize("falla_pegado", [False, True])
def test_unir_apoyada_usa_el_modo_pegado_y_cae_al_normal(monkeypatch, falla_pegado):
    placa = _placa_con_agujeros()
    herramienta = _apoyada()
    assert geo._separadas_por_plano(placa, herramienta)
    original, modos = geo._booleana, []

    def espia(objetivo, h, operacion, **kw):
        modos.append(kw.get("pegar", False))
        if falla_pegado and kw.get("pegar"):
            raise geo.ErrorGeometria("pegado imposible")
        return original(objetivo, h, operacion, **kw)

    monkeypatch.setattr(geo, "_booleana", espia)
    resultado = geo.booleano(placa, herramienta, "unir")
    assert modos[0] is True and (len(modos) > 1) == falla_pegado
    assert geo.es_valida(resultado) and len(geo.solidos(resultado)) == 1
    assert geo.volumen(resultado) == pytest.approx(geo.volumen(placa) + geo.volumen(herramienta), rel=1e-6)


def test_cruzadas_no_usan_el_modo_pegado():
    placa = _placa_con_agujeros()
    assert not geo._separadas_por_plano(placa, geo.caja(40, 20, 2, (10, 10, 3)))


def test_previa_de_unir_es_aproximada_y_aceptar_exacto():
    """La previa de Extruir › Unir sobre un cuerpo YA modificado (B-453) dibuja la herramienta junto a él, sin la
    booleana (B-598: cualquiera sea su tamaño); Aceptar calcula la unión exacta. Cortar sigue con la previa exacta."""
    from omnicad.restricciones.boceto import Boceto
    from omnicad.timeline.documento import Documento
    from omnicad.timeline.operaciones import OpBoceto, OpExtrusion, OpPrimitiva

    doc = Documento()
    doc.agregar(OpPrimitiva(doc.nuevo_id(), forma="caja", ancho="60", largo="40", alto="4"))
    placa = next(iter(doc.estado_final.cuerpos))
    doc.agregar(OpPrimitiva(doc.nuevo_id(), forma="cilindro", radio="3", alto="10", x="15", y="20", z="-3",
                            operacion="cortar", objetivo=placa))
    v_placa = geo.volumen(doc.estado_final.cuerpos[placa].forma)
    boceto = Boceto()
    boceto.agregar_rectangulo((10, 10), (50, 30))
    doc.agregar(OpBoceto(doc.nuevo_id(), desplazamiento="4 mm", boceto=boceto))
    bid = doc.operaciones[-1].id
    perfiles = [OpExtrusion.referencia_perfil(p) for p in doc.estado_final.bocetos[bid].perfiles]
    op = OpExtrusion(doc.nuevo_id(), boceto=bid, perfiles=perfiles, distancia="2 mm", operacion="unir", objetivos=[placa])
    previa, _ = doc.previsualizar(op, en_vivo=True, aproximada=True)
    assert len(previa.cuerpos) == 2 and previa.cuerpos[placa].forma is doc.estado_final.cuerpos[placa].forma
    assert doc.agregar(op).estado == "ok"
    (cuerpo,) = doc.estado_final.cuerpos.values()
    assert geo.es_valida(cuerpo.forma) and geo.volumen(cuerpo.forma) == pytest.approx(v_placa + 40 * 20 * 2, rel=1e-6)
    corte = OpExtrusion(doc.nuevo_id(), boceto=bid, perfiles=perfiles, distancia="1 mm", invertir=True, operacion="cortar")
    assert not corte.PREVIA_APROXIMADA


def test_unir_automatico_toca_por_vertice_sin_se_tocan_y_cae_al_normal(monkeypatch):
    """Unir automático pregunta a cada cuerpo si toca la herramienta: un vértice adentro o sobre ella basta (la de 618
    caras de «paleta lucia» tardaba hasta 7 s por cuerpo en `se_tocan`). La placa está YA modificada (B-453). Sin
    vértice adentro, o si el clasificador falla, decide `se_tocan` como siempre."""
    from types import SimpleNamespace

    from omnicad.timeline import operaciones as ops

    placa = _placa_con_agujeros()
    marco = geo.booleano(geo.caja(40, 20, 2, (10, 10, 4)), geo.caja(10, 10, 2, (25, 15, 4)), "cortar")
    en_el_hueco = geo.caja(4, 4, 1, (28, 18, 4))         # dentro de la caja del marco, sin tocarlo
    clasificadores = geo.clasificadores_rayo(marco)
    original, medidos = geo.se_tocan, []
    monkeypatch.setattr(geo, "se_tocan", lambda a, b, *r: medidos.append(1) or original(a, b, *r))

    assert ops._toca(SimpleNamespace(forma=placa), marco, clasificar=lambda: clasificadores) and not medidos
    assert not ops._toca(SimpleNamespace(forma=en_el_hueco), marco, clasificar=lambda: clasificadores) and medidos

    def roto():
        raise RuntimeError("clasificador roto")

    assert ops._toca(SimpleNamespace(forma=placa), marco, clasificar=roto)


def _unir_varios(monkeypatch, pasada=None, todos=False):
    """Extruir › Unir automático desde la cara de arriba de una placa YA modificada (B-453) que toca cuatro cuerpos: la
    placa (la base), dos cajas que entran en la herramienta y una apoyada encima (solo una cara). `pasada`: reemplazo de
    `geo.unir_de_una_pasada`. `todos`: los cuatro cuerpos elegidos a mano. Devuelve (volumen unido, volumen de la apoyada o None, avisos, veces que se llamó la pasada)."""
    from omnicad.restricciones.boceto import Boceto
    from omnicad.timeline.documento import Documento
    from omnicad.timeline.operaciones import OpBoceto, OpExtrusion, OpPrimitiva

    llamadas, original = [], geo.unir_de_una_pasada
    monkeypatch.setattr(geo, "unir_de_una_pasada", lambda formas: llamadas.append(1) or (pasada or original)(formas))
    doc = Documento()
    doc.agregar(OpPrimitiva(doc.nuevo_id(), forma="caja", ancho="60", largo="40", alto="4"))
    placa = next(iter(doc.estado_final.cuerpos))
    doc.agregar(OpPrimitiva(doc.nuevo_id(), forma="cilindro", radio="3", alto="10", x="15", y="20", z="-3",
                            operacion="cortar", objetivo=placa))
    doc.agregar(OpPrimitiva(doc.nuevo_id(), forma="caja", ancho="4", largo="4", alto="2", x="20", y="15", z="6"))
    apoyada = list(doc.estado_final.cuerpos)[-1]
    for x in (30, 40):
        doc.agregar(OpPrimitiva(doc.nuevo_id(), forma="caja", ancho="4", largo="4", alto="3", x=str(x), y="20", z="5"))
    boceto = Boceto()
    boceto.agregar_rectangulo((10, 10), (50, 30))
    doc.agregar(OpBoceto(doc.nuevo_id(), desplazamiento="4 mm", boceto=boceto))
    bid = doc.operaciones[-1].id
    perfiles = [OpExtrusion.referencia_perfil(p) for p in doc.estado_final.bocetos[bid].perfiles]
    resultado = doc.agregar(OpExtrusion(doc.nuevo_id(), boceto=bid, perfiles=perfiles, distancia="2 mm",
                                        operacion="unir", objetivos=list(doc.estado_final.cuerpos) if todos else []))
    cuerpos = doc.estado_final.cuerpos
    unido = cuerpos[placa]
    assert geo.es_valida(unido.forma) and len(cuerpos) == (1 if todos else 2)
    v_apoyada = None if todos else geo.volumen(cuerpos[apoyada].forma)
    return geo.volumen(unido.forma), v_apoyada, resultado.mensaje, len(llamadas)


_UNIDO = 60 * 40 * 4 - 3 ** 2 * 3.141592653589793 * 4 + 40 * 20 * 2 + 2 * 4 * 4 * 2    # cada caja entra 1 mm


def test_unir_varios_en_una_pasada_como_de_a_uno_y_la_apoyada_aparte(monkeypatch):
    """P-257: como Join de Fusion, la herramienta se une a la placa de donde nace y a las cajas que entran en ella; la
    apoyada encima queda aparte, sin aviso. B-972: con 3 cuerpos los suma en una pasada del kernel (27 de a uno: 37 s
    en «paleta lucia») y da el mismo cuerpo que de a uno."""
    from omnicad.timeline import operaciones as ops

    v_una, v_apoyada, avisos_una, pasadas = _unir_varios(monkeypatch)
    assert pasadas == 1
    monkeypatch.setattr(ops, "UNIR_DE_UNA", 99)
    v_uno, _, avisos_uno, pasadas = _unir_varios(monkeypatch)
    assert pasadas == 0
    assert v_una == pytest.approx(v_uno, rel=1e-6) and v_una == pytest.approx(_UNIDO, rel=1e-3)
    assert v_apoyada == pytest.approx(4 * 4 * 2) and avisos_una == avisos_uno and "una cara" not in avisos_una


@pytest.mark.parametrize("falla", ["pierde", "lanza"])
def test_unir_en_una_pasada_cae_a_de_a_uno(monkeypatch, falla):
    """Si la pasada pierde un cuerpo (sus vértices quedan afuera) o falla, se une de a uno con el mismo resultado."""
    def mala(formas):
        if falla == "lanza":
            raise RuntimeError("kernel roto")
        return formas[0]                                  # la base y la herramienta, sin las dos cajas

    v, _, _, pasadas = _unir_varios(monkeypatch, mala)
    assert pasadas == 1 and v == pytest.approx(_UNIDO, rel=1e-3)


def test_unir_elegidos_a_mano_en_una_pasada_como_de_a_uno(monkeypatch):
    """B-972: con los cuerpos elegidos a mano, la pasada une también la apoyada y, como de a uno, sin avisos (ni de la
    placa, que sin la base automática también comparte solo una cara)."""
    from omnicad.timeline import operaciones as ops

    volumen, _, mensaje, llamadas = _unir_varios(monkeypatch, todos=True)
    monkeypatch.setattr(ops, "UNIR_DE_UNA", 99)
    volumen_de_a_uno, _, mensaje_de_a_uno, _ = _unir_varios(monkeypatch, todos=True)
    assert llamadas == 1 and mensaje == mensaje_de_a_uno == ""
    assert abs(volumen - (_UNIDO + 32)) < 1e-3 and abs(volumen - volumen_de_a_uno) < 1e-3


@pytest.mark.parametrize("pegado", ["bien", "pierde", "lanza"])
def test_unir_varios_pega_la_base_sin_revisarla_y_cae_al_verificado(monkeypatch, pegado):
    """B-972: en la pasada, la base apoyada se une en modo pegado sin la revisión de `geo.booleano` (la unión final se
    revisa igual: 1 s de 7,8 en «paleta lucia»); si el pegado pierde volumen o falla, va por `geo.booleano`, igual."""
    kernel, booleano, uniones = geo._booleana, geo.booleano, []

    def roto(objetivo, herramienta, operacion, **kw):
        if kw.get("pegar") and pegado == "lanza":
            raise geo.ErrorGeometria("pegado imposible")
        if kw.get("pegar") and pegado == "pierde":
            return (objetivo, ()) if kw.get("con_historial") else objetivo     # la herramienta sola: perdió la base
        return kernel(objetivo, herramienta, operacion, **kw)

    monkeypatch.setattr(geo, "_booleana", roto)
    monkeypatch.setattr(geo, "booleano", lambda o, h, op, avisos=None: (op == "unir" and uniones.append(1)) or
                        booleano(o, h, op, avisos))
    v, v_apoyada, _, pasadas = _unir_varios(monkeypatch)
    assert pasadas == 1 and len(uniones) == (pegado != "bien")
    assert v == pytest.approx(_UNIDO, rel=1e-3) and v_apoyada == pytest.approx(4 * 4 * 2)


def test_unir_automatico_no_mide_la_base_ni_lo_que_solo_se_apoya(monkeypatch):
    """B-972b: con base, `_toca` mide solo los cuerpos que un plano no separa de la herramienta (las dos cajas que entran
    en ella): la base tiene un punto del perfil y la apoyada encima queda aparte igual (0,69 s de los 26 diseños de
    «paleta lucia»). Mismo resultado que antes."""
    from omnicad.timeline import operaciones as ops

    medidos, toca = [], ops._toca
    monkeypatch.setattr(ops, "_toca", lambda c, *a, **k: medidos.append(geo.volumen(c.forma)) or toca(c, *a, **k))
    v, v_apoyada, avisos, pasadas = _unir_varios(monkeypatch)
    assert medidos == pytest.approx([4 * 4 * 3] * 2)
    assert pasadas == 1 and v == pytest.approx(_UNIDO, rel=1e-3) and v_apoyada == pytest.approx(4 * 4 * 2)
    assert "una cara" not in avisos


def _unir_solo_la_base(monkeypatch, pegado="bien"):
    """Extruir › Unir automático encima de una placa YA modificada (B-453, con un agujero) que es el único cuerpo: la
    herramienta solo se apoya en un plano. Devuelve (volumen unido, cuerpos, veces que se llamó `geo.booleano`)."""
    from omnicad.restricciones.boceto import Boceto
    from omnicad.timeline.documento import Documento
    from omnicad.timeline.operaciones import OpBoceto, OpExtrusion, OpPrimitiva

    kernel, booleano, uniones = geo._booleana, geo.booleano, []

    def roto(objetivo, herramienta, operacion, **kw):
        if kw.get("pegar") and pegado == "lanza":
            raise geo.ErrorGeometria("pegado imposible")
        return kernel(objetivo, herramienta, operacion, **kw)

    monkeypatch.setattr(geo, "_booleana", roto)
    monkeypatch.setattr(geo, "booleano", lambda o, h, op, avisos=None: uniones.append(op) or booleano(o, h, op, avisos))
    doc = Documento()
    doc.agregar(OpPrimitiva(doc.nuevo_id(), forma="caja", ancho="60", largo="40", alto="4"))
    placa = next(iter(doc.estado_final.cuerpos))
    doc.agregar(OpPrimitiva(doc.nuevo_id(), forma="cilindro", radio="3", alto="10", x="15", y="20", z="-3",
                            operacion="cortar", objetivo=placa))
    boceto = Boceto()
    boceto.agregar_rectangulo((10, 10), (50, 30))
    doc.agregar(OpBoceto(doc.nuevo_id(), desplazamiento="4 mm", boceto=boceto))
    bid = doc.operaciones[-1].id
    perfiles = [OpExtrusion.referencia_perfil(p) for p in doc.estado_final.bocetos[bid].perfiles]
    uniones.clear()                                  # solo cuenta la unión de Extruir (el agujero ya usó `booleano`)
    doc.agregar(OpExtrusion(doc.nuevo_id(), boceto=bid, perfiles=perfiles, distancia="2 mm", operacion="unir"))
    cuerpos = doc.estado_final.cuerpos
    assert geo.es_valida(cuerpos[placa].forma)
    return geo.volumen(cuerpos[placa].forma), len(cuerpos), len(uniones)


_SOLO_BASE = 60 * 40 * 4 - 3 ** 2 * 3.141592653589793 * 4 + 40 * 20 * 2


@pytest.mark.parametrize("pegado", ["bien", "lanza"])
def test_unir_solo_la_base_apoyada_va_pegada_y_cae_al_verificado(monkeypatch, pegado):
    """B-972: con la placa de donde nace la herramienta como único cuerpo, Unir usa la unión pegada y sus controles sin
    pasar por `geo.booleano` (0,7 s de 8 en «paleta lucia»); si el pegado falla, va por `geo.booleano`, con el mismo cuerpo."""
    volumen, cuerpos, uniones = _unir_solo_la_base(monkeypatch, pegado)
    assert cuerpos == 1 and volumen == pytest.approx(_SOLO_BASE, rel=1e-6)
    assert uniones == (0 if pegado == "bien" else 1)
