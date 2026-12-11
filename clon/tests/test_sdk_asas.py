"""P-393 · Asas declarativas para plugins: el descriptor se valida al cargar y, en la tarjeta, arrastrar el asa cambia el
campo y la previa, teclear mueve el asa y Esc no deja nada. Una prueba por tipo, con eventos del mouse sobre el visor."""
import json
import math
import sys

import numpy as np
import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from omnicad import api, sdk
from omnicad.nucleo import geometria as geo
from omnicad.restricciones import Boceto
from omnicad.timeline import entidades as ent
from omnicad.timeline.documento import Documento
from omnicad.timeline.operaciones import OpBoceto, Operacion, TIPOS_OPERACION
from omnicad.timeline.parametros import ANGULO, LONGITUD
from omnicad.ui import manipuladores as man
from omnicad.ui.comandos import CATALOGO, POR_TIPO, registrar
from omnicad.ui.comandos.plugins import _ancla, crear_comando
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal

from test_manipuladores import _arrastrar, _manip

CENTRO = np.array((70.0, 15.0, 0.0))     # del rectángulo de 20 × 30 del boceto
TIPO = "plugin_prueba__asas_v1"


class _Pieza(Operacion):
    TIPO = TIPO
    ETIQUETA = "Pieza"
    PARAMS = {"zonas": [], "medida": "10 mm"}
    EXPRESIONES = ("medida",)
    MAGNITUD = LONGITUD

    def dependencias(self):
        return super().dependencias() | ent.dependencias_de(self.p["zonas"])

    def ejecutar(self, estado, ctx):
        caras, plano = sdk.resolver_perfiles(self.p["zonas"], estado)
        alto = abs(ctx.evaluar(self.p["medida"], self.MAGNITUD))     # la altura es la medida (mm o grados)
        estado.nuevo_cuerpo(self.id, geo.extruir(caras, plano.normal, alto))


class _PiezaGiro(_Pieza):
    PARAMS = {"zonas": [], "medida": "30 deg"}
    MAGNITUD = ANGULO


def _declaracion(asa, clase=_Pieza):
    tipo = "angulo" if clase.MAGNITUD == ANGULO else "longitud"
    campos = (("zonas", "Perfil", "perfiles"), ("medida", "Medida", tipo, {"asa": asa}))
    return clase, campos, "caja", "Prueba de asas."


# ---------------------------------------------------------------- declaración (sin Qt)

def test_el_descriptor_es_un_dato_serializable():
    asa = sdk.Flecha("zonas", minimo=0, maximo=50)
    assert json.loads(json.dumps(asa.a_dict())) == {"tipo": "Flecha", "ancla": "zonas", "direccion": "normal",
                                                    "factor": 1.0, "minimo": 0, "maximo": 50,
                                                    "sobre_resultado": False}


@pytest.mark.parametrize("asa, clase, mensaje", [
    ({"tipo": "Flecha"}, _Pieza, "«asa» es sdk.Flecha"),
    (sdk.Angulo("zonas"), _Pieza, "Angulo va en un campo «angulo»"),
    (sdk.Flecha("zonas"), _PiezaGiro, "Flecha va en un campo «longitud»"),
    (sdk.Flecha("medida"), _Pieza, "«ancla» es un campo de selección"),
    (sdk.Flecha((0, 0)), _Pieza, "«ancla»"),
    (sdk.Flecha((0, 0, 0)), _Pieza, "«direccion»"),                      # «normal» sin nada elegido
    (sdk.Flecha("zonas", direccion=(0, 0, 0)), _Pieza, "«direccion»"),
    (sdk.AsaRadial("zonas", eje="arriba"), _Pieza, "«eje»"),
    (sdk.Flecha("zonas", factor=0), _Pieza, "«factor»"),
    (sdk.Flecha("zonas", minimo=5, maximo=5), _Pieza, "menor que «maximo»"),
    (sdk.Flecha("zonas", minimo=float("nan")), _Pieza, "son números"),
    (sdk.Angulo("zonas", minimo=None), _PiezaGiro, "son números"),
    (sdk.AnilloAngulo("zonas", inicio="x"), _PiezaGiro, "«inicio»"),
])
def test_un_descriptor_mal_puesto_no_carga(asa, clase, mensaje):
    plugin = sdk.Plugin(1)
    plugin.operacion(clase)
    _clase, campos, icono, ayuda = _declaracion(asa, clase)
    plugin.comando(clase, campos, icono=icono, ayuda=ayuda)
    with pytest.raises(ValueError, match=mensaje):
        sdk._validar_comandos(plugin)


