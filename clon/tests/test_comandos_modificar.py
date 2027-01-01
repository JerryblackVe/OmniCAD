# -*- coding: utf-8 -*-
"""Comandos de SÓLIDO › MODIFICAR: del diálogo al timeline, con referencias que sobreviven al recálculo."""
import math
import os

import numpy as np
import pytest

from omnicad.nucleo import geometria as g
from omnicad.nucleo import referencias as refs
from omnicad.timeline.documento import Documento
from omnicad.timeline.operaciones import OpPrimitiva
from omnicad.timeline.parametros import TablaParametros


@pytest.fixture(scope="module", autouse=True)
def app_qt():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def _doc_caja(lado="20"):
    doc = Documento()
    doc.parametros.agregar("lado", f"{lado} mm")
    doc.agregar(OpPrimitiva(doc.nuevo_id(), forma="caja", ancho="lado", largo="lado", alto="lado"))
    return doc


def _cuerpo(doc, cid="op1.c1"):
    return doc.estado_final.cuerpos[cid]


def _hit_sub(doc, tipo, medio, cid="op1.c1"):
    """Selección de la arista o cara cuyo centro está en `medio`."""
    from omnicad.ui.comando import hit_desde_ref
    forma = _cuerpo(doc, cid).forma
    clave = "medio" if tipo == "arista" else "centro"
    sub = next(s for s in refs.subformas(forma, tipo) if np.allclose(refs.firma(s)[clave], medio, atol=1e-6))
    return hit_desde_ref(refs.referencia(cid, sub, forma), doc.estado_final)


def _hit(doc, ref):
    from omnicad.ui.comando import hit_desde_ref
    return hit_desde_ref(ref, doc.estado_final)


def _ejecutar(doc, clase, **valores):
    from omnicad.ui.comando import ContextoComando
    cmd = clase()
    ctx = ContextoComando(doc)
    v = {c.clave: (list(c.defecto) if isinstance(c.defecto, list) else c.defecto) for c in cmd.campos(ctx)}
    v.update(valores)
    if cmd.SIN_OP:
        cmd.aplicar(v, ctx)
        return None
    op = cmd.construir(v, ctx)
    res = doc.agregar(op)
    assert res.estado in ("ok", "aviso"), res.mensaje
    return op


def test_empalme_y_su_referencia_sigue_al_parametro():
    from omnicad.ui.comandos.modificar import Empalme
    doc = _doc_caja()
    op = _ejecutar(doc, Empalme, aristas=[_hit_sub(doc, "arista", (10, 0, 20))], radio="2 mm")
    assert op.nombre == "Empalme1"
    assert g.volumen(_cuerpo(doc).forma) == pytest.approx(8000 - (4 - math.pi) * 20)
    t = TablaParametros.desde_lista(doc.parametros.a_lista())
    t.modificar("lado", "30 mm")                      # la arista de arriba-adelante sigue ahí, más larga
    doc.aplicar_parametros(t)
    assert doc.resultado(op.id).estado == "ok"
    assert g.volumen(_cuerpo(doc).forma) == pytest.approx(27000 - (4 - math.pi) * 30)


def test_chaflan_vaciado_y_desfase_de_cara():
    from omnicad.ui.comandos.modificar import CaraDesfase, Chaflan, Vaciado
    doc = _doc_caja()
    _ejecutar(doc, Chaflan, aristas=[_hit_sub(doc, "arista", (10, 0, 20))], distancia="1 mm")
    assert g.volumen(_cuerpo(doc).forma) == pytest.approx(8000 - 0.5 * 20)
    doc = _doc_caja()
    _ejecutar(doc, Vaciado, caras=[_hit_sub(doc, "cara", (10, 10, 20))], espesor_interior="2 mm")
    assert g.volumen(_cuerpo(doc).forma) == pytest.approx(8000 - 16 * 16 * 18)
    doc = _doc_caja()
    _ejecutar(doc, CaraDesfase, caras=[_hit_sub(doc, "cara", (10, 10, 20))], distancia="5 mm")
    assert g.volumen(_cuerpo(doc).forma) == pytest.approx(8000 + 400 * 5)


def test_pulsar_tirar_decide_por_lo_elegido():
    from omnicad.ui.comandos.modificar import PulsarTirar
    doc = _doc_caja()
    op = _ejecutar(doc, PulsarTirar, objetos=[_hit_sub(doc, "cara", (10, 10, 20))], distancia="3 mm")
    assert op.TIPO == "desfase_cara" and op.nombre == "Pulsar/tirar1"          # SOL-34: el nombre es el del comando
    from omnicad.ui.comandos import comando_para
    from omnicad.ui.comandos.modificar import CaraDesfase
    assert comando_para(op) is PulsarTirar                                      # y al editarlo vuelve a abrirse él
    otro = _doc_caja()
    assert comando_para(_ejecutar(otro, CaraDesfase, caras=[_hit_sub(otro, "cara", (10, 10, 20))], distancia="1 mm")) is CaraDesfase
    op = _ejecutar(doc, PulsarTirar, objetos=[_hit_sub(doc, "arista", (10, 0, 23))], distancia="1 mm")
    assert op.TIPO == "empalme"


