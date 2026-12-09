# V2 · Vision : fiable, légère, flexible, extensible

> Vision en cours, discussion du 2026-11-30. Elle remplace la direction de `opp-106-workflows.md` (six ports,
> Conductor en session) sans en jeter l'analyse du code d'aujourd'hui. Rien n'est implémenté.
>
> **Statut de chaque point** : ✅ validé · 🟡 proposé, pas validé · ❓ ouvert (§11).
> **Noms** : ceux de la V2 (§10). `<plugin>` tient la place du nom du plugin, pas encore choisi.

## 1. Pourquoi une V2

| Douleur | Cause |
|---|---|
| Le director est sollicité sans arrêt, et parfois ne sait pas débloquer | l'agent de la machine est passif ; les scripts refusent au lieu de réparer ; une escalade est un texte libre |
| Le moteur est codé en dur et lourd (`scripts/` : 14 700 lignes, `ballet_rehearsal.py` : 3 211) | le chemin, la mécanique et les cas particuliers sont mêlés dans des drapeaux et des `if` |

Ce qu'on veut en sortie : **fiable** (un run reprend où il s'est arrêté, sans rejouer un merge), **léger** (aucun LLM
pour ce qui est mécanique, plus de session par élément), **flexible** (des workflows adaptés au travail),
**extensible** (un projet ajoute ses workflows et ses rôles sans toucher au core). Coût plutôt que cérémonie ; pas
d'usine à gaz, pas de god engine.

## 2. Le tout, en une image

```
   director ◄── first-mate ─────── lance ───────┐
   (parole)      │  un par machine,             │
                 │  tous les projets            ▼
                 └─ lance ─► captain ── lance ─► run ── un par workflow en cours
                             un par mission      │  (une issue, ou aucune : shaping)
                                                 │
   les messages : boîtes Orca ◄──────────────────┤  rapports des rôles, faits, remèdes, escalades
        ▲                                        │
     monitor (un seul, observe)                  ├─► eventStore : le journal (SQLite → Cloudflare, le dashboard)
                                                 └─► codeHost (GitHub) · orchestrator (Orca)
```

Deux choses séparées ✅ : **les messages passent par les boîtes d'Orca** (le transport, qui réveille) ; **la base est
le journal** (la mémoire, qu'on relit et qu'on affiche). Personne n'attend sur la base.

| Pièce | Son objectif | Ne fait jamais | |
|---|---|---|---|
| **run** | une instance du moteur : exécute bêtement un workflow YAML, pour une issue ou sans issue | choisir quoi lancer, juger | ✅ |
| **monitor** | un seul, surveille tout, envoie ses faits, réveille les agents | décider, lancer | ✅ |
| **first-mate** | l'agent de la machine : lance les workflows et les captains, débloque sous son charter, parle au director | jouer une mission (trop de contexte) | ✅ |
| **captain** | l'agent d'une mission : répartit les éléments et lance leurs workflows, débloque sous son charter | jouer un élément | ✅ |
| **eventStore** | garde le journal et l'état des runs ; aucune logique | réveiller quelqu'un | ✅ |

Trois interfaces, chacune avec un adapter `fake` pour les tests ✅ :

| Interface | Aujourd'hui | Opérations |
|---|---|---|
| `codeHost` | GitHub | issues, milestones, champs, liens, PR, CI, merge |
| `orchestrator` | Orca | worktrees, workers (lancer, envoyer, lire, arrêter), sessions des agents, boîtes (`send`, `wait`) |
| `eventStore` | SQLite, copié vers Cloudflare | journal, état des runs, coûts |

- **Plus de Conductor-LLM** ✅ : un run est un processus Python, pas une session qui relaie `NEXT`.
- **Qui lance** ✅ : le first-mate ou un captain, quel que soit le type de workflow. La capacité (couloirs, plafonds,
  *Blocked by*) est gardée par la commande de lancement elle-même 🟡, pas par une pièce de plus.
- **Le partage des rôles est la défense contre le god engine** : le monitor voit, le run exécute, les agents jugent
  et lancent. Aucune pièce ne fait deux de ces choses.

## 3. Les workflows

### 3.1 Deux familles, des workflows adaptés ✅

