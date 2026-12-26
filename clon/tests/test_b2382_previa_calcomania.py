"""B-2382: la previa que se calcula en el proceso aparte dibuja las calcomanías donde quedan al Aceptar. A la ventana no
llegaban la pose de los cuerpos ni las matrices de componente, y la imagen desaparecía, no giraba o saltaba de cara."""
import time

import numpy as np
import pytest
from PIL import Image

from omnicad import api
from omnicad.nucleo.aislado import TOPE_PREVIA, CalculoPendiente
from omnicad.timeline.calculo_aislado import leer_previa_visual, previa_visual
from omnicad.timeline.operaciones import operacion_desde_dict
from omnicad.timeline.ops_insertar import calcomanias_vigentes


@pytest.fixture
def imagen(tmp_path):
    ruta = tmp_path / "imagen.png"
    Image.new("RGBA", (80, 40), (255, 0, 0, 255)).save(ruta)
    return str(ruta)


def llamar(s, nombre, **args):
    r = api.llamar(s, nombre, args)
    assert r["ok"], r
    return r["result"]


def caja(imagen):
    """Caja 40×30×20 corrida del origen (como la del Auditor) con una calcomanía arriba y otra al costado, y un lienzo."""
    s = api.Sesion()
    llamar(s, "create_box", length=40, width=30, height=20, x=50, y=10)
    llamar(s, "set_decal", image=imagen, face=">Z", width=12, x=5, y=2, angle=20)
    llamar(s, "set_decal", image=imagen, face=">X", width=8)
    llamar(s, "insert_canvas", path=imagen, plane="XZ", width=30)
    return s, next(iter(s.doc.estado_final.cuerpos))


def aceptado_y_paso(s, herramienta, **args):
    """Lo que se ve al Aceptar y el paso tal como lo pide el panel, con el documento como estaba antes."""
    llamar(s, herramienta, **args)
    paso = s.doc.operaciones[-1].a_dict()
    visto = dict(calcomanias_vigentes(s.doc, s.doc.estado_final))
    llamar(s, "undo")
    return visto, paso


def misma_imagen(a, b, ident):
    """Misma imagen en el mismo lugar. Sobre una cara curva la cantidad de triángulos depende de la teselación que ya
    tenga la forma, así que se comparan la caja y los vértices que están en las dos mallas."""
    np.testing.assert_allclose(a["vertices"].min(0), b["vertices"].min(0), atol=0.05, err_msg=ident)
    np.testing.assert_allclose(a["vertices"].max(0), b["vertices"].max(0), atol=0.05, err_msg=ident)
    distancia = np.linalg.norm(a["vertices"][:, None] - b["vertices"][None], axis=2)
    comunes = distancia.min(axis=1) < 1e-3
    assert comunes.sum() >= 4, ident
    np.testing.assert_allclose(a["uv"][comunes], b["uv"][distancia.argmin(axis=1)[comunes]], atol=1e-3, err_msg=ident)


def se_ve_igual(visto, previa):
    assert sorted(previa) == sorted(visto)
    for ident, d in visto.items():
        e = previa[ident]
        assert e["imagen"] == d["imagen"] and e.get("cuerpo") == d.get("cuerpo"), ident
        np.testing.assert_allclose(e["plano"].origen, d["plano"].origen, atol=1e-6, err_msg=ident)
        np.testing.assert_allclose(e["plano"].normal, d["plano"].normal, atol=1e-6, err_msg=ident)
        np.testing.assert_allclose(e["plano"].u, d["plano"].u, atol=1e-6, err_msg=ident)
        if d.get("calcomania"):
            misma_imagen(e["malla"], d["malla"], ident)


def previa(s, paso, **malla):
    salida = previa_visual(s.doc.a_dict(), paso, None, None, 0.5, formas=True, **{"gruesa": True, **malla})
    estado = leer_previa_visual(salida, s.doc.estado_final)[0]
    return dict(calcomanias_vigentes(s.doc, estado))


CASOS = {
    "subir más que su alto": ("move_body", dict(translate=[0, 0, 30])),
    "girar": ("move_body", dict(rotate=[0, 0, 90])),
    "mover y girar": ("move_body", dict(translate=[30, 0, 0], rotate=[0, 0, 90])),
    "volcar": ("move_body", dict(rotate=[90, 0, 0], translate=[7, 0, 0])),
    "copiar girando": ("move_body", dict(translate=[60, 0, 0], rotate=[0, 0, 90], copy=True)),
    "apoyar": ("drop_to_plane", {}),
    "escalar": ("scale_body", dict(factor=2)),
    "simetría": ("mirror", dict(plane="XY")),
    "patrón rectangular": ("rectangular_pattern", dict(x_count=3, x_spacing="60 mm")),
    "patrón circular": ("circular_pattern", dict(count=3, axis="x")),
}


