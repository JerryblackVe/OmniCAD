"""P-284: integración con el manifiesto firmado y el ejecutor real (sin GPU física)."""
import hashlib
import shutil
from threading import Event
from types import SimpleNamespace

import pytest
from _omplugin import id_valido, manifiesto

from omnicad import sdk_ejecutor_nativo as ejecutor
from omnicad import sdk_firmas_nativas as firmas
from omnicad import sdk_gpu_nativa as gpu
from omnicad import sdk_historial_nativo as historial
from omnicad import sdk_paquetes_nativos as paquetes
from omnicad import sdk_puertos_nativos as puertos
from omnicad import sdk_tareas_nativas as tareas


def _tarea():
    return {"engine": "motor", "title": "Cálculo", "inputs": {}, "outputs": {},
            "gpu": "cuda", "command": ["calcular", "{device}"]}


def test_manifiesto_firmado_y_permiso():
    ec = pytest.importorskip("cryptography.hazmat.primitives.asymmetric.ec")
    archivos = {"engines/motor.exe": b"motor"}
    datos = manifiesto(archivos, format=7, tasks={"calcular": _tarea()}, permissions=["motores", "gpu"])
    clave = ec.generate_private_key(ec.SECP256R1())
    firmado = firmas.firmar(datos, "Prueba", clave)
    assert firmado["format"] == 7
    assert firmas.estado_firma(firmado)["state"] == "valid"
    assert paquetes._validar_manifiesto(firmado, set(archivos), id_valido, "win-amd64") == datos["files"]
    alterado = {**firmado, "permissions": ["motores"]}
    with pytest.raises(ValueError, match="Firma"):
        paquetes._validar_manifiesto(alterado, set(archivos), id_valido, "win-amd64")
    sin_permiso = firmas.firmar({**datos, "permissions": ["motores"]}, "Prueba", clave)
    with pytest.raises(ValueError, match="GPU"):
        paquetes._validar_manifiesto(sin_permiso, set(archivos), id_valido, "win-amd64")
    antiguo = firmas.firmar({**datos, "format": 6}, "Prueba", clave)
    with pytest.raises(ValueError, match="Permisos"):
        paquetes._validar_manifiesto(antiguo, set(archivos), id_valido, "win-amd64")


@pytest.fixture
def lanzamiento(monkeypatch, tmp_path):
    tarea = _tarea()
    paquete = tmp_path / "paquete"
    motor = paquete / "engines/motor.exe"
    motor.parent.mkdir(parents=True)
    motor.write_bytes(b"motor")
    inventario = {"engines/motor.exe": hashlib.sha256(b"motor").hexdigest()}
    registro = {"sha256": "a", "manifest": {"format": 7, "tasks": {"calcular": tarea},
                "engines": {"motor": "engines/motor.exe"}, "permissions": ["gpu", "motores"],
                "files": inventario}}
    monkeypatch.setattr(ejecutor.gestor, "disponible", lambda: True)
    monkeypatch.setattr(ejecutor.gestor, "instalados", lambda: {"motor": registro})
    monkeypatch.setattr(ejecutor.gestor, "concedido", lambda nombre: True)
    monkeypatch.setattr(ejecutor.gestor, "extraccion", lambda nombre: paquete)
    monkeypatch.setattr(ejecutor.gestor, "config", lambda nombre: {})
    monkeypatch.setattr(ejecutor.gestor, "carpeta", lambda: tmp_path)
    monkeypatch.setattr(ejecutor, "carpeta_trabajos", lambda: tmp_path / "trabajos")
    argv = []

    def proceso(ruta, argumentos, carpeta, entorno, limites, **kwargs):
        argv.append(argumentos)
        return SimpleNamespace(carpeta=carpeta, cancelar=lambda: None)

    # Sin el aislamiento real del sistema (en Linux lo tapa AppArmor; sus pruebas están en test_sdk_aislamiento_linux).
    monkeypatch.setattr(ejecutor.aislamiento, "usa_job_object", lambda: True)
    monkeypatch.setattr(ejecutor.custodia, "EjecucionCustodiada", proceso)
    return registro, argv


@pytest.mark.parametrize("disponible,dispositivo", [(False, "cpu"), (True, "cuda")])
def test_ejecutor_sustituye_dispositivo(monkeypatch, lanzamiento, disponible, dispositivo):
    _, argv = lanzamiento
    monkeypatch.setattr(gpu, "cuda_disponible", lambda: disponible)
    ejecucion = ejecutor.iniciar_tarea("motor", "calcular", entradas={})
    assert len(argv) == 1 and argv[0][1:] == ["calcular", dispositivo]
    assert gpu.datos_dispositivo(ejecucion)["device"] == dispositivo


