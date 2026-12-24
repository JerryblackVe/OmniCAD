"""P-268 etapa 3a: la geometría de un plugin nativo entra como copia y vuelve validada; aplicarla es UN paso que
guarda la geometría en la receta (el documento se abre sin el plugin) y pide «aplicar_resultados»."""
import importlib.util
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from omnicad import api
from omnicad import sdk_ejecutor_nativo as ejecutor
from omnicad import sdk_gestor_nativo as gestor
from omnicad import sdk_tareas_nativas as tareas
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import malla as ml
from omnicad.registro_uso.detector import UMBRALES
from omnicad.timeline.documento import Documento
from test_sdk_ejecutor_nativo import NATIVO, PY, WIN, _entorno


def _caja():
    sesion = api.Sesion()
    resultado = api.llamar(sesion, "create_box", {"length": 10, "width": 10, "height": 10})
    assert resultado["ok"], resultado
    return sesion


@pytest.fixture
def plugin(monkeypatch):
    """Un plugin instalado y autorizado; `permisos` y `autorizado` se cambian por prueba."""
    estado = {"permisos": ["motores", "solidos", "mallas", "aplicar_resultados"], "autorizado": True}
    monkeypatch.setattr(gestor, "instalados", lambda: {"motor": {"manifest": {"permissions": estado["permisos"]}}})
    monkeypatch.setattr(gestor, "concedido", lambda nombre: estado["autorizado"] and nombre == "motor")
    return estado


@pytest.mark.parametrize("formato", ["step", "stl"])
def test_la_entrada_es_una_copia_que_se_lee_de_vuelta(tmp_path, formato):
    sesion = _caja()
    ruta = tmp_path / f"entrada.{formato}"
    tareas.escribir_entrada(list(sesion.doc.estado_final.cuerpos.values()), formato)(ruta)
    resultado = tareas.leer_resultado(ruta, formato)
    if formato == "step":
        assert geo.volumen(resultado) == pytest.approx(1000)
    else:
        assert resultado.volumen() == pytest.approx(1000) and len(resultado.caras) == 12
    with pytest.raises(ValueError, match="al menos un cuerpo"):
        tareas.escribir_entrada([], formato)


def test_aplicar_step_es_un_paso_que_se_deshace_y_se_abre_sin_plugin(tmp_path, plugin):
    sesion = _caja()
    ruta = tmp_path / "salida.step"
    tareas.escribir_entrada(list(sesion.doc.estado_final.cuerpos.values()), "step")(ruta)
    pasos = len(sesion.doc.operaciones)
    op = tareas.aplicar(sesion.doc, "motor", tareas.leer_resultado(ruta, "step"), "Resultado")
    cuerpos = sesion.doc.estado_final.cuerpos
    assert len(sesion.doc.operaciones) == pasos + 1 and len(cuerpos) == 2      # el original queda
    nuevo = next(c for c in cuerpos.values() if c.nombre == "Resultado")
    assert nuevo.tipo == "solido" and geo.volumen(nuevo.forma) == pytest.approx(1000)
    reabierto = Documento.desde_dict(sesion.doc.a_dict())                      # sin el plugin: la receta basta
    assert len(reabierto.estado_final.cuerpos) == 2 and reabierto.resultado(op.id).estado != "error"
    sesion.doc.deshacer()
    assert len(sesion.doc.operaciones) == pasos and len(sesion.doc.estado_final.cuerpos) == 1


def test_aplicar_stl_agrega_una_malla(tmp_path, plugin):
    sesion = _caja()
    malla = ml.Malla.desde_triangulos([[(0, 0, 0), (10, 0, 0), (0, 10, 0)]])
    tareas.aplicar(sesion.doc, "motor", malla, "Malla del motor")
    nuevo = next(c for c in sesion.doc.estado_final.cuerpos.values() if c.nombre == "Malla del motor")
    assert nuevo.tipo == "malla" and len(nuevo.forma.caras) == 1


def test_sin_aplicar_resultados_se_ve_pero_no_se_aplica(tmp_path, plugin):
    sesion = _caja()
    ruta = tmp_path / "salida.stl"
    tareas.escribir_entrada(list(sesion.doc.estado_final.cuerpos.values()), "stl")(ruta)
    plugin["permisos"] = ["motores", "mallas"]
    malla = tareas.leer_resultado(ruta, "stl")                  # se puede ver o exportar
    ml.escribir_stl(malla, tmp_path / "exportado.stl")
    assert ml.leer_stl(tmp_path / "exportado.stl").volumen() == pytest.approx(1000, rel=1e-4)
    with pytest.raises(PermissionError, match="ver o exportar"):
        tareas.aplicar(sesion.doc, "motor", malla, "Resultado")
    plugin["permisos"].append("aplicar_resultados")
    plugin["autorizado"] = False
    with pytest.raises(PermissionError, match="no está autorizado"):
        tareas.aplicar(sesion.doc, "motor", malla, "Resultado")
    with pytest.raises(PermissionError):
        tareas.aplicar(sesion.doc, "otro", malla, "Resultado")
    assert len(sesion.doc.estado_final.cuerpos) == 1


def _stl_ascii(ruta, puntos):
    ruta.write_text("solid x\nfacet normal 0 0 1\nouter loop\n" + "".join(f"vertex {x} {y} {z}\n" for x, y, z in puntos)
                    + "endloop\nendfacet\nendsolid x\n")
    return ruta


def test_rechaza_resultados_que_no_sirven(tmp_path, monkeypatch):
    with pytest.raises(ValueError, match="sin dejar resultado"):
        tareas.leer_resultado(tmp_path / "no_esta.stl", "stl")
    (tmp_path / "basura.stl").write_bytes(b"hola")
    with pytest.raises(ValueError, match="no se pudo leer"):
        tareas.leer_resultado(tmp_path / "basura.stl", "stl")
    (tmp_path / "basura.step").write_bytes(b"hola")
    with pytest.raises(ValueError, match="no se pudo leer"):
        tareas.leer_resultado(tmp_path / "basura.step", "step")
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge
    from OCP.gp import gp_Pnt

    from omnicad.nucleo import intercambio
    intercambio.escribir_step(BRepBuilderAPI_MakeEdge(gp_Pnt(0, 0, 0), gp_Pnt(1, 0, 0)).Edge(), tmp_path / "linea.step")
    with pytest.raises(ValueError, match="con caras"):                    # solo una línea: sería un cuerpo invisible
        tareas.leer_resultado(tmp_path / "linea.step", "step")
    lejos = _stl_ascii(tmp_path / "lejos.stl", [(0, 0, 0), (2e6, 0, 0), (0, 1, 0)])
    with pytest.raises(ValueError, match="lejos del origen"):
        tareas.leer_resultado(lejos, "stl")
    no_finito = _stl_ascii(tmp_path / "nan.stl", [(0, 0, 0), ("nan", 0, 0), (0, 1, 0)])
    with pytest.raises(ValueError, match="no se pudo leer"):
        tareas.leer_resultado(no_finito, "stl")
    bueno = _stl_ascii(tmp_path / "bueno.stl", [(0, 0, 0), (1, 0, 0), (0, 1, 0)])
    monkeypatch.setitem(tareas.TOPE_RESULTADO, "stl", 10)
    with pytest.raises(ValueError, match="pesa más"):
        tareas.leer_resultado(bueno, "stl")
    monkeypatch.setattr(tareas, "TOPE_TRIANGULOS", 0)
    monkeypatch.setitem(tareas.TOPE_RESULTADO, "stl", 2**20)
    with pytest.raises(ValueError, match="triángulos"):
        tareas.leer_resultado(bueno, "stl")


