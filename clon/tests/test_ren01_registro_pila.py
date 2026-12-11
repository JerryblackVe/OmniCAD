"""REN-01: el registro de uso dice quién congela la ventana (pila), cuánto tarda el solver y de quién es la sesión."""
import json
import threading
import time
from pathlib import Path
from types import SimpleNamespace

from omnicad import api, registro_uso as ru
from omnicad.registro_uso import almacen, ganchos
from omnicad.ui import bench
from omnicad.ui.registro_uso import RegistroVentana
from tests.test_registro_uso_mas import aislado, eventos  # noqa: F401  (fixture autouse: carpeta de registro propia)

_RAIZ = Path(ganchos.__file__).resolve().parents[2]       # clon/


def _en_omnicad(fuente, nombre="_ren01_falso.py"):
    """Ejecuta `fuente` como si fuera un archivo de omnicad/ (para tener un culpable que el filtro reconozca)."""
    ns = {}
    exec(compile(fuente, str(_RAIZ / "omnicad" / nombre), "exec"), ns)
    return ns


_CULPABLE = "import time\ndef bloqueo_forzado(s):\n    time.sleep(s)\n"


def _doble(ultimo):
    return SimpleNamespace(_ultima_accion="", _ultimo=ultimo, _pausado=False, _cpu_ultimo=0.0, _pila_vigia=None,
                           _capturar_error=lambda: None, _comando=lambda: "",
                           ventana=SimpleNamespace(panel=None), _rss=2**20, _muestra=time.perf_counter())


def test_un_bloqueo_forzado_de_300_ms_deja_la_pila_con_la_funcion_culpable(monkeypatch):
    monkeypatch.setattr(bench, "memoria_mb", lambda: (1, 0))
    monkeypatch.setattr(ru, "toca_podar", lambda: False)
    culpable = _en_omnicad(_CULPABLE)["bloqueo_forzado"]
    doble = _doble(time.perf_counter())
    parar = threading.Event()
    hilo = threading.Thread(target=RegistroVentana._vigia, args=(doble, parar, threading.get_ident()))
    hilo.start()
    ru.configurar(True)
    try:
        culpable(0.3)                                 # el hilo de este test hace de «hilo de la ventana»
        parar.set()
        hilo.join()
        RegistroVentana._latido(doble)
        ru.activo.cola.join()
        [b] = [e["datos"] for e in eventos(ru.carpeta()) if e["tipo"] == "bloqueo_ui"]
    finally:
        parar.set()
        ru.configurar(False)
    assert b["duracion_ms"] >= 250 and 140 <= b["pila_en_ms"] < 300     # tomada a los ~150 ms, una sola vez
    assert b["pila"][0]["funcion"] == "bloqueo_forzado" and b["pila"][0]["archivo"] == "omnicad/_ren01_falso.py"
    assert all(set(c) == {"archivo", "linea", "funcion"} and c["archivo"].startswith("omnicad/") for c in b["pila"])


def test_la_pila_vieja_de_otro_congelamiento_no_se_pega(monkeypatch):
    monkeypatch.setattr(bench, "memoria_mb", lambda: (1, 0))
    monkeypatch.setattr(ru, "toca_podar", lambda: False)
    doble = _doble(time.perf_counter() - 1.0)
    doble._pila_vigia = (doble._ultimo - 5.0, [{"archivo": "omnicad/x.py", "linea": 1, "funcion": "vieja"}], 0.2)
    ru.configurar(True)
    try:
        RegistroVentana._latido(doble)
        ru.activo.cola.join()
        [b] = [e["datos"] for e in eventos(ru.carpeta()) if e["tipo"] == "bloqueo_ui"]
    finally:
        ru.configurar(False)
    assert "pila" not in b


