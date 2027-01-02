# KASAII — Contrato para servidores MCP

Versión del 2 de enero de 2027 (KASAII 2.8.0). Este fichero es una copia del documento de trabajo del contrato.

## Novedades para los servidores (KASAII 2.7.3 → 2.8.0)

Resumen de lo que ha cambiado, para actualizar un servidor sin errores. Todo es compatible hacia atrás: un servidor
que cumplía el contrato de la 2.7.3 sigue funcionando. Lo marcado como **obligatorio** es para el catálogo.

| Versión | Cambio | ¿Qué tiene que hacer el servidor? |
| --- | --- | --- |
| 2.7.3 | Alemán: cinco idiomas | **Obligatorio:** `name`, `summary`, textos de `kasaii.json`/`mcp.json` y README en es, en, fr, it y de (ver «Reglas de los cinco idiomas»). |
| 2.7.6 | Descargas opcionales, `ram_gb` y `extract`; hasta 16 | Opcional. `"optional": true` para lo que no hace falta para funcionar (se ofrece con una casilla sin marcar); `extract` para `.tar.*`/`.zip` (sin `dest`, con `size` y `sha256`). Ver `downloads`. |
| 2.7.6 | `uninstall_warning` en `kasaii.json` | Opcional. Texto por idioma que la Tienda enseña al desinstalar (claves, copias…). |
| 2.7.6 | API local de chat, `keep_alive`, `KASAII_WEBUI_URL`, `run/webui.json` | Solo si el servidor pregunta a la IA (p. ej. Delta Chat). Decidir por `features` de `GET /api/meta`, nunca por la versión; ignorar lo que no conozca. Ver «API local de chat». |
| 2.7.6 | `services` en `mcp.json` | Solo si ofrece una API a KASAII u otros módulos (p. ej. `translate`). Ver «Servicios para KASAII». |
| 2.8.0 | El modelo en uso, en la red de casa | Nada. **Sigue escuchando solo en `127.0.0.1`.** Ver «Red de casa». |

Errores que hemos visto al revisar servidores y que conviene evitar:

- La etiqueta no coincide con `main`, o `"version"` de `kasaii.json` no coincide con la etiqueta (`v1.2.0` ↔ `"1.2.0"`).
- Cambios hechos en `main` y no etiquetados: el catálogo instala la etiqueta, no `main`.
- Textos de la tienda en cuatro idiomas (falta `de`) o README sin la barra de cinco banderas.
- `mcp.json` escrito antes de abrir el puerto, sin escritura atómica (fichero temporal + `rename`) o perdiendo `enabled`.
- Servidor escuchando en `0.0.0.0` o en la IP de la red: siempre `127.0.0.1` (también sus `llama-server` hijos).
- El instalador descarga modelos cuando lo lanza KASAII (`KASAII=1`): van en `downloads`.
- El instalador se niega a ejecutarse o falla como root sin explicarlo, o necesita `bash` cuando `sh` basta.
- Un parámetro obligatorio que en realidad es opcional (p. ej. `query` cuando ya se da `path`): los modelos pequeños
  llaman solo con lo que han visto en el resultado anterior.

## Contexto

Desde la versión 2.3, KASAII arranca y para él mismo los servidores MCP, así que **ya no se usan servicios en segundo plano** (systemd, launchd ni tareas programadas). Este documento es el contrato que debe cumplir cada servidor para que KASAII pueda arrancarlo, vigilarlo y pararlo.

KASAII (antes Maple AI) es el lanzador y la WebUI de la IA local. Al abrirse desde su icono arranca el motor llama.cpp y todos los servidores de `~/IA/MCP/`. Lo para todo con el botón ⏻ Apagar o tras 10 minutos sin ninguna pestaña abierta. Lo que arrancó otro programa lo usa, pero nunca lo para.

Los servidores MCP se siguen desarrollando e instalando por separado: KASAII no incluye su código, solo los lanza.

## Requisitos en resumen

- [ ] Está instalado en `~/IA/MCP/<carpeta>/` (o `$IA_DIR/MCP/<carpeta>/`). KASAII no busca en ningún otro sitio.
- [ ] Tiene un lanzador en la raíz de esa carpeta: `start-<nombre>.sh` para Linux/macOS y `start-<nombre>.bat` para Windows, o bien un `kasaii-launch.json`.
- [ ] El lanzador ejecuta el servidor **en primer plano**: sin `&`, `nohup`, `setsid`, `start` ni demonios. En el `.sh` se usa `exec`.
- [ ] Escucha solo en `127.0.0.1` (nunca `0.0.0.0` ni la IP de la red), igual que sus procesos hijos.
- [ ] El servidor abre su puerto y **después** escribe `mcp.json` con la `url` real.
- [ ] Al reescribir `mcp.json` conserva `enabled` y las claves que no conoce.
- [ ] Termina limpio con SIGTERM (Linux/macOS) y tolera `taskkill /T /F` (Windows). Sus procesos hijos mueren con él.
- [ ] Escribe su registro en stdout/stderr; KASAII lo guarda en `~/IA/logs/mcp-<carpeta>.log`.
- [ ] Toda su configuración (token, rutas, opciones) está en ficheros de su carpeta, no en variables de una unidad systemd.
- [ ] El instalador **no** crea servicio por defecto (`--service` como opción) y desactiva los que crearon versiones anteriores.
- [ ] Funciona en Linux, macOS y Windows (ver «Multiplataforma»).
- [ ] Todo lo que ve el usuario está en español, inglés, francés, italiano y alemán (ver «Reglas de los cinco idiomas»).
- [ ] Tiene README en los cinco idiomas, enlazados entre sí con la barra de banderas.
- [ ] Se publica con licencia GPL-3.0-or-later, con su fichero `LICENSE`.
- [ ] Los modelos y ficheros grandes se declaran en `downloads` de `kasaii.json` (con `size` y `sha256`) y no los descarga el instalador cuando lo lanza KASAII.

## Estructura de la carpeta

El nombre de la carpeta es el identificador del servidor en KASAII: da nombre a su registro, a su PID y a la fila en la topbar.

```text
~/IA/MCP/office/
├── mcp.json              lo escribe el servidor al arrancar
├── start-mcp-office.sh   lanzador Linux/macOS
├── start-mcp-office.bat  lanzador Windows
├── kasaii-launch.json    opcional: orden de arranque explícita
├── mcp-office.env        opcional: token y ajustes (CLAVE=valor)
├── .venv/                entorno virtual propio
└── src/server.py
```

- Un solo `start-*.sh` y un solo `start-*.bat` por carpeta. Si hay varios, KASAII usa el primero por orden alfabético.
- Las carpetas que empiezan por `.` se ignoran. Las que no tienen ni `mcp.json` ni lanzador, también.

## mcp.json

KASAII lee `mcp.json` para saber dónde escucha el servidor. Nunca lo escribe: es del servidor.

```json
{
  "name": "office",
  "display_name": "Office",
  "description": "Crea documentos Word, Excel y PowerPoint",
  "url": "http://127.0.0.1:10010/mcp",
  "enabled": true,
  "auth": {"type": "bearer", "token_env": "MCP_OFFICE_TOKEN"}
}
```

