# Húzós snapszer — Architecture and User Manual

## 1. What this app is

This is a small, two-player browser prototype for húzós snapszer. It supports three play modes:

- **Játék a gép ellen** — choose one of five server-side computer difficulty levels; a sixth, learning-based level is being prepared.
- **Két játékos, egy eszköz** — two people take turns on one browser/device.
- **Online szoba** — one player creates a room and another joins with its six-character code.

The browser is the client. A Python process hosts the game and serves both the interface and the game API. The game uses Hungarian labels throughout.

## 2. Architecture at a glance

```mermaid
flowchart LR
    Browser[Browser UI\nstatic/index.html, app.js, style.css] -->|HTTP GET/POST + polling| Server[server.py\nThreadingHTTPServer]
    Server --> Rules[rules.py\nGame state and rules]
    Server --> Rooms[In-memory room registry]
    Server --> AI[ai.py · five difficulty levels]
    Server --> Archive[Bounded JSONL game archive]
    Rules --> View[Player-specific state view]
    View --> Browser
```

### Components

| File | Responsibility |
| --- | --- |
| `rules.py` | Creates the 20-card deck; deals cards; selects the opening player; computes legal plays; resolves tricks; draws cards; tracks points, marriages, talon closure, and the winner. It does not depend on the browser or HTTP server. |
| `server.py` | Serves static files and JSON API routes, creates and joins rooms, authenticates each seat, validates actions through the game state, runs the selected AI level, and returns a player-specific view. |
| `ai.py` | Implements the five baseline opponent levels plus the sixth, model-backed learner level. Level 6 uses an active, evaluated local model when one exists; otherwise it safely falls back to the level-3 strategy. It records only the computer's own hand and public information for future learning. |
| `training_data.py` | Saves completed human-versus-computer games as bounded JSON Lines (JSONL) records with provenance for later offline learning and evaluation, and keeps the self-play archive separate. |
| `self_play.py` | Tudatosan indított, seedelt gép–gép futtató. A két AI ugyanazon szabálymotoron keresztül játszik, váltakozó kezdéssel; a futás külön önjátszás-archívumba ment. |
| `learning.py` | Külön modelljelölt-, aktív modell- és modellregiszter-kezelés; csak értékelt jelöltet léptet aktívvá. |
| `train_policy.py` | Kézzel indított, offline batch tanítási és értékelési parancs. |
| `test_learning.py` | A tanítási küszöböt, modellpromóciót, visszaállítási biztonságot és 6-os szintű visszaesést ellenőrzi. |
| `static/index.html` | Defines the Hungarian lobby, table, score panel, and game controls. |
| `static/style.css` | Provides the responsive card-table appearance and responsive layout. Card faces crop the local Hungarian Tell sheet as a sprite. |
| `static/app.js` | Calls the API, polls for updates, renders only the current browser player's cards and legal options, and displays player names plus their first-letter avatars. It maps each card to its image-sheet row and column, and draws inline SVG suit marks: heart for Piros, bell for Tök, leaf for Zöld, and acorn for Makk. It does not decide game rules. |
| `static/original-hungarian-tell-set.jpg` | The attributed Tell-card sprite sheet used for card faces. See [`ASSETS.md`](./ASSETS.md) for credit and license. |
| `test_rules.py` | Focused rule checks for the deck, deal, trick resolution, draw order, forced play, marriages, hidden hands, and talon closure. |
| `test_ai.py` | Checks that all five difficulty levels return legal moves without changing the live game state. |
| `test_training_data.py` | Checks that the JSONL archive retains only the newest records when its configured capacity is reached. |

### Room and request flow

1. The browser sends `POST /api/rooms` to create a room. For a computer game, the JSON body includes the chosen difficulty level.
2. The server creates a shuffled game and returns a room code plus an unguessable seat token. In a computer game, it randomly selects the human or computer to start; if the computer starts, it immediately leads one card before the first player view is returned. In online mode, the second player submits the room code to `POST /api/rooms/{code}/join` and receives a different token.
3. The browser polls `GET /api/rooms/{code}?token=...` roughly once a second. Each response contains that seat's own hand and the IDs of its legal cards. The other player's hand and the deck order are never included in the response.
4. A play, exchange, or talon-cover action is submitted to `POST /api/rooms/{code}/act`. The server checks the token, turn, card, and action before changing game state.
5. In AI mode, the server passes the current game state to `ai.py`, applies the computer's action through `rules.py`, and returns the updated view. A completed computer game is saved once to the training archive.