_EJEMPLO = Path(__file__).resolve().parents[2] / "clon" / "tests" / "plugins_prueba" / "motor_nativo"


@NATIVO
@pytest.mark.skipif(not (_EJEMPLO / "target" / "release" / ("motor.exe" if WIN else "motor")).is_file(),
                    reason="Falta compilar el ejemplo: cargo build --release --offline en clon/tests/plugins_prueba/motor_nativo")
def test_de_punta_a_punta_con_el_ejemplo_rust(monkeypatch, tmp_path):
    from omnicad import sdk
    from omnicad import sdk_paquetes_nativos as paquetes
    carpeta = tmp_path / "datos"
    for modulo in (sdk, gestor, ejecutor):
        monkeypatch.setattr(modulo, "carpeta_datos", lambda: carpeta)
    monkeypatch.setattr(paquetes, "plataforma_actual", lambda: "win-amd64" if WIN else "linux-x64")
    especificacion = importlib.util.spec_from_file_location("empaquetar", _EJEMPLO / "empaquetar.py")
    modulo = importlib.util.module_from_spec(especificacion)
    especificacion.loader.exec_module(modulo)
    gestor.instalar(modulo.empaquetar(tmp_path / "motor_nativo.omplugin", formato=1))
    gestor.conceder("motor_nativo")
    sesion = _caja()
    entrada = tareas.escribir_entrada(list(sesion.doc.estado_final.cuerpos.values()), "stl")
    ejecucion = ejecutor.iniciar_tarea("motor_nativo", "escalar", {"escala": 2.0}, entrada)
    assert ejecucion.esperar(60) == "terminado", ejecucion.salida_motor
    malla = tareas.leer_resultado(ejecucion.salida, "stl")
    ejecucion.descartar()
    # la caja va de (-5, -5, 0) a (5, 5, 10): escaló ×2 alrededor de su centro (0, 0, 5)
    assert sum(malla.caja(), ()) == pytest.approx((-10, -10, -5, 10, 10, 15))
    tareas.aplicar(sesion.doc, "motor_nativo", malla, "Escalada")
    assert len(sesion.doc.estado_final.cuerpos) == 2
    assert not any((carpeta / "trabajos").iterdir())


# --- etapa 3b: el registro de trabajos y las herramientas genéricas (MCP, Asistente, CLI) ---
_TAREAS = {"copiar": {"engine": "motor", "title": "Copiar", "input": "stl", "output": "stl", "args": {},
                       "command": ["{entrada}", "{salida}"]},
           "dormir": {"engine": "motor", "title": "Dormir", "input": None, "output": None, "args": {}, "command": []}}
_COPIAR = "import shutil;print('PROGRESO 50', flush=True);shutil.copy('entrada.stl', 'salida.stl')"
_DORMIR = "import os,time;print('pid', os.getpid(), flush=True);time.sleep(60)"


@pytest.fixture
def motor(monkeypatch, tmp_path, plugin):
    """El motor es un Python con `motor["codigo"]`, dentro de su objeto de trabajo de verdad."""
    import hashlib
    import uuid
    estado = {"codigo": _COPIAR, "limites": {"seconds": 30, "cpu_seconds": 30, "memory_mb": 256, "disk_mb": 50},
              "carpetas": [], "ejecuciones": 0}
    paquete = tmp_path / "paquete"
    paquete.mkdir()
    ejecutable = paquete / "motor.bin"
    ejecutable.write_bytes(b"motor")
    info = ejecutable.stat()
    manifiesto = {"format": 1, "permissions": plugin["permisos"], "tasks": _TAREAS,
                  "engines": {"motor": "motor.bin"}, "files": {"motor.bin": hashlib.sha256(b"motor").hexdigest()}}
    registro = {"sha256": "a" * 64, "manifest": manifiesto,
                "files": {"motor.bin": [info.st_size, info.st_mtime_ns]}}
    monkeypatch.setattr(gestor, "instalados", lambda: {"motor": registro})
    monkeypatch.setattr(gestor, "extraccion", lambda _: paquete)
    monkeypatch.setattr(gestor, "disponible", lambda: True)
    monkeypatch.setattr(tareas, "_TRABAJOS", {})

    monkeypatch.setattr(ejecutor, "carpeta_trabajos", lambda: tmp_path / "trabajos")
    monkeypatch.setattr(gestor, "config", lambda _: {})

    def iniciar_tarea(nombre, tarea_id, valores=None, entrada=None, *, preparado, sha_esperado, cancelacion, ident=None,
                      **opciones):
        carpeta = tmp_path / "trabajos" / (ident or uuid.uuid4().hex[:12])
        carpeta.mkdir(parents=True)
        entrada = entrada or next(iter(opciones.get("entradas", {}).values()), None)   # el reintento va por puertos
        if entrada:
            entrada(carpeta / "entrada.stl")
        archivo = preparado(carpeta, _TAREAS[tarea_id], sha_esperado, valores or {}, {})
        buscar = opciones.get("buscar_cache")
        reutilizada = buscar(archivo, carpeta, cancelacion) if buscar is not None else None
        entorno = _entorno(carpeta)
        estado["carpetas"].append(carpeta)
        if reutilizada is not None:
            return reutilizada
        estado["ejecuciones"] += 1
        return ejecutor.Ejecucion([PY, "-c", estado["codigo"]], carpeta, entorno, estado["limites"],
                                  salida=carpeta / "salida.stl" if _TAREAS[tarea_id]["output"] else None)
    monkeypatch.setattr(ejecutor, "iniciar_tarea", iniciar_tarea)
    return estado


@NATIVO
def test_la_api_corre_exporta_y_aplica(tmp_path, motor):
    sesion = _caja()
    cuerpo = next(iter(sesion.doc.estado_final.cuerpos))
    r = api.llamar(sesion, "start_plugin_task", {"plugin": "motor", "task": "copiar", "bodies": [cuerpo]})
    assert r["ok"] and r["result"]["state"] == "corriendo", r
    job = r["result"]["job"]
    assert tareas.trabajo(job).esperar(30) == "listo"
    r = api.llamar(sesion, "get_plugin_task", {"job": job})
    assert r["result"]["state"] == "listo" and r["result"]["progress"] == 1.0 and r["result"]["has_result"]
    assert not motor["carpetas"][0].exists()               # el resultado ya está en memoria: sin temporales
    salida = tmp_path / "copia.stl"
    r = api.llamar(sesion, "get_plugin_task_result", {"job": job, "apply": True, "export_path": str(salida)})
    assert r["ok"] and r["result"]["kind"] == "mesh" and salida.is_file(), r
    assert sum(map(tuple, r["result"]["bbox"]), ()) == pytest.approx((-5, -5, 0, 5, 5, 10))
    assert len(sesion.doc.estado_final.cuerpos) == 2
    assert api.llamar(sesion, "undo", {})["ok"] and len(sesion.doc.estado_final.cuerpos) == 1