| Clave | Obligatoria | Uso en KASAII |
| --- | --- | --- |
| `url` | sí | Host y puerto que se comprueban; la WebUI llama ahí (MCP por HTTP, *streamable-http*). |
| `name` | sí | Nombre del servidor en la WebUI. |
| `display_name` | no | Nombre visible en la topbar. |
| `description` | no | Texto de ayuda en la WebUI. |
| `enabled` | no | `false` = KASAII no lo arranca ni lo usa. Por defecto, `true`. |
| `auth` | no | Solo `bearer` con `token_env` (ver Autenticación). |
| `keep_alive` | no | `true` = KASAII no se apaga por falta de pestañas mientras este servidor esté activado y responda (el motor sí se duerme). Para servidores que esperan mensajes, como Delta Chat. Los minutos de apagado cuentan desde que desaparece. Ver «API local de chat». |
| `services` | no | API HTTP que el servidor ofrece a KASAII y a otros módulos: `{"translate": {"version": 1, "url": "http://127.0.0.1:10030/v1"}}`. Solo direcciones de este equipo; usa el token de `auth`. Ver «Servicios para KASAII». |

Reglas al reescribirlo en cada arranque:

1. Primero se abre el puerto y después se escribe el fichero. KASAII espera a que `mcp.json` cambie **y** a que el puerto responda, durante 25 s como máximo.
2. Escritura atómica: a un temporal y luego `os.replace`, para que nadie lea un JSON a medias.
3. Se conservan `enabled` (si el usuario lo puso a `false`) y cualquier clave desconocida.
4. La orden de arranque **no** va aquí, porque se perdería en cada reescritura. Va en el lanzador o en `kasaii-launch.json`.

Si el puerto es fijo y el servidor no reescribe el fichero, también funciona: basta con que escuche en la `url` que ya pone.

## Lanzador

KASAII busca cómo arrancar cada servidor en este orden, y usa el primero que encuentra:

1. `kasaii-launch.json` en la carpeta.
2. `start-*.sh` (Linux/macOS) o `start-*.bat` (Windows).
3. Como respaldo, `.venv/bin/python -X utf8 src/server.py` (`.venv\Scripts\python.exe` en Windows).

Sin ninguno de los tres, el servidor sale como «sin lanzador»: se usa si ya responde, pero KASAII no puede arrancarlo.

**Cómo lo ejecuta KASAII:**

|  | Linux / macOS | Windows |
| --- | --- | --- |
| Orden | `/bin/sh <carpeta>/start-x.sh` | `cmd /c <carpeta>\start-x.bat` |
| Directorio de trabajo | la carpeta del servidor | la carpeta del servidor |
| Proceso | grupo de procesos propio (nueva sesión) | grupo propio, sin ventana |
| Entrada | `/dev/null` | ninguna |
| Salida | stdout + stderr a `~/IA/logs/mcp-<carpeta>.log` | igual |
| Entorno | el de KASAII + `PYTHONUNBUFFERED=1` | igual |

**Requisitos del lanzador:**

- No depende del directorio actual: usa `$(dirname "$0")` o `%~dp0`.
- No pregunta nada, no usa `sudo` y no hace `pause`.
- No se separa del proceso: nada de `&`, `nohup`, `setsid`, `daemon` ni `start` en Windows. Si se separa, KASAII pierde el proceso y no puede pararlo.
- En Windows usa `python.exe`, no `pythonw.exe`, para que el registro llegue al fichero.

```sh
#!/bin/sh
# start-mcp-office.sh: arranca el servidor en primer plano
cd "$(dirname "$0")" || exit 1
exec ./.venv/bin/python -X utf8 src/server.py "$@"
```

```bat
@echo off
rem start-mcp-office.bat: arranca el servidor en primer plano
cd /d "%~dp0"
".venv\Scripts\python.exe" -X utf8 src\server.py %*
```

`kasaii-launch.json` sirve para servidores que no siguen la convención. Ningún servidor lo reescribe, así que es estable:

```json
{
  "command": ["./.venv/bin/python", "-X", "utf8", "src/server.py"],
  "command_windows": [".venv\\Scripts\\python.exe", "-X", "utf8", "src\\server.py"],
  "env": {"MCP_OFFICE_OUTPUT_DIR": "/home/usuario/Documentos/IA"}
}
```

## Comportamiento del proceso

El servidor vive exactamente lo que vive su proceso: KASAII lo arranca, comprueba que responde y lo termina.

- **Puerto:** elegir uno libre, mejor el de la vez anterior, como hace Office con `port_manager`. Abrir el socket, escribir `mcp.json` y empezar a servir.
- **Listo:** KASAII da el servidor por listo cuando acepta conexiones TCP en el puerto de `mcp.json`. No hace falta una ruta `/health`.
- **Una sola instancia:** si el puerto de `mcp.json` ya responde, KASAII no arranca otro. Si el servidor se arranca a mano dos veces, el segundo debe salir con un error claro.
- **Parada en Linux/macOS:** SIGTERM a todo el grupo de procesos y, si a los 15 s sigue vivo, SIGKILL. El servidor debe atender SIGTERM: cerrar el puerto, terminar sus hijos y salir.
- **Parada en Windows:** `taskkill /PID <pid> /T /F`, que es inmediato y sin aviso. Por eso los ficheros de trabajo se escriben de forma atómica, y un arranque nuevo tolera restos del anterior (sockets, temporales).
- **Registro:** por stdout y stderr, sin búfer. Puede tener además su propio fichero de registro.
- **Sin estado global:** nada en `/tmp` compartido ni en `~/.config`. Lo que haya que guardar, en su carpeta o en la que indique su configuración.

## Autenticación y configuración

El token y cualquier otro ajuste viven en un `.env` dentro de la carpeta del servidor. Así los leen igual el servidor y la WebUI, sin depender de cómo se arranque.

- `mcp.json` declara `"auth": {"type": "bearer", "token_env": "MCP_OFFICE_TOKEN"}`.
- `<carpeta>/mcp-office.env` contiene `MCP_OFFICE_TOKEN=<token>`, una línea `CLAVE=valor` por ajuste.
- El servidor lee ese `.env` al arrancar, como ya hace Office con `cargar_env_file`.
- La WebUI de KASAII envía `Authorization: Bearer <token>`. Toma el token de la variable de entorno y, si no está, de los `*.env` de la carpeta del servidor.
- Lo que hoy esté en `Environment=` o `EnvironmentFile=` de una unidad systemd (por ejemplo, la carpeta de salida de Office) pasa a ese `.env`. Si no, se pierde al dejar de usar systemd.

**Incoherencia en Office:** la unidad systemd lee `~/.config/mcp-office.env`, pero `--token` guarda el token en `~/IA/MCP/office/mcp-office.env`. Hay que usar solo el de la carpeta.

## Instaladores

El instalador deja el servidor listo para que lo arranque KASAII, pero no lo arranca ni registra ningún servicio.

1. Copia el código y **los dos lanzadores** (`start-*.sh` ejecutable y `start-*.bat`) a `~/IA/MCP/<carpeta>/`. Respeta `IA_DIR` si está definida.
2. Crea su `.venv` e instala dependencias, como ahora.
3. Escribe el `.env` con el token y los ajustes que hoy van en la unidad systemd.
4. **Sin servicio por defecto.** `--service` queda como opción para quien use el servidor sin KASAII. `--no-service` se sigue aceptando y no hace nada.
5. **Migración:** si existe un servicio creado por una versión anterior, lo para y lo quita:
   - Linux: `systemctl --user disable --now mcp-office.service`, borra la unidad y hace `daemon-reload`.
   - macOS: `launchctl bootout gui/$UID/<etiqueta>` y borra el `.plist`.
   - Windows: `schtasks /End` y `schtasks /Delete /TN <tarea> /F`, y borra el script de la carpeta Inicio si lo hay.
6. No arranca el servidor al terminar. El mensaje final dice: «Abre KASAII o pulsa ▶ en 🧠 → Servidores MCP».
7. La desinstalación borra la carpeta y lo creado en el paso 5, si sigue ahí.

