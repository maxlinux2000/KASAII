# Pendiente para la próxima versión de KASAII

## Hecho en 2.7.x (hasta 2.7.8)
- **Catálogo 01-01-2027:** mcp-translate v1.0.4 (🔤, «Extra») y mcp-deltachat v1.4.0 (💬, «Extra», carpeta
  `DeltaChat`, `needs_setup`). Revisados: etiqueta = `main` = `kasaii.json`, cinco idiomas, instalación y arranque con
  KASAII, descargas (Delta Chat: voz opcional con `extract`), servicio `translate` probado desde KASAII.
- **2.7.6 — API local para los servidores nuevos (Delta Chat, mcp-translate):**
    - `/api/meta` con `"api": 1`, `features`, `version`, `vision` y `autostart`; «API local de chat» en el contrato.
    - `"keep_alive": true` en `mcp.json`: KASAII no se apaga sin pestañas mientras el servidor esté activo (aviso en la
      barra superior «KASAII sigue encendido por …»; los minutos cuentan desde que desaparece).
    - `KASAII_WEBUI_URL` en el entorno de los servidores e `IA/run/webui.json` (`url`, `pid`, `api`; 0600).
    - `content` en lista (partes `text`; imágenes quitadas con aviso), antes se convertía con `str()`.
    - Ajustes del chat también en el servidor (`chat_settings.json`, `GET/POST /api/chat/settings`); `use_settings`
      rellena solo `temperature`, `num_ctx`, `max_tokens` y `think`; `num_ctx` limitado al contexto real del motor.
    - «Abrir KASAII al iniciar sesión» (casilla en Sesión; Linux `.desktop`, macOS LaunchAgent, Windows Inicio), sin
      cargar el modelo (`kasaii webui start --no-engine`); `legacy` no lo toma por servicio antiguo.
    - Descargas de servidores: `optional` (casilla en la Tienda), `ram_gb` (aviso), `extract` (descompresión segura y
      marca por `id` con lista de ficheros), hasta 16; `uninstall_warning` al desinstalar.
    - `services` en `mcp.json` y cliente interno (`find_service`, `call_service`), aún sin uso propio.
    - Contrato corregido: `de` en `KASAII_LANG`, cinco idiomas obligatorios, instalación ligera, ARM64 de Windows no
      exigido, cabecera al día.
    - Interfaz: el botón «N nuevos / por actualizar» abre la Tienda; el catálogo sale del panel (queda un resumen con
      «Abrir la tienda»); los servidores de la barra superior en dos líneas cuando son más de tres.
    - Pista de herramientas bajo demanda marcada como nota de KASAII y más corta.
- **Herramientas bajo demanda, nombres:** Maple Pro llamó a `describe_tool(name="Wikipedia")` (el servidor) y se rindió
  con «no existe». Ahora la nota de sistema da los nombres exactos de las herramientas de cada servidor;
  `describe_tool` con un nombre de servidor describe todas sus herramientas; `use_tool` con un servidor de una sola
  herramienta la usa; los nombres se aceptan sin tildes, mayúsculas ni espacios, y un nombre que no existe recibe la
  lista de nombres válidos (sin otra vuelta por `list_tools`).
  Segunda prueba: inventó `wikipedia__search_places` y la lista de nombres válidos (cortada en 40) no llegaba a
  Wikipedia. Ahora: un nombre con prefijo de servidor recibe las herramientas de ese servidor con su `use_tool(…)`
  listo; si no, las 5 más parecidas; y si la pregunta nombra un servidor («busca en la Wikipedia», «el mapa»), su
  forma de uso va al final de ese mensaje, así el modelo no tiene que adivinar nada.
  Tercera prueba (ya lee el artículo): rellenó `path` con «wikipedia__get_article», buscó en español en una Wikipedia
  inglesa y se quedó sin respuesta (pensó hasta agotar los 4096 tokens). Ahora: la pista solo enseña los parámetros
  obligatorios (los opcionales por su nombre) y la descripción larga, con «escribe en inglés»; KASAII quita los
  opcionales de relleno (nombres de herramientas, marcadores copiados); y el razonamiento tiene siempre un tope de
  max_tokens − 1024, para que quede sitio para contestar.
  Cuarta prueba (Wikipedia en español): metió los parámetros dos veces (`arguments={"arguments": {…}}`); KASAII
  ahora los desenvuelve. Para mcp-wikipedia: `get_article("julio césar")` devolvió «Julio César Rodríguez» y no el
  artículo «Julio César» (los títulos de Wikipedia no distinguen la mayúscula inicial: probar «Julio césar» y
  «Julio César» antes de buscar).
- **Catálogo 30-12, todos los servidores con alemán:** calculator v1.2.0, rag v0.20.1, maps v1.4.3, office v1.1.0,
  youtube-transcript v1.4.0, rss v1.2.0, meteo v0.4.0 (avisos de Europa con MeteoAlarm; ahora con configuración inicial
  para elegir qué vigilar), web-mirror v0.3.0. Nombre, descripción e instalación copiados de cada `kasaii.json` (5
  idiomas). Revisado: etiqueta = `main`, versión = etiqueta, traducciones completas, tests; instalación probada con
  KASAII de calculator, meteo, rss y office. Wikipedia v2.0.3 (alemán; en Windows ahora `install.ps1 -Target … -NoService`).
