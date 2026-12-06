"""scripts/vps.py (P-267): el lado VPS sobre repos temporales, sin red ni SSH."""

import importlib.util
import io
import json
import shlex
import subprocess
import tarfile
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location("vps", Path(__file__).parents[2] / "scripts" / "vps.py")
vps = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(vps)


def _git(carpeta, *args):
    subprocess.run(["git", "-C", str(carpeta), "-c", "user.name=t", "-c", "user.email=t@t",
                    "-c", "core.autocrlf=false", *args], check=True, capture_output=True)


@pytest.fixture
def repos(tmp_path):
    pc, remoto = tmp_path / "pc", tmp_path / "vps"
    pc.mkdir()
    _git(pc, "init", "-q", "-b", "main")
    (pc / ".gitignore").write_text("evidencias/\n", encoding="utf-8")
    (pc / "a.txt").write_text("uno\n", encoding="utf-8")
    _git(pc, "add", "-A")
    _git(pc, "commit", "-q", "-m", "1")
    _git(tmp_path, "clone", "-q", str(pc), str(remoto))
    (remoto / "a.txt").write_text("sucio\n", encoding="utf-8")  # la carpeta compartida desordenada
    (pc / "a.txt").write_text("dos\n", encoding="utf-8")
    _git(pc, "commit", "-q", "-am", "2")

    def paquete():
        ruta = tmp_path / "main.bundle"
        _git(pc, "bundle", "create", str(ruta), "main")
        return ruta

    return remoto, paquete


def test_abrir_da_copia_limpia_de_la_main_de_la_pc(repos):
    remoto, paquete = repos
    datos = vps.abrir_vps(remoto, paquete(), "P-1")
    assert (Path(datos["carpeta"]) / "a.txt").read_text(encoding="utf-8") == "dos\n"
    assert (remoto / "a.txt").read_text(encoding="utf-8") == "sucio\n"  # no se tocó


def test_con_una_tarea_abierta_no_abre_otra_y_la_misma_se_sigue(repos):
    remoto, paquete = repos
    primera = vps.abrir_vps(remoto, paquete(), "P-1")
    (Path(primera["carpeta"]) / "a.txt").write_text("a medias\n", encoding="utf-8")
    with pytest.raises(vps.Fallo, match="P-1"):
        vps.abrir_vps(remoto, paquete(), "P-2")
    otra_vez = vps.abrir_vps(remoto, paquete(), "P-1")
    assert otra_vez["seguida"] and otra_vez["carpeta"] == primera["carpeta"]
    assert (Path(otra_vez["carpeta"]) / "a.txt").read_text(encoding="utf-8") == "a medias\n"
    assert vps.abrir_vps(remoto, paquete(), "P-2", ademas=True)["carpeta"] != primera["carpeta"]


def test_cerrar_trae_cambios_archivos_nuevos_e_informes(repos, tmp_path):
    remoto, paquete = repos
    carpeta = Path(vps.abrir_vps(remoto, paquete(), "P-1")["carpeta"])
    (carpeta / "a.txt").write_text("tres\n", encoding="utf-8")
    (carpeta / "nuevo.txt").write_text("nuevo\n", encoding="utf-8")
    (carpeta / "evidencias").mkdir()
    (carpeta / "evidencias" / "informe.md").write_text("ok\n", encoding="utf-8")
    with tarfile.open(fileobj=io.BytesIO(vps.empaquetar(remoto, "P-1")), mode="r:gz") as tar:
        parche = tar.extractfile("P-1.patch").read()
        assert tar.extractfile("evidencias/informe.md").read().strip() == b"ok"
        assert json.load(tar.extractfile("tarea.json"))["id"] == "P-1"
    assert b"+tres" in parche and b"nuevo.txt" in parche and b"informe.md" not in parche
    estado = subprocess.run(["git", "-C", str(carpeta), "status", "--porcelain"], capture_output=True, text=True)
    assert "?? nuevo.txt" in estado.stdout  # el índice de la tarea quedó como estaba

    vps.marcar_cerrada(remoto, "P-1")
    assert vps.abrir_vps(remoto, paquete(), "P-2")["id"] == "P-2"  # ya no frena
    vps.marcar_cerrada(remoto, "P-2")
    nueva = Path(vps.abrir_vps(remoto, paquete(), "P-1")["carpeta"])
    assert nueva != carpeta and carpeta.is_dir()  # carpeta limpia, sin borrar la vieja


