# Shape light previews: screenshots from a throwaway branch the issue points to

Source: interactive shaping with the director of 2026-12-09 (`shape-req-9dda`), capability « shape light » (slice c).

## Problem

Rule `ux` agrees a UI change on a throwaway preview built from the product's real components and fake data, seen on
desktop and on the director's phone over the local network. In a cloud session there is neither local network nor a
browser on the session's machine. It has been done by hand on Flownest in a cloud session (loading the Runwright repo)
and it worked: shape light should do it every time. The director also wants to keep the preview after the merge, to
compare the building with what they agreed, without it ever reaching `main`.

## Proposal

For a UI feature, shape light shows the director screenshots: for a new screen, first a greyscale low-fidelity mockup
to set the frame, then a throwaway preview; for a change to an existing screen, the throwaway preview directly. The
preview is built from the real components and named fake-data states, and every state is captured on phone (390 x 664)
and desktop, iterated until the director's yes or skip. The preview's code, mockup and screenshots are committed on a
branch of their own, `preview/<slug of the spec>`, never in the specs pull request, never merged. The issue points to
that branch and its screenshots under `## Preview` (or says `Preview: skipped`). Once validated, `main` is the
reference; the director deletes the preview branch themselves when they no longer need it.

## Criteria

**C1: a new screen gets a low-fidelity mockup, then a preview.**
Given a feature that adds a screen, when the session reaches its screens, then it first shows a greyscale low-fidelity
mockup of the screen with its states, and once the director agrees the frame, a throwaway preview made of the real
components, with a screenshot of each state on phone (390 x 664) and desktop.

**C2: the preview lives on `preview/<slug>`, never with the specs.**
Given a preview the director has agreed for `features/<slug>.md`, then its code, its mockup and its screenshots are on
the branch `preview/<slug>`, pushed, and the specs pull request contains none of them.

**C3: the issue points to the preview.**
Given that agreed preview, when the issues are created (feature `shape-light-publish`), then the feature's issue has a
`## Preview` section with the link to the branch `preview/<slug>` and to each screenshot; a feature whose preview was
skipped says `Preview: skipped`.

**C4: an app that does not run is said, not worked around.**
Given a project whose app the session cannot run (a dependency, a backend it cannot reach), when the session would
build the preview, then it says why, offers the low-fidelity mockup alone or `Preview: skipped`, and the feature can
still become ready.

## Out of scope

- Deleting the preview branch automatically: the director deletes it by hand (they compare it with the building after
  the merge).
- Serving the preview on a phone over the network from the cloud.
- A preview for a feature with no screen.
