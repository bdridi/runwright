# Runwright

Runwright (la V2 de Ballet, nom de travail *Adze* jusqu'à 0.5.5) fait travailler des agents Claude sur un projet
GitHub, dans Orca, sans session qui relaie : fiable, légère, flexible, extensible.

L'idée tient en une phrase : **ce qui est mécanique est joué par du Python, ce qui demande du jugement est confié à un
agent**. Un workflow décrit en YAML ce qu'il faut faire ; un moteur bête l'exécute pas à pas ; les agents n'écrivent
que ce qui demande de réfléchir (une spec, un plan, du code, une relecture, une décision).

## Comment ça marche

```
   director ◄── first-mate ─────── lance ───────┐
   (parole)      │  un par machine,             │
                 │  tous les projets            ▼
                 └─ lance ─► captain ── lance ─► run ── un par workflow en cours
                             un par mission      │  (une issue, ou aucune : shaping)
                                                 │
   les messages : boîtes Orca ◄──────────────────┤  rapports des rôles, faits, remèdes, escalades
        ▲                                        │
     monitor (un seul, observe)                  ├─► eventStore : le journal (SQLite, le dashboard)
                                                 └─► codeHost (GitHub) · orchestrator (Orca)
```

### Les pièces

- **Workflow** : un fichier YAML, un graphe de nœuds. Un nœud est un tour d'agent (`role`), une action déterministe
  (`action` : créer le worktree, lancer la preuve, pousser, ouvrir la PR, attendre la CI, merger…), une décision
  (`gate`) ou un groupe joué ensemble (`parallel`). Chaque résultat mène au nœud suivant (`on:`), avec des retours
  plafonnés (`max`) ; un résultat imprévu escalade.
- **Run** : l'exécution d'un workflow sur une issue (building) ou une demande (shaping). Il tourne dans son propre
  terminal Orca (`runwright run <id>`), sauvegarde son état après chaque pas et reprend où il s'est arrêté ; ses actions
  sont idempotentes. Il lance les **workers** (des sessions Claude, une par tour de rôle) et lit leurs rapports.
- **Rôles** : `product` (cadre le besoin), `architect` (le plan technique), `developer` (le code), `reviewer` (la
  relecture). Chacun a son skill, son modèle et la liste des résultats qu'il peut rendre.
- **Agents qui jugent** : le **first-mate** (un par machine, l'unique interlocuteur du director) et un **captain** par
  **mission** (un milestone GitHub). Ils lancent les runs, répondent aux escalades par des remèdes (`retry`, `send_back`,
  `answer`, `park`…) sous leur **charter**, et notent ce qu'ils ont décidé seuls. Au repos, ils ne consomment rien.
- **Monitor** : un seul par machine. Il observe (GitHub, les runs, les workers), envoie des **faits** (`issue.triggered`,
  `run.done`, `ci.red`, `worker.dead`…) et réveille un agent dès que sa boîte Orca a du non-lu.
- **Director** : vous. Le dernier recours, pas la première question. Vous validez ce qui est publié (`proposed` →
  `ready`), démarrez les missions, tranchez ce que la charte interdit.
- **Journal** : une base SQLite (`~/.runwright/runwright.db`) : runs, événements, missions, coûts. Le **dashboard**
  (`http://127.0.0.1:7800`) la lit : graphe de chaque run, escalades, missions, coûts et quota de Claude.

### Le chemin d'une feature

1. **Shaping** : `/runwright:shape "<demande>"` dans votre session (interactif), ou le workflow `shape` / `frame`
   (autonome). Le product écrit la feature, l'architect donne son avis (taille `small` ou `medium`, slices) ; les specs sont mergées
   par une PR et les issues publiées en `proposed`.
2. **Validation** : vous passez l'issue à `ready` sur GitHub. Le statut d'une issue déclenche un workflow par la table
   `[triggers]` (voir plus bas) : `ready` démarre le building.
3. **Building** : le monitor envoie `issue.triggered` ; le first-mate (ou le captain) lance `runwright next`, qui démarre le
   workflow que la table `[triggers]` donne pour le statut, le type et la Size de l'issue (par défaut `Bug` → `heal`,
   `tiny` et `small` → `strict-quick`, `medium` et `large` → `build`). Le run crée le worktree,
   fait écrire le plan puis le code, lance la preuve, ouvre la PR, la fait relire, attend la CI et merge.
4. **Escalade** : quand un run bloque (preuve rouge en boucle, question au propriétaire, gate), il écrit au first-mate
   ou au captain, qui répond par un remède ; seul ce qui sort de la charte remonte jusqu'à vous.

### Les workflows intégrés

| Workflow | Famille | Ce qu'il fait |
|---|---|---|
| `shape` | shaping | une demande ou une ligne de backlog devient une feature prête |
| `frame` | shaping | une capability devient des features et leurs slices, par consensus product + architect |
| `qualify` | shaping | une Opportunity `proposed` reçoit un verdict (product, avis de l'architect) en commentaire et passe `qualified` |
| `build` | building | une issue devient une PR mergée : plan, code, preuve, review, CI |
| `quick` | building | une issue devient une PR mergée : developer, preuve, merge, sans plan ni review |
| `strict-quick` | building | une issue devient une PR mergée : sans plan, mais validée par un reviewer avant publication (défaut des issues `small`) |
| `heal` | building | un Bug devient une PR mergée : diagnostic et test rouge, remède, preuve, validation, CI |
| `spike` | building | un Spike `ready` : l'architect vérifie l'hypothèse avec du code jetable sur sa branche, poussée sans PR ; conclusion `outcome:*` et rapport sur l'issue, qui est fermée |

Un projet ajoute les siens dans `<projet>/.runwright/workflows/*.yaml` (un fichier du même nom remplace l'intégré).

### Quel workflow démarre une issue : `[triggers]`

Une table, en couches comme `[trust]` (plugin < machine `~/.runwright/config.toml` < projet `.runwright/config.toml` <
ordres de la mission). Une cellule `"<statut>.<Type>.<size>" = "<workflow>"` ; `*` vaut n'importe lequel ; la cellule la plus
précise gagne (`statut.Type.size`, `statut.Type`, `statut.*.size`, `statut.*`) ; `""` ne démarre rien.

```toml
[triggers]
"ready.Task.large"     = "frame"         # une grosse Task se découpe d'abord
"ready.*.small"        = "quick"         # le quick nu pour les petites issues
"proposed.Opportunity" = ""              # ce projet ne qualifie pas ses Opportunities
```

`runwright config --effective --project p --issue N` dit quelle cellule a décidé, et de quelle couche. Un ancien
`[launch.by_type]` / `[launch.by_size]` est refusé (le message donne les cellules à écrire) ; `improve` n'existe plus : `build`.

## Installation

Prérequis : macOS ou Linux, `python3` récent (bibliothèque standard seulement), `git`, `gh` connecté (scope `repo`),
`claude` (Claude Code) et l'application **Orca ouverte**.

Trois gestes (le repo est privé : `gh` ou git doit pouvoir le cloner) :

```
claude plugin marketplace add bdridi/runwright          # 1. le marketplace `runwright`, suivi sur GitHub (main)
claude plugin install runwright@runwright               # 2. le plugin (ou `/plugin install runwright@runwright`)
```

Pour essayer une branche non publiée, un marketplace local reste possible : `claude plugin marketplace add
/chemin/vers/le/clone` déclare le même nom `runwright` (retirer d'abord celui de GitHub).

3. Dans une nouvelle session Claude Code : **`/runwright:setup`**. Le skill vérifie les outils, puis lance `runwright
   setup` (la copie du plugin, `${CLAUDE_PLUGIN_ROOT}/bin/runwright setup`, tant que `runwright` n'est pas dans le
   `PATH`). Cette commande :
   - crée `~/.runwright/` et, s'il manque, `~/.runwright/config.toml` avec tous les réglages en commentaire ;
   - installe le **lanceur** `~/.local/bin/runwright` (et avertit si `~/.local/bin` n'est pas dans le `PATH`) ;
   - ouvre la boîte du first-mate et trois terminaux Orca dans `~/.runwright/` : le **first-mate**, le **monitor** et le
     **dashboard** (jamais en double : relancer la commande ne recrée que ce qui est mort).

   Le skill inscrit ensuite vos projets dans `~/.runwright/config.toml` et vous donne l'adresse du dashboard.

Puis, dans chaque projet : **`/runwright:init-project`** (sa config `.runwright/config.toml` avec la commande de preuve
active et tous les autres réglages en commentaire,
son `AGENTS.md`, les types d'issue et les champs `Runwright Status`, `Runwright Size` et `Runwright Trust` sur GitHub). Le pas à pas d'un premier essai est
dans `docs/getting-started.md`.

### Le lanceur

`~/.local/bin/runwright` ne contient aucune logique : il cherche dans le cache de Claude Code
(`~/.claude/plugins/cache/*/runwright/<X.Y.Z>/`, ou sous `CLAUDE_CONFIG_DIR`) la version la plus haute du plugin et lui
passe la main. Le CLI et les skills viennent donc toujours de la même copie, celle que Claude Code a installée, quel
que soit le marketplace. Sans plugin installé, il le dit et sort avec 1. Il ne remplace jamais un fichier `runwright`
qui n'est pas le sien.

## Mettre à jour

Depuis **votre** session Claude Code (jamais celle du first-mate ou d'un captain) : **`/runwright:upgrade`**. Ou à la
main :

```
claude plugin marketplace update runwright               # relit main sur GitHub
claude plugin update runwright@runwright                 # ou `/plugin update runwright@runwright`
runwright upgrade
```

Claude Code range chaque version dans son propre dossier du cache : sans nouvelle version dans
`.claude-plugin/plugin.json`, rien ne change. `runwright upgrade` fait ensuite, dans l'ordre :

1. **refuse** depuis une session d'agent (`RUNWRIGHT_CALLER` posée) ;
2. **refuse** tant qu'un run vit (`running`, `waiting`, `escalated`), en donnant leurs ids : le lanceur prend la
   nouvelle version à chaque appel, et un worker lancé avant l'upgrade rapporterait à un code plus récent que celui de
   son run. Ce refus **met la machine à quai** (`docking` : rien de neuf ne part, les runs vivants finissent) ; relancez
   l'upgrade quand le first-mate annonce `machine docked`. `runwright dock --park-gated` parque les runs qui attendent
   un gate du director, `runwright sail` renonce ; il n'y a pas de `--force` ;
3. pose `~/.runwright/upgrade.lock` : `runwright launch` refuse tant qu'il existe (retiré à la fin, même en cas
   d'erreur) ;
4. réinstalle le lanceur ;
5. **complète les fichiers de config**, celui de la machine et le `.runwright/config.toml` de chaque projet inscrit : un
   réglage neuf y arrive **en commentaire** seulement, rien ne change à l'exécution ; le rapport liste les ajouts par
   fichier, et nomme un projet dont le fichier manque ou ne se complète pas. Le fichier d'un projet modifié reste à
   commiter ;
6. **prévient sans redémarrer** le first-mate et les captains actifs (fait `runwright.upgraded`, avec les notes de
   release) : le monitor les réveille, ils rechargent leur skill et leur charte et vous le disent en une ligne ;
7. relance le **dashboard** puis le **monitor** dans leurs terminaux (leur code Python reste chargé tant qu'on ne les
   relance pas) ; un terminal mort est recréé ;
8. note la version dans `~/.runwright/version` et affiche le rapport, une ligne par étape, puis les notes de release
   entre l'ancienne et la nouvelle version ;
9. **fait repartir** une machine à quai (`sail`) : les runs parqués par le quai sont relancés.

Sur la même version, il dit `already on X`, rafraîchit le lanceur, complète les fichiers de config et ne prévient
personne.

**`runwright upgrade --restart-sessions`** : quand une notification ne suffit pas (un skill renommé, un prompt de
lancement changé, une session qui garde l'ancien skill), au lieu de prévenir, il ferme le terminal du first-mate et de
chaque captain actif et en ouvre un neuf, avec la même commande qu'au premier lancement. Les sessions repartent de
zéro : leur conversation est perdue, leur boîte et leur charte les remettent au travail.

## Migration depuis adze (0.5.x → 0.6.0)

0.6.0 renomme tout : le plugin, la commande, les skills (`/runwright:…`), `~/.adze` → `~/.runwright`, `.adze/` →
`.runwright/` dans les projets, `ADZE_*` → `RUNWRIGHT_*`. Seuls les blocs ```` ```toml # adze ```` déjà écrits dans les
issues et milestones sont encore relus. La migration se fait une fois, à la main, sans run vivant (`adze status`) :

1. **Arrêter l'ancienne pile** : fermer dans Orca les terminaux du first-mate et du monitor, arrêter le dashboard
   (`adze dashboard`, port 7800).
2. **Retirer l'ancienne installation** : depuis le clone, `git worktree remove ~/.adze/release`, puis
   `rm ~/.local/bin/adze` (le lien vers ce worktree).
3. **Déplacer l'état de la machine** : `mv ~/.adze ~/.runwright`, puis
   `mv ~/.runwright/adze.db ~/.runwright/runwright.db` (la config, le registre des projets, les boîtes Orca et le
   quota suivent).
4. **Renommer la config de chaque projet** : `git mv .adze .runwright` (avec ses `workflows/`), remplacer `adze` par
   `runwright` dans son `AGENTS.md` s'il le nomme, commit et merge.
5. **Changer de plugin** : `claude plugin uninstall adze@adze-local`, `claude plugin marketplace remove adze-local`,
   puis les gestes 1 et 2 de l'installation (le clone sur 0.6.0).
6. **Remonter la machine** : dans une nouvelle session Claude Code, `/runwright:setup` (installe le lanceur, rouvre le
   first-mate, le monitor et le dashboard), puis `runwright upgrade` une fois pour noter la version.
7. Retirer de la barre d'Orca l'ancien dossier `~/.adze` s'il y figure encore.

## Commandes

| Commande | Fait |
|---|---|
| `runwright launch <workflow> --project owner/repo [--issue N \| --request "..."] [--trust <niveau>] [--gate <gate>=ask]` | vérifie la capacité, le propriétaire et les *Blocked by*, fige la confiance et les gates, crée le run, l'ouvre dans un terminal Orca |
| `runwright next --project p [--issue N ...]` | lance ce que le statut de chaque issue déclenche, par la table `[triggers]` (le bloc de l'issue ne remplace que le workflow d'une cellule) |
| `runwright rework --project owner/repo --issue N [--anyway]` | passe l'issue en `rework` ; refusé tant qu'un spike qui la nomme comme source tourne encore, sauf `--anyway` |
| `runwright file-issue (--runwright \| --project p) --type Bug\|Task\|Feature\|Capability\|Opportunity\|Spike ...` | dépose une issue ; avec `--observation-file`, un défaut vu par un agent, dédoublonné par sa signature |
| `runwright migrate-fields --project p [--status-from "Ballet status"]` | à quai : recopie les anciens champs (statut, `Size`, `Trust`, `Mode`) et le bloc dans les champs `Runwright …` |
| `runwright run <id>` · `runwright resume <id> [--instruction t]` | joue un run (son terminal) ; reprend un run `parked` ou `failed` sur son nœud dans un nouveau terminal |
| `runwright abandon <id>` | renonce à un run `parked` ou `failed`, ou à un shaping interactif ouvert : retire ses worktrees, laisse les branches (nommées) et la PR |
| `runwright status [--project p]` | runs vivants, workers attendus, escalades ouvertes, runs parqués qui se reprennent, missions actives |
| `runwright journal <run> [--node n] [--kind k] [--last N] [--full]` | les événements d'un run, une ligne lisible chacun ; `--full` montre leur donnée entière (lecture seule) |
| `runwright check [--as <adresse>]` | lit et acquitte la boîte d'un agent |
| `runwright remedy <run> <remède> [--node --instruction --role --answer --repo --decided-alone]` | répond à une escalade |
| `runwright mission start\|report\|close --project p --milestone m` | une mission (un milestone) |
| `runwright workspace "<sujet>"` · `runwright publish <id> --drafts f.json` | le shaping interactif (`/runwright:shape`) |
| `runwright setup` · `runwright upgrade [--restart-sessions]` | installer la machine ; passer à la version installée |
| `runwright config --effective [--project p] [--issue N]` | chaque valeur effective et sa couche ; ce qu'un lancement résoudrait |
| `runwright config --complete [--machine]` | ajoute au fichier de config (du projet, ou de la machine) les réglages qu'il n'a pas, en commentaire |
| `runwright dock [--park-gated]` · `runwright sail` | mettre la machine à quai avant un upgrade ; la faire repartir (jamais un captain) |
| `runwright monitor` · `runwright dashboard [--port 7800]` | la boucle du monitor ; la page, sur 127.0.0.1 |
| `runwright workflows` | liste et valide les workflows (intégrés et du projet) |
| `runwright report`, `runwright ask`, `runwright progress` | pour les workers : rapport, question, note de progrès |
| `runwright statusline` | la statusline des sessions d'agent : note le quota de Claude |

Variables : `RUNWRIGHT_CALLER` (ou `--caller`) dit qui parle (`first-mate` par défaut, ou
`captain:<projet>:<milestone>` ; pour `dock` et `sail`, `director` par défaut) ; `RUNWRIGHT_FAKE=1` branche les adapters en mémoire, sans GitHub ni Orca ;
`RUNWRIGHT_HOME` (défaut `~/.runwright`) et `RUNWRIGHT_DB` déplacent la config de la machine et la base.

## Configuration

Fusion en couches, la plus proche gagne :

1. `config/default.toml` (le plugin : rôles, niveaux de confiance, charters, capacité, file, défauts) ;
2. `~/.runwright/config.toml` (la machine, et le registre des projets `[projects.<alias>]`) ;
3. `<projet>/.runwright/config.toml` (le projet : `proof`, `repos`, rôles surchargés, actions, `[fields]`, `[queue]`) ;
4. les ordres d'une mission (bloc ```` ```toml # runwright ```` de la description du milestone, table `[config]`).

Les fichiers de la machine et d'un projet montrent tout ce qui se règle : actif ce qui est choisi, en commentaire le
reste, avec son défaut. `runwright config --complete` (`--machine`) y ajoute ce qui manque.

Un rôle a un **core**, son skill (`skills/<skill>/SKILL.md` : ce que les autres nœuds et le moteur lisent), et une
**méthode**, sa façon de travailler (`skills/<skill>/method.md`). La machine (`~/.runwright/roles/`) puis le projet
(`<projet>/.runwright/roles/`) peuvent remplacer la méthode (`<rôle>.override.md`) ou y ajouter (`<rôle>.extend.md` ;
`<rôle>.md` est lu comme un ajout) ; le core, les chartes, les gates et la confiance gagnent toujours. Le prompt d'un
tour cite ces fichiers ; le first-mate, le captain et `/runwright:shape` demandent les leurs à
`runwright instructions --role <rôle> [--project <p>]`.

La **philosophie du director** est ce que chaque agent applique, en markdown et dans les mêmes couches (plugin,
`~/.runwright/philosophy/`, `<projet>/.runwright/philosophy/`) : les valeurs (`values.md`), toujours lues, qui
s'empilent d'une couche à l'autre (un `values.md` `off: true` écarte celles d'en dessous et met son texte à leur
place) ; les règles (`rules/R-<nom>.md`), filtrées par rôle (`roles: [reviewer]`) ; les méditations
(`meditations/<id>.md`, une `line` et les moments `when`), listées par moment et ouvertes à ce moment. Le plugin livre
quelques valeurs par défaut, des méditations et des règles (`philosophy/`). Ses règles sont rangées par set (`tdd`,
`bdd`, `ddd`, `clean-code`, `ux`) : un projet liste les siens (`[philosophy] sets` dans `.runwright/config.toml`, aucun
par défaut), le reviewer lit toujours `clean-code` et le diagnoser `tdd`. Une couche plus forte remplace une règle ou
une méditation de même nom, ou la retire (`off: true`). Le core, les chartes, les gates et la confiance gagnent
toujours. `runwright instructions` imprime la même section, pour le first-mate, le captain et `/runwright:shape`.

## Développer

```
python3 -m unittest discover -s tests
```

Une PR n'écrit ni la version ni `release.md` : elle ajoute un fragment `changes/<fix|feat>-<issue>-<slug>.md` (une
note en anglais, voir `changes/README.md`). Au merge sur `main`, le workflow GitHub `release` sort la version, la
tague `vX.Y.Z` et publie la release. Runwright est aussi un projet Runwright (`.runwright/`) : ses défauts, déposés par
le first-mate ou un captain (`runwright file-issue --runwright`), partent en `heal`.

Python 3.15, bibliothèque standard seulement. Les tests n'appellent jamais le vrai GitHub ni le vrai Orca (chaque port
a un adapter `fake`), ni le vrai `~/.runwright` ou `~/.local/bin`. Le moteur (`runwright/engine.py` et ses satellites)
a un budget de 500 lignes, vérifié par `tests/test_engine_budget.py`. Les règles du repo sont dans `AGENTS.md`.

Pour aller plus loin : `docs/vision.md` (le pourquoi), `docs/architecture.md` (le contrat entre modules),
`docs/getting-started.md` (le premier essai), `release.md` (ce qui est livré).
