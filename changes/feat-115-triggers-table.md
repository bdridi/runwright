One `[triggers]` table says which workflow the status of an issue starts, and `improve` is removed
    - A cell `"<status>.<Type>.<size>" = "<workflow>"` (`*` for any), layered plugin < machine < project < mission
      orders; the most specific cell wins, `""` starts nothing. Defaults: a `proposed` Opportunity starts `qualify`, a
      `ready` Bug `heal`, `tiny` and `small` `strict-quick`, `medium`, `large` and the rest `build`. A Task no longer
      beats its Size, and Size `tiny` and `large` have a real route. `runwright config --effective --issue N` and
      `runwright next` say which cell decided and from which layer.
    - One fact, `issue.triggered`, replaces `issue.ready` and `issue.to_qualify`, and `runwright next` now launches
      `qualify` too (the first-mate and the captain no longer run it by hand). A wrong cell is refused by `launch`,
      `next` and `config --effective`, and reported by `doctor`, `upgrade` and the monitor.
    - Breaking: a `[launch.by_type]` or `[launch.by_size]` in a machine or project config (flownest's
      `small = "quick"`) is refused with the cells to write instead, e.g. `"ready.*.small" = "quick"` in `[triggers]`.
      The `improve` workflow and its `proposal` gate are gone: use `build`. A parked or failed `improve` run is refused
      on resume with `launch build on #<n>`; its worktree is kept.