@pytest.mark.parametrize("asa, clase", [
    (sdk.Flecha("zonas"), _Pieza), (sdk.Flecha((1, 2, 3), direccion=(0, 0, 1)), _Pieza), (sdk.AsaRadial("zonas"), _Pieza),
    (sdk.Angulo("zonas", inicio=(1, 0, 0)), _PiezaGiro), (sdk.AnilloAngulo("zonas", eje="eje"), _PiezaGiro),
    (sdk.CajaValor("zonas"), _Pieza), (sdk.CajaValor((0, 0, 0)), _PiezaGiro),
])
def test_un_descriptor_bueno_carga(asa, clase):
    plugin = sdk.Plugin(1)
    plugin.operacion(clase)
    _clase, campos, icono, ayuda = _declaracion(asa, clase)
    plugin.comando(clase, campos, icono=icono, ayuda=ayuda)
    assert sdk.asas_de(sdk._validar_comandos(plugin)[TIPO][1]) == (("medida", asa),)


def test_un_agente_ve_las_asas(monkeypatch):
    monkeypatch.setitem(TIPOS_OPERACION, TIPO, _Pieza)
    monkeypatch.setitem(sdk.COMANDOS_VISUALES, TIPO, _declaracion(sdk.Flecha("zonas")))
    respuesta = api.llamar(api.Sesion(), "describe_operation", {"type": TIPO})
    assert respuesta["ok"], respuesta
    assert respuesta["result"]["handles"] == [{"field": "medida", **sdk.Flecha("zonas").a_dict()}]
    json.dumps(respuesta)
    monkeypatch.setitem(sdk.COMANDOS_VISUALES, TIPO, (_Pieza, (("zonas", "Perfil", "perfiles"),), "caja", "P."))
    assert "handles" not in api.llamar(api.Sesion(), "describe_operation", {"type": TIPO})["result"]


def test_ancla_en_un_eje_y_en_un_punto():
    estado = Documento().estado_final
    punto, eje = _ancla(sdk.AsaRadial("e", eje="eje"), estado, {"e": [{"ref": {"tipo": "eje", "id": "Z"}}]})
    assert punto == pytest.approx((0, 0, 0)) and eje == pytest.approx((0, 0, 1))
    punto, direccion = _ancla(sdk.Flecha((1, 2, 3), direccion=(0, 1, 0)), estado, {})
    assert punto == pytest.approx((1, 2, 3)) and tuple(direccion) == (0, 1, 0)
    assert _ancla(sdk.Flecha("e"), estado, {"e": [{"ref": {"tipo": "eje", "id": "Z"}}]}) is None   # un eje no tiene normal
    assert _ancla(sdk.Flecha("e"), estado, {"e": []}) is None