def test_la_pila_son_solo_nombre_archivo_de_omnicad_y_linea(tmp_path):
    ns = _en_omnicad("import threading\nfrom omnicad.registro_uso.ganchos import pila_de\n"
                     "def a(n):\n    return a(n - 1) if n else pila_de(threading.get_ident(), 8)\n")
    pila = ns["a"](20)                                # 21 cuadros de omnicad/ más los de pytest: tope de 8
    assert len(pila) == 8 and {c["funcion"] for c in pila} == {"a", "pila_de"}
    assert all(set(c) == {"archivo", "linea", "funcion"} and isinstance(c["linea"], int) for c in pila)
    r = ru.Registro(destino=tmp_path)
    r.emitir("bloqueo_ui", {"duracion_ms": 300.0, "pila": [dict(pila[0], ruta="C:/Users/yo/secreto.step")]})
    r.cerrar()
    texto = json.dumps(eventos(tmp_path))
    assert "secreto" not in texto and "Users" not in texto and str(Path.home()).replace("\\", "/") not in texto
    [b] = [e["datos"] for e in eventos(tmp_path) if e["tipo"] == "bloqueo_ui"]
    assert b["pila"][0] == pila[0]


def test_el_vigia_con_la_ventana_al_dia_no_captura_nada():
    reloj = {"t": 0.0}
    doble = SimpleNamespace(_ultimo=0.0, _pila_vigia=None)
    vueltas = []

    class Parada:                                    # reloj inyectado: no depende de la carga de la máquina
        def wait(self, s):
            vueltas.append(s)
            reloj["t"] += s
            doble._ultimo = reloj["t"]               # la ventana «late» en cada vuelta
            return len(vueltas) > 400

    import omnicad.ui.registro_uso as mod
    mod_perf, mod.time = mod.time, SimpleNamespace(perf_counter=lambda: reloj["t"])
    try:
        RegistroVentana._vigia(doble, Parada(), threading.get_ident())
    finally:
        mod.time = mod_perf
    assert doble._pila_vigia is None and len(vueltas) == 401


def test_el_vigia_inactivo_cuesta_menos_del_1_por_ciento():
    # `_ultimo` en el futuro: nunca hay demora, así que mide solo el costo de vigilar. Se cuenta la CPU del propio hilo
    # (no la del proceso, que suma lo que haga el resto de pytest).
    doble = SimpleNamespace(_ultimo=time.perf_counter() + 1e6, _pila_vigia=None)
    parar, medido = threading.Event(), {}

    def correr():
        t0 = time.thread_time()
        RegistroVentana._vigia(doble, parar, threading.main_thread().ident)
        medido["cpu"] = time.thread_time() - t0

    hilo = threading.Thread(target=correr)
    pared = time.perf_counter()
    hilo.start()
    time.sleep(6.0)     # B-1130: Windows cuenta la CPU en pasos de 15,6 ms; en 3 s, dos pasos ya pasaban el 1 %
    parar.set()
    hilo.join()
    pared = time.perf_counter() - pared
    assert doble._pila_vigia is None
    assert medido["cpu"] < 0.01 * pared, f"{medido['cpu']:.4f} s de CPU en {pared:.1f} s"


def test_el_vigia_se_detiene_con_el_registro_y_vigila_el_hilo_principal(tmp_path):
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication
    from omnicad.ui.preferencias import Preferencias
    from omnicad.ui.ventana import VentanaPrincipal
    app = QApplication.instance() or QApplication([])
    v = VentanaPrincipal(prefs=Preferencias(QSettings(str(tmp_path / "prefs.ini"), QSettings.IniFormat)))
    rv = v.registro_uso
    try:
        rv.configurar(True)
        hilo = rv._hilo_vigia
        assert hilo.is_alive() and rv._hilo_qt() == threading.main_thread().ident
        v.doc.modificado = False
        v.close()                                    # cerrar la ventana apaga el registro y con él al vigía
        hilo.join(2)
        assert not hilo.is_alive()
        assert not [t for t in threading.enumerate() if t.name == "registro_uso_vigia" and t.is_alive()]
    finally:
        ru.configurar(False)
        v.deleteLater()
        app.processEvents()