KASAII también detecta los servicios antiguos (cualquier unidad, LaunchAgent, tarea o script de Inicio que mencione `~/IA`) y ofrece desactivarlos. Aun así, es mejor que lo haga cada instalador, porque conoce sus nombres exactos.

## Procesos auxiliares

Un programa que el servidor necesita (kiwix-serve para Wikipedia, LibreOffice sin pantalla para Office…) lo arranca el propio servidor o su lanzador, como hijo suyo. Nunca va como servicio aparte, así muere con él.

- **Linux/macOS:** KASAII mata el grupo de procesos entero. Los hijos no deben crear su propio grupo: sin `setsid`, sin `start_new_session=True` y sin `nohup`.
- **Windows:** `taskkill /T` mata el árbol, salvo los hijos lanzados con `start` o `DETACHED_PROCESS`.
- El servidor también termina sus hijos al recibir SIGTERM, por si alguien lo para de otra forma.
- Si el auxiliar usa su propio puerto (por ejemplo, kiwix-serve en el 10002), el servidor espera a que responda antes de escribir `mcp.json`.

Ejemplo de lanzador con un auxiliar (sin `exec`, porque necesita el `trap`):

```sh
#!/bin/sh
# start-mcp-wikipedia.sh: kiwix-serve + puente MCP
cd "$(dirname "$0")" || exit 1
./bin/kiwix-serve --address=127.0.0.1 --port=10002 data/*.zim &
KIWIX=$!
trap 'kill $KIWIX 2>/dev/null' EXIT INT TERM
./.venv/bin/python -X utf8 src/server.py
```

## Usar el motor de KASAII (llama-server)

Un servidor que necesite su propio `llama-server` (embeddings, reranking, un modelo auxiliar…) debe usar el mismo binario que el motor de KASAII, en lugar de buscarlo por su cuenta. KASAII le da la ruta exacta en la variable de entorno **`KASAII_LLAMA_SERVER`**, al instalarlo desde el catálogo y en cada arranque.

Por qué no basta con buscarlo en `~/IA/llama.cpp/build/bin`: en macOS y Windows (y en Linux si se eligen los binarios oficiales) KASAII instala el motor en `~/IA/engine/<versión>/`. Además, al actualizar el motor **borra la versión anterior**, así que una ruta guardada durante la instalación deja de existir.

- [ ] La ruta se resuelve **en cada arranque**, no se guarda al instalar. Si el instalador necesita comprobar que existe (por ejemplo, para elegir la GPU), puede usar `KASAII_LLAMA_SERVER`, pero no escribirla en un fichero de configuración.
- [ ] Orden de búsqueda: la variable propia del servidor si el usuario la puso (p. ej. `LLAMA_SERVER`), luego `KASAII_LLAMA_SERVER`, y como respaldo sin KASAII: `KASAII_ENGINE_DIR` (o el antiguo `MAPLE_ENGINE_DIR`), el campo `bin_dir` de `$IA_DIR/engine/current.json`, `$IA_DIR/llama.cpp/build/bin` y el PATH.
- [ ] Si no hay `llama-server`, el servidor no falla en silencio: funciona en modo reducido y lo indica con `setup_url` («Falta el motor o el modelo de búsqueda semántica») hasta que se resuelva.
- [ ] Los `llama-server` hijos eligen un **puerto libre** al arrancar, como el propio servidor, y escuchan solo en `127.0.0.1`. Nunca puertos fijos: si el puerto está ocupado por otro programa, el servidor acabaría enviándole sus peticiones.
- [ ] Se lanzan como hijos del servidor (ver Procesos auxiliares), así mueren con él.

```python
import json, os, shutil
from pathlib import Path

def llama_server() -> str | None:
    for v in (os.environ.get("LLAMA_SERVER"), os.environ.get("KASAII_LLAMA_SERVER")):
        if v and Path(v).is_file():
            return v
    ia = Path(os.environ.get("IA_DIR") or Path.home() / "IA")
    exe = "llama-server.exe" if os.name == "nt" else "llama-server"
    dirs = [os.environ.get("KASAII_ENGINE_DIR") or os.environ.get("MAPLE_ENGINE_DIR")]
    try:
        dirs.append(json.loads((ia / "engine" / "current.json").read_text())["bin_dir"])
    except (OSError, ValueError, KeyError):
        pass
    dirs += [ia / "llama.cpp" / "build" / "bin", ia / "llama.cpp" / "build" / "bin" / "Release"]
    for d in filter(None, dirs):
        if (Path(d) / exe).is_file():
            return str(Path(d) / exe)
    return shutil.which("llama-server")
```

## Programas externos y permisos

KASAII es para escritorio y lo instala un usuario final que no sabe qué es un terminal. Por eso, **el usuario no debe ver nunca un terminal ni escribir órdenes**, y la contraseña de administrador se pide lo menos posible. Cada servidor resuelve lo que necesita en este orden de preferencia:

1. **Librerías de Python:** con `pip`, en el entorno propio del servidor (`.venv` en su carpeta). Nunca piden contraseña. El entorno se crea con el Python que indica **`KASAII_PYTHON`**, no con el `python3` del sistema: en las versiones empaquetadas de KASAII (instalador de Windows, app de macOS, AppImage) puede no haber Python en el sistema.
2. **Programas externos ya compilados en la carpeta del servidor** (`bundled: true`). Sin contraseña y con la misma versión en todos los sistemas. Por orden de preferencia:
   - las releases oficiales del programa (como hace la Wikipedia con kiwix-tools);
   - paquetes de conda-forge instalados con micromamba en la carpeta del servidor;
   - un binario portátil compilado por el GitHub Actions del propio servidor (por ejemplo, tilemaker para mcp-maps). Siempre con versión fija, comprobando su hash, y solo si la licencia permite redistribuirlo.
3. **Instalación con permisos de administrador**, solo si no queda más remedio (controladores, Docker, paquetes que no se pueden incluir). Nunca durante la instalación desde la tienda: siempre al pulsar un botón en la configuración inicial (`setup_url`) o en el aviso de KASAII, con la orden visible antes de pulsar.

### Cómo se instala lo que necesita administrador

El servidor no ejecuta nada con permisos de administrador. Declara lo que necesita en `kasaii.json`, y KASAII muestra el aviso y hace la instalación:

> ⚠ **Mapas necesita instalar tilemaker.** Esto requiere la contraseña de administrador del equipo. **\[ Instalar \]** · Se ejecutará: `apt-get install tilemaker`

| Sistema | Qué hace KASAII al pulsar «Instalar» |
| --- | --- |
| Linux (Debian, Ubuntu y derivadas) | Ejecuta `apt-get install -y <paquetes>` con `pkexec`, que pide la contraseña en la ventana normal del escritorio. Si no hay agente gráfico, abre el terminal del escritorio (`x-terminal-emulator`) con una ventana de texto de `whiptail` (viene instalado en Debian y Ubuntu) que explica qué se instala y pide la contraseña. |
| Otras distribuciones | Muestra la orden equivalente (`dnf`, `pacman`…) o un enlace, sin automatizar. |
| macOS y Windows | «Descargar e instalar»: descarga el instalador oficial (`.dmg`, `.pkg`, `.exe`, `.msi`) y lo abre. El sistema pide los permisos y el usuario sigue el asistente de siempre. Como respaldo, el enlace de descarga. |

Al terminar, KASAII comprueba con la orden `check` que el programa funciona y muestra «✅ instalado» o el error. Si hace falta algo más (por ejemplo, con Docker en Linux, cerrar sesión y volver a entrar para entrar en el grupo `docker`), lo dice en `post`.

