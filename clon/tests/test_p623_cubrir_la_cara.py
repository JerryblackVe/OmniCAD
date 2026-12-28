"""P-623 «Cubrir toda la cara» y B-2377: la calcomanía tapa la cara entera, sin deformar, con medidas cortas."""
import math

import numpy as np
import pytest

pytest.importorskip("PySide6")

from test_manipuladores import _arrastrar  # noqa: E402
from test_p23_calcomania import imagen as imagen, llamar  # noqa: E402
from test_p23_navegador import ventana as ventana  # noqa: E402

from omnicad import api  # noqa: E402
from omnicad.nucleo import geometria as geo  # noqa: E402
from omnicad.nucleo import referencias as refs  # noqa: E402
from omnicad.nucleo.calcomanias import cubrir, textura  # noqa: E402
from omnicad.timeline.parametros import ESCALAR  # noqa: E402
from omnicad.ui.comando import hit_desde_ref  # noqa: E402
from omnicad.ui.comandos import CATALOGO  # noqa: E402


def _sesion(forma):
    """Una placa: rectangular, en triángulo («con punta») o un cilindro."""
    s = api.Sesion()
    if forma == "cilindro":
        llamar(s, "create_cylinder", radius=20, height=30)
        return s, None
    if forma == "plana":
        llamar(s, "create_box", length=100, width=60, height=2)
    else:
        llamar(s, "sketch_from_spec", name="S", entities=[{"type": "line", "start": a, "end": b} for a, b in (
            ([0, 0], [90, 0]), ([90, 0], [20, 70]), ([20, 70], [0, 0]))])
        llamar(s, "extrude", sketch="S", distance=2)
    return s, "+Z"


def _cubierta(dato):
    """Toda la malla de la cara cae dentro de la imagen (UV entre 0 y 1) y la toca en dos bordes opuestos."""
    uv = np.asarray(dato["malla"]["uv"])
    assert uv.min() >= -1e-6 and uv.max() <= 1 + 1e-6
    assert max(np.ptp(uv[:, 0]), np.ptp(uv[:, 1])) == pytest.approx(1, abs=0.02)


@pytest.mark.parametrize("angulo", [0, 30, -145])
def test_cubrir_tapa_todo_centrado_y_minimo(angulo):
    pts = np.array([[0, 0], [90, 0], [20, 70]], float) - 35
    ancho, dx, dy = cubrir(pts, 0.525, angulo)
    uv = textura(pts, ancho, ancho * 0.525, dx, dy, angulo)
    assert uv.min() >= -1e-6 and uv.max() <= 1 + 1e-6
    assert max(np.ptp(uv[:, 0]), np.ptp(uv[:, 1])) == pytest.approx(1, abs=0.02)
    assert (uv.min(axis=0) + uv.max(axis=0)) / 2 == pytest.approx([0.5, 0.5], abs=1e-3)


@pytest.mark.parametrize("forma", ["plana", "punta"])
@pytest.mark.parametrize("angulo", [0, 30])
def test_api_cover(forma, angulo, imagen):
    s, cara = _sesion(forma)
    r = llamar(s, "set_decal", image=str(imagen), face=cara, cover=True, angle=angulo, chain_faces=False)
    op = next(o for o in s.doc.operaciones if o.id == r["feature"]["id"])
    _cubierta(s.doc.estado_final.lienzos[op.id])
    assert op.p["escala"] == "1" and len(op.p["ancho"]) <= len("1234.56 mm")
    assert math.isfinite(float(op.p["dx"].split()[0]))
    assert not api.llamar(s, "set_decal", {"feature": op.id, "cover": True, "width": 3})["ok"]


