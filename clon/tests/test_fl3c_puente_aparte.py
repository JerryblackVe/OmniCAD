# -*- coding: utf-8 -*-
"""FL-3c: con el puente en vivo, un paso nuevo se calcula en el proceso aparte (`Documento.nuevos_aparte`) y las mallas
se hacen en otro hilo antes de avisarle a la ventana (`PuenteAgentes._mallar_en_hilo`). Si el proceso aparte falla, el
paso se calcula como siempre; se prueba sobre un cuerpo ya modificado (un cilindro con chaflán)."""
import os
import threading

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from omnicad import api  # noqa: E402
from omnicad.api import protocolo_puente as proto  # noqa: E402
from omnicad.nucleo import aislado  # noqa: E402
from omnicad.nucleo import geometria as geo  # noqa: E402
from omnicad.timeline.documento import Documento, ErrorDocumento  # noqa: E402

UNIR = {"length": 6, "width": 6, "height": 6, "x": 3, "z": 27, "operation": "join"}


def ok(s, nombre, **args):
    r = api.llamar(s, nombre, args)
    assert r["ok"], r
    return r["result"]


def _chaflanado(s):
    ok(s, "create_cylinder", radius=5, height=30)
    ok(s, "chamfer", edges=">Z", distance=1)
    return s


def _volumen(doc):
    (cuerpo,) = doc.estado_final.cuerpos.values()
    return geo.volumen_exacto(cuerpo.forma)


def _con_paso_nuevo(monkeypatch, falla=None):
    """Volumen y cálculos aparte de Unir una caja al cilindro chaflanado, con `nuevos_aparte` prendido."""
    s, tareas, original = _chaflanado(api.Sesion()), [], Documento.calcular_aparte

    def calcular(doc, tarea, datos, esperar=None):
        tareas.append(tarea)
        if falla is not None:
            raise ErrorDocumento("el proceso aparte falló") from falla
        return original(doc, tarea, datos, esperar)

    monkeypatch.setattr(Documento, "calcular_aparte", calcular)
    s.doc.nuevos_aparte = True
    r = api.llamar(s, "create_box", UNIR)
    return s, r, tareas


def _normal():
    s = _chaflanado(api.Sesion())
    ok(s, "create_box", **UNIR)
    return _volumen(s.doc)


def test_fl3c_paso_nuevo_aparte_da_lo_mismo_que_en_la_ventana(monkeypatch):
    s, r, tareas = _con_paso_nuevo(monkeypatch)
    assert r["ok"], r
    assert tareas == ["prevuelo_cambio"]
    assert _volumen(s.doc) == pytest.approx(_normal(), rel=1e-9)


def test_fl3c_si_el_proceso_aparte_falla_cae_al_calculo_de_siempre(monkeypatch):
    s, r, tareas = _con_paso_nuevo(monkeypatch, aislado.TareaAislada("se cayó"))
    assert r["ok"], r
    assert tareas == ["prevuelo_cambio"]
    assert _volumen(s.doc) == pytest.approx(_normal(), rel=1e-9)


def test_fl3c_cancelar_no_cae_al_calculo_de_siempre(monkeypatch):
    s, r, _ = _con_paso_nuevo(monkeypatch, aislado.Cancelado("lo cancelaste"))
    assert not r["ok"]
    assert len(s.doc.operaciones) == 2          # cilindro y chaflán: la caja no entró


@pytest.fixture(scope="module")
def ventana(tmp_path_factory):
    from PySide6.QtWidgets import QApplication

    from omnicad.ui.preferencias import Preferencias
    from omnicad.ui.ventana import VentanaPrincipal
    QApplication.instance() or QApplication([])
    carpeta = tmp_path_factory.mktemp("fl3c")
    anterior = os.environ.get(proto.VARIABLE_CARPETA)
    os.environ[proto.VARIABLE_CARPETA] = str(carpeta)          # nunca el puente.json real del usuario
    v = VentanaPrincipal(prefs=Preferencias(QSettings(str(carpeta / "preferencias.ini"), QSettings.IniFormat)))
    v.show()
    yield v
    v.doc.modificado = False
    v.close()
    v.deleteLater()
    QTest.qWait(1)
    if anterior is None:
        os.environ.pop(proto.VARIABLE_CARPETA, None)
    else:
        os.environ[proto.VARIABLE_CARPETA] = anterior