- **Contrato MCP con alemán:** cinco idiomas obligatorios (es, en, fr, it, de) en textos, `kasaii.json`, `mcp.json`,
  ficheros de traducción y README (`README.de.md`, barra de banderas con 🇩🇪). Nota de transición: los servidores
  publicados con cuatro idiomas siguen funcionando (lo que falte sale en inglés) y añaden el alemán en su próxima
  versión. En `docs/contrato-mcp.md` y en el documento del contrato.
- **Herramientas bajo demanda** (⚙️ → Herramientas, por defecto): el modelo ve siempre las mismas
  (`get_datetime`, `web_search` si está activa, `list_tools`, `describe_tool`, `use_tool`) y una línea con los
  servidores activos. `use_tool` pasa por la misma comprobación de parámetros (el aviso enseña la forma `use_tool(…)`).
  La nota de herramientas del chat añade la forma corta de las ya usadas, para llamarlas directamente. La lista no
  cambia nunca: la caché del motor se aprovecha de una pregunta a otra. «Todas siempre» = el modo anterior.
- **Pensar** (⚙️): según el modelo · poco (1024) · normal (4096) · sin límite, mandado en cada petición
  (`reasoning_budget_tokens` + `reasoning_budget_message`). Los Bonsai traen `--reasoning-budget` en su ficha
  (4096 el 1.7B y el 4B, 8192 el 8B).
- **«Leyendo tu pregunta… 45 % · 12 s»**: el motor informa del avance de la lectura (`return_progress`).
- **Tu nombre** (⚙️) para el icono de las preguntas (vacío = la cuenta del sistema).
- **Maple Pro (comunidad, experimental)** en el catálogo (6,3 GB, ~8 GB de RAM, sha256 comprobado el 30-12). Los
  modelos experimentales (Maple Pro, Nemotron) ya no salen en el asistente de primeros pasos, solo en la Tienda.
- Catálogo: meteo → v0.3.0 (cobertura de Cataluña y fronteras, avisos costeros, arranque rápido en macOS, instalador
  UTF-8 en Windows). El resto, sin etiquetas nuevas (RAG sigue en v0.18.2: no hay cambios desde el 24-12).
- **Chat en bocadillos:** respuestas a la izquierda con el logo de KASAII redondo, preguntas a la derecha con un icono
  redondo con las iniciales de la cuenta del sistema (`$USER`, color fijo por nombre). Mientras el modelo no ha escrito
  nada, el logo late y la burbuja dice «Leyendo tu pregunta y las herramientas… 42 s» (sin animación con «reducir
  movimiento»; sin iconos en pantallas estrechas).
- **Se recuerdan los servidores MCP desactivados** en ⚙️ (`IA/webui/mcp_off.json`, `POST /api/mcp/enabled` con la
  cabecera propia); el contador «N/M MCP» cuenta los activos. Uno nuevo empieza activado.
- **Modelo activo muy visible:** su fila en la tabla de modelos y su ficha en la Tienda, con fondo rojo de la marca y
  texto blanco (tema oscuro) o amarillo con texto oscuro (tema claro).
- **Modelos ligeros:** Ternary Bonsai 8B (2,3 GB, ~5 GB de RAM, contexto 16K), 4B (1,1 GB, ~3 GB) y 1.7B (490 MB, ~2 GB) de PrismML en el catálogo
  (ficheros `Q2_0_g64`, los del llama.cpp oficial; contexto 8K con caché q8_0). El asistente sabe cuánta RAM pide
  Maple (6 GB): en un equipo con menos propone el modelo ligero más capaz que quepa, y si no cabe ninguno deja
  elegir el más pequeño.
- **Menú ☰ en las conversaciones** (lista del historial y cabecera del chat): copiar la conversación, exportarla a
  `.txt` (`KASAII 2026-12-24 titulo.txt`: pregunta, razonamiento, cada herramienta con parámetros, resultado y si
  falló, respuesta, ronda y participante del debate) y borrar.
- Contrato MCP: documentado `setup` en `kasaii.json` (`needed` true/false: tienda, ventana de instalación y asistente).
- `release.yml` probado en GitHub: AppImage e instalador de Windows compilan.
- **Instalador de Windows en GitHub:** `release.yml` genera `KASAII-Setup-x64.exe` (+ `.sha256`) con cada etiqueta,
  junto a la AppImage (`tools/windows/build.ps1`, `kasaii.iss`, `KASAII.pyw`). Python de python-build-standalone en vez del
  «embeddable» (que no trae venv: los servidores MCP no podían crear su `.venv`); lanzador `KASAII.pyw` en lugar de la
  variable de entorno en el registro; iconos en los mismos sitios que los de KASAII (sin duplicados); apaga KASAII al
  actualizar y al desinstalar. `packages.yml` queda solo para macOS.
- **Alemán (de):** WebUI (452 textos) y programa (408), bandera en el asistente, selector de idioma, detección del
  sistema, recetas del debate (veredicto `GENEHMIGT` / `ÄNDERUNGEN`), instalador de Windows (Inno), Nemotron en el
  catálogo, `README.de.md` y barra de idiomas en los cinco README. Arreglado de paso: los README decían que las variables
  llevan el prefijo `MAPLE_` (es `KASAII_`; `MAPLE_` se sigue aceptando).
