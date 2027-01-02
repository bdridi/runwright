"""The fake of the codeHost port: issues, milestones, PRs and CI in memory, programmable, with the log of the calls."""

from dataclasses import replace
from datetime import datetime, timezone

from runwright.ports.code_host import (Issue, IssueComment, PullRequest, Review, asks_for_changes,
                                       has_field_value, without_prefix)


class FakeCodeHost:
    def __init__(self):
        self.issues: dict[tuple[str, int], Issue] = {}
        self.pulls: dict[tuple[str, int], PullRequest] = {}
        self.ci: dict[tuple[str, int], str] = {}
        self.failed: dict[tuple[str, int], list[dict]] = {}
        self.ci_after_open: dict[str, str] = {}
        self._late_ci: dict[tuple[str, int], str] = {}
        self.comments: list[tuple[str, int, str]] = []
        self.issue_threads: dict[tuple[str, int], list[IssueComment]] = {}
        self.reviews: dict[tuple[str, int], list[tuple[str, bool, Review]]] = {}  # (state, by the author, review)
        self.calls: list[tuple] = []
        self._comment_count = 0
        self.issue_fields: dict[str, dict[str, list[str]]] = {}
        self.issue_types_of: dict[str, list[str]] = {}  # per project; `[]` when absent
        self.repo_labels: dict[str, set[str]] = {}  # per project; when present, a label outside it is refused
        self.secrets: dict[str, list[str]] = {}
        self.permissions: dict[str, str] = {}  # per project; `admin` when absent
        self.non_writers: set[str] = set()  # every other login can write
        self.permission_error: str | None = None  # when set, no permission can be read
        self._next = 1
        self.merge_states: dict[tuple[str, int], str] = {}
        self.limited_until: float | None = None  # the end (epoch) of a simulated rate limit

    # ---------- programming ----------

    def set_permission(self, project: str, level: str) -> None:
        self.permissions[project] = level

    def add_issue(self, project: str, number: int, title: str = "", **fields) -> Issue:
        issue = Issue(number=number, title=title or f"Issue {number}", **fields)
        self.issues[(project, number)] = issue
        self._next = max(self._next, number + 1)
        return issue

    def add_mission(self, project: str, number: int, body: str = "", title: str = "", **fields) -> Issue:
        """A Mission issue: its orders are the block of its body."""
        return self.add_issue(project, number, title, body=body, type="Mission", **fields)

    def set_ci(self, project: str, pr: int, status: str, failed: list[dict] | None = None) -> None:
        self.ci[(project, pr)] = status
        self.failed[(project, pr)] = failed or []

    def set_mergeable(self, project: str, pr: int, state: str) -> None:
        self.merge_states[(project, pr)] = state

    def set_ci_after_open(self, project: str, status: str) -> None:
        """The checks of a new PR: absent on the first read after it opens, `status` afterwards."""
        self.ci_after_open[project] = status

    def add_comment(self, project: str, number: int, body: str, created_at: str, author: str = "director") -> None:
        """An issue comment posted at `created_at` (ISO): before or after the end of a run."""
        self._comment_count += 1
        url = f"https://fake/{project}/issues/{number}#issuecomment-{self._comment_count}"
        posted = IssueComment(body, created_at, author, self._comment_count, url)
        self.issue_threads.setdefault((project, number), []).append(posted)

    def add_review(self, project: str, pr: int, id: int, body: str, state: str = "CHANGES_REQUESTED",
                   author_is_pr_author: bool = False, comments=(), author: str = "director") -> None:
        """A submitted review; the dates follow the order of the additions, all PRs together."""
        submitted = sum(len(found) for found in self.reviews.values())
        url = f"https://fake/{project}/pull/{pr}#pullrequestreview-{id}"
        review = Review(id, body, f"{submitted:06d}", list(comments), author, url)
        self.reviews.setdefault((project, pr), []).append((state, author_is_pr_author, review))

    # ---------- the port ----------

    def get_issue(self, project, number):
        self.calls.append(("get_issue", project, number))
        if (project, number) not in self.issues:
            raise KeyError(f"unknown issue {project}#{number}")
        return self.issues[(project, number)]

    def create_issue(self, project, title, body, type=None, milestone=None, blocked_by=None, labels=None):
        self.calls.append(("create_issue", project, title))
        unknown = [l for l in labels or [] if project in self.repo_labels and l not in self.repo_labels[project]]
        if unknown:
            raise KeyError(f"label {unknown[0]!r} not found in {project}")
        issue = self.add_issue(project, self._next, title, body=body, type=type, milestone=milestone,
                               blocked_by=list(blocked_by or []), labels=list(labels or []),
                               url=f"https://fake/{project}/issues/{self._next}")
        return issue

    def find_issue_by_title(self, project, title):
        self.calls.append(("find_issue_by_title", project, title))
        for (owner, _), issue in self.issues.items():
            if owner == project and issue.title == title:
                return issue
        return None

    def issues_with_label(self, project, label):
        self.calls.append(("issues_with_label", project, label))
        return [i for (p, _), i in self.issues.items() if p == project and label in i.labels]

    def reopen_issue(self, project, number):
        self.calls.append(("reopen_issue", project, number))
        self.get_issue(project, number).state = "open"

    def close_issue(self, project, number):
        self.calls.append(("close_issue", project, number))
        self.get_issue(project, number).state = "closed"

    def set_issue_type(self, project, number, type):
        self.calls.append(("set_issue_type", project, number, type))
        self.get_issue(project, number).type = type

    def open_issues(self, project):
        self.calls.append(("open_issues", project))
        return self._open(project)

    def issues_with_field(self, project, field, value):
        self.calls.append(("issues_with_field", project, field, value))
        return [i for i in self._open(project) if has_field_value(i, field, value)]

    def _open(self, project):
        return [i for (p, _), i in self.issues.items() if p == project and i.state == "open"]

    def all_issues(self, project):
        return [i for (p, _), i in self.issues.items() if p == project]

    def edit_body(self, project, number, body):
        self.calls.append(("edit_body", project, number))
        self.get_issue(project, number).body = body

    def comment(self, project, number, body):
        self.calls.append(("comment", project, number))
        self.comments.append((project, number, body))
        now = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
        self.add_comment(project, number, body, now, author="runwright")
        return self.issue_threads[(project, number)][-1].url

    def edit_comment(self, project, id, body):
        self.calls.append(("edit_comment", project, id))
        next(posted for (of, _), thread in self.issue_threads.items() if of == project
             for posted in thread if posted.id == id).body = body

    def issue_comments(self, project, number):
        self.calls.append(("issue_comments", project, number))
        return list(self.issue_threads.get((project, number), []))

    def set_field(self, project, number, name, value):
        self.calls.append(("set_field", project, number, name, value))
        _refuse_like_github(name)
        self.get_issue(project, number).fields[name] = value

    def add_label(self, project, number, label):
        self.calls.append(("add_label", project, number, label))
        labels = self.get_issue(project, number).labels
        if label not in labels:
            labels.append(label)

    def labels(self, project):
        self.calls.append(("labels", project))
        return sorted(self.repo_labels.get(project, set()))

    def create_label(self, project, label):
        self.calls.append(("create_label", project, label))
        self.repo_labels.setdefault(project, set()).add(label)

    def remove_label(self, project, number, label):
        self.calls.append(("remove_label", project, number, label))
        labels = self.get_issue(project, number).labels
        if label in labels:
            labels.remove(label)

    def add_sub_issue(self, project, parent, child):
        self.calls.append(("add_sub_issue", project, parent, child))
        issue = self.issues[(project, child)]
        if (project, parent) not in self.issues:
            raise KeyError(f"unknown issue {project}#{parent}")
        if issue.parent not in (None, parent):
            raise ValueError(f"#{child} already has the parent #{issue.parent}")
        issue.parent = parent

    def sub_issues(self, project, number):
        return [i for (p, _), i in self.issues.items() if p == project and i.parent == number]

    def milestone_issues(self, project, title):
        return [i for (p, _), i in self.issues.items() if p == project and i.milestone == title]

    def find_pull_request(self, project, branch):
        for (owner, _), pr in self.pulls.items():
            if owner == project and pr.branch == branch:
                return pr
        return None

    def open_pull_request(self, project, branch, title, body):
        self.calls.append(("open_pull_request", project, branch))
        number = self._next
        self._next += 1
        self.pulls[(project, number)] = PullRequest(number, branch, url=f"https://fake/{project}/pull/{number}")
        if project in self.ci_after_open:
            self._late_ci[(project, number)] = self.ci_after_open[project]
        return self.pulls[(project, number)]

    def ci_status(self, project, pr):
        status = self.ci.get((project, pr), "none")
        if (project, pr) in self._late_ci:
            self.ci[(project, pr)] = self._late_ci.pop((project, pr))
        return status

    def failed_checks(self, project, pr):
        return self.failed.get((project, pr), [])

    def mergeable(self, project, pr):
        return self.merge_states.get((project, pr), "mergeable")

    def rerun_ci(self, project, pr):
        self.calls.append(("rerun_ci", project, pr))
        self.ci[(project, pr)] = "pending"

    def merge(self, project, pr):
        self.calls.append(("merge", project, pr))
        self.pulls[(project, pr)].state = "merged"

    def pull_request(self, project, pr):
        return self.pulls[(project, pr)]

    def issue_field_options(self, project):
        return dict(self.issue_fields.get(project, {}))

    def issue_types(self, project):
        return list(self.issue_types_of.get(project, []))

    def secret_names(self, project):
        return list(self.secrets.get(project, []))

    def permission(self, project):
        self.calls.append(("permission", project))
        return self.permissions.get(project, "admin")

    def can_write(self, project, login):
        self.calls.append(("can_write", project, login))
        if self.permission_error:
            raise RuntimeError(self.permission_error)
        return login not in self.non_writers

    def rate_limited_until(self):
        return self.limited_until

    def change_requests(self, project, pr):
        self.calls.append(("change_requests", project, pr))
        return [replace(review, body=without_prefix(review.body))
                for state, by_author, review in self.reviews.get((project, pr), [])
                if asks_for_changes(state, review.body, by_author)]


def _refuse_like_github(name: str) -> None:
    """GitHub refuses to create an issue field whose name holds these characters; so does the fake."""
    if any(char in name for char in ":\"'@"):
        raise RuntimeError(f"cannot create the field '{name}': Quotes, colons, and @ are not allowed.")

