# Architecture V2 — le contrat

> Ce document est **le contrat** entre les modules. La vision (le pourquoi) est dans `docs/vision.md`. Un module
> implémente ce qui est écrit ici ; s'il lui faut changer le contrat, il le dit dans son rapport au lieu de l'inventer.
> Nom de travail du plugin : **adze** (question ouverte §12 de la vision ; renommer = le dossier `adze/`, `bin/adze`,
> `.adze/`, `~/.adze/` et `plugin.json`).

## 1. L'arbre du repo

```
.claude-plugin/plugin.json      name "adze"
bin/adze                        le seul point d'entrée (CLI) : python3, ajoute la racine du repo au sys.path
config/default.toml             la configuration par défaut (rôles, modes, charters, capacité)
workflows/*.yaml                les workflows intégrés : shape, frame, build, quick
skills/<nom>/SKILL.md           rôles (product, architect, developer, reviewer), agents (first-mate, captain),
                                règles (tdd, bdd, ddd, clean-code, ux), setup, init-project
adze/
  yamlish.py                    parseur du sous-ensemble YAML (blocs indentés seulement)
  workflow.py                   charge et valide un workflow -> Workflow (graphe)
  engine.py                     le run : exécute bêtement un workflow (budget de 500 lignes avec ses satellites, `tests/test_engine_budget.py` ; n'importe ni GitHub ni Orca)
  scope.py                      logique pure du multi-repo : repos en jeu, focus, repo home, emplacements (§11)
  units.py                      les unités d'un nœud (par repo ou par branche) et leur combinaison
  issue_block.py                lit et écrit le bloc ```` ```toml # adze ```` d'une issue ou d'un milestone
  messages.py                   enveloppes : Message, Report, Escalation, Remedy ; leur (dé)sérialisation
  actions.py                    les actions déterministes intégrées, par nom
  roles.py                      la table des rôles (skill, cli, modèle, résultats permis) et le prompt d'un tour
  config.py                     lit config/default.toml + ~/.adze/config.toml + <projet>/.adze/config.toml (fusion) ;
                                le registre des projets de la machine (`[projects.<alias>]` : `project`, `path`)
  routing.py                    la règle unique d'adresse (§6)
  launch.py                     la commande de lancement (capacité, propriétaire, Blocked by) ; missions
  monitor.py                    la boucle du monitor
  costs.py                      le coût des sessions : workers d'un run, shaping interactif, pilotage (§7.1)
  transcripts.py                lit les journaux de Claude Code (~/.claude/projects) : premier prompt, réponses, marques
  pricing.py                    le prix d'une réponse au tarif de l'API, ses tokens par type
  quota.py                      le quota de Claude (fenêtres 5 h / 7 j) noté par `adze statusline` ; sa lecture
  escalations.py                livraison d'une escalade ; relivraison des non livrées
  machine.py                    `adze setup` : ~/.adze, boîte et terminaux du first-mate et du monitor
  cli.py                        les sous-commandes de bin/adze
  ports/code_host.py            Protocol CodeHost + dataclasses
  ports/orchestrator.py         Protocol Orchestrator + dataclasses
  ports/event_store.py          Protocol EventStore + dataclasses
  adapters/fake_code_host.py    en mémoire
  adapters/github.py            par `gh` (subprocess)
  adapters/fake_orchestrator.py en mémoire, scriptable (réponses de workers programmées)
  adapters/orca.py              par `orca` (subprocess)
  adapters/sqlite_store.py      SQLite ; `:memory:` sert de fake
  dashboard/server.py           http.server, lecture seule de la base, 127.0.0.1
  dashboard/box_office.py       la page Coûts : runs (workflow, rôle, modèle, distribution, jour, top) et pilotage
  dashboard/index.html          la page (la Scène reprise)