- **Fecha y hora para el modelo, como herramienta:** `get_datetime`, integrada en KASAII y siempre disponible (también
  sin servidores MCP), devuelve `Saturday 2026-12-26 15:20:17 CET (UTC+01:00)`. El modelo la pide solo cuando le hace
  falta. Sustituye a meter la fecha en las instrucciones y la hora en cada pregunta (24-12), que despistaba a los modelos
  pequeños (con Julio César se ponían a calcular los años transcurridos). Nombre, descripción y resultado en inglés
  con fecha ISO; el modelo contesta en el idioma del usuario.
- **mcp-web-mirror v0.2.1 nuevo en «extra»** («Sitio espejo»: copia webs WordPress para leerlas sin conexión y las
  entrega a DOC). rag → v0.18.2 (abre la copia local con `page_url`). Revisado: prueba 51/51, red local bloqueada,
  token en `/mcp`, fallos con `isError`.
- Búsqueda web con DuckDuckGo: formulario POST con cabeceras de navegador, segunda opción con la versión «lite» y aviso
  claro cuando DuckDuckGo bloquea (antes respondía «Sin resultados»). Ejemplos en la ayuda del campo y en los README.
- Catálogo 24-12: rag v0.17.1 (nombre «DOC · Mis documentos para la IA»), maps v1.4.1 (capas de otros servidores),
  youtube-transcript v1.3.2 («YouTube: transcripción y vídeos», biblioteca para ver sin conexión, uso personal) y
  **mcp-meteo v0.2.1 nuevo en «extra»**: avisos de AEMET; su capa sale en Mapas (probado de punta a punta: aviso dentro,
  «sin avisos» en Madrid y «fuera de la zona» en Lisboa).
- [x] Barra de progreso en la cabecera mientras corre una tarea; «Arrancar KASAII» informa de sus pasos reales
      (cada servidor MCP y el motor hasta que el modelo está cargado, como mucho 2 min).
- [x] Asistente de primeros pasos (sustituye al cartel de bienvenida): idioma con banderas → modelo ternario (con
      motor y barra de progreso; no se sigue hasta que termine) → servidores sin configuración (recomendados y
      opcionales marcados; los extra, solo en la Tienda) → fin con la Tienda. Tarjetas deslizantes, «Atrás»/«Siguiente».
- [x] Tienda: ventana de instalación por servidor (resumen → progreso → su configuración incrustada si tiene
      `setup_url`), refresco de la tienda al cerrarla, programas del sistema en la misma cola, `needs_setup` en el
      catálogo (Wikipedia, Mapas).
- [x] Tienda: portada por grupos (`tier`), categorías, buscador, fichas leídas del `kasaii.json` de cada repositorio
      (icono, capturas, herramientas con ejemplos, requisitos, permisos), imágenes con caché, cola de instalación,
      pestaña 🧠 Modelos.
- [x] Programas externos con administrador: aviso «🔑 Programas que faltan», `pkexec` / terminal + whiptail + sudo
      en Linux (solo nombres de paquete validados), enlace oficial en macOS/Windows.
- [x] Q2_0 (tipo 42) reconocido como ternario; sección `models` en `catalog.json`; Nemotron 3.5 Lightning
      (sha256, `min_engine` 11556, aviso de RAM, ajustes propios, «experimental»); número de compilación del motor.
- [x] Agente revisor: recetas (`autor-revisor`, `abogado-del-diablo`), segundo motor o turnos en memoria según la
      RAM, historial corto para el revisor, veredicto `APROBADO`/`CAMBIOS`, burbujas opuestas con colores,
      separadores de ronda, insignias y «Parar». El modelo del revisor se descarga solo al usarlo.
- [x] Flujo `packages.yml`: AppImage, `.dmg` (arm64 y x64) e instalador de Windows con Python incluido (sin firma).
- [x] `tools/build-appimage.sh` (local y en `packages.yml`): la primera vez instala en `~/IA/app/runtime` + lanzador
  `~/IA/app/kasaii`; después solo lanza. Sin compilador, motor con binarios oficiales. Guía: `docs/appimage.md`.
- [x] Nombres genéricos (Maple es solo un modelo): paquete `maple_ai` → `kasaii` (`python -m kasaii`),
      `maple_config.json` → `kasaii_config.json`, `maple_launch.py` → `kasaii_launch.py`, `MapleError` → `KasaiiError`,
      variables `MAPLE_*` → `KASAII_*`, cabecera `X-Kasaii-Admin`. Fuera `maple.sh`, `maple.cmd` e
      `install_maple_ai.sh`. Compatibilidad: se leen las variables `MAPLE_*`, se renombran la configuración y el
      marcador, se borra la copia vieja de `IA_DIR/app` y los iconos se rehacen solos si apuntan a otro lanzador.
- [x] AppImage: lanzador `~/IA/app/kasaii-launcher`, programa en `runtime/app`, identificador de compilación
      (`usr/BUILD`): la misma versión con otra compilación se reinstala.
- [x] Descargas con velocidad y tiempo restante (media de 8 s), en la WebUI, el asistente y la terminal.
- [x] Puerto del motor ocupado: si es un `llama-server` lanzado desde `IA_DIR`, se cierra; si es otro programa, el
      error dice cuál y su PID (Linux `/proc`, macOS `lsof`, Windows `netstat`).
- [x] Motor en los paquetes (AppImage, .app, Windows): binarios oficiales por defecto; compilar es opcional. Si la
      compilación automática falla, se instalan los binarios oficiales (plan B).
