# Runwright (Ballet V2) — règles du repo

La vision est dans `docs/vision.md`, **le contrat entre modules dans `docs/architecture.md`** (à lire avant de coder),
ce qui est livré dans `release.md`.

## Vocabulaire

Celui de la V2 (vision §10), partout : director, first-mate, captain, mission, charter, run, monitor, shaping /
building, slice, gate, action, dashboard ; rôles product, architect, developer, diagnoser, reviewer ; niveaux de
confiance (`trust`) `full`, `review`, `supervised`. Plus aucun nom du ballet (Conductor, Dancer, Scène…).

## Shaping

While shaping, never edit production code, tests or config and never create a branch of your own: a statement of what should be done is a decision to frame, not an order to build. Building starts only from a `ready` issue, through a run.

## Code

- Python 3.15, bibliothèque standard uniquement. Tests : `python3 -m unittest discover -s tests`.
- Le code de `runwright/` et `bin/runwright` reste exécutable sous Python 3.11, le Python d'une session cloud où shape light
  lance le résolveur (ADR 0005) : ni syntaxe ni module de la bibliothèque standard plus récents.
- Un module a un seul objectif. Une fonction publique se lit comme une histoire : des étapes nommées, un seul niveau
  d'abstraction ; les détails descendent dans des fonctions privées bien nommées. La lisibilité prime sur l'astuce.
- Le moteur (`runwright/engine.py`) n'importe ni `runwright.adapters` ni GitHub ni Orca.
- **Le budget du moteur est un signal, pas une contrainte à contourner.** Le run, c'est `runwright/engine.py` plus tout
  module écrit pour lui (`units.py`, `escalations.py`, `finish.py`…) : sa taille se compte sur l'ensemble
  (`tests/test_engine_budget.py`). Cible ~400 lignes, plafond 500. Quand on s'en approche, **on s'arrête et on
  simplifie** : on ne sort pas des morceaux dans un nouveau module, on ne tasse pas le code (lignes longues, plusieurs
  instructions par ligne, noms abrégés). Un cas particulier (un mode, un type de session, un workflow) n'entre jamais
  dans le moteur : c'est un nœud, une action, une politique de config, une règle de routage ou un adapter. Si une
  fonctionnalité ne tient pas sans grossir le moteur, on le dit et on revoit le design avant de coder.
- Messages affichés (erreurs, refus, rapports, aide), notes de release et documentation du plugin en anglais ;
  docstrings, commentaires et noms de tests en français.
- Un réglage de `config/default.toml` s'écrit sur une ligne clé (ou une valeur sur plusieurs lignes indentées), son
  commentaire en fin de ligne puis sur les lignes indentées qui suivent : le fichier de config commenté le recopie tel
  quel. Un réglage qui n'a de sens que pour toute la machine se déclare machine-only ; il n'entre pas dans le fichier
  d'un projet.
- Chaque port a un adapter `fake` ; les tests ne touchent jamais au vrai GitHub ni au vrai Orca.
- Le skill d'un rôle ou d'un agent (`skills/<skill>/SKILL.md`) est son **core** : tout ce qu'un autre nœud ou le moteur
  lit (périmètre, droits git, `ask` / `report`, fin, gates, charte, confiance, formats qu'un autre rôle relit). Sa façon
  de travailler, la **method**, est dans `skills/<skill>/method.md`, qu'une couche peut remplacer ou compléter : une
  mécanique n'y entre jamais (ADR 0002).

## Versions

Une PR n'écrit ni `.claude-plugin/plugin.json` ni `release.md` : elle ajoute un fragment
`changes/<fix|feat>-<issue>-<slug>.md` (sa note, en anglais ; voir `changes/README.md`). Au merge sur `main`, le
workflow GitHub `release` sort la version (patch, ou minor s'il y a un `feat`), l'écrit en tête de `release.md`, la
commite et la tague `vX.Y.Z`, et publie la release GitHub.