def test_fl3c_el_puente_malla_en_otro_hilo_y_avisa_una_vez(ventana, monkeypatch):
    from omnicad.ui.puente import PuenteAgentes
    ventana.set_documento(Documento())
    puente = PuenteAgentes(ventana)
    for nombre, args in (("create_cylinder", {"radius": 5, "height": 30}), ("chamfer", {"edges": ">Z", "distance": 1})):
        assert puente.ejecutar(nombre, args)["ok"]
    hilos, avisos, original = [], [], ventana.visor.datos_cuerpo

    def datos_cuerpo(forma, *a, **k):
        hilos.append(threading.current_thread() is threading.main_thread())
        return original(forma, *a, **k)

    monkeypatch.setattr(ventana.visor, "datos_cuerpo", datos_cuerpo)
    ventana.doc.suscribir(oyente := lambda: avisos.append(True))
    try:
        r = puente.ejecutar("create_box", UNIR)
    finally:
        ventana.doc.desuscribir(oyente)
    assert r["ok"], r
    assert hilos == [False]                      # la malla del cuerpo unido, fuera del hilo de la ventana
    assert avisos == [True]                      # los oyentes, una sola vez y al final
    assert not ventana.doc.nuevos_aparte and not ventana.doc.diferir_avisos
    (cuerpo,) = ventana.doc.estado_final.cuerpos.values()
    assert id(cuerpo.forma) in ventana.visor._cache


def test_fl3c_el_trabajador_anota_el_avance_del_recalculo():
    s = _chaflanado(api.Sesion())
    ok(s, "create_box", **UNIR)
    aislado.correr_json("recalcular_documento", {"receta": s.doc.a_dict(), "sin_memoria": True}, 120)
    hechos, total = aislado.avance()          # lo último que anotó queda hasta el pedido siguiente
    assert total == 3 and 0 <= hechos < total
    aislado.correr_json("calentar", {"receta": Documento().a_dict()}, 120)     # sin pasos: no anota nada
    assert aislado.avance() is None               # el avance del pedido anterior se borró


def test_fl3c_la_barra_muestra_los_pasos_y_no_se_cierra_sola(ventana, monkeypatch):
    from PySide6.QtWidgets import QProgressDialog

    from omnicad.ui.ventana import _mostrar_avance
    espera = QProgressDialog("Abriendo…", "Cancelar", 0, 0, ventana)
    for dato, rango in ((None, (0, 0, 0)), ((40, 292), (0, 292, 40)), ((292, 292), (0, 292, 40))):
        monkeypatch.setattr(aislado, "avance", lambda d=dato: d)
        _mostrar_avance(espera)
        assert (espera.minimum(), espera.maximum(), max(espera.value(), 0)) == rango
    assert not espera.wasCanceled()
    espera.deleteLater()


def test_b1066_con_un_boceto_proyectado_antes_el_paso_nuevo_al_final_igual_va_aparte(monkeypatch):
    """Solevar círculo→ranura congelaba ~11 s la ventana: el boceto con proyecciones antes dejaba el paso en el hilo de la
    ventana. Un paso al final solo calcula aparte él mismo, así que va aparte; en el medio (recalcula pasos con efectos) no."""
    import json
    from pathlib import Path
    receta = json.loads((Path(__file__).parent / "datos" / "b1063_receta.json").read_text(encoding="utf-8"))
    receta["operaciones"] = [o for o in receta["operaciones"] if o["tipo"] != "solevacion"]
    s, tareas, original = api.Sesion(Documento.desde_dict(receta)), [], Documento.calcular_aparte
    assert s.doc._pasos_con_efectos_propios(s.doc.operaciones)

    def calcular(doc, tarea, datos, esperar=None):
        tareas.append(tarea)
        return original(doc, tarea, datos, esperar)

    monkeypatch.setattr(Documento, "calcular_aparte", calcular)
    s.doc.nuevos_aparte = True
    ok(s, "create_cylinder", radius=5, height=30)
    ok(s, "create_box", **UNIR)
    assert tareas == ["prevuelo_cambio"]            # el cilindro es barato: solo la unión va aparte
    s.doc.marcador -= 1                              # en el medio, los pasos de después se recalculan aquí: como antes
    tareas.clear()
    ok(s, "create_box", **UNIR)
    assert tareas == []


def _receta_solevacion():
    import json
    from pathlib import Path
    return json.loads((Path(__file__).parent / "datos" / "b1063_receta.json").read_text(encoding="utf-8"))


