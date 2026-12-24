"""P-571: una OmniCAD nueva pone al día el plugin de fábrica que dejó la anterior, sin pisar lo que la persona cambió o
quitó, sin sumar permisos por su cuenta y sin dejarla nunca sin el plugin."""
import hashlib
import shutil

import pytest

from omnicad import sdk, sdk_aprobaciones, sdk_fabrica, sdk_paquetes

NOMBRE = "anotaciones"


@pytest.fixture
def entorno(monkeypatch, tmp_path):
    monkeypatch.setattr(sdk, "carpeta_datos", lambda: tmp_path / "datos")
    monkeypatch.setattr(sdk, "entry_points", lambda **_: [])
    monkeypatch.delenv("OMNICAD_PLUGINS", raising=False)
    monkeypatch.delenv("OMNICAD_SIN_FABRICA", raising=False)
    monkeypatch.setattr(sdk_fabrica, "PENDIENTES", {})
    sdk_fabrica.aprovisionar()                       # la app «vieja» dejó su rueda puesta y aprobada
    return tmp_path


def app_nueva(entorno, monkeypatch, version="99.0.0", codigo=""):
    """Como instalar otra OmniCAD: su rueda de `NOMBRE` (con `codigo` de más) pasa a ser la de `DE_FABRICA`."""
    fuente = entorno / version / NOMBRE
    shutil.copytree(sdk_fabrica.CARPETA_FUENTES / NOMBRE, fuente, ignore=shutil.ignore_patterns("tests", "__pycache__"))
    pyproject = fuente / "pyproject.toml"
    vieja = sdk_fabrica.DE_FABRICA[NOMBRE]["version"]
    pyproject.write_text(pyproject.read_text(encoding="utf-8").replace(f'version = "{vieja}"', f'version = "{version}"'),
                         encoding="utf-8")
    if codigo:
        modulo = next(fuente.glob("omnicad_plugin_*.py"), None) or fuente / f"omnicad_plugin_{NOMBRE}" / "__init__.py"
        modulo.write_text(codigo + modulo.read_text(encoding="utf-8"), encoding="utf-8")
    rueda = sdk_paquetes.empaquetar(fuente, entorno / version / "ruedas", sdk.GRUPO_ENTRADA, sdk._id_valido)
    monkeypatch.setitem(sdk_fabrica.DE_FABRICA, NOMBRE, {**sdk_fabrica.DE_FABRICA[NOMBRE], "version": version,
                                                         "sha256": hashlib.sha256(rueda.read_bytes()).hexdigest()})
    monkeypatch.setattr(sdk_fabrica, "CARPETA_RUEDAS", rueda.parent)
    return rueda


def instalada(entorno):
    return entorno / "datos" / "plugins" / f"{NOMBRE}.whl"


def carga_bien(entorno):
    """Tildado, instalado y con la aprobación de ESA rueda: es lo que pide el arranque para cargarlo."""
    return NOMBRE in sdk.autorizados() and sdk_aprobaciones.estado(NOMBRE, instalada(entorno))["vigente"]


@pytest.mark.parametrize("sin_anotacion", [False, True], ids=["anotada", "de_antes_de_anotar"])
def test_actualiza_la_que_puso_la_fabrica(entorno, monkeypatch, sin_anotacion):
    if sin_anotacion:
        (entorno / "datos" / sdk_fabrica.PUESTOS).unlink()
    permisos = sdk_aprobaciones.registro(NOMBRE)["permisos"]
    nueva = app_nueva(entorno, monkeypatch)
    assert sdk_fabrica.instalada_es_de_fabrica(NOMBRE)       # antes de actualizar sigue contando como de fábrica
    sdk_fabrica.aprovisionar()
    assert instalada(entorno).read_bytes() == nueva.read_bytes() and carga_bien(entorno)
    assert sdk_aprobaciones.registro(NOMBRE)["permisos"] == permisos


def test_la_quitada_no_vuelve(entorno, monkeypatch):
    sdk.guardar_autorizados(())
    sdk.eliminar_plugin(NOMBRE)
    app_nueva(entorno, monkeypatch)
    sdk_fabrica.aprovisionar()
    assert NOMBRE not in sdk.plugins_instalados() and NOMBRE not in sdk.autorizados()


