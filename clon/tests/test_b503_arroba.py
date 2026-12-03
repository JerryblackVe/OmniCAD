# -*- coding: utf-8 -*-
"""B-503 (cierre): el caso de Gerardo. Cara de desfase de 0,5 mm con Cadena tangente sobre 11 caras de la «@» en relieve,
con un ícono (anillo y punto) en la misma placa. La cadena tangente arma dos cadenas abiertas de la «@» (tiene esquinas);
la unión pegada de su banda salía inválida (+0,5) y la resta pegada no quitaba nada (−0,5: «OK» sin cambio), porque con
letras no hay volúmenes de entrada que la revisen (B-107). Ahora decide la booleana de siempre, en la ventana y aparte.
Con la Arial de Windows, al crecer chocan las dos paredes de la «U» del pie de la «a» y OCC recorta el desfase 2D de la
cadena: la banda sale de las franjas de sus aristas. Una pieza por cada fuente instalada (en la VPS, la Arial se suma
con OMNICAD_FUENTES)."""
import pytest
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.TopAbs import TopAbs_EDGE

from omnicad import api
from omnicad.nucleo import aislado, fuentes, motor
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import solidos_modificar as sm


@pytest.fixture(scope="module", params=["Arial", "Liberation Sans", "DejaVu Sans"])
def pieza(request):
    """Placa de 100 × 100 × 3 con «@tienda» de 8 mm (la pieza de E11) y el ícono (anillo r12/r9 y punto r2,5),
    los dos de 3 mm de relieve."""
    if fuentes.buscar_fuente(request.param) is None:
        pytest.skip(f"sin la fuente {request.param}")
    with motor.fijar_motor("opencascade"):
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
        tapa = min((c for c in geo.caras(forma) if geo.centro_masa(c, True)[2] > 5.9),
                   key=lambda c: geo.centro_masa(c, True)[0])                       # la de la «@»
        bordes = sm._unicos(tapa, TopAbs_EDGE)
        paredes = sorted((c for c in geo.caras(forma) if 3.1 < geo.centro_masa(c, True)[2] < 5.9
                          and any(sm._contiene(bordes, a) for a in sm._unicos(c, TopAbs_EDGE))),
                         key=lambda c: geo.centro_masa(c, True)[0])
        assert len(paredes) > 11
        yield s, forma, paredes[:11]


def _valida(forma):
    """BRepCheck entero: `geo.es_valida` da por buena una booleana revisada solo en lo que cambió."""
    return BRepCheck_Analyzer(forma).IsValid()


@pytest.mark.parametrize("d", [0.5, -0.5])
def test_once_caras_de_la_arroba_con_cadena_tangente(pieza, d, monkeypatch):
    _s, forma, caras = pieza
    cadena = sm.caras_en_cadena(forma, caras, coplanares=False)
    r = sm.desfasar_caras(forma, caras, d)
    assert _valida(r) and geo.es_valida(r)
    # el cálculo directo: la banda de la cadena, extruida y sumada o restada con la booleana de siempre
    prismas = []
    original = geo.booleano
    monkeypatch.setattr(geo, "booleano", lambda f, prisma, op, *a: prismas.append(prisma) or original(f, prisma, op, *a))
    sm._desfase_por_contorno(forma, cadena, d)
    monkeypatch.undo()
    assert prismas
    directo = forma
    for prisma in prismas:
        directo = geo.booleano(directo, prisma, "unir" if d > 0 else "cortar")
    cambio = geo.volumen_exacto(r) - geo.volumen_exacto(forma)
    assert cambio == pytest.approx(geo.volumen_exacto(directo) - geo.volumen_exacto(forma), rel=1e-4)
    assert (cambio > 0) == (d > 0)          # antes −0,5 daba «OK» con 0 mm³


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
        with motor.fijar_motor("opencascade"):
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
