# Motor Python externo (P-277)

Este ejemplo NO descarga CPython ni lo toma de PATH al ejecutar. El autor aporta
un CPython x86-64 relocatable ya preparado y sus avisos de licencia completos.
No se incluyen binarios en Git.

Windows: distribución embebible CPython, con python.exe, DLL, ZIP de biblioteca
estándar y pythonXY._pth (ZIP y punto, sin import site). Linux: distribución
relocatable con bin/python3 regular y lib/python3.X, encodings, bibliotecas
dinámicas compatibles con el ABI permitido en P-271; sin enlaces simbólicos ni
pyvenv.cfg. Si el runtime de Linux trae enlaces (python-build-standalone), copialo
con `cp -rL python python_plano` y usá la copia; `share/terminfo` queda fuera del
paquete. No basta con copiar un venv. No usar rutas absolutas de compilación.
El autor debe incluir todas las licencias de los componentes que distribuya.

En la PC de desarrollo:

    python empaquetar.py RUNTIME LICENSE.txt python_externo.omplugin --platform win-amd64 --version 3.13.5 --clave CLAVE_P256.pem --publicador "Tu nombre"

En Linux, cambiar --platform a linux-x64 y usar el runtime Linux correspondiente.
La versión indicada debe coincidir EXACTAMENTE con la del runtime.

    omnicad call check_plugin_package path=python_externo.omplugin --json
    omnicad call install_native_plugin path=python_externo.omplugin sha256=<el de check_plugin_package> --json

Autorizar manualmente en Archivo › Administrar plugins. Luego:

    omnicad plugin-python python_externo --json
    omnicad call diagnose_native_plugin plugin=python_externo --json
    omnicad plugin-task python_externo cuadrado numero=7 --read resultado --json

Resultado esperado: cuadrado 49 y la versión incluida. No se modifica el
documento. La autoprueba usa el mismo intérprete e importa propio.py.

En Linux requiere P-271 disponible; no hay reserva directa. En Windows corre en el
AppContainer de P-290 (sin red ni archivos de la persona), dentro del Job Object.

## Ejemplo científico (P-278, formato 9)

Prepará offline una carpeta DEPS que contenga NumPy compatible con el
intérprete incluido (por ejemplo numpy/, numpy.libs/ y sus metadatos en
Linux). Incluí los avisos de licencia completos de NumPy y de las bibliotecas
que redistribuís. No usar el site-packages de OmniCAD en producción. Si tu
distribución requiere rutas de DLL/SO adicionales, declará cada directorio
relativo a DEPS mediante --biblioteca; en Linux una wheel puede usar numpy.libs.
En Windows el nombre depende de cómo fue preparada la distribución.

    python empaquetar.py RUNTIME LICENSE.txt ciencia_externa.omplugin --platform linux-x64 --version 3.13.5 --dependencias DEPS --licencia-numpy NUMPY_LICENSE.txt --biblioteca numpy.libs --clave CLAVE_P256.pem --publicador "Tu nombre"

El empaquetador de ejemplo no descarga ni instala nada. Al usar ZIP_STORED
el contenido debe quedar por debajo de 8 GiB incluyendo encabezados;
el lector de formato 9 acepta hasta 16 GiB extraídos con compresión acotada.

    omnicad call check_plugin_package path=ciencia_externa.omplugin --json
    omnicad call install_native_plugin path=ciencia_externa.omplugin sha256=<el de check_plugin_package> --json

Autorizar manualmente en Archivo › Administrar plugins, y luego:

    omnicad plugin-dependencies ciencia_externa --json
    omnicad call diagnose_native_plugin plugin=ciencia_externa --json
    omnicad plugin-task ciencia_externa suma --read resultado --json

Resultado esperado: suma 14 y versión de NumPy. La autoprueba importa NumPy,
ejecuta el cálculo bajo los mismos controles y limita hilos de BLAS para no
agotar los 256 MiB de P-276. El autor debe verificar dependencias transitivas
y el ABI del runtime en cada plataforma. Si se redistribuyen más componentes,
agregar sus licencias al manifiesto.
