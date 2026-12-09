"""P-279: registro de trabajos y recuperación; motor sustituido, disco real."""
import shutil

import pytest

from omnicad import sdk_gpu_nativa as gpu
from omnicad import sdk_tareas_nativas as tareas
from omnicad import sdk_puertos_nativos as puertos

TAREA = {"engine": "motor", "title": "Datos", "inputs": {"tabla": {"format": "csv", "label": "Tabla",
         "source": "file"}}, "outputs": {"informe": {"format": "json", "label": "Informe"}},
         "command": ["{tabla}", "{informe}"]}


class Ejecucion:
    progreso = 1.0
    mensaje = ""
    salida_motor = "fin"

    def __init__(self, carpeta):
        self.carpeta = carpeta

    def esperar(self):
        return "terminado"

    def descartar(self):
        shutil.rmtree(self.carpeta)


def _montar(tmp_path, monkeypatch, tarea, puerto, extension, contenido, ejecucion=Ejecucion):
    """Plugin instalado y motor sustituido; `puerto.extension` es la entrada que el motor «lee»."""
    import hashlib

    paquete = tmp_path / "paquete"
    paquete.mkdir()
    ejecutable = paquete / "motor.bin"
    ejecutable.write_bytes(b"motor")
    info = ejecutable.stat()
    manifiesto = {"format": 1, "tasks": {"datos": tarea}, "engines": {"motor": "motor.bin"},
                  "files": {"motor.bin": hashlib.sha256(b"motor").hexdigest()}}
    registro = {"sha256": "a" * 64, "manifest": manifiesto,
                "files": {"motor.bin": [info.st_size, info.st_mtime_ns]}}
    instalado = {"motor": registro}
    config = {"precision": 3}
    llamadas = []
    intentos = []
    base = tmp_path / "trabajos"
    monkeypatch.setattr(tareas.gestor, "instalados", lambda: instalado)
    monkeypatch.setattr(tareas.gestor, "extraccion", lambda _: paquete)
    monkeypatch.setattr(tareas.gestor, "config", lambda _: config, raising=False)
    monkeypatch.setattr(tareas.gestor, "concedido", lambda _: True)
    monkeypatch.setattr(tareas.gestor, "disponible", lambda: True)
    monkeypatch.setattr(tareas.ejecutor, "carpeta_trabajos", lambda: base, raising=False)
    monkeypatch.setattr(tareas, "_TRABAJOS", {})

    def iniciar(plugin, tarea_id, valores, *, entradas, preparado, sha_esperado, cancelacion, config_esperada=None,
                **opciones):
        assert plugin == "motor" and tarea_id == "datos" and sha_esperado == registro["sha256"]
        if config_esperada is not None:
            assert config_esperada == config
        carpeta = base / f"{len(intentos):012x}"
        intentos.append(carpeta)
        carpeta.mkdir(parents=True)
        puertos.preparar_archivos(carpeta, tarea, tareas.paquetes.EXTENSIONES, entradas,
                                  {gpu.MARCADOR: "cpu"} if "gpu" in tarea else {})
        archivo = preparado(carpeta, tarea, sha_esperado, valores or {}, config)
        buscar = opciones.get("buscar_cache")
        reutilizada = buscar(archivo, carpeta, cancelacion) if buscar is not None else None
        if reutilizada is not None:
            return reutilizada
        llamadas.append((carpeta / f"entrada/{puerto}.{extension}").read_bytes())
        (carpeta / "salida/informe.json").write_bytes(b'{"media":5}')
        lanzada = ejecucion(carpeta)
        if getattr(lanzada, "dispositivo", None) is not None:    # como `iniciar_tarea`: lo guarda ella
            archivo.dispositivo(lanzada.dispositivo, lanzada.aviso_dispositivo)
        return lanzada

    monkeypatch.setattr(tareas.ejecutor, "iniciar_tarea", iniciar)
    ruta = tmp_path / f"{puerto}.{extension}"
    ruta.write_bytes(contenido)
    return ruta, instalado, config, llamadas


@pytest.fixture
def entorno(tmp_path, monkeypatch):
    return _montar(tmp_path, monkeypatch, TAREA, "tabla", "csv", b"a\n5\n")


def test_reabrir_repetir_exportar(entorno, tmp_path):
    ruta, instalado, config, llamadas = entorno
    t = tareas.iniciar("motor", "datos", entradas={"tabla": {"file": str(ruta)}})
    assert t.esperar(5) == "listo" and not t.ejecucion.carpeta.exists()
    tareas._TRABAJOS.clear()
    recuperado = tareas.trabajo(t.id)
    assert recuperado.datos()["recovered"] and recuperado.datos()["can_retry"]
    assert tareas.resultado_listo(recuperado, "informe").leer() == {"media": 5}
    ruta.write_bytes(b"a\n9\n")
    otro = tareas.repetir(t.id)
    assert otro.esperar(5) == "listo" and otro.id != t.id
    assert llamadas == [b"a\n5\n", b"a\n5\n"]
    assert len(tareas.trabajos()) == 2
    config["precision"] = 4
    with pytest.raises(ValueError, match="nuevas entradas"):
        tareas.repetir(t.id)
    instalado.clear()
    assert tareas.exportar_resultado(t.id, tmp_path / "informe.json").read_bytes() == b'{"media":5}'
    with pytest.raises(PermissionError, match="versión"):
        tareas.aplicar_trabajo(None, t.id)


