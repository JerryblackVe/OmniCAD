# -*- coding: utf-8 -*-
"""REN-05: un trabajador de repuesto, ya despierto (OCP importado), reemplaza al que se corta: la previa que sigue a un
corte no paga arrancar ni importar. Nunca más de 2 procesos y ninguno queda vivo al cerrar."""
import os
import subprocess
import sys
import time
import types
from pathlib import Path

import pytest

from omnicad import api
from omnicad.nucleo import aislado
from omnicad.nucleo import geometria as geo
from omnicad.timeline import calculo_aislado

CLON = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def _memoria_sobrada(monkeypatch):
    """Con poca memoria libre en la PC de prueba el repuesto no se abriría (REN-05b): estos tests miden el repuesto."""
    monkeypatch.setattr(aislado, "_memoria_libre_mb", lambda: None)


def _esperar(condicion, segundos=60):
    limite = time.monotonic() + segundos
    while not condicion() and time.monotonic() < limite:
        time.sleep(0.02)
    assert condicion()


def _despierto(t):
    return t is not None and t.proceso.poll() is None and (t.carpeta / "despierto").exists()


def _documento_movido():
    """Caja que un paso ya movió 40 mm; la previa es otro movimiento de 5 mm sobre ese cuerpo."""
    s = api.Sesion()
    c = api.llamar(s, "create_box", {"length": 10, "width": 10, "height": 10})["result"]["bodies_created"][0]["id"]
    assert api.llamar(s, "move_body", {"body": c, "translate": [0, 0, 40]})["ok"]
    assert api.llamar(s, "move_body", {"body": c, "translate": [0, 0, 5]})["ok"]
    receta = s.doc.a_dict()
    op = receta["operaciones"].pop()
    return c, {"receta": receta, "operacion": op, "indice": len(receta["operaciones"]), "deflexion": 0.05,
               "angular": 0.5, "formas": True}


def _previa(datos):
    """Como la ventana: una previa aparte que se sondea hasta que contesta (el repuesto se abre solo por este camino)."""
    calculo = aislado.CalculoPendiente("previa_visual", datos)
    while (salida := calculo.sondear()) is None:
        time.sleep(0.02)
    return calculo_aislado._decodificar(salida)


def _con_repuesto(datos):
    """El trabajador contestó y su repuesto ya importó OCP: como después de la primera previa de la sesión."""
    _previa(datos)
    _previa(datos)                      # el repuesto se abre cuando el vivo ya está despierto
    _esperar(lambda: _despierto(aislado._repuesto))
    return aislado._repuesto


def _cortar(datos):
    """Un corte de REN-04: un valor nuevo cancela la previa en curso cerrando su trabajador."""
    calculo = aislado.CalculoPendiente("previa_visual", datos)
    cortado = calculo.trabajador
    assert cortado is not None
    calculo.cancelar(ya=True)
    # B-546: se lo mata sin esperarlo; con la VPS cargada todavía moría al contar los procesos de la previa siguiente
    _esperar(lambda: cortado.proceso.poll() is not None, 10)


def _pids_vivos(pids):
    if sys.platform != "win32":
        vivos = []
        for pid in pids:
            try:
                os.kill(pid, 0)
                vivos.append(pid)
            except OSError:
                pass
        return vivos
    salida = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True).stdout
    todos = {int(linea.split('","')[1]) for linea in salida.splitlines() if linea.count('","') >= 2}
    return [pid for pid in pids if pid in todos]


def _con_hijos(pid):
    """El pid y los de sus hijos (en Windows el python del venv es un lanzador que abre otro python)."""
    if sys.platform != "win32":
        return [pid]
    salida = subprocess.run(["powershell", "-NoProfile", "-Command",
                             f"(Get-CimInstance Win32_Process -Filter 'ParentProcessId={pid}').ProcessId"],
                            capture_output=True, text=True).stdout
    return [pid] + [int(x) for x in salida.split()]


