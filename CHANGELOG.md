# Changelog

Cambios destacados de cada versión publicada de OmniCAD, en español. Formato basado en
[Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/).

Es la única fuente de las novedades: la Release de GitHub copia la sección de su versión. Cómo se
llena: AGENTS.md › «Novedades»; cómo se publica: [instalador/README.md](instalador/README.md).

## [No publicada]

### Agregado
- **Mover fácil:** mové una pieza arrastrándola, o tocá un lado, un borde, una esquina o un agujero para correrla o girarla desde ahí: antes de arrastrar se ve el punto, el eje y el disco, ese punto no se mueve y la pieza no sube ni baja sola (si pasa la cama o queda en el aire, avisa y tiene «Apoyar»). «Llevar a…» la pega a otra, Ctrl+Z vuelve un paso y las piezas de un conjunto se mueven juntas (otro toque, solo una). Esc dentro de la medida no cancela nada, y esquina con esquina solo traslada. La tarjeta no tapa la pieza que movés, Supr no pierde lo movido, «Dar vuelta» mantiene las esquinas juntas un valor que no sirve marca su campo y al girar el eje queda quieto, también en piezas desparejas. «Girar 90°» sin nada tocado gira sobre la cama y, como «Dar vuelta», respeta «Frenar al tocar» apagado; un giro se muestra con ángulos simples, el número junto al arco no pasa de una vuelta, la línea del imán no queda pegada y Supr abre «Suprimir» también en proyectos grandes. «Frenar al tocar» queda como lo dejaste y, después de «Llevar a…», el número que escribís gira la pieza sobre la unión.
- **Cortar y unir:** si la pieza no tiene caras planas, como una esfera, salen botones para elegir el corte: de arriba, de frente o de costado.
- **Plugins con flechas:** si al cambiar un valor una flecha queda fuera de la pantalla, la vista se aleja sola hasta mostrarla.
- **Dividir cuerpo:** varios cortes en un solo paso, también con líneas o curvas de un boceto; dice cuántas piezas quedan y si entran en la impresora.
- **Avisos de impresión:** Vaciado avisa si la pared es muy fina y ofrece una que sale; Empalme avisa si el borde redondo apoya en la cama y ofrece un chaflán.
- **Render:** «Foto de la pieza» saca en un clic una imagen lista para publicar; un marco muestra qué va a entrar en la foto; hay vistas de frente, de arriba, de la derecha e isométrica, y se guarda también en JPG. Se puede sacar la imagen de solo los cuerpos elegidos, y la Configuración de escena deja lo principal a la vista y el resto en «Más opciones».
- **Render, filamentos:** tres aspectos para ver la pieza como sale de la impresora: PLA mate, PLA seda y PETG translúcido.
- **Render sin placa de video:** la Configuración de escena muestra una vista previa de cómo va a quedar.
- **Agentes de IA:** Patrones PRO tiene su propia herramienta; Revolución puede hacer paredes finas.
- **Exportar 3MF:** el archivo lleva una imagen chica de la pieza, para reconocerlo sin abrirlo.
- **Rosca:** la tarjeta dice para qué tornillo o tuerca es y avisa si en ese agujero el tornillo de la misma medida no agarra, con el agujero que hace falta.
- **Agentes de IA:** `omnicad setup` también conecta Codex.
- **Agentes de IA, avance:** al exportar una animación o hacer un estudio de movimiento, el agente ve cuánto falta, también con la ventana abierta.
- **Bobina:** el centro puede usar parámetros y expresiones.
- **Agentes de IA:** el vaciado toma varios cuerpos en un solo paso, y en una animación se elige el punto por el que gira la pieza.
- **Vista previa 3D:** las piezas con uniones se arrastran y se mueven, con topes, «Probar» y «Volver»; el pedido para la IA dice en qué posición estaban.
- **Aviso de versión nueva:** OmniCAD avisa abajo a la izquierda cuando hay una versión nueva; en Windows la baja, la comprueba y la instala cuando vos quieras. Se apaga en Preferencias.

### Cambiado
- **Mover/copiar:** flechas más grandes, con un color por dirección y un solo número al arrastrar; avanza de a 1 mm y 15°, y las piezas frenan al tocarse. Con Ctrl se mueve fino y sin freno. En «Trasladar», el clic siguiente elige la dirección.
- **Navegador:** un segundo clic sobre una pieza ya no cambia su nombre sin querer; se cambia con doble clic, F2 o clic derecho.
- **Alinear:** arrima la pieza sin correrla al centro; «Centrar en la otra cara» está en «Más opciones».
- **Cortar y unir, tarjeta:** escribe el nombre de la unión y cuántos conectores van por parte; si elegís los puntos, esconde Cantidad y Separación.
- **Render:** los botones llevan su nombre, sus atajos se eligen en Preferencias y cada control explica qué hace; recuerda tamaño, calidad, motor y carpeta; Esc cierra la escena y un clic elige el entorno.
- **Acomodar para imprimir:** se ve dónde va cada pieza antes de aceptar; «Llenar la placa» mete más piezas redondas; los avisos dicen qué pieza no entra, por qué no entran más y cuándo se guardó.
- **Patrones PRO:** repetir agujeros y cortes es mucho más rápido (48 agujeros: de 6,2 a 0,6 s) y las flechas dejan medidas redondas.
- **Asistente:** la lista de modelos dice por qué algunos están en gris y qué hacer.
- **Rosca:** avisa si la cara elegida ya está roscada.
- **Rosca:** una rosca corta se calcula 10 veces más rápido (de 2,8 a 0,3 s) y la del cuello de un frasco de 95 mm baja de 18,5 a 1,5 s.
- **Empalme y chaflán:** volver a editar uno con cientos de bordes abre en la mitad de tiempo: de 0,32 a 0,16 s con 225 bordes.
- **Cortar y unir:** dice cómo apoyar cada parte para imprimirla sin soportes.
- **Listas de las tarjetas:** ocupan solo los renglones que necesitan.
- **Agentes de IA:** las tareas largas, como exportar un video, tienen hasta 10 minutos en OpenCode; el control para modelos chicos también mira que la pieza se parezca a lo pedido, que las uniones se muevan y que las piezas que se empujan se toquen de verdad, y al terminar muestra la pieza en el visor 3D. Al extruir, revolucionar, barrer o solevar se puede nombrar el cuerpo en la misma llamada.

### Corregido
- **Medidas:** el volumen, el área, el peso y el centro salen bien en piezas hechas con un contorno trazado o una curva muy ondulada; antes podían errar más de un 20 %.
- **Patrones PRO:** la Cantidad acepta parámetros y cuentas, como «n» o «2*3».
- **Trazador, imagen sin dibujo:** avisa antes de aceptar si la imagen parece puro ruido.
- **Extruir con pared fina:** ahora sale también en corazones, elipses y contornos trazados desde una imagen; por ejemplo, un cortador de galletas.
- **Trazador:** el boceto mide justo el ancho que pedís, también con curvas, y acepta «60 MM».
- **Anotaciones:** al volver a abrir Anotar podés deshacer lo último, y la separación acepta «2,5» o «1 cm».
- **Tarjetas:** con Tab se llega desde la vista hasta «Aceptar».
- **Patrones PRO:** un paso que creó varios cuerpos se repite cuerpo por cuerpo; «unir» junta las copias con la original; repetir un plano ya no deja una hoja al exportar; el aviso de copias que se tocan cuenta la original.
- **Plugins:** un aviso que impide aceptar se ve en rojo, y al elegir puntos con la vista previa a la vista ya no aparece «La pieza cambió».
- **Mover/copiar:** avisa el choque desde la primera vez que soltás una flecha; en pantallas chicas la tarjeta ya no sale cortada; «Apoyar en el plano» pide elegir la pieza en vez de guardar un paso vacío. Arrastrar una pieza con muchos agujeros o una malla grande ya no se traba; las flechas del teclado mueven todas las veces; toma la pieza de la cara o arista ya elegida; las caras y las curvas de boceto también se arrastran con flechas; lo enganchado a un punto queda justo ahí; aceptar sin mover nada no deja un paso vacío.
- **Bocetos:** «Mover/copiar» del menú del clic derecho ya no sale en gris.
- **Ventana chica:** al abrir «Más opciones» se ven sus campos sin tener que buscarlos y la tarjeta no tapa el cubo de vistas.
- **Avisos:** el aviso de la operación anterior se va al abrir otra herramienta.
- **Rosca y agujero roscado:** un agujero más hondo que la pieza ya sale roscado; «Clase» ofrece solo las que corresponden; solo se pueden elegir caras redondas, y las líneas de la rosca se ven enteras.
- **Asistente:** una falla pasajera de OpenCode ya no queda pegada hasta cerrar la app, los otros programas conectados a tu OpenCode o a tu Codex no se meten en el pedido, y el mensaje dice qué pasó.
- **Render:** la imagen respeta las piezas ocultas, el corte y la transparencia; la vista elegida se guarda; una imagen demasiado grande avisa el máximo; «Volver a renderizar» repite el motor y guarda una copia nueva.
- **Agentes de IA, render:** `omnicad render` usa la escena preparada en Render, y la imagen también puede ser JPG.
- **Conectar agentes (Linux y macOS):** al escribir la configuración de otro programa, un archivo privado sigue siendo privado.
- **Seleccionar con un recuadro:** si pedís solo bordes, caras o puntos, elige eso y no la pieza entera. Con cientos de bordes responde en 0,18 s en vez de 0,7.
- **Plugins (Linux):** un plugin que quedó sin cargar por haber tenido dos OmniCAD abiertos a la vez vuelve a cargar solo.
- **Agentes de IA:** si un dibujo no cierra, el error dice qué extremos quedaron separados y a qué distancia. El control para modelos chicos cuenta él mismo lo pedido y ya no aprueba una pieza a la que le falta algo que se pueda contar.
- **Revisión de impresión:** los filos y las crestas de rosca ya no aparecen como paredes de 0 mm.
- **Plugins:** un campo puede llamarse «nombre» y el paso se crea igual.
- **Ensamblar:** al mover una unión, las piezas de un grupo rígido ya no se quedan quietas según el orden en que se crearon.
- **Uniones:** una pieza agrupada y unida rígidamente a otra ya no se corre el doble al mover el mecanismo.
- **Cortar, unir e intersecar:** en cualquier herramienta ya no se pierde material en piezas con una falla de geometría.
- **Combinar y Dividir:** se pueden partir piezas vaciadas que antes daban error. Si la herramienta no cortó nada o se lleva toda la pieza, lo dice; la que no cortó no desaparece.
- **Vaciado:** ya sale cuando el espesor es justo la mitad de la pared entre un agujero y el borde, y los mensajes de error entran en un renglón y dicen qué hacer.
- **Empalme por regla en bordes curvos:** si el radio no entra, lo dice en pocos segundos en vez de cortar el cálculo.
- **Cortar y unir:** los conectores quedan centrados, buscan otro lugar o sentido si el primero no entra, y respetan la holgura pedida también con un cuerpo tuyo; los avisos dicen qué campo está mal. En piezas redondas andan la separación entre centros y los puntos en el medio; la pared de 1,2 mm alrededor de los conectores se cumple también en piezas inclinadas y curvas.
- **Acomodar para imprimir:** ya no falla con «Entre piezas» grande ni con muchas piezas distintas.
- **Deshacer:** un Aceptar que crea muchas copias se deshace con un solo Ctrl+Z y deja justo las que anunció.
- **Empalme por regla:** si el radio no entra en una arista, redondea las demás y dice dónde quedó sin redondear. Un caso difícil que tardaba 4,6 s baja a 2,5 s.
- **Ensambles:** Extruir, Combinar o Dividir una pieza que ya tiene una unión móvil acompaña a la pieza al moverla; antes le cambiaba la forma. Si no puede acompañar, el paso lo avisa. El patrón y la simetría de un corte o un agujero también se mueven y giran con ella. Y lo dibujado sobre una cara de una pieza que se mueve, o en un plano sacado de ella, gira y se corre con la pieza. El plano va con la pieza aunque lo hayas puesto antes de la unión.
- **Empalme:** redondear bordes curvos elegidos a mano ya no corta el cálculo: avisa que el radio no entra.
- **Trazador:** «Solo trazo» sale limpio cuando una diagonal toca otra figura.
- **Empalme y chaflán:** elegir la arista donde dos partes apenas se tocan da un mensaje en vez de cerrar el programa.
- **Patrones PRO:** tocar una copia la apaga o la prende; un clic elige la pieza entera; la curva de Trayectoria está a la vista; repite chaflanes y empalmes en la misma pieza; alrededor de un cilindro da la vuelta entera.

## [0.5.5] — 2027-01-01

### Agregado
- **Mirar la pieza sin tocarla:** al lado del cubo de vistas, «Ver adentro», «Separar» y «Solo esto». El corte de «Ver adentro» se corre con una flecha, una barra o escribiendo la medida, y «Invertir» muestra la otra mitad. La barra se esconde con su solapa «Explorar».
- **Asistente, elegir la IA:** con qué IA, qué modelo y cuánto piensa se eligen en la misma ventana. La primera vez, una tarjeta dice qué falta y cómo se instala.
- **Asistente, clave:** se pega ahí mismo y se guarda solo en el llavero del sistema.
- **Asistente, probar la conexión:** «Probar conexión» le hace un pedido corto al modelo elegido y dice si contesta.
- **Agentes de IA:** `omnicad setup` instala una ayuda para modelos chicos o gratis, con un control que dice PASS o FAIL antes de dar la pieza por lista.
- **Visor 3D:** la página que se exporta con un agente de IA o la línea de comandos muestra el color de cada pieza, corta para ver adentro, separa las piezas, anima cómo se arman y avisa qué revisar antes de imprimir. Al tocar un punto, lo copia para pedirle un cambio a tu IA.
- **Control final de la pieza:** los agentes de IA pueden revisar de una vez pasos, cuerpos, choques, medidas, paredes, cama y malla, sin cambiar el diseño.

### Cambiado
- **Calibrar lienzo:** un clic pone el primer punto y otro el segundo, con una marca fina, la medida sobre la línea y una lupa; con Mayús o «Línea recta» queda horizontal o vertical.
- **Barra de vista:** siete botones con nombre (Girar, Mover, Zoom, Ver todo, Aspecto, Rejilla y Más), con menús más cortos. Un cartel dice cómo usar cada herramienta y cómo salir, las teclas se pueden cambiar, y con la solapa «Vista» se esconde o se muestra.
- **Asistente, ventana:** se mueve desde su barra, se pega al costado o se suelta, y recuerda dónde quedó.
- **Asistente, plan:** la tarjeta «Aplicar» dice en castellano qué va a hacer y con qué medidas.
- **Tarjetas:** todas tienen las esquinas redondeadas.
- **Textos:** al crear un boceto el cartel dice «Elegí un plano o una cara».
- **Abrir diseños de una versión anterior:** se abren enseguida tal como se guardaron; OmniCAD avisa y los recalcula cuando los editás o con «Calcular todo».

### Corregido
- **Solevación con rieles:** un tubo guardado con la pared en cero ya no da error al abrirlo en algunas computadoras.
- **Patrones PRO:** arrastrar la flecha de Cantidad ya no rompe la tarjeta.
- **Cortar y unir:** en piezas que quedan en varios pedazos (una U cortada por las patas), cada pedazo lleva su unión y los conectores ya no se pisan con la pieza.
- **Patrones PRO:** «En cara» con Bordes «Dentro» o «Recortar» deja todas las copias que entran en la cara, en cualquier cara y lugar; antes las borraba. Un diseño guardado así suma, al recalcular, las copias que le faltaban.
- **Acomodar para imprimir:** volver a acomodar después de cambiar una medida o de mover una copia ya no multiplica las piezas; la copia que tocaste se queda donde está.
- **Mirar a:** el del clic derecho vuelve a andar, y las herramientas de vista funcionan en las cuatro vistas.
- **Asistente, gasto:** el tope por pedido corta también con modelos de precio desconocido.
- **Asistente, avisos:** los errores de cada IA salen siempre en castellano y con qué hacer. Si la IA no contesta, avisa al minuto.
- **Asistente con OpenCode:** los modelos gratis que OpenCode no deja usar desde OmniCAD aparecen en gris, y explica cómo conectar una cuenta.
- **Render:** Ctrl+Z después de cambiar la escena vuelve la escena y no toca la pieza; Brillo, Exposición y Rugosidad aceptan decimales.
- **Render, guardar:** si la imagen no se puede guardar, dice por qué y la deja en la Galería para guardarla desde ahí.
- **Empalme:** redondear los bordes de una pieza con tapas planas y contorno de curvas ya no falla con radios chicos.
- **Rosca:** Ctrl+Z dentro de la tarjeta deshace el arrastre del tamaño y Rehacer lo repone (Rehacer vale para las flechas de cualquier tarjeta).
- **Linux:** OmniCAD vuelve a abrir en las distribuciones más nuevas; antes el AppImage se cerraba al arrancar.
- **Chaflán:** ya sale en los bordes de piezas extruidas con curvas y arcos donde antes decía «distancia muy grande» con cualquier medida.
- **Empalme:** ya redondea bordes que terminan contra una pared dejando una cara finísima, donde antes decía que el radio no entraba.
- **Exportar para imprimir:** las piezas con bordes redondeados salen cerradas y sin triángulos vacíos, para que el laminador no las marque como abiertas.
- **Texto con marco:** al cambiar parámetros las letras quedan derechas y con el alto pedido.
- **Cortar:** si el corte no quita material porque va hacia afuera de la pieza, el paso lo avisa.
- **Referencias:** en diseños nuevos, un cambio chico de ángulo en un boceto ya no marca para revisar pasos que quedaron bien.
- **Parámetros en uso:** los que usa un empalme (también en sus radios por grupo) o los límites de una unión ya no se pueden borrar, ni siquiera con el paso suprimido, y al renombrarlos se actualizan.

## [0.5.1] — 2026-12-31

### Agregado
- **Rosca:** la rosca nueva nace con «Modelado» tildado, lista para imprimir, y las varillas largas y finas (M3 hasta 150 mm) ahora se modelan.
- **Rosca:** sin «Modelado», la pieza muestra la sombra de la rosca, en la previa y al aceptar; y con «Automático» la tarjeta dice qué tamaño eligió.
- **Rosca y Agujero:** la holgura de impresión se escribe en la tarjeta (hasta 5 mm) y dice cuánto recibe cada pieza.
- **Rosca:** una flecha en el borde estira el tamaño hacia afuera o hacia adentro, con el tamaño escrito al lado; tocarla sin moverla ya no cambia la rosca.
- **Desfasar roscas:** con Cara de desfase o Pulsar/tirar podés darle holgura a una rosca modelada (por ejemplo −0,5 mm): se rehace entera, con la medida exacta, en pocos segundos.

### Cambiado
- **Bocetos:** un boceto grande se redibuja más rápido usando la placa de video: con 400 curvas, de unos 70 a 41 ms (Windows). Si dibujás sin la placa, sigue como antes.

### Corregido
- **Rosca:** la holgura de impresión llega también a la punta del filete de la tuerca, y si la rosca cambia la medida de tu pieza la tarjeta te dice de cuánto a cuánto.
- **Pulsar/tirar y Desfase:** el clic sobre el filete de una rosca elige la cara y no el borde: ya se puede desfasar con el mouse.
- **Rosca:** con «Automático», un agujero y un eje que van juntos reciben la misma rosca y enroscan.
- **Combinar:** Cortar con «Dejar holgura» funciona sobre roscas modeladas: antes fallaba después de un minuto, ahora sale en unos 3 segundos y con la medida exacta.
- **Desfasar y Engrosar:** Desfasar y Pulsar/tirar ya no borran una rosca corta ni rellenan una ranura, y Engrosar ya no devuelve la pieza maciza sin avisar.
- **Solevación:** con línea central recta, el estrechamiento sale parejo hasta el perfil final, y tres perfiles iguales se crean sin «se autointerseca».
- **Solevación:** un diseño guardado con condición de borde ya no falla por «se autointersecta»: avisa.
- **Booleanas:** un cortar, unir o intersecar imposible ya no puede tardar minutos en avisarlo.
- **Plugins (Linux):** con varios OmniCAD abiertos a la vez, los pasos de plugin ya no fallan ni se pierden.
- **Vaciado:** con esquinas «Afilado», ahora avisa cuando un empalme deja la pared más fina que la pedida junto a la boca.
- **Análisis de sección:** si elegís cuerpos, se corta solo esos; si borrás lo que usaba, avisa y pide otro; el rayado se ve igual de separado en todas las piezas y con cualquier zoom.
- **Lienzo:** en un diseño vacío se muestran los tres planos, grandes y fáciles de elegir, y el color del plano ya no tapa la imagen.

## [0.5.0] — 2026-12-28

