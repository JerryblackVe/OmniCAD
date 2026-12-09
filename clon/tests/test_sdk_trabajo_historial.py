"""P-279: registro de trabajos y recuperación; motor sustituido, disco real."""
import shutil

import pytest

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


@pytest.fixture
def entorno(tmp_path, monkeypatch):
    import hashlib

    paquete = tmp_path / "paquete"
    paquete.mkdir()
    ejecutable = paquete / "motor.bin"
    ejecutable.write_bytes(b"motor")
    info = ejecutable.stat()
    manifiesto = {"format": 1, "tasks": {"datos": TAREA}, "engines": {"motor": "motor.bin"},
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
        puertos.preparar_archivos(carpeta, TAREA, tareas.paquetes.EXTENSIONES, entradas, {})
        archivo = preparado(carpeta, TAREA, sha_esperado, valores or {}, config)
        buscar = opciones.get("buscar_cache")
        reutilizada = buscar(archivo, carpeta, cancelacion) if buscar is not None else None
        if reutilizada is not None:
            return reutilizada
        llamadas.append((carpeta / "entrada/tabla.csv").read_bytes())
        (carpeta / "salida/informe.json").write_bytes(b'{"media":5}')
        return Ejecucion(carpeta)

    monkeypatch.setattr(tareas.ejecutor, "iniciar_tarea", iniciar)
    ruta = tmp_path / "tabla.csv"
    ruta.write_bytes(b"a\n5\n")
    return ruta, instalado, config, llamadas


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
