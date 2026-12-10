"""P-391 · La tarjeta de un plugin elige en el visor un perfil y una cara plana en el mismo campo, como una persona:
clic, clic, Aceptar, reabrir el paso y Esc."""
import numpy as np
import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from omnicad import sdk
from omnicad.nucleo import geometria as geo
from omnicad.restricciones import Boceto
from omnicad.timeline import entidades as ent
from omnicad.timeline.documento import Documento
from omnicad.timeline.operaciones import OpBoceto, Operacion, OpPrimitiva, TIPOS_OPERACION
from omnicad.ui.comandos import CATALOGO, POR_TIPO, registrar
from omnicad.ui.comandos.plugins import crear_comando
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal

CAMPO = ("perfiles", "caras_planas")


class _Relieve(Operacion):
    TIPO = "plugin_prueba__relieve_mixto_v1"
    ETIQUETA = "Relieve"
    PARAMS = {"zonas": [], "alto": "5 mm"}
    EXPRESIONES = ("alto",)

    def dependencias(self):
        return super().dependencias() | ent.dependencias_de(self.p["zonas"])

    def ejecutar(self, estado, ctx):
        for e in sdk.resolver_seleccion(self.p["zonas"], estado, CAMPO):
            estado.nuevo_cuerpo(self.id, geo.extruir([e.forma], e.plano.normal, ctx.evaluar(self.p["alto"])))


