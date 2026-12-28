# Shape light previews: screenshots from a throwaway branch the issue points to

Source: interactive shaping with the director of 2026-12-09 (`shape-req-9dda`), capability « shape light » (slice c).

## Problem

Rule `ux` agrees a UI change on a throwaway preview built from the product's real components and fake data, seen on
desktop and on the director's phone over the local network. In a cloud session there is neither local network nor a
browser on the session's machine. It has been done by hand on Orchard in a cloud session (loading the Runwright repo)
and it worked: shape light should do it every time. The director also wants to keep the preview after the merge, to
compare the building with what they agreed, without it ever reaching `main`.

## Proposal

For a UI feature, shape light shows the director screenshots: for a new screen, first a greyscale low-fidelity mockup
to set the frame, then a throwaway preview; for a change to an existing screen, the throwaway preview directly. The
preview is built from the real components and named fake-data states, and every state is captured on phone (390 x 664)
and desktop, iterated until the director's yes or skip. The preview's code, mockup and screenshots are committed on a
branch of their own, `preview/<slug of the spec>`, never in the specs pull request, never merged. The issue points to
that branch and its screenshots under `## Preview` (or says `Preview: skipped`).

The preview is a reference until the feature is accepted, not beyond: the developer reads it while building, the
director compares the building with it after the merge. Then `main` is the only reference (rule `ux`: once a screen
exists, the product is its reference): a screen keeps evolving, through fixes and later features, and is never
compared to its preview again. The director deletes the preview branch themselves when they are done comparing; the
issue's links then lead nowhere, by design. Nothing of the preview lands in `specs/features/` on `main`, so the specs do
not grow with images that would drift from the product.

This changes rule `ux` (§4) for every shaping, local or cloud, not for shape light alone: « keep the screenshots with
the feature » and « drop the preview code » become « push the preview (code, mockup, screenshots) on
`preview/<slug>`, never merged; the issue points to it; the director deletes it ». Two more sentences enter rule
`ux`:

- **What must stay true of a screen after its acceptance is written as a criterion, never as a screenshot.** The
  preview agrees the visual intent (hierarchy, density, what is seen first); a lasting requirement (« the negative
  balance is shown first, with its amount ») is a criterion, checkable and testable, and changed only by a later spec.
- **Nobody compares to the pixel, not even while building.** A developer who departs from the preview for a reason
  (a component's constraint, a forgotten case) says so in their report; the reviewer checks the criteria, never the
  likeness to the screenshots; whether the building is faithful is the director's call, once, at acceptance.

## Criteria

**C1: a new screen gets a low-fidelity mockup, then a preview.**
Given a feature that adds a screen, when the session reaches its screens, then it first shows a greyscale low-fidelity
mockup of the screen with its states, and once the director agrees the frame, a throwaway preview made of the real
components, with a screenshot of each state on phone (390 x 664) and desktop.

**C2: the preview lives on `preview/<slug>`, never with the specs.**
Given a preview the director has agreed for `specs/features/<slug>.md`, then its code, its mockup and its screenshots are on
the branch `preview/<slug>`, pushed, and neither the specs pull request nor `specs/features/` on `main` contains any of them.
The same holds for a local `/runwright:shape` (rule `ux` changed for every shaping).

**C3: the issue points to the preview.**
Given that agreed preview, when the issues are created (feature `shape-light-publish`), then the feature's issue has a
`## Preview` section with the link to the branch `preview/<slug>` and to each screenshot; a feature whose preview was
skipped says `Preview: skipped`.

**C4: an app that does not run is said, not worked around.**
Given a project whose app the session cannot run (a dependency, a backend it cannot reach), when the session would
build the preview, then it says why, offers the low-fidelity mockup alone or `Preview: skipped`, and the feature can
still become ready.

## Out of scope

- Keeping any screenshot on `main`: they stay on `preview/<slug>` only.
- Comparing the built screens with the preview automatically, now or later: after acceptance the product is the
  only reference.
- The screenshots already kept in `specs/features/` by earlier features (`dock-band`...): left as they were then,
  removed on 2026-12-28.
- Deleting the preview branch automatically: the director deletes it by hand (they compare it with the building after
  the merge).
- Serving the preview on a phone over the network from the cloud.
- A preview for a feature with no screen.
