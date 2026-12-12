"""B-1155: el error de una tarjeta lleva un solo ícono (✖ del panel): el texto no antepone su propio ⚠."""
import re
from pathlib import Path

import omnicad.ui.comando as modulo


def test_los_errores_del_panel_no_anteponen_otro_icono():
    fuente = Path(modulo.__file__).read_text(encoding="utf-8")
    assert not re.findall(r'_mostrar\(f"⚠ \{e\}", tipo="error"\)', fuente)
