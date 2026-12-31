# -*- coding: utf-8 -*-
"""B-2470: un diseño guardado con otra versión (u otro código) se abre con lo guardado, sin recalcular lo lento, y el
documento lo sabe; el primer cambio que recalcule algo rehace TODO con la versión de ahora."""
import json
import time
import zipfile

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from omnicad import api
from omnicad.io_archivos import proyecto
from omnicad.nucleo import aislado, intercambio
from omnicad.nucleo import geometria as geo
from omnicad.timeline import documento, operaciones
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal

VIEJA = "0.0.0-otra"


@pytest.fixture(autouse=True)
def _aislar(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "datos"))
    yield
    aislado.cerrar_trabajador()


def _reemplazar(ruta, miembro, datos):
    with zipfile.ZipFile(ruta) as z:
        todo = {n: z.read(n) for n in z.namelist()}
    todo[miembro] = datos
    with zipfile.ZipFile(ruta, "w", zipfile.ZIP_DEFLATED) as z:
        for n, d in todo.items():
            z.writestr(n, d)


def _cambiar_forma(ruta, indice, forma, tmp_path):
    """Pone `forma` en el lugar `indice` del BREP guardado: como si la versión que guardó calculara eso ahí."""
    viejo, nuevo = tmp_path / "viejo.brep", tmp_path / "nuevo.brep"
    with zipfile.ZipFile(ruta) as z:
        viejo.write_bytes(z.read("cache/cuerpos.brep"))
    partes = intercambio.partes_de_brep(viejo)
    partes[indice] = forma
    intercambio.escribir_brep(geo.compuesto(partes), nuevo)
    _reemplazar(ruta, "cache/cuerpos.brep", nuevo.read_bytes())


def _guardado(tmp_path, monkeypatch, version=VIEJA, segundos=0):
    """Una caja con empalme (cuerpo ya modificado por un paso anterior), un cilindro y un parámetro."""
    s = api.Sesion()
    assert api.llamar(s, "create_parameter", {"name": "largo", "expression": "30"})["ok"]
    assert api.llamar(s, "create_box", {"length": "largo", "width": 20, "height": 10})["ok"]
    assert api.llamar(s, "fillet", {"edges": ">Z", "radius": 3})["ok"]
    assert api.llamar(s, "create_cylinder", {"radius": 5, "height": 20, "x": 60})["ok"]
    ruta = tmp_path / "pieza.omnicad"
    with monkeypatch.context() as m:
        m.setattr(proyecto, "VERSION", version)
        m.setattr(documento, "_SEGUNDOS_CACHE", segundos)
        proyecto.guardar(s.doc, ruta)
    return ruta, s.doc


def _medidas(doc):
    return sorted((round(geo.volumen(c.forma), 4), [round(float(x), 4) for p in geo.caja_envolvente(c.forma) for x in p])
                  for c in doc.estado_final.cuerpos.values())


def _volumenes(doc):
    return sorted(round(geo.volumen(c.forma)) for c in doc.estado_final.cuerpos.values())


def _vieja_con_geometria_distinta(tmp_path, monkeypatch, **opciones):
    """Guardado por «otra versión» cuyo empalme daba otra cosa (una caja de 60): sirve para ver qué se muestra."""
    ruta, original = _guardado(tmp_path, monkeypatch, **opciones)
    _cambiar_forma(ruta, 0, geo.caja(60, 20, 10), tmp_path)
    return ruta, original


@pytest.mark.parametrize("caso", ["otra_version", "otro_codigo"])
def test_se_abre_con_lo_guardado_sin_ejecutar_pasos(tmp_path, monkeypatch, caso):
    ruta, _ = _vieja_con_geometria_distinta(tmp_path, monkeypatch,
                                            version=VIEJA if caso == "otra_version" else proyecto.VERSION)
    if caso == "otro_codigo":
        monkeypatch.setattr(proyecto, "_huella_codigo", lambda: "otro código")

    def ejecutar(*a, **k):
        pytest.fail("Abrir ejecutó un paso.")

    original_bytes = ruta.read_bytes()
    with monkeypatch.context() as m:
        for clase in operaciones.TIPOS_OPERACION.values():
            m.setattr(clase, "ejecutar", ejecutar)
        doc = proyecto.abrir(ruta)
    assert 60 * 20 * 10 in _volumenes(doc)
    assert doc.calculado_con and not doc.modificado and doc.piezas_distintas == 0
    aviso = doc.aviso_otra_version()
    assert "\n" not in aviso and (VIEJA if caso == "otra_version" else "otra copia") in aviso and len(aviso) <= 60
    assert ruta.read_bytes() == original_bytes