@pytest.mark.parametrize("malo", ["-x", "a b", "a;rm", "../x", ""])
def test_ids_peligrosos(malo):
    with pytest.raises(vps.Fallo):
        vps.validar(malo)


def test_opencode_arranca_en_la_copia_y_con_el_entorno_de_entrada(monkeypatch, tmp_path):
    ordenes = []
    datos = {"carpeta": "/home/u/OmniCAD/.worktrees/P-1", "base": "a" * 40, "seguida": False, "avisos": []}
    monkeypatch.setattr(vps, "principal", lambda: tmp_path)
    monkeypatch.setattr(vps, "host", lambda: "yo@maquina")
    monkeypatch.setattr(vps, "git", lambda *a, **k: "")
    monkeypatch.setattr(vps, "correr", lambda *a, **k: b"")
    monkeypatch.setattr(vps, "pedir", lambda *a: json.dumps(datos).encode())
    monkeypatch.setattr(vps.subprocess, "call", lambda orden: ordenes.append(orden) or 0)
    assert vps.main(["abrir", "P-1", "--", "-s", "ses 1"]) == 0
    assert ordenes[0][:3] == ["ssh", "-t", "yo@maquina"]
    bash, modo, adentro = shlex.split(ordenes[0][3])
    assert (bash, modo) == ("bash", "-lic")  # sin login la VPS no trae cargo ni pip en el PATH
    assert adentro.startswith("cd /home/u/OmniCAD/.worktrees/P-1 && PYTHONPATH=/home/u/OmniCAD/.worktrees/P-1/clon ")
    assert shlex.split(adentro)[-2:] == ["-s", "ses 1"]


def test_ejecutar_lanza_opencode_suelto_con_el_pedido_y_el_modelo_de_la_vps(monkeypatch, tmp_path):
    pedido = tmp_path / "pedido.md"
    pedido.write_text("hacé X", encoding="utf-8")
    enviados, lanzados = [], []
    monkeypatch.setattr(vps, "preparar", lambda tarea, ademas: {"carpeta": "/v/OmniCAD/.worktrees/P-1"})
    monkeypatch.setattr(vps, "ssh", lambda orden, entrada=None: enviados.append((orden, entrada)) or subprocess.CompletedProcess(orden, 1))
    monkeypatch.setattr(vps, "host", lambda: "yo@maquina")
    monkeypatch.setattr(vps.subprocess, "run", lambda orden, **k: lanzados.append(orden) or subprocess.CompletedProcess(orden, 0))
    assert vps.ejecutar("P-1", str(pedido), None, "high", esperar_fin=False) == 0
    assert enviados[-1] == ("cat > /v/OmniCAD/.worktrees/P-1.pedido.md", b"hac\xc3\xa9 X")  # el pedido viaja por stdin
    bash, modo, afuera = shlex.split(lanzados[0][-1])
    assert (bash, modo) == ("bash", "-lic") and "setsid nohup" in afuera and afuera.rstrip().endswith("&")
    interno = shlex.split(afuera)[shlex.split(afuera).index("-c") + 1]  # lo que queda suelto en la VPS
    assert "-m openai/gpt-6.2-sol --variant high" in interno and "P-1.rc" in interno


def test_ejecutar_no_lanza_otro_opencode_si_ya_hay_uno_trabajando(monkeypatch, tmp_path):
    pedido = tmp_path / "pedido.md"
    pedido.write_text("x", encoding="utf-8")
    monkeypatch.setattr(vps, "preparar", lambda tarea, ademas: {"carpeta": "/v/P-1"})
    monkeypatch.setattr(vps, "ssh", lambda orden, entrada=None: subprocess.CompletedProcess(orden, 0))  # log sin .rc
    with pytest.raises(vps.Fallo, match="ya está trabajando"):
        vps.ejecutar("P-1", str(pedido), None, None)
