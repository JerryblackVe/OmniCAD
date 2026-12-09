"""P-284: selección opcional de CUDA antes de lanzar una tarea nativa."""
import os
import subprocess
import sys
from pathlib import Path

AVISO_CPU = "Sin GPU CUDA: usando CPU."
AVISO_GPU = "GPU CUDA seleccionada."
MARCADOR = "device"


def validar_recurso(tarea, permisos, formato, marcadores):
    """Comprueba el recurso y su marcador reservado sin consultar el equipo."""
    if "gpu" not in tarea:
        return
    if formato < 7 or tarea["gpu"] != "cuda" or "gpu" not in permisos:
        raise ValueError("Recurso GPU inválido o sin permiso")
    if MARCADOR in marcadores or "{device}" not in tarea["command"]:
        raise ValueError("GPU requiere el marcador reservado {device}")
    marcadores.add(MARCADOR)


def _rutas():
    if sys.platform == "win32":
        raiz = Path(os.environ.get("SystemRoot", r"C:\Windows"))
        programas = Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
        return (raiz / "System32/nvidia-smi.exe", programas / "NVIDIA Corporation/NVSMI/nvidia-smi.exe")
    if sys.platform == "linux":
        return (Path("/usr/bin/nvidia-smi"), Path("/usr/lib/wsl/lib/nvidia-smi"))
    return ()


def cuda_disponible():
    """Detecta un candidato NVIDIA, no certifica las bibliotecas del motor."""
    try:
        ejecutable = next((ruta for ruta in _rutas() if ruta.is_absolute() and ruta.is_file()), None)
        if ejecutable is None:
            return False
        # No buscar bibliotecas ni ejecutables en la carpeta del plugin o en el PATH del usuario.
        entorno = {"LANG": "C", "PATH": str(ejecutable.parent)}
        if sys.platform == "win32":
            raiz = os.environ.get("SystemRoot", r"C:\Windows")
            entorno.update(SystemRoot=raiz, PATH=str(Path(raiz) / "System32"))
        elif ejecutable.parent == Path("/usr/lib/wsl/lib"):
            entorno["LD_LIBRARY_PATH"] = str(ejecutable.parent)
        resultado = subprocess.run(
            [str(ejecutable), "--query-gpu=compute_mode", "--format=csv,noheader,nounits"],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            timeout=2, check=False, shell=False, cwd=ejecutable.parent, env=entorno,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        modos = resultado.stdout.decode("ascii", "replace").splitlines()
        return resultado.returncode == 0 and any(
            modo.strip().lower().replace(" ", "_") in {"default", "exclusive_process", "exclusive_thread"}
            for modo in modos)
    except (OSError, subprocess.SubprocessError):
        return False


def elegir_dispositivo(tarea):
    """Devuelve (dispositivo, aviso); las tareas antiguas no hacen detección."""
    if "gpu" not in tarea:
        return None, ""
    if tarea["gpu"] != "cuda":
        raise ValueError("Recurso GPU desconocido")
    return ("cuda", AVISO_GPU) if cuda_disponible() else ("cpu", AVISO_CPU)


def datos_dispositivo(ejecucion):
    """Campos comunes a estado, resultado y diagnóstico; no altera tareas antiguas."""
    dispositivo = getattr(ejecucion, "dispositivo", None)
    if dispositivo is None:
        return {}
    return {"device": dispositivo, "device_message": ejecucion.aviso_dispositivo}