Por seguridad, **KASAII construye la orden él mismo** a partir de los nombres de paquete declarados: nunca ejecuta texto libre que venga de un servidor. Los nombres de paquete solo pueden llevar letras, números y `. + -`, y las descargas solo se aceptan por `https`.

### Formato en kasaii.json

```json
"requirements": {
  "programs": [
    {"name": "kiwix-tools", "bundled": true},
    {
      "name": "tilemaker",
      "bundled": false,
      "optional": true,
      "why": {"es": "Dibuja el fondo del mapa", "en": "Draws the map background"},
      "check": ["tilemaker", "--help"],
      "apt": ["tilemaker"],
      "dnf": ["tilemaker"],
      "download": {
        "windows": "https://github.com/systemed/tilemaker/releases/download/v3.0.0/tilemaker-windows.zip",
        "macos": "https://ejemplo.org/instalador.pkg"
      },
      "post": {"linux": {"es": "…", "en": "…"}}
    }
  ]
}
```

| Clave | Qué es |
| --- | --- |
| `name`, `bundled` | nombre del programa y si el servidor lo trae en su carpeta (`true`) o hay que instalarlo aparte (`false`) |
| `optional` | si falta, el servidor funciona con menos funciones (se indica con `setup_url`, no falla) |
| `why` | una frase para el aviso, por idioma |
| `check` | orden sin permisos que comprueba que está instalado (sale con código 0) |
| `apt`, `dnf`, `pacman` | paquetes del sistema en cada familia de Linux |
| `download` | instalador oficial para Windows y macOS (solo `https`) |
| `post` | lo que el usuario tiene que hacer después, si hace falta, por idioma |

Los programas con `bundled: false` y sin `optional` hacen que el servidor vaya al grupo **extra** de la tienda, con el aviso «necesita instalar X», y no se preseleccionan nunca en el cartel de bienvenida.

### Variables que recibe cada servidor

| Variable | Al instalar desde la tienda | Al arrancar |
| --- | --- | --- |
| `IA_DIR` | sí | sí |
| `KASAII_LANG` | sí | sí |
| `KASAII_PYTHON` (Python con el que crear `.venv`) | sí | sí |
| `KASAII_LLAMA_SERVER` (si el motor está instalado) | sí | sí |
| `KASAII_WEBUI_URL` (dirección de la WebUI, p. ej. `http://127.0.0.1:9999`) | no | sí |
| `KASAII=1`, `KASAII_TARGET`, `KASAII_VERSION` | sí | no |

Si la WebUI se reinicia mientras el servidor sigue vivo, su dirección actual está en `IA_DIR/run/webui.json`
(`{"url", "pid", "api"}`, solo legible por el usuario). Un servidor que llama a la WebUI la relee si la conexión falla.

## Interfaz web propia

Un servidor con interfaz web (como el RAG) la sirve él mismo y la anuncia en `mcp.json`. KASAII la muestra dentro de su panel 📚 RAG, sin copiarla, así que cada cambio del servidor se ve en KASAII sin tocar la WebUI.

1. **Anunciarla:** clave `"web_url": "http://127.0.0.1:<puerto>/"` en `mcp.json`, escrita en cada arranque con el puerto real. Solo se aceptan direcciones de este equipo (`127.0.0.1`, `localhost`). El RAG ya lo hace.
2. **Dejarse incrustar:** sin `X-Frame-Options` ni `Content-Security-Policy: frame-ancestors` que lo impidan. Si se quiere limitar, `frame-ancestors http://127.0.0.1:* http://localhost:*`.
3. **Seguridad propia:** la página incrustada sigue en su propio origen, así que sus peticiones van al servidor con su `Host` y su `Origin`, y las comprobaciones que ya tenga (como `X-RAG-UI` en el RAG) siguen funcionando igual.
4. **Modo incrustado (recomendado):** KASAII abre `web_url?embed=kasaii&theme=dark|light`. Con `embed=kasaii`, la página puede ocultar su cabecera o reducir márgenes, y con `theme` usar el mismo tema que KASAII.
5. **Cambio de tema en vivo (opcional):** KASAII envía `postMessage({type: 'kasaii:theme', theme: 'dark'})` a la página, sin recargarla.
6. **Llevar texto al chat (opcional):** la página envía `window.parent.postMessage({type: 'kasaii:add-to-chat', cite: '[RAG] informe.pdf · p. 4', text: '…'}, '*')`. KASAII lo añade como contexto en la conversación. Solo se acepta desde la página incrustada en ese momento (se comprueban la ventana y el origen); `cite` se corta a 300 caracteres y `text` a 20 000.

El mapa sigue en su propio panel junto al chat, porque está integrado con las herramientas del modelo; no aparece en 📚 RAG.

**Pendiente en el RAG:** leer `?theme=` y `kasaii:theme` (ahora se ve claro dentro de KASAII en oscuro), ocultar su cabecera con `embed=kasaii` y añadir en cada resultado de búsqueda un botón «Añadir al chat» que use `kasaii:add-to-chat`. Ese botón existía en la copia antigua de la WebUI y hasta entonces no está.

## Icono

Clave `"icon"` en `mcp.json`, con un emoji (por ejemplo `"icon": "📖"`). Es el que se ve en la pestaña del panel 📚 y en el catálogo. Como el resto de claves, se conserva al reescribir el fichero.

## Configuración inicial (setup\_url)

Algunos servidores necesitan un paso que se hace una sola vez, con una interfaz provisional: por ejemplo, elegir el idioma de la Wikipedia y descargarla.

1. Mientras falte ese paso, el servidor escribe en `mcp.json` la clave `"setup_url": "http://127.0.0.1:<puerto>/setup"` (solo direcciones de este equipo).
2. KASAII pone su pestaña la primera en el panel 📚, con ⚙, y en 🧠 → Servidores MCP y en el catálogo lo marca «pendiente de configurar». La pestaña abre `setup_url` en lugar de `web_url`, con los mismos parámetros (`embed=kasaii`, `theme`).
3. Al terminar, el servidor **quita** `setup_url` de `mcp.json` (escritura atómica). KASAII lo nota en unos segundos y vuelve a mostrar su `web_url`, o ninguna pestaña si no tiene.
4. El servidor debe arrancar y responder aunque no esté configurado (con herramientas que expliquen que falta la configuración), para que KASAII pueda enseñar la interfaz.

**Anunciarlo antes de instalar (`setup` en `kasaii.json`).** `setup_url` solo existe cuando el servidor ya está
instalado y en marcha. Para que la tienda y el asistente lo sepan antes, la ficha lo declara:

```json
"setup": {"needed": true, "summary": {"es": "Elegir idioma y descargar (de 1 a 100 GB)", "en": "…", "fr": "…", "it": "…", "de": "…"}}
```

| Valor | Qué hace KASAII |
|---|---|
| `"needed": true` (o `"setup": true`) | La tienda enseña el resumen en la ficha y, al terminar la instalación, abre `setup_url` en la misma ventana. El servidor **no** sale en el paso de herramientas del asistente de primeros pasos (allí solo van los que funcionan sin configurar). |
| `"needed": false`, o sin `setup` | No hay configuración inicial: al instalar se muestra «listo» y, si es `recommended` u `optional` en el catálogo, sale premarcado en el asistente. |

Tiene que coincidir con lo que hace el servidor: si declara `"needed": true`, al arrancar por primera vez escribe
`setup_url`; si declara `false`, no lo escribe nunca (lo que antes se hacía en la configuración inicial, como bajar un
modelo, va en `downloads`). El catálogo puede forzarlo con `"needs_setup": true` en la entrada del servidor.

