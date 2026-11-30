---
name: ux
description: Common UX rule. Load it to design what a person sees and does (journeys, flows, screens, mockups), and to agree a UI feature's screens on a throwaway preview built from the product's real components and fake data, on desktop and on phone, before any code.
---

# ux

> **Understand what the person lives before drawing anything.** Once a screen exists, the product is its reference: the real UI, never a mockup kept beside it. A new screen is framed in low fidelity; a change is agreed on a throwaway preview made of the real components, then the preview goes and the product stays.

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
- **Language**: everyday words from the glossary (rule `ddd`), no jargon.
- **Context**: mobile first; accessibility (contrast, screen readers, nothing carried by colour alone).

## 3. A new screen: low fidelity

- One self-contained HTML file per screen, greyscale, no dependency, mobile width first (about 390 px), desktop when needed.
- **Real content**: real first names, plausible amounts, the real copy in the product's language. Never lorem ipsum.
- The states that matter in the same file, with short notes saying why an element is there.
- No high-fidelity mockup, ever: a hand-drawn one becomes a second source of truth that drifts from the code.

## 4. The throwaway preview

Offered for a UI change that is not trivial, never required: it never blocks a feature from becoming ready. How to run one in the project (command, route, where fake data lives) is in its `AGENTS.md`.

- A dev-only page of the product, built from its **real components**, fed by **named fake-data states** (`alice-first-use`, `bob-in-the-red`) in the shape of the contract. Never the real backend, never in the production build, never merged.
- Replay every state and transition yourself, and run the phone checklist (section 5), before showing it: the feedback must be about the design, not about bugs in the preview.
- Show it on desktop (real size, one view per state) and give the command that serves it on the local network for the phone; never serve the network yourself.
- Iterate until an explicit yes or a skip. On yes: keep the screenshots of every state (phone 390 x 664 and desktop) with the feature, keep the fake-data states where the project keeps its test data, drop the preview code. The issue lists them under `## Preview`, or says `Preview: skipped`.

## 5. Phone checklist

A screen is never agreed from the desktop alone.

- [ ] What must be seen without scrolling is seen at 390 x 664 and 412 x 780
- [ ] Every gesture and its effect are on screen together
- [ ] No action appears twice at once (a fixed bar and a card with the same button)
- [ ] The person knows where they are without scrolling back up
- [ ] Touch targets are at least 44 px high

## 6. Review against the preview

When the issue lists screenshots, the reviewer runs the branch's screen on the same fake-data states and sizes and compares: blocks, order, content, copy, states. A difference is a blocking point unless the issue defers it. None listed, or `Preview: skipped`: nothing to compare.

**Done means seen**: a lofi, a preview or a screen is done only once the person who decides has actually seen it.