tests/test_*.py                 unittest, `python3 -m unittest discover -s tests`
```

Règles de code (rappel d'AGENTS.md) : Python 3.15, bibliothèque standard seulement ; fonctions publiques lisibles
comme une histoire ; messages affichés en anglais ; docstrings, commentaires, noms de tests en français.

## 2. La grammaire des workflows

En-tête : `name`, `family` (`shaping` | `building`), `input` (`issue` | `request`), `start`, `nodes`. Optionnels :
`description`, `gates` (rien d'autre).

Un nœud a **exactement une** de ces clés : `role`, `action`, `gate`, `parallel`. Et :

| Clé | Valeur |
|---|---|
| `role: <rôle>` | un tour d'agent ; `prompt:` (optionnel, texte) précise la consigne du tour |
| `action: <nom>` ou une liste de noms | actions jouées en suite, la première qui ne rend pas `ok` arrête et donne son résultat |
| `gate: <nom>` | une décision ; résultats `approve` / `revise` |
| `parallel:` liste de noms de nœuds | ces nœuds (role ou action, sans `on`) jouent ensemble ; résultat `ok` si tous rendent un résultat de succès (`ok`, `done`, `approved`, `agreed`), sinon le premier autre résultat dans l'ordre de la liste |
| `for_each: repos` | (role ou action) un tour par repo du projet, en suite ; même combinaison que `parallel` |
| `on:` | `résultat: nœud`, ou `résultat:` + bloc `next: nœud` / `max: N` (plafond de passages par ce retour) |

Fins réservées : `done`, `escalate`, `park`. Un résultat absent de `on` → escalade de cause `<nœud>.<résultat>`.
Un `max` dépassé → escalade `<nœud>.loop`. Le validateur refuse (avec la ligne) : clé inconnue, nœud cible inconnu,
nœud inatteignable, `start` absent, rôle inconnu (selon la config), action inconnue (selon le registre).

Sous-ensemble YAML (`yamlish.py`) : mappings et listes `- ` en blocs indentés par espaces ; scalaires : chaînes nues
ou entre guillemets, entiers, `true`/`false` ; commentaires `#` ; chaînes multilignes `|`. Refusé avec numéro de
ligne : tabulations, `{`, `[`, ancres, tags, documents multiples. `parse(text) -> dict | list`.

## 3. Les messages (`adze/messages.py`)

Tout ce qui circule est un `Message` : `id: str`, `sender: str`, `to: str` (une adresse, §6), `kind: str`,
`body: dict`, `at: str` (ISO). Les `kind` :

| kind | De → à | body |
|---|---|---|
| `report` | worker → son run | `{"result": "done", "summary": "...", "data": {...}}` (`data` optionnel) |
| `question` | worker → son run | `{"to": "<rôle>" \| "owner", "question": "...", "ask_id": "<id pour répondre>"}` |
| `answer` | run/propriétaire → worker | `{"ask_id": "...", "answer": "..."}` |
| `escalation` | run → propriétaire | `Escalation` : `{"item", "run", "node", "cause", "context", "tried": {...}, "recommendation"}` |
| `remedy` | propriétaire → run | `{"remedy": "<nom>", "node": "<nœud>"?, "instruction": "..."?, "role": "..."?, "answer": "..."?, "decided_alone": bool}` |
| `fact` | monitor → adresse | `{"fact": "<nom>", "subject": "...", "detail": {...}}` (ex. `pr.merged`, `ci.red`, `worker.dead`, `run.dead`) |
| `wake` | monitor → agent (terminal) | texte seul, jamais en boîte |

Remèdes (`remedy`) : `answer`, `retry`, `send_back`, `consult`, `reask`, `resume`, `rerun_ci`, `park`, `override`,
`approve`, `revise` (ces deux derniers répondent à un gate). Causes réservées en plus de `<nœud>.<résultat>` et
`<nœud>.loop` : `question` (un worker demande au propriétaire), `gate.<nom>`, `worker.dead`, `action.error`,
`integrity` (toujours au director).

## 4. Le run (`adze/engine.py`)

```python
class Run:
    def __init__(self, workflow, state, ports: Ports, actions, roles, mode=None, clock=time.time): ...
    def play(self, wait: bool = True) -> str:   # joue jusqu'à une fin ; rend le statut
```

`Ports` est un dataclass `(code_host, orchestrator, store, config)`. `RunState` (dataclass, sérialisé en JSON dans
la base) : `id, workflow, family, project, issue (int|None), request (str|None), mission (str|None), owner
(str|None : à qui vont ses escalades, posé au début du run), mode, node, status, passes: dict[str,int], context: dict,
waiting: dict|None, history: list[dict]`.

- `clock` (secondes) est injectable : les tests avancent le temps sans attendre.
- `passes` compte les passages par nœud (`passes["build"]`) et, pour un retour plafonné par `max`, par résultat
  (`passes["proof.red"]`) ; dépasser `max` escalade `<nœud>.loop`.
