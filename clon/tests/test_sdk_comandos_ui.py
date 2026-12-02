"""Integración de tarjeta SDK con el panel real, geometría y edición de timeline."""
import pytest

from omnicad.nucleo import geometria as geo
from omnicad.timeline.documento import Documento
from omnicad.timeline.operaciones import Operacion, TIPOS_OPERACION
from omnicad.ui.comando import ContextoComando
from omnicad.ui.comandos import CATALOGO, POR_TIPO, comando_para, registrar
from omnicad.ui.comandos.plugins import crear_comando


class _Caja(Operacion):
    TIPO = "plugin_prueba__caja_v1"
    ETIQUETA = "Caja de prueba"
    PARAMS = {"lado": "10 mm", "altura": "5 mm"}
    EXPRESIONES = ("lado", "altura")

    def ejecutar(self, estado, ctx):
        lado, altura = ctx.evaluar(self.p["lado"]), ctx.evaluar(self.p["altura"])
        estado.nuevo_cuerpo(self.id, geo.caja(lado, lado, altura))


@pytest.fixture
def comando(monkeypatch):
    tipo = _Caja.TIPO
    clase = crear_comando(tipo, (_Caja, (("lado", "Lado", "longitud"),), "caja", "Crea una caja."))
    monkeypatch.setitem(TIPOS_OPERACION, tipo, _Caja)
    monkeypatch.setitem(CATALOGO, tipo, clase)
    monkeypatch.setitem(POR_TIPO, tipo, clase)
    registrar(clase)
    return clase()


def test_tarjeta_reusa_previa_y_conserva_parametros_ocultos(comando):
    doc = Documento()
    ctx = ContextoComando(doc)
    assert comando.PREVIA and comando.ACEPTAR_A_LA_DERECHA
    assert len(comando.campos(ctx)) == 1
    op = comando.construir({"lado": "20 mm"}, ctx)
    assert not doc.operaciones
    estado, _ = doc.previsualizar(op)
    forma = next(iter(estado.cuerpos.values())).forma
    assert geo.es_valida(forma) and geo.volumen(forma) == pytest.approx(2000)
    assert not doc.operaciones
    assert doc.agregar(op).estado == "ok"
    assert comando_para(op) is type(comando)
    ctx = ContextoComando(doc, op=op)
    assert comando.desde_op(op, ctx)["lado"] == "20 mm"
    nueva = comando.construir({"lado": "30 mm"}, ctx)
    assert nueva.id == op.id and nueva.p["altura"] == "5 mm"
    assert doc.reemplazar(op.id, nueva).estado == "ok"
    forma = next(iter(doc.estado_final.cuerpos.values())).forma
    assert geo.es_valida(forma) and geo.volumen(forma) == pytest.approx(4500)


class _Referencia(Operacion):
    TIPO = "plugin_prueba__referencia_v1"
    ETIQUETA = "Referencia de prueba"
    PARAMS = {"referencia": None, "lado": "2 mm"}
    EXPRESIONES = ("lado",)

    def dependencias(self):
        from omnicad.timeline import entidades as ent

        return super().dependencias() | ent.dependencias(self.p["referencia"])

    def ejecutar(self, estado, ctx):
        from omnicad.timeline import entidades as ent

        ent.resolver(self.p["referencia"], estado)
        lado = ctx.evaluar(self.p["lado"])
        estado.nuevo_cuerpo(self.id, geo.caja(lado, lado, lado, (30, 0, 0)))