def test_mover_copiar_y_alinear():
    from omnicad.ui.comandos.modificar import Alinear, MoverCopiar
    doc = _doc_caja()
    cuerpo = _hit(doc, {"tipo": "cuerpo", "cuerpo": "op1.c1"})
    _ejecutar(doc, MoverCopiar, cuerpos=[cuerpo], tipo="libre", dx="30 mm", copiar=True)
    assert len(doc.estado_final.cuerpos) == 2
    (x0, _, _), _ = g.caja_envolvente(doc.estado_final.cuerpos["op2.c1"].forma)
    assert x0 == pytest.approx(30)
    _ejecutar(doc, MoverCopiar, cuerpos=[cuerpo], tipo="rotacion", eje=[_hit(doc, {"tipo": "eje", "id": "Z"})],
              angulo="90 deg")
    (x0, y0, _), (x1, y1, _) = g.caja_envolvente(_cuerpo(doc).forma)
    assert (x0, x1, y0, y1) == pytest.approx((-20, 0, 0, 20))
    # Alinear: la cara de abajo de la caja girada contra el plano a z = 50
    doc2 = _doc_caja()
    from omnicad.timeline.operaciones import OpPlano
    doc2.agregar(OpPlano(doc2.nuevo_id(), "Plano1", base="XY", distancia="50 mm"))
    _ejecutar(doc2, Alinear, cuerpos=[_hit(doc2, {"tipo": "cuerpo", "cuerpo": "op1.c1"})],
              origen=[_hit_sub(doc2, "cara", (10, 10, 20))], destino=[_hit(doc2, {"tipo": "plano", "id": "op2"})])
    (_, _, z0), (_, _, z1) = g.caja_envolvente(_cuerpo(doc2).forma)
    assert (z0, z1) == pytest.approx((50, 70))      # cara superior apoyada sobre el plano: queda del otro lado


def test_apoyar_en_plano_baja_o_sube_hasta_z_cero():
    from omnicad.ui.comandos import CATALOGO
    from omnicad.ui.comandos.modificar import ApoyarEnPlano, MoverCopiar
    assert CATALOGO["apoyar"] is ApoyarEnPlano
    doc = _doc_caja()
    cuerpo = _hit(doc, {"tipo": "cuerpo", "cuerpo": "op1.c1"})
    _ejecutar(doc, MoverCopiar, cuerpos=[cuerpo], tipo="traslacion", dz="-35 mm")
    assert g.caja_envolvente(_cuerpo(doc).forma)[0][2] == pytest.approx(-35)
    op = _ejecutar(doc, ApoyarEnPlano, cuerpos=[cuerpo])
    assert g.caja_envolvente(_cuerpo(doc).forma)[0][2] == pytest.approx(0, abs=1e-6)
    from omnicad.ui.comando import ContextoComando
    assert ApoyarEnPlano().desde_op(op, ContextoComando(doc))["cuerpos"]          # se puede editar


def test_p457_apoyar_con_plano_de_apoyo_elegido_en_la_tarjeta():
    """P-457: el campo «Plano de apoyo» lleva el plano a la operación y la caja (z 0..40) queda sobre z = 50."""
    from omnicad.timeline.operaciones import OpPlano
    from omnicad.ui.comando import ContextoComando
    from omnicad.ui.comandos.modificar import ApoyarEnPlano
    doc = _doc_caja()
    doc.agregar(OpPlano(doc.nuevo_id(), "Plano1", base="XY", distancia="50 mm"))
    assert "plano" in [c.clave for c in ApoyarEnPlano().campos(ContextoComando(doc))]
    op = _ejecutar(doc, ApoyarEnPlano, cuerpos=[_hit(doc, {"tipo": "cuerpo", "cuerpo": "op1.c1"})],
                   plano=[_hit(doc, {"tipo": "plano", "id": "op2"})])
    assert op.p["plano"]
    z0 = g.caja_envolvente(_cuerpo(doc).forma)[0][2]
    assert z0 == pytest.approx(50, abs=1e-3)
    assert ApoyarEnPlano().desde_op(op, ContextoComando(doc))["plano"]          # se puede editar


