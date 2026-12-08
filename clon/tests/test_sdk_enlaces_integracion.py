"""P-280: encadenamiento con el historial real, puertos y autorización."""
import json
from threading import Event

import pytest

from omnicad import sdk_ejecutor_nativo as ejecutor
from omnicad import sdk_historial_nativo as historial
from omnicad import sdk_paquetes_nativos as paquetes
from omnicad import sdk_puertos_nativos as puertos
from omnicad import sdk_tareas_nativas as tareas

ORIGEN = "abcdef012345"
CONSUMIDOR = "abcdef012346"
REF = {"job": ORIGEN, "output": "informe"}
CONTENIDO = b'{"valor":5}'
PRODUCTORA = {"engine": "motor", "title": "Producir", "inputs": {},
              "outputs": {"informe": {"format": "json", "label": "Informe"},
                          "extra": {"format": "csv", "label": "Extra", "required": False}},
              "command": ["{informe}"]}
CONSUME = {"engine": "motor", "title": "Analizar",
           "inputs": {"a": {"format": "json", "label": "A", "source": "file"},
                      "b": {"format": "json", "label": "B", "source": "file"}},
           "outputs": {"informe": {"format": "json", "label": "Informe"}},
           "command": ["{a}", "{b}", "{informe}"]}


@pytest.fixture
def origen(tmp_path, monkeypatch):
    raiz = tmp_path / "trabajos"
    monkeypatch.setattr(ejecutor, "carpeta_trabajos", lambda: raiz)
    monkeypatch.setattr(tareas, "_TRABAJOS", {})
    carpeta = raiz / ORIGEN
    (carpeta / "salida").mkdir(parents=True)
    (carpeta / "salida/informe.json").write_bytes(CONTENIDO)
    archivo = historial.Archivo(carpeta, "motor", "producir", PRODUCTORA, "a" * 64, {}, {})
    try:
        archivo.copiar_salidas(carpeta)
        archivo.finalizar("listo", "", "")
    finally:
        archivo.cerrar()
    return archivo.carpeta


def test_encadenar_dos_puertos_y_guardar_procedencia(origen, tmp_path, monkeypatch):
    declarados, _ = puertos.puertos(CONSUME)
    origenes = {"a": REF, "b": REF}
    elegidos = puertos.validar_seleccion(declarados, seleccion=origenes)
    carpeta = tmp_path / "trabajos" / CONSUMIDOR
    carpeta.mkdir()
    argv, salidas = puertos.preparar_archivos(carpeta, CONSUME, paquetes.EXTENSIONES,
                                              tareas.fuentes_entrada(declarados, elegidos), {})
    assert argv == [str(carpeta / "entrada/a.json"), str(carpeta / "entrada/b.json"),
                    str(carpeta / "salida/informe.json")]
    assert (carpeta / "entrada/a.json").read_bytes() == (carpeta / "entrada/b.json").read_bytes() == CONTENIDO
    salidas["informe"].write_bytes(b'{"valor":10}')
    archivo = historial.Archivo(carpeta, "otro", "analizar", CONSUME, "b" * 64, {}, {}, origenes=origenes)
    try:
        archivo.copiar_salidas(carpeta)
        archivo.finalizar("listo", "", "")
    finally:
        archivo.cerrar()
    guardado = tareas.trabajo(CONSUMIDOR)
    assert guardado.datos()["links"] == origenes
    assert guardado.datos()["recovered"] is True
    assert len(tareas.salidas_enlazables()) == 2
    tercer = tmp_path / "tercero.json"
    historial.copiar_salida(origen.parent, {"job": CONSUMIDOR, "output": "informe"}, tercer, "json")
    assert json.loads(tercer.read_bytes())["valor"] == 10
    assert (origen / "salida/informe.json").read_bytes() == CONTENIDO

    # Repetir B usa sus entradas propias aunque se haya dañado A, nunca vuelve al enlace.
    (origen / "salida/informe.json").write_bytes(b'{"valor":9}')
    monkeypatch.setattr(tareas.gestor, "instalados", lambda: {"otro": {
        "sha256": "b" * 64, "manifest": {"tasks": {"analizar": CONSUME}}}})
    monkeypatch.setattr(tareas.gestor, "concedido", lambda _: True)
    monkeypatch.setattr(tareas.gestor, "disponible", lambda: True)
    monkeypatch.setattr(tareas.gestor, "config", lambda _: {})

    def lanzar(*args, **kwargs):
        assert kwargs["origenes"] == origenes
        assert all(r.read_bytes() == CONTENIDO for r in kwargs["entradas"].values())
        return "repetido"

    monkeypatch.setattr(tareas, "_lanzar", lanzar)
    assert tareas.repetir(CONSUMIDOR) == "repetido"


@pytest.mark.parametrize("caso", ["contenido", "ausente", "enlace", "duro"])
def test_rechaza_archivo_de_origen_danado(origen, tmp_path, caso):
    ruta = origen / "salida/informe.json"
    if caso == "contenido":
        ruta.write_bytes(b'{"valor":9}')  # mismo tamaño, SHA distinto
    elif caso == "ausente":
        ruta.unlink()
    else:
        ruta.unlink()
        externo = tmp_path / "externo.json"
        externo.write_bytes(CONTENIDO)
        try:
            if caso == "enlace":
                ruta.symlink_to(externo)
            else:
                ruta.hardlink_to(externo)
        except OSError:
            pytest.skip("Sistema sin enlaces")
    with pytest.raises(ValueError, match="No se pudo copiar"):
        historial.copiar_salida(origen.parent, REF, tmp_path / "copia.json", "json")