- `waiting` (le pas en cours, `None` entre deux pas) : `{"units": [...], "escalation": {"cause", ...} | None,
  "consult": {"worker", "role"}?}`. Une unité : `{"node", "repo", "result", "worker", "relay", "rounds", "nudges",
  "active_at"}`, une par worker, par repo (`for_each`) ou par branche (`parallel`).

Un `report` ou une `question` est rattaché à son unité par la seule clé `unit` de son corps (celle du prompt du worker,
`<clé>:relay` pour le worker d'un relais, `<run>:<nœud>:<passage>:consult` pour une consultation) : sans clé, ou avec la
clé d'un passage précédent, le message est journalisé en `fact` (`ignored`) et sans effet. Le nom de l'expéditeur ne
sert plus à l'apparier.

Statuts : `running`, `waiting` (un worker, un gate, un remède), `escalated`, `done`, `parked`, `failed`.

L'histoire de `play()` :
1. lire le non-lu de sa boîte (`orchestrator.check(address)`, qui ne consomme pas) ; pour chaque message jamais
   journalisé (`store.seen`) : l'appliquer, le journaliser (`store.record_message`), l'acquitter (`orchestrator.ack`) ;
2. tant que le statut est `running` : jouer le nœud courant, sauvegarder (`store.save_run`) après chaque pas ;
3. surveiller le silence des workers ; si le run attend et que sa boîte est vide : avec `wait=True`,
   `orchestrator.check(address, wait=True, timeout=<prochaine échéance de silence>)` puis retour en 1 ; avec
   `wait=False`, `play` rend le statut (les tests jouent ainsi pas à pas). `adze run <id>` appelle `play()` et boucle
   donc jusqu'à `done`/`parked`/`failed`. Un run relancé reprend sur son état sauvegardé ; un run qui plante est
   noté `failed` et se reprend de même.

Le protocole, dans le run et jamais dans le YAML : relais des questions (une `question` à un rôle → un tour de ce
rôle avec la question, puis `answer` au demandeur ; à `owner` → escalade `question`) ; plafond de tours (config
`max_exchange_rounds`) ; relance d'un worker silencieux (`reask`, `resume`) ; idempotence : une action d'un pas
(clé `<run>:<nœud>:<passage>`, suivie de `:<repo>` pour un `for_each` et de `:<action>` quand le nœud en enchaîne
plusieurs) déjà notée `action_done` dans le journal n'est pas rejouée, son résultat est relu ; un résultat `wait`
n'est pas noté (l'action est rejouée au prochain réveil) ;
`decided_alone` d'un remède est journalisé et posé sur l'issue (champ ou commentaire).

Gates et modes (config `[modes]`) : pour chaque mode, une politique par gate `ask` | `skip` | `park`
(`assisted` : tout `ask` ; `autopilot` : `skip` sauf la liste de la config). `ask` → escalade `gate.<nom>` au
propriétaire, attente d'un remède `approve`/`revise`. Dans une mission, le propriétaire est le captain.

Le contexte d'un run (`state.context`) porte ce que les actions et les rôles se passent : `repos` (un état par
repo, §11), `in_play`, `focus`, `repo_path`, `reports` (le dernier rapport par nœud), `drafts` (issues proposées par le shaping).

## 5. Actions (`adze/actions.py`) et rôles (`adze/roles.py`)

