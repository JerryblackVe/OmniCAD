"""B-2385: las copias que hacen Patrones PRO y Cortar y unir llevan la calcomanía del original. Un plugin dice de qué
cuerpo sale cada copia y cuánto se movió (`nuevo_cuerpo(copia_de=, movimiento=)`, SDK 1.91). Los dos plugins de fábrica
se empaquetan, se instalan y corren en su proceso aparte."""
import os
import sys
from pathlib import Path

import numpy as np
import pytest
import test_b2368_calcomania_sigue as b2368
from test_b2368_calcomania_sigue import caja, donde_cae, giro, llamar
from test_b2382_previa_calcomania import previa, se_ve_igual

from omnicad import api, sdk
from omnicad.api import registro
from omnicad.io_archivos import proyecto
from omnicad.nucleo import aislado
from omnicad.timeline import operaciones
from omnicad.timeline.operaciones import ErrorOperacion, EstadoModelo
from omnicad.timeline.ops_insertar import calcomanias_vigentes

PLUGINS = ("patrones_pro", "cortar_unir")
FABRICA = Path(__file__).resolve().parents[2] / "plugins_de_fabrica"
PATRON = "plugin_patrones_pro__patron_v1"
imagen = b2368.imagen      # el fixture


def _quitar():
    for tabla in (registro._CATALOGO, operaciones.TIPOS_OPERACION):
        for clave in [c for c in tabla if c.startswith(tuple(f"plugin_{n}__" for n in PLUGINS))]:
            del tabla[clave]
    for n in PLUGINS:
        sys.modules.pop(f"omnicad_plugin_{n}", None)


@pytest.fixture(scope="module", autouse=True)
def plugins(tmp_path_factory):
    datos = tmp_path_factory.mktemp("datos")
    with pytest.MonkeyPatch.context() as mp:
        _quitar()
        mp.setattr(sdk, "carpeta_datos", lambda: datos)
        for nombre, valor in (("COMANDOS_VISUALES", {}), ("UBICACIONES", {}), ("SIGUIENTES", {}), ("CARGADOS", {}),
                              ("ERRORES_CARGA", {}), ("_MANEJADORES", {e: [] for e in sdk.EVENTOS})):
            mp.setattr(sdk, nombre, valor)
        mp.setattr(aislado, "UMBRAL_COSTO_AISLAR_S", float("inf"))
        mp.delenv("OMNICAD_PLUGINS", raising=False)
        for plugin in PLUGINS:
            r = api.llamar(api.Sesion(), "pack_plugin", {"folder": str(FABRICA / plugin), "output": str(datos / "dist")})
            assert r["ok"], r
            sdk.instalar_plugin(r["result"]["path"])
            os.utime(datos / "plugins" / f"{plugin}.whl", (1_700_000_000, 1_700_000_000))
        sdk.guardar_autorizados(list(PLUGINS))
        sdk._cargar_plugins(registro.herramienta, registro._CATALOGO, operaciones)
        assert sdk.ERRORES_CARGA == {} and set(PLUGINS) <= set(sdk.CARGADOS), sdk.ERRORES_CARGA
        assert operaciones.TIPOS_OPERACION[PATRON].__module__.startswith("omnicad_plugin_aislado.")
        yield
        _quitar()


def patron(s, **params):
    base = {"patron": "rectangular", "en": "espacio", "modo": "espaciado", "cantidad": 3, "distancia": "60 mm",
            "angulo": "90 deg", "completo": True, "orientacion": "identica", "unir": False,
            "objetos": [next(iter(s.doc.estado_final.cuerpos))], **params}
    llamar(s, "run_operation", type=PATRON, params=base)


def vistas(s):
    """{id del cuerpo: datos} de cada calcomanía que se dibuja."""
    return {d["cuerpo"]: d for _k, d in calcomanias_vigentes(s.doc, s.doc.estado_final)}


def copias_llevan_la_imagen(s, antes, movimientos):
    """El original y cada copia la muestran, y en la copia cae donde cayó en el original, movida como la copia."""
    cuerpos = list(s.doc.estado_final.cuerpos)
    ahora = vistas(s)
    assert sorted(ahora) == sorted(cuerpos) and len(cuerpos) == 1 + len(movimientos)
    for cid, (m, t) in zip(cuerpos[1:], movimientos, strict=True):
        esperado = donde_cae(antes) @ m.T + [[0, 0, 0], [0, 0, 0], t]
        assert np.allclose(donde_cae(ahora[cid]), esperado, atol=1e-6), cid