def test_dividir_cuerpo_escala_y_quitar():
    from omnicad.ui.comandos.modificar import DividirCuerpo, Escala, Quitar
    doc = _doc_caja()
    with pytest.raises(AssertionError, match="no divide"):   # el plano YZ (x = 0) no corta la caja de 0 a 20
        _ejecutar(doc, DividirCuerpo, cuerpo=[_hit(doc, {"tipo": "cuerpo", "cuerpo": "op1.c1"})],
                  herramienta=[_hit(doc, {"tipo": "plano", "id": "YZ"})])
    doc = Documento()
    doc.agregar(OpPrimitiva(doc.nuevo_id(), forma="caja", ancho="20", largo="20", alto="20", x="-10"))
    op = _ejecutar(doc, DividirCuerpo, cuerpo=[_hit(doc, {"tipo": "cuerpo", "cuerpo": "op1.c1"})],
                   herramienta=[_hit(doc, {"tipo": "plano", "id": "YZ"})])
    vols = sorted(g.volumen(c.forma) for c in doc.estado_final.cuerpos.values())
    assert vols == pytest.approx([4000, 4000]) and f"{op.id}.c1" in doc.estado_final.cuerpos
    _ejecutar(doc, Escala, entidades=[_hit(doc, {"tipo": "cuerpo", "cuerpo": "op1.c1"})], factor="2")
    assert g.volumen(_cuerpo(doc).forma) == pytest.approx(32000)
    _ejecutar(doc, Quitar, cuerpos=[_hit(doc, {"tipo": "cuerpo", "cuerpo": "op1.c1"})])
    assert list(doc.estado_final.cuerpos) == [f"{op.id}.c1"]


def test_suprimir_borra_el_paso_creador_o_quita():
    from omnicad.ui.comandos.modificar import Suprimir
    doc = _doc_caja()
    doc.agregar(OpPrimitiva(doc.nuevo_id(), forma="cilindro", radio="3", alto="40", x="50"))
    _ejecutar(doc, Suprimir, objetos=[_hit(doc, {"tipo": "cuerpo", "cuerpo": "op2.c1"})])
    assert [o.id for o in doc.operaciones] == ["op1"]           # nadie lo usaba: se borró el paso
    from omnicad.ui.comandos.modificar import Empalme
    _ejecutar(doc, Empalme, aristas=[_hit_sub(doc, "arista", (10, 0, 20))], radio="1 mm")
    _ejecutar(doc, Suprimir, objetos=[_hit(doc, {"tipo": "cuerpo", "cuerpo": "op1.c1"})])
    assert doc.operaciones[-1].TIPO == "quitar" and not doc.estado_final.cuerpos


def test_eliminar_caras_borra_la_cara_de_un_empalme():
    from omnicad.nucleo import referencias as _refs
    from omnicad.ui.comando import ContextoComando, ErrorComando, hit_desde_ref
    from omnicad.ui.comandos import comando_para
    from omnicad.ui.comandos.modificar import EliminarCaras, Empalme
    doc = _doc_caja()
    _ejecutar(doc, Empalme, aristas=[_hit_sub(doc, "arista", (20, 10, 20))], radio="3 mm")
    forma, caras_antes = _cuerpo(doc).forma, _refs.subformas(_cuerpo(doc).forma, "cara")
    cara = next(s for s in caras_antes if abs(g.area(s) - math.pi * 3 * 20 / 2) < 1e-6)   # la cara del empalme (medio cilindro)
    op = _ejecutar(doc, EliminarCaras, caras=[hit_desde_ref(_refs.referencia("op1.c1", cara, forma), doc.estado_final)])
    assert op.TIPO == "borrar_caras" and doc.operaciones[-1] is op
    assert len(_refs.subformas(_cuerpo(doc).forma, "cara")) == len(caras_antes) - 1
    assert g.volumen(_cuerpo(doc).forma) == pytest.approx(8000)                 # el empalme se curó: vuelve la caja entera
    assert comando_para(op) is EliminarCaras                   # el doble clic en el timeline abre este comando
    caras = EliminarCaras().desde_op(op, ContextoComando(doc, op=op))["caras"]
    assert [h["ref"] for h in caras] == op.p["caras"]           # reabierto, las mismas caras
    doc2 = _doc_caja()
    with pytest.raises(ErrorComando, match="Seleccioná las caras"):
        _ejecutar(doc2, EliminarCaras, caras=[])
    assert len(doc2.operaciones) == 1


