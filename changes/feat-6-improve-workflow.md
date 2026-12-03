New `improve` workflow for small evolutions: the architect proposes the behaviour and public surface on the issue, the director agrees it (`proposal` gate, asked in `review` and `supervised` trust), then code, proof and validation to a merged pull request.
  A `Task` issue now goes to `improve` instead of `quick` or `build`; set `workflow = "build"` in its block when it needs a full plan.
