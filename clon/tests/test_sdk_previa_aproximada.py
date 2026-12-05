"""La previa visual de un plugin no entra en la receta ni en la memoria de aceptación."""
import pytest

from omnicad.nucleo import geometria as geo
from omnicad.timeline.documento import Documento
from omnicad.timeline.operaciones import OpPrimitiva, Operacion, TIPOS_OPERACION


class _Previa(Operacion):
    TIPO = "plugin_prueba__previa_v1"
    ETIQUETA = "Previa de prueba"
    PARAMS = {"cuerpo": ""}
    PREVIA_APROXIMADA = True

    def ejecutar(self, estado, ctx):
        cuerpo = estado.cuerpo(self.p["cuerpo"])
        lado = 1 if ctx.previa_aproximada else 2
        cuerpo.forma = geo.booleano(cuerpo.forma, geo.caja(lado, lado, lado, origen=(4, 4, 0)), "cortar")


def test_previa_aproximada_no_se_acepta(monkeypatch):
    monkeypatch.setitem(TIPOS_OPERACION, _Previa.TIPO, _Previa)
    doc = Documento()
    doc.agregar(OpPrimitiva(doc.nuevo_id(), forma="caja", ancho="10", largo="10", alto="10"))
    cid = next(iter(doc.estado_final.cuerpos))
    doc.agregar(OpPrimitiva(doc.nuevo_id(), forma="caja", ancho="2", largo="2", alto="2",
                            operacion="cortar", objetivo=cid))
    volumen = geo.volumen(doc.estado_final.cuerpos[cid].forma)
    assert volumen == pytest.approx(992)
    op = _Previa(doc.nuevo_id(), cuerpo=cid)
    previa, _ = doc.previsualizar(op, en_vivo=True, aproximada=True)
    assert geo.volumen(previa.cuerpos[cid].forma) == pytest.approx(volumen - 1)
    assert doc._previa is None
    assert geo.volumen(doc.estado_final.cuerpos[cid].forma) == pytest.approx(volumen)
    assert doc.agregar(op).estado == "ok"
    assert geo.es_valida(doc.estado_final.cuerpos[cid].forma)
    assert geo.volumen(doc.estado_final.cuerpos[cid].forma) == pytest.approx(volumen - 8)
    doc.deshacer()
    assert geo.volumen(doc.estado_final.cuerpos[cid].forma) == pytest.approx(volumen)


def test_previa_normal_sigue_exacta(monkeypatch):
    monkeypatch.setitem(TIPOS_OPERACION, _Previa.TIPO, _Previa)
    doc = Documento()
    doc.agregar(OpPrimitiva(doc.nuevo_id(), forma="caja", ancho="10", largo="10", alto="10"))
    cid = next(iter(doc.estado_final.cuerpos))
    op = _Previa(doc.nuevo_id(), cuerpo=cid)
    previa, _ = doc.previsualizar(op, en_vivo=True)
    assert geo.volumen(previa.cuerpos[cid].forma) == pytest.approx(992)


def test_aproximada_que_falla_cae_a_la_exacta(monkeypatch):
    class Falla(_Previa):
        def ejecutar(self, estado, ctx):
            super().ejecutar(estado, ctx)
            if ctx.previa_aproximada:
                raise RuntimeError("falla la vía rápida")

    monkeypatch.setitem(TIPOS_OPERACION, Falla.TIPO, Falla)
    doc = Documento()
    doc.agregar(OpPrimitiva(doc.nuevo_id(), forma="caja", ancho="10", largo="10", alto="10"))
    cid = next(iter(doc.estado_final.cuerpos))
    doc.agregar(OpPrimitiva(doc.nuevo_id(), forma="caja", ancho="2", largo="2", alto="2",
                            operacion="cortar", objetivo=cid))
    previa, _ = doc.previsualizar(Falla(doc.nuevo_id(), cuerpo=cid), aproximada=True)
    assert geo.volumen(previa.cuerpos[cid].forma) == pytest.approx(984)     # exacta, sobre el estado sin tocar


@pytest.mark.parametrize("aproximada", [True, False])
def test_aceptar_no_dibuja_la_malla_aproximada(aproximada):
    from types import SimpleNamespace as N

    from omnicad.ui.ventana import VentanaPrincipal

    op, forma, mallas = _Previa("op2"), object(), []
    op.PREVIA_APROXIMADA = aproximada
    ventana = N(panel=N(_previa_ok=True, ultima_op=op, aceptar=None, cerrando=False,
                         setVisible=lambda _v: None, manipuladores=None), _estado_previa=N(cuerpos={"c": N(forma=forma)}),
                doc=N(marcador=0, operaciones=[]), visor=N(_cache={id(forma): (forma, 1, 2, 3)}, _previa_gruesa=set()),
                _cambio_aparte=lambda _hacer, _repetir, m, _al_fallar: mallas.append(m))
    VentanaPrincipal._comando_aceptado(ventana, op, False)
    assert mallas == [None if aproximada else {"c": (1, 2, 3)}]