def test_tras_un_corte_el_repuesto_contesta_el_documento_ya_modificado_sin_importar_opencascade():
    c, datos = _documento_movido()
    aislado.cerrar_trabajador()
    repuesto = _con_repuesto(datos)
    _cortar(datos)
    assert aislado._trabajador is None and aislado._repuesto is repuesto
    pedido = time.time()
    formas = _previa(datos)["formas"]
    assert aislado._trabajador is repuesto
    assert (repuesto.carpeta / "despierto").stat().st_mtime < pedido      # ya había importado OCP antes del pedido
    # el documento de la receta, con el paso que ya movió el cuerpo: no uno viejo ni uno vacío
    assert geo.caja_envolvente(formas[c]) == ((-5.0, -5.0, 45.0), (5.0, 5.0, 55.0))
    assert aislado._repuesto is not None and aislado._repuesto is not repuesto     # ya se abrió el próximo


def test_nunca_mas_de_dos_procesos_y_ninguno_queda_vivo(monkeypatch):
    _, datos = _documento_movido()
    aislado.cerrar_trabajador()
    creados, original = [], aislado._Trabajador.__init__

    def contar(self, *a, **k):
        original(self, *a, **k)
        creados.append(self)

    monkeypatch.setattr(aislado._Trabajador, "__init__", contar)
    pids = set()
    for _ in range(3):
        _con_repuesto(datos)
        for t in creados:
            if t.proceso.poll() is None:
                pids.update(_con_hijos(t.proceso.pid))
        _cortar(datos)
        assert sum(t.proceso.poll() is None for t in creados) <= 2
    _previa(datos)
    assert sum(t.proceso.poll() is None for t in creados) <= 2
    aislado.cerrar_trabajador()                   # al cerrar el documento o la ventana
    assert all(t.proceso.poll() is not None for t in creados)
    _esperar(lambda: not _pids_vivos(pids), 10)


def test_al_salir_no_quedan_procesos_huerfanos():
    script = (
        "import sys, time\n"
        "from omnicad.nucleo import aislado\n"
        "aislado.TRABAJADOR = True\n"               # como conftest: el entorno heredado lo apaga
        "sys.path.insert(0, 'tests')\n"
        "from test_ren05_repuesto import _con_hijos, _con_repuesto, _documento_movido\n"
        "_, datos = _documento_movido()\n"
        "_con_repuesto(datos)\n"
        "pids = _con_hijos(aislado._trabajador.proceso.pid) + _con_hijos(aislado._repuesto.proceso.pid)\n"
        "print(*pids, flush=True)\n")    # sale sin cerrar nada: lo cierra atexit
    salida = subprocess.run([sys.executable, "-c", script], cwd=CLON, capture_output=True, text=True, timeout=180,
                            env=dict(os.environ, PYTHONPATH=str(CLON)))
    assert salida.returncode == 0, salida.stderr[-2000:]
    pids = [int(x) for x in salida.stdout.split()]
    assert len(pids) >= 2
    _esperar(lambda: not _pids_vivos(pids), 10)


def test_un_repuesto_caido_vuelve_al_camino_de_siempre_sin_aviso():
    c, datos = _documento_movido()
    aislado.cerrar_trabajador()
    repuesto = _con_repuesto(datos)
    repuesto.proceso.kill()
    repuesto.proceso.wait()
    _cortar(datos)
    formas = _previa(datos)["formas"]             # sin excepción: arranca uno nuevo, como antes
    assert aislado._trabajador is not repuesto and aislado._trabajador.proceso.poll() is None
    assert geo.caja_envolvente(formas[c]) == ((-5.0, -5.0, 45.0), (5.0, 5.0, 55.0))


