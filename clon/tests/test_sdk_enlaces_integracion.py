"""P-280: encadenamiento con el historial real, puertos y autorización."""
import hashlib
import json
from threading import Event

import pytest
from test_sdk_ejecutor_nativo import NATIVO, PY, _entorno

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
        for n, copiar in kwargs["entradas"].items():
            ruta = tmp_path / f"repetido_{n}.json"
            copiar(ruta)
            assert ruta.read_bytes() == CONTENIDO
        return "repetido"

    monkeypatch.setattr(tareas, "_lanzar", lanzar)
    assert tareas.repetir(CONSUMIDOR) == "repetido"


def test_dos_puertos_con_trabajos_distintos(origen, tmp_path):
    fuente = origen.parent.parent / "trabajos" / "abcdef012347"
    (fuente / "salida").mkdir(parents=True)
    (fuente / "salida/informe.json").write_bytes(b'{"valor":7}')
    archivo = historial.Archivo(fuente, "motor", "producir", PRODUCTORA, "c" * 64, {}, {})
    try:
        archivo.copiar_salidas(fuente)
        archivo.finalizar("listo", "", "")
    finally:
        archivo.cerrar()
    declarados, _ = puertos.puertos(CONSUME)
    ref_b = {"job": "abcdef012347", "output": "informe"}
    elegidos = puertos.validar_seleccion(declarados, seleccion={"a": REF, "b": ref_b})
    carpeta = tmp_path / "trabajos" / CONSUMIDOR
    carpeta.mkdir()
    puertos.preparar_archivos(carpeta, CONSUME, paquetes.EXTENSIONES,
                              tareas.fuentes_entrada(declarados, elegidos), {})
    assert (carpeta / "entrada/a.json").read_bytes() == CONTENIDO
    assert (carpeta / "entrada/b.json").read_bytes() == b'{"valor":7}'


def test_combina_manual_y_enlace(origen, tmp_path):
    manual = tmp_path / "manual.json"
    manual.write_bytes(b'{"valor":1}')
    declarados, _ = puertos.puertos(CONSUME)
    elegidos = puertos.validar_seleccion(declarados, seleccion={"a": REF, "b": {"file": str(manual)}})
    carpeta = tmp_path / "trabajos" / CONSUMIDOR
    carpeta.mkdir()
    puertos.preparar_archivos(carpeta, CONSUME, paquetes.EXTENSIONES,
                              tareas.fuentes_entrada(declarados, elegidos), {})
    assert (carpeta / "entrada/a.json").read_bytes() == CONTENIDO
    assert (carpeta / "entrada/b.json").read_bytes() == b'{"valor":1}'


def test_rechaza_puerto_desconocido_con_enlace():
    declarados, _ = puertos.puertos(CONSUME)
    with pytest.raises(ValueError, match="desconocido"):
        puertos.validar_seleccion(declarados, seleccion={"nope": REF})


@pytest.mark.parametrize("caso, mensaje", [("contenido", "modificada"), ("ausente", "No se pudo copiar"),
                                           ("enlace", "No se pudo copiar"), ("duro", "No se pudo copiar")])
def test_rechaza_archivo_de_origen_danado(origen, tmp_path, caso, mensaje):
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
    with pytest.raises(ValueError, match=mensaje):
        historial.copiar_salida(origen.parent, REF, tmp_path / "copia.json", "json")


@pytest.mark.parametrize("estado", ["preparando", "corriendo", "fallido", "interrumpido", "cancelado"])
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


def test_formato_uno_consume_enlace(origen, tmp_path):
    antigua = {"engine": "motor", "title": "Consumir", "input": "json", "output": None, "command": ["{entrada}"]}
    declarados, _ = puertos.puertos(antigua)
    elegidos = puertos.validar_seleccion(declarados, seleccion={"entrada": REF})
    carpeta = tmp_path / "trabajos" / CONSUMIDOR
    carpeta.mkdir()
    puertos.preparar_archivos(carpeta, antigua, paquetes.EXTENSIONES,
                              tareas.fuentes_entrada(declarados, elegidos), {})
    assert (carpeta / "entrada.json").read_bytes() == CONTENIDO


def test_rechaza_cambio_durante_copia(origen, tmp_path, monkeypatch):
    original = historial._copiar

    def cambiado(*args, **kwargs):
        resultado = original(*args, **kwargs)
        resultado[1] = "0" * 64  # el origen cambió mientras se copiaba
        return resultado

    monkeypatch.setattr(historial, "_copiar", cambiado)
    with pytest.raises(ValueError, match="modificada"):
        historial.copiar_salida(origen.parent, REF, tmp_path / "copia.json", "json")