### Lo principal
- **Vaciado mucho más confiable:** salen muchas piezas que antes daban error y se corrigieron casos en que daba por buena una pieza casi maciza o mal vaciada.
- **Solevación más completa:** con rieles, cerrada, con línea central y con dirección, y avisa cuando la pared queda muy fina.
- **Dibujar sobre caras curvas:** bocetos, Extruir, relieve y grabado sobre cilindros, conos y paredes curvas.
- **Mover/copiar renovado:** flechas con enganche, punto de giro, teclado, guías y regla en vivo.
- **Plugins mucho más capaces:** tarjetas, asas y dibujos propios; cada uno corre aislado y solo puede lo que aprobaste.
- **Herramientas nuevas incluidas:** Patrones PRO, Cortar y unir, Anotaciones, Celosía, y Trazador y Organizador, que vienen prendidos de fábrica.
- **Para quien recién empieza:** el modo simple muestra dibujos, nombres de todos los días y una frase de qué hace cada cosa.
- **Cara nueva:** pantalla de Inicio renovada, tema Graphite Emerald y toda la apariencia en un solo lugar.
- **Más rápido:** bocetos grandes, Unir, abrir archivos y los análisis de Inspeccionar.
- **Intercambio con otros programas:** DXF y SVG conservan arcos y elipses; STEP y .f3d conservan los componentes.
- **Ojo si venís de la 0.4.0:** se quitaron la chapa metálica y los espacios vacíos (Diseño generativo, Fabricación, Electrónica).
- **Patrón cambió:** el de la cinta lo reemplaza Patrones PRO; los diseños viejos abren igual y se siguen editando.

### Agregado
- **Boceto 3D:** las cotas se ponen, cambian y borran con el mouse y el teclado, y la de ángulo mide la esquina que se ve; se ven dibujadas con sus líneas, flechas y arco.
- **Calcomanía:** con «Cubrir toda la cara» la imagen tapa la cara entera con un clic; al agrandar con el asa se ven las medidas nuevas.
- **Bocetos:** las elipses y sus arcos se arrastran con el mouse para moverlas y cambiar sus ejes, y el empalme también redondea esquinas con curvas suaves (splines).
- **Plugins a un clic:** un botón «Plugins ▾» al lado del Asistente IA, en todas las pestañas, lista tus plugins y abre sus herramientas; los que no se pueden usar dicen por qué. Ícono nuevo de enchufe.
- **Vista 3D para mostrar:** un asistente puede guardar la pieza como una página que se abre sin internet, para girarla y ver sus medidas.
- **Extruir sobre caras curvas:** al extruir un dibujo hecho sobre una cara curva, arrastrar hacia afuera agrega y hacia adentro corta, con vista previa. Se elige «Curvo» (sigue la cara) o «Recto» (frente plano y lados paralelos).
- **Plugins, tarjetas que quedan abiertas:** aplican cada cambio al momento, con sus botones y un «Cerrar».
- **Limpiar geometría:** botón en Boceto › MODIFICAR: borra curvas repetidas, cierra huecos de hasta 0,01 mm y une líneas alineadas; un Ctrl+Z lo deshace. Además ya no deforma curvas hechas de muchos tramos y respeta la tolerancia pedida. Las líneas centrales y de construcción ya no borran ni se funden con las normales, tampoco al limpiar desde un agente (antes por ahí borraba de más).
- **Guardar un componente como malla:** clic derecho en un componente › Guardar como malla guarda solo sus cuerpos.
- **Extruir superficie › A objeto:** ahora se elige «Solo la cara», «Extender caras» (el plano de la cara) o «Encadenar caras» (la cara y las que la rodean).
- **Plugins › leer una cara libre y cortar con muchas piezas a la vez:** una herramienta hecha con plugin puede preguntarle a cualquier cara (también curva o libre) el punto más cercano, hacia dónde mira y si cae dentro de ella, y juntar muchas piezas para cortar o unir con UNA sola operación.
- **Plugins › asa en un punto calculado:** el asa de una herramienta hecha con plugin puede salir de un punto que la herramienta calcula con lo que hay en la tarjeta (por ejemplo el hueco entre dos copias o el borde de una cara), y lo sigue cuando se cambian los valores.
- **Plugins › filas con una arista o un eje cada una:** en la tarjeta de un plugin, cada fila de un campo repetible puede pedir una arista, un eje, una cara o un punto elegido en la vista (se toca el botón de la fila y se elige; queda resaltado); y al renombrar un parámetro, las medidas escritas dentro de esas filas se actualizan solas.
- **Plugins › valor inicial de un campo:** un plugin puede hacer que un campo de su tarjeta arranque con lo que la persona guardó en una preferencia (por ejemplo, la holgura calibrada de su impresora) en vez de un número fijo; al editar un paso sigue valiendo lo que se aceptó.
- **Plugins › caras curvas:** un plugin (y un agente) puede repartir piezas sobre una esfera o una cara libre, no solo sobre un cilindro o un cono: el mapa de la cara dice cuánto estira cada lugar. Patrones PRO reparte copias sobre una cara curva (cilindro, cono, esfera o forma libre) desde su tarjeta: elegís la cara en Referencia y las copias siguen la curva; en circular, una cara redonda es el eje de giro.
- **Modo simple › nombres de todos los días:** cada herramienta común tiene un segundo nombre fácil (Extruir = «Dar altura», Empalme = «Redondear un borde», Chaflán = «Biselar», Combinar = «Combinar piezas», Esfera = «Hacer una pelota»…, 22 herramientas del Sólido). Se encuentra escribiéndolo en la caja de herramientas (S) y aparece en el globo del botón; el nombre de siempre sigue igual.
- **Modo simple › tarjetas y panel con dibujos:** en modo simple, la caja de herramientas (S) abre como «¿Qué querés hacer?» con un dibujo y un verbo por herramienta (Dar altura, Redondear un borde, Biselar…), cada tarjeta muestra una frase de qué hace (y «antes → después» en 8 herramientas), y los botones de la cinta muestran el resultado en vez de un símbolo. El modo experto queda como estaba.
- **Capas del boceto terminado:** en el menú del boceto del navegador, «Ocultar perfil», «Mostrar cota», «Ocultar las geometrías proyectadas» y «Ocultar geometrías de construcción» ya funcionan sin abrir el editor: se guardan con el documento y el visor dibuja (o quita) el relleno, las cotas con su valor, lo proyectado y la construcción; el menú dice «Mostrar» u «Ocultar» según cómo está.
- **Parámetros de las operaciones:** en Preferencias › Avanzado se puede apagar la creación automática de un parámetro (d1, d2…) por cada medida de una operación nueva; los que ya existen o se nombran a mano (`alto=15`) siguen, y las cotas del boceto siguen con su nombre.
- **Bocetos sobre cilindros y conos:** un agente puede crear un boceto sobre una cara cilíndrica o cónica, dibujar con las medidas reales sobre la cara y sacar un relieve o un grabado; si cambia el radio, el dibujo se recalcula solo. El Repujado en conos ahora envuelve sin deformar. En la ventana, «Crear boceto» deja tocar el costado de un cilindro o un cono: dibujás con las herramientas de siempre y ves el dibujo puesto sobre la cara mientras lo hacés (en rojo lo que pasa de media vuelta o se sale de la cara); al elegir el perfil, la tira ofrece «Relieve» y «Grabado» con vista previa. El mouse dibuja directo sobre la cara curva: lo que trazás se ve curvo sobre la pieza mientras lo hacés, y la casilla «Dibujar sobre la pieza» de la paleta vuelve a la hoja plana de antes. En la ventana también se dibuja sobre una pared curva extruida (spline incluida) y se hace relieve o grabado con Extruir o Repujado, sin que las medidas se deformen.
- **Plugins › firma opcional:** quien publica un plugin puede firmarlo (herramientas para crear la clave, firmar y comprobar); quien lo instala ve si la firma es válida, si es de un firmante de su lista de confianza o si el paquete cambió después de firmarse (en ese caso no se instala). Sin firma todo sigue igual. En Archivo › Plugins, cada tarjeta dice si el plugin está firmado y por quién, y el botón «Firmantes…» (también en Preferencias) deja agregar y quitar los firmantes de confianza.
- **Plugins › anotaciones sobre la vista:** un plugin puede dibujar a mano alzada sobre el modelo (pincel, resaltador transparente, flechas y textos con tamaño y fondo a elección), con cualquier color `#RRGGBB`, y dejar esos dibujos aunque el diseño cambie; también puede preguntar qué parte del modelo hay bajo el mouse y simplificar un trazo largo. Los dibujos admiten hasta 50 000 puntos (antes 20 000).
- **Boceto › Estrella:** el giro se escribe como un ángulo en la barra de valores, la vista previa ya sale con las puntas y los valles redondeados, se rehace una estrella ya terminada (elegila y volvé a la herramienta), copiarla no le roba los íconos a la original, sus esquinas ocultas no se eligen con la ventana y, si el círculo interior tiene cota, avisa que manda la cota.
- **Boceto › SVG y DXF:** al abrir un SVG o DXF en el navegador del boceto ves sus capas y formas (se piden al abrir la fila, sin armar miles de filas) y las podés elegir, ocultar o renombrar sin romper el contorno ni el relleno.
- **Boceto › lo que sobra:** sin apretar F5, el símbolo de una restricción que no quita ningún grado de libertad se marca con borde naranja y la paleta avisa cuál es.
- **Reconocer funciones › revolución:** «Rehacer» ahora también vuelve boceto + revolución una pieza de revolución completa importada (con o sin agujero en el eje), y mantiene el cuerpo igual.
- **Lienzo › Calibrar:** en el menú del lienzo (clic derecho en el navegador) podés marcar dos puntos de la imagen, escribir cuánto miden de verdad y la imagen se escala sola (si las medidas dejarían el lienzo absurdo, de menos de 0,001 mm o de más de 1 000 000 mm, avisa y no lo cambia). El menú trae también Editar, Reemplazar archivo de imagen, Cambiar nombre y Crear conjunto de selección, y el lienzo tiene la opción «Mostrar a través».
- **Plugins de fábrica:** OmniCAD ya trae plugins instalados y activados desde el primer arranque, sin instalar nada; se actualizan, desactivan o eliminan desde Archivo › Plugins como cualquier otro, y lo que decidas se respeta.
- **Anotaciones:** un plugin de fábrica para pintar sobre la vista 3D (pincel, resaltador semitransparente, flechas y textos, con color y grosor a elección), libre, sobre un plano a tu elección o pegado al plano de una cara de la pieza, desde un solo botón «Anotar» y con un rótulo que dice en qué modo estás anotando; los trazos quedan guardados en el archivo y vuelven al reabrirlo, y la tarjeta queda abierta mientras dibujás: los cambios, «Borrar» y «Deshacer» se aplican al momento.
- **Cortar y unir:** un plugin de fábrica (SÓLIDO › Modificar) que parte una pieza grande en dos y le pone conectores que se imprimen sin soportes; también une dos piezas que ya tenés.
- **Trazador y Organizador:** dos plugins de fábrica más, en UTILIDADES › COMPLEMENTOS: uno convierte una imagen en bocetos editables y SVG, el otro acomoda piezas en placas de impresión. Vienen prendidos.
- **Trazador y Organizador abren archivos:** los dos pueden abrir y guardar archivos de la PC; se apagan en Archivo › Plugins.
- **Plugins › íconos por fila del mosaico:** un plugin puede elegir cuántos íconos van en cada fila de un mosaico de miniaturas (de 2 a 12; antes siempre 6), así con muchas opciones no quedan íconos cortados.
- **Plugins › malla pintada con un campo:** un plugin puede dibujar sobre el modelo una malla de triángulos coloreada según un valor por punto (tensiones, temperaturas), de azul a rojo, con una leyenda del rango abajo a la derecha de la vista; una malla de 100 000 triángulos se arma en unos 15 ms.
- **Plugins › operaciones como selección:** un campo de selección de plugin puede aceptar pasos del timeline tocados en el timeline («operaciones»): la referencia vale por el resultado de ese paso y se repite como cualquier cuerpo.
- **Plugins › manipulador con ancla y dirección separadas:** un asa arrastrable de plugin puede salir del objeto elegido y seguir la dirección de otro campo aunque ese esté vacío (con una dirección por defecto), así el manipulador se ve siempre y no solo tras elegir la referencia; la dirección también puede calcularla el plugin con lo que hay en la tarjeta.
- **Plugins › campos según una condición:** un campo de la tarjeta de un plugin puede aparecer solo cuando se cumple una función sobre los valores elegidos (por ejemplo, mostrar un campo solo si la pieza elegida es una cara plana), no solo según otro campo anterior.
- **Plugins › grupos en la tarjeta:** una tarjeta de plugin puede juntar campos bajo un subtítulo (cantidad y separación de una dirección, por ejemplo) y cambiar la etiqueta de un campo según el modo elegido («Separación» o «Medida»).
- **Plugins › controles flotantes corridos:** un control flotante de plugin puede mostrarse desplazado a un costado de su ancla, para que no tape la pieza elegida; varios controles pueden ir juntos en un mismo panel (cantidad y separación, por ejemplo), y el deslizador flotante puede toparse aunque el campo admita valores más grandes por teclado.
- **Plugins › campos lado a lado:** dos campos de una tarjeta de plugin pueden compartir la fila (cantidad y separación, por ejemplo) con la etiqueta sobre cada control, y el subtítulo de un grupo puede cambiar según el modo y llevar un texto chico a la derecha («Sin repetición»).
- **Pantalla de Inicio renovada:** cabecera con el logotipo y la versión, acciones claras para crear, abrir e importar, «Continuá tu trabajo» con el último proyecto, y los recientes como protagonistas con búsqueda, filtros (diseños, STEP, importados y favoritos), ordenamiento y vista de cuadrícula o lista; la columna de ejemplos ya no ocupa lugar en Inicio y se puede soltar un archivo sobre la pantalla para abrirlo o importarlo.
- **Tema de fábrica Graphite Emerald:** OmniCAD abre ahora con interfaz grafito, verde esmeralda como color de marca (selección, botón principal y pestaña activa) y fondo verde en la vista 3D; los otros diez temas y los colores que ya tenías guardados quedan como estaban. Y las cotas del boceto se leen siempre, también con un fondo de vista claro hecho por vos.
- **Apariencia en un solo lugar:** en Preferencias › Apariencia se cambia tocando la muestra el color de todo (ventanas, vista 3D, boceto y medidas, selección y herramientas, planos e íconos), la letra de cada grupo de textos y el grosor de las líneas del boceto y de la cota; cada ajuste vive en un solo lugar, lo guardado se puede guardar como tema propio, dejar como predeterminado y exportar en un archivo JSON de apariencia (sin tocar atajos ni cinta), y al cambiar algo una barra «Aplicando…» avisa que el cambio se está aplicando en la ventana. La hoja de Dibujo sigue blanca al imprimir.
- **Plugins › estilos visuales:** un plugin puede ofrecer un estilo visual con nombre (estilo, entorno de luz y efectos); aparece al final del menú Estilo visual de la vista, se guarda con el archivo y se puede deshacer; los asistentes de IA lo aplican con `set_visual_style`.
- **Plugins › datos con número de formato:** un plugin que cambia lo que guarda dentro del archivo declara su número de formato y cómo pasar los datos viejos al nuevo; al abrir un archivo viejo se migran solos en un solo paso de deshacer, y si algo falla el archivo queda como estaba; al abrirlo, la barra avisa en un renglón qué se pasó o qué quedó sin pasar.
- **Plugins › clic derecho:** un plugin puede poner una de sus herramientas en el clic derecho del timeline, del navegador, del dibujo de un boceto y de la vista vacía, además de la cinta; se puede ocultar como cualquier botón.
- **Plugins › formatos de archivo:** un formato de plugin puede traer los cuerpos con su nombre, su color y su árbol de componentes, y un informe de lo que leyó (errores, avisos e información, agrupado, con Copiar y Guardar…); al exportar, la ventana pregunta las opciones que el plugin pidió.
- **Plugins › tarjetas en pasos y encadenadas:** una tarjeta con muchos campos se reparte en pasos («Medidas», «Tapa»…) con 5 campos a la vista por paso, y un plugin puede abrir otra tarjeta al aceptar la primera con las medidas ya puestas; los asistentes de IA ven la tarjeta con sus pasos.
- **Plugins › más cabe en pantalla:** un plugin puede mostrar tablas de hasta 16 columnas y 1000 filas, gráficos de hasta 500 valores (ahora también de puntos y de área), barras de hasta 12 botones, 1000 dibujos y 16 controles flotantes en la vista.
- **Plugins › formas sin boceto:** un plugin puede armar una cara plana desde puntos y arcos y achaflanar o redondear aristas de cualquier forma, sin dibujar un boceto (ejemplo: una ranura con extremos redondos).
- **Plugins › herramientas compuestas:** una herramienta de plugin armada con pasos existentes puede citar cualquiera de sus cuerpos por orden de creación (el primero, el penúltimo…), no solo el último, así une o modifica dos cuerpos propios sin calcular sus nombres a mano.
- **Plugins › vitrina:** hay una lista de plugins oficiales de ejemplo y un tema de GitHub (`omnicad-plugin`) para encontrar los de la comunidad; los asistentes de IA y la línea de comandos la consultan con una herramienta, y la guía explica cómo publicar el tuyo.
- **Plugins › avisos nuevos:** un plugin puede enterarse de cuándo arranca, de que vas a guardar, de que exportaste un archivo y de que el diseño terminó de recalcularse, y puede repetir una tarea cada cierto tiempo (temporizador).
- **Plugins › probarlos sin escribir tests:** `omnicad plugin-test` corre los casos de un archivo JSON (qué entra, qué resultado, qué volumen o caja envolvente) contra un plugin sin tocar los que tenés instalados, y con `--strict` falla si algo que el plugin ofrece no tiene caso (para CI); `omnicad plugin-check` revisa un paquete sin ejecutarlo. Un plugin también puede preguntar qué ofrece tu OmniCAD (`sdk.ofrece`) y degradarse en vez de no cargar.
- **Plugins:** abrir OmniCAD con muchos plugins instalados es más rápido: con 23 plugins la carga baja de ~3,9 s a ~0,1 s (Windows) porque cada plugin arranca recién cuando lo usás (el primer uso tarda ~0,3 s).
- **Plugins › preguntar y confirmar:** un plugin puede frenarse a mitad de una acción y preguntarte «¿sí o no?» o hacerte elegir entre varias opciones; los asistentes de IA pueden dejar las respuestas hechas de antemano.
- **Plugins › preferencias:** un plugin puede pedirte una clave o token (se escribe tapado y nunca se muestra en pantalla ni a los asistentes de IA), elegir una opción de un desplegable o una carpeta con «Examinar…», además de números, textos y casillas.
- **Plugins › carpetas y varios archivos:** un botón de plugin puede pedir una carpeta o varios archivos a la vez (hasta 200) y recorrer esos diseños uno por uno, mirando o cambiando cada uno y guardándolo, sin tocar el diseño que tenés abierto; si un archivo está roto, sigue con los demás y lo marca.
- **Plugins › previa liviana:** una operación de plugin puede saber si está dibujando la vista previa y calcular una forma más barata mientras arrastrás, así la previa no se traba; al aceptar siempre sale la forma exacta.
- **Plugins › filas que se suman y se quitan:** una tarjeta de plugin puede tener una lista de filas (varias direcciones, varios cortes) con «＋ Agregar» y «✕», cada fila con sus propios números, opciones y casillas, hasta 16 filas; los asistentes de IA mandan la lista entera.
- **Plugins › dibujar sobre una cara cilíndrica o cónica:** un plugin puede llevar un dibujo plano a un cilindro o a un cono y traerlo de vuelta sin deformar las medidas (un patrón sobre un caño, un texto sobre un cono).
- **Plugins › botones por copia y selección por ventana:** la vista previa de un plugin puede poner un botón flotante por cada copia o celda (más de 16, hasta 200) y un plugin puede saber dónde cae en pantalla lo que dibujó para elegirlo con una ventana de selección.
- **Plugins › lo que había antes del paso:** un plugin que reacciona al mouse o al teclado con una tarjeta abierta puede mirar el modelo tal como estaba antes del paso que se edita, así lo que mide no se corre porque el paso ya cambió el diseño.
- **Plugins › componentes y bocetos enteros:** un campo de plugin puede pedir un componente (se elige en el navegador) o un boceto entero (en el navegador o tocando su paso en el timeline), además de cuerpos, caras y demás.
- **Plugins › probar la previa sin ventana:** un asistente de IA que prueba un plugin con `send_plugin_input` recibe también los dibujos que la vista previa del plugin mostraría con los valores de la tarjeta (o el error de esa vista).
- **Plugins › geometría:** un plugin puede unir, cortar o intersecar dos formas, pedir la caja que envuelve una pieza y agrandar o achicar un perfil con un margen (los agujeros hacen lo contrario), solevar entre secciones, convertir un texto en letras para extruir, girar o mover una forma con una matriz pedir el largo, un punto y la tangente a lo largo de una ruta de aristas y partir un sólido con una cara, sin armar esas cuentas por su cuenta.
- **Plugins › campos ocultos:** un plugin puede guardar datos propios en su tarjeta sin mostrarlos (celdas, una nota), y un asa propia puede cargar, además de medidas, un texto o las celdas elegidas.
- **Plugins › trabajos largos:** un plugin puede lanzar un cálculo largo sin trabar la ventana: abajo, junto al timeline, se ve cómo avanza con un botón «Cancelar», y al terminar avisa si salió bien, falló o se canceló.
- **Plugins en su propio proceso:** cada plugin `.whl` corre aparte y solo puede lo que aprobaste al tildarlo (leer, cambiar el diseño, datos, archivos); si su archivo cambia, su tarjeta en Archivo › Plugins dice «Rueda cambió» y un botón «Aprobar…» lo vuelve a aprobar. Un plugin que falla ya no tumba OmniCAD. Sin tu aprobación no puede usar internet, lanzar programas ni leer o escribir tus archivos por su cuenta (en Windows y Linux; en Linux, si aprobás red o programas corre sin aislamiento). Con una malla (STL) en el diseño, también puede leerla.
- **Plugins › paneles vivos:** un panel de plugin se actualiza solo cuando cambia el diseño y puede tener botones y filas que hacen algo (por ejemplo «Agregar» o «Quitar»), con un solo paso de deshacer. Un plugin que usa el mouse o el teclado también puede cargar valores en la tarjeta abierta (por ejemplo prender una celda con un clic en la vista).
- **Plugins:** una herramienta puede ofrecer sus opciones como un mosaico de miniaturas (con el nombre al pasar el mouse) en vez de una lista de texto.
- **Plugins › Instalar desde URL:** pegás el enlace de un plugin de una release de GitHub y OmniCAD lo baja; antes de instalarlo te muestra lo que va a tocar, igual que con un archivo de tu computadora. Solo acepta https y github.com.
- **Valores enormes:** si escribís un número demasiado grande (por ejemplo 1e12 en una distancia), el aviso es de un renglón («Valor demasiado grande (máx. 1.000.000 mm)») y sin términos técnicos.
- **Mover/copiar › Giro:** con un ángulo de 0 ya no se crea un paso que no mueve nada; la tarjeta avisa «El ángulo no puede ser cero» y Enter no la cierra.
- **Mover/copiar › Traslación y Punto a posición:** la tríada es la misma que en Libre (flechas chicas y grises), en vez de una más grande y de colores.
- **Plugins › ícono propio:** un plugin puede traer su ícono (un PNG de hasta 128 px o un SVG chico) y se ve en su tarjeta de Archivo › Plugins; si falta o no es válido, se usa el genérico. Ejemplo y cómo agregarlo: `docs/plugins/README.md`.
- **Mover/copiar:** al mover se ve solo la sombra translúcida del original (sin caja ni líneas); los valores X, Y, Z son campos editables junto a las flechas, con el mismo número que la tarjeta; Tab pasa de uno a otro con el texto seleccionado, un clic en un campo de la tarjeta selecciona su valor.
- **Nuevo componente:** casilla «Activar» (encendida) que deja el componente nuevo como activo; los agentes pueden crear un componente externo (diseño nuevo junto al actual). «Chapa» y «Externo» se ven en gris en la tarjeta.
- **Mover/copiar:** después de arrastrar una flecha, Enter acepta el movimiento sin tener que hacer clic en la tarjeta.
- **Mover/copiar:** al arrastrar las flechas de la tríada se enganchan a vértices, medios y centros de aristas, el origen y puntos de otros cuerpos, como ya hacía la esfera.
- **Mover/copiar:** en «Más opciones», «Ejes principales de la pieza»: la tríada y las distancias X, Y, Z siguen los ejes del primer cuerpo (su lado largo, ancho y alto) en lugar de los del diseño; los agentes también los piden (`suggest_move_axes`, `frame_body`).
- **Repartir:** nuevo comando en Modificar para repartir varios cuerpos sobre un eje (X, Y, Z u otro eje o arista) con huecos iguales, centros parejos o separación fija; los agentes lo tienen como `distribute_bodies`. Apoyar en cualquier plano ya se podía.
- **Mover/copiar › Componentes:** moverlos, girarlos o copiarlos arrastra también sus subcomponentes, y mientras se mueve se ve el fantasma de todo el conjunto con la regla en vivo.
- **Mover/copiar:** al mover o girar se ven guías punteadas por eje (X rojo, Y verde, Z azul) y la medida de cada eje junto a la distancia, sin crear pasos.
- **Mover/copiar:** al elegir una arista de un hueco que no es redondo (por ejemplo rectangular), el punto es el centro del hueco y no el de la cara.
- **Mover/copiar:** «Punto de giro», «Origen» y «Destino» aceptan también el centro de una cara, de una arista o de un círculo (también desde el MCP y la CLI).
- **Mover/copiar › Definir punto de giro:** el punto sigue al mouse y se engancha a vértices, medios, centros y cuadrantes de cualquier cuerpo (no solo del elegido) o a la arista que tocás, que se resalta; un clic lo fija sin deseleccionar el cuerpo.
- **Mover/copiar › Componentes:** la casilla «Ejes del componente» alinea la tríada y las distancias X, Y, Z con los ejes del componente en vez de los del diseño (también desde el MCP y la CLI con `piece_axes`).
- **Mover/copiar:** al arrastrar la tríada, su centro se engancha a esquinas, puntos medios y centros de cara de los otros cuerpos (con Ctrl se fija al más cercano).
- **Mover/copiar:** al mover o girar se ve el contorno fantasma del original, la línea del movimiento y una regla en vivo con la distancia y el ángulo («23,5 mm · 45°»).
- **Mover/copiar con el teclado:** con la tarjeta abierta, las flechas mueven la pieza (←→ X, ↑↓ Y, RePág/AvPág Z; 1 mm por toque, Mayús ×10, Alt ÷10) y con Ctrl giran de a 1°.
- **Mover/copiar:** con el desplazamiento incremental prendido, junto a la tríada se ve «Salto 5 mm · 15°» (con su ayuda al pasar el mouse).
- **Apoyar en el plano:** ahora podés elegir el plano o la cara plana donde apoyar el cuerpo; sin elegir, apoya en el piso.
- **Mover/copiar:** «Alinear a» (un plano o una cara plana) alinea la tríada y las distancias y ángulos con sus ejes.
- **Mover/copiar:** el punto de giro de «Definir punto de giro» se arrastra con el mouse y se engancha a esquinas, puntos medios y centros de cara.
- **Mover/copiar:** al soltar una flecha o un anillo, un renglón avisa si lo movido choca con otro cuerpo; durante el arrastre no calcula nada.
- **Mover/copiar:** Ctrl+Z dentro de la tarjeta deshace el último arrastre de una flecha o anillo, sin tocar el deshacer del documento.
- **Mover/copiar:** el botón «?» de la tarjeta muestra un dibujito del tipo de movimiento elegido (trasladar, girar, punto a punto, punto a posición o libre).
- **Regla de escala:** en vista ortográfica, el visor muestra abajo a la izquierda una barra con un largo redondo («10 mm») que cambia sola al acercar o alejar; en perspectiva no aparece.
- **Inspección limpia:** en el menú de visualización (o con tu agente), un botón oculta la rejilla y los paneles para ver solo la pieza; Esc lo deja todo como estaba, con la misma vista y la misma selección.
- **Ensamblar › arrastrar componentes:** ahora podés arrastrar piezas de un mecanismo cerrado (biela-manivela, cuatro barras) y el lazo se mantiene cerrado; Ctrl+arrastrar gira una pieza libre alrededor del punto que agarraste, y si tenés varios componentes elegidos, arrastrar uno los lleva a todos.
- **Restricción de componentes:** casilla «Resolver todas las restricciones»: al aplicar una restricción nueva, las anteriores se vuelven a cumplir y lo que estaba atado al componente que movés lo sigue; si se contradicen, te dice cuáles.
- **Modo de origen de la Unión:** ahora son tres botones con ícono (Simple, Entre dos caras, Intersección de dos aristas) en lugar de una lista.
- **Plugins:** al instalar un plugin que te pasó otra persona o una IA, la ventana te dice qué va a tocar (tu diseño, archivos, internet, otros programas) antes de instalarlo; Enter cancela.
- **Plugins en tus diseños:** el archivo recuerda qué plugins usa y su versión; si abrís un diseño y falta uno, una tarjeta te deja elegir el archivo para instalarlo (nunca descarga ni activa solo) y, al activarlo, los pasos vuelven a la vida.
- **Plugins:** un plugin puede usar las herramientas de otro (con su versión mínima): si el otro no está activo, el plugin no carga y dice qué falta; activar uno nunca activa al otro.
- **Macros:** en UTILIDADES › COMPLEMENTOS, «Grabar macro» guarda lo que hacés y lo deja como un botón propio, con las medidas editables, sin escribir código.
- **Espacio de trabajo:** en Preferencias › General, «Exportar espacio de trabajo» guarda en un archivo tu tema, tipografía, colores, cinta, herramientas ocultas, atajos e íconos, y «Importar» los trae a otra PC; antes de aplicar nada avisa qué entra y qué se ignora.
- **Plugins:** un plugin puede traer un tema de color propio (aparece en Apariencia), un submenú con sus botones en la cinta y un paquete de íconos que cambia los de los botones de fábrica (se elige en Preferencias › Cinta); al sacar el plugin, todo vuelve a lo de fábrica.
- **Plugins:** un plugin puede usar la revisión de impresión, el render y el estudio de movimiento de OmniCAD (ejemplos nuevos «motores» y «estilo»).
- **Plugins:** la vista de un plugin puede mostrar una imagen chica y una barra de avance que se actualiza sola.
- **Plugins:** sus asas pueden quedar sobre la cara del resultado, engancharse a esquinas y centros al arrastrarlas y mover la pieza con la tríada de tres ejes.
- **Plugins:** un diseño abierto sin su plugin se ve igual aunque el paso haya creado planos, bocetos o componentes.
- **Plugins:** un botón «Quitar dibujos» saca de la vista las líneas y marcas que dejaron, y se quitan solas cuando el diseño cambia.
- **Plugins y agentes:** pueden saber desde dónde estás mirando y qué señala el cursor, encuadrar el modelo sin girar la vista y poner de frente una cara plana.
- **Plugins:** sus tarjetas pueden elegir con un clic toda una cadena tangente o todo lo del mismo tipo, radio o tamaño, mostrar lo elegido en una lista, pedir un «de … a …» y dejar un campo en gris explicando por qué; además aceptan arrastrar una ventana sobre aristas, vértices y caras. Hay un ejemplo.
- **Plugins:** sus tarjetas pueden mostrar una rejilla de celdas que se prenden y apagan con un clic, con «Todas» y «Ninguna». Hay un ejemplo que levanta una losa en cada celda prendida.
- **Plugins:** pueden sumar su botón al clic derecho de una cara o una pieza, tener su propia barra de botones y mostrar tablas, gráficos e imágenes en su tarjeta; las filas de una tabla se activan también con Enter o Espacio.
- **Plugins:** pueden dibujar guías y medidas sobre el modelo, poner campos y botones flotando en la vista, agregar herramientas de dibujo al boceto y reaccionar a lo que hacés en las tarjetas y en los bocetos, con un ejemplo nuevo. Sus herramientas de dibujo se enganchan como las de OmniCAD (puntas, centros, mitades y cruces) y muestran antes del clic si el punto va a quedar unido o solo alineado. También pueden seguir el mouse y el teclado en la vista y en el boceto: por ejemplo, arrastrar una marca propia, con Esc para cancelar. Y pueden armar sus propias asas (un solo arrastre mueve varias medidas, también en el boceto), mostrar fantasmas, siluetas y carteles fijos, y agrupar sus controles flotantes.
- **Plugins:** la tarjeta y las flechas de una herramienta pueden usar para calcular un programa aparte escrito en cualquier lenguaje, sin que la ventana se trabe mientras calcula. Con lo que calcula puede crear un cuerpo nuevo, unir, cortar o intersecar. Ese programa puede recibir las curvas y caras exactas de lo elegido, no solo una malla, y avisarle que es una vista previa para que calcule más rápido. Cada cálculo arranca antes: 560 → 370 ms (Windows). Hay un ejemplo en Python y en Rust.
- **Plugins:** pueden guardar datos propios dentro del archivo, del diseño y de cada pieza (por ejemplo una nota): siguen al guardar, reabrir y deshacer, aunque el plugin no esté instalado. Los asistentes de IA pueden leerlos y escribirlos. Hay un ejemplo nuevo.
- **Plugins:** pueden juntar herramientas que ya existen (extruir, empalme, agujero…) en un solo paso del historial, que se edita con su tarjeta y recalcula.
- **Plugins:** sus tarjetas pueden pedir un archivo, un color o un número con deslizador, mostrar un campo según lo elegido en otro y enseñar un texto que se calcula solo. Hay un ejemplo nuevo que guarda las medidas de unas piezas en un archivo.
- **Plugins:** un cambio en el código de un plugin se prueba sin cerrar OmniCAD: «Actualizar» o «Recargar» en Archivo › Plugins, o desde un agente. Si el código nuevo falla, sigue la versión anterior. Activar un plugin ya no pide reiniciar. El cuadro muestra solo los botones que sirven para el plugin elegido, con avisos de un renglón.
- **Plugins:** pueden agregar formatos de archivo propios para abrirlos, insertarlos en un diseño y exportarlos. Si leer uno tarda, la ventana sigue respondiendo y se puede cancelar.
- **Plugins:** pueden reaccionar cuando elegís algo, borrás o suprimís un paso, deshacés o rehacés, cambiás un parámetro o cerrás un diseño, con un ejemplo nuevo que lo muestra.
- **Herramientas a tu gusto:** en Preferencias › Cinta podés ocultar cualquier herramienta (también de un plugin), elegir al seleccionar qué cosa se sugiere y volver toda la cinta a como vino. Los asistentes de IA pueden hacer lo mismo.
- **Plugins:** sus herramientas pueden aparecer en la sección de la cinta que les corresponde (p. ej. junto a Extruir) y sugerirse al elegir un perfil, una cara, una arista o un cuerpo.
- **Plugins:** un botón de plugin ya puede usar cualquier herramienta de la app (dibujar, unir piezas, pintar, exportar) sin agregar un paso propio al timeline, y todo se deshace de una sola vez.
- **Plugins:** sus tarjetas ya dejan elegir perfiles y curvas de boceto, caras planas, planos, ejes y puntos, y varias cosas en un mismo campo (un perfil o una cara plana). Si lo elegido se borró, se partió o cambió, lo dice en vez de usar otra cosa. Un plugin puede marcar una elección como opcional, y hay un ejemplo nuevo que extruye perfiles de un boceto. Las medidas de esas tarjetas también se pueden mover con una flecha o un anillo en la vista.
- **Plugins:** crean geometría y pasos con funciones propias para plugins, así una versión nueva de OmniCAD no los rompe sin aviso.
- **Plugins nativos:** los archivos VTK/VTU con el mismo nombre de campo en puntos y celdas ya se leen: se llaman `point:nombre` y `cell:nombre` (`--field point:nombre`).
- **Plugins nativos:** paquetes científicos grandes con NumPy u otras bibliotecas incluidas, rutas propias por motor y diagnóstico (en Linux dice qué bloquea el aislamiento y cómo arreglarlo), sin instalar dependencias en OmniCAD.
- **Plugins nativos:** pueden incluir su propio intérprete Python y ejecutar tareas fuera de OmniCAD, con diagnóstico, permisos y topes del motor.
- **Plugins nativos:** optimizar argumentos de tareas escribiendo los valores a probar («1, 2, 3»), con objetivo numérico y límites de tiempo/corridas; conservar los resultados parciales.
- **Plugins nativos:** cola compartida con hasta dos motores simultáneos, turno exclusivo opcional y cancelación en espera. Revalidación de contenido y configuración al llegar el turno; no liberar el cupo, incluso al caer su dueño, hasta confirmar la terminación del motor y sus hijos. Lanzar varias tareas juntas ya no falla: esperan su turno, y un resultado rechazado muestra el motivo. Cuando un agente pide o reintenta una tarea con la app abierta, la ventana no se traba mientras arranca.
- **Plugins nativos:** encadenar una salida guardada con la entrada de otra tarea, sin exportar ni volver a importar el archivo.
- **Plugins nativos:** las tareas pueden usar GPU CUDA opcional; sin GPU detectable, usan CPU y lo avisan.
- **Plugins nativos:** un agente solo instala o actualiza un paquete si presenta el hash que le dio la revisión en seco; si el archivo cambió entre revisarlo e instalarlo, no se instala nada.
- **Plugins nativos:** mapas de color de campos escalares VTK/VTU y gráficos de dispersión CSV, con vista, botón «Guardar vista…» y exportación SVG sin modificar el diseño.
- **Plugins nativos:** opción de reutilizar resultados de tareas deterministas cuando no cambian entradas, argumentos, configuración ni paquete.
- **Plugins nativos:** aviso de firma del publicador y huella de clave, con rechazo de firmas inválidas y de cambios de clave al actualizar.
- **Asistentes de IA:** `omnicad setup` instala también la guía para hacer plugins (`omnicad-plugins`), junto a la del uso general.
- **Plugins nativos:** trabajos guardados al cerrar OmniCAD, con recuperación de resultados y repetición de las entradas originales cuando es posible.
- **Plugins nativos:** intercambio 3MF y BREP aplicable al diseño, y lectura, resumen y exportación de G-code, VTK y VTU, incluidos los VTK binarios con campos enteros largos escritos en Windows o Linux. Diagnóstico de archivos y autopruebas de los motores después de autorizar.
- **Plugins nativos:** reciben archivos JSON/CSV y parámetros, muestran y exportan datos y pueden actualizar parámetros existentes con permiso separado.
- **Plugins nativos:** las tareas pueden recibir varios cuerpos en entradas con nombre y devolver varios resultados para aplicar o exportar por separado.
- **Plugins nativos:** instalar, actualizar y quitar paquetes `.omplugin` desde Plugins; cada uno se autoriza a mano, viendo qué puede hacer, sus topes y sus licencias. Sus motores exigen aislamiento de red y archivos además de topes de tiempo, memoria y disco; en Linux se comprueban los controles al iniciar y, si falla uno, el motor no arranca, mientras que en Windows corren dentro de un AppContainer de privilegios reducidos (sin red, sin acceso a Documentos ni Escritorio, solo con la versión instalada y su carpeta de trabajo) y, si una PC no puede aislar, con los topes del Job Object y el aviso «Sin aislamiento de red ni de archivos en Windows»; trae un motor de ejemplo con su propia DLL. Trabajan sobre una copia de los cuerpos elegidos y su resultado se revisa antes de entrar al diseño como un paso que se deshace con Ctrl+Z; el archivo se abre aunque el plugin no esté. Sus tareas se corren desde Plugins › Correr tarea…, que se abre sobre el diseño para ver el resultado, con barra de avance, Cancelar, Aplicar y Exportar, y también desde el Asistente, los agentes (MCP) y la línea de comandos.
- **Solevar en un componente nuevo:** Solevar, sólido o superficie, puede crear el cuerpo directamente en un componente nuevo, como Extruir.
- **Celosía:** un solo botón en Sólido › Crear llena cualquier cuerpo con 8 patrones (Voronoi, Voronoi orgánico, Gyroid, Schwarz P, Diamond, Spinodoid, Delaunay y Honeycomb), con piel exterior opcional y lista para imprimir.
- **Plugins:** un solo archivo `.omplugin` puede traer también su tarjeta y sus flechas, escritas como datos en el manifiesto: se instala y se autoriza una vez, y la herramienta aparece sola en la cinta, sin escribir Python.
- **Cinta:** en el menú de cada grupo, «Reorganizar botones» te deja arrastrar sus botones grandes (o moverlos con ← →) para cambiarles el orden; «Listo» o Esc terminan. Se guarda igual que en Preferencias › Cinta, y un comando arrastrado desde un menú entra en el lugar donde lo soltás.
- **Barra de Boceto:** las restricciones están abajo al centro, con su nombre; al elegir rectángulo, círculo, arco y otras muestra sus variantes. Se puede esconder y cambiar de tamaño.

