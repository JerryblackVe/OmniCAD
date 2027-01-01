"""B-2491: cuando el empalme cruzaba caras, los cruces se contaban otra vez (2 s más) para preguntar si eran roces de
aristas y vértices, aunque el primer conteo ya había visto un cruce entre caras."""
import pytest

from omnicad.nucleo import geometria as geo
from omnicad.nucleo import revision
from omnicad.nucleo import solidos_modificar as sm
from test_b2474_chaflan_contorno_con_arco import _asa, _de_las_tapas


@pytest.fixture
def conteos(monkeypatch):
    llamadas, original = [], revision._autointersecciones_seguras

    def contar(forma, *a):
        llamadas.append(original(forma, *a))
        return llamadas[-1]
    monkeypatch.setattr(revision, "_autointersecciones_seguras", contar)
    return llamadas


def test_un_cruce_entre_caras_se_cuenta_una_vez(conteos):
    cruzadas = geo.compuesto([geo.caja(20, 20, 20), geo.caja(20, 20, 20, origen=(10, 7, 5))])
    assert sm._cruza_mas_que(geo.caja(20, 20, 20), cruzadas, roces=True)
    assert len(conteos) == 2                    # el resultado y la entrada


def test_el_respaldo_del_asa_no_recuenta(conteos):
    asa = _asa()
    f = sm.empalme(asa, [{"aristas": _de_las_tapas(asa), "radio": 0.5}])
    assert geo.es_valida(f) and geo.volumen(asa) - geo.volumen(f) == pytest.approx(22.55314, rel=1e-4)
    cruzados = [c for c in conteos if c[0]]
    assert len(cruzados) == 1, "el resultado cruzado del camino normal se volvió a contar"
