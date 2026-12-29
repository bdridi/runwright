# Run journey, returns and questions: what went back is a red wire, who was asked is a bubble

Source: the director, interactive shaping of 2026-12-29 (`shape-req-05c7`), agreed on a preview. Architect's advice taken the same day.

## Problem

A long run goes back (a rejected review, a red proof, a red CI) and its roles ask each other, or the director,
questions. The former graph drew a line for each of them and long runs became unreadable; today's journey draws none,
and the returns are only a list under it.

## Proposal

On the canvas of `specs/features/run-journey-canvas.md`, two families, two places, two looks:

- **A return is a problem: a red dotted wire under the line**, from the step whose result sent the run back to the step
  played again, with an arrow. **One wire per pair of steps**, whatever the number of times: its label gives the result
  and the count ("rejected ×2"). **Only the latest return is alive**: strong and flowing, its label says where it leads
  and the passes allowed; the earlier ones are thin and pale. The wires are stacked by length, the shortest nearest
  the line, so they do not cross. A step played again carries "played ×N".
- **A question is a conversation: a bubble above the card of the step during which it was asked**, never a wire to
  another step (a question goes to a role, and that role may have no step in the workflow). One bubble per role asked,
  in that role's colour, with the count: "asked the architect ×3". A question to the run's owner names who held it:
  "asked you ×1" in the brand colour when it reached the director, else "asked the first-mate ×1" or "asked the captain
  ×1". On a live run, a bubble with a question still unanswered pulses and reads "waits for an answer". A bubble never
  grows and its count is exact whatever the length of the run: 96 questions to the architect are one bubble "×96".
- **An ended run is still**: no wire is alive, no bubble pulses nor waits; the wires are all pale, the counts stay.
- The journey's header counts both: "9 of 15 steps played · 4 detours · 7 questions".

What was asked and answered stays in the Timeline tab; the "Detours" panel stays the list of the returns.

## Criteria

**C1: a return is drawn.** `@run-journey-returns-and-questions-C1`
Given a live `build` run on two repos where `review` returned rejected on web once and `code` is being played again,
then under the line one red dotted wire leaves `review` and arrives with an arrow under `code`, labelled "review
returned rejected on web → back to code · pass 1 of 3 allowed"; the card of `code` carries "played ×2"; the header
reads "8 of 15 steps played · 1 detour".

**C2: returns are grouped, and only the latest is alive.** `@run-journey-returns-and-questions-C2`
Given a run where `review` rejected twice, then `proof` came back red once, then `wait_ci` came back red once, each
sending the run back to `code`, then three wires arrive under `code`, one per step they leave, labelled "rejected
×2", "proof red ×1" and "CI red ×1 → back to code"; the wire from `wait_ci` is the only strong one, the two others are
pale; no wire crosses another; `code` carries "played ×4". Given the system setting "reduce motion", no wire flows.
Given the same run once done, then the three wires are pale, none flows, and no bubble pulses nor reads "waits for an
answer".

**C3: a question is a bubble, not a wire.** `@run-journey-returns-and-questions-C3`
Given that run, where during `code` the developer asked the architect 3 times and the product once, that last question
unanswered, and during `plan` the architect asked the product twice and the owner once, a question that reached the director, then above `code` two
bubbles read "asked the architect ×3" (teal) and "asked the product ×1 · waits for an answer" (purple, pulsing), above
`plan` two bubbles read "asked the product ×2" and "asked you ×1"; no wire links `code` to `plan` for them; the
header ends with "7 questions". Given the owner's question was answered by the first-mate alone, its bubble reads
"asked the first-mate ×1". Given a run where the developer asked the architect 96 times during `code`, one bubble
reads "asked the architect ×96". Given a run with no question and no return, the canvas shows no bubble, no wire, and
the header counts neither.

**C4: a phone.** `@run-journey-returns-and-questions-C4`
Given the run of C2 and C3 on a 390 px screen, then no wire is drawn across the chain: the card of `review` holds a
red line "↩ rejected ×2 → back to code", those of `proof` and `wait_ci` theirs; the bubbles are inside the card of
the step, above its name.

## Out of scope

- The text of a question or of an answer, and who relayed a question to whom (the developer to the architect to the
  product): the bubbles say who was asked during the step, the Timeline says the rest.
- Escalations and the "Needs a decision" panel of the run's page.
- The "Detours" panel and the Timeline tab.

## Glossary

No new word: **detour** (UI: "detour", the times the run went back) and **question** (the run's `question` event) are
the existing ones.
