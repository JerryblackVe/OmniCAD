"""B-1313: el contador `arranques` de un plugin nunca volvía a 0: tras la cuarta caída aislada de una sesión larga quedaba
muerto hasta «recargalo», aunque entre caída y caída hubiera respondido bien. Ahora una llamada que termina bien lo reinicia."""
import pytest

from omnicad.sdk_proceso import Anfitrion, ErrorPlugin


@pytest.fixture
def anfitrion(tmp_path):
    a = Anfitrion("x", tmp_path, ())
    a.arriba = False
    a.vivo = lambda: a.arriba

    def arrancar():
        a.arranques += 1
        a.arranques_seguidos = getattr(a, "arranques_seguidos", 0) + 1
        a.arriba = True
    a.arrancar = arrancar
    a._pedir = lambda op, tope, **datos: 42
    return a


def test_un_plugin_que_se_cae_y_responde_bien_cada_vez_nunca_queda_muerto(anfitrion):
    for _ in range(10):
        assert anfitrion.llamar("funcion") == 42
        anfitrion.arriba = False                       # se cae entre una llamada y la siguiente
    assert anfitrion.arranques == 10 and anfitrion.arranques_seguidos == 1


def test_un_plugin_que_no_logra_responder_sigue_parando_en_el_tope(anfitrion):
    anfitrion._pedir = lambda op, tope, **datos: (_ for _ in ()).throw(ErrorPlugin("se cayó"))
    for _ in range(4):
        with pytest.raises(ErrorPlugin, match="se cayó"):
            anfitrion.llamar("funcion")
        anfitrion.arriba = False
    with pytest.raises(ErrorPlugin, match="ya se reinició varias veces"):
        anfitrion.llamar("funcion")
