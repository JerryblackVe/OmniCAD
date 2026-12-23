"""SOLIDO-30: la condición de un perfil viaja con él al reordenar o quitar (B-1957) y los mensajes de la condición y de
las secciones cruzadas dicen de qué campo y de qué perfil hablan (B-1963)."""
import pytest
from test_herramientas_solido import _panel, _tres_perfiles, app_qt  # noqa: F401
from test_solido23_solevacion_receta_vieja import _circulos, _perfil

from omnicad.api import llamar
from omnicad.api.sesion import Sesion
from omnicad.ui.comandos import CATALOGO  # noqa: E402


def _condiciones(p):
    """La condición de cada fila, como se ve en su desplegable."""
    tabla = p.filas_sel["secciones"].tabla
    return [tabla.cellWidget(i, 1).currentData() for i in range(tabla.rowCount())]


def _panel_con_direccion(hits, **extra):
    s, hits = hits
    p, _ = _panel(CATALOGO["solevacion"](), s.doc, {"secciones": hits})
    p.set_valores({"condicion_inicio": "direccion", "angulo_inicio": "20 deg", "peso_inicio": "2"})
    p._refrescar_seleccion()
    return p, hits


@pytest.mark.parametrize("fila,boton,esperado,medias", [
    (0, "abajo", ["libre", "direccion", "libre"], "2:20 deg:2"),   # al medio
    (1, "arriba", ["libre", "direccion", "libre"], "2:20 deg:2"),  # otro pasa a ser el primero
    (0, "menos", ["libre", "libre"], ""),                          # se quita el que la tenía
])
def test_solido30_la_condicion_va_con_su_perfil(app_qt, fila, boton, esperado, medias):  # noqa: F811
    p, _ = _panel_con_direccion(_tres_perfiles())
    lista = p.filas_sel["secciones"]
    lista.tabla.selectRow(fila)
    getattr(lista, boton).click()
    assert _condiciones(p) == esperado
    assert p.valores["medias"] == medias
    op = p.comando.construir(p.valores, p.ctx)
    assert (op.p["condicion_inicio"] is None) and op.p["condicion_fin"] is None
    p.cancelar()


def test_solido30_ida_y_vuelta_al_otro_extremo(app_qt):  # noqa: F811
    p, hits = _panel_con_direccion(_tres_perfiles())
    lista = p.filas_sel["secciones"]
    lista.tabla.selectRow(0)
    lista.abajo.click()
    lista.abajo.click()
    assert _condiciones(p) == ["libre", "libre", "direccion"]
    assert (p.valores["angulo_fin"], p.valores["peso_fin"], p.valores["medias"]) == ("20 deg", "2", "")
    lista.arriba.click()
    lista.arriba.click()
    assert _condiciones(p) == ["direccion", "libre", "libre"]
    assert (p.valores["angulo_inicio"], p.valores["peso_inicio"]) == ("20 deg", "2")
    p.cancelar()


@pytest.mark.parametrize("comando", ["solevacion", "sup_solevacion"])
def test_solido30_tangente_se_lleva_su_cara_al_otro_extremo(app_qt, comando):  # noqa: F811
    s, hits = _tres_perfiles()
    p, _ = _panel(CATALOGO[comando](), s.doc, {"secciones": hits})
    p.set_valores({"condicion_inicio": "tangente", "peso_inicio": "3", "cara_inicio": [hits[0]]})
    p._refrescar_seleccion()
    lista = p.filas_sel["secciones"]
    lista.tabla.selectRow(0)
    lista.abajo.click()
    lista.abajo.click()
    assert _condiciones(p) == ["libre", "libre", "tangente"]
    assert p.valores["peso_fin"] == "3" and p.valores["cara_fin"][0]["ref"] == hits[0]["ref"]
    assert p.valores["cara_inicio"] == []
    p.cancelar()


def test_solido30_clic_sobre_un_perfil_elegido_lo_quita_con_su_condicion(app_qt):  # noqa: F811
    p, hits = _panel_con_direccion(_tres_perfiles())
    p.show()                                       # `_elegida` solo atiende un panel a la vista
    p._activar(p._por_clave["secciones"])
    p._elegida(hits[0])
    assert len(p.valores["secciones"]) == 2 and _condiciones(p) == ["libre", "libre"]
    p.cancelar()


def test_solido30_al_quitar_una_fila_los_campos_muestran_el_perfil_que_queda_elegido(app_qt):  # noqa: F811
    s, hits = _tres_perfiles()
    cuatro = [*hits, _tres_perfiles()[1][0]]
    cuatro[3] = dict(cuatro[3], ref=dict(cuatro[3]["ref"], cuerpo="otro"))
    p, _ = _panel(CATALOGO["solevacion"](), s.doc, {"secciones": cuatro, "medias": "2:10 deg:1; 3:30 deg:2"})
    lista = p.filas_sel["secciones"]
    lista.tabla.selectRow(1)
    assert (p.valores["angulo_medio"], p.valores["peso_medio"]) == ("10 deg", "1")
    lista.menos.click()
    assert p.valores["medias"] == "2:30 deg:2"
    assert p.valores["fila_secciones"] == 1        # sigue elegida la fila, que ahora es otro perfil
    assert (p.valores["angulo_medio"], p.valores["peso_medio"]) == ("30 deg", "2")
    p.cancelar()


def _solevar(condicion=None, alturas=(0, 40), nombrar=False):
    sesion = Sesion()
    bocetos = [_circulos(sesion, z, 10) for z in alturas]
    params = {"secciones": [_perfil(sesion, b) for b in bocetos]}
    if condicion:
        params["condicion_inicio"] = condicion
    return llamar(sesion, "run_operation", {"type": "solevacion", "params": params}), sesion


@pytest.mark.parametrize("condicion,texto", [
    ({"tipo": "direccion", "angulo": "0 deg", "peso": "0"}, "El peso de despegue tiene que ser mayor que 0."),
    ({"tipo": "direccion", "angulo": "0 deg", "peso": "-1"}, "El peso de despegue tiene que ser mayor que 0."),
    ({"tipo": "direccion", "angulo": "0 deg", "peso": "9"}, "El peso de despegue: 5 o menos."),
    ({"tipo": "direccion", "angulo": "120 deg", "peso": "1"}, "El ángulo de despegue va de −90° a 90°."),
])
def test_solido30_un_mensaje_por_campo(condicion, texto):
    r, _ = _solevar(condicion)
    assert not r["ok"] and texto in r["mensaje"], r


def test_solido30_la_seccion_que_va_hacia_atras_dice_cual_es():
    r, sesion = _solevar(alturas=(0, 40, 20))
    nombres = [b.nombre for b in sesion.doc.estado_final.bocetos.values()]
    assert not r["ok"] and "va hacia atrás" in r["mensaje"], r
    assert f"sección 3 (boceto {nombres[2]})" in r["mensaje"], (r["mensaje"], nombres)
