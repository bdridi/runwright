"""Les lectures du code host d'un tour du monitor, faites une seule fois : une liste d'issues ouvertes par projet."""

from runwright.ports.code_host import has_field_value


class RoundCache:
    """Enveloppe le code host le temps d'un tour (un cache neuf à chaque tour) ; les écritures passent telles quelles."""

    def __init__(self, code_host):
        self._host = code_host
        self._listed: dict[str, list] = {}
        self._read: dict[tuple[str, int], object] = {}

    def open_issues(self, project: str) -> list:
        if project not in self._listed:
            self._listed[project] = self._host.open_issues(project)
        return self._listed[project]

    def issues_with_field(self, project: str, field: str, value: str) -> list:
        return [issue for issue in self.open_issues(project) if has_field_value(issue, field, value)]

    def get_issue(self, project: str, number: int):
        """L'issue de la liste déjà lue ce tour-ci, sinon une seule lecture par issue."""
        for issue in self._listed.get(project, []):
            if issue.number == number:
                return issue
        if (project, number) not in self._read:
            self._read[(project, number)] = self._host.get_issue(project, number)
        return self._read[(project, number)]

    def __getattr__(self, name: str):
        return getattr(self._host, name)
