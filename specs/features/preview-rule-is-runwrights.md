# The preview's rule is Runwright's: a project rule never moves it

Source: interactive shaping with the director of 2026-12-16 (`shape-req-c6f7`), after the flownest J2 shaping.

## Problem

Rule `ux` (§4) says where a preview lives: code, mockup and screenshots on `preview/<slug>`, never in the specs, and the
issue links each screenshot there. On flownest, the project's two `AGENTS.md` still said the opposite (screenshots in
`features/FEAT-NNN-preview/`, branch `preview/FEAT-NNN`), a leftover of the Ballet era. The shaping session applied the
project's precedence over a common rule and committed 14 screenshots in the specs branch, without telling the director,
who caught it before the pull request. The place of the screenshots and the format of `## Preview` are a mechanism of
the rule, not a choice of the project.

## Proposal

Where the preview lives and the issue's `## Preview` format are the core of rule `ux`: no project rule, layer or older
convention replaces them. When a shaping session meets a project line that puts the screenshots elsewhere, or names the
branch otherwise, it says so to the director before writing anything and follows `ux`, never the project's line
silently. `shape` and `shape-light` read the project's preview rules at the start of the screens step for that purpose.

## Criteria

**C1: a contrary project rule is reported before anything is written.**
Given a project whose `AGENTS.md` says the screenshots go in `features/FEAT-NNN-preview/`, when a shaping reaches the
screens of a UI feature, then the session tells the director that this line conflicts with rule `ux` and that it
follows `ux`, before it writes any file.

**C2: the core wins.**
Given that same project, when the director agrees the preview, then the screenshots are on `preview/<slug>`, none is in
the specs branch or its pull request, and the issue's `## Preview` links to the branch.

**C3: a project without a conflicting line is unchanged.**
Given a project whose rules say nothing on the preview's place, then shaping behaves as before and says nothing about it.

## Out of scope

Fixing the flownest `AGENTS.md` files (a change in that project). Any check in `init-project`. Moving the screenshots of
the four older shapings.