@pytest.mark.parametrize("caso", ["misma", "otra_receta", "otro_formato", "danada", "sin_cache"])
def test_lo_que_no_vale_se_recalcula_como_siempre(tmp_path, monkeypatch, caso):
    ruta, original = _guardado(tmp_path, monkeypatch, version=proyecto.VERSION if caso == "misma" else VIEJA)
    if caso != "misma":
        _cambiar_forma(ruta, 0, geo.caja(60, 20, 10), tmp_path)
    with zipfile.ZipFile(ruta) as z:
        receta, meta = z.read("receta.json"), json.loads(z.read("cache/pasos.json"))
    if caso == "otra_receta":
        _reemplazar(ruta, "receta.json", receta + b" ")
    elif caso == "otro_formato":
        _reemplazar(ruta, "cache/pasos.json", json.dumps(meta | {"version": 99}).encode())
    elif caso == "danada":
        _reemplazar(ruta, "cache/cuerpos.brep", b"no es un brep")
    elif caso == "sin_cache":
        _reemplazar(ruta, "cache/pasos.json", b"{")
    doc = proyecto.abrir(ruta)
    assert doc.calculado_con is None and doc.aviso_otra_version() == ""
    assert _medidas(doc) == _medidas(original)


def test_si_la_via_rapida_falla_cae_sola_al_camino_de_siempre(tmp_path, monkeypatch):
    ruta, original = _vieja_con_geometria_distinta(tmp_path, monkeypatch)
    desde_dict = documento.Documento.desde_dict

    def falla_con_cache(receta, cache=None, **opciones):
        if cache is not None:
            raise RuntimeError("caché imposible")
        return desde_dict(receta, cache, **opciones)

    monkeypatch.setattr(documento.Documento, "desde_dict", falla_con_cache)
    doc = proyecto.abrir(ruta)
    assert doc.calculado_con is None and _medidas(doc) == _medidas(original)


def _paso(doc, tipo):
    return next(o for o in doc.operaciones if o.TIPO == tipo)


def _editar_parametro(s):
    return api.llamar(s, "set_parameter", {"name": "largo", "expression": "40"})


def _editar_cilindro(s):
    return api.llamar(s, "edit_feature", {"feature": s.doc.operaciones[-1].id, "params": {"radio": "7"}})


CAMBIOS = {
    "agregar": lambda s: api.llamar(s, "create_box", {"length": 3, "width": 3, "height": 3, "x": 100}),
    "parametro": _editar_parametro,
    "editar_el_ultimo": _editar_cilindro,
    "suprimir": lambda s: api.llamar(s, "suppress_feature", {"feature": s.doc.operaciones[-1].id}),
    "eliminar": lambda s: api.llamar(s, "delete_feature", {"feature": s.doc.operaciones[-1].id}),
    "avanzar_el_marcador": lambda s: (api.llamar(s, "set_marker", {"position": len(s.doc.operaciones) - 1}),
                                      api.llamar(s, "set_marker", {"position": len(s.doc.operaciones)}))[1],
}


@pytest.mark.parametrize("cambio", CAMBIOS)
def test_el_primer_cambio_da_lo_mismo_que_recalcular_todo(tmp_path, monkeypatch, cambio):
    ruta, _ = _vieja_con_geometria_distinta(tmp_path, monkeypatch)
    s = api.Sesion(proyecto.abrir(ruta))
    r = CAMBIOS[cambio](s)
    assert r["ok"], r
    assert s.doc.calculado_con is None
    assert _medidas(s.doc) == _medidas(documento.Documento.desde_dict(s.doc.a_dict()))
    assert 60 * 20 * 10 not in _volumenes(s.doc)          # nada de lo viejo quedó mezclado
    assert any("recalculó entero" in a for a in r.get("avisos", [])), r


def test_retroceder_el_marcador_no_recalcula(tmp_path, monkeypatch):
    ruta, _ = _vieja_con_geometria_distinta(tmp_path, monkeypatch)
    doc = proyecto.abrir(ruta)
    doc.mover_marcador(len(doc.operaciones) - 1)
    assert doc.calculado_con and 60 * 20 * 10 in _volumenes(doc)


def test_un_cambio_que_no_recalcula_deja_lo_guardado(tmp_path, monkeypatch):
    ruta, _ = _vieja_con_geometria_distinta(tmp_path, monkeypatch)
    doc = proyecto.abrir(ruta)
    doc.renombrar(doc.operaciones[0].id, "Base")
    assert doc.calculado_con and 60 * 20 * 10 in _volumenes(doc)


def test_guardar_sin_recalcular_no_hace_pasar_lo_viejo_por_actual(tmp_path, monkeypatch):
    ruta, _ = _vieja_con_geometria_distinta(tmp_path, monkeypatch)
    doc = proyecto.abrir(ruta)
    monkeypatch.setattr(documento, "_SEGUNDOS_CACHE", 0)      # los pasos de juguete tardan menos que el umbral
    proyecto.guardar(doc, tmp_path / "otra.omnicad")
    otra = proyecto.abrir(tmp_path / "otra.omnicad")
    assert otra.calculado_con == doc.calculado_con and 60 * 20 * 10 in _volumenes(otra)
    otra.olvidar_memoria()
    otra.recalcular(0)
    proyecto.guardar(otra, tmp_path / "al_dia.omnicad")
    assert proyecto.abrir(tmp_path / "al_dia.omnicad").calculado_con is None


