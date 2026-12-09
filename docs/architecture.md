# Architecture V2 — le contrat

> Ce document est **le contrat** entre les modules. La vision (le pourquoi) est dans `docs/vision.md`. Un module
> implémente ce qui est écrit ici ; s'il lui faut changer le contrat, il le dit dans son rapport au lieu de l'inventer.
> Le plugin s'appelle **runwright** depuis 0.6.0 (nom de travail *adze* avant : `runwright/`, `bin/runwright`,
> `.runwright/`, `~/.runwright/`, `plugin.json`, `RUNWRIGHT_*`). Un bloc ```` ```toml # adze ```` d'une issue ou d'un
> milestone écrit avant le renommage est encore relu.

## 1. L'arbre du repo

```
.claude-plugin/plugin.json      name "runwright"
plugins/runwright-shape/        le second plugin du marketplace, « shape light » (ADR 0005, §14) : `plugin.json` (name
                                "runwright-shape", sans `version` : chaque commit en est une), son seul fichier propre
                                `skills/shape-light/SKILL.md`, et des liens symboliques relatifs, jamais des copies,
                                vers `runwright`, `config`, `philosophy` et `skills/{product,architect,ux,ddd}`, et `cli`
                                vers `bin` (claude.ai refuse un plugin qui a un dossier `bin/`)
bin/runwright                   le point d'entrée du CLI : python3, ajoute la racine du repo au sys.path
bin/runwright-launcher          le lanceur copié dans ~/.local/bin/runwright : exécute le bin/runwright de la version la
                                plus haute du cache de Claude Code (autonome, aucun import de runwright)
