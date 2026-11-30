# Adze

Adze (la V2 de Ballet) fait travailler des agents sur un projet GitHub, avec Orca, sans session qui relaie : fiable,
légère, flexible, extensible.

- Un **workflow** est un fichier YAML (des nœuds `role`, `action`, `gate`, `parallel`) ; un **run** l'exécute bêtement,
  en Python, sans LLM pour ce qui est mécanique.
- Un run reprend où il s'est arrêté : son état est sauvegardé après chaque pas, ses actions sont idempotentes.
- Les agents qui jugent (**first-mate** pour la machine, **captain** pour une mission) dorment à leur invite : le
  **monitor** les réveille quand leur boîte Orca a du non-lu. Le **director** n'est que le dernier recours.
- Le journal (SQLite) est la mémoire ; le **dashboard** le lit.
- Un projet ajoute ses workflows et ses rôles sans toucher au core.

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

## Les workflows intégrés

| Workflow | Famille | Ce qu'il fait |
|---|---|---|
| `shape` | shaping | une demande ou une ligne de backlog devient une feature prête (ex-Workshop) |
| `frame` | shaping | une capability devient des features et leurs slices, par consensus product + architect |
| `build` | building | une issue devient une PR mergée : plan, code, preuve, review, CI (ex-Rehearsal) |
| `quick` | building | une issue devient une PR mergée : developer, preuve, merge, sans plan ni review |

## Installation

1. Plugin Claude Code, depuis ce repo (pas encore de marketplace) : `claude --plugin-dir <chemin de ce repo>`,
   ou l'installation locale de plugin de votre version de Claude Code.
2. `bin/adze` dans le `PATH` (par exemple `ln -s "$PWD/bin/adze" ~/.local/bin/adze`). Python récent, bibliothèque
   standard seulement ; `git`, `gh` (connecté), `claude` et l'application Orca ouverte.
3. Dans Claude Code : `/adze:setup` (une fois par machine), puis `/adze:init-project` dans chaque projet.

Le pas à pas du premier essai est dans `docs/getting-started.md`.

## Commandes

| Commande | Fait |
|---|---|
| `adze launch <workflow> --project owner/repo [--issue N \| --request "..."] [--mode assisted\|autopilot]` | vérifie la capacité, le propriétaire et les *Blocked by*, crée le run, l'ouvre dans un terminal Orca |
| `adze run <id>` | joue un run (le terminal d'un run), reprend un run interrompu |
| `adze status [--project p]` | runs vivants, escalades ouvertes, missions actives |
| `adze check [--as <adresse>]` | lit et acquitte la boîte de l'agent |
| `adze remedy <run> <remède> [--node --instruction --role --answer --decided-alone]` | répond à une escalade |
| `adze mission start\|report\|close --project p --milestone m` | une mission (un milestone) |
| `adze monitor` · `adze dashboard [--port 7800]` | la boucle du monitor ; la page, sur 127.0.0.1 |
| `adze workflows` | liste et valide les workflows (intégrés et du projet) |
| `adze report`, `adze ask` | pour les workers : rapport et question à leur run |

`ADZE_CALLER` (ou `--caller`) dit qui parle (`first-mate` par défaut, ou `captain:<projet>:<milestone>`) ;
`ADZE_FAKE=1` branche les adapters en mémoire, sans GitHub ni Orca ; `ADZE_HOME` (défaut `~/.adze`) et `ADZE_DB`
déplacent la config de la machine et la base.

## Configuration

Fusion en couches, la plus proche gagne :

1. `config/default.toml` (le plugin : rôles, modes, charters, capacité) ;
2. `~/.adze/config.toml` (la machine) ;
3. `<projet>/.adze/config.toml` (le projet : `proof`, `repos`, rôles surchargés, actions) ;
4. les ordres d'une mission (bloc ```` ```toml # adze ```` de la description du milestone, table `[config]`).

Les workflows du projet vivent dans `<projet>/.adze/workflows/*.yaml` ; un fichier du même nom remplace l'intégré.

## Tests

```
python3 -m unittest discover -s tests
```

Les tests n'appellent jamais le vrai GitHub ni le vrai Orca (chaque port a un adapter `fake`).

## Pour aller plus loin

`docs/vision.md` (le pourquoi), `docs/architecture.md` (le contrat), `docs/getting-started.md`, `release.md`.