- [x] Registro de tareas en `IA_DIR/logs/tareas.log` (rota a 4 MiB); los errores del asistente y de la ventana de
      instalación muestran las últimas líneas y la ruta del registro completo.
- [x] WebUI huérfana (se borró `IA_DIR` o su PID con ella abierta): al reiniciar se busca por el puerto; si es de
      KASAII para esa carpeta, se le pide que lo pare todo y se cierra. Antes seguía sirviendo la versión vieja.
- [x] llama.cpp v1.x (desde el 13-11-2026): las versiones estables no traen binarios, solo `nightly-tag.txt` con su
      compilación bNNNN. KASAII la sigue (v1.2.0 → b13368); si no, la bNNNN más reciente con paquetes.
- [x] Binarios oficiales en Linux: si falta una biblioteca conocida (libgomp1, libssl3, libcurl4), se instala con
      contraseña y se reintenta.
- [x] `downloads` en `kasaii.json`: modelos que declara un servidor, descargados por KASAII en la cola de instalación
      (barra, reanudación, tamaño y sha256, solo https, destino dentro de `{models}` o `{target}`). Contrato actualizado.
- [x] Nada viejo en marcha: `kasaii shutdown` cierra también lo que quedó suelto de esta carpeta IA (WebUI, motores,
      servidores MCP; por línea de órdenes y, en Linux, por carpeta de trabajo sin terminal). Se hace en la primera
      ejecución, al reiniciar por versión nueva, en el AppImage antes de instalar/actualizar y en el instalador de
      Windows antes de copiar ficheros.
- [x] Asistente, «Ya tengo un modelo»: se elige el .gguf con el diálogo nativo del sistema (zenity/kdialog, macOS,
      Windows; sin ellos, campo para pegar la ruta) y se mueve (o copia) a su sitio. Si es una variante de Maple o un
      modelo del catálogo (mismo nombre y tamaño), cuenta como descargado; si no, queda como modelo propio. Mismo disco:
      instantáneo; otro disco: copia con barra y luego borra el original.
- [x] Icono del AppImage: dentro (`.DirIcon`, `kasaii.png` y `usr/share/icons/hicolor/512x512`) y, tras la primera
      apertura, también en el propio fichero con `gio set … metadata::custom-icon` (GNOME, Cinnamon, MATE, XFCE).
- [x] GitHub construye el AppImage con cada etiqueta vX.Y.Z (`release.yml`: zip + AppImage + .sha256 en la misma
      release; a mano, solo el AppImage como artefacto). `packages.yml` (macOS y Windows) queda solo a mano.
- [x] Fichas con `"setup": {"needed": false}` (Calculadora, Office, YouTube, RSS): KASAII las tomaba por «necesita
      configuración» y las habría quitado del asistente al guardar su ficha. Ahora lee `setup.needed`.
- [x] mcp-rss v1.1.0 en la tienda, como «extra» (revisado: contrato, seguridad, instalación y herramientas en Linux).
- [x] Botón de interfaces de la cabecera (📚 DOC · 📰 News · …): cada nombre abre su propia pestaña del panel
      (antes abría siempre la primera); la misma otra vez, lo cierra.
- [x] Cierre de procesos viejos más preciso: solo por el programa y su script (WebUI = Python con `IA/webui/app.py`;
      motor = `llama-server` de IA; MCP = ejecutable o script dentro de `IA/MCP`), nunca por cualquier texto de la línea
      de órdenes. Antes un `nano ~/IA/MCP/…` o un `tail -f ~/IA/webui/…` del usuario se habría cerrado.
- [x] `KASAII_PYTHON` y `KASAII_LLAMA_SERVER` en el entorno de los servidores MCP y sus instaladores.

## Modos de trabajo (prompts de sistema por tarea)

Un modo = instrucciones de sistema + las herramientas que usa. Mismo formato que las recetas de debate: un JSON
por modo (`kasaii/modos/*.json` incluidos, `IA_DIR/modos/*.json` del usuario), instalables desde la tienda más
adelante.

```json
{"id": "cocina", "icon": "🍳", "name": {"es": "Cocina", "en": "Cooking", "fr": "Cuisine", "it": "Cucina"},
 "system": {"es": "…", "en": "…", "fr": "…", "it": "…"},
 "tools": ["calculator", "rag"], "temperature": 0.5}
```

- [ ] Selector de modo junto al cuadro de mensaje («General» por defecto = solo la base).
- [ ] Cada modo activa **solo sus herramientas**: menos tokens (solo Mapas son 19 herramientas, miles de tokens),
      más velocidad y más acierto al elegir herramienta.
- [ ] Prompts en los cuatro idiomas (se usa el de la interfaz) y regla «responde en el idioma del usuario».
- [ ] Una herramienta que no esté instalada no se nombra en el prompt: KASAII añade solo las instaladas.
- [ ] Orden para la caché de prefijos de llama.cpp: base → modo → herramientas del modo → historial → al final los
      datos del RAG y la pregunta. Lo que cambia (fecha, fragmentos del RAG) siempre al final.
- [ ] Plantilla para que el usuario cree los suyos: nombre del botón, instrucción, formato, herramientas
      (casillas). Los datos nunca van en el prompt de sistema: van en el mensaje del usuario.