RECTANGULAR = [(np.identity(3), np.array((60.0, 0, 0))), (np.identity(3), np.array((120.0, 0, 0)))]


def test_patron_rectangular_previa_aceptar_y_reabrir(imagen, tmp_path):
    s, _ident = caja(imagen)
    antes = next(iter(vistas(s).values()))
    patron(s)
    copias_llevan_la_imagen(s, antes, RECTANGULAR)
    visto = dict(calcomanias_vigentes(s.doc, s.doc.estado_final))
    paso = s.doc.operaciones[-1].a_dict()
    llamar(s, "undo")
    se_ve_igual(visto, previa(s, paso))
    llamar(s, "redo")
    ruta = tmp_path / "patron.omnicad"
    proyecto.guardar(s.doc, ruta)
    s.doc = proyecto.abrir(ruta)
    copias_llevan_la_imagen(s, antes, RECTANGULAR)


def test_abierto_sin_el_plugin_conserva_las_copias_con_su_imagen(imagen, tmp_path, monkeypatch):
    s, _ident = caja(imagen)
    antes = next(iter(vistas(s).values()))
    patron(s)
    ruta = tmp_path / "sin_plugin.omnicad"
    proyecto.guardar(s.doc, ruta)
    monkeypatch.delitem(operaciones.TIPOS_OPERACION, PATRON)
    s.doc = proyecto.abrir(ruta)
    assert isinstance(s.doc.operaciones[-1], operaciones.OpCongelada)
    copias_llevan_la_imagen(s, antes, RECTANGULAR)


def test_patron_circular_gira_la_imagen(imagen):
    s, _ident = caja(imagen)
    antes = next(iter(vistas(s).values()))
    patron(s, patron="circular", cantidad=4, modo="extension", angulo="360 deg", orientacion="seguir",
           referencia={"tipo": "eje", "id": "X"})
    m = [giro(rx=g, centro=(0, 0, 0)) for g in (90, 180, 270)]
    copias_llevan_la_imagen(s, antes, m)


def test_patron_hecho_antes_de_pegarla(imagen):
    s = api.Sesion()
    llamar(s, "create_box", length=40, width=30, height=20)
    patron(s)
    llamar(s, "set_decal", image=imagen, face=">Z", body=next(iter(s.doc.estado_final.cuerpos)),
           width=12, x=5)
    assert sorted(vistas(s)) == sorted(s.doc.estado_final.cuerpos)


def test_cortar_y_unir_las_dos_mitades(imagen, tmp_path):
    s, _ident = caja(imagen, x=0, y=0)       # centrada: la parte el plano YZ
    antes = next(iter(vistas(s).values()))
    llamar(s, "plugin_cortar_unir__split_and_connect", cut="YZ", piece=next(iter(s.doc.estado_final.cuerpos)),
           joint_type="clavija_suelta", width="6 mm", depth="6 mm", clearance="0.1 mm")

    def las_dos():
        partes = [c.id for c in s.doc.estado_final.cuerpos.values() if c.nombre.startswith("Cuerpo")]
        assert len(partes) == 2
        ahora = vistas(s)
        for cid in partes:
            assert np.allclose(donde_cae(ahora[cid]), donde_cae(antes), atol=1e-6), cid

    las_dos()
    visto = dict(calcomanias_vigentes(s.doc, s.doc.estado_final))
    paso = s.doc.operaciones[-1].a_dict()
    llamar(s, "undo")
    se_ve_igual(visto, previa(s, paso))
    llamar(s, "redo")
    ruta = tmp_path / "cortar.omnicad"
    proyecto.guardar(s.doc, ruta)
    s.doc = proyecto.abrir(ruta)
    las_dos()


def test_copia_de_y_movimiento_se_validan():
    estado = EstadoModelo()
    forma = object()
    original = estado.nuevo_cuerpo("a", forma, apariencia=(1, 0, 0))
    copia = estado.cuerpos[estado.nuevo_cuerpo("b", forma, copia_de=original)]
    assert copia.origen == (original,) and copia.apariencia == (1, 0, 0) and copia.pose is None
    with pytest.raises(ErrorOperacion):
        estado.nuevo_cuerpo("b", forma, copia_de="no-existe")
    for malo in ([[1, 2], [3, 4]], [float("nan")] * 16, [0] * 16, "x"):
        with pytest.raises(ErrorOperacion):
            estado.nuevo_cuerpo("b", forma, copia_de=original, movimiento=malo)
    assert len(estado.cuerpos) == 2