def _consumidor_autorizado(monkeypatch, tmp_path):
    tarea = {**CONSUME, "inputs": {"a": CONSUME["inputs"]["a"]}, "command": ["{a}", "{informe}"]}
    registro = {"sha256": "b" * 64, "manifest": {"format": 3, "permissions": ["motores", "datos"],
                "engines": {"motor": "engines/motor.exe"}, "tasks": {"analizar": tarea}}}
    monkeypatch.setattr(tareas.gestor, "instalados", lambda: {"otro": registro})
    monkeypatch.setattr(tareas.gestor, "concedido", lambda _: True)
    monkeypatch.setattr(tareas.gestor, "disponible", lambda: True)
    monkeypatch.setattr(tareas.gestor, "config", lambda _: {})
    monkeypatch.setattr(tareas.gestor, "extraccion", lambda _: tmp_path)
    monkeypatch.setattr(tareas.gestor, "carpeta", lambda: tmp_path)
    monkeypatch.setattr(ejecutor, "Ejecucion", lambda *a, **k: pytest.fail("Se lanzó el motor"))
    return tarea


def _sin_trabajo_nuevo(tmp_path):
    assert {p.name for p in (tmp_path / "trabajos").iterdir()} == {ORIGEN}
    assert {p.name for p in (tmp_path / "trabajos_persistentes").iterdir()} == {ORIGEN}


@pytest.mark.parametrize("caso, mensaje", [("vacia", "JSON inválido"), ("mal_formada", "JSON inválido"),
                                           ("enorme", "No se pudo copiar")])
def test_entrada_enlazada_invalida_no_lanza(origen, tmp_path, monkeypatch, caso, mensaje):
    _consumidor_autorizado(monkeypatch, tmp_path)
    esperado = b"" if caso == "vacia" else b"no es json"
    if caso == "enorme":
        monkeypatch.setitem(paquetes.REGISTRO_FORMATOS["json"], "tope_bytes", len(CONTENIDO))
        esperado = CONTENIDO + b" "
        monkeypatch.setattr(historial, "_copiar", lambda *a: pytest.fail("Leyó una entrada sobre el tope"))
    else:
        # Inventario coherente con los bytes: el lector estricto es la última barrera.
        registro = historial.recuperar(origen)
        registro["outputs"]["informe"] = [len(esperado), hashlib.sha256(esperado).hexdigest()]
        historial._guardar(origen, registro)
    ruta = origen / "salida/informe.json"
    ruta.write_bytes(esperado)
    with pytest.raises(ValueError, match=mensaje) as error:
        tareas.iniciar("otro", "analizar", entradas={"a": REF})
    assert len(str(error.value).splitlines()) == 1 and "Traceback" not in str(error.value)
    assert ruta.read_bytes() == esperado
    _sin_trabajo_nuevo(tmp_path)


def test_cancelacion_a_mitad_de_copia_no_lanza(origen, tmp_path, monkeypatch):
    _consumidor_autorizado(monkeypatch, tmp_path)
    cancelar, bloques = Event(), []
    monkeypatch.setattr(paquetes, "BLOQUE", 2)
    original = historial.hashlib.sha256

    class Suma:
        def __init__(self):
            self.suma = original()

        def update(self, bloque):
            self.suma.update(bloque)
            bloques.append(len(bloque))
            cancelar.set()

        def hexdigest(self):
            return self.suma.hexdigest()

    monkeypatch.setattr(historial.hashlib, "sha256", lambda: Suma())
    with pytest.raises(InterruptedError, match="Tarea cancelada") as error:
        tareas.iniciar("otro", "analizar", entradas={"a": REF}, cancelacion=cancelar)
    assert bloques == [2]
    assert len(str(error.value).splitlines()) == 1 and "Traceback" not in str(error.value)
    assert (origen / "salida/informe.json").read_bytes() == CONTENIDO
    _sin_trabajo_nuevo(tmp_path)


