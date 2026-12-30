[🇪🇸 Español](README.md) · [🇬🇧 English](README.en.md) · **🇫🇷 Français** · [🇮🇹 Italiano](README.it.md) · [🇩🇪 Deutsch](README.de.md)

# KASAII : votre IA à la maison (Linux · macOS · Windows)

IA locale avec des modèles ternaires (**Maple-Preview** par défaut) sur llama.cpp, des serveurs MCP à installer depuis un catalogue, et tout se gère depuis une WebUI.

> L'interface est en espagnol. Les libellés sont cités ici tels qu'ils apparaissent à l'écran, avec une traduction la première fois.

Un seul projet, trois éléments :

| Élément | Ce que c'est | Où il se trouve |
|---|---|---|
| **Moteur** | llama.cpp + API compatible OpenAI | `~/IA/llama.cpp` ou `~/IA/engine` |
| **Modèles** | **Maple-Preview** par défaut, plus tout GGUF ternaire (TQ1_0/TQ2_0) ajouté par URL | `~/IA/Modelos` |
| **WebUI** | interface web de chat avec MCP, recherche web et conversations enregistrées | `~/IA/webui` |

```
Chat dans le navigateur : http://127.0.0.1:9999
API pour d'autres clients (Page Assist, Open WebUI, Continue, Cursor…) :
                          http://127.0.0.1:10000/v1   modèle : maple-preview   clé API : n'importe laquelle
```

**Tout se gère depuis la WebUI**, dans le navigateur : le chat et, dans le panneau supérieur dépliable
**« 🧠 Modelos y motor »** (Modèles et moteur), les modèles, le moteur et les paramètres du serveur. En dessous se trouve
un programme Python (bibliothèque standard uniquement, ni venv ni tkinter) utilisable aussi depuis le terminal. Il
fonctionne de la même façon sur les trois systèmes.

---

## Démarrage rapide

| Système | Ouvrir KASAII (WebUI dans le navigateur) | Terminal |
|---|---|---|
| **Linux** | `./kasaii.sh` | `./kasaii.sh install` |
| **macOS** | double-clic sur **`KASAII.command`** (la 1re fois : clic droit → Ouvrir) | `./kasaii.sh install` |
| **Windows** | **`KASAII-Setup-x64.exe`** de la release (en test ; voir [docs/windows.md](docs/windows.md), en espagnol) ou double-clic sur **`kasaii.cmd`** | `kasaii.cmd install` |

Le lanceur installe la WebUI dans `~/IA/webui`, crée l'**icône KASAII** sur le bureau et dans le menu, et ouvre
`http://127.0.0.1:9999`. La première fois s'ouvre l'**assistant de premiers pas** :
1. langue ;
2. modèle ternaire : il installe le moteur et télécharge le modèle, avec barre de progression, vitesse et temps
   restant ;
3. outils qui fonctionnent sans configuration ;
4. fin.

Ensuite, ouvrez-le toujours depuis l'icône.

## Fonctionnement d'une session (sans services en arrière-plan)

KASAII n'installe rien comme service : ni systemd, ni launchd, ni tâches planifiées. Quand vous cliquez sur l'icône :

