"""REN-C4: los bancos y herramientas de `scripts/` que medían mal o fallaban (sin Qt, rápidas)."""
import importlib.util
import json
from pathlib import Path

import pytest

from omnicad.nucleo import aislado, geometria as geo, perfiles as pf
from omnicad.restricciones import Boceto

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"


def _cargar(nombre):
    espec = importlib.util.spec_from_file_location(nombre, SCRIPTS / f"{nombre}.py")
    modulo = importlib.util.module_from_spec(espec)
    espec.loader.exec_module(modulo)
    return modulo


def test_booleana_sin_bincha_se_omite_y_sin_aparte_corre_en_este_proceso(monkeypatch, tmp_path):
    b = _cargar("bench_booleana")
    monkeypatch.setattr(b, "BINCHA", tmp_path / "no_existe.f3d")
    assert "omitido" in b.correr_caso("bincha")
    # Sin `aparte`, el banco fuerza el cálculo en este proceso: si no, las etapas de Cortar/Intersecar salen en 0.
    monkeypatch.setattr(aislado, "EN_HIJO", False)
    visto = []

    def parar():
        visto.append(aislado.EN_HIJO)
        raise RuntimeError("corte")
    monkeypatch.setattr(b, "_instrumentar", parar)
    for aparte in (False, True):
        monkeypatch.setattr(aislado, "EN_HIJO", False)
        with pytest.raises(RuntimeError, match="corte"):
            b.correr_caso("caja", aparte=aparte)
    assert visto == [True, False]


def test_boceto_ops_alargar_tiene_curva_que_alcanzar():
    assert _cargar("bench_boceto_ops").main(20) == []


def test_perfiles_interior_frio_vacia_las_caches_de_punto():
    b = Boceto()
    b.agregar_texto((0, 0), "OBO", altura=10)
    perfiles = pf.detectar_boceto(b, geo.Plano("XY", 0))
    llamadas = []
    original = pf._punto_adentro
    pf._punto_adentro = lambda cara: llamadas.append(1) or original(cara)
    try:
        banco = _cargar("bench_perfiles_interior")
        banco.frio(perfiles)
        pf.sin_huecos(perfiles, b)
        assert llamadas, "con las cachés frías sin_huecos debe llegar a _punto_adentro"
        llamadas.clear()
        pf.sin_huecos(perfiles, b)
        assert not llamadas      # caliente: es justo lo que el banco no debe medir
        banco.frio(perfiles)
        pf.sin_huecos(perfiles, b)
        assert llamadas
    finally:
        pf._punto_adentro = original


def test_fluidez_busca_las_piezas_en_el_repo_y_la_fuente_existe(monkeypatch, tmp_path):
    f = _cargar("bench_fluidez")
    pieza = tmp_path / "evidencias" / "motor_cohete" / "motor_cohete.omnicad"
    pieza.parent.mkdir(parents=True)
    pieza.write_bytes(b"x")
    monkeypatch.setattr(f, "RAIZ", tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path))          # B-941: sin las piezas de ~/piezas del usuario
    assert f._ruta_pieza("m") == pieza
    assert f._ruta_pieza("n") is None
    from omnicad.nucleo import fuentes
    assert fuentes.buscar_fuente(f._fuente_texto())


def test_reconstruir_no_pisa_respuestas_distintas(monkeypatch, tmp_path):
    r = _cargar("bench_reconstruir")
    destino = tmp_path / "respuestas.json"
    monkeypatch.setattr(r, "RESPUESTAS", destino)
    r._guardar_respuestas({"a": 1})
    r._guardar_respuestas({"a": 1})                   # igual: no genera copia
    assert [p.name for p in tmp_path.iterdir()] == ["respuestas.json"]
    r._guardar_respuestas({"a": 2})
    copias = [p for p in tmp_path.iterdir() if p.name != "respuestas.json"]
    assert len(copias) == 1 and json.loads(copias[0].read_text(encoding="utf-8")) == {"a": 1}
    assert json.loads(destino.read_text(encoding="utf-8")) == {"a": 2}


def test_turno_resuelve_a_ruta_absoluta_el_programa_relativo(monkeypatch, tmp_path):
    t = _cargar("turno")
    (tmp_path / "prog.py").write_text("")
    monkeypatch.chdir(tmp_path)
    assert Path(t._leer_opciones(["--", "prog.py"])[2][0]).is_absolute()
