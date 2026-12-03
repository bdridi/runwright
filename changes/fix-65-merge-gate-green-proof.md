The merge gate no longer opens while a pull request of the run is red, conflicting or without any check.
  `wait_ci` checks every pull request in play, and a conflicting one goes to a new `resolve` node (build, heal,
  improve, quick, strict-quick) where the developer merges the default branch.
  **Action needed for projects without CI:** set `[ci] required = false` (or `ci_required = false` on a `[[repos]]`
  entry), otherwise the run escalates `wait_ci.no_checks`. Custom workflows get no `resolve` node and escalate
  `wait_ci.conflict`.
