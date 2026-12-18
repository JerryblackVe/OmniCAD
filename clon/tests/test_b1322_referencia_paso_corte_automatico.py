"""B-1322: la referencia «operacion» de un plugin toma también los cuerpos que el paso cambió, no solo los que
nombran sus parámetros: Extruir › Cortar sin cuerpo elegido (automático) no los nombra y fallaba con
«El paso opN no dejó cuerpos en este estado»."""
from omnicad import api
from omnicad.nucleo import geometria as geo
from omnicad.timeline import entidades as ent
from test_cuerpos_partidos import cuerpos, llamar, rectangulo


def _placa_y_corte(cuerpo_elegido=False):
    s = api.Sesion()
    llamar(s, "extrude", sketch=rectangulo(s, 0, -20, 100, 20), distance=10)
    cid = next(iter(cuerpos(s)))
    args = {"sketch": rectangulo(s, 40, -5, 60, 5), "distance": 10, "operation": "cut"}
    if cuerpo_elegido:
        args["target"] = cid
    llamar(s, "extrude", **args)
    return s, s.doc.operaciones[-1].id, cid


def test_b1322_corte_automatico_se_elige_como_objeto():
    s, op_id, cid = _placa_y_corte()
    e = ent.resolver({"tipo": "operacion", "id": op_id}, s.doc.estado_final)
    assert e.tipo == "operacion" and abs(geo.volumen(e.forma) - (100 * 40 * 10 - 20 * 10 * 10)) < 1    # la placa ya cortada


def test_b1322_corte_con_cuerpo_elegido_sigue_andando():
    s, op_id, cid = _placa_y_corte(cuerpo_elegido=True)
    e = ent.resolver({"tipo": "operacion", "id": op_id}, s.doc.estado_final)
    assert abs(geo.volumen(e.forma) - (100 * 40 * 10 - 20 * 10 * 10)) < 1


def test_b1322_un_cuerpo_lejano_no_entra():
    s = api.Sesion()
    llamar(s, "extrude", sketch=rectangulo(s, 0, -20, 100, 20), distance=10)
    llamar(s, "extrude", sketch=rectangulo(s, 300, -20, 400, 20), distance=10, operation="new_body")
    llamar(s, "extrude", sketch=rectangulo(s, 40, -5, 60, 5), distance=10, operation="cut", target=next(iter(cuerpos(s))))
    # el corte automático sobre dos cuerpos: solo el que toca entra en la referencia
    llamar(s, "extrude", sketch=rectangulo(s, 10, -3, 20, 3), distance=10, operation="cut")
    op_id = s.doc.operaciones[-1].id
    e = ent.resolver({"tipo": "operacion", "id": op_id}, s.doc.estado_final)
    assert len(geo.solidos(e.forma)) == 1
