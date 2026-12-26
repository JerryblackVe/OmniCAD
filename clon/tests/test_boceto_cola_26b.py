# -*- coding: utf-8 -*-
"""Boceto 26B: B-2031, B-2032 y B-2087, probados como un usuario (ventana real y eventos simulados)."""

import pytest

import test_boceto_rep_pantalla as base
import test_boceto_reparacion as rep
from _calculo_aparte import esperar_barra
from omnicad import api
from omnicad.restricciones import Boceto, objetos
from omnicad.timeline.operaciones import OpBoceto

app_qt, ventana_del_modulo, ventana = base.app_qt, base.ventana_del_modulo, base.ventana      # las mismas fixtures


def _terminar(v):
    """Terminar el boceto y esperar el recálculo: con la máquina cargada va en otro proceso (B-2237)."""
    listo = v.modo_boceto.terminar()
    esperar_barra(v)
    return listo is True


def _abrir(v, op_id):
    v.editar_operacion(op_id)
    esperar_barra(v)


def _reabrir(v, parametros=()):
    """El boceto de `_empezar` (d1 = 40, d2 = d1/2) terminado, con esos parámetros de usuario, y reabierto."""
    lz, _abajo, _costado, d1, _d2 = rep._empezar(v)
    assert _terminar(v)
    for nombre, expresion in parametros:
        assert api.llamar(api.Sesion(v.doc), "create_parameter", {"name": nombre, "expression": expresion})["ok"]
    (op,) = [o for o in v.doc.operaciones if o.TIPO == "boceto"]
    _abrir(v, op.id)
    return v.modo_boceto.lienzo, d1, op


# ------------------------------------------------------------ B-2031: textos y objetos siguen a la cota que se edita
def _dibujo(lz, tid):
    return [(round(x, 6), round(y, 6)) for poli in lz._polilineas(lz.b.curvas[tid]) for x, y in poli]


@pytest.mark.parametrize("parametros, texto", [
    ((), "L {d1}"),
    ([("P", "d1")], "L {P}"),
    ((), "L {d2}"),                                          # d2 = d1/2: por otra cota
], ids=["la cota", "un parametro", "otra cota"])
def test_b2031_el_texto_sigue_a_la_cota_con_el_boceto_abierto(ventana, parametros, texto):
    lz, d1, op = _reabrir(ventana, parametros)
    lz.aplicar_cambio(lambda: lz.b.agregar_texto((0, 30), texto, 5.0), anclar=False)
    (tid,) = [i for i, c in lz.b.curvas.items() if c.tipo == "texto"]
    assert _terminar(ventana)
    _abrir(ventana, op.id)
    lz = ventana.modo_boceto.lienzo
    antes = _dibujo(lz, tid)
    rep._editar(lz, d1, "1111")
    abierto = _dibujo(lz, tid)
    assert abierto != antes
    assert _terminar(ventana)
    _abrir(ventana, op.id)
    assert _dibujo(ventana.modo_boceto.lienzo, tid) == abierto          # lo mismo que sale al terminar


def test_b2031_una_formula_que_deja_de_dar_no_corta_el_dibujo(ventana):
    lz, d1, _op = _reabrir(ventana)
    lz.aplicar_cambio(lambda: lz.b.agregar_texto((0, 30), "L {100 mm * 1 mm / (d1 - 25 mm)}", 5.0), anclar=False)
    (tid,) = [i for i, c in lz.b.curvas.items() if c.tipo == "texto"]
    assert _terminar(ventana)
    _abrir(ventana, ventana.doc.operaciones[-1].id)
    lz = ventana.modo_boceto.lienzo
    rep._editar(lz, d1, "25")                                # división por cero
    assert _dibujo(lz, tid)


def _ancho(b, oid):
    x0, _y0, x1, _y1 = objetos.caja(b, [oid])
    return x1 - x0


@pytest.mark.parametrize("expresion", ["d1", "P"])
def test_b2031_el_objeto_con_formula_sigue_a_la_cota_con_el_boceto_abierto(ventana, expresion):
    lz, d1, op = _reabrir(ventana, [("P", "d1")])
    nuevos = []

    def crear():
        antes = set(lz.b.curvas)
        lz.b.agregar_rectangulo((0, 40), (10, 45))
        nuevos.append(objetos.crear(lz.b, sorted(set(lz.b.curvas) - antes)))
    assert lz.aplicar_cambio(crear, anclar=False)
    (oid,) = nuevos
    lz.seleccion = [oid]
    assert lz.objetos.confirmar_campo("ancho", lz.evaluar(expresion), expresion)
    assert _ancho(lz.b, oid) == pytest.approx(40, abs=1e-6)
    rep._editar(lz, d1, "25")
    assert _ancho(lz.b, oid) == pytest.approx(25, abs=1e-6)
    assert _terminar(ventana)
    assert _ancho(ventana.doc.estado_final.bocetos[op.id].boceto, oid) == pytest.approx(25, abs=1e-6)