config/default.toml             la configuration par défaut (rôles, niveaux de confiance, charters, capacité, défauts)
workflows/*.yaml                les workflows intégrés : shape, frame, build, quick, strict-quick, heal, qualify, spike
philosophy/values.md            la couche plugin de la philosophie du director : ses valeurs par défaut (§5) ; hors de
                                `skills/`, Claude Code ne charge rien de `philosophy/` comme un skill
philosophy/meditations/*.md     la couche plugin de ses méditations : celles de départ
philosophy/rules/R-*.md         la couche plugin de ses règles, rangées par set (`tdd`, `bdd`, `ddd`, `clean-code`, `ux`)
skills/<nom>/SKILL.md           rôles (product, architect, developer, diagnoser, reviewer), agents (first-mate, captain),
                                guides de conception (ddd, ux), setup, upgrade, init-project
runwright/
  yamlish.py                    parseur du sous-ensemble YAML (blocs indentés seulement)
  workflow.py                   charge et valide un workflow -> Workflow (graphe) ; trouve ses fichiers par couche (plugin < machine < projet)
  blocks.py                     les briques d'un workflow pour le Shipyard : actions (plugin, projet), rôles de la config effective, gates, fins
  commands.py                   les commandes du director pour le Shipyard : les slash commands (en-tête `usage` / `examples` des skills), les commandes du terminal (`examples=` de leur déclaration dans la CLI)
  shipyard.py                   le Shipyard : les workflows d'un périmètre (couche, validité, YAML, dessin, marque *uncommitted*) et ses briques (`blocks`) en lecture ; `check` (verdict d'un texte) et `save` (écrit un fichier de workflow de la machine ou du projet, jamais git ni GitHub) ; `load_file` donne le verdict de `runwright workflows` (ADR 0005)
  engine.py                     le run : exécute bêtement un workflow (budget de 500 lignes avec ses satellites, `tests/test_engine_budget.py` ; n'importe ni GitHub ni Orca)
  scope.py                      logique pure du multi-repo : repos en jeu, focus, repo home, emplacements (§11)
  units.py                      les unités d'un nœud (par repo ou par branche) et leur combinaison
  issue_block.py                lit et écrit le bloc ```` ```toml # runwright ```` d'une issue ou d'un milestone
  drafts.py                     le format des issues publiées (ADR 0005) : drafts d'un JSON ou du bloc ```` ```json # runwright-drafts ````, ordre des dépendances, corps, valeur de file ; logique pure, que `publish_issues` et `runwright drafts` partagent
  triggers.py                   la table `[triggers]` : quel workflow le statut d'une issue démarre (`resolve`, `route_for`, `errors`) ; le moteur ne l'importe pas (§13)
  rework.py                     le retour du director (`rework`) : le run qu'il rejoue et ses commentaires comme consigne ; le moteur ne l'importe pas (§13)
  messages.py                   enveloppes : Message, Report, Escalation, Remedy ; leur (dé)sérialisation
  actions.py                    les actions déterministes intégrées, par nom
  roles.py                      la table des rôles (skill, cli, modèle, résultats permis) et le prompt d'un tour
  philosophy.py                 la philosophie du director en couches : valeurs, règles, méditations ; la section du
                                prompt (§5)
  instructions.py               la résolution d'un rôle couche par couche (core, method, extends), les fichiers
                                d'instructions d'un projet et leur empreinte
  isolation.py                  les variables qui séparent les runs parallèles d'un projet : slot et ports (§10)
  config.py                     lit config/default.toml + ~/.runwright/config.toml + <projet>/.runwright/config.toml (fusion) ;
                                le registre des projets de la machine (`[projects.<alias>]` : `project`, `path`)
  config_file.py                le fichier de config commenté : chaque réglage des défauts (leur texte), ajouté en commentaire
                                à un fichier de projet ou de la machine
  routing.py                    la règle unique d'adresse (§6), les agents qui jugent
  dock.py                       le quai : état de la machine avant un upgrade, ses transitions (§8.4)
  launch.py                     la commande de lancement (capacité, propriétaire, Blocked by, confiance) ; missions
  trust.py                      les niveaux de confiance et la politique de chaque gate, résolus au lancement (§4.1)
  filing.py                     `runwright file-issue` sans observation : une issue ordinaire, de tout type
  defects.py                    `runwright file-issue` : signature, dédoublonnage, récidive, gabarit (§8.2)
  release.py                    la release au merge : les fragments de `changes/` deviennent une version (§8.3)
  monitor.py                    la boucle du monitor : deux cadences (§8), ses sondes (§13)
  round_cache.py                les lectures du code host d'un tour du monitor, faites une fois : une liste d'issues ouvertes par projet
  costs.py                      le coût des sessions : workers d'un run, shaping interactif, pilotage (§7.1)
  transcripts.py                lit les journaux de Claude Code (~/.claude/projects) : premier prompt, réponses, marques
  pricing.py                    le prix d'une réponse au tarif de l'API, ses tokens par type
  quota.py                      le quota de Claude (fenêtres 5 h / 7 j) noté par `runwright statusline` ; sa lecture
  escalations.py                livraison d'une escalade ; relivraison des non livrées
  machine.py                    `runwright setup` : ~/.runwright, le lanceur, boîte et terminal du first-mate, terminaux
                                du monitor et du dashboard
  upgrade.py                    `runwright upgrade` : gardes, verrou, version, fichiers de config complétés, notification
                                (ou redémarrage) des agents, relance du dashboard et du monitor, notes de release
  capacity.py                   les couloirs par famille : combien, de quelle couche, qui les occupe, ce qui est refusé (§8.5)
  doctor.py                     `runwright doctor` : le contrôle de santé, en lecture seule, de la machine et des projets
  doctor_report.py              son dernier rapport, `~/.runwright/doctor.json` : écrit par la CLI et le monitor, lu par le
                                dashboard (ADR 0003)
  waiting_snapshot.py           les issues prêtes qui attendent de démarrer, `~/.runwright/waiting.json` : écrit par le
                                monitor, lu par le dashboard (ADR 0007)
  effective.py                  `runwright config --effective` : la config couche par couche, ce qu'un lancement résoudrait
  cli.py                        les sous-commandes de bin/runwright
  ports/code_host.py            Protocol CodeHost + dataclasses
  ports/orchestrator.py         Protocol Orchestrator + dataclasses
  ports/event_store.py          Protocol EventStore + dataclasses
  adapters/fake_code_host.py    en mémoire
  adapters/github.py            par `gh` (subprocess)
  adapters/fake_orchestrator.py en mémoire, scriptable (réponses de workers programmées)
  adapters/orca.py              par `orca` (subprocess)
  adapters/sqlite_store.py      SQLite ; `:memory:` sert de fake
  dashboard/server.py           http.server, lecture seule de la base, 127.0.0.1 ; seules écritures : le quai (§8.4) et, par le fournisseur `shipyard` de l'appelant, `POST /api/shipyard/check` (le verdict d'un texte) et `/save` (le fichier d'un workflow : la seule chose que le serveur fait écrire, jamais de commit) ; quatre lectures hors base : `GET /api/shipyard/workflows`, `/workflow`, `/blocks` et `/commands`, que rend le même fournisseur
  dashboard/box_office.py       la page Coûts : runs (workflow, rôle, modèle, distribution, jour, top) et pilotage
  dashboard/programme.py        le programme d'une mission : les drafts de sa préparation, les issues de son milestone et de sa navigation
  dashboard/run_list.py         la liste de la page Workflows : les runs d'un périmètre filtrés, comptés et paginés en SQL
  dashboard/at_work.py          qui tient un run vivant (agent, script, celui qui décide), déduit sans rien enregistrer (ADR 0003, 0004)
  dashboard/issue_cost.py       ce qu'a coûté une issue sur tous ses runs, par rôle, clé projet + issue (ADR 0003, décision 5)
  dashboard/index.html          la page (la Scène reprise)
tests/test_*.py                 unittest, `python3 -m unittest discover -s tests`
```

Règles de code (rappel d'AGENTS.md) : Python 3.15, bibliothèque standard seulement ; fonctions publiques lisibles
comme une histoire ; messages affichés en anglais ; docstrings, commentaires, noms de tests en français.

## 2. La grammaire des workflows

En-tête : `name`, `family` (`shaping` | `building`), `input` (`issue` | `request` | `issue_or_request`: `frame`, which starts from an issue with its title and body as the request, or from a request), `start`, `nodes`. Optionnels :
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

**Les trois couches.** Un workflow se trouve par son nom dans `workflows/` du plugin, dans `~/.runwright/workflows/`
(la machine ; `RUNWRIGHT_HOME/workflows/`) et dans `<projet>/.runwright/workflows/`, dans cet ordre : plugin < machine <
projet, la couche la plus haute remplace celles du dessous. `workflow.layered(project_dir)` rend un `WorkflowFile(name,
layer, path, overrides, overridden_by)` par fichier ; `discover(project_dir)` n'en garde que les gagnants et c'est lui
que lisent le lancement, `[triggers]`, la mission, le graphe du dashboard et `runwright workflows`. Seul `workflow.py`
connaît les couches : le moteur n'y change rien. Le dossier de la machine n'est jamais créé, et un projet dont
`.runwright/workflows` est celui de la machine (le home comme dossier courant) n'ajoute pas de couche projet. Un
workflow de la machine est validé avec la config de la machine (plugin < machine), jamais celle d'un projet : il ne
peut pas utiliser l'action ou le rôle qu'un projet est seul à déclarer.

Sous-ensemble YAML (`yamlish.py`) : mappings et listes `- ` en blocs indentés par espaces ; scalaires : chaînes nues
ou entre guillemets, entiers, `true`/`false` ; commentaires `#` ; chaînes multilignes `|`. Refusé avec numéro de
ligne : tabulations, `{`, `[`, ancres, tags, documents multiples. `parse(text) -> dict | list`.

## 3. Les messages (`runwright/messages.py`)

Tout ce qui circule est un `Message` : `id: str`, `sender: str`, `to: str` (une adresse, §6), `kind: str`,
`body: dict`, `at: str` (ISO). Les `kind` :

| kind | De → à | body |
|---|---|---|
| `report` | worker → son run | `{"result": "done", "summary": "...", "data": {...}}` (`data` optionnel) |
| `question` | worker → son run | `{"to": "<rôle>" \| "owner", "question": "...", "ask_id": "<id pour répondre>"}` |
| `answer` | run/propriétaire → worker | `{"ask_id": "...", "answer": "..."}` |
| `escalation` | run → propriétaire | `Escalation` : `{"item", "run", "node", "cause", "context", "tried": {...}, "recommendation"}` |
| `remedy` | propriétaire → run | `{"remedy": "<nom>", "node": "<nœud>"?, "instruction": "..."?, "role": "..."?, "answer": "..."?, "decided_alone": bool}` |
| `fact` | monitor → adresse | `{"fact": "<nom>", "subject": "...", "detail": {...}}` (ex. `pr.merged`, `ci.red`, `worker.dead`, `run.dead`, `mission.orders_reloaded` envoyé par `mission reload`, `note` envoyé par `tell`) |
| `wake` | monitor → agent (terminal) | texte seul, jamais en boîte |

Les faits du quai (§8.4, expéditeur `dock`) : `machine.docking` (`by`, `at`, `park_gated`, `live`, `parked`) au
first-mate et aux captains inscrits `running` ; `machine.docked` (`since`, `by`) au first-mate seul ; `machine.sailing`
(`by`, `relaunched` [{run, owner}], `not_relaunched` [{run, reason}]) au first-mate et aux captains. L'appelant d'un
`dock` ou d'un `sail` n'est pas prévenu.

Remèdes (`remedy`) : `answer`, `retry`, `send_back`, `consult`, `reask`, `resume`, `rerun_ci`, `park`, `override`,
`approve`, `revise` (ces deux derniers répondent à un gate). Causes réservées en plus de `<nœud>.<résultat>` et
`<nœud>.loop` : `question` (un worker demande au propriétaire), `gate.<nom>`, `worker.dead`, `action.error`,
`issue.unreadable` (l'issue du run n'a pas pu être lue au premier nœud `for_each` : GitHub en panne ou limité ; `retry` la relit),
`integrity` (toujours au director).

## 4. Le run (`runwright/engine.py`)

```python
class Run:
    def __init__(self, workflow, state, ports: Ports, actions, roles, clock=time.time): ...
    def play(self, wait: bool = True) -> str:   # joue jusqu'à une fin ; rend le statut
```

`Ports` est un dataclass `(code_host, orchestrator, store, config)`. `RunState` (dataclass, sérialisé en JSON dans
la base) : `id, workflow, family, project, issue (int|None), request (str|None), mission (str|None), owner
(str|None : à qui vont ses escalades, posé par `launch`, qui l'a déjà calculé pour ses gardes), trust (le niveau de confiance), gates (dict[str, str] :
la politique de chaque gate, figée au lancement), node, status, passes: dict[str,int], context: dict,
waiting: dict|None, history: list[dict]`.

- `clock` (secondes) est injectable : les tests avancent le temps sans attendre.
- `passes` compte les passages par nœud (`passes["build"]`) et, pour un retour plafonné par `max`, par résultat
  (`passes["proof.red"]`) ; dépasser `max` escalade `<nœud>.loop`.
- `waiting` (le pas en cours, `None` entre deux pas) : `{"units": [...], "escalation": {"cause", ...} | None,
  "consult": {"worker", "role"}?}`. Une unité : `{"node", "repo", "result", "worker", "relay", "rounds", "nudges",
  "active_at"}`, une par worker, par repo (`for_each`) ou par branche (`parallel`).

Un `report` ou une `question` est rattaché à son unité par la seule clé `unit` de son corps (celle du prompt du worker,
`<clé>:relay` pour le worker d'un relais, `<run>:<nœud>:<passage>:consult` pour une consultation) : sans clé, ou avec la
clé d'un passage précédent, le message est journalisé en `fact` (`ignored`) et sans effet.
Exception : la réponse d'un relais (`<clé>:relay`) arrivée après son nœud est journalisée en `answer` (`late`) et jointe
à l'escalade ouverte (`late_answers`). Le nom de l'expéditeur ne
sert plus à l'apparier.

Statuts : `running`, `waiting` (un worker, un gate, un remède), `escalated`, `done`, `parked`, `failed`.

L'histoire de `play()` :
1. lire le non-lu de sa boîte (`orchestrator.check(address)`, qui ne consomme pas) ; pour chaque message jamais
   journalisé (`store.seen`) : l'appliquer, le journaliser (`store.record_message`), l'acquitter (`orchestrator.ack`) ;
2. tant que le statut est `running` : jouer le nœud courant, sauvegarder (`store.save_run`) après chaque pas ;
3. surveiller le silence des workers ; si le run attend et que sa boîte est vide : avec `wait=True`,
   `orchestrator.check(address, wait=True, timeout=<prochaine échéance de silence>)` puis retour en 1 ; avec
   `wait=False`, `play` rend le statut (les tests jouent ainsi pas à pas). `runwright run <id>` appelle `play()` et boucle
   donc jusqu'à `done`/`parked`/`failed`. Un run relancé reprend sur son état sauvegardé ; un run qui plante est
   noté `failed` et se reprend de même.

Le protocole, dans le run et jamais dans le YAML : relais des questions (une `question` à un rôle → un tour de ce
rôle avec la question, puis `answer` au demandeur : le rapport relayé passe son `summary`, et son `data.repos` ne fait
qu'élargir `in_play`, aux seuls repos qui ont déjà un worktree dans le run, §11 ; pendant ce relais, la même question
redemandée est seulement journalisée, une autre est refusée au demandeur (réponse « Not relayed »), son rapport
`blocked` est retenu, et c'est le worker du relais dont le silence est surveillé (relance, puis `worker.dead` avec le
rapport retenu) ;
à `owner` → escalade `question`) ; plafond de tours (config
`max_exchange_rounds`) ; relance d'un worker silencieux (`reask`, `resume`) ; idempotence : une action d'un pas
(clé `<run>:<nœud>:<passage>`, suivie de `:<repo>` pour un `for_each` et de `:<action>` quand le nœud en enchaîne
plusieurs) déjà notée `action_done` dans le journal n'est pas rejouée, son résultat est relu ; un résultat `wait`
n'est pas noté (l'action est rejouée au prochain réveil) ;
`decided_alone` d'un remède est journalisé et posé sur l'issue (champ ou commentaire).

Gates : le run lit la politique figée de chaque gate dans `state.gates` (`ask` | `skip` | `park` ; un gate absent
attend, `ask`). `ask` → escalade `gate.<nom>` au propriétaire, attente d'un remède `approve`/`revise` ; la consigne
d'un `revise` va au nœud qui reprend. Dans une mission, le propriétaire est le captain. Un rapport peut **serrer** les
gates qui restent (`data.gates`, ex. `{"merge": "ask"}` : skip < park < ask), jamais les desserrer ; le run journalise
`gates`.

### 4.1 La confiance (`runwright/trust.py`)

Un niveau de confiance est une table de politiques, `[trust.<niveau>]` : livrés `full` (`"*" = "skip"`), `review`
(`"*" = "skip"`, `merge = "ask"`), `supervised` (`"*" = "ask"`) ; un projet en ajoute ou y déroge. La politique d'un
gate dans un niveau : la plus précise gagne, `"<workflow>.<gate>"` (ou la table `[trust.<niveau>.<workflow>]`), puis
`<gate>`, puis `"*"`, sinon `ask`. Rien à lister : seules les exceptions s'écrivent.
Le défaut livré est `[trust] default = "review"` : le merge attend le director ; un projet (`[trust]`) ou une issue
(champ `Runwright Trust`) desserre s'il le veut.

`launch` résout tout une fois et le fige dans le run (`state.trust`, `state.gates`, journalisés dans `run_started`) :

```
niveau  = champ `[fields] trust` de l'issue | `trust` des ordres de la
          mission | [trust] default            (couches de config : plugin < machine < projet < `[config]` des ordres)
gates   = politique(niveau, workflow, gate) pour chaque gate du workflow
        < `gates = { merge = "ask" }` du bloc de l'issue
        ⊓ --trust <niveau> et --gate <gate>=<politique> du lanceur : ils ne font que serrer
pendant le run : un rapport ne fait que serrer
```

Seul le director desserre : en éditant l'issue ou la config. Les anciens noms sont relus : `assisted` → `supervised`,
`autopilot` → `full` (issue, bloc, et l'état d'un run d'avant 0.8.0 relu par la base). Un run de shaping interactif a
le niveau `interactive`.

Le contexte d'un run (`state.context`) porte ce que les actions et les rôles se passent : `repos` (un état par
repo, §11), `in_play`, `focus`, `repo_path`, `reports` (le dernier rapport par nœud), `drafts` (issues proposées par le shaping), `slot`, `port_base`,
`ports_per_run` (§10).

## 5. Actions (`runwright/actions.py`) et rôles (`runwright/roles.py`)

Une action : `def name(ctx: ActionContext) -> ActionResult` ; `ActionResult(result: str, data: dict)`. Le registre
`ACTIONS: dict[str, callable]`. `ActionContext` donne `state`, `ports`, `config`, `repo` (pour `for_each`). Intégrées :
`worktree` (branche `<préfixe>/<issue>-<slug>`, voir ci-dessous, + worktree via orchestrator), `proof` (la commande `proof` du projet dans le
worktree, `ok`/`red`), `push` (git push de la branche ; elle joue tous les repos en jeu, focus ou non), `open_pull_request` (réutilise une PR existante), `wait_ci`
(`ok`/`red`/attente d'un fait `ci.*` ; `conflict` sur une PR en conflit, que les workflows envoient au nœud `resolve` :
le developer y merge la branche par défaut ; sans aucun check après `[ci] grace_seconds`, `no_checks`, qui escalade,
sauf si le repo se déclare sans CI par `ci_required = false`, ou le projet par `[ci] required = false` ;
`unknown_mergeable` si GitHub ne dit pas la mergeabilité ; elle joue tous les repos en jeu, focus ou non), `merge` (rien si déjà mergée ; `conflict` sur une PR en conflit avec sa base ; `base_modified` si la base bouge pendant
le merge : la branche est d'abord remise à jour et poussée), `publish_issues` (crée les `drafts` du
contexte, avec type, taille, milestone et *Blocked by* ; idempotent par titre), `comment_report` (le dernier rapport
sur l'issue), `mark_verdict` (pose sur l'issue le label `verdict:<verdict>` du dernier rapport, à la place de tout autre
`verdict:*` ; un verdict absent ou hors de `pursue`, `reshape`, `not yet`, `drop`, `director decides` lève une erreur :
le run escalade `action.error`), `mark_outcome` (la même chose pour le label `outcome:<outcome>` ; l'`outcome` du rapport est `confirmed`, `refuted` ou `inconclusive`), `comment_source` (poste sur la source du Spike, clé `source` de son bloc, `Spiked in #<spike>: <outcome> — <lien de la branche>`, une seule fois, sans toucher à ses labels ni à son statut ; sans source, `skipped` ; une source qui n'est pas un numéro d'issue lève une erreur : `action.error`), `close_issue` (ferme l'issue du run ; rejouée, sans effet ; sans issue, `skipped`), `cleanup` (retire le worktree ; `red`, sans le retirer, s'il porte des commits sur aucun remote et que son
HEAD n'est pas le dernier poussé, noté dans l'emplacement du repo, `pushed` : seul le propriétaire les pousse ou les
abandonne). Un projet ajoute une action par une commande : config
`[actions.<nom>] command = "..."` (code de sortie 0 → `ok`, sinon `red`).

**Noms de branche** (`runwright/branches.py`) : `<préfixe>/<issue>-<slug>`, le slug tiré du titre de l'issue (ASCII,
minuscules, 40 caractères au plus). Le préfixe d'un building vient de la table `[branches]`, un préfixe par type d'issue,
en couches comme `[trust]` et fusionnée clé par clé : `Feature` → `feat`, `Bug` → `fix`, `Task` → `chore`, `Spike` →
`spike`, `Capability` et `Opportunity` → `shape` ; `"*"` (`chore`) pour une issue sans type ou d'un type absent. Un
shaping (`family: shaping`, et `runwright workspace`) est toujours `shape/`. Une branche déjà créée garde son nom. Un
préfixe est fait de lettres, chiffres, `.`, `_`, `-` et `/` intérieurs, et reste un nom de ref git (ni `..`, ni `/` ou `.`
au bord, ni `-` en tête) : sinon `worktree` escalade avant de rien créer, et `doctor` rend un contrôle `branches` en
échec avec la clé, la valeur et la couche.

**Une limite de débit de GitHub est transitoire** : l'adapter lève `RateLimited` (`until`, epoch), jamais `GitHubError`
(§13, port codeHost). `actions.registry(config)` enveloppe chaque action d'une politique, `_patient`, dans le seul process
du run (`runwright publish`, qu'un agent attend, joue `plain_registry(config)` : la limite y échoue aussitôt, avec l'heure
de sa fin) : quand la fin de la limite tombe dans `[github] rate_limit_wait_seconds` (900 par défaut : un run n'est jamais
sourd à sa boîte plus de quinze minutes), l'action journalise `rate_limited` (`{action, until}`), dort jusqu'à `until`
puis se rejoue une fois (GitHub refuse avant d'agir, et les actions sont rejouables). Une limite plus lointaine, ou qui
revient, part telle quelle : le run escalade `action.error`, dont le message dit à quelle heure `retry`.

Un rôle (config `[roles.<nom>]`) : `skill`, `cli` (`claude` par défaut), `model`, `results` (liste permise),
`writes` (périmètre, texte pour le prompt). `roles.prompt(role, state, node, instruction) -> str` dit : le skill à
charger, l'élément (issue/demande), le nœud, ce qu'il faut lire, la consigne, les
rapports utiles, et **comment rendre** :
`runwright report --result <r> --summary "..." [--data-file f.json]`, `runwright ask --to <rôle|owner> "question"`.

**Le core et la méthode d'un rôle** (`runwright/instructions.py`, ADR 0002). Le **core** est le skill,
`skills/<skill>/SKILL.md` : ce qu'un autre nœud ou le moteur lit ; aucune couche ne le remplace. La **méthode**,
`skills/<skill>/method.md`, est sa façon de travailler. Les couches au-dessus du plugin, la machine
(`~/.runwright/roles/`) puis le projet (`<projet>/.runwright/roles/`), portent des fichiers nommés par le **rôle** :
`<rôle>.override.md` remplace la méthode, `<rôle>.extend.md` s'y ajoute, et `<rôle>.md` est lu comme un ajout.
`role_files(role, skill, project_dir)` rend, dans l'ordre de lecture : le core ; une seule méthode (l'override du
projet, sinon celui de la machine, sinon celle du plugin ; un skill sans `method.md` n'a pas de méthode du plugin) ;
puis les ajouts, de la machine au projet, `<rôle>.md` avant `<rôle>.extend.md`. Sans fichier de couche, le prompt ne
nomme que la méthode du plugin ; sinon il liste chaque fichier hors core et dit la préséance : le core, les chartes,
les gates et la confiance gagnent toujours, puis le projet, la machine, le plugin.

**La philosophie du director** (`runwright/philosophy.py`, ADR 0002). Trois sortes de textes markdown, en couches :
plugin (`philosophy/` à la racine du plugin) < machine (`~/.runwright/philosophy/`) < projet
(`<projet>/.runwright/philosophy/`). `values.md` (les valeurs, en entier : celles des couches s'empilent, chacune sous
le nom de la sienne ; un `values.md` dont le front matter dit `off: true` écarte les valeurs des couches plus faibles,
et son texte, s'il en a un, est lu à leur place, à la différence d'une règle), `rules/<id>.md`
(une règle, dont l'id est le nom du fichier, `R-<kebab>` ; front matter `roles`, absent : tous les agents, `first-mate`
et `captain` compris, et `set`, ci-dessous) et `meditations/<id>.md` (front matter `line` et `when`, parmi les moments `start`, `scope`,
`ask`, `blocked`, `red`, `report`). Le front matter est un bloc plat entre deux lignes `---` : `clé: valeur`, la valeur
étant `true`, `false`, une liste `[a, b]` ou une chaîne. Un bloc non fermé ou une ligne sans `: ` laisse le fichier
dehors, comme une règle dont le nom n'est pas un id. Les règles et les méditations se fusionnent par id : le fichier
de la couche la plus forte remplace celui d'une plus faible, et `off: true` retire l'id (les projets qui n'ont pas ce
fichier le lisent toujours). `philosophy.section(role, project_dir)` rend la section du
prompt, juste après ce qu'il faut lire : la préséance, les valeurs, les règles du rôle en entier, puis les méditations
listées par moment, chemin et ligne seulement (le core de chaque agent dit de les ouvrir à ce moment). Sans aucun
texte, pas de section. Quand `runwright doctor` ne trouve rien à redire, sa ligne `ok` résume la couche contrôlée
(`philosophy.layer_summary`) : `values, 2 rule(s), 1 meditation(s)` (`values, ` seulement avec un `values.md`) ; sans
texte à elle, `none of its own, inherits the plugin's` (ou `the machine's`, la plus proche couche plus faible qui en a) ;
`no philosophy` quand toutes sont vides.

**Les sets de règles.** Une règle qui porte `set` (`tdd`, `bdd`, `ddd`, `clean-code` ou `ux`, `philosophy.SETS`) n'est
lue que si le projet liste ce set dans `[philosophy] sets` (config fusionnée, `[]` par défaut ; `philosophy.sets`), ou
si le rôle le lit toujours (`philosophy.ALWAYS` : `clean-code` pour le reviewer, `tdd` pour le diagnoser) ; un autre
nom de set n'est jamais lu. Son titre dans la section le dit : `### Rule <id> (<couche>, set <set>)`. Une règle sans
`set` ne dépend que de `roles`. `runwright doctor` avertit quand l'`AGENTS.md` d'un repo du projet nomme un set que la
config ne liste pas (`philosophy.unlisted_sets`).

## 6. Adresses et routage (`runwright/routing.py`)

Adresses : `run:<id>`, `first-mate`, `captain:<projet>:<milestone>`, `director` (le first-mate la porte).
`owner_of(store, code_host, project, issue, mission_id=None) -> str` : le captain de la mission active qui contient l'issue, sinon
`first-mate`. Un run sans issue (un shaping) va au captain s'il est rattaché à la mission active (`mission_id`) : c'est le cas
quand le captain l'a lancé (`runwright launch`), et ses ordres (workflows autorisés, budget) s'appliquent alors.
`address_for_fact(store, code_host, fact) -> str` : sujet → issue → run vivant de l'issue (`store.live_run_for_issue`) → sinon
`owner_of` ; un fait de machine ou de projet → `first-mate`. Un run sans issue est joint par ses workers (le registre
worker → run de l'orchestrator).

## 7. La base (`adapters/sqlite_store.py`, fichier `~/.runwright/runwright.db`, env `RUNWRIGHT_DB` pour le changer ; `SqliteStore(path).close()` ferme la connexion)

```sql
runs(id TEXT PRIMARY KEY, workflow TEXT, family TEXT, project TEXT, issue INTEGER, request TEXT,
     mission TEXT, owner TEXT, mode TEXT, node TEXT, status TEXT, state_json TEXT,   -- mode : le niveau de confiance
     pid INTEGER, terminal TEXT, started_at TEXT, updated_at TEXT,
     title TEXT)   -- le titre de l'issue lu au lancement (`context["title"]`) ; NULL pour une demande ou un run plus ancien
events(id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT, at TEXT, kind TEXT, node TEXT, data_json TEXT)
messages(id TEXT PRIMARY KEY, run_id TEXT, at TEXT)          -- les messages déjà appliqués (dédoublonnage)
missions(id TEXT PRIMARY KEY, project TEXT, milestone TEXT, captain TEXT, status TEXT, orders_json TEXT,
         budget_usd REAL, spent_usd REAL, report TEXT, started_at TEXT, updated_at TEXT,
         issues_json TEXT)   -- les issues du milestone : [{number, title, state, blocked_by}] ; NULL se lit []
costs(id INTEGER PRIMARY KEY AUTOINCREMENT, source TEXT, run_id TEXT, agent TEXT, unit TEXT, node TEXT, role TEXT,
      model TEXT, day TEXT, tokens_in INTEGER, tokens_out INTEGER, cache_read INTEGER, cache_write INTEGER,
      usd REAL, responses INTEGER, at TEXT)   -- une ligne par journal (source), attribution, modèle et jour
cost_sessions(path TEXT PRIMARY KEY, owner TEXT, mtime REAL)  -- chaque journal vu : son propriétaire, son instant
instruction_texts(hash TEXT PRIMARY KEY, content TEXT)  -- migration 5 : chaque version d'un fichier d'instructions, une fois
agents(name TEXT PRIMARY KEY, terminal TEXT, status TEXT, model TEXT, updated_at TEXT)  -- first-mate, captains, monitor
schema_version(version INTEGER)
```

Kinds d'événements : `run_started`, `node_started`, `node_result`, `worker_started`, `worker_report`, `question`,
`answer`, `action_done`, `gate`, `escalation`, `remedy`, `fact`, `decided_alone`, `rate_limited` (`{action, until}`, §5), `run_finished`, `dock` (les
transitions du quai, §8.4, sur le journal `machine` : `{state, by, park_gated, parked}`). Un `worker_report` porte
`result`, `summary`, `repo` et, à plat avec eux, les `data` du rapport telles quelles, pour tout rôle (les trois
premières gagnent) : le `rules_broken` d'un rejet du reviewer se lit là. Le dashboard ne lit que ces
tables et, hors de la base, deux fichiers à côté d'elle ou dans `~/.runwright/` (le quota, §7.1, et le quai) ; la config
des couloirs lui est donnée par son appelant (§8.5).

`missions.issues_json` (le champ `issues` du dict mission, dans l'ordre du milestone, `state` : `open` ou `closed`) est
noté par `mission start` (un échec de GitHub sur cette lecture ne refuse rien : la liste reste vide), par `mission
reload` et par la sonde `probe_milestones` du monitor (chaque mission active, au plus toutes les `[monitor] milestone_interval_seconds`,
300 par défaut ; la requête ne lit que `number`, `title`, `state`, `url` et les bloqueurs ; la mission n'est
resauvegardée que si la liste a changé, aucun fait n'est envoyé ; une erreur de GitHub garde la liste). Le dashboard en
tire le programme d'une mission : drafts, puis issues du milestone, puis issues des runs building encore absentes.

`runs.title` (migration 4) est écrit par `save_run` depuis `context["title"]`, que `launch` pose avec le titre de l'issue
qu'il lit déjà ; le dashboard ne lit jamais GitHub. `runwright dashboard` ouvre une fois la base par `SqliteStore` (ce
qui la migre) avant de la servir en `mode=ro`.

**L'empreinte des instructions** (`runwright/instructions.py`, ADR 0002) : le `run_started` d'un run lancé ou d'un shaping interactif porte
`instructions = {hash, files: [{path, hash}]}`. `path` est `<couche>:<chemin dans la couche>`, jamais un chemin
absolu : `plugin:skills/<skill>/SKILL.md` et `plugin:skills/<skill>/method.md` (le core et la méthode de chaque rôle,
puis les guides `ddd` et `ux`, `instructions.GUIDES`), `machine:roles/<fichier>`, `project:roles/<fichier>`
(les overrides et les ajouts que le prompt cite), `<couche>:philosophy/values.md`,
`<couche>:philosophy/rules/<id>.md` et `<couche>:philosophy/meditations/<id>.md` (la philosophie effective, quel que
soit le rôle : les valeurs en vigueur, les règles et les méditations fusionnées, les fichiers `off: true` compris,
à la suite des fichiers de rôle de leur couche ; la règle d'un set n'y est que si ce set est lu par un rôle, listé par
le projet ou dans `ALWAYS`), `project:AGENTS.md` (le repo home) et
`project:repos/<nom>/AGENTS.md` (les autres) ; un fichier absent n'y est pas, ni un fichier masqué (la méthode qu'un
override remplace, l'override qu'une couche plus forte remplace, le texte de philosophie qu'un même id masque, un
fichier de philosophie mal formé ou sans id). `hash` est le sha256 du contenu, celui
de l'ensemble porte sur les paires (`path`, `hash`) triées. `instruction_texts` garde chaque texte sous son hash
(port eventStore : `keep_instruction_text`, `instruction_text`).

`run_resumed` porte `{status, from: "parked"|"failed"}` ; `run_abandoned` porte `{by, removed: [chemins]}`.

### 7.1 Les coûts

Le monitor les mesure (sonde `probe_costs`, `[costs] transcripts`) dans les journaux de Claude Code ; le moteur n'y
touche pas. Chaque journal écrit depuis le premier run est rangé une fois par son premier prompt :
`run:<id>` (un worker : `--run <id> --unit <clé>`, `play the role <rôle>`), une adresse d'agent (`first-mate`,
`captain:...` : le pilotage, `run_id` vide), `shaping` (une session `/runwright:shape` : chaque run ouvert par
`runwright workspace` y a sa tranche, du `publish` précédent au sien) ou vide (étranger, jamais relu). Un journal dont
l'instant d'écriture change est rechiffré : ses lignes sont remplacées d'un bloc (`replace_costs`). Les sous-agents
d'une session comptent avec elle. Le dollar est un équivalent au tarif de l'API (`pricing.PRICES`) ; un modèle sans
prix garde ses tokens et un `usd` vide.

Le budget d'une mission (`budget_usd` de ses ordres) : la sonde `probe_budgets` tient `spent_usd` (ses runs et son
captain, `mission_spent`) et envoie au captain `mission.budget_warning` à 80 %, puis `mission.budget_spent`, une fois
chacun ; un budget dépensé fait refuser par `runwright launch` tout nouveau run de la mission.

Le quota de Claude n'est pas un coût : global au compte, il ne s'attribue à aucun run. `runwright statusline` le note, le
dashboard en fait une jauge (périmée au-delà de 45 minutes sans session de runwright).

## 8. La CLI (`bin/runwright` → `runwright/cli.py`)

| Commande | Qui | Fait |
|---|---|---|
| `runwright launch <workflow> --project <p> [--issue N \| --request "..."] [--trust t] [--gate g=p ...] [--caller c]` | first-mate, captain | vérifie la capacité de la famille du workflow (§8.5) et le propriétaire, fige la confiance et les gates (§4.1), crée le run, l'ouvre dans un terminal Orca (`runwright run <id>`) ; refuse en anglais avec la raison, entre autres sans couloir libre (`<projet> has no free <famille> lane: … is N (<couche>)`, `the machine has no free <famille> lane: …`), quand la config des couloirs est en erreur (`machine_lanes` hors de la machine, `lanes` au-dessus de lui), et quand le dernier run de l'issue est parqué et se reprend |
| `runwright file-issue (--runwright \| --project <p>) --type Bug\|Task\|Feature\|Capability\|Opportunity\|Spike --title t [--body t \| --body-file f] [--status proposed\|ready] [--size tiny\|small\|medium\|large] [--milestone m] [--trust t]` | first-mate, captain | dépose une issue ordinaire : le texte tel quel puis `## Context`, label `filed-by:<appelant>`, `proposed` par défaut, ni signature ni dédoublonnage (`runwright/filing.py`) |
| `runwright file-issue (--runwright \| --project <p>) --type Bug\|Task --title t --observation-file f --recommendation-file f [--run r] [--signature s] [--trust t] [--repos ...]` | first-mate, captain | dépose un défaut (§8.2) |
| `runwright rework --project <p> --issue N [--anyway] [--caller c]` | director, first-mate, captain | pose le statut `rework` sur l'issue (le monitor relance son dernier workflow, la commande ne lance rien) ; refuse tant qu'un `spike` vivant la nomme en `source` (`rework.running_spikes`), une ligne par spike, sauf `--anyway` |
| `runwright migrate-fields --project <p> [--status-from "Runwright status"] [--mode-from Mode]` | director | recopie les anciens champs et `size`/`trust`/`mode` du bloc dans les champs de `[fields]` (`review` → `to-approve`, S/M/L → small/medium/large), issues ouvertes et fermées, sans écraser, puis allège le bloc ; seulement à quai et sans run vivant, et refusé si un champ renommé dans `[fields]` n'existe pas |
| `runwright run <id>` | le terminal du run | joue le run jusqu'à sa fin ; sur un run `failed`, le remet d'abord sur son dernier état (le nœud où il était, sans rejouer les nœuds passés) et renvoie son escalade s'il était en gate |
| `runwright resume <id> [--instruction t]` | first-mate, captain | reprend un run `parked` ou `failed` sur son nœud dans un nouveau terminal Orca (`runwright run <id>`) : même id, worktrees, branches et PR ; refusé à quai, pendant un upgrade, sur un run abandonné, dont le nœud n'est plus dans son workflow ou parqué par une transition `park` de celui-ci, quand l'issue a déjà un run vivant ou sans couloir libre. Un slot repris entre-temps est remplacé ; un gate à `park` est serré à `ask` ; `--instruction` (précédée, pour un run parqué, de la consigne de reprise) va au worker du nœud repris |
| `runwright abandon <id> [--caller c]` | director, first-mate, captain | renonce à un run `parked` ou `failed`, ou à un shaping interactif ouvert : retire les worktrees de ses repos, pose `context.abandoned` (`by`, `at` ; un shaping `running` devient `parked`, sinon le statut ne change pas ; `publish` refuse un run abandonné) ; les branches gardées sont nommées ; la branche distante et la PR restent, les PR ouvertes sont nommées |
| `runwright setup` | director (via `/runwright:setup`) | crée `~/.runwright/` et l'inscrit dans Orca comme dossier, écrit `~/.runwright/config.toml` s'il manque, tous les réglages en commentaire (jamais réécrit), installe le lanceur (`~/.local/bin/runwright`), ouvre la boîte `first-mate`, ouvre les terminaux du first-mate, du monitor et du dashboard dans `~/.runwright/` (sauf s'ils sont vivants ; ils sont ceux de la machine, pas d'un projet) et les inscrit en base ; relançable sans risque |
| `runwright upgrade [--restart-sessions]` | director (via `/runwright:upgrade`), jamais un agent | passe la machine sur la version du plugin qui s'exécute (§8.1) |
| `runwright dock [--park-gated] [--caller c]` | director, first-mate (jamais un captain) | met la machine à quai (§8.4) |
| `runwright sail [--caller c]` | director, first-mate (jamais un captain) | la remet en mer et relance les runs parqués par le quai (§8.4) |
| `runwright doctor [--project <alias\|owner/repo>]` | tous | lecture seule : la machine (outils, `gh auth`, lanceur, version, ses workflows quand `~/.runwright/workflows/` existe, terminaux, boîtes lues sans acquitter, courrier acquitté resté non lu dans Orca, captains) et chaque projet inscrit (registre, config, ses propres workflows, repos, champs de la file, couloirs (§8.5), table `[branches]` (§5), secrets de CI), et, pour la machine comme pour chaque projet, les fichiers de rôle (suffixes, doublons, sections du core redéfinies : la structure, jamais la prose) et la philosophie de la couche (§5 : une règle sans id dans son nom, un front matter mal formé, une méditation au moment inconnu ou sans `line`, plus de 12 méditations en vigueur ; pour un projet, un set de règles qu'un `AGENTS.md` nomme et que `[philosophy] sets` n'a pas), une ligne `ok`/`warning`/`failing` par contrôle ; code 1 s'il y a un `failing` ; `setup` et `upgrade` l'affichent à leur fin sans changer leur code (`runwright/doctor.py`). Sans `--project` (et à la fin de `setup` et d'`upgrade`), les contrôles sont notés dans `~/.runwright/doctor.json` (`{captured_at, checks:[{status, scope, name, detail, fix}]}`, `runwright/doctor_report.py`) : le dossier de runwright n'est jamais créé pour lui |
| `runwright report ...`, `runwright ask ...` | un worker | envoie son rapport / sa question à son run |
| `runwright remedy <run> <remède> [--node n] [--instruction t] [--role r] [--answer a] [--decided-alone] [--caller c]` | first-mate, captain | envoie un remède |
| `runwright check [--as <adresse>]` | first-mate, captain | lit et acquitte sa boîte (`first-mate` ou `captain:<projet>:<milestone>`) |
| `runwright status [--project p]` | tous | l'état du quai (`Machine: ...`), runs vivants, escalades ouvertes, runs parqués que `resume` accepterait (`Parked runs:`, jugés avec la config de leur projet), missions actives |
| `runwright journal <run> [--node n] [--kind k] [--last N] [--full]` | tous | lecture seule : les événements d'un run (ou d'un journal comme `defects:<projet>`), une ligne chacun ; `--full` ajoute leur donnée entière (`runwright/journal.py`) |
| `runwright mission start\|report\|close\|reload --project p --milestone m` | first-mate, captain | une mission (ordres en bloc ```` ```toml # runwright ```` du milestone) ; `reload` relit les ordres dans la mission active (statut, dépense et rapport gardés) et envoie `mission.orders_reloaded` (`mission`, `changed`, `by`) à son captain, sauf si rien n'a changé ou s'il est l'appelant ; les runs vivants gardent ce qu'ils ont figé. Les ordres peuvent porter `charter = ["..."]`, des lignes ajoutées au `[charters.captain] never` de la mission (le `[config]` des ordres compris), jamais à sa place |
| `runwright tell <adresse> "<texte>" [--as <expéditeur>]` | director, first-mate, captain | dépose une note libre (fait `note`, `detail.text`) dans la boîte du `first-mate` ou d'un `captain:<projet>:<milestone>` inscrit `running` ; refuse un autre destinataire et un texte vide |
| `runwright monitor` | le terminal du monitor | la boucle |
| `runwright statusline` | Claude Code (`--settings` du first-mate et des captains) | note le quota de Claude dans `~/.runwright/capacity/claude.json`, chaîne la statusline de l'utilisateur ; ne lève jamais |
| `runwright dashboard [--port 7800]` | director | la page ; elle donne au serveur les couloirs (fournisseur `lanes`, `capacity.view`, §8.5), les alias du registre (`aliases`) et, mission par mission, ce que son captain ne fait jamais (`charter`, `config.captain_never`, ADR 0003) ; le Shipyard (menu entre Missions et Costs, onglets Workflows, Building blocks et Commands) lit les fichiers de workflow, les briques et les commandes du director par le fournisseur `shipyard` (`shipyard.workflows`, `shipyard.workflow`, `shipyard.blocks`, `commands.view`), sans les jouer ni appeler GitHub ; son éditeur (*New workflow*, *Duplicate*, *Edit*) valide le texte pendant la frappe (`shipyard.check`) et l'enregistre (`shipyard.save`, câblé par `cli._shipyard_save`) dans la couche machine ou projet, sans jamais committer |
| `runwright config --effective [--project p] [--issue N]` | tous | lecture seule : chaque valeur effective, sa couche (plugin, machine, projet, mission, derived) et les valeurs couvertes ; avec `--issue` (et `--project`), le workflow, la confiance et les gates qu'un lancement résoudrait et pourquoi, ou ce que le run vivant a figé (`runwright/effective.py`) |
| `runwright config --complete [--machine] [--project p]` | director, `/runwright:init-project` | ajoute au `.runwright/config.toml` du projet (avec `--machine`, à `~/.runwright/config.toml`, créé s'il manque) chaque réglage de `config/default.toml` qu'il n'a pas, en commentaire, avec son défaut et son explication (un réglage dont la clé est déjà commentée dans sa table, quelle que soit sa valeur, ne manque pas) ; aucune ligne existante ni valeur ne change, relançable sans risque. Un projet reçoit tout sauf les réglages de la machine seule (`config_file.MACHINE_ONLY`) (`runwright/config_file.py`) |
| `runwright instructions --role <rôle\|first-mate\|captain> [--project <alias\|owner/repo>]` | tous | lecture seule : ce qu'un tour de ce rôle lit, résolu comme dans son prompt (§5) : le skill de son core, la méthode, les fichiers des couches et la préséance, puis la section de la philosophie du director. La couche projet n'existe que si le dossier porte `.runwright/config.toml` (celui de `--project`, sinon le courant) et que ce `.runwright/` n'est pas celui de la machine ; un rôle inconnu est refusé. Le first-mate (le projet du message qu'il traite, aucun sinon), le captain et `/runwright:shape` la lancent (`runwright/instructions.py`) |
| `runwright drafts --repo <owner/name> --drafts <fichier>` | le skill shape light (§14) | lecture seule, sans base ni port ni GitHub : le fichier est un JSON de drafts ou la description d'une pull request de specs (son bloc ```` ```json # runwright-drafts ````) ; imprime un objet JSON, `{"runwright", "issues": [{key, title, body, type, milestone, blocked_by, status, size}]}`, les issues dans l'ordre des dépendances, `status` et `size` en `{field, value}` (`[fields]`, et `[queue] proposed`, jamais `publish_as`) ; sans `.runwright/config.toml` dans le dossier courant, `runwright` est faux et `type`, `milestone`, `status`, `size` sont nuls (`runwright/drafts.py`) |
| `runwright workflows` | tous | liste et valide les workflows de chaque couche (§2), un par fichier, avec sa couche (`[machine, overrides plugin]`, `[plugin, overridden by machine]`) ; un fichier invalide dit `INVALID`, son chemin et sa ligne, code 1 ; ceux de la machine sont validés avec la config de la machine |

Une escalade dont l'envoi échoue (boîte du propriétaire pas encore ouverte, Orca injoignable) ne tue pas le run : il reste
`escalated` et l'événement `escalation` porte `undelivered: true` et `error`. À chaque tour, le monitor relivre l'escalade
des runs `escalated` dès que l'envoi passe, une seule fois, et journalise `escalation_delivered` (`runwright/escalations.py`).
Si le propriétaire n'a pas pu être lu (GitHub), l'événement porte `to: null` : la relivraison le résout de nouveau depuis le
run sauvegardé.

**Le monitor a deux cadences** (`runwright/monitor.py`). Chaque tour (`[monitor] interval_seconds`, 30 s) : réveiller les
agents qui ont du non-lu, relivrer les escalades et les `run.done`, constater les runs morts, et les sondes `probe_dock`,
`probe_costs`, `probe_budgets`. Un tour GitHub, toutes les `[monitor] github_interval_seconds` (120 s, et au premier tour) :
la PR et la CI d'un run qui attend, la décision de merge, le statut de file de l'issue, et les sondes de `GITHUB_PROBES`
(`probe_issues`, `probe_unblocked`, `probe_milestones`, `probe_defects`, `probe_doctor` : le doctor rejoué quand
`doctor.json` a `[monitor] doctor_interval_seconds`, 600 s) ; la
boucle (`main`) décide, `tick(..., github=True)` joue. Les faits `ci.*`, `pr.*`, `approved` et les reviews arrivent donc
avec au plus 120 s de retard. **Retenue** : tant que `codeHost.rate_limited_until()` rend un instant, un tour GitHub
n'a pas lieu (une ligne `GitHub is rate limited until HH:MM:SS UTC: GitHub checks paused`), le reste du tour passe ;
chaque tour reçoit un `RoundCache` neuf, qui rend les lectures du code host une seule fois (§13).

**L'instantané des issues qui attendent** (ADR 0007) : `probe_issues` note dans `~/.runwright/waiting.json`
`{"captured_at", "waiting": [{project, issue, title, url, workflow}]}` les issues `ready`, sans bloqueur ouvert ni run
vivant (`building.waiting_rows`), projets du registre dans son ordre puis les autres, avec les listes déjà lues pour
`issue.triggered`. Il l'écrit aussi à quai. Un projet illisible ou une limite de débit : le dernier instantané reste.


### 8.1 Le lanceur et l'upgrade

Le CLI et les skills ont une seule source : le plugin que Claude Code installe (`/plugin install|update`), copié par
version dans `<CLAUDE_CONFIG_DIR ou ~/.claude>/plugins/cache/<marketplace>/runwright/<X.Y.Z>/`. Le **lanceur**
(`bin/runwright-launcher`, copié dans `~/.local/bin/runwright` par `setup` et `upgrade`) garde les dossiers dont le nom
est une version `X.Y.Z`, prend la plus haute (ordre numérique) et fait `execv` de son `bin/runwright` ; aucun plugin →
code 1 et la commande d'installation. Il ne dépend jamais du nom du marketplace. Sa deuxième ligne, `# runwright-launcher`,
est son marqueur : `install_launcher` ne remplace qu'un lien symbolique ou un fichier qui le porte, sinon il ne touche
à rien et le dit ; il avertit si `~/.local/bin` n'est pas dans le `PATH`.

`runwright upgrade` (`runwright/upgrade.py`), dans cet ordre ; avant que les gardes passent, seul le quai du point 2 est posé :

1. refus si `RUNWRIGHT_CALLER` est posée (un agent se couperait sous lui-même) ;
2. s'il existe un run vivant (`running`, `waiting`, `escalated`) joué par un moteur (un shaping interactif ne compte pas) : la machine se met à quai (`runwright dock`, §8.4 ; un
   `--park-gated` déjà posé est gardé) puis refus, avec leurs ids et quand relancer, sans `--force` : le lanceur résout la
   version à chaque appel, un worker lancé avant l'upgrade rapporterait à un code plus récent que celui de son run ;
3. verrou `~/.runwright/upgrade.lock` (`launch` et `resume` refusent tant qu'il existe), retiré même en cas d'erreur ;
4. version : celle du code qui s'exécute (`.claude-plugin/plugin.json`), la précédente dans `~/.runwright/version`
   (absente = inconnue), écrite à la fin ; identiques → `already on X`, lanceur rafraîchi et configs complétées, rien d'autre ;
5. réinstalle le lanceur, puis complète (`config_file.add_missing`, en commentaire seulement) `~/.runwright/config.toml`
   et le `.runwright/config.toml` de chaque projet inscrit ; le rapport liste les réglages ajoutés par fichier, ou dit en
   une ligne qu'il n'y a rien de neuf. Un projet sans `path`, au fichier absent (jamais créé) ou qu'on ne peut pas
   compléter est nommé et passé : l'upgrade n'échoue pas ;
6. notifie sans redémarrer : fait `runwright.upgraded` au first-mate et aux captains inscrits `running`, `detail` =
   `{from, to, notes, reload: ["skill", "charter"], skills}` (`skills` : le dossier des skills de la nouvelle version) ;
   le monitor les réveille. Avec `--restart-sessions`, au lieu de notifier : ferme leur terminal (`close_terminal`) et en
   ouvre un neuf avec la commande du premier lancement (session neuve, conversation perdue) ;
7. relance le dashboard puis le monitor dans leurs terminaux (`restart_in_terminal` : Ctrl-C, pause, commande) ; un
   terminal mort ou absent est recréé comme par `setup` ;
8. rapport, une ligne par étape, puis les notes de release (sections `## X.Y.Z` de `release.md` entre les deux versions) ;
9. le verrou levé, la machine à quai repart (`sail`, §8.4), même si la version n'a pas changé.

Le port Orchestrator porte pour cela `restart_in_terminal(terminal, command)` et `close_terminal(terminal)`.
Pour `doctor`, il porte `unread_acked(address)` : le nombre de messages acquittés restés non lus dans Orca, et la
dernière erreur de consommation.

### 8.2 Les défauts (`runwright/defects.py`)

Le first-mate et les captains ne corrigent jamais un défaut eux-mêmes : ils le déposent. `runwright file-issue` :

1. **Signature** `<cause>@<workflow>.<nœud>` : `--signature`, sinon la dernière escalade du run `--run`. Pour
   `action.error`, la cause porte aussi les six premiers mots du message (l'action comprise), sans chiffres ni chemins :
   `action.error:merge-graphql-base-branch-was-modified@build.merge`.
2. **Dédoublonnage** parmi les issues du label `runwright:defect` (ouvertes et fermées, port
   `issues_with_label`) qui portent la signature dans leur bloc : ouverte → un commentaire « seen again » ; fermée →
   rouverte (`reopen_issue`) avec « Recurred », sauf si les notes de release du plugin citent `#<n>` dans une version
   plus récente que celle du run (`fixed_in`) : un commentaire qui conseille l'upgrade.
3. **Gabarit fixe**, en anglais : Observation, Recommendation, Context (déposé par, version du plugin, run, nœud,
   escalade, derniers événements du journal) et le bloc ```` ```toml # runwright ```` (`signature`, `run`, `trust`,
   `repos`) ; labels `runwright:defect` et `filed-by:<first-mate|captain>`.
   `--trust` ne peut pas être plus lâche que le niveau par défaut du projet.
4. **File** : `[queue] file_as` du projet visé, `proposed` par défaut pour tout (le director valide) ; un projet qui
   fait confiance à son `heal` met `Bug = "ready"` (Runwright le fait dans son `.runwright/config.toml`). Au-delà
   de `[defects] daily_ready` Bugs `ready` déposés le même jour dans le projet, le suivant arrive `proposed`
   (disjoncteur ; journal `defects:<projet>`, événement `issue_filed`). Le champ `Trust` est posé avant le statut, ici
   comme pour une issue ordinaire ; s'il ne peut pas l'être (refus, ou champ renommé absent), une issue voulue `ready`
   reste `proposed`.

`--runwright` dépose dans `[defects] home` (le repo de Runwright). La sonde `probe_defects` du monitor relit les
signatures des défauts fermés de ce repo toutes les `[defects] recheck_minutes` ; une escalade nouvelle qui porte
l'une d'elles, vue sur une version qui contient le correctif (ou dont le correctif est inconnu), envoie
`defect.recurred` au first-mate, une fois par issue et par run : il la redépose, ce qui la rouvre.

### 8.3 La release au merge (`runwright/release.py`, `bin/release`, `.github/workflows/release.yml`)

Une PR n'écrit jamais la version : elle ajoute `changes/<fix|feat>-<issue>-<slug>.md` (sa note, en anglais). Au merge
sur `main`, le workflow GitHub `release` lance les tests puis `bin/release` : version montée (minor s'il y a un
`feat`, sinon patch), section `## X.Y.Z` en tête de `release.md` (Features puis Fixes, chaque note suivie de
`(#<issue>)`), fragments retirés ; le workflow commite `chore: release X.Y.Z`, tague `vX.Y.Z` et publie la release
GitHub. Sans fragment, rien. Les machines ne bougent qu'au `/runwright:upgrade` du director.

### 8.4 Le quai (`runwright/dock.py`)

L'état vit dans `~/.runwright/dock.json` (absent : `sailing`) : `{"state": "docking"|"docked", "by", "at", "park_gated",
"parked": [{"run", "owner"}]}`, écrit d'un bloc. `dock`, `sail` et le tour du monitor jouent un à la fois (verrou
`~/.runwright/dock.lock`).

- **`dock`** : `docking`. `launch` et `resume` (donc `next` et les captains) refusent (`docking: upgrade pending ...`) ;
  les runs vivants continuent, les missions restent actives. Relancée, elle garde `at` et `by`. Un captain ne peut ni
  `dock` ni `sail`. Sans `--caller` ni `RUNWRIGHT_CALLER`, `dock` et `sail` sont du director (les agents ont toujours
  la variable) : le first-mate est prévenu.
- **`--park-gated`** : envoie `park` à chaque run qui attend à un gate (`gate.<nom>`), maintenant ou pendant le quai, et le
  marque dans `parked`.
- **`docked`** : le monitor (`probe_dock`) le constate quand plus aucun run joué par un moteur ne vit (un shaping interactif ouvert ne retient pas le quai).
- **`sail`** : retire le fichier, relance chaque run marqué dans le dossier de son projet (`launch.relaunch_parked` : le
  run rejoue son gate, qui escalade de nouveau), par le même chemin que `resume`, couloirs et slot compris ; un run qui ne
  peut pas l'être est dit, sans arrêter les autres.
- **Dashboard** : un bandeau (Sailing, Docking, Docked) et les boutons Dock et Set sail, par `POST /api/dock` et
  `POST /api/sail` (`Host` et `Origin` locaux, corps JSON), qui jouent le même code que la CLI.

### 8.5 La capacité par famille (`runwright/capacity.py`)

Chaque famille de workflows (`family:` du YAML : `building`, `shaping`) a ses couloirs :

```toml
[capacity.building]            # idem [capacity.shaping]
lanes = 2                      # runs vivants de la famille par projet
machine_lanes = 10             # tous projets confondus ; réservé au plugin et à ~/.runwright/config.toml
```

- Couches : plugin < machine < projet < `[config]` des ordres de la mission. Les ordres montent (ou baissent) les `lanes`
  du projet, un seul pool pour tous ses runs, jamais au-dessus de `machine_lanes`.
- L'ancien `[capacity]` à plat (`lanes`, `machine_lanes`) vaut `capacity.building`, couche par couche
  (`config.migrated_capacity`) ; les fichiers ne sont pas réécrits.
- Un run vivant (`running`, `waiting`, `escalated`) tient un couloir de sa famille ; l'espace d'un shaping en direct
  (confiance `interactive`) n'en tient aucun.
- En erreur : `machine_lanes` dans la config d'un projet ou des ordres (refus de tout `launch` et `resume`, de
  `mission start` et `reload`), `lanes` au-dessus de `machine_lanes`. `doctor` les dit `failing`, et avertit quand
  `lanes` atteint la moitié de `machine_lanes`.
- Dashboard : `make_server(..., lanes=fn)` ; `fn()` rend `{machine: {famille: n}, projects: {projet: {mission,
  building: {lanes, layer}, shaping: {lanes, layer}}}, findings: [{status, project, detail}]}`. `/api/overview` l'ajoute
  sous `capacity` avec `used: {projet: {famille: runs vivants}}`, lu dans la base ; `null` sans fournisseur. La page
  montre les couloirs dans la sidebar et dans Clinic > Capacity.
- La Clinic a un second onglet, Doctor report : `make_server(..., doctor_path=..., aliases=fn)` ; `/api/overview` rend
  `waiting` (`waiting.json` moins les issues au run vivant ; `null` sans lui, la file est inconnue ; son `captured_at`
  entre dans la version), `doctor` (`doctor.json` tel quel, `null` sans lui) et `aliases` (`{owner/repo: alias}`, du registre ; `null` sans
  fournisseur). Le serveur ne lance jamais le doctor. Un problème (`warning` ou `failing`) se voit sur l'entrée Clinic
  du menu, sur la ligne d'état au pied de la sidebar et sur le projet qu'il vise.

## 9. Les sept workflows intégrés

| Fichier | Famille | Ce qu'il fait | Ex-Ballet |
|---|---|---|---|
| `shape.yaml` | shaping | une demande ou une ligne de backlog → une feature prête (product, avis architect : taille tiny/small/medium/large et points techniques) → gate `ready` → `publish_issues` | Workshop |
| `frame.yaml` | shaping | une capability ou une grosse demande → plusieurs features et leurs slices, par consensus product + architect (aller-retour plafonné), ADR stratégiques → gate `ready` → `publish_issues` | — |
| `build.yaml` | building | une issue → `worktree` → plan (architect) → gate `plan` → code (developer) → `proof` → `push` + `open_pull_request` → review (reviewer) → `wait_ci` → gate `merge` → `merge` → `cleanup` | Rehearsal |
| `quick.yaml` | building | une issue → `worktree` → code (developer) → `proof` → `push` + `open_pull_request` → `wait_ci` → gate `merge` → `merge` → `cleanup` | — |
| `strict-quick.yaml` | building | une issue → `worktree` → code (developer) → `proof` → validate (reviewer) → `push` + `open_pull_request` → `comment_report` → `wait_ci` → gate `merge` → `merge` → `cleanup` | — |
| `heal.yaml` | building | un Bug → `worktree` → diagnose (diagnoser : qualifie, reproduit par un test commité rouge, cause, remède) → `comment_report` → gate `diagnosis` → remedy (developer) → `proof` → validate (reviewer : rejoue la repro) → `push` + `open_pull_request` → `comment_report` → `wait_ci` → gate `merge` → `merge` → `cleanup` ; `not_reproduced`/`not_a_bug` : le rapport sur l'issue, qui reste ouverte | — |
| `qualify.yaml` | shaping | une Opportunity `proposed` → brouillon (product) → avis (architect) → verdict (product, une seule reprise de l'avis) → `mark_verdict` (label `verdict:<verdict>`, un seul ; verdict absent ou inconnu : escalade, rien posé) → `comment_report` → `mark_qualified` (statut `qualified`, jamais `ready` ni fermeture) ; sans worktree, sans gate | — |
| `spike.yaml` | building | un Spike `ready` → `worktree` → spike (architect seul : le moins de code jetable qui tranche l'hypothèse, commité sur la branche du run, jamais poussé par lui ; `done` ou `blocked`) → `push` (la branche, sans PR ni merge) → `mark_outcome` (label `outcome:<outcome>`, un seul ; absent ou inconnu : escalade, rien posé) → `comment_source` (nœud `source`, par repo : `Spiked in #<spike>: <outcome> — <lien de la branche>` sur la source, sauté sans source) → `comment_report` (`Outcome:` en première ligne) → `close_issue` → `cleanup` ; ni preuve, ni review, ni gate ; un repo par spike (le rapport est celui du dernier architect s'il y en a deux) | — |

Dans `build`, `heal`, `quick` et `strict-quick`, un `wait_ci` en `conflict` (PR en conflit avec sa base)
mène à `resolve` (developer : merge la branche par défaut, une seule fois) → `proof`, puis la suite du workflow.

Un `merge` en `base_modified` (« Base branch was modified ») retourne à `wait_ci` dans ces quatre workflows ; `frame` et
`shape`, sans CI, rejouent `merge`. Deux retours au plus, puis le run escalade `merge.loop` ; un workflow de projet qui
ne liste pas ce résultat escalade `merge.base_modified`. Après `base_modified`, le run repasse par `wait_ci` et
`merge_gate` : sous `ask`, le director approuve de nouveau.

Le gate `merge` attend selon la confiance du run. Quand il attend (`gate.merge`), le monitor passe l'issue à la valeur
`to-approve` de la file (une fois) ; dès que toutes les PR du run sont mergées sur GitHub (le geste du director), il envoie
le remède `approve` au run (une fois) ; l'action `merge` voit la PR déjà mergée et passe.
Sinon, une review soumise « Request changes » (ou « Comment » de l'auteur de la PR, commençant par `/revise`) envoie au
run un seul `revise` avec son corps et ses commentaires en ligne, chaque review une fois (`codeHost.change_requests`).

## 10. Environnement et appelant

| Variable | Rôle |
|---|---|
| `RUNWRIGHT_CALLER` | qui parle pour `launch`, `remedy`, `check` (défaut `first-mate`) ; `--caller` / `--as` la remplace. `launch` refuse un appelant qui n'est pas le propriétaire de l'issue |
| `RUNWRIGHT_FAKE` | si posée, `bin/runwright` branche `FakeCodeHost`, `FakeOrchestrator` et un store SQLite (`RUNWRIGHT_DB`, sinon `:memory:`) : aucun appel à GitHub ni à Orca |
| `RUNWRIGHT_HOME` | le dossier de la machine (défaut `~/.runwright` : `config.toml`, `runwright.db`, `orca-boxes.json`) |
| `RUNWRIGHT_DB` | le chemin de la base |
| `RUNWRIGHT_WORKER` | l'identité d'un worker pour `report` et `ask` (sinon `ORCA_DISPATCH_ID`) |
| `--project-dir` | le dossier du projet (défaut : celui que le registre de la machine inscrit pour `--project`, sinon le dossier courant) : config du projet et `.runwright/workflows/` |

### 10.1 Les runs parallèles d'un projet : slot et ports

`launch` donne à chaque run le plus petit `slot` (≥ 0) qu'aucun run vivant du projet ne tient, et la plage de ports
`port_base = [runs] port_base + slot × [runs] ports_per_run` (défauts 20000 et 20). Le run les garde jusqu'à sa fin,
reprise comprise ; un run fini (`done`, `parked`, `failed`) libère son slot.

| Variable | Rôle |
|---|---|
| `RUNWRIGHT_RUN_SLOT` | le slot du run |
| `RUNWRIGHT_PORT_BASE` | le premier port de sa plage |
| `RUNWRIGHT_PORTS_PER_RUN` | la taille de la plage |

La preuve (`proof`) les reçoit dans son environnement ; un worker les lit dans son prompt et les exporte avant tout
serveur ou e2e (Orca ne pose pas l'environnement d'un worker). Les actions de projet (`[actions.<nom>]`) ne les
reçoivent pas. Le projet mappe ses propres ports dessus (ex. `E2E_PORT=$RUNWRIGHT_PORT_BASE`). Limites : le slot est
propre à un projet (deux projets d'une même machine ont les mêmes plages, sauf à donner à chacun son `port_base`) ;
deux lancements au même instant peuvent prendre le même slot ; un run `failed` repris garde son slot, même si un autre
run l'a pris entre-temps.

## 11. Multi-repo (`runwright/scope.py`)

Un projet a une ou plusieurs entrées `[[repos]]` dans sa config : `name`, `path`, et optionnellement `role = "home"`
(le dossier de travail du shaping et du plan, ex. specs), `proof`, `ci_required`, `project` (le repo GitHub `owner/repo` où ouvrir la
PR, défaut : le projet du run) et `url`. Sans `repos` : un seul repo, le dossier du projet,
nommé comme le repo GitHub de `project` (comme le dossier si `project` est vide).

- **Repos en jeu** (`context["in_play"]`, noms dans l'ordre de la config), résolus au premier nœud `for_each` : le bloc
  `repos = [...]` de l'issue ; corrigé par le rapport de l'architect (`data.repos`) ; sinon l'unique repo de code ;
  sinon escalade `repos.unknown`. Le repo `home` n'est jamais un repo de code sauf si l'issue le nomme, ou s'il est le
  seul repo du projet.
- **Un état par repo** : `context["repos"][<nom>] = {branch, worktree, pr, pr_url, project, url}` ; la branche est
  la même dans chaque repo (`<préfixe>/<issue>-<slug>`) : un repo entré en jeu après les autres prend la leur.
  Un rôle `for_each` travaille dans le worktree de son repo ; un rôle hors
  `for_each` (plan, shaping) dans le repo `home`, sinon le premier. Les actions lisent l'emplacement de `ctx.repo`.
- **`for_each: repos`** joue les repos en jeu, en suite, et s'arrête au premier échec ; si tous réussissent il rend le
  résultat commun (`done`, `approved`, `ok`). `build`, `quick` et `strict-quick` l'appliquent à
  `worktree`, `code`, `proof`, `publish`, `validate`, `review`, `wait_ci`, `merge`, `cleanup` ; le plan se joue
  une fois (avant les worktrees : l'architect peut corriger `repos`). Dans `build`, le plan travaille dans le worktree du repo home, ouvert par `home_worktree` (action
  `worktree` hors `for_each`) et retiré par `home_cleanup` : jamais dans le dossier du repo. Quand l'architect y commite
  (un ADR, un contrat lu par les autres repos), il ajoute le home à `data.repos` ; le home joue alors tout le cycle
  `for_each` dans l'ordre de la config (son `worktree` est réutilisé), donc il merge avant les repos de code. Le home
  entre aussi en jeu quand un architect consulté pendant le building y commite : le `data.repos` de son rapport relayé
  ajoute, aux repos en jeu, ceux qui ont déjà un worktree dans le run (`scope.widened_in_play`), sans jamais en retirer ;
  les unités du nœud en cours ne changent pas, les nœuds `for_each` suivants le jouent. Un home qui entre en jeu après
  `publish` n'a pas de PR : `wait_ci` escalade `action.error` et le remède est `send_back` à `proof` ; revenir
  automatiquement à `publish` est hors périmètre. Un
  monorepo (un seul repo, `home` ou non) est son propre repo de code : le plan et le code partagent le worktree et
  partent dans une seule PR.
- **Contrats entre repos** : le moteur n'en sait rien. L'architect écrit le contrat dans le home ; chaque repo de code
  a sa commande de synchro (dans son `AGENTS.md`), lancée par le developer comme une tâche du plan, qui lit dans le
  clone du home la branche du même nom que la sienne, sinon `origin/main` ; sa CI vérifie la copie de la même façon.
- **Ne rejouer que le repo fautif** : quand un nœud `for_each` échoue sur X et que sa transition revient en arrière
  (`next` + `max`), `context["focus"] = [X]` ; tant qu'il n'est pas vide, les nœuds `for_each` ne jouent que ces repos ;
  une action marquée `plays_all_in_play` (`push`, `wait_ci`) joue
  quand même tous les repos en jeu (`publish` pousse donc aussi un repo hors du focus qui a avancé, par exemple par le
  commit d'un rôle consulté, sans que sa preuve ait rejoué), et le focus suit le repo où le nœud fautif échoue à son tour,
  même quand cet échec dépasse le `max` de la transition et escalade ;
  il se vide quand le nœud fautif (`context["focus_node"]`) repasse en succès. Les remèdes `retry` et `send_back`
  portent `repo` (`runwright remedy ... --repo X`) : ce repo remplace le focus déjà posé, le nœud escaladé devenant le
  nœud fautif. Les clés d'unité (`<run>:<nœud>:<passage>:<repo>`)
  incluent le repo.
- `publish_issues` écrit dans le corps de chaque issue le bloc avec les `repos` du draft ; la taille va dans le champ `[fields] size`. `launch` lit
  `gates` dans ce bloc ; la confiance et la taille ne viennent que des champs (§4.1).
- La clé `source` du bloc d'un Spike (un numéro d'issue du même projet) nomme l'issue qu'il sert : à la fin de son run,
  `comment_source` y poste `Spiked in #<spike>: <outcome> — <lien de la branche>` (ADR 0006). Le first-mate ou le captain
  l'écrit dans le corps qu'il dépose ; aucune option de `file-issue` ne la pose.

## 12. Shaping en worktree

Le shaping travaille comme le building : jamais en place sur la branche par défaut du repo home. `shape` et `frame` jouent
`worktree` (repo home) → rôles (product, architect) dans ce worktree → `push` + `open_pull_request` (la PR des specs) →
gate `ready` (la relecture du propriétaire est la PR) → `merge` → `publish_issues` → `cleanup`. Les nœuds n'ont pas de
`for_each` : une action hors `for_each` joue le repo home, et `scope.resolve_in_play(..., family="shaping")` rend
`[home]` (sinon le premier repo), sans issue ni bloc.

- **Branche** : `shape/<issue ou id court du run>-<slug>` (sans issue : le slug de la demande), quel que soit le type de l'issue. La PR ne ferme rien.
- **Commits** : les rôles commitent leurs specs dans le worktree (un commit par feature), jamais de push.
- **Pas de numéros inventés** : un élément = une issue. Le fichier d'une feature est `features/<slug>.md` ; le draft porte
  `spec` (ce chemin). `publish_issues` met dans le corps de l'issue `Spec: https://github.com/<project>/blob/main/<spec>`
  avant le bloc, et garde `context["published"]` (key → numéro de l'issue) que le fait `run.done` lit.
- **Conflits au merge** : `merge` met d'abord la branche à jour : `git fetch`, et si `origin/<défaut>` n'est pas un
  ancêtre de la branche, `git merge --no-edit origin/<défaut>` puis `git push` (sans force : la résolution d'un conflit,
  commitée dans un merge et poussée, est gardée) ; un conflit de merge → `git merge --abort` et résultat `conflict`.
  Dans `shape`, `frame`, `build`, `quick` et `strict-quick`, `conflict` → `escalate` (cause `merge.conflict`).
- **Fichiers d'index partagés** (ex. `features/README.md`) : rien de codé pour eux. Un projet les régénère par une action
  (`[actions.reindex] command = "..."`, qui commite le résultat) qu'il place dans son propre workflow
  (`.runwright/workflows/shape.yaml`) avant `merge` ; sinon il ne les commite pas dans les branches de specs.

## 13. Du shaping au building

Le monitor observe et envoie des faits ; le first-mate (ou le captain) lance ; `launch` garde la capacité.

- **`run.done`** : à sa fin (`done`, `parked`, `failed`), un run envoie à son propriétaire (`routing.owner_of`) le fait `run.done` : `{run, workflow, family, status, project, issue, published}` (`published` : key -> numéro, posé par `publish_issues`). Un envoi qui échoue est journalisé (`run_done_undelivered`, avec son `body`, et `to` quand le propriétaire était connu), le run garde son issue (`runwright/finish.py`) ; le monitor le relivre une fois aux runs terminés et journalise `run_done_delivered`.
- **La table des déclencheurs** (`runwright/triggers.py`, ADR 0001) : `[triggers]`, en couches comme `[trust]` (plugin < machine < projet < `[config]` des ordres de la mission). Une cellule est `"<statut>.<Type>.<size>" = "<workflow>"`, `*` pour n'importe lequel ; les couches se fusionnent d'abord, puis la cellule la plus précise l'emporte : `statut.Type.size`, `statut.Type`, `statut.*.size`, `statut.*`. La première cellule présente décide, même vide : `""` ne démarre rien et arrête la recherche (elle masque une couche plus faible et les cellules moins précises) ; un statut du director sans cellule ne démarre rien. Sans type, ou avec une taille hors `tiny, small, medium, large`, les cellules qui les nomment sont sautées. Table livrée : `proposed.Opportunity` → `qualify`, `ready.Bug` → `heal`, `ready.Capability` → `frame` (`frame` part de l'issue : son titre et son corps sont la demande), `ready.Spike` → `spike`, `ready.*.tiny` et `ready.*.small` → `strict-quick`, `ready.*.medium` et `ready.*.large` → `build`, `ready.*` → `build`, `rework.*` → `last`. **`last`** est la valeur réservée d'une cellule (`workflow.LAST` : aucun workflow ne s'appelle `last`, `workflow._check_header` le refuse) : elle rejoue le workflow du dernier run de l'issue, même devant le `workflow` du bloc (le bloc dit comment construire l'issue, un rework rejoue ce qui a joué) ; une cellule du projet qui nomme un workflow (`"rework.Task" = "build"`) ou `""` la remplace, et `last` n'est jamais un workflow inconnu pour les vérifications. `building._route_of` la résout par `rework.replayed` en `Route(<workflow du dernier run>, "rework of <run>; <cellule>")` (la famille, le fait `issue.triggered` et la ligne de `next` voient le vrai workflow) ; sans run précédent elle reste `last` et `next` dit `waiting: rework on #<n>: no previous run to rework`. `triggers.route_for(issue, config, layers)` lit la table d'abord, le bloc ensuite : sans cellule, ou avec une cellule vide, rien ne démarre quoi que dise le bloc ; le `workflow` du bloc ```` ```toml # runwright ```` ne remplace que le workflow qu'une cellule nomme. Elle rend `Route(workflow, reason, fallback)` : `reason` dit la cellule et sa couche (`triggers ready.Task.large, project`, affiché par `config --effective --issue`), `fallback` n'existe que quand le fourre-tout `statut.*` a décidé d'une issue sans Size connue (`no type nor Size`, `no Size`, `unknown Size '<valeur>'`). `routing.mission_of(store, project, issue)` rend la mission active quand le milestone de l'issue est le sien, sans lecture GitHub. **Vérifications** (`triggers.errors`, une passe par couche pour la nommer) : cellule mal formée, taille inconnue, workflow inconnu (`improve was removed, use build` quand il a été retiré : `workflow.REMOVED`), cellule sur un statut interne (`'qualified' is an internal status, set by the runs; only director statuses trigger (proposed, ready)`) ou, dans les couches du projet et de la mission seulement, sur un statut que ni `proposed`, `ready` ni `[queue] director` ne nomme (`'to-spike' is not a director status; …: add it to [queue] director` ; le plugin et la machine, partagés par tous les projets, peuvent nommer un statut qu'un projet renomme ou ne liste pas : la cellule reste alors sans effet pour lui), `[queue] director` qui n'est pas une liste de statuts simples (non vides, sans `.` ni `*`), qui nomme un statut interne, ou qu'écrit la couche d'une mission (`only the plugin, the machine and the project add director statuses`), et tout reste de `[launch.by_type]` ou `[launch.by_size]` (refusé avec les cellules à écrire). `launch`, `resume`, `relaunch_parked`, `next` et `config --effective --issue` refusent ; `doctor` rend un contrôle `triggers` par projet (`upgrade` le montre par son doctor) et un avertissement `director statuses` par statut du director que le champ de statut n'offre pas (`status 'to-spike' is in [queue] director but not an option of the field 'Runwright Status': add it in the field's settings`) ; la sonde du monitor dit `error on <projet>: …` et passe aux autres ; les commandes d'un worker (`report`, `ask`, `progress`) ne vérifient jamais : une cellule fausse ne casse pas un run vivant. Un run d'un workflow retiré (`improve`), parqué ou `failed`, est refusé à la reprise (`run <id> plays improve, which was removed: launch build on #<n>`), son worktree reste.
- **La file** : le champ `[fields] status` (`Runwright Status`) et ses valeurs `[queue]` (`proposed`, `qualified`, `ready`, `publish_as = "proposed"`, `in_progress = "running"`, `to_approve = "to-approve"`, `approved`, `blocked`, `file_as`). Le monitor dit qui agit, pour les runs de building : `to-approve` quand un gate attend, `blocked` sur une autre escalade, `running` une fois répondue ; `approved`, posé par le director, approuve le gate. **`rework`** est un statut du director que le plugin ajoute (`[queue] director = ["rework"]` dans `config/default.toml`, option du champ `Runwright Status`, que `doctor` réclame) : l'issue repart avec le workflow qui l'a jouée en dernier (`rework.*` → `last`), et les commentaires que le director a posés sur l'issue après la fin (`run_finished`) du dernier run sont la consigne du premier worker du workflow (`launch(instruction=)`, `rework.instruction`) ; le temps choisit les commentaires, jamais l'auteur (Runwright et le director peuvent partager un compte), en comparant des dates (le store écrit des millisecondes, GitHub non). Un run parqué se reprend avec cette consigne. Quand un run vivant **attend** (escalade ouverte, de building comme de shaping) et que l'issue passe `rework`, le monitor répond avec les commentaires postérieurs au début de l'attente (`rework.remedy_for`) : `revise` pour un `gate.*`, `answer` pour `question`, `retry` pour tout autre blocage ; une seule fois par attente (fait `reworked@<événement>`, puis l'issue passe `in_progress`). Poser une valeur n'arrête jamais rien : un champ qui la refuse est signalé. L'adapter GitHub crée les champs aux noms par défaut (single select, toutes les options) sur le propriétaire du repo la première fois qu'il en pose un absent (`createIssueField`) ; un autre champ absent devient un label `<champ>:<valeur>`. Les statuts se rangent en deux : les **statuts du director** (`config.director_statuses`) sont ceux qu'il pose et que le monitor sonde : `proposed` et `ready` (toujours, quelles que soient les valeurs `[queue]` renommées), plus `[queue] director = [...]`, une liste que chaque couche (plugin, machine, projet) ajoute aux autres sans jamais les remplacer, et qu'une mission n'écrit pas ; les **statuts internes** (`config.internal_statuses` : `qualified`, `in_progress`, `to_approve`, `approved`, `blocked`, avec leurs renommages) sont posés par les runs et ne portent jamais un déclencheur. **Le statut du director que la table `[triggers]` relie à un workflow déclenche l'issue** (`proposed` pour une Opportunity, `ready` pour le building, ou un statut que le projet ajoute dans `[queue] director`). `publish_issues` pose `publish_as` (`proposed` par défaut, `ready` si le contexte du run ou la config le dit) sur chaque issue qu'elle crée ; le director les passe `ready` sur GitHub ; une issue écrite à la main passée `ready` part aussi. À quai, `issue.triggered` n'est pas envoyé. Port codeHost : `remove_label(project, number, label)` (retire un label de l'issue), `issue_comments(project, number) -> list[IssueComment]` (tous les commentaires de l'issue, anciens d'abord, sans filtre : le temps se filtre dans `rework.py`), `open_issues(project)` (toutes les issues ouvertes, toutes les pages), `issues_with_field(project, field, value)` (celles de `open_issues` que `has_field_value` retient : le champ, ou le label `<champ>:<valeur>`), `rate_limited_until() -> float | None` (la fin de la limite de débit en cours) et l'erreur `RateLimited(until)` : l'adapter GitHub passe tous ses appels `gh` par un seul chemin, qui classe tout échec dont le texte contient `rate limit`, lit la fin dans `gh api rate_limit` (la plus tardive des ressources épuisées, sinon 60 s) et, jusqu'à elle, refuse chaque appel sans lancer `gh` ; il ne dort jamais.
- **`runwright next --project <p> [--issue N ...]`** : lance ce que le **statut courant** de l'issue déclenche. Sans `--issue`, les issues de `building.triggered_issues` (voir `issue.triggered`) ; avec `--issue N`, une issue dont le statut n'a pas de cellule, ou une cellule `""`, attend : `waiting: <p>#<n> is '<statut>': no trigger starts a workflow (<raison>)`. Il lance donc aussi `qualify` sur une Opportunity `proposed` : le propriétaire ne le lance plus à la main. Quand le dernier run de l'issue est parqué et se reprend, `next` le reprend au lieu d'en lancer un (`resumed <run> at <node>`), sous les gardes de `launch` sur l'issue : fermée, ou à un autre propriétaire que l'appelant, il attend et le run reste parqué ; toute issue lancée passe à `in_progress` si la config le définit (`qualify` compris) ; une ligne par issue, `launched <run> (<workflow>: <raison>[; <repli>])` ou `waiting: <raison de refus de launch>`. Quand le fourre-tout a décidé d'une issue sans Size connue, le journal du run reçoit `workflow_defaulted` (`{workflow, reason}`, juste après `run_started`) ; avec `[launch] fallback = "refuse"` (défaut `"launch"` ; le `[config]` d'une mission vaut pour son captain), l'issue attend (`waiting: ...`) sans run ni `in_progress` ; toute autre valeur la fait attendre aussi. En mission active, le captain ne reçoit que les issues de son milestone, et ses ordres limitent les workflows (`runwright/building.py`).
- **`issue.triggered`** : sonde `probe_issues` du monitor, qui remplace `issue.ready` et `issue.to_qualify` ; pour chaque projet connu (runs en base, plus le registre `[projects.<alias>]` de la config machine), une seule liste d'issues ouvertes par projet et par tour GitHub, partagée par les sondes (`RoundCache` : `open_issues` mémoïsé, `issues_with_field` la filtre, `get_issue` rend l'issue de cette liste quand elle y est, sinon une lecture par issue et par tour ; les écritures passent telles quelles), avec la file (`[queue]`) et la table `[triggers]` de la config du projet lues dans son dossier. `building.triggered_issues(ports, config, project)` rend les issues ouvertes dans un statut du director dont la route nomme un workflow, sans run vivant (rien d'autre ne les cache : une issue qui revient dans un statut du director, un run fini ou un retour du director, est une nouvelle entrée, signalée une seule fois par la clé ci-dessous) ; avec `in_progress = ""`, ou quand l'écrire échoue, l'issue reste dans son statut du director pendant et après son run, et chaque run fini est une nouvelle entrée (limite acceptée, ADR 0001, décision 3) ; elle ne lève jamais pour une issue (un workflow inconnu ou un bloc illisible la gardent, famille `building`, `next` dira pourquoi). Le fait va à son propriétaire (`{project, issue, title, status, workflow}`), une fois par clé `issue.triggered:<projet>#<n>:<statut>:<runs de l'issue>` (journal `issue:<projet>#<n>`), donc re-signalée si l'issue redevient déclenchée ; une famille `shaping` n'est signalée que si un couloir de shaping est libre (§8.5) et ajoute à sa clé le nombre de shapings finis, pour être signalée de nouveau quand un shaping finit ; le fait déjà envoyé est reconnu avant que le propriétaire ne soit lu (aucune lecture GitHub pour le redire, comme pour `run.dead`). À quai (`docking`, `docked`), rien n'est envoyé ni noté : le fait part après `sail`. `qualify` est un shaping : il prend un couloir de shaping.
- **Opportunity mise en forme, Capability découpée** : quand un shaping lancé sur une Opportunity publie, `publish_issues` la commente `Shaped into #N` et la ferme (port `close_issue`), une fois ; sur une Capability (`frame`), le commentaire est `Framed into #N, #M` (`actions.CLOSING_VERBS`).
- **`issue.unblocked`** : même sonde, sur ces mêmes issues déclenchées ; quand les bloqueurs, ouverts au tour précédent, sont tous fermés, un fait au propriétaire, une seule fois (dédoublonné en base sur le run publieur).

## 14. Shaping interactif (hors moteur)

`/runwright:shape` (skill `shape`) cadre en direct dans la session du director, sans run joué ni moteur. Deux commandes, deux petits modules :

- **`runwright workspace "<sujet>"`** (`runwright/workspace.py`) : `actions.worktree` sur le repo home (branche `shape/<id court>-<slug>`), puis inscrit en base un run `shape` de niveau `interactive`, `running`, sans pid ni terminal (le monitor ne le juge donc pas mort), avec ses événements `run_started` (qui porte `instructions`, §7), `node_started`, `action_done`, `node_result` ; affiche l'id et le chemin du worktree. Un workspace par sujet, autant que l'on veut en parallèle.
- **`runwright publish <id> --drafts <fichier>`** (`runwright/publish.py`) : sur l'état du run, joue `push`, `open_pull_request`, `merge`, `publish_issues`, `cleanup` (les actions de §5), chacune journalisée comme par un run et notée par `action_done` (clé `<run>:<action>:1`) : relancée après une erreur, elle reprend où elle s'était arrêtée, sans repousser ni rouvrir la PR. Une action qui échoue (conflit, PR, merge) arrête la publication avec la raison en anglais et met le run `failed` ; le succès le met `done`. Les issues sont publiées comme le fait `publish_issues` ; l'avis de l'architect vient d'un sous-agent de la session, jamais du run.

**Shape light** (`/runwright-shape:shape-light`, `plugins/runwright-shape/`) est la version cloud de `/runwright:shape`, pour une session Claude sans machine, sans Orca et sans lanceur : les mêmes étapes (cadrer avec le rôle product, l'avis de l'architect par un sous-agent), sur la branche de la session, sans `runwright workspace`, un commit par feature et par ADR. Ses deux commandes sont le résolveur, `RUNWRIGHT_HOME="$(mktemp -d)" python3 "<racine du plugin>/cli/runwright" instructions --role <rôle>`, et `drafts` (§8), lancée de la même façon : le `RUNWRIGHT_HOME` vide écarte toute couche machine, les couches du projet s'appliquent au-dessus de celles du plugin. `runwright/` et `bin/runwright` restent exécutables sous Python 3.11.

**Les écrans.** Pour une feature à écran, entre le cadrage et l'avis technique, shape light fait juger des captures (téléphone 390 x 664 et ordinateur, Chrome headless de la session) : maquette basse fidélité puis preview pour un nouvel écran, preview seule pour un changement ; une application qui ne tourne pas se dit, et la feature peut devenir ready sans preview. Dans tout shaping (règle `ux` §4), la preview (code, maquette, captures) vit sur la branche `preview/<slug de la spec>`, partie de la branche par défaut, poussée, jamais mergée ni supprimée par un agent ; le corps du draft la désigne sous `## Preview`, ou dit `Preview: skipped`. Le reviewer juge les critères, jamais la ressemblance (`R-preview-not-compared`).

La publication se fait en trois temps, par les appels REST que le skill porte (`gh api` : GraphQL est bloqué dans une session cloud). Au **go** du director, la session pousse sa branche et ouvre la pull request des specs, les drafts dans sa description (jamais un fichier commité), sans créer d'issue. Le director la **merge** lui-même, puis le dit. La session **publie** alors : elle vérifie le merge sur GitHub (rien sur une PR ouverte ou fermée sans merge), demande les issues à `runwright drafts`, et les crée `proposed` dans l'ordre : reprise par titre exact, type, milestone, *Blocked by* d'une issue neuve, statut seulement s'il est vide, taille. Ce qu'elle n'a pas pu poser est listé, issue par issue, pour le director.