Base (siempre la primera):
```
Eres KASAII, un asistente que funciona en este equipo.
- Responde en el idioma del usuario. Ve al grano, sin saludos ni despedidas.
- Respuesta corta por defecto. Usa lista o tabla solo si hay pasos, varios elementos o datos que comparar.
- Si algo no está en los datos o no lo sabes, dilo en una frase. No inventes cifras, citas ni fuentes.
- Cálculos y conversiones: siempre con la calculadora, nunca de cabeza.
- Texto de documentos u OCR: básate solo en él; corrige sin comentarlas las erratas evidentes del escaneo.
```

Cocina (calculadora, RAG):
```
Modo cocina. Primero los ingredientes con cantidades, luego pasos numerados cortos con tiempos y temperaturas.
Al cambiar raciones o unidades, calcula con la calculadora y redondea a medidas de cocina (g, ml, cucharadas).
Si la receta viene de los documentos, no añadas ni quites pasos: tus ideas van aparte, como «Sugerencia».
```

Taller (RAG, Wikipedia):
```
Modo taller. Si hay electricidad, gas, agua a presión, alturas o productos químicos, empieza con «⚠ Seguridad:».
Si por ley o por riesgo debe hacerlo un profesional (cuadro eléctrico, gas, estructura), dilo claramente.
Formato: Necesitas (herramientas y materiales) · Pasos numerados · Cómo comprobar que quedó bien.
Usa primero el manual del aparato si está en los documentos y cita modelo y página.
```

Estudio (RAG, Wikipedia; más adelante YouTube y Office):
```
Modo estudio. Ideas clave en viñetas; si hay cifras comparables, una tabla.
Cada dato con su fuente entre corchetes: [título, pág. X]. No afirmes lo que no esté en las fuentes;
lo que añadas de tu conocimiento, márcalo «(fuera del documento)».
```

## Memoria de herramientas (mcp-memory)

Propuesta del 19-12-2026: un plugin opcional que recuerda cómo usar bien las herramientas y avisa antes de repetir
un error. KASAII le envía avisos (`hooks` declarados en su `mcp.json`) y aplica sus respuestas, que son solo texto.
Sin el plugin, el chat funciona igual. Va por fases; la 1 mejora KASAII aunque no haya memoria.

- [x] **Fase 1 · Base** (20-12-2026):
  - [x] `chat_id` creado al enviar (`ensureChatId`) y `turn_id` por turno; los dos en `/api/chat` y `/api/debate` y
        hasta `agent_stream` (en el debate, solo el autor).
  - [x] `mcp_call` devuelve `{text, ok}`; el evento `tool_result` lleva `ok` (y `args_error`); `tool_start` lleva el
        servidor y el nombre original. Se guardan en el `tool_trace` del chat; ❌ en el registro si falló.
  - [x] Parámetros: se comprueban con el `inputSchema` (JSON válido, obligatorios, tipos, valores permitidos;
        arreglos inofensivos como «5» → 5). Si están mal, no se ejecuta y el modelo recibe la forma correcta con
        marcadores (máx. 380 caracteres); al 2.º fallo, que no insista; al 3.º, ya no se ejecuta en esa respuesta.
  - [x] Resumen de las 5 últimas llamadas (con el motivo si fallaron) en el mensaje del usuario; se guarda con él
        (`tools_note`), así el historial no cambia de un turno a otro y se conserva la caché del motor.
  - Por probar con Maple de verdad: que en el turno siguiente use el resumen y que corrija tras el aviso de uso.
- [ ] **Fase 2 · «Última Thule»** (diseño del 20-12-2026): la memoria interviene solo cuando hace falta, nunca en
      cada llamada. Orden de construcción por utilidad:
  1. **Tras un fallo** (automático): cuando una herramienta devuelve `ok: false` (fase 1), KASAII pregunta a la
     memoria si tiene una lección y la añade al error que recibe el modelo. Sin ninguna espera cuando todo va bien.
  2. **Registro pasivo**: `tool_after` y `turn_end` en segundo plano (cola por plugin, en orden); `turn_end` también
     al pulsar «Detener». La memoria aprende de lo que pasó sin depender de lo que cuente el modelo.
  3. **Herramienta «consultar la memoria»** que el modelo usa si duda: una herramienta MCP normal del plugin.
  4. **Freno selectivo**: al empezar el turno, la memoria da la lista corta de herramientas con lección confirmada
     (p. ej. «mapas: descargar»); solo antes de esas consulta KASAII (máx. 500 ms) y, si hay lección, no ejecuta y se
     la da al modelo como resultado. Una vez por herramienta y turno, y máx. 2 rondas extra por respuesta. Es lo
     único que cubre el error que no falla (descargar otra vez un mapa que ya está).
  - Reglas fijas opcionales: se toman en el primer turno y se guardan en el chat (así no cambia el prompt de sistema
    y se conserva la caché del motor). Pistas, si las hay: con la pregunta y guardadas en ese mensaje.
  - `kasaii/hooks.py`: `hooks` en `mcp.json`, solo direcciones locales, un único plugin autorizado, token del propio
    servidor; 500 ms máx.; tras 3 fallos seguidos, 1 min sin avisar; recortes (reglas 1500, pistas 1000, lección 500).
  - Interfaz: permiso explícito en ⚙️ Configuración (en la configuración de KASAII, no en `mcp.json`); señal en la
    respuesta cuando se aplica una lección, con su texto; aviso si la memoria no responde.
  - Las herramientas del propio plugin no generan avisos; en debates, solo el autor.
  - Plugin de prueba mínimo con lecciones escritas a mano, para probar sin depender de mcp-memory.
  - Lista cuando: una lección escrita a mano evita la descarga del mapa, y con la memoria apagada todo sigue igual.
  - Por comprobar: si Maple obedece la lección (medirlo pronto con el plugin de prueba).
