"""SDK-1306: los motores nativos también corren en el perfil AppContainer de SU plugin (B-1306) y `get_plugin_overlays`
entrega a un plugin solo sus capas (B-1347). El cruce real entre dos motores se prueba en Windows."""
import json

import pytest

from omnicad import api, sdk_aislamiento_nativo as aislamiento, sdk_cola_nativa as cola, sdk_custodia_nativa as custodia
from omnicad import sdk_vista
from omnicad.sdk_proceso import Anfitrion

V = [[0, 0, 0], [10, 0, 0], [10, 10, 0], [0, 10, 0]]
RAYA = (sdk_vista.Polilinea([[0, 0, 0], [1, 0, 0]]),)
LIMITES = {"seconds": 5, "cpu_seconds": 5, "memory_mb": 64, "disk_mb": 1}


def test_preparar_windows_da_los_permisos_al_perfil_del_plugin(monkeypatch, tmp_path):
    vistos = []
    from omnicad import sdk_contenedor_windows as contenedor
    monkeypatch.setattr(contenedor, "preparar", lambda *a, **kw: vistos.append((a, kw)))
    aislamiento.preparar_windows(tmp_path / "p", tmp_path / "t", "uno")
    aislamiento.preparar_windows(tmp_path / "p", tmp_path / "t")
    assert [kw for _a, kw in vistos] == [{"plugin": contenedor.de_motor("uno")}, {"plugin": None}]


def test_el_motor_nativo_y_la_rueda_del_mismo_id_no_comparten_perfil():
    from omnicad import sdk_contenedor_windows as contenedor
    assert contenedor.nombre_perfil(contenedor.de_motor("foo")) == "OmniCAD.Nativo.foo" != contenedor.nombre_perfil("foo")
    assert len(contenedor.nombre_perfil(contenedor.de_motor("a" * 24))) <= 64      # tope de Windows
    for malo in (contenedor.de_motor("Con Mayúscula"), contenedor.de_motor(contenedor.de_motor("foo")), "nativo:"):
        with pytest.raises(contenedor.ErrorAislamiento):
            contenedor.nombre_perfil(malo)


def test_la_orden_de_la_custodia_lleva_el_plugin_y_el_custodio_se_lo_pasa_al_ejecutor(tmp_path, monkeypatch):
    ordenes = []
    monkeypatch.setattr(custodia, "_guardar", lambda ruta, datos: ordenes.append(datos))
    monkeypatch.setattr(custodia.subprocess, "Popen", lambda *a, **kw: (_ for _ in ()).throw(OSError("fin")))
    try:
        custodia.EjecucionCustodiada(tmp_path, ["motor.exe"], tmp_path, {}, LIMITES, confirmar_aislamiento=True,
                                     plugin="uno")
    except OSError:
        pass
    assert ordenes[0]["plugin"] == "uno"
    assert json.loads(json.dumps(ordenes[0]))["plugin"] == "uno"


def test_el_custodio_le_pasa_el_plugin_al_ejecutor(tmp_path, monkeypatch):
    """Sin esto el motor nace en el perfil compartido aunque la orden diga el plugin."""
    ruta = tmp_path / "trabajos" / "0000000000000001-aaaaaaaaaaaa-s"
    trabajo = tmp_path / "trabajos" / "aaaaaaaaaaaa"
    ruta.mkdir(parents=True)
    trabajo.mkdir()
    custodia._guardar(ruta / custodia._ORDEN, {"argv": ["m"], "trabajo": str(trabajo), "entorno": {}, "limites": LIMITES,
                                              "salida": None, "confirmar_aislamiento": True, "plugin": "uno"})
    monkeypatch.setattr(cola, "raiz", lambda _carpeta: ruta.parent)
    for nombre in ("armar_custodia", "confirmar_custodia"):
        monkeypatch.setattr(cola, nombre, lambda *_a: None)
    monkeypatch.setattr(custodia, "_padre_vivo", lambda: True)
    vistos = []

    class Motor:
        estado, mensaje, progreso, codigo, salida_motor = "terminado", "", None, 0, ""

        def __init__(self, *_a, sin_motor=None, **kw):
            vistos.append(kw)

        def esperar(self, _t):
            return "terminado"

    assert custodia.principal([str(ruta)], fabrica=Motor) == 0
    assert [(k["confirmar_aislamiento"], k["plugin"]) for k in vistos] == [(True, "uno")]


def test_get_plugin_overlays_de_un_plugin_trae_solo_sus_capas(tmp_path):
    sesion = api.Sesion()
    uno, dos = Anfitrion("uno", tmp_path, ("lee", "cambia")), Anfitrion("dos", tmp_path, ("lee", "cambia"))
    sdk_vista.poner_capa(sesion.doc, "plugin_uno__a", RAYA, False)
    sdk_vista.poner_capa(sesion.doc, "plugin_dos__b", RAYA, False)
    sdk_vista.poner_capa(sesion.doc, "plugin_unico__c", RAYA, False)       # un id que empieza igual no es de «uno»
    for host in (uno, dos):
        host._herramienta({"nombre": "show_field_mesh", "h": host._objeto(sesion), "a": host._enc(
            {"vertices": V, "triangles": [[0, 1, 2]], "field": [0, 1, 2, 3]})})

    def nombres(host):
        r = host._herramienta({"nombre": "get_plugin_overlays", "h": host._objeto(sesion), "a": host._enc({})})
        return sorted(c["name"] for c in host._dec(r)["layers"])

    assert nombres(uno) == ["field_mesh_uno__main", "plugin_uno__a"]
    assert nombres(dos) == ["field_mesh_dos__main", "plugin_dos__b"]
    assert len(api.llamar(sesion, "get_plugin_overlays", {})["result"]["layers"]) == 5      # la persona y el agente ven todo


def test_un_plugin_ve_la_capa_que_deja_su_infer_sketch_snap(tmp_path):
    """La capa del enganche no lleva el id del plugin: la pide con `show` y tiene que poder leerla."""
    sesion = api.Sesion()
    assert api.llamar(sesion, "create_sketch", {"name": "B"})["ok"]
    assert api.llamar(sesion, "draw_line", {"sketch": "B", "start_x": 0, "start_y": 0, "end_x": 10, "end_y": 0})["ok"]
    host = Anfitrion("uno", tmp_path, ("lee", "cambia"))

    def llamar(nombre, args):
        return host._dec(host._herramienta({"nombre": nombre, "h": host._objeto(sesion), "a": host._enc(args)}))

    assert llamar("infer_sketch_snap", {"sketch": "B", "x": 0, "y": 0, "show": True})["count"]
    assert [c["name"] for c in llamar("get_plugin_overlays", {})["layers"]] == ["snap_candidates"]