def test_ancla_en_una_curva_de_boceto():
    boceto = Boceto()
    boceto.agregar_rectangulo((30, 40), (50, 60))
    doc = Documento()
    doc.agregar(OpBoceto(doc.nuevo_id(), "Boceto1", boceto=boceto))
    curva = next(g[1] for g in boceto.geometria() if g[0] == "linea")
    a, b = next(g[2:4] for g in boceto.geometria() if g[1] == curva)
    ref = {"tipo": "curva_boceto", "boceto": doc.operaciones[-1].id, "curva": curva}
    punto, _ = _ancla(sdk.Flecha("e", direccion=(0, 0, 1)), doc.estado_final, {"e": [{"ref": ref}]})
    assert punto == pytest.approx(((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, 0))


# ---------------------------------------------------------------- en la ventana

@pytest.fixture
def abrir(monkeypatch, tmp_path):
    """abrir(asa, clase) → (ventana, panel) con el perfil ya elegido con un clic y la vista en isométrica."""
    app = QApplication.instance() or QApplication([])
    ventanas = []

    def _abrir(asa, clase=_Pieza):
        declaracion = _declaracion(asa, clase)
        comando = crear_comando(TIPO, declaracion)
        monkeypatch.setitem(TIPOS_OPERACION, TIPO, clase)
        monkeypatch.setitem(sdk.COMANDOS_VISUALES, TIPO, declaracion)
        monkeypatch.setitem(CATALOGO, TIPO, comando)
        monkeypatch.setitem(POR_TIPO, TIPO, comando)
        registrar(comando)
        doc = Documento()
        boceto = Boceto()
        boceto.agregar_rectangulo((60, 0), (80, 30))
        doc.agregar(OpBoceto(doc.nuevo_id(), "Boceto1", boceto=boceto))
        v = VentanaPrincipal(doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
        ventanas.append(v)
        v.resize(1500, 900)
        v.show()
        app.processEvents()
        v.visor.vista("arriba")
        QTest.qWait(10)
        panel = v.ejecutar_comando(CATALOGO[TIPO]())
        app.processEvents()
        assert panel.manipuladores.manips == []          # todavía no hay de dónde poner el asa
        QTest.mouseClick(v.visor, Qt.LeftButton, Qt.NoModifier, v.visor.proyectar(CENTRO).toPoint())
        app.processEvents()
        v.visor.vista("iso")
        QTest.qWait(10)
        _previa(panel)
        return v, panel

    yield _abrir
    for v in ventanas:
        if v.panel is not None:
            v.panel.cancelar()
        v.doc.modificado = False
        v.close()
        v.deleteLater()
    app.processEvents()


def _previa(panel):
    """Lo que hace el temporizador de la app: calcula la previa y recoloca las asas. Devuelve el volumen que se ve."""
    vistos = []
    panel.previa.connect(vistos.append)
    panel._t_previa.stop()
    panel._calcular_previa()
    panel.previa.disconnect(vistos.append)
    QApplication.processEvents()
    return sum(geo.volumen(c.forma) for c in vistos[-1].cuerpos.values()) if vistos and vistos[-1] else None


def _teclear(panel, texto):
    campo = panel.widgets["medida"]
    campo.setFocus()
    campo.selectAll()
    QTest.keyClicks(campo, texto)
    QApplication.processEvents()


def _asa(panel):
    return panel.manipuladores.manips[0]


def _donde(panel):
    """El punto del mundo del asa que se arrastra."""
    g, m = panel.manipuladores, _asa(panel)
    return m.asa(g) if isinstance(m, man.Angulo) else m.puntos(g)[0]


def _tirar(v, panel, desde, hacia):
    g = panel.manipuladores
    s, ok = g.pantalla([desde, hacia])
    assert ok.all()
    _arrastrar(v.visor, s[0], s[1])


def _esc_no_deja_nada(v, pasos):
    QTest.keyClick(v.visor, Qt.Key_Escape)
    QApplication.processEvents()
    assert v.panel is None and v.doc.a_dict()["operaciones"] == pasos
    assert "manipuladores" not in v.visor._capas and not v.visor.findChildren(man.CajaValor)


def _valor(panel):
    return panel.manipuladores.valor("medida")


def test_flecha(abrir):
    v, panel = abrir(sdk.Flecha("zonas"))
    pasos = v.doc.a_dict()["operaciones"]
    assert _manip(panel, "flecha:medida") is _asa(panel)
    assert _donde(panel) == pytest.approx(CENTRO + (0, 0, 10))
    a, b = _asa(panel).puntos(panel.manipuladores)
    _tirar(v, panel, (a + b) / 2, (a + b) / 2 + (0, 0, 15))
    assert _valor(panel) == pytest.approx(25, abs=0.5)
    assert _previa(panel) == pytest.approx(600 * _valor(panel))
    _teclear(panel, "40 mm")
    assert _donde(panel) == pytest.approx(CENTRO + (0, 0, 40))
    assert _previa(panel) == pytest.approx(24000)
    _esc_no_deja_nada(v, pasos)


def test_flecha_aceptar_y_reabrir(abrir):
    v, panel = abrir(sdk.Flecha("zonas", factor=0.5))
    assert _donde(panel) == pytest.approx(CENTRO + (0, 0, 5))
    panel.aceptar()
    QApplication.processEvents()
    op = v.doc.operaciones[-1]
    assert v.doc.resultado(op.id).estado == "ok" and "manipuladores" not in v.visor._capas
    v.editar_operacion(op.id)
    QApplication.processEvents()
    _previa(v.panel)
    assert _donde(v.panel) == pytest.approx(CENTRO + (0, 0, 5))      # reabierto, el asa sale de lo guardado


def test_asa_radial(abrir):
    v, panel = abrir(sdk.AsaRadial("zonas"))
    pasos = v.doc.a_dict()["operaciones"]
    base = _donde(panel)
    assert isinstance(_asa(panel), man.AsaRadialEje)
    assert np.linalg.norm(base - CENTRO) == pytest.approx(10) and base[2] == pytest.approx(0)
    _tirar(v, panel, base, base + (base - CENTRO))
    assert _valor(panel) == pytest.approx(20, abs=0.5)
    assert _previa(panel) == pytest.approx(600 * _valor(panel))
    _teclear(panel, "25 mm")
    assert np.linalg.norm(_donde(panel) - CENTRO) == pytest.approx(25)
    _tirar(v, panel, _donde(panel), CENTRO - (_donde(panel) - CENTRO))     # pasando el centro: nunca queda en 0
    assert _valor(panel) > 0
    _esc_no_deja_nada(v, pasos)


@pytest.mark.parametrize("descriptor", [sdk.Angulo, sdk.AnilloAngulo])
def test_angulo_y_anillo(abrir, descriptor):
    v, panel = abrir(descriptor("zonas", inicio=(1, 0, 0)), _PiezaGiro)
    pasos = v.doc.a_dict()["operaciones"]
    m = _asa(panel)
    assert type(m) is getattr(man, descriptor.__name__) and m.centro == pytest.approx(CENTRO)

    def en_el_arco(grados):
        t = math.radians(grados)
        return CENTRO + np.array((math.cos(t), math.sin(t), 0)) * m._r(panel.manipuladores)

    assert _donde(panel) == pytest.approx(en_el_arco(30))
    _tirar(v, panel, en_el_arco(30), en_el_arco(75))
    assert _valor(panel) == pytest.approx(75, abs=1)
    assert _previa(panel) == pytest.approx(600 * _valor(panel))
    _teclear(panel, "120 deg")
    assert _donde(panel) == pytest.approx(en_el_arco(120))
    _esc_no_deja_nada(v, pasos)


def test_caja_de_valor(abrir):
    v, panel = abrir(sdk.CajaValor("zonas"))
    caja = panel.manipuladores.cajas["medida"]
    assert caja.punto == pytest.approx(CENTRO) and caja.text() == "10 mm" and caja.isVisible()
    assert "manipuladores" not in v.visor._capas              # solo la caja: no se dibuja ningún asa
    _teclear(panel, "15 mm")
    _previa(panel)
    assert panel.manipuladores.cajas["medida"].text() == "15 mm"
    pasos = v.doc.a_dict()["operaciones"]
    caja.setFocus()
    caja.selectAll()
    QTest.keyClicks(caja, "12")
    QTest.keyClick(caja, Qt.Key_Return)                       # como en toda caja: aplica y acepta
    QApplication.processEvents()
    assert v.panel is None and len(v.doc.a_dict()["operaciones"]) == len(pasos) + 1
    assert geo.volumen(next(iter(v.doc.estado_final.cuerpos.values())).forma) == pytest.approx(7200)
    assert not v.visor.findChildren(man.CajaValor)


# ---------------------------------------------------------------- P-443: sobre el resultado, enganche y tríada

class _PiezaDoble(_Pieza):
    """Sube el doble de la medida: la cola de la flecha solo puede salir de la cara nueva del resultado."""

    def ejecutar(self, estado, ctx):
        caras, plano = sdk.resolver_perfiles(self.p["zonas"], estado)
        estado.nuevo_cuerpo(self.id, geo.extruir(caras, plano.normal, 2 * ctx.evaluar(self.p["medida"], LONGITUD)))


class _PiezaTriada(_Pieza):
    PARAMS = {"zonas": [], "medida": "0 mm", "dy": "0 mm", "dz": "0 mm"}
    EXPRESIONES = ("medida", "dy", "dz")

    def ejecutar(self, estado, ctx):
        caras, plano = sdk.resolver_perfiles(self.p["zonas"], estado)
        estado.nuevo_cuerpo(self.id, geo.extruir(caras, plano.normal, 10 + abs(ctx.evaluar(self.p["medida"], LONGITUD))))


def _campos_triada(asa):
    return (("zonas", "Perfil", "perfiles"), ("medida", "X", "longitud", {"asa": asa}),
            ("dy", "Y", "longitud"), ("dz", "Z", "longitud"))


@pytest.mark.parametrize("asa, mensaje", [
    (sdk.Triada("zonas", y="dy"), "«y» y «z»"),
    (sdk.Triada("zonas", y="dy", z="dz", giros=("dy",)), "«giros»"),
    (sdk.Flecha("zonas", sobre_resultado=1), "«sobre_resultado»"),
    (sdk.AsaPropia("zonas", enganche="zonas"), "«enganche»"),                    # pide la guía «plano»
])
def test_declaracion_p443_mala(asa, mensaje):
    with pytest.raises(ValueError, match=mensaje):
        sdk._validar_asa("campo", asa, "longitud", _campos_triada(asa))


def test_la_flecha_queda_sobre_la_cara_del_resultado(abrir):
    v, panel = abrir(sdk.Flecha("zonas", sobre_resultado=True), _PiezaDoble)
    base, punta = _manip(panel, "flecha:medida").puntos(panel.manipuladores)
    np.testing.assert_allclose(base, CENTRO + (0, 0, 20), atol=1e-6)          # 10 mm de medida, la tapa en 20
    s, _ok = panel.manipuladores.pantalla([(base + punta) / 2, (base + punta) / 2 + (0, 0, 8)])
    _arrastrar(v.visor, s[0], s[1])
    _previa(panel)
    alto = 2 * panel.manipuladores.valor("medida")
    assert alto > 24
    base, _punta = _manip(panel, "flecha:medida").puntos(panel.manipuladores)
    np.testing.assert_allclose(base, CENTRO + (0, 0, alto), atol=1e-6)        # soltada, sigue sobre la tapa nueva


class _PiezaEsquina(_Pieza):
    PARAMS = {"zonas": [], "medida": "5 mm", "dx": "0 mm", "dy": "0 mm"}
    EXPRESIONES = ("medida", "dx", "dy")


def test_el_asa_propia_se_engancha_a_una_esquina(abrir, monkeypatch):
    campos = (("zonas", "Perfil", "perfiles"),
              ("medida", "Alto", "longitud", {"asa": sdk.AsaPropia(
                  "zonas", guia="plano", enganche="zonas", donde=lambda v: (v["dx"], v["dy"]),
                  mover=lambda m, v: {"dx": m[0], "dy": m[1]})}),
              ("dx", "X", "longitud"), ("dy", "Y", "longitud"))
    monkeypatch.setattr(sys.modules[__name__], "_declaracion",
                        lambda asa, clase: (clase, campos, "caja", "Prueba del enganche."))
    v, panel = abrir(campos[1][3]["asa"], _PiezaEsquina)
    gestor = panel.manipuladores
    s, _ok = gestor.pantalla([CENTRO, CENTRO + (10, 15, 0)])
    _arrastrar(v.visor, s[0], s[1] + (6, -5))                                 # soltado a ~8 px de la esquina
    assert (gestor.valor("dx"), gestor.valor("dy")) == (10, 15)


def test_la_cara_del_resultado_en_un_cuerpo_ya_modificado():
    from omnicad.ui.comandos.plugins import _cara_resultado
    from omnicad.timeline.operaciones import Cuerpo, EstadoModelo as Estado
    antes, despues = Estado(), Estado()
    caja = geo.caja(10, 10, 5)
    antes.cuerpos["c"] = Cuerpo("c", "c", caja, "op1")
    z0 = geo.centro_masa(caja)[2]
    despues.cuerpos["c"] = Cuerpo("c", "c", geo.trasladar(caja, (0, 0, 3)), "op2")
    np.testing.assert_allclose(_cara_resultado(antes, despues, np.array((0, 0, 1.0)))[2], z0 + 2.5 + 3, atol=1e-6)
    assert _cara_resultado(antes, antes, np.array((0, 0, 1.0))) is None


def test_la_triada_escribe_los_tres_campos(abrir, monkeypatch):
    monkeypatch.setattr(sys.modules[__name__], "_declaracion",
                        lambda asa, clase: (clase, _campos_triada(asa), "caja", "Prueba de la tríada."))
    _v, panel = abrir(sdk.Triada("zonas", y="dy", z="dz"), _PiezaTriada)
    m = _manip(panel, "triada:medida")
    assert m.claves == ("medida", "dy", "dz")
    np.testing.assert_allclose(m.centro, CENTRO, atol=1e-6)
    panel.manipuladores.escribir({"medida": 4.0, "dy": 5.0, "dz": 6.0})
    panel.manipuladores.actualizar()
    np.testing.assert_allclose(_manip(panel, "triada:medida").centro, CENTRO + (4, 5, 6), atol=1e-6)
