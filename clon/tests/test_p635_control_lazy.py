"""P-635: `control.py` de la skill `omnicad-lazy` aprueba una pieza paramétrica sana, rechaza una que no lo es y no toca el archivo."""
import importlib.util
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from omnicad.cli import main

CLON = Path(__file__).resolve().parents[1]
SKILL = CLON.parent / ".claude" / "skills" / "omnicad-lazy"


@pytest.fixture(scope="module")
def cli(tmp_path_factory):
    """La CLI de ESTE código como un ejecutable, que es lo que `control.py` espera encontrar."""
    carpeta = tmp_path_factory.mktemp("cli")
    if os.name == "nt":
        ruta = carpeta / "omnicad.bat"
        ruta.write_text(f'@"{sys.executable}" -m omnicad.cli %*\n', encoding="utf-8")
    else:
        ruta = carpeta / "omnicad"
        ruta.write_text(f'#!/bin/sh\nexec "{sys.executable}" -m omnicad.cli "$@"\n', encoding="utf-8")
        ruta.chmod(0o755)
    return ruta


def _pieza(ruta, alto):
    assert main(["new", str(ruta)]) == 0
    assert main(["call", "create_parameter", "--doc", str(ruta), "name=alto", "expression=20 mm"]) == 0
    assert main(["call", "create_box", "--doc", str(ruta), "--args", json.dumps({"length": 40, "width": 30, "height": alto})]) == 0
    _cfg(ruta, {"prueba": {"alto": 35}, "rasgos": [{"cuerpo": "Cuerpo1", "rasgo": "caja", "visto": True}]})


def _cfg(ruta, cfg):
    ruta.with_suffix(".control.json").write_text(json.dumps(cfg), encoding="utf-8")


def _control(cli, ruta):
    return subprocess.run([sys.executable, str(SKILL / "scripts" / "control.py"), str(ruta)], capture_output=True, text=True,
                          encoding="utf-8", timeout=300, env={**os.environ, "OMNICAD_CLI": str(cli), "PYTHONPATH": str(CLON)})


@pytest.mark.parametrize("alto, codigo", [("alto", 0), ("20 mm", 1)], ids=["parametrica", "medida_suelta"])
def test_control_aprueba_la_sana_y_rechaza_la_que_no_cambia(cli, tmp_path, alto, codigo):
    ruta = tmp_path / "caja.omnicad"
    _pieza(ruta, alto)
    antes = ruta.read_bytes()
    r = _control(cli, ruta)
    assert r.returncode == codigo, r.stdout + r.stderr
    assert ("PASS" if codigo == 0 else "FAIL") + " C6 paramétrico" in r.stdout
    assert ("RESULTADO: TODO PASS" in r.stdout) == (codigo == 0)
    assert len(list((tmp_path / "control_vistas").glob("caja_*.png"))) == 4
    assert ruta.read_bytes() == antes


def test_la_skill_se_puede_cargar_y_no_trae_rutas_de_una_pc():
    texto = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    assert re.match(r"---\nname: omnicad-lazy\ndescription: .{100,1024}\n---\n", texto)
    for ruta in SKILL.rglob("*.*"):
        if ruta.suffix in (".md", ".py"):
            assert not re.search(r"mosos|D:[\\/]PROGRAMA|relog\b", ruta.read_text(encoding="utf-8")), ruta.name
    assert "omnicad-lazy" in (SKILL.parent / "omnicad" / "SKILL.md").read_text(encoding="utf-8")


