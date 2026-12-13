"""P-520: la vitrina de plugins (oficiales de ejemplo + tema de GitHub), por la herramienta de agentes y por la CLI."""
import tomllib
from pathlib import Path

from omnicad import api, sdk_descarga, sdk_vitrina

EJEMPLOS = Path(__file__).parent / "plugins_prueba"


def test_cada_oficial_es_un_ejemplo_real_con_su_descripcion():
    """La lista no se separa de los ejemplos: carpeta, id y descripción salen de su pyproject.toml."""
    assert sdk_vitrina.OFICIALES and len({p["id"] for p in sdk_vitrina.OFICIALES}) == len(sdk_vitrina.OFICIALES)
    for p in sdk_vitrina.OFICIALES:
        proyecto = tomllib.loads((EJEMPLOS / p["carpeta"] / "pyproject.toml").read_text("utf-8"))["project"]
        assert proyecto["name"] == f"omnicad-plugin-{p['id']}", p
        assert proyecto["description"] == p["descripcion"], p
        assert (EJEMPLOS / p["carpeta"] / f"omnicad_plugin_{p['id']}.py").is_file(), p


def test_la_url_de_una_release_publicada_es_bajable():
    """Una `url` puesta en la lista tiene que pasar la misma validación que `download_plugin`; sin release, None."""
    for p in sdk_vitrina.OFICIALES:
        if p["url"] is not None:
            assert sdk_descarga.validar_url(p["url"])


def test_herramienta_devuelve_la_vitrina_y_no_cambia_nada():
    sesion = api.Sesion()
    antes = len(sesion.doc.operaciones)
    r = api.llamar(sesion, "list_plugin_showcase", {})
    assert r["ok"], r
    v = r["result"]
    assert v["topic"] == "omnicad-plugin" and v["topic_url"] == "https://github.com/topics/omnicad-plugin"
    assert [p["id"] for p in v["official"]] == [p["id"] for p in sdk_vitrina.OFICIALES]
    assert any("pack_plugin" in paso for paso in v["publish"]) and len(sesion.doc.operaciones) == antes
    v["official"][0]["id"] = "roto"          # lo que devuelve es una copia: la lista de verdad no cambia
    assert sdk_vitrina.OFICIALES[0]["id"] != "roto"