def test_cache_segundo_opt_in_no_lanza_motor_y_sobrevive_reinicio(entorno):
    ruta, _, _, llamadas = entorno
    primero = tareas.iniciar("motor", "datos", entradas={"tabla": {"file": str(ruta)}}, usar_cache=True)
    assert primero.esperar(5) == "listo" and "cache_hit" not in primero.datos()
    assert llamadas == [b"a\n5\n"]
    tareas._TRABAJOS.clear()  # otra sesión: solo queda el historial en disco
    segundo = tareas.iniciar("motor", "datos", entradas={"tabla": {"file": str(ruta)}}, usar_cache=True)
    assert segundo.esperar(5) == "listo" and segundo.id != primero.id
    assert llamadas == [b"a\n5\n"]  # el acierto no ejecutó el motor
    assert segundo.datos()["cache_hit"] and segundo.datos()["cache_source"] == primero.id
    assert segundo.mensaje == "Resultado reutilizado de caché"
    assert tareas.resultado_listo(segundo, "informe").leer() == {"media": 5}
    tareas._TRABAJOS.clear()
    recuperado = tareas.trabajo(segundo.id)
    assert recuperado.datos()["recovered"] and recuperado.datos()["cache_hit"]
    assert tareas.resultado_listo(recuperado, "informe").leer() == {"media": 5}
    copia = segundo.archivo.carpeta / "salida/informe.json"
    original = primero.archivo.carpeta / "salida/informe.json"
    copia.write_bytes(b'{"media":9}')
    assert original.read_bytes() == b'{"media":5}'  # copias independientes


def test_cache_solo_opt_in_y_repetir_siempre_ejecuta(entorno):
    ruta, _, _, llamadas = entorno
    for _ in range(2):
        t = tareas.iniciar("motor", "datos", entradas={"tabla": {"file": str(ruta)}})
        assert t.esperar(5) == "listo" and "cache_key" not in t.archivo.registro
    tercero = tareas.iniciar("motor", "datos", entradas={"tabla": {"file": str(ruta)}}, usar_cache=True)
    assert tercero.esperar(5) == "listo" and "cache_hit" not in tercero.datos()
    assert len(llamadas) == 3  # los trabajos sin opt-in no son candidatos
    cuarto = tareas.iniciar("motor", "datos", entradas={"tabla": {"file": str(ruta)}}, usar_cache=True)
    assert cuarto.esperar(5) == "listo" and cuarto.datos()["cache_hit"]
    assert len(llamadas) == 3
    repetido = tareas.repetir(tercero.id)
    assert repetido.esperar(5) == "listo" and "cache_hit" not in repetido.datos()
    assert len(llamadas) == 4


def test_dano_no_publica_resultado(entorno):
    ruta, _, _, _ = entorno
    t = tareas.iniciar("motor", "datos", entradas={"tabla": {"file": str(ruta)}})
    assert t.esperar(5) == "listo"
    tareas._TRABAJOS.clear()
    (t.archivo.carpeta / "salida/informe.json").write_bytes(b'{"media":8}')
    recuperado = tareas.trabajo(t.id)
    with pytest.raises(RuntimeError, match="No se recuperó"):
        tareas.resultado_listo(recuperado)
    assert recuperado.estado == "no_recuperable"
    assert recuperado.datos()["can_retry"]


def test_historial_mas_de_diez(entorno):
    ruta, _, _, _ = entorno
    ids = []
    for _ in range(12):
        t = tareas.iniciar("motor", "datos", entradas={"tabla": {"file": str(ruta)}})
        assert t.esperar(5) == "listo"
        ids.append(t.id)
    assert len(tareas._TRABAJOS) == tareas.TOPE_TERMINADOS
    assert {t.id for t in tareas.trabajos()} == set(ids)
    assert tareas.resultado_listo(tareas.trabajo(ids[0])).leer() == {"media": 5}


def _tarea_pieza(formato, **extra):
    return {"engine": "motor", "title": "Malla", "inputs": {"pieza": {"format": formato, "label": "Pieza"}},
            "outputs": {"informe": {"format": "json", "label": "Informe"}},
            "args": {"veces": {"type": "int", "label": "Veces", "default": 1, "min": 1, "max": 5}},
            "command": ["{pieza}", "{informe}"], **extra}