@NATIVO
def test_b1081_en_vivo_start_plugin_task_no_espera_el_arranque(motor, monkeypatch):
    sesion = _caja()
    sesion.al_deshacer = lambda *_: None               # así la arma el puente en vivo
    pedido = {"plugin": "motor", "task": "copiar", "bodies": [next(iter(sesion.doc.estado_final.cuerpos))]}
    seguir, falla, escribir = threading.Event(), [], tareas.escribir_entrada

    def lenta(*args):
        seguir.wait(30)
        if falla:
            raise falla[0]
        return escribir(*args)
    monkeypatch.setattr(tareas, "escribir_entrada", lenta)

    def arrancar():
        antes = time.monotonic()
        r = api.llamar(sesion, "start_plugin_task", pedido)
        assert time.monotonic() - antes < UMBRALES["bloqueo_ui_ms"] / 1000 and r["ok"] and r["result"]["state"] == "en_cola", r
        return r["result"]["job"]

    job = arrancar()                                    # la entrada sigue trabada y ya hay ID
    assert api.llamar(sesion, "get_plugin_task", {"job": job})["result"]["state"] == "en_cola"
    seguir.set()
    assert tareas.trabajo(job).esperar(30) == "listo" and tareas.trabajo(job).id == job

    seguir.clear()
    job = arrancar()
    assert api.llamar(sesion, "cancel_plugin_task", {"job": job, "wait": False})["ok"]
    seguir.set()
    assert tareas.trabajo(job).esperar(30) == "cancelado"

    seguir.clear()
    job = arrancar()
    falla.append(ValueError("entrada rota"))
    seguir.set()
    assert tareas.trabajo(job).esperar(30) == "fallido"
    assert api.llamar(sesion, "get_plugin_task", {"job": job})["result"]["message"] == "entrada rota"

    def sin_motor(*_a, **_k):                          # falla con las entradas ya guardadas: manda el historial
        seguir.wait(30)
        raise OSError("sin motor")
    with monkeypatch.context() as m:
        m.setattr(ejecutor, "Ejecucion", sin_motor)
        m.setattr(tareas, "escribir_entrada", escribir)
        seguir.clear()
        job = arrancar()
        arranque = tareas.trabajo(job)
        seguir.set()
        assert arranque.esperar(30) == "fallido"
        guardado = tareas.trabajo(job)
        assert isinstance(guardado, tareas.TrabajoGuardado) and guardado.datos()["message"] == "sin motor"

    viejo = next(t.id for t in tareas.trabajos() if t.estado == "listo")
    copiar = tareas.historial.copiar_entrada_guardada

    def copiar_lenta(*args):                           # B-1082: el reintento tampoco espera
        seguir.wait(30)
        return copiar(*args)
    monkeypatch.setattr(tareas.historial, "copiar_entrada_guardada", copiar_lenta)
    seguir.clear()
    antes_de = time.monotonic()
    r = api.llamar(sesion, "retry_plugin_task", {"job": viejo})
    assert time.monotonic() - antes_de < UMBRALES["bloqueo_ui_ms"] / 1000, r
    assert r["ok"] and r["result"]["state"] == "en_cola", str(r)
    job = r["result"]["job"]
    seguir.set()
    assert job != viejo and tareas.trabajo(job).esperar(30) == "listo" and tareas.trabajo(job).id == job, tareas.trabajo(job).datos()

    monkeypatch.setattr(tareas._sin_esperar, "__defaults__", (5,))   # máquina cargada: el error igual llega «inmediato»
    antes = set(tareas._TRABAJOS)                      # un error inmediato vuelve como siempre, sin trabajo colgado
    r = api.llamar(sesion, "start_plugin_task", pedido)
    assert not r["ok"] and r["error_kind"] == "INVALID_ARGUMENTS" and set(tareas._TRABAJOS) == antes, r


@NATIVO
def test_p270_api_y_cli_reutilizan_sin_lanzar_el_motor(tmp_path, motor, capsys):
    from omnicad.cli import main
    from omnicad.io_archivos import proyecto

    sesion = _caja()
    cuerpo = next(iter(sesion.doc.estado_final.cuerpos))
    ids = []
    for _ in range(2):
        r = api.llamar(sesion, "start_plugin_task", {"plugin": "motor", "task": "copiar", "bodies": [cuerpo],
                                                       "use_cache": True})
        assert r["ok"], r
        ids.append(r["result"]["job"])
        assert tareas.trabajo(ids[-1]).esperar(30) == "listo"
    assert motor["ejecuciones"] == 1 and ids[0] != ids[1]
    r = api.llamar(sesion, "get_plugin_task_result", {"job": ids[1]})
    assert r["result"]["cache_hit"] and r["result"]["cache_source"] == ids[0]
    ruta = tmp_path / "pieza.omnicad"
    assert api.llamar(sesion, "save_document", {"path": str(ruta)})["ok"]
    assert main(["plugin-task", "motor", "copiar", "--doc", str(ruta), "--bodies", cuerpo,
                 "--use-cache", "--apply"]) == 0
    assert motor["ejecuciones"] == 1
    assert "Resultado reutilizado de caché" in capsys.readouterr().err
    assert len(proyecto.abrir(ruta).estado_final.cuerpos) == 2
    assert not any(c.exists() for c in motor["carpetas"])


@NATIVO
def test_cancelar_y_el_tope_no_dejan_procesos_ni_temporales(motor):
    from test_sdk_ejecutor_nativo import _muere, _pid
    sesion = api.Sesion()
    motor["codigo"] = _DORMIR
    job = api.llamar(sesion, "start_plugin_task", {"plugin": "motor", "task": "dormir"})["result"]["job"]
    pid = _pid(tareas.trabajo(job).ejecucion)
    r = api.llamar(sesion, "cancel_plugin_task", {"job": job})
    assert r["result"]["state"] == "cancelado" and _muere(pid)
    r = api.llamar(sesion, "get_plugin_task_result", {"job": job})
    assert r["error_kind"] == "TASK_NOT_READY"
    motor["limites"]["seconds"] = 1
    job = api.llamar(sesion, "start_plugin_task", {"plugin": "motor", "task": "dormir"})["result"]["job"]
    pid = _pid(tareas.trabajo(job).ejecucion)
    assert tareas.trabajo(job).esperar(30) == "tiempo" and _muere(pid)
    assert not any(c.exists() for c in motor["carpetas"])
    assert [t["state"] for t in api.llamar(sesion, "get_plugin_task", {})["result"]["jobs"]] == ["cancelado", "tiempo"]


@NATIVO
def test_la_cli_espera_y_ctrl_c_cancela(motor, monkeypatch, capsys):
    from test_sdk_ejecutor_nativo import _muere

    from omnicad.cli import cmd_plugin, main
    assert main(["call", "start_plugin_task", "plugin=motor", "task=dormir"]) == 2     # el motor moriría con la CLI
    assert "plugin-task" in capsys.readouterr().err
    motor["codigo"] = _DORMIR
    vistos, reloj = [], cmd_plugin.time

    def interrumpir(_segundos):
        vistos.append(tareas.trabajos()[0])
        if "pid " in vistos[0].ejecucion.salida_motor:
            raise KeyboardInterrupt
    # solo el `time` de la CLI: el vigía del motor en Linux también duerme con time.sleep y no debe recibir el Ctrl+C
    monkeypatch.setattr(cmd_plugin, "time", SimpleNamespace(sleep=interrumpir))
    assert main(["plugin-task", "motor", "dormir"]) == 130
    t = vistos[0]
    assert t.esperar(10) == "cancelado"
    assert _muere(int(t.ejecucion.salida_motor.split("pid ")[1].split()[0]))
    assert not motor["carpetas"][0].exists()
    monkeypatch.setattr(cmd_plugin, "time", reloj)                # una tarea sin resultado que termina bien sale con 0
    motor["codigo"] = "print('hecho')"
    assert main(["plugin-task", "motor", "dormir"]) == 0