### Cambiado
- **Cinta con nombres:** los botones muestran su nombre aunque la ventana no sea muy ancha; lo que no entra pasa al menú ▾ de su sección, sin perder ninguna herramienta (solo quedan íconos sueltos con letra muy grande en ventanas chicas).
- **Vaciado, piezas sueltas:** si quedan, cada una es un cuerpo aparte.
- **Solevación:** con «Dirección» entre dos círculos la pared sale bien. Lo guardado no cambia hasta que se edita.
- **Bocetos más rápidos:** un boceto con cientos de curvas y cotas se redibuja antes, y una spline con desfase y una tangente o un punto fijo se arrastra con menos demora.
- **Plugins incluidos:** al actualizar OmniCAD se actualizan solos, sin tocar los que cambiaste o quitaste; si piden un permiso nuevo, te lo preguntan.
- **Plugins que no cargan:** OmniCAD avisa al abrir cuál fue.
- **Bocetos:** al soltar el arrastre de una curva con desfase, la forma termina de acomodarse sola, sin trabar la ventana (150 puntos: antes quedaba hasta 0,6 mm corrida).
- **Bocetos muy cargados:** al terminar el boceto la ventana responde enseguida (de 2,2–4 a 0,2 s con 1350 splines, Windows).
- **Boceto 3D:** las herramientas que ahí no existen se ven en gris con su motivo.
- **Unir en piezas reabiertas:** con el proyecto ya abierto antes, una pieza con mucho texto queda lista en 6,9 s en vez de 12,2 al Unir, y la ventana no se traba (Windows).
- **Extruir › Unir sobre piezas con tapas curvas:** en una pieza de prueba con una tapa de 873 caras baja de 8,5 a 1,8 s (Linux).
- **Análisis de Inspeccionar:** en piezas con muchas caras la ventana ya no se traba al abrirlos; se ve «Calculando…» y se pinta solo. En una placa con muchos agujeros, abrir curvatura o radio mínimo baja de unos 1,6 s a 0,2–0,3 s, isocurvas de 0,8 a 0,4 s, y elegir el cuerpo tarda menos de 0,1 s (Windows). Las isocurvas en piezas con muchos bordes redondeados aparecen en la mitad del tiempo (Linux).
- **Editar un paso:** abrir la tarjeta de un paso con cuerpos elegidos ya no traba la ventana (de 0,8 a menos de 0,1 s, medido en Linux).
- **Unir roscas:** unir un tornillo con su tuerca cuando se tocan baja de 17 a 5 s (Windows).
- **Caras con muchos agujeros:** en una pieza de prueba de 484 agujeros, Aceptar un Unir baja de 4,5 a 2,0 s y abrirla de 8,5 a 3,3 s (Linux).
- **Empalme en muchas aristas:** redondear todas las aristas de una caja tarda mucho menos en revisarse (de 0,18 a 0,03 s, Linux).
- **Tarjetas con lo principal a la vista:** las de Sólido › Crear, Superficie, Desmoldeo, Insertar, Medir, Reconocer funciones y otras dejan lo secundario en «Más opciones»; no se quitó ninguna opción. También las de Patrones, Alinear, Malla y Ensamblar.
- **Aspecto:** el relieve y el corte de imagen se ven en gris porque todavía no se dibujan.
- **Boceto, medidas:** Enter con la caja de medida vacía usa la medida de donde está el mouse.
- **Bocetos grandes:** con 400 curvas, arrastrar y mover la vista van bastante más fluidos.
- **Boceto, tarjetas:** muestran lo principal y el resto en «Más opciones». Mover/copiar tiene flechas en el centro de lo elegido para arrastrarlo sin fijar un punto base.
- **Boceto, contornos nuevos:** si un contorno nuevo no entra en la pieza, avisa en qué paso elegirlo.
- **Bobina fina más liviana:** la vista de una Bobina de sección chica (Ø20, 2 mm, 5 vueltas) usa 39 000 triángulos en vez de 93 000, con brillos más lisos; con dos en la escena, Deshacer y Rehacer bajan de 2,9 a 0,6 s y después a unos 0,17 s (Windows; el primer Deshacer 0,56 s). Pasar el mouse por primera vez ya no traba la ventana.
- **Bocetos › desfase de una spline larga:** cambiar la cota del desfase de una spline de 150 puntos tarda 1,9 s (antes 5,6 s) y con 400 puntos 9,4 s (antes 20,9 s) (Linux). Y si ninguna cota ni restricción usa la copia, ya no traba la app: 150 puntos 2,4 → 0,02 s y 400 puntos 10,6 → 0,06 s (Linux). Con la copia usada por una medida, o arrastrando un punto de la spline, casi no traba: con 150 puntos, de 2–20 s a menos de 0,2 s (Linux).
- **Repujado:** el panel muestra lo principal (tipo, perfiles, caras, profundidad y envolver) y deja invertir, cadena tangente, desfases y giro en «Más opciones».
- **Atajos de teclado:** los comandos que se llaman igual (por ejemplo tres «Simetría») ahora muestran dónde viven, como «Simetría (Boceto › Restricciones)», y se pueden buscar por esa área.
- **Tarjetas de comandos › accesibilidad:** un lector de pantalla ahora dice el nombre de cada campo (Ancho, Largo, Alto…) y el botón «?» de ayuda se alcanza con la tecla Tab, después de Cancelar.
- **Recorte para impresión 3D:** se quitaron de la cinta los espacios de trabajo vacíos (Diseño generativo, Fabricación y Electrónica) y Sustainability Insights (huella de carbono) de Inspeccionar, las fuentes de una línea .shx de AutoCAD (las tres de OmniCAD siguen) y la chapa metálica entera (pestañas, pliegues, desplegado y su pestaña de la cinta). Un proyecto viejo con pasos de chapa avisa «OmniCAD ya no tiene chapa metálica».
- **Patrón (Sólido › Crear y Superficie › Crear):** el submenú Patrón (rectangular, circular, trayectoria, en puntos y Multitransformación) salió de la cinta y del buscador; lo reemplaza el plugin de fábrica Patrones PRO (rectangular, circular y trayectoria, con las copias a la vista y manejo directo), que ocupa su botón. Los diseños viejos con patrones abren igual y se siguen editando; en puntos y Multitransformación volverán con una actualización del plugin.
- **Identidad visual nueva:** el logotipo y el ícono de OmniCAD son el cubo esmeralda (en la ventana, la barra de tareas, el instalador y la portada de arranque), y el eslogan es «Diseñá, creá. Dale vida a tus ideas.».
- **Plugins:** cada plugin es una tarjeta con su versión, si está autorizado y su descripción siempre a la vista; se activa con un interruptor, se busca por nombre y los botones menos usados están en «Más opciones».
- **Mover/copiar:** la tríada nace en el centro del cuerpo elegido (o del conjunto), no donde hiciste clic.
- **Mover/copiar › Definir punto de giro:** mientras lo elegís, la tríada no se mueve; solo se ofrecen los puntos que se ven desde la vista, y un cilindro ofrece también los puntos de cuadrante de sus círculos y el centro del eje.
- **Mover/copiar:** el original se ve con una caja punteada fina y una sola guía por eje; la tríada toma el color de Preferencias › Asas.
- **Mover componentes:** con los contactos prendidos, el aviso de choque aparece mientras arrastrás, no solo al soltar.
- **Mover/copiar:** las teclas que mueven la pieza con la tarjeta abierta (flechas y RePág/AvPág) se pueden cambiar en Preferencias › Atajos.
- **Tema › Identidad (nuevo):** verde azulado de marca (#007F78) sobre fondo oscuro (#20262E), con derivados claros de la misma paleta para que todo se lea (los textos dejan de salir azules). Los temas anteriores quedan intactos y se pueden seguir eligiendo en Preferencias › General.
- **Tarjetas de comando:** las esquinas ahora son redondeadas (radio mediano), los campos y botones llevan el mismo radio con más aire y anillo de foco en el color de acento, la cabecera muestra el ícono en una insignia suave, en todas las tarjetas flotantes (comandos, herramienta de boceto, patrón, simetría y render). El Navegador también va como tarjeta flotante redondeada, y campos, botones, grupos y listas llevan radio en toda la interfaz; los botones de solo texto (diálogos, preferencias y el selector de plano) llevan la misma cara con borde y fondo en toda la app.
- **Preferencia › General:** el árbol de páginas y el contenido van como tarjetas flotantes redondeadas, el buscador queda inset y los botones en una banda de pie separada. General conserva solo los ajustes de cada día; lo técnico (ViewCube, agentes IA) vive en su subpágina Avanzado, las casillas se ven encendidas de un vistazo y Aplicar y Cancelar llevan la misma caja que en las tarjetas.
- **Cinta:** la barra flota con marco redondeado sobre la ventana, cada grupo es su propia tarjeta separada (sin línea divisoria), la pestaña activa va en píldora y el Asistente IA queda destacado a la derecha. Los menús de grupo abren como tarjeta flotante en dos columnas por secciones, divididas entre sí, sin scroll, conservando el ⋮ de anclar (también al recorrerlo con el teclado) y el arrastre a un grupo; los grupos se acomodan a la izquierda en una fila predecible, juntos y en orden, y el fondo de cada grupo va translúcido al 40 % sobre la barra. Si la ventana no alcanza para todo, los botones se ocultan de a uno desde el final de cada grupo (respetando los anclados) en vez de grupos enteros. Los íconos llevan contorno más marcado para leerse a tamaño chico.
- **Tarjetas de Extruir y Prisma rectangular:** muestran solo lo principal (la conicidad sigue a la vista) y el resto queda en «Más opciones», salvo los de Extruir para elegir en el dibujo, que quedan siempre a la vista; Aceptar va a la derecha de Cancelar.
- **Cubo de orientación:** al hacer clic en una cara, arista o vértice, la pieza gira sin cambiar el zoom ni el punto que mirabas; «Ajustar» sigue encuadrando. Las transiciones de vista duran 150 ms.
- **Elegir plano de boceto:** tres botones (Superior XY, Frontal XZ, Lateral YZ) para elegirlo por nombre, el origen se marca en naranja, los planos son más fáciles de clicar y, sin piezas, la vista vuelve al origen; Esc devuelve la vista anterior.
- **Medidas del comando:** las cajas de valor ya no quedan bajo la tarjeta del comando, el cubo ni la barra, tampoco con letra grande en ventana chica.
- **Insertar componente:** un diseño insertado entra con sus subcomponentes, uniones y nombres, y cuelga del componente activo y conserva su color, acabado, aspecto y aspectos por cara (antes entraba como un solo componente suelto en la raíz).
- **Mover/copiar:** la tarjeta muestra solo lo esencial (objeto, tipo, puntos o eje); distancia, ángulos y «Crear copia» están en «Más opciones», y los valores se siguen editando en la caja del dibujo.
- **Plugins nativos:** instalar un plugin ya no guarda una segunda copia del paquete en disco (hasta 8 GiB de más); las copias de instalaciones anteriores se borran al abrir OmniCAD.
- **Un solo motor 3D:** Preferencias ya no tiene la sección «Geometría»; OmniCAD usa solo OpenCascade, y los diseños guardados con el otro motor abren normal.
- **Plugins:** un archivo que usa un plugin que no tenés activo ahora abre igual y se ve como lo guardaste; ese paso queda congelado y vuelve a calcularse al activar el plugin.
- **Solevación:** una solevación cerrada (por ejemplo cuatro círculos en anillo) ya no se rechaza por un cruce falso; si el kernel no puede solevar, el aviso dice qué probar; el Ángulo de despegue ya no tiene signo (−30° da lo mismo que 30°): antes un ángulo negativo iba hacia adentro y los archivos que lo tengan ahora abren con la solevación hacia afuera; su anillo va de 0° a 90°. La vista previa de un codo entre dos planos que se cruzan baja de ~85 a ~47 ms (Windows). Muchos perfiles que van girando más de 90° en total ya dan la pieza; «Tangente» y «Suave» contra un cilindro ya no dejan caras diminutas al unir y la pieza se puede vaciar.
- **Engrosar superficies:** la solevación de círculo a rectángulo de la prueba baja de 9,9 a 2,6 s (Windows) sin perder la comprobación de cruces.
- **Navegador y tarjetas:** íconos distintos para sólidos, superficies y mallas; el Navegador indica si la superficie está abierta o cerrada y cuántos triángulos tiene la malla.
- **Voronoi orgánico:** más rápido, con celdas de tamaños distintos y pared mínima garantizada para imprimir.
- **Voronoi 3D:** sale en una sola pieza, y Unir y Cortar con otros cuerpos andan.
- **Asistente IA:** el renglón de tokens dice cuántos son de caché (cuestan ~10 %): un cubo con Claude Code son 142 mil de entrada, 128 mil de caché.
- **Cinta del boceto:** Crear y Modificar muestran más herramientas con nombre.
- **Botones de vista:** órbita, encuadre, zoom y las opciones de pantalla están siempre abajo a la derecha.
- **Barra de abajo:** una sola franja en lugar de dos; los avisos largos se leen enteros.

### Corregido
- **Plugins › tarjetas que quedan abiertas:** si escribís un texto o un número y hacés clic enseguida en el dibujo, ya sale lo recién escrito (antes salía lo anterior, por ejemplo en Anotaciones › Texto).
- **Asistente IA:** con OpenCode 2 vuelve a poder usar las herramientas de OmniCAD (antes no le llegaba ninguna y no podía hacer nada).
- **Exportar malla:** una pieza maciza ya no sale con huecos sin avisar (STL, 3MF, OBJ y glTF): se vuelve a mallar hasta que cierre y, si no se puede, se guarda igual y avisa cuál quedó abierta.
- **Vaciado:** al vaciar un contorno de spline ya no quedan escaloncitos de micrones en las paredes, que hacían salir la pieza con huecos al exportarla.
- **Vaciado, cortes después:** cortar varias veces o hacer varios agujeros en una pieza vaciada de contorno curvo ya no agrega ni deja material sin avisar, tampoco si la pieza está girada, y el volumen que muestra la app es el de la pieza.
- **Calcomanía:** la imagen se ve en la cara mientras se coloca, sin esperas al aceptar ni avisos falsos, y el tamaño sigue al mouse.
- **Calcomanía:** la imagen gira, se mueve y cambia de tamaño con la pieza, y no se corre al cortar o agrandar la cara; lo guardado antes queda igual.
- **Calcomanía:** al mover, girar, copiar o repetir una pieza, la vista previa muestra la imagen donde va a quedar.
- **Calcomanía:** las copias de Patrones PRO y las dos mitades de Cortar y unir llevan la imagen, el color y el material de la pieza (la imagen, hasta en 1000 copias; si alguna queda sin ella, un aviso dice cuántas); en un diseño guardado, sus copias pasan a verse así.
- **Calcomanía y Lienzo:** elegir una imagen grande, o enorme, ya no traba la ventana ni da error; si no se puede mostrar, lo dice y no deja aceptar.
- **Vaciado:** en Windows, el de algunas solevaciones ya no da error según la corrida ni con la PC ocupada.
- **Bocetos, avisos:** una cota con 0, negativa o enorme dice el motivo al lado de la caja; el menú radial dice por qué una opción está en gris; la copia de un desfase que no queda exacta lo avisa.
- **Bocetos, arrastrar y borrar:** un arrastre imposible ya no deja el dibujo en conflicto ni da vuelta una ranura de arco, y al borrar una simetría la otra mitad queda quieta.
- **Bocetos, cotas:** el empalme entre línea y arco conserva la cota de largo, y un ángulo escrito con un parámetro sigue valiendo cuando el parámetro cambia.
- **Bocetos, elegir plano:** al crear un boceto, un clic en el nombre de un plano lo elige.
- **Bocetos, limpiar:** un dibujo con 10.000 líneas repetidas se limpia en 1,2 s (antes ~30 s).
- **Bocetos sobre caras curvas:** el relleno del dibujo sigue a la pieza al cambiar sus medidas, y después de una extrusión grande un agente puede seguir leyéndolo.
- **Plugins:** lo que un plugin dibujó sobre una cara curva sigue envuelto y sigue los cambios de la pieza al abrir el proyecto sin el plugin.
- **Selección:** con Prioridad de componente, un clic elige el componente entero.
- **Bocetos:** editar un boceto guardado antes ya no lo deja en conflicto ni le corre puntos.
- **Bocetos:** después de empalmar o biselar líneas que no se tocaban, cambiar la medida de una sigue alargándola o acortándola.
- **Bocetos:** el ángulo escrito al dibujar una línea se respeta con todos sus decimales.
- **Bocetos:** la medida de un punto a la punta de una curva libre ahora mide hasta la punta.
- **Bocetos:** los textos y objetos vectoriales con fórmula cambian apenas editás la cota, sin terminar el boceto.
- **Bocetos:** Ctrl+Mayús+Z ahora rehace dentro del boceto.
- **Bocetos, boceto vacío:** pide elegir una herramienta en vez de decir «Totalmente restringido».
- **Cubo de orientación:** su menú suma «Ajustar la vista» y las zonas para hacer clic son más grandes.
- **Splines recortadas:** «Restringir automáticamente» y la cuenta de lo que falta fijar ya no toman puntos que no se ven.
- **Agentes (MCP y CLI):** mover un punto de una curva con desfase encadenado ya no corre la curva original.
- **Combinar, Extruir y Agujero:** algunos cortes buenos se rechazaban con «da un imposible» y ahora salen.
- **Vaciado:** ya no dice que salió bien cuando deja un lado sin vaciar o la pieza casi maciza; quitar la punta de un perno o nervio fino ya no deja el hueco mal calculado, y junto a biseles en la boca no quedan tiras de pared más finas que la pedida.
- **Vaciado:** piezas con agujeros abocardados, rincones entrantes, una cadena tangente larga o un mango redondeado ahora se vacían.
- **Vaciado de placas con relieve:** ahora sale en segundos donde antes daba error o quedaba casi maciza.
- **Cortar y unir:** en una ventana chica ya se ven el ancho y la profundidad sin bajar.
- **Extrusión delgada:** una pared más gruesa que la curva ahora sale recortada; si no se puede, lo dice en un renglón.
- **Bocetos:** al terminar una spline con doble clic ya no queda un punto de más encimado al último, que impedía extruirla como pared delgada.
- **Patrones y Simetría:** ya repiten un relieve o un grabado hecho sobre una cara curva; con Patrones, también un agujero o un corte sobre la misma pieza.
- **Patrones:** en una pared curva abierta ya no quedan copias en el aire pasado el borde.
- **Solevación, diseños guardados:** uno de la 0.4.0 con «Dirección» vuelve a abrir con la misma pieza y lo avisa; si al abrirlo en otra computadora la pared se cruza, avisa en vez de fallar.
- **Vaciado hacia afuera:** las piezas con esquinas que no son de 90° quedan con esquinas vivas, con el borde empalmado la pared cierra el labio, y ya salen cúpulas, casquetes, cuñas y conos. Un agujero más chico que la pared ahora se tapa en vez de quedar más angosto.
- **Vaciado y empalmes:** ya sale cuando la pared mide lo mismo que un empalme o más; la esquina de adentro queda viva.
- **Vaciado de partes finas:** un perno, nervio o taco más fino que dos paredes queda macizo y el techo de adentro sale plano.
- **Vaciado de solevaciones:** salen huecas las de elipses que giran, las de condición de dirección (en segundos en vez de cortarse a los 90 s) y las de un solo riel unidas a otra pieza (hacia adentro); con rieles la pared queda del espesor pedido.
- **Vaciado de resortes:** los de varias vueltas ahora salen huecos (hacia adentro).
- **Crear boceto:** avisa cuando la cara curva tocada no sirve, y el clic ya no entra al plano de atrás.
- **Mover y girar en el boceto:** una figura acotada desde el origen ya no vuelve a su lugar.
- **Cotas en el boceto:** cambiar el apotema o el lado de un polígono lo agranda sin girarlo; en un rectángulo casi vertical u horizontal, la distancia entre esquinas lo inclina en vez de alargarlo varias veces.
- **Línea:** al seguir una línea se puede escribir un ángulo negativo o de más de 180°.
- **Avisos de abajo:** en ventanas chicas con la letra grande, los avisos del boceto son más cortos y se leen enteros.
- **Bocetos, tangente:** al arrastrar una línea tangente a una curva libre, el punto de contacto ya no salta de un lado a otro.
- **Desfase en el boceto:** arrastrar una curva con desfase es mucho más fluido, sus otros puntos se quedan quietos, la forma no salta al soltar, avisa si la copia se cruza y sigue todo el contorno unido con Coincidente.
- **Bocetos, restricciones en conflicto:** concéntrica, tangente, paralela y cotas de ángulo que chocan avisan sin aplastar círculos ni líneas; el dibujo queda como estaba.
- **Cotas:** la medida escrita queda puesta al hacer clic afuera, cambiar el ancho o el alto deja quieto un lado, cada cota muestra su nombre y ninguna queda por debajo de 0,001 mm ni fuera de la pantalla.
- **Boceto en pulgadas:** en documentos en pulgadas, las cotas, las cajas de medida, las tarjetas y los avisos (cotas, desfase, redondeo, espiral, texto) muestran y leen pulgadas.
- **Espejar, girar, mover y patrones en el boceto:** ya no se deshacen las cotas ni se corren el origen, el centro, los empalmes de las copias o la figura original.
- **Spline:** recortarla o partirla ya no la llena de puntos, y con simetría o patrón las manijas quedan iguales a la original.
- **Boceto 3D:** se puede cambiar el ángulo entre líneas paralelas; no admite radios imposibles ni cosas creadas después; lo que ahí no sirve se ve en gris.
- **Proyectar:** el perfil giratorio sigue al modelo y se elige el eje con un clic; re-vincular admite planos, ejes y puntos de trabajo.
- **Boceto en ventana chica o letra grande:** las tarjetas, los avisos y «Qué choca» ya no se tapan ni se cortan donde había lugar.
- **Bocetos, velocidad:** cotas a círculos y arcos (45 → 12 ms) y tangencias con curvas libres (103 → 13 ms) responden mucho más rápido.
- **Plugins (Windows):** ya no fallan al azar al arrancar con «DLL load failed».
- **Agujero:** los proyectos guardados con un punto fuera de la cara vuelven a abrir con sus agujeros y un aviso.
- **Escala:** cambiar los factores de una escala no uniforme ya no rompe los pasos de después, y las caras planas siguen siendo planas.
- **Empalme y chaflán:** con «Cadena tangente» apagada modifican solo la arista elegida, en sólidos y en superficies.
- **Empalme y chaflán:** si un paso anterior parte en dos la arista elegida, toman los dos tramos.
- **Empalme:** elegir las aristas paralelas a un eje ya no toma la costura de los agujeros.
- **Empalme:** G2 y asimétrico en el borde de un hueco ya no agregan material donde deben quitarlo.
- **Nervio:** avisa cuando el grosor pasa el cuerpo y el nervio sobresale.
- **Solevación:** «Tramos rectos» y «Aristas tangentes» quedan en gris, con su motivo, cuando no se pueden usar.
- **Cajitas de valor:** la principal no desaparece cuando queda fuera de la vista; lo que se teclea ya no cae en la cantidad.
- **Renderizar sin placa de video:** en vez de un error en inglés, dice que el render en el lienzo no está disponible y lo muestra en gris.
- **Selección:** al deshacer o cambiar el historial, el resaltado y la medida de lo elegido muestran el cuerpo como quedó.
- **Primer arranque:** la app ya no espera a los plugins la primera vez: sus botones salen en gris y se habilitan solos.
- **Plugins (Windows):** con OmniCAD instalado para todos los usuarios, los plugins aislados arrancan sin permisos de administrador.
- **Tarjetas:** la guía «Elegí: …» nombra el campo que estás tocando.
- **Plugins › botones sobre la vista:** un texto largo se corta con «…» en vez de borrar toda la vista previa.
- **Plugins › campo de cara plana:** al tocar una cara curva dice por qué no se puede elegir.
- **Documentos recuperados:** la columna Carpeta se ve entera y muestra la ruta completa al apoyar el mouse.
- **Historial:** con muchos pasos queda separado del botón de unidades.
- **Tarjetas, campos de número entero:** las flechitas para subir y bajar ya se ven.
- **Plugins › errores en la tarjeta:** un motivo largo se puede leer entero al apoyar el mouse sobre el mensaje.
- **Plugins › colores de la tarjeta:** el blanco se distingue en el tema claro y cada color dice su nombre al apoyar el mouse.
- **Tarjetas de plugins:** el número que tecleás queda como lo escribiste y dice por qué no vale, Aceptar queda gris si falta algo, un rótulo largo ya no borra la vista previa y una expresión mal escrita se explica en claro.
- **Actualizar plugins:** si la versión nueva pide más permisos, ahora los muestra y deja aceptarlos o no.
- **Avisos al abrir el programa:** si algo falla (un plugin no carga), el aviso se ve en Inicio y no se apaga solo.
- **Guardar:** el diálogo abre en Documentos o en la carpeta del último proyecto.
- **Abrir sin placa de video:** en máquinas virtuales, escritorio remoto o un Windows recién instalado abre bien a la primera.
- **Solevación con un riel:** en un codo la sección ahora gira siguiendo el riel (antes la pieza salía un 14 % más chica), y avisa cuando el riel tuerce la sección y la angosta. Si el riel hace girar la sección la pieza ya no se angosta de más, y con dos o más rieles la sección gira con el codo. Entre 45 y 135 grados las esquinas salen bien, los agujeros giran con la pieza y los giros de más de 90 grados ya no fallan. Tres perfiles con el del medio más angosto sobre una línea central curva ya se crean.
- **Vaciado:** ya no entrega una pieza con bordes abiertos.
- **Referencias al editar:** al cambiar una medida, un patrón o un corte anterior, los empalmes, chaflanes, vaciados, agujeros y bocetos siguen en la misma cara o arista, o el paso avisa. Un diseño guardado con la versión anterior conserva el aviso «Revisá» al abrirlo.
- **Aviso «Revisá»:** si un paso pide que lo revises y está bien, abrirlo y aceptar quita el aviso.
- **Chaflán y empalme en bocetos:** cambiar el tamaño o el ancho ya no agranda, achica ni deforma la figura, y un tamaño que no entra en el lado avisa y deja el dibujo como estaba. Lo ya guardado se abre igual que antes.
- **Plugins en Linux:** un plugin aislado ya puede leer y guardar el archivo que elegís en su tarjeta.
- **Plugins, tus archivos:** un plugin ya no puede hacer que otro lea un archivo que no elegiste para ese otro.
- **Probar plugins:** `omnicad plugin-test` y un agente aceptan rutas relativas.
- **Licencias:** la app instalada ya trae las licencias de NumPy, SciPy y Pillow.
- **Documentos recuperados:** al abrir el programa la ventana ya no queda a medio pintar detrás del aviso.
- **Avisos al abrir:** el aviso «Revisá» de un paso vuelve al abrir el proyecto.
- **Solevación cerrada:** con perfiles distintos (círculo y cuadrado) ya no falla de a ratos; con línea central avisa si la pared queda muy fina.
- **Vaciado sobre una Solevación «Suave»:** con peso alto ya no deja la pieza cruzada, e Inspeccionar no marca cruces que no existen.
- **Limpiar geometría:** también limpia líneas horizontales y verticales repetidas y copias dibujadas sobre una línea acotada.
- **Cotas:** se puede usar la medida informativa del alto para el ancho; en un rectángulo de 3 puntos cambiar el ancho no mueve el alto; las cotas de objetos vectoriales los acompañan al moverlos y la línea llega hasta el texto.
- **Boceto, detalles:** el Círculo de 3 puntos se ve antes del tercer clic, al cortar una línea se vuelve a pedir el primer punto y con letra grande las tarjetas se leen enteras.
- **Boceto 3D:** los submenús sin nada usable salen en gris, la herramienta elegida se lee entera y no hay un segundo cursor.
- **Deshacer y rehacer un desfase:** después de arrastrar una curva con desfase ya no dejan la aplicación colgada.
- **Solevación que avisa:** dice cuando las esquinas salen redondeadas, rechaza rieles que dejan la pared del tubo en cero, y la cerrada se revisa mucho más rápido (30 s → 1,4 s en un anillo con agujero, Linux).
- **Solevación por MCP y CLI:** los pasos nuevos o editados usan las mismas reglas que la ventana.
- **Editar un paso:** Aceptar sin cambiar nada ya no modifica una Solevación guardada por una versión anterior.
- **Boceto, medidas que no sirven:** el clic ya no crea la figura con la medida del mouse (en el círculo de 2 tangentes vale el radio escrito) y una cota demasiado chica ya no se acepta para mostrarse como «0 mm».
- **Boceto, huecos en las esquinas:** «Limpiar geometría» también los cierra donde llega una línea central o de construcción.
- **Resultados iguales en cualquier PC:** con la PC cargada, Vaciado, Engrosar y Empalme ya no fallan ni cambian; si algo se corta por tiempo o memoria, se dice.
- **Plugins (Windows):** ya no se detienen con «no respondió en 30 s» al lanzar un trabajo, dar un error o usar archivos temporales, y cargan también donde antes no abrían.
- **Solevación Tangente o Suave entre círculos:** la pieza sale limpia al unir y se puede vaciar.
- **Solevación angostada:** ahora avisa cuando la pared queda muy angosta entre perfiles.
- **Vaciado:** ya no dice que salió bien cuando la pieza queda maciza o mala (avisa y la deja como estaba), y un vaciado de malla guardado antes sin hueco vuelve a abrir con aviso. Tampoco deja la pieza partida en dos al vaciar sobre una Solevación «Suave» con peso alto.
- **Mover/copiar de punto a punto:** tocar una cara o una arista toma un punto (vértice, medio, centro o centro de un hueco), que se ve marcado antes del clic.
- **Boceto, números y figuras:** escribir un número con una figura a medias ya no la cancela, y una medida demasiado chica avisa «Muy chica» en vez de crear una figura de 0 mm.
- **Boceto, cotas:** la cota de ángulo aparece junto a su línea, y lo que cierra un círculo con una medida de referencia avisa en el momento, no al terminar el boceto.
- **Boceto 3D, ángulos:** al cambiar el ángulo entre dos líneas gira solo la más nueva y ninguna cambia de largo.
- **Boceto, tarjetas:** la de objetos vectoriales ya no queda en pantalla al terminar ni corta botones con letra grande, y la del texto no tapa el dibujo en ventana chica.
- **Editar cotas:** un empalme o un agujero hecho después ya no salta a otra arista o cara sin avisar; en diseños guardados antes, el paso avisa si pudo haber tomado otra.
- **Cotas:** con la vista alejada, los números de dos cotas vecinas ya no se enciman.
- **Agujero por referencias:** ahora se lee la arista elegida y de qué cuerpo es.
- **Navegador y objetos vectoriales:** con la letra agrandada el Navegador se ensancha y no corta los nombres; la fila elegida ya no deja un bloque de color suelto y el panel de vectores muestra su ícono.
- **Restricción de componentes:** los límites vacíos ya no aparecen marcados como error.
- **Solevación con raíles:** las esquinas y los lados rectos de los perfiles ya no se redondean, y con varios raíles el volumen queda a menos de 1 % de lo esperado en las piezas medidas. El Empalme y el Vaciado vuelven a andar sobre esas piezas.
- **Solevación cerrada:** el anillo queda liso, sin quiebre en el primer perfil. El ancho y el camino entre un perfil y el siguiente salen bien.
- **Solevación, diseños guardados antes:** los que tienen raíles o son cerrados vuelven a abrir con la misma forma. Uno guardado antes avisa si algo se calcula distinto, y una línea central que rompe la pared de un tubo da error en vez de dejarlo abierto.
- **Solevación:** una línea central muy curva ya da la pieza; «Aristas tangentes › Fusionar» deja una sola cara en perfiles como la ranura; si los raíles angostan la pieza más que un agujero, o «Tramos rectos» no se puede usar con raíl o línea central, lo avisa. Al reordenar o quitar perfiles, la condición de cada uno se va con él, y los errores dicen qué campo o qué perfil corregir. Un perfil con esquinas sobre una línea así ya no sale retorcido. Con perfiles que giran mucho la pared ya no sale abollada. «Fusionar» también une formas de distinta proporción y con rieles, y la pieza se puede vaciar; si unirlas deformaría la pared, queda como «Mantener».
- **Análisis de isocurvas:** una isocurva ya no se dibuja por encima de un agujero chico.
- **Vaciado de malla:** si el espesor no deja hueco, lo dice y deja la pieza como estaba, en vez de entregar una malla rota.
- **DXF y SVG:** OmniCAD avisa si una curva cambia al exportar a DXF o si un adjunto no entra entero.
- **Cinta:** los submenús que andan ya no dicen «No disponible» al pasar el mouse. Y al elegir una herramienta desde un submenú se cierra todo el menú: el primer clic en el dibujo ya dibuja.
- **Letra grande:** el título de los avisos y las opciones de los desplegables ya no salen cortados.
- **Cotas:** una cota que termina citándose a sí misma se rechaza al escribirla, con su motivo; si un boceto no se puede terminar, la cota culpable queda en rojo. También se avisa al escribirla si usa otra «solo informa» que mide su misma figura, y las que usan un parámetro salido de otra cota se actualizan al instante.
- **Texto y Deshacer en bocetos:** un solo Deshacer vuelve el texto anterior, dentro o fuera del boceto, y Deshacer y Rehacer ya no dejan el dibujo corrido unas milésimas.
- **Bocetos:** terminar un boceto en el que renombraste una cota o cambiaste un texto ya no traba la ventana en proyectos pesados.
- **Volumen:** las solevaciones de muchos tramos o con condición de borde informan el volumen real.
- **Solevación, agujeros y línea central:** los agujeros de los perfiles se hacen siempre, también con raíl, línea central o punta, y si un perfil tiene distinta cantidad lo avisa (antes salía macizo o la app se cerraba). Una línea central más larga que los perfiles ya no alarga la pieza, y si no llega hasta ellos lo avisa. Un diseño guardado antes abre con la misma pieza y avisa qué agujeros o línea central no se aplicaron.
- **Documentos en pulgadas:** en las tarjetas, un número sin unidad ya vale en pulgadas, como en el boceto; y la barra de escala de la vista 3D muestra pulgadas o cm si el diseño está en esas unidades.
- **Abrir un diseño:** se ve con el estilo visual, la luz y la cámara que tenía guardados, y los bocetos de un .f3d entran ocultos y ya no tapan el modelo.
- **Preferencias, buscador y atajos:** el buscador encuentra los temas por su nombre y marca la opción hallada; en Atajos alcanza con hacer clic en un comando y pulsar la tecla.
- **Abrir archivos con muchos cuerpos:** armar la malla en pantalla de cuerpos ya calculados tarda menos de la mitad: de 4,8 a 1,8 s en 257 cuerpos (medido en Linux).
- **Vaciado de solevaciones muy onduladas:** el volumen aparece en segundos y elegir el cuerpo ya no traba la ventana.
- **Render:** una ruta que empieza con «~» guarda la imagen en tu carpeta personal.
- **Ventana en blanco (Windows):** si la placa de video no muestra la ventana, OmniCAD se da cuenta, se vuelve a abrir solo y dibuja con el procesador. También se elige en Preferencias › Gráficos.
- **Menú radial:** «Aceptar» termina lo que está a medias en vez de descartarlo; si faltan puntos, avisa.
- **Guardar y exportar:** si escribís el nombre sin extensión, OmniCAD ya no reemplaza un archivo sin preguntar (proyecto, malla, exportar, dibujo, render y video).
- **Computadoras de muchos núcleos:** OmniCAD ya no reparte sus cuentas cortas entre todos los núcleos, que se quedaban esperándose: una de esas cuentas pasa de 3,1 a 0,2 ms (Windows) y el programa reserva menos memoria.
- **Íconos:** algunos ya no salen más chicos de golpe.
- **Boceto, valores escritos:** un valor rechazado se marca en rojo, el ángulo escrito queda como cota, la ranura total muestra su largo y lo conserva al cambiar el ancho, sin que la medida quede encima del borde, y Esc corta los arrastres.
- **Boceto, paleta y tarjetas:** se leen enteras con letra grande, dicen qué choca en un renglón, tienen ayuda «?», palabras simples (también en las cotas, las restricciones automáticas y «Terminar y restringir») y Aceptar a la derecha; «Qué choca» está en el menú de restricciones. La Paleta de boceto ya no tapa Aceptar ni Cancelar; el clic derecho no descarta lo armado en una tarjeta (abre el menú con «Aceptar» y «Cancelar»); y «Seleccionar perfiles CAD» queda a la vista mientras está activo y se apaga con Esc.
- **Boceto, cálculo:** empalmar paralelas, limpiar splines, poner tangencias y partir arcos dejan de fallar o de agregar de más, y un archivo dañado avisa las curvas que quitó.
- **Desfase:** la copia de un objeto movido queda junto al original, y una distancia casi cero se rechaza.
- **Cerrar una ventana:** en Linux la app ya no puede cerrarse sola poco después de cerrar una ventana.
- **Boceto 3D:** cambiar de herramienta ya no usa clics viejos, Supr borra lo elegido en un solo paso de deshacer y se puede dibujar junto a las asas. Elegir una herramienta en la cinta o por atajo ya dibuja esa figura, y con Seleccionar o Esc se puede elegir y borrar.
- **Boceto 3D › Agregar:** hace la figura elegida y el Largo acepta coma, unidades y parámetros.
- **Arco:** con un barrido escrito de más de 180° ya no queda una cota con otro número.
- **Importar:** los SVG y DXF grandes entran al boceto en segundos en vez de minutos; 2.000 textos de un DXF, 1,8 → 0,3 s. Los contornos casi cerrados cierran y las curvas abiertas salen abiertas.
- **Importar DXF y SVG, formas:** los arcos de las polilíneas y las elipses entran como arcos y elipses, el SVG compactado abre y se avisa lo que no se trae (textos, estilos por clase).
- **Importar sin pasarse del límite:** escalar, ajustar o mover lo importado ya no pasa del máximo de 1 km.
- **Importar .f3d:** avisa las aristas de los perfiles que no pudo traer.
- **Bocetos, grados de libertad:** se cuentan bien en piezas muy grandes, muy chicas y en Boceto 3D.
- **Restringir automáticamente:** ya no iguala medidas distintas.
- **Splines con Simetría:** insertar un punto, abrir, cerrar o cambiar el grado avisa en vez de romper la relación.
- **Agentes, bocetos:** recortar, partir y el arco tangente aceptan el punto redondeado que devuelve la API; crear un boceto por descripción rechaza los datos que no usa en vez de ignorarlos, y en el resto de las herramientas lo que antes se perdía sin decir nada ahora se rechaza o avisa.
- **Extruir en dos lados:** con «hasta objeto» detrás del perfil, el otro lado ahora sale para el lado contrario en vez de perderse.
- **Mensajes de Extruir, Agujero, Engrosar, Recortar y Patrón:** dicen qué pasa y qué cambiar; la inclinación de 89° ya entra, y el patrón circular avisa si las copias quedan encimadas.
- **Texto y SVG › herramientas sobre las caras:** con algunas fuentes (como Arsenal SC) o dibujos SVG, «Cara de desfase» y la selección en cadena ya no fallan con un mensaje en inglés.
- **Reconocer funciones › rehacer:** en piezas con miles de caras (por ejemplo una Voronoi) termina mucho antes: en una de 2.400 caras, de 403 a 76 segundos.
- **Voronoi orgánico y celosía de relleno:** la misma pieza da la misma celosía esté donde esté. Al recalcular un proyecto anterior, las celdas pueden quedar repartidas de otra forma.
- **Vista 3D › tubos y bobinas:** la tapa de un extremo ya no se dibuja al revés.
- **STEP e IGES dañados:** si el lector se queda sin terminar, OmniCAD lo corta al minuto (más tiempo en archivos grandes) y avisa en un renglón, en vez de esperar 15 minutos.
- **Procesos que quedaban colgados:** si OmniCAD se cierra de golpe mientras calcula aparte (por ejemplo leyendo un STEP dañado), ese cálculo termina solo en vez de seguir ocupando un núcleo.
- **Caja de medida junto a la flecha:** lo que tecleás ya no se pierde al hacer clic en Aceptar o en la vista sin apretar Enter, y con el teclado en la vista «15» ya no queda en «5».
- **Ranura de arco:** el ancho que escribís es el que sale, también con anchos grandes; si no entra, el aviso dice el máximo. Cambiar el ancho ya no mueve el recorrido.
- **Medidas al dibujar:** podés escribir nombres de parámetros; una letra ya no te saca del boceto. Con la caja a la vista, todas las letras van a la caja; para cambiar de herramienta, primero Esc. Un solo Esc cierra la caja y cancela la figura a medias.
- **Cajas de medida:** ya no traban la herramienta ni pierden lo escrito al hacer clic afuera.
- **Teclas al arrastrar:** Supr y Ctrl+Z ya no dan error ni deshacen de más.
- **Qué choca (F5):** funciona también con la herramienta Cota.
- **Desfase:** si no entra, lo dice y no deja restos.
- **Empalme y chaflán:** una cota de largo ya no pasa a medir otra cosa, y un radio muy grande ya no da vuelta la línea.
- **Espejar:** el desfase de una spline queda del lado correcto.
- **Boceto por API (agentes):** girar, borrar cotas, dibujar y ubicar cotas parten de lo que se ve; una pieza acotada ya no se deforma.
- **Cara de desfase:** al achicar un contorno que llega casi en ángulo recto a una pared fija (letras en relieve, por ejemplo) ya no queda una cara finita de más, sin espesor.
- **Arco de punto central:** un barrido negativo va para el otro lado y queda como cota; un barrido 0 se rechaza.
- **Fijar:** lo que se fijó en grupo se suelta de a uno.
- **Arrastrar puntos:** el punto sigue al mouse sin tirones.
- **Buscar subrestringidos:** con un conflicto avisa que hay que resolverlo, en vez de «Totalmente restringido».
- **Splines simétricas:** las manijas se usan sin error y quedan iguales en las dos. La manija también se mueve igual en las espejadas y en las copias de un patrón.
- **Texto en curva:** al copiarlo junto con su curva, la copia sigue a la curva copiada; sin la curva, queda recto.
- **Insertar DXF y SVG:** un archivo que se multiplica da un error en vez de colgar la app. El DXF trae filas y columnas de bloques, textos girados y sus unidades, y avisa lo que no puede traer; el SVG trae las esquinas redondeadas. Si no se puede leer, la tarjeta lo marca como error; si otro programa lo tenía tomado, se lee al soltarlo; los textos centrados, a la derecha o anclados arriba entran donde estaban.
- **Patrones de boceto:** mover, girar, escalar o espejar un patrón completo lo mantiene armado; editarlo ya no borra las líneas unidas a las copias y avisa lo que se pierde. Al girar la línea que guía un patrón rectangular, las copias giran con ella.
- **Boceto, Recortar y Partir:** cortan splines cerradas, no mueven los puntos apoyados en la curva y, si la curva tiene Simetría, hacen el corte pedido y la quitan con un aviso. Si algo falla, el boceto queda como estaba. Junto con Alargar, ven los cruces rasantes y las tangencias con círculos y arcos; Alargar además llega a círculos grandes. Partir o recortar una curva con una tangencia en el medio ya no mueve la otra figura, y una spline de control cerrada vuelve al primer punto.
- **Cota de ángulo:** las líneas giran y conservan su largo. Entre dos líneas sueltas gira solo la que dibujaste última.
- **Tangente:** dos círculos o arcos iguales quedan lado a lado en vez de uno encima del otro.
- **Extruir con ahusado:** si extruís todos los perfiles con ángulo y después sumás al boceto una figura que cruza esos perfiles, la pieza sigue igual que antes (ya no queda partida en dos sólidos pegados por una arista).
- **Abrir proyectos viejos con chapa metálica:** un proyecto con un paso de chapa (que ya no está en OmniCAD) se abre igual: el paso queda sin calcular y marcado con su aviso, el resto se calcula y al guardar el paso no se pierde.
- **Intersecar curvas con una malla:** en vez de un error interno, dice que una malla no sirve y que hay que convertirla antes.
- **Texto:** al cambiar un texto ya extruido (o usado por otro comando), la pieza sigue al texto nuevo; si no puede saber qué letras seguir, avisa.
- **Boceto:** si no se puede guardar al terminar, el editor sigue abierto con todo y dice por qué.
- **Cotas ligadas:** borrar o renombrar una cota que otras usan ya no rompe el boceto; al reabrirlo se mueven en el momento.
- **Engrosar una cara suelta o una solevación ancha:** una sola cara de una superficie lisa (solevación de un círculo a una ranura) ya no falla con «probá menos», y Engrosar de la solevación círculo → rectángulo 245 × 65 da el sólido en vez de «sólido inválido». Engrosar la cadena del filete de una rosca y unirla al eje anda.
- **Desfasar y Engrosar superficies:** revisan su resultado sin la medida lenta de área; el desfase «agudo» de una solevación círculo → rectángulo 245 × 65 tarda 12,1 → 4,0 s y Engrosar de una lámina reglada 1,3 → 0,4 s (Linux, ya en caliente); el resultado es el mismo. Engrosar la solevación círculo → rectángulo revisa los cruces en 1,9 → 1,1 s y tarda 2,4 → 1,9 s (Linux). Desfase «agudo» y Engrosar simétrico de esa solevación, que tardaban y fallaban con «se cruza sola», ahora dan el resultado: hacia adentro 13,2 → 4,6 s y simétrico 18,8 → 6,9 s con la app recién abierta (Linux); un desfase que de verdad se pliega se rechaza en 1 s en vez de 112 s.
- **Barrido › mensajes claros:** cuando un barrido no sale, dice por qué (Paralela que deja el perfil de canto, esquina casi plana) en vez de «sólido inválido»; `edit_feature` acepta los mismos nombres que `sweep`; «Rail» pasó a «Carril».
- **Booleanas:** el común de dos esferas se calcula en una sola pasada.
- **Plugins › avisa cuando no se pueden aislar:** la tarjeta de un plugin instalado como paquete (.whl) dice «Sin aislamiento: …» cuando tu equipo no puede confinarlo (red, programas y archivos abiertos) y «No arranca: …» cuando la carpeta de datos no sirve para correrlo; activar uno nuevo en un equipo así pregunta antes (antes solo si su código parecía usar red o programas), y también al aprobar una rueda que cambió; en Linux, un plugin con red o programas aprobados dice «Sin aislamiento» aunque el equipo sepa aislar, y activarlo o aprobarlo avisa que correrá sin confinar y con acceso a tus archivos. Si no hay disco, memoria o procesos para probar el aislamiento, o la prueba tarda demasiado, ya no se da por perdido: ese arranque se rechaza y se vuelve a probar (antes el plugin corría suelto). Los textos de un plugin en los carteles no se dibujan como HTML.
- **Inspeccionar › Mapa de desviación:** elegir la referencia o cambiar la tolerancia ya no deja la ventana sin responder: el mapa se mide aparte, la tarjeta dice «Calculando el mapa…» y lo pinta al terminar (antes 1,1 a 1,6 s con la ventana quieta; ahora ninguna acción pasa de 100 ms).
- **Área de una superficie con pliegue:** informar el área de una solevación plegada (miles de tramos en una cara) es más rápido porque el control de la malla usa una malla más gruesa (de 1,4 a 0,2 s en la solevación de prueba, Linux; con la PC cargada la malla de antes llegaba a 22 s).
- **Plugins › uno no puede apagar el aislamiento de los demás (Linux):** lo que un plugin deje en su carpeta de trabajo ya no hace fallar la prueba de aislamiento de todos; si su carpeta de trabajo queda ocupada o sin permisos, o el disco está lleno, ese plugin no arranca (el aviso dice qué carpeta revisar) y los demás siguen aislados. Cuando el aislamiento falla, el mensaje dice la etapa y el error del sistema. En Windows, un plugin tampoco puede salir de su aislamiento estropeando su propia carpeta: en vez de correr sin él, no arranca. Y si el disco está lleno o faltan permisos en la carpeta de datos, OmniCAD ya no da por hecho que Windows no sabe aislar: exige igual el aislamiento y lo vuelve a probar.
- **Plugins › cada uno ve lo suyo y se va limpio:** un plugin ya no puede ver los trabajos largos de otro ni sacar una captura de la ventana con los dibujos de los demás; al desinstalar un plugin se borra su carpeta de trabajo y su perfil de Windows, así uno nuevo con el mismo nombre no hereda nada. Una acción de plugin con condición `visible_si` como función ya carga y se describe a los agentes.
- **Objetos vectoriales y texto:** abrir un diseño con varios bocetos de vectores o textos ya no arma el panel de cada uno al cargar (en Windows trababa la ventana unos 800 ms); el panel aparece al elegir el primer objeto, como siempre.
- **Tarjetas › Aceptar con error:** cuando la previa falla (un Agujero con el punto fuera, un Empalme que no entra) el botón Aceptar queda gris en vez de verde sin hacer nada; vuelve a encenderse al corregir el valor.
- **Plugins › motores nativos aislados entre sí:** cada motor nativo corre confinado en su propio perfil de Windows, así el motor de un plugin no puede leer ni reescribir la carpeta de trabajo de otro; y un plugin que pide los dibujos de la vista recibe solo los suyos, no los de los demás.
- **Agujero, cilindro y superficies:** un agujero ubicado por distancias a dos aristas que cae fuera de la cara ahora avisa «El punto queda fuera de la cara» en vez de no cortar nada; un cilindro de alto casi cero da error como la caja; el desfase de una esfera o un cilindro casi hasta el centro (−9,99 mm en radio 10) entra como el del toroide; una solevación de superficie con el punto en el plano del perfil avisa en vez de dar un disco.
- **Sólido › Vaciado:** dejar vacío el espesor ya no se pinta de rojo: usa el valor de la regla de plástico y lo muestra como ayuda.
- **Sólido › Empalme:** elegir la costura de un cilindro dice que esa arista no tiene esquina, en vez de «no pertenecen al cuerpo».
- **Tarjetas:** en Windows, el mensaje de abajo ya no se monta sobre el último campo cuando la explicación ocupa varios renglones, y la flecha del mensaje queda pegada a su texto.
- **Bocetos › spline con muchos puntos:** una spline de ajuste de 2000 puntos ya no pide más de 1 GB de memoria (ahora unos 30 MB) y se arma en menos tiempo; una herramienta o un agente ya no puede colgar la sesión con una spline larga.
- **Bocetos › spline larga con cotas:** mover una spline de 600 puntos con una cota o una restricción ya no se cuelga (la cuenta rápida de 600 puntos pasa de 5 a 0,5 s; con más de 800 vuelve al camino lento de siempre).
- **Bocetos sobre cara curva:** un círculo o una curva mucho más grande que la cara, ya terminado el boceto, ya no se dibuja a metros de la pieza ni arrastra el encuadre: se recorta a la cara como el relleno.
- **Plugins › se limpian solos:** si un plugin termina por su cuenta, los programas que había lanzado se cierran enseguida y no cuando se lo vuelve a arrancar; un mensaje con millones de listas se rechaza con un aviso claro en vez de llenar la memoria.
- **Inspeccionar › Radio mínimo:** teclear un radio máximo enorme (por ejemplo «1e9») ya no deja una falla escondida en el panel.
- **Superficie › bobina enorme:** una bobina o espiral de más de 20 m de hélice (por ejemplo, altura de un kilómetro) ahora dice «demasiado grande» en vez de dejar la app sin responder al pedir sus medidas.
- **Celosía al reabrir:** guardar y reabrir un archivo con una celosía deja la pieza exactamente igual (antes cambiaba su volumen un 0,1 %).
- **Solevación con peso:** el peso de las condiciones Tangente, Suave y Dirección va de 0 a 5, también en la solevación sólida (con 10 o 1000 el área explotaba, la app se congelaba o el paso fallaba); los diseños guardados con un peso o una bobina más grandes abren y se calculan como antes, y el tope vale cuando se editan. Contra un cilindro, un peso alto en Tangente o Suave ya no pasa de largo ni se pisa: se usa el máximo posible y se avisa. Con un perfil inclinado y peso alto la pared ya no se pasa y vuelve, y entre dos cilindros el volumen y el área salen bien.
- **Campos con un «-» solo:** al salir de un campo que quedó con un signo menos sin número, se pone en rojo y dice qué pasa (antes quedaba sin aviso con Aceptar apagado).
- **Bocetos › cota en conflicto:** una cota que deja el boceto en un conflicto casi imposible de resolver ya no lo intenta durante minutos: dice «en conflicto» mucho antes (caso de 40 curvas: 124 s → ~5 s, medido en el servidor Linux).
- **Bocetos › cota de ángulo en un boceto grande:** cambiar una cota de ángulo en un boceto con más de cien puntos unidos ya no se queda esperando (118 incógnitas: 11 s → 0,5 s, medido en el servidor Linux).
- **Bocetos sobre cilindros y conos:** al dibujar directo sobre la pieza, lo que se sale de la cara se ve en rojo, también la vista previa que sigue al mouse (con su aviso), y el relleno del dibujo va pegado a la cara en vez de flotar plano fuera de la pieza, también con el boceto ya terminado y con un círculo mucho más grande que la cara (antes faltaba parte del relleno o no se veía).
- **Boceto 3D › Alineado:** dibujando una línea, con el cursor cerca del punto de partida, «Horizontal» y «Alineado con el eje» aparecen aunque ahí esté el asa de la tríada.
- **Tarjetas:** la rueda del mouse sobre un menú desplegable de una tarjeta (p. ej. Empalme › Tipo de radio) ya no cambia el valor: desplaza la tarjeta.
- **Cinta con la ventana chica:** a 1000 px y con la letra al 100 %, ningún grupo (Malla, Plástico, Boceto) queda solo con «▾»: todos conservan su título. Y esconde siempre los mismos botones.
- **Preferencias:** con «Crear un parámetro (d1, d2…)» apagada, un Cilindro, una Caja y el resto de las operaciones nuevas ya no crean parámetros.
- **Temas:** cambiar de tema se aplica más rápido y, en Alto contraste, el botón Aceptar deshabilitado se distingue de Cancelar (borde punteado). Si la app está ocupada con otra cosa, ya no se arrastra: de 4-14 s a 1,1-2,8 (medido en Linux).
- **Superficie › Extender, Coser y Reglada:** Extender «Natural» ahora alarga una superficie extruida de una curva (antes decía OK sin cambiar nada); Coser no junta en un solo cuerpo superficies que no se tocan; una reglada que se cruza a sí misma se rechaza con un aviso en vez de crear una superficie rota. La reglada cruzada se rechaza también en máquinas lentas; si no se puede comprobar, avisa.
- **Plugins por MCP y CLI:** si un plugin se detiene en plena llamada, el error dice que es del plugin y qué hacer (repetir o recargarlo), en vez de «falla interna de OmniCAD».
- **Revolución, Nervio y Red:** si el eje de la Revolución no es válido o la profundidad del Nervio o la Red es 0, sale un aviso claro en español en vez de «invalid literal for int()» o de un resultado enorme.
- **Tarjetas de Empalme y Vaciado:** la tarjeta de Empalme ya no tiene una caja vacía bajo Radio («Otros conjuntos» está en «Más opciones»; 515 → 426 px de alto).
- **Plugins › Aceptar con error:** si la vista previa de la tarjeta de un plugin da error, Aceptar queda en gris (y vuelve al corregir el valor) en vez de fallar recién al aceptar.
- **Plugins:** al terminar un proceso corto de la API ya no sale «El plugin … se detuvo (cerrado)» con un traceback cuando un plugin que escucha avisos todavía estaba arrancando.
- **Boceto › Patrones:** el máximo de 1000 copias vale para todo el boceto: un segundo patrón que lo pasa avisa al instante «máx. 1000 copias por boceto» en vez de trabarse unos 20 segundos.
- **Desfase de un círculo chico:** desfasar hacia adentro una arista circular de 1 mm de radio o menos ya no cierra la app.
- **Guardar con una pieza enorme:** guardar (y dibujar la miniatura) un diseño con una pieza de cientos de metros ya no deja la app colgada.
- **Letra grande en la cinta:** con la letra al 150 % el botón «DISEÑO» (y los de DIBUJO y RENDERIZAR) se ve entero en vez de «DIS…». Con letra grande también se leen más nombres de los grupos. Con la letra al 150 % y la ventana de 1000 px, Malla y Plástico muestran el nombre de cada grupo.
- **Tarjetas y diálogos:** Cancelar queda siempre a la izquierda de Aceptar (antes, en muchos comandos y diálogos estaba al revés según el sistema). En Suprimir, Fijar componente, Material físico, Reconocer funciones y similares, Aceptar queda gris hasta elegir lo obligatorio y dice «Elegí: …».
- **Estudio de movimiento:** la pose ya no depende del orden en que se crearon las uniones; con la unión de la pieza hija creada antes que la de su padre, la hija se quedaba quieta.
- **Cinta:** con la ventana chica, el botón que queda de un grupo colapsado (p. ej. Modificar) abre la lista del grupo en vez de ejecutar su primera herramienta.
- **Tarjetas:** el botón Aceptar apagado (sin perfil, ancho 0, sin selección) ahora se ve gris en todos los temas, no verde como el activo.
- **Tarjeta de Mover:** con la ventana de menos de 1100 px de ancho la tarjeta mide 300 px y «Más opciones» queda cerrado, y nace del lado que menos tapa la pieza; la cámara no se mueve.
- **Cinta:** con la ventana chica, un título de grupo que no entra (Configurar, Inspeccionar, Seleccionar, Construir, Insertar, Ensamblar) se muestra con una palabra corta del mismo sentido en vez de partido al medio.
- **Boceto › Redefinir plano:** un boceto hecho sobre una cara (plana o curva) ahora se puede pasar a otro plano; antes avisaba un error y no cambiaba nada.
- **Parámetros:** el nombre de un parámetro puede tener hasta 100 letras; uno más largo da un aviso claro en vez de quedar guardado.
- **Caja de herramientas (tecla S, modo simple):** los nombres largos, como «Redondear un borde», se parten en dos renglones en vez de verse cortados. Suma Superficie, Construir e Inspeccionar al panel «¿Qué querés hacer?» (Hacer una lámina, Pegar láminas, Medir distancias…), con su frase en la tarjeta.
- **Preferencias › Cinta:** las herramientas que no tienen ícono (Abrir, Acerca de…) ya no quedan con el texto corrido a la izquierda del resto de la lista.
- **Centro de masa y volumen:** una pieza vaciada hacia los dos lados (por ejemplo una solevación con la tapa abierta) ya no da el volumen 0,4 % corto ni el centro de masa corrido más de medio milímetro.
- **Bocetos › Perfil giratorio:** elegir un eje del origen con «Arista recta o eje» ya no cierra el programa con un error.
- **Bocetos › restricción repetida:** el aviso es corto y se lee entero en la barra de estado.
- **Lienzo › Calibrar con dos puntos:** al arrastrar A o B la imagen ya no se reescala en vivo; el tamaño nuevo se aplica al aceptar.
- **ViewCube:** la casita ya no tapa la letra del eje (la «Y» en la vista Superior). Las letras de los ejes tampoco salen cortadas al girar la vista.
- **Ayuda:** en los globos de los comandos, la tecla y el aviso «Pulse … para obtener más ayuda» ya no son grises fijos: usan el color de texto del tema y se leen en los nueve.
- **Ayuda:** si cambiás o quitás la tecla de «Ayuda del comando», los globos y los menús usan la tecla nueva (antes seguían diciendo y respondiendo a Ctrl+/).
- **Bocetos › elipse tangente a un lado prolongado:** una elipse que ya es tangente a la prolongación de las líneas de un polígono se resuelve sin cambios; antes decía «Revisá las últimas restricciones» y movía todo.
- **Bocetos › Perfil giratorio:** con «Arista recta o eje» ahora se puede elegir un eje del origen o de construcción como eje del giro (antes el clic se ignoraba si el cuerpo, como un barril, no tiene aristas rectas).
- **Bocetos › figuras con un último clic inválido:** Arco de 3 puntos, Círculo de 3 puntos, Estrella, Línea desde el punto medio, Rectángulo (2 esquinas y desde el centro) y Polígono (inscrito, circunscrito y por arista) avisan del error y conservan los clics ya marcados; antes había que empezar la figura de nuevo.
- **Mover/copiar › Girar con eje:** al arrastrar el asa, el cartel del visor muestra el mismo ángulo que la tarjeta (antes quedaba en «90 deg»).
- **Barra de estado:** con dos o más componentes elegidos dice «2 Componentes», no «2 Componente».
- **Mover/copiar › vista superior:** la flecha Y de la tríada apunta hacia +Y (hacia arriba de la pantalla).
- **Engrosar redondeado:** engrosar todas las caras de un perno con ranura da el mismo cuerpo esté donde esté; lejos del origen devolvía el perno tal cual más un cuerpo vacío, o fallaba. Engrosar con esquinas agudas todas las caras de un cuerpo cerrado ahora explica por qué no se puede y sugiere el tipo redondeado.
- **Bocetos › área de un contorno de spline largo:** el área de un perfil cuyo borde es una spline con muchos puntos (por ejemplo un contorno trazado de una imagen) ya no sale menor que la real.
- **Bocetos › tangente a un lado prolongado:** un círculo que ya es tangente a la prolongación de las líneas de un polígono (por ejemplo, afuera de un cuadrado) se resuelve sin cambios; antes decía «la geometría colapsa» y dejaba todo en un punto.
- **Área y centro de una cara plana con borde curvo:** una tapa plana cuyo borde es una curva libre de muchos tramos (por ejemplo la tapa de una solevación) ya no da un área ni un centro errados (podía dar un área negativa).
- **Bocetos › Elipse y Rectángulo de 3 puntos:** si el tercer clic cae sobre el eje (ancho 0), avisa y queda esperando otro clic; antes tiraba los dos clics ya marcados.
- **Vaciado hacia adentro:** un perno con una ranura en la cabeza ya se vacía hacia adentro (hueco cerrado o sin la base), con cualquier espesor; antes daba error. Un vaciado de 3 mm de una caja empalmada y unida que fallaba ahora sale bien. Con «Agudo», el fondo de los agujeros ciegos queda con la esquina viva, y una pieza con agujeros que parten el hueco queda vaciada de los dos lados. Ya se puede quitar una sola cara redondeada, y si la pieza ya está hueca el mensaje lo dice. Vuelve a salir sin tapa y base en cajas con todas las aristas redondeadas.
- **Plugins › cortes sin cuerpo elegido:** un plugin ya puede tomar como objeto un paso Extruir › Cortar (o Unir) hecho con el cuerpo automático, por ejemplo para repetirlo en patrón; antes decía que el paso no había dejado cuerpos.
- **Plugins › lo que declara un plugin aislado:** OmniCAD solo acepta las bases de operación y los atributos de plugin conocidos; un plugin que declara otra cosa no carga (antes podía hacer importar cualquier módulo de OmniCAD).
- **Plugins › mensajes raros:** un plugin que manda un mensaje ilegible o un error mal formado ya no rompe con un error interno: se lo detiene y la tarjeta dice que el plugin falló.
- **Plugins › mallas de campo:** `show_field_mesh` ya no deja acumular mallas sin límite: hasta 20 capas por diseño y hasta el triple de vértices que de triángulos permitidos.
- **Plugins › relanzamientos:** un plugin aislado que se cae de vez en cuando durante una sesión larga se vuelve a arrancar solo cada vez que responde bien entre caídas; antes quedaba muerto tras la cuarta caída.
- **Plugins › procesos que lanzan procesos (Linux y macOS):** al detener o cerrar un plugin con permiso de «programas», también se cierran los programas que había lanzado; antes quedaban vivos y huérfanos.
- **Plugins › cuerpos inválidos:** si un plugin deja un cuerpo que no es una forma, sin volumen, inválido o a nombre de otro paso, el paso falla con el nombre del plugin en vez de quedar «ok» y romper después.
- **Plugins › rueda reemplazada:** si el archivo de un plugin se cambia con OmniCAD abierto, el plugin no vuelve a arrancar hasta que lo apruebes de nuevo (antes corría el código nuevo con los permisos del viejo).
- **Plugins › mensajes sin pedir:** un plugin aislado que habla solo o escribe sin parar en su salida de errores ya no hace crecer la memoria de OmniCAD: se descarta lo que sobra y se detiene al que no para.
- **Plugins › plugin que no para:** un plugin aislado que manda pedidos sin parar ya no puede dejar colgado a OmniCAD: la llamada vence en su plazo y se detiene al plugin.
- **Plugins › aislamiento en Windows:** cada plugin Python corre aislado en su propio perfil, así un plugin ya no puede leer ni reescribir la carpeta de trabajo de otro.
- **Plugins › herramientas de la app:** un plugin aislado ya no puede pisar archivos tuyos, cerrar otras pestañas ni tocar los datos de otro plugin con solo el permiso de mirar; cada herramienta de OmniCAD está en una lista permitida para plugins y las nuevas quedan negadas hasta clasificarlas.
- **Preferencias › Restablecer todo:** ahora es un borrador: ves el cambio, pero solo vale al Aplicar o Aceptar; Cancelar devuelve todo como estaba.
- **Modo simple › «Más opciones»:** las tarjetas (p. ej. Patrón rectangular) siempre se abren con «Más opciones» cerrado; solo el modo experto recuerda si lo dejaste abierto.
- **Plugins aislados:** la vista previa de un plugin que lee un archivo (por ejemplo una imagen) ya lo muestra apenas lo elegís, sin esperar a Aceptar.
- **Plugins en Linux:** el primer arranque de un plugin aislado ya no falla con «No disponible: aislamiento Linux».
- **Combinar con una superficie:** cortar, unir o intersecar un sólido con una cara o una superficie ahora avisa en una línea que no tiene volumen y manda a Dividir cuerpo; antes daba «falló en el kernel» y, al intersecar, dejaba el sólido vacío sin avisar.
- **Mover/copiar › Componentes:** la tarjeta pide «Elegir componente», muestra su nombre y se puede elegir tocándolo en el navegador.
- **Preferencias:** aceptar sin editar ya no borra tus atajos ni tu cinta, «Exportar» e «Importar espacio de trabajo» vuelven a pedir el archivo, y en Atajos buscar ya no deja editar un comando oculto, «Volver al de fábrica» no falla sin fila elegida y un choque de teclas se explica igual en Aplicar y Aceptar.
- **Mover/copiar › Girar con eje:** al girar alrededor de un eje, la pieza muestra una sola manija sobre un círculo punteado con marcas cada 90° y el cartel con los grados.
- **Mover/copiar › tríada según la vista:** mirando de frente a un eje (vista superior, frontal o lateral) la tríada deja solo los otros dos ejes, el plano entre ellos y un arco de giro; en la vista inclinada sigue completa.
- **Mover/copiar › enganche:** al arrastrar la tríada libre, un anillo azul marca el punto de otro cuerpo al que se engancha.
- **Plugins con dibujo lento:** si la vista previa de un plugin tarda, el plugin ya no se detiene: la tarjeta sigue abierta y el dibujo aparece cuando está listo.
- **Cajas de valor de las asas:** en un patrón o con la previa de un plugin van al lugar libre más cercano, sin tapar la pieza ni sus copias, aunque la vista esté muy cerca. Si no queda ningún lugar libre, quedan junto a su asa.
- **Agentes › suprimir pasos:** al suprimir un paso cuyo cuerpo usa un componente, el aviso dice qué componente suprimir antes, también si el paso se pide dentro de una lista.
- **Ensamblar › Uniones en cadena:** al accionar una unión, las piezas unidas a otra que se mueve por un vínculo quedan donde muestra el Estudio de movimiento, sin importar en qué orden creaste el vínculo; y ya no avisa «Otra unión ya mueve el componente 1» cuando a la pieza solo la arrastra su componente padre.
- **Propiedades físicas:** el volumen, el centro de masa y la inercia ya salen bien en piezas con curvas spline (antes podían errar hasta 115 mm el centro).
- **Boceto › Restricciones:** los símbolos de restricción se ven como cajitas con borde rojo y el símbolo adentro, sobre cualquier fondo (claro, oscuro o la cara del perfil), y los puntos del boceto llevan halo oscuro para no perderse sobre el perfil claro.
- **Plugins en ventanas angostas:** la barra de botones de un plugin pasa a más filas en vez de cortarse por los dos lados, y una tabla ancha en un panel de plugin se recorre con su barra horizontal (antes escondía columnas).
- **Plugins aislados:** un plugin ya puede leer y escribir el archivo que elegís en su tarjeta (por ejemplo, para exportar una tabla); nada más de esa carpeta.
- **Plugins › Eliminar:** un plugin que ya se usó en la sesión se borra igual (se cierra antes); si Windows aún lo tiene en uso queda oculto y se borra solo al reiniciar, con un único aviso corto.
- **Asistente en modo Explicar:** ya no puede guardar el espacio de trabajo en un archivo.
- **Plugins con asa propia:** el asa de un plugin vuelve a arrastrarse con el mouse y a mover el objeto.
- **Bocetos:** el punto del origen ya no se pone violeta al tocarlo con el mouse: se ve siempre igual.
- **Vaciado de una solevación círculo → ranura (tina):** pasa de unos 14 s a menos de 3 s (Windows), con 0,5, 1 y 2 mm.
- **Abrir un STEP grande:** si uno de los procesos que ayudan se queda sin memoria, ya no se vuelve a leer y mallar todo el archivo; la impresora tardaba hasta 53,5 s en ese caso y ahora 30,5 s (Windows). Al abrirlos y al cambiar algo después, la ventana ya no se queda quieta un instante mientras llega el resultado: de 0,2 a 0,02 s en un STEP de 57 MB (medido en Linux). Tampoco mientras manda el archivo a calcular: de 0,2 a menos de 0,01 s (medido en Linux).
- **Revisar geometría:** tras aceptar un cambio, revisar un cuerpo ya no espera hasta 15 minutos a que termine el cálculo de fondo: a los 2 segundos sigue por su cuenta.
- **Vaciar una solevación grande:** vaciar la tina de círculo a ranura ya no falla con «el kernel no termina» cuando la PC está ocupada (tarda unos 20 s; el límite de espera sube de 25 a 60 s).
- **Unir sobre una pieza grande:** Aceptar un Unir apoyado en la pieza de donde nace tarda menos (7,9 → 7,1 s en «paleta lucia», Windows); también con un contorno lleno de agujeros. Y cuando llega el resultado de Aceptar un Extruir › Unir, la ventana ya no se queda trabada: de 3,1 s a menos de 0,3 (medido en Linux). La ventana ya casi no se traba al Aceptar: 2,0 → 0,4 s en una pieza con mucho texto (Windows).
- **Mover/copiar:** al combinar giros, cada anillo gira sobre el eje correcto (antes con Y cerca de 90° el anillo X giraba sobre Z).
- **Guardar:** un diseño con un paso de plugin que no puede leer su archivo (no lo elegiste en esta PC) conserva la foto buena del paso en vez de reemplazarla por el error.
- **Derivación:** un diseño que trae una derivación a un archivo que no elegiste en esta PC no lo lee (tampoco de la red) hasta que lo elijas; antes lo abría sin avisar.
- **Componentes desde el menú:** «Crear componentes a partir de cuerpos» ahora crea un componente por cada cuerpo elegido (antes juntaba todos en uno), en un solo paso de deshacer.
- **Abrir un .f3d:** un ensamble se abre con sus componentes (cada pieza en el suyo, con su nombre y sus copias), no como cuerpos sueltos.
- **Exportar STEP:** el archivo lleva los componentes (también anidados) y el nombre de cada cuerpo; al abrirlo de nuevo quedan igual.
- **Navegador:** un componente anclado ahora muestra «(anclado)» en su fila, igual que «(fijo)».
- **Componentes:** crear un componente por cada cuerpo con 150 cuerpos tarda unos 4 s en vez de 24 s, y fijar un componente tarda 0,3 s en vez de 1,5 s (Windows, mismo diseño de prueba).
- **Navegador:** con un tema oscuro y un fondo de visor claro (o al revés), los íconos de las carpetas y del engranaje se ven de nuevo.
- **Ensamblar:** una pieza unida a un componente lo sigue siempre al mover ese componente con otra unión, sin importar cuál unión se creó primero. Un corte o una unión sobre cuerpos de un componente también lo sigue al accionar una unión. «Fijar / liberar» también funciona con componentes que no creó «Nuevo componente» (extrusiones, copias, STEP).
- **Mover/copiar:** «Punto a punto», «Punto a posición» y «Rotar» sin datos ya no muestran un error rojo: piden el punto o el eje y Aceptar queda gris.
- **Mover/copiar (velocidad):** al arrastrar, el cuerpo se ve moverse al instante: su malla ya hecha se mueve en lugar de volver a calcularse (esfera: 63 ms → 0,5 ms por cuadro, medido).
- **Tarjetas:** los mensajes de error llevan un solo ícono, ya no «✖ ⚠» juntos.
- **Plugins:** al elegir un plugin, sus botones (Actualizar, Eliminar…) aparecen en su lugar de inmediato, ya no se ven un instante encima del texto de arriba.
- **Uniones:** en el Navegador una unión se renombra con clic derecho › «Renombrar…», F2 o doble clic.
- **Borrar un componente activo:** el aviso nombra el cuerpo como lo ves en el Navegador, no el paso interno.
- **Capturar posición:** los subcomponentes del componente arrastrado quedan donde se los veía, ya no se corren el doble.
- **Componente activo:** lo que creás con un componente activo (cuerpos, subcomponentes y bocetos sobre sus caras) sigue a sus uniones al accionarlas; «Padre» permite elegir la raíz, y borrar el componente donde creaste algo se frena con aviso.
- **Plugins:** si una llamada de un agente se deshace sola, los plugins se enteran y retiran lo que habían mostrado.
- **Plugins:** el error de una tarjeta de plugin o de un formato que se inserta ahora cabe en un renglón, con el texto entero aparte (al pasar el cursor o en «Más información»).
- **Plugins:** un clic sobre la vista previa de una tarjeta ya no deja la arista o cara de la previa: Aceptar usa la del modelo y no pide «Volvé a elegir».
- **Plugins:** cuando un paso de un plugin falla por un valor de la tarjeta, además del mensaje se pinta el campo que hay que corregir (también en las herramientas compuestas, donde el mensaje dice qué paso falló).
- **Plugins:** el panel de un plugin que solo muestra datos ya no trae «Cancelar» además de «Cerrar».
- **Plugins nativos:** desinstalar o actualizar un plugin con una tarea en curso ya no falla con un error confuso: avisa que hay trabajos en curso y no toca nada.
- **Ensamblar:** «Activar componente» aparece en el clic derecho del componente en el navegador (y «Volver al componente predeterminado» en el activo).
- **Ensamblar:** renombrar un componente o una unión cambia su nombre al instante en el navegador y para los agentes, sin esperar a recalcular.
- **Plugins:** un diseño que te pasan ya no puede hacer que un plugin lea un archivo de tu PC o de la red sin avisar: el paso queda sin calcular hasta que elijas el archivo. En tus diseños anteriores se pide una vez.
- **Cinta:** los menús de cada grupo se abren siempre debajo de su nombre sin tapar la cinta; si no entran, se recorren con la rueda o las flechas.
- **Preferencias › Cinta:** arrastrar un botón de la tira ahora cambia su orden.
- **Plugins:** si instalar o actualizar falla, todo queda como estaba; un plugin cuyo nombre empieza con «tmp» ya no pierde su paquete; en Windows, un acceso a otra carpeta ya no puede trabar «Cancelar».
- **Plugins:** en el AppImage de Linux las tareas nativas ya pueden arrancar.
- **Asistente:** en los modos Explicar y Mostrar ya no puede cambiar el registro de uso ni crear su informe.
- **Plugins:** en los campos con decimales el punto y la coma valen igual: en español, «2.5» ya no queda como 25.
- **Plugins nativos:** exportar a 3MF un resultado con muchísimos grupos ya no congela la ventana, y la CLI mantiene su salida JSON válida al rechazar un BREP dañado.
- **Solevación pesada:** crear la solevación de círculo a ranura (desde un agente, aplicando una receta o con el botón Aceptar) ya no deja la ventana sin responder: se calcula aparte y la malla no se rehace al aceptar.
- **Vaciado:** ya podés abrir una cara lateral curva al vaciar hacia adentro una solevación de círculo a rectángulo. En una solevación de secciones desfasadas, un espesor que el motor no puede calcular ya no deja la app esperando 15 minutos: avisa en 1 renglón «No se pudo vaciar» a los pocos segundos, también cuando se quita una cara. En superficies onduladas ya no se queda calculando sin fin; si la pared no entra, lo dice. En piezas con aristas redondeadas ya podés ahuecar la tapa sin apagar «Cadena tangente»; avisa que no la aplicó.
- **Engrosar:** si no se puede comprobar el resultado, Aceptar deja el documento como estaba y muestra el error en el panel.
- **Solevación:** con «Selección de cadena» el carril y las curvas de boceto suman todos sus tramos tangentes, la solevación cerrada acepta un carril en lazo (un toro) y la vista previa ya no deja elegir sus propias aristas como carril.
- **Solevación:** los perfiles circulares coaxiales conservan el ángulo al cambiar el peso de despegue, y Superficie rechaza las láminas cuando detecta paredes que se cruzan. Con «Dirección» o un peso en perfiles con esquinas (cuadrado, rectángulo, triángulo) el sólido y la superficie salen con el volumen y el área correctos, y en el perfil final la pared llega desde adentro.
- **Bocetos:** la Línea y las demás herramientas se enganchan a cualquier punto del modelo (centros y puntos de otros bocetos, vértices, medios y centros de aristas, origen y construcción) y se resalta con su nombre; en Boceto 3D el punto queda ligado y sigue al modelo, y sin Boceto 3D se proyecta solo. La polilínea sirve de línea central de una solevación. Un solo Deshacer borra la figura y los puntos que proyectó.
- **Plugins:** botón «Plugins…» en Utilidades › Complementos y en Secuencias de comandos; el selector recuerda la carpeta (o abre en Descargas), la confirmación se entiende en 1 renglón y avisa si el plugin hace lento el arranque.
- **Asistente IA:** con OpenCode y Claude Code el segundo mensaje de un chat ya no falla con «Location not found».
- **Asistente IA:** si el modelo elegido no anda con tu cuenta (Codex con ChatGPT), te dice que elijas otro de la lista.
- **Asistente IA:** con Codex sin modelo elegido usa uno de tu cuenta, aunque su configuración pida uno que no tenés.
- **Asistente IA:** si a la PC le falta memoria lo dice, en vez de «no respondió bien».
- **Para agentes:** cada servidor MCP ocupa 216 MB en vez de 924 MB, así varios agentes abiertos no agotan la memoria.
- **Vaciado en Linux:** una pieza curva como una tina ya no tarda unos 11 s de más ni avisa que no revisó los cruces.
- **Texto:** si una fuente trae versión normal y angosta, se usa la normal.
- **Plugins con programa propio en Linux:** ya arrancan en Ubuntu 22.04 y otros sistemas con esa versión de systemd.
- **Bocetos, copiar y borrar:** copiar o espejar curvas desfasadas, borrar puntos, cortar splines con manijas y los patrones con direcciones iguales ya no fallan ni dejan restos.
- **Bocetos con patrones:** editar una cota o dibujar tarda mucho menos (1,65 → 0,11 s). En un boceto con cotas, un empalme y un patrón circular, el paso más lento bajó de 11,1 a 0,10 s.
- **Boceto en ventana chica:** las tarjetas y los avisos ya no tapan lo que hay que elegir; los avisos entran en un renglón.
- **Boceto, datos y vista:** un punto base mal escrito se marca y no mueve nada; la rejilla muestra pulgadas; las cotas en conflicto se leen en el tema claro; pasar el mouse por bocetos grandes responde más rápido.
- **Boceto, escalar y proyectar:** escalar un boceto entero escala también los puntos sueltos; el perfil giratorio de piezas grandes sale con la tolerancia pedida; un texto vuelve cuando su letra se puede leer; pasar un boceto de una cara curva a una plana ya no lo deja en error.
- **Vaciado de contornos curvos:** una pieza con los bordes redondeados se vacía siempre igual y con el espesor pedido en todos lados, también junto a la boca.
- **Vaciado, caras curvas:** al quitar una cara curva de costado la pieza ya no sale recortada (sin parte del piso, el techo o las paredes).
- **Vaciado de embudos:** una solevación de círculo a rectángulo se vacía siempre con el mismo resultado, también en Windows, donde antes daba error.
- **Vaciado:** ya no entrega piezas que después no se pueden cortar ni unir: las arma bien o avisa que no puede. Un barrido con los bordes empalmados ya no falla al azar.
- **Vaciado, diseños guardados:** abren como antes; si la pieza puede fallar al cortar o unir, o ahora queda más hueca, lo avisa para que la revises.
- **Análisis de sección:** con dos o más cortes a la vista ya no quedan tapas flotando donde no hay pieza.
- **Análisis de sección:** corta también las mallas (STL, OBJ, 3MF) con su tapa, en vez de decir que el plano no las toca o mostrar un error.
- **Análisis de sección:** la flecha y el giro aparecen sobre la pieza aunque esté lejos del origen.

## [0.4.0] — 2026-12-04

### Agregado
- **Pantalla de Inicio:** al abrir sin archivo, la app arranca en una casa con tus proyectos recientes y los ejemplos.
- **Pestañas de documento:** abrí varias piezas a la vez; cada pestaña guarda su deshacer, su cámara y su selección.
- **Voronoi 3D y orgánico:** vaciá una pieza con celdas tipo hueso o coral, y probalo también con la variante orgánica.
- **Plugins:** instalá un plugin desde un archivo `.whl`, activalo, actualizalo o borralo en Archivo › Plugins. Sus operaciones tienen tarjeta propia, botón en la cinta y quedan en la línea de tiempo. Si un proyecto usa un plugin apagado, la app dice cuál activar.
- **Modo simple y experto:** en Preferencias; en modo simple la cinta muestra menos comandos.
- **Aceptar en segundo plano:** si el cálculo es largo, la tarjeta se cierra y la ventana sigue libre mientras termina.
- **Instaladores con Rust:** el instalador de Windows y el AppImage traen el módulo rápido ya compilado.

### Cambiado
- **Asistente IA:** detecta solo Claude Code, Codex y OpenCode; cada uno guarda su modelo y su esfuerzo, elegidos de una lista; Explicar o Mostrar ya no tocan tus pestañas.
- **Más rápido, sólido:** vaciado de una solevación de 82,7 a 4,9 s, Cara de desfase de 1,40 a 0,48 s y la previa de Extruir de 1 s a 0,2 s (Windows).
- **Más rápido, archivos grandes:** un STEP grande abre de 44 a 13 s y una malla de 100 MB de 12,5 a 1,4 s (Windows).
- **Más rápido, reabrir:** una pieza grande vuelve a abrir en menos de 1 s desde la caché local.
- **Bocetos:** el arrastre de splines, polígonos y desfases tarda 4 ms (antes 70), y los polígonos admiten lados chicos y cotas bien puestas.
- **Texto:** el panel Carácter sigue el tamaño de letra y el marco del texto se puede acotar.
- **Navegador:** arrastrá cuerpos a grupos, renombrá varios a la vez y elegí un plano tapado por la pieza clicando su nombre.
- **Exportar:** cada cuerpo sale con su nombre y su color, y lo oculto no se exporta.
- **Más ordenado:** planos de construcción chicos, grilla que sigue la vista y fondo del visor a elección.
- **Para agentes:** 458 herramientas MCP/CLI, y leer la escena de una pieza grande tarda 0,01 s (antes 7,4 s).

### Corregido
- **Asistente IA:** con OpenCode 2.3 o más nuevo ya no falla con «Agent not found: "omnicad"».
- **Sólido:** Cara de desfase, Empalme hasta la punta, Unir y Roscas dan el mismo resultado en la previa y al Aceptar.
- **Sólido:** Vaciado, Pulsar/tirar y Desfase de superficie andan en un perno con ranura, y Cortar con holgura ya no falla según dónde está la pieza.
- **Archivos .f3d:** se abren con sus componentes y los bocetos ligados a su bloque, sin cuerpos sueltos.
- **Arreglos:** menos congelamientos al cambiar el tema, Convertir malla sin triángulos rotos, Limpiar malla avisa en vez de agotar la memoria y menos errores al editar plugins.

## [0.3.1] — 2026-11-30

### Corregido
- **Tarjeta Aspecto:** vuelve el armado aprobado: nada encimado, la esfera de vista previa más chica y «Quitar color propio» en una línea.
- **Sin el módulo Rust:** los cálculos de choque de rayos ya no fallan cuando el módulo rápido no está.
- **Abrir con:** en Windows, los archivos STEP y STL ofrecen OmniCAD en «Abrir con».

## [0.3.0] — 2026-11-30

### Agregado
- **Ensamblar**: la restricción de componentes muestra su vista previa al pasar el cursor sobre la cara, el eje o el plano, antes de elegir, y avisa los conflictos con las uniones.
- **Campos a la vista**: Barrido (conicidad y torsión), Nervio, Red, Desmoldeo y Empalme muestran en el diálogo opciones que antes estaban escondidas en «Más opciones».
- **Preferencias › «Asas y superposiciones»**: color, tamaño y opacidad de lo que se dibuja sobre el visor (asas, flechas
  y superposiciones), también por MCP/CLI.
- **Anillo de ángulo** para el ángulo de Extruir, la torsión del Barrido, el giro de la Revolución y el
  ángulo de despegue de la Solevación (anillo de 360° con marcas cada 90° y caja de valor al pasar el ratón).
- **Asas nuevas y más claras**: flecha del Peso de despegue en cada perfil de la Solevación, asa-puntero azul
  para el radio del Empalme, asas para los desfases y el giro del Repujado, y flechas del manipulador ámbar con contorno
  oscuro que salen hacia afuera de la cara. La caja de valor de las asas tiene el «⋮» de parámetros y los sugiere al
  teclear.
- **Timeline**: elegir varios pasos y borrarlos de una vez (menú «Eliminar N pasos» o Supr), en un solo paso de
  deshacer; `delete_feature` acepta una lista.
- **Boceto**: Cota de una línea sola horizontal, vertical o alineada según dónde se ubique; Recortar arrastrando sobre
  varios tramos; Empalme y Chaflán por vértice; botones para Proyectar a superficie y Curva de intersección;
  Buscar subrestringidos y Calcular boceto en la Paleta; arrastrar filas del árbol a un grupo; patrones con
  expresiones que siguen a los parámetros; spline de control hasta grado 5 y arco tangente con radio y barrido.
- **Sólido**: Extruir «Dos lados» con tipo de extensión propio en el lado 2, «Desfase de inicio» con Inicio › Objeto,
  conicidad desde planos inclinados, «Ángulo de conicidad» a la vista; Nervio y Red toman el desmoldeo y el espesor de
  la regla de plástico; el Barrido sólido ofrece Estirar.
- **Superficie**: Extruir y Revolución de superficie eligen perfiles cerrados y caras planas en la ventana; Tubo sigue
  curvas de Boceto 3D.
- **Ensamblar**: restricciones de componentes Alinear, Ángulo, Centro y Tangente (planos, cilindros, esferas, conos,
  toros, aristas y «Todas las caras»), con tabla de filas, nombre y desfase por fila, límites de desfase y «Usar desfase
  como apoyo».
- **Construir**: `get_scene_info` informa planos, ejes, puntos y SCU; la curva de fusión toma aristas del modelo.
- **Rosca**: tolerancias con tablas completas (incluidas las métricas poco comunes), tamaño inicial con tabla para
  ANSI, GB y GOST, y previa que deja en azul la cara elegida y las crestas, con la hélice.
- **Linux**: la app y las pruebas andan en Linux (tipografías sustitutas para Arial y Times New Roman, cierre completo
  con `xvfb-run`).
- **Importar**: un STEP o IGES se lee en un proceso aparte; un archivo alterado da un error claro en vez de cerrar la
  app, y cada ocurrencia «Nombre:N» de un STEP es un componente.
- **Caza automática de errores**, con temas nuevos como «pieza real», y `probar_todo` para correr todas las pruebas
  automáticas con un solo comando.
- MCP/CLI: 421 herramientas en 17 grupos (eran 386).
- Los `.omnicad` muestran la vista del modelo en el Explorador de Windows.

### Cambiado
- **Rosca**: el «Detalle de rosca» del panel es una línea corta; la norma y las tolerancias van al tooltip.
- **Boceto**: las ayudas de dibujo se rearman un 40 % más rápido con miles de líneas (2000 líneas: de ~18 a ~11 ms por cambio).
- **Sólido**: la conicidad de Extruir con muchos perfiles vecinos es mucho más rápida (una grilla de 10×10 pasa de 28 s a 1,8 s).
- **Velocidad**: el solver del boceto 3D resuelve tangentes en 11,5 ms (antes 214 a 371 ms); un patrón de 1000 copias en
  un boceto pasa de 104 s a 16 ms; Extruir con muchos perfiles arma la previa una sola vez y no se traba; el análisis de
  sección de una rosca modelada pasa de 32 s a 0,3 s; la hélice larga de la rosca se barre de una vez; Aceptar o Cancelar
  un comando redibuja el visor una sola vez.
- **Ventana más fluida**: abrir un STEP pesado deja de congelarla (de 616 s a 91 s en una impresora completa); las
  previas de Engrosar, Desfase de superficie y desfase de caras con rosca modelada van a un proceso aparte.
- Extruir con el perfil dibujado sobre la cara de un cuerpo arranca en «Unir»; el tamaño de la Rosca pone
  el diámetro de toda la cara, también fuera del tramo roscado.
- Las asas de Empalme, Chaflán, Vaciado, Engrosar, Pulsar/tirar, Desfases, Inclinación y Extruir frenan en el límite de
  la pieza y avisan dónde y por qué.
- Con el boceto abierto, el panel del comando va a la izquierda de la paleta y no tapa el Aceptar.
- Los deslizadores de Isocurva y Curvatura en peine topan en 20 y aceptan decimales tecleados.
- Los textos que ve el usuario (errores, ayudas y sugerencias) ya no nombran a otros programas.
- Los análisis de INSPECCIONAR no cortan, rayan ni pintan cuerpos ocultos.

### Corregido
- **Sólido**: un patrón de esferas sobre las dos caras de una chapa fina ya no da «resultado imposible» ni tarda minutos (de 117 s a 7 s).
- **Sólido**: el Vaciado con un espesor que no cabe en la pared avisa en vez de dar una pieza con superficies cruzadas.
- **Rosca**: el agujero con rosca modelada ACME (por ejemplo 1/2-10) ya no falla con «tangente a una pared».
- **Boceto**: arrastrar un punto totalmente restringido ya no deforma el perfil; el desfase de splines, elipses y
  ranuras queda totalmente restringido; Escala, Mover, Copiar/Pegar y Recortar ya no rompen un perfil con chaflán ni
  dejan restricciones sueltas; las cotas de ángulo y de distancia entre líneas no paralelas se rechazan;
  Supr borra el resto cuando el recuadro toma el origen.
- **Sólido**: Vaciado con un espesor que cruza la pared, Barrido con una conicidad que hace crecer el perfil, un agujero
  que vacía el cuerpo y empalmes o chaflanes que rellenan la cavidad dan un error claro en vez de un resultado malo o un
  cierre de la app; Repujado con Envolver ya no da otra vuelta; el desfase de cara ya no mueve la otra mitad de una cara
  partida.
- **Extruir**: la caja de selección elige todos los perfiles; un clic sobre el borde elige el perfil, no la curva; una
  extrusión ya no pierde perfiles al agregar líneas al boceto; una cara de otro plano pasa a ser «Hasta objeto».
- **Superficie**: la solevación de splines cerrados ya no sale plegada, Nervio y Red llegan a caras oblicuas, y el
  desmoldeo con ángulo negativo inclina la pared ya recortada.
- **Ensamblar**: las uniones en arista circular y las de inicio/fin de una arista recta siguen al cuerpo al girar el
  padre; el componente hijo y el agujero creados después de una unión la siguen al accionarla.
- **Rosca**: sobre un eje más fino que el núcleo o una cara más gruesa que la rosca se comporta bien; la clase sin
  tabla modela el diámetro mayor en el centro de la tolerancia; un tamaño extremo o una holgura negativa dan un mensaje
  claro.
- **Construir**: un plano en ángulo no salta al girar la arista, un SCU con X paralelo a Z y un punto entre aristas que
  no se cortan dan error, y una construcción que se referencia a sí misma se rechaza.
- **Archivos y MCP**: un nombre con carácter inválido ya no aborta el guardado ni la exportación glTF; una receta con ids
  repetidos o mal formados se rechaza al cargarla; una referencia que no existe nombra el argumento y sugiere parecidos.

## [0.2.0] — 2026-11-02

### Agregado
- **Reconstruir sólido desde una malla, sin IA** (`reconstruct_from_mesh`): convierte un STL, OBJ o 3MF de extrusiones,
  revoluciones, agujeros, empalmes, chaflanes y patrones en una pieza con historial. Trae un banco de 30 piezas con
  respuesta conocida, `compare_to_mesh` y un Mapa de desviación (INSPECCIONAR) para ver dónde la pieza difiere de la
  malla.
- **Parámetros** con lector propio de expresiones (sin `eval`), 35 familias de unidades, funciones y constantes, parámetros del modelo y de usuario, y diálogo nuevo; renombrar un parámetro actualiza pasos, cotas, textos y
  configuraciones.
- **CONSTRUIR** completo: planos, ejes y puntos con todos sus modos en un panel común, con el panel de información
  compartido.
- **INSPECCIONAR** con las 15 herramientas: Medir con filtro, precisión y unidades secundarias, Interferencia con tabla
  y quitar volumen (`remove_interference`), Desmoldeo, Accesibilidad, Radio mínimo, Cebra, Curvatura, Sección, mapas de
  entorno y centro de masa. Incluye **Sustainability Insights** (huella de carbono con materiales propios) y grupos de
  caras.
- **Texto sobre una curva** y su extrusión: cada letra y cada curva forman sus perfiles aparte, con espaciado y altura
  por fuente (`Text_height` queda como parámetro).
- **Boceto**: ayudas de dibujo («sketch inteligente»: alineaciones, intersecciones, paralela y colineal, alternar y
  bloquear), paneles de Simetría, Desfase con signo y vista previa viva, Escala, Mover/copiar y patrones circular y
  rectangular; restricciones auditadas y tangente con arcos en 2D y 3D; «Atenuar el resto» en proyecciones perdidas.
- **Sólido**: Editar cara por el contorno, solevación de superficie, Dividir cara, patrones de sólido revisados
  (rectangular, circular, trayectoria, puntos y multitransformación; «Optimizado» patronea caras de verdad), clase de
  rosca y Análisis de sección con color y rayado.
- **Ensamblar**: arrastrar componentes con Capturar y Revertir, modos de origen «Entre dos caras» e «Intersección de dos
  aristas», bola y vínculo, **subensamblajes** (componentes con padre y grupo rígido con hijos).
- **Superficie**: barrido con guías, solevación con condiciones, primitivas, tabla de Coser y avisos de esquina sin
  cortar.
- **Interfaz**: paneles movibles y preajustes en la cabecera, paneles de herramienta con un sistema común, paneles de
  Render y Carácter con barra en ventanas bajas, y asas de arrastre bien definidas (flecha inclinada hacia la cámara,
  contorno oscuro, cajas de valor que no se pisan, tríada de la Sección).
- **Rendimiento con Rust**: Zstandard para el `.f3d` y BVH de rayos; un **trabajador persistente** que edita con muchos
  pasos sin rehacer todo el documento, y vista previa de piezas pesadas en ese mismo trabajador (primera previa como
  antes; las siguientes en 0,05 a 0,22 s en una placa de 76 caras, contra 1,3 a 1,5 s).
- MCP/CLI: 386 herramientas en 17 grupos (eran 349), con las de Reconstruir, comparar contra malla, quitar
  interferencia, grupos de caras, Editar cara y huella de carbono.
- **Registro de uso local**, apagado de fábrica y sin envío a la red: escribe un JSONL con tiempos de comandos y
  operaciones, errores, bloqueos de la interfaz, cuadros del visor y memoria; lo resume en un detector de problemas
  y permite seguirlo en vivo con `omnicad registro --seguir --json`. Se prende en Preferencias › General, con
  `--registro` o con `set_usage_logging`; el informe queda en la carpeta del registro y nunca escribe solo en
  `docs/seguimiento/`. No guarda chat, contenido de archivos, rutas fuera del proyecto ni texto libre.

### Cambiado
- Las booleanas (Unir, Cortar, Intersecar) comprueban cuánto comparten las piezas y avisan o fallan en vez de dar un
  resultado malo en silencio; el volumen de formas libres finas (una lente de dos esferas) se integra con más precisión.
- El texto nuevo mide su altura como la «A» de su fuente.
- Un error de geometría llega entero al panel («No se pudo calcular la vista previa: …») y no se corta a 200 caracteres.
- Cancelar una vista previa pesada ya no mata el proceso de cálculo: la respuesta se descarta y la siguiente espera su
  turno.

### Corregido
- Escribir un ángulo enorme en un comando con asa de giro ya no traba la ventana.
- Cortes, roscas, patrones, normales y curvas medidos contra valores de referencia (B-118, B-122, B-151, BOC-50, BOC-76, PAT-1 y
  SUP-23, entre otros); un cuerpo que pasa a otro componente ya no se mueve dos veces con la unión (B-108).
- Texto en curva: una letra tocada por otra curva sigue siendo letra y las cintas diminutas que sobran ya no se
  extruyen (B-132 a B-137).
- Volumen de una lente de dos esferas (B-129), booleanas que daban mal sin avisar (B-125, B-126, B-128, B-127) y
  fallas menores de la prueba de tortura de la API.
- Fugas de archivos y sockets cerradas en toda la suite (P-58); varios rojos de interfaz (panel que crecía al cambiar
  de modo, B-113; clic sobre un eje de la tríada con una herramienta de dibujo, B-120; ícono del repujado, B-112).
- Un boceto grande ya no congela la ventana al editarse (B-111).

## [0.1.4] — 2026-10-26

### Agregado
- **Asistente IA** dentro de OmniCAD (panel a la derecha, ícono, atajo y Ayuda › Asistente): chat que diseña y modifica
  la pieza con las herramientas de la app. Funciona con API (Anthropic y compatibles con OpenAI) o con tu suscripción
  (Claude Code, Codex y OpenCode). Modos Guiar, Hacer y más, biblioteca de prompts, historial de chats, adjuntos
  (PDF, PNG, JPG, SVG, DXF; clip, Ctrl+V o arrastrar), permisos con «Aplicar», «Deshacer este pedido» y cancelar con
  vuelta atrás, «esto» = lo que tenés seleccionado, vistas «Antes» y «Después», instrucciones propias (generales y por
  proyecto), acceso a todas las herramientas sin gastar contexto, modelos y esfuerzo automáticos en Preferencias,
  tres puntos animados mientras piensa y respuestas a «¿cómo se hace…?» con la ayuda local (`search_help`).
- **Boceto** (fases 0 a 9 del plan): rehacer propio, Suprimir y Voltear; AutoConstrain completo con su
  diálogo (conflictos visibles en rojo, F5 «Qué choca»); cotas (driven, nombres, entre curvas, modo
  centro/tangente, cuadrante del ángulo, menú previo con clic derecho, todas arrastrables); dibujar con precisión,
  modificar, patrones y proyección asociativa; splines con manijas y peine de curvatura; sección de malla y Boceto 3D;
  inferencia de tangentes, perpendiculares y horizontales en más herramientas; clic derecho para salir de la herramienta.
- **Sólido** (tandas A a D): Revolución «A objeto», Nervio y Red con desmoldeo, Barrido con superficie guía, Solevación
  y Empalme con condición suave G2, chaflán con esquina «Inglete», Patrón y Simetría de caras, componentes y operaciones,
  mover caras, Dividir cara por vector o punto más cercano, Sólido envolvente, Volumen de fluido, reglas de plástico,
  retícula volumétrica (gyroid, Schwarz P/D), reconocer funciones, buscar componentes similares, conjuntos de selección,
  preajustes de comandos, Consejos de diseño y primitivas sobre cualquier plano o cara.
- **OmniKernel** como segundo motor geométrico, elegible en Preferencias.
- Insertar derivación asociativa (`insert_derive`), Guardar como malla (`export_mesh`), menús del
  navegador (componente raíz y opciones del cuerpo), opacidad, aislar, Aspecto y material desde el menú
  del cuerpo; ola ANIMACIÓN del MCP/CLI.
- Tubería, Bobina (tipo Espiral) y Repujado (cadena tangente, alineación, invertir normal).
- Rendimiento: detección de perfiles en Rust (un boceto con 200 «W»: 3,9 s → 0,3 s), render CPU que tesela según los
  píxeles (80 álabes: 17,9 s → 2,7 s), unión de cuerpos que mide por cajas y caras (booleanas de 3-8 s → ~10 ms),
  solver de bocetos más rápido, memoria por paso y autoguardado en hilo.
- MCP/CLI: 349 herramientas en 17 grupos (eran 190 en 13), con `list_assistant_models`, `search_help`,
  `find_features`, `move_faces`, `manage_command_presets`, `manage_selection_sets` y más.

### Corregido
- Sólido: rosca externa a izquierdas, vaciado sin caras que dejar, agujero con punto fuera de la cara, unión sin
  contacto, revolución de más de 360°, inglete lejos del origen, Desfase que reabre pasos de cara (SOL-1 a SOL-6,
  SOL-31 a SOL-33, SOL-37 y los de la revisión de las tandas).
- Boceto: validación de entradas y de la API (B-88 a B-93), solver y geometría (B-96 a B-103), perfiles de un boceto con
  mucho texto, tope de memoria por fuente SHX.
- Bobina: flecha de altura y asa de diámetro alineadas con el plano elegido; calcomanía centrada en el rango real de
  una cara cilíndrica (B-75); ocultos que se guardan y encuadre por caja proyectada (B-82, B-73).
- `execute_code` en vivo ya no congela la ventana y se puede cancelar; el autoguardado no guarda mientras corre (B-16);
  una caída nativa del kernel en una tarea aislada vuelve como error claro (B-48); la cadena de uniones sigue al
  componente movido (B-71); extruir cara, cota de boceto movible y asas de Extruir superficie (B-83).
- Chaflán: el error informa la distancia máxima posible.
- Roscas modeladas: un tornillo (Rosca) y su tuerca (Agujero roscado) sobre el mismo eje encajan sin girar ninguno,
  aunque una cara tenga el eje al revés. ⚠ Las roscas interiores de documentos viejos quedan medio paso corridas al
  recalcularse: si se había girado una pieza para compensar, hay que sacar ese giro.
- `check_printability`: ya no marca paredes finas falsas en aristas agudas (un álabe inclinado cortado a ras daba
  «Pared de 0,01 mm» e «Imprimible: NO»).
- `sketch_from_spec`: las líneas seguidas comparten la esquina; mover un vértice con `move_sketch_point` ya no abre
  el perfil.
- Modo en vivo: el MCP espera 300 s a la app (antes 120 s); un `motion_study` largo con choques ya no corta con
  `APP_NOT_RESPONDING` mientras la app sigue calculando.

## [0.1.3] — 2026-10-17

### Agregado
- Render y materiales: render en Rust opcional (PyO3) para `get_viewport_image` (rasterizador, sombras y oclusión;
  imágenes idénticas byte a byte, caja 2,13 → 1,14 s; sin el módulo compilado cae al numpy de siempre); panel
  **Aspecto** con «Aplicar a» cuerpos o caras, biblioteca por familias con buscador, Mis aspectos, Favoritos,
  «En este diseño» y editor de materiales, en Diseño y en RENDERIZAR; la veta de la madera se ve y corre a lo largo
  de cada pieza.
- **Calcomanías**: sobre caras curvas (cilindro desarrollado por arco, caras tangentes), panel completo y gizmo de
  seis controles; atadas a su cuerpo (se mueven, se ocultan y se suprimen con él), con carpeta propia en
  el navegador y herramientas MCP/CLI (`set_decal`, `decal_view`); ahora también se dibujan en RENDERIZAR.
- Roscas y tolerancias: familias de rosca, clases ISO 965 / ASME B1.1, ajustes ISO 286 y Agujero con holgura,
  cónico, Hasta y Referencias.
- Engranajes, cremallera, rueda de cadena ISO 606 y eje escalonado; revisión de geometría e impresión 3D y Reparar
  cuerpo; grafo de nodos sin ventana (tipo Grasshopper; `run_graph` / `bake_graph`).
- Grupo «malla» del MCP/CLI, Limpiar malla y exportar glTF/GLB; patrones avanzados (en puntos, en ruta con giro,
  multitransformar, patrón de operaciones) y copias ligeras (instancias) con `realize_copies`.
- Desfase de caras, aristas y curvas de boceto, Quitar empalmes, reordenar pasos (`move_feature`), repujado en varias
  caras, Apoyar en el plano y exportar líneas ocultas a SVG.
- Texto: panel Carácter (kerning, inclinación, escalas, versalitas, subrayado/tachado) y editor de texto con cursor.
- Navegador: selección sincronizada con la vista, menús contextuales de grupo, boceto y calcomanía,
  buscador por nombre; tira de comandos sugeridos, globo de ayuda con imagen, menú «Más» y buscador en Preferencias.
- Abrir `.f3d` con cada componente en su lugar y las copias como instancias.
- Guardado y recuperación: pregunta «¿Guardar los cambios?» al cerrar, crear o abrir; autoguardado que se borra al
  guardar bien; diálogo «Documentos recuperados»; informes de error por sesión.
- MCP/CLI: boceto completo, ensamble, chapa y materiales; 190 herramientas en 13 grupos (eran 80 en 8 grupos).
- Ejemplo en el README: un motor turbofán a escala 1:1 armado por un agente de IA en la app en vivo, con su render.

### Corregido
- Prueba de tortura: 18 hallazgos (T-01 a T-18); el cálculo que podía colgar la app (autointersección y líneas
  ocultas de formas B-spline) corre ahora en un proceso aparte con tope de tiempo.
- Tanda de bugs de los reportes: asociatividad de perfiles (re-vinculado con aviso), uniones robustas, booleanas con
  avisos de tangencia y coplanaridad, repair que no empeora, roscas largas y chicas, deflexión por pieza en el
  render, fold en pestaña base y mensaje de versión al abrir una receta con operación desconocida; las uniones ya no
  pierden material ni dejan el cuerpo partido en silencio (B-52, B-28).
- Al elegir un color en Aspecto, la selección se marca solo con el contorno y deja ver el color real.

### Seguridad
- MCP `--http`: token Bearer obligatorio (`mcp_http.json` + middleware); tope de 512 MB por miembro del ZIP al
  leer proyectos (`io_archivos/proyecto.py`) y topes también en 3MF y F3D; permisos 0o600 en los JSON de información.
- CI: un job de tests (pytest y ruff) y un escaneo de secretos corren antes de publicar los instaladores; permisos
  del workflow acotados y actions pineadas a SHA.

## [0.1.2] — 2026-10-10

### Agregado
- Texto y vectores: catálogo de fuentes completo (sistema, usuario, variables) y texto sobre una curva.
- Insertar SVG/DXF e imagen vectorizada en el boceto abierto; unir/restar/intersecar perfiles, desfase y
  marco para mover, escalar, girar y espejar.

## [0.1.1] — 2026-10-10

### Corregido
- Ola 1 de bugs de la Prueba 10 y de las pruebas de uso.
- Normal de caras planas con ejes indirectos; pivote de Mover en mallas; deshacer incremental.
- Aviso de cotas por parámetro.

### Cambiado
- El patrón plano de chapa pasa a su propio modo.
- README con cómo descargar los instaladores y listas de brechas de otros programas.

## [0.1.0] — 2026-10-09

Primera versión pública (alfa), probada en Windows y en Ubuntu 24.04 sobre WSL2.

### Agregado
- CAD 3D paramétrico con timeline de pasos, parámetros con unidades y expresiones, bocetos 2D con solver de
  restricciones, sólidos, superficies, chapa metálica, mallas y ensamblaje básico (kernel OpenCascade).
- Instaladores: Windows (.exe, Inno Setup) y Linux (AppImage), armados y publicados por GitHub Actions en
  cada etiqueta `v*`; portada al abrir e ícono de la app.
- Capa para agentes IA: servidor MCP y CLI `omnicad` desde un catálogo único de herramientas, con modo en
  vivo sobre la ventana abierta.
- Rendimiento: arranque rápido (scipy y la malla se cargan al usarlos) y mallas en la placa una sola vez con
  menos detalle a la distancia.

---

El registro de desarrollo detallado (bitácora por sesión, con verificaciones) está en
[PROJECT_LOG.md](PROJECT_LOG.md).
