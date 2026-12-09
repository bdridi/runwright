# English UI: the whole dashboard speaks English

Source: the director, interactive shaping of 2026-12-07 (`shape-req-1bd5`), agreed on a preview.

## Problem

The dashboard's words are French (« Vue d'ensemble », « Coûts », « il y a 5 min 53 », « Réinitialiser les filtres »),
its dates and numbers are formatted `fr-FR`, while the product, its docs, its roles and its other surfaces (the
Runwright CLI, issues, specs) are English. The director reads two languages on one screen, and a French sentence next
to a status word like `escalated` is neither one nor the other.

## Proposal

Every word the dashboard shows is English: labels, menu entries, status words, empty states, tooltips, buttons, column
headers, relative dates, error messages. Dates and numbers follow English conventions (`en-GB` times, 24 h clock; a
dot for decimals; a comma for thousands). The wording is the one of the preview (`## Preview`). No language switch:
English is the only language.

## Criteria

**C1: menu, headings and filters.**
Given the dashboard, then the sidebar and the page read: « Vue d'ensemble » → "Overview", « Coûts » → "Costs",
« Missions » → "Missions", « Insights » → "Insights" (renamed by `clinic`), « Tous les projets » → "All projects",
« Réinitialiser les filtres » → "Reset filters". The Workflows status filter reads « Tous, Actifs, Escaladés, Terminés,
Échoués, En pause » → "All, Active, Escalated, Done, Failed, Parked" (renamed again by `director-run-statuses`), and
the status words « en cours, en attente, escaladé, terminé, échoué, en pause » → "running, waiting, escalated, done,
failed, parked".

**C2: empty states, tooltips and buttons.**
Given an empty database, then « Aucun run dans la base. » → "No run in the database."; on a quiet project,
« Rien ne tourne sur ce périmètre. » → "Nothing is running in this scope."; with filters that match nothing,
« Aucun run ne correspond aux filtres. » → "No run matches the filters."; « Aucune mission. » → "No mission.";
« Aucun projet inscrit. » → "No project registered.". Every `title` attribute (tooltip) and `aria-label` is English
too. No French word remains in the served page: the page's text contains none of « Aucun », « Vue », « il y a »,
« Coûts », « terminé ».

**C3: relative dates and durations.**
Given an event 5 min 53 s ago, then « il y a 5 min 53 » → "5 min ago" (seconds are dropped above one minute); 3 min ago
→ "3 min ago"; under a minute → "just now"; a mission started 46 h ago → « démarrée il y a 46 h » → "started 46 h ago".
Given the quota resets on Monday at 22:48, then it reads "resets Mon 22:48" (English weekday, 24 h clock, never
« lun. 22:48 »).

**C4: numbers and dates.**
Given a cost of 6.4 dollars and 1,234 tokens, then the page shows "$6.40" and "1,234" (never « 6,40 $ » nor a narrow
no-break space as thousands separator). A run's start time reads "7 Dec, 14:05" (English month, 24 h), never
« 7 déc., 14:05 ». The words "run", "runs" are pluralised the English way ("1 run", "2 runs", never « run(s) » nor
« 1 run(s) »).

## Out of scope

- Any i18n, translation file or language switch: English only, the strings stay in the page.
- The wording of the data the dashboard displays and does not own: issue titles, branch names, agent transcripts,
  mission reports, escalation context written by the engine (already English).
- Renaming statuses, sections or menu entries beyond translating them: `director-run-statuses`, `clinic` and
  `brand-and-section-menu` own their new words.
- The CLI, the roles and the engine's messages.

## Glossary

No new word: the UI wording of existing terms is their English one (run, workflow, mission, escalated, parked).

- **steering** (the `pilotage` cost of the first-mate and the captains, UI "steering"): « dont pilotage $58.72 » becomes "incl. steering $58.72", the same word as `issue-cost-by-role`.

## Preview

The wording is visible on every screenshot of the preview, e.g. (`specs/features/english-ui/`): `desktop-overview-busy.png`,
`desktop-workflows-busy.png`, `phone-overview-busy.png`. Fake-data states: `busy-machine`, `quiet-docked`.

Preview code and fake-data states (shared by the ten features of the mission): `specs/features/dashboard-voyage/preview-reference.diff`, `specs/features/dashboard-voyage/states.js`.