1. Si KASAII est déjà ouvert, seul le navigateur s'ouvre.
2. Sinon, la WebUI démarre et lance le **moteur** (s'il est installé) et tous les **serveurs MCP** de
   `~/IA/MCP/` qui ont un lanceur. Tout tourne comme processus de KASAII, avec les journaux dans `~/IA/logs/`.
3. Après **10 minutes d'inactivité** du moteur, il s'endort et libère la RAM. La question suivante le réveille et le chat
   affiche « El motor está despertando… » (le moteur se réveille : chargement du modèle en mémoire… N s), puis « ⏰ motor despierto en N s ».
   Les requêtes d'autres clients (Page Assist…) vers l'API comptent aussi comme activité, grâce à `--metrics`.
4. Après **10 minutes sans aucun onglet KASAII ouvert**, tout s'arrête : moteur, MCP et WebUI.
5. **« ⏻ Apagar »** (Éteindre, dans l'en-tête de la barre supérieure) arrête tout immédiatement.

Les deux délais se modifient dans **🧠 → Sesión** (0 = jamais). Ce qu'un autre programme a lancé (un ancien service,
un MCP démarré à la main) est utilisé, mais jamais arrêté.

### Prérequis

- **Python 3.10 ou plus récent** et un navigateur.
  - Debian/Ubuntu : `sudo apt install python3`.
  - macOS : Python de [python.org](https://www.python.org/downloads/macos/) ou `brew install python`.
    Le `python3` d'Apple (Command Line Tools) est en 3.9 et ne convient pas.
  - Windows : [python.org](https://www.python.org/downloads/windows/) (s'il manque, `kasaii.cmd` propose de l'installer avec winget).
- Au moins 8 Go de RAM (16 Go recommandés) et environ 10 Go d'espace disque libre.
- Processeur x86-64 avec AVX2, ou Apple Silicon / ARM64.

---

## Obtention du moteur (llama.cpp)

| Méthode | Par défaut sur | Ce qu'elle fait |
|---|---|---|
| `source` | **Linux** | Compile avec `-DGGML_NATIVE=ON`, ce qui donne le binaire le plus rapide. Installe git, cmake et build-essential avec apt, en demandant le mot de passe via `pkexec` depuis l'interface ou `sudo` depuis le terminal. |
| `prebuilt` | **Windows, macOS** | Télécharge les binaires officiels de la dernière version de `ggml-org/llama.cpp` (`win-cpu-x64/arm64`, `macos-arm64/x64`, `ubuntu-x64/arm64`). Aucun compilateur nécessaire. |

Vous pouvez la changer dans **🧠 Modelos y motor → Instalación del motor** ou avec `kasaii install --method prebuilt|source`.
S'il faut compiler sous Linux, les dépendances s'installent avec `pkexec`, qui demande le mot de passe dans une fenêtre
du système. Si ce n'est pas possible, le journal indique la commande à lancer dans un terminal.
La version officielle prend déjà en charge l'architecture `maple`. Le fork de DeepGrove reste disponible avec `source_repo: "deepgrove"`.

**Mac Apple Silicon :** avec `device: auto`, les variantes TQ2_0 tournent sur le GPU (Metal) et les TQ1_0
sur le processeur, car Metal n'accélère pas TQ1_0.

---

## Modèles

- **Maple-Preview** est le modèle par défaut. Variantes : `tq2` (recommandée), `tq2_f16`, `tq1` et `tq1_f16`.
- **Un autre modèle ternaire :** dans **🧠 Modelos y motor → Añadir modelo ternario**, collez l'URL. Ou bien :
  ```bash
  kasaii model add https://huggingface.co/ORG/REPO/blob/main/modele-TQ2_0.gguf --use
  kasaii model add hf://ORG/REPO/modele-TQ2_0.gguf --alias mon-modele
  kasaii model add /chemin/vers/modele.gguf       # fichier local : enregistré, pas copié
  ```
  Les liens `/blob/` de Hugging Face sont convertis automatiquement en liens de téléchargement. Le téléchargement
  peut reprendre. À la fin, l'**en-tête GGUF est analysé** (architecture et types de tenseurs) et, si le modèle n'a
  aucun tenseur TQ1_0/TQ2_0, une confirmation est demandée avant de l'enregistrer. Pour les dépôts privés ou
  soumis à licence, définissez `HF_TOKEN`.
  - Les modèles découpés en plusieurs fichiers (`-00001-of-0000N.gguf`) ne sont pas encore pris en charge.
  - Les modèles **BitNet I2_S** (bitnet.cpp) ne fonctionnent pas avec llama.cpp officiel, et l'analyse le signale.
  - Le modèle doit utiliser une architecture connue de votre llama.cpp. Sinon le serveur ne démarre pas et le
    journal indique pourquoi.

```bash
kasaii model list                 # * = actif, ✅ = téléchargé
kasaii model use maple:tq1        # ou l'identifiant d'un de vos modèles
kasaii model info mon-modele      # architecture et % de poids ternaires
kasaii model remove mon-modele
```

---

## Ligne de commande

`kasaii` signifie `./kasaii.sh` (Linux/macOS) ou `kasaii.cmd` (Windows).

```bash
kasaii                      # démarre la WebUI et l'ouvre dans le navigateur (= kasaii open)
kasaii install [-y] [--method auto|prebuilt|source] [--no-model] [--no-webui] [--no-shortcuts]
              [--update-engine] [--dry-run]
kasaii status
kasaii shutdown                        # éteindre KASAII : moteur, MCP et WebUI
kasaii start | stop | restart          # moteur + WebUI, en arrière-plan (journaux dans IA_DIR/logs/)
kasaii mcp list|start|stop [dossier]   # serveurs MCP de IA_DIR/MCP
kasaii catalog list|refresh|install|uninstall [id]   # catalogue de serveurs MCP
kasaii update [--check]                # nouvelle version de KASAII
kasaii services list|disable           # anciens services en arrière-plan qui pointent vers IA_DIR
kasaii shortcuts install|remove [--no-desktop]
kasaii serve [-- --option-en-plus]     # moteur seul (avec des arguments supplémentaires pour llama-server)
kasaii webui install|start|stop|restart|status|open|uninstall [--purge [--chats]]
kasaii chat                            # chat dans le terminal (llama-cli)
kasaii engine install|update|info
kasaii config [show|path|edit]
kasaii uninstall [--purge]
kasaii --ia-dir /autre/dossier …
```

### Icônes

| Système | Menu | Bureau |
|---|---|---|
| Linux | `~/.local/share/applications/kasaii.desktop` | `kasaii.desktop` (marqué de confiance sous GNOME) |
| macOS | `~/Applications/KASAII.app` (icône `.icns` générée avec `sips`/`iconutil`) | alias `KASAII` |
| Windows | menu Démarrer › `KASAII.lnk` (lance `pythonw`, sans fenêtre) | `KASAII.lnk` |

### Anciens services

Les versions précédentes de ce programme et les installateurs des MCP laissaient des services qui démarraient tout
seuls à l'ouverture de session. KASAII les détecte (tout service utilisateur systemd, LaunchAgent, tâche planifiée
ou lanceur de *Démarrage* qui mentionne `~/IA`) et les affiche dans la barre supérieure avec un bouton pour les désactiver :

- Ceux des versions précédentes de ce programme sont supprimés.
- Les autres (par exemple `mcp-office.service`) sont **seulement désactivés**, et la commande pour les réactiver est indiquée.

Un service encore actif ne pose pas de problème : KASAII voit que le serveur répond déjà et l'utilise sans en lancer un autre.

---

## Configuration

Tout est enregistré dans **`IA_DIR/kasaii_config.json`** (par défaut `~/IA`, ou `%USERPROFILE%\IA` sous Windows).
Le fichier se crée tout seul, se modifie à la main ou depuis **🧠 Modelos y motor → Parámetros del servidor**, et les
changements s'appliquent au redémarrage du serveur.

| Clé | Par défaut | |
|---|---|---|
| `active_model` | `maple` | ou l'identifiant d'un de vos modèles |
| `models.maple.variant` | `tq2` | `tq2`, `tq2_f16`, `tq1`, `tq1_f16` |
| `server.port` | `10000` | |
| `runtime.threads` | `null` | automatique : la moitié des threads logiques, 8 au maximum (4 sur un i5-8350U) |
| `runtime.context_size` / `max_tokens` | `32768` / `8192` | |
| `runtime.device` | `auto` | `cpu` ou `gpu` |
| `sampling.temperature` | `0.6` | DeepGrove recommande 1.0 |
| `engine.method` | `auto` | `prebuilt` ou `source` |
| `kasaii.github_repo` | `""` | `utilisateur/dépôt` de KASAII sur GitHub (mises à jour et catalogue) |

**Variables d'environnement** (prioritaires sur le JSON) : `KASAII_PORT`, `KASAII_THREADS`, `KASAII_CTX`,
`KASAII_MAXTOK`, `KASAII_VARIANT`, `KASAII_ACTIVE_MODEL`, `KASAII_TEMP`, `KASAII_TOP_P`, `KASAII_TOP_K`, `KASAII_MIN_P`,
`KASAII_DEVICE`, `KASAII_NGL`, `KASAII_REASONING_FORMAT`, `KASAII_HOST`, `KASAII_ALIAS`, ainsi que `IA_DIR`,
`KASAII_ENGINE_DIR`, `HF_TOKEN`, `LLAMA_REF`, `LLAMA_TAG`, `ENGINE`, `JOBS`, `KASAII_REPO` et `KASAII_CATALOG_URL`.

> ⚠️ **Changement par rapport aux anciens scripts bash :** les variables portent désormais le préfixe `KASAII_` (les anciens noms en `MAPLE_` restent acceptés).
> `TEMP`, `HOST` ou `MODEL` existent déjà avec un autre sens (sous Windows, `TEMP` est le dossier temporaire). Sous
> Linux et macOS, les anciens noms (`PORT`, `THREADS`, `VARIANT`…) restent acceptés, sauf `HOST`, `MODEL`, `ALIAS` et `NP`.

---

## WebUI

L'interface est locale (uniquement `127.0.0.1`). Elle a quatre panneaux repliables ; en ouvrir un ferme les autres :

| Panneau | Contenu |
|---|---|
| **🧠 Modelos y motor** (en haut) | serveur (démarrer · redémarrer · arrêter), modèle actif, moteur, tableau des modèles (télécharger · ★ utiliser · analyser le GGUF · supprimer), **ajout d'un modèle ternaire par URL**, paramètres du serveur, installation du moteur, **serveurs MCP**, **🧩 catalogue**, **session** (délais d'inactivité, icônes, ⏻ éteindre) et anciens services |
| 🗂️ Conversations (à gauche) | historique enregistré |
| 📚 RAG (à gauche) | l'**interface propre** de chaque serveur MCP qui l'annonce avec `web_url` dans son `mcp.json` (aujourd'hui, le RAG : envoi de fichiers, photos → PDF, boîte de réception, traités, recherche…), intégrée telle quelle |
| ⚙️ Réglages (à droite) | température et contexte **par chat**, thème, recherche web, MCP |

L'en-tête du panneau supérieur affiche en permanence l'état du moteur, le modèle actif et la tâche en cours
(par exemple « ⏳ Descargar … 42 % »). Les tâches longues (compilation, téléchargement) continuent même si vous fermez
le panneau ou rechargez la page, et peuvent être annulées ; un téléchargement annulé reprend quand on le relance.
Les actions de gestion ne sont acceptées que depuis la page elle-même : elles portent un en-tête dédié et l'origine
est vérifiée, donc un autre site ouvert dans le navigateur ne peut pas les déclencher.

Fonctions du chat :

- Réponse et raisonnement **en streaming** ; bouton ■ pour arrêter ; markdown rendu.
- Par message : ✏️ modifier et renvoyer · copier la question · copier la réponse en Markdown · copier la réponse · copier la réponse + le raisonnement.
- **Conversations** enregistrées dans `~/IA/webui/chats/` (colonne 🗂️ à gauche) · **＋ Nuevo chat** (nouveau chat).
- Panneau **carte** (WebUI du MCP `maps`) · **accès à internet** optionnel avec moteur de recherche configurable.
- Cliquer sur le nom du modèle dans la barre du chat ouvre **🧠 Modelos y motor**.
- **Contexte** ½ / ×2 (4K…256K) ou valeur libre · **thème clair/sombre** · `style.css` modifiable.
- L'outil **`get_datetime`** (intégré à KASAII, toujours disponible) donne au modèle la date et l'heure quand il en a
  besoin (pour « aujourd'hui », « demain » ou comparer les dates des outils).
- **Outils à la demande** (⚙️ → Outils, par défaut) : le modèle ne voit que `list_tools`, `describe_tool` et
  `use_tool` et une ligne avec les serveurs actifs ; il demande l'outil dont il a besoin. La liste ne change jamais, le
  moteur ne relit donc pas la conversation, et les petits modèles vont plus vite et raisonnent mieux. « Toutes,
  toujours » est l'ancien mode.
- **Réflexion** (⚙️) : limite de raisonnement par question (selon le modèle · peu · normal · sans limite). Les modèles
  légers apportent la leur dans leur fiche du catalogue.

**Elle suit le moteur toute seule :** l'URL de l'API et le nom du modèle sont lus dans `kasaii_config.json` à chaque
requête. Si vous changez le port du moteur ou le modèle actif (Maple ou un autre modèle ternaire), la WebUI n'a pas
besoin d'être reconfigurée.

### `~/IA/webui/webui.env`

Créé à l'installation et jamais écrasé lors d'une réinstallation (seul `app.py` est mis à jour) :

```
IA_DIR=/home/votre_utilisateur/IA
WEBUI_PORT=9999
# KASAII_URL=…     # à décommenter seulement pour utiliser UN AUTRE serveur que le moteur de KASAII
# KASAII_MODEL=…
# WEBUI_ALLOWED_HOSTS=mon-ordinateur.local
# WEBUI_DATA=     # autre dossier pour chats/ et style.css
```

Le port se change aussi dans **🧠 → Parámetros del servidor** ; il s'applique au redémarrage de la WebUI
(`kasaii webui restart`). Les vraies variables d'environnement sont prioritaires.

### `style.css`

Il se trouve dans `~/IA/webui/style.css`. Les couleurs sont des variables CSS au début (`:root` = sombre,
`:root[data-theme=light]` = clair). Il n'est jamais écrasé et, si vous le supprimez, il est recréé. Si une nouvelle
version a besoin de CSS nouveau, une copie est laissée dans `style.default.css`.

### Serveurs MCP

Chaque serveur se trouve dans `~/IA/MCP/<nom>/mcp.json` :

```json
{"name": "office", "display_name": "Office", "description": "…", "url": "http://127.0.0.1:10010/mcp", "enabled": true, "icon": "📄"}
```

Seul le MCP sur **HTTP** (streamable-http) est pris en charge, pas stdio. KASAII **démarre les serveurs à son
ouverture** en cherchant, dans chaque dossier et dans cet ordre :

1. `kasaii-launch.json` (optionnel) : `{"command": ["…", "…"], "command_windows": […], "env": {"CLE": "valeur"}}`
2. `start-*.sh` sous Linux/macOS ou `start-*.bat` sous Windows (comme `start-mcp-office.sh`)
3. `.venv/bin/python src/server.py` (`.venv\Scripts\python.exe` sous Windows)

Le lanceur ne peut pas aller dans `mcp.json`, car les serveurs le réécrivent au démarrage avec le port qu'ils
choisissent. KASAII attend cette réécriture et lit le vrai port. Un serveur sans lanceur est utilisé s'il répond
(il apparaît comme « sin lanzador » ou « externo »).

**Authentification :** si `mcp.json` indique `"auth": {"type": "bearer", "token_env": "MCP_OFFICE_TOKEN"}`, la WebUI
envoie le jeton. Elle le prend dans l'environnement ou, à défaut, dans les `.env` du dossier du serveur (`mcp-office.env`).

### Interfaces propres des serveurs MCP

La WebUI ne copie l'interface d'aucun serveur : si son `mcp.json` contient `web_url` (seulement des adresses de cet
ordinateur), elle l'intègre dans le panneau de gauche (**📚 RAG**), avec un onglet par serveur. Si le serveur est arrêté,
elle propose « ▶ Arrancar » (Démarrer). Ainsi, ce qui change dans un serveur (par exemple une nouvelle fonction du RAG)
apparaît sans mettre à jour KASAII. La carte est l'exception : elle a son propre panneau à côté du chat.

Protocole optionnel avec la page intégrée : KASAII l'ouvre avec `?embed=kasaii&theme=dark|light` et lui envoie
`{type:'kasaii:theme'}` au changement de thème. La page peut envoyer `{type:'kasaii:add-to-chat', cite, text}` pour
ajouter un extrait comme contexte du chat. Les détails sont dans le [Contrat pour les serveurs MCP](docs/contrato-mcp.md).

### Catalogue de serveurs MCP

**🧠 Modelos y motor → 🧩 Catálogo** liste les serveurs à installer en un clic, comme des plugins.
Le catalogue est le `catalog.json` de la branche `main` du dépôt de KASAII : quand on y ajoute un serveur, il apparaît
dans tous les KASAII installés (ils vérifient toutes les 6 heures, ou quand on clique sur « ↻ Comprobar novedades »),
marqué **NUEVO** (nouveau). Hors connexion, la dernière copie est utilisée.

- **Instalar** (installer) : télécharge le code du serveur dans la version fixée par le catalogue, lance son propre
  installateur et le place dans `IA_DIR/MCP/<dossier>`. KASAII le démarre tout seul ; pas besoin de redémarrer.
- **Actualizar** (mettre à jour) : apparaît quand le catalogue fixe une version différente de celle installée. Le serveur
  est arrêté, son installateur relancé (il conserve données et réglages), puis le serveur redémarre.
- **Desinstalar** (désinstaller) : l'arrête et déplace son dossier dans `MCP/.papelera/` (corbeille), sans effacer de données.
- **Configuration initiale :** si le serveur annonce `setup_url` dans son `mcp.json` (par exemple pour choisir et
  télécharger une Wikipédia), son onglet apparaît en premier dans le panneau 📚 avec ⚙, et le tableau indique
  « pendiente de configurar » (configuration en attente). Quand le serveur retire `setup_url`, son `web_url` normal réapparaît.

Un serveur copié à la main dans `IA_DIR/MCP/` pendant que KASAII est ouvert est aussi détecté et démarré tout seul
(dès que son dossier ne change plus, environ 30 s). Terminal : `kasaii catalog list|refresh|install|uninstall <id>`.
Le format des entrées est décrit dans `docs/catalogo.md` (en espagnol).

### Contrat pour les serveurs MCP

[docs/contrato-mcp.md](docs/contrato-mcp.md) (en espagnol) est le guide pour qui écrit un serveur MCP pour
KASAII : ce qu'il doit respecter pour que KASAII puisse l'installer depuis la boutique, le démarrer, le surveiller
et l'arrêter sans que l'utilisateur voie jamais un terminal. Il couvre le dossier et `mcp.json`, les lanceurs et
installateurs pour Linux, macOS et Windows, les quatre langues, la fiche `kasaii.json` de la boutique, la
configuration initiale, les programmes qui demandent des droits administrateur, les README en quatre langues et la
licence GPL-3.0. Il se termine par une liste pour vérifier un serveur avant de le publier.

### Boutique et agent relecteur

- **🧩 Boutique** (bouton de la barre supérieure) : serveurs MCP avec leur fiche (captures, outils, prérequis,
  permissions), file d'installation et modèles du catalogue. La première fois que KASAII fonctionne, une carte
  propose les outils recommandés. Si un serveur a besoin d'un programme du système, KASAII le signale et ne
  l'installe que lorsque vous appuyez sur « 🔑 Installer » (la fenêtre du système demande le mot de passe).
  Détails : [docs/catalogo.md](docs/catalogo.md) (en espagnol).
- **🥊 Agent relecteur** (sous la zone de message) : Maple répond avec ses outils et un second modèle d'une autre
  famille (Nemotron 3.5 Lightning, MoE ternaire) cherche les erreurs, à tour de rôle et dans des bulles opposées,
  jusqu'à ce qu'il approuve. Le modèle du relecteur se télécharge à la première utilisation ; avec peu de RAM les deux
  modèles se relaient en mémoire. Détails : [docs/agente-revisor.md](docs/agente-revisor.md) (en espagnol).

### Nouvelles versions de KASAII

Une fois par jour, KASAII consulte la dernière version publiée de son dépôt. Si elle est plus récente, le bouton
**« ⬆ Actualizar a vX.Y.Z »** apparaît dans la barre supérieure (sinon il n'est pas affiché). Un clic télécharge la
version, installe le nouveau programme et la nouvelle WebUI, et redémarre la WebUI ; la page se recharge toute seule.
Moteur, modèles, conversations et serveurs MCP ne sont pas touchés. Terminal : `kasaii update [--check]`. Un KASAII
plus ancien n'écrase jamais un plus récent.

Le dépôt se configure dans `kasaii_config.json` → `"kasaii": {"github_repo": "utilisateur/kasaii"}` (ou avec la
variable `KASAII_REPO`). Pour publier une version : augmentez `__version__` dans `kasaii/__init__.py`, faites un
commit et publiez l'étiquette `vX.Y.Z` ; le workflow `release.yml` crée la version avec `kasaii-vX.Y.Z.zip`.

### Langue

L'interface existe en **espagnol, anglais, français, italien et allemand**. Par défaut, elle suit la langue du système ; toute
autre langue (suédois, portugais…) donne l'anglais. Elle se change dans **⚙️ Configuración → Idioma** (Réglages →
Langue) ou avec `"kasaii": {"language": "auto|es|en|fr|it|de"}` dans `kasaii_config.json`, et vaut aussi pour le terminal.
KASAII transmet la langue aux serveurs MCP (`KASAII_LANG` à l'installation et au démarrage, `Accept-Language` à chaque
appel et `?lang=` dans leurs interfaces). Fonctionnement et ajout d'une langue : [`docs/localizacion.md`](docs/localizacion.md) (en espagnol).

### Contexte et recherche web

- La valeur de contexte de la barre latérale coupe les messages les plus anciens pour que prompt + réponse tiennent,
  et elle est envoyée comme `num_ctx`. La taille réelle est fixée par le moteur (`runtime.context_size`).
- Recherche web : dans le champ « Moteur », écrivez l'une de ces trois choses :
  - `duckduckgo` (ou rien) : DuckDuckGo, **sans URL ni clé**. Inutile d'écrire `https://duckduckgo.com`.
  - L'URL d'un SearXNG, par exemple `http://127.0.0.1:8080` (avec `json` dans `search.formats` de son `settings.yml`).
  - Un modèle avec `{q}` (et éventuellement `{n}`) pour toute API qui renvoie du JSON, par exemple
    `https://host/api?q={q}&n={n}`.

  DuckDuckGo bloque parfois un moment les recherches automatiques et demande de prouver que vous n'êtes pas un robot.
  KASAII essaie alors sa version « lite » et, si elle est bloquée aussi, l'outil le dit au lieu de répondre « Aucun
  résultat ». Si cela arrive souvent, SearXNG sur votre ordinateur est l'option la plus stable.
  Le modèle décide quand chercher (nécessite le *tool calling*).

API interne : `/api/meta` · `/api/mcp` · `/api/apps` · `/api/maps` · `POST /api/chat` (NDJSON, avec les événements
`wake`/`wake_done` quand le moteur se réveille) · `GET|PUT|DELETE /api/chats/{id}` · `/style.css` · `/api/admin/*`
(gestion : état, heartbeat, modèles, moteur, MCP, catalogue, mises à jour, session, extinction)

> La gestion nécessite KASAII installé (`IA_DIR/app/kasaii`, copié automatiquement). Si vous lancez seulement
> `webui/app.py`, le chat fonctionne et le panneau supérieur explique comment installer la gestion.

---

## Identité visuelle

L'identité est le concept A, « La coupe » : un rōnin coiffé d'un chapeau *kasa* (qui ressemble aussi à un toit, la
maison — *casa* en espagnol) tranche les tours d'un centre de données. Dans la WebUI :

- **Icône de l'onglet** : le rōnin et son trait vermillon. Intégrée dans `app.py` et servie sur
  `/favicon.svg`, `/favicon.ico` et `/apple-touch-icon.png`.
- **Logo** dans la barre du chat et **illustration complète** sur l'écran d'accueil. Les deux suivent le thème clair
  ou sombre. Leurs couleurs sont les classes `.k-*`, réglables depuis `style.css`.
- Le dossier `brand/` contient les originaux : `favicon.svg`, `favicon.ico`, PNG de 180 et 512 px (ce dernier servira
  d'icône au futur AppImage) et `hero-el-corte.svg`.

Palette : 墨 encre `#141416` · 和紙 papier `#F1EBDD` · 朱 vermillon `#C4322A` · 藍 indigo `#1F3A5F` · 鋼 acier `#7A8794`.

---

## Structure

```
kasaii/                          (ce que vous distribuez = dépôt GitHub)
├── kasaii.sh                    lanceur Linux/macOS
├── KASAII.command               double-clic sous macOS
├── kasaii.cmd                   lanceur Windows
├── catalog.json                 catalogue de serveurs MCP (KASAII le lit sur la branche main)
├── .github/workflows/release.yml   version avec kasaii-vX.Y.Z.zip à la publication d'une étiquette
├── docs/localizacion.md         fonctionnement de la traduction
├── docs/catalogo.md             format des entrées du catalogue
├── webui/                       la WebUI (copiée dans ~/IA/webui)
│   ├── app.py
│   ├── style.css
│   └── i18n/en.json fr.json it.json de.json   traductions de la WebUI
├── tools/i18n_check.py          vérifier les traductions
└── kasaii/                    le programme (Python, bibliothèque standard uniquement)
    ├── cli.py                   ligne de commande
    ├── webapi.py                API de gestion utilisée par la WebUI (/api/admin/*)
    ├── config.py                chemins, JSON et variables d'environnement
    ├── engine.py                llama.cpp : binaires officiels ou compilation
    ├── models.py  gguf.py       liste des modèles, téléchargements par URL et analyse GGUF
    ├── download.py              téléchargements avec reprise (urllib, curl en secours)
    ├── server.py  webui.py      démarrage/arrêt du moteur et de la WebUI
    ├── session.py               session : démarrage, inactivité, réveil et extinction
    ├── mcpctl.py                serveurs MCP : découvrir, démarrer et arrêter
    ├── catalog.py               catalogue : installer, mettre à jour et désinstaller des serveurs MCP
    ├── updates.py  versioning.py   avis et installation des nouvelles versions de KASAII
    ├── shortcuts.py             icônes du bureau et du menu
    ├── legacy.py                détecter et désactiver les anciens services
    ├── service.py               copie stable du programme et commande de lancement
    ├── assets/                  icônes (utilisées par les raccourcis)
    ├── installer.py             tout installer / désinstaller
    ├── i18n.py                  langue et traduction (_())
    ├── i18n/en.json fr.json it.json de.json   traductions du programme
    └── default_config.json

~/IA/                            (données ; en dehors, seulement les icônes du bureau et du menu)
├── kasaii_config.json
├── engine/<version>/            binaires officiels      ┐ l'un ou l'autre
├── llama.cpp/build/bin/         compilation             ┘
├── Modelos/maple/*.gguf   Modelos/<id>/*.gguf
├── webui/                       app.py · style.css · webui.env · chats/
├── MCP/<nom>/mcp.json           serveurs MCP (depuis le catalogue ou à la main)
├── MCP/.papelera/               serveurs désinstallés (avec leurs données)
├── app/                         copie stable du programme (utilisée par les icônes)
└── logs/{server,webui,mcp-*}.log   run/*.pid   engine-commit.txt
```

### Si vous venez des versions précédentes

- `~/IA/llama.cpp`, `~/IA/Modelos/maple` et les réglages de `~/IA/scripts/maple_config.json` sont réutilisés et
  migrés automatiquement. Rien n'est à retélécharger.
- L'ancien service système `maple-server.service` est détecté, et « Instalar Maple » propose de le supprimer
  (mot de passe demandé). Les services utilisateur des versions précédentes sont supprimés à l'ouverture de KASAII.
- **WebUI installée avec `install.sh`/`install.ps1` :** `chats/`, `style.css` et `webui.env` sont conservés, et
  `app.py` est mis à jour. Dans `webui.env`, `KASAII_URL`/`KASAII_MODEL` sont commentés s'ils avaient les valeurs par
  défaut, pour suivre le moteur. Son service (`maple-webui` / `com.maple.webui` / `Maple WebUI.lnk`) est supprimé.
  Le dossier `~/IA/webui/venv` ne sert plus et peut être effacé.
- **Variable `KASAII_MODEL` :** pour la WebUI, c'est toujours le nom du modèle dans l'API. Pour choisir le modèle du
  moteur par variable d'environnement, utilisez désormais `KASAII_ACTIVE_MODEL`.

---

## AppImage (Linux)

`tools/build-appimage.sh` construit `dist/KASAII-<version>-x86_64.AppImage`, avec son propre Python, sur n'importe
quel Debian/Ubuntu x86_64 et sans root. `.github/workflows/packages.yml` utilise le même script. Pas à pas (en
espagnol) : [docs/appimage.md](docs/appimage.md).

- **Premier lancement :** installe son Python et le programme dans `~/IA/app/runtime`, crée le lanceur
  `~/IA/app/kasaii-launcher`, le reste de `~/IA` et les icônes du menu et du bureau, puis ouvre le navigateur.
- **Ensuite :** les icônes utilisent `~/IA/app/kasaii-launcher`, un simple lanceur. Le `.AppImage` peut être supprimé ou déplacé.
- **Nouvelle version :** ouvrir un AppImage plus récent met à jour `~/IA/app/runtime` ; un plus ancien ne touche à
  rien. Le bouton « Actualizar » ouvre la page de la version.
- **Pourquoi il s'installe :** un AppImage disparaît quand son lanceur se termine, alors que la WebUI, le moteur et
  les serveurs MCP continuent de tourner.
- **Moteur :** sans compilateur (git, cmake, c++), les binaires officiels de llama.cpp sont utilisés au lieu de le
  compiler. Le modèle est téléchargé au premier démarrage.

---

## Notes

- Maple **raisonne toujours** : son modèle de prompt n'a pas d'interrupteur de *thinking*. Avec `reasoning_format: "none"`,
  le raisonnement reste dans le texte sous la forme `<think>…</think>`.
- Le premier démarrage prend quelques secondes, le temps de charger le modèle en RAM. L'état affiche « cargando el modelo… » (chargement du modèle).
- Sous Windows, si `llama-server` ne démarre pas, installez le *Microsoft Visual C++ Redistributable (x64)*.
- Sous Windows, préférez `http://127.0.0.1:9999` à `localhost`.
