# -*- coding: utf-8 -*-
"""B-840: el evento «previa_lista» del registro de uso y la vía rápida de `_toca` (puntos del perfil)."""
from types import SimpleNamespace

import numpy as np
import pytest
from OCP.TopAbs import TopAbs_ShapeEnum

from omnicad import registro_uso
from omnicad.nucleo import aislado, geometria as geo, render_cpu
from omnicad.restricciones.boceto import Boceto
from omnicad.timeline import calculo_aislado as ca, operaciones as ops
from omnicad.timeline.calculo_aislado import leer_previa_visual, previa_visual
from omnicad.timeline.documento import Documento
from omnicad.timeline.operaciones import OpPrimitiva
from omnicad.ui.comando import PanelComando


class _Registro:
    def __init__(self):
        self.eventos = []

    def emitir(self, tipo, datos=None, **_):
        self.eventos.append((tipo, datos))


@pytest.fixture
def registro(monkeypatch):
    r = _Registro()
    monkeypatch.setattr(registro_uso, "activo", r)
    return r


def _panel(t_pedido=100.0):
    return SimpleNamespace(comando=SimpleNamespace(CLAVE="extruir"), _t_pedido=t_pedido)


def test_previa_lista_aparte_reparte_el_tiempo_entre_etapas(registro, monkeypatch):
    monkeypatch.setattr("omnicad.ui.comando.time.time", lambda: 101.0)
    etapas = {"t_ini": 100.02, "t_fin": 100.9, "recalculo_ms": 15.0, "kernel_ms": 600.0, "malla_ms": 250.0}
    PanelComando._registrar_previa_lista(_panel(), etapas, t_recibida=100.97)
    (tipo, d), = registro.eventos
    assert tipo == "previa_lista" and d["comando"] == "extruir" and d["aparte"] is True
    assert d["total_ms"] == pytest.approx(1000, abs=1) and d["espera_ms"] == pytest.approx(20, abs=1)
    assert d["vuelta_ms"] == pytest.approx(70, abs=1) and d["ventana_ms"] == pytest.approx(30, abs=1)
    assert (d["recalculo_ms"], d["kernel_ms"], d["malla_ms"]) == (15.0, 600.0, 250.0)


def test_previa_lista_en_la_ventana_solo_trae_el_kernel(registro):
    PanelComando._registrar_previa_lista(_panel(), None, kernel_ms=12.345)
    assert registro.eventos == [("previa_lista", {"comando": "extruir", "aparte": False, "kernel_ms": 12.3})]


def test_previa_lista_sin_registro_no_hace_nada(monkeypatch):
    monkeypatch.setattr(registro_uso, "activo", None)
    PanelComando._registrar_previa_lista(_panel(), None, kernel_ms=1.0)       # no levanta


def test_previa_visual_trae_las_etapas_al_padre():
    doc = Documento()
    doc.agregar(OpPrimitiva("op1", forma="caja", ancho="20", largo="20", alto="10"))
    op = OpPrimitiva("op90", forma="caja", ancho="5", largo="5", alto="5", z="12").a_dict()
    salida = previa_visual(doc.a_dict(), op, None, 0.05, 0.5)
    estado = leer_previa_visual(salida, doc.estado_final)[0]
    e = estado._etapas
    assert 0 < e["t_ini"] <= e["t_fin"] and e["kernel_ms"] > 0 and e["malla_ms"] >= 0 and e["recalculo_ms"] >= 0


# --- vía rápida de `_toca`: un punto del perfil sobre el cuerpo lo da por tocado, sin `se_tocan` ---

@pytest.fixture
def cuerpo_ya_modificado():
    """Una placa a la que un paso anterior (una booleana) ya le sacó un agujero: no es la caja del principio."""
    placa = geo.caja(100, 100, 10)
    agujero = geo.trasladar(geo.caja(20, 20, 30), (40, 40, -10))
    return SimpleNamespace(forma=geo.booleano(placa, agujero, "cortar")), geo.trasladar(geo.caja(30, 30, 5), (0, 0, 10))


def test_toca_por_un_punto_del_perfil_sobre_un_cuerpo_ya_modificado(cuerpo_ya_modificado, monkeypatch):
    c, herramienta = cuerpo_ya_modificado
    original = geo.se_tocan

    def solo_vertices(a, b, *r, **k):             # `punto_toca` mide un vértice; el cuerpo entero no se mide
        if a.ShapeType() != TopAbs_ShapeEnum.TopAbs_VERTEX:
            pytest.fail("la vía rápida no debía medir el cuerpo entero")
        return original(a, b, *r, **k)
    monkeypatch.setattr(geo, "se_tocan", solo_vertices)
    assert ops._toca(c, herramienta, None, [(10.0, 10.0, 10.0)])         # el punto está sobre la cara de arriba


