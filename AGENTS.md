# Adze (Ballet V2) — règles du repo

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
- Le moteur (`adze/engine.py`) reste sous ~500 lignes et n'importe ni `adze.adapters` ni GitHub ni Orca.
- Messages affichés (erreurs, refus, rapports, aide) en anglais ; docstrings, commentaires et noms de tests en
  français.
- Chaque port a un adapter `fake` ; les tests ne touchent jamais au vrai GitHub ni au vrai Orca.

## Versions

Chaque version de `.claude-plugin/plugin.json` a son entrée en tête de `release.md`. La version est commitée puis
taguée `vX.Y.Z`.
