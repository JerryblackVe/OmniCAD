"""B-2517: cualquier booleana sobre un cuerpo con una curva de cara dañada (no solo Combinar y Dividir)."""
import pytest
from OCP.BRep import BRep_Tool
from OCP.TopAbs import TopAbs_EDGE
from OCP.TopoDS import TopoDS
from test_b2586_combinar_dividir import VOLUMEN, X, _cono_danado, _Cuerpo, _sesion_danada, _volumenes

from omnicad import api, sdk
from omnicad.nucleo import geometria as geo
from omnicad.timeline.operaciones import Contexto, ErrorOperacion, EstadoModelo, OpOperacionBase, operacion_desde_dict


def _sanos(s):
    return all(BRep_Tool.Tolerance_s(TopoDS.Edge(e)) < 1
               for c in s.doc.estado_final.cuerpos.values() for e in geo._explorar(c.forma, TopAbs_EDGE))


def _cortar(s, cid):
    """Extruir cortando la mitad x > 0; la caja T de la sesión no se toca."""
    X(s, "create_sketch", plane="XY", name="B")
    X(s, "draw_rectangle", sketch="B", x1=0, y1=-30, x2=40, y2=30)
    return X(s, "extrude", sketch="B", distance=30, operation="cut", target=[cid])


def test_b2517_extruir_cortando_repara():
    s, cid = _sesion_danada()
    r = _cortar(s, cid)
    assert not r.get("avisos"), r
    assert _volumenes(s) == pytest.approx(VOLUMEN / 2, rel=1e-3)
    assert s.doc.operaciones[-1].reparar_curvas
    assert operacion_desde_dict(s.doc.operaciones[-1].a_dict()).reparar_curvas


def test_b2517_guardado_no_cambia_y_avisa_una_vez():
    s, cid = _sesion_danada()
    _cortar(s, cid)
    X(s, "create_sketch", plane="XY", name="C")
    X(s, "draw_circle", sketch="C", radius=1.5, center_x=-12)
    X(s, "extrude", sketch="C", distance=30, operation="cut", target=[cid])
    for op in s.doc.operaciones:
        op.reparar_curvas = False
    s.doc.olvidar_memoria()
    s.doc.recalcular()
    avisos = [r.mensaje for r in s.doc.resultados if "dañado" in (r.mensaje or "")]
    assert len(avisos) == 1, s.doc.resultados
    assert "reparar_curvas" not in s.doc.operaciones[-1].a_dict()
    assert not _sanos(s)                 # se calculó como antes


def test_b2517_paso_nuevo_no_toca_lo_ajeno():
    s, cid = _sesion_danada()
    antes = s.doc.estado_final.cuerpos[cid].forma
    r = X(s, "create_box", length=5, width=5, height=5, x=80, name="Lejos")
    assert not r.get("avisos") and s.doc.estado_final.cuerpos[cid].forma is antes


def test_b2517_un_paso_nuevo_deja_el_cuerpo_sano():
    s = api.Sesion()
    paso = OpOperacionBase.desde_cuerpos(s.doc.nuevo_id(), [_Cuerpo(_cono_danado())])
    r = s.doc.agregar(paso)
    assert r.estado == "ok" and _sanos(s), r


@pytest.mark.parametrize("nuevo", [True, False])
def test_b2517_un_paso_compuesto_guardado_se_calcula_igual(nuevo):
    """Los pasos de adentro de una herramienta compuesta (plugin) siguen la marca del paso que los contiene."""
    class Prueba(sdk.Compuesta):
        TIPO, ETIQUETA = "plugin_prueba__compuesta", "Prueba"

        def pasos(self, v, estado):
            return [{"tipo": "primitiva", "params": {"forma": "caja"}},
                    {"tipo": "combinar", "params": {"objetivo": "op1.c1", "herramientas": ["$cuerpo"], "operacion": "cortar"}}]

    estado = EstadoModelo()
    estado.nuevo_cuerpo("op1", _cono_danado(), nombre="Pieza")
    paso = Prueba("op2")
    paso.reparar_curvas = nuevo
    if nuevo:
        paso.calcular(estado, Contexto({}))
        assert geo.volumen(estado.cuerpos["op1.c1"].forma) < VOLUMEN
    else:                     # sin reparar, ese corte ya se rechazaba
        with pytest.raises(ErrorOperacion, match="imposible"):
            paso.calcular(estado, Contexto({}))
