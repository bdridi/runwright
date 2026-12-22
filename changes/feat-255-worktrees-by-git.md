Worktrees are created and removed by git itself, under `~/.runwright/worktrees/<project>/`: the branch is exactly the one the run asked for, a branch that already has a worktree gets it back, and removing a worktree already gone is not an error.
  A worktree of the branch outside that folder, made by hand, is used but never removed: the reports say it was kept.
  Second step of the exit from Orca: do not upgrade a machine to this version, wait for the one that moves the sessions to tmux.
