# Release notes

## 0.2.0 — en cours

- Multi-repo en building : les repos d'une issue (`repos = [...]` de son bloc, corrigés par le plan de l'architect, sinon l'unique repo de code, sinon escalade `repos.unknown`) ; un repo `role = "home"` sert au shaping et au plan.
- Un état par repo (`context["repos"][<nom>]` : branche, worktree, PR, URL de la PR) à la place de `branch`/`worktree`/`pr` à plat ; PR ouverte dans le repo GitHub du repo (clé `project`).
- `build` et `quick` jouent `worktree`, `code`, `proof`, `publish`, `review`, `wait_ci`, `merge`, `cleanup` par repo (`for_each`) ; `build` planifie avant les worktrees.
- Ne rejouer que le repo fautif (`focus`) ; remèdes `retry` / `send_back` avec `--repo`.
- `for_each` rend le résultat commun des repos (`done`, `approved`…) au lieu de `ok`.
- Nouveaux modules `scope.py` (logique pure des repos) et `units.py` ; le moteur reste sous 500 lignes.
- `adze setup` (`adze/machine.py`) : crée `~/.adze/`, ouvre la boîte et le terminal du first-mate et celui du monitor (sauf s'ils sont vivants), les inscrit en base ; `/adze:setup` l'appelle au lieu d'étapes manuelles.
- Une escalade non livrée ne tue plus le run : il reste `escalated`, l'événement porte `undelivered: true` et l'erreur ; le monitor la relivre une fois dès que l'envoi passe (`escalation_delivered`). Nouveau module `escalations.py`.
- Reprise d'un run `failed` : `adze run <id>` le remet sur son dernier nœud (et renvoie l'escalade d'un gate) ; `adze resume <id>` l'ouvre dans un terminal, avec les garde-fous de `launch`.
- Le monitor garde le terminal que `setup` a inscrit pour lui.
- `publish_issues` écrit `repos` et `size` dans le bloc de l'issue ; `launch` lit `mode` dans ce bloc ; le monitor suit la PR de chaque repo.

## 0.1.0

- Contrat d'architecture (`docs/architecture.md`) et trois ports (`codeHost`, `orchestrator`, `eventStore`), chacun avec un adapter `fake`.
- Parseur du sous-ensemble YAML (`yamlish.py`, blocs indentés, erreurs avec numéro de ligne) et validation des workflows.
- Moteur (`engine.py`, sous 500 lignes) : un run exécute un workflow, sauvegarde après chaque pas, reprend sur son état, relaie les questions entre rôles, relance un worker silencieux, escalade avec une cause typée.
- Quatre workflows intégrés : `shape`, `frame` (shaping), `build`, `quick` (building) ; les workflows d'un projet vont dans `.adze/workflows/`.
- Remèdes du propriétaire : `answer`, `retry`, `send_back`, `consult`, `reask`, `resume`, `rerun_ci`, `park`, `override`, `approve`, `revise`.
- Gates et modes `assisted` / `autopilot`, politique par gate (`ask`, `skip`, `park`).
- Actions déterministes (`worktree`, `proof`, `push`, `open_pull_request`, `wait_ci`, `merge`, `publish_issues`, `comment_report`, `cleanup`), idempotentes par clé de pas ; un projet en ajoute par commande.
- Quatre rôles (product, architect, developer, reviewer) et deux agents (first-mate, captain) en skills, plus les règles tdd, bdd, ddd, clean-code, ux, et les skills `setup` et `init-project`.
- Adapters réels : GitHub par `gh` (issues, milestones, champs, *Blocked by*, PR, CI, merge) et Orca par `orca` (worktrees, workers, boîtes, terminaux), non encore essayés contre le vrai service.
- Base SQLite (`~/.adze/adze.db`) : runs, événements, messages vus, missions, coûts, agents.
- Lancement gardé (`adze launch`) : capacité, propriétaire unique, *Blocked by*, workflows autorisés par la mission ; refus en anglais avec la raison.
- Missions (un milestone, ordres en bloc toml, captain, budget, rapport) et charters par défaut.
- Routage par une règle unique d'adresse (run vivant de l'issue, sinon captain, sinon first-mate).
- Monitor : réveille les agents sur non-lu sans consommer, signale processus morts, CI et PR.
- Dashboard en lecture seule (127.0.0.1), repris de la Scène : un onglet par workflow, missions, escalades, coûts.
- CLI `bin/adze` : `launch`, `run`, `report`, `ask`, `check`, `remedy`, `status`, `mission`, `monitor`, `dashboard`, `workflows` ; `ADZE_FAKE=1` pour tout jouer en mémoire.
