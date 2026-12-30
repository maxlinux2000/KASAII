[🇪🇸 Español](README.md) · [🇬🇧 English](README.en.md) · [🇫🇷 Français](README.fr.md) · **🇮🇹 Italiano** · [🇩🇪 Deutsch](README.de.md)

# KASAII: la tua IA in casa (Linux · macOS · Windows)

IA locale con modelli ternari (**Maple-Preview** di default) su llama.cpp, server MCP da installare da un catalogo, e tutto si gestisce da una WebUI.

> L'interfaccia è in spagnolo. Le etichette sono citate qui così come appaiono sullo schermo, con una traduzione la prima volta.

Un solo progetto, tre parti:

| Parte | Che cos'è | Dove si trova |
|---|---|---|
| **Motore** | llama.cpp + API compatibile con OpenAI | `~/IA/llama.cpp` o `~/IA/engine` |
| **Modelli** | **Maple-Preview** di default, più qualsiasi GGUF ternario (TQ1_0/TQ2_0) aggiunto tramite URL | `~/IA/Modelos` |
| **WebUI** | interfaccia web di chat con MCP, ricerca web e conversazioni salvate | `~/IA/webui` |

```
Chat nel browser:      http://127.0.0.1:9999
API per altri client (Page Assist, Open WebUI, Continue, Cursor…):
                       http://127.0.0.1:10000/v1   modello: maple-preview   chiave API: qualsiasi
```

**Tutto si gestisce dalla WebUI**, nel browser: la chat e, nel pannello superiore a scomparsa
**«🧠 Modelos y motor»** (Modelli e motore), i modelli, il motore e i parametri del server. Sotto c'è un programma
Python (solo libreria standard, niente venv né tkinter) che si usa anche dal terminale. Funziona allo stesso modo
sui tre sistemi.

---

## Avvio rapido

| Sistema | Aprire KASAII (WebUI nel browser) | Terminale |
|---|---|---|
| **Linux** | `./kasaii.sh` | `./kasaii.sh install` |
| **macOS** | doppio clic su **`KASAII.command`** (la prima volta: clic destro → Apri) | `./kasaii.sh install` |
| **Windows** | **`KASAII-Setup-x64.exe`** dalla release (in prova; vedi [docs/windows.md](docs/windows.md), in spagnolo) o doppio clic su **`kasaii.cmd`** | `kasaii.cmd install` |

Il lanciatore installa la WebUI in `~/IA/webui`, crea l'**icona di KASAII** sul desktop e nel menu, e apre
`http://127.0.0.1:9999`. La prima volta si apre l'**assistente dei primi passi**:
1. lingua;
2. modello ternario: installa il motore e scarica il modello, con barra di avanzamento, velocità e tempo rimanente;
3. strumenti che funzionano senza configurazione;
4. fine.

Da lì in poi, aprilo sempre dall'icona.

## Come funziona una sessione (senza servizi in background)

KASAII non lascia nulla installato come servizio: né systemd, né launchd, né attività pianificate. Quando premi l'icona:

1. Se KASAII è già aperto, si apre solo il browser.
2. Altrimenti si avvia la WebUI, che avvia il **motore** (se installato) e tutti i **server MCP** di
   `~/IA/MCP/` che hanno un lanciatore. Tutto resta come processi di KASAII, con i registri in `~/IA/logs/`.
3. Dopo **10 minuti di inattività** il motore si addormenta e libera la RAM. La domanda successiva lo risveglia e la chat
   mostra «El motor está despertando…» (il motore si sta svegliando: caricamento del modello in memoria… N s), poi «⏰ motor despierto en N s».
   Contano come attività anche le richieste di altri client (Page Assist…) all'API, grazie a `--metrics`.