def test_error_gpu_despues_de_arrancar_no_relanza(monkeypatch, lanzamiento):
    """El fallo del runtime CUDA se informa y no dispara otra detección ni otro intento en CPU."""
    _, argv = lanzamiento
    detecciones = []

    def detectar():
        detecciones.append(True)
        return True

    def fallo(ruta, argumentos, carpeta, entorno, limites, **kwargs):
        argv.append(argumentos)
        return SimpleNamespace(carpeta=carpeta, cancelar=lambda: None, esperar=lambda *_: "fallido",
                               progreso=1.0, mensaje="El motor terminó con error", salida_motor="Falló el runtime CUDA")

    monkeypatch.setattr(gpu, "cuda_disponible", detectar)
    monkeypatch.setattr(ejecutor.custodia, "EjecucionCustodiada", fallo)
    ejecucion = ejecutor.iniciar_tarea("motor", "calcular", entradas={})
    trabajo = tareas.Trabajo("motor", "calcular", _tarea(), ejecucion)
    assert trabajo.esperar(1) == "fallido"
    assert trabajo.mensaje == "El motor terminó con error"
    assert trabajo.datos()["device"] == "cuda"
    assert argv[0][1:] == ["calcular", "cuda"] and len(argv) == 1 and len(detecciones) == 1
    assert "\n" not in trabajo.mensaje and "Traceback" not in trabajo.mensaje


def test_ejecutor_no_detecta_sin_autorizacion(monkeypatch, lanzamiento):
    _, argv = lanzamiento
    monkeypatch.setattr(ejecutor.gestor, "concedido", lambda nombre: False)
    monkeypatch.setattr(firmas, "exigir_firma", lambda manifiesto: None)
    monkeypatch.setattr(gpu, "cuda_disponible", lambda: pytest.fail("Detectó sin autorización"))
    with pytest.raises(PermissionError):
        ejecutor.iniciar_tarea("motor", "calcular", entradas={})
    assert not argv


def test_ejecutor_cancelado_durante_deteccion(monkeypatch, lanzamiento):
    _, argv = lanzamiento
    cancelar = Event()

    def detectar():
        cancelar.set()
        return False

    monkeypatch.setattr(gpu, "cuda_disponible", detectar)
    with pytest.raises(InterruptedError):
        ejecutor.iniciar_tarea("motor", "calcular", entradas={}, cancelacion=cancelar)
    assert not argv


def test_ejecutor_cambio_identidad_durante_deteccion(monkeypatch, lanzamiento):
    registro, argv = lanzamiento

    def detectar():
        registro["sha256"] = "b"
        return False

    monkeypatch.setattr(gpu, "cuda_disponible", detectar)
    with pytest.raises(PermissionError, match="Cambió"):
        ejecutor.iniciar_tarea("motor", "calcular", entradas={})
    assert not argv


def test_formato_6_sin_gpu_no_detecta_ni_cambia(monkeypatch, lanzamiento):
    """Un paquete formato 6 sigue corriendo igual: sin detección ni campos de dispositivo."""
    registro, argv = lanzamiento
    registro["manifest"] = {"format": 6, "tasks": {"calcular": {
        "engine": "motor", "title": "Cálculo", "inputs": {}, "outputs": {}, "command": ["calcular"]}},
        "engines": {"motor": "engines/motor.exe"}, "permissions": ["motores"],
        "files": registro["manifest"]["files"]}
    monkeypatch.setattr(gpu, "cuda_disponible", lambda: pytest.fail("Detectó GPU en formato 6"))
    ejecucion = ejecutor.iniciar_tarea("motor", "calcular", entradas={})
    assert argv[0][1:] == ["calcular"]
    assert gpu.datos_dispositivo(ejecucion) == {}


def test_declaracion_gpu_sobrevive_al_historial(tmp_path):
    """P-279: una tarea GPU firmada se guarda y se recupera intacta para poder repetirla."""
    tarea = {"engine": "motor", "title": "Cálculo", "inputs": {}, "outputs": {},
             "gpu": "cuda", "command": ["calcular", "{device}"]}
    carpeta = tmp_path / "trabajos" / "abcdef012345"
    (carpeta / "entrada").mkdir(parents=True)
    (carpeta / "salida").mkdir()
    archivo = historial.Archivo(carpeta, "motor", "calcular", tarea, "a" * 64, {}, {})
    try:
        archivo.copiar_salidas(carpeta)
        archivo.finalizar("listo", "", "")
    finally:
        archivo.cerrar()
    assert historial.recuperar(archivo.carpeta)["declaration"] == tarea


