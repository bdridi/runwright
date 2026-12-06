The monitor and the runs use far less of the GitHub rate limit, and a rate limit no longer fails a run
  - The monitor reads GitHub every 120 s (`[monitor] github_interval_seconds`) instead of every 30 s, lists the open
    issues once per project per round, reads a mission's milestone every 300 s with a smaller query, and no longer
    reads an issue's owner again for a fact it already sent. Mailboxes and dead runs are still watched every 30 s, so
    `ci.*`, `pr.*`, `approved` and review facts can take up to 120 s more to arrive.
  - A rate limit is now transient: the GitHub adapter knows when it ends and refuses calls until then, the monitor
    pauses its GitHub round, and a run's action waits for a limit ending within `[github] rate_limit_wait_seconds`
    (900) and retries once; a further limit escalates `action.error` with the time to `retry`.
  - A run whose issue cannot be read at its first node escalates `issue.unreadable` (`retry` reads it again) instead of
    failing, and a launched run now records its owner (the dashboard showed "—").
