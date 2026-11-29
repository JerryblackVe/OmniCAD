"""FL-24: Aceptar un paso en el proceso aparte reusa la forma que calculó la previa de ese mismo proceso (como REN-14 en la
ventana): el trabajador no vuelve a calcular el Barrido o la Solevación y les corre el análisis de autointersecciones que
la previa no hizo. Se simula el trabajador en este proceso para contar los cálculos del paso (un hijo real no se puede espiar)."""
import json
from pathlib import Path

import pytest

from omnicad import api
from omnicad.nucleo import aislado, motor
from omnicad.nucleo import geometria as geo
from omnicad.timeline import ops_solido
from omnicad.timeline.documento import Documento
from omnicad.timeline.operaciones import Operacion

REPROS = json.loads((Path(__file__).parent / "datos" / "b462_autointersecciones.json").read_text(encoding="utf-8"))


@pytest.fixture
def trabajador(monkeypatch):
    """Este proceso hace de trabajador persistente: documento vivo entre pedidos, como en `aislado._atender`."""
    for nombre, valor in (("EN_HIJO", True), ("formas_enviadas", {}), ("huellas_enviadas", {}), ("estados_enviados", []),
                          ("documento_vivo", None), ("_previa_hijo", None), ("_tras_previa", None)):
        monkeypatch.setattr(aislado, nombre, valor, raising=False)
    with motor.fijar_motor("opencascade"):
        yield


@pytest.fixture
def calculos(monkeypatch):
    hechos, original = [], Operacion.calcular
    monkeypatch.setattr(Operacion, "calcular", lambda self, *a, **k: hechos.append(self.TIPO) or original(self, *a, **k))
    return hechos


def _barrido(giro):
    """(receta del documento, cambio «agregar» del Barrido) con la receta ya aparte del paso, como la manda la ventana."""
    s = api.Sesion()
    for nombre, plano, entidad in (("Perfil", "XY", {"type": "circle", "center": [0, 0], "radius": 3}),
                                   ("Ruta", "YZ", {"type": "line", "start": [0, 0], "end": [0, 40]})):
        assert api.llamar(s, "sketch_from_spec", {"name": nombre, "plane": plano, "entities": [entidad]})["ok"]
    assert api.llamar(s, "sweep", {"sketch": "Perfil", "path_sketch": "Ruta", "twist_angle": giro})["ok"]
    paso = s.doc.operaciones[-1].a_dict()
    assert api.llamar(s, "undo", {})["ok"]
    return json.loads(json.dumps(s.doc.a_dict())), {"tipo": "agregar", "indice": s.doc.marcador, "operacion": paso}


def _volumenes(doc):
    return {cid: geo.volumen(c.forma) for cid, c in doc.estado_final.cuerpos.items()}


def test_aceptar_aparte_reusa_la_previa_sin_recalcular_el_paso(trabajador, calculos):
    receta, cambio = _barrido(40)
    aislado._prevuelo_cambio(receta, cambio, previa=True)
    calculos.clear()
    salida = aislado._prevuelo_cambio(receta, cambio, previa=False)
    assert calculos == [] and salida["errores"] == 0
    reusado = _volumenes(aislado.documento_vivo)
    completo = Documento.desde_dict(dict(receta, operaciones=receta["operaciones"] + [cambio["operacion"]],
                                         marcador=len(receta["operaciones"]) + 1))
    assert reusado and reusado == pytest.approx(_volumenes(completo), rel=1e-9)
    assert aislado.documento_vivo._memo[cambio["operacion"]["id"]]["revisado"]     # un recálculo posterior no vuelve a analizar


def test_la_previa_sirve_una_sola_vez_y_otro_paso_se_calcula_entero(trabajador, calculos):
    receta, cambio = _barrido(40)
    otro = dict(cambio, operacion=dict(cambio["operacion"], params=dict(cambio["operacion"]["params"], torsion="41.0")))
    aislado._prevuelo_cambio(receta, cambio, previa=True)
    calculos.clear()
    aislado._prevuelo_cambio(receta, otro, previa=False)      # no es el paso que mostró la previa
    assert calculos == ["barrido"]
    calculos.clear()
    aislado._prevuelo_cambio(receta, cambio, previa=False)    # y la previa ya se gastó: tampoco se reusa dos veces
    assert calculos == ["barrido"]


