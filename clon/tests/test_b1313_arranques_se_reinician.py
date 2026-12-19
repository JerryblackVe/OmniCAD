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


# ---------------------------------------------------------------- B-1326
def test_un_plugin_que_arranca_y_responde_bien_pero_se_cae_siempre_se_frena_por_minuto(anfitrion):
    """N1: respondía bien cada vez, así que `arranques_seguidos` nunca llegaba al tope: 30 llamadas eran 30 arranques."""
    for _ in range(10):
        assert anfitrion.llamar("funcion") == 42
        anfitrion.arriba = False
    with pytest.raises(ErrorPlugin, match="en el último minuto"):
        anfitrion.llamar("funcion")
    assert anfitrion.arranques == 10


def test_pasado_el_minuto_vuelve_a_arrancar(anfitrion):
    for _ in range(10):
        anfitrion.llamar("funcion")
        anfitrion.arriba = False
    anfitrion._arranques_t = type(anfitrion._arranques_t)([t - 61 for t in anfitrion._arranques_t], maxlen=10)
    assert anfitrion.llamar("funcion") == 42