def test_b1066_apply_recipe_en_vivo_calcula_aparte_y_da_el_mismo_cuerpo(monkeypatch):
    """`apply_recipe` cargaba la receta de la solevación círculo→ranura en la ventana (11,8 s): con `nuevos_aparte` la
    calcula el proceso aparte entera (con los efectos de sus bocetos) y el cuerpo es el mismo."""
    receta, tareas, original = _receta_solevacion(), [], Documento.calcular_aparte

    def calcular(doc, tarea, datos, esperar=None):
        tareas.append(tarea)
        return original(doc, tarea, datos, esperar)

    monkeypatch.setattr(Documento, "calcular_aparte", calcular)
    s = api.Sesion()
    s.doc.nuevos_aparte = True
    ok(s, "apply_recipe", recipe=receta)
    assert tareas == ["recalcular_documento"]
    assert [r.estado for r in s.doc.resultados] == ["ok"] * 4
    # B-1204: 986 tramos por cara, sin partir en nudos (partir tarda 30 s): lo informado sale de la malla fina (con otra
    # deflexión, 62 973); antes se informaba 64 719, un 2,8 % de más.
    (cuerpo,) = s.doc.estado_final.cuerpos.values()
    assert geo.volumen(cuerpo.forma) == pytest.approx(62971.28, rel=1e-4)


def test_b1066_apply_recipe_sin_nuevos_aparte_o_barata_no_lo_manda_aparte(monkeypatch):
    receta = _receta_solevacion()
    receta["operaciones"] = [o for o in receta["operaciones"] if o["tipo"] != "solevacion"]
    tareas, original = [], Documento.calcular_aparte
    monkeypatch.setattr(Documento, "calcular_aparte", lambda doc, t, d, e=None: tareas.append(t) or original(doc, t, d, e))
    s = api.Sesion()
    ok(s, "apply_recipe", recipe=receta)                 # fuera del puente en vivo: como siempre
    caja = api.Sesion()
    ok(caja, "create_box", length=5, width=5, height=5)
    s2 = api.Sesion()
    s2.doc.nuevos_aparte = True
    ok(s2, "apply_recipe", recipe=ok(caja, "get_recipe")["recipe"])     # solo una caja: barata, se queda en la ventana
    assert tareas == [] and len(s2.doc.operaciones) == 1


def test_b1066_aceptar_conserva_las_mallas_hechas_aparte_aunque_la_ventana_se_redibuje(ventana):
    """Al aceptar, el aviso diferido redibuja la previa del panel y vaciaba la caché del visor: la malla hecha aparte se
    rehacía en la ventana (solevación círculo→ranura: 310 ms de parada). Tienen que quedar al terminar `_cambio_aparte` y
    ante cualquier redibujado posterior (B-1045), hasta la tanda siguiente."""
    ventana.set_documento(Documento())
    doc, visor = ventana.doc, ventana.visor
    centinela = {123456789: ("malla hecha aparte",)}
    visor.precargar(centinela)                           # como al volver del cálculo aparte
    doc._precalculo, ventana._mallas_aparte = [("tarea", {}, {})], centinela
    try:
        assert ventana._cambio_aparte(lambda: doc._notificar() or True)
    finally:
        doc._precalculo = ventana._mallas_aparte = None
    doc._notificar()
    assert 123456789 in visor._cache
    visor.precargar({})
    doc._notificar()
    assert 123456789 not in visor._cache                 # la tanda siguiente las reemplaza: no se acumulan


def test_b1066_execute_code_manda_aparte_solo_los_pasos_costosos(ventana, monkeypatch):
    """`execute_code` tiene la ventana tomada y repite pasos: manda aparte solo los de `TIPOS_COSTOSOS` (acá, el chaflán
    hace de costoso para no esperar una solevación); el cilindro, que no lo es, se calcula en la ventana."""
    from omnicad.timeline import documento
    from omnicad.ui.puente import PuenteAgentes
    ventana.set_documento(Documento())
    ventana.prefs["general/puente_codigo"] = True
    monkeypatch.setattr(documento, "TIPOS_COSTOSOS", ("chaflan",))
    tareas, original = [], Documento.calcular_aparte
    monkeypatch.setattr(Documento, "calcular_aparte", lambda doc, t, d, e=None: tareas.append(t) or original(doc, t, d, e))
    codigo = ("llamar('create_cylinder', {'radius': 5, 'height': 30})\n"
              "llamar('chamfer', {'edges': '>Z', 'distance': 1})\n")
    r = PuenteAgentes(ventana).ejecutar("execute_code", {"code": codigo})
    assert r["ok"], r
    assert tareas == ["prevuelo_cambio"]
    assert len(ventana.doc.operaciones) == 2 and not ventana.doc.nuevos_aparte
