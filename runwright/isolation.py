"""Les variables qui séparent les runs parallèles d'un projet : leur slot et leur plage de ports, posés au lancement."""

VARIABLES = {"slot": "RUNWRIGHT_RUN_SLOT", "port_base": "RUNWRIGHT_PORT_BASE",
             "ports_per_run": "RUNWRIGHT_PORTS_PER_RUN"}


def run_environment(context: dict) -> dict[str, str]:
    """Les variables d'un run, lues dans son contexte ; vide pour un run lancé sans slot."""
    return {variable: str(context[key]) for key, variable in VARIABLES.items() if key in context}
