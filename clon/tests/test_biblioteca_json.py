# -*- coding: utf-8 -*-
"""P-557: el helper que guarda materiales propios y reglas de plástico (antes dentro de chapa.py)."""
from omnicad.nucleo.biblioteca_json import escribir_biblioteca_json, leer_biblioteca_json


def test_ida_y_vuelta_borrar_y_archivo_danado(tmp_path):
    ruta = tmp_path / "carpeta" / "lib.json"
    assert leer_biblioteca_json(ruta, "materiales") == {}                       # no existe
    escribir_biblioteca_json(ruta, "materiales", "Bio", {"densidad": 1.3})
    escribir_biblioteca_json(ruta, "materiales", "Otro", {"densidad": 2})
    assert leer_biblioteca_json(ruta, "materiales") == {"Bio": {"densidad": 1.3}, "Otro": {"densidad": 2}}
    escribir_biblioteca_json(ruta, "materiales", "Bio", None)
    assert leer_biblioteca_json(ruta, "materiales") == {"Otro": {"densidad": 2}}
    assert not list(ruta.parent.glob("*.tmp"))
    ruta.write_text("{roto", encoding="utf-8")
    assert leer_biblioteca_json(ruta, "materiales") == {}                       # dañado: nunca lanza


def test_materiales_propios_y_reglas_de_plastico_siguen_guardando(tmp_path, monkeypatch):
    from omnicad.nucleo import analisis as an
    from omnicad.nucleo import plastico as pl
    monkeypatch.setattr(an, "ruta_materiales_propios", lambda: tmp_path / "m.json")
    monkeypatch.setattr(pl, "ruta_reglas_propias", lambda: tmp_path / "r.json")
    monkeypatch.setattr(an, "TABLA_MATERIALES", dict(an.TABLA_MATERIALES))
    an.definir_material("BioPrueba", 1.3)
    assert "BioPrueba" in leer_biblioteca_json(tmp_path / "m.json", "materiales")
    an.TABLA_MATERIALES.pop("BioPrueba")
    assert an.cargar_materiales_propios() == ["BioPrueba"] and an.TABLA_MATERIALES["BioPrueba"]["densidad"] == 1.3
    an.quitar_material("BioPrueba")
    assert leer_biblioteca_json(tmp_path / "m.json", "materiales") == {}
