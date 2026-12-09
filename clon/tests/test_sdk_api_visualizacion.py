import argparse
from types import SimpleNamespace

import pytest

from omnicad import sdk_datos_nativos as datos
from omnicad.api import herramientas_plugins as api
from omnicad.cli import cmd_plugin as cli


def test_modelo_archivo_y_trabajo(tmp_path, monkeypatch):
    ruta = tmp_path / "a.csv"
    ruta.write_bytes(b"x,y\n1,4\n2,8\n")
    resultado = datos.leer_datos(ruta, "csv")
    monkeypatch.setattr(api.tareas, "trabajo", lambda job: SimpleNamespace(estado="listo", resultados={
        "tabla": {"resultado": resultado}}))
    archivo = api.visualize_plugin_data(None, path=str(ruta), x_column=0, y_column=1)
    trabajo = api.visualize_plugin_data(None, job="j", output="tabla", x_column=0, y_column=1)
    assert archivo == trabajo
    assert archivo["y_range"] == [4, 8]
    destino = tmp_path / "vista.svg"
    r = api.visualize_plugin_data(None, path=str(ruta), svg_path=str(destino))
    assert r["exported"] == str(destino) and destino.is_file()
    assert ruta.read_bytes() == b"x,y\n1,4\n2,8\n"


@pytest.mark.parametrize("opciones", [{}, {"job": "j"}, {"path": "a.csv", "job": "j", "output": "tabla"},
                                     {"path": "a.txt"}])
def test_fuente_invalida(opciones):
    with pytest.raises(Exception, match="Elegí"):
        api.visualize_plugin_data(None, **opciones)


def test_no_sobrescribe_svg(tmp_path):
    ruta = tmp_path / "a.csv"
    ruta.write_bytes(b"x,y\n1,4\n")
    destino = tmp_path / "vista.svg"
    destino.write_text("previo", encoding="utf-8")
    with pytest.raises(Exception, match="Ya existe el archivo"):
        api.visualize_plugin_data(None, path=str(ruta), svg_path=str(destino))
    assert destino.read_text(encoding="utf-8") == "previo"


def test_cli(tmp_path, monkeypatch):
    ruta = tmp_path / "a.csv"
    ruta.write_bytes(b"x,y\n1,4\n2,8\n")
    parser = argparse.ArgumentParser()
    comun = argparse.ArgumentParser(add_help=False)
    comun.add_argument("--json", action="store_true")
    cli.registrar(parser.add_subparsers(), comun)
    resultados = []

    def llamar(sesion, nombre, argumentos):
        assert nombre == "visualize_plugin_data"
        return {"ok": True, "result": api.visualize_plugin_data(sesion, **argumentos)}

    monkeypatch.setattr(cli.util, "abrir_sesion", lambda doc: (None, False, [], None))
    monkeypatch.setattr(cli.util, "api", lambda: SimpleNamespace(llamar=llamar))
    monkeypatch.setattr(cli.util, "mostrar", lambda nombre, r, *a: resultados.append(r))
    ns = parser.parse_args(["plugin-plot", str(ruta), "--x-column", "0", "--y-column", "1", "--json"])
    assert ns.func(ns) == 0
    assert resultados[0]["result"]["y_range"] == [4, 8]
