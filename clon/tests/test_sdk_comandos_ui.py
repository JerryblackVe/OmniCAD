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