def test_el_costo_de_reiniciar_del_repuesto_no_cuenta_lo_que_espero_quieto():
    """REN-04 corta según `costo_reinicio`: el repuesto promovido no lo infla con el tiempo que esperó despierto."""
    _, datos = _documento_movido()
    aislado.cerrar_trabajador()
    repuesto = _con_repuesto(datos)
    time.sleep(1.5)                               # quieto, como mientras la persona mira la previa
    _cortar(datos)
    _previa(datos)
    assert aislado._trabajador is repuesto
    assert aislado.costo_reinicio() < time.time() - repuesto.creado - 1.0


def test_con_un_repuesto_despierto_cortar_cuesta_solo_rehacer_el_documento():
    """REN-04 corta según `costo_reinicio`: con un repuesto despierto pasarse a él no paga arrancar ni importar."""
    _, datos = _documento_movido()
    aislado.cerrar_trabajador()
    _con_repuesto(datos)
    vivo = aislado._trabajador
    assert 0 <= vivo.sincronizar < vivo.arranque
    assert aislado.costo_reinicio() == vivo.sincronizar
    aislado._repuesto.cerrar()                    # recién gastado en un corte: hasta que despierte otro, el costo en frío
    aislado._repuesto = None
    assert aislado.costo_reinicio() == vivo.arranque


def test_sin_ventana_no_queda_un_repuesto_quieto():
    """API, CLI y MCP no cortan previas: un repuesto serían 255 MB quietos sin servir."""
    _, datos = _documento_movido()
    aislado.cerrar_trabajador()
    for _ in range(2):
        aislado.correr_json("previa_visual", datos, 60)
    assert aislado._trabajador is not None and aislado._repuesto is None


def test_si_no_se_puede_abrir_el_repuesto_la_previa_igual_contesta(monkeypatch):
    c, datos = _documento_movido()
    aislado.cerrar_trabajador()
    _previa(datos)
    aislado._repuesto.cerrar()
    aislado._repuesto = None

    def sin_disco(self, repuesto=False):
        raise OSError(28, "No queda espacio en el disco")

    monkeypatch.setattr(aislado._Trabajador, "__init__", sin_disco)
    formas = _previa(datos)["formas"]
    assert geo.caja_envolvente(formas[c]) == ((-5.0, -5.0, 45.0), (5.0, 5.0, 55.0))
    assert aislado._repuesto is None


def test_un_repuesto_que_todavia_no_desperto_no_abarata_el_corte(tmp_path, monkeypatch):
    """Cortar para esperar a un repuesto que sigue importando OpenCascade no adelanta nada: el costo es el de en frío."""
    _, datos = _documento_movido()
    aislado.cerrar_trabajador()
    try:
        _con_repuesto(datos)
        vivo = aislado._trabajador
        aislado._repuesto.cerrar()
        falso = types.SimpleNamespace(proceso=types.SimpleNamespace(poll=lambda: None), carpeta=tmp_path,
                                      cerrar=lambda: None)                 # vivo, sin la marca «despierto»
        monkeypatch.setattr(aislado, "_repuesto", falso)
        assert aislado.costo_reinicio() == vivo.arranque
        (tmp_path / "despierto").touch()
        assert aislado.costo_reinicio() == vivo.sincronizar
    finally:
        monkeypatch.undo()
        aislado.cerrar_trabajador()


@pytest.mark.skipif(sys.platform != "win32", reason="la prioridad baja del repuesto es solo de Windows")
def test_el_repuesto_ya_despierto_vuelve_a_prioridad_normal():
    """Nace con prioridad baja para no frenar el cálculo; si no la recuperara, todo cálculo tras un corte iría lento."""
    import ctypes
    from ctypes import wintypes
    _, datos = _documento_movido()
    aislado.cerrar_trabajador()
    try:
        repuesto = _con_repuesto(datos)
        k32 = ctypes.WinDLL("kernel32")
        k32.OpenProcess.restype = wintypes.HANDLE
        k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        k32.GetPriorityClass.argtypes = [wintypes.HANDLE]
        k32.CloseHandle.argtypes = [wintypes.HANDLE]
        manejo = k32.OpenProcess(0x1000, False, _con_hijos(repuesto.proceso.pid)[-1])    # el python real, no el lanzador
        assert manejo
        try:
            assert k32.GetPriorityClass(manejo) == subprocess.NORMAL_PRIORITY_CLASS
        finally:
            k32.CloseHandle(manejo)
    finally:
        aislado.cerrar_trabajador()