def test_eliminar_operaciones_quita_el_empalme_y_se_reabre():
    from omnicad.ui.comando import ContextoComando, ErrorComando
    from omnicad.ui.comandos import comando_para
    from omnicad.ui.comandos.modificar import EliminarOperaciones, Empalme
    doc = _doc_caja()
    _ejecutar(doc, Empalme, aristas=[_hit_sub(doc, "arista", (20, 10, 20))], radio="2 mm")
    assert g.volumen(_cuerpo(doc).forma) == pytest.approx(8000 - (4 - math.pi) * 20)
    op = _ejecutar(doc, EliminarOperaciones, cuerpos=[_hit(doc, {"tipo": "cuerpo", "cuerpo": "op1.c1"})], tamano="3 mm",
              empalme=True, chaflan=False, agujero=False)
    assert op.TIPO == "eliminar_operaciones" and doc.operaciones[-1] is op
    assert g.volumen(_cuerpo(doc).forma) == pytest.approx(8000)
    assert comando_para(op) is EliminarOperaciones                # el doble clic en el timeline abre este comando
    v = EliminarOperaciones().desde_op(op, ContextoComando(doc, op=op))
    assert [h["ref"]["cuerpo"] for h in v["cuerpos"]] == ["op1.c1"]
    assert [t in op.p["tipos"] for t in ("empalme", "chaflan", "agujero")] == [True, False, False]
    doc2 = _doc_caja()
    with pytest.raises(ErrorComando, match="empalmes, chaflanes o agujeros"):
        _ejecutar(doc2, EliminarOperaciones, cuerpos=[_hit(doc2, {"tipo": "cuerpo", "cuerpo": "op1.c1"})],
                  empalme=False, chaflan=False, agujero=False)
    assert len(doc2.operaciones) == 1


def test_combinar_y_aspecto_material():
    from omnicad.ui.comandos.modificar import Aspecto, Combinar, MaterialFisico
    doc = _doc_caja()
    doc.agregar(OpPrimitiva(doc.nuevo_id(), forma="caja", ancho="20", largo="20", alto="20", x="10"))
    _ejecutar(doc, Combinar, objetivo=[_hit(doc, {"tipo": "cuerpo", "cuerpo": "op1.c1"})],
              herramientas=[_hit(doc, {"tipo": "cuerpo", "cuerpo": "op2.c1"})], operacion="unir")
    assert g.volumen(_cuerpo(doc).forma) == pytest.approx(12000)
    _ejecutar(doc, Aspecto, objetos=[_hit(doc, {"tipo": "cuerpo", "cuerpo": "op1.c1"})], hex="#ff0000")
    assert doc.propiedad("op1.c1", "apariencia") == [1.0, 0.0, 0.0]
    _ejecutar(doc, MaterialFisico, cuerpos=[_hit(doc, {"tipo": "cuerpo", "cuerpo": "op1.c1"})], material="Aluminio 6061")
    assert doc.propiedad("op1.c1", "material") == "Aluminio 6061"
    doc.deshacer()
    assert doc.propiedad("op1.c1", "material") is None
    otro = Documento.desde_dict(doc.a_dict())
    assert otro.propiedad("op1.c1", "apariencia") == [1.0, 0.0, 0.0]


def test_desmoldeo_y_dividir_cara():
    from omnicad.ui.comandos.modificar import Desmoldeo, DividirCara
    doc = _doc_caja()
    _ejecutar(doc, Desmoldeo, plano=[_hit_sub(doc, "cara", (10, 10, 0))], caras=[_hit_sub(doc, "cara", (10, 0, 10))],
              angulo="5 deg")
    assert g.volumen(_cuerpo(doc).forma) == pytest.approx(8000 - 0.5 * 20 * 20 * 20 * math.tan(math.radians(5)),
                                                          rel=1e-4)
    doc = Documento()
    doc.agregar(OpPrimitiva(doc.nuevo_id(), forma="caja", ancho="20", largo="20", alto="20", x="-10"))
    _ejecutar(doc, DividirCara, caras=[_hit_sub(doc, "cara", (0, 10, 20))],
              herramienta=[_hit(doc, {"tipo": "plano", "id": "YZ"})])
    assert len(refs.subformas(_cuerpo(doc).forma, "cara")) == 7     # la cara de arriba quedó partida en dos


def test_mover_gira_una_malla_alrededor_de_su_centro():
    """El pivote por defecto de Mover usaba geo.caja_envolvente también sobre mallas (y fallaba con un cuerpo vacío):
    ahora una malla girada 90° alrededor de Z queda con su centro en el mismo lugar."""
    from omnicad.timeline.ops_malla import OpTeselar
    from omnicad.timeline.ops_modificar import OpMover
    doc = Documento()
    doc.agregar(OpPrimitiva(doc.nuevo_id(), "Caja", forma="caja", ancho="10 mm", largo="20 mm", alto="5 mm",
                            x="30 mm"))
    doc.agregar(OpTeselar(doc.nuevo_id(), cuerpos=["op1.c1"], mantener=False))
    malla = next(iter(doc.estado_final.cuerpos.values()))
    (a0, b0) = malla.forma.caja()
    doc.agregar(OpMover(doc.nuevo_id(), cuerpos=[malla.id], rz="90 deg"))
    assert [r.estado for r in doc.resultados] == ["ok"] * 3, [r.mensaje for r in doc.resultados]
    (a1, b1) = doc.estado_final.cuerpos[malla.id].forma.caja()
    assert np.allclose((np.array(a0) + b0) / 2, (np.array(a1) + b1) / 2, atol=1e-6)
    assert np.allclose(np.array(b1) - a1, (np.array(b0) - a0)[[1, 0, 2]], atol=1e-6)   # ancho y largo cambiados


