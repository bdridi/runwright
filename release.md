# Release notes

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