@NATIVO
def test_motores_encadenados_mcp_cli(tmp_path, monkeypatch):
    from omnicad import api
    from omnicad.cli import main

    limites = {"seconds": 30, "memory_mb": 256, "disk_mb": 16}
    producir = {**PRODUCTORA, "command": ["producir", "{informe}"], "limits": limites}
    analizar = {"engine": "motor", "title": "Analizar",
                "inputs": {"origen": {"format": "json", "label": "Origen", "source": "file"}},
                "outputs": {"informe": {"format": "json", "label": "Informe"}},
                "command": ["analizar", "{origen}", "{informe}"], "limits": limites}
    paquete = tmp_path / "paquete"
    motor = paquete / "engines/motor.exe"
    motor.parent.mkdir(parents=True)
    motor.write_bytes(b"motor")
    inventario = {"engines/motor.exe": hashlib.sha256(b"motor").hexdigest()}
    registros = {
        n: {"sha256": h * 64, "manifest": {"format": 3, "permissions": ["motores", "datos"],
             "engines": {"motor": "engines/motor.exe"}, "tasks": {id_tarea: declaracion}, "files": inventario}}
        for n, h, id_tarea, declaracion in (("motor", "a", "producir", producir),
                                            ("otro", "b", "analizar", analizar))}
    monkeypatch.setattr(tareas.gestor, "instalados", lambda: registros)
    monkeypatch.setattr(tareas.gestor, "concedido", lambda n: n in registros)
    monkeypatch.setattr(tareas.gestor, "disponible", lambda: True)
    monkeypatch.setattr(tareas.gestor, "config", lambda _: {})
    monkeypatch.setattr(tareas.gestor, "extraccion", lambda _: paquete)
    monkeypatch.setattr(tareas.gestor, "carpeta", lambda: tmp_path)
    monkeypatch.setattr(ejecutor, "carpeta_trabajos", lambda: tmp_path / "trabajos")
    monkeypatch.setattr(tareas, "_TRABAJOS", {})
    ejecucion_real = ejecutor.Ejecucion
    codigo = """import json, sys
from pathlib import Path
if sys.argv[1] == "producir":
    Path(sys.argv[2]).write_bytes(b'{"valor":5}')
else:
    anterior = json.loads(Path(sys.argv[2]).read_bytes())
    Path(sys.argv[3]).write_text(json.dumps({"valor": anterior["valor"] * 2}), encoding="utf-8")
"""

    def ejecutar(ruta, argv, carpeta, entorno, limites_job, **opciones):
        return ejecucion_real([PY, "-c", codigo, *argv[1:]], carpeta, _entorno(carpeta), limites_job, **opciones)

    # Sin el aislamiento real del sistema (en Linux lo tapa AppArmor; sus pruebas están en test_sdk_aislamiento_linux).
    monkeypatch.setattr(ejecutor.aislamiento, "usa_job_object", lambda: True)
    monkeypatch.setattr(ejecutor.custodia, "EjecucionCustodiada", ejecutar)
    # El motor es el Python del venv, que el AppContainer real no puede leer: sus pruebas están en test_sdk_contenedor_windows.
    monkeypatch.setattr(ejecutor.aislamiento, "usa_appcontainer", lambda: False)
    sesion = api.Sesion()
    a = api.llamar(sesion, "start_plugin_task", {"plugin": "motor", "task": "producir"})
    assert a["ok"], a
    job_a = a["result"]["job"]
    assert tareas.trabajo(job_a).esperar(30) == "listo"
    tareas._TRABAJOS.clear()
    del registros["motor"]  # El productor ya no está instalado; solo quedan sus copias.
    ref_a = {"job": job_a, "output": "informe"}
    b = api.llamar(sesion, "start_plugin_task", {"plugin": "otro", "task": "analizar",
                                                "inputs": {"origen": ref_a}})
    assert b["ok"], b
    job_b = b["result"]["job"]
    trabajo_b = tareas.trabajo(job_b)
    assert trabajo_b.esperar(30) == "listo"
    assert trabajo_b.datos()["links"] == {"origen": ref_a}
    carpeta_b = tareas._base_historial() / job_b
    assert historial.verificar(carpeta_b, historial.recuperar(carpeta_b), 0)["origen"].read_bytes() == CONTENIDO
    r = api.llamar(sesion, "read_plugin_task_output", {"job": job_b, "output": "informe"})
    assert r["ok"] and r["result"]["value"]["valor"] == 10
    previos = {t.id for t in tareas.trabajos()}
    assert main(["plugin-task", "otro", "analizar", "--input", f"origen=@job:{job_b}:informe", "--json"]) == 0
    [job_c] = {t.id for t in tareas.trabajos()} - previos
    r = api.llamar(sesion, "read_plugin_task_output", {"job": job_c, "output": "informe"})
    assert r["ok"] and r["result"]["value"]["valor"] == 20