def test_empalme_con_dos_conjuntos_en_el_dialogo_se_edita_y_se_quita():
    from omnicad.ui.comando import ContextoComando
    from omnicad.ui.comandos.modificar import Empalme
    doc = _doc_caja()
    a, b = _hit_sub(doc, "arista", (10, 0, 20)), _hit_sub(doc, "arista", (10, 20, 20))
    op = _ejecutar(doc, Empalme, aristas=[a], radio="2 mm",
                   _conjuntos=[{"aristas": [b], "radio": "3 mm"}], _conj_sel=0)
    assert len(op.p["conjuntos"]) == 1 and op.p["conjuntos"][0]["radio"] == "3 mm"
    quitado = (4 - math.pi) * 20 + (9 - 9 * math.pi / 4) * 20
    assert g.volumen(_cuerpo(doc).forma) == pytest.approx(8000 - quitado)
    cmd, ctx = Empalme(), ContextoComando(doc, op=op)
    v = cmd.desde_op(op, ctx)
    assert v["_conjuntos"][0]["radio"] == "3 mm" and len(v["_conjuntos"][0]["aristas"]) == 1   # ida y vuelta
    v["_conj_editor"] = True                                                   # el editor se cargó: manda sobre la fila
    v["c_aristas"] = v["_conjuntos"][0]["aristas"]
    v["c_radio"] = "1 mm"
    assert cmd.construir(v, ctx).p["conjuntos"][0]["radio"] == "1 mm"
    v["_conjuntos"] = []                                                       # sin filas no hay conjuntos
    assert cmd.construir(v, ctx).p["conjuntos"] == []
    d = cmd.desde_op(op, ctx)                       # reabrir de nuevo: la fila vuelve del paso
    with pytest.raises(Exception, match="no es válida|inválid|expresión|Expresión|evaluar"):
        cmd.construir(dict(d, _conj_editor=True, c_aristas=d["_conjuntos"][0]["aristas"],
                           c_radio="2 xx"), ctx)                                # el radio se valida


def test_empalme_del_dialogo_conserva_lo_que_la_api_puso_en_el_conjunto():
    from omnicad.ui.comando import ContextoComando
    from omnicad.ui.comandos.modificar import Empalme
    from omnicad import api
    doc = _doc_caja()
    s = api.Sesion(doc)
    r = api.llamar(s, "fillet", dict(edges="nearest:[10,0,20]", radius=2, tangent_chain=False,
                                     sets=[dict(edges="nearest:[10,20,20]", radius=3, radius_type="asymmetric", radius2=2)]))
    assert r["ok"], r
    op = doc.operaciones[-1]
    cmd, ctx = Empalme(), ContextoComando(doc, op=op)
    nueva = cmd.construir(cmd.desde_op(op, ctx), ctx)
    assert nueva.p["conjuntos"][0]["tipo_radio"] == "asimetrico"               # el combo no lo muestra, pero no se pisa
    assert nueva.p["conjuntos"][0]["radio2"] == "2.0"                         # no vuelve a 1 mm


@pytest.mark.parametrize(("voltear", "girar"), [(False, False), (True, False), (False, True)],
                         ids=["normal", "voltear", "girar_90"])
