# A preview deployed temporarily on a Claude artifact

Source: interactive shaping with the director of 2026-12-16 (`shape-req-c6f7`); it worked very well by hand on flownest.

## Problem

Screenshots show a state; the director cannot use the app with them. To judge a flow they want to click through the
preview themselves and give feedback live, with the shortest possible loop between a remark and the next version.

## Proposal

During a shaping, the director can ask for the preview to be deployed temporarily on a Claude artifact. The session
publishes the preview, fed by its named fake-data states, as an artifact the director opens and uses; they give their
remarks in the session, the session changes the preview and updates the artifact. The artifact is a working copy for the
affinage: the reference stays the preview branch `preview/<slug>` and its screenshots, which the issue links
(rule `ux`, §4). The deployment is asked for, never automatic.

## Criteria

**C1: the director asks, the session deploys.**
Given a UI feature whose preview is built, when the director asks for a temporary deployment, then the session publishes
it as a Claude artifact and gives the director its link.

**C2: no real backend, no real data.**
Given a deployed preview, then it shows only the named fake-data states and calls no real backend.

**C3: a change is seen live.**
Given a deployed preview, when the director asks for a change, then the session updates the same artifact and says so,
without a new link.

**C4: the branch stays the reference.**
Given an agreed preview that was deployed, then its code and screenshots are on `preview/<slug>` as without the
deployment, and the issue's `## Preview` links the branch, never the artifact.

## Out of scope

Deployment outside Claude artifacts. Keeping the artifact after the feature is accepted. A deployment the director did
not ask for.

## Open questions

How the preview is bundled into one artifact (the preview is a page of the product's real components); whether it works
in a cloud session as in a local one. For the architect.