def test_toca_sin_punto_o_con_punto_lejos_mide_como_siempre(cuerpo_ya_modificado):
    c, herramienta = cuerpo_ya_modificado
    esperado = geo.se_tocan(c.forma, herramienta)
    assert esperado is True
    assert ops._toca(c, herramienta) is esperado
    assert ops._toca(c, herramienta, None, [(10.0, 10.0, 11.5)]) is esperado      # un punto en el aire no decide nada


def test_toca_si_la_via_rapida_falla_cae_al_camino_normal(cuerpo_ya_modificado, monkeypatch):
    c, herramienta = cuerpo_ya_modificado

    def roto(*a, **k):
        raise RuntimeError("falló el punto")
    monkeypatch.setattr(geo, "punto_toca", roto)
    assert ops._toca(c, herramienta, None, [(10.0, 10.0, 11.5)]) is True
    lejos = SimpleNamespace(forma=c.forma)
    assert ops._toca(lejos, geo.trasladar(geo.caja(5, 5, 5), (500, 500, 500)), None, [(10.0, 10.0, 10.0)]) is False


def test_apoyos_planos_respetan_el_agujero_y_vuelven_al_camino_normal(cuerpo_ya_modificado, monkeypatch):
    c, _ = cuerpo_ya_modificado
    apoyo = (10, 10, 10)
    assert not geo.apoyos_tocan(c.forma, [(50, 50, 10)], 1e-3)
    assert not geo.apoyos_tocan(c.forma, [(10, 10, 10.01)], 1e-3)
    assert geo.apoyos_tocan(c.forma, [(10, 10, 10.0005)], 1e-3)

    def roto(*a):
        raise RuntimeError("falló el clasificador plano")

    original = geo.punto_toca
    medidos = []

    def medir(forma, punto, tolerancia):
        medidos.append(punto)
        return original(forma, punto, tolerancia)

    monkeypatch.setattr(geo, "_dentro_de_cara", roto)
    monkeypatch.setattr(geo, "punto_toca", medir)
    assert geo.apoyos_tocan(c.forma, [apoyo], 1e-3)
    assert medidos == [apoyo]


# --- B-840: la malla del cuerpo de partida, en el rato libre del hijo; la próxima previa reusa la de sus caras intactas ---

@pytest.fixture
def hijo(monkeypatch):
    """Como en el trabajador: el documento vivo se reusa entre pedidos (fuera de él se rearma en cada uno)."""
    monkeypatch.setattr(aislado, "formas_enviadas", {})
    monkeypatch.setattr(aislado, "documento_vivo", None)
    monkeypatch.setattr(ca, "_ultima_previa", None)
    monkeypatch.setattr(ca, "_bases_por_mallar", [])
    monkeypatch.setattr(ca, "_bases_malladas", [])
    render_cpu._vaciar_cache_caras()
    doc = Documento()          # la placa ya modificada por un paso anterior: le sacó un agujero
    doc.agregar(OpPrimitiva("op1", forma="caja", ancho="100", largo="100", alto="10"))
    doc.agregar(OpPrimitiva("op2", forma="caja", ancho="20", largo="20", alto="30", x="40", y="40", z="-10",
                            operacion="cortar"))
    malladas = []
    original = render_cpu._guardar_malla_cara
    monkeypatch.setattr(render_cpu, "_guardar_malla_cara", lambda *a: (malladas.append(1), original(*a))[1])
    yield doc.a_dict(), malladas
    render_cpu._vaciar_cache_caras()


def _unir(receta, alto):
    op = OpPrimitiva("op90", forma="caja", ancho="30", largo="30", alto=alto, z="10", operacion="unir").a_dict()
    estado = leer_previa_visual(previa_visual(receta, op, None, 0.1, 0.5, True), aislado._documento(receta).estado_final)[0]
    (cid, (v, _, _)), = estado._mallas_previa.items()
    return estado.cuerpos[cid].forma, v