@pytest.mark.parametrize("forma", ["plana", "punta", "cilindro"])
def test_boton_cubrir_en_la_tarjeta(forma, imagen, ventana):
    s, _ = _sesion(forma)
    ventana.set_documento(s.doc)
    cid, cuerpo = next(iter(s.doc.estado_final.cuerpos.items()))
    caras = refs.subformas(cuerpo.forma, "cara")
    if forma == "cilindro":
        cara = next(f for f in caras if geo.plano_de_cara(f) is None)
    else:
        cara = next(f for f in caras if (p := geo.plano_de_cara(f)) is not None and p.normal[2] > 0.9)
    p = ventana.ejecutar_comando(CATALOGO["calcomania"](), valores={
        "plano": [hit_desde_ref(refs.referencia(cid, cara, cuerpo.forma), s.doc.estado_final)],
        "archivo": str(imagen)})
    p.set_valores({"escala": "2.5", "angulo": "30 deg", "encadenar": False})
    pasos = len(s.doc.operaciones)
    p.widgets["cubrir"].click()
    p._calcular_previa()
    assert p.valores["escala"] == p.widgets["escala"].text() == "1.00"
    for clave in ("ancho", "alto"):
        numero = p.widgets[clave].text().removesuffix(" mm")
        assert len(numero.partition(".")[2]) <= 2
    p.aceptar()
    assert len(s.doc.operaciones) == pasos + 1            # un solo paso de deshacer
    _cubierta(list(s.doc.estado_final.lienzos.values())[-1])


@pytest.mark.parametrize("proporcion", [True, False])
def test_b2377_el_asa_cambia_anchura_y_altura(proporcion, imagen, ventana):
    s, _ = _sesion("plana")
    ident = llamar(s, "set_decal", image=str(imagen), face="+Z", width=40, scale=2)["feature"]["id"]
    ventana.set_documento(s.doc)
    ventana.visor.vista("arriba")
    ventana.editar_operacion(ident)
    p = ventana.panel
    p.set_valor("mantener_proporcion", proporcion)
    p._calcular_previa()
    p.manipuladores.actualizar()
    asa = next(m for m in p.manipuladores.manips if getattr(m, "clave", None) == "ancho")
    assert asa.en_medidas
    g = p.manipuladores
    xy, _ok = g.pantalla([asa.puntos(g)[1], asa.puntos(g)[1] + (asa.puntos(g)[1] - asa.origen)])
    _arrastrar(p.visor, *xy)
    p._calcular_previa()
    assert p.ctx.evaluar(p.valores["escala"], ESCALAR) == 1
    ancho = p.ctx.evaluar(p.valores["ancho"])
    assert ancho > 80                                     # se veía de 80 y se agrandó
    previa = p.ctx.doc.previsualizar(p.ultima_op, p.ctx.indice)[0].lienzos[p.ultima_op.id]
    assert previa["ancho"] == pytest.approx(ancho)
    assert previa["alto"] == pytest.approx(p.ctx.evaluar(p.valores["alto"]), abs=0.02)


def test_editar_y_aceptar_sin_tocar_no_cambia_la_calcomania(imagen, ventana):
    s, _ = _sesion("plana")
    ident = llamar(s, "set_decal", image=str(imagen), face="+Z", width="40.123456789 mm", x=3)["feature"]["id"]
    ventana.set_documento(s.doc)
    antes = dict(next(o for o in s.doc.operaciones if o.id == ident).p)
    ventana.editar_operacion(ident)
    ventana.panel._calcular_previa()
    ventana.panel.aceptar()
    despues = next(o for o in ventana.doc.operaciones if o.id == ident).p
    assert {k: despues[k] for k in ("ancho", "dx", "dy", "escala", "angulo")} == \
        {k: antes[k] for k in ("ancho", "dx", "dy", "escala", "angulo")}


def test_cubrir_redondea_como_en_la_imagen_aprobada():
    ancho, dx, dy = cubrir(np.array([[-187.94, -85.47], [187.94, 85.47]]), 0.525)
    assert (ancho, dx, dy) == (376, 0, 0)
    assert cubrir(np.array([[0, 0], [0.514, 0.1]]), 1.0)[0] == 0.52
