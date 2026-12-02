"""B-593: un plano de desfase sobre XY (Redimensionar: Predeterminado) queda sin límites propios (P-219: mismo lado fijo que el origen)."""
from omnicad import api


def _llamar(sesion, herramienta, **argumentos):
    respuesta = api.llamar(sesion, herramienta, argumentos)
    assert respuesta["ok"], respuesta
    return respuesta["result"]


def test_plano_desfase_cubre_un_cuerpo_lejos_del_origen():
    sesion = api.Sesion()
    cuerpo = _llamar(sesion, "create_box", length=20, width=30, height=40, anchor="corner")["bodies_created"][0]["id"]
    _llamar(sesion, "move_body", body=cuerpo, translate=[500, -300, 0])
    plano = _llamar(sesion, "create_construction_plane", type="offset", references=["XY"], distance=20)["plane"]["id"]
    estado = sesion.doc.estado_final
    assert estado.medidas[plano]["limites"] is None                   # P-219: sin límites propios, el visor usa el lado fijo de los planos de origen, centrado en la escena
