"""Integración P-282: historial, cola y caché reales; el motor es simulado."""
import hashlib
import json
import time
from pathlib import Path
from threading import Event

import pytest

from omnicad import api
from omnicad import sdk_cola_nativa as cola
from omnicad import sdk_ejecutor_nativo as ejecutor
from omnicad import sdk_gestor_nativo as gestor
from omnicad import sdk_historial_nativo as historial
from omnicad import sdk_optimizacion_nativa as optimizacion
from omnicad import sdk_tareas_nativas as tareas

TAREA = {"engine": "motor", "title": "Calcular",
         "inputs": {"tabla": {"format": "csv", "label": "Tabla", "source": "file"}},
         "outputs": {"informe": {"format": "json", "label": "Informe"}},
         "args": {"pasos": {"type": "int", "label": "Pasos", "default": 3, "min": 1, "max": 5}},
         "command": ["{tabla}", "{informe}", "{pasos}"]}


@pytest.fixture
def entorno(tmp_path, monkeypatch):
    estado = {"concedido": True, "config": {}, "motores": [], "entradas": [], "pausa": False}
    entrada = tmp_path / "tabla.csv"
    entrada.write_bytes(b"a\n5\n")
    raiz = tmp_path / "trabajos"
    paquete = tmp_path / "paquete"
    paquete.mkdir()
    (paquete / "motor.exe").write_bytes(b"motor")
    monkeypatch.setattr(ejecutor, "carpeta_trabajos", lambda: raiz)
    monkeypatch.setattr(gestor, "carpeta", lambda: tmp_path / "plugins")
    monkeypatch.setattr(gestor, "extraccion", lambda _: paquete)
    monkeypatch.setattr(gestor, "disponible", lambda: True)
    monkeypatch.setattr(gestor, "concedido", lambda _: estado["concedido"])
    monkeypatch.setattr(gestor, "config", lambda _: dict(estado["config"]))
    monkeypatch.setattr(gestor, "instalados", lambda: {"motor": {"sha256": "a" * 64, "manifest": {
        "format": 3, "engines": {"motor": "motor.exe"}, "tasks": {"calcular": TAREA},
        "permissions": ["motores", "datos"], "files": {"motor.exe": hashlib.sha256(b"motor").hexdigest()}}}})
    # P-271: en esta prueba el motor es simulado; se toma la vía de Windows (Job Object) sin backend real.
    monkeypatch.setattr(ejecutor.aislamiento, "usa_job_object", lambda: True)
    monkeypatch.setattr(ejecutor.aislamiento, "usa_appcontainer", lambda: False)   # el AppContainer real: sus pruebas
    monkeypatch.setattr(tareas, "_TRABAJOS", {})
    monkeypatch.setattr(optimizacion, "_VIVOS", {})

    class Motor:
        codigo, progreso, salida_motor, mensaje = 0, None, "", ""

        def __init__(self, argv, carpeta):
            self.carpeta = carpeta
            self.estado = "corriendo" if estado["pausa"] else "terminado"
            self.fin = Event()
            if self.estado == "terminado":
                self.fin.set()
            estado["entradas"].append(Path(argv[1]).read_bytes())
            Path(argv[2]).write_text(json.dumps({"error": (int(argv[3]) - 3)**2}), encoding="utf-8")
            estado["motores"].append(self)

        def esperar(self, timeout=None):
            self.fin.wait(timeout)
            return self.estado

        def cancelar(self):
            self.estado = "cancelado"
            self.fin.set()

        def descartar(self):
            pass

    monkeypatch.setattr(ejecutor.custodia, "EjecucionCustodiada",
                        lambda _ruta, argv, carpeta, *_a, **_k: Motor(argv, carpeta))
    t = tareas.iniciar("motor", "calcular", entradas={"tabla": {"file": str(entrada)}})
    assert t.esperar(5) == "listo"
    return estado, entrada, raiz, t.id


def _hasta(condicion, segundos=10):
    fin = time.monotonic() + segundos
    while not condicion():
        assert time.monotonic() < fin
        time.sleep(0.02)


def _final(id_):
    _hasta(lambda: optimizacion.consultar(id_)["state"] != "corriendo")
    return optimizacion.consultar(id_)


