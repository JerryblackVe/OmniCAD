# Secciones: qué sesión toma qué

Única tabla de reparto (Gerardo, 2026-12-22: una sesión por sección, sin mezclar, y el chat maestro administra). Lo que hace cada una **ahora** está en [ahora.md](ahora.md).

| Sección | Sesión | Toma | A la vez |
|---|---|---|---|
| Boceto | BOCETO BUGS VPS y sus carriles | Boceto 2D y 3D, texto, cotas, restricciones y solver | 2 |
| Sólido | OmniCAD · Sólido | Crear y Modificar de Sólido | 1 |
| Velocidad | OmniCAD · Velocidad y pruebas | Lentitud, trabas, caídas de la app y tests | 1 |
| Archivos | OmniCAD · Ventana y archivos | Abrir y exportar, cinta, navegador, visor, preferencias | 1 |
| Superficie | OmniCAD · Superficie | Crear y Modificar de Superficie | espera lugar |
| Construir | OmniCAD · Construir y ensamblar | Construir, Inspeccionar y Ensamblar | espera lugar |
| SDK | OmniCAD · Sistema de plugins | El sistema de plugins de la app | espera lugar |
| Auditoría | OmniCAD · Auditor | Prueba una sección por vez como usuario; no arregla | 1 |

## Reglas
- **Tope: 5 sesiones de ejecución a la vez.** Cuando una sección se queda sin bugs graves, su lugar pasa a la siguiente que espera.
- La sección es **donde el usuario ve la falla**, no el archivo que se toca.
- Lo que una sesión encuentra de otra sección se anota y no se arregla ahí.
- Si dos secciones necesitan el mismo archivo, el chat maestro dice cuál va primero.
- Las sesiones no cambian de nombre ni de tema: al cerrar un ítem se vacían y siguen en lo suyo.
- **Plugins:** van aparte, una sesión por plugin (`PLUGIN · <nombre>`), que toca solo la carpeta de su plugin. Si necesita un cambio en la app, se lo pide al chat maestro. No cuentan en el tope mientras no corran tests en el servidor.
