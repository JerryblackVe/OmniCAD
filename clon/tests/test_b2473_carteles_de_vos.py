"""B-2473: los carteles que piden elegir algo tratan de vos, como el resto de la app."""
import re
from pathlib import Path

import omnicad

_USTED = re.compile(r"\"[^\"\n]*\b(Seleccione|Elija|[Mm]antenga|ajuste el ángulo)\b")


def test_ningun_cartel_de_eleccion_trata_de_usted():
    ui = Path(omnicad.__file__).parent / "ui"
    malos = [f"{r.name}: {m.group(0)}" for r in (ui / "ventana.py", ui / "acciones_navegador.py", ui / "comandos" / "construir.py")
             for m in _USTED.finditer(r.read_text(encoding="utf-8"))]
    assert not malos, malos
