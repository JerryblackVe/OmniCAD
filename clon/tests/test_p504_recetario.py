"""P-504 · el recetario de `docs/plugins/README.md` dice solo cosas que existen y andan."""
from pathlib import Path

import pytest
from OCP.BRepGProp import BRepGProp
from OCP.GProp import GProp_GProps
from OCP.TopoDS import TopoDS_Shape

from omnicad import api, sdk
from omnicad.api import registro
from omnicad.nucleo import geometria as geo
from omnicad.timeline.operaciones import OpPrimitiva, clase_operacion

README = (Path(__file__).resolve().parents[2] / "docs" / "plugins" / "README.md").read_text(encoding="utf-8")
SECCION = README.split("## Recetario: lo que ya existe")[1].split("\n## Herramientas (MCP y CLI)")[0]
GRUPOS = ("boceto", "solido", "documento", "parametros", "inspeccion", "ensamble", "malla", "chapa", "dibujo",
          "animacion", "material", "render", "vectores", "grafo", "avanzado")
HERRAMIENTAS = ("create_sketch", "draw_line", "draw_rectangle", "draw_circle", "extrude", "revolve", "sweep", "loft",
                "create_box", "fillet", "shell", "get_scene_info", "select_bodies", "export_mesh", "recompute_all",
                "get_parameters", "create_parameter", "set_parameter", "check_geometry", "section_view",
                "analyze_geometry", "check_printability", "create_component", "create_joint", "get_assembly",
                "get_mesh_info", "repair_mesh", "clean_mesh", "remesh", "run_operation", "describe_operation",
                "get_recipe", "apply_recipe", "undo", "redo", "new_document", "open_document")
TIPOS = ("primitiva", "extrusion", "revolucion", "solevacion", "barrido", "empalme", "chaflan", "vaciado", "agujero",
         "patron", "combinar")


def test_los_grupos_y_herramientas_del_recetario_existen():
    catalogo = {h["nombre"]: h["grupo"] for h in registro.catalogo()}
    assert len(catalogo) > 500                          # «más de 500 herramientas»
    for grupo in GRUPOS:
        assert grupo in set(catalogo.values()), grupo
        assert f"`{grupo}`" in SECCION, grupo
    for nombre in HERRAMIENTAS:
        assert nombre in catalogo, nombre
        assert f"`{nombre}" in SECCION, nombre         # con o sin paréntesis detrás


def test_los_tipos_de_compuesta_del_recetario_existen_y_se_pueden_usar_en_pasos():
    for tipo in TIPOS:
        clase = clase_operacion(tipo)
        assert clase is not None, tipo
        assert clase.MEMORIZABLE and tipo != "boceto", tipo
        assert f"`{tipo}`" in SECCION, tipo
    assert (Path(__file__).resolve().parents[2] / "clon" / "tests" / "plugins_prueba" / "21_encaje_prueba").is_dir()


def test_sesion_avisar_llega_en_avisos_una_sola_vez_sin_fallar():
    @registro.herramienta("p504_aviso_prueba", "avanzado", "Prueba de P-504.", modifica=False)
    def aviso(sesion):
        sesion.avisar("ojo")
        sesion.avisar("ojo")
        return {"hecho": True}
    try:
        r = api.llamar(api.Sesion(), "p504_aviso_prueba", {})
    finally:
        registro._CATALOGO.pop("p504_aviso_prueba", None)
    assert r["ok"] and r["result"] == {"hecho": True} and r["avisos"] == ["ojo"]


def test_un_plugin_puede_usar_ocp_directo_sobre_las_formas_del_modelo():
    sesion = api.Sesion()
    sesion.doc.agregar(OpPrimitiva(sesion.doc.nuevo_id(), forma="caja"))
    forma = next(iter(sesion.doc.estado_final.cuerpos.values())).forma
    assert isinstance(forma, TopoDS_Shape)
    props = GProp_GProps()
    BRepGProp.VolumeProperties_s(forma, props)         # el sufijo `_s` que dice la doc
    assert props.Mass() == pytest.approx(geo.volumen(forma))
    assert hasattr(sdk, "geo") and "no está garantizado" in SECCION
