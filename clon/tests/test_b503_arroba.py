# -*- coding: utf-8 -*-
"""B-503 (cierre): el caso de Gerardo. Cara de desfase de 0,5 mm con Cadena tangente sobre 11 caras de la «@» en relieve,
con un ícono (anillo y punto) en la misma placa. La cadena tangente arma dos cadenas abiertas de la «@» (tiene esquinas);
la unión pegada de su banda salía inválida (+0,5) y la resta pegada no quitaba nada (−0,5: «OK» sin cambio), porque con
letras no hay volúmenes de entrada que la revisen (B-107). Ahora decide la booleana de siempre, en la ventana y aparte.
Con la Arial de Windows, al crecer chocan las dos paredes de la «U» del pie de la «a» y OCC recorta el desfase 2D de la
cadena: la banda sale de las franjas de sus aristas. Una pieza por cada fuente instalada (en la VPS, la Arial se suma
con OMNICAD_FUENTES)."""
import numpy as np
import pytest
from OCP.BRepBuilderAPI import BRepBuilderAPI_Copy
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.ShapeFix import ShapeFix_ShapeTolerance
from OCP.TopAbs import TopAbs_COMPOUND, TopAbs_EDGE, TopAbs_FACE, TopAbs_VERTEX

from omnicad import api
from omnicad.nucleo import aislado, fuentes
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import solidos_modificar as sm
from tests.test_b986_aleta import aletas


@pytest.fixture(scope="module", params=["Arial", "Liberation Sans", "DejaVu Sans"])
def pieza(request):
    """Placa de 100 × 100 × 3 con «@tienda» de 8 mm (la pieza de E11) y el ícono (anillo r12/r9 y punto r2,5),
    los dos de 3 mm de relieve."""
    if fuentes.buscar_fuente(request.param) is None:
        pytest.skip(f"sin la fuente {request.param}")
    s = api.Sesion()
    for nombre, args in (("create_box", {"length": 100, "width": 100, "height": 3, "name": "placa"}),
                         ("create_sketch", {"plane": ">Z", "name": "T"}),
                         ("add_text", {"text": "@tienda", "x": -30, "y": -42, "height": 8, "font": request.param}),
                         ("extrude", {"sketch": "T", "profile": "text", "distance": 3, "operation": "join"}),
                         ("create_cylinder", {"radius": 12, "height": 3, "y": 8, "z": 3, "operation": "join"}),
                         ("create_cylinder", {"radius": 9, "height": 3, "y": 8, "z": 3, "operation": "cut"}),
                         ("create_cylinder", {"radius": 2.5, "height": 3, "x": 14, "y": 22, "z": 3,
                                              "operation": "join"})):
        assert api.llamar(s, nombre, args)["ok"], nombre
    forma = next(iter(s.doc.estado_final.cuerpos.values())).forma
    yield s, forma, _paredes_de_la_arroba(forma)


def _paredes_de_la_arroba(forma):
    """Las 11 paredes de más a la izquierda que tocan la tapa de la «@»."""
    tapa = min((c for c in geo.caras(forma) if geo.centro_masa(c, True)[2] > 5.9),
               key=lambda c: geo.centro_masa(c, True)[0])                       # la de la «@»
    bordes = sm._unicos(tapa, TopAbs_EDGE)
    paredes = sorted((c for c in geo.caras(forma) if 3.1 < geo.centro_masa(c, True)[2] < 5.9
                      and any(sm._contiene(bordes, a) for a in sm._unicos(c, TopAbs_EDGE))),
                     key=lambda c: geo.centro_masa(c, True)[0])
    assert len(paredes) > 11
    return paredes[:11]


def _mismo_cuerpo(a, b):
    """B-963: misma caja y mismo volumen total. Sin comparar el área: `directo` (la booleana sin tolerancia difusa) deja
    en la «@» ya desfasada una aleta de espesor cero (B-986) que suma área sin volumen; ni el cambio de volumen: la integral de dos cuerpos iguales
    armados distinto difiere hasta ~2e-3 en las extrusiones largas de una B-spline. Restarlos tarda minutos."""
    return (np.allclose(geo.caja_envolvente(a), geo.caja_envolvente(b), atol=1e-6)
            and geo.volumen_exacto(a) == pytest.approx(geo.volumen_exacto(b), rel=1e-5))