Room state and seat tokens live in the server process's memory. Restarting the process removes all active rooms. The browser stores its room code and token locally to make a page refresh reconnect to a still-running room. Completed computer games are a separate persistent archive under `data/`; two-player and hot-seat deals are not saved there.

A gép–gép önjátszás nem a böngészős szerver indításakor fut. Külön parancssori kísérlet, ezért nem zavarja a nyitott emberi játékszobákat és nem módosítja azok állapotát.

### How the server works and who talks to it

`python server.py` starts a small Python HTTP server on port 8000. The browser and server communicate over HTTP: normal web requests fetch the page, CSS, JavaScript, and card art; JSON API requests create/join rooms, retrieve a player's view, and submit actions. This is an API channel over HTTP, not a direct browser-to-Python function call or a separate socket protocol. The browser polls about once a second for updates. The server is authoritative: it owns the room and game state, validates every move with `rules.py`, and keeps the other player's hand out of the returned view. In a computer game it also runs `ai.py` on the same Python process.

```mermaid
%%{init: {"theme":"base", "themeVariables":{"fontSize":"18px"}, "flowchart":{"nodeSpacing":55,"rankSpacing":65}}}%%
flowchart TB
  player["You · browser"]
  ui["static/app.js<br/>Shows cards and sends actions"]
  api["HTTP + JSON API<br/>GET view · POST action"]
  server["server.py<br/>Room, tokens, request handling"]
  rules["rules.py<br/>Checks rules and scores tricks"]
  ai["ai.py<br/>Chooses computer move"]
  archive["training_data.py<br/>Saves finished AI games to JSONL"]

  player <-->|"clicks / rendered view"| ui
  ui <-->|"HTTP requests and JSON responses"| api
  api <--> server
  server --> rules
  server --> ai
  rules --> server
  ai --> server
  server -->|"finished AI game"| archive
```

Typical turn: you click a legal card; `app.js` sends its card ID to the API; `server.py` gives it to `rules.py` to validate; if it is the computer's turn, `server.py` asks `ai.py` for a move and `rules.py` applies it; then the server returns the new player-specific state as JSON for the browser to render. Another person connects to the same server address and room API from their browser. The server is the meeting point for both browsers.

## 3. Network and security boundaries

The server listens on all local interfaces at port 8000. This lets another device on the same local network reach the host computer using its LAN IP address. A six-character room code is only an invitation; the seat token is the credential used for API access.

This is a demonstration server, not an internet-ready service. It has no TLS, rate limits, accounts, durable room storage, matchmaking, or deployment configuration. Only the bounded computer-game learning archive persists to disk. On a shared or public network, traffic and the Python process need suitable network protections. To play across the public internet, deploy it on a reachable host and put HTTPS in front of it.

Rooms are stored in memory, so restarting the server ends active deals. If the browser has a saved room that no longer exists, the app clears that session and returns to the start screen.

## 4. Rules and chosen variant

