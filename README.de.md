[🇪🇸 Español](README.md) · [🇬🇧 English](README.en.md) · [🇫🇷 Français](README.fr.md) · [🇮🇹 Italiano](README.it.md) · **🇩🇪 Deutsch**

# KASAII: deine KI zu Hause (Linux · macOS · Windows)

Lokale KI mit ternären Modellen (standardmäßig **Maple-Preview**) auf llama.cpp, MCP-Server, die du aus einem Katalog installierst, und alles wird über eine WebUI verwaltet.

> Die Bezeichnungen werden hier so zitiert, wie sie auf dem Bildschirm erscheinen, wenn die Oberfläche auf Deutsch eingestellt ist.

Ein Projekt, drei Teile:

| Teil | Was es ist | Wo es liegt |
|---|---|---|
| **Engine** | llama.cpp + OpenAI-kompatible API | `~/IA/llama.cpp` oder `~/IA/engine` |
| **Modelle** | standardmäßig **Maple-Preview**, dazu jedes ternäre GGUF (TQ1_0/TQ2_0), das du per URL hinzufügst | `~/IA/Modelos` |
| **WebUI** | Web-Chatoberfläche mit MCP, Websuche und gespeicherten Unterhaltungen | `~/IA/webui` |

```
Chat im Browser:       http://127.0.0.1:9999
API für andere Clients (Page Assist, Open WebUI, Continue, Cursor…):
                       http://127.0.0.1:10000/v1   Modell: maple-preview   API-Schlüssel: beliebig
```

**Alles wird über die WebUI verwaltet**, im Browser: der Chat und, im einklappbaren oberen Bereich
**«🧠 Modelle und Engine»**, die Modelle, die Engine und die Server-Einstellungen. Darunter steckt ein
Python-Programm (nur Standardbibliothek, kein venv, kein tkinter), das du auch im Terminal benutzen kannst. Es funktioniert
auf allen drei Systemen gleich.

---

## Schnellstart

| System | KASAII öffnen (WebUI im Browser) | Terminal |
|---|---|---|
| **Linux** | **AppImage** (siehe unten) oder `./kasaii.sh` | `./kasaii.sh install` |
| **macOS** | Doppelklick auf **`KASAII.command`** (beim ersten Mal: Rechtsklick → Öffnen) | `./kasaii.sh install` |
| **Windows** | **`KASAII-Setup-x64.exe`** aus der Release (im Test; siehe [docs/windows.md](docs/windows.md), auf Spanisch) oder Doppelklick auf **`kasaii.cmd`** | `kasaii.cmd install` |

Der Starter installiert die WebUI in `~/IA/webui`, erstellt das **KASAII-Symbol** auf dem Desktop und im Menü und öffnet
`http://127.0.0.1:9999`. Beim ersten Mal öffnet sich der **Einrichtungsassistent**:
1. Sprache;
2. ternäres Modell: installiert die Engine und lädt das Modell herunter, mit Fortschrittsbalken, Geschwindigkeit und Restzeit
   (oder «Ich habe schon ein Modell: die .gguf-Datei auswählen»);
3. Werkzeuge, die ohne Einrichtung funktionieren;
4. fertig.

Danach öffnest du es immer über das Symbol.

## Wie eine Sitzung abläuft (ohne Hintergrunddienste)

KASAII installiert nichts als Dienst: kein systemd, kein launchd, keine geplanten Aufgaben. Wenn du auf das Symbol klickst:

1. Ist KASAII schon offen, öffnet sich nur der Browser.
2. Sonst startet es die WebUI, und diese startet die **Engine** (falls installiert) und jeden **MCP-Server** in
   `~/IA/MCP/`, der einen Starter hat. Alle laufen als Prozesse von KASAII, mit ihren Protokollen in `~/IA/logs/`.
3. Nach **10 Minuten ohne Benutzung** schläft die Engine ein und gibt den RAM frei. Die nächste Frage weckt sie auf und
   der Chat zeigt «Die Engine wacht auf: Das Modell wird in den Speicher geladen… N s», danach «⏰ Engine in N s aufgewacht».
   Anfragen anderer Clients (Page Assist…) an die API zählen dank `--metrics` ebenfalls als Aktivität.
4. Nach **10 Minuten ohne offenen KASAII-Tab** wird alles beendet: Engine, MCP und WebUI.
5. **«⏻ Beenden»** (in der Kopfzeile oben) stoppt sofort alles.

Beide Zeiten lassen sich unter **🧠 → Sitzung** ändern (0 = nie). Was ein anderes Programm gestartet hat (ein alter Dienst,
ein von Hand gestarteter MCP), wird benutzt, aber nie gestoppt.

Wenn ein Programm, das zu KASAII gehört, noch von einer früheren Sitzung oder Version läuft (zum Beispiel eine Engine auf dem
Port 10000), schließt KASAII es vor dem Start. Andere Programme rührt es nicht an: Dann nennt die Meldung das Programm und seine PID.

