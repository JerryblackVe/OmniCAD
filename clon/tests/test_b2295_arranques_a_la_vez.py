"""B-2295: con varios OmniCAD a la vez sobre la misma carpeta de datos, los lanzadores del mismo plugin compartían
`plugins_trabajo/<plugin>/.aislamiento` como raíz (el `rmdir` de uno desmontaba la del otro y el `mkdir` daba EEXIST).
La raíz ya no se arma en la carpeta del plugin, y una que el plugin deje ahí (carpeta o enlace) se sigue rechazando."""
import subprocess
import sys
from pathlib import Path

import pytest

from omnicad import sdk, sdk_aislamiento_nativo as aislamiento, sdk_proceso

LINUX = aislamiento.estado_aislamiento()["backend"] == "linux-namespaces"
pytestmark = pytest.mark.skipif(not LINUX, reason="el aislamiento por namespaces es de Linux")


@pytest.fixture
def plugin(monkeypatch, tmp_path):
    """(carpeta de trabajo, `confinar`) con carpeta de datos propia y la plataforma real (el conftest finge Windows)."""
    monkeypatch.setattr(aislamiento.paquetes, "plataforma_actual", lambda: "linux-x64")
    monkeypatch.setattr(sdk, "carpeta_datos", lambda: tmp_path)
    monkeypatch.setattr(sdk_proceso, "_SONDEOS_LINUX", {})
    (tmp_path / "p.whl").write_text("x")
    confinar = {"nombre": "uno", "ruta": str(tmp_path / "p.whl"), "red": False, "programas": False}
    return tmp_path / "plugins_trabajo" / "uno", confinar


def test_treinta_arranques_de_a_tres_entran_todos_aislados(plugin):
    trabajo, confinar = plugin
    fallos = []
    for _ in range(10):
        ordenes = []
        for _ in range(3):
            try:
                ordenes.append(sdk_proceso._arranque_linux([sys.executable, "-c", "open('anduvo', 'w')"], confinar))
            except OSError as exc:              # la comprobación previa también veía la raíz de otro
                fallos.append(str(exc))
        # Los tres lanzadores juntos, como tres OmniCAD: si se lanzan a medida que se arman, casi nunca se cruzan.
        tanda = [subprocess.Popen(orden, cwd=carpeta, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
                 for orden, carpeta in ordenes]
        for proceso in tanda:
            error = proceso.communicate(timeout=60)[1]
            if proceso.returncode:
                fallos.append(error.decode("utf-8", "replace").strip()[-200:])
    assert not fallos, f"{len(fallos)} de 30: {fallos[:3]}"
    assert (trabajo / "anduvo").exists() and not (trabajo / ".aislamiento").exists()


@pytest.mark.parametrize("trampa", ["enlace a una carpeta", "enlace roto", "carpeta con cosas"])
def test_el_lanzador_rechaza_lo_que_el_plugin_deje_en_aislamiento(plugin, tmp_path, trampa):
    """Sin la comprobación de `sdk_proceso` (el plugin puede plantarlo justo después): el último filtro es el lanzador."""
    trabajo, _ = plugin
    trabajo.mkdir(parents=True)
    ajena = tmp_path / "ajena"
    if trampa == "carpeta con cosas":
        (trabajo / ".aislamiento" / "x").mkdir(parents=True)
    else:
        if trampa == "enlace a una carpeta":
            ajena.mkdir()
        (trabajo / ".aislamiento").symlink_to(ajena)
    python = str(Path(getattr(sys, "_base_executable", None) or sys.executable).resolve())
    orden = aislamiento.envolver_python(trabajo, [python, "-c", "open('anduvo', 'w')"], [python, str(tmp_path / "p.whl")], [])
    r = subprocess.run(orden, capture_output=True, timeout=60)
    assert r.returncode == 125 and b"errno 17 EEXIST" in r.stderr
    assert not (trabajo / "anduvo").exists() and not (ajena.exists() and list(ajena.iterdir()))


def test_nada_de_sys_se_puede_pedir_de_lectura():
    """`/sys` es donde se arma la raíz: una ruta de ahí caería dentro de la raíz y no sobre el archivo del anfitrión."""
    from omnicad import sdk_aislamiento_linux      # carga la libc al importarse: en Windows no se puede ni importar

    with pytest.raises(ValueError, match="Rutas de lectura"):
        sdk_aislamiento_linux._rutas_lectura("/sys/kernel")


def _restos(trabajo, tmp_path):
    """Lo que dejó el lanzador viejo cuando dos arranques se cruzaban: carpetas y puntos de montaje, todo vacío (B-2610)."""
    raiz = trabajo / ".aislamiento"
    for carpeta in ("proc", "dev", f"home{tmp_path}"):
        (raiz / carpeta.lstrip("/")).mkdir(parents=True, exist_ok=True)
    (raiz / "dev" / "null").touch()
    (raiz / "home" / "p.whl").touch()
    return raiz


def test_los_restos_vacios_de_un_lanzador_viejo_se_limpian_y_arranca_aislado(plugin, tmp_path):
    trabajo, confinar = plugin
    raiz = _restos(trabajo, tmp_path)
    orden, carpeta = sdk_proceso._arranque_linux([sys.executable, "-c", "open('anduvo', 'w')"], confinar)
    assert not raiz.exists() and "--lectura" in orden                     # sigue saliendo por el lanzador aislado
    r = subprocess.run(orden, cwd=carpeta, capture_output=True, timeout=60)
    assert r.returncode == 0 and (trabajo / "anduvo").exists(), r.stderr


@pytest.mark.parametrize("trampa", ["archivo con datos", "enlace a un archivo", "enlace a una carpeta", "es un enlace"])
def test_lo_que_no_es_un_resto_se_sigue_rechazando_y_no_se_toca_nada_de_afuera(plugin, tmp_path, trampa):
    trabajo, confinar = plugin
    ajena = tmp_path / "ajena"
    (ajena / "vacia").mkdir(parents=True)
    (ajena / "cero").touch()
    if trampa == "es un enlace":
        trabajo.mkdir(parents=True)
        (trabajo / ".aislamiento").symlink_to(ajena)
    else:
        raiz = _restos(trabajo, tmp_path)
        if trampa == "archivo con datos":
            (raiz / "dev" / "x").write_text("ocupada")
        else:
            (raiz / "dev" / "x").symlink_to(ajena / "cero" if trampa == "enlace a un archivo" else ajena)
    with pytest.raises(OSError, match="hay algo en «.aislamiento»"):
        sdk_proceso._arranque_linux([sys.executable, "-c", "pass"], confinar)
    assert (ajena / "vacia").is_dir() and (ajena / "cero").is_file()
