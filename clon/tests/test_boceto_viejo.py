"""Un archivo guardado antes de los acomodos al cambiar una cota (B-2047, B-2049, B-2063, B-2097, B-2098, B-2120, B-2121) se abre y se
recalcula igual que antes. `datos/boceto_viejo/` se hizo con main 1a64a1ca: cada archivo tiene un parámetro que cambió
después de dibujar, así que la receta guarda el dibujo viejo y lo resuelve al abrir; `como_abria.json`, lo que daba main.
`tanda24/` se hizo con la tanda 24 (5884d24b, marca 1): cada `.json` es lo que daba al abrir y con el parámetro al 130 %
y al 80 %."""
import copy
import json
import math
import zipfile
from pathlib import Path

import pytest
import test_boceto_rep_pantalla as rep

from omnicad import api
from omnicad.restricciones.boceto import ACOMODO

app_qt, ventana_del_modulo, ventana = rep.app_qt, rep.ventana_del_modulo, rep.ventana      # las mismas fixtures

DATOS = Path(__file__).parent / "datos" / "boceto_viejo"
COMO_ABRIA = json.loads((DATOS / "como_abria.json").read_text(encoding="utf-8"))
CAMBIAN = {"ancho_con_chaflan", "chaflan_param", "desfase_encadenado", "dos_bocetos", "inclinado", "lejos_alto_empalme", "lejos_empalme_param",
           "lejos_entre_lados", "lejos_entre_lados_empalme"}


def _pedir(s, herramienta, **argumentos):
    r = api.llamar(s, herramienta, argumentos)
    assert r["ok"], (herramienta, r)
    return r


def _abrir(caso):
    s = api.Sesion()
    _pedir(s, "open_document", path=str(DATOS / f"{caso}.omnicad"))
    return s


def _op(s, nombre):
    return next(o for o in s.doc.operaciones if o.nombre == nombre)


def _lejos(s, caso):
    """Cuánto se apartó de como abría con main el punto que más se apartó."""
    return max(math.dist(s.doc.estado_final.bocetos[_op(s, n).id].boceto.coords(int(p)), xy)
               for n, puntos in COMO_ABRIA[caso].items() for p, xy in puntos.items())


def _marcar(s, nombre):
    nueva = copy.deepcopy(_op(s, nombre))
    nueva.boceto.acomodo = ACOMODO
    s.doc.reemplazar(nueva.id, nueva)


@pytest.mark.parametrize("caso", sorted(COMO_ABRIA))
def test_un_archivo_viejo_se_abre_y_recalcula_igual(caso, tmp_path):
    s = _abrir(caso)
    assert _lejos(s, caso) < 1e-6
    _pedir(s, "create_parameter", name="otro", expression=5)
    _pedir(s, "set_parameter", name="otro", expression=9)
    assert _lejos(s, caso) < 1e-6
    _pedir(s, "save_document", path=str(tmp_path / "v.omnicad"))       # guardarlo sin editar no lo marca
    s = api.Sesion()
    _pedir(s, "open_document", path=str(tmp_path / "v.omnicad"))
    assert _lejos(s, caso) < 1e-6 and not any(_op(s, n).boceto.acomodo for n in COMO_ABRIA[caso])


def test_una_espejada_vieja_con_manijas_no_se_liga():
    """B-2047: sin enlace, la espejada de un archivo guardado mide su propia caja, como antes."""
    s = _abrir("manija_espejada")
    splines = [c for c in s.doc.estado_final.bocetos[_op(s, "S").id].boceto.curvas.values() if c.tipo == "spline"]
    assert len(splines) == 2 and all(c.manijas and not c.caja_de for c in splines)


@pytest.mark.parametrize("caso", sorted(CAMBIAN))
def test_el_mismo_boceto_nuevo_usa_los_arreglos(caso):
    s = _abrir(caso)
    _marcar(s, "S")
    assert _lejos(s, caso) > 0.1


@pytest.mark.parametrize("caso", sorted(COMO_ABRIA))
def test_editarlo_por_la_api_lo_marca_sin_moverlo(caso):
    s = _abrir(caso)
    for nombre in COMO_ABRIA[caso]:
        _pedir(s, "draw_rectangle", sketch=nombre, x1=-90, y1=-90, x2=-80, y2=-83)
        assert _op(s, nombre).boceto.acomodo
    assert _lejos(s, caso) < 1e-6
    _pedir(s, "create_parameter", name="otro", expression=5)
    assert _lejos(s, caso) < 1e-6