def test_alinear_tapa_con_agujero_en_ventana(app_qt, tmp_path, voltear, girar):
    from PySide6.QtCore import QSettings, Qt
    from PySide6.QtTest import QTest
    from omnicad.ui.preferencias import Preferencias
    from omnicad.ui.ventana import VentanaPrincipal

    doc = Documento()
    for params in (dict(radio="4", alto="12", x="40", y="7", z="-8", plano={"tipo": "plano", "id": "XZ"}),
                   dict(radio="30", alto="16", x="6", y="-3", z="2"),
                   dict(radio="25.35", alto="20", x="6", y="-3", z="2", operacion="cortar", objetivo="op2.c1")):
        resultado = doc.agregar(OpPrimitiva(doc.nuevo_id(), forma="cilindro", **params))
        assert resultado.estado == "ok", resultado.mensaje

    tapa = _hit_sub(doc, "cara", (40, 8, 7))
    assert refs.firma_cara(tapa["forma"])["normal"] == pytest.approx((0, 1, 0))
    portador = _cuerpo(doc, "op2.c1").forma
    agujero = next(c for c in refs.subformas(portador, "cara") if refs.firma_cara(c).get("radio") == 25.35)
    destino = _hit(doc, refs.referencia("op2.c1", agujero, portador))
    # La costura marca el giro de un cilindro, que por fuera se ve igual a 0° y a 90°.
    [(x, _, z)] = [refs.punto_de_vertice(v) for v in refs.subformas(tapa["forma"], "vertice")]
    dx, dz = x - 40, z - 7

    ajustes = QSettings(str(tmp_path / "preferencias.ini"), QSettings.IniFormat)
    ventana = VentanaPrincipal(prefs=Preferencias(ajustes))
    try:
        ventana.set_documento(doc)
        ventana.resize(1280, 720)
        ventana.show()
        app_qt.processEvents()
        ventana.acciones["alinear"].trigger()
        panel = ventana.panel
        assert panel.activa.clave == "origen"
        ventana.visor.entidad_elegida.emit(tapa)
        assert panel.activa.clave == "destino"
        ventana.visor.entidad_elegida.emit(destino)
        if voltear:
            panel.widgets["voltear"].click()
        if girar:
            QTest.keyClick(panel.widgets["angulo"], Qt.Key_Down)
        QTest.mouseClick(panel.boton_ok, Qt.LeftButton)
        assert ventana.panel is None, panel.mensaje.text()
        assert doc.operaciones[-1].TIPO == "alinear"
        assert doc.operaciones[-1].p["voltear"] == voltear
        assert doc.operaciones[-1].p["angulo"] == (90 if girar else 0)

        cilindro = _cuerpo(doc).forma
        assert g.es_valida(cilindro)
        z_min, z_max = (2, 14) if voltear else (-10, 2)
        assert np.asarray(g.caja_envolvente(cilindro)) == pytest.approx(np.array([[2, -7, z_min], [10, 1, z_max]]))
        esperado_x, esperado_y = (dz, dx) if girar else (dx, dz if voltear else -dz)
        vertices = [refs.punto_de_vertice(v) for v in refs.subformas(cilindro, "vertice")]
        assert next(v for v in vertices if v[2] == pytest.approx(2)) == pytest.approx(
            (6 + esperado_x, -3 + esperado_y, 2))
        assert g.volumen(_cuerpo(doc, "op2.c1").forma) == pytest.approx(g.volumen(portador))
    finally:
        if ventana.panel is not None:
            ventana.panel.cancelar()
        doc.modificado = False
        ventana.close()
        ventana.deleteLater()
        app_qt.processEvents()


@pytest.mark.parametrize("angulo", [0, 90, 45, 22.5, -30])
def test_alinear_reabierto_y_aceptado_sin_tocar_conserva_el_angulo(angulo):
    """Un Alinear hecho por la API con cualquier ángulo no se pisa al reabrirlo (Girar solo ofrecía 0/90/180/270)."""
    from omnicad.ui.comando import ContextoComando
    from omnicad.ui.comandos.modificar import Alinear
    from omnicad.timeline.operaciones import OpPlano
    doc = _doc_caja()
    doc.agregar(OpPlano(doc.nuevo_id(), "Plano1", base="XY", distancia="50 mm"))
    op = _ejecutar(doc, Alinear, cuerpos=[_hit(doc, {"tipo": "cuerpo", "cuerpo": "op1.c1"})],
                   origen=[_hit_sub(doc, "cara", (10, 10, 20))], destino=[_hit(doc, {"tipo": "plano", "id": "op2"})])
    op.p["angulo"] = angulo                                   # como lo deja align_bodies angle=...
    ctx, cmd = ContextoComando(doc, op=op), Alinear()
    campo = next(c for c in cmd.campos(ctx) if c.clave == "angulo")
    v = cmd.desde_op(op, ctx)
    assert v["angulo"] in campo.opciones                       # el combo puede mostrar el valor del paso
    assert cmd.construir({c.clave: c.defecto for c in cmd.campos(ctx)} | v, ctx).p["angulo"] == angulo
    from omnicad.ui.comando import PanelComando
    from omnicad.ui.visor3d import Visor3D
    visor = Visor3D()
    visor.set_modelo(doc.estado_en(ctx.indice))
    panel = PanelComando(cmd, ctx, visor, v)                    # el panel real: lo que se ve en el combo al hacer doble clic
    assert panel.widgets["angulo"].currentData() == v["angulo"] and panel.valores["angulo"] == v["angulo"]
    assert cmd.construir(panel.valores_visibles(), ctx).p["angulo"] == angulo