### Voraussetzungen

- **Python 3.10 oder neuer** und ein Browser (die AppImage bringt ihr eigenes Python mit).
  - Debian/Ubuntu: `sudo apt install python3`.
  - macOS: Python von [python.org](https://www.python.org/downloads/macos/) oder `brew install python`.
    Das `python3` von Apple (Command Line Tools) ist 3.9 und reicht nicht.
  - Windows: [python.org](https://www.python.org/downloads/windows/) (wenn du es nicht hast, bietet `kasaii.cmd` an, es mit winget zu installieren).
- Mindestens 8 GB RAM (16 GB empfohlen) und etwa 10 GB freier Speicherplatz.
- x86-64-CPU mit AVX2 oder Apple Silicon / ARM64.

---

## Woher die Engine (llama.cpp) kommt

| Methode | Standard unter | Was sie tut |
|---|---|---|
| `source` | **Linux** | Kompiliert mit `-DGGML_NATIVE=ON`, was die schnellste Binärdatei ergibt. Installiert git, cmake und build-essential mit apt und fragt nach dem Passwort, mit `pkexec` aus der Oberfläche oder `sudo` aus dem Terminal. |
| `prebuilt` | **Windows, macOS, AppImage** | Lädt die offiziellen Binärdateien der neuesten Version von `ggml-org/llama.cpp` herunter (`win-cpu-x64/arm64`, `macos-arm64/x64`, `ubuntu-x64/arm64`). Braucht keinen Compiler. |

Du kannst das unter **🧠 Modelle und Engine → Installation der Engine** ändern oder mit `kasaii install --method prebuilt|source`.
Wenn unter Linux kompiliert werden muss, werden die Abhängigkeiten mit `pkexec` installiert, das in einem Systemfenster
nach dem Passwort fragt. Geht das nicht, sagt dir das Protokoll, welchen Befehl du im Terminal ausführen sollst.
Schlägt das Kompilieren fehl, installiert KASAII stattdessen die offiziellen Binärdateien.
Upstream unterstützt die Architektur `maple` bereits. Der Fork von DeepGrove ist weiterhin mit `source_repo: "deepgrove"` verfügbar.

**Macs mit Apple Silicon:** Mit `device: auto` laufen die TQ2_0-Varianten auf der GPU (Metal) und die TQ1_0-Varianten
auf der CPU, weil Metal TQ1_0 nicht beschleunigt.

---

## Modelle

- **Maple-Preview** ist das Standardmodell. Es gibt die Varianten `tq2` (empfohlen), `tq2_f16`, `tq1` und `tq1_f16`.
- **Ein anderes ternäres Modell:** Füge unter **🧠 Modelle und Engine → Ternäres Modell hinzufügen** die URL ein. Oder:
  ```bash
  kasaii model add https://huggingface.co/ORG/REPO/blob/main/model-TQ2_0.gguf --use
  kasaii model add hf://ORG/REPO/model-TQ2_0.gguf --alias mein-modell
  kasaii model add /pfad/zu/modell.gguf           # lokale Datei: wird registriert, nicht kopiert
  ```
  `/blob/`-Links von Hugging Face werden automatisch in Download-Links umgewandelt. Downloads lassen sich fortsetzen.
  Am Ende wird der **GGUF-Header analysiert** (Architektur und Tensortypen), und wenn das Modell
  keine TQ1_0/TQ2_0-Tensoren hat, wirst du vor der Registrierung gefragt. Für private oder zugangsbeschränkte Repositorys
  setze `HF_TOKEN`.
  - In mehrere Dateien aufgeteilte Modelle (`-00001-of-0000N.gguf`) werden noch nicht unterstützt.
  - Modelle im Format **BitNet I2_S** (bitnet.cpp) funktionieren nicht mit dem offiziellen llama.cpp, und die Analyse sagt das.
  - Das Modell muss eine Architektur benutzen, die dein llama.cpp kennt. Sonst startet der Server nicht und das
    Protokoll sagt, warum.
- **Ein Modell, das du schon heruntergeladen hast:** Im Assistenten oder im Store wählst du die `.gguf`-Datei im
  Dateidialog deines Systems aus. KASAII verschiebt sie in seinen Ordner (oder kopiert sie, wenn du das abwählst) und erkennt,
  ob es eines der Katalogmodelle ist.

```bash
kasaii model list                 # * = aktiv, ✅ = heruntergeladen
kasaii model use maple:tq1        # oder die id eines deiner Modelle
kasaii model info mein-modell     # Architektur und % ternärer Gewichte
kasaii model remove mein-modell
```

---

## Kommandozeile

`kasaii` steht für `./kasaii.sh` (Linux/macOS) oder `kasaii.cmd` (Windows).

```bash
kasaii                      # startet die WebUI und öffnet sie im Browser (= kasaii open)
kasaii install [-y] [--method auto|prebuilt|source] [--no-model] [--no-webui] [--no-shortcuts]
              [--update-engine] [--dry-run]
kasaii status
kasaii shutdown                        # KASAII beenden: Engine, MCP und WebUI
kasaii start | stop | restart          # Engine + WebUI, im Hintergrund (Protokolle in IA_DIR/logs/)
kasaii mcp list|start|stop [ordner]    # MCP-Server in IA_DIR/MCP
kasaii catalog list|refresh|install|uninstall [id]   # Katalog der MCP-Server
kasaii update [--check]                # neue KASAII-Version
kasaii services list|disable           # alte Hintergrunddienste, die auf IA_DIR zeigen
kasaii shortcuts install|remove [--no-desktop]
kasaii serve [-- --extra-flag]         # nur die Engine (mit zusätzlichen Argumenten für llama-server)
kasaii webui install|start|stop|restart|status|open|uninstall [--purge [--chats]]
kasaii chat                            # Chat im Terminal (llama-cli)
kasaii engine install|update|info
kasaii config [show|path|edit]
kasaii uninstall [--purge]
kasaii --ia-dir /anderer/ordner …
```

Jede Aufgabe (Installationen, Downloads, Kompilieren) wird außerdem in `~/IA/logs/tareas.log` protokolliert.

### Symbole

| System | Menü | Desktop |
|---|---|---|
| Linux | `~/.local/share/applications/kasaii.desktop` | `kasaii.desktop` (unter GNOME als vertrauenswürdig markiert) |
| macOS | `~/Applications/KASAII.app` (Symbol `.icns` mit `sips`/`iconutil` erzeugt) | Alias `KASAII` |
| Windows | Startmenü › `KASAII.lnk` (startet `pythonw`, ohne Fenster) | `KASAII.lnk` |

### Alte Dienste

Frühere Versionen dieses Programms und die MCP-Installer haben Dienste hinterlassen, die beim Anmelden von selbst starteten.
KASAII erkennt sie (jeden systemd-Benutzerdienst, LaunchAgent, jede geplante Aufgabe oder jeden *Autostart*-Starter, der
`~/IA` erwähnt) und listet sie in der oberen Leiste mit einem Knopf zum Deaktivieren auf:

- Die von früheren Versionen dieses Programms werden entfernt.
- Die anderen (zum Beispiel `mcp-office.service`) **werden nur deaktiviert**, und der Befehl zum Wiederaktivieren wird angezeigt.

Ein Dienst, der noch aktiv ist, schadet nicht: KASAII sieht, dass der Server schon antwortet, und benutzt ihn, ohne einen weiteren zu starten.

---

## Konfiguration

Alles wird in **`IA_DIR/kasaii_config.json`** gespeichert (standardmäßig `~/IA`, unter Windows `%USERPROFILE%\IA`).
Die Datei wird automatisch erstellt, lässt sich von Hand oder unter **🧠 Modelle und Engine → Server-Einstellungen** bearbeiten, und
Änderungen gelten nach dem Neustart des Servers.

| Schlüssel | Standard | |
|---|---|---|
| `active_model` | `maple` | oder die id eines deiner Modelle |
| `models.maple.variant` | `tq2` | `tq2`, `tq2_f16`, `tq1`, `tq1_f16` |
| `server.port` | `10000` | |
| `runtime.threads` | `null` | automatisch: die Hälfte der logischen Threads, höchstens 8 (4 bei einem i5-8350U) |
| `runtime.context_size` / `max_tokens` | `32768` / `8192` | |
| `runtime.device` | `auto` | `cpu` oder `gpu` |
| `sampling.temperature` | `0.6` | DeepGrove empfiehlt 1.0 |
| `engine.method` | `auto` | `prebuilt` oder `source` |
| `kasaii.github_repo` | `""` | `nutzer/repo` von KASAII auf GitHub (Updates und Katalog) |
| `kasaii.language` | `auto` | `auto`, `es`, `en`, `fr`, `it` oder `de` |

**Umgebungsvariablen** (sie haben Vorrang vor dem JSON): `KASAII_PORT`, `KASAII_THREADS`, `KASAII_CTX`,
`KASAII_MAXTOK`, `KASAII_VARIANT`, `KASAII_ACTIVE_MODEL`, `KASAII_TEMP`, `KASAII_TOP_P`, `KASAII_TOP_K`, `KASAII_MIN_P`,
`KASAII_DEVICE`, `KASAII_NGL`, `KASAII_REASONING_FORMAT`, `KASAII_HOST`, `KASAII_ALIAS`, außerdem `IA_DIR`,
`KASAII_ENGINE_DIR`, `HF_TOKEN`, `LLAMA_REF`, `LLAMA_TAG`, `ENGINE`, `JOBS`, `KASAII_REPO` und `KASAII_CATALOG_URL`.

> ⚠️ **Änderung gegenüber den alten Bash-Skripten:** Die Variablen haben jetzt das Präfix `KASAII_` (die älteren Namen mit
> `MAPLE_` werden weiterhin akzeptiert). `TEMP`, `HOST` oder `MODEL` gibt es schon mit anderer Bedeutung (unter Windows ist
> `TEMP` der temporäre Ordner). Unter Linux und macOS werden die alten Namen (`PORT`, `THREADS`, `VARIANT`…) noch akzeptiert,
> außer `HOST`, `MODEL`, `ALIAS` und `NP`.

---

## WebUI

Die Oberfläche ist lokal (nur `127.0.0.1`). Sie hat vier einklappbare Bereiche; öffnet man einen, schließen sich die anderen:

| Bereich | Inhalt |
|---|---|
| **🧠 Modelle und Engine** (oben) | Server (starten · neu starten · stoppen), aktives Modell, Engine, Modelltabelle (herunterladen · ★ verwenden · GGUF analysieren · löschen), **ternäres Modell per URL hinzufügen**, Server-Einstellungen, Installation der Engine, **MCP-Server**, **🧩 Katalog**, **Sitzung** (Leerlaufzeiten, Symbole, ⏻ Beenden) und alte Dienste |
| 🗂️ Unterhaltungen (links) | gespeicherter Verlauf |
| 📚 RAG (links) | die **eigene Oberfläche** jedes MCP-Servers, der eine mit `web_url` in seiner `mcp.json` anbietet (zum Beispiel DOC: hochladen, Fotos → PDF, Eingang, verarbeitet, suchen…), unverändert eingebettet |
| ⚙️ Einstellungen (rechts) | Temperatur und Kontext **pro Chat**, Design, Websuche, MCP, Sprache |

Die Kopfzeile des oberen Bereichs zeigt immer den Status der Engine, das aktive Modell und die laufende Aufgabe
(zum Beispiel «⏳ Herunterladen … 42 %»). Lange Aufgaben (Kompilieren, Herunterladen) laufen weiter, auch wenn du den Bereich schließt
oder die Seite neu lädst, und lassen sich abbrechen; ein abgebrochener Download wird beim nächsten Versuch fortgesetzt.
Verwaltungsaktionen werden nur von der Seite selbst angenommen: Sie tragen eine eigene Kopfzeile und der Ursprung wird geprüft,
sodass eine andere im Browser geöffnete Website sie nicht auslösen kann.

Funktionen des Chats:

- Antwort und Überlegung im **Streaming**; Knopf ■ zum Stoppen; gerendertes Markdown.
- Pro Nachricht: ✏️ bearbeiten und erneut senden · Frage kopieren · Antwort als Markdown kopieren · Antwort kopieren · Antwort + Überlegung kopieren.
- **Unterhaltungen** werden in `~/IA/webui/chats/` gespeichert (Spalte 🗂️ links) · **＋ Neuer Chat**.
- Bereich **Karte** (WebUI des MCP `maps`) · optionaler **Internetzugang** mit einstellbarer Suchmaschine.
- Ein Klick auf den Modellnamen in der Chatleiste öffnet **🧠 Modelle und Engine**.
- **Kontext** ½ / ×2 (4K…256K) oder eine beliebige Zahl · **helles/dunkles Design** · bearbeitbare `style.css`.
- Das Werkzeug **`get_datetime`** (in KASAII eingebaut, immer verfügbar) gibt dem Modell das heutige Datum und die
  Uhrzeit, wenn es sie braucht (für „heute“, „morgen“ oder um Daten der Werkzeuge zu vergleichen).
- **Werkzeuge bei Bedarf** (⚙️ → Werkzeuge, Standard): Das Modell sieht nur `list_tools`, `describe_tool` und
  `use_tool` und eine Zeile mit den aktiven Servern und fordert das Werkzeug an, das es braucht. Die Liste ändert sich
  nie, daher liest die Engine die Unterhaltung nicht neu, und kleine Modelle sind schneller und denken besser nach.
  „Immer alle“ ist der bisherige Modus.
- **Denken** (⚙️): Grenze für das Nachdenken pro Frage (je nach Modell · wenig · normal · ohne Grenze). Leichte Modelle
  bringen ihre eigene in ihrem Katalog-Steckbrief mit.

**Sie folgt der Engine von selbst:** URL der API und Modellname werden bei jeder Anfrage aus `kasaii_config.json` gelesen.
Wenn du den Port der Engine oder das aktive Modell (Maple oder ein anderes ternäres Modell) änderst, muss die WebUI nicht neu
eingerichtet werden.

### `~/IA/webui/webui.env`

Wird bei der Installation erstellt und bei einer Neuinstallation nie überschrieben (nur `app.py` wird aktualisiert):

```
IA_DIR=/home/dein_nutzer/IA
WEBUI_PORT=9999
# KASAII_URL=…     # nur auskommentieren, um einen ANDEREN Server statt der KASAII-Engine zu benutzen
# KASAII_MODEL=…
# WEBUI_ALLOWED_HOSTS=mein-computer.local
# WEBUI_DATA=     # anderer Ordner für chats/ und style.css
```

Der Port lässt sich auch unter **🧠 → Server-Einstellungen** ändern; er gilt nach dem Neustart der WebUI
(`kasaii webui restart`). Echte Umgebungsvariablen haben Vorrang.

### `style.css`

Sie liegt in `~/IA/webui/style.css`. Die Farben sind CSS-Variablen am Anfang (`:root` = dunkel,
`:root[data-theme=light]` = hell). Sie wird nie überschrieben und, wenn du sie löschst, neu erzeugt. Braucht eine neue
Version neues CSS, wird eine Kopie in `style.default.css` abgelegt.

### MCP-Server

Jeder Server liegt in `~/IA/MCP/<name>/mcp.json`:

```json
{"name": "office", "display_name": "Office", "description": "…", "url": "http://127.0.0.1:10010/mcp", "enabled": true, "icon": "📄"}
```

Unterstützt wird nur MCP über **HTTP** (streamable-http), nicht stdio. KASAII **startet die Server beim Öffnen** und
sucht dazu in jedem Ordner, in dieser Reihenfolge, nach:

1. `kasaii-launch.json` (optional): `{"command": ["…", "…"], "command_windows": […], "env": {"KEY": "wert"}}`
2. `start-*.sh` unter Linux/macOS oder `start-*.bat` unter Windows (etwa `start-mcp-office.sh`)
3. `.venv/bin/python src/server.py` (`.venv\Scripts\python.exe` unter Windows)

Der Starter kann nicht in `mcp.json` stehen, weil die Server sie beim Start mit dem gewählten Port neu schreiben.
KASAII wartet auf dieses Neuschreiben und liest den echten Port. Ein Server ohne Starter wird benutzt, wenn er antwortet (er erscheint als
«kein Starter» oder «extern»).

**Authentifizierung:** Wenn `mcp.json` `"auth": {"type": "bearer", "token_env": "MCP_OFFICE_TOKEN"}` enthält, sendet die WebUI
das Token. Sie nimmt es aus der Umgebung oder, falls dort nicht vorhanden, aus den `.env`-Dateien im Server-Ordner (`mcp-office.env`).

**Falsche Parameter:** Ruft das Modell ein Werkzeug mit ungültigen Parametern auf (kaputtes JSON, fehlender Parameter,
falscher Typ), wird das Werkzeug nicht ausgeführt: Das Modell erhält einen Hinweis mit einem Verwendungsbeispiel und darf es noch einmal versuchen.

### Eigene Oberflächen der MCP-Server

Die WebUI kopiert keine Oberfläche eines Servers: Wenn seine `mcp.json` `web_url` enthält (nur Adressen auf diesem
Computer), wird sie im linken Bereich (**📚 RAG**) eingebettet, ein Tab pro Server. Ist der Server gestoppt, bietet sie
«▶ Starten» an. So erscheint alles, was sich in einem Server ändert (zum Beispiel eine neue Funktion von DOC), ohne KASAII
zu aktualisieren. Die Karte ist die Ausnahme: Sie hat ihren eigenen Bereich neben dem Chat.

Optionales Protokoll mit der eingebetteten Seite: KASAII öffnet sie mit `?embed=kasaii&theme=dark|light` und schickt ihr
`{type:'kasaii:theme'}`, wenn sich das Design ändert. Die Seite kann `{type:'kasaii:add-to-chat', cite, text}` schicken, um
einen Ausschnitt als Kontext in den Chat zu übernehmen. Die Details stehen im [Vertrag für MCP-Server](docs/contrato-mcp.md) (Spanisch).

### Katalog der MCP-Server

**🧠 Modelle und Engine → 🧩 Katalog** listet die Server auf, die du mit einem Klick installieren kannst, wie Plugins.
Der Katalog ist die `catalog.json` im Branch `main` des KASAII-Repositorys: Wird dort ein Server hinzugefügt, erscheint er
in jedem installierten KASAII (sie prüfen alle 6 Stunden oder wenn du auf «↻ Nach Updates suchen» klickst), markiert als
**NEU**. Ohne Verbindung wird die letzte Kopie benutzt.

- **Installieren:** lädt den Code des Servers in der vom Katalog festgelegten Version herunter, führt seinen eigenen Installer aus
  und legt ihn in `IA_DIR/MCP/<ordner>` ab. KASAII startet ihn von selbst; kein Neustart nötig.
- **Aktualisieren:** erscheint, wenn der Katalog eine andere Version als die installierte festlegt. Stoppt den Server,
  führt seinen Installer erneut aus (der Daten und Einstellungen behält) und startet ihn.
- **Deinstallieren:** stoppt ihn und verschiebt seinen Ordner nach `MCP/.papelera/` (Papierkorb), ohne Daten zu löschen.
- **Ersteinrichtung:** Wenn der Server `setup_url` in seiner `mcp.json` anbietet (zum Beispiel, um eine Wikipedia auszuwählen und
  herunterzuladen), steht sein Tab im Bereich 📚 an erster Stelle mit ⚙, und die Tabelle zeigt «Einrichtung ausstehend».
  Entfernt der Server `setup_url`, wird wieder seine normale `web_url` angezeigt.

Ein Server, der bei geöffnetem KASAII von Hand nach `IA_DIR/MCP/` kopiert wird, wird ebenfalls erkannt und automatisch gestartet
(sobald sich sein Ordner nicht mehr ändert, etwa 30 s). Terminal: `kasaii catalog list|refresh|install|uninstall <id>`.
Das Format der Einträge ist in `docs/catalogo.md` (Spanisch) beschrieben.

### Vertrag für MCP-Server

[docs/contrato-mcp.md](docs/contrato-mcp.md) (Spanisch) ist der Leitfaden für alle, die einen MCP-Server für KASAII schreiben:
was er tun muss, damit KASAII ihn aus dem Store installieren, starten, überwachen und stoppen kann, ohne dass der Nutzer je
ein Terminal sieht. Er behandelt den Ordner und die `mcp.json`, die Starter und Installer für Linux, macOS und Windows,
die Sprachen, den Store-Eintrag `kasaii.json`, die Ersteinrichtung, Programme mit Administratorrechten, die
README-Dateien und die Lizenz GPL-3.0. Er endet mit einer Checkliste, um einen Server vor der Veröffentlichung zu testen.

### Store und Prüf-Agent

- **🧩 Store** (Knopf in der oberen Leiste): MCP-Server mit ihren Details (Screenshots, Werkzeuge, Voraussetzungen,
  Berechtigungen), eine Installationswarteschlange und die Modelle des Katalogs. Ein Klick auf einen Server öffnet zuerst sein
  Installationsfenster und danach, falls nötig, seine Einrichtung. Braucht ein Server ein Systemprogramm, sagt KASAII das und
  installiert es nur, wenn du «🔑 Installieren» drückst (das Systemfenster fragt nach dem Passwort). Details:
  [docs/catalogo.md](docs/catalogo.md) (Spanisch).
- **🥊 Prüf-Agent** (unter dem Nachrichtenfeld): Maple antwortet mit seinen Werkzeugen und ein zweites Modell aus einer anderen
  Familie (Nemotron 3.5 Lightning, ternäres MoE) sucht nach Fehlern, abwechselnd und in gegenüberliegenden Sprechblasen, bis es
  zustimmt. Das Prüfmodell wird bei der ersten Benutzung heruntergeladen; bei wenig RAM wechseln sich die beiden Modelle im
  Speicher ab. Details: [docs/agente-revisor.md](docs/agente-revisor.md) (Spanisch).

### Neue KASAII-Versionen

Einmal am Tag prüft KASAII die neueste Version seines Repositorys. Ist sie neuer, erscheint in der oberen Leiste der Knopf
**«⬆ Auf vX.Y.Z aktualisieren»** (sonst wird er nicht angezeigt). Ein Klick lädt die Version herunter, installiert das
neue Programm und die WebUI und startet die WebUI neu; die Seite lädt sich von selbst neu. Engine, Modelle, Chats und MCP-Server
bleiben unberührt. Terminal: `kasaii update [--check]`. Ein älteres KASAII überschreibt nie ein neueres.

Das Repository wird in `kasaii_config.json` → `"kasaii": {"github_repo": "nutzer/kasaii"}` festgelegt (oder mit der
Variablen `KASAII_REPO`). Um eine Version zu veröffentlichen: `__version__` in `kasaii/__init__.py` erhöhen, committen und
das Tag `vX.Y.Z` pushen; der Workflow `release.yml` erstellt die Version mit `kasaii-vX.Y.Z.zip` und der AppImage.

### Sprache

Die Oberfläche gibt es auf **Spanisch, Englisch, Französisch, Italienisch und Deutsch**. Standardmäßig folgt sie der Sprache
des Systems; jede andere Sprache (Schwedisch, Portugiesisch…) erhält Englisch. Ändern lässt sie sich unter
**⚙️ Einstellungen → Sprache** oder mit `"kasaii": {"language": "auto|es|en|fr|it|de"}` in `kasaii_config.json`; das gilt auch
für das Terminal. KASAII gibt die Sprache an die MCP-Server weiter (`KASAII_LANG` beim Installieren und Starten,
`Accept-Language` bei jedem Aufruf und `?lang=` in ihren Oberflächen). Ein Server, der noch kein Deutsch hat, antwortet auf Englisch.
Wie das funktioniert und wie man eine Sprache hinzufügt: [`docs/localizacion.md`](docs/localizacion.md) (Spanisch).

### Kontext und Websuche

- Der Kontextwert in der Seitenleiste kürzt die ältesten Nachrichten, damit Prompt + Antwort hineinpassen, und wird
  als `num_ctx` gesendet. Die tatsächliche Größe legt die Engine fest (`runtime.context_size`).
- Websuche: Im Feld «Suchmaschine» gibst du eines dieser drei Dinge ein:
  - `duckduckgo` (oder nichts): DuckDuckGo, **ohne URL oder Schlüssel**. Du musst nicht `https://duckduckgo.com` eingeben.
  - Die URL eines SearXNG, zum Beispiel `http://127.0.0.1:8080` (mit `json` in `search.formats` seiner `settings.yml`).
  - Eine Vorlage mit `{q}` (und optional `{n}`) für jede API, die JSON zurückgibt, zum Beispiel
    `https://host/api?q={q}&n={n}`.

  DuckDuckGo blockiert automatische Suchen manchmal eine Weile und verlangt den Nachweis, dass du kein Roboter bist. KASAII
  versucht dann seine «lite»-Version und, wenn auch diese blockiert ist, sagt das Werkzeug das, statt «Keine Ergebnisse» zu
  antworten. Passiert das oft, ist SearXNG auf deinem Computer die zuverlässigste Lösung.
  Das Modell entscheidet, wann es sucht (benötigt *Tool Calling*).

Interne API: `/api/meta` · `/api/mcp` · `/api/apps` · `/api/maps` · `POST /api/chat` (NDJSON, mit den Ereignissen `wake`/`wake_done`,
wenn die Engine aufwacht) · `GET|PUT|DELETE /api/chats/{id}` · `/style.css` · `/api/admin/*` (Verwaltung: Status,
Heartbeat, Modelle, Engine, MCP, Katalog, Updates, Sitzung, Beenden)

> Die Verwaltung braucht ein installiertes KASAII (`IA_DIR/app/kasaii`, wird automatisch kopiert). Wenn du nur
> `webui/app.py` startest, funktioniert der Chat und der obere Bereich erklärt, wie man die Verwaltung installiert.

---

## Marke

Die Identität ist das Konzept A, „Der Schnitt“: Ein Ronin mit *Kasa*-Hut (der auch wie ein Dach aussieht, das Haus — spanisch *casa*)
zerteilt die Türme eines Rechenzentrums. In der WebUI:

- **Tab-Symbol**: der Ronin mit dem zinnoberroten Schnitt. Eingebettet in `app.py` und ausgeliefert unter
  `/favicon.svg`, `/favicon.ico` und `/apple-touch-icon.png`.
- **Logo** in der Chatleiste und die **vollständige Illustration** auf dem Startbildschirm. Beide folgen dem hellen oder dunklen
  Design. Ihre Farben sind die Klassen `.k-*`, anpassbar in `style.css`.
- Der Ordner `brand/` enthält die Originale: `favicon.svg`, `favicon.ico`, PNGs mit 180 und 512 px (letzteres ist auch das
  Symbol der AppImage) und `hero-el-corte.svg`.

Palette: 墨 Tusche `#141416` · 和紙 Papier `#F1EBDD` · 朱 Zinnoberrot `#C4322A` · 藍 Indigo `#1F3A5F` · 鋼 Stahl `#7A8794`.

---

## Aufbau

```
kasaii/                          (was du verteilst = GitHub-Repository)
├── kasaii.sh                    Starter für Linux/macOS
├── KASAII.command               Doppelklick unter macOS
├── kasaii.cmd                   Starter für Windows
├── catalog.json                 Katalog der MCP-Server (KASAII liest ihn aus dem Branch main)
├── .github/workflows/release.yml   Version mit kasaii-vX.Y.Z.zip und AppImage, wenn ein Tag gepusht wird
├── docs/localizacion.md         wie die Übersetzung funktioniert
├── docs/catalogo.md             Format der Katalogeinträge
├── tools/build-appimage.sh      baut die AppImage
├── webui/                       die WebUI (wird nach ~/IA/webui kopiert)
│   ├── app.py
│   ├── style.css
│   └── i18n/en.json fr.json it.json de.json   Übersetzungen der WebUI
├── tools/i18n_check.py          Übersetzungen prüfen
└── kasaii/                      das Programm (Python, nur Standardbibliothek)
    ├── cli.py                   Kommandozeile
    ├── webapi.py                Verwaltungs-API der WebUI (/api/admin/*)
    ├── config.py                Pfade, JSON und Umgebungsvariablen
    ├── engine.py                llama.cpp: offizielle Binärdateien oder Kompilieren
    ├── models.py  gguf.py       Modellliste, Downloads per URL und GGUF-Analyse
    ├── download.py              fortsetzbare Downloads (urllib, mit curl als Ausweg)
    ├── server.py  webui.py      Starten/Stoppen von Engine und WebUI
    ├── session.py               Sitzung: Start, Leerlauf, Aufwachen und Beenden
    ├── mcpctl.py                MCP-Server: finden, starten und stoppen
    ├── catalog.py               Katalog: MCP-Server installieren, aktualisieren und deinstallieren
    ├── store.py  srvdownloads.py   Store, Assistent und große Downloads der Server
    ├── updates.py  versioning.py   Hinweis auf und Installation von neuen KASAII-Versionen
    ├── shortcuts.py             Symbole auf dem Desktop und im Menü
    ├── legacy.py                alte Dienste erkennen und deaktivieren
    ├── service.py               stabile Kopie des Programms, Startbefehl und übrig gebliebene Prozesse
    ├── assets/                  Symbole (von den Verknüpfungen benutzt)
    ├── installer.py             alles installieren / deinstallieren
    ├── i18n.py                  Sprache und Übersetzung (_())
    ├── i18n/en.json fr.json it.json de.json   Übersetzungen des Programms
    └── default_config.json

~/IA/                            (Daten; außerhalb davon nur die Symbole auf dem Desktop und im Menü)
├── kasaii_config.json
├── engine/<version>/            offizielle Binärdateien  ┐ das eine oder das andere
├── llama.cpp/build/bin/         kompiliert               ┘
├── Modelos/maple/*.gguf   Modelos/<id>/*.gguf
├── webui/                       app.py · style.css · webui.env · chats/
├── MCP/<name>/mcp.json          MCP-Server (aus dem Katalog oder von Hand)
├── MCP/.papelera/               deinstallierte Server (mit ihren Daten)
├── app/                         stabile Kopie des Programms (von den Symbolen benutzt)
└── logs/{server,webui,mcp-*,tareas}.log   run/*.pid   engine-commit.txt
```

### Von früheren Versionen

- `~/IA/llama.cpp`, `~/IA/Modelos/maple` und die Einstellungen in `~/IA/scripts/maple_config.json` werden wiederverwendet
  und automatisch übernommen. Es muss nichts neu heruntergeladen werden.
- Der alte Systemdienst `maple-server.service` wird erkannt, und «Maple installieren» bietet an, ihn zu entfernen
  (fragt nach dem Passwort). Benutzerdienste früherer Versionen werden beim Öffnen von KASAII automatisch entfernt.
- **Mit `install.sh`/`install.ps1` installierte WebUI:** `chats/`, `style.css` und `webui.env` bleiben erhalten, und `app.py`
  wird aktualisiert. In `webui.env` werden `KASAII_URL`/`KASAII_MODEL` auskommentiert, wenn sie die Standardwerte hatten,
  damit sie der Engine folgen. Ihr Dienst (`maple-webui` / `com.maple.webui` / `Maple WebUI.lnk`) wird entfernt. Der Ordner
  `~/IA/webui/venv` wird nicht mehr benutzt und du kannst ihn löschen.
- **Variable `KASAII_MODEL`:** Für die WebUI ist sie weiterhin der Modellname in der API. Um das Modell der Engine über eine
  Umgebungsvariable zu wählen, benutze jetzt `KASAII_ACTIVE_MODEL`.

---

## AppImage (Linux)

`tools/build-appimage.sh` baut `dist/KASAII-<version>-x86_64.AppImage`, mit eigenem Python, auf jedem Debian/Ubuntu
x86_64 ohne root. GitHub baut sie automatisch, wenn ein Tag `vX.Y.Z` gepusht wird (`release.yml`). Schritt für Schritt (auf Spanisch):
[docs/appimage.md](docs/appimage.md).

- **Erster Start:** installiert ihr Python und das Programm in `~/IA/app/runtime`, schreibt den Starter `~/IA/app/kasaii-launcher`,
  legt den Rest von `~/IA` und die Symbole im Menü und auf dem Desktop an und öffnet den Browser.
- **Danach:** Die Symbole benutzen `~/IA/app/kasaii-launcher`, einen einfachen Starter. Die `.AppImage` kann gelöscht oder verschoben werden.
- **Neue Version:** Das Öffnen einer neueren AppImage aktualisiert `~/IA/app/runtime`; eine ältere ändert nichts.
  Der Knopf «Aktualisieren» öffnet die Seite der Version.
- **Warum sie installiert, statt aus dem Image zu laufen:** Eine AppImage verschwindet, wenn ihr Starter endet, während
  WebUI, Engine und MCP-Server weiterlaufen.
- **Engine:** Es werden die offiziellen llama.cpp-Binärdateien benutzt, ohne zu kompilieren. Das Modell wird im Assistenten heruntergeladen.

---

## Hinweise

- Maple **überlegt immer**: Seine Vorlage hat keinen Schalter für *Thinking*. Mit `reasoning_format: "none"`
  bleibt die Überlegung als `<think>…</think>` im Text.
- Der erste Start dauert ein paar Sekunden, während das Modell in den RAM geladen wird. Der Status zeigt «Modell wird geladen…».
- Wenn `llama-server` unter Windows nicht startet, installiere das *Microsoft Visual C++ Redistributable (x64)*.
- Benutze unter Windows `http://127.0.0.1:9999` statt `localhost`.
