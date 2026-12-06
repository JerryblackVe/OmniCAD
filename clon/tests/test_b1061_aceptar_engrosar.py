"""Engrosar: mostrar la previa no alcanza para aceptar un sólido que no se pudo comprobar."""
from types import SimpleNamespace

import pytest
from PySide6.QtWidgets import QMessageBox

from omnicad.nucleo import aislado, revision
from omnicad.timeline.operaciones import OpPrimitiva
from omnicad.timeline.ops_superficie import OpEngrosar
from omnicad.ui.ventana import VentanaPrincipal
from test_b_633_repro import _pieza


class _Confirmacion:
    _comando_aceptado = VentanaPrincipal._comando_aceptado
    _intentar = VentanaPrincipal._intentar
    _agregar = VentanaPrincipal._agregar
    _reemplazar = VentanaPrincipal._reemplazar
    _informar = VentanaPrincipal._informar

    def _cambio_aparte(self, aplicar, *_):
        return self._intentar(aplicar)


@pytest.mark.parametrize("edicion", [False, True])
def test_aceptar_engrosar_sin_revision_no_aplica_ni_da_exito(monkeypatch, edicion):
    monkeypatch.setattr(aislado, "UMBRAL_COSTO_AISLAR_S", float("inf"))  # el parche de revisión vive en este proceso
    sesion, cid = _pieza(superficie=True)
    doc = sesion.doc
    caras = [{"tipo": "cuerpo", "cuerpo": cid}]
    monkeypatch.setattr(revision, "_autointersecciones_seguras", lambda *_: (0, [], True))
    ident = doc.nuevo_id()
    if edicion:
        assert doc.agregar(OpEngrosar(ident, caras=caras, espesor="2 mm")).estado == "ok"
    doc.agregar(OpPrimitiva(doc.nuevo_id(), forma="caja", ancho="2", largo="5", alto="3"))
    doc.deshacer()  # un Aceptar fallido no debe borrar una acción que se podía rehacer
    doc.modificado = False
    antes, cuerpos = doc.a_dict(), set(doc.estado_final.cuerpos)
    deshacer, rehacer = list(doc._deshacer), list(doc._rehacer)
    op = OpEngrosar(ident, caras=caras, espesor="1 mm")
    previa, avisos = doc.previsualizar(op, doc.indice(ident) if edicion else None)
    assert previa.cuerpos and "Se comprueba al aceptar." in avisos

    mensajes, cuadros, exitos = [], [], []
    ventana = _Confirmacion()
    ventana.doc, ventana._estado_previa = doc, previa
    ventana.nombre_cuerpo = lambda cuerpo: cuerpo.nombre
    ventana.mensaje = lambda texto, _: exitos.append(texto)
    ventana.visor = SimpleNamespace(_cache={}, _previa_gruesa=set())
    ventana.panel = SimpleNamespace(_previa_ok=True, ultima_op=op, cerrando=False, manipuladores=None,
                                    aceptar=lambda: None, setVisible=lambda _: None,
                                    _mostrar=lambda texto, tipo: mensajes.append((texto, tipo)))
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: cuadros.append(args))
    monkeypatch.setattr(revision, "_autointersecciones_seguras", lambda *_: (None, [], False))

    assert ventana._comando_aceptado(op, edicion) is False
    assert mensajes == [("No se pudo comprobar: probá menos espesor.", "error")] and not cuadros and not exitos
    assert doc.a_dict() == antes and set(doc.estado_final.cuerpos) == cuerpos
    assert doc._deshacer == deshacer and doc._rehacer == rehacer and not doc.modificado
