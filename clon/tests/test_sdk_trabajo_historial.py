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
    registro = {"sha256": "a" * 64, "manifest": {"tasks": {"datos": TAREA}}}
    instalado = {"motor": registro}
    config = {"precision": 3}
    llamadas = []
    base = tmp_path / "trabajos"
    monkeypatch.setattr(tareas.gestor, "instalados", lambda: instalado)
    monkeypatch.setattr(tareas.gestor, "config", lambda _: config, raising=False)
    monkeypatch.setattr(tareas.gestor, "concedido", lambda _: True)
    monkeypatch.setattr(tareas.gestor, "disponible", lambda: True)
    monkeypatch.setattr(tareas.ejecutor, "carpeta_trabajos", lambda: base, raising=False)
    monkeypatch.setattr(tareas, "_TRABAJOS", {})

    def iniciar(plugin, tarea_id, valores, *, entradas, preparado, sha_esperado, cancelacion, config_esperada=None):
        assert plugin == "motor" and tarea_id == "datos" and sha_esperado == registro["sha256"]
        if config_esperada is not None:
            assert config_esperada == config
        carpeta = base / f"{len(llamadas):012x}"
        carpeta.mkdir(parents=True)
        puertos.preparar_archivos(carpeta, TAREA, tareas.paquetes.EXTENSIONES, entradas, {})
        preparado(carpeta, TAREA, sha_esperado, valores or {}, config)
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
