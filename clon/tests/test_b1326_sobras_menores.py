"""B-1326: sobras menores de la segunda revisión de Fable: N2 (capas de malla de campo por plugin) y N5 (`cerrar()` con guardia)."""
from omnicad import api, sdk_vista
from omnicad.sdk_proceso import Anfitrion

V = [[0, 0, 0], [10, 0, 0], [10, 10, 0], [0, 10, 0]]


def test_la_malla_de_campo_de_un_plugin_lleva_su_id_y_clear_plugin_overlays_la_quita(tmp_path):
    sesion = api.Sesion()
    a = Anfitrion("uno", tmp_path, ("lee", "cambia"))
    otro = Anfitrion("dos", tmp_path, ("lee", "cambia"))
    for host in (a, otro):
        host._herramienta({"nombre": "show_field_mesh", "h": host._objeto(sesion), "a": host._enc(
            {"vertices": V, "triangles": [[0, 1, 2]], "field": [0, 1, 2, 3]})})
    assert sorted(sdk_vista.capas(sesion.doc)) == ["field_mesh_dos__main", "field_mesh_uno__main"]     # no se pisan
    quitadas = a._herramienta({"nombre": "clear_plugin_overlays", "h": a._objeto(sesion), "a": a._enc({"plugin": "uno"})})
    assert a._dec(quitadas)["removed"] == 1
    assert list(sdk_vista.capas(sesion.doc)) == ["field_mesh_dos__main"]


def test_cerrar_manda_el_mensaje_por_la_guardia_de_envio(tmp_path):
    a = Anfitrion("x", tmp_path, ())
    mandados = []
    a.vivo = lambda: True
    a._enviar = mandados.append
    a.detener = lambda motivo: None
    a.cerrar()
    assert mandados == [{"id": 0, "op": "cerrar"}]
