A commit the architect makes in the home repo while answering a question is now pushed, reviewed and merged
  When the consulted architect reports the home in `data.repos`, it joins the repos in play and merges before the
  code repos. `cleanup` also refuses (red) to remove a worktree holding commits that are on no remote and were never
  pushed: push or drop them, then `retry`.