| Famille | Espace | Entrée | Sortie | Workflows intégrés (exemples) |
|---|---|---|---|---|
| **shaping** | problème | un besoin, une ligne, un CAP | des issues prêtes (features, slices, *Blocked by*), ADR stratégiques | cadrage complet ; cadrage léger d'un CAP déjà spécifié |
| **building** | solution | une issue | une PR mergée | planifiée (`medium`) ; sans plan (`small`) ; `strict-quick` (défaut) = developer + preuve + reviewer + merge, `quick` = developer + preuve + merge |

- Des workflows **adaptés**, pas des « mini » versions : chacun est le bon chemin pour son travail.
- Un projet définit les siens dans `.<plugin>/workflows/`.

### 3.2 Les slices et les ADR ✅

- **Les slices naissent au shaping**, par consensus product + architect. Un building ne découpe jamais et ne renvoie
  jamais au shaping. Une issue trop grosse se joue quand même.
- **ADR** : stratégiques au shaping (bounded context, contrat entre repos, stockage) ; tactiques et détails à la
  planification du building.
- **Un élément = une issue, toujours** : GitHub reste l'espace tampon entre shaping et building, et la trace de tout
  travail (une nuit autonome hors Ballet était invisible).

### 3.3 La grammaire 🟡

Un en-tête (`name`, `family`, `input`, `start`), quatre sortes de nœuds, deux fins :

| Nœud | Fait | Rend |
|---|---|---|
| `role` | un tour d'agent | le résultat de son rapport (`done`, `blocked`, `approved`, `rejected`…) |
| `action` | une action déterministe, ou une commande du projet | `ok`, `red` |
| `gate` | une décision (§7) | `approve`, `revise` |
| `parallel` | plusieurs branches à la fois | la combinaison des résultats |
| `done`, `escalate` | fin, ou remontée au propriétaire | — |

Transitions `résultat → nœud` ; un retour en arrière porte son plafond (`max`). Pas de langage d'expression.
**Une validation n'est qu'un nœud** : la retirer, c'est retirer un nœud. `for_each: repos` joue un nœud par repo
(multi-repo).

```yaml
name: quick
family: building
input: issue
start: code
nodes:
  code:
    role: developer
    on:
      done: proof
      blocked: escalate
  proof:
    action: proof
    on:
      ok: push
      red:
        next: code
        max: 2
  push:
    action:
      - push
      - open_pull_request
    on:
      ok: wait_ci
  wait_ci:
    action: wait_ci
    on:
      ok: merge
      red:
        next: code
        max: 1
  merge:
    action: merge
    on:
      ok: done
```

Une seule forme, en blocs indentés : jamais d'accolades ni de crochets (la forme « JSON » de YAML) ✅. Elle est lue
par un parseur maison de ce sous-ensemble, en bibliothèque standard ✅ (OPP-104) : un écart est refusé avec sa ligne.

**Le protocole reste dans le run, jamais dans le YAML** 🟡 : relais des questions entre rôles, relance d'un worker
silencieux, sauvegarde après chaque pas, idempotence des actions, escalade au propriétaire.

### 3.4 Les rôles 🟡

Un rôle = un skill + une table (CLI, modèle) + un périmètre (ce qu'il peut écrire) + un contrat de rapport (les
résultats qu'il peut rendre). Le run ne connaît aucun rôle par son nom. Les quatre rôles intégrés (product,
architect, developer, reviewer) sont remplaçables ; un projet complète un skill ou ajoute un rôle sans toucher au core.

## 4. La mission et le captain ✅

- Une **mission** (ex. « finir CAP-008 ») est confiée à **un captain**, lancé par le first-mate sur la parole du
  director.
- **La mission n'est pas un workflow** : ce sont des ordres + le rôle captain (ses instructions).
- Le captain **ne joue pas les éléments** : il les répartit (ordre, couloirs, dépendances, déblocages) et lance pour
  chacun un workflow fixé par la mission, ou choisi par lui dans une liste autorisée.
- **Une mission est un milestone GitHub** ; ses issues sont celles du milestone. Le director ajoute ou retire une issue
  à la main. Une issue n'a qu'un milestone, donc au plus une mission.
- Chaque issue a **un seul propriétaire** : le captain de sa mission, sinon le first-mate.
- **Une seule mission active par projet** : pendant la mission, le captain tient les couloirs du projet ; le
  first-mate ne lance rien d'autre dans ce projet tant qu'un couloir est pris.

