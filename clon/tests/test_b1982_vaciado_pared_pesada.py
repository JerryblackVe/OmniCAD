"""B-1982: el Vaciado de la tina círculo → ranura con condición de dirección (pared de grado 14 × 2 y 9051 × 3 polos) se
cortaba a los 90 s porque el desfase del kernel no termina con esa superficie. Ahora se vacía una copia bajada a grado 3:
los pasos nuevos van directo; lo ya guardado, solo cuando el camino de siempre falla."""
import numpy as np
import pytest
from OCP.BRep import BRep_Tool
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeVertex, BRepBuilderAPI_NurbsConvert
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.BRepTools import BRepTools
from test_solevacion_lisa import ALTO, _circulo, _ranura, _tapa

from omnicad import api
from omnicad.nucleo import aislado
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import solidos_crear as sc
from omnicad.nucleo import solidos_modificar as sm

VOLUMEN_HUECA = 24121.9     # condición en el inicio
AVISO = "Vaciado: superficie aproximada."


def _ok(sesion, nombre, **args):
    r = api.llamar(sesion, nombre, args)
    assert r["ok"], (nombre, r)
    return r


def _cuerpo(sesion):
    (c,) = sesion.doc.estado_final.cuerpos.values()
    return c.forma


def _distancias(forma, piel, lado=3):
    """Distancia a `piel` desde una grilla de puntos de cada cara de `forma`."""
    salida = []
    for cara in geo.caras(forma):
        u0, u1, v0, v1 = BRepTools.UVBounds_s(cara)
        for u in np.linspace(u0, u1, lado + 2)[1:-1]:
            for v in np.linspace(v0, v1, lado + 2)[1:-1]:
                vertice = BRepBuilderAPI_MakeVertex(BRep_Tool.Surface_s(cara).Value(float(u), float(v))).Vertex()
                if geo.se_tocan(vertice, cara, 1e-6):
                    salida.append(BRepExtrema_DistShapeShape(vertice, piel).Value())
    return salida


@pytest.mark.parametrize("extremo,volumen", [("start_condition", 24121.9),    # pared y piso; área × 1 mm ≈ 24 094
                                             ("end_condition", 31279.9)])     # área × 1 mm ≈ 31 325
def test_la_tina_con_condicion_de_direccion_se_vacia_y_lo_guardado_tambien(monkeypatch, extremo, volumen):
    s = api.Sesion()
    _ok(s, "create_sketch", plane="XY", name="Abajo")
    _ok(s, "draw_circle", radius=30)
    _ok(s, "create_construction_plane", plane="XY", offset=ALTO, name="Alto")
    _ok(s, "create_sketch", plane="Alto", name="Arriba")
    _ok(s, "draw_slot", points=[[-55, 0], [55, 0]], width=50)
    _ok(s, "loft", sketches=["Abajo", "Arriba"], **{extremo: {"type": "direction", "angle": 0}})
    maciza = _cuerpo(s)
    monkeypatch.setattr(sm, "TOPE_VACIADO", 5.0)      # el camino de siempre no termina ni en 90 s

    r = _ok(s, "shell", body="Cuerpo1", faces=">Z", thickness=1)
    hueca = _cuerpo(s)
    assert AVISO in str(r.get("avisos"))
    assert geo.es_valida(hueca) and len(geo.solidos(hueca)) == 1 and len(geo.caras(hueca)) == 5
    assert geo.volumen(hueca) == pytest.approx(volumen, rel=0.002)
    tapa = _tapa(maciza)
    distancias = _distancias(hueca, geo.compuesto([c for c in geo.caras(maciza) if not c.IsSame(tapa)]))
    dentro = [d for d in distancias if d > 0.5]
    assert dentro and len(dentro) < len(distancias)                     # hay puntos de adentro y de afuera
    assert max(d for d in distancias if d <= 0.5) < 0.001               # la cara de afuera no se movió
    assert min(dentro) == pytest.approx(1.0, abs=0.001) and max(dentro) == pytest.approx(1.0, abs=0.001)

    s.doc.operaciones[-1].p["version_vaciado"] = 2      # un archivo viejo: antes daba «se cortó por tiempo»
    monkeypatch.setattr(s.doc, "_prevuelo_corresponde", lambda **_k: False)    # el tope acortado no viaja a otro proceso
    _ok(s, "recompute_all")
    paso = s.doc.resultados[-1]
    assert paso.estado != "error" and AVISO in paso.mensaje
    assert geo.volumen(_cuerpo(s)) == pytest.approx(volumen, rel=0.002)


def test_un_cuerpo_ya_agujereado_tambien_se_vacia_en_la_previa(monkeypatch):
    tina = sc.solevar([_circulo(30, 0), _ranura(ALTO)], condicion_inicio={"tipo": "direccion", "angulo": 0, "peso": 1})
    agujereada = geo.booleano(tina, geo.cilindro(5, 4, base=(0, 0, -2)), "cortar")
    monkeypatch.setattr(aislado, "EN_PREVIA", True)     # la previa corre en el mismo proceso
    avisos = []
    hueca = sm.vaciado(agujereada, [_tapa(agujereada)], espesor_interior=1.0, rapido=True, avisos=avisos)
    assert avisos == [AVISO] and geo.es_valida(hueca) and len(geo.solidos(hueca)) == 1
    assert VOLUMEN_HUECA < geo.volumen(hueca) < VOLUMEN_HUECA + 100     # el agujero suma su pared


@pytest.mark.parametrize("rapido,llamadas", [(False, [False]), (True, [True, False])])
def test_si_un_camino_anda_no_se_ve_el_otro(monkeypatch, rapido, llamadas):
    """Lo guardado que ya salía no usa la copia aproximada; si la copia falla, va el camino de siempre sin su error."""
    caja = geo.booleano(geo.caja(40, 30, 20), geo.caja(15, 12, 30, origen=(25, 18, -5)), "cortar")    # en L
    forma = BRepBuilderAPI_NurbsConvert(caja, True).Shape()
    tapa = max(geo.caras(forma), key=lambda c: geo.centro_masa(c, superficie=True)[2])
    monkeypatch.setattr(sm, "_pared_pesada", lambda _f: True)
    real, pedidos = aislado.correr, []

    def correr(tarea, f, tope, **args):
        if tarea == "vaciado_de_cuerpo":
            pedidos.append(args["liviano"])
            if args["liviano"]:
                raise aislado.TareaAislada("falla de prueba")
        return real(tarea, f, tope, **args)

    monkeypatch.setattr(aislado, "correr", correr)
    avisos = []
    hueca = sm.vaciado(forma, [tapa], espesor_interior=2.0, rapido=rapido, avisos=avisos)
    assert pedidos == llamadas and avisos == []
    assert geo.es_valida(hueca) and 0 < geo.volumen(hueca) < geo.volumen(forma)