def _control_py():
    spec = importlib.util.spec_from_file_location("control_lazy", SKILL / "scripts" / "control.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def _cuerpo(nombre, lados, volumen=None):
    return {"nombre": nombre, "volumen": volumen or lados[0] * lados[1] * lados[2], "caja": {"min": [0, 0, 0], "size": lados}}


def _parecido(cuerpos, cfg, carpeta):
    vistos = []
    _control_py().parecido({"cuerpos": cuerpos}, cfg, carpeta, lambda c, ok, d: vistos.append((c, ok, d)), print)
    return vistos


def test_c11_proporciones_y_referencia(tmp_path):
    cuerpos = [_cuerpo("Base", [40, 20, 10])]
    rasgos = [{"cuerpo": "Base", "rasgo": "placa", "visto": True}]
    def fallan(cfg):
        return [c for c, ok, _ in _parecido(cuerpos, dict(cfg, rasgos=rasgos), tmp_path) if not ok]
    assert not fallan({"proporciones": [{"a": ["Base", "x"], "b": ["*", "y"], "esperado": 2}]})
    assert fallan({"proporciones": [{"a": ["Base", "x"], "b": ["*", "y"], "esperado": 1}]}) == ["C11 proporción"]
    assert fallan({"proporciones": [{"a": ["Base", "x"], "b": ["Base", "x"], "esperado": 1}]}) == ["C11 proporción"]
    (tmp_path / "foto.png").write_bytes(b"x")        # hay una foto al lado y no se dice nada de ella
    assert fallan({}) == ["C11 referencia"]
    assert not fallan({"referencia": None})


def test_c12_un_comodin_no_cubre_cuerpos_distintos(tmp_path):
    def c12(cuerpos, rasgos):
        return [ok for c, ok, _ in _parecido(cuerpos, {"rasgos": rasgos}, tmp_path) if c == "C12 rasgos"]
    iguales = [_cuerpo("Pata1", [5, 5, 20]), _cuerpo("Pata2", [5, 5, 20])]
    distintos = [_cuerpo("Base", [40, 20, 10]), _cuerpo("Eje", [5, 5, 30])]
    todos = [{"cuerpo": "*", "rasgo": "está", "visto": True}]
    assert c12(iguales, todos) == [True]
    assert c12(distintos, todos) == [False]
    assert c12(iguales, []) == [False]
    assert c12(iguales, [dict(todos[0], visto=False)]) == [False]


def test_choques_permitidos_por_nombre():
    pares = [{"a": {"name": "Eje"}, "b": {"name": "Base"}}]
    control = _control_py()
    assert control.choques_malos(pares, {}) == [["Base", "Eje"]]
    assert control.choques_malos(pares, {"choques_permitidos": [["Base", "Eje"]]}) == []


def test_control_json_roto_no_pasa(cli, tmp_path):
    ruta = tmp_path / "caja.omnicad"
    _pieza(ruta, "alto")
    ruta.with_suffix(".control.json").write_text('{"prueba": {', encoding="utf-8")
    (tmp_path / "control_resultado.txt").write_text("RESULTADO: TODO PASS", encoding="utf-8")
    r = _control(cli, ruta)
    assert r.returncode == 1 and "FAIL el control no terminó" in r.stderr
    assert "TODO PASS" not in (tmp_path / "control_resultado.txt").read_text(encoding="utf-8")


def test_c13_las_uniones_hay_que_declararlas_y_moverlas(cli, tmp_path):
    ruta = tmp_path / "mec.omnicad"
    assert main(["new", str(ruta)]) == 0
    for herramienta, args in (
            ("create_box", {"length": 20, "width": 20, "height": 10, "name": "base"}),
            ("create_box", {"length": 10, "width": 10, "height": 50, "z": 20, "name": "porta"}),
            ("create_component", {"bodies": ["base"], "name": "C1", "grounded": True}),
            ("create_component", {"bodies": ["porta"], "name": "C2"}),
            ("create_as_built_joint", {"origin": [5, 5, 20], "component2": "C1", "joint_type": "slider",
                                       "slide_axis": "Z", "name": "Corredera"})):
        assert main(["call", herramienta, "--doc", str(ruta), "--args", json.dumps(args)]) == 0
    _cfg(ruta, {})
    assert "FAIL C13 movimiento" in _control(cli, ruta).stdout
    _cfg(ruta, {"movimientos": [{"union": "Corredera", "slide": -5, "cuerpo": "porta", "eje": "z", "recorrido": -5}]})
    assert "PASS C13 movimiento" in _control(cli, ruta).stdout
    _cfg(ruta, {"movimientos": [{"union": "Corredera", "slide": 0, "cuerpo": "porta", "eje": "z", "recorrido": 0}]})
    assert "FAIL C13 movimiento" in _control(cli, ruta).stdout        # pedir que no se mueva no prueba la unión


@pytest.mark.parametrize("x,sale", [(10, "PASS"), (13, "FAIL")])      # pegada a la otra, o con 3 mm de aire
def test_c14_un_vinculo_exige_que_las_piezas_se_toquen(cli, tmp_path, x, sale):
    ruta = tmp_path / "mec.omnicad"
    assert main(["new", str(ruta)]) == 0
    union = {"component2": "C1", "joint_type": "slider", "slide_axis": "Z"}
    for herramienta, args in (
            ("create_box", {"length": 40, "width": 20, "height": 10, "name": "base"}),
            ("create_box", {"length": 10, "width": 10, "height": 50, "z": 20, "name": "empuja"}),
            ("create_box", {"length": 10, "width": 10, "height": 50, "x": x, "z": 20, "name": "sigue"}),
            ("create_component", {"bodies": ["base"], "name": "C1", "grounded": True}),
            ("create_component", {"bodies": ["empuja"], "name": "C2"}),
            ("create_component", {"bodies": ["sigue"], "name": "C3"}),
            ("create_as_built_joint", dict(union, origin=[5, 5, 20], name="A")),
            ("create_as_built_joint", dict(union, origin=[x + 5, 5, 20], name="B")),
            ("create_motion_link", {"joint1": "A", "joint2": "B", "ratio": 1})):
        assert main(["call", herramienta, "--doc", str(ruta), "--args", json.dumps(args)]) == 0, herramienta
    movimiento = {"movimientos": [{"union": "A", "slide": -5, "cuerpo": "sigue", "eje": "z", "recorrido": -5}]}
    _cfg(ruta, movimiento)
    assert "FAIL C14 transmisión" in _control(cli, ruta).stdout       # hay un vínculo y no se declaró
    _cfg(ruta, dict(movimiento, transmisiones=[["empuja", "sigue"]]))
    assert f"{sale} C14 transmisión" in _control(cli, ruta).stdout
    _cfg(ruta, dict(movimiento, transmisiones=[["base", "base"]]))
    assert "FAIL C14 transmisión" in _control(cli, ruta).stdout       # piezas quietas: no prueban el vínculo
    _cfg(ruta, dict(movimiento, transmisiones="cable sin modelar"))
    salida = _control(cli, ruta).stdout                               # con el motivo escrito avisa, no falla
    assert "C14 vínculos sin contacto, según el agente: cable sin modelar" in salida and "FAIL C14" not in salida
