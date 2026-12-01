---
name: shape
description: Shapes a request or a capability live with the director, in this very session (the interactive shaping). Use as `/adze:shape "<request>"` (workflow shape: one feature) or `/adze:shape frame "<capability>"` (workflow frame: several features). The director talks with the product role here, the architect is consulted when useful, the director decides at the `ready` gate, and the run publishes the issues.
---

# shape

A shaping run played **with** the director: you are the run's owner and its product, not a worker. The run keeps the trace
(worktree, architect, pull request of the specs, publication); you only hold the conversation. Never play the
architect's node yourself, never skip the gate.

1. **Launch**, from the project's home folder (`project` in `.adze/config.toml`; missing: offer `/adze:init-project`):

```sh
adze launch shape|frame --project <owner/repo> --request "<text>" --interactive
```

   `--issue <n>` works too (a backlog line). Keep the run id it prints. A refusal is given to the director as is.

2. **Take the floor**: `adze attach <run> --wait` (repeat it while it says nothing yet). It prints your turn: the prompt,
   the folder to work in, the unit key, and what to do next.
3. **Play the turn**: load `/adze:product`, then converse with the director, one question at a time, and write the specs
   in the folder it gives. For a technical point (feasible? size?), consult the architect without leaving the
   conversation: `adze ask --run <run> --unit <unit> --to architect "<question>"`; it prints the answer. End the turn
   with the `adze report ...` command of the prompt (drafts in a data file).
4. **The gate**: `adze attach <run> --wait` again. The architect's advice has come back: it prints the advice, the drafts
   and the pull request of the specs. Show them to the director, then pass on their decision:
   `adze remedy <run> approve` or `adze remedy <run> revise --instruction "<what to change>"`. After a `revise`, the
   next `adze attach <run> --wait` gives you a new product turn (step 3) with that instruction; objections of the
   architect also send you back to a product turn.
5. **The end**: when `adze attach` says the run is done, show the director the published issues. The building starts on
   its own: the first-mate launches them (`adze next`). Stop there.

The session closed or the context lost? `adze attach <run>` (without `--wait`) shows again what the run waits for;
`adze status` lists the live runs. A question to the owner that you cannot settle goes to the director, never guessed.
