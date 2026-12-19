# -*- coding: utf-8 -*-
"""scripts/auditoria_tarjetas.py: las reglas de UX que mide (UX-1, 5, 7 y 9) y un recorrido real de una tarjeta."""
import importlib.util
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
_espec = importlib.util.spec_from_file_location("auditoria_tarjetas", RAIZ / "scripts" / "auditoria_tarjetas.py")
aud = importlib.util.module_from_spec(_espec)
_espec.loader.exec_module(aud)


def _m(**kw):
    return {"campos": ["a"], "aceptar_sin_datos": [], "mensaje": "", "codigos": [], **kw}


def test_una_tarjeta_sana_no_rompe_nada():
    assert aud.violaciones(_m()) == []


def test_cada_regla_se_detecta():
    letras = lambda m: [v[0] for v in aud.violaciones(m)]  # noqa: E731
    assert letras(_m(campos=list("abcdef"))) == ["a"]
    assert letras(_m(aceptar_sin_datos=["caras"])) == ["b"]
    assert letras(_m(mensaje="x" * 61)) == ["c"] and letras(_m(mensaje="uno\ndos")) == ["c"]
    assert letras(_m(codigos=["#ff00aa"])) == ["d"]
    assert aud._codigos("Color #1A2b3c", "tipo_radio", "Radio 1 mm") == ["#1A2b3c", "tipo_radio"]


def test_recorre_una_tarjeta_real_sin_romper():
    r = aud.auditar(["vaciado"])
    assert r["vaciado"]["error"] is None and isinstance(r["vaciado"]["violaciones"], list)


def test_aceptar_queda_gris_sin_lo_obligatorio():
    """B-1389: seccion, curvatura_peine y mapa_desviacion no dejan Aceptar activo sin su selección."""
    r = aud.auditar(["seccion", "curvatura_peine", "mapa_desviacion"])
    assert {k: v["violaciones"] for k, v in r.items()} == {"seccion": [], "curvatura_peine": [], "mapa_desviacion": []}
    assert all(v["error"] is None for v in r.values())


def test_los_comandos_de_malla_y_ensamble_se_arman_con_su_contexto():
    r = aud.auditar(["remallar", "restriccion_componentes"])
    assert {k: v["error"] for k, v in r.items()} == {"remallar": None, "restriccion_componentes": None}