def test_optimo_cache_y_copias(entorno):
    estado, entrada, _, job = entorno
    entrada.write_bytes(b"a\n9\n")
    r = optimizacion.iniciar(job, {"pasos": [1, 2, 3, 4, 5]}, "informe", "error", usar_cache=True)
    r = _final(r["optimization"])
    assert r["state"] == "listo" and len(r["rows"]) == 5
    assert r["best"]["args"]["pasos"] == 3 and r["best"]["value"] == 0
    assert len(estado["motores"]) == 6 and estado["entradas"] == [b"a\n5\n"] * 6
    segundo = optimizacion.iniciar(job, {"pasos": [1, 2, 3, 4, 5]}, "informe", "error", usar_cache=True)
    segundo = _final(segundo["optimization"])
    assert segundo["best"]["value"] == 0 and len(estado["motores"]) == 6
    ids = {f["job"] for f in r["rows"]}
    for f in segundo["rows"]:
        assert f["job"] not in ids
        t = tareas.trabajo(f["job"])
        assert t.datos()["cache_hit"] and t.datos()["cache_source"] in ids
    assert len(optimizacion.listar()) == 2


def test_cancelar_en_cola(entorno):
    estado, _, raiz, job = entorno
    turno = cola.Turno(cola.raiz(raiz), "abcdefabcdef", exclusivo=True)
    assert turno.intentar()
    id_ = optimizacion.iniciar(job, {"pasos": [1, 2]}, "informe", "error")["optimization"]
    try:
        _hasta(lambda: bool(optimizacion.consultar(id_)["rows"]) and
               optimizacion.consultar(id_)["rows"][0]["job"] is not None)
        optimizacion.cancelar(id_)
        r = _final(id_)
        assert r["state"] == "cancelado" and r["rows"][0]["state"] == "cancelado"
        assert len(r["rows"]) == 1 and len(estado["motores"]) == 1
    finally:
        turno.cerrar()
        optimizacion.cancelar(id_)


def test_tiempo_motor_activo(entorno):
    estado, _, _, job = entorno
    estado["pausa"] = True
    id_ = optimizacion.iniciar(job, {"pasos": [1, 2]}, "informe", "error", max_segundos=1)["optimization"]
    try:
        r = _final(id_)
        assert r["state"] == "tiempo" and len(r["rows"]) == 1
        assert r["rows"][0]["state"] == "cancelado" and len(estado["motores"]) == 2
    finally:
        optimizacion.cancelar(id_)


def test_recuperar_informe_interrumpido(entorno):
    _, _, _, job = entorno
    r = optimizacion.iniciar(job, {"pasos": [1]}, "informe", "error")
    id_ = r["optimization"]
    terminado = _final(id_)
    carpeta = optimizacion.raiz() / id_
    registro = optimizacion._leer(carpeta)
    _hasta(lambda: id_ not in optimizacion._VIVOS)
    historial._guardar(carpeta, {**registro, "state": "corriendo"})
    recuperado = optimizacion.consultar(id_)
    assert recuperado["state"] == "interrumpido"
    assert recuperado["rows"] == terminado["rows"] and recuperado["best"] == terminado["best"]