House rules vary. The prototype uses one documented two-player draw-pile variant, based on the [Schnapsen.at Hungarian rules](https://schnapsen.at/hu/szabalyok):

- The standard 32-card Hungarian deck has eight ranks in each suit. This two-player game removes VII, VIII, and IX, leaving 20 cards: Ász, Tízes, Király, Felső, and Alsó in Piros, Tök, Zöld, and Makk. Their point values are 11, 10, 4, 3, and 2; their trick order is Ász, Tízes, Király, Felső, Alsó.
- Card art uses the first five columns of the Hungarian Tell sheet: column 0 Ász, 1 Király, 2 Felső, 3 Alsó, and 4 Tízes. Rows 0–3 are Piros, Tök, Zöld, and Makk. Corner tags use the familiar Hungarian abbreviations Á, X, K, F, and A; **A means Alsó**, while **Á means Ász**. The card faces are cropped from the local sprite, with suit marks drawn by the app. Artwork attribution and license are in [`ASSETS.md`](./ASSETS.md).
- Each player receives five cards. Nine cards are face-down in the talon and one is exposed as trump. While the talon is open, any card can be played.
- The trick winner draws first; the other player draws second. The trick winner leads the next trick.
- When no draw cards remain, or the talon has been covered, a player follows suit. If possible, they play a higher card of that suit; if no such suit card is held, they play trump when available; otherwise they may play any card.
- A same-suit Király and Felső can be announced while leading. The pair is worth 20 points, or 40 in trump. The declaration counts once its owner has won a trick.
- The trump Alsó can exchange with the exposed trump while leading and while the talon is open.
- Covering the talon is allowed after the first trick while at least two face-down cards remain. No cards are drawn after covering. The covering player must reach 66 points or loses; the opponent can also win by reaching 66 first.
- The first player to reach 66 wins. If the open talon is exhausted and the deal ends before anyone gets 66, the last trick wins.
- Each trick's card points are awarded together to the player who wins that trick, including the card played by the opponent. At the end, the table displays the winner's name and the final score.

### Leosztás és teljes parti (Bummerl)

A **leosztás** kártyapontjai és a **Bummerl** játszmapontjai két külön számláló. Egy leosztás célja továbbra is 66 kártyapont. A lobbyban választható:

- **Teljes parti — Bummerl:** ez az alapértelmezés. Több leosztásból áll; aki először elér 7 játszmapontot, megnyeri a teljes partit.
- **Gyors leosztás:** egyetlen, 66 pontig tartó leosztás. A győztes és a kártyapontok látszanak, de nincs összesített Bummerl-pontozás.

A Bummerlben a leosztás győztese általában 1–3 játszmapontot kap:

- **1 pont:** a vesztesnek legalább 33 kártyapontja van;
- **2 pont (Schneider):** a vesztesnek 0–32 kártyapontja van, de vitt legalább egy ütést;
- **3 pont (Schwarz):** a vesztes egyetlen ütést sem vitt.

Ha a nyitott talon elfogy, és senki sem ért el 66 pontot, az utolsó ütés nyertese mindig 1 játszmapontot kap. Betakart talonnál a betakaró játékosnak 66-ot kell elérnie; ha nem sikerül, az ellenfél 2 pontot kap, vagy 3-at, ha a betakarás pillanatáig még egy ütést sem vitt. A szabálymotor ezt a betakaráskori állapotot külön eltárolja, ezért az eredmény nem a képernyő szövegéből következik.

### Computer levels and learning archive

The lobby offers five baseline levels and a sixth learner level when an active evaluated model exists:

1. **Kezdő:** chooses a random legal card.
2. **Könnyű:** prefers a low-point winning card, or discards a low-point card when it cannot win.
3. **Közepes:** weighs trick value, card rank, and keeping trump; it exchanges the trump Alsó when the exposed trump is available.
4. **Nehéz:** evaluates each move over 24 randomly dealt possibilities for the unseen cards.
Search levels do not know the opponent's actual hand or the talon's real order. They sample plausible unseen cards and use a simple response policy to estimate the result. This is a stronger decision aid, not a perfect solver.

5. **Mester:** samples 192 possible hidden-card distributions and uses a bounded rollout that can look ahead through up to two tricks. It remains local, uses only its own hand plus public information, and is benchmarked against lower levels.
6. **Tanuló:** a Mesterrel azonos, 192 mintás Monte-Carlo elemzésből indul ki. Az aktív, helyben tanított modell csak egy korlátozott korrekciót ad a Mester pontszámához, ezért főleg egymáshoz közeli lépések között dönthet. A böngésző csak sikeres offline értékelés után engedi ezt a szintet; aktív modell nélkül a motor pontosan a Mesterrel azonos döntést hoz.

The app saves each completed human-versus-computer deal to `data/ai_training_games.jsonl`, one compact JSON object per line. New records carry `source: "human_vs_ai"` and the model version; older records remain valid legacy human-versus-AI examples. The data folder and JSONL file are created only when the first AI game is completed while this updated server is running. A record includes the chosen difficulty, score, winner, the computer's own observed hand, public state, legal moves, and the computer's decisions with a final win/loss reward. It does not store the human's hidden hand or the undealt talon order.

### Gép–gép önjátszás

A meglévő `data/ai_training_games.jsonl` fájl a humán–gép játszmák archívuma. A rekordokban a gép saját döntései és a játszma végeredménye szerepel; ezek értékes összehasonlítási példák, de nem jelentenek önmagukban emberi játékstílus-modellt.

A gép–gép kísérletek külön a `data/self_play_games.jsonl` fájlba kerülnek. Minden rekord `source: "self_play"` jelölést, verziót, seedet, kezdő játékost, a két AI-szintet, eredményt, pontszámot és mindkét oldal döntéseit tartalmazza. A két archívumot nem szabad jelöletlenül összekeverni.

Futtatási példa:

```powershell
python self_play.py --games 100 --player0-level 3 --player1-level 5 --seed 12345
```

A `--seed` ugyanazokkal a paraméterekkel újrafuttatható kísérletet tesz lehetővé. A futtató váltogatja a kezdő ülést: az első, harmadik stb. játszmában a 0. ülés, a második, negyedik stb. játszmában az 1. ülés kezd. A futás összegzi a két AI győzelmeit, a kezdések számát és az átlagos pontkülönbséget.

Az önjátszás **nem indul el magától** sem a böngészőben, sem a játékszerveren. Kizárólag a fenti `self_play.py` parancs kézi futtatásakor játszik egymással két AI. A lobby és a játékoldal **AI és tanulás** kártyája ezért állapotjelző: megmutatja a mentett ember–gép és gép–gép leosztások számát, az aktív Tanuló modell verzióját (ha van), a következő modelljelöltig hiányzó adatmennyiséget, valamint az utolsó jelölt 20 meccses ellenőrzésének eredményét. Nem indít önjátszást vagy tanítást.

### Offline batch tanítás és a 6-os szint

A 6-os szint nem tanul át egyetlen böngészős játék vagy lapkijátszás közben. A szerver kizárólag adatot gyűjt; a tanítás külön, kézzel indított helyi folyamat. Ez védi a játékot attól, hogy egy rövid vagy torz sorozat közben rosszabbá váljon.

```powershell
python train_policy.py
```

A parancs csak akkor készít modelljelöltet, ha a modellregiszter utolsó feldolgozási pontja óta legalább 20 új humán–AI rekord vagy 50 új rekord érkezett összesen. A jelölt csak ezután mérkőzik meg 20 elkülönített, seedelt, váltakozó kezdésű AI–AI játékban az 5-ös szintű Mester ellen. Az értékelő seedek nem lehetnek a self-play tanítóarchívum seedjei.

Sikeres, 50% feletti győzelmi arányú jelöltből atomikusan új aktív modell lesz. A rendszer megtartja az előző aktív modellt visszaállítás céljára. Sikertelen jelölt nem változtatja meg a játékban használt modellt. Az aktív modell állapota és verziója a böngészős 6-os szint engedélyezését is vezérli.

The default archive limit is **1,000 completed AI games**. When it fills, each new record replaces the oldest one. To allow up to **10,000** instead, set this environment variable before starting the server:

```powershell
$env:SNAPSZER_MAX_TRAINING_GAMES = "10000"
python server.py
```

To use the 1,000-game limit explicitly, set it to `1000`; other values fall back to 1,000. The archive is JSONL text and can be opened with a text editor. Its current snapshot is tracked in Git because the user requested the complete repository be uploaded; future games update the tracked file. The browser lobby shows how many archived games there are. A future level 6 should train offline from this archive, then be compared against fixed test deals before it is enabled; simply storing games does not make the AI learn automatically.

## 5. User manual

### Start the server

Install Python 3.10 or newer. Open PowerShell in the `Multiple Agents` directory and run:

```powershell
python server.py
```

Open <http://localhost:8000> in a modern browser. Leave the terminal running for the whole session.

### Play against the computer

1. Enter your name. It appears in your player row, score line, first-letter avatar, and turn messages. If left empty, the app uses `Human`.
2. A **Játékhossz** mezőben válaszd a **Teljes parti — Bummerl** módot (alapértelmezett, 7 játszmapontig), vagy a **Gyors leosztást**. Ezután válassz szintet a **Gép nehézsége** mezőben, majd kattints a **Játék a gép ellen** gombra. A hatodik, **Tanuló** csak akkor választható, ha van aktív, ellenőrzött helyi modell; addig a lobby jelzi, hogy előkészítés alatt áll.
3. At the beginning of each computer game, the human or computer is randomly selected to lead. If the computer starts, respond to its visible first card. Click one of your highlighted/legal cards to play it. The computer responds automatically. Its completed trick remains visible for five seconds before your next response is enabled.
4. When talon covering or trump exchange is legal, its action appears in the right-hand panel. A 20/40 marriage appears as two buttons directly above your hand when you lead with a same-suit Király + Felső. Choose the button for the card you want to play; that click both announces the marriage and plays that card. You do not select both cards.
5. Aki először eléri a 66-ot, megnyeri a leosztást. Teljes partiban a jobb oldali **BUMMERL** kártya az összesített 7 pontos állást és az adott leosztás 1/2/3 pontos eredményét is mutatja. A **Következő leosztás** megtartja ezt az összesített állást; 7 pont elérése után a Bummerl lezárul.
6. Minden befejezett gép elleni leosztás külön mentődik a helyi JSONL archívumba, Bummerl közben is. A képernyő és a PowerShell ablak jelzi a mentés eredményét.

If the final message says the server did not send a save status, stop the server with `Ctrl+C`, start `python .\server.py` again from the `Multiple Agents` directory, and hard-refresh the browser with `Ctrl+F5`. That message means the browser did not receive the archive status field from the server version it was connected to. The current server also provides `GET /api/ai/stats` to verify the saved-game count.

### Play with two people on one device

1. Choose **Két játékos, egy eszköz**.
2. Play the current hand, then hand the device to the other player after each turn. The next player's hand appears automatically.

### Invite a player over the local network

1. On the host device, run the server and open it using `http://localhost:8000`.
2. Choose **Szoba létrehozása**. The table shows a room code.
3. Find the host computer's local IP address. On Windows, `ipconfig` shows it as the IPv4 address for the connected network adapter; például ha ez `192.168.2.18`, akkor a megnyitandó cím `http://192.168.2.18:8000`.
4. A másik játékos ugyanazon a Wi-Fi-n vagy helyi hálózaton megnyitja ezt a címet, majd beírja a hatkarakteres szobakódot.
5. A szobát létrehozó játékos által választott játékhossz érvényes a teljes szobára. Bummerlben mindkét böngésző ugyanazt a közös, 7 pontos állást és a leosztások eredményét látja.

If the other device cannot open the page, check that both devices are on the same network and that the host firewall allows Python to receive connections on port 8000.

### Új játék, következő leosztás vagy kilépés

- Az **Új játék a géppel** ugyanabban a böngészőablakban azonnal új gép elleni szobát indít a jelenlegi névvel, nehézséggel és játékhosszal. Bummerl választásakor ez új, 0–0-s teljes partit jelent; a félbehagyott leosztás nem folytatható.
- Egy befejezett Bummerl-leosztás után a **Következő leosztás** ugyanabban a szobában marad, és megtartja az összesített játszmapontokat.
- A **Kilépés a játékból** leállítja az adott böngésző frissítését, törli a helyi belépési adatot, és visszavisz a kezdőképernyőre.
- Minden új leosztás új keveréssel indul. AI-módban a kezdő játékos leosztásonként véletlenül választódik ki.

## 6. Run the focused checks

From this directory:

```powershell
python -m unittest -v
```

These checks cover core rules, not browser layout or remote-network deployment.

## Git workflow for this project

The repository root is the parent `malom` folder. These are the commands used to inspect, stage, commit, and publish this game. Staging only `Multiple Agents` keeps unrelated files in the repository out of the game commit:

```powershell
git status --short                         # Show changed, staged, and untracked files
git branch --show-current                  # Show the current local branch
git remote -v                              # Show fetch and push URLs (origin is GitHub)
git log -1 --oneline                       # Show the latest local commit
git add "Multiple Agents"                  # Stage only this game project
git diff --cached --stat                   # Review the staged change summary
git commit -m "Add Hungarian draw-pile Schnapsen demo"  # Save staged changes locally
git push -u origin codex/multiple-agents-snapszer # Publish this project branch and set its upstream
```

`git add` prepares a snapshot but does not commit it. `git commit` records that snapshot in local history. `git push` sends commits to the configured remote. Before committing, check that the staged diff contains only the snapszer project. The project's `.gitignore` excludes Python bytecode and `__pycache__` folders.

`git status --short` is a compact working-tree checklist: `M` means modified, `??` means untracked, and the first column can mark staged changes. `git branch --show-current` tells you which branch new commits will belong to. `git remote -v` shows where fetches and pushes go. `git log -1 --oneline` identifies the latest commit. `git add` stages selected paths; `git diff --cached --stat` lets you review the staged scope; `git commit` saves that snapshot locally. `git push -u origin <branch>` publishes the named branch and `-u` remembers its upstream, so future pushes can use just `git push`.

The diagram below shows the actual repository paths and the commands used at each step. The shared base is `394af0d`. GitHub's `main` then advanced to `4c510da`; local `main` has four local commits after the base, while it is six commits behind GitHub's `main`. The snapszer feature branch was based on the remote tip so it could be pushed without publishing those separate local `main` commits.

```mermaid
%%{init: {"theme":"dark", "themeVariables":{"fontSize":"16px"}, "flowchart":{"nodeSpacing":45,"rankSpacing":60}}}%%
flowchart TB
  base(["394af0d<br/>Közös alap"])

  subgraph remote["GitHubon publikált snapszer ág"]
    direction TB
    remoteMain["origin/main · 4c510da<br/>GitHub frissítése:<br/>git fetch origin main"]
    createFeature["Feature ág létrehozása:<br/>git switch -c codex/multiple-agents-snapszer origin/main"]
    firstGame["b773c4d · snapszer projekt<br/>Projekt commit átvétele:<br/>git cherry-pick 0cd115d"]
    gitManual["10e175d · Git-ábra a kézikönyvben<br/>git commit -m &quot;Expand Git branch workflow diagram&quot;"]
    fiveLevels["3e48e2d · öt AI-szint és archívum<br/>git cherry-pick 76210fd"]
    published["origin/codex/multiple-agents-snapszer<br/>Feltöltés: git push -u origin codex/multiple-agents-snapszer<br/>Frissítés: git push"]
    remoteMain --> createFeature --> firstGame --> gitManual --> fiveLevels --> published
  end

  subgraph local["Helyi main ág · még nincs összeolvasztva GitHub mainnel"]
    direction TB
    malom["72f542f · Python Malom<br/>Korábbi helyi commit"]
    gameLocal["0cd115d · snapszer projekt<br/>git add &quot;Multiple Agents&quot;<br/>git commit --amend --no-edit"]
    aiLocal["76210fd · gépi nehézségi szintek<br/>git commit -m &quot;Add selectable snapszer AI difficulty levels&quot;"]
    vizLocal["6117aa4 · helyi Malom-oldalak<br/>git add .gitignore README.md index.html attractors.html fractals.html mandelbrot-zoom.html<br/>git commit -m &quot;Add local Malom visualization pages&quot;"]
    malom --> gameLocal --> aiLocal --> vizLocal
  end

  base --> remoteMain
  base --> malom

  classDef baseBranch fill:#30343a,stroke:#9aa3ad,color:#fff
  classDef localBranch fill:#2457a6,stroke:#6f9fe8,color:#fff
  classDef remoteBranch fill:#287d43,stroke:#68ba79,color:#fff
  classDef featureBranch fill:#a94c21,stroke:#ec8a55,color:#fff
  class base baseBranch
  class remoteMain remoteBranch
  class malom,gameLocal,aiLocal,vizLocal localBranch
  class createFeature,firstGame,gitManual,fiveLevels,published featureBranch
```

### What the commands did at each point

| Point in the workflow | Command | Effect |
| --- | --- | --- |
| Check the working tree before choosing files | `git status --short` | Shows modified, staged, and untracked files. |
| Confirm the branch and latest commit | `git branch --show-current`; `git log -1 --oneline` | Shows where a commit would be recorded and the current tip. |
| Refresh the remote branch pointer | `git fetch origin main` | Reads GitHub's latest `main` without changing the checked-out files. |
| Protect unrelated local edits while switching branches | `git stash push --include-untracked` | Temporarily stores uncommitted tracked and untracked work. `git stash apply` restored it after returning to local `main`. |
| Select only the game files and review scope | `git add "Multiple Agents"`; `git diff --cached --stat` | Stages the game folder and summarizes the staged files before commit. |
| Save a local snapshot | `git commit -m "..."` | Creates a commit on the currently checked-out branch; it does not upload it. |
| Copy just the game commit onto the remote-based branch | `git cherry-pick <commit>` | Applies that commit to the selected feature branch without carrying the other local `main` commits. |
| Publish or update the snapszer feature branch | `git push -u origin codex/multiple-agents-snapszer`; later `git push` | Uploads the feature branch and sets its upstream for future pushes. |

The `main` branch line in the graphic is the current local history. The `codex/multiple-agents-snapszer` line is the published GitHub branch. They remain separate until deliberately merged. The later local Malom page commit (`6117aa4`) is saved on local `main`; it has not been pushed to `origin/main`.

## 7. How the agents worked together in this demo

The work was coordinated as a sequence of role-based handoffs, with the lead agent keeping the scope and integrating the result:

1. **Architecture agent:** inspected the existing Malom repository and proposed a separate `Multiple Agents/` folder, vanilla browser interface, standard-library Python room server, rules module, and an authoritative server boundary.
2. **QA/research agent:** independently checked the húzós snapszer rule details and produced an acceptance checklist before implementation. It highlighted rule variation points such as when the talon may be covered, how forced plays work, and when a marriage counts.
3. **Implementation agent:** built the isolated folder from that proposal and kept changes out of the pre-existing Malom files, which already contained unrelated local edits.
4. **QA feedback and repair:** the coordinator and QA agent inspected the implementation and sent specific findings back, including the card that must be played after a marriage announcement, no drawing after a covered talon, and the loss condition when the covering player fails to reach 66. The implementation was updated and focused checks were rerun.
5. **Lead coordinator:** aligned the roles' recommendations, resolved the rule assumptions, incorporated the user's card-art correction, and ran the final checks.

### Reusing this workflow

For future projects, give each role a bounded deliverable and state which files it may edit. A useful sequence is:

- Ask the architect to inspect the repository and propose component boundaries, APIs, and an implementation plan without editing code.
- Ask QA to independently research edge cases and write acceptance criteria before the main implementation begins.
- Give the coder the accepted plan, explicit constraints, and a file ownership boundary; ask it to report files changed and how it verified them.
- Have QA inspect the implementation and report concrete, reproducible findings. Send those findings to the coder for fixes, then have QA recheck them.
- Keep one coordinator responsible for shared decisions, preventing overlapping edits, and the final integrated review.

Example prompts:

> **Architecture:** “Inspect this repository and propose a small architecture for [feature]. Do not edit files. Identify interfaces, risks, and assumptions.”
>
> **QA:** “Independently derive acceptance criteria and edge cases for [feature]. Do not edit files. Report concrete checks the implementation must pass.”
>
> **Implementation:** “Implement the agreed plan in [folder/files] only. Preserve unrelated work. Report changed files and verification results.”
>
> **Review:** “Inspect the implementation against the agreed criteria. Do not edit files. Report reproducible bugs with file references and steps.”

Avoid assigning two agents to modify the same files at once. Give the reviewer the agreed specification, not just the code, so it can distinguish intended behavior from accidental behavior. The lead agent should relay findings explicitly rather than assuming every agent sees or infers another agent's notes.

In this Codex workflow, the subagents were coordinated under the parent task rather than appearing as three separate sidebar chats. The coordinator can query their roster and report each role's status here. OpenAI's multi-agent guide describes this coordinator-and-subagent model: independent agents work in parallel while the main agent combines the results ([Multi-agent guide](https://developers.openai.com/api/docs/guides/agents-api/multi-agent)).
