"""Le Shipyard côté lecture : les workflows d'un projet et de la machine, avec leur verdict, leur YAML et leur dessin.
Le dashboard ne lit rien d'autre que ces fichiers (ADR 0003, ADR 0005)."""

from runwright import actions, workflow as workflows


def load_file(file: workflows.WorkflowFile, project_config: dict, machine_config: dict) -> workflows.Workflow:
    """Charge un fichier avec la config de sa couche (celle de la machine pour un workflow de la machine) : le verdict
    de `runwright workflows` et celui du Shipyard. Lève `WorkflowError` quand il est refusé."""
    config = machine_config if file.layer == "machine" else project_config
    return workflows.load(file.path, roles=set(config.get("roles", {})), actions=set(actions.registry(config)))
