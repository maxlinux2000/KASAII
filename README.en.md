[🇪🇸 Español](README.md) · **🇬🇧 English** · [🇫🇷 Français](README.fr.md) · [🇮🇹 Italiano](README.it.md) · [🇩🇪 Deutsch](README.de.md)

# KASAII: your AI at home (Linux · macOS · Windows)

Local AI with ternary models (**Maple-Preview** by default) on llama.cpp, MCP servers you install from a catalog, and everything managed from a WebUI.

> The interface is in Spanish. Labels are quoted here exactly as they appear on screen, with a translation the first time.

One project, three parts:

| Part | What it is | Where it lives |
|---|---|---|
| **Engine** | llama.cpp + OpenAI-compatible API | `~/IA/llama.cpp` or `~/IA/engine` |
| **Models** | **Maple-Preview** by default, plus any ternary GGUF (TQ1_0/TQ2_0) you add by URL | `~/IA/Modelos` |
| **WebUI** | web chat interface with MCP, web search and saved conversations | `~/IA/webui` |

```
Chat in the browser:   http://127.0.0.1:9999
API for other clients (Page Assist, Open WebUI, Continue, Cursor…):
                       http://127.0.0.1:10000/v1   model: maple-preview   API key: anything
```

**Everything is managed from the WebUI**, in the browser: the chat and, in the collapsible top panel
**«🧠 Modelos y motor»** (Models and engine), the models, the engine and the server settings. Underneath there is a
Python program (standard library only, no venv, no tkinter) that you can also use from the terminal. It works the
same on all three systems.

---

## Quick start

| System | Open KASAII (WebUI in the browser) | Terminal |
|---|---|---|
| **Linux** | `./kasaii.sh` | `./kasaii.sh install` |
| **macOS** | double-click **`KASAII.command`** (first time: right-click → Open) | `./kasaii.sh install` |
| **Windows** | **`KASAII-Setup-x64.exe`** from the release (in testing; see [docs/windows.md](docs/windows.md), Spanish) or double-click **`kasaii.cmd`** | `kasaii.cmd install` |

The launcher installs the WebUI in `~/IA/webui`, creates the **KASAII icon** on the desktop and in the menu, and opens
`http://127.0.0.1:9999`. The first time, the **getting-started wizard** opens:
1. language;
2. ternary model: it installs the engine and downloads the model, with a progress bar, speed and time left;
3. tools that work without any setup;
4. done.

From then on, always open it from the icon.

## How a session works (no background services)

KASAII installs nothing as a service: no systemd, no launchd, no scheduled tasks. When you click the icon:

1. If KASAII is already open, only the browser opens.
2. Otherwise it starts the WebUI, which starts the **engine** (if installed) and every **MCP server** in
   `~/IA/MCP/` that has a launcher. They all run as KASAII processes, with their logs in `~/IA/logs/`.
3. After the engine has been **idle for 10 minutes**, it goes to sleep and frees the RAM. The next question wakes it up and the
   chat shows «El motor está despertando…» (the engine is waking up: loading the model into memory… N s), then «⏰ motor despierto en N s».
   Requests from other clients (Page Assist…) to the API also count as activity, thanks to `--metrics`.
4. After **10 minutes with no KASAII tab open**, everything shuts down: engine, MCP and WebUI.
5. **«⏻ Apagar»** (Shut down, in the top bar header) stops everything immediately.

Both timeouts can be changed in **🧠 → Sesión** (0 = never). Anything started by another program (an old service,
an MCP launched by hand) is used, but never stopped.

### Requirements