def test_una_solevacion_que_se_cruza_sigue_siendo_un_error_al_aceptar_aparte(trabajador, calculos, monkeypatch):
    monkeypatch.setattr(ops_solido, "PLAZO_CRUCES", 120.0)      # B-490: mide la guarda, no el reloj
    completa = REPROS["solevacion_cerrada_3_cuadrados_girados"]
    receta = json.loads(json.dumps(dict(completa, operaciones=completa["operaciones"][:-1])))
    cambio = {"tipo": "agregar", "indice": len(receta["operaciones"]), "operacion": completa["operaciones"][-1]}
    aislado._prevuelo_cambio(receta, cambio, previa=True)
    calculos.clear()
    salida = aislado._prevuelo_cambio(receta, cambio, previa=False)
    assert calculos == [] and salida["errores"] == 1       # el error sale de la revisión, sin recalcular
    paso = aislado.documento_vivo.resultados[-1]
    assert paso.estado == "error" and "La solevación se autointerseca (" in paso.mensaje, paso.mensaje


def test_aceptar_aparte_el_engrosar_recalcula(trabajador, calculos):
    s = api.Sesion()
    assert api.llamar(s, "create_surface_box", {"length": 20, "width": 20, "height": 20})["ok"]
    assert api.llamar(s, "thicken", {"faces": next(iter(s.doc.estado_final.cuerpos)), "thickness": 1})["ok"]
    paso = s.doc.operaciones[-1].a_dict()
    assert api.llamar(s, "undo", {})["ok"]
    receta = json.loads(json.dumps(s.doc.a_dict()))
    cambio = {"tipo": "agregar", "indice": s.doc.marcador, "operacion": paso}
    aislado._prevuelo_cambio(receta, cambio, previa=True)
    calculos.clear()
    aislado._prevuelo_cambio(receta, cambio, previa=False)
    assert calculos == ["engrosar"]       # su previa difiere el análisis por dentro (B-630): no hay con qué revisar


def test_con_el_trabajador_real_la_previa_y_aceptar_dan_el_mismo_cuerpo(monkeypatch):
    """Camino completo por la tubería: la previa y Aceptar van al mismo proceso aparte y el cuerpo queda igual al cálculo normal."""
    from omnicad.timeline.operaciones import operacion_desde_dict
    monkeypatch.setattr(aislado, "UMBRAL_PREVUELO_PARAMETROS", 1)
    receta, cambio = _barrido(40)
    doc = Documento.desde_dict(receta)
    op = operacion_desde_dict(cambio["operacion"])
    try:
        with motor.fijar_motor("opencascade"):
            previa, _ = doc.previsualizar(op)
            doc.agregar(op)
            assert doc.resultados[-1].estado == "ok"
            completo = Documento.desde_dict(dict(receta, operaciones=receta["operaciones"] + [cambio["operacion"]],
                                                 marcador=len(receta["operaciones"]) + 1))
            assert _volumenes(doc) == pytest.approx(_volumenes(completo), rel=1e-9)
            assert sum(geo.volumen(c.forma) for c in previa.cuerpos.values()) == pytest.approx(
                sum(_volumenes(doc).values()), rel=1e-9)
    finally:
        aislado.cerrar_trabajador()


def _editar_empalme(radio):
    """(receta, cambio «reemplazar» del empalme): el empalme corre sobre una caja ya movida y le sigue otro paso."""
    s = api.Sesion()
    for nombre, args in (("create_box", {"length": 20, "width": 20, "height": 10}), ("move_body", {"body": "op1.c1", "translate": [5, 0, 0]}),
                         ("fillet", {"edges": "|Z", "radius": 2}), ("create_box", {"length": 5, "width": 5, "height": 5})):
        assert api.llamar(s, nombre, args)["ok"], nombre
    i = 2
    op = s.doc.operaciones[i].a_dict()
    op = dict(op, params=dict(op["params"], radio=f"{radio} mm"))
    return json.loads(json.dumps(s.doc.a_dict())), {"tipo": "reemplazar", "indice": i, "operacion": op}


def test_fl26_aceptar_la_edicion_no_recalcula_el_paso_viejo(trabajador, calculos):
    receta, cambio = _editar_empalme(3)
    aislado._prevuelo_cambio(receta, cambio, previa=True)
    calculos.clear()
    salida = aislado._prevuelo_cambio(receta, cambio, previa=False)
    assert "empalme" not in calculos and salida["errores"] == 0, calculos       # antes de FL-26: empalme viejo y nuevo
    completo = Documento.desde_dict(dict(receta, operaciones=[cambio["operacion"] if o["id"] == cambio["operacion"]["id"]
                                                              else o for o in receta["operaciones"]]))
    assert _volumenes(aislado.documento_vivo) == pytest.approx(_volumenes(completo), rel=1e-9)
    otro = dict(cambio, operacion=dict(cambio["operacion"], params=dict(cambio["operacion"]["params"], radio="2.5 mm")))
    aislado._prevuelo_cambio(receta, cambio, previa=True)
    calculos.clear()
    aislado._prevuelo_cambio(receta, otro, previa=False)       # otro cambio que el de la previa: el camino de siempre
    assert "empalme" in calculos
    assert aislado.documento_vivo.a_dict()["operaciones"][2]["params"]["radio"] == "2.5 mm"