## Descargas grandes (downloads)

Un modelo u otro fichero grande que el servidor necesita para funcionar del todo no lo descarga su instalador: se
declara en `kasaii.json` y lo descarga KASAII. Así sale en la misma cola que la instalación, con su barra de progreso
(velocidad, tiempo restante, reanudación) y comprobando tamaño y sha256. La tienda y el asistente de primeros pasos
dicen antes qué se va a descargar y cuánto ocupa.

```json
"downloads": [{
  "id": "bge-m3",
  "label": {"es": "Modelo de búsqueda semántica (bge-m3)", "en": "Semantic search model (bge-m3)",
            "fr": "Modèle de recherche sémantique (bge-m3)", "it": "Modello di ricerca semantica (bge-m3)",
            "de": "Semantisches Suchmodell (bge-m3)"},
  "urls": ["https://huggingface.co/gpustack/bge-m3-GGUF/resolve/main/bge-m3-Q8_0.gguf"],
  "size": 634553856,
  "sha256": "<64 caracteres hexadecimales>",
  "dest": "{models}/bge-m3/bge-m3-Q8_0.gguf"
}]
```

- `urls`: solo `https://`. Si hay varias, son espejos y se prueban en orden.
- `dest`: empieza por `{models}/` (`$IA_DIR/Modelos`, compartida entre servidores) o por `{target}/` (la carpeta del
  servidor). Sin `..` y sin rutas absolutas: una ruta que se salga de esas carpetas se ignora.
- `size` (bytes) y `sha256` son opcionales, pero recomendados. Si el fichero ya está con ese tamaño, no se vuelve a
  descargar. Si el sha256 no coincide, se borra.
- Como mucho 16 descargas de hasta 64 GiB cada una.
- `"optional": true`: no se descarga salvo que el usuario la marque en la tienda (casilla sin marcar, con el tamaño).
  El servidor tiene que funcionar sin ella y puede seguir ofreciéndola en su página.
- `"ram_gb"`: memoria que necesita al usarse; si el equipo tiene menos, la tienda avisa (pero deja descargarla).
- `"extract": "{models}/voz"` **en lugar de** `dest`: para archivos `.tar.gz`, `.tar.bz2`, `.tar.xz` o `.zip`. Exige
  `size` y `sha256`. KASAII comprueba el fichero, lo descomprime dentro de esa carpeta (solo ficheros normales: sin
  rutas que salgan de ella, enlaces ni dispositivos), lo borra y anota en `.kasaii-extracted.json` de la carpeta, por
  `id`, el sha256 y la lista de ficheros. Si falta alguno de esos ficheros, la descarga se repite. Varias entradas
  pueden compartir carpeta. KASAII 2.7.5 y anteriores ignoran las entradas sin `dest`.
- KASAII descarga después de ejecutar el instalador y antes de arrancar el servidor: al arrancar, el servidor ya
  encuentra el fichero.
- Un fallo no rompe la instalación: queda un aviso y el servidor tiene que funcionar igual, con menos funciones, y
  puede ofrecer la descarga en su página de configuración. Sin KASAII, el instalador puede seguir descargándolo él mismo.
- Un servidor que solo necesitaba la configuración inicial para bajar un modelo, con `downloads` ya no necesita
  `setup_url` ni `needs_setup`, y sale en el asistente de primeros pasos.

## Instalación desde el catálogo de KASAII

KASAII tiene un catálogo (`catalog.json` en su repositorio de GitHub) desde el que el usuario instala, actualiza y desinstala servidores con un botón. Para entrar en el catálogo, el repositorio del servidor tiene que cumplir esto:

- [ ] **Versiones con etiquetas** (`v1.4.0`). El catálogo fija una etiqueta; publicar una actualización es crear una etiqueta nueva y cambiarla en el catálogo.
- [ ] **Instalador no interactivo**: ni preguntas, ni `sudo`, ni `pause`. KASAII lo ejecuta sin terminal desde la carpeta del código descargado.
- [ ] Acepta la **carpeta de destino** y `-y`, por ejemplo `install.sh --home <carpeta> --no-service -y` (en Windows con PowerShell, el parámetro se llama -Target: $Home es una variable reservada de PowerShell y no puede usarse como parámetro). KASAII pasa `{target}` = `IA_DIR/MCP/<carpeta>`.
- [ ] **Sin servicios**, como en el resto de este contrato.
- [ ] **Reinstalable encima**: ejecutarlo sobre una instalación existente actualiza el código y conserva datos, `.env`, token y configuración. Así funciona «Actualizar».
- [ ] Termina con código 0 solo si todo ha ido bien, y deja el lanzador en la carpeta. Si falla, el último mensaje dice por qué (se muestra al usuario).
- [ ] Las dependencias del sistema que no pueda instalar sin `sudo` (LibreOffice, kiwix-tools…) las indica en su README, para ponerlas en la ficha del catálogo.

Variables que KASAII pone en el entorno del instalador: `IA_DIR`, `KASAII=1`, `KASAII_TARGET` (carpeta de destino) y `KASAII_VERSION`. El instalador puede usarlas para no preguntar nada.

KASAII escribe en la carpeta `.kasaii-installed.json` (versión instalada); el servidor no debe tocarlo. Al desinstalar, la carpeta se mueve a `IA_DIR/MCP/.papelera/`, salvo que la ficha del catálogo indique un desinstalador propio.

Una carpeta nueva en `IA_DIR/MCP/` (instalada desde el catálogo o a mano) se arranca sola, con KASAII abierto, unos 30 s después de que deje de cambiar. No hace falta reiniciar KASAII.

## Idioma

KASAII funciona en español, inglés, francés, italiano y alemán. El usuario lo elige en ⚙️ Configuración → Idioma; con «Automático» se usa el idioma del sistema, y si no es uno de los cinco (sueco, portugués…), inglés. Cada servidor debe usar el mismo idioma que KASAII. Lo recibe así:

| Momento | Cómo llega | Valor |
| --- | --- | --- |
| Instalación desde el catálogo | variable de entorno `KASAII_LANG` del instalador | `es`, `en`, `fr`, `it` o `de` |
| Arranque del servidor | variable de entorno `KASAII_LANG` | ídem |
| Cada llamada MCP desde el chat | cabeceras HTTP `Accept-Language` y `X-Kasaii-Lang` | ídem |
| Interfaz web incrustada (`web_url`, `setup_url`) | `?lang=` en la URL y `postMessage({type: 'kasaii:lang', lang})` al cargarla | ídem |

Al cambiar de idioma, KASAII reinicia los servidores que arrancó, así que `KASAII_LANG` siempre está al día. Las cabeceras permiten seguir el cambio sin reiniciar.

- [ ] El **instalador** muestra sus mensajes en `KASAII_LANG` (y, si no está, en inglés).
- [ ] La **interfaz web** y la **configuración inicial** (`setup_url`) leen `?lang=` y atienden `kasaii:lang`.
- [ ] Los textos que las **herramientas** devuelven al usuario (errores, avisos) salen en `KASAII_LANG` o en el idioma de la cabecera. Las descripciones de herramientas que lee el modelo pueden quedarse en un solo idioma.
- [ ] `display_name` y `description` de `mcp.json` aceptan texto o una tabla por idioma: `{"es": "Biblioteca", "en": "Library", "fr": "Bibliothèque", "it": "Biblioteca", "de": "Bibliothek"}`. Si falta el idioma activo se usa el inglés, y luego el español. Igual en las fichas del catálogo (`name`, `description`, `size`, `system_deps`).

