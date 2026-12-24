"""Las listas de docs/seguimiento/ (bugs, faltantes, mejoras y despues, la prioridad 2 congelada) tienen solo lo que falta resolver y no se contradicen.

Reglas en docs/seguimiento/README.md: lo resuelto se borra (no hay estados de cerrado), IDs únicos, estados y
dificultades de la lista cerrada, y si la evidencia nombra un test, el test existe. Las tablas del README solo
nombran IDs que siguen en las listas.
"""
import importlib.util
import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
CARPETA = REPO / "docs" / "seguimiento"
LISTAS = ("bugs.md", "faltantes.md", "mejoras.md", "despues.md")
SEPARADOR = re.compile(r"(?<!\\)\|")      # una barra vertical escapada (\|) no separa celdas
ESTADOS = {"Abierto", "Parcial", "Bloqueado", "Sin verificar"}
NIVELES = {"1", "2", "3"}
DIFICULTADES = {"Baja", "Media", "Alta", "Muy alta"}


def _filas(nombre):
    """Filas de las tablas de seguimiento (8 celdas, si no falla), sin encabezado ni separador."""
    filas = []
    for n, linea in enumerate((CARPETA / nombre).read_text(encoding="utf-8").splitlines(), 1):
        if not linea.startswith("| "):
            continue
        celdas = [c.strip().replace("\\|", "|") for c in SEPARADOR.split(linea.strip().strip("|"))]   # H-51: \| es texto
        assert len(celdas) == 8, f"{nombre}:{n}: la fila de la tabla tiene {len(celdas)} celdas, no 8 (¿barra vertical sin escapar?)"
        if celdas[0] == "ID" or set(celdas[0]) <= {"-", ":"}:
            continue
        filas.append((f"{nombre}:{n}", *celdas))
    return filas


TODAS = [f for nombre in LISTAS for f in _filas(nombre)]


def test_sin_marcas_de_conflicto():
    """Una fusión mal resuelta dejó «<<<<<<< ours» en faltantes.md y PROJECT_LOG.md (2026-11-14, 35e3553)."""
    for ruta in [*CARPETA.glob("*.md"), REPO / "PROJECT_LOG.md"]:
        texto = ruta.read_text(encoding="utf-8")
        assert not re.search(r"^(<<<<<<<|>>>>>>>)( |$)", texto, re.M), f"{ruta.name}: quedaron marcas de conflicto"


def test_hay_filas_en_cada_archivo():
    for nombre in LISTAS:
        assert _filas(nombre), f"{nombre} no tiene ninguna fila de 8 columnas"


def test_ids_unicos():
    vistos = {}
    for donde, ident, *_ in TODAS:
        assert ident not in vistos, f"{ident} está dos veces: {vistos.get(ident)} y {donde}"
        vistos[ident] = donde


@pytest.mark.parametrize("donde, ident, nivel, que, estado, dificultad, queda, evidencia, fecha", TODAS)
def test_fila_valida(donde, ident, nivel, que, estado, dificultad, queda, evidencia, fecha):
    assert estado in ESTADOS, (f"{donde}: estado «{estado}» no vale; usar {sorted(ESTADOS)}. "
                               "Lo resuelto se borra de la lista (docs/seguimiento/README.md).")
    assert nivel in NIVELES, f"{donde}: nivel «{nivel}» no vale; usar 1, 2 o 3 (docs/seguimiento/README.md)"
    assert dificultad in DIFICULTADES, f"{donde}: dificultad «{dificultad}» no vale"
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", fecha), f"{donde}: «Verificado» tiene que ser una fecha AAAA-MM-DD"
    for ruta in re.findall(r"tests/[\w/]+\.py", evidencia):
        assert (REPO / "clon" / ruta).is_file(), f"{donde}: {ruta} no existe"
    for ruta, nombre in re.findall(r"(tests/[\w/]+\.py)::(\w+)", evidencia):
        texto = (REPO / "clon" / ruta).read_text(encoding="utf-8")
        assert re.search(rf"^\s*(?:async\s+)?(?:def|class)\s+{nombre}\b", texto, re.M), f"{donde}: {ruta} no tiene {nombre}"


def test_el_readme_solo_nombra_ids_que_siguen_en_las_listas():
    vivos = {f[1] for f in TODAS}
    for linea in (CARPETA / "README.md").read_text(encoding="utf-8").splitlines():
        if linea.startswith("| ") and "·" in linea:
            for ident in linea.strip().strip("|").split("|")[-1].split("·"):
                assert ident.strip() in vivos, f"README.md nombra {ident.strip()}, que ya no está en las listas"


def test_la_barra_vertical_escapada_no_parte_la_celda():
    r"""H-51: una `\|` dentro de una celda es texto; una barra sin escapar suma una celda y `_filas` falla en voz alta."""
    assert len(SEPARADOR.split(r"a | b \| c | d")) == 3
    assert len(SEPARADOR.split("a | b | c | d")) == 4


def test_cada_prompt_guardado_esta_en_la_tabla_y_se_puede_leer():
    espec = importlib.util.spec_from_file_location("seguimiento_json", REPO / "scripts" / "seguimiento_json.py")
    modulo = importlib.util.module_from_spec(espec)
    espec.loader.exec_module(modulo)
    guardados = modulo.prompts()
    con_prompt = {p.name for p in (REPO / "docs").glob("*.md") if "\n## Prompt para el agente" in p.read_text(encoding="utf-8")}
    assert {p["archivo"] for p in guardados} == con_prompt, "docs/seguimiento/README.md › «Prompts guardados» quedó vieja"
    assert all("fable-method" in p["texto"] and "esfuerzo" in p["modelo"] for p in guardados)