def test_la_cambiada_por_la_persona_no_se_pisa(entorno, monkeypatch):
    suya = app_nueva(entorno, monkeypatch, "50.0.0").read_bytes()
    instalada(entorno).write_bytes(suya)
    app_nueva(entorno, monkeypatch)
    sdk_fabrica.aprovisionar()
    assert instalada(entorno).read_bytes() == suya


def test_la_desactivada_se_actualiza_y_sigue_desactivada(entorno, monkeypatch):
    sdk.guardar_autorizados(tuple(n for n in sdk.autorizados() if n != NOMBRE))
    nueva = app_nueva(entorno, monkeypatch)
    sdk_fabrica.aprovisionar()
    assert instalada(entorno).read_bytes() == nueva.read_bytes() and NOMBRE not in sdk.autorizados()


def test_si_pide_mas_permisos_sigue_la_anterior_hasta_que_la_persona_diga(entorno, monkeypatch, tmp_path):
    vieja = instalada(entorno).read_bytes()
    nueva = app_nueva(entorno, monkeypatch, codigo="import socket\n")
    monkeypatch.setitem(sdk_fabrica.DE_FABRICA[NOMBRE], "permisos", (*sdk_aprobaciones.TODOS,))   # aun dentro del tope
    sdk_fabrica.aprovisionar()
    assert instalada(entorno).read_bytes() == vieja and carga_bien(entorno)
    assert sdk_fabrica.pide_permisos(NOMBRE) == ["red"]
    assert sdk_fabrica.rueda_pendiente(NOMBRE, tmp_path) == nueva


@pytest.mark.parametrize("donde", ["antes_de_reemplazar", "antes_de_aprobar", "antes_de_anotar"])
def test_un_corte_a_mitad_se_termina_en_el_arranque_siguiente(entorno, monkeypatch, donde):
    vieja = instalada(entorno).read_bytes()
    nueva = app_nueva(entorno, monkeypatch)

    class Corte(BaseException):      # como cerrar la app: no lo atrapa ningún `except Exception`
        pass

    def cortar(*_a, **_k):
        raise Corte
    real = sdk_fabrica._anotar

    def al_final(nombre, *hashes):
        if len(hashes) == 1 and nombre == NOMBRE:
            cortar()
        real(nombre, *hashes)
    with monkeypatch.context() as m:
        objeto, atributo, falso = {"antes_de_reemplazar": (sdk_paquetes, "instalar", cortar),
                                   "antes_de_aprobar": (sdk_aprobaciones, "aprobar", cortar),
                                   "antes_de_anotar": (sdk_fabrica, "_anotar", al_final)}[donde]
        m.setattr(objeto, atributo, falso)
        with pytest.raises(Corte):
            sdk_fabrica.aprovisionar()
    assert instalada(entorno).read_bytes() in (vieja, nueva.read_bytes())       # nunca sin plugin
    sdk_fabrica.aprovisionar()
    assert instalada(entorno).read_bytes() == nueva.read_bytes() and carga_bien(entorno)


def test_un_reemplazo_que_falla_deja_la_anterior_andando(entorno, monkeypatch):
    """Windows: otra OmniCAD abierta tiene la rueda tomada."""
    vieja = instalada(entorno).read_bytes()
    nueva = app_nueva(entorno, monkeypatch)

    def tomada(*_a, **_k):
        raise PermissionError("en uso")
    with monkeypatch.context() as m:
        m.setattr(sdk_paquetes.os, "replace", tomada)
        sdk_fabrica.aprovisionar()
    assert instalada(entorno).read_bytes() == vieja and carga_bien(entorno)
    sdk_fabrica.aprovisionar()
    assert instalada(entorno).read_bytes() == nueva.read_bytes()


def test_dos_arranques_seguidos_no_cambian_nada(entorno, monkeypatch):
    app_nueva(entorno, monkeypatch)
    sdk_fabrica.aprovisionar()
    antes = {p.name: p.read_bytes() for p in (entorno / "datos").rglob("*") if p.is_file()}
    sdk_fabrica.aprovisionar()
    assert {p.name: p.read_bytes() for p in (entorno / "datos").rglob("*") if p.is_file()} == antes