@pytest.mark.parametrize("caso", sorted(COMO_ABRIA))
def test_editarlo_en_la_ventana_lo_marca_sin_moverlo(caso, ventana):
    s = _abrir(caso)
    ventana.doc.__dict__.update(s.doc.__dict__)
    for nombre, puntos in COMO_ABRIA[caso].items():
        ventana.editar_operacion(_op(s, nombre).id)
        lienzo = ventana.modo_boceto.lienzo
        assert lienzo.b.acomodo and lienzo.resultado.ok
        assert max(math.dist(lienzo.b.coords(int(p)), xy) for p, xy in puntos.items()) < 1e-6
        assert ventana.modo_boceto.terminar()
    assert _lejos(s, caso) < 1e-6


@pytest.mark.parametrize("caso", sorted(CAMBIAN))
def test_un_boceto_nuevo_se_guarda_y_reabre_igual(caso, tmp_path):
    s = _abrir(caso)
    _marcar(s, "S")
    b = s.doc.estado_final.bocetos[_op(s, "S").id].boceto
    antes = {p: b.coords(p) for p in b.puntos}
    _pedir(s, "save_document", path=str(tmp_path / "n.omnicad"))
    s = api.Sesion()
    _pedir(s, "open_document", path=str(tmp_path / "n.omnicad"))
    b = s.doc.estado_final.bocetos[_op(s, "S").id].boceto
    assert _op(s, "S").boceto.acomodo and {p: b.coords(p) for p in b.puntos} == {p: pytest.approx(q, abs=1e-6) for p, q in antes.items()}


# 90 figuras más, hechas con main (rectángulo de 2 puntos, de 3 puntos y de centro, ranura, polígono, chaflán, empalme,
# tangencias y desfase; con y sin parámetro «a»). El `.json` de cada una: como abría y, con parámetro, con «a» en ×1,3 y ×0,8.
FIGURAS = Path(__file__).parent / "datos" / "boceto_viejo_figuras.zip"
with zipfile.ZipFile(FIGURAS) as _z:
    NOMBRES = sorted(n[:-8] for n in _z.namelist() if n.endswith(".omnicad"))


def _foto(s):
    b = s.doc.estado_final.bocetos[_op(s, "S").id].boceto
    radios = {f"r{i}": [c.radio] for i, c in b.curvas.items() if isinstance(getattr(c, "radio", None), float)}
    return {f"p{p}": list(b.coords(p)) for p in b.puntos} | radios


@pytest.mark.parametrize("figura", NOMBRES)
def test_cada_figura_vieja_abre_y_sigue_a_su_parametro_como_antes(figura, tmp_path):
    with zipfile.ZipFile(FIGURAS) as z:
        z.extract(f"{figura}.omnicad", tmp_path)
        como_antes = json.loads(z.read(f"{figura}.omnicad.json"))
    s = api.Sesion()
    _pedir(s, "open_document", path=str(tmp_path / f"{figura}.omnicad"))
    base = next((p.expresion for p in s.doc.parametros if p.nombre == "a"), None) if len(como_antes) > 1 else None
    for i, esperado in enumerate(como_antes):
        if i:
            r = api.llamar(s, "set_parameter", {"name": "a", "expression": round(float(base) / 1.15 * (1.3, 0.8)[i - 1], 3)})
            if "error" in esperado:
                assert not r["ok"]
                continue
            assert r["ok"], r
        hoy = _foto(s)
        assert hoy == {k: pytest.approx(v, abs=1e-4) for k, v in esperado.items()}, i


@pytest.mark.parametrize("ruta", sorted((DATOS / "tanda24").glob("*.omnicad")), ids=lambda r: r.stem)
def test_un_archivo_de_la_tanda_24_no_se_mueve(ruta):
    s = api.Sesion()
    _pedir(s, "open_document", path=str(ruta))
    fotos = json.loads(Path(f"{ruta}.json").read_text(encoding="utf-8"))
    base = 4 if ruta.stem.startswith("desfase") else 40
    for valor, foto in zip((None, base * 1.3, base * 0.8), fotos, strict=True):
        if valor:
            _pedir(s, "set_parameter", name="a", expression=valor)
        b = s.doc.estado_final.bocetos[_op(s, "S").id].boceto
        assert b.acomodo == 1
        for clave, v in foto.items():
            ahora = b.coords(int(clave[1:])) if clave[0] == "p" else [b.curvas[int(clave[1:])].radio]
            assert math.dist(ahora, v) < 1e-4, (valor, clave)
