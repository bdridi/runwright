# Premier essai sur un vrai projet

Ce guide mène d'une machine vide à un premier `quick`, puis un `build` et un `shape`. Runwright n'a encore jamais tourné
contre un vrai Orca ni un vrai GitHub : lis la dernière section avant de commencer, et garde un oeil sur les sorties.

## Avant de commencer

- `git`, `python3` récent, `gh` connecté (scope `repo`), `claude`, l'application Orca **ouverte**.
- Le plugin installé dans Claude Code (voir `README.md`, *Installation*) ; `/runwright:setup` installe le lanceur
  `~/.local/bin/runwright`, qui doit être dans le `PATH`.
- Un petit projet GitHub de test, cloné en local, avec une commande de preuve (par exemple `make test`).
- Pour s'entraîner sans rien toucher : `RUNWRIGHT_FAKE=1 runwright ...` branche les adapters en mémoire.

## 1. Préparer la machine

Dans Claude Code : `/runwright:setup`. Le skill vérifie les outils, crée `~/.runwright/` (et, s'il manque, son
`config.toml` avec tous les réglages en commentaire), installe le lanceur
`~/.local/bin/runwright`, enregistre le projet, démarre le first-mate, le monitor et le dashboard dans leurs terminaux
Orca (un seul de chaque). Chaque étape se rejoue
sans danger. Vérifie ensuite :

```
runwright workflows        # les six workflows intégrés doivent être "ok"
runwright status           # "Live runs (0)", "Open escalations (0)"
```

## 2. Préparer le projet

Dans le dossier du projet : `/runwright:init-project`. Il écrit `.runwright/config.toml` (le projet, ses repos, la commande de
preuve actifs, tous les autres réglages d'un projet en commentaire : `runwright config --complete`), complète `AGENTS.md`, crée sur GitHub les types d'issue (`Feature`, `Bug`, `Task`, `Slice`) et les champs
`Runwright Size` et `Runwright Trust`. Contrôle le fichier : `[proof] command` doit être la commande dont le succès veut dire « vert ».
Sans elle, `proof` refuse.

## 3. Démarrer le monitor et le dashboard

`/runwright:setup` les a déjà démarrés. À la main, sinon :

```
runwright monitor                 # dans son propre terminal Orca, un seul
runwright dashboard               # dans son propre terminal Orca : http://127.0.0.1:7800 (--port pour changer)
```

Le monitor réveille le first-mate quand sa boîte a du non-lu ; au repos, aucun token n'est consommé.

## 4. Un `quick` sur une petite issue

Crée une petite issue claire (un bug de une ligne, un texte à changer), ouverte, sans *Blocked by*. Puis, depuis le
first-mate ou à la main :

```
runwright launch quick --project owner/repo --issue 12
```

Le lancement refuse, en anglais et avec la raison, si l'issue est fermée, déjà jouée, bloquée, ou si la capacité est
atteinte. Sinon il crée le run et l'ouvre dans un terminal Orca (`runwright run <id>`). Le run : worktree, un tour du
developer, preuve, push, PR, merge, nettoyage.

## 5. Suivre sur le dashboard

Ouvre le dashboard : le run apparaît dans l'onglet de son workflow, avec son nœud courant, ses événements, ses
rapports et ses coûts. Côté terminal : `runwright status --project owner/repo`.

## 6. Répondre à une escalade

Un run qui ne peut pas avancer passe en `escalated` et écrit une escalade (cause, contexte, ce qui a été tenté) dans la
boîte de son propriétaire : le first-mate, ou le captain d'une mission. Le monitor le réveille. En main propre :

```
runwright check                                   # lit et acquitte la boîte (--as captain:<projet>:<milestone>)
runwright remedy <run> retry --instruction "relis le test qui échoue"
runwright remedy <run> answer --answer "oui, garde l'ancien format"      # cause `question`
runwright remedy <run> send_back --node code --instruction "..."
```

Remèdes : `answer`, `retry`, `send_back`, `consult`, `reask`, `resume`, `rerun_ci`, `park`, `override`, et `approve` /
`revise` pour un gate. Ajoute `--decided-alone` quand un agent tranche seul : c'est journalisé et marqué `decided-alone`
sur l'issue. Une cause `integrity` va toujours au director.

## 7. Un `build` supervisé

```
runwright launch build --project owner/repo --issue 14 --trust supervised
```

En `supervised`, tous les gates sont `ask` : le run s'arrête au gate `plan` (après le plan de l'architect) et escalade
`gate.plan`. Lis le plan sur l'issue, puis `runwright remedy <run> approve` (ou `revise --instruction "..."`). Le run
enchaîne code, preuve, PR, review du reviewer, CI, puis s'arrête au gate `merge` : merge la PR sur GitHub (le monitor
approuve le gate) ou `runwright remedy <run> approve`. En `review` (le défaut), seul le merge attend ; en `full`,
rien n'attend. Le niveau vient du champ `Runwright Trust` de l'issue, sinon de `[trust] default` ; `--trust` et `--gate` ne
peuvent que serrer.

