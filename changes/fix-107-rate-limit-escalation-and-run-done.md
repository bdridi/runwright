A GitHub outage (such as a rate limit) no longer crashes a run while it escalates, nor loses its `run.done`
  - An escalation whose owner cannot be read is journalled `undelivered` (shown as `to unknown`), the run stays
    `escalated`, and the monitor delivers it once GitHub answers.
  - A `run.done` that could not be sent keeps its message, and the monitor delivers it once (`run_done_delivered`).
    Those lost before this version are not resent.
