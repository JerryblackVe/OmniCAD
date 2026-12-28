# -*- coding: utf-8 -*-
"""Corre una tanda de tests archivo por archivo, cada uno en su proceso y con tope: en CI un test trabado no se lleva
puesto el registro ni al runner (v0.2.0). Uso desde clon/: .venv/Scripts/python.exe ../scripts/ci_tests.py <parte | archivos...>"""
import os
import signal
import subprocess
import sys
from pathlib import Path

TANDAS = 6
TOPE = 900          # s por archivo
# Miden tiempo o dependen del procesador (rojos en la VM de Windows y verdes en la PC, 28/12): acá no frenan la
# publicación. Se corren en la PC antes de cada versión (CLAUDE.md › «Orden para probar una versión»).
SOLO_EN_LA_PC = (
    "tests/test_b335_apertura_sin_trabas.py::test_b335_abrir_step_no_le_reenvia_la_receta_al_trabajador",       # B-2429
    "tests/test_b462_autointerseccion_es_error.py::"
    "test_el_resultado_que_se_autointerseca_es_un_error_y_no_un_cuerpo[solevacion_linea_central_en_s",          # B-2322
    "tests/test_b1063_vaciado_solevacion.py::"
    "test_el_vaciado_con_cara_quitada_que_el_kernel_no_termina_se_corta_igual",
    "tests/test_desfase_cadena_abierta.py::"
    "test_b857_el_segundo_desfase_sobre_el_logo_ya_desfasado_no_cae_al_kernel",        # 15,2 s de CPU con tope de 15
    "tests/test_todo_paralelo.py::test_paralelo_corre_dos_a_la_vez_y_arranca_por_la_mas_larga",
)


def correr(archivo):
    proceso = subprocess.Popen([sys.executable, "-m", "pytest", str(archivo), "-q", "-o", "faulthandler_timeout=300",
                                *(f"--deselect={t}" for t in SOLO_EN_LA_PC)],
                               start_new_session=True)     # en Linux, su propio grupo para matarlo entero
    try:
        return proceso.wait(TOPE)
    except subprocess.TimeoutExpired:
        if sys.platform == "win32":     # el árbol: también el trabajador
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(proceso.pid)], check=False)
        else:
            os.killpg(proceso.pid, signal.SIGKILL)
        proceso.wait()
        return "TRABADO"


def main():
    fallos = []
    if sys.argv[1].endswith(".py"):    # archivos sueltos: para repetir de a uno los que fallaron
        archivos = [Path(a) for a in sys.argv[1:]]
    else:
        archivos = sorted(Path("tests").glob("test_*.py"))[int(sys.argv[1])::TANDAS]
    for archivo in archivos:
        print(f"=== {archivo.name}", flush=True)
        salida = correr(archivo)
        if salida not in (0, 5):        # 5: todo el archivo se saltea (falta un módulo opcional)
            print(f"=== FALLA {archivo.name}: {salida}", flush=True)
            fallos.append(f"{archivo.name}: {salida}")
    print(f"=== Fallas: {fallos or 'ninguna'}", flush=True)
    return 1 if fallos else 0


if __name__ == "__main__":
    sys.exit(main())