def test_errores_de_las_herramientas(plugin, monkeypatch):
    """Lo que puede correr en la VPS: ninguna de estas llega a lanzar un motor."""
    monkeypatch.setattr(gestor, "instalados", lambda: {"motor": {"sha256": "a" * 64, "manifest": {"permissions": plugin["permisos"],
                                                                              "tasks": _TAREAS}}})
    sesion = _caja()
    r = api.llamar(sesion, "list_plugin_tasks", {})
    assert [t["task"] for t in r["result"]["tasks"]] == ["copiar", "dormir"] and r["result"]["tasks"][0]["can_apply"]
    assert api.llamar(sesion, "list_plugin_tasks", {"plugin": "otro"})["error_kind"] == "NOT_FOUND"
    assert api.llamar(sesion, "get_plugin_task", {"job": "nada"})["error_kind"] == "NOT_FOUND"
    cuerpo = next(iter(sesion.doc.estado_final.cuerpos))
    r = api.llamar(sesion, "start_plugin_task", {"plugin": "motor", "task": "dormir", "bodies": [cuerpo]})
    assert r["error_kind"] == "INVALID_ARGUMENTS" and "no usa cuerpos" in r["mensaje"]
    monkeypatch.setattr(gestor, "disponible", lambda: False)
    r = api.llamar(sesion, "start_plugin_task", {"plugin": "motor", "task": "dormir"})
    assert r["error_kind"] == "NATIVE_UNAVAILABLE" and r["mensaje"] == gestor.motivo_no_disponible()
    assert not api.llamar(sesion, "list_plugin_tasks", {})["result"]["tasks"][0]["can_run"]
    monkeypatch.setattr(gestor, "disponible", lambda: True)
    plugin["autorizado"] = False
    r = api.llamar(sesion, "start_plugin_task", {"plugin": "motor", "task": "dormir"})
    assert r["error_kind"] == "PLUGIN_NOT_GRANTED", r
    r = api.llamar(sesion, "start_plugin_task", {"plugin": "motor", "task": "copiar", "bodies": [cuerpo],
                                                   "use_cache": True})
    assert r["error_kind"] == "PLUGIN_NOT_GRANTED" and "autorizalo" in r["mensaje"]