```python
import os
LANG = os.environ.get("KASAII_LANG", "en")      # al arrancar o al instalar

def idioma(headers) -> str:                        # en cada llamada, para seguir el cambio al momento
    return (headers.get("X-Kasaii-Lang") or LANG)[:2]
```

Los detalles están en `docs/localizacion.md` del repositorio de KASAII.

### Reglas de los cinco idiomas

Los cinco idiomas son obligatorios en todo lo que ve el usuario: español (`es`), inglés (`en`), francés (`fr`), italiano (`it`) y alemán (`de`). El texto de partida es el español y los otros cuatro son traducciones completas, no resúmenes.

**Alemán desde KASAII 2.7.3 (diciembre de 2026).** Los servidores publicados antes con cuatro idiomas siguen funcionando: con KASAII en alemán, lo que les falte sale en inglés (la regla de siempre). Cada servidor añade el alemán en su próxima versión: traducciones, `kasaii.json`, `mcp.json`, instalador y `README.de.md`.

- [ ] Todo texto visible sale en los cinco idiomas: interfaz web propia, página de configuración (`setup_url`), mensajes de las herramientas, `mcp.json`, `kasaii.json` y avisos del instalador.
- [ ] Idioma activo: `KASAII_LANG` al arrancar o instalar, `X-Kasaii-Lang` o `Accept-Language` en cada llamada, `?lang=` y el mensaje `kasaii:lang` en la interfaz incrustada.
- [ ] Un idioma que no es uno de los cinco se trata como inglés. Si falta una traducción concreta, se usa el inglés y, si tampoco está, el español. Nunca se muestra una clave vacía ni el identificador interno.
- [ ] Las traducciones van en ficheros aparte por idioma (por ejemplo `i18n/en.json`, `fr.json`, `it.json`, `de.json`, con el texto español como clave), no repartidas por el código.
- [ ] Los números, fechas y unidades siguen el idioma (coma decimal en `es`, `fr`, `it` y `de`; punto en `en`).
- [ ] Un mismo término se traduce siempre igual (por ejemplo «servidor MCP», «configuración inicial») y coincide con el que usa KASAII.
- [ ] Una comprobación automática (en el CI o en un script) falla si a algún idioma le falta una clave o le sobra una.
- [ ] Los nombres propios no se traducen: KASAII, Wikipedia, Maple, nombres de programas y de modelos.

## Multiplataforma: Linux, macOS y Windows

Cada servidor funciona en Linux, macOS y Windows, en procesadores x64 y ARM64 (Apple Silicon, Raspberry Pi), con la misma funcionalidad. Si una parte no puede funcionar en un sistema, el servidor sigue funcionando sin ella y lo explica en su configuración, como hace Mapas con las rutas en los Mac con Intel.

| Pieza | Linux y macOS | Windows |
| --- | --- | --- |
| Lanzador | `start-<nombre>.sh` (con `exec`) | `start-<nombre>.bat` |
| Instalador | `install.sh --home {target} --no-service -y` | `install.ps1 -Target {target} -NoService` |
| Python | `KASAII_PYTHON` para crear su `.venv` | `KASAII_PYTHON` para crear su `.venv` |
| Parada | SIGTERM al grupo de procesos | `taskkill /T /F` |
| Binarios incluidos | uno por sistema y procesador (`linux-x64`, `linux-arm64`, `macos-arm64`, `macos-x64`) | `windows-x64` (ARM64 no se exige) |

