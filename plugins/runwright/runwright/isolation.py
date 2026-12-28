"""The variables that separate the parallel runs of a project: their slot and their port range, set at launch."""

VARIABLES = {"slot": "RUNWRIGHT_RUN_SLOT", "port_base": "RUNWRIGHT_PORT_BASE",
             "ports_per_run": "RUNWRIGHT_PORTS_PER_RUN"}


def run_environment(context: dict) -> dict[str, str]:
    """The variables of a run, read in its context; empty for a run launched without a slot."""
    return {variable: str(context[key]) for key, variable in VARIABLES.items() if key in context}
