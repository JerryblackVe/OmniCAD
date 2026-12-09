# Motor Python externo (P-277)

Este ejemplo NO descarga CPython ni lo toma de PATH al ejecutar. El autor aporta
un CPython x86-64 relocatable ya preparado y sus avisos de licencia completos.
No se incluyen binarios en Git.

Windows: distribución embebible CPython, con python.exe, DLL, ZIP de biblioteca
estándar y pythonXY._pth (ZIP y punto, sin import site). Linux: distribución
relocatable con bin/python3 regular y lib/python3.X, encodings, bibliotecas
dinámicas compatibles con el ABI permitido en P-271; sin enlaces simbólicos ni
pyvenv.cfg. No basta con copiar un venv. No usar rutas absolutas de compilación.
El autor debe incluir todas las licencias de los componentes que distribuya.

En la PC de desarrollo:

    python empaquetar.py RUNTIME LICENSE.txt python_externo.omplugin --platform win-amd64 --version 3.13.5 --clave CLAVE_P256.pem --publicador "Tu nombre"

En Linux, cambiar --platform a linux-x64 y usar el runtime Linux correspondiente.
La versión indicada debe coincidir EXACTAMENTE con la del runtime.

    omnicad call check_plugin_package path=python_externo.omplugin --json
    omnicad call install_native_plugin path=python_externo.omplugin --json

Autorizar manualmente en Archivo › Plugins. Luego:

    omnicad plugin-python python_externo --json
    omnicad call diagnose_native_plugin plugin=python_externo --json
    omnicad plugin-task python_externo cuadrado numero=7 --read resultado --json

Resultado esperado: cuadrado 49 y la versión incluida. No se modifica el
documento. La autoprueba usa el mismo intérprete e importa propio.py.

En Linux requiere P-271 disponible; no hay reserva directa. Windows todavía
avisa que no hay aislamiento de red ni archivos (P-290), pero sí Job Object.