@pytest.mark.parametrize("falla_mapa", [False, True], ids=["mapa", "respaldo"])
def test_previa_extruye_tres_perfiles_sobre_una_base_ya_modificada(hijo, monkeypatch, falla_mapa):
    doc = aislado._documento(hijo[0])
    boceto = Boceto()
    for x in (10, 25, 40):
        boceto.agregar_circulo((x, 15), 5)
    doc.agregar(ops.OpBoceto("op3", desplazamiento="10 mm", boceto=boceto))
    perfiles = [ops.OpExtrusion.referencia_perfil(p) for p in doc.estado_final.bocetos["op3"].perfiles]
    op = ops.OpExtrusion("op90", boceto="op3", perfiles=perfiles, distancia="5 mm", operacion="unir")

    def lento(*a):
        pytest.fail("el apoyo en la cara plana no necesita medir el sólido entero")

    respaldo, conteos = [], []
    recorrer, revisar = geo._aristas_libres_y_no_manifold_por_recorrido, geo._problema_booleana

    def recorrer_aristas(forma):
        respaldo.append(forma)
        return recorrer(forma)

    def revisar_booleana(*args, revision_aristas=()):
        conteos.extend(revision_aristas)
        return revisar(*args, revision_aristas=revision_aristas)

    if falla_mapa:
        def roto(*a):
            raise RuntimeError("falló el mapa de incidencias")
        monkeypatch.setattr(geo.TopExp, "MapShapesAndUniqueAncestors_s", roto)

    monkeypatch.setattr(geo, "punto_toca", lento)
    # B-972h: la base sola apoyada en un plano va por la unión pegada (otro test); acá, el camino verificado y su revisión
    monkeypatch.setattr(ops, "_unir_de_una", lambda *a: None)
    monkeypatch.setattr(geo, "_aristas_libres_y_no_manifold_por_recorrido", recorrer_aristas)
    monkeypatch.setattr(geo, "_problema_booleana", revisar_booleana)
    # B-598: la previa de la ventana muestra solo la herramienta; la unión exacta (con su revisión de aristas) es la de Aceptar
    estado, avisos = doc.previsualizar(op, en_vivo=True)
    (cuerpo,) = estado.cuerpos.values()
    assert cuerpo.id == "op1.c1" and not avisos
    assert len(geo.solidos(cuerpo.forma)) == 1 and geo.es_valida(cuerpo.forma)
    assert geo.volumen_exacto(cuerpo.forma) == pytest.approx(96000 + 3 * np.pi * 5**3)
    assert geo._aristas_defectuosas(cuerpo.forma) == (0, 0)
    assert (0, 0) in conteos and bool(respaldo) == falla_mapa


@pytest.mark.parametrize("falla_mapa", [False, True], ids=["mapa", "respaldo"])
def test_huella_detecta_cambios_en_aristas_compartidas_de_una_base_modificada(
        cuerpo_ya_modificado, monkeypatch, falla_mapa):
    from OCP.ShapeFix import ShapeFix_ShapeTolerance

    forma = cuerpo_ya_modificado[0].forma
    aristas = list(geo._explorar(forma, geo.TopAbs_EDGE))
    assert len(list(geo._subformas_unicas(forma, geo.TopAbs_EDGE))) < len(aristas)
    assert geo.es_valida(forma) and geo.volumen_exacto(forma) == pytest.approx(96000)
    if falla_mapa:
        def roto(*a):
            raise RuntimeError("falló el mapa nativo")
        monkeypatch.setattr(geo, "_subformas_unicas", roto)
        assert geo._huella(forma) == geo._huella_topologia(forma, False, geo._explorar)
        assert geo.es_valida(forma)  # el respaldo también puede guardar la huella

    revisadas, original = [], geo._brepcheck_estable
    monkeypatch.setattr(geo, "_brepcheck_estable", lambda f: revisadas.append(f) or original(f))
    assert geo.es_valida(forma) and not revisadas
    ShapeFix_ShapeTolerance().SetTolerance(aristas[0], 0.01, geo.TopAbs_EDGE)
    assert geo.es_valida(forma)
    assert revisadas == [forma]  # un cambio de tolerancia invalida la caché


def test_huella_no_oculta_una_cascara_duplicada_en_una_base_modificada(cuerpo_ya_modificado):
    forma = geo.compuesto([cuerpo_ya_modificado[0].forma])
    assert geo.es_valida(forma)
    solido, = geo.solidos(forma)
    cascara = next(geo._explorar(solido, geo.TopAbs_SHELL))
    solido.Free(True)
    geo.BRep_Builder().Add(solido, cascara)
    assert not geo.es_valida(forma)


def test_previa_reusa_la_malla_de_la_base_ya_modificada(hijo):
    receta, malladas = hijo
    _unir(receta, "5")
    base = aislado._documento(receta).estado_final.cuerpos["op1.c1"].forma
    revisada = geo._huella(base) is not None
    ca.mallar_bases()
    assert (geo._huella(base) is not None) == revisada          # mallar no deja la base como tocada en sitio
    malladas.clear()
    forma, v = _unir(receta, "7")
    assert 0 < len(malladas) < len(geo.caras(forma))              # solo las caras que cambió la unión
    area = np.linalg.norm(np.cross(v[1::3] - v[::3], v[2::3] - v[::3]), axis=1).sum() / 2
    assert area == pytest.approx(geo.area(forma), rel=1e-3)
    assert np.allclose([v.min(0), v.max(0)], np.reshape(geo.caja_envolvente(forma), (2, 3)), atol=1e-3)


def test_previa_sin_malla_de_la_base_malla_todo_como_siempre(hijo, monkeypatch):
    receta, malladas = hijo
    _unir(receta, "5")

    def roto(*a, **k):
        raise RuntimeError("falló la malla de partida")
    with monkeypatch.context() as m, pytest.raises(RuntimeError):
        m.setattr(render_cpu, "_mallas_por_cara", roto)
        ca.mallar_bases()                     # el bucle del hijo lo traga (`aislado._trabajar`)
    malladas.clear()
    forma, _ = _unir(receta, "7")
    assert len(malladas) == len(geo.caras(forma))
