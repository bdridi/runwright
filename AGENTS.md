# Runwright (Ballet V2) — règles du repo

La vision est dans `docs/vision.md`, **le contrat entre modules dans `docs/architecture.md`** (à lire avant de coder),
ce qui est livré dans `release.md`.

## Vocabulaire

Celui de la V2 (vision §10), partout : director, first-mate, captain, mission, charter, run, monitor, shaping /
building, slice, gate, action, dashboard ; rôles product, architect, developer, reviewer ; modes `assisted`,
`autopilot`. Plus aucun nom du ballet (Conductor, Dancer, Scène…).

## Code

- Python 3.15, bibliothèque standard uniquement. Tests : `python3 -m unittest discover -s tests`.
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
- Messages affichés (erreurs, refus, rapports, aide) en anglais ; docstrings, commentaires et noms de tests en
  français.
- Chaque port a un adapter `fake` ; les tests ne touchent jamais au vrai GitHub ni au vrai Orca.

## Versions

Chaque version de `.claude-plugin/plugin.json` a son entrée en tête de `release.md`. La version est commitée puis
taguée `vX.Y.Z`.