@pytest.mark.parametrize("tipo", ["cara", "arista", "vertice"])
def test_seleccion_en_cuerpo_modificado_y_edicion(monkeypatch, tipo):
    from omnicad.nucleo import referencias as refs
    from omnicad.timeline.operaciones import OpPrimitiva
    from omnicad.ui.comando import ErrorComando, hit_desde_ref

    doc = Documento()
    base = OpPrimitiva(doc.nuevo_id(), forma="caja")
    assert doc.agregar(base).estado == "ok"
    cid = next(iter(doc.estado_final.cuerpos))
    corte = OpPrimitiva(doc.nuevo_id(), forma="caja", ancho="5 mm", largo="5 mm", alto="22 mm",
                       x="7 mm", y="7 mm", z="-1 mm", operacion="cortar", objetivo=cid)
    assert doc.agregar(corte).estado == "ok"
    forma = doc.estado_final.cuerpos[cid].forma
    assert geo.volumen(forma) == pytest.approx(7500)
    subformas = list(refs.subformas(forma, tipo))
    ref = refs.referencia(cid, subformas[0], forma)
    otra = refs.referencia(cid, subformas[1], forma)
    hit = hit_desde_ref(ref, doc.estado_final)
    monkeypatch.setitem(TIPOS_OPERACION, _Referencia.TIPO, _Referencia)
    comando = crear_comando(_Referencia.TIPO, (_Referencia, (("referencia", "Referencia", tipo),),
                                               "caja", "Referencia."))()
    ctx = ContextoComando(doc)
    assert comando.campos(ctx)[0].filtros == {tipo}
    with pytest.raises(ErrorComando):
        comando.construir({"referencia": []}, ctx)
    with pytest.raises(ErrorComando):
        comando.construir({"referencia": [{"ref": {"tipo": "cuerpo", "cuerpo": cid}}]}, ctx)
    with pytest.raises(ErrorComando):
        comando.construir({"referencia": [{"ref": dict(ref, cuerpo="op999.c1")}]}, ctx)
    op = comando.construir({"referencia": [hit]}, ctx)
    assert op.p["referencia"] == ref and op.p["referencia"] is not ref
    assert base.id in op.dependencias()
    estado, _ = doc.previsualizar(op)
    assert len(estado.cuerpos) == 2 and len(doc.estado_final.cuerpos) == 1
    assert doc.agregar(op).estado == "ok"
    ctx = ContextoComando(doc, op=op)
    valores = comando.desde_op(op, ctx)
    assert valores["referencia"][0]["ref"] == ref
    nueva = comando.construir(valores, ctx)
    assert nueva.id == op.id and nueva.p == op.p
    assert doc.reemplazar(op.id, nueva).estado == "ok"
    assert doc.resultado(op.id).estado == "ok"

    # El mismo formato persistente funciona en MCP/CLI, sin volver a seleccionar con Qt.
    from omnicad import api

    sesion = api.Sesion(doc)
    respuesta = api.llamar(sesion, "edit_feature", {"feature": op.id, "params": {"referencia": otra}})
    assert respuesta["ok"], respuesta
    assert sesion.doc.operaciones[-1].p["referencia"] == otra
    respuesta = api.llamar(sesion, "run_operation", {"type": _Referencia.TIPO, "params": {"referencia": ref}})
    assert respuesta["ok"], respuesta
    assert sesion.doc.operaciones[-1].p["referencia"] == ref


def test_icono_personalizado_y_fallback(monkeypatch):
    from PySide6.QtCore import QBuffer, QIODevice
    from PySide6.QtGui import QColor, QImage
    from PySide6.QtWidgets import QApplication

    from omnicad.ui import iconos

    app = QApplication.instance() or QApplication([])
    assert app is not None
    imagen = QImage(32, 32, QImage.Format_ARGB32)
    imagen.fill(QColor("#237dd0"))
    buffer = QBuffer()
    assert buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    assert imagen.save(buffer, "PNG")
    datos = bytes(buffer.data())
    tipo = "plugin_prueba__icono_v1"
    # Deja los diccionarios y cachés como estaban aunque falle la prueba.
    monkeypatch.setitem(iconos.DIBUJOS, tipo, lambda p: None)
    campos = (("lado", "Lado", "longitud"),)
    clase = crear_comando(tipo, (_Caja, campos, datos, "Caja."))
    assert clase.ICONO == tipo
    dibujo = iconos.pixmap(tipo, 32, 1).toImage()
    assert dibujo.pixelColor(16, 16) == QColor("#237dd0")
    assert dibujo.pixelColor(0, 0).alpha() == 0
    assert crear_comando(tipo, (_Caja, campos, b"PNG roto", "Caja.")).ICONO == "caja"
    assert crear_comando(tipo, (_Caja, campos, "no_existe", "Caja.")).ICONO == "caja"
    assert crear_comando(tipo, (_Caja, campos, "caja", "Caja.")).ICONO == "caja"
    iconos._escala_de_margen.cache_clear()