4. Dopo **10 minuti senza nessuna scheda di KASAII aperta**, si spegne tutto: motore, MCP e WebUI.
5. **«⏻ Apagar»** (Spegni, nell'intestazione della barra superiore) ferma tutto subito.

I due tempi si cambiano in **🧠 → Sesión** (0 = mai). Ciò che è stato avviato da un altro programma (un vecchio
servizio, un MCP lanciato a mano) viene usato, ma mai fermato.

### Requisiti

- **Python 3.10 o successivo** e un browser.
  - Debian/Ubuntu: `sudo apt install python3`.
  - macOS: Python da [python.org](https://www.python.org/downloads/macos/) o `brew install python`.
    Il `python3` di Apple (Command Line Tools) è 3.9 e non va bene.
  - Windows: [python.org](https://www.python.org/downloads/windows/) (se manca, `kasaii.cmd` propone di installarlo con winget).
- Almeno 8 GB di RAM (16 GB consigliati) e circa 10 GB di spazio libero su disco.
- CPU x86-64 con AVX2, oppure Apple Silicon / ARM64.

---

## Come si ottiene il motore (llama.cpp)

| Metodo | Di default su | Cosa fa |
|---|---|---|
| `source` | **Linux** | Compila con `-DGGML_NATIVE=ON`, che dà il binario più veloce. Installa git, cmake e build-essential con apt, chiedendo la password con `pkexec` dall'interfaccia o con `sudo` dal terminale. |
| `prebuilt` | **Windows, macOS** | Scarica i binari ufficiali dell'ultima release di `ggml-org/llama.cpp` (`win-cpu-x64/arm64`, `macos-arm64/x64`, `ubuntu-x64/arm64`). Non serve un compilatore. |

Puoi cambiarlo in **🧠 Modelos y motor → Instalación del motor** o con `kasaii install --method prebuilt|source`.
Se su Linux bisogna compilare, le dipendenze si installano con `pkexec`, che chiede la password in una finestra del
sistema. Se non è possibile, il registro indica quale comando eseguire in un terminale.
La versione ufficiale supporta già l'architettura `maple`. Il fork di DeepGrove resta disponibile con `source_repo: "deepgrove"`.

**Mac con Apple Silicon:** con `device: auto` le varianti TQ2_0 girano sulla GPU (Metal) e le TQ1_0 sulla CPU,
perché Metal non accelera TQ1_0.

---

## Modelli

- **Maple-Preview** è il modello di default. Ha le varianti `tq2` (consigliata), `tq2_f16`, `tq1` e `tq1_f16`.
- **Un altro modello ternario:** in **🧠 Modelos y motor → Añadir modelo ternario**, incolla l'URL. Oppure:
  ```bash
  kasaii model add https://huggingface.co/ORG/REPO/blob/main/modello-TQ2_0.gguf --use
  kasaii model add hf://ORG/REPO/modello-TQ2_0.gguf --alias mio-modello
  kasaii model add /percorso/del/modello.gguf     # file locale: viene registrato, non copiato
  ```
  I link `/blob/` di Hugging Face diventano automaticamente link di download. Il download si può riprendere.
  Alla fine si **analizza l'intestazione GGUF** (architettura e tipi di tensori) e, se il modello non ha tensori
  TQ1_0/TQ2_0, viene chiesta conferma prima di registrarlo. Per repository privati o con licenza da accettare,
  imposta `HF_TOKEN`.
  - I modelli divisi in più file (`-00001-of-0000N.gguf`) non sono ancora supportati.
  - I modelli **BitNet I2_S** (bitnet.cpp) non funzionano con llama.cpp ufficiale, e l'analisi lo segnala.
  - Il modello deve usare un'architettura che il tuo llama.cpp conosce. Altrimenti il server non parte e il
    registro dice perché.

```bash
kasaii model list                 # * = attivo, ✅ = scaricato
kasaii model use maple:tq1        # o l'id di un tuo modello
kasaii model info mio-modello     # architettura e % di pesi ternari
kasaii model remove mio-modello
```

---

## Riga di comando

`kasaii` significa `./kasaii.sh` (Linux/macOS) o `kasaii.cmd` (Windows).

```bash
kasaii                      # avvia la WebUI e la apre nel browser (= kasaii open)
kasaii install [-y] [--method auto|prebuilt|source] [--no-model] [--no-webui] [--no-shortcuts]
              [--update-engine] [--dry-run]
kasaii status
kasaii shutdown                        # spegnere KASAII: motore, MCP e WebUI
kasaii start | stop | restart          # motore + WebUI, in background (registri in IA_DIR/logs/)
kasaii mcp list|start|stop [cartella]  # server MCP di IA_DIR/MCP
kasaii catalog list|refresh|install|uninstall [id]   # catalogo dei server MCP
kasaii update [--check]                # nuova versione di KASAII
kasaii services list|disable           # vecchi servizi in background che puntano a IA_DIR
kasaii shortcuts install|remove [--no-desktop]
kasaii serve [-- --opzione-extra]      # solo il motore (con argomenti extra per llama-server)
kasaii webui install|start|stop|restart|status|open|uninstall [--purge [--chats]]
kasaii chat                            # chat nel terminale (llama-cli)
kasaii engine install|update|info
kasaii config [show|path|edit]
kasaii uninstall [--purge]
kasaii --ia-dir /altra/cartella …
```

### Icone

| Sistema | Menu | Desktop |
|---|---|---|
| Linux | `~/.local/share/applications/kasaii.desktop` | `kasaii.desktop` (segnato come attendibile su GNOME) |
| macOS | `~/Applications/KASAII.app` (icona `.icns` generata con `sips`/`iconutil`) | alias `KASAII` |
| Windows | menu Start › `KASAII.lnk` (avvia `pythonw`, senza finestra) | `KASAII.lnk` |

### Vecchi servizi

Le versioni precedenti di questo programma e gli installer degli MCP lasciavano servizi che partivano da soli
all'accesso. KASAII li rileva (qualsiasi servizio utente systemd, LaunchAgent, attività pianificata o lanciatore
di *Esecuzione automatica* che menzioni `~/IA`) e li mostra nella barra superiore con un pulsante per disattivarli:

- Quelli delle versioni precedenti di questo programma vengono rimossi.
- Gli altri (per esempio `mcp-office.service`) vengono **solo disattivati**, e viene indicato il comando per riattivarli.

Un servizio ancora attivo non fa danni: KASAII vede che il server risponde già e lo usa senza avviarne un altro.

---

## Configurazione

Tutto si salva in **`IA_DIR/kasaii_config.json`** (di default `~/IA`, o `%USERPROFILE%\IA` su Windows).
Si crea da solo, si può modificare a mano o da **🧠 Modelos y motor → Parámetros del servidor**, e le modifiche si
applicano al riavvio del server.

| Chiave | Default | |
|---|---|---|
| `active_model` | `maple` | o l'id di un tuo modello |
| `models.maple.variant` | `tq2` | `tq2`, `tq2_f16`, `tq1`, `tq1_f16` |
| `server.port` | `10000` | |
| `runtime.threads` | `null` | automatico: metà dei thread logici, al massimo 8 (4 su un i5-8350U) |
| `runtime.context_size` / `max_tokens` | `32768` / `8192` | |
| `runtime.device` | `auto` | `cpu` o `gpu` |
| `sampling.temperature` | `0.6` | DeepGrove consiglia 1.0 |
| `engine.method` | `auto` | `prebuilt` o `source` |
| `kasaii.github_repo` | `""` | `utente/repository` di KASAII su GitHub (aggiornamenti e catalogo) |

**Variabili d'ambiente** (hanno la precedenza sul JSON): `KASAII_PORT`, `KASAII_THREADS`, `KASAII_CTX`,
`KASAII_MAXTOK`, `KASAII_VARIANT`, `KASAII_ACTIVE_MODEL`, `KASAII_TEMP`, `KASAII_TOP_P`, `KASAII_TOP_K`, `KASAII_MIN_P`,
`KASAII_DEVICE`, `KASAII_NGL`, `KASAII_REASONING_FORMAT`, `KASAII_HOST`, `KASAII_ALIAS`, oltre a `IA_DIR`,
`KASAII_ENGINE_DIR`, `HF_TOKEN`, `LLAMA_REF`, `LLAMA_TAG`, `ENGINE`, `JOBS`, `KASAII_REPO` e `KASAII_CATALOG_URL`.

> ⚠️ **Cambiamento rispetto ai vecchi script bash:** le variabili ora hanno il prefisso `KASAII_` (i vecchi nomi con `MAPLE_` sono ancora accettati). `TEMP`, `HOST`
> o `MODEL` esistono già con un altro significato (su Windows `TEMP` è la cartella temporanea). Su Linux e macOS i
> vecchi nomi (`PORT`, `THREADS`, `VARIANT`…) sono ancora accettati, tranne `HOST`, `MODEL`, `ALIAS` e `NP`.

---

## WebUI

L'interfaccia è locale (solo `127.0.0.1`). Ha quattro pannelli a scomparsa; aprendone uno si chiudono gli altri:

| Pannello | Contenuto |
|---|---|
| **🧠 Modelos y motor** (in alto) | server (avvia · riavvia · ferma), modello attivo, motore, tabella dei modelli (scarica · ★ usa · analizza GGUF · elimina), **aggiungi modello ternario tramite URL**, parametri del server, installazione del motore, **server MCP**, **🧩 catalogo**, **sessione** (tempi di inattività, icone, ⏻ spegni) e vecchi servizi |
| 🗂️ Conversazioni (a sinistra) | cronologia salvata |
| 📚 RAG (a sinistra) | l'**interfaccia propria** di ogni server MCP che la annuncia con `web_url` nel suo `mcp.json` (oggi il RAG: caricamento, foto → PDF, posta in arrivo, elaborati, ricerca…), incorporata così com'è |
| ⚙️ Impostazioni (a destra) | temperatura e contesto **di ogni chat**, tema, ricerca web, MCP |

L'intestazione del pannello superiore mostra sempre lo stato del motore, il modello attivo e l'attività in corso
(per esempio «⏳ Descargar … 42 %»). Le attività lunghe (compilare, scaricare) continuano anche se chiudi il
pannello o ricarichi la pagina, e si possono annullare; un download annullato riprende quando lo riprovi.
Le azioni di gestione si accettano solo dalla pagina stessa: portano un'intestazione propria e si controlla
l'origine, quindi un altro sito aperto nel browser non può lanciarle.

Funzioni della chat:

- Risposta e ragionamento **in streaming**; pulsante ■ per fermare; markdown visualizzato.
- Per messaggio: ✏️ modifica e reinvia · copia domanda · copia risposta in Markdown · copia risposta · copia risposta + ragionamento.
- **Conversazioni** salvate in `~/IA/webui/chats/` (colonna 🗂️ a sinistra) · **＋ Nuevo chat** (nuova chat).
- Pannello **mappa** (WebUI dell'MCP `maps`) · **accesso a internet** opzionale con motore di ricerca configurabile.
- Premendo il nome del modello nella barra della chat si apre **🧠 Modelos y motor**.
- **Contesto** ½ / ×2 (4K…256K) o numero libero · **tema chiaro/scuro** · `style.css` modificabile.
- Lo strumento **`get_datetime`** (integrato in KASAII, sempre disponibile) dà al modello data e ora quando gli servono
  (per «oggi», «domani» o per confrontare le date degli strumenti).
- **Strumenti su richiesta** (⚙️ → Strumenti, predefinito): il modello vede solo `list_tools`, `describe_tool` e
  `use_tool` e una riga con i server attivi; chiede lo strumento che gli serve. L'elenco non cambia mai, quindi il
  motore non rilegge la conversazione, e i modelli piccoli sono più veloci e ragionano meglio. «Tutti sempre» è la
  modalità di prima.
- **Ragionamento** (⚙️): limite di ragionamento per domanda (in base al modello · poco · normale · senza limite). I
  modelli leggeri portano il proprio nella loro scheda del catalogo.

**Segue il motore da sola:** l'URL dell'API e il nome del modello si leggono da `kasaii_config.json` a ogni
richiesta. Se cambi la porta del motore o il modello attivo (Maple o un altro ternario), la WebUI non ha bisogno di
essere riconfigurata.

### `~/IA/webui/webui.env`

Si crea all'installazione e non viene sovrascritto reinstallando (si aggiorna solo `app.py`):

```
IA_DIR=/home/tuo_utente/IA
WEBUI_PORT=9999
# KASAII_URL=…     # togli il commento solo per usare UN ALTRO server al posto del motore di KASAII
# KASAII_MODEL=…
# WEBUI_ALLOWED_HOSTS=mio-computer.local
# WEBUI_DATA=     # un'altra cartella per chats/ e style.css
```

La porta si cambia anche in **🧠 → Parámetros del servidor**; si applica al riavvio della WebUI
(`kasaii webui restart`). Le vere variabili d'ambiente hanno la precedenza.

### `style.css`

Si trova in `~/IA/webui/style.css`. I colori sono variabili CSS all'inizio (`:root` = scuro,
`:root[data-theme=light]` = chiaro). Non viene mai sovrascritto e, se lo cancelli, si rigenera. Se una nuova
versione ha bisogno di CSS nuovo, ne lascia una copia in `style.default.css`.

### Server MCP

Ogni server vive in `~/IA/MCP/<nome>/mcp.json`:

```json
{"name": "office", "display_name": "Office", "description": "…", "url": "http://127.0.0.1:10010/mcp", "enabled": true, "icon": "📄"}
```

È supportato solo MCP su **HTTP** (streamable-http), non stdio. KASAII **avvia i server quando si apre** cercando,
in ogni cartella e in quest'ordine:

1. `kasaii-launch.json` (opzionale): `{"command": ["…", "…"], "command_windows": […], "env": {"CHIAVE": "valore"}}`
2. `start-*.sh` su Linux/macOS o `start-*.bat` su Windows (come `start-mcp-office.sh`)
3. `.venv/bin/python src/server.py` (`.venv\Scripts\python.exe` su Windows)

Il lanciatore non può stare in `mcp.json`, perché i server lo riscrivono all'avvio con la porta che scelgono.
KASAII aspetta la riscrittura e legge la porta reale. Un server senza lanciatore si usa se risponde (appare come
«sin lanzador» o «externo»).

**Autenticazione:** se `mcp.json` dice `"auth": {"type": "bearer", "token_env": "MCP_OFFICE_TOKEN"}`, la WebUI
invia il token. Lo prende dall'ambiente o, se manca, dai file `.env` della cartella del server (`mcp-office.env`).

### Interfacce proprie dei server MCP

La WebUI non copia l'interfaccia di nessun server: se il suo `mcp.json` ha `web_url` (solo indirizzi di questo
computer), la incorpora nel pannello di sinistra (**📚 RAG**), con una scheda per server. Se il server è fermo,
propone «▶ Arrancar» (Avvia). Così ciò che cambia in un server (per esempio una nuova funzione del RAG) si vede
senza aggiornare KASAII. La mappa è l'eccezione: ha il suo pannello accanto alla chat.

Protocollo opzionale con la pagina incorporata: KASAII la apre con `?embed=kasaii&theme=dark|light` e le invia
`{type:'kasaii:theme'}` al cambio di tema. La pagina può inviare `{type:'kasaii:add-to-chat', cite, text}` per
aggiungere un frammento come contesto della chat. I dettagli sono nel [Contratto per i server MCP](docs/contrato-mcp.md).

### Catalogo dei server MCP

**🧠 Modelos y motor → 🧩 Catálogo** elenca i server da installare con un clic, come plugin.
Il catalogo è il `catalog.json` del ramo `main` del repository di KASAII: quando vi si aggiunge un server, compare in
tutti i KASAII installati (controllano ogni 6 ore, o quando premi «↻ Comprobar novedades»), segnato come
**NUEVO** (nuovo). Senza connessione si usa l'ultima copia.

- **Instalar** (installa): scarica il codice del server nella versione fissata dal catalogo, esegue il suo installer
  e lo mette in `IA_DIR/MCP/<cartella>`. KASAII lo avvia da solo; non serve riavviare.
- **Actualizar** (aggiorna): appare quando il catalogo fissa una versione diversa da quella installata. Ferma il server,
  riesegue il suo installer (che conserva dati e configurazione) e lo riavvia.
- **Desinstalar** (disinstalla): lo ferma e sposta la sua cartella in `MCP/.papelera/` (cestino), senza cancellare dati.
- **Configurazione iniziale:** se il server annuncia `setup_url` nel suo `mcp.json` (per esempio per scegliere e
  scaricare una Wikipedia), la sua scheda appare per prima nel pannello 📚 con ⚙, e la tabella dice
  «pendiente de configurar» (da configurare). Quando il server toglie `setup_url`, torna a vedersi il suo `web_url` normale.

Anche un server copiato a mano in `IA_DIR/MCP/` mentre KASAII è aperto viene rilevato e avviato da solo
(appena la sua cartella smette di cambiare, circa 30 s). Terminale: `kasaii catalog list|refresh|install|uninstall <id>`.
Il formato delle voci è descritto in `docs/catalogo.md` (in spagnolo).

### Contratto per i server MCP

[docs/contrato-mcp.md](docs/contrato-mcp.md) (in spagnolo) è la guida per chi scrive un server MCP per KASAII:
cosa deve rispettare perché KASAII possa installarlo dal negozio, avviarlo, controllarlo e fermarlo senza che
l'utente veda mai un terminale. Copre la cartella e `mcp.json`, i lanciatori e gli installatori per Linux, macOS e
Windows, le quattro lingue, la scheda `kasaii.json` del negozio, la configurazione iniziale, i programmi che
richiedono permessi di amministratore, i README in quattro lingue e la licenza GPL-3.0. Termina con un elenco per
verificare un server prima di pubblicarlo.

### Negozio e agente revisore

- **🧩 Negozio** (pulsante nella barra superiore): server MCP con la loro scheda (schermate, strumenti, requisiti,
  permessi), coda di installazione e modelli del catalogo. La prima volta che KASAII funziona, un riquadro propone
  gli strumenti consigliati. Se un server ha bisogno di un programma di sistema, KASAII lo segnala e lo installa solo
  quando premi «🔑 Installa» (la finestra di sistema chiede la password). Dettagli: [docs/catalogo.md](docs/catalogo.md) (in spagnolo).
- **🥊 Agente revisore** (sotto la casella del messaggio): Maple risponde con i suoi strumenti e un secondo modello di
  un'altra famiglia (Nemotron 3.5 Lightning, MoE ternario) cerca gli errori, a turni e in fumetti opposti, finché
  approva. Il modello del revisore si scarica al primo uso; con poca RAM i due modelli si alternano in memoria.
  Dettagli: [docs/agente-revisor.md](docs/agente-revisor.md) (in spagnolo).

### Nuove versioni di KASAII

Una volta al giorno KASAII controlla l'ultima release del suo repository. Se è più nuova, nella barra superiore
appare il pulsante **«⬆ Actualizar a vX.Y.Z»** (altrimenti non si vede). Premendolo scarica la release, installa il
nuovo programma e la nuova WebUI e riavvia la WebUI; la pagina si ricarica da sola. Motore, modelli, chat e server MCP
non vengono toccati. Terminale: `kasaii update [--check]`. Un KASAII più vecchio non sovrascrive mai uno più nuovo.

Il repository si configura in `kasaii_config.json` → `"kasaii": {"github_repo": "utente/kasaii"}` (o con la variabile
`KASAII_REPO`). Per pubblicare una versione: aumenta `__version__` in `kasaii/__init__.py`, fai commit e pubblica il
tag `vX.Y.Z`; il workflow `release.yml` crea la release con `kasaii-vX.Y.Z.zip`.

### Lingua

L'interfaccia è disponibile in **spagnolo, inglese, francese, italiano e tedesco**. Di default segue la lingua del sistema;
qualsiasi altra lingua (svedese, portoghese…) dà l'inglese. Si cambia in **⚙️ Configuración → Idioma** (Impostazioni →
Lingua) o con `"kasaii": {"language": "auto|es|en|fr|it|de"}` in `kasaii_config.json`, e vale anche per il terminale.
KASAII passa la lingua ai server MCP (`KASAII_LANG` quando li installa e li avvia, `Accept-Language` a ogni chiamata
e `?lang=` nelle loro interfacce). Come funziona e come aggiungere una lingua: [`docs/localizacion.md`](docs/localizacion.md) (in spagnolo).

