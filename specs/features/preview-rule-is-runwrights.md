# The preview's rule is Runwright's: a project rule never moves it

> **Changed on 2026-12-26 (bdridi/runwright#281, `named-rules-and-skills.md`).** The plugin no longer ships the skill `ux` nor the rule `R-preview-not-compared`. The preview's mechanics, still not overridable, are the section *The preview* of the product's core; the developer's and the reviewer's cores each say their part of « nobody compares to the pixel ».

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
convention replaces them: they fall under « the core wins » of the precedence, like the charters and the gates, and
rule `ux` §4 marks them as its core, not overridable. When a shaping session meets a project line that puts the screenshots elsewhere, or names the
branch otherwise, it says so to the director before writing anything and follows `ux`, never the project's line
silently. For that purpose `shape` and `shape-light` read the project's `AGENTS.md` and the files of `runwright
instructions` for a rule on the preview at the start of the screens step.

These criteria describe a session's behaviour: they are checked by a text check that the instruction is present in
`ux`, `shape` and `shape-light`, and by a transcript scenario on a project with a contrary line.

## Criteria

**C1: a contrary project rule is reported before anything is written.**
Given a project whose `AGENTS.md` says the screenshots go in `features/FEAT-NNN-preview/`, when a shaping reaches the
screens of a UI feature, then the session tells the director that this line conflicts with rule `ux` and that it
follows `ux`, before it writes any file.

**C2: the core wins.**
Given that same project, when the director agrees the preview, then, once published, the screenshots are on `preview/<slug>`, no
file of the specs branch or of its pull request is a screenshot, and the issue's `## Preview` links to the branch.

**C3: a project without a conflicting line is unchanged.**
Given a project whose rules say nothing on the preview's place, then shaping behaves as before and says nothing about it.

## Out of scope

Fixing the flownest `AGENTS.md` files (a change in that project). Any check in `init-project`. Moving the screenshots of
the four older shapings.