@pytest.mark.parametrize("estado", ["fallido", "interrumpido", "cancelado"])
def test_rechaza_origen_no_listo(origen, tmp_path, estado):
    r = historial.recuperar(origen)
    historial._guardar(origen, {**r, "state": estado})
    with pytest.raises(ValueError, match="no está listo"):
        historial.copiar_salida(origen.parent, REF, tmp_path / "copia.json", "json")


def test_formato_puerto_y_cancelacion(origen, tmp_path, monkeypatch):
    destino = tmp_path / "destino"
    with pytest.raises(ValueError, match="formatos"):
        historial.copiar_salida(origen.parent, REF, destino, "csv")
    with pytest.raises(ValueError, match="no está disponible"):
        historial.copiar_salida(origen.parent, {**REF, "output": "extra"}, destino, "csv")
    with pytest.raises(ValueError, match="No existe"):
        historial.copiar_salida(origen.parent, {**REF, "job": "a" * 12}, destino, "json")
    cancelar = Event()
    original = historial._copiar

    def cancelar_copia(*args):
        cancelar.set()
        return original(*args)

    monkeypatch.setattr(historial, "_copiar", cancelar_copia)
    with pytest.raises(InterruptedError):
        historial.copiar_salida(origen.parent, REF, destino, "json", cancelar)
    assert not destino.exists()


def test_rechaza_procedencia_adulterada(origen):
    r = historial.recuperar(origen)
    historial._guardar(origen, {**r, "links": {"desconocido": REF}})
    with pytest.raises(ValueError):
        historial.recuperar(origen)


def test_no_autorizado_no_copia(origen, monkeypatch):
    monkeypatch.setattr(tareas.gestor, "disponible", lambda: True)
    monkeypatch.setattr(tareas.gestor, "instalados", lambda: {"otro": {
        "sha256": "b" * 64, "manifest": {"format": 3, "tasks": {"analizar": CONSUME}}}})
    monkeypatch.setattr(tareas.gestor, "concedido", lambda _: False)
    monkeypatch.setattr(historial, "copiar_salida", lambda *a: pytest.fail("Copió sin autorización"))
    with pytest.raises(PermissionError):
        tareas.iniciar("otro", "analizar", entradas={"a": REF, "b": REF})


def test_cli_entrada_enlazada():
    from omnicad.cli import cmd_plugin, util

    assert cmd_plugin._entradas(["a=@job:abcdef012345:informe", "b=@archivo.csv", "c=c1,c2",
                                 "d=@parametros"]) == {"a": REF, "b": {"file": "archivo.csv"},
                                                       "c": ["c1", "c2"], "d": {"parameters": True}}
    with pytest.raises(util.UsoError):
        cmd_plugin._entradas(["a=@job:../afuera:informe"])


def test_api_no_resuelve_enlace_como_cuerpo(monkeypatch):
    from types import SimpleNamespace

    from omnicad import api

    tarea = {"engine": "motor", "title": "Escalar", "inputs": {"pieza": {"format": "step", "label": "Pieza"}},
             "outputs": {}, "command": ["{pieza}"]}
    monkeypatch.setattr(tareas.gestor, "instalados", lambda: {"motor": {"manifest": {"tasks": {"escalar": tarea}}}})

    def iniciar(plugin, tarea_id, valores, **kwargs):
        assert plugin == "motor" and tarea_id == "escalar"
        assert kwargs["entradas"] == {"pieza": REF}
        return SimpleNamespace(datos=lambda: {"job": CONSUMIDOR})

    monkeypatch.setattr(tareas, "iniciar", iniciar)
    r = api.llamar(api.Sesion(), "start_plugin_task",
                   {"plugin": "motor", "task": "escalar", "inputs": {"pieza": REF}})
    assert r["ok"] and r["result"]["job"] == CONSUMIDOR


def test_geometria_formato_uno_copia_exacta(tmp_path, monkeypatch):
    from omnicad.nucleo import geometria as geo, intercambio

    carpeta = tmp_path / "trabajos" / ORIGEN
    carpeta.mkdir(parents=True)
    antigua = {"engine": "motor", "title": "Caja", "input": None, "output": "step", "command": ["{salida}"]}
    intercambio.escribir_step(geo.caja(10, 20, 30), carpeta / "salida.step")
    original = (carpeta / "salida.step").read_bytes()
    archivo = historial.Archivo(carpeta, "motor", "caja", antigua, "a" * 64, {}, {})
    try:
        archivo.copiar_salidas(carpeta)
        archivo.finalizar("listo", "", "")
    finally:
        archivo.cerrar()
    monkeypatch.setattr(ejecutor, "carpeta_trabajos", lambda: carpeta.parent)
    declarados = {"pieza": {"format": "step", "label": "Pieza", "required": True, "multiple": False}}
    ref = {**REF, "output": "salida"}
    fuente = tareas.fuentes_entrada(declarados, {"pieza": ref})["pieza"]
    ruta = tmp_path / "copia.step"
    fuente(ruta)
    assert ruta.read_bytes() == original
    assert geo.volumen(tareas.leer_resultado(ruta, "step")) == pytest.approx(6000)
