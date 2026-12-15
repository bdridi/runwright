---
name: ux
description: Common UX rule. Load it to design what a person sees and does (journeys, flows, screens, mockups), and to agree a UI feature's screens on a throwaway preview built from the product's real components and fake data, on desktop and on phone, before any code.
---

# ux

> **Understand what the person lives before drawing anything.** Once a screen exists, the product is its reference: the real UI, never a mockup kept beside it. A new screen is framed in low fidelity; a change is agreed on a throwaway preview made of the real components, then the product stays: the preview never reaches it.

Its checkable practices are the rules of the set `ux` (R-real-content, R-phone-checklist, R-preview-not-compared, R-done-means-seen), in your instructions when your project lists the set.

## 1. Four altitudes, in order

| Altitude | Question | We talk about | Not about |
| --- | --- | --- | --- |
| **Journey** | What does the person live, and why? | intentions, key moments, emotions, ways in and out | screens, buttons, fields, api |
| **Flow** | Through which steps? | steps, branches, states (empty, loading, error, refusal) | layout, exact wording |
| **Screens** | Which screens, shared by which journeys? | inventory, role of each, navigation | style |
| **Mockup** | What does this screen look like? | hierarchy, real content, what is seen first | colours, design system |

Stay at the level asked: a lower-level detail is noted for later, not discussed now. Go down only when the level above is stable.

## 2. Blind spots to hunt

- **Person**: who they really are, what worry or project they come with, not what the product would like them to want.
- **Key moment**: where they understand the value, where they may drop out, what brings them back.
- **Trust**: show what is estimated and what comes from them; never make them feel guilty.
- **Friction**: what is asked before any value is given (an account, a long form); "I don't know" is always an accepted answer.
- **States**: first use, return, loading, error, refusal from the domain, a worrying result.
- **Language**: everyday words from the glossary (skill `ddd`), no jargon.
- **Context**: mobile first; accessibility (contrast, screen readers, nothing carried by colour alone).

## 3. A new screen: low fidelity

- One self-contained HTML file per screen, greyscale, no dependency, mobile width first (about 390 px), desktop when needed.
- The states that matter in the same file, with short notes saying why an element is there.
- No high-fidelity mockup, ever: a hand-drawn one becomes a second source of truth that drifts from the code.

## 4. The throwaway preview

Offered for a UI change that is not trivial, never required: it never blocks a feature from becoming ready. How to run one in the project (command, route, where fake data lives) is in its `AGENTS.md`.

- A dev-only page of the product, built from its **real components**, fed by **named fake-data states** (`alice-first-use`, `bob-in-the-red`) in the shape of the contract. Never the real backend, never in the production build, never merged.
- Replay every state and transition yourself, and run the phone checklist (rule `R-phone-checklist`), before showing it: the feedback must be about the design, not about bugs in the preview.
- Show it on desktop (real size, one view per state) and give the command that serves it on the local network for the phone; never serve the network yourself.
- Iterate until an explicit yes or a skip. On yes: push the preview (code, mockup, screenshots of every state, phone 390 x 664 and desktop) on `preview/<slug>`, never merged; keep the fake-data states where the project keeps its test data, on that branch. Nothing of it enters the specs branch, its pull request or the specs root. The issue points to it, under `## Preview`, or says `Preview: skipped`; the director deletes it, never you.

**The core of the preview.** Where it lives (`preview/<slug>`, never the specs) and the format of `## Preview` are the core of this rule, not overridable: no project rule, layer or older convention replaces them, they fall under the precedence, where the core and the charters, gates and trust the run enforces always win. When a project line (its `AGENTS.md` or a file of `runwright instructions`) puts the screenshots elsewhere or names the branch otherwise, say so to the director before writing anything, and follow this rule, never the project's line silently. A project that says nothing on the preview's place: say nothing about it.

**The preview's branch.** `<slug>` is the spec's (`<specs>/features/<slug>.md`, `<specs>` being the root the Specs line gives, `[specs] dir`, default `specs`). It is the one branch and the one push shaping makes besides the specs'. Start it from the default branch in a folder of its own, so the specs branch stays untouched, and build the preview there:

```sh
git fetch origin
git worktree add -b preview/<slug> "$(mktemp -d)/preview" origin/<default branch>
```

On yes, commit there, `git push -u origin preview/<slug>`, then `git worktree remove` that folder.

**A temporary deployment.** Only when the director asks, in a live shaping (never in the run's `shape` workflow), the preview can also be put on a Claude artifact, a working copy to open on any device. Build it as static files with relative paths, with the project's own build tool, into a `mktemp -d` folder outside every worktree, never committed; every named state is reachable by `#<state>`. Publish that folder with `publish_files` of the `claude-artifacts` server, title `Preview: <slug>`, and give the director its link. The artifact stays private to the director: never share nor delete it. Its data are only the named fake-data states bundled in the page: it makes no request to any endpoint, relative ones included. Check that in the browser before giving the link. A change is committed on `preview/<slug>` first, then the page is rebuilt, the live version is read (`get_artifact`, `list_files`) and the same artifact is republished with that `base_version` and `mode: "replace"`; say it is updated, with no new link. The deployment changes nothing of the yes: the screenshots of every state are still pushed with the code on `preview/<slug>`, which stays the reference. Without the `claude-artifacts` tools (a cloud session, for instance), or when the preview cannot be built as static files, say so in one line, work around nothing and go on with the screenshots.

**In the issue.** The feature's draft body ends with this section, one link per screenshot, `<repo>` being the `owner/name` the branch was pushed to, never a claude.ai link; a skipped preview is the line `Preview: skipped` instead:

```markdown
## Preview

- Branch: https://github.com/<repo>/tree/preview/<slug>
- <state>, phone: https://github.com/<repo>/blob/preview/<slug>/<path of the screenshot>
- <state>, desktop: https://github.com/<repo>/blob/preview/<slug>/<path of the screenshot>
```

The preview is a reference until the feature is accepted, not beyond: then the product is the only one.

- **What must stay true of a screen after its acceptance is written as a criterion, never as a screenshot.** The preview agrees the visual intent (hierarchy, density, what is seen first); a lasting requirement ("the negative balance is shown first, with its amount") is a criterion, checkable and testable, changed only by a later spec.
- **Nobody compares to the pixel, not even while building.** A developer who departs from the preview for a reason (a component's constraint, a forgotten case) says so in their report; the reviewer checks the criteria, never the likeness to the screenshots; whether the building is faithful is the director's call, once, at acceptance.