- [ ] Rutas con `pathlib` u `os.path`, nunca `/` ni `\` escritos a mano. Los datos van dentro de su carpeta, nunca en `~/.config`, `%APPDATA%` ni rutas fijas como `/usr/share`.
- [ ] Los `.sh` funcionan con el `bash` 3.2 de macOS y con `sh` de Debian: nada de `readlink -f`, `sed -i` sin sufijo ni `grep -P`.
- [ ] Los `.sh` usan finales de línea LF y los `.bat`/`.ps1`, CRLF; un `.gitattributes` lo fija.
- [ ] Nada necesita permisos de administrador, servicios del sistema ni compilar en el equipo del usuario: las dependencias de Python con rueda para los cinco destinos de la tabla (o marcadas como opcionales) y los binarios, ya compilados.
- [ ] Los binarios propios de macOS fijan la versión mínima (`MACOSX_DEPLOYMENT_TARGET`: 11.0 en arm64, 10.15 en x64) y solo usan librerías del sistema; los de Linux son estáticos o usan solo glibc.
- [ ] `requirements.os` de `kasaii.json` dice en qué sistemas funciona; una limitación de un sistema va en su ficha (`requirements`) y en su configuración.
- [ ] Se prueba en los tres sistemas antes de publicar una versión (lo ideal, con un flujo de GitHub Actions en `ubuntu`, `macos` y `windows`).

## README en cinco idiomas

Cada repositorio tiene su README en los cinco idiomas, enlazados entre sí:

| Fichero | Idioma |
| --- | --- |
| `README.md` | español (el que muestra GitHub) |
| `README.en.md` | inglés |
| `README.fr.md` | francés |
| `README.it.md` | italiano |
| `README.de.md` | alemán |

- [ ] La primera línea de los cinco es la misma barra de banderas con enlaces a los otros: `🇪🇸 [Español](README.md) · 🇬🇧 [English](README.en.md) · 🇫🇷 [Français](README.fr.md) · 🇮🇹 [Italiano](README.it.md) · 🇩🇪 [Deutsch](README.de.md)`.
- [ ] Los cinco tienen las mismas secciones en el mismo orden: qué hace, capturas, instalación desde la tienda de KASAII, instalación a mano en los tres sistemas, configuración inicial, herramientas, requisitos, licencia.
- [ ] Un cambio en uno se hace en los cinco en el mismo commit.
- [ ] Las órdenes de instalación aparecen para Linux, macOS y Windows.
- [ ] Documentación más larga en `docs/` puede ir solo en español, y el README lo indica junto al enlace («en español»).

## Licencia GPL-3.0

Los servidores MCP de KASAII se publican con la licencia **GPL-3.0-or-later** (GNU General Public License, versión 3 o posterior).

- [ ] Fichero `LICENSE` en la raíz con el texto completo de la GPL 3.0 (el de gnu.org, sin cambios).
- [ ] `"license": "GPL-3.0-or-later"` en `kasaii.json` (identificador SPDX).
- [ ] Cada fichero de código empieza con `SPDX-License-Identifier: GPL-3.0-or-later` y una línea de copyright con el año y el autor.
- [ ] Sección «Licencia» al final de los cinco README.
- [ ] Lo que se incluye de otros (binarios, librerías, iconos, datos) tiene licencia compatible con la GPL 3.0 y se lista en `THIRD_PARTY.md` con su licencia y su origen; los datos que se descargan durante la configuración (mapas, Wikipedia) dicen su licencia en la página de configuración.
- [ ] Nada se incluye si su licencia no permite redistribuirlo; eso se descarga desde su web oficial durante la configuración.

## Ficha para la tienda (kasaii.json)

KASAII tendrá una tienda de servidores MCP, como una tienda de aplicaciones, y un cartel al terminar la instalación que propone los recomendados. Para aparecer bien en ella, cada servidor lleva en la **raíz de su repositorio** un fichero `kasaii.json` con su ficha. Así cada servidor mantiene su propia descripción, icono y requisitos, y el `catalog.json` de KASAII solo dice qué servidores hay, en qué versión y en qué grupo:

```json
{"id": "wikipedia", "repo": "https://github.com/maxlinux2000/mcp-wikipedia", "ref": "v1.0.0", "tier": "recommended"}
```

KASAII lee el `kasaii.json` de esa versión (`ref`) antes de instalar, y guarda en caché la ficha y sus imágenes para que la tienda se vea sin conexión. Si el catálogo repite un campo, manda el del catálogo.

```json
{
  "schema": 1,
  "id": "wikipedia",
  "version": "1.0.0",
  "name": {"es": "Wikipedia", "en": "Wikipedia"},
  "summary": {"es": "La Wikipedia entera, sin conexión.", "en": "The whole Wikipedia, offline."},
  "description": {"es": "Consulta artículos sin internet. La primera vez eliges idioma y tamaño y se descarga.", "en": "…"},
  "emoji": "📖",
  "icon": "assets/icon.svg",
  "screenshots": ["assets/screenshot-1.png", "assets/screenshot-2.png"],
  "category": "knowledge",
  "tags": ["enciclopedia", "offline"],
  "tools": [
    {"name": "wiki_search",
     "description": {"es": "Busca artículos", "en": "Searches articles"},
     "examples": {"es": ["¿Quién fue Hipatia?"], "en": ["Who was Hypatia?"]}}
  ],
  "requirements": {
    "os": ["linux", "macos", "windows"],
    "ram_gb": 1,
    "disk_gb": 0.2,
    "disk_after_setup_gb": 20,
    "programs": [{"name": "kiwix-tools", "bundled": true}]
  },
  "setup": {"needed": true, "summary": {"es": "Elegir idioma y descargar (de 1 a 100 GB)", "en": "…"}},
  "permissions": {"network": {"es": "Solo para descargar la Wikipedia durante la configuración", "en": "…"}},
  "data": ["data/"],
  "install": {"posix": ["bash", "install.sh", "--home", "{target}", "--no-service", "-y"],
              "windows": ["powershell", "-ExecutionPolicy", "Bypass", "-File", "install.ps1", "-Target", "{target}", "-NoService"]},
  "license": "GPL-3.0-or-later",
  "homepage": "https://github.com/maxlinux2000/mcp-wikipedia"
}
```

| Clave | Obligatoria | Qué es |
| --- | --- | --- |
| `schema`, `id`, `version` | sí | `id` igual que en el catálogo y que no cambie nunca; `version` igual que la etiqueta (`v1.0.0` → `1.0.0`) |
| `name`, `summary` | sí | nombre y una línea (máx. 80 caracteres), en los cinco idiomas |
| `description` |  | texto largo, markdown sencillo (párrafos, listas, negrita, enlaces) |
| `emoji`, `icon` | `emoji` sí | `icon`: SVG, o PNG cuadrado de 256 px con fondo transparente; el emoji es el respaldo sin conexión |
| `screenshots` |  | hasta 5 PNG o JPG, horizontales (16:10), máx. 1600 px de ancho y 500 KB cada una |
| `category` | sí | `knowledge`, `productivity`, `utilities`, `media` o `development` |
| `tools` |  | herramientas que añade al chat, con ejemplos de preguntas |
| `requirements` | sí | sistemas, RAM, disco al instalar y tras configurar, programas externos (`bundled: true` si los trae él). KASAII comprueba lo que puede y avisa antes de instalar |
| `uninstall_warning` |  | texto por idioma que la tienda enseña al desinstalar (p. ej. «se pierden las claves y las copias») |
| `setup` |  | `{"needed": true, "summary": {…}}` (o `false`): si necesita configuración inicial (`setup_url`) y qué se hace en ella (ver «Configuración inicial») |
| `permissions` |  | qué hace con la red, con los ficheros o ejecutando código. **Obligatorio** si ejecuta código (sandbox) o envía datos fuera del equipo |
| `data` |  | carpetas con datos del usuario: se conservan al actualizar y al desinstalar |
| `install`, `uninstall` | `install` sí | como en el catálogo (marcadores `{target}`, `{python}`, `{ia_dir}`…) |
| `license`, `homepage` |  | se muestran en la ficha |

Cambios que piden la tienda y el cartel de bienvenida:

- [ ] **`kasaii.json` y `assets/`** (icono y capturas) en la raíz del repositorio.
- [ ] **Instalación ligera**: el instalador solo deja el servidor listo (código y dependencias, en pocos minutos). Lo que el usuario elige (Wikipedia, mapas) va en la configuración inicial (`setup_url`), donde ve el progreso; los modelos fijos, en `downloads`. Así el cartel de bienvenida puede instalar tres o cuatro servidores seguidos sin bloquearse.
- [ ] **Requisitos honestos**: si hace falta Docker, LibreOffice o un programa del sistema, se declara en `requirements.programs`. Si falta, el instalador termina con un mensaje claro de qué instalar, en `KASAII_LANG`.
- [ ] **Versiones con etiqueta** (`v1.0.0`) y `version` en `kasaii.json` igual que la etiqueta. Mientras no haya etiquetas, el catálogo puede apuntar a `main`: KASAII guardará el commit instalado y avisará de actualización cuando cambie, pero cada cambio en `main` llegará a todos los usuarios sin revisión.
- [ ] **Instalaciones seguidas**: el instalador no debe suponer que es el único en marcha (nada de bloqueos globales ni puertos fijos durante la instalación), porque KASAII encadenará varios.
- [ ] **Servidores que ejecutan código** (sandbox): `permissions` explica qué aísla y qué no. KASAII no los preselecciona nunca.

## API local de chat

Un servidor puede hacer preguntas a la IA de KASAII, con sus herramientas, como hace el navegador (p. ej. mcp-deltachat
responde desde el móvil). Siempre en `127.0.0.1`, en la dirección de `KASAII_WEBUI_URL` (o `IA_DIR/run/webui.json`).
Estas direcciones forman parte del contrato y no cambian sin subir `api`:

| Dirección | Para qué |
| --- | --- |
| `GET /api/meta` | `api` (hoy 1), `features`, `version`, `model`, `engine_url`, `vision` y, si existe, `autostart` |
| `POST /api/chat` | Hacer la pregunta (respuesta NDJSON) |
| `GET /api/mcp` | Servidores disponibles: `servers[].id`, menos los de `off` (apagados en la WebUI) |
| `GET /api/chat/settings` | Ajustes del chat que el usuario eligió en el navegador |
| `GET /api/admin/heartbeat` | Latido de pestaña abierta; con la feature `keep_alive`, usar esa clave en su lugar |

**Versiones.** `api` solo sube si un cambio rompe lo anterior. `features` dice qué hay: `keep_alive`, `webui_url_env`,
`webui_json`, `chat_settings`, `downloads_optional`, `downloads_extract`, `uninstall_warning`, `services` y, si el
sistema lo admite, `autostart`. Un cliente decide por `features`, nunca por el número de versión de KASAII. Sin `api`
(KASAII 2.7.5 o anterior) solo existen `POST /api/chat`, `GET /api/mcp`, `GET /api/meta` y el latido.

**Petición** (`POST /api/chat`, JSON):

```json
{
  "messages": [{"role": "system", "content": "…"}, {"role": "user", "content": "…"}],
  "enabled_mcp": ["wikipedia", "office"],
  "tool_mode": "demand",
  "web": {"enabled": false},
  "use_settings": true,
  "chat_id": "dc0123456789abcdef", "turn_id": "dc1798729200000"
}
```

- `content` puede ser texto o una lista de partes (`{"type": "text", "text": …}`); las partes `image_url` se quitan
  con un aviso mientras `/api/meta` no diga `"vision": true`.
- `use_settings: true` rellena con los ajustes del navegador **solo** `temperature`, `num_ctx`, `max_tokens` y `think`,
  y solo si faltan (un `0` o `false` presentes cuentan). `web` y `tool_mode` los decide siempre el cliente.
- `num_ctx` nunca supera el contexto real del motor: KASAII lo limita después de despertarlo.
- `chat_id` y `turn_id`: letras, números, `_` y `-`, hasta 64.
- Cabeceras opcionales: `Accept-Language`, `X-Kasaii-Lang` y `X-Kasaii-Client` (sale en el registro).

**Respuesta**: NDJSON, un evento por línea. **El cliente ignora los eventos y campos que no conoce.**

| Evento | Campos | Qué es |
| --- | --- | --- |
| `content` | `text` | Trozo de la respuesta |
| `thinking` | `text` | Trozo del razonamiento |
| `round` | `n` | Empieza otra ronda tras usar herramientas |
| `tool_start` | `id`, `name`, `arguments` | Va a usar una herramienta |
| `tool_result` | `id`, `result`, `ok` | Resultado de la herramienta (mismo `id` que su `tool_start`) |
| `progress` | `total`, `cache`, `processed` | Progreso leyendo la pregunta |
| `notice` | `text` | Aviso (contexto recortado, imágenes quitadas…) |
| `wake`, `wake_done` | `text` / `seconds` | El motor estaba dormido y se despierta |
| `stats` | `stats` | Tiempo y tokens |
| `error` | `message` | Error |
| `done` | | Fin |

Para cancelar, se cierra la conexión: el motor deja de generar.

**Mantener KASAII encendido.** KASAII se apaga tras `shutdown_minutes` sin pestañas abiertas. Un servidor que espera
mensajes escribe `"keep_alive": true` en su `mcp.json` (escritura atómica) mientras lo necesite y la quita cuando no.
Mientras esté activado y responda, KASAII no se apaga; la barra superior lo dice («KASAII sigue encendido por …») y
⏻ Apagar lo apaga todo igualmente. La clave se puede escribir siempre: las versiones antiguas la ignoran. Solo para
ellas (sin la feature `keep_alive`) hace falta el latido cada 30 s.

**Abrir KASAII al iniciar sesión** (feature `autostart`). Casilla del panel de control, apagada por defecto: arranca
la WebUI y los servidores MCP sin abrir el navegador y sin cargar el modelo. El servidor puede recomendarla en su
configuración, pero no la activa por su cuenta.

## Servicios para KASAII (services)

Un servidor puede ofrecer una API a KASAII y a otros módulos y anunciarla en `mcp.json`, en cada arranque:

```json
"services": {"translate": {"version": 1, "url": "http://127.0.0.1:10030/v1"}}
```

- `version` es la del servicio, no la del servidor. Solo valen direcciones de este equipo.
- Usa el mismo token que `auth`. KASAII llama desde su propio proceso: el token nunca llega a la página.
- KASAII usa el primer servidor activo que anuncie el servicio (sin depender de su carpeta) y lee la dirección en
  cada uso. Si no hay servicio o falla, sigue sin él y no muestra ningún error.

Servicios conocidos: `translate` v1 (mcp-translate). KASAII aún no lo usa por su cuenta: la traducción de avisos
espera a que exista un canal de avisos, y la del chat, a las pruebas.

## Red de casa (KASAII 2.8.0)

KASAII puede ofrecer **el modelo en uso** a otros equipos de la red de casa: un interruptor en el panel abre
`http://<IP de la tarjeta elegida>:<puerto de la WebUI>/v1/…` (API compatible con OpenAI: `/v1/models`,
`/v1/chat/completions`, `/v1/completions`, `/v1/embeddings`), siempre con una clave
(`Authorization: Bearer <clave>`). KASAII reenvía las peticiones al motor, lo despierta si duerme y se mantiene
encendido mientras esté activado. En esa dirección no hay nada más: ni la WebUI ni los servidores MCP.

