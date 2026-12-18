"""B-1306: en Windows cada plugin Python corre en su propio perfil AppContainer («OmniCAD.Plugin.<id>»), así el plugin A no
lee ni reescribe la carpeta de trabajo ni la rueda del B. Acá, sin Windows: nombres, a qué perfil se le da cada permiso y que los
archivos que la persona elige se le abren solo al plugin dueño de la tarjeta. El cruce real entre dos plugins se prueba en Windows."""
import pytest

from omnicad import sdk, sdk_acciones
from omnicad import sdk_contenedor_windows as contenedor


def test_cada_plugin_tiene_su_perfil_y_los_motores_nativos_el_suyo():
    assert contenedor.nombre_perfil("tensiones") == "OmniCAD.Plugin.tensiones"
    assert contenedor.nombre_perfil("a") != contenedor.nombre_perfil("b")
    assert contenedor.nombre_perfil(None) == contenedor.NOMBRE_PERFIL == "OmniCAD.Motor.Nativo"
    assert len(contenedor.nombre_perfil("a" * 24)) <= 64                 # tope de Windows para el nombre de un perfil


@pytest.mark.parametrize("malo", ["", "A", "a b", "../x", "1a", "a" * 25, "a\\b", 3, ["a"]])
def test_un_nombre_que_no_es_un_id_de_plugin_no_arma_perfil(malo):
    with pytest.raises(contenedor.ErrorAislamiento):
        contenedor.nombre_perfil(malo)


def test_la_carpeta_temporal_y_los_permisos_van_al_perfil_del_plugin(tmp_path, monkeypatch):
    dados = []
    monkeypatch.setattr(contenedor, "_dar_permiso", lambda ruta, permisos, plugin=None: dados.append((ruta.name, plugin)))
    paquete, trabajo = tmp_path / "paquete", tmp_path / "trabajo"
    paquete.mkdir()
    trabajo.mkdir()
    contenedor.preparar(paquete, trabajo, tmp_path / "rueda", plugin="a")
    assert dados == [("paquete", "a"), ("rueda", "a"), ("trabajo", "a")]
    assert contenedor.carpeta_temporal(trabajo, "a").is_dir()
    assert contenedor.carpeta_temporal(trabajo, "a") != contenedor.carpeta_temporal(trabajo, "b")
    assert "omnicad.plugin.a" in str(contenedor.carpeta_temporal(trabajo, "a")).lower()


def test_el_archivo_que_la_persona_elige_se_le_abre_solo_al_plugin_de_la_tarjeta(monkeypatch):
    abiertos = []

    class Falso:
        @staticmethod
        def permitir_archivo(ruta, escribir, plugin=None):
            abiertos.append((ruta, escribir, plugin))
            return False

    monkeypatch.setattr(sdk, "_contenedor", lambda: Falso)
    monkeypatch.setattr(sdk, "_archivo_permitido", lambda ruta: True)
    campos = [("entrada", "Entrada", "archivo", {"modo": "abrir"})]
    sdk._abrir_elegidos(campos, {"entrada": "/x/e.csv"}, "tensiones")
    sdk.abrir_para_vista("/x/v.csv", "tensiones")
    assert abiertos == [("/x/e.csv", False, "tensiones"), ("/x/v.csv", False, "tensiones")]


def test_una_accion_de_plugin_sabe_de_que_plugin_es(monkeypatch):
    visto = []
    monkeypatch.setattr(sdk, "_abrir_elegidos", lambda campos, valores, plugin=None: visto.append(plugin) or [])
    accion = sdk_acciones.Accion("t", lambda sesion, valores: {}, [], {})
    accion.plugin = "tensiones"
    sdk_acciones.ejecutar(accion, type("S", (), {"diferido": None})(), {})
    assert visto == ["tensiones"]


def test_el_plugin_se_prepara_y_se_lanza_con_su_propio_perfil(monkeypatch, tmp_path):
    """S2: si alguien quita `plugin=` de `preparar` o de `lanzar`, todos vuelven al perfil compartido y nada más avisaba."""
    from omnicad import sdk_aislamiento_nativo, sdk_proceso
    monkeypatch.setattr(sdk, "carpeta_datos", lambda: tmp_path)
    monkeypatch.setattr(sdk_aislamiento_nativo, "usa_appcontainer", lambda: True)
    visto = {}
    monkeypatch.setattr(contenedor, "preparar", lambda *a, plugin=None: visto.__setitem__("preparar", plugin))
    monkeypatch.setattr(contenedor, "lanzar", lambda *a, plugin=None, **k: visto.__setitem__("lanzar", plugin) or "hijo")
    confinar = {"nombre": "pa", "ruta": tmp_path, "red": False, "programas": False}
    assert sdk_proceso._Trabajo()._crear(["python"], tmp_path, {}, confinar, None) == "hijo"
    assert visto == {"preparar": "pa", "lanzar": "pa"}
