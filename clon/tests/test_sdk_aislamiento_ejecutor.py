"""P-271: el punto de entrada no tiene una vía de reserva; no prueba el kernel por mocks."""
import hashlib
import sys
from types import SimpleNamespace

import pytest

from omnicad import sdk_aislamiento_nativo as aislamiento
from omnicad import sdk_ejecutor_nativo as ejecutor
from omnicad import sdk_gestor_nativo as gestor


@pytest.fixture
def instalado(tmp_path, monkeypatch):
    version = tmp_path / "paquete"
    (version / "engines").mkdir(parents=True)
    motor = version / "engines/motor"
    motor.write_bytes(b"motor")
    tarea = {"engine": "motor", "title": "Prueba", "inputs": {}, "outputs": {},
             "command": ["prueba"]}
    m = {"engines": {"motor": "engines/motor"}, "tasks": {"prueba": tarea},
         "files": {"engines/motor": hashlib.sha256(b"motor").hexdigest()}}
    monkeypatch.setattr(gestor, "disponible", lambda: True)
    registro = {"manifest": m, "sha256": "a" * 64}
    monkeypatch.setattr(gestor, "instalados", lambda: {"p": registro})
    monkeypatch.setattr(gestor, "carpeta", lambda: tmp_path)
    monkeypatch.setattr(gestor, "concedido", lambda _: True)
    monkeypatch.setattr(gestor, "extraccion", lambda _: version)
    monkeypatch.setattr(gestor, "config", lambda _: {})
    trabajos = tmp_path / "trabajos"
    monkeypatch.setattr(ejecutor, "carpeta_trabajos", lambda: trabajos)
    # Estas pruebas son el camino Linux: en Windows el motor corre con el Job Object (P-290).
    monkeypatch.setattr(aislamiento, "usa_job_object", lambda: False)
    monkeypatch.setattr(aislamiento, "usa_appcontainer", lambda: False)
    # Prueban despacho Linux con un lanzador sustituido, no certifican el kernel.
    return version, trabajos


def test_falta_control_no_inicia_y_limpia(instalado, monkeypatch):
    _, trabajos = instalado

    def falla(*args, **kwargs):
        raise OSError("namespace denegado")

    monkeypatch.setattr(aislamiento, "envolver", falla)
    monkeypatch.setattr(ejecutor.custodia, "EjecucionCustodiada",
                        lambda *a, **k: pytest.fail("Lanzamiento sin aislamiento"))
    with pytest.raises(ValueError, match="No disponible: aislamiento Linux"):
        ejecutor.iniciar_tarea("p", "prueba")
    assert list(trabajos.iterdir()) == []


def test_pasa_solo_el_lanzador(instalado, monkeypatch):
    version, trabajos = instalado
    llamadas = []

    def envolver(paquete, trabajo, argv, *, confirmar=False):
        assert confirmar
        assert paquete == version
        assert argv == [str(version / "engines/motor"), "prueba"]
        assert trabajo.parent == trabajos
        return ["lanzador-de-confianza", "argumentos"]

    def crear(ruta, argv, trabajo, entorno, limites, **kw):
        llamadas.append(argv)
        assert entorno["PATH"] == "/usr/bin:/bin" and kw["confirmar_aislamiento"] and kw["es_python"] is False
        return SimpleNamespace(carpeta=trabajo, cancelar=lambda: None, esperar=lambda *_: "terminado",
                               mensaje="", progreso=None, salida_motor="", codigo=0)

    monkeypatch.setattr(aislamiento, "envolver", envolver)
    monkeypatch.setattr(ejecutor.custodia, "EjecucionCustodiada", crear)
    assert ejecutor.iniciar_tarea("p", "prueba").carpeta.parent == trabajos
    assert llamadas == [["lanzador-de-confianza", "argumentos"]]


def test_vigilancia_no_sigue_enlaces(tmp_path):
    trabajo = tmp_path / "trabajo"
    trabajo.mkdir()
    externo = tmp_path / "externo"
    externo.write_bytes(b"x" * 100000)
    try:
        enlace = trabajo / "enlace"
        enlace.symlink_to(externo)
        (trabajo / "directorio").symlink_to(tmp_path, target_is_directory=True)
    except OSError:
        pytest.skip("Sistema sin enlaces simbólicos")
    (trabajo / "real").write_bytes(b"abc")
    assert ejecutor.tamano_carpeta(trabajo) == 3 + enlace.lstat().st_size


def test_cambio_version_no_lanza(instalado, monkeypatch):
    _, trabajos = instalado
    original = gestor.instalados()
    llamadas = []

    def instalados():
        llamadas.append(1)
        if len(llamadas) == 1:
            return original
        return {"p": {**original["p"], "sha256": "b" * 64}}

    monkeypatch.setattr(gestor, "instalados", instalados)
    monkeypatch.setattr(ejecutor.custodia, "EjecucionCustodiada",
                        lambda *a, **k: pytest.fail("Lanzó otra versión"))
    with pytest.raises(PermissionError, match="Cambió la versión"):
        ejecutor.iniciar_tarea("p", "prueba")
    assert list(trabajos.iterdir()) == []


@pytest.mark.skipif(sys.platform != "win32", reason="Las uniones son de Windows")
def test_vigilancia_no_entra_en_uniones(tmp_path):
    """B-1087: una unión puede apuntar a todo el disco y dejar al vigía sin atender Cancelar."""
    import _winapi

    trabajo, externo = tmp_path / "trabajo", tmp_path / "externo"
    trabajo.mkdir()
    externo.mkdir()
    (externo / "grande").write_bytes(b"x" * 100000)
    _winapi.CreateJunction(str(externo), str(trabajo / "union"))
    (trabajo / "real").write_bytes(b"abc")
    assert ejecutor.tamano_carpeta(trabajo) == 3