# ---------------------------------------------------------------- tarjeta «Correr tarea» (etapa 3b)
def _tarjeta(motor, tarea, sesion=None):
    import time

    from PySide6.QtCore import QCoreApplication, QEvent, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    from omnicad.registro_uso.detector import UMBRALES
    from omnicad.ui.dialogo_tarea_nativa import DialogoTareaNativa
    app = QApplication.instance() or QApplication([])
    # Las ventanas que dejaron otras pruebas encarecen el recálculo de estilos (se mide el evento de la tarjeta, no eso):
    # se cierran y borran como al terminar la sesión (conftest), antes de medir.
    for ajena in app.topLevelWidgets():
        if ajena.windowType() == Qt.WindowType.Popup:     # lo borra su QCompleter: borrarlo acá es un borrado doble
            continue
        ajena.close()
        ajena.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    app.processEvents()
    sesion = _caja() if sesion is None else sesion
    dlg = DialogoTareaNativa("motor", sesion.doc)
    dlg.tarea.setCurrentIndex(dlg.tarea.findData(tarea))
    huecos = []

    def clic(boton):
        t0 = time.perf_counter()
        QTest.mouseClick(boton, Qt.LeftButton)
        huecos.append(time.perf_counter() - t0)

    def hasta(condicion, segundos=30):
        fin = time.perf_counter() + segundos
        while not condicion():
            assert time.perf_counter() < fin, dlg.estado.text()
            t0 = time.perf_counter()
            app.processEvents()           # corre el reloj de la tarjeta: cada vuelta es lo que la ventana queda trabada
            huecos.append(time.perf_counter() - t0)
            time.sleep(0.01)
    tope = UMBRALES["bloqueo_ui_ms"] / 1000

    def fluida():
        """Sin trabarse: casi todos los cuadros bajo el umbral real y ninguno cerca de un segundo.
        Un solo pico de la PC cargada (otras pruebas con subprocesos) no es un congelamiento; una tarea que bloquea
        la ventana la traba en muchos cuadros o por más de 4 umbrales (P-291)."""
        lentos = sum(1 for h in huecos if h >= tope)
        return max(huecos) < 4 * tope and lentos <= max(1, len(huecos) // 20)
    return sesion, dlg, clic, hasta, fluida


@NATIVO
def test_la_tarjeta_corre_aplica_sin_trabar_la_ventana(motor):
    sesion, dlg, clic, hasta, fluida = _tarjeta(motor, "copiar")
    assert dlg.cuerpos.item(0).checkState().value == 2             # un solo cuerpo: ya viene elegido
    clic(dlg.boton_ok)
    assert not dlg.boton_ok.isEnabled() and not dlg.avance.isHidden()
    hasta(lambda: dlg.boton_ok.text() == "Aplicar")
    assert dlg.boton_ok.isEnabled() and dlg.exportar.isEnabled() and dlg.estado.text() == "Listo. Aplicalo o exportalo."
    clic(dlg.boton_ok)
    assert dlg.result() == dlg.DialogCode.Accepted and len(sesion.doc.estado_final.cuerpos) == 2
    assert fluida() and not any(c.exists() for c in motor["carpetas"])


@NATIVO
def test_p270_tarjeta_avisa_y_aplica_lo_reutilizado(motor):
    sesion, dlg, clic, hasta, _ = _tarjeta(motor, "copiar")
    dlg.usar_cache.setChecked(True)
    clic(dlg.boton_ok)
    hasta(lambda: dlg.boton_ok.text() == "Aplicar")
    assert motor["ejecuciones"] == 1 and dlg.estado.text() == "Listo. Aplicalo o exportalo."
    dlg.reject()
    _, dlg, clic, hasta, _ = _tarjeta(motor, "copiar", sesion)
    dlg.usar_cache.setChecked(True)
    clic(dlg.boton_ok)
    hasta(lambda: dlg.boton_ok.text() == "Aplicar")
    assert motor["ejecuciones"] == 1 and dlg.estado.text() == "Resultado reutilizado de caché"
    assert len(sesion.doc.estado_final.cuerpos) == 1  # el acierto no modifica el documento
    clic(dlg.boton_ok)
    assert len(sesion.doc.estado_final.cuerpos) == 2
    sesion.doc.deshacer()
    assert len(sesion.doc.estado_final.cuerpos) == 1
    assert not any(c.exists() for c in motor["carpetas"])


@NATIVO
def test_la_tarjeta_cancela_sin_dejar_procesos(motor):
    from test_sdk_ejecutor_nativo import _muere, _pid
    motor["codigo"] = _DORMIR
    _, dlg, clic, hasta, fluida = _tarjeta(motor, "dormir")
    assert dlg.cuerpos.isHidden()                             # la tarea no usa cuerpos: no se piden
    clic(dlg.boton_ok)
    hasta(lambda: dlg.trabajo is not None)
    pid = _pid(dlg.trabajo.ejecucion)
    trabajo = dlg.trabajo
    clic(dlg.boton_cancelar)                                  # con la tarea corriendo, Cancelar la corta y no cierra
    hasta(lambda: dlg.boton_ok.isEnabled())
    assert trabajo.estado == "cancelado" and _muere(pid) and dlg.result() == 0 and not dlg.trabajo
    assert dlg.estado.text() == "Tarea cancelada" and fluida()
    assert not any(c.exists() for c in motor["carpetas"])


def test_la_tarjeta_arma_los_campos_y_avisa_sin_aislamiento(plugin, monkeypatch):
    from PySide6.QtWidgets import QComboBox, QSpinBox
    args = {"n": {"type": "int", "label": "Cantidad", "default": 3, "min": 1, "max": 10 ** 12},
            "modo": {"type": "choice", "label": "Modo", "default": "b", "options": ["a", "b"]},
            "liso": {"type": "bool", "label": "Liso", "default": True},
            "paso": {"type": "float", "label": "Paso", "default": 0.5},
            "otro": {"type": "float", "label": "Otro", "default": 1.0}}
    monkeypatch.setattr(gestor, "instalados", lambda: {"motor": {"manifest": {
        "permissions": plugin["permisos"], "tasks": {"t": {"title": "T", "input": "stl", "output": None, "args": args}}}}})
    monkeypatch.setattr(gestor, "disponible", lambda: False)
    _, dlg, *_ = _tarjeta(None, "t")
    assert not dlg.boton_ok.isEnabled() and gestor.motivo_no_disponible() in dlg.estado.text()
    # Tarea+Cuerpos+3 | 2 argumentos + enlaces (P-280) + exclusivo (P-281) + caché (P-270)
    assert dlg.grilla.rowCount() == 5 and dlg.mas.grilla.count() == 10 and dlg.rotulo_historial.isHidden() and not dlg.mas.isHidden()
    assert not dlg.usar_cache.isEnabled()  # una tarea sin salidas no puede reutilizar resultados
    assert isinstance(dlg.controles["n"], QSpinBox) and dlg.controles["n"].maximum() == 2 ** 31 - 1
    assert isinstance(dlg.controles["modo"], QComboBox) and dlg.controles["modo"].currentText() == "b"
    # Novato P-268: «2,0000» → solo los decimales que hacen falta; los 4 siguen para escribir.
    coma = dlg.controles["paso"].locale().decimalPoint()
    assert dlg.controles["otro"].text() == "1" and dlg.controles["paso"].text() == f"0{coma}5"
    dlg.controles["otro"].setValue(2.125)
    assert dlg.controles["otro"].text() == f"2{coma}125" and dlg.controles["otro"].decimals() == 4


def test_la_tarjeta_no_se_traba_si_lanzar_falla_de_golpe(plugin, monkeypatch):
    """Un error inesperado al copiar los cuerpos vuelve a la tarjeta con ⚠ y la deja usable (no esperando para siempre)."""
    monkeypatch.setattr(gestor, "instalados", lambda: {"motor": {"manifest": {
        "permissions": plugin["permisos"], "tasks": {"t": {"title": "T", "input": "stl", "output": None, "args": {}}}}}})
    monkeypatch.setattr(gestor, "disponible", lambda: True)

    def roto(*_, **__):
        raise RuntimeError("se rompió la copia")
    monkeypatch.setattr(tareas, "iniciar", roto)
    from omnicad.ui.dialogo_tarea_nativa import SIN_PREVIA
    _, dlg, clic, hasta, _ = _tarjeta(None, "t")
    assert dlg.estado.text() == SIN_PREVIA and len(SIN_PREVIA) <= 60       # UX-8: sin previa, lo dice
    clic(dlg.boton_ok)
    hasta(lambda: not dlg.reloj.isActive())
    assert "se rompió la copia" in dlg.estado.text() and dlg.boton_ok.isEnabled() and dlg.trabajo is None


def test_p273_tarjeta_puertos(monkeypatch, plugin):
    from PySide6.QtWidgets import QComboBox

    declaracion = {"title": "Unir", "inputs": {
        f"p{i}": {"format": "stl", "label": f"Pieza {i}"} for i in range(6)},
        "outputs": {"union": {"format": "stl", "label": "Unión"}}}
    monkeypatch.setattr(gestor, "instalados", lambda: {"motor": {"manifest": {
        "permissions": plugin["permisos"], "tasks": {
            "unir": declaracion, "antigua": {"title": "Antigua", "input": "stl", "output": None}}}}})
    monkeypatch.setattr(gestor, "disponible", lambda: True)
    sesion, dlg, *_ = _tarjeta(None, "unir")
    cuerpo = next(iter(sesion.doc.estado_final.cuerpos))
    assert len(dlg.entradas) == 6 and dlg.grilla.rowCount() == 5
    assert not dlg.mas.isHidden()
    assert all(isinstance(c, QComboBox) and c.currentData() == cuerpo for c in dlg.entradas.values())
    dlg.entradas["p0"].setCurrentIndex(0)
    assert not dlg.boton_ok.isEnabled()
    dlg.entradas["p0"].setCurrentIndex(1)
    assert dlg.boton_ok.isEnabled()
    assert set(dlg._seleccion()) == set(declaracion["inputs"])
    dlg.entradas["p0"].setCurrentIndex(0)
    assert not dlg.boton_ok.isEnabled()
    dlg.tarea.setCurrentIndex(dlg.tarea.findData("antigua"))
    assert dlg.boton_ok.isEnabled() and set(dlg.entradas) == {"entrada"}


def test_p273_filas_de_resultados_a_la_vista(monkeypatch, plugin):
    """Las filas Aplicar/Exportar no quedan escondidas tras el scroll de los campos (captura del 8/12)."""
    from types import SimpleNamespace

    from PySide6.QtWidgets import QApplication

    declaracion = {"title": "Unir", "inputs": {n: {"format": "stl", "label": n} for n in ("a", "b")},
                   "outputs": {n: {"format": "stl", "label": n} for n in ("union", "solo_a")}}
    monkeypatch.setattr(gestor, "instalados", lambda: {"motor": {"manifest": {
        "permissions": plugin["permisos"], "tasks": {"unir": declaracion}}}})
    monkeypatch.setattr(gestor, "disponible", lambda: True)
    _, dlg, *_ = _tarjeta(None, "unir")
    dlg.show()
    dlg.trabajo = SimpleNamespace(resultados={n: {"label": n, "format": "stl"} for n in ("union", "solo_a")})
    try:
        dlg._mostrar_salidas()
        QApplication.processEvents()
        assert all(not b.visibleRegion().isEmpty() and b.visibleRegion().boundingRect().height() == b.height()
                   for b in dlg._botones_aplicar.values())
    finally:
        dlg.trabajo = None
        dlg.close()


def test_p273_autorizar_muestra_formatos():
    from omnicad.ui.dialogo_plugins import _detalle_tarea

    texto = _detalle_tarea({"title": "Unir", "limits": {"seconds": 60, "memory_mb": 256, "disk_mb": 512},
                            "inputs": {"a": {"label": "Pieza", "format": "step"}},
                            "outputs": {"union": {"label": "Malla", "format": "stl"}}})
    assert "Lee: Pieza (STEP)" in texto and "Escribe: Malla (STL)" in texto



@NATIVO
@pytest.mark.skipif(not (_EJEMPLO / "target" / "release" / ("motor.exe" if WIN else "motor")).is_file(),
                    reason="Falta compilar el ejemplo: cargo build --release --offline")
def test_p273_rust_varios_puertos_api_cli(monkeypatch, tmp_path):
    from omnicad import sdk
    from omnicad import sdk_paquetes_nativos as paquetes
    from omnicad.cli import main
    from omnicad.io_archivos import proyecto

    carpeta = tmp_path / "datos"
    for modulo in (sdk, gestor, ejecutor):
        monkeypatch.setattr(modulo, "carpeta_datos", lambda: carpeta)
    monkeypatch.setattr(paquetes, "plataforma_actual", lambda: "win-amd64" if WIN else "linux-x64")
    monkeypatch.setattr(tareas, "_TRABAJOS", {})
    especificacion = importlib.util.spec_from_file_location("empaquetar", _EJEMPLO / "empaquetar.py")
    modulo = importlib.util.module_from_spec(especificacion)
    especificacion.loader.exec_module(modulo)
    gestor.instalar(modulo.empaquetar(tmp_path / "motor_nativo.omplugin"))
    gestor.conceder("motor_nativo")
    sesion = _caja()
    assert api.llamar(sesion, "create_box", {"length": 20, "width": 10, "height": 5})["ok"]
    a, b = sesion.doc.estado_final.cuerpos
    pasos = len(sesion.doc.operaciones)
    r = api.llamar(sesion, "start_plugin_task", {"plugin": "motor_nativo", "task": "unir_mallas",
                                               "inputs": {"a": [a], "b": [b]}})
    assert r["ok"], r
    job = r["result"]["job"]
    assert tareas.trabajo(job).esperar(60) == "listo", tareas.trabajo(job).mensaje
    r = api.llamar(sesion, "get_plugin_task_result", {"job": job, "apply": True, "outputs": ["union"]})
    assert r["ok"], r
    salidas = r["result"]["outputs"]
    assert salidas["union"]["summary"]["triangles"] == 24
    assert salidas["solo_a"]["summary"]["triangles"] == 12
    assert len(sesion.doc.operaciones) == pasos + 1
    assert api.llamar(sesion, "undo", {})["ok"] and len(sesion.doc.operaciones) == pasos
    ruta = tmp_path / "pieza.omnicad"
    assert api.llamar(sesion, "save_document", {"path": str(ruta)})["ok"]
    assert main(["plugin-task", "motor_nativo", "unir_mallas", "--doc", str(ruta),
                 "--input", f"a={a}", "--input", f"b={b}", "--apply", "union"]) == 0
    assert len(proyecto.abrir(ruta).operaciones) == pasos + 1
    assert not any((carpeta / "trabajos").iterdir())



def test_p274_tarjeta_datos(tmp_path, monkeypatch, plugin):
    from PySide6.QtWidgets import QFileDialog, QLabel, QPlainTextEdit

    from omnicad.ui import dialogo_tarea_nativa as tarjeta

    declaracion = {"title": "Datos", "inputs": {
        "tabla": {"format": "csv", "label": "Tabla", "source": "file"},
        "caso": {"format": "json", "label": "Caso", "source": "parameters"}},
        "outputs": {"resumen": {"format": "json", "label": "Resumen", "apply": "parameters"},
                    "normalizada": {"format": "csv", "label": "Normalizada"}}}
    plugin["permisos"] = ["motores", "datos"]
    monkeypatch.setattr(gestor, "instalados", lambda: {"motor": {"manifest": {
        "permissions": plugin["permisos"], "tasks": {"datos": declaracion}}}})
    monkeypatch.setattr(gestor, "disponible", lambda: True)
    _, dlg, *_ = _tarjeta(None, "datos")
    assert not dlg.boton_ok.isEnabled()
    assert isinstance(dlg.entradas["caso"], QLabel)
    archivo = tmp_path / "medición.csv"
    archivo.write_text("a,b\n1,2\n", encoding="utf-8")
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a: (str(archivo), ""))
    monkeypatch.setattr(tarjeta, "QSettings", lambda *a: SimpleNamespace(
        value=lambda *a, **k: "", setValue=lambda *a: None))
    dlg.entradas["tabla"].elegir.click()
    assert dlg.boton_ok.isEnabled()
    assert dlg._seleccion() == {"tabla": {"file": str(archivo)}, "caso": {"parameters": True}}
    dlg.trabajo = SimpleNamespace(tarea=declaracion, resultados={
        "resumen": {"format": "json", "label": "Resumen"},
        "normalizada": {"format": "csv", "label": "Normalizada"}},
        vistas_datos={"resumen": '{"a": 1}', "normalizada": "<b>texto</b> | =CMD(1)"})
    dlg._mostrar_salidas()
    assert not dlg._botones_aplicar["resumen"].isEnabled()
    assert "parametros" in dlg._botones_aplicar["resumen"].toolTip()
    assert not dlg._botones_aplicar["normalizada"].isEnabled()
    assert not dlg.mas.isHidden()
    textos = [w.toPlainText() for w in dlg.mas.findChildren(QPlainTextEdit)]
    assert "<b>texto</b> | =CMD(1)" in textos
    trabajo = dlg.trabajo
    dlg.trabajo = None
    dlg.close()
    plugin["permisos"].append("parametros")
    _, dlg, *_ = _tarjeta(None, "datos")
    dlg.trabajo = trabajo
    dlg._mostrar_salidas()
    assert dlg._botones_aplicar["resumen"].isEnabled()
    assert not dlg._botones_aplicar["normalizada"].isEnabled()
    dlg.trabajo = None
    dlg.close()