def test_api_y_cli(entorno, capsys):
    _, _, _, job = entorno
    from omnicad.cli import main
    sesion = api.Sesion()
    r = api.llamar(sesion, "start_plugin_optimization", {
        "job": job, "grid": {"pasos": [2, 3]}, "output": "informe", "metric": "error"})
    assert r["ok"], r
    id_ = r["result"]["optimization"]
    assert _final(id_)["best"]["value"] == 0
    assert api.llamar(sesion, "get_plugin_optimization", {"optimization": id_})["result"]["best"]["value"] == 0
    assert main(["plugin-optimize", job, "--grid", '{"pasos":[1,3]}', "--output", "informe",
                 "--metric", "error", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["result"]["best"]["value"] == 0
    assert main(["plugin-optimization", id_, "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["result"]["optimization"] == id_


def test_revocacion_conserva_mejor_y_no_lanza(entorno):
    estado, _, _, job = entorno
    estado["pausa"] = True
    id_ = optimizacion.iniciar(job, {"pasos": [2, 3, 4]}, "informe", "error")["optimization"]
    try:
        _hasta(lambda: len(estado["motores"]) == 2)
        motor = estado["motores"][1]
        estado["concedido"] = False
        motor.estado = "terminado"
        motor.fin.set()
        r = _final(id_)
        assert r["state"] == "fallido" and r["best"]["value"] == 1
        assert r["rows"][0]["job"] is not None and r["rows"][1]["job"] is None
        assert len(estado["motores"]) == 2
    finally:
        optimizacion.cancelar(id_)


def test_tarjeta_optimizacion(entorno):
    from PySide6.QtWidgets import QApplication

    from omnicad.ui.dialogo_optimizacion_nativa import DialogoOptimizacionNativa

    _, _, _, job = entorno
    app = QApplication.instance() or QApplication([])
    dlg = DialogoOptimizacionNativa(job, TAREA)
    assert not dlg.boton_ok.isEnabled() and "medida" in dlg.estado.text()     # UX-7: gris con motivo
    dlg.valores.setText("1, 2, 3")
    dlg.medida.setText("error")
    assert dlg.boton_ok.isEnabled()
    try:
        dlg._aceptar()
        fin = time.monotonic() + 10
        while not dlg._terminado:
            assert time.monotonic() < fin
            app.processEvents()
            time.sleep(0.02)
        assert dlg.informe["best"]["value"] == 0
        assert dlg.tabla.rowCount() == 3 and dlg.avance.value() == 3
        assert dlg.tabla.item(0, 0).text() == "Pasos: 1" and not dlg.tabla.isHidden()
        assert dlg.boton_ok.text() == "Cerrar"
    finally:
        if not dlg._terminado and dlg._id is not None:
            optimizacion.cancelar(dlg._id)
        dlg.close()


@pytest.mark.parametrize(("tipo", "texto", "esperado"), [
    ("float", "2,5, 3", [2.5, 3.0]), ("float", "2.5; 4", [2.5, 4.0]), ("float", "1 ,2", [1.0, 2.0]), ("int", "1,2,3", [1, 2, 3]),
    ("bool", "sí, no", [True, False]), ("choice", "alta fina, baja", ["alta fina", "baja"])])
def test_lista_simple_sin_json(tipo, texto, esperado):
    from omnicad.ui.dialogo_optimizacion_nativa import _lista

    assert _lista(texto, {"type": tipo}) == esperado


def test_varios_argumentos_en_mas_opciones_y_valores_mal_escritos():
    from PySide6.QtWidgets import QApplication

    from omnicad.ui.dialogo_optimizacion_nativa import DialogoOptimizacionNativa

    app = QApplication.instance() or QApplication([])
    dlg = DialogoOptimizacionNativa("0" * 12, TAREA)
    dlg.medida.setText("error")
    dlg.valores.setText("dos")
    assert not dlg.boton_ok.isEnabled() and "coma" in dlg.estado.text()
    dlg.varios.setText('{"pasos": [4, 5]}')
    assert dlg.boton_ok.isEnabled() and not dlg.valores.isEnabled()
    assert dlg._leer_grilla() == {"pasos": [4, 5]} and "Varios argumentos" in dlg.mas.resumen.text()
    dlg.deleteLater()
    app.processEvents()


def test_experto_recuerda_mas_opciones_aunque_se_pliegue_al_optimizar(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from PySide6.QtCore import QSettings, Qt
    from PySide6.QtWidgets import QApplication, QWidget

    from omnicad.ui import dialogo_optimizacion_nativa as tarjeta

    def fallar(*_):
        raise ValueError("no")

    app = QApplication.instance() or QApplication([])
    q = QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)
    q.setValue("interfaz/modo", "experto")
    q.setValue("plugins/mas_opciones/optimizacion_nativa", True)
    ventana = QWidget()
    ventana.prefs = SimpleNamespace(q=q)
    padre = QWidget(ventana, Qt.Dialog)
    monkeypatch.setattr(tarjeta.optimizacion, "iniciar", fallar)
    dlg = tarjeta.DialogoOptimizacionNativa("0" * 12, TAREA, padre)
    assert dlg.mas.boton.isChecked()
    dlg.medida.setText("error")
    dlg._aceptar()
    dlg.reloj.stop()
    assert not dlg.mas.boton.isChecked()
    assert q.value("plugins/mas_opciones/optimizacion_nativa", False, type=bool)
    ventana.deleteLater()
    app.processEvents()
