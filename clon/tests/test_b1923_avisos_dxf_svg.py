"""B-1923 y B-1695: exportar un boceto a DXF y adjuntar un DXF o SVG dicen lo que no pasó tal cual."""
from types import SimpleNamespace

from omnicad import api
from omnicad.asistente import adjuntos, config  # noqa: F401 — config primero: evita el ciclo con agente_local
from omnicad.io_archivos.boceto_archivos import aviso_polilineas
from omnicad.ui.asistente import PanelAsistente

SVG_CON_TEXTO = ('<svg xmlns="http://www.w3.org/2000/svg" width="80mm" height="30mm" viewBox="0 0 80 30">'
                 '<rect x="0" y="0" width="80" height="30"/><text x="1" y="9">A</text></svg>')


def _ok(s, nombre, **args):
    r = api.llamar(s, nombre, args)
    assert r["ok"], r
    return r


def test_b1923_exportar_dxf_con_spline_avisa(tmp_path):
    s = api.Sesion()
    _ok(s, "create_sketch", plane="XY", name="S")
    _ok(s, "draw_spline", sketch="S", points=[[0, 0], [10, 8], [20, 0]])
    r = _ok(s, "export_sketch", sketch="S", path=str(tmp_path / "a.dxf"))
    assert any("polilínea" in a for a in r["avisos"]), r
    assert not _ok(s, "export_sketch", sketch="S", path=str(tmp_path / "a.svg")).get("avisos")
    assert aviso_polilineas([("0", ("linea", (0, 0), (1, 1)))]) == ""


def test_b1695_el_adjunto_dice_lo_que_no_trajo(tmp_path):
    ruta = tmp_path / "cartel.svg"
    ruta.write_text(SVG_CON_TEXTO, encoding="utf-8")
    a = adjuntos.preparar(ruta)
    assert a.aviso and a.aviso in a.bloques[0]["texto"]
    dicho = []
    panel = SimpleNamespace(adjuntos=[], _mostrar_fichas=lambda: None, _agregar_texto=lambda t, c: dicho.append((t, c)))
    assert PanelAsistente.adjuntar(panel, [ruta]) == 1
    assert dicho == [(f"⚠ «cartel.svg»: {a.aviso}", "aviso")]