- **Python 3.10 or later** and a browser.
  - Debian/Ubuntu: `sudo apt install python3`.
  - macOS: Python from [python.org](https://www.python.org/downloads/macos/) or `brew install python`.
    Apple's `python3` (Command Line Tools) is 3.9 and won't do.
  - Windows: [python.org](https://www.python.org/downloads/windows/) (if you don't have it, `kasaii.cmd` offers to install it with winget).
- At least 8 GB of RAM (16 GB recommended) and about 10 GB of free disk space.
- x86-64 CPU with AVX2, or Apple Silicon / ARM64.

---

## How the engine (llama.cpp) is obtained

| Method | Default on | What it does |
|---|---|---|
| `source` | **Linux** | Builds with `-DGGML_NATIVE=ON`, which gives the fastest binary. Installs git, cmake and build-essential with apt, asking for the password with `pkexec` from the interface or `sudo` from the terminal. |
| `prebuilt` | **Windows, macOS** | Downloads the official binaries from the latest release of `ggml-org/llama.cpp` (`win-cpu-x64/arm64`, `macos-arm64/x64`, `ubuntu-x64/arm64`). No compiler needed. |

You can change it in **🧠 Modelos y motor → Instalación del motor** or with `kasaii install --method prebuilt|source`.
If it has to build on Linux, dependencies are installed with `pkexec`, which asks for the password in a system
window. If that isn't possible, the log tells you which command to run in a terminal.
Upstream already supports the `maple` architecture. The DeepGrove fork is still available with `source_repo: "deepgrove"`.

**Macs with Apple Silicon:** with `device: auto`, TQ2_0 variants run on the GPU (Metal) and TQ1_0 variants
on the CPU, because Metal doesn't accelerate TQ1_0.

---

## Models

- **Maple-Preview** is the default model. It comes in the variants `tq2` (recommended), `tq2_f16`, `tq1` and `tq1_f16`.
- **Another ternary model:** in **🧠 Modelos y motor → Añadir modelo ternario**, paste the URL. Or:
  ```bash
  kasaii model add https://huggingface.co/ORG/REPO/blob/main/model-TQ2_0.gguf --use
  kasaii model add hf://ORG/REPO/model-TQ2_0.gguf --alias my-model
  kasaii model add /path/to/model.gguf            # local file: registered, not copied
  ```
  Hugging Face `/blob/` links are turned into download links automatically. Downloads can be resumed.
  When finished, the **GGUF header is analysed** (architecture and tensor types) and, if the model has
  no TQ1_0/TQ2_0 tensors, you are asked before it is registered. For private or gated repositories,
  set `HF_TOKEN`.
  - Models split into several files (`-00001-of-0000N.gguf`) are not supported yet.
  - **BitNet I2_S** models (bitnet.cpp) don't work with official llama.cpp, and the analysis says so.
  - The model must use an architecture your llama.cpp knows. Otherwise the server won't start and the
    log will say why.

```bash
kasaii model list                 # * = active, ✅ = downloaded
kasaii model use maple:tq1        # or the id of one of your models
kasaii model info my-model        # architecture and % of ternary weights
kasaii model remove my-model
```

---

## Command line

`kasaii` means `./kasaii.sh` (Linux/macOS) or `kasaii.cmd` (Windows).

```bash
kasaii                      # starts the WebUI and opens it in the browser (= kasaii open)
kasaii install [-y] [--method auto|prebuilt|source] [--no-model] [--no-webui] [--no-shortcuts]
              [--update-engine] [--dry-run]
kasaii status
kasaii shutdown                        # shut KASAII down: engine, MCP and WebUI
kasaii start | stop | restart          # engine + WebUI, in the background (logs in IA_DIR/logs/)
kasaii mcp list|start|stop [folder]    # MCP servers in IA_DIR/MCP
kasaii catalog list|refresh|install|uninstall [id]   # MCP server catalog
kasaii update [--check]                # new KASAII version
kasaii services list|disable           # old background services pointing at IA_DIR
kasaii shortcuts install|remove [--no-desktop]
kasaii serve [-- --extra-flag]         # engine only (with extra llama-server arguments)
kasaii webui install|start|stop|restart|status|open|uninstall [--purge [--chats]]
kasaii chat                            # chat in the terminal (llama-cli)
kasaii engine install|update|info
kasaii config [show|path|edit]
kasaii uninstall [--purge]
kasaii --ia-dir /another/folder …
```

### Icons

| System | Menu | Desktop |
|---|---|---|
| Linux | `~/.local/share/applications/kasaii.desktop` | `kasaii.desktop` (marked as trusted on GNOME) |
| macOS | `~/Applications/KASAII.app` (`.icns` icon generated with `sips`/`iconutil`) | `KASAII` alias |
| Windows | Start menu › `KASAII.lnk` (runs `pythonw`, no window) | `KASAII.lnk` |

### Old services

Earlier versions of this program and the MCP installers left services that started by themselves at login.
KASAII detects them (any systemd user service, LaunchAgent, scheduled task or *Startup* launcher that mentions
`~/IA`) and lists them in the top bar with a button to disable them:

- Those from earlier versions of this program are removed.
- The others (for example `mcp-office.service`) **are only disabled**, and the command to re-enable them is shown.

A service that is still active does no harm: KASAII sees that the server already responds and uses it without starting another one.

---

## Configuration

Everything is stored in **`IA_DIR/kasaii_config.json`** (by default `~/IA`, or `%USERPROFILE%\IA` on Windows).
It is created automatically, can be edited by hand or from **🧠 Modelos y motor → Parámetros del servidor**, and changes
take effect when the server restarts.

| Key | Default | |
|---|---|---|
| `active_model` | `maple` | or the id of one of your models |
| `models.maple.variant` | `tq2` | `tq2`, `tq2_f16`, `tq1`, `tq1_f16` |
| `server.port` | `10000` | |
| `runtime.threads` | `null` | automatic: half the logical threads, at most 8 (4 on an i5-8350U) |
| `runtime.context_size` / `max_tokens` | `32768` / `8192` | |
| `runtime.device` | `auto` | `cpu` or `gpu` |
| `sampling.temperature` | `0.6` | DeepGrove recommends 1.0 |
| `engine.method` | `auto` | `prebuilt` or `source` |
| `kasaii.github_repo` | `""` | `user/repo` of KASAII on GitHub (updates and catalog) |

**Environment variables** (they take precedence over the JSON): `KASAII_PORT`, `KASAII_THREADS`, `KASAII_CTX`,
`KASAII_MAXTOK`, `KASAII_VARIANT`, `KASAII_ACTIVE_MODEL`, `KASAII_TEMP`, `KASAII_TOP_P`, `KASAII_TOP_K`, `KASAII_MIN_P`,
`KASAII_DEVICE`, `KASAII_NGL`, `KASAII_REASONING_FORMAT`, `KASAII_HOST`, `KASAII_ALIAS`, plus `IA_DIR`,
`KASAII_ENGINE_DIR`, `HF_TOKEN`, `LLAMA_REF`, `LLAMA_TAG`, `ENGINE`, `JOBS`, `KASAII_REPO` and `KASAII_CATALOG_URL`.

> ⚠️ **Change from the old bash scripts:** variables now have the `KASAII_` prefix (the older `MAPLE_` names are still accepted). `TEMP`, `HOST`
> or `MODEL` already exist with other meanings (on Windows `TEMP` is the temporary folder). On Linux and macOS
> the old names (`PORT`, `THREADS`, `VARIANT`…) are still accepted, except `HOST`, `MODEL`, `ALIAS` and `NP`.

---

## WebUI

The interface is local (only `127.0.0.1`). It has four collapsible panels; opening one closes the others:

| Panel | Contents |
|---|---|
| **🧠 Modelos y motor** (top) | server (start · restart · stop), active model, engine, model table (download · ★ use · analyse GGUF · delete), **add a ternary model by URL**, server settings, engine installation, **MCP servers**, **🧩 catalog**, **session** (idle timeouts, icons, ⏻ shut down) and old services |
| 🗂️ Conversations (left) | saved history |
| 📚 RAG (left) | the **own interface** of each MCP server that announces one with `web_url` in its `mcp.json` (today, the RAG: upload, photos → PDF, inbox, processed, search…), embedded as is |
| ⚙️ Settings (right) | temperature and context **per chat**, theme, web search, MCP |

The top panel header always shows the engine status, the active model and the running task
(for example «⏳ Descargar … 42 %»). Long tasks (building, downloading) keep running even if you close the panel
or reload the page, and can be cancelled; a cancelled download resumes when you retry it.
Management actions are only accepted from the page itself: they carry a custom header and the origin is checked,
so another website open in the browser can't trigger them.

Chat features:

- **Streaming** answer and reasoning; ■ button to stop; rendered markdown.
- Per message: ✏️ edit and resend · copy question · copy answer as Markdown · copy answer · copy answer + reasoning.
- **Conversations** saved in `~/IA/webui/chats/` (🗂️ column on the left) · **＋ Nuevo chat** (new chat).
- **Map** panel (WebUI of the `maps` MCP) · optional **internet access** with a configurable search engine.
- Clicking the model name in the chat bar opens **🧠 Modelos y motor**.
- **Context** ½ / ×2 (4K…256K) or any number · **light/dark theme** · editable `style.css`.
- The **`get_datetime`** tool (built into KASAII, always available) gives the model the date and time when it needs
  them (for "today", "tomorrow" or to compare dates from tools).
- **On-demand tools** (⚙️ → Tools, the default): the model only sees `list_tools`, `describe_tool` and `use_tool`
  plus one line with the active servers, and asks for the tool it needs. The list never changes, so the engine does
  not re-read the conversation, and small models are faster and reason better. "Always all" is the previous mode.
- **Thinking** (⚙️): per-question reasoning limit (per model · little · normal · no limit). Lightweight models bring
  their own in their catalog sheet.

**It follows the engine by itself:** the API URL and model name are read from `kasaii_config.json` on every
request. If you change the engine port or the active model (Maple or another ternary model), the WebUI doesn't need
reconfiguring.

### `~/IA/webui/webui.env`

Created at install time and never overwritten on reinstall (only `app.py` is updated):

```
IA_DIR=/home/your_user/IA
WEBUI_PORT=9999
# KASAII_URL=…     # uncomment only to use ANOTHER server instead of the KASAII engine
# KASAII_MODEL=…
# WEBUI_ALLOWED_HOSTS=my-computer.local
# WEBUI_DATA=     # another folder for chats/ and style.css
```

The port can also be changed in **🧠 → Parámetros del servidor**; it applies when the WebUI restarts
(`kasaii webui restart`). Real environment variables take precedence.

### `style.css`

It lives in `~/IA/webui/style.css`. Colours are CSS variables at the top (`:root` = dark,
`:root[data-theme=light]` = light). It is never overwritten and, if you delete it, it is regenerated. If a new
version needs new CSS, a copy is left in `style.default.css`.

### MCP servers

Each server lives in `~/IA/MCP/<name>/mcp.json`:

```json
{"name": "office", "display_name": "Office", "description": "…", "url": "http://127.0.0.1:10010/mcp", "enabled": true, "icon": "📄"}
```

Only MCP over **HTTP** (streamable-http) is supported, not stdio. KASAII **starts the servers when it opens**,
looking in each folder, in this order, for:

1. `kasaii-launch.json` (optional): `{"command": ["…", "…"], "command_windows": […], "env": {"KEY": "value"}}`
2. `start-*.sh` on Linux/macOS or `start-*.bat` on Windows (such as `start-mcp-office.sh`)
3. `.venv/bin/python src/server.py` (`.venv\Scripts\python.exe` on Windows)

The launcher can't go in `mcp.json`, because servers rewrite it at startup with the port they choose.
KASAII waits for the rewrite and reads the real port. A server with no launcher is used if it responds (it shows as
«sin lanzador» or «externo»).

**Authentication:** if `mcp.json` says `"auth": {"type": "bearer", "token_env": "MCP_OFFICE_TOKEN"}`, the WebUI
sends the token. It takes it from the environment or, failing that, from the `.env` files in the server folder (`mcp-office.env`).

### MCP servers' own interfaces

The WebUI doesn't copy any server's interface: if its `mcp.json` has `web_url` (only addresses on this
computer), it is embedded in the left panel (**📚 RAG**), one tab per server. If the server is stopped, it offers
«▶ Arrancar» (Start). So whatever changes in a server (for example a new RAG feature) shows up without updating
KASAII. The map is the exception: it has its own panel next to the chat.

Optional protocol with the embedded page: KASAII opens it with `?embed=kasaii&theme=dark|light` and sends it
`{type:'kasaii:theme'}` when the theme changes. The page can send `{type:'kasaii:add-to-chat', cite, text}` to
add a snippet as chat context. The details are in the [MCP server contract](docs/contrato-mcp.md) (Spanish).

### MCP server catalog

**🧠 Modelos y motor → 🧩 Catálogo** lists the servers you can install with one click, like plugins.
The catalog is the `catalog.json` on the `main` branch of the KASAII repository: when a server is added there, it shows up
in every installed KASAII (they check every 6 hours, or when you click «↻ Comprobar novedades»), marked
**NUEVO** (new). When offline, the last copy is used.

- **Instalar** (install): downloads the server's code at the version pinned by the catalog, runs its own installer
  and puts it in `IA_DIR/MCP/<folder>`. KASAII starts it by itself; no restart needed.
- **Actualizar** (update): appears when the catalog pins a different version from the installed one. It stops the server,
  runs its installer again (which keeps data and settings) and starts it.
- **Desinstalar** (uninstall): stops it and moves its folder to `MCP/.papelera/` (trash), without deleting data.
- **First-time setup:** if the server announces `setup_url` in its `mcp.json` (for example to choose and download
  a Wikipedia), its tab comes first in the 📚 panel with ⚙, and the table says «pendiente de configurar» (setup pending).
  When the server removes `setup_url`, its normal `web_url` is shown again.

A server copied by hand into `IA_DIR/MCP/` while KASAII is open is also detected and started automatically
(as soon as its folder stops changing, about 30 s). Terminal: `kasaii catalog list|refresh|install|uninstall <id>`.
The entry format is described in `docs/catalogo.md` (Spanish).

### Contract for MCP servers

[docs/contrato-mcp.md](docs/contrato-mcp.md) (Spanish) is the guide for anyone writing an MCP server for KASAII:
what it must do so that KASAII can install it from the store, start it, watch it and stop it without the user ever
seeing a terminal. It covers the folder and `mcp.json`, the launchers and installers for Linux, macOS and Windows,
the four languages, the `kasaii.json` store entry, the initial setup, programs that need administrator rights, the
READMEs in four languages and the GPL-3.0 license. It ends with a checklist to test a server before publishing it.

### Store and reviewer agent

- **🧩 Store** (button in the top bar): MCP servers with their details (screenshots, tools, requirements,
  permissions), an install queue and the catalog models. The first time KASAII works, a card offers the recommended
  tools. If a server needs a system program, KASAII says so and installs it only when you press «🔑 Install» (the
  system window asks for the password). Details: [docs/catalogo.md](docs/catalogo.md) (Spanish).
- **🥊 Reviewer agent** (below the message box): Maple answers with its tools and a second model from another family
  (Nemotron 3.5 Lightning, ternary MoE) looks for mistakes, in turns and in opposite bubbles, until it approves. The
  reviewer model is downloaded the first time it is used; with little RAM the two models take turns in memory.
  Details: [docs/agente-revisor.md](docs/agente-revisor.md) (Spanish).

### New KASAII versions

Once a day KASAII checks the latest release of its repository. If it is newer, the button
**«⬆ Actualizar a vX.Y.Z»** appears in the top bar (otherwise it isn't shown). Clicking it downloads the release, installs the
new program and WebUI, and restarts the WebUI; the page reloads by itself. Engine, models, chats and MCP servers
are left alone. Terminal: `kasaii update [--check]`. An older KASAII never overwrites a newer one.

The repository is set in `kasaii_config.json` → `"kasaii": {"github_repo": "user/kasaii"}` (or with the
`KASAII_REPO` variable). To publish a version: bump `__version__` in `kasaii/__init__.py`, commit and
push the tag `vX.Y.Z`; the `release.yml` workflow creates the release with `kasaii-vX.Y.Z.zip`.

### Language

The interface is available in **Spanish, English, French, Italian and German**. By default it follows the system language;
any other language (Swedish, Portuguese…) gets English. Change it in **⚙️ Configuración → Idioma** (Settings → Language)
or with `"kasaii": {"language": "auto|es|en|fr|it|de"}` in `kasaii_config.json`; it also applies to the terminal. KASAII
passes the language to the MCP servers (`KASAII_LANG` when installing and starting them, `Accept-Language` on every
call and `?lang=` in their interfaces). How it works and how to add a language: [`docs/localizacion.md`](docs/localizacion.md) (Spanish).

### Context and web search

- The context value in the sidebar trims the oldest messages so that prompt + answer fit, and is sent
  as `num_ctx`. The real size is set by the engine (`runtime.context_size`).
- Web search: in the «Engine» field, type one of these three things:
  - `duckduckgo` (or nothing): DuckDuckGo, **no URL or key**. There is no need to type `https://duckduckgo.com`.
  - The URL of a SearXNG instance, for example `http://127.0.0.1:8080` (with `json` in `search.formats` in its `settings.yml`).
  - A template with `{q}` (and optionally `{n}`) for any API that returns JSON, for example
    `https://host/api?q={q}&n={n}`.

  DuckDuckGo sometimes blocks automated searches for a while and asks you to prove you are not a robot. KASAII then
  tries its «lite» version and, if that is blocked too, the tool says so instead of answering «No results». If it
  happens often, SearXNG on your computer is the most reliable option.
  The model decides when to search (requires *tool calling*).

Internal API: `/api/meta` · `/api/mcp` · `/api/apps` · `/api/maps` · `POST /api/chat` (NDJSON, with `wake`/`wake_done` events
when the engine wakes up) · `GET|PUT|DELETE /api/chats/{id}` · `/style.css` · `/api/admin/*` (management: state,
heartbeat, models, engine, MCP, catalog, updates, session, shutdown)

> Management needs KASAII installed (`IA_DIR/app/kasaii`, copied automatically). If you only run
> `webui/app.py`, the chat works and the top panel explains how to install management.

---

## Brand

The identity is concept A, "The cut": a ronin wearing a *kasa* hat (which also looks like a roof, the house — *casa*)
slices through the towers of a data centre. In the WebUI:

- **Tab icon**: the ronin with the vermilion slash. Embedded in `app.py` and served at
  `/favicon.svg`, `/favicon.ico` and `/apple-touch-icon.png`.
- **Logo** in the chat bar and the **full illustration** on the start screen. Both follow the light or dark
  theme. Their colours are the `.k-*` classes, adjustable from `style.css`.
- The `brand/` folder holds the originals: `favicon.svg`, `favicon.ico`, 180 and 512 px PNGs (the latter will be the
  icon of the future AppImage) and `hero-el-corte.svg`.

Palette: 墨 ink `#141416` · 和紙 paper `#F1EBDD` · 朱 vermilion `#C4322A` · 藍 indigo `#1F3A5F` · 鋼 steel `#7A8794`.

---

## Layout

```
kasaii/                          (what you distribute = GitHub repository)
├── kasaii.sh                    Linux/macOS launcher
├── KASAII.command               double-click on macOS
├── kasaii.cmd                   Windows launcher
├── catalog.json                 MCP server catalog (KASAII reads it from the main branch)
├── .github/workflows/release.yml   release with kasaii-vX.Y.Z.zip when a tag is pushed
├── docs/localizacion.md         how translation works
├── docs/catalogo.md             catalog entry format
├── webui/                       the WebUI (copied to ~/IA/webui)
│   ├── app.py
│   ├── style.css
│   └── i18n/en.json fr.json it.json de.json   WebUI translations
├── tools/i18n_check.py          check translations
└── kasaii/                    the program (Python, standard library only)
    ├── cli.py                   command line
    ├── webapi.py                management API used by the WebUI (/api/admin/*)
    ├── config.py                paths, JSON and environment variables
    ├── engine.py                llama.cpp: official binaries or build
    ├── models.py  gguf.py       model list, downloads by URL and GGUF analysis
    ├── download.py              resumable downloads (urllib, with curl fallback)
    ├── server.py  webui.py      start/stop of the engine and the WebUI
    ├── session.py               session: startup, idle, wake-up and shutdown
    ├── mcpctl.py                MCP servers: discover, start and stop
    ├── catalog.py               catalog: install, update and uninstall MCP servers
    ├── updates.py  versioning.py   notice and installation of new KASAII versions
    ├── shortcuts.py             desktop and menu icons
    ├── legacy.py                detect and disable old services
    ├── service.py               stable copy of the program and launch command
    ├── assets/                  icons (used by the shortcuts)
    ├── installer.py             install everything / uninstall
    ├── i18n.py                  language and translation (_())
    ├── i18n/en.json fr.json it.json de.json   program translations
    └── default_config.json

~/IA/                            (data; outside it only the desktop and menu icons)
├── kasaii_config.json
├── engine/<version>/            official binaries       ┐ one or the other
├── llama.cpp/build/bin/         build                   ┘
├── Modelos/maple/*.gguf   Modelos/<id>/*.gguf
├── webui/                       app.py · style.css · webui.env · chats/
├── MCP/<name>/mcp.json          MCP servers (from the catalog or by hand)
├── MCP/.papelera/               uninstalled servers (with their data)
├── app/                         stable copy of the program (used by the icons)
└── logs/{server,webui,mcp-*}.log   run/*.pid   engine-commit.txt
```

### Coming from earlier versions

- `~/IA/llama.cpp`, `~/IA/Modelos/maple` and the settings in `~/IA/scripts/maple_config.json` are reused
  and migrated automatically. Nothing has to be downloaded again.
- The old system service `maple-server.service` is detected, and «Instalar Maple» offers to remove it
  (asks for the password). User services from earlier versions are removed automatically when KASAII opens.
- **WebUI installed with `install.sh`/`install.ps1`:** `chats/`, `style.css` and `webui.env` are kept, and `app.py`
  is updated. In `webui.env`, `KASAII_URL`/`KASAII_MODEL` are commented out if they had the default values,
  so they follow the engine. Its service (`maple-webui` / `com.maple.webui` / `Maple WebUI.lnk`) is removed. The
  `~/IA/webui/venv` folder is no longer used and you can delete it.
- **`KASAII_MODEL` variable:** for the WebUI it is still the model name in the API. To choose the engine's model
  through an environment variable, use `KASAII_ACTIVE_MODEL` now.

---

## AppImage (Linux)

`tools/build-appimage.sh` builds `dist/KASAII-<version>-x86_64.AppImage`, with its own Python, on any Debian/Ubuntu
x86_64 machine without root. `.github/workflows/packages.yml` uses the same script. Step by step (in Spanish):
[docs/appimage.md](docs/appimage.md).

- **First run:** installs its Python and the program in `~/IA/app/runtime`, writes the launcher `~/IA/app/kasaii-launcher`,
  creates the rest of `~/IA` and the menu and desktop icons, and opens the browser.
- **Afterwards:** the icons use `~/IA/app/kasaii-launcher`, a plain launcher. The `.AppImage` can be deleted or moved.
- **New version:** opening a newer AppImage updates `~/IA/app/runtime`; an older one changes nothing.
  The «Actualizar» button opens the release page.
- **Why it installs instead of running from the image:** an AppImage disappears when its launcher exits, while the
  WebUI, engine and MCP servers keep running.
- **Engine:** without a compiler (git, cmake, c++), the official llama.cpp binaries are used instead of building it.
  The model is downloaded on first start.

---

## Notes

- Maple **always reasons**: its template has no *thinking* switch. With `reasoning_format: "none"`
  the reasoning stays in the text as `<think>…</think>`.
- The first start takes a few seconds while the model loads into RAM. The status shows «cargando el modelo…» (loading the model).
- On Windows, if `llama-server` doesn't start, install the *Microsoft Visual C++ Redistributable (x64)*.
- On Windows, use `http://127.0.0.1:9999` rather than `localhost`.