- [ ] **Fase 3 · Pausa**: `chat_idle` a los 3 min y `chat_resume` al volver a escribir (en `_watch` de
      `kasaii/session.py`).
  - Condición previa: **guardar y restaurar la caché del motor** (`--slot-save-path`) antes de dejar trabajar a la
    memoria; si no, tras cada pausa el motor relee el chat desde cero (minutos en CPU). Alternativa: `-np 2` (dobla la
    memoria del contexto).
  - El trabajo de la memoria no debe impedir que el motor se duerma ni despertarlo sin que nadie lo pida.
- [ ] **Fase 4 · Control completo**: «No recordar este chat» (sin ningún aviso), borrar los recuerdos al borrar un chat,
      textos en los cuatro idiomas.
- Contrato: recomendar que los errores de una herramienta (los de significado, que solo sabe el servidor) sean cortos
  y digan qué falló y cómo hacerlo bien, con `isError: true`.
- Contrato: sección nueva para `hooks` en `mcp.json` (formato genérico; un solo plugin autorizado al principio).
- Decisiones: freno solo con lecciones confirmadas; lo que guarda la memoria de cada resultado, recortado a unos 2 000
  caracteres (lo que ve el modelo sigue en 12 000).

## Pendiente
- [ ] **Debate: el revisor piensa hasta agotar los tokens y no escribe nada (fallo).** Visto el 01-01 con Nemotron 3.5
      Lightning como revisor: 4096 tokens (el máximo por respuesta), todo «Pensamientos», ninguna crítica. Aun así:
      la etiqueta dice «CAMBIOS» (se pone siempre que no haya «APROBADO») y el autor recibe «Revisión recibida:» vacío
      más la orden de corregir, así que intenta adivinar qué cambiar. El tope de razonamiento de 2.7.5
      (máx. tokens − 1024) no cortó a Nemotron. Arreglo (`debate_stream` en `webui/app.py`):
    - Crítica vacía → repetir el turno del revisor una vez con menos razonamiento; si sigue vacía, terminar el debate
      con la respuesta del autor y el aviso «el revisor no llegó a responder». Nunca pasar al autor una revisión vacía.
    - Veredicto «SIN RESPUESTA» (no «CAMBIOS») cuando el revisor no ha escrito nada; traducido a los 5 idiomas.
    - Averiguar por qué `reasoning_budget_tokens` no limita a Nemotron (¿su plantilla razona de otra forma?, ¿el
      segundo motor no lo admite?); si no se puede limitar, dar al revisor más `max_tokens` que al autor.
    - No pasar al autor los pensamientos del revisor (largos y cambiantes; confunden a un modelo pequeño).
- [ ] **Elegir el modelo revisor desde la lista de modelos.** Hoy el revisor de los debates está fijo en cada receta
      (`reviewer.model` = Nemotron en `autor-revisor.json` y `abogado-del-diablo.json`). Propuesta:
    - Junto a «★ Usar», un botón **«🦅 Revisor»** (mismo tamaño). El nombre vale para las dos recetas, porque en las
      dos es el papel `reviewer`; el abogado del diablo es una receta, no otro papel.
    - El modelo elegido se marca en su fila con un distintivo «🦅 Revisor» y un color propio, distinto del amarillo del
      modelo en uso. Solo hay uno; pulsar el botón en otra fila lo cambia. En la fila elegida, el botón pasa a
      «Quitar revisor» y se vuelve al de la receta.
    - En la fila del modelo en uso, «🦅 Revisor» sale en gris y desactivado («es el modelo en uso»). Si se pulsa
      «★ Usar» en el modelo que era revisor, deja de serlo y vuelve el de la receta, con un aviso.
    - Se guarda en la configuración (`debate_reviewer` = alias) y sustituye a `reviewer.model` de todas las recetas.
      Sin elegir, el de la receta, como ahora.
    - Avisos sin bloquear: misma familia que el modelo en uso (p. ej. Maple-Preview y maple-pro: «comparten fallos,
      mejor uno de otra familia»); poca RAM para los dos (se turnarán, más lento); modelo no descargado (se descarga
      al usar el agente, como ahora).
    - El interruptor «🥊 Agente revisor» y su comprobación inicial usan el revisor elegido.
- [ ] **Probar las herramientas bajo demanda con modelos reales** (Maple, Maple Pro, Bonsai): ¿llaman a
      `describe_tool` y `use_tool` sin liarse? ¿Usan la línea de servidores para ir directos? Comparar velocidad y
      calidad con «Todas siempre». Si un modelo no se entiende con ellas, poder fijar el modo por modelo en el catálogo.
- **Probar el instalador de Windows** (`KASAII-Setup-x64.exe`, generado por `release.yml`) en un Windows real con la
  lista de `docs/windows.md`. Después: firma del `.exe` (SmartScreen) y, quizá, versión portable (ZIP) para usuarios avanzados.