@pytest.mark.parametrize("formato", ["step", "stl"])
def test_repetir_con_step_o_stl_y_parametros(tmp_path, monkeypatch, formato):
    """P-385: repetir copia la geometría guardada y conserva los parámetros, sin pedir entradas nuevas."""
    from omnicad import api

    tarea = _tarea_pieza(formato)
    _, _, _, llamadas = _montar(tmp_path, monkeypatch, tarea, "pieza", formato, b"")
    sesion = api.Sesion()
    assert api.llamar(sesion, "create_box", {"length": 10, "width": 10, "height": 10})["ok"]
    cuerpos = list(sesion.doc.estado_final.cuerpos.values())
    t = tareas.iniciar("motor", "datos", {"veces": 3}, entradas={"pieza": cuerpos})
    assert t.esperar(5) == "listo" and t.archivo.registro["args"] == {"veces": 3}
    tareas._TRABAJOS.clear()
    assert tareas.trabajo(t.id).datos()["can_retry"]
    otro = tareas.repetir(t.id)
    assert otro.esperar(5) == "listo" and otro.id != t.id
    assert len(llamadas) == 2 and llamadas[0] == llamadas[1] and llamadas[0]
    assert otro.archivo.registro["args"] == {"veces": 3}
    assert tareas.resultado_listo(tareas.trabajo(otro.id), "informe").leer() == {"media": 5}


@pytest.mark.parametrize("estado", ["corriendo", "preparando"])
def test_no_cancela_un_trabajo_ajeno(entorno, tmp_path, estado):
    """P-385: un trabajo de otra sesión (cerrojo ajeno) se ve, pero esta sesión no lo cancela ni lo reclama."""
    import json

    from omnicad import sdk_historial_nativo as historial

    base = tmp_path / "trabajos" / "abcdef012345"
    (base / "entrada").mkdir(parents=True)
    (base / "salida").mkdir()
    (base / "entrada/tabla.csv").write_bytes(b"a\n5\n")
    ajeno = historial.Archivo(base, "motor", "datos", TAREA, "a" * 64, {}, {})      # sigue «corriendo» y con cerrojo
    try:
        if estado == "preparando":
            ruta = ajeno.carpeta / "registro.json"
            ruta.write_text(json.dumps({**ajeno.registro, "state": "preparando"}))
        t = tareas.trabajo("abcdef012345")
        assert t.datos()["recovered"] and t.estado == estado
        with pytest.raises(RuntimeError, match="^No disponible: trabajo de otra sesión$"):
            t.cancelar()
        assert t.estado == estado and historial.recuperar(ajeno.carpeta)["state"] == estado
    finally:
        ajeno.cerrar()


def test_dispositivo_se_conserva_al_reabrir(tmp_path, monkeypatch):
    """P-292: una tarea con GPU/CPU elegida informa el mismo dispositivo y aviso después de reabrir y al repetir."""
    class EjecucionGpu(Ejecucion):
        dispositivo, aviso_dispositivo = "cpu", "Sin GPU: se usa la CPU"

    tarea = {**TAREA, "gpu": "cuda", "command": ["{tabla}", "{informe}", "{device}"]}
    ruta, _, _, _ = _montar(tmp_path, monkeypatch, tarea, "tabla", "csv", b"a\n5\n", EjecucionGpu)
    t = tareas.iniciar("motor", "datos", entradas={"tabla": {"file": str(ruta)}})
    assert t.esperar(5) == "listo"
    esperado = {"device": "cpu", "device_message": "Sin GPU: se usa la CPU"}
    assert {k: t.datos()[k] for k in esperado} == esperado
    tareas._TRABAJOS.clear()
    recuperado = tareas.trabajo(t.id)
    assert recuperado.datos()["recovered"] and {k: recuperado.datos()[k] for k in esperado} == esperado
    otro = tareas.repetir(t.id)
    assert otro.esperar(5) == "listo" and {k: otro.datos()[k] for k in esperado} == esperado


def test_sin_gpu_no_aparece_dispositivo(entorno):
    ruta, _, _, _ = entorno
    t = tareas.iniciar("motor", "datos", entradas={"tabla": {"file": str(ruta)}})
    assert t.esperar(5) == "listo"
    tareas._TRABAJOS.clear()
    assert "device" not in tareas.trabajo(t.id).datos() and "device" not in t.archivo.registro


@pytest.mark.parametrize("corte", ["mitad", "vacio"])
def test_registro_truncado_se_ve_como_no_recuperable(entorno, corte):
    """P-385: con el registro cortado el trabajo figura «no recuperable» con un mensaje de un renglón y no se repite."""
    ruta, _, _, _ = entorno
    t = tareas.iniciar("motor", "datos", entradas={"tabla": {"file": str(ruta)}})
    assert t.esperar(5) == "listo"
    tareas._TRABAJOS.clear()
    registro = t.archivo.carpeta / "registro.json"
    crudo = registro.read_bytes()
    registro.write_bytes(crudo[:len(crudo) // 2] if corte == "mitad" else b"")
    datos = tareas.trabajo(t.id).datos()
    assert datos["state"] == "no_recuperable" and datos["message"] == tareas.historial.NO_RECUPERABLE
    assert "\n" not in datos["message"] and not datos["has_result"] and not datos["can_retry"]
    with pytest.raises(ValueError, match="^No se recuperó: volvé a correrlo$"):
        tareas.repetir(t.id)