@pytest.mark.parametrize("caso", CASOS)
def test_la_previa_aparte_se_ve_como_al_aceptar(imagen, caso):
    s, cuerpo = caja(imagen)
    herramienta, args = CASOS[caso]
    args = dict(args)
    args["body" if herramienta in ("move_body", "drop_to_plane") else "bodies"] = [cuerpo]
    visto, paso = aceptado_y_paso(s, herramienta, **args)
    se_ve_igual(visto, previa(s, paso))
    ventana = s.doc.previsualizar(operacion_desde_dict(paso), None, en_vivo=True)[0]      # el mismo proceso
    se_ve_igual(visto, dict(calcomanias_vigentes(s.doc, ventana)))


def test_cara_curva(imagen):
    s = api.Sesion()
    llamar(s, "create_cylinder", radius=20, height=40)
    llamar(s, "set_decal", image=imagen, face="%CYLINDER", width=20)
    cuerpo = next(iter(s.doc.estado_final.cuerpos))
    visto, paso = aceptado_y_paso(s, "move_body", body=[cuerpo], rotate=[90, 0, 30], translate=[50, 0, 0])
    se_ve_igual(visto, previa(s, paso, gruesa=False))


def test_alinear_distribuir_y_unir_componentes(imagen):
    s, cuerpo = caja(imagen)
    llamar(s, "create_box", length=10, width=10, height=10, x=150)
    otro = [c for c in s.doc.estado_final.cuerpos if c != cuerpo][0]
    visto, paso = aceptado_y_paso(s, "distribute_bodies", bodies=[cuerpo, otro], axis="y", mode="spacing", spacing=25)
    se_ve_igual(visto, previa(s, paso))
    visto, paso = aceptado_y_paso(s, "align_bodies", bodies=[cuerpo], source=">Z", source_body=cuerpo,
                                  destination=">X", destination_body=otro)
    se_ve_igual(visto, previa(s, paso))
    llamar(s, "create_component", bodies=[cuerpo], grounded=False)
    llamar(s, "create_component", bodies=[otro], grounded=True)
    visto, paso = aceptado_y_paso(s, "create_joint", origin1=">Z", body1=cuerpo, origin2=">Z", body2=otro,
                                  joint_type="revolute", angle=30)
    se_ve_igual(visto, previa(s, paso))


def test_en_el_proceso_aparte_de_verdad(imagen):
    s, cuerpo = caja(imagen)
    visto, paso = aceptado_y_paso(s, "move_body", body=[cuerpo], rotate=[0, 0, 90])
    calculo = CalculoPendiente("previa_visual", tope=TOPE_PREVIA, datos={
        "receta": s.doc.a_dict(), "operacion": paso, "indice": None, "deflexion": None, "angular": 0.5,
        "formas": True, "gruesa": True})
    limite = time.monotonic() + 120
    while (salida := calculo.sondear()) is None:
        assert time.monotonic() < limite, "el proceso aparte no contestó"
        time.sleep(0.02)
    estado = leer_previa_visual(salida, s.doc.estado_final)[0]
    se_ve_igual(visto, dict(calcomanias_vigentes(s.doc, estado)))
    # al cancelar, la ventana vuelve al estado del documento: la imagen está donde estaba
    quieta = dict(calcomanias_vigentes(s.doc, s.doc.estado_final))
    assert not np.allclose(quieta["op3"]["plano"].normal, visto["op3"]["plano"].normal)
    np.testing.assert_allclose(quieta["op3"]["plano"].normal, [1, 0, 0], atol=1e-6)


def test_una_calcomania_que_la_ventana_no_tiene_no_rompe_el_dibujo(imagen):
    s, cuerpo = caja(imagen)
    _visto, paso = aceptado_y_paso(s, "move_body", body=[cuerpo], translate=[5, 0, 0])
    viejo = s.doc.estado_final.copia()
    llamar(s, "set_decal", image=imagen, face=">Y", width=6)      # la pega un agente con la tarjeta abierta
    salida = previa_visual(s.doc.a_dict(), paso, None, None, 0.5, formas=True)
    estado = leer_previa_visual(salida, viejo)[0]
    assert sorted(dict(calcomanias_vigentes(s.doc, estado))) == sorted(viejo.lienzos)
