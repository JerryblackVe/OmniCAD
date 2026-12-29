"""B-2460: desfasar el cilindro y después roscarlo borraba el desfase sin decirlo."""
import pytest

from omnicad import api

AVISO = "mm. ¿Floja? Usá Holgura"


def _avisos(diametro, agujero=False, holgura=0.0, modelada=True):
    """El aviso de que roscar M20 un eje (o un agujero) de `diametro` pisa el Ø, o ""."""
    s = api.Sesion()

    def ll(nombre, args):
        r = api.llamar(s, nombre, args)
        assert r["ok"], r
        return r

    ll("create_cylinder", {"radius": 20 if agujero else diametro / 2, "height": 10, "name": "p"})
    if agujero:
        ll("create_hole", {"face": "%PLANE and >Z", "diameter": diametro, "body": "p", "through_all": True,
                           "points": [[0, 0, 10]]})
    r = ll("create_thread", {"faces": f"nearest:[{diametro / 2},0,5]", "thread": "M20", "body": "p",
                             "modeled": modelada, "print_clearance": holgura})
    return next((a for a in r.get("avisos", []) if AVISO in a), "")


@pytest.mark.parametrize("diametro, agujero", [(19.6, False), (20.4, False), (19.2, False),
                                               (17.0, True), (17.69, True)])
def test_avisa_si_la_rosca_cambia_un_diametro_desfasado(diametro, agujero):
    assert _avisos(diametro, agujero)


@pytest.mark.parametrize("diametro, agujero, holgura", [
    (20.0, False, 0.0), (20.0, False, 0.2),     # el nominal: modelar como siempre
    (19.8, False, 0.0),                         # desfase de 0,1: la cresta queda casi igual (19,79)
    (17.294, True, 0.0), (17.294, True, 0.2),   # D1
    (17.494, True, 0.0),                        # agujero desfasado que la rosca respeta
    (17.5, True, 0.1)])                         # broca de roscar: solo se suma la holgura
def test_no_avisa_si_no_hay_nada_que_perder(diametro, agujero, holgura):
    assert not _avisos(diametro, agujero, holgura)


def test_el_aviso_dice_las_dos_medidas():
    assert "Pasa de 19,6 a 19,79 mm. ¿Floja? Usá Holgura" in _avisos(19.6)


def test_la_cosmetica_no_cambia_el_diametro_y_no_avisa():
    assert not _avisos(19.6, modelada=False)
