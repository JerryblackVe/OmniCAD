# P-268 — avance del formato nativo (no integrar aún)

> Reemplazado por [P-268_plan.md](P-268_plan.md): el esquema de 7 claves de abajo es el provisional; el manifiesto `format: 1` completo está en el plan y en `sdk_paquetes_nativos.py`.

Base: ed90dfc5e0aca59b1353fb9b54ebc4ac9479c38a.

El módulo sdk_paquetes_nativos.py valida el inventario de un ZIP sin instalar,
extraer ni importar código. El esquema provisional contiene format (1), id,
version (tres números), platform (win-amd64), permissions (lista de motores,
solidos, mallas, aplicar_resultados), files (ruta a SHA-256 en hexadecimal
minúsculo, incluye todos los archivos salvo manifest.json) y engines (ID a
ruta engines/*.exe incluida en files). No hay entradas de directorio explícitas.
Se rechazan alias por mayúsculas, dispositivos, rutas relativas ascendentes,
enlaces y colisiones entre archivos y directorios. Las rutas se restringen a
ASCII portable. Los hashes no autentican al proveedor.

Prueba aislada real (Python 3.13.5 en Linux, no el venv de OmniCAD):
19 passed, 69 warnings in 0.15s. Las advertencias son por PurePath.is_reserved
(deprecado en 3.13, disponible en 3.12). py_compile sin errores.
ruff no ejecutado: No module named ruff.
No se pudo clonar: Could not resolve host: github.com.
No hay PySide6 ni Windows. Los archivos de prueba EXE y DLL contienen datos
sintéticos: no son binarios ejecutables.

Pendiente antes de habilitar el formato:
- Completar pruebas de ZIP con enlaces, duplicados y cabeceras ZIP64 falsas.
- Definir punto de entrada Python y extracción verificada en staging privado,
  recuperación tras caída y autorización vinculada al contenido. Coordinar
  el cerrojo con el gestor .whl.
- Integrar descubrimiento, instalador y diálogo de autorización local del
  SDK sin alterar el funcionamiento de las ruedas existentes. Los permisos
  deben vincularse a la versión e identidad del contenido.
- Ejecutar los motores fuera del proceso CAD: usar Windows Job Objects sin
  permitir escape del árbol, asignación antes de reanudar el proceso, límites
  efectivos, directorio de trabajo controlado y protección del disco.
  Un Job Object no es aislamiento de archivos ni de red; definir y probar
  el modelo de confianza y el aislamiento antes de habilitar.
- Contrato de tareas persistente común para UI, asistente, MCP y CLI; progreso,
  cancelación, recuperación, exportación autorizada de geometría y aplicación
  transaccional validada de resultados.
- Ejemplo EXE/DLL real reproducible, prueba Windows x64 desconectada,
  actualización fallida, compatibilidad .whl, tests afectados, ruff,
  documentación definitiva, catálogo MCP/CLI y checklist UX.

El registro P-268 está en la PC del coordinador, todavía no en la base remota.
No se cierra ni se modifica ninguna fila ajena. Este avance no es SDK 2.0
operativo y no modifica interfaces existentes.

## Segunda vuelta — almacenamiento inerte

sdk_almacen_nativo.guardar copia por bloques a un temporal del directorio
privado, calcula el SHA-256 del paquete y valida la copia antes de publicarla.
El alta usa enlace duro sin reemplazo; la actualización usa os.replace.
Una actualización fallida conserva el archivo anterior. No toca las
preferencias ni autoriza o importa código. El cerrojo del SO excluye
publicaciones simultáneas de este módulo; falta unificarlo con el SDK.
Una caída puede dejar un temporal huérfano: falta su recuperación.
No se conecta a la interfaz ni se ejecutan motores.

El formato provisional limita el directorio central antes de abrir ZipFile,
admite ZIP de un disco sin comentario global ni directorio ZIP64, y solo
compresión almacenada o deflate. No es todavía un formato definitivo.
El tope del directorio es 16 MiB; no equivale al tamaño del paquete.

Verificación aislada en Linux, Python 3.13.5: 33 passed, 100 warnings in 0.17s.
Incluye los 19 tests originales sin cambios y 14 nuevos. py_compile limpio.
Advertencias de is_reserved en 3.13; ruff no disponible. No se ejecutaron
tests_afectados, GUI, Windows, ni el entorno completo. Los datos EXE/DLL
son sintéticos. Se revisaron actualización fallida, conflictos de ID,
bloqueo concurrente, compresión, cabecera truncada y límites. No integrar aún.
El registro P-268 sigue ausente en la rama remota; el coordinador debe
reconciliar su fila local. No se edita otra fila.

## Tercera vuelta — preparación temporal y enlace de identidad

(Etapa 1 de Claude: este módulo se reemplazó por `sdk_gestor_nativo`, que extrae una sola vez por versión en
`<datos>/plugins_nativos/<id>/<sha16>/` y guarda la concesión; lo de abajo queda como historia.)

sdk_preparacion_nativa.identidad devuelve ID, versión, plataforma, SHA-256
del paquete y permisos declarados (todos juntos, ordenados). preparar
exige una concesión exactamente igual, que deberá proporcionar el futuro
gestor local de confianza, y un permiso declarado. La concesión no puede
ser un parámetro de una herramienta del agente. Cambiar cualquier byte
del paquete invalida la concesión, aunque no cambie la versión.

Se copia por bloques a un directorio temporal que el gestor debe controlar,
se verifica el ZIP copiado, se compara la identidad y se extraen solo los
archivos inventariados, comprobando de nuevo los hashes. No se vuelve a
leer la ruta original después de validar. Se limpia el directorio temporal
al salir del contexto, también ante excepciones. No hay ejecución, carga
de DLL, importación de código ni concesión de permisos en este módulo.
No se ha implementado persistencia ni revocación local, ACL de Windows,
recuperación tras caída, protección frente a procesos del mismo usuario
ni aislamiento de motores. La copia y la extracción pueden coexistir en
disco; el límite del ZIP y el del contenido no son una cuota del SO.

Verificación de los 12 tests nuevos, módulo del lector idéntico al remoto
(b982b4a69ff5ac4b5c566f5a1b00cbed6375127e), Python 3.13.5 Linux:
12 passed, 154 warnings in 0.08s.
py_compile sin errores; ruff: No module named ruff.
No se volvieron a ejecutar los 33 tests anteriores, ni tests_afectados,
Windows, UI, MCP/CLI o motores reales. Las advertencias son de is_reserved
en Python 3.13. Pendiente del gestor local y del ejecutor nativo; no integrar.