### Contesto e ricerca web

- Il valore di contesto della barra laterale taglia i messaggi più vecchi perché prompt + risposta ci stiano, e viene
  inviato come `num_ctx`. La dimensione reale la fissa il motore (`runtime.context_size`).
- Ricerca web: nel campo «Motore» si scrive una di queste tre cose:
  - `duckduckgo` (o niente): DuckDuckGo, **senza URL né chiave**. Non serve scrivere `https://duckduckgo.com`.
  - L'URL di un SearXNG, per esempio `http://127.0.0.1:8080` (con `json` in `search.formats` del suo `settings.yml`).
  - Un modello con `{q}` (e facoltativamente `{n}`) per qualsiasi API che restituisca JSON, per esempio
    `https://host/api?q={q}&n={n}`.

  DuckDuckGo a volte blocca per un po' le ricerche automatiche e chiede di dimostrare che non sei un robot. KASAII
  prova allora la sua versione «lite» e, se è bloccata anche quella, lo strumento lo dice invece di rispondere «Nessun
  risultato». Se succede spesso, SearXNG sul tuo computer è l'opzione più stabile.
  Il modello decide quando cercare (richiede il *tool calling*).

API interna: `/api/meta` · `/api/mcp` · `/api/apps` · `/api/maps` · `POST /api/chat` (NDJSON, con eventi `wake`/`wake_done`
quando il motore si sveglia) · `GET|PUT|DELETE /api/chats/{id}` · `/style.css` · `/api/admin/*` (gestione: stato,
heartbeat, modelli, motore, MCP, catalogo, aggiornamenti, sessione, spegnimento)