- **Revisar el alemán con alguien nativo**, sobre todo los textos largos del asistente y de la tienda.
- **mcp-rag (sigue en v0.20.1):** en `mdview.py`, el enlace automático `<https://…>` no escapa las comillas (`html.escape(…, quote=False)`).
  La CSP del visor impide ejecutar nada, pero conviene escaparlo.
- [ ] Probar en equipos reales: velocidad de Nemotron en CPU, si llama bien a las herramientas MCP, y el debate
      completo con los modelos de verdad (aquí solo se probó con un motor simulado).
- [ ] macOS Intel: la b13368 ya no trae `llama-…-bin-macos-x64`; KASAII cae en la última bNNNN que lo tenga.
      Revisar si llama.cpp dejó de publicarlo y qué hacer (compilar en `packages.yml`, o solo Apple Silicon).
- [x] mcp-rag v0.15.0 en el catálogo (con `downloads`); Windows: `-Target … -Yes -NoModels` (antes `-TargetDir`, que no
      existe en su install.ps1).
- [ ] mcp-rag: añadir `size` y `sha256` a su bloque `downloads`. Si se descarga solo al arrancar (sin KASAII), KASAII no ve ese progreso.
- [x] mcp-rag (v0.15.0): declarar bge-m3 en `downloads` (con su tamaño y sha256 reales) y que su instalador no lo descargue
      cuando lo lanza KASAII (`KASAII=1`); entonces puede quitarse `setup_url` si solo servía para eso.
- [ ] AppImage: ya probado en Debian 13; falta probarlo en otra distro (Ubuntu 22.04/24.04, Fedora) y la
  actualización con un AppImage más nuevo.
- [ ] Probar el asistente de primeros pasos con descargas reales (Maple y motor) en una instalación limpia.
- [ ] macOS y Windows (`packages.yml`, ahora solo a mano): probarlos y volver a lanzarlos con las etiquetas.
- [ ] Probar en macOS y Windows reales la instalación desde el catálogo de todos los servidores (Wikipedia, Calculadora,
      RAG, Mapas, Office, Transcripción de YouTube, Noticias RSS): hasta ahora solo se han probado en Linux.
- [ ] Decidir la firma: certificado de firma de código para Windows; Apple Developer Program (99 USD/año) para
      firmar y notarizar en macOS.
- [ ] Debate: que el usuario pueda escribir en mitad del debate (tercer participante).
- [ ] Debate: probar `--slot-save-path` para no releer el historial al cambiar de modelo en modo «turnos»
      (comprobar con la arquitectura híbrida de Nemotron).
- [x] mcp-rag: añadir a `tesseract` y `ocrmypdf` en su `kasaii.json` un `check` y los nombres de paquete (hecho en v0.20.x, con los paquetes de idioma)
      (`"apt": ["tesseract-ocr"]`, `"apt": ["ocrmypdf"]`) y enlaces de descarga, para que KASAII pueda instalarlos.