def test_sol40_alinear_mueve_todos_los_cuerpos_del_componente():
    from omnicad import api
    from omnicad.ui.comando import ContextoComando
    from omnicad.ui.comandos.modificar import Alinear
    doc = _doc_caja()
    sesion = api.Sesion(doc)
    segundo = api.llamar(sesion, "create_box", {"length": 20, "width": 20, "height": 20, "x": 60})
    assert segundo["ok"], segundo
    cid = segundo["result"]["bodies_created"][0]["id"]
    r = api.llamar(sesion, "create_component", {"name": "Pieza", "bodies": ["op1.c1", cid]})
    assert r["ok"], r
    campo = next(c for c in Alinear().campos(ContextoComando(doc)) if c.clave == "objeto")
    assert "componentes" in campo.opciones
    antes = g.caja_envolvente(_cuerpo(doc, cid).forma)
    op = _ejecutar(doc, Alinear, centrar=True, objeto="componentes", origen=[_hit_sub(doc, "cara", (10, 10, 20))],
                   destino=[_hit(doc, {"tipo": "plano", "id": "XY"})])
    assert set(op.p["cuerpos"]) == {"op1.c1", cid}
    comp = r["result"]["feature"]["id"]
    assert op.p["componentes"] == [comp]
    matriz = np.array([[-1, 0, 0, 10], [0, 1, 0, -10], [0, 0, -1, 20], [0, 0, 0, 1]])
    assert np.asarray(doc.estado_final.componentes[comp]["matriz"]) == pytest.approx(matriz)
    assert g.es_valida(_cuerpo(doc, cid).forma)
    assert g.caja_envolvente(_cuerpo(doc, cid).forma) != antes
    assert np.asarray(g.caja_envolvente(_cuerpo(doc, cid).forma)) == pytest.approx(np.array([[-60, -20, 0], [-40, 0, 20]]))
    ctx, cmd = ContextoComando(doc, op=op), Alinear()
    valores = cmd.desde_op(op, ctx)
    assert valores["objeto"] == "componentes"
    from omnicad.ui.comando import PanelComando
    from omnicad.ui.visor3d import Visor3D
    visor = Visor3D()
    visor.set_modelo(ctx.estado)
    panel = PanelComando(cmd, ctx, visor, valores)
    try:
        assert panel.widgets["objeto"].currentData() == "componentes"
        nueva = cmd.construir(panel.valores_visibles(), ctx)
        assert nueva.p["componentes"] == [comp]
        assert doc.reemplazar(op.id, nueva).estado == "ok"
        assert np.asarray(doc.estado_final.componentes[comp]["matriz"]) == pytest.approx(matriz)
        assert g.volumen(_cuerpo(doc, cid).forma) == pytest.approx(8000)
    finally:
        panel.cancelar()


@pytest.mark.parametrize("caso", ["sin_otros", "con_otros", "receta_anterior"])
def test_sol40_editar_desde_cambia_de_componente(caso):
    from omnicad.timeline.ops_ensamblar import OpComponente
    from omnicad.ui.comando import ContextoComando
    from omnicad.ui.comandos.modificar import Alinear
    doc = _doc_caja()
    for x in (30, 60, 90, 120):
        doc.agregar(OpPrimitiva(doc.nuevo_id(), x=str(x)))
    a, b, c = [OpComponente(doc.nuevo_id(), nombre, cuerpos=cuerpos) for nombre, cuerpos in (
        ("Pieza A", ["op1.c1", "op2.c1"]), ("Pieza B", ["op3.c1"]), ("Pieza C", ["op4.c1", "op5.c1"]))]
    for comp in (a, b, c):
        assert doc.agregar(comp).estado == "ok"
    desde_b = _hit_sub(doc, "cara", (70, 10, 20), "op3.c1")
    extras = [] if caso == "sin_otros" else [_hit(doc, {"tipo": "cuerpo", "cuerpo": "op5.c1"})]
    _ejecutar(doc, Alinear, centrar=True, objeto="componentes", cuerpos=extras, origen=[_hit_sub(doc, "cara", (10, 10, 20))],
              destino=[_hit(doc, {"tipo": "plano", "id": "XY"})])
    receta = doc.a_dict()
    if caso == "receta_anterior":
        receta["operaciones"][-1]["params"].pop("otros_cuerpos", None)
    doc = Documento.desde_dict(receta)
    op = doc.operaciones[-1]
    ctx, cmd = ContextoComando(doc, op=op), Alinear()
    valores = cmd.desde_op(op, ctx)
    valores["origen"] = [desde_b]
    nueva = cmd.construir(valores, ctx)
    assert nueva.p["componentes"] == ([b.id, c.id] if extras else [b.id])
    esperados = {"sin_otros": [], "con_otros": ["op5.c1"], "receta_anterior": ["op4.c1"]}
    assert [h["ref"]["cuerpo"] for h in valores["cuerpos"]] == esperados[caso]
    assert doc.reemplazar(op.id, nueva).estado == "ok"
    assert np.asarray(doc.estado_final.componentes[a.id]["matriz"]) == pytest.approx(np.eye(4))
    matriz = np.array([[-1, 0, 0, 70], [0, 1, 0, -10], [0, 0, -1, 20], [0, 0, 0, 1]])
    assert np.asarray(doc.estado_final.componentes[b.id]["matriz"]) == pytest.approx(matriz)


