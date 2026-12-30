**🇪🇸 Español** · [🇬🇧 English](README.en.md) · [🇫🇷 Français](README.fr.md) · [🇮🇹 Italiano](README.it.md) · [🇩🇪 Deutsch](README.de.md)

# KASAII: tu IA en casa (Linux · macOS · Windows)

IA local con modelos ternarios (**Maple-Preview** por defecto) sobre llama.cpp, servidores MCP instalables desde un catálogo y todo gestionado desde una WebUI.

Un solo proyecto con tres piezas:

| Pieza | Qué es | Dónde queda |
|---|---|---|
| **Motor** | llama.cpp + API compatible con OpenAI | `~/IA/llama.cpp` o `~/IA/engine` |
| **Modelos** | **Maple-Preview** por defecto, más cualquier GGUF ternario (TQ1_0/TQ2_0) que añadas por URL | `~/IA/Modelos` |
| **WebUI** | interfaz web de chat con MCP, búsqueda web y conversaciones guardadas | `~/IA/webui` |

```
Chat en el navegador:  http://127.0.0.1:9999
API para otros clientes (Page Assist, Open WebUI, Continue, Cursor…):
                       http://127.0.0.1:10000/v1   modelo: maple-preview   API key: cualquiera
```

**Todo se gestiona desde la WebUI**, en el navegador: el chat y, en el panel superior desplegable
**🧠 Modelos y motor**, los modelos, el motor y los parámetros del servidor. Por debajo hay un programa en
Python (solo biblioteca estándar, sin venv ni tkinter) que también se usa desde la terminal. Funciona igual
en los tres sistemas y sustituye a los scripts bash `1_…`–`4_…` y a los instaladores propios de la WebUI.

---

## Arranque rápido

| Sistema | Abrir KASAII (WebUI en el navegador) | Terminal |
|---|---|---|
| **Linux** | `./kasaii.sh` | `./kasaii.sh install` |
| **macOS** | doble clic en **`KASAII.command`** (la 1.ª vez: clic derecho → Abrir) | `./kasaii.sh install` |
| **Windows** | **`KASAII-Setup-x64.exe`** de la release (en pruebas; ver [docs/windows.md](docs/windows.md)) o doble clic en **`kasaii.cmd`** | `kasaii.cmd install` |

El lanzador instala la WebUI en `~/IA/webui`, crea el **icono de KASAII** en el escritorio y en el menú, y abre
`http://127.0.0.1:9999`. La primera vez se abre el **asistente de primeros pasos**:
1. idioma;
2. modelo ternario: instala el motor y descarga el modelo, con barra de progreso, velocidad y tiempo restante;
3. herramientas que funcionan sin configurar;
4. fin.

A partir de ahí, ábrelo siempre desde el icono.

## Cómo funciona una sesión (sin servicios en segundo plano)

KASAII no deja nada instalado como servicio: ni systemd, ni launchd, ni tareas programadas. Al pulsar el icono:

1. Si KASAII ya está abierto, solo se abre el navegador.
2. Si no, arranca la WebUI, y esta arranca el **motor** (si está instalado) y todos los **servidores MCP** de
   `~/IA/MCP/` que tengan lanzador. Todo queda como procesos de KASAII, con su registro en `~/IA/logs/`.
3. Con el motor **sin uso 10 minutos**, se duerme y libera la RAM. La siguiente pregunta lo despierta y el chat
   muestra «El motor está despertando: cargando el modelo en memoria… N s», y luego «⏰ motor despierto en N s».
   También cuenta como uso lo que hagan otros clientes (Page Assist…) contra la API, gracias a `--metrics`.
4. Con **10 minutos sin ninguna pestaña de KASAII abierta**, se apaga todo: motor, MCP y WebUI.
5. **«⏻ Apagar»** (en la cabecera de la topbar) lo para todo al momento.

Los dos plazos se cambian en **🧠 → Sesión** (0 = nunca). Lo que arrancó otro programa (un servicio antiguo,
un MCP lanzado a mano) se usa, pero nunca se para.

### Requisitos

