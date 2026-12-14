# Mapa de limitaciones del SDK de plugins (SDK 1.60, actualizado 2026-12-14; origen 2026-12-13)

Origen: idea 9 de `docs/seguimiento/ideas_gerardo.md` («el SDK debe poder crear múltiples plugins sin chocar con una limitación cada vez»). Revisión de solo lectura de 12 tipos de plugin contra el código (sin correr la app ni tests). Esfuerzos estimados, sin medir. «NO VERIFICADO» = no se pudo comprobar en el código.
Los IDs P-499 a P-503 son filas ya anotadas en `docs/seguimiento/`; mirar allí su estado real.

## Qué se mantiene
Declarativo y sin Qt (`SDK_3.0_plan.md`), tope de 5 campos visibles, «un solo deshacer». Cada cosa declarada sale sola en MCP y CLI.

## Qué se rompe: el ciclo interactivo
Hoy el plugin declara y espera. Los eventos miran pero no actúan (B5), el panel es una foto (B1), las listas son fijas (B3). Segunda grieta (B2): o es reeditable o usa todo, nunca las dos.

## (a) Ya existe, pero escondido o sin documentar (esfuerzo S)
- 503 herramientas por `sdk.llamar` sin índice por tipo de plugin (el README nombra unas 15).
- Chaflán, empalme, vaciado, solevación y barrido vía `Compuesta` (P-501).
- `sesion.avisar` (`api/sesion.py:67`), 0 menciones en el README.
- `AsaPropia` y `Triada` fuera de la tabla de asas; `sdk.llamar` dentro de `ejecutar` es regla de doc sin guardia (P-503).
- OCP directo: el plugin corre en proceso y recibe formas OCC, pero el README solo garantiza `omnicad.sdk`; falta decidirlo y escribirlo.
- Lotes entre documentos desde una `herramienta` por CLI (NO VERIFICADO en ejecución).

## (b) Paredes reales (descriptores de datos, sin Qt)
| # | Capacidad | Tipos que desbloquea | Esf. | Prioridad |
|---|---|---|---|---|
| B1 | Panel vivo: refresco, clic en fila, botones que llaman acciones | 6 | M | Alta |
| B2 | Paso reeditable que use bocetos y cualquier herramienta, más `geo` amplia (P-501) | 5 | L | Alta |
| B3 | Opciones dinámicas, lista o celdas, mosaico con miniatura (P-500, P-502) | 5 | M | Alta |
| B5 | Canal evento → tarjeta y documento, con sesión pública (P-499) | 4 | M | Alta |
| B4 | Trabajo largo de plugin Python con avance y cancelar | 5 | M | Media |
| B6 | Campo carpeta, varios archivos, recorrer documentos desde un botón | 3 | S-M | Media |
| B7 | Eventos: arranque, temporizador, exportado, recálculo terminado, antes de guardar | 3 | S | Media |
| B8 | Preguntar y confirmar (sí/no, elegir) | 3 | S | Media |
| B9 | Encadenar tarjetas o pasos de asistente | ✔ hecha (P-510, SDK 1.55) · 2 | M | Media |
| B10 | Importar con nombres, colores y árbol; exportar con opciones | ✔ hecha (P-511, SDK 1.57) · 2 | M | Baja |
| B11 | Preferencias: secreto, lista, carpeta | ✔ hecha (P-512, SDK 1.54) · 2 | S | Baja |
| B12 | Clic derecho en timeline, navegador, boceto y fondo | 2 | S | Baja |
| B13 | Estilo visual propio con nombre (verificado 14/12: cambiar estilo y render ya se puede con `sdk.llamar`) | ✔ hecha (P-514, SDK 1.60) · 1 | L | Baja |

## (c) Topes numéricos
Subir: 200 dibujos y 8 controles flotantes (`sdk_vista.py:13,15`); tabla 8×200, gráfico de 100 valores y 2 tipos, barra de 8 botones (`sdk_interfaz.py:10-17`). Subir los 15 campos solo junto con páginas (B9). No subir los 5 visibles (regla de UX). Dejar texto de 1000, 20 capas y datos de 1 MiB.

## Paridad con la app
- Herramientas: 503 fuera de transacción; 494 dentro de una acción (9 vetadas, `sdk_acciones.py:7-8`); desde eventos, ninguna (sin sesión).
- Eventos: 20 (`sdk.py:72-77`). Faltan arranque y cierre, antes-de, exportar, recálculo, temporizador.
- Paneles: 1 tipo, de solo lectura; 0 paneles fijos de la app extensibles.
- Cinta: 50 de 60 secciones; pestaña propia: 0.
- Menús contextuales: 5 contextos de la vista; faltan timeline, navegador, boceto y fondo.
- Preferencias: propias de 4 tipos más secreto, lista y carpeta (SDK 1.54, P-512); sin página propia.
- Guardado: JSON de 1 MiB por documento o cuerpo; sin datos por cara, arista o paso.

## Orden recomendado
1. Doc del grupo (a) como recetario por tipo de plugin (S, alivia ya).
2. B1 + B5 como un solo mecanismo (sesión pública para eventos y panel con acciones): toca 7 de 12 tipos.
3. B3.
4. B2 (L): esperar el resultado de P-498.