def test_actualizar_en_la_ventana_de_plugins_ofrece_la_de_la_app_sin_pedir_archivo(entorno, monkeypatch):
    from PySide6.QtWidgets import QApplication, QMessageBox

    from omnicad.ui.dialogo_plugins import DialogoPlugins
    _app = QApplication.instance() or QApplication([])
    sdk.guardar_autorizados(())                      # «Actualizar…» de uno activo pide destildarlo y reiniciar
    nueva = app_nueva(entorno, monkeypatch, codigo="import socket\n")
    monkeypatch.setitem(sdk_fabrica.DE_FABRICA[NOMBRE], "permisos", (*sdk_aprobaciones.TODOS,))
    sdk_fabrica.aprovisionar()
    preguntas = []
    monkeypatch.setattr(QMessageBox, "question", lambda _p, _t, texto, *a: preguntas.append(texto) or QMessageBox.Yes)
    dialogo = DialogoPlugins(None, "prueba")
    monkeypatch.setattr(dialogo, "_elegir_paquete", lambda *_: pytest.fail("no tiene que pedir un archivo"))
    monkeypatch.setattr(dialogo, "_nombre_elegido", lambda: NOMBRE)
    dialogo._actualizar()
    assert preguntas and "red" in preguntas[0]
    assert instalada(entorno).read_bytes() == nueva.read_bytes() and sdk_fabrica.pide_permisos(NOMBRE) is None


def test_al_actualizar_uno_activo_queda_aprobado_lo_que_la_persona_acepto(entorno, monkeypatch, tmp_path):
    from omnicad import sdk_recarga
    nueva = app_nueva(entorno, monkeypatch, codigo="import socket\n")
    monkeypatch.setitem(sdk_fabrica.DE_FABRICA[NOMBRE], "permisos", (*sdk_aprobaciones.TODOS,))
    sdk_fabrica.aprovisionar()
    monkeypatch.setattr(sdk_recarga, "recargar", lambda *_: {})      # solo la aprobación: sin ella la nueva no cargaría
    sdk_recarga.actualizar_activo(NOMBRE, sdk_fabrica.rueda_pendiente(NOMBRE, tmp_path))
    assert instalada(entorno).read_bytes() == nueva.read_bytes() and carga_bien(entorno)
    assert "red" in sdk_aprobaciones.registro(NOMBRE)["permisos"]


@pytest.mark.parametrize("en_inicio", [True, False], ids=["inicio", "trabajo"])
@pytest.mark.parametrize(("fallos", "pendientes", "esperado"), [
    ({"patrones_pro": "Plugin ausente o duplicado"}, {}, "No cargó «patrones_pro»"),
    ({"a": "x", "b": "y"}, {}, "No cargó 2 plugins"),
    ({}, {NOMBRE: ["red"]}, "pide tu permiso"),
    ({}, {}, None)])
def test_al_abrir_se_avisa_en_un_renglon_donde_se_ve(monkeypatch, ventana, en_inicio, fallos, pendientes, esperado):
    from omnicad.ui.avisos import AvisoFlotante
    monkeypatch.setattr(sdk, "ERRORES_CARGA", dict(fallos))     # copia: se comparte entre las dos páginas
    monkeypatch.setattr(sdk_fabrica, "PENDIENTES", pendientes)
    monkeypatch.setattr(sdk_fabrica, "pide_permisos", pendientes.get)
    if en_inicio:
        ventana.mostrar_inicio()
    ventana.avisar_plugins()
    vistos = [a.texto.text() for a in ventana.findChildren(AvisoFlotante) if a.isVisible()]
    if esperado is None:
        assert vistos == []
    else:
        assert len(vistos) == 1 and esperado in vistos[0] and len(vistos[0]) <= 60


@pytest.fixture
def ventana(monkeypatch, tmp_path):
    from PySide6.QtWidgets import QApplication

    from omnicad.ui.ventana import VentanaPrincipal
    monkeypatch.setattr(sdk, "carpeta_datos", lambda: tmp_path / "datos")
    _app = QApplication.instance() or QApplication([])
    v = VentanaPrincipal()
    v.show()
    yield v
    v.doc.modificado = False
    v.close()
