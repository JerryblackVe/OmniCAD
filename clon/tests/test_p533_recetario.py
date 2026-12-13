"""P-533 · las docs del SDK dicen lo que el código hace: OCP directo en API 2, aprobar con el botón, asa en un `entero`,
grilla de celdas hasta 16 × 16 y la caja envolvente con `CornerMin/Max().Coord()`."""
from pathlib import Path

import pytest
from OCP.Bnd import Bnd_Box
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox

from omnicad import api, sdk, sdk_aprobaciones

RAIZ = Path(__file__).resolve().parents[2]
README = (RAIZ / "docs" / "plugins" / "README.md").read_text(encoding="utf-8")


class _Tarjeta:
    PARAMS = {"ancho": 4, "celdas": []}
    EXPRESIONES = ()


def test_las_docs_ya_no_dicen_lo_viejo():
    assert "el plugin corre dentro de OmniCAD" not in README
    assert "las mismas formas que `estado.cuerpos[id].forma`" not in README
    assert "lo destilde y lo vuelva a tildar" not in README
    assert "su propio proceso (API 2)" in README and "botón «Aprobar…»" in README
    codigo = Path(sdk_aprobaciones.__file__).read_text(encoding="utf-8")
    assert "destildalo" not in codigo and "«Aprobar…»" in codigo
    assert "también en un campo `entero`" in sdk.Plugin.comando.__doc__


def test_un_entero_con_minimo_y_maximo_lleva_asa_propia_y_el_deslizador_y_el_rango_tambien():
    asa = sdk.AsaPropia("base", guia="recta", minimo=1, maximo=10)
    campos = [("base", "Base", "punto", {}), ("ancho", "Ancho", "entero", {"minimo": 1, "maximo": 10, "asa": asa})]
    sdk._validar_campo(_Tarjeta, campos[1])
    sdk._validar_asa("t", asa, "entero", campos)                             # el ejemplo del recetario es válido
    assert 'sdk.AsaPropia("base", guia="recta", minimo=1, maximo=10)' in README
    sdk._validar_asa("t", asa, "deslizador", campos)                         # P-531: también en un deslizador
    with pytest.raises(ValueError, match="«donde»"):                         # y en un rango, con «donde» y «mover»
        sdk._validar_asa("t", asa, "rango", campos)


def test_la_grilla_de_celdas_llega_a_16_por_16_y_no_a_17():
    sdk._validar_campo(_Tarjeta, ("celdas", "Celdas", "celdas", {"columnas": 16, "filas": 16}))
    with pytest.raises(ValueError):
        sdk._validar_campo(_Tarjeta, ("celdas", "Celdas", "celdas", {"columnas": 17, "filas": 16}))
    assert "hasta 16 columnas × 16 filas" in README


def test_la_caja_envolvente_se_lee_con_corner_min_y_max():
    caja = Bnd_Box()
    BRepBndLib.Add_s(BRepPrimAPI_MakeBox(10, 20, 30).Shape(), caja)
    assert caja.CornerMin().Coord() == pytest.approx((0, 0, 0), abs=1e-5)
    assert caja.CornerMax().Coord() == pytest.approx((10, 20, 30), abs=1e-5)
    assert "CornerMin().Coord()" in README


CODIGO_OCP = '''from OCP.Bnd import Bnd_Box
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox

from omnicad.sdk import Plugin

plugin = Plugin(2, descripcion="Usa OCP directo.")


@plugin.herramienta("caja", "Dimensiones de una caja armada con OCP.")
def caja(sesion):
    forma = BRepPrimAPI_MakeBox(10, 20, 30).Shape()
    envolvente = Bnd_Box()
    BRepBndLib.Add_s(forma, envolvente)
    (x0, y0, z0), (x1, y1, z1) = envolvente.CornerMin().Coord(), envolvente.CornerMax().Coord()
    return {"tipo": type(forma).__name__, "dim": [round(x1 - x0, 3), round(y1 - y0, 3), round(z1 - z0, 3)]}
'''


def test_un_plugin_whl_api_2_usa_ocp_directo(monkeypatch, tmp_path):
    """La receta «¿Puedo usar OCP directo?» vale en API 2: el proceso del plugin importa OCP y lee su caja envolvente."""
    from omnicad import sdk_aislamiento_nativo
    from omnicad.api import registro
    from omnicad.timeline import operaciones
    if sdk_aislamiento_nativo.estado_aislamiento()["backend"] not in ("appcontainer", "linux-namespaces"):
        pytest.skip("este sistema no puede aislar plugins .whl")
    monkeypatch.setattr(sdk, "carpeta_datos", lambda: tmp_path)
    for nombre, valor in (("COMANDOS_VISUALES", {}), ("UBICACIONES", {}), ("CARGADOS", {}), ("ERRORES_CARGA", {}),
                          ("_MANEJADORES", {e: [] for e in sdk.EVENTOS})):
        monkeypatch.setattr(sdk, nombre, valor)
    monkeypatch.delenv("OMNICAD_PLUGINS", raising=False)
    carpeta = tmp_path / "fuente"
    carpeta.mkdir()
    (carpeta / "pyproject.toml").write_text(
        '[project]\nname = "omnicad-plugin-ocpdirecto"\nversion = "1.0.0"\n\n[project.entry-points."omnicad.plugins"]\n'
        'ocpdirecto = "omnicad_plugin_ocpdirecto:plugin"\n\n[build-system]\nrequires = ["setuptools>=61"]\n'
        'build-backend = "setuptools.build_meta"\n', encoding="utf-8")
    (carpeta / "omnicad_plugin_ocpdirecto.py").write_text(CODIGO_OCP, encoding="utf-8")
    pack = api.llamar(api.Sesion(), "pack_plugin", {"folder": str(carpeta), "output": str(tmp_path / "dist")})
    assert pack["ok"], pack
    try:
        sdk.instalar_plugin(pack["result"]["path"])
        sdk.guardar_autorizados(["ocpdirecto"])
        sdk_aprobaciones.aprobar("ocpdirecto", tmp_path / "plugins" / "ocpdirecto.whl", ["lee"])
        sdk._cargar_plugins(registro.herramienta, registro._CATALOGO, operaciones)
        assert sdk.ERRORES_CARGA == {}, sdk.ERRORES_CARGA
        r = api.llamar(api.Sesion(), "plugin_ocpdirecto__caja", {})
        assert r["ok"], r
        assert r["result"]["dim"] == pytest.approx([10, 20, 30], abs=1e-3)
    finally:
        for cargado in list(sdk.CARGADOS.values()):
            if getattr(cargado, "_anfitrion", None) is not None:
                cargado._anfitrion.cerrar()
        for clave in [c for c in registro._CATALOGO if c.startswith("plugin_ocpdirecto__")]:
            del registro._CATALOGO[clave]
