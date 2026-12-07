# P-268 — avance del formato nativo (no integrar aún)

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
- Acotar también la lectura del directorio central ZIP antes de que ZipFile
  reserve memoria; probar archivos truncados, enlaces, duplicados y límites.
- Definir punto de entrada Python, versiones y extracción verificada en
  staging privado, con publicación atómica, recuperación y exclusión entre
  procesos. No volver a abrir una ruta mutable después de validarla.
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