def test_p274_previas_a_la_vista(monkeypatch, plugin):
    """Al abrir «Más opciones» con las previas, la tarjeta crece: nada queda tras el scroll (captura del 8/12)."""
    from PySide6.QtWidgets import QApplication

    declaracion = {"title": "Datos", "inputs": {}, "outputs": {
        n: {"format": "csv", "label": n} for n in ("resumen", "normalizada")}}
    monkeypatch.setattr(gestor, "instalados", lambda: {"motor": {"manifest": {
        "permissions": plugin["permisos"], "tasks": {"datos": declaracion}}}})
    monkeypatch.setattr(gestor, "disponible", lambda: True)
    _, dlg, *_ = _tarjeta(None, "datos")
    dlg.show()
    dlg.trabajo = SimpleNamespace(tarea=declaracion, resultados={n: {"format": "csv", "label": n}
                                                                 for n in ("resumen", "normalizada")},
                                  vistas_datos={n: "a,b\n1,2" for n in ("resumen", "normalizada")})
    try:
        dlg._mostrar_salidas()
        dlg.mas.boton.click()
        QApplication.processEvents()
        assert dlg.scroll.verticalScrollBar().maximum() == 0
    finally:
        dlg.trabajo = None
        dlg.close()


def test_p274_autorizacion_datos():
    from omnicad.ui.dialogo_plugins import _PERMISOS

    assert _PERMISOS["datos"] == "Leer y escribir datos (JSON, CSV, G-code, VTK y VTU)"
    assert _PERMISOS["parametros"] == "Cambiar parámetros existentes"