## 8. Un `shape`

```
runwright launch shape --project owner/repo --request "permettre d'exporter les rapports en CSV"
```

Pas d'issue : le product cadre la demande, l'architect donne la taille (`small` ou `medium`) et les points techniques, puis le gate
`ready`. Après `approve`, l'action `publish_issues` crée les issues (type, taille, milestone, *Blocked by*). Elles
sont ensuite jouables par `quick` ou `build`. Pour une capability entière, `frame` découpe en features et slices.

## Ce qui n'a pas encore été essayé contre un vrai Orca / GitHub

Tout le code passe ses 300 tests sur des fakes ; les adapters réels sont écrits d'après la documentation des CLI, pas
d'après une exécution. Au premier essai, le director surveille :

**Orca** (`runwright/adapters/orca.py`)
- **Les formes JSON des reçus sont supposées.** L'adapter cherche des clés par nom, où qu'elles soient : `messageId`
  / `id` (un message), `path` / `worktreePath` (un worktree), `dispatchId` (un worker), `terminalHandle` / `terminal` /
  `handle`, `status` / `state`, et des chaînes qui commencent par `run_` ou `term_`. Une clé différente donne une
  erreur « returned no ... id » ou un chemin vide.
- **Orca n'a pas d'accusé par message.** `ack` est tenu par Runwright dans `~/.runwright/orca-boxes.json` (liste `acked`) et
  `check` lit toujours en `--peek`. Ce fichier est donc l'état des boîtes : ne pas le supprimer en route.
- **La boîte nommée crée un terminal.** `first-mate` et `captain:...` sont chacun un terminal titré plus une Run Orca
  liée (`terminal create`, puis `orchestration run-create --from`) : vérifie qu'il n'apparaît pas un terminal en trop
  ni que la boîte du first-mate est créée deux fois.
- **Le format des messages** : une ligne d'en-tête JSON `{"runwright": "message", ...}` puis le corps JSON, dans `--body`.
  Un message natif d'Orca (`worker_done`, `ask`) est traduit ; si Orca change ses champs, il devient un simple `fact`.
- **Les questions des workers** passent par `orchestration ask`, la réponse par `orchestration reply` : le worker
  doit être réveillé avec la réponse.
- **Les workers** : `worker-start --spec-file -` (prompt sur l'entrée standard), `worker-stop`, `worker-show`. Une
  relance (`reask`, `resume`) écrit dans le terminal du worker : il faut que son handle soit connu.
- **`runwright run` dans son terminal** : le terminal du run est ouvert par `terminal create --command ... --keep-open` ;
  le monitor suit le pid et le handle du terminal pour dire qu'un run est mort.
- **L'attente** : `check --wait --timeout-ms` d'un run bloque jusqu'à un message ; vérifie qu'elle rend bien la main
  à l'échéance (sinon la relance d'un worker silencieux ne se déclenche pas).

**GitHub** (`runwright/adapters/github.py`)
- **GraphQL récent** : `issueType`, `issueFieldValues` / `issueFields` / `setIssueFieldValue` (champs d'issue, `Size`,
  `Mode`) et `blockedBy` / `addBlockedBy` sont des API récentes ; l'en-tête `X-Github-Next-Global-ID: 1` est envoyé.
  Un compte personnel peut demander `gh auth refresh -h github.com -s user`.
- Le champ ou le type absent est refusé avec un message : crée-les d'abord (`/runwright:init-project`).
- **Le milestone** : retrouvé par titre (`milestones(query:)`, 100 issues au plus) ; une mission en dépend.
- **La CI** : l'état agrégé (`none`, `pending`, `red`, `green`) est déduit des `statusCheckRollup` ; un dépôt sans CI
  rend `none`, que `wait_ci` n'accepte que s'il se déclare sans CI (`ci_required = false` dans son entrée `[[repos]]`,
  ou `[ci] required = false`) ; sinon le run escalade `wait_ci.no_checks`.

**Runwright lui-même**
- Le `repos` de la config est lu comme une liste de `{name, path}` par le moteur, alors que `/runwright:init-project`
  l'écrit comme une liste de noms : à vérifier sur un projet à plusieurs repos (sans `repos`, le projet a un seul repo,
  son dossier).
- Aucun worker (`claude`) n'a encore suivi les prompts des skills : les rapports par `runwright report` sont à lire de près.
- Le coût (table `costs`) n'est renseigné par rien d'automatique pour l'instant : les budgets de mission ne mordent pas.

Au premier essai, regarde dans cet ordre : `runwright status`, le dashboard, `~/.runwright/orca-boxes.json`, puis les événements
du run. Un run qui plante passe en `failed` (message sur la sortie d'erreur) et `runwright run <id>` le reprend.