def _valida(forma):
    """BRepCheck entero, sin la memoria de `geo.es_valida` (B-962: su revisión por partes ya ve la cáscara)."""
    return BRepCheck_Analyzer(forma).IsValid()


@pytest.mark.parametrize("d", [0.5, -0.5])
def test_once_caras_de_la_arroba_con_cadena_tangente(pieza, d, monkeypatch):
    _s, forma, caras = pieza
    cadena = sm.caras_en_cadena(forma, caras, coplanares=False)
    r = sm.desfasar_caras(forma, caras, d)
    assert _valida(r) and geo.es_valida(r)
    # el cálculo directo: la banda de la cadena, extruida y sumada o restada con la booleana de siempre (B-963: sin
    # el armado sin booleana)
    monkeypatch.setattr(sm, "_sin_booleana", lambda *a: None)
    prismas = []
    original = sm._booleana_pegada
    monkeypatch.setattr(sm, "_booleana_pegada",
                        lambda f, prisma, op, **k: prismas.append(prisma) or original(f, prisma, op, **k))
    sm._desfase_por_contorno(forma, cadena, d)
    monkeypatch.undo()
    assert prismas
    directo = forma
    for prisma in prismas:
        directo = geo.booleano(directo, prisma, "unir" if d > 0 else "cortar")
    cambio = geo.volumen_exacto(r) - geo.volumen_exacto(forma)
    # B-963: armado sin booleana, la integral exacta erra ~2e-4 en las extrusiones largas de una B-spline
    assert cambio == pytest.approx(geo.volumen_exacto(directo) - geo.volumen_exacto(forma), rel=1e-3)
    assert _mismo_cuerpo(r, directo)
    assert (cambio > 0) == (d > 0)          # antes −0,5 daba «OK» con 0 mm³


@pytest.mark.parametrize("d", [0.5, -0.5])
def test_b963_sin_booleana_sobre_un_cuerpo_ya_modificado_da_lo_mismo_que_la_booleana(pieza, d, request, monkeypatch):
    """B-963 (regla de B-453): la «@» de Arial arma su banda arista por arista y se desfasa sin booleana. Sobre la placa
    ya modificada por un paso anterior (un agujero) da el mismo cuerpo que la booleana; si falla adentro, vuelve sola
    a la booleana. Con otras fuentes la banda sale de la cadena entera y decide la booleana de siempre."""
    if request.node.callspec.params["pieza"] != "Arial":
        pytest.skip("solo la «@» de Arial arma la banda arista por arista")
    _s, forma, _caras = pieza
    modificada = geo.booleano(forma, geo.cilindro(3, 3, base=(40, -40, 0)), "cortar")
    caras = _paredes_de_la_arroba(modificada)
    usado = []
    atajo = sm._sin_booleana
    monkeypatch.setattr(sm, "_sin_booleana", lambda *a: usado.append(r := atajo(*a)) or r)
    rapido = sm.desfasar_caras(modificada, caras, d)
    assert usado and usado[-1] is not None
    monkeypatch.setattr(sm, "_sin_booleana", lambda *a: None)
    booleana = sm.desfasar_caras(modificada, caras, d)
    monkeypatch.setattr(sm, "_sin_booleana", atajo)
    monkeypatch.setattr(sm, "BRepBuilderAPI_MakeSolid", lambda *a: 1 / 0)       # una falla adentro del atajo
    cae = sm.desfasar_caras(modificada, caras, d)
    for r in (rapido, booleana, cae):
        assert _valida(r)
    assert _mismo_cuerpo(rapido, booleana)
    assert geo.volumen_exacto(cae) == pytest.approx(geo.volumen_exacto(booleana), rel=1e-9)
    # las bandas se revisan juntas; si el conjunto falla, de a una: las válidas siguen y el cuerpo es el mismo
    monkeypatch.undo()
    revisar, juntas, sueltas = geo._brepcheck_estable, [], []

    def falla_junta(forma):
        if forma.ShapeType() == TopAbs_COMPOUND and not geo.solidos(forma) and len(geo.caras(forma)) > 1:
            juntas.append(forma)
            return False
        if forma.ShapeType() == TopAbs_FACE:
            sueltas.append(forma)
        return revisar(forma)
    monkeypatch.setattr(geo, "_brepcheck_estable", falla_junta)
    de_a_una = sm.desfasar_caras(modificada, caras, d)
    de_banda = geo.caras(juntas[0])[0] if juntas else None
    assert any(de_banda.IsSame(c) for c in sueltas), "las bandas no se revisaron de a una"
    assert _valida(de_a_una) and _mismo_cuerpo(de_a_una, rapido)


