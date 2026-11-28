# -*- coding: utf-8 -*-
"""INSPECCIONAR: medir, interferencia, centro de masa y los análisis guardados en el navegador."""
import os

import numpy as np
import pytest

from omnicad.nucleo import referencias as refs
from omnicad.timeline.documento import Documento
from omnicad.timeline.operaciones import OpPrimitiva


@pytest.fixture(scope="module", autouse=True)
def app_qt():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def _doc():
    doc = Documento()
    doc.agregar(OpPrimitiva(doc.nuevo_id(), forma="caja", ancho="10", largo="20", alto="30"))
    doc.agregar(OpPrimitiva(doc.nuevo_id(), forma="caja", ancho="10", largo="10", alto="10", x="5"))
    doc.agregar(OpPrimitiva(doc.nuevo_id(), forma="cilindro", radio="5", alto="10", x="50"))
    return doc


def _cara(doc, cid, centro):
    from omnicad.ui.comando import hit_desde_ref
    forma = doc.estado_final.cuerpos[cid].forma
    sub = next(s for s in refs.subformas(forma, "cara") if np.allclose(refs.firma_cara(s)["centro"], centro))
    return hit_desde_ref(refs.referencia(cid, sub, forma), doc.estado_final)


def _cuerpo(doc, cid):
    from omnicad.ui.comando import hit_desde_ref
    return hit_desde_ref({"tipo": "cuerpo", "cuerpo": cid}, doc.estado_final)


def _valores(cmd, ctx, **v):
    base = {c.clave: (list(c.defecto) if isinstance(c.defecto, list) else c.defecto) for c in cmd.campos(ctx)}
    base.update(v)
    return base


def test_medir_distancia_y_angulo_entre_caras():
    from omnicad.ui.comando import ContextoComando
    from omnicad.ui.comandos.inspeccionar import Medir
    doc = _doc()
    cmd, ctx = Medir(), ContextoComando(doc)
    v = _valores(cmd, ctx, a=[_cara(doc, "op1.c1", (0, 10, 15))], b=[_cara(doc, "op1.c1", (10, 10, 15))])
    filas = {f[0]: f[1] for _titulo, lista in cmd._secciones(v, ctx) for f in lista}
    assert filas["Distancia"].startswith("10.000") and filas["Ángulo"].startswith("0.000")
    v = _valores(cmd, ctx, a=[_cara(doc, "op1.c1", (5, 10, 30))])
    filas = {f[0]: f[1] for _titulo, lista in cmd._secciones(v, ctx) for f in lista}
    assert filas["Área"].startswith("200.000")


def test_interferencia_y_centro_de_masa():
    from omnicad.ui.comando import ContextoComando
    from omnicad.ui.comandos.inspeccionar import CentroMasa, Interferencia
    doc = _doc()
    cmd, ctx = Interferencia(), ContextoComando(doc)
    grupos = cmd._grupos(_valores(cmd, ctx), ctx)
    assert len(grupos) == 1 and grupos[0]["volumen"] == pytest.approx(500)          # caja 10×20×30 y caja 10³ corrida 5 en X
    cm, ctx = CentroMasa(), ContextoComando(doc)
    centro, masa = cm._calcular(_valores(cm, ctx, cuerpos=[_cuerpo(doc, "op1.c1")]), ctx)
    assert np.allclose(centro, (5, 10, 15)) and masa == pytest.approx(6000 * 7.85e-3)
    doc.set_propiedad(["op1.c1"], "material", "Aluminio 6061")
    _, masa = cm._calcular(_valores(cm, ctx, cuerpos=[_cuerpo(doc, "op1.c1")]), ctx)
    assert masa == pytest.approx(6000 * 2.70e-3)


@pytest.mark.parametrize("tipo, params", [
    ("seccion", {"plano": {"tipo": "plano", "id": "XY"}, "desfase_mm": 5.0}),
    ("cebra", {"frecuencia": 8}),
    ("mapa_entorno", {}),
    ("desmoldeo", {"direccion": None}),
    ("curvatura", {"tipo_curvatura": "media"}),
    ("isocurva", {"densidad": 5}),
    ("accesibilidad", {}),
    ("radio_minimo", {"radio": 2.0}),
])
def test_analisis_se_calculan_y_se_guardan(tipo, params):
    from omnicad.ui import analisis_vista
    doc = _doc()
    nombre = doc.agregar_analisis(tipo, params)
    datos = analisis_vista.calcular(tipo, params, doc.estado_final)
    if tipo in ("cebra", "mapa_entorno"):
        n = np.array([[0, 0, 1.0], [1.0, 0, 0]])
        assert np.asarray(datos["colores"](n, np.array([0, 0, 1.0]))).shape == (2, 3)
    elif tipo == "seccion":
        assert datos["cortes"] and any(p[0] == "tris" and len(p[1]) for p in datos["capas"])
    elif tipo == "isocurva":
        assert datos["capas"]
    else:
        v, n, c = datos["mallas"]["op1.c1"]
        assert len(v) == len(n) == len(c) > 0
    otro = Documento.desde_dict(doc.a_dict())
    assert otro.analisis[nombre]["tipo"] == tipo
    doc.alternar_analisis(nombre)
    assert doc.analisis[nombre]["visible"] is False