Proposé 🟡 :

- Les ordres (objectif, budget, workflows autorisés, charter propre) dans un bloc toml de la description du milestone.
- Le rapport du captain et la parole du director passent par les boîtes et le journal (le dashboard), puisqu'un
  milestone n'a pas de commentaires.
- Sur un projet à plusieurs repos, la mission est le milestone du même nom dans chaque repo.

## 5. Le charter ✅

Le first-mate et le captain ont chacun un **charter** : ce qu'ils résolvent seuls avant de solliciter le director.

**Le principe : agir puis rendre compte, plutôt que demander puis agir.** Un charter n'est pas une liste de
permissions : tout est permis sauf une courte liste d'interdits. Ce qui borne, c'est le budget et la trace, pas des
plafonds par remède.

| | captain (sa mission) | first-mate (la machine, et tout ce qui est hors mission) |
|---|---|---|
| **Fait seul** | tout ce qui fait avancer la mission : ordre, workflows, gates, remèdes, relances ; trancher une question de produit dans l'esprit de la spec ; créer dans le milestone les issues qui manquent (bug trouvé en route, test instable à réparer, cadrage d'un trou) ; changer de modèle un rôle qui échoue ; `override` d'une politique qui refuse à tort | tout ce qui fait tourner la machine : lancer, relancer, réparer l'infrastructure (registre, sessions, monitor), arbitrer la capacité entre projets selon leur priorité ; traiter les escalades hors mission avec la même latitude qu'un captain |
| **Jamais** | merger sans preuve verte ; contredire la spec validée ; sortir de l'objectif de la mission ; dépasser son budget | lancer une mission sans la parole du director ; dépasser le budget de la machine |
| **Toujours au director** | une cause `integrity` : `main` cassée, secret, historique réécrit, action destructive | idem |

- **La trace remplace la permission** : chaque décision prise seul est journalisée (le dashboard) et marquée sur son
  issue (`decided-alone`). Le rapport de fin de mission, et celui du first-mate chaque matin, les listent pour une
  revue après coup.
- **Pas de boucle** : la même cause deux fois sur une issue sans progrès, on change d'approche (autre modèle, autre
  workflow, `park`) au lieu de rejouer.
- **Une seule escalade possible** : un interdit ou une cause `integrity`. Le director reçoit alors la cause, ce qui a
  été tenté et une recommandation.
- Les charters par défaut vivent dans la configuration ; le bloc d'une mission peut les changer pour elle.

### 5.1 Modèle et rythme des agents qui jugent ✅

- **Au repos, aucun token** : le first-mate et le captain finissent leur tour et restent à leur invite. Le monitor,
  dans sa boucle, regarde leurs boîtes sans les consommer (`check --peek`, local, gratuit) et, s'il y a du non-lu,
  réveille l'agent dans son terminal (`orca terminal send`), une fois pour tout le lot. Plus de `wait` qui expire et
  repart toutes les 9 minutes, plus d'agent sourd (B4).
- **À chaque réveil**, l'agent lit tout son non-lu, relit ses ordres (son charter, et pour le captain le bloc du
  milestone), agit, puis se rendort.
