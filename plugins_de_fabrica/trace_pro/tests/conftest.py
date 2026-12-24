"""El motor, cargado sin pasar por el __init__ del plugin (ver `_cargar.py`)."""
import pytest
from _cargar import cargar_motor

motor = cargar_motor()


@pytest.fixture()
def m():
    return motor
