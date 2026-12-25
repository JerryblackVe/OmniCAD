# motor_nativo: ejemplo de plugin nativo para OmniCAD

Un motor para Windows y Linux escrito en Rust, sin dependencias: `motor` carga su propia biblioteca (`calculo.dll` en
Windows, `libcalculo.so` en Linux) por ruta completa, lee un recurso (`resources/aviso.txt`) y la configuración del
plugin (`config.json`), y escala una malla STL binaria.
Guía de plugins nativos: [docs/plugins/README.md](../../../../docs/plugins/README.md) › «Plugins nativos».

## Compilar (sin red)

En Windows hace falta Rust con el destino `x86_64-pc-windows-msvc` y las herramientas de compilación de Visual C++;
en Linux, Rust con `x86_64-unknown-linux-gnu` y un enlazador de C (`cc`). Se compila en la plataforma de destino.

```
cargo build --release --offline
python empaquetar.py
```

Deja `target/motor_nativo.omplugin`, de la plataforma donde se compiló (`win-amd64` o `linux-x64`). En Windows el CRT
va dentro del EXE y de la DLL (`.cargo/config.toml`), así que corre en una PC limpia sin instalar nada: solo importa
DLL de Windows (`KERNEL32`, `ntdll`). En Linux usa la `libc` del sistema (glibc).

## Instalar y probar

En OmniCAD: Archivo › Administrar plugins › Instalar plugin…, elegí el `.omplugin` y autorizalo. La tarea «Escalar malla»
recibe una copia de la malla y su `escala` (0,01 a 100).

A mano, sin OmniCAD: `target/release/motor entrada.stl salida.stl 2` (`motor.exe` en Windows; desde una carpeta con
`config.json` si querés `"centrar": true`; el recurso se busca en `../resources/` respecto del motor, como queda
instalado).


El empaquetador genera formato 5 sin firma por defecto y lo avisa. La tarea «Unir mallas» recibe A y B y devuelve union (concatenación de
triángulos, no unión booleana) y solo_a (copia). Desde la CLI, con el plugin autorizado:

```
omnicad plugin-task motor_nativo unir_mallas --doc pieza.omnicad --input a=c1 --input b=c2 --apply union
```

Para probar la compatibilidad con el formato 1, desde la carpeta del ejemplo:

```
python -c "from empaquetar import empaquetar; print(empaquetar(formato=1))"
```


También incluye estadísticas por columna numérica (mínimo, máximo y promedio) y una tabla normalizada a 0..1
(columnas constantes a 0, columnas no numéricas conservadas), más escalado de parámetros existentes.

```
omnicad plugin-task motor_nativo estadisticas --input tabla=@t.csv --export resumen=r.json
omnicad plugin-task motor_nativo escalar_parametros factor=2 --doc pieza.omnicad --input caso=@parametros --apply nuevos
cargo test --offline
```

Para generar un paquete solo geométrico de formato 2, usá empaquetar(formato=2).


El formato 4 también ofrece `campo_altura` (STL → VTK y VTU, altura por punto
y área por triángulo) y `espiral` (G-code de un vaso por capas, 72 segmentos
por capa, 0,05 mm de extrusión por mm de cuerda). La última capa se limita
a la altura pedida; máximo 20.000 capas. No envía G-code a una impresora.

```
omnicad plugin-task motor_nativo espiral radio=20 altura=10 capa=0.2 --export trayectoria=t.gcode
omnicad plugin-task motor_nativo campo_altura --doc pieza.omnicad --input pieza=c1 --read campo --field altura --offset 30 --limit 100
```

Para conservar solo las tareas anteriores, empaquetar(formato=3).


El formato 5 declara una autoprueba: carga la biblioteca local, comprueba la
versión y escala [1,2,3] por 2. El resultado esperado es [2,4,6].
Después de autorizar el plugin se comprueba desde Archivo › Administrar plugins o
`omnicad plugin-diagnose motor_nativo --engine motor`.
Para generar sin autoprueba, empaquetar(formato=4).


## Firmar como publicador (P-269)

Con el motor ya compilado, usá una clave privada P-256 PEM existente, local,
sin cifrar para este ejemplo, en una carpeta protegida **fuera del repositorio**.
No guardes ni compartas esa clave en el paquete, Git, el chat ni el proyecto.
El script solo requiere cryptography si se pide firma; si no está instalado,
falla explícitamente, sin crear un paquete firmado.

```
python empaquetar.py --clave /ruta/privada/clave.pem --publicador "Nombre declarado"
```

Genera formato 6. Compará la huella pública del publicador por un canal independiente
antes de autorizar en OmniCAD. La firma válida no acredita el nombre declarado.
El ejemplo no genera claves, no las almacena y no publica nada por red.
El empaquetado anterior conserva su uso sin argumentos.

## Archivos

| Archivo | Qué es |
|---|---|
| `src/main.rs` | El motor: argumentos, carga de la biblioteca (Windows o Linux), recurso, configuración, progreso y STL |
| `src/ciencia.rs` | VTK, VTU y G-code de ejemplo |
| `src/datos.rs` | Estadísticas de CSV y escalado de la instantánea JSON de parámetros |
| `src/lib.rs` | La biblioteca: solo funciones con tipos de C (`escalar`, `version_calculo`) |
| `empaquetar.py` | Arma el `.omplugin` de la plataforma donde se compiló, con su `manifest.json` (hashes, tarea, límites, licencia) |
| `LICENSE` | MIT; va en el paquete como aviso de licencia |


### Prueba de aislamiento (P-271)

En formatos 3 y 4, la tarea `aislamiento` genera el informe JSON. En Linux
intenta abrir /etc/passwd, crear sockets IPv4, IPv6 y Unix, leer su recurso
y abrirlo para escribir (sin modificarlo); solo escribe el informe en el trabajo.
Las pruebas del anfitrión también usan un archivo ajeno sintético. El resultado
no sustituye la prueba del lanzador de confianza. En Windows corre con el Job Object
y, si una PC no puede aislar, el aviso de que no hay aislamiento de red ni de archivos. Esta tarea es de Linux;
el aislamiento de Windows (P-290) se prueba en `clon/tests/test_sdk_contenedor_windows.py` con un CPython incluido. No requiere crates adicionales.

```
omnicad plugin-isolation --json
omnicad plugin-task motor_nativo aislamiento --read informe
```

## Recuperar un trabajo (P-279)

Con el motor de ejemplo instalado y autorizado:
```
omnicad plugin-task motor_nativo estadisticas --input tabla=@t.csv --export resumen=r.json --json
omnicad plugin-jobs --json
omnicad call get_plugin_task_result job=<job> output=normalizada export_path=recuperada.csv
omnicad plugin-retry <job> --json
```
Usá el ID real devuelto en el primer comando. Cada comando abre otro proceso; el resultado
y las entradas originales quedan en disco. La repetición crea otro ID y no aplica cambios.

## Visualizar los resultados científicos (P-283)

Después de ejecutar `campo_altura` o `estadisticas` y exportar sus resultados VTK/VTU o CSV,
abrí Más opciones y pulsá Ver gráfico, o usá los archivos exportados:

```sh
omnicad plugin-plot altura.vtk --field altura --svg altura.svg
omnicad plugin-plot normalizada.csv --x-column 0 --y-column 1 --svg normalizada.svg
```

El SVG es una vista acotada, no una malla ni el conjunto de datos completo. No sobrescribe otro archivo.
