"""Le port codeHost : les issues, milestones, champs, PR, CI et merge d'un projet (aujourd'hui GitHub).

`project` est toujours `owner/repo`. Un adapter `fake` (en mémoire) et un adapter `github` (par `gh`) l'implémentent.
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Protocol

REVISE_PREFIX = "/revise"  # en tête d'une review « Comment » de l'auteur de la PR, qui ne peut pas « Request changes »


class RateLimited(Exception):
    """GitHub refuse les appels jusqu'à `until` (secondes epoch) : transitoire, un rejeu après `until` peut passer."""

    def __init__(self, until: float, detail: str = ""):
        self.until, self.detail = until, detail
        at = datetime.fromtimestamp(until, timezone.utc).strftime("%H:%M:%S")
        super().__init__(f"GitHub rate limit exceeded until {at} UTC ({detail})")


@dataclass
class Issue:
    number: int
    title: str
    body: str = ""
    state: str = "open"  # open | closed
    labels: list[str] = field(default_factory=list)
    milestone: str | None = None
    type: str | None = None  # Feature | Bug | Task
    fields: dict[str, str] = field(default_factory=dict)  # Size, Status, Mode…
    blocked_by: list[int] = field(default_factory=list)
    url: str = ""


@dataclass
class Milestone:
    title: str
    description: str = ""
    state: str = "open"


@dataclass
class PullRequest:
    number: int
    branch: str
    state: str = "open"  # open | merged | closed
    url: str = ""


@dataclass
class ReviewComment:
    path: str
    line: int | None
    body: str


@dataclass
class IssueComment:
    body: str
    created_at: str  # ISO 8601, tel que le code host le donne
    author: str = ""


@dataclass
class Review:
    id: int
    body: str
    submitted_at: str
    comments: list[ReviewComment] = field(default_factory=list)


def asks_for_changes(state: str, body: str, by_pr_author: bool) -> bool:
    """La règle « quelle review compte », commune aux adapters ; `state` est celui de GitHub."""
    return state == "CHANGES_REQUESTED" or (state == "COMMENTED" and by_pr_author and body.startswith(REVISE_PREFIX))


def without_prefix(body: str) -> str:
    return body.removeprefix(REVISE_PREFIX).strip()


def has_field_value(issue: Issue, field: str, value: str) -> bool:
    """Le champ vaut `value`, ou, faute de champ sur le projet, le label `<champ>:<valeur>` (comme `set_field`)."""
    return issue.fields.get(field) == value or f"{field}:{value}" in issue.labels


class CodeHost(Protocol):
    def get_issue(self, project: str, number: int) -> Issue: ...
    def create_issue(self, project: str, title: str, body: str, type: str | None = None,
                     milestone: str | None = None, blocked_by: list[int] | None = None) -> Issue: ...
    def open_issues(self, project: str) -> list[Issue]: ...  # toutes les issues ouvertes, toutes les pages
    def issues_with_field(self, project: str, field: str, value: str) -> list[Issue]: ...  # issues ouvertes
    def all_issues(self, project: str) -> list[Issue]: ...  # ouvertes et fermées
    def edit_body(self, project: str, number: int, body: str) -> None: ...
    def find_issue_by_title(self, project: str, title: str) -> Issue | None: ...
    def issues_with_label(self, project: str, label: str) -> list[Issue]: ...  # ouvertes et fermées
    def reopen_issue(self, project: str, number: int) -> None: ...
    def close_issue(self, project: str, number: int) -> None: ...
    def comment(self, project: str, number: int, body: str) -> None: ...
    def issue_comments(self, project: str, number: int) -> list[IssueComment]: ...  # tous, anciens d'abord, sans filtre
    def set_field(self, project: str, number: int, name: str, value: str) -> None: ...
    def add_label(self, project: str, number: int, label: str) -> None: ...
    def remove_label(self, project: str, number: int, label: str) -> None: ...
    def get_milestone(self, project: str, title: str) -> Milestone | None: ...
    def milestone_issues(self, project: str, title: str) -> list[Issue]: ...  # number, title, state, url, blocked_by seuls
    def find_pull_request(self, project: str, branch: str) -> PullRequest | None: ...
    def open_pull_request(self, project: str, branch: str, title: str, body: str) -> PullRequest: ...
    def ci_status(self, project: str, pr: int) -> str: ...  # green | red | pending | none
    def failed_checks(self, project: str, pr: int) -> list[dict]: ...  # chacun : name, link, log (fin du journal)
    def mergeable(self, project: str, pr: int) -> str: ...  # mergeable | conflicting | unknown
    def rerun_ci(self, project: str, pr: int) -> None: ...
    def merge(self, project: str, pr: int) -> None: ...
    def change_requests(self, project: str, pr: int) -> list[Review]: ...  # celles qui comptent, anciennes d'abord
    def pull_request(self, project: str, pr: int) -> PullRequest: ...
    def issue_field_options(self, project: str) -> dict[str, list[str]]: ...  # champs du propriétaire : valeurs
    def secret_names(self, project: str) -> list[str]: ...  # les secrets Actions du repo (noms seuls)
    def rate_limited_until(self) -> float | None: ...  # la fin (epoch) de la limite en cours, None s'il n'y en a pas