# ---------------------------------------------------------------- Revisar geometría y Reparar cuerpo
def _doc_roto():
    """_doc() más un cuerpo «Roto»: caja 10×20×30 con una cara al revés (inválida) y tolerancias de 0,5 mm."""
    from OCP.BRep import BRep_Builder
    from OCP.ShapeFix import ShapeFix_ShapeTolerance
    from OCP.TopoDS import TopoDS_Shell, TopoDS_Solid

    from omnicad.nucleo import geometria as geo
    from omnicad.nucleo import intercambio
    from omnicad.timeline.operaciones import OpOperacionBase
    sh, so, b = TopoDS_Shell(), TopoDS_Solid(), BRep_Builder()
    b.MakeShell(sh)
    for i, f in enumerate(geo.caras(geo.caja(10, 20, 30))):
        b.Add(sh, f.Reversed() if i == 0 else f)
    b.MakeSolid(so)
    b.Add(so, sh)
    ShapeFix_ShapeTolerance().SetTolerance(so, 0.5)
    doc = _doc()
    doc.agregar(OpOperacionBase(doc.nuevo_id(), cuerpos=[{"id": "x.c1", "nombre": "Roto", "tipo": "solido",
                                                          "brep": intercambio.brep_a_texto(so)}]))
    return doc


def test_revisar_geometria_informa_marca_y_repara():
    from omnicad.nucleo import geometria as geo
    from omnicad.ui.comando import ContextoComando, ErrorComando
    from omnicad.ui.comandos import POR_TIPO, comando_para
    from omnicad.ui.comandos.revision import RepararCuerpo, RevisarGeometria, primitivas
    doc = _doc_roto()
    roto = next(c for c in doc.estado_final.cuerpos.values() if c.nombre == "Roto")
    cmd, ctx = RevisarGeometria(), ContextoComando(doc)
    assert cmd.verificar(ctx) is None
    texto = cmd._resultado(_valores(cmd, ctx, cuerpos=[_cuerpo(doc, "op1.c1")]), ctx)
    assert "Válido: sí" in texto and "Sin problemas." in texto and "Volumen: 6000" in texto
    v = _valores(cmd, ctx, cuerpos=[_cuerpo(doc, roto.id)])
    texto = cmd._resultado(v, ctx)
    assert "Válido: NO" in texto and "orientación invertida" in texto and "… y" in texto
    prims = primitivas([g for _c, g, _i in cmd.calcular(v, ctx)])
    assert {p[0] for p in prims} == {"puntos"} and len(prims[-1][1]) == 1 and len(prims[1][1]) == 26  # error y avisos
    v_imp = _valores(cmd, ctx, cuerpos=[_cuerpo(doc, "op1.c1")], impresion=True, espesor="12 mm")
    texto = cmd._resultado(v_imp, ctx)                   # la caja 10×20×30: la pared más fina mide 10
    assert "Impresión 3D:" in texto and "Pared de 10 mm (mínimo 12 mm)" in texto and "Imprimible: NO" in texto
    todos = _valores(cmd, ctx)                           # sin selección: los 4 cuerpos, una línea por cuerpo
    compacto = cmd._resultado(todos, ctx)
    assert compacto.count("■") == 4 and "Roto: INVÁLIDO, estanco; 1 error(es), 26 aviso(s)" in compacto
    assert compacto.count("sin problemas") == 3
    pasos = len(doc.operaciones)
    cmd.aplicar(todos, ctx)                              # sin «Reparar al aceptar» no agrega nada
    assert len(doc.operaciones) == pasos
    cmd.aplicar(dict(todos, reparar=True, tolerancia="0.001 mm"), ctx)     # repara solo los que tienen problemas
    assert len(doc.operaciones) == pasos + 1 and doc.operaciones[-1].TIPO == "reparar_cuerpo"
    assert doc.operaciones[-1].nombre == "Reparar1" and doc.operaciones[-1].p["cuerpos"] == [roto.id]
    assert geo.es_valida(doc.estado_final.cuerpos[roto.id].forma)
    assert POR_TIPO["reparar_cuerpo"] is RepararCuerpo and comando_para(doc.operaciones[-1]) is RepararCuerpo
    ctx = ContextoComando(doc)
    with pytest.raises(ErrorComando, match="Ningún cuerpo con problemas de geometría"):
        RevisarGeometria().aplicar(dict(_valores(cmd, ctx), reparar=True), ctx)