Une action : `def name(ctx: ActionContext) -> ActionResult` ; `ActionResult(result: str, data: dict)`. Le registre
`ACTIONS: dict[str, callable]`. `ActionContext` donne `state`, `ports`, `config`, `repo` (pour `for_each`). Intégrées :
`worktree` (branche `adze/<issue>-<slug>` + worktree via orchestrator), `proof` (la commande `proof` du projet dans le
worktree, `ok`/`red`), `push` (git push de la branche), `open_pull_request` (réutilise une PR existante), `wait_ci`
(`ok`/`red`/attente d'un fait `ci.*`), `merge` (rien si déjà mergée), `publish_issues` (crée les `drafts` du
contexte, avec type, taille, milestone et *Blocked by* ; idempotent par titre), `comment_report` (le dernier rapport
sur l'issue), `cleanup` (retire le worktree). Un projet ajoute une action par une commande : config
`[actions.<nom>] command = "..."` (code de sortie 0 → `ok`, sinon `red`).

Un rôle (config `[roles.<nom>]`) : `skill`, `cli` (`claude` par défaut), `model`, `results` (liste permise),
`writes` (périmètre, texte pour le prompt). `roles.prompt(role, state, node, instruction) -> str` dit : le skill à
charger, l'élément (issue/demande), le nœud, la consigne, les rapports utiles, et **comment rendre** :
`adze report --result <r> --summary "..." [--data-file f.json]`, `adze ask --to <rôle|owner> "question"`.

## 6. Adresses et routage (`adze/routing.py`)

Adresses : `run:<id>`, `first-mate`, `captain:<projet>:<milestone>`, `director` (le first-mate la porte).
`owner_of(store, code_host, project, issue) -> str` : le captain de la mission active qui contient l'issue, sinon `first-mate`.
`address_for_fact(store, code_host, fact) -> str` : sujet → issue → run vivant de l'issue (`store.live_run_for_issue`) → sinon
`owner_of` ; un fait de machine ou de projet → `first-mate`. Un run sans issue est joint par ses workers (le registre
worker → run de l'orchestrator).

## 7. La base (`adapters/sqlite_store.py`, fichier `~/.adze/adze.db`, env `ADZE_DB` pour le changer ; `SqliteStore(path).close()` ferme la connexion)

```sql
runs(id TEXT PRIMARY KEY, workflow TEXT, family TEXT, project TEXT, issue INTEGER, request TEXT,
     mission TEXT, owner TEXT, mode TEXT, node TEXT, status TEXT, state_json TEXT,
     pid INTEGER, terminal TEXT, started_at TEXT, updated_at TEXT)
events(id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT, at TEXT, kind TEXT, node TEXT, data_json TEXT)
messages(id TEXT PRIMARY KEY, run_id TEXT, at TEXT)          -- les messages déjà appliqués (dédoublonnage)
missions(id TEXT PRIMARY KEY, project TEXT, milestone TEXT, captain TEXT, status TEXT, orders_json TEXT,
         budget_usd REAL, spent_usd REAL, report TEXT, started_at TEXT, updated_at TEXT)
costs(id INTEGER PRIMARY KEY AUTOINCREMENT, source TEXT, run_id TEXT, agent TEXT, unit TEXT, node TEXT, role TEXT,
      model TEXT, day TEXT, tokens_in INTEGER, tokens_out INTEGER, cache_read INTEGER, cache_write INTEGER,
      usd REAL, responses INTEGER, at TEXT)   -- une ligne par journal (source), attribution, modèle et jour
cost_sessions(path TEXT PRIMARY KEY, owner TEXT, mtime REAL)  -- chaque journal vu : son propriétaire, son instant
agents(name TEXT PRIMARY KEY, terminal TEXT, status TEXT, model TEXT, updated_at TEXT)  -- first-mate, captains, monitor
schema_version(version INTEGER)
```

Kinds d'événements : `run_started`, `node_started`, `node_result`, `worker_started`, `worker_report`, `question`,
`answer`, `action_done`, `gate`, `escalation`, `remedy`, `fact`, `decided_alone`, `run_finished`. Le dashboard ne lit
que ces tables.

### 7.1 Les coûts

Le monitor les mesure (sonde `probe_costs`, `[costs] transcripts`) dans les journaux de Claude Code ; le moteur n'y
touche pas. Chaque journal écrit depuis le premier run est rangé une fois par son premier prompt :
`run:<id>` (un worker : `--run <id> --unit <clé>`, `play the role <rôle>`), une adresse d'agent (`first-mate`,
`captain:...` : le pilotage, `run_id` vide), `shaping` (une session `/adze:shape` : chaque run ouvert par
`adze workspace` y a sa tranche, du `publish` précédent au sien) ou vide (étranger, jamais relu). Un journal dont
l'instant d'écriture change est rechiffré : ses lignes sont remplacées d'un bloc (`replace_costs`). Les sous-agents
d'une session comptent avec elle. Le dollar est un équivalent au tarif de l'API (`pricing.PRICES`) ; un modèle sans
prix garde ses tokens et un `usd` vide.

Le budget d'une mission (`budget_usd` de ses ordres) : la sonde `probe_budgets` tient `spent_usd` (ses runs et son
captain, `mission_spent`) et envoie au captain `mission.budget_warning` à 80 %, puis `mission.budget_spent`, une fois
chacun ; un budget dépensé fait refuser par `adze launch` tout nouveau run de la mission.