def test_p275_tarjeta_ciencia(tmp_path, monkeypatch, plugin):
    from PySide6.QtWidgets import QLabel, QPlainTextEdit, QTableWidget

    from omnicad import sdk_datos_nativos as datos

    declaracion = {"title": "Ciencia", "inputs": {}, "outputs": {
        "trayectoria": {"format": "gcode", "label": "Trayectoria"},
        "campo": {"format": "vtk", "label": "Campo"}}}
    plugin["permisos"].append("datos")
    monkeypatch.setattr(gestor, "instalados", lambda: {"motor": {"manifest": {
        "permissions": plugin["permisos"], "tasks": {"ciencia": declaracion}}}})
    monkeypatch.setattr(gestor, "disponible", lambda: True)
    gcode = tmp_path / "trayectoria.gcode"
    gcode.write_bytes(b"G21\nG0 Z1\nM83\nG1 X1 E2\n")
    vtk = tmp_path / "campo.vtk"
    vtk.write_bytes(b"# vtk DataFile Version 4.2\n\nASCII\nDATASET POLYDATA\nPOINTS 1 double\n0 0 1\n"
                    b"POINT_DATA 1\nSCALARS altura double\nLOOKUP_TABLE default\n1\n")
    resultados = {}
    for nombre, ruta in (("trayectoria", gcode), ("campo", vtk)):
        formato = ruta.suffix[1:]
        resultados[nombre] = {**declaracion["outputs"][nombre], "resultado": datos.leer_datos(ruta, formato)}
    _, dlg, *_ = _tarjeta(None, "ciencia")
    dlg.trabajo = SimpleNamespace(tarea=declaracion, resultados=resultados,
        vistas_datos={n: datos.vista_previa(s["resultado"]) for n, s in resultados.items()})
    try:
        dlg._mostrar_salidas()
        assert not dlg.boton_ok.isEnabled()
        for boton in dlg._botones_aplicar.values():
            assert not boton.isEnabled() and "exportar" in boton.toolTip().lower()
        etiquetas = [w.text() for w in dlg.salidas.findChildren(QLabel)]
        assert any("1 capas" in t and "2 mm" in t for t in etiquetas)
        assert any("1 puntos" in t and "0 celdas" in t and "1 campos" in t for t in etiquetas)
        assert any("G1 X1 E2" in w.toPlainText() for w in dlg.mas.findChildren(QPlainTextEdit))
        tabla = dlg.mas.findChild(QTableWidget)
        assert tabla.rowCount() == 1 and tabla.columnCount() == 5
        assert [tabla.item(0, i).text() for i in range(5)] == ["altura", "Puntos", "1", "1", "1"]
        from omnicad.ui.visualizacion_cientifica import VistaCientifica

        vista = dlg.mas.findChild(VistaCientifica)
        assert vista is not None and vista.selector_a.currentData() == "altura"
    finally:
        dlg.trabajo = None
        dlg.close()


def test_p279_tarjeta_interrumpida(motor, monkeypatch):
    fila = {"job": "abcdef012345", "plugin": "motor", "task": "copiar", "title": "Copiar",
            "state": "interrumpido", "message": "Trabajo interrumpido: volvé a correrlo", "can_retry": True}
    monkeypatch.setattr(tareas, "trabajos", lambda: [SimpleNamespace(plugin="motor", datos=lambda: fila)])
    _, dlg, _, hasta, _ = _tarjeta(motor, "copiar")
    try:
        hasta(lambda: dlg.historial.count() == 2)
        dlg.historial.setCurrentIndex(1)
        assert not dlg.mas.isHidden() and not dlg.ver_guardado.isEnabled() and dlg.repetir_guardado.isEnabled()
        assert "volvé a correrlo" in dlg.estado.text()
    finally:
        dlg.reject()


@NATIVO
def test_p270_mcp_cli_reuso_y_repeticion(tmp_path, monkeypatch):
    import hashlib
    import json
    import os

    from omnicad.cli import main

    declaracion = {"engine": "motor", "title": "Datos", "inputs": {},
                   "outputs": {"informe": {"format": "json", "label": "Informe"}},
                   "args": {"pasos": {"type": "float", "label": "Pasos", "default": 5}},
                   "command": ["{informe}", "{pasos}"],
                   "limits": {"seconds": 30, "memory_mb": 256, "disk_mb": 16}}
    paquete = tmp_path / "version"
    motor = paquete / "engines/motor.exe"
    motor.parent.mkdir(parents=True)
    motor.write_bytes(b"motor")
    ruta = "engines/motor.exe"
    info = motor.stat()
    m = {"format": 5, "tasks": {"datos": declaracion, "prueba": declaracion},
         "permissions": ["motores", "datos"], "engines": {"motor": ruta},
         "files": {ruta: hashlib.sha256(b"motor").hexdigest()}, "self_tests": {"motor": "prueba"}}
    registro = {"manifest": m, "sha256": "a" * 64, "files": {ruta: [info.st_size, info.st_mtime_ns]}}
    autorizado = True
    monkeypatch.setattr(gestor, "instalados", lambda: {"motor": registro})
    monkeypatch.setattr(gestor, "concedido", lambda _: autorizado)
    monkeypatch.setattr(gestor, "disponible", lambda: True)
    monkeypatch.setattr(gestor, "extraccion", lambda _: paquete)
    monkeypatch.setattr(gestor, "config", lambda _: {})
    monkeypatch.setattr(gestor, "carpeta", lambda: tmp_path)
    monkeypatch.setattr(ejecutor, "carpeta_trabajos", lambda: tmp_path / "trabajos")
    monkeypatch.setattr(tareas, "_TRABAJOS", {})
    real = ejecutor.Ejecucion
    lanzados = []
    codigo = ("import json,sys; from pathlib import Path; "
              "Path(sys.argv[1]).write_text(json.dumps({'valor':float(sys.argv[2])}),encoding='utf-8')")

    def ejecutar(ruta, argv, carpeta, entorno, limites, **opciones):
        lanzados.append(carpeta.name)
        return real([PY, "-c", codigo, *argv[1:]], carpeta, _entorno(carpeta), limites, **opciones)

    # Sin el aislamiento real del sistema (en Linux lo tapa AppArmor; sus pruebas están en test_sdk_aislamiento_linux).
    monkeypatch.setattr(ejecutor.aislamiento, "usa_job_object", lambda: True)
    monkeypatch.setattr(ejecutor.custodia, "EjecucionCustodiada", ejecutar)
    # El motor es el Python del venv, que el AppContainer real no puede leer: sus pruebas están en test_sdk_contenedor_windows.
    monkeypatch.setattr(ejecutor.aislamiento, "usa_appcontainer", lambda: False)
    sesion = api.Sesion()
    antes = sesion.doc.a_dict()

    def correr(**opciones):
        r = api.llamar(sesion, "start_plugin_task", {"plugin": "motor", "task": "datos", **opciones})
        assert r["ok"], r
        t = tareas.trabajo(r["result"]["job"])
        assert t.esperar(30) == "listo", t.datos()
        return t

    a = correr(use_cache=True)
    assert len(lanzados) == 1 and "cache_hit" not in a.datos()
    tareas._TRABAJOS.clear()
    b = correr(use_cache=True, args={"pasos": 5.0})
    assert len(lanzados) == 1 and b.id != a.id and b.datos()["cache_source"] == a.id
    assert tareas.resultado_listo(b, "informe").leer() == {"valor": 5.0}
    assert sesion.doc.a_dict() == antes
    assert main(["plugin-task", "motor", "datos", "--use-cache", "--read", "informe", "--json"]) == 0
    assert len(lanzados) == 1
    c = tareas.repetir(b.id)
    assert c.esperar(30) == "listo" and len(lanzados) == 2 and "cache_hit" not in c.datos()
    correr()
    assert len(lanzados) == 3
    for _ in range(2):
        prueba = tareas.iniciar("motor", "prueba", usar_cache=True)
        assert prueba.esperar(30) == "listo" and "cache_key" not in prueba.archivo.registro
    assert len(lanzados) == 5
    autorizado = False
    with pytest.raises(PermissionError):
        tareas.iniciar("motor", "datos", usar_cache=True)
    autorizado = True
    motor.write_bytes(b"alter")
    os.utime(motor, ns=(info.st_atime_ns, info.st_mtime_ns))
    with pytest.raises(ValueError, match="modificados"):
        tareas.iniciar("motor", "datos", usar_cache=True)
    assert len(lanzados) == 5
    assert json.loads((b.archivo.carpeta / "salida/informe.json").read_bytes()) == {"valor": 5.0}


