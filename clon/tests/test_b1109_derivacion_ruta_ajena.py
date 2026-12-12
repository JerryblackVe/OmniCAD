# -*- coding: utf-8 -*-
"""B-1109 · Una derivación que vino con el diseño no lee su origen (ni de red) hasta que alguien lo elige en esta PC."""
from types import SimpleNamespace

import pytest

from omnicad import api, sdk
from omnicad.io_archivos import proyecto
from omnicad.timeline.documento import Documento
from omnicad.timeline.operaciones import ErrorOperacion, OpPrimitiva
from omnicad.timeline.ops_derivacion import OpDerivacion, _abrir_origen
from omnicad.ui.comandos.derivacion import InsertarDerivacion
from omnicad.ui.comando import ErrorComando


@pytest.fixture(autouse=True)
def lista_vacia(monkeypatch, tmp_path):
    monkeypatch.setenv("OMNICAD_ARCHIVOS_PERMITIDOS", str(tmp_path / "permitidos.json"))


@pytest.fixture
def origen(tmp_path):
    doc = Documento()
    doc.agregar(OpPrimitiva(doc.nuevo_id(), "Caja", ancho="4", largo="4", alto="3"))
    ruta = tmp_path / "origen.omnicad"
    proyecto.guardar(doc, ruta)
    return ruta


def test_paso_con_ruta_no_elegida_no_lee_el_origen_hasta_que_se_elija(origen, monkeypatch):
    doc = Documento()
    r = doc.agregar(OpDerivacion(doc.nuevo_id(), archivo=str(origen), cuerpos=["op1.c1"]))
    assert r.estado == "error" and r.mensaje.startswith("No se leyó «origen.omnicad»")
    llamadas = []
    with monkeypatch.context() as m:
        m.setattr(proyecto, "abrir", lambda ruta, *a, **k: llamadas.append(ruta))
        doc.recalcular()
    assert llamadas == []                       # ni siquiera se intentó abrir el archivo
    sdk._permitir_archivo(str(origen))          # alguien la elige en esta PC
    doc.recalcular()
    assert doc.resultados[0].estado == "ok" and len(doc.estado_final.cuerpos) == 1


def test_ruta_de_red_ajena_se_frena_antes_de_resolverla(monkeypatch):
    def prohibido(*_a, **_k):
        raise AssertionError("tocó la ruta de red")
    monkeypatch.setattr(proyecto, "abrir", prohibido)
    monkeypatch.setattr("pathlib.Path.resolve", prohibido)
    with pytest.raises(ErrorOperacion, match="No se leyó «datos.omnicad»"):
        _abrir_origen(r"\\servidor-ajeno\recurso\datos.omnicad")


def test_api_insert_derive_deja_elegida_la_ruta_que_pasa_quien_llama(origen):
    sesion = api.Sesion()
    r = api.llamar(sesion, "insert_derive", {"source_path": str(origen), "bodies": ["op1.c1"]})
    assert r["ok"], r
    otra = Documento()
    otra.agregar(OpDerivacion(otra.nuevo_id(), archivo=str(origen), cuerpos=["op1.c1"]))
    assert otra.resultados[0].estado == "ok"


def test_run_operation_tambien_deja_elegida_la_ruta(origen):
    sesion = api.Sesion()
    r = api.llamar(sesion, "run_operation", {"type": "derivacion",
                                              "params": {"archivo": str(origen), "cuerpos": ["op1.c1"]}})
    assert r["ok"], r


def test_tarjeta_no_acepta_una_ruta_que_nadie_eligio(origen):
    v = {"archivo": str(origen), "cuerpos": ["op1.c1"]}
    with pytest.raises(ErrorComando, match="No se leyó «origen.omnicad»"):
        InsertarDerivacion().construir(v, None)


def _panel(ruta):
    avisos = []
    return SimpleNamespace(valores={"archivo": str(ruta)}, _mostrar=avisos.append), avisos


def test_el_dialogo_de_archivos_no_abre_en_una_ruta_ajena(origen, monkeypatch):
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    vistos = []
    monkeypatch.setattr("omnicad.ui.comandos.derivacion.QFileDialog.getOpenFileName",
                        lambda _padre, _titulo, inicio, _filtro: vistos.append(inicio) or ("", ""))
    panel, _ = _panel(origen)
    InsertarDerivacion()._boton_archivo(panel).click()
    sdk._permitir_archivo(str(origen))
    InsertarDerivacion()._boton_archivo(panel).click()
    assert vistos == ["", str(origen)]


def test_soltar_el_campo_sin_cambiar_la_ruta_no_la_da_por_elegida(origen):
    orden = InsertarDerivacion()
    panel, avisos = _panel(origen)
    orden._ruta_cargada = str(origen)           # la que trajo el diseño al abrir la tarjeta
    orden._teclado_listo(panel)
    assert avisos and avisos[0].startswith("No se leyó «origen.omnicad»")
    assert sdk._aviso_de_ruta(str(origen)) is not None


def test_teclear_otra_ruta_si_la_da_por_elegida(origen, monkeypatch):
    orden = InsertarDerivacion()
    panel, avisos = _panel(origen)
    orden._ruta_cargada = "otro.omnicad"
    monkeypatch.setattr("omnicad.ui.comandos.derivacion._abrir_origen", lambda ruta: (_ for _ in ()).throw(
        ErrorOperacion("corta acá")))
    orden._teclado_listo(panel)
    assert avisos == ["corta acá"] and sdk._aviso_de_ruta(str(origen)) is None