Le quota de Claude n'est pas un coût : global au compte, il ne s'attribue à aucun run. `adze statusline` le note, le
dashboard en fait une jauge (périmée au-delà de 45 minutes sans session d'adze).

## 8. La CLI (`bin/adze` → `adze/cli.py`)

| Commande | Qui | Fait |
|---|---|---|
| `adze launch <workflow> --project <p> [--issue N \| --request "..."] [--mode m] [--caller c]` | first-mate, captain | vérifie la capacité et le propriétaire, crée le run, l'ouvre dans un terminal Orca (`adze run <id>`) ; refuse en anglais avec la raison |
| `adze run <id>` | le terminal du run | joue le run jusqu'à sa fin ; sur un run `failed`, le remet d'abord sur son dernier état (le nœud où il était, sans rejouer les nœuds passés) et renvoie son escalade s'il était en gate |
| `adze resume <id>` | first-mate, captain | reprend un run `failed` dans un nouveau terminal Orca (`adze run <id>`), mêmes garde-fous que `launch` (un seul run vivant par issue) |
| `adze setup` | director (via `/adze:setup`) | crée `~/.adze/` et l'inscrit dans Orca comme dossier, ouvre la boîte `first-mate`, ouvre les terminaux du first-mate et du monitor dans `~/.adze/` (sauf s'ils sont vivants ; ils sont ceux de la machine, pas d'un projet) et les inscrit en base ; relançable sans risque |
| `adze report ...`, `adze ask ...` | un worker | envoie son rapport / sa question à son run |
| `adze remedy <run> <remède> [--node n] [--instruction t] [--role r] [--answer a] [--decided-alone] [--caller c]` | first-mate, captain | envoie un remède |
| `adze check [--as <adresse>]` | first-mate, captain | lit et acquitte sa boîte (`first-mate` ou `captain:<projet>:<milestone>`) |
| `adze status [--project p]` | tous | runs vivants, escalades ouvertes |
| `adze mission start\|report\|close --project p --milestone m` | first-mate, captain | une mission (ordres en bloc ```` ```toml # adze ```` du milestone) |
| `adze monitor` | le terminal du monitor | la boucle |
| `adze statusline` | Claude Code (`--settings` du first-mate et des captains) | note le quota de Claude dans `~/.adze/capacity/claude.json`, chaîne la statusline de l'utilisateur ; ne lève jamais |
| `adze dashboard [--port 7800]` | director | la page |
| `adze workflows` | tous | liste et valide les workflows (intégrés + `.adze/workflows/` du projet) |

Une escalade dont l'envoi échoue (boîte du propriétaire pas encore ouverte, Orca injoignable) ne tue pas le run : il reste
`escalated` et l'événement `escalation` porte `undelivered: true` et `error`. À chaque tour, le monitor relivre l'escalade
des runs `escalated` dès que l'envoi passe, une seule fois, et journalise `escalation_delivered` (`adze/escalations.py`).

## 9. Les quatre workflows intégrés

| Fichier | Famille | Ce qu'il fait | Ex-Ballet |
|---|---|---|---|
| `shape.yaml` | shaping | une demande ou une ligne de backlog → une feature prête (product, avis architect : taille S/M et points techniques) → gate `ready` → `publish_issues` | Workshop |
| `frame.yaml` | shaping | une capability ou une grosse demande → plusieurs features et leurs slices, par consensus product + architect (aller-retour plafonné), ADR stratégiques → gate `ready` → `publish_issues` | — |
| `build.yaml` | building | une issue → `worktree` → plan (architect) → gate `plan` → code (developer) → `proof` → `push` + `open_pull_request` → review (reviewer) → `wait_ci` → `merge` → `cleanup` | Rehearsal |
| `quick.yaml` | building | une issue → `worktree` → code (developer) → `proof` → `push` + `open_pull_request` → `merge` → `cleanup` | — |

## 10. Environnement et appelant

| Variable | Rôle |
|---|---|
| `ADZE_CALLER` | qui parle pour `launch`, `remedy`, `check` (défaut `first-mate`) ; `--caller` / `--as` la remplace. `launch` refuse un appelant qui n'est pas le propriétaire de l'issue |
| `ADZE_FAKE` | si posée, `bin/adze` branche `FakeCodeHost`, `FakeOrchestrator` et un store SQLite (`ADZE_DB`, sinon `:memory:`) : aucun appel à GitHub ni à Orca |
| `ADZE_HOME` | le dossier de la machine (défaut `~/.adze` : `config.toml`, `adze.db`, `orca-boxes.json`) |
| `ADZE_DB` | le chemin de la base |
| `ADZE_WORKER` | l'identité d'un worker pour `report` et `ask` (sinon `ORCA_DISPATCH_ID`) |
| `--project-dir` | le dossier du projet (défaut : celui que le registre de la machine inscrit pour `--project`, sinon le dossier courant) : config du projet et `.adze/workflows/` |

## 11. Multi-repo (`adze/scope.py`)

Un projet a une ou plusieurs entrées `[[repos]]` dans sa config : `name`, `path`, et optionnellement `role = "home"`
(le dossier de travail du shaping et du plan, ex. specs), `proof`, `project` (le repo GitHub `owner/repo` où ouvrir la
PR, défaut : le projet du run) et `url`. Sans `repos` : un seul repo, le dossier du projet.

- **Repos en jeu** (`context["in_play"]`, noms dans l'ordre de la config), résolus au premier nœud `for_each` : le bloc
  `repos = [...]` de l'issue ; corrigé par le rapport de l'architect (`data.repos`) ; sinon l'unique repo de code ;
  sinon escalade `repos.unknown`. Le repo `home` n'est jamais un repo de code sauf si l'issue le nomme.
- **Un état par repo** : `context["repos"][<nom>] = {branch, worktree, pr, pr_url, project, url}` ; la branche est
  `adze/<issue>-<slug>` dans chaque repo. Un rôle `for_each` travaille dans le worktree de son repo ; un rôle hors
  `for_each` (plan, shaping) dans le repo `home`, sinon le premier. Les actions lisent l'emplacement de `ctx.repo`.
- **`for_each: repos`** joue les repos en jeu, en suite, et s'arrête au premier échec ; si tous réussissent il rend le
  résultat commun (`done`, `approved`, `ok`). `build` et `quick` l'appliquent à `worktree`, `code`, `proof`, `publish`,
  `review`, `wait_ci`, `merge`, `cleanup` ; le plan se joue une fois (avant les worktrees : l'architect peut corriger
  `repos`).
- **Ne rejouer que le repo fautif** : quand un nœud `for_each` échoue sur X et que sa transition revient en arrière
  (`next` + `max`), `context["focus"] = [X]` ; tant qu'il n'est pas vide, les nœuds `for_each` ne jouent que ces repos ;
  il se vide quand le nœud fautif (`context["focus_node"]`) repasse en succès. Les remèdes `retry` et `send_back`
  portent `repo` (`adze remedy ... --repo X`) pour poser le même focus. Les clés d'unité (`<run>:<nœud>:<passage>:<repo>`)
  incluent le repo.
- `publish_issues` écrit dans le corps de chaque issue le bloc avec `repos` et `size` du draft ; `launch` lit `mode`
  dans ce bloc quand le champ `Mode` est absent.

## 12. Shaping en worktree

Le shaping travaille comme le building : jamais en place sur la branche par défaut du repo home. `shape` et `frame` jouent
`worktree` (repo home) → rôles (product, architect) dans ce worktree → `push` + `open_pull_request` (la PR des specs) →
gate `ready` (la relecture du propriétaire est la PR) → `merge` → `publish_issues` → `cleanup`. Les nœuds n'ont pas de
`for_each` : une action hors `for_each` joue le repo home, et `scope.resolve_in_play(..., family="shaping")` rend
`[home]` (sinon le premier repo), sans issue ni bloc.

- **Branche** : `adze/shape-<issue ou id court du run>-<slug>` (sans issue : le slug de la demande). La PR ne ferme rien.
- **Commits** : les rôles commitent leurs specs dans le worktree (un commit par feature), jamais de push.
- **Pas de numéros inventés** : un élément = une issue. Le fichier d'une feature est `features/<slug>.md` ; le draft porte
  `spec` (ce chemin). `publish_issues` met dans le corps de l'issue `Spec: https://github.com/<project>/blob/main/<spec>`
  avant le bloc, et garde `context["published"]` (key → numéro de l'issue) que le fait `run.done` lit.
- **Conflits au merge** : `merge` met d'abord la branche à jour : `git fetch`, et si `origin/<défaut>` n'est pas un
  ancêtre de la branche, `git rebase origin/<défaut>` puis `git push --force-with-lease` ; un conflit de rebase →
  `git rebase --abort` et résultat `conflict`. Dans `shape`, `frame`, `build` et `quick`, `conflict` → `escalate` (cause
  `merge.conflict`).
- **Fichiers d'index partagés** (ex. `features/README.md`) : rien de codé pour eux. Un projet les régénère par une action
  (`[actions.reindex] command = "..."`, qui commite le résultat) qu'il place dans son propre workflow
  (`.adze/workflows/shape.yaml`) avant `merge` ; sinon il ne les commite pas dans les branches de specs.

## 13. Du shaping au building

Le monitor observe et envoie des faits ; le first-mate (ou le captain) lance ; `launch` garde la capacité.

- **`run.done`** : à sa fin (`done`, `parked`, `failed`), un run envoie à son propriétaire (`routing.owner_of`) le fait `run.done` : `{run, workflow, family, status, project, issue, published}` (`published` : key -> numéro, posé par `publish_issues`). Un envoi qui échoue est journalisé (`run_done_undelivered`), le run garde son issue (`adze/finish.py`).
- **La règle** : `launch.workflow_for(issue, config)` : `workflow` du bloc ```` ```toml # adze ````, sinon la Size (champ, sinon `size` du bloc, sinon `M`) dans `[launch.by_size]` (`S = "quick"`, `M = "build"`).
- **La file** : `[queue]` (`field = "Status"`, `proposed`, `ready`, `publish_as = "proposed"`, `in_progress = ""`) ; un projet change le champ (`"Ballet status"`). **Le passage de `proposed` à `ready` est le seul déclencheur du building.** `publish_issues` pose `publish_as` (`proposed` par défaut, `ready` si le contexte du run ou la config le dit) sur chaque issue qu'elle crée ; le director les passe `ready` sur GitHub ; une issue écrite à la main passée `ready` part aussi. Port codeHost : `issues_with_field(project, field, value)` (issues ouvertes).
- **`adze next --project <p> [--issue N ...]`** : sans `--issue`, les issues ouvertes `ready` du projet sans run vivant ni terminé avec succès ; une lancée passe à `in_progress` si la config le définit ; une ligne par issue, `launched <run> (<workflow>)` ou `waiting: <raison de refus de launch>`. En mission active, le captain ne reçoit que les issues de son milestone, et ses ordres limitent les workflows (`adze/building.py`).
- **`issue.ready`** : sonde du monitor ; pour chaque projet connu (runs en base, plus le registre `[projects.<alias>]` de la config machine), un seul appel `issues_with_field` par tour, avec la file (`[queue]`) de la config du projet lue dans son dossier ; une issue `ready` sans run vivant ni terminé fait `issue.ready` à son propriétaire, une fois par essai (clé = nombre de runs de l'issue ; journal `issue:<projet>#<n>`), donc re-signalée si elle redevient `ready` après un échec.
- **`issue.unblocked`** : même sonde, sur ces mêmes issues `ready` en attente ; quand les bloqueurs, ouverts au tour précédent, sont tous fermés, un fait au propriétaire, une seule fois (dédoublonné en base sur le run publieur).

## 14. Shaping interactif (hors moteur)

`/adze:shape` (skill `shape`) cadre en direct dans la session du director, sans run joué ni moteur. Deux commandes, deux petits modules :

- **`adze workspace "<sujet>"`** (`adze/workspace.py`) : `actions.worktree` sur le repo home (branche `adze/shape-<id court>-<slug>`), puis inscrit en base un run `shape` en mode `interactive`, `running`, sans pid ni terminal (le monitor ne le juge donc pas mort), avec ses événements `run_started`, `node_started`, `action_done`, `node_result` ; affiche l'id et le chemin du worktree. Un workspace par sujet, autant que l'on veut en parallèle.
- **`adze publish <id> --drafts <fichier>`** (`adze/publish.py`) : sur l'état du run, joue `push`, `open_pull_request`, `merge`, `publish_issues`, `cleanup` (les actions de §5), chacune journalisée comme par un run et notée par `action_done` (clé `<run>:<action>:1`) : relancée après une erreur, elle reprend où elle s'était arrêtée, sans repousser ni rouvrir la PR. Une action qui échoue (conflit, PR, merge) arrête la publication avec la raison en anglais et met le run `failed` ; le succès le met `done`. Les issues sont publiées comme le fait `publish_issues` ; l'avis de l'architect vient d'un sous-agent de la session, jamais du run.