- **Contexte** : quand il est presque plein, la session repart avec un récapitulatif tiré du journal.
- **Modèle**, réglable par agent : le captain sur Opus (peu de réveils, mais des décisions qui étaient celles du
  director : produit, `override`) ; le first-mate sur Sonnet (des réveils plus nombreux, surtout de l'infrastructure).

## 6. Escalades, remèdes, routage

### 6.1 Une escalade est typée 🟡

```toml
item    = "antimurphy#120"
node    = "proof"
cause   = "proof.red"
context = "3 tests rouges : http-api.test.ts:2450 …, PR #131"
tried   = { retry = 2 }
```

Elle va au propriétaire, qui diagnostique (lecture seule) puis renvoie un **remède** au run :

| Remède | Effet |
|---|---|
| `answer` | répond à la question en attente |
| `retry [consigne]` | rejoue le nœud courant |
| `send_back <nœud> [consigne]` | renvoie à un nœud précédent |
| `consult <rôle> <question>` | fait répondre un autre rôle, puis reprend |
| `reask`, `resume` | relances d'un worker |
| `rerun_ci` | relance la CI, puis reprend |
| `park` | met l'issue de côté |
| `override` | force une politique qui refuse à tort |

Le run applique le remède du propriétaire ; seul un interdit de son charter fait monter l'escalade d'un cran
(captain → first-mate → director). Une cause `integrity` va toujours au director : la cause, ce qui a été tenté, une
recommandation, une réponse en un mot.

### 6.2 Le routage : une adresse par fait ✅

Tout ce qui circule (fait du monitor, rapport d'un rôle, escalade, remède) est un **message adressé**, envoyé dans
une **boîte Orca**. Chaque pièce attend sur **sa seule boîte** : un run bloque sur `orca orchestration check --wait`,
un agent est réveillé par le monitor (§5.1).

- **Un run = une Run Orca.** Ses workers sont lancés dessous : leurs rapports et leurs questions (`ask`) arrivent
  déjà dans sa boîte, sans rien ajouter. Le first-mate et le captain ont chacun la leur.
- **Le monitor envoie ses faits** (`send --to run:<id>`) à l'adresse que donne la règle ci-dessous.
- **Fiable** : le run lit sans consommer (`--peek`), applique, journalise l'id du message, puis l'acquitte ; un
  message déjà journalisé est ignoré. Un run qui redémarre retrouve son non-lu.
- **Le dashboard en ligne** ne fait que lire le journal copié sur Cloudflare (des écritures en lot, aucune relecture
  par la machine). Une réponse tapée sur le dashboard est un fait du dehors : le monitor la ramène à son rythme et
  l'envoie à la bonne boîte.

Une règle unique résout l'adresse, au moment où le message est envoyé :

```
le sujet du fait ──► son issue ──► le run vivant de cette issue
   (worker → son run,            sinon le captain de sa mission
    PR → son issue)              sinon le first-mate
fait de machine ou de projet (capacité, Orca, main rouge) ──► first-mate
```

- Pas d'abonnements : un seul run vivant par issue, donc l'issue suffit comme clé.
- Un run sans issue (shaping) est joint par ses workers (registre worker → run).
- Le run n'a qu'un point d'attente : rapports, remèdes et faits arrivent dans la même boîte.
- Personne ne trie le flux : l'adresse est posée à l'envoi.

## 7. La confiance ✅

La confiance (`trust`) que le director accorde à un run règle ses gates : `ask` (attendre le décideur), `skip`
(passer), `park` (mettre de côté). Un seul workflow sert tous les cas : on ne multiplie pas les variantes.

| Niveau livré | Ce qui attend le director |
|---|---|
| `full` | rien : confiance totale |
| `review` | le merge : il relit la PR (et la merge lui-même) |
| `supervised` | chaque gate |

Le défaut est `review` partout : chaque projet ou chaque issue desserre s'il le veut.

- **Deux axes** : le niveau (choisi par issue, champ `Runwright Trust`) dit combien on fait confiance ; une clé qualifiée
  (`heal.merge`) dit la différence entre workflows sous un même niveau. Seules les exceptions s'écrivent.
- **Les couches** : plugin < machine < projet < mission < issue (`Runwright Trust`, bloc `gates`) < lanceur, figé au lancement.
- **L'asymétrie** : le lanceur (first-mate, captain) et les rôles pendant le run ne peuvent que **serrer** (le
  diagnoser demande le merge en `ask` pour un remède risqué). Seul le director desserre, sur l'issue ou dans la config.
- Dans une mission, le captain répond aux gates sous son charter, sauf le `merge` : il le porte au director.

## 7.1 La boucle de correction (`heal`) ✅

Runwright se répare avec Runwright. Le first-mate ou un captain voit un défaut (de Runwright, ou d'un projet) : il le
dépose (`runwright file-issue`), avec son observation, sa recommandation et la signature de la cause ; il ne le
corrige jamais lui-même. Un Bug part en `heal` : **diagnose** (le diagnoser qualifie, reproduit par un test commité
rouge, trouve la cause, propose le remède ; rapport sur l'issue), **remedy** (le developer), **retest and validate**
(le reviewer rejoue la reproduction), puis la PR avec les rapports. La confiance dit si le director relit.

La boucle se ferme sur la machine : au merge, la release sort seule (`changes/` → version, tag, release GitHub) ; le
director fait l'upgrade ; si la même signature réapparaît sur une version qui porte le correctif, le monitor le dit
au first-mate, qui redépose le défaut : l'issue est rouverte comme récidive. Les instructions propres à un projet
s'ajoutent à chaque rôle dans `.runwright/roles/<rôle>.md`.

## 8. Ce qui disparaît

✅ Le Conductor (session LLM) et les lignes `NEXT:` ; la planification qui crée des slices ; le retour building →
shaping ; le Premiere (le merge n'est qu'une `action`) ; le vocabulaire du ballet.
🟡 Les drapeaux de `ballet_rehearsal.py`, les libellés comme état, les réglages qui ne disent que « le director
dit-il oui ? » (`plan_approval`, `queue_approval_skipped`, `auto_launch`).

## 9. Garde-fous contre l'usine à gaz 🟡

- Aucun `if` propre à un cas dans le run : un nouveau cas est un nœud, une action ou une escalade.
- Le moteur sous ~500 lignes ; un nouveau workflow n'exige aucun mot de grammaire ; la liste des causes ne grossit
  pas chaque semaine. Un signal allumé : on s'arrête et on simplifie.
- Le moteur n'importe rien de GitHub ni d'Orca : il passe par les interfaces (test d'imports).

## 10. Le vocabulaire ✅

Un seul nom par concept, partout : doc, skills, clés de config, commandes.

| Concept | Avant (Ballet) | V2 |
|---|---|---|
| le dernier recours | Director | **director** |
| l'agent de la machine | Maestro | **first-mate** |
| l'agent d'une mission | capitaine | **captain** |
| des ordres à un captain | croisière | **mission** |
| ce qu'un agent fait seul | charte | **charter** |
| un workflow en cours (une instance du moteur) | Conductor | **run** |
| ce qui observe | Monitor | **monitor** |
| les deux familles | Workshop / Rehearsal | **shaping / building** |
| une part d'une feature | Slice | **slice** |
| un point de décision | porte | **gate** |
| une action déterministe | brique | **action** |
| la conclusion de `qualify` sur une Opportunity | — | **verdict** : pursue, reshape, not yet, drop, director decides |
| une hypothèse technique vérifiée par du code jetable (issue de type `Spike`, workflow `spike`) | — | **spike** : l'architect seul, sur sa propre branche du run, poussée sans pull request et jamais mergée |
| l'issue qu'un Spike sert (clé `source` du bloc de son issue, « Source: #90 ») | — | **source** : elle reçoit la ligne « Spiked in… » à la fin du spike |
| la conclusion d'un spike | — | **outcome** : confirmed, refuted, inconclusive (label `outcome:*`) |
| l'ADR qu'un spike écrit sur sa branche | — | **proposed ADR** : `docs/adr/spike-<issue>-<slug>.md`, statut `Proposed`, sans numéro ; un shaping l'adopte plus tard |
| le tableau de bord | Scène | **dashboard** |
| rôles | Dramaturg, Choreographer, Dancer, Critic | **product, architect, developer, reviewer** |
| modes | assisted / autopilot | **trust** : full / review / supervised |

## 11. Le dashboard : la Scène, gardée 🟡

La Scène d'aujourd'hui devient le dashboard, renommée, sans être refaite. Ce qui change :

- **Journal** : un onglet par workflow, tiré du journal (un workflow qui a des runs a son onglet), au lieu des onglets
  Workshops et Rehearsals écrits en dur : un workflow de projet apparaît sans toucher au dashboard.
- **Premieres** disparaît : le merge est le dernier pas d'un run de building.
- **Missions**, nouvel onglet : le milestone et son avancement, le budget, le rapport du captain, et les décisions
  prises seul (`decided-alone`) à revoir.
- Les noms des autres onglets passent au vocabulaire de la V2.

## 12. Questions ouvertes

1. Le nom du plugin : *Ballet* est pris par un produit d'orchestration d'agents (Brainfish, plugin Claude Code et
   connecteur Claude depuis août 2026). Shapewright écarté (long et lourd). Fermée 🟢 : **Runwright** (0.6.0, après le nom de travail *Adze*).
2. Un deuxième plugin : la V2 comme plugin neuf, dans un repo neuf, à côté de Ballet gelé ? Proposé 🟡.

Le chemin de livraison (par étapes, chacune validée sur un vrai projet) s'écrira une fois ces questions fermées.