Para los servidores MCP:

- **Siguen escuchando solo en `127.0.0.1`**, igual que sus `llama-server` hijos. Nunca en `0.0.0.0` ni en la IP de
  la red, aunque el usuario active el acceso por red.
- Más adelante KASAII podrá ofrecer también servidores elegidos por el usuario a través de esa misma puerta (con
  una clave de red por servidor, distinta de la del `.env`). Para estar listos sin tocar nada después: que su token
  funcione (`auth` bearer), que sus paneles `web_url` usen rutas relativas (sin `/` al principio) y que no rechacen
  peticiones por la cabecera `Host` si vienen de KASAII.

## Cómo comprobarlo con KASAII

Cada servidor debe pasar esta prueba en los tres sistemas (`kasaii` es `./kasaii.sh` o `kasaii.cmd`; los antiguos `maple.sh` / `maple.cmd` siguen funcionando):

```sh
kasaii mcp list                      # "managed": true = KASAII encontró su lanzador
kasaii mcp start office              # arranca y espera a que mcp.json y el puerto respondan
tail -f ~/IA/logs/mcp-office.log     # su registro
kasaii mcp stop office               # lo para (con sus hijos)
pgrep -fa "MCP/office"               # no debe quedar nada
kasaii services list                 # no debe aparecer ningún servicio suyo
```

- [ ] `mcp list` lo muestra con `"managed": true`.
- [ ] `mcp start` termina con «✅ MCP … en http://127.0.0.1:&#60;puerto>/mcp» en menos de 25 s.
- [ ] La WebUI lo ve en 🧠 → Servidores MCP como «en marcha», y sus herramientas funcionan en el chat.
- [ ] Con token: las llamadas desde la WebUI no dan 401.
- [ ] `mcp stop` y ⏻ Apagar no dejan procesos suyos ni de sus auxiliares.
- [ ] Al volver a arrancarlo con el puerto anterior ocupado, elige otro y actualiza `mcp.json`.
- [ ] Tras instalar, `kasaii services list` no muestra ningún servicio suyo.

## Diagnóstico del fallo actual

Desde que se desactivaron los servicios systemd, KASAII no consigue volver a arrancar los MCP. Para cada servidor:

1. `kasaii mcp list`. Si sale `"managed": false` («sin lanzador»), en su carpeta no hay `start-*.sh` ni `.venv` + `src/server.py`. Hay que reinstalarlo con un instalador que copie el lanzador, o añadir un `kasaii-launch.json`.
2. `kasaii mcp start <carpeta>` y leer el error que muestra, junto con `~/IA/logs/mcp-<carpeta>.log`.
3. Causas probables, de más a menos:

| Síntoma | Causa | Arreglo |
| --- | --- | --- |
| «sin lanzador» | Instalado fuera de `~/IA/MCP/` (`--home`) o sin copiar `start-*.sh` | Reinstalar en `~/IA/MCP/<carpeta>/` con los lanzadores |
| Arranca y se cierra | Le faltan variables que ponía la unidad systemd (`Environment=`, `EnvironmentFile=`) | Pasarlas al `.env` de la carpeta y leerlo en el servidor |
| No aparece en la lista | `mcp.json` con `"enabled": false`, o carpeta sin `mcp.json` ni lanzador | Poner `enabled` a `true`; ejecutar el servidor una vez a mano |
| «sigue arrancando tras 25 s» | Escribe `mcp.json` antes de abrir el puerto, o tarda en cargar | Abrir el puerto primero; cargar lo pesado después |
| No arranca nada al abrir KASAII | La WebUI ya estaba abierta cuando se desactivaron los servicios: solo arranca los MCP al abrirse | Pulsar ▶ Arrancar todos, o ⏻ Apagar y volver a abrir |
| Se queda colgado en Windows | El `.bat` usa `pause` o `start` | Quitarlos |

Apaño temporal mientras tanto: `systemctl --user enable --now mcp-office.service`. KASAII verá el servidor en marcha y lo usará como externo, sin pararlo nunca.