def test_b986_achicar_la_arroba_ya_agrandada_no_deja_aleta(pieza):
    """B-986, el caso de la fila: la «@» +0,5 y después −0,3 dejaba en una pared plana dos caras superpuestas 0,3 mm
    (con la Arial)."""
    _s, forma, paredes = pieza
    grande = sm.desfasar_caras(forma, paredes, 0.5)
    r = sm.desfasar_caras(grande, _paredes_de_la_arroba(grande), -0.3)
    assert _valida(r) and not aletas(r)


@pytest.mark.parametrize("por_arista", [False, True])
def test_b989_desfasar_no_retoca_el_cuerpo_de_entrada(pieza, por_arista, monkeypatch):
    """B-989: el análisis de tangencias apagaba la marca de revisada de sus aristas, y las booleanas 2D y el cosido le
    movían tolerancias ~1e-14: la caché de válidas (REN-15) lo daba por cambiado y lo revisaba entero de nuevo."""
    _s, forma, paredes = pieza
    if por_arista:      # como la «@» de Arial: la banda arista por arista, armada con `_sin_booleana`
        monkeypatch.setattr(sm, "_bandas_de_cadena_abierta", lambda *a, **k: None)
    assert geo.es_valida(forma)
    anotada = geo._VALIDAS[forma]
    sm.caras_en_cadena(forma, paredes, coplanares=False)
    assert geo._sin_tocar(forma, anotada)
    sm.desfasar_caras(forma, paredes, 0.5)
    assert geo._sin_tocar(forma, anotada)
    assert _valida(forma)

    def afloja(cuerpo):     # un cambio de verdad en la entrada se sigue notando
        ShapeFix_ShapeTolerance().SetTolerance(cuerpo, 1e-3, TopAbs_VERTEX)
    copia = BRepBuilderAPI_Copy(forma).Shape()
    assert geo.es_valida(copia)
    anotada = geo._VALIDAS[copia]
    geo.sin_perder_validez(afloja)(copia)
    assert not geo._sin_tocar(copia, anotada)


@pytest.mark.parametrize("d", [0.5, -0.5])
def test_b990_una_cara_curva_sin_cadena_tangente_se_desfasa_con_sus_tangentes(pieza, d):
    """B-990, como Fusion («las caras curvas tangentes de al lado se desfasan cuando es posible»): una sola pared de la
    «@» sin Cadena tangente daba «No se pudo desfasar» tras 4 s de kernel; ahora va con sus vecinas curvas tangentes
    (las planas de la cadena quedan: por eso no siempre es lo mismo que con la cadena)."""
    _s, forma, paredes = pieza
    suelta = sm.desfasar_caras(forma, paredes[:1], d, tangente=False)
    assert _valida(suelta)
    assert d * (geo.volumen_exacto(suelta) - geo.volumen_exacto(forma)) > 10       # se movió de verdad, hacia donde va


def test_aparte_da_lo_mismo_que_en_la_ventana(pieza):
    """El paso calculado en el proceso aparte (la previa y el Aceptar de la ventana) da el mismo cuerpo, sin error."""
    s, _forma, caras = pieza
    caras_api = api.llamar(s, "find_faces", {})["result"]["faces"]       # centros redondeados: la más cercana
    ids = {min(caras_api, key=lambda f: sum((a - b) ** 2 for a, b in zip(f["center"], geo.centro_masa(c, True),
                                                                          strict=True)))["id"] for c in caras}
    assert len(ids) == 11
    doc = s.doc
    aislado.cerrar_trabajador()
    try:
        assert api.llamar(s, "offset_faces", {"faces": sorted(ids), "distance": 0.5, "tangent": True})["ok"]
        op = doc.operaciones[-1]
        directo = next(iter(doc.estado_final.cuerpos.values())).forma
        doc.deshacer()
        aparte = doc.agregar(type(op)(doc.nuevo_id(), op.nombre, **op.p), aparte=True)
        assert aparte.estado == "ok", getattr(aparte, "mensaje", "")
        forma = next(iter(doc.estado_final.cuerpos.values())).forma
        assert _valida(forma)
        assert geo.volumen_exacto(forma) == pytest.approx(geo.volumen_exacto(directo), rel=1e-6)
        doc.deshacer()
    finally:
        aislado.cerrar_trabajador()
