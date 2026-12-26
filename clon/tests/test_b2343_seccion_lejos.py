# -*- coding: utf-8 -*-
"""B-2343: con la pieza lejos del origen la tríada del Análisis de sección salía fuera de la pantalla y a 45° no cortaba,
porque nacía y giraba en el origen del plano. Ahora en el centro de la cara elegida (con un plano, en el de lo que corta).
Las secciones guardadas antes (sin «pivote») no cambian."""
import numpy as np
import pytest
from test_manipuladores import app_qt  # noqa: F401  (fixture)

from omnicad import api
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import referencias as refs
from omnicad.timeline import analisis_vista as av
from omnicad.timeline import entidades as ent
from omnicad.ui import manipuladores as mp
from omnicad.ui.comando import ContextoComando, hit_desde_ref
from omnicad.ui.comandos import CATALOGO
from test_p23_navegador import ventana as ventana  # noqa: F401  (fixture)


def _llamar(sesion, nombre, **argumentos):
    r = api.llamar(sesion, nombre, argumentos)
    assert r["ok"], r
    return r["result"]


def _sesion():
    """Caja de 10³ lejos del origen y la referencia de su cara +X (centro (305, 180, 5))."""
    s = api.Sesion()
    cid = _llamar(s, "create_box", length=10, width=10, height=10, x=300, y=180)["bodies_created"][0]["id"]
    forma = s.doc.estado_final.cuerpos[cid].forma
    cara = next(f for f in refs.subformas(forma, "cara") if geo.plano_de_cara(f).normal[0] > 0.99)
    return s, refs.referencia(cid, cara, forma)


def _lleva_tapa(s, params):
    datos = av.calcular("seccion", params, s.doc.estado_final, s.doc.propiedades)
    return any(c[0] == "tris" for c in datos["capas"])


@pytest.mark.parametrize("plano,desfase", [("cara", -5), ("XY", 5), ("XZ", 0)])
def test_a_45_grados_corta_la_pieza_lejana(plano, desfase):
    s, cara = _sesion()
    medida = _llamar(s, "section_view", plane=cara if plano == "cara" else plano, offset=desfase, angle=45)["bodies"][0]
    if plano == "XZ":                       # XZ pasa a 180 mm de la pieza: sin desfase no la toca ni girado
        assert not medida["intersects"]
        return
    assert medida["intersects"] and medida["area_mm2"] == pytest.approx(100 * 2 ** 0.5, rel=1e-4)
    assert _lleva_tapa(s, s.doc.analisis["Sección1"]["params"])


def test_una_seccion_guardada_antes_no_cambia():
    s, cara = _sesion()
    viejo = {"plano": cara, "desfase_mm": -5.0, "angulo": 45.0}
    antes = ent.como_plano(ent.resolver(cara, s.doc.estado_final)).desplazado(-5.0).girado(45.0)
    datos = av.calcular("seccion", viejo, s.doc.estado_final, s.doc.propiedades)
    normal, origen = datos["cortes"][0]
    assert np.allclose(normal, antes.normal) and np.allclose(origen, antes.origen)


def test_la_triada_nace_en_la_cara_elegida(app_qt, ventana):  # noqa: F811
    s, cara = _sesion()
    ventana.set_documento(s.doc)
    hit = hit_desde_ref(cara, s.doc.estado_final)
    p = ventana.ejecutar_comando(CATALOGO["seccion"](), valores={"plano": [hit], "desfase": "-5 mm"})
    p.manipuladores.actualizar()
    triada = next(m for m in p.manipuladores.manips if isinstance(m, mp.Triada))
    assert np.allclose(triada.centro, (300, 180, 5))
    p.aceptar()
    assert np.allclose(s.doc.analisis["Sección1"]["params"]["pivote"], (305, 180, 5))


def test_editar_una_vieja_girada_no_la_mueve(app_qt, ventana):  # noqa: F811
    s, cara = _sesion()
    viejo = {"plano": cara, "desfase_mm": -5.0, "angulo": 45.0, "invertir": False, "cuerpos": [], "color_modo": "personalizado",
             "color": [0.85, 0.3, 0.25], "rayado": True}
    s.doc.agregar_analisis("seccion", viejo, "Vieja")
    ventana.set_documento(s.doc)
    comando = CATALOGO["seccion"]()
    comando.editando = "Vieja"
    ctx = ContextoComando(s.doc, ventana)
    assert comando.params(comando.desde_params(viejo, ctx), ctx) == viejo


def test_las_asas_se_pintan_despues_de_la_tapa(app_qt, ventana):  # noqa: F811
    """La tríada queda sobre la tapa: si la tapa se pinta después, la apaga hasta no verse."""
    s, cara = _sesion()
    ventana.set_documento(s.doc)
    p = ventana.ejecutar_comando(CATALOGO["seccion"](), valores={"plano": [hit_desde_ref(cara, s.doc.estado_final)],
                                                              "desfase": "-5 mm"})
    p.manipuladores.actualizar()
    ventana.visor.set_capa("analisis", None)                # como al recalcular: la tapa entra después que las asas
    ventana.visor.set_capa("analisis", [("tris", np.zeros((3, 3)), (1.0, 0.0, 0.0), 0.85)])
    nombres = [n for n, _ in ventana.visor._capas_en_orden()]
    assert nombres[0] == "analisis" and len(nombres) > 1
    p.cancelar()