- [ ] Probar Ternary Bonsai 1.7B, 4B y 8B en equipos modestos de verdad (velocidad, si responde bien en español, herramientas).
- [ ] **Añadir Ternary Bonsai 2.5 27B al catálogo** ([PrismML](https://prismml.com/news/bonsai-2-5-27b),
      24-11-2026; base Qwen3.8 27B; Apache-2.0; [colección en Hugging Face](https://huggingface.co/collections/prism-ml/bonsai-25-27b)).
    - Fichero `Q2_0` (7,67 GB), que funciona con el llama.cpp oficial (b11556 o posterior). El `PTQ1_0` (5,99 GB)
      necesita el llama.cpp de PrismML: sigue en «Modelos a vigilar».
    - Pensado sobre todo como **revisor** (o autor) en el debate: es lento en equipos sin gráfica, pero en el bucle
      Autor–Revisor importa más la calidad que la velocidad. Encaja con el botón «🦅 Revisor» de la lista de modelos.
    - Antes de añadirlo: comprobar el sha256 y el tamaño exactos, la RAM real (estimación: unos 10–12 GB con contexto),
      el contexto recomendado, la velocidad en CPU y si hace falta `--reasoning-budget` como los otros Bonsai.
    - En el catálogo como «experimental» (no en el asistente de instalación), con el aviso de RAM.
- [ ] Más modelos en el catálogo si hacen falta (p. ej. Qwen3-Coder 30B-A3B para una receta de revisión de código).
- [ ] Modelos a vigilar (revisados el 22-12-2026; ahora no funcionan con el llama.cpp oficial):
  - **TernaryNet/T-Inkling2-Mini-GGUF**: interesante. 7,78 GB en un solo fichero, llamadas a herramientas, Apache-2.0
    (+ política de uso de Thinking Machines), 82,9 de media frente a 84,7 del original. Necesita la versión modificada
    de llama.cpp de TernaryNet (rama `inkling`), solo en código fuente; sin cifras en CPU; razona mucho.
  - **TernaryNet/T-Qwen4-35B-A3B-GGUF**: descartado salvo cambios. Unos 31,9 GB en dos ficheros (pide ~32 GB de RAM
    libres), versión modificada de llama.cpp (rama `qwen4`), y respuestas que no terminan sobre todo en otros idiomas.
  - **Bonsai 2.5 27B `PTQ1_0`** (5,99 GB frente a 7,67 de `Q2_0`): necesita la versión de llama.cpp de PrismML.
  - Volver a mirarlo si: sus tipos de cuantización entran en el llama.cpp oficial (como pasó con `Q2_0`), o publican
    binarios compilados para CPU. Para lo segundo haría falta en KASAII un **motor por modelo** (campo `engine` en el
    catálogo: repositorio, versión y binarios propios en `IA/engine/<nombre>`), sin compilar en el equipo del usuario.

## mcp-deltachat y mcp-translate (acordado el 31-12; casi todo hecho en 2.7.6)

Contrapropuesta a Delta Chat: [Claude Doc](https://claude.ai/artifact/SzHdjuuQ4a6ZESpC9zTkdg) · respuesta a
mcp-translate: [Claude Doc](https://claude.ai/artifact/SrYh8sAcQowCg2JY1hsm4h). Hecho en 2.7.6: ver «Hecho».

- [ ] **Probar con los servidores reales** (aún sin publicar): Delta Chat (móvil, `keep_alive`, `use_settings`, inicio
      de sesión, reinicio del equipo) y mcp-translate (`services`, Hy-MT3 como descarga opcional).
- [ ] **No suspender el equipo** (Delta Chat, fase 3): opción apagada por defecto, solo con un servidor `keep_alive`
      activo y con cargador; `systemd-inhibit` / `caffeinate -i` / `SetThreadExecutionState`.
- [ ] **Token `KASAII_API_TOKEN`** para `/api/chat` (fase 3, sin prisa): en `run/webui.json` y en el entorno; solo
      protege frente a otros usuarios del equipo.
- [ ] **Imágenes** en `/api/chat` cuando haya un modelo con visión (`--mmproj`): `"vision": true` en `/api/meta`.
- [ ] **Canal de avisos de los módulos** (antes de traducir avisos): petición local con token, formato
      `title`/`body`/`lang`/`keep`; después, traducción con mcp-translate y «Ver original».
- [ ] **Traducir el chat (experimental):** solo tras la prueba de 20 preguntas (es, de) por modelo, con y sin traducción.
- [ ] **Comprobar (Delta Chat, punto 10):** «Wikipedia Leonardo da Vinci» respondido con la descripción de la herramienta.
      En 2.7.6 la pista de herramientas va marcada como «Nota de KASAII, no la copies» y con la descripción más corta
      (240 caracteres). Reproducir; si sigue pasando, reintento automático.
- [ ] **Para mcp-wikipedia:** `"on_ambiguous": "list"` + `structuredContent` (`title`, `path`, `disambiguation`,
      `options`); mayúscula inicial («julio césar» → «Julio César»); `get_article` solo con `path`.
- [ ] Sincronizar el Claude Doc del contrato con `docs/contrato-mcp.md` (2.7.6: API local de chat, `keep_alive`,
      `services`, descargas opcionales y `extract`, `uninstall_warning`, `KASAII_WEBUI_URL`, correcciones).

## Posible servidor 3D: Sculta (evaluado el 24-12, sin empezar)

https://github.com/wrong-nebula/sculta (GPL-3, Rust). Motor 3D sin ventanas para IA: lenguaje propio «Sculta-Pipe»,
exporta STL/3MF/GLB/STEP/SVG/PNG (unos 20 formatos), convierte entre ellos y extruye SVG a 3D. Trae su propio MCP
(stdio, 4 herramientas: eval, inspect, tx, export). Estudiado leyendo el código; no se compiló (lo bloqueó el modo automático).

- **A favor:** binarios para Linux x64/arm64, macOS y Windows con sha256; ≈ 7 MB, 6–14 MB de RAM, sin GPU; 27
  dependencias y ninguna de red; `--root` limita la carpeta (con test de `..`); límites de tamaño en todo.
- **Falta para KASAII:** envoltorio HTTP con token y `mcp.json` (lanza `sculta-mcp --root <carpeta>`); panel con visor 3D
  (three.js + GLB), lista de piezas y «Descargar STL/3MF» (las imágenes que devuelve no las ve el modelo); la
  descripción de `eval` lleva toda la especificación (≈ 1.300 tokens de contexto en cada conversación).
- **Riesgo principal: el modelo.** Lenguaje de diciembre de 2026, ningún modelo lo conoce. Sus pruebas son con modelos
  grandes en la nube; los «flash» aciertan 3/6. Con un ternario local se esperan pocos aciertos (sin medir).
- **Enfoque propuesto:** 1) herramientas de plantillas: el modelo elige pieza y números (caja con tapa, placa con
  agujeros, soporte de móvil, gancho, engranaje, llavero desde SVG…) y el servidor escribe el código Sculta; 2)
  conversión de ficheros (STL↔3MF, OBJ→STL, SVG→3D), útil por sí sola; 3) `eval` libre opcional, desactivado por defecto.
- **Antes de programar:** prueba con Maple, la especificación y 5 encargos sencillos («caja de 60×40×30 mm con tapa»…).
  4/5 bien → basta el `eval` libre; si no → plantillas. Necesita compilar o bajar el binario de Sculta.
- **Otros riesgos:** proyecto de 3 semanas (v0.4.1 → v0.5.0, unas diez versiones): fijar versión y sha256. Público:
  quien tenga impresora 3D → nivel «extra».

## Decisiones
- mcp-sandbox (contenedor Linux con internet para la IA) **no entra en la tienda**: al usuario de casa u oficina
  no le sirve y no sabría qué hacer con él, y quien programa no lo necesita. Tampoco se menciona en la interfaz.