@pytest.mark.parametrize("formato", [1, 2, 3, 4, 5, 6])
def test_formatos_anteriores_rechazan_la_clave_gpu(formato):
    """Criterio 1: el formato viejo no admite la clave `gpu`, ni siquiera con el comando correcto."""
    tarea = {"engine": "motor", "title": "Cálculo", "command": ["calcular", "{device}"], "gpu": "cuda"}
    if formato == 1:
        tarea.update(input=None, output=None)
    else:
        tarea.update(inputs={}, outputs={})
    with pytest.raises(ValueError, match="Claves"):
        paquetes._tarea("calcular", tarea, {"motor": "engines/motor.exe"}, ["motores", "gpu"], id_valido, formato)


@pytest.mark.parametrize("formato", [1, 2, 3, 4, 5])
def test_formatos_anteriores_rechazan_el_permiso_gpu(formato):
    """Criterio 1: los formatos sin firma tampoco aceptan el permiso `gpu`."""
    archivos = {"engines/motor.exe": b"motor"}
    datos = manifiesto(archivos, format=formato, permissions=["motores", "gpu"])
    with pytest.raises(ValueError, match="Permisos"):
        paquetes._validar_manifiesto(datos, set(archivos), id_valido, "win-amd64")


class _EjecucionHistorial:
    progreso = 1.0
    mensaje = ""
    salida_motor = "fin"

    def __init__(self, carpeta):
        self.carpeta = carpeta

    def esperar(self, timeout=None):
        return "terminado"

    def descartar(self):
        shutil.rmtree(self.carpeta)


def test_trabajo_guardado_formato_6_se_lee_y_repite(tmp_path, monkeypatch):
    """P-279 convive con P-284: un trabajo guardado de un paquete formato 6 se recupera y se repite igual."""
    tarea = {"engine": "motor", "title": "Datos",
             "inputs": {"tabla": {"format": "csv", "label": "Tabla", "source": "file"}},
             "outputs": {"informe": {"format": "json", "label": "Informe"}},
             "command": ["{tabla}", "{informe}"]}
    registro = {"sha256": "a" * 64, "manifest": {"format": 6, "tasks": {"datos": tarea}}}
    instalado = {"motor": registro}
    base, llamadas = tmp_path / "trabajos", []
    monkeypatch.setattr(tareas.gestor, "instalados", lambda: instalado)
    monkeypatch.setattr(tareas.gestor, "config", lambda _: {})
    monkeypatch.setattr(tareas.gestor, "concedido", lambda _: True)
    monkeypatch.setattr(tareas.gestor, "disponible", lambda: True)
    monkeypatch.setattr(tareas.ejecutor, "carpeta_trabajos", lambda: base)
    monkeypatch.setattr(tareas, "_TRABAJOS", {})

    def iniciar(plugin, tarea_id, valores, *, entradas, preparado, sha_esperado, cancelacion, config_esperada=None):
        assert plugin == "motor" and tarea_id == "datos" and sha_esperado == registro["sha256"]
        carpeta = base / f"{len(llamadas):012x}"
        carpeta.mkdir(parents=True)
        puertos.preparar_archivos(carpeta, tarea, tareas.paquetes.EXTENSIONES, entradas, {})
        preparado(carpeta, tarea, sha_esperado, valores or {}, {})
        llamadas.append((carpeta / "entrada/tabla.csv").read_bytes())
        (carpeta / "salida/informe.json").write_bytes(b'{"media":5}')
        return _EjecucionHistorial(carpeta)

    monkeypatch.setattr(tareas.ejecutor, "iniciar_tarea", iniciar)
    ruta = tmp_path / "tabla.csv"
    ruta.write_bytes(b"a\n5\n")
    t = tareas.iniciar("motor", "datos", entradas={"tabla": {"file": str(ruta)}})
    assert t.esperar(5) == "listo" and "device" not in t.datos()
    tareas._TRABAJOS.clear()
    recuperado = tareas.trabajo(t.id)
    assert recuperado.datos()["recovered"] and recuperado.datos()["can_retry"]
    ruta.write_bytes(b"a\n9\n")
    otro = tareas.repetir(t.id)
    assert otro.esperar(5) == "listo" and otro.id != t.id
    assert llamadas == [b"a\n5\n", b"a\n5\n"]