def test_revisar_y_reparar_en_el_panel_de_comando():
    """El panel real (sin ventana: un visor y lo poco que el panel usa de ella): informe, marcas en la capa «medida»,
    Aceptar con «Reparar al aceptar» agrega el paso y al cerrar se borran las marcas; después se edita el paso."""
    from omnicad.ui.comando import ContextoComando, PanelComando
    from omnicad.ui.comandos.revision import RepararCuerpo, RevisarGeometria
    from omnicad.ui.visor3d import Visor3D

    class Ventana:
        def __init__(self, doc, visor):
            self.doc, self.visor, self.agregados = doc, visor, []

        def info_seleccion(self, texto):
            pass

        def _agregar(self, op):
            self.agregados.append(op)
            self.doc.agregar(op)

        def _cambio_aparte(self, funcion, al_terminar=None):    # B-893: Aceptar de un SIN_OP pasa por acá
            funcion()
            return True

    doc = _doc_roto()
    roto = next(c for c in doc.estado_final.cuerpos.values() if c.nombre == "Roto")
    visor = Visor3D()
    visor.set_modelo(doc.estado_final)
    ventana = Ventana(doc, visor)
    panel = PanelComando(RevisarGeometria(), ContextoComando(doc, ventana), visor,
                         {"cuerpos": [_cuerpo(doc, roto.id)], "impresion": True})
    panel._calcular_previa()
    assert "Válido: NO" in panel.widgets["resultado"].text() and "Impresión 3D:" in panel.widgets["resultado"].text()
    assert visor._capas["medida"] and not panel.mensaje.text()
    panel.set_valor("reparar", True)
    panel.aceptar()
    assert [op.TIPO for op in ventana.agregados] == ["reparar_cuerpo"] and "medida" not in visor._capas
    editar = PanelComando(RepararCuerpo(), ContextoComando(doc, ventana, ventana.agregados[0]), visor)
    editar._calcular_previa()
    assert "Roto: INVÁLIDO" in editar.widgets["antes"].text() and editar.ultima_op.p["cuerpos"] == [roto.id]
    editar.cancelar()


def test_barrido_de_parametros_en_el_panel():
    """SC18: abrir Barrido de parámetros, teclear valores (vacío, 0, negativo, «2 mm»), Calcular, ver la tabla,
    Copiar y Cancelar."""
    from PySide6.QtWidgets import QApplication
    from PySide6.QtTest import QTest

    from omnicad import api
    from omnicad.ui.comando import ContextoComando, PanelComando
    from omnicad.ui.comandos.inspeccionar import BarridoParametros
    from omnicad.ui.visor3d import Visor3D

    doc = Documento()
    s = api.Sesion(doc)
    api.llamar(s, "create_parameter", {"name": "ancho", "expression": 10})
    doc.agregar(OpPrimitiva(doc.nuevo_id(), forma="caja", ancho="ancho", largo="20", alto="5"))
    visor = Visor3D()
    visor.set_modelo(doc.estado_final)
    cmd = BarridoParametros()
    panel = PanelComando(cmd, ContextoComando(doc), visor)
    panel.show()

    def teclear(clave, texto):
        campo = panel.widgets[clave]
        campo.clear()
        QTest.keyClicks(campo, texto)

    # vacío: avisa en el panel y no abre la tabla
    teclear("desde", "")
    panel.widgets["calcular"].click()
    assert cmd.dialogo is None and panel.mensaje.text()
    # 0 a 30 mm en 5 pasos: la fila de 0 queda con error, las demás con volumen
    teclear("desde", "0")
    teclear("hasta", "30 mm")
    panel.set_valor("pasos", 5)
    panel.widgets["calcular"].click()
    assert cmd.dialogo is not None and cmd.dialogo.tabla.rowCount() == 5
    assert cmd.dialogo.tabla.item(0, 1).text() == ""                   # la fila de 0: sin volumen
    assert "Las medidas de la caja" in cmd.dialogo.tabla.item(0, 6).text()
    assert cmd.dialogo.tabla.item(4, 1).text().replace(",", "").startswith("3000")   # 30 × 20 × 5 = 3000 mm³
    panel.widgets["calcular"].click()                                  # Calcular de nuevo reemplaza la tabla
    assert cmd.dialogo.tabla.rowCount() == 5
    # «Copiar»: texto separado por tabuladores con encabezado y los 5 valores
    panel.widgets["calcular"].click()
    cmd.dialogo.boton_copiar.click()
    texto = QApplication.clipboard().text()
    assert texto.splitlines()[0].startswith("Valor\t") and len(texto.splitlines()) == 6 and "\t3000" in texto
    # negativo: fila con error
    teclear("desde", "-5 mm")
    teclear("hasta", "15 mm")
    panel.widgets["calcular"].click()
    assert "Las medidas de la caja" in cmd.dialogo.tabla.item(0, 6).text()
    # Cancelar cierra la tabla y deja el panel abierto
    cmd.dialogo.boton_cerrar.click()
    assert cmd.dialogo is None and panel.isVisible()
    panel.cancelar()