@pytest.mark.parametrize("objeto", ["cuerpos", "componentes"])
@pytest.mark.parametrize("copiar", [False, True])
def test_sol40_pose_copia_y_modo_sobreviven_a_guardar(objeto, copiar):
    from omnicad import api
    from omnicad.timeline.ops_ensamblar import OpComponente
    from omnicad.ui.comando import ContextoComando
    from omnicad.ui.comandos.modificar import Alinear
    doc = _doc_caja()
    comp = OpComponente(doc.nuevo_id(), "Pieza", cuerpos=["op1.c1"])
    doc.agregar(comp)
    op = _ejecutar(doc, Alinear, centrar=True, objeto=objeto, copiar=copiar,
                   origen=[_hit_sub(doc, "cara", (10, 10, 20))],
                   destino=[_hit(doc, {"tipo": "plano", "id": "XY"})])
    sesion = api.Sesion()
    resultado = api.llamar(sesion, "apply_recipe", {"recipe": doc.a_dict(), "mode": "replace"})
    assert resultado["ok"], resultado
    estado = sesion.doc.estado_final
    esperado = np.array([[-1, 0, 0, 10], [0, 1, 0, -10], [0, 0, -1, 20], [0, 0, 0, 1]])
    assert np.asarray(estado.componentes[comp.id]["matriz"]) == pytest.approx(
        esperado if objeto == "componentes" and not copiar else np.eye(4))
    movido = next(c for c in estado.cuerpos.values() if c.op_id == op.id) if copiar else estado.cuerpo("op1.c1")
    assert np.asarray(g.caja_envolvente(movido.forma)) == pytest.approx(np.array([[-10, -10, 0], [10, 10, 20]]))
    assert g.es_valida(movido.forma) and g.volumen(movido.forma) == pytest.approx(8000)
    if copiar:
        assert np.asarray(g.caja_envolvente(estado.cuerpo("op1.c1").forma)) == pytest.approx(
            np.array([[0, 0, 0], [20, 20, 20]]))
        if objeto == "componentes":
            assert movido.componente != comp.id
            assert np.asarray(estado.componentes[movido.componente]["matriz"]) == pytest.approx(esperado)
    guardada = sesion.doc.operaciones[-1]
    cmd, ctx = Alinear(), ContextoComando(sesion.doc, op=guardada)
    assert cmd.desde_op(guardada, ctx)["objeto"] == objeto


def test_sol39_mover_componente_actualiza_cuerpos_y_pose():
    from omnicad.timeline.ops_ensamblar import OpComponente
    from omnicad.ui.comandos.modificar import MoverCopiar
    doc = _doc_caja()
    doc.agregar(OpPrimitiva(doc.nuevo_id(), forma="caja", ancho="10", largo="10", alto="10"))
    comp = OpComponente(doc.nuevo_id(), "Pieza", cuerpos=["op1.c1", "op2.c1"])
    doc.agregar(comp)
    op = _ejecutar(doc, MoverCopiar, objeto="componentes", tipo="traslacion", dx="30 mm",
                   cuerpos=[_hit(doc, {"tipo": "cuerpo", "cuerpo": "op1.c1"})])
    assert op.p["componentes"] == [comp.id]
    assert doc.estado_final.componentes[comp.id]["matriz"][0][3] == pytest.approx(30)
    for cid in ("op1.c1", "op2.c1"):
        assert g.caja_envolvente(_cuerpo(doc, cid).forma)[0][0] == pytest.approx(30)


def test_p458_mover_con_marco_alinea_triada_y_guarda_marco():
    """P-458: «Alinear a» (plano YZ, normal +X): la tríada toma esos ejes y la distancia Z del marco mueve en X."""
    import numpy as np

    from omnicad.timeline.operaciones import OpPlano
    from omnicad.ui.comando import ContextoComando
    from omnicad.ui.comandos.modificar import MoverCopiar
    doc = _doc_caja()
    doc.agregar(OpPlano(doc.nuevo_id(), "Plano1", base="YZ", distancia="0 mm"))
    assert "marco" in [c.clave for c in MoverCopiar().campos(ContextoComando(doc))]
    v = {"tipo": "libre", "objeto": "cuerpos", "dx": "0 mm", "dy": "0 mm", "dz": "7 mm", "rx": "0 deg", "ry": "0 deg",
         "rz": "0 deg", "cuerpos": [_hit(doc, {"tipo": "cuerpo", "cuerpo": "op1.c1"})],
         "marco": [_hit(doc, {"tipo": "plano", "id": "op2"})]}
    antes = g.caja_envolvente(_cuerpo(doc).forma)[0]
    op = _ejecutar(doc, MoverCopiar, **v)
    assert op.p["marco"]
    d = np.array(g.caja_envolvente(_cuerpo(doc).forma)[0]) - antes
    assert d == pytest.approx([7, 0, 0], abs=1e-3)
    tri = MoverCopiar().manipuladores(ContextoComando(doc), v)[0]
    assert tri.ejes[2] == pytest.approx([1, 0, 0], abs=1e-6)              # la Z de la tríada = normal del plano
    assert MoverCopiar().desde_op(op, ContextoComando(doc))["marco"]
