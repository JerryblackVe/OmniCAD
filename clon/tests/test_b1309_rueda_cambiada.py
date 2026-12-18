"""B-1309: el hash de la rueda se comprobaba solo al registrar el plugin; si alguien la reemplazaba con OmniCAD abierto, el
próximo arranque o relanzamiento corría el código nuevo con los permisos aprobados para el viejo. Ahora `arrancar` lo revisa."""
import pytest

from omnicad import sdk, sdk_aprobaciones
from omnicad.sdk_proceso import Anfitrion, ErrorPlugin


class _Lanzado(Exception):
    pass


@pytest.fixture
def rueda(tmp_path, monkeypatch):
    monkeypatch.setattr(sdk, "carpeta_datos", lambda: tmp_path)
    ruta = tmp_path / "x.whl"
    ruta.write_bytes(b"codigo viejo")
    sdk_aprobaciones.aprobar("x", ruta, [])
    return ruta


def _anfitrion(ruta, permisos=()):
    a = Anfitrion("x", ruta, permisos)

    def lanzar(*_a, **_k):
        raise _Lanzado
    a.trabajo.lanzar = lanzar
    return a


def test_una_rueda_reemplazada_no_se_lanza(rueda):
    rueda.write_bytes(b"codigo nuevo")
    with pytest.raises(ErrorPlugin, match="cambió desde que lo aprobaste"):
        _anfitrion(rueda).arrancar()


def test_un_permiso_revocado_no_se_lanza(rueda):
    with pytest.raises(ErrorPlugin, match="permisos"):
        _anfitrion(rueda, ("lee", "red")).arrancar()


def test_una_rueda_intacta_llega_a_lanzar(rueda):
    with pytest.raises(_Lanzado):
        _anfitrion(rueda, ("lee",)).arrancar()