def test_p270_tarjeta_cache_no_pierde_opt_in(motor, monkeypatch):
    monkeypatch.setattr(gestor, "disponible", lambda: True)
    fila = {"job": "abcdef012345", "plugin": "motor", "task": "copiar", "title": "Copiar",
            "state": "listo", "message": "", "can_retry": True}
    monkeypatch.setattr(tareas, "trabajos", lambda: [])
    _, dlg, _, hasta, _ = _tarjeta(motor, "copiar")
    try:
        hasta(lambda: not dlg._reloj_historial.isActive())
        assert dlg.usar_cache.isEnabled() and not dlg.usar_cache.isChecked()
        control = dlg.usar_cache
        control.setChecked(True)
        dlg._historial_buzon = {"filas": [fila]}
        dlg._leer_historial()
        assert dlg.usar_cache is control and control.isChecked()
        dlg.tarea.setCurrentIndex(dlg.tarea.findData("dormir"))
        assert not dlg.usar_cache.isChecked() and not dlg.usar_cache.isEnabled()
    finally:
        dlg.reject()


def test_p280_tarjeta_enlaza_salida_guardada(monkeypatch, plugin):
    declaracion = {"title": "Analizar", "inputs": {
        "tabla": {"format": "csv", "label": "Tabla", "source": "file"},
        "caso": {"format": "json", "label": "Caso", "source": "parameters"}}, "outputs": {}}
    monkeypatch.setattr(gestor, "instalados", lambda: {"motor": {"manifest": {
        "permissions": plugin["permisos"], "tasks": {"analizar": declaracion}}}})
    monkeypatch.setattr(gestor, "disponible", lambda: True)
    monkeypatch.setattr(tareas, "trabajos", lambda: [])
    monkeypatch.setattr(tareas, "salidas_enlazables", lambda lista: [
        {"job": "abcdef012345", "output": "tabla", "format": "csv", "label": "Tabla", "title": "Medir", "plugin": "otro"},
        {"job": "abcdef012346", "output": "pieza", "format": "step", "label": "Pieza", "title": "Crear", "plugin": "otro"}])
    _, dlg, _, hasta, _ = _tarjeta(None, "analizar")
    try:
        hasta(lambda: dlg.enlaces["tabla"].count() == 2)
        assert set(dlg.enlaces) == {"tabla"}
        assert not dlg.boton_ok.isEnabled()
        dlg.enlaces["tabla"].setCurrentIndex(1)
        assert dlg.boton_ok.isEnabled() and not dlg.entradas["tabla"].isEnabled()
        assert dlg._seleccion() == {"tabla": {"job": "abcdef012345", "output": "tabla"},
                                    "caso": {"parameters": True}}
        dlg.enlaces["tabla"].setCurrentIndex(0)
        assert dlg.entradas["tabla"].isEnabled() and not dlg.boton_ok.isEnabled()
    finally:
        dlg.reject()


def test_p281_tarjeta_conserva_exclusivo_al_refrescar(motor, monkeypatch):
    monkeypatch.setattr(gestor, "disponible", lambda: True)
    monkeypatch.setattr(tareas, "trabajos", lambda: [])
    fila = {"job": "abcdef012345", "plugin": "motor", "task": "copiar", "title": "Copiar",
            "state": "en_cola", "message": "En cola: esperando turno", "can_retry": False}
    _, dlg, _, hasta, _ = _tarjeta(motor, "copiar")
    try:
        hasta(lambda: not dlg._reloj_historial.isActive())
        control = dlg.exclusivo
        assert not control.isChecked()
        control.setChecked(True)
        dlg._historial_buzon = {"filas": [fila], "salidas": []}
        dlg._leer_historial()
        assert dlg.exclusivo is control and control.isChecked()
        dlg.historial.setCurrentIndex(1)
        assert not dlg.ver_guardado.isEnabled() and not dlg.repetir_guardado.isEnabled()
    finally:
        dlg.reject()


def test_p280_refrescar_historial_no_cambia_entradas(monkeypatch, plugin):
    declaracion = {"title": "Analizar", "inputs": {
        "tabla": {"format": "csv", "label": "Tabla", "source": "file"}},
        "args": {"factor": {"type": "int", "label": "Factor", "default": 1, "min": 1, "max": 20}},
        "outputs": {}}
    monkeypatch.setattr(gestor, "instalados", lambda: {"motor": {"manifest": {
        "permissions": plugin["permisos"], "tasks": {"analizar": declaracion}}}})
    monkeypatch.setattr(gestor, "disponible", lambda: True)
    monkeypatch.setattr(tareas, "trabajos", lambda: [])
    origen = {"job": "abcdef012345", "output": "tabla", "format": "csv",
              "label": "Tabla", "title": "Medir", "plugin": "otro"}
    monkeypatch.setattr(tareas, "salidas_enlazables", lambda lista: [origen])
    _, dlg, _, hasta, _ = _tarjeta(None, "analizar")
    try:
        hasta(lambda: dlg.enlaces["tabla"].count() == 2)
        control = dlg.entradas["tabla"]
        control.ruta.setText("manual.csv")
        dlg.controles["factor"].setValue(7)
        combo = dlg.enlaces["tabla"]
        combo.setCurrentIndex(1)
        ref = {"job": origen["job"], "output": "tabla"}
        fila = {"job": "abcdef012346", "title": "Analizar", "state": "listo", "can_retry": False}
        dlg._historial_buzon = {"filas": [fila], "salidas": [origen]}
        dlg._leer_historial()
        assert dlg.entradas["tabla"] is control and dlg.enlaces["tabla"] is combo
        assert control.ruta.text() == "manual.csv" and dlg.controles["factor"].value() == 7
        assert dlg._seleccion() == {"tabla": ref} and not control.isEnabled()
        dlg._historial_buzon = {"filas": [fila], "salidas": []}
        dlg._leer_historial()
        assert dlg._seleccion() == {"tabla": ref} and not dlg.boton_ok.isEnabled()
        assert "ya no está disponible" in dlg.estado.text()
        combo.setCurrentIndex(0)
        assert control.isEnabled() and dlg._seleccion() == {"tabla": {"file": "manual.csv"}}
        assert dlg.boton_ok.isEnabled()
    finally:
        dlg.reject()


def test_falta_entrada_nombra_la_etiqueta_en_la_tarjeta_y_la_clave_en_la_api(plugin, monkeypatch):
    from omnicad import sdk_puertos_nativos as puertos

    tarea = {"title": "Analizar", "args": {}, "outputs": {},
             "inputs": {"tabla": {"format": "csv", "label": "Tabla de medidas", "source": "file"}}}
    monkeypatch.setattr(gestor, "instalados", lambda: {"motor": {"manifest": {
        "permissions": [*plugin["permisos"], "datos"], "tasks": {"analizar": tarea}}}})
    monkeypatch.setattr(gestor, "disponible", lambda: True)
    plugin["permisos"].append("datos")
    with pytest.raises(ValueError, match="Falta entrada: tabla"):
        puertos.validar_seleccion(puertos.puertos(tarea)[0], seleccion={})
    _, dlg, *_ = _tarjeta(None, "analizar")
    assert "Falta entrada: Tabla de medidas" in dlg.estado.text() and not dlg.boton_ok.isEnabled()
    dlg.close()
