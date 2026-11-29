"""FL-31: terminar un boceto editado, seleccionar por su malla y pedir solo la cara exacta necesaria."""
import json
from types import SimpleNamespace

import numpy as np
import pytest

from omnicad import nativo
from omnicad.nucleo import aislado, geometria as geo, perfiles
from omnicad.restricciones import Boceto, solver
from omnicad.timeline import calculo_aislado
from omnicad.timeline.documento import Documento
from omnicad.timeline.operaciones import OpBoceto
from omnicad.ui.visor3d import Visor3D


@pytest.fixture
def editado(monkeypatch):
    if nativo.disponible() is None:
        pytest.skip("El transporte de la fábrica requiere el arreglo planar nativo.")
    for nombre, valor in (("EN_HIJO", True), ("formas_enviadas", {}), ("formas_recibidas", {}),
                          ("huellas_enviadas", {}), ("huellas_pendientes", []), ("estados_enviados", []),
                          ("estados_recibidos", []), ("marca_recibida", None), ("marca_enviada", None),
                          ("documento_vivo", None), ("_tras_previa", None), ("_previa_hijo", None)):
        monkeypatch.setattr(aislado, nombre, valor)
    monkeypatch.setattr(perfiles, "_CACHE_PERFILES", {})
    monkeypatch.setattr(perfiles, "_CACHE_ISLAS", {})
    doc, b = Documento(), Boceto()
    c = b.agregar_circulo((0, 0), 3)
    b.agregar_restriccion("fijo", [b.curvas[c].centro])
    cota = b.agregar_cota("radio", [c], "3")
    b.agregar_circulo((30, 0), 4)
    op = OpBoceto(doc.nuevo_id(), "Editado", boceto=b)
    doc.agregar(op)
    b = b.copia()
    b.cotas[cota].expresion = "5"
    assert solver.resolver(b, {cota: 5.0}).ok
    cambio = {"tipo": "reemplazar", "indice": 0, "operacion": OpBoceto(op.id, op.nombre, boceto=b).a_dict()}
    return doc, b, cambio


def _por_json(salida):
    return json.loads(json.dumps(salida, default=aislado._a_json))


def _estado(salida):
    return calculo_aislado._leer_calculo(_por_json(salida))["estados"][-1]


def test_fl31_terminar_reusa_el_relleno_y_el_clic_no_arma_las_caras(editado):
    from PySide6.QtWidgets import QApplication

    doc, boceto, cambio = editado
    plano = next(iter(doc.estado_final.bocetos.values())).plano
    datos_plano = {k: getattr(plano, k) for k in ("origen", "u", "v", "normal")}
    assert "tris" in aislado._relleno_boceto(boceto.a_dict(), datos_plano, boceto.geometria())
    salida = aislado._prevuelo_cambio(doc.a_dict(), cambio)
    assert salida["calculo"]["brep"] == []
    estado = _estado(salida)
    br = next(iter(estado.bocetos.values()))
    primero, otro = br.perfiles
    assert all(p._cara is None and len(p._tris_visor) > 0 for p in (primero, otro))
    assert np.max(primero._tris_visor[:, 0]) == pytest.approx(5)

    app = QApplication.instance() or QApplication([])
    visor = Visor3D()
    try:
        visor.resize(800, 600)
        visor.bocetos_libres = {br.op_id}
        visor.set_modelo(estado)
        visor.vista("arriba")
        visor.encuadrar()
        assert len(visor._perfiles_hechos) > 0
        hit = visor.elegir_entidad(visor.proyectar(np.zeros(3)), {"perfil"})
        assert hit["ref"]["firma"] == sorted(primero.firma)
        assert primero._cara is None and otro._cara is None
        assert geo.es_valida(primero.cara)
        assert geo.area(primero.cara) == pytest.approx(25 * np.pi)
        assert otro._cara is None
    finally:
        visor.close()
        app.processEvents()


def test_fl31_sin_malla_y_si_falla_la_fabrica_usa_la_geometria_normal(editado, monkeypatch):
    doc, _, cambio = editado
    estado = _estado(aislado._prevuelo_cambio(doc.a_dict(), cambio))
    primero = next(iter(estado.bocetos.values())).perfiles[0]
    assert primero._cara is None and not hasattr(primero, "_tris_visor")

    def falla(*_args):
        raise geo.ErrorGeometria("Fallo del armado diferido")

    monkeypatch.setattr(perfiles, "_fabrica_caras", falla)
    visor = SimpleNamespace(_pick={})
    visor._tris_perfil = lambda cara: Visor3D._tris_perfil(visor, cara)
    assert len(Visor3D._tris_de_perfil(visor, primero)) > 0
    assert geo.es_valida(primero.cara)
    assert geo.area(primero.cara) == pytest.approx(25 * np.pi)


def test_fl31_si_no_se_puede_codificar_el_envio_diferido_usa_brep(editado, monkeypatch):
    doc, _, cambio = editado
    original = calculo_aislado._codificar

    def codificar(raiz, conservar, perfiles_diferidos=False):
        if perfiles_diferidos:
            raise ValueError("No se pudo codificar el cálculo diferido.")
        return original(raiz, conservar)

    monkeypatch.setattr(calculo_aislado, "_codificar", codificar)
    salida = aislado._prevuelo_cambio(doc.a_dict(), cambio)
    assert salida["calculo"]["brep"]
    primero = next(iter(_estado(salida).bocetos.values())).perfiles[0]
    assert primero._cara is not None and geo.area(primero.cara) == pytest.approx(25 * np.pi)


def test_fl31_si_no_se_puede_leer_el_perfil_vuelve_a_pedir_brep(editado, monkeypatch):
    doc, _, cambio = editado
    llamadas = []

    def correr(tarea, datos, *_args):
        diferido = datos.get("perfiles_diferidos", True)
        llamadas.append(diferido)
        if not diferido:
            aislado.formas_enviadas, aislado.huellas_enviadas = {}, {}
        salida = _por_json(aislado._prevuelo_cambio(**datos))
        grafo = salida["calculo"]
        if diferido:
            next(n for n in grafo["nodos"] if n[0] == "PerfilDiferido")[1][1] = -1
        else:
            assert grafo["brep"]
        return salida

    monkeypatch.setattr(aislado, "correr_json", correr)
    estados = doc.calcular_aparte("prevuelo_cambio", {"receta": doc.a_dict(), "cambio": cambio})["estados"]
    primero = next(iter(estados[-1].bocetos.values())).perfiles[0]
    assert llamadas == [True, False]
    assert primero._cara is not None and geo.area(primero.cara) == pytest.approx(25 * np.pi)