@pytest.fixture
def ventana(monkeypatch, tmp_path):
    app = QApplication.instance() or QApplication([])
    campos = (("zonas", "Dónde", CAMPO), ("alto", "Alto", "longitud"))
    clase = crear_comando(_Relieve.TIPO, (_Relieve, campos, "caja", "Levanta lo que elijas."))
    monkeypatch.setitem(TIPOS_OPERACION, _Relieve.TIPO, _Relieve)
    monkeypatch.setitem(sdk.COMANDOS_VISUALES, _Relieve.TIPO, (_Relieve, campos, "caja", "Levanta lo que elijas."))
    monkeypatch.setitem(CATALOGO, _Relieve.TIPO, clase)
    monkeypatch.setitem(POR_TIPO, _Relieve.TIPO, clase)
    registrar(clase)
    doc = Documento()
    doc.agregar(OpPrimitiva(doc.nuevo_id(), forma="caja", ancho="40", largo="30", alto="10"))
    boceto = Boceto()
    boceto.agregar_rectangulo((60, 0), (80, 30))
    doc.agregar(OpBoceto(doc.nuevo_id(), "Boceto1", boceto=boceto))
    v = VentanaPrincipal(doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.resize(1500, 900)
    v.show()
    app.processEvents()
    v.visor.vista("arriba")
    QTest.qWait(10)
    yield v
    if v.panel is not None:
        v.panel.cancelar()
    v.doc.modificado = False
    v.close()
    v.deleteLater()
    app.processEvents()


def _clic(v, punto):
    QTest.mouseClick(v.visor, Qt.LeftButton, Qt.NoModifier, v.visor.proyectar(np.array(punto, float)).toPoint())
    QApplication.processEvents()


def _centro_de_la_tapa(v):
    forma = next(iter(v.doc.estado_final.cuerpos.values())).forma
    xmin, ymin, _, xmax, ymax, zmax = np.ravel(geo.caja_envolvente(forma))
    return ((xmin + xmax) / 2, (ymin + ymax) / 2, zmax)


def test_elegir_aceptar_reabrir_y_esc(ventana):
    v, antes = ventana, len(ventana.doc.operaciones)
    tapa = _centro_de_la_tapa(v)
    panel = v.ejecutar_comando(CATALOGO[_Relieve.TIPO]())
    QApplication.processEvents()
    _clic(v, tapa)
    _clic(v, (70, 15, 0))
    assert [h["ref"]["tipo"] for h in panel.valores["zonas"]] == ["cara", "perfil"]
    panel.aceptar()
    QApplication.processEvents()
    assert v.panel is None and len(v.doc.operaciones) == antes + 1
    op = v.doc.operaciones[-1]
    assert v.doc.resultado(op.id).estado == "ok"
    volumenes = sorted(geo.volumen(c.forma) for c in v.doc.estado_final.cuerpos.values())
    assert volumenes == pytest.approx([20 * 30 * 5, 40 * 30 * 5, 40 * 30 * 10])

    v.editar_operacion(op.id)
    QApplication.processEvents()
    assert [h["ref"] for h in v.panel.valores["zonas"]] == op.p["zonas"]
    receta = v.doc.a_dict()
    QTest.keyClick(v.visor, Qt.Key_Escape)
    QApplication.processEvents()
    assert v.panel is None and v.doc.a_dict() == receta


def test_esc_con_algo_elegido_no_deja_nada(ventana):
    v, pasos = ventana, ventana.doc.a_dict()["operaciones"]     # la previa sí reserva un id, como en todo comando
    panel = v.ejecutar_comando(CATALOGO[_Relieve.TIPO]())
    QApplication.processEvents()
    _clic(v, (70, 15, 0))
    assert [h["ref"]["tipo"] for h in panel.valores["zonas"]] == ["perfil"]
    QTest.keyClick(v.visor, Qt.Key_Escape)
    QApplication.processEvents()
    assert v.panel is None and v.doc.a_dict()["operaciones"] == pasos


class _Guia(Operacion):
    TIPO = "plugin_prueba__guia_v1"
    ETIQUETA = "Guía"
    PARAMS = {"linea": []}

    def dependencias(self):
        return super().dependencias() | ent.dependencias_de(self.p["linea"])

    def ejecutar(self, estado, ctx):
        sdk.resolver_seleccion(self.p["linea"], estado, "curvas_boceto")


def test_curva_partida_despues_de_elegirla_vuelve_vacia_al_editar(ventana, monkeypatch):
    v = ventana
    campos = (("linea", "Líneas", "curvas_boceto"),)
    clase = crear_comando(_Guia.TIPO, (_Guia, campos, "caja", "Elegí una línea."))
    monkeypatch.setitem(TIPOS_OPERACION, _Guia.TIPO, _Guia)
    monkeypatch.setitem(sdk.COMANDOS_VISUALES, _Guia.TIPO, (_Guia, campos, "caja", "Elegí una línea."))
    monkeypatch.setitem(CATALOGO, _Guia.TIPO, clase)
    monkeypatch.setitem(POR_TIPO, _Guia.TIPO, clase)
    registrar(clase)
    boceto = Boceto()
    linea = boceto.agregar_linea((0, 60), (30, 60))
    boceto.agregar_linea((10, 50), (10, 70))
    boceto.agregar_linea((20, 50), (20, 70))
    sk = OpBoceto(v.doc.nuevo_id(), "Boceto2", boceto=boceto)
    v.doc.agregar(sk)
    v.visor.vista("arriba")
    QApplication.processEvents()

    panel = v.ejecutar_comando(CATALOGO[_Guia.TIPO]())
    QApplication.processEvents()
    _clic(v, (4, 60, 0))
    panel.aceptar()
    QApplication.processEvents()
    op = v.doc.operaciones[-1]
    assert op.p["linea"] == [{"tipo": "curva_boceto", "boceto": sk.id, "curva": linea, "partida": 0}]
    v.editar_operacion(op.id)           # sin partir, la elección sigue ahí y un clic encima la saca
    QApplication.processEvents()
    assert [h["ref"]["curva"] for h in v.panel.valores["linea"]] == [linea]
    v.panel._activar(next(c for c in v.panel.campos if c.clave == "linea"))     # lleno no arranca activo
    _clic(v, (4, 60, 0))
    assert v.panel.valores["linea"] == []
    QTest.keyClick(v.visor, Qt.Key_Escape)
    QApplication.processEvents()

    v.editar_operacion(sk.id)                       # se parte como lo hace la persona: en el editor del boceto
    lienzo = v.modo_boceto.lienzo
    assert lienzo.aplicar_cambio(lambda: lienzo.b.partir(linea, (15, 60)), operacion=True)
    v.modo_boceto.terminar()
    QApplication.processEvents()
    assert "se partió" in v.doc.resultado(op.id).mensaje
    v.editar_operacion(op.id)
    QApplication.processEvents()
    assert v.panel.valores["linea"] == []
    _clic(v, (4, 60, 0))
    v.panel.aceptar()
    QApplication.processEvents()
    assert v.doc.resultado(op.id).estado == "ok" and v.doc.operacion(op.id).p["linea"][0]["partida"] == 2     # dos cruces: dos tramos nuevos