- **Python 3.10 o superior** y un navegador.
  - Debian/Ubuntu: `sudo apt install python3`.
  - macOS: Python de [python.org](https://www.python.org/downloads/macos/) o `brew install python`.
    El `python3` de Apple (Command Line Tools) es 3.9 y no sirve.
  - Windows: [python.org](https://www.python.org/downloads/windows/) (si no lo tienes, `kasaii.cmd` se ofrece a instalarlo con winget).
- 8 GB de RAM como mínimo (16 GB recomendados) y unos 10 GB de disco libre.
- CPU x86-64 con AVX2, o Apple Silicon / ARM64.

---

## Cómo se obtiene el motor (llama.cpp)

| Método | Por defecto en | Qué hace |
|---|---|---|
| `source` | **Linux** | Compila con `-DGGML_NATIVE=ON`, que da el binario más rápido. Instala git, cmake y build-essential con apt, y pide la contraseña con `pkexec` desde la interfaz o con `sudo` desde la terminal. |
| `prebuilt` | **Windows, macOS** | Descarga los binarios oficiales de la última *release* de `ggml-org/llama.cpp` (`win-cpu-x64/arm64`, `macos-arm64/x64`, `ubuntu-x64/arm64`). No necesita compilador. |

Puedes cambiarlo en **🧠 Modelos y motor → Instalación del motor** o con `kasaii install --method prebuilt|source`.
Si hay que compilar en Linux, las dependencias se instalan con `pkexec`, que pide la contraseña en una ventana del
sistema. Si eso no es posible, el registro indica qué orden ejecutar en una terminal.
Upstream ya trae la arquitectura `maple`. El fork de DeepGrove sigue disponible con `source_repo: "deepgrove"`.

**Mac con Apple Silicon:** con `device: auto` las variantes TQ2_0 se ejecutan en la GPU (Metal) y las
TQ1_0 en la CPU, porque Metal no acelera TQ1_0.

---

## Modelos

- **Maple-Preview** es el modelo por defecto. Tiene las variantes `tq2` (recomendada), `tq2_f16`, `tq1` y `tq1_f16`.
- **Otro modelo ternario:** en **🧠 Modelos y motor → Añadir modelo ternario**, pega la URL. También sirve:
  ```bash
  kasaii model add https://huggingface.co/ORG/REPO/blob/main/modelo-TQ2_0.gguf --use
  kasaii model add hf://ORG/REPO/modelo-TQ2_0.gguf --alias mi-modelo
  kasaii model add /ruta/a/modelo.gguf            # fichero local: se registra, no se copia
  ```
  Los enlaces `/blob/` de Hugging Face se convierten solos en enlaces de descarga. La descarga se puede
  reanudar. Al terminar se **analiza la cabecera GGUF** (arquitectura y tipos de tensores) y, si el modelo
  no tiene tensores TQ1_0/TQ2_0, se pregunta antes de registrarlo. Para repositorios privados o con
  licencia que aceptar, define `HF_TOKEN`.
  - Los modelos partidos en varios ficheros (`-00001-of-0000N.gguf`) todavía no están soportados.
  - Los modelos **BitNet I2_S** (bitnet.cpp) no funcionan con llama.cpp oficial, y el análisis lo avisa.
  - El modelo tiene que ser de una arquitectura que tu llama.cpp conozca. Si no, el servidor no arrancará
    y el registro dirá por qué.

```bash
kasaii model list                 # * = activo, ✅ = descargado
kasaii model use maple:tq1        # o el id de un modelo propio
kasaii model info mi-modelo       # arquitectura y % de pesos ternarios
kasaii model remove mi-modelo
```

---

## Línea de órdenes

`kasaii` significa `./kasaii.sh` (Linux/macOS) o `kasaii.cmd` (Windows).

```bash
kasaii                      # arranca la WebUI y la abre en el navegador (= kasaii open)
kasaii install [-y] [--method auto|prebuilt|source] [--no-model] [--no-webui] [--no-shortcuts]
              [--update-engine] [--dry-run]
kasaii status
kasaii shutdown                        # apagar KASAII: motor, MCP y WebUI
kasaii start | stop | restart          # motor + WebUI, en segundo plano (registros en IA_DIR/logs/)
kasaii mcp list|start|stop [carpeta]   # servidores MCP de IA_DIR/MCP
kasaii catalog list|refresh|install|uninstall [id]   # catálogo de servidores MCP
kasaii update [--check]                # versión nueva de KASAII
kasaii services list|disable           # servicios en segundo plano antiguos que apuntan a IA_DIR
kasaii shortcuts install|remove [--no-desktop]
kasaii serve [-- --flag-extra]         # solo el motor (con argumentos extra para llama-server)
kasaii webui install|start|stop|restart|status|open|uninstall [--purge [--chats]]
kasaii chat                            # chat en la terminal (llama-cli)
kasaii engine install|update|info
kasaii config [show|path|edit]
kasaii uninstall [--purge]
kasaii --ia-dir /otra/carpeta …
```

### Iconos

| Sistema | Menú | Escritorio |
|---|---|---|
| Linux | `~/.local/share/applications/kasaii.desktop` | `kasaii.desktop` (marcado como de confianza en GNOME) |
| macOS | `~/Applications/KASAII.app` (icono `.icns` generado con `sips`/`iconutil`) | alias `KASAII` |
| Windows | menú Inicio › `KASAII.lnk` (lanza `pythonw`, sin ventana) | `KASAII.lnk` |

### Servicios antiguos

Las versiones anteriores de este programa y los instaladores de los MCP dejaban servicios que arrancaban solos
al iniciar sesión. KASAII los detecta (cualquier servicio de usuario systemd, LaunchAgent, tarea programada o
lanzador de *Inicio* que mencione `~/IA`) y los muestra en la topbar con un botón para desactivarlos:

- Los de versiones anteriores de este programa se quitan.
- Los demás (por ejemplo, `mcp-office.service`) **solo se desactivan**, y se indica la orden para volver a activarlos.

Con un servicio aún activo no pasa nada malo: KASAII ve que el servidor ya responde y lo usa sin arrancar otro.

---

## Configuración

Todo se guarda en **`IA_DIR/kasaii_config.json`** (por defecto `~/IA`, o `%USERPROFILE%\IA` en Windows).
Se crea sola, se puede editar a mano o desde **🧠 Modelos y motor → Parámetros del servidor**, y los cambios se aplican al
reiniciar el servidor.

| Clave | Por defecto | |
|---|---|---|
| `active_model` | `maple` | o el id de un modelo propio |
| `models.maple.variant` | `tq2` | `tq2`, `tq2_f16`, `tq1`, `tq1_f16` |
| `server.port` | `10000` | |
| `runtime.threads` | `null` | automático: la mitad de los hilos lógicos, como máximo 8 (4 en un i5-8350U) |
| `runtime.context_size` / `max_tokens` | `32768` / `8192` | |
| `runtime.device` | `auto` | `cpu` o `gpu` |
| `sampling.temperature` | `0.6` | DeepGrove recomienda 1.0 |
| `engine.method` | `auto` | `prebuilt` o `source` |
| `kasaii.github_repo` | `""` | `usuario/repositorio` de KASAII en GitHub (actualizaciones y catálogo) |

**Variables de entorno** (tienen prioridad sobre el JSON): `KASAII_PORT`, `KASAII_THREADS`, `KASAII_CTX`,
`KASAII_MAXTOK`, `KASAII_VARIANT`, `KASAII_ACTIVE_MODEL`, `KASAII_TEMP`, `KASAII_TOP_P`, `KASAII_TOP_K`, `KASAII_MIN_P`,
`KASAII_DEVICE`, `KASAII_NGL`, `KASAII_REASONING_FORMAT`, `KASAII_HOST`, `KASAII_ALIAS`, además de `IA_DIR`,
`KASAII_ENGINE_DIR`, `HF_TOKEN`, `LLAMA_REF`, `LLAMA_TAG`, `ENGINE`, `JOBS`, `KASAII_REPO` y `KASAII_CATALOG_URL`.

> ⚠️ **Cambio respecto a los scripts bash:** las variables llevan ahora el prefijo `KASAII_` (los nombres antiguos con `MAPLE_` se siguen aceptando). `TEMP`, `HOST`
> o `MODEL` ya existen con otro significado (en Windows `TEMP` es la carpeta temporal). En Linux y macOS
> se siguen aceptando los nombres antiguos (`PORT`, `THREADS`, `VARIANT`…), excepto `HOST`, `MODEL`,
> `ALIAS` y `NP`.

---

## WebUI

La interfaz es local (solo `127.0.0.1`). Tiene cuatro paneles plegables; al abrir uno se cierran los demás:

| Panel | Contenido |
|---|---|
| **🧠 Modelos y motor** (arriba) | servidor (iniciar · reiniciar · detener), modelo activo, motor, tabla de modelos (descargar · ★ usar · analizar GGUF · borrar), **añadir modelo ternario por URL**, parámetros del servidor, instalación del motor, **servidores MCP**, **🧩 catálogo**, **sesión** (plazos de inactividad, iconos, ⏻ apagar) y servicios antiguos |
| 🗂️ Conversaciones (izquierda) | historial guardado |
| 📚 RAG (izquierda) | la **interfaz propia** de cada servidor MCP que la anuncie con `web_url` en su `mcp.json` (hoy, el RAG: subir, fotos → PDF, inbox, procesados, búsqueda…), incrustada tal cual |
| ⚙️ Configuración (derecha) | temperatura y contexto **de cada chat**, tema, búsqueda web, MCP |

La cabecera del panel superior muestra siempre el estado del motor, el modelo activo y la tarea en curso
(por ejemplo, «⏳ Descargar … 42 %»). Las tareas largas (compilar, descargar) siguen en marcha aunque cierres
el panel o recargues la página, y se pueden cancelar; una descarga cancelada se reanuda al reintentarla.
Las acciones de gestión solo se aceptan desde la propia página: llevan una cabecera propia y se comprueba el
origen, así que otra web abierta en el navegador no puede lanzarlas.

Funciones del chat:

- Respuesta y razonamiento **en streaming**; botón ■ para detener; markdown renderizado.
- Por mensaje: ✏️ editar y reenviar · copiar pregunta · **Copiar Respuesta MD** · **Copiar Respuesta** · **Copiar Respuesta + Razonamiento**.
- **Conversaciones** guardadas en `~/IA/webui/chats/` (columna 🗂️ a la izquierda) · **＋ Nuevo chat**.
- Panel de **mapa** (WebUI del MCP `maps`) · **acceso a internet** opcional con motor de búsqueda configurable.
- Pulsar el nombre del modelo en la barra del chat abre **🧠 Modelos y motor**.
- **Contexto** ½ / ×2 (4K…256K) o número libre · **tema claro/oscuro** · `style.css` editable.
- La herramienta **`get_datetime`** (integrada en KASAII, siempre disponible) da al modelo la fecha y la hora cuando las
  necesita (para «hoy», «mañana» o comparar fechas de las herramientas).
- **Herramientas bajo demanda** (⚙️ → Herramientas, por defecto): el modelo solo ve `list_tools`, `describe_tool` y
  `use_tool` y una línea con los servidores activos; pide la herramienta que necesita. La lista no cambia nunca, así el
  motor no vuelve a leer la conversación, y los modelos pequeños van más rápido y razonan mejor. «Todas siempre» es el
  modo de antes.
- **Pensar** (⚙️): límite de razonamiento por pregunta (según el modelo · poco · normal · sin límite). Los modelos
  ligeros traen el suyo en su ficha del catálogo.

**Sigue al motor sola:** la URL de la API y el nombre del modelo se leen de `kasaii_config.json` en cada
petición. Si cambias el puerto del motor o el modelo activo (Maple u otro ternario), la WebUI no necesita
reconfigurarse.

### `~/IA/webui/webui.env`

Se crea al instalar y no se pisa al reinstalar (solo se actualiza `app.py`):

```
IA_DIR=/home/tu_usuario/IA
WEBUI_PORT=9999
# KASAII_URL=…     # descomenta solo para usar OTRO servidor en vez del motor de KASAII
# KASAII_MODEL=…
# WEBUI_ALLOWED_HOSTS=mi-equipo.local
# WEBUI_DATA=     # otra carpeta para chats/ y style.css
```

El puerto también se cambia en **🧠 → Parámetros del servidor**; se aplica al reiniciar la WebUI
(`kasaii webui restart`). Las variables de entorno reales tienen prioridad.

### `style.css`

Está en `~/IA/webui/style.css`. Los colores son variables CSS al principio (`:root` = oscuro,
`:root[data-theme=light]` = claro). No se sobrescribe nunca y, si lo borras, se regenera. Si una versión
nueva necesita CSS nuevo, deja una copia en `style.default.css`.

### Servidores MCP

Cada servidor vive en `~/IA/MCP/<nombre>/mcp.json`:

```json
{"name": "office", "display_name": "Office", "description": "…", "url": "http://127.0.0.1:10010/mcp", "enabled": true, "icon": "📄"}
```

Solo se admite MCP por **HTTP** (streamable-http), no stdio. Los servidores se instalan aparte; KASAII los
**arranca al abrirse** buscando, en cada carpeta y por este orden:

1. `kasaii-launch.json` (opcional): `{"command": ["…", "…"], "command_windows": […], "env": {"CLAVE": "valor"}}`
2. `start-*.sh` en Linux/macOS o `start-*.bat` en Windows (como `start-mcp-office.sh`)
3. `.venv/bin/python src/server.py` (`.venv\Scripts\python.exe` en Windows)

El lanzador no puede ir en `mcp.json`, porque los servidores lo reescriben al arrancar con el puerto que eligen.
KASAII espera a que lo reescriban y lee el puerto real. Un servidor sin lanzador se usa si responde (sale como
«sin lanzador» o «externo»).

**Autenticación:** si `mcp.json` dice `"auth": {"type": "bearer", "token_env": "MCP_OFFICE_TOKEN"}`, la WebUI
envía el token. Lo toma del entorno o, si no está ahí, de los `.env` de la carpeta del servidor (`mcp-office.env`).

### Interfaces propias de los servidores MCP

La WebUI no copia la interfaz de ningún servidor: si su `mcp.json` tiene `web_url` (solo direcciones de este
equipo), la incrusta en el panel izquierdo (**📚 RAG**), con una pestaña por servidor. Si el servidor está parado, ofrece
«▶ Arrancar». Así lo que cambie en un servidor (por ejemplo, una función nueva del RAG) se ve sin actualizar
KASAII. El mapa es la excepción: tiene su propio panel junto al chat.

Protocolo opcional con la página incrustada: KASAII la abre con `?embed=kasaii&theme=dark|light` y le envía
`{type:'kasaii:theme'}` al cambiar de tema. La página puede enviar `{type:'kasaii:add-to-chat', cite, text}` para
añadir un fragmento como contexto del chat. Los detalles están en el [Contrato para servidores MCP](docs/contrato-mcp.md).

### Catálogo de servidores MCP

En **🧠 Modelos y motor → 🧩 Catálogo** están los servidores que se pueden instalar con un clic, como plugins.
El catálogo es el `catalog.json` de la rama `main` del repositorio de KASAII: al añadir un servidor ahí, aparece
en todos los KASAII instalados (lo comprueban cada 6 horas, o al pulsar «↻ Comprobar novedades»), marcado como
**NUEVO**. Sin conexión se usa la última copia.

- **Instalar**: descarga el código del servidor en la versión que fija el catálogo, ejecuta su propio instalador
  y lo deja en `IA_DIR/MCP/<carpeta>`. KASAII lo arranca solo; no hace falta reiniciar.
- **Actualizar**: aparece cuando el catálogo fija una versión distinta de la instalada. Para el servidor,
  vuelve a ejecutar su instalador (que conserva datos y configuración) y lo arranca.
- **Desinstalar**: lo para y mueve su carpeta a `MCP/.papelera/`, sin borrar datos.
- **Configuración inicial**: si el servidor anuncia `setup_url` en su `mcp.json` (p. ej. para elegir y descargar
  una Wikipedia), su pestaña sale primero en el panel 📚 con ⚙, y en la tabla dice «pendiente de configurar».
  Cuando el servidor quita `setup_url`, se vuelve a mostrar su `web_url` normal.

Un servidor copiado a mano en `IA_DIR/MCP/` mientras KASAII está abierto también se detecta y se arranca solo
(en cuanto su carpeta deja de cambiar, unos 30 s). Terminal: `kasaii catalog list|refresh|install|uninstall <id>`.
El formato de las entradas está en `docs/catalogo.md`.

### Contrato para servidores MCP

[docs/contrato-mcp.md](docs/contrato-mcp.md) es la guía para quien escribe un servidor MCP para KASAII: lo que
tiene que cumplir para que KASAII pueda instalarlo desde la tienda, arrancarlo, vigilarlo y pararlo sin que el
usuario vea una terminal. Cubre la carpeta y `mcp.json`, los lanzadores e instaladores de Linux, macOS y Windows,
los cuatro idiomas, la ficha `kasaii.json` de la tienda, la configuración inicial, los programas que necesitan
permisos de administrador, los README en cuatro idiomas y la licencia GPL-3.0. Termina con una lista para
comprobar un servidor antes de publicarlo.

### Tienda y agente revisor

- **🧩 Tienda** (botón en la barra superior): servidores MCP con su ficha (capturas, herramientas, requisitos, permisos),
  cola de instalación y los modelos del catálogo. La primera vez que KASAII funciona, un cartel propone las
  herramientas recomendadas. Si un servidor necesita un programa del sistema, KASAII lo avisa y lo instala solo al
  pulsar «🔑 Instalar» (pide la contraseña con la ventana del sistema). Detalles: [docs/catalogo.md](docs/catalogo.md).
- **🥊 Agente revisor** (debajo del cuadro de mensaje): Maple responde con sus herramientas y un segundo modelo de otra
  familia (Nemotron 3.5 Lightning, ternario MoE) busca errores, por turnos y en burbujas opuestas, hasta que aprueba.
  El modelo del revisor se descarga la primera vez que se usa; con poca RAM los dos modelos se turnan en memoria.
  Detalles: [docs/agente-revisor.md](docs/agente-revisor.md).

### Versiones nuevas de KASAII

Una vez al día KASAII mira la última release de su repositorio. Si es más nueva, aparece el botón
**«⬆ Actualizar a vX.Y.Z»** en la barra superior (si no, no se ve). Al pulsarlo descarga la release, instala el
programa y la WebUI nuevos y reinicia la WebUI; la página se recarga sola. Motor, modelos, chats y servidores MCP
no se tocan. Terminal: `kasaii update [--check]`. Un KASAII más viejo nunca sobrescribe uno más nuevo.

El repositorio se configura en `kasaii_config.json` → `"kasaii": {"github_repo": "usuario/kasaii"}` (o con la
variable `KASAII_REPO`). Para publicar una versión: sube `__version__` en `kasaii/__init__.py`, haz commit y
publica la etiqueta `vX.Y.Z`; el flujo `release.yml` crea la release con `kasaii-vX.Y.Z.zip`.

### Idioma

La interfaz está en **español, inglés, francés, italiano y alemán**. Por defecto se usa el idioma del sistema; si no es uno
de estos cinco (sueco, portugués…), inglés. Se cambia en **⚙️ Configuración → Idioma** (o con `"kasaii": {"language":
"auto|es|en|fr|it|de"}` en `kasaii_config.json`), y vale también para la terminal. KASAII pasa el idioma a los servidores
MCP (`KASAII_LANG` al instalarlos y arrancarlos, `Accept-Language` en cada llamada y `?lang=` en sus interfaces).
Cómo funciona y cómo añadir otro idioma: [`docs/localizacion.md`](docs/localizacion.md).

### Contexto y búsqueda web

- El valor de contexto de la barra lateral recorta los mensajes más antiguos para que prompt + respuesta quepan, y se
  envía como `num_ctx`. El tamaño real lo fija el motor (`runtime.context_size`).
- Búsqueda web: en el campo «Motor» se escribe una de estas tres cosas:
  - `duckduckgo` (o nada): DuckDuckGo, **sin URL ni clave**. No hace falta poner `https://duckduckgo.com`.
  - La URL de un SearXNG, por ejemplo `http://127.0.0.1:8080` (con `json` en `search.formats` de su `settings.yml`).
  - Una plantilla con `{q}` (y opcionalmente `{n}`) para cualquier API que devuelva JSON, por ejemplo
    `https://host/api?q={q}&n={n}`.

  DuckDuckGo a veces bloquea durante un rato las búsquedas automáticas y pide comprobar que no eres un robot. KASAII
  prueba entonces su versión «lite» y, si también está bloqueada, la herramienta lo dice en vez de responder «Sin
  resultados». Si te pasa a menudo, SearXNG en tu equipo es la opción más estable.
  El modelo decide cuándo buscar (requiere *tool calling*).

API interna: `/api/meta` · `/api/mcp` · `/api/apps` · `/api/maps` · `POST /api/chat` (NDJSON, con eventos `wake`/`wake_done`
si el motor despierta) · `GET|PUT|DELETE /api/chats/{id}` · `/style.css` · `/api/admin/*` (gestión: estado,
heartbeat, modelos, motor, MCP, catálogo, actualizaciones, sesión, apagar)

> La gestión necesita KASAII instalado (`IA_DIR/app/kasaii`, que se copia solo). Si ejecutas solo
> `webui/app.py`, el chat funciona y el panel superior indica cómo instalar la gestión.

---

## Marca

La identidad es el concepto A, «El corte»: un ronin con sombrero *kasa* (que también parece un tejado, la casa)
parte en dos las torres de un centro de datos. En la WebUI aparece así:

- **Icono de la pestaña**: el ronin con el tajo bermellón. Está incrustado en `app.py` y se sirve en
  `/favicon.svg`, `/favicon.ico` y `/apple-touch-icon.png`.
- **Logo** en la barra del chat y la **ilustración completa** en la pantalla de inicio. Las dos siguen el tema
  claro u oscuro. Sus colores son las clases `.k-*`, que se pueden ajustar desde `style.css`.
- La carpeta `brand/` guarda los originales: `favicon.svg`, `favicon.ico`, PNG de 180 y 512 px (este último
  sirve de icono del futuro AppImage) y `hero-el-corte.svg`.

Paleta: 墨 tinta `#141416` · 和紙 papel `#F1EBDD` · 朱 bermellón `#C4322A` · 藍 añil `#1F3A5F` · 鋼 acero `#7A8794`.

---

## Estructura

```
kasaii/                          (lo que distribuyes = repositorio de GitHub)
├── kasaii.sh                    lanzador Linux/macOS
├── KASAII.command               doble clic en macOS
├── kasaii.cmd                   lanzador Windows
├── catalog.json                 catálogo de servidores MCP (KASAII lo lee de la rama main)
├── .github/workflows/release.yml   release con kasaii-vX.Y.Z.zip al publicar una etiqueta
├── docs/localizacion.md         cómo funciona la traducción
├── docs/catalogo.md             formato de las entradas del catálogo
├── webui/                       la WebUI (se copia a ~/IA/webui)
│   ├── app.py
│   ├── style.css
│   └── i18n/en.json fr.json it.json de.json   traducciones de la WebUI
├── tools/i18n_check.py          comprobar traducciones
└── kasaii/                    el programa (Python, solo biblioteca estándar)
    ├── cli.py                   línea de órdenes
    ├── webapi.py                API de gestión que usa la WebUI (/api/admin/*)
    ├── config.py                rutas, JSON y variables de entorno
    ├── engine.py                llama.cpp: binarios oficiales o compilación
    ├── models.py  gguf.py       catálogo, descargas por URL y análisis GGUF
    ├── download.py              descargas reanudables (urllib, con curl de respaldo)
    ├── server.py  webui.py      arranque/parada del motor y de la WebUI
    ├── session.py               sesión: arranque, inactividad, despertar y apagado
    ├── mcpctl.py                servidores MCP: descubrir, arrancar y parar
    ├── catalog.py               catálogo: instalar, actualizar y desinstalar servidores MCP
    ├── updates.py  versioning.py   aviso y aplicación de versiones nuevas de KASAII
    ├── shortcuts.py             iconos de escritorio y menú
    ├── legacy.py                detectar y desactivar servicios antiguos
    ├── service.py               copia estable del programa y orden de lanzamiento
    ├── assets/                  iconos (los usan los accesos directos)
    ├── installer.py             instalar todo / desinstalar
    ├── i18n.py                  idioma y traducción (_())
    ├── i18n/en.json fr.json it.json de.json   traducciones del programa
    └── default_config.json

~/IA/                            (datos; fuera de aquí solo los iconos de escritorio y menú)
├── kasaii_config.json
├── engine/<versión>/            binarios oficiales      ┐ uno u otro
├── llama.cpp/build/bin/         compilación             ┘
├── Modelos/maple/*.gguf   Modelos/<id>/*.gguf
├── webui/                       app.py · style.css · webui.env · chats/
├── MCP/<nombre>/mcp.json        servidores MCP (desde el catálogo o a mano)
├── MCP/.papelera/               servidores desinstalados (con sus datos)
├── app/                         copia estable del programa (la usan los iconos)
└── logs/{server,webui,mcp-*}.log   run/*.pid   engine-commit.txt
```

### Si vienes de las versiones anteriores

- Se reutilizan `~/IA/llama.cpp`, `~/IA/Modelos/maple` y los ajustes de `~/IA/scripts/maple_config.json`,
  que se migran solos. No hay que volver a descargar nada.
- El servicio antiguo de sistema `maple-server.service` se detecta, y «Instalar Maple» se ofrece a quitarlo
  (pide contraseña). Los servicios de usuario de versiones anteriores se quitan solos al abrir KASAII.
- **WebUI instalada con `install.sh`/`install.ps1`:** se conservan `chats/`, `style.css` y `webui.env`, y se
  actualiza `app.py`. En `webui.env` se comentan `KASAII_URL`/`KASAII_MODEL` si tenían los valores por defecto,
  para que sigan al motor. Su servicio (`maple-webui` / `com.maple.webui` / `Maple WebUI.lnk`) se quita. La
  carpeta `~/IA/webui/venv` ya no se usa y puedes borrarla.
- **Variable `KASAII_MODEL`:** para la WebUI sigue siendo el nombre del modelo en la API. Para elegir el modelo
  del motor por variable de entorno se usa ahora `KASAII_ACTIVE_MODEL`.

---

## AppImage (Linux)

`tools/build-appimage.sh` construye `dist/KASAII-<versión>-x86_64.AppImage`, con su propio Python, en cualquier
Debian/Ubuntu x86_64 y sin root. Es el mismo script que usa `.github/workflows/packages.yml`. Paso a paso:
[docs/appimage.md](docs/appimage.md).

- **Primera vez:** instala su Python y el programa en `~/IA/app/runtime`, deja el lanzador `~/IA/app/kasaii-launcher`,
  crea el resto de `~/IA` y los iconos del menú y del escritorio, y abre el navegador.
- **Después:** los iconos usan `~/IA/app/kasaii-launcher`, que es un simple lanzador. El `.AppImage` puede borrarse o moverse.
- **Versión nueva:** abrir un AppImage más nuevo actualiza `~/IA/app/runtime`; uno más viejo no toca nada.
  El botón «Actualizar» abre la página de la release.
- **Se instala y no corre desde la imagen** porque un AppImage desaparece al cerrarse su lanzador, y la WebUI, el
  motor y los servidores MCP siguen en marcha después.
- **Motor:** sin compilador (git, cmake, c++), usa los binarios oficiales de llama.cpp en vez de compilarlo.
  El modelo se descarga en el primer arranque.

---

## Notas

- Maple **siempre razona**: su plantilla no tiene interruptor de *thinking*. Con `reasoning_format: "none"`
  el razonamiento queda en el texto como `<think>…</think>`.
- El primer arranque tarda unos segundos mientras el modelo se carga en RAM. El estado muestra «cargando el modelo…».
- En Windows, si `llama-server` no arranca, instala el *Microsoft Visual C++ Redistributable (x64)*.
- En Windows usa `http://127.0.0.1:9999` mejor que `localhost`.