def test_con_poca_memoria_libre_no_se_abre_el_repuesto(monkeypatch):
    """El repuesto quieto pesa ~255 MB: con la PC justa de memoria quita más de lo que da (REN-05b)."""
    _, datos = _documento_movido()
    aislado.cerrar_trabajador()
    _previa(datos)
    aislado._repuesto and aislado._repuesto.cerrar()
    aislado._repuesto = None
    monkeypatch.setattr(aislado, "_memoria_libre_mb", lambda: aislado.MEMORIA_LIBRE_REPUESTO_MB - 1)
    _previa(datos)
    assert aislado._repuesto is None and aislado._trabajador is not None      # la previa contesta igual
    monkeypatch.setattr(aislado, "_memoria_libre_mb", lambda: aislado.MEMORIA_LIBRE_REPUESTO_MB + 1)
    _previa(datos)
    assert aislado._repuesto is not None


def test_repuesto_despierto_solo_con_un_proceso_vivo_y_la_marca(tmp_path, monkeypatch):
    vivo = types.SimpleNamespace(proceso=types.SimpleNamespace(poll=lambda: None), carpeta=tmp_path, cerrar=lambda: None)
    monkeypatch.setattr(aislado, "_repuesto", None)
    assert not aislado.repuesto_despierto()
    monkeypatch.setattr(aislado, "_repuesto", vivo)
    assert not aislado.repuesto_despierto()                       # sin la marca «despierto»
    (tmp_path / "despierto").touch()
    assert aislado.repuesto_despierto()
    vivo.proceso = types.SimpleNamespace(poll=lambda: 1)          # caído
    assert not aislado.repuesto_despierto()


@pytest.mark.skipif(sys.platform != "win32", reason="la prioridad baja del repuesto es solo de Windows")
def test_un_repuesto_que_tarda_en_despertar_pasa_a_prioridad_normal(monkeypatch):
    """Con todos los núcleos ocupados un proceso de prioridad baja no despierta nunca (se midió 120 s+): vencido el plazo
    sube a la normal, aunque todavía no haya despertado (REN-05b). El proceso es uno que nunca despierta (duerme y no
    escribe «despierto»): si sube, lo hizo el reloj, no el despertar. Sube también el python que abre el lanzador del venv,
    que es el que importa."""
    import ctypes
    from ctypes import wintypes
    monkeypatch.setattr(aislado, "PLAZO_PRIORIDAD_BAJA", 1)     # da tiempo a que el lanzador abra el python de verdad
    monkeypatch.setattr(aislado, "_comando", lambda tarea, carpeta: [sys.executable, "-c", "import time; time.sleep(60)"])
    aislado.cerrar_trabajador()
    k32 = ctypes.WinDLL("kernel32")
    k32.OpenProcess.restype = wintypes.HANDLE
    k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k32.GetPriorityClass.argtypes = [wintypes.HANDLE]
    k32.CloseHandle.argtypes = [wintypes.HANDLE]

    def prioridades():
        clases = []
        for pid in _con_hijos(t.proceso.pid):
            manejo = k32.OpenProcess(0x1000, False, pid)
            if manejo:
                clases.append(k32.GetPriorityClass(manejo))
                k32.CloseHandle(manejo)
        return clases

    t = aislado._Trabajador(repuesto=True)
    try:
        _esperar(lambda: set(prioridades()) == {subprocess.NORMAL_PRIORITY_CLASS}, 10)
        assert not (t.carpeta / "despierto").exists()
    finally:
        t.cerrar()