# ------------------------------------------------------------ B-2032: un círculo por la referencia de OTRO boceto
def _con_referencia_en_otro_boceto(v, parametro):
    """El boceto A de `_empezar` (d1 = 40) y uno B con «d8 = d1» y la referencia d9 sobre la misma línea."""
    lz, _abajo, _costado, d1, _d2 = rep._empezar(v)
    assert _terminar(v)
    a = v.doc.operaciones[-1].id
    b = Boceto()
    linea = b.agregar_linea((0, 0), (40, 0))
    for nombre, expresion, referencia in (("d8", "d1", False), ("d9", "0", True)):
        b.cotas[b.agregar_cota("distancia", [linea], expresion, referencia=referencia)].nombre = nombre
    v.doc.agregar(OpBoceto(v.doc.nuevo_id(), "B", plano="XY", boceto=b))
    if parametro:
        assert api.llamar(api.Sesion(v.doc), "create_parameter", {"name": "P", "expression": "d9"})["ok"]
    _abrir(v, a)
    return v.modo_boceto.lienzo, d1


@pytest.mark.parametrize("texto", ["d9", "d9 / 2", "P"])
def test_b2032_el_circulo_por_otro_boceto_deja_la_caja_en_rojo(ventana, texto):
    lz, d1 = _con_referencia_en_otro_boceto(ventana, texto == "P")
    boceto, pasos, dichos = lz.b.a_dict(), len(lz.historial), []
    lz.mensaje.connect(dichos.append)
    rep._editar(lz, d1, texto)
    assert lz.entrada is not None and lz.entrada.campos[0].styleSheet()          # la caja sigue, en rojo
    assert dichos[-1] == "Referencia circular con otro boceto."
    assert lz.b.a_dict() == boceto and len(lz.historial) == pasos
    lz.entrada.aceptado.emit(["50"])
    assert lz.entrada is None and _terminar(ventana)


def test_b2032_una_cota_nueva_puede_citar_esa_referencia(ventana):
    from PySide6.QtCore import QPointF
    lz, _d1 = _con_referencia_en_otro_boceto(ventana, False)
    suelta = []
    assert lz.aplicar_cambio(lambda: suelta.append(lz.b.agregar_linea((0, -30), (15, -30))), anclar=False)
    antes = set(lz.b.cotas)
    lz._abrir_cota("distancia", suelta, QPointF(500, 200))
    lz.entrada.aceptado.emit(["d9"])                        # no mueve lo que mide d9: no hay círculo
    assert lz.entrada is None and len(set(lz.b.cotas) - antes) == 1 and _terminar(ventana)


# ------------------------------------------------------------ B-2087: el mínimo de 0,001 mm, igual en la API y la caja
def _llamar(s, herramienta, **args):
    r = api.llamar(s, herramienta, args)
    assert r["ok"], r
    return r["result"]


def _sesion():
    """Un boceto «S» con un rectángulo de 40 × 20 (cuatro líneas) sin cotas."""
    s = api.Sesion()
    _llamar(s, "create_sketch", plane="XY", name="S")
    _llamar(s, "draw_rectangle", sketch="S", x1=10, y1=10, x2=50, y2=30)
    return s


def _boceto_de(s):
    (op,) = [o for o in s.doc.operaciones if o.TIPO == "boceto"]
    return s.doc.estado_final.bocetos[op.id].boceto


_CHICA = {
    "add_dimension": lambda li, v: {"type": "distance", "entities": [li[0]], "value": v},
    "draw_slot": lambda li, v: {"points": [[0, 50], [30, 50]], "width": v},
    "draw_ellipse": lambda li, v: {"major_radius": 10, "minor_radius": v, "center_x": 60},
    "create_polygon": lambda li, v: {"radius": v, "center_x": 80, "fully_constrained": True},
    "sketch_fillet": lambda li, v: {"radius": v, "entity1": li[1], "entity2": li[2]},
    "sketch_chamfer": lambda li, v: {"distance": v, "line1": li[1], "line2": li[2]},
    "offset_sketch_curves": lambda li, v: {"distance": v, "entity": li[0], "side_x": 30, "side_y": 90},
}


@pytest.mark.parametrize("caso", list(_CHICA))
def test_b2087_la_api_no_crea_medidas_que_dirian_cero(caso):
    s = _sesion()
    lineas = sorted(i for i, c in _boceto_de(s).curvas.items() if c.tipo == "linea")
    antes = _boceto_de(s).a_dict()
    r = api.llamar(s, caso, {"sketch": "S", **_CHICA[caso](lineas, 0.0005)})
    assert not r["ok"] and "0,001 mm" in r["mensaje"], r
    assert _boceto_de(s).a_dict() == antes


def test_b2087_editar_una_cota_tambien_y_el_minimo_justo_entra():
    s = _sesion()
    linea = min(i for i, c in _boceto_de(s).curvas.items() if c.tipo == "linea")
    cota = _llamar(s, "add_dimension", sketch="S", type="distance", entities=[linea], value=40)["dimension"]["id"]
    r = api.llamar(s, "edit_dimension", {"sketch": "S", "dimension": cota, "value": 0.0005})
    assert not r["ok"] and "0,001 mm" in r["mensaje"], r
    _llamar(s, "edit_dimension", sketch="S", dimension=cota, value=0.001)


