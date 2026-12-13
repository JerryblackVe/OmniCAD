"""B-1217: el documento llega al plugin aislado con la misma asa en cada llamada, para que sirva de clave."""
import gc

import pytest

from omnicad import sdk_anfitrion
from omnicad.sdk_proceso import Anfitrion, PermisoDenegado
from omnicad.timeline.documento import Documento


def test_la_asa_del_documento_sobrevive_a_las_llamadas_y_muere_con_el_documento(tmp_path):
    a = Anfitrion("x", tmp_path, ())
    doc = Documento()
    n = a._objeto(doc)
    a.asas.clear()                                  # fin de una llamada
    a._por_id.clear()
    assert n < 0 and a._objeto(doc) == n and a._asa(n) is doc
    otro = Documento()
    assert a._objeto(otro) not in (n, 0)
    del doc
    gc.collect()
    with pytest.raises(PermisoDenegado):
        a._asa(n)


def test_el_hijo_usa_el_mismo_objeto_para_la_misma_asa_estable():
    assert sdk_anfitrion._remoto(-7) is sdk_anfitrion._remoto(-7)
    assert sdk_anfitrion._remoto(3) is not sdk_anfitrion._remoto(3)