@pytest.mark.parametrize("cambiado", [False, True])
def test_sin_pasos_lentos_solo_avisa_si_algo_cambio(tmp_path, monkeypatch, cambiado):
    ruta, original = _guardado(tmp_path, monkeypatch, segundos=1e9)
    if cambiado:
        _cambiar_forma(ruta, 0, geo.caja(60, 20, 10), tmp_path)
    doc = proyecto.abrir(ruta)
    assert _medidas(doc) == _medidas(original)                 # no hay nada guardado por paso: se calcula
    assert (doc.calculado_con is not None) == cambiado == bool(doc.aviso_otra_version())
    assert ("1 pieza cambió" in doc.aviso_otra_version()) == cambiado


def test_mcp_informa_y_recalcula(tmp_path, monkeypatch):
    ruta, original = _vieja_con_geometria_distinta(tmp_path, monkeypatch)
    s = api.Sesion()
    r = api.llamar(s, "open_document", {"path": str(ruta)})
    assert r["result"]["computed_with"] == VIEJA and r["result"]["changed_bodies"] == 0
    assert any("recompute_all" in a for a in r["avisos"])
    assert api.llamar(s, "recompute_all", {})["ok"]
    assert "computed_with" not in api.llamar(s, "get_scene_info", {})["result"]
    assert _medidas(s.doc) == _medidas(original)


def test_uno_grande_lo_abre_el_proceso_aparte_y_al_editar_da_lo_mismo(tmp_path, monkeypatch):
    ruta, _ = _vieja_con_geometria_distinta(tmp_path, monkeypatch)
    monkeypatch.setattr(aislado, "UMBRAL_PREVUELO_PARAMETROS", 1)
    aislado.cerrar_trabajador()
    doc = proyecto.abrir(ruta)
    assert doc.calculado_con and 60 * 20 * 10 in _volumenes(doc)
    aislado.precalentar(doc.a_dict(), doc)
    s = api.Sesion(doc)
    assert _editar_cilindro(s)["ok"]
    assert doc.calculado_con is None and 60 * 20 * 10 not in _volumenes(doc)
    assert _medidas(doc) == _medidas(documento.Documento.desde_dict(doc.a_dict()))


def test_la_ventana_avisa_en_un_renglon_y_calcula_a_pedido(tmp_path, monkeypatch):
    ruta, original = _vieja_con_geometria_distinta(tmp_path, monkeypatch)
    app = QApplication.instance() or QApplication([])
    v = VentanaPrincipal(api.Sesion().doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"),
                                                                        QSettings.IniFormat)))
    v.show()
    try:
        v.abrir_ruta(str(ruta), aparte=False)
        aviso = v.area.toast
        assert aviso.isVisible() and aviso.texto.text() == v.doc.aviso_otra_version()
        assert "Calcular todo" in aviso.enlace.text()
        aviso.enlace.linkActivated.emit("#")
        assert not aviso.isVisible() and v.doc.calculado_con is None
        assert _medidas(v.doc) == _medidas(original)
    finally:
        for p in v._pestanas:
            p.doc.modificado = False
        v.close()
        v.deleteLater()
        app.processEvents()


def test_en_la_ventana_editar_uno_grande_calcula_aparte_y_da_lo_mismo(tmp_path, monkeypatch):
    """El primer cambio difiere dos cálculos (rehacer todo y el cambio): la ventana los hace en otro hilo, uno tras otro."""
    ruta, _ = _vieja_con_geometria_distinta(tmp_path, monkeypatch)
    app = QApplication.instance() or QApplication([])
    v = VentanaPrincipal(api.Sesion().doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"),
                                                                        QSettings.IniFormat)))
    v.show()
    try:
        v.abrir_ruta(str(ruta), aparte=False)
        monkeypatch.setattr(aislado, "UMBRAL_PREVUELO_PARAMETROS", 1)
        cilindro = v.doc.operaciones[-1].id
        v._cambio_aparte(lambda: v.doc.suprimir(cilindro) or True)
        limite = time.monotonic() + 60
        while (v.timeline.espera.isVisible() or not v.doc.operaciones[-1].suprimida) and time.monotonic() < limite:
            QTest.qWait(20)
        assert v.doc.operaciones[-1].suprimida and v.doc.calculado_con is None
        assert _medidas(v.doc) == _medidas(documento.Documento.desde_dict(v.doc.a_dict()))
        assert 60 * 20 * 10 not in _volumenes(v.doc) and not v.area.toast.isVisible()
    finally:
        for p in v._pestanas:
            p.doc.modificado = False
        v.close()
        v.deleteLater()
        app.processEvents()