def test_origen_api_si_un_agente_maneja_la_ventana(tmp_path, monkeypatch):
    monkeypatch.setattr(ru, "_es_prueba", lambda: False)
    rv = SimpleNamespace(_origen_api=False)
    ru.activo = r = ru.Registro(destino=tmp_path, datos={"origen": "persona"})
    try:
        RegistroVentana.marcar_api(rv)
        RegistroVentana.marcar_api(rv)              # una sola vez por sesión
    finally:
        r.cerrar()
        ru.activo = None
    tipos = [(e["tipo"], e["datos"].get("origen")) for e in eventos(tmp_path)]
    assert tipos.count(("origen_cambio", "api")) == 1
    from omnicad.registro_uso import detector
    assert detector.resumir(eventos(tmp_path))["origen"] == "api"


def test_origen_prueba_no_cambia_a_api(tmp_path):
    rv = SimpleNamespace(_origen_api=False)         # bajo pytest `_es_prueba()` es cierto
    ru.activo = r = ru.Registro(destino=tmp_path)
    try:
        RegistroVentana.marcar_api(rv)
    finally:
        r.cerrar()
        ru.activo = None
    assert "origen_cambio" not in [e["tipo"] for e in eventos(tmp_path)]


def test_sesion_inicio_dice_si_es_persona_api_o_prueba(tmp_path, monkeypatch):
    def origen(destino, datos=None):
        r = ru.Registro(destino=destino, datos=datos)
        r.cerrar()
        return eventos(destino)[0]["datos"]["origen"]

    assert origen(tmp_path / "a") == "prueba"           # estamos bajo pytest
    monkeypatch.setattr(ru, "_es_prueba", lambda: False)
    assert origen(tmp_path / "b") == "api"
    assert origen(tmp_path / "c", {"origen": "persona"}) == "persona"


def test_los_campos_nuevos_salen_por_get_usage_log_y_get_usage_summary(tmp_path, monkeypatch):
    monkeypatch.setattr(ru, "_es_prueba", lambda: False)
    carpeta = tmp_path / "registro"
    r = ru.Registro({"origen": "persona"}, destino=carpeta)
    pila = [{"archivo": "omnicad/nucleo/solidos.py", "linea": 10, "funcion": "extruir"}]
    r.emitir("bloqueo_ui", {"duracion_ms": 400.0, "comando": "", "accion": "", "pila": pila})
    r.emitir("bloqueo_ui", {"duracion_ms": 300.0, "comando": "extruir", "accion": ""})
    r.emitir("boceto_solver", {"estado": "ok", "gdl": 2, "ms": 12.5, "entidades": 7, "restricciones": 5, "grupos": 2})
    r.cerrar()
    s = api.Sesion()
    log = api.llamar(s, "get_usage_log", {"session": almacen.ultima_sesion()})
    assert log["ok"], log
    ev = {}
    for e in reversed(log["result"]["events"]):      # el primero de cada tipo
        ev[e["tipo"]] = e["datos"]
    assert ev["sesion_inicio"]["origen"] == "persona"
    assert ev["bloqueo_ui"]["pila"] == pila
    assert ev["boceto_solver"]["ms"] == 12.5 and ev["boceto_solver"]["grupos"] == 2
    res = api.llamar(s, "get_usage_summary", {"session": log["result"]["session"]})
    assert res["ok"], res
    r_ = res["result"]
    assert r_["origen"] == "persona"
    assert r_["bloqueos_ui"] == {"cantidad": 2, "con_causa": 2, "culpables": [["omnicad/nucleo/solidos.py:extruir", 1]]}
    assert r_["boceto_solver"] == {"cantidad": 1, "ms_max": 12.5, "ms_promedio": 12.5}


def test_el_puente_marca_api_solo_si_la_herramienta_modifica():
    from omnicad.api.registro import catalogo
    h = {x["nombre"]: x["modifica"] for x in catalogo()}
    assert h["get_timeline"] is False and h["set_parameter"] is True
    src = (_RAIZ / "omnicad" / "ui" / "puente.py").read_text(encoding="utf-8")
    i = src.index("v.registro_uso.marcar_api()")
    assert "if modifica:" in src[i - 200:i]
