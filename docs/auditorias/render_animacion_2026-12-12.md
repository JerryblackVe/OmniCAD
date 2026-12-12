# Auditoría de render, animación, colores y texturas (P-399, 12/12/2026)
Método: ayuda de Fusion (`scripts/fusion_docs.py`: Render overview, In-canvas, Materials and appearances, Textures, Adjust texture mapping, Add a decal, Animation overview, Create an action, Override appearance) contra OmniCAD 12/12 (API en sesión sin ventana y ventana real con `scripts/prueba_ui` en modo minimizada; sin Fusion abierto ni mouse real). Capturas y scripts: `evidencias/p399/` (fuera de git).
## Anda (con evidencia)
| Área | Resultado |
|---|---|
| Render | `render_image` 1280×720: borrador 1,2 s, estándar 5,8–10 s; 1920×1080 final 37,8 s. Reflejos de suelo, sombras, entornos (Rubicon), fondo transparente y errores claros (sin cuerpos, entorno o aspecto que no existe, tamaño fuera de 16–4096, imagen dañada). |
| Aspectos | 64 en biblioteca; asignar, crear con base, vidrio translúcido, cromo, madera con veta 3D (se ven los anillos en la cara de testa). |
| Calcomanía | `set_decal` plana sobre `>Z` con opacidad 50 %: se ve en el render y deja ver la veta. |
| Guion | Crear, transformar, visibilidad con desvanecido, cámara, anotación, explosión automática; `get_animation_frame`; GIF de 41 cuadros en 5 s. |
| Guardar y abrir | `.omnicad` con aspecto propio (relieve incluido), calcomanía y guion: vuelve igual y renderiza. |
| Ventana | RENDERIZAR y ANIMACIÓN abren sin errores de slots; cinta y línea de tiempo completas (B-240 no se reproduce). |
## Falla o falta → filas
| Hallazgo | Fila |
|---|---|
| El relieve y el corte del aspecto no se dibujan ni en el render ni en el visor | B-1183 |
| Sin mapa de color por imagen ni Controles de mapeo (caja, cilindro, esfera, plano) | P-482 |
| Cámara automática sin margen y solo con la pose inicial | P-483 |
| Inicio o duración negativos corregidos sin aviso | P-484 |
| Biblioteca chica (64) | P-485 |
| HDRI, giratoria, MP4, aspecto y trayectorias en animación | ya estaban: KS2, KS8, B6/P-27-15, ANI-3 |
## No probado (dicho con claridad)
Calcomanía en cara curva (`set_decal` pide un selector de una cara; mi intento con «cylinder» fue un selector inválido), render en la ventana a 100 % con Aspecto abierto, y velocidad del render en el visor. Sigue en la fila P-399.
