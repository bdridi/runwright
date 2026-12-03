Parallel runs of a project no longer have to share ports: each live run gets its own slot and port range.
  The proof receives `RUNWRIGHT_RUN_SLOT`, `RUNWRIGHT_PORT_BASE` and `RUNWRIGHT_PORTS_PER_RUN`, and workers are told to
  export them. Configure the range with `[runs] port_base` and `ports_per_run`. A project must map its own ports onto
  these variables to benefit.