> La gestione richiede KASAII installato (`IA_DIR/app/kasaii`, copiato automaticamente). Se esegui solo
> `webui/app.py`, la chat funziona e il pannello superiore spiega come installare la gestione.

---

## Marchio

L'identità è il concetto A, «Il taglio»: un rōnin con il cappello *kasa* (che sembra anche un tetto, la casa)
taglia in due le torri di un data center. Nella WebUI:

- **Icona della scheda**: il rōnin con il fendente vermiglio. È incorporata in `app.py` e servita su
  `/favicon.svg`, `/favicon.ico` e `/apple-touch-icon.png`.
- **Logo** nella barra della chat e **illustrazione completa** nella schermata iniziale. Entrambi seguono il tema
  chiaro o scuro. I loro colori sono le classi `.k-*`, regolabili da `style.css`.
- La cartella `brand/` contiene gli originali: `favicon.svg`, `favicon.ico`, PNG da 180 e 512 px (quest'ultimo
  sarà l'icona del futuro AppImage) e `hero-el-corte.svg`.

Palette: 墨 inchiostro `#141416` · 和紙 carta `#F1EBDD` · 朱 vermiglio `#C4322A` · 藍 indaco `#1F3A5F` · 鋼 acciaio `#7A8794`.

---

## Struttura

```
kasaii/                          (ciò che distribuisci = repository GitHub)
├── kasaii.sh                    lanciatore Linux/macOS
├── KASAII.command               doppio clic su macOS
├── kasaii.cmd                   lanciatore Windows
├── catalog.json                 catalogo dei server MCP (KASAII lo legge dal ramo main)
├── .github/workflows/release.yml   release con kasaii-vX.Y.Z.zip alla pubblicazione di un tag
├── docs/localizacion.md         come funziona la traduzione
├── docs/catalogo.md             formato delle voci del catalogo
├── webui/                       la WebUI (copiata in ~/IA/webui)
│   ├── app.py
│   ├── style.css
│   └── i18n/en.json fr.json it.json de.json   traduzioni della WebUI
├── tools/i18n_check.py          controlla le traduzioni
└── kasaii/                    il programma (Python, solo libreria standard)
    ├── cli.py                   riga di comando
    ├── webapi.py                API di gestione usata dalla WebUI (/api/admin/*)
    ├── config.py                percorsi, JSON e variabili d'ambiente
    ├── engine.py                llama.cpp: binari ufficiali o compilazione
    ├── models.py  gguf.py       elenco modelli, download tramite URL e analisi GGUF
    ├── download.py              download riprendibili (urllib, con curl di riserva)
    ├── server.py  webui.py      avvio/arresto del motore e della WebUI
    ├── session.py               sessione: avvio, inattività, risveglio e spegnimento
    ├── mcpctl.py                server MCP: scoprire, avviare e fermare
    ├── catalog.py               catalogo: installare, aggiornare e disinstallare server MCP
    ├── updates.py  versioning.py   avviso e installazione delle nuove versioni di KASAII
    ├── shortcuts.py             icone del desktop e del menu
    ├── legacy.py                rilevare e disattivare i vecchi servizi
    ├── service.py               copia stabile del programma e comando di avvio
    ├── assets/                  icone (usate dai collegamenti)
    ├── installer.py             installare tutto / disinstallare
    ├── i18n.py                  lingua e traduzione (_())
    ├── i18n/en.json fr.json it.json de.json   traduzioni del programma
    └── default_config.json

~/IA/                            (dati; fuori da qui solo le icone del desktop e del menu)
├── kasaii_config.json
├── engine/<versione>/           binari ufficiali        ┐ l'uno o l'altro
├── llama.cpp/build/bin/         compilazione            ┘
├── Modelos/maple/*.gguf   Modelos/<id>/*.gguf
├── webui/                       app.py · style.css · webui.env · chats/
├── MCP/<nome>/mcp.json          server MCP (dal catalogo o a mano)
├── MCP/.papelera/               server disinstallati (con i loro dati)
├── app/                         copia stabile del programma (la usano le icone)
└── logs/{server,webui,mcp-*}.log   run/*.pid   engine-commit.txt
```

### Se vieni dalle versioni precedenti

- Si riutilizzano `~/IA/llama.cpp`, `~/IA/Modelos/maple` e le impostazioni di `~/IA/scripts/maple_config.json`,
  che migrano da sole. Non bisogna riscaricare nulla.
- Il vecchio servizio di sistema `maple-server.service` viene rilevato, e «Instalar Maple» propone di rimuoverlo
  (chiede la password). I servizi utente delle versioni precedenti si rimuovono da soli all'apertura di KASAII.
- **WebUI installata con `install.sh`/`install.ps1`:** si conservano `chats/`, `style.css` e `webui.env`, e si
  aggiorna `app.py`. In `webui.env` si commentano `KASAII_URL`/`KASAII_MODEL` se avevano i valori di default,
  perché seguano il motore. Il suo servizio (`maple-webui` / `com.maple.webui` / `Maple WebUI.lnk`) viene rimosso.
  La cartella `~/IA/webui/venv` non si usa più e puoi cancellarla.
- **Variabile `KASAII_MODEL`:** per la WebUI resta il nome del modello nell'API. Per scegliere il modello del motore
  tramite variabile d'ambiente ora si usa `KASAII_ACTIVE_MODEL`.

---

## AppImage (Linux)

`tools/build-appimage.sh` costruisce `dist/KASAII-<versione>-x86_64.AppImage`, con il suo Python, su qualsiasi
Debian/Ubuntu x86_64 e senza root. `.github/workflows/packages.yml` usa lo stesso script. Passo per passo (in
spagnolo): [docs/appimage.md](docs/appimage.md).

- **Primo avvio:** installa il suo Python e il programma in `~/IA/app/runtime`, crea il lanciatore
  `~/IA/app/kasaii-launcher`, il resto di `~/IA` e le icone del menu e del desktop, e apre il browser.
- **Dopo:** le icone usano `~/IA/app/kasaii-launcher`, un semplice lanciatore. Il `.AppImage` si può cancellare o spostare.
- **Nuova versione:** aprire un AppImage più recente aggiorna `~/IA/app/runtime`; uno più vecchio non tocca nulla.
  Il pulsante «Actualizar» apre la pagina della release.
- **Perché si installa:** un AppImage scompare quando il suo lanciatore termina, mentre la WebUI, il motore e i
  server MCP restano in funzione.
- **Motore:** senza compilatore (git, cmake, c++), si usano i binari ufficiali di llama.cpp invece di compilarlo.
  Il modello si scarica al primo avvio.

---

## Note

- Maple **ragiona sempre**: il suo template non ha un interruttore di *thinking*. Con `reasoning_format: "none"`
  il ragionamento resta nel testo come `<think>…</think>`.
- Il primo avvio richiede qualche secondo mentre il modello si carica in RAM. Lo stato mostra «cargando el modelo…» (caricamento del modello).
- Su Windows, se `llama-server` non parte, installa il *Microsoft Visual C++ Redistributable (x64)*.
- Su Windows usa `http://127.0.0.1:9999` invece di `localhost`.