def test_reparar_cuerpo_construye_y_edita_el_paso():
    from omnicad.nucleo import geometria as geo
    from omnicad.ui.comando import ContextoComando, ErrorComando
    from omnicad.ui.comandos.revision import RepararCuerpo
    doc = _doc_roto()
    roto = next(c for c in doc.estado_final.cuerpos.values() if c.nombre == "Roto")
    cmd, ctx = RepararCuerpo(), ContextoComando(doc)
    with pytest.raises(ErrorComando):
        cmd.construir(_valores(cmd, ctx), ctx)
    v = _valores(cmd, ctx, cuerpos=[_cuerpo(doc, roto.id)], refinar=False)
    assert "INVÁLIDO" in cmd._antes(v, ctx) and "estanco" in cmd._antes(v, ctx)
    op = cmd.construir(v, ctx)
    assert op.p == {"cuerpos": [roto.id], "tolerancia": "0.01 mm", "coser": True, "refinar": False, "arreglar": True}
    assert doc.agregar(op).estado == "ok" and geo.es_valida(doc.estado_final.cuerpos[roto.id].forma)
    editar = ContextoComando(doc, op=op)
    valores = cmd.desde_op(op, editar)
    assert [h["ref"]["cuerpo"] for h in valores["cuerpos"]] == [roto.id] and valores["refinar"] is False
    nueva = cmd.construir(dict(valores, tolerancia="0.002 mm"), editar)
    assert nueva.id == op.id and nueva.nombre == op.nombre and nueva.p["tolerancia"] == "0.002 mm"


def test_b321_escala_acepta_factor_adimensional_tecleado_en_el_panel():
    """Un cociente con unidades escala ×2; una longitud queda roja y no se acepta."""
    from PySide6.QtTest import QTest

    from omnicad.nucleo import geometria as geo
    from omnicad.ui.comando import ContextoComando, PanelComando
    from omnicad.ui.comandos.modificar import Escala
    from omnicad.ui.visor3d import Visor3D

    doc = Documento()
    doc.parametros.agregar("largo", "2 mm")
    doc.agregar(OpPrimitiva(doc.nuevo_id(), forma="caja", ancho="10", largo="20", alto="30"))
    visor = Visor3D()
    visor.set_modelo(doc.estado_final)
    panel = PanelComando(Escala(), ContextoComando(doc), visor, {"entidades": [_cuerpo(doc, "op1.c1")]})
    panel.aceptado.connect(doc.agregar)
    panel.show()
    campo = panel.widgets["factor"]

    def teclear(texto):
        campo.clear()
        QTest.keyClicks(campo, texto)
        panel._calcular_previa()

    try:
        teclear("largo / (1 mm)")
        assert not campo.styleSheet() and panel._previa_ok, panel.mensaje.text()
        assert campo.toolTip() == "= 2"
        teclear("2 mm")
        assert campo.styleSheet() and "no lleva unidad" in campo.toolTip()
        assert "no lleva unidad" in panel.mensaje.text() and not panel._previa_ok
        panel.boton_ok.click()
        assert len(doc.operaciones) == 1 and panel.isVisible()
        teclear("largo / (1 mm)")
        assert not campo.styleSheet() and panel._previa_ok
        panel.boton_ok.click()
        assert len(doc.operaciones) == 2 and doc.operaciones[-1].TIPO == "escala"
        forma = doc.estado_final.cuerpos["op1.c1"].forma
        assert geo.volumen(forma) == pytest.approx(48000)  # 10 × 20 × 30 × 2³
        assert geo.es_valida(forma)
    finally:
        if not panel.cerrando:
            panel.cancelar()