def test_b2087_la_cota_3d_tambien():
    s = api.Sesion()
    _llamar(s, "create_sketch", plane="XY", name="S")
    linea = _llamar(s, "draw_line_3d", sketch="S", start=[0, 0, 0], end=[10, 0, 5])["entity"]
    r = api.llamar(s, "add_dimension_3d", {"sketch": "S", "entities": [linea], "value": 0.0005})
    assert not r["ok"] and "0,001 mm" in r["mensaje"], r


def test_b2087_un_archivo_con_una_cota_mas_chica_sigue_abriendo(tmp_path):
    b = Boceto()
    linea = b.agregar_linea((0, 0), (0.0005, 0))
    b.cotas[b.agregar_cota("distancia", [linea], "0.0005")].nombre = "d1"       # como se guardaban antes
    s = api.Sesion()
    s.doc.agregar(OpBoceto(s.doc.nuevo_id(), "S", plano="XY", boceto=b))
    _llamar(s, "save_document", path=str(tmp_path / "chica.omnicad"))
    s = api.Sesion()
    _llamar(s, "open_document", path=str(tmp_path / "chica.omnicad"))
    (op,) = s.doc.operaciones
    assert op.id in s.doc.estado_final.bocetos and [k.expresion for k in _boceto_de(s).cotas.values()] == ["0.0005"]


@pytest.mark.parametrize("herramienta, dicho", [("chaflan", "Muy chica: mínimo 0,001 mm."),
                                                ("desfase", "El desfase es muy chico: mínimo 0,001 mm.")])
def test_b2087_la_caja_del_chaflan_y_del_desfase_tambien(ventana, herramienta, dicho):
    lz = base._boceto(ventana, herramienta, lambda b: b.agregar_rectangulo((0, 0), (40, 20)))
    boceto, dichos = lz.b.a_dict(), []
    lz.mensaje.connect(dichos.append)
    base._clic(lz, 20, 0)                               # la primera línea
    if herramienta == "chaflan":
        base._clic(lz, 40, 10)
    assert lz.entrada is not None
    base._escribir(lz, "0,0005")
    base._enter(lz)
    assert dicho in dichos, dichos
    assert lz.entrada is not None and lz.b.a_dict() == boceto


def _con_cota_por_parametro():
    """«a» = 40 y una cota d1 = «a / 2» sobre el primer lado."""
    s = _sesion()
    linea = min(i for i, c in _boceto_de(s).curvas.items() if c.tipo == "linea")
    _llamar(s, "create_parameter", name="a", expression="40")
    _llamar(s, "add_dimension", sketch="S", type="distance", entities=[linea], value="a / 2")
    return s


@pytest.mark.parametrize("nombre, valor", [("d1", "0.0005"), ("a", "0.0008")], ids=["la cota", "el parametro que cita"])
def test_b2087_los_parametros_tampoco_dejan_una_cota_bajo_el_minimo(nombre, valor):
    s = _con_cota_por_parametro()
    antes = s.doc.parametros.a_lista()
    r = api.llamar(s, "set_parameter", {"name": nombre, "expression": valor})
    assert not r["ok"] and "Muy chica: mínimo 0,001 mm." in r["mensaje"], r
    assert s.doc.parametros.a_lista() == antes
    _llamar(s, "set_parameter", name=nombre, expression="10")
    assert api.llamar(s, "set_parameter", {"name": nombre, "expression": "0"}).get("avisos")     # 0: entra y avisa


def test_b2087_la_tabla_de_parametros_de_la_ventana_dice_lo_mismo(app_qt):
    from PySide6.QtCore import Qt
    from omnicad.ui.dialogo_parametros import EXPRESION, NOMBRE, DialogoParametros
    s = _con_cota_por_parametro()
    dlg = DialogoParametros(s.doc)
    dlg.arbol.findItems("d1", Qt.MatchExactly | Qt.MatchRecursive, NOMBRE)[0].setText(EXPRESION, "0.0005")
    dlg._aceptar()
    assert dlg.error.text() == "⚠ Muy chica: mínimo 0,001 mm." and s.doc.parametros.evaluar("d1") == 20


def test_b2087_una_cota_vieja_bajo_el_minimo_no_frena_a_los_demas_parametros():
    b = Boceto()
    linea = b.agregar_linea((0, 0), (0.0005, 0))
    b.cotas[b.agregar_cota("distancia", [linea], "0.0005")].nombre = "d1"
    s = api.Sesion()
    s.doc.agregar(OpBoceto(s.doc.nuevo_id(), "S", plano="XY", boceto=b))
    _llamar(s, "create_parameter", name="a", expression="40")
    _llamar(s, "set_parameter", name="a", expression="50")
    assert s.doc.parametros.evaluar("d1") == 0.0005
