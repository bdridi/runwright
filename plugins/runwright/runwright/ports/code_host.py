"""The codeHost port: the issues, milestones, fields, PRs, CI and merge of a project (today GitHub).

`project` is always `owner/repo`. A `fake` adapter (in memory) and a `github` adapter (through `gh`) implement it.
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Protocol

REVISE_PREFIX = "/revise"  # at the head of a "Comment" review by the PR's author, who cannot "Request changes"


class RateLimited(Exception):
    """GitHub refuses calls until `until` (epoch seconds): transient, a replay after `until` may go through."""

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
    parent: int | None = None  # the number of its parent issue: the mission it belongs to (ADR 0008)


@dataclass
class PullRequest:
    number: int
    branch: str
    state: str = "open"  # open | merged | closed
    url: str = ""
    head: str = ""  # the commit its branch is on


@dataclass
class ReviewComment:
    path: str
    line: int | None
    body: str


@dataclass
class IssueComment:
    body: str
    created_at: str  # ISO 8601, as the code host gives it
    author: str = ""
    id: int = 0  # what `edit_comment` takes
    url: str = ""


@dataclass
class Review:
    id: int
    body: str
    submitted_at: str
    comments: list[ReviewComment] = field(default_factory=list)
    author: str = ""
    url: str = ""


def asks_for_changes(state: str, body: str, by_pr_author: bool) -> bool:
    """The "which review counts" rule, common to the adapters; `state` is GitHub's."""
    return state == "CHANGES_REQUESTED" or (state == "COMMENTED" and by_pr_author and body.startswith(REVISE_PREFIX))


def without_prefix(body: str) -> str:
    return body.removeprefix(REVISE_PREFIX).strip()


def has_field_value(issue: Issue, field: str, value: str) -> bool:
    """The field equals `value`, or, failing a field on the project, the label `<field>:<value>` (like `set_field`)."""
    return issue.fields.get(field) == value or f"{field}:{value}" in issue.labels


class CodeHost(Protocol):
    def get_issue(self, project: str, number: int) -> Issue: ...
    def create_issue(self, project: str, title: str, body: str, type: str | None = None,
                     milestone: str | None = None, blocked_by: list[int] | None = None,
                     labels: list[str] | None = None) -> Issue: ...  # existing labels; an unknown one files nothing
    def open_issues(self, project: str) -> list[Issue]: ...  # all open issues, all pages
    def issues_with_field(self, project: str, field: str, value: str) -> list[Issue]: ...  # open issues
    def all_issues(self, project: str) -> list[Issue]: ...  # open and closed
    def edit_body(self, project: str, number: int, body: str) -> None: ...
    def find_issue_by_title(self, project: str, title: str) -> Issue | None: ...
    def issues_with_label(self, project: str, label: str) -> list[Issue]: ...  # open and closed
    def reopen_issue(self, project: str, number: int) -> None: ...
    def close_issue(self, project: str, number: int) -> None: ...
    def comment(self, project: str, number: int, body: str) -> str: ...  # the link of the comment
    def edit_comment(self, project: str, id: int, body: str) -> None: ...
    def issue_comments(self, project: str, number: int) -> list[IssueComment]: ...  # all, oldest first, unfiltered
    def set_issue_type(self, project: str, number: int, type: str) -> None: ...
    def set_field(self, project: str, number: int, name: str, value: str) -> None: ...
    def add_label(self, project: str, number: int, label: str) -> None: ...
    def remove_label(self, project: str, number: int, label: str) -> None: ...
    def add_sub_issue(self, project: str, parent: int, child: int) -> None: ...  # never replaces another parent
    def sub_issues(self, project: str, number: int) -> list[Issue]: ...  # direct sub-issues, in order: number, title, state, url, blocked_by
    def labels(self, project: str) -> list[str]: ...  # every label of the repo
    def create_label(self, project: str, label: str) -> None: ...  # idempotent
    def milestone_issues(self, project: str, title: str) -> list[Issue]: ...  # number, title, state, url, blocked_by
    def find_pull_request(self, project: str, branch: str) -> PullRequest | None: ...
    def open_pull_request(self, project: str, branch: str, title: str, body: str) -> PullRequest: ...
    def ci_status(self, project: str, pr: int) -> str: ...  # green | red | pending | none
    def failed_checks(self, project: str, pr: int) -> list[dict]: ...  # each: name, link, log (end of the log)
    def mergeable(self, project: str, pr: int) -> str: ...  # mergeable | conflicting | unknown
    def rerun_ci(self, project: str, pr: int) -> None: ...
    def merge(self, project: str, pr: int) -> None: ...
    def change_requests(self, project: str, pr: int) -> list[Review]: ...  # those that count, oldest first
    def pull_request(self, project: str, pr: int) -> PullRequest: ...
    def can_write(self, project: str, login: str) -> bool: ...  # write, maintain or admin, as the host says it now
    def issue_types(self, project: str) -> list[str]: ...  # the names of the repo's issue types
    def issue_field_options(self, project: str) -> dict[str, list[str]]: ...  # fields of the owner: values
    def secret_names(self, project: str) -> list[str]: ...  # the repo's Actions secrets (names only)
    def permission(self, project: str) -> str: ...  # of the account on the repo: read, triage, write, maintain, admin
    def rate_limited_until(self) -> float | None: ...  # the end (epoch) of the current limit, None if there is none
