"""The GitHub adapter of the codeHost port, through the `gh` CLI (REST and GraphQL).

The `runner` returns the standard output of a `gh` command (the arguments without `gh`); it raises `GitHubError` if the
exit code is not 0. Tests replace it with a fake runner: no call to the real GitHub.
"""

import json
import re
import subprocess
import time

from runwright.config import FIELD_DEFAULTS, FIELD_VALUES
from runwright.ports.code_host import (Issue, IssueComment, PullRequest, RateLimited, Review,
                                       ReviewComment, asks_for_changes, has_field_value, without_prefix)

NEXT_GLOBAL_ID = "X-Github-Next-Global-ID: 1"  # the issue and field IDs in the current format
GREEN_CONCLUSIONS = {"SUCCESS", "NEUTRAL", "SKIPPED"}
FAILED_STATES = {"FAILURE", "ERROR"}
WRITE_PERMISSIONS = {"admin", "write"}
FAILED_LOG_TAIL = 4000  # the end of the log of a red check, like OUTPUT_TAIL of the actions
SECONDARY_LIMIT_SECONDS = 60  # the pause when GitHub does not say when the limit falls (secondary limit)

ISSUE_FIELDS = """number title body state url
    labels(first: 50) { nodes { name } }
    milestone { title }
    parent { number }
    issueType { name }
    blockedBy(first: 100) { nodes { number } }
    issueFieldValues(first: 20) { nodes {
      ... on IssueFieldSingleSelectValue { name field { ... on IssueFieldSingleSelect { name } } }
    } }"""
GET_ISSUE = ("query($owner: String!, $name: String!, $number: Int!) {\n"
             "  repository(owner: $owner, name: $name) { issue(number: $number) { " + ISSUE_FIELDS + " } }\n}")
MILESTONE_FIELDS = "number title state url blockedBy(first: 20) { nodes { number } }"  # enough to unroll a programme
MILESTONE_ISSUES = ("query($owner: String!, $name: String!, $title: String!) {\n"
                    "  repository(owner: $owner, name: $name) {\n"
                    "    milestones(first: 5, query: $title) { nodes { title issues(first: 100) { nodes { "
                    + MILESTONE_FIELDS + " } } } }\n  }\n}")
SUB_ISSUES = ("query($owner: String!, $name: String!, $number: Int!) {\n"
              "  repository(owner: $owner, name: $name) { issue(number: $number) { subIssues(first: 100) { nodes { "
              + MILESTONE_FIELDS + " } } } }\n}")
OPEN_ISSUES = ("query($owner: String!, $name: String!, $after: String) {\n"
               "  repository(owner: $owner, name: $name) {\n"
               "    issues(first: 100, states: OPEN, after: $after) {\n"
               "      pageInfo { hasNextPage endCursor }\n      nodes { " + ISSUE_FIELDS + " }\n    }\n  }\n}")
ALL_ISSUES = OPEN_ISSUES.replace("states: OPEN, ", "")
OWNER_FIELDS = """  repositoryOwner(login: $owner) {
    id
    ... on User { issueFields(first: 50) { nodes { ... on IssueFieldSingleSelect { id name options { id name } } } } }
    ... on Organization { issueFields(first: 50) { nodes { ... on IssueFieldSingleSelect { id name options { id name } } } } }
  }"""
ISSUE_AND_FIELDS = ("query($owner: String!, $name: String!, $number: Int!) {\n"
                    "  repository(owner: $owner, name: $name) { issue(number: $number) { id } }\n" + OWNER_FIELDS + "\n}")
ISSUE_TYPES = ("query($owner: String!, $name: String!) {\n"
               "  repository(owner: $owner, name: $name) { issueTypes(first: 50) { nodes { name } } }\n}")
PERMISSION = ("query($owner: String!, $name: String!) {\n"
              "  repository(owner: $owner, name: $name) { viewerPermission }\n}")
FIELDS_OF_OWNER = "query($owner: String!) {\n" + OWNER_FIELDS + "\n}"
# Runwright's fields and their options: created on the repo owner at first use if they are missing.
KNOWN_FIELDS = {FIELD_DEFAULTS[key]: values for key, values in FIELD_VALUES.items()}
OPTION_COLORS = ("GRAY", "BLUE", "YELLOW", "PURPLE", "GREEN", "ORANGE", "PINK", "RED")
CREATE_FIELD = """mutation($owner: ID!, $name: String!) {
  createIssueField(input: {ownerId: $owner, name: $name, dataType: SINGLE_SELECT, options: [%s]}) { clientMutationId }
}"""
SET_FIELD = """mutation($issue: ID!, $field: ID!, $option: ID!) {
  setIssueFieldValue(input: {issueId: $issue, issueFields: [{fieldId: $field, singleSelectOptionId: $option}]}) { issue { id } }
}"""
ISSUE_IDS = """query($owner: String!, $name: String!, $issue: Int!, $blocker: Int!) {
  repository(owner: $owner, name: $name) {
    issue(number: $issue) { id }
    blocker: issue(number: $blocker) { id }
  }
}"""
SUB_ISSUE_IDS = """query($owner: String!, $name: String!, $parent: Int!, $child: Int!) {
  repository(owner: $owner, name: $name) {
    parent: issue(number: $parent) { id }
    child: issue(number: $child) { id }
  }
}"""
ADD_SUB_ISSUE = ("mutation($parent: ID!, $child: ID!) { addSubIssue(input: {issueId: $parent, "
                 "subIssueId: $child}) { issue { number } } }")  # never `replaceParent`: another parent is refused
ADD_BLOCKED_BY = ("mutation($issue: ID!, $blocker: ID!) { addBlockedBy(input: {issueId: $issue, "
                  "blockingIssueId: $blocker}) { issue { number } } }")


class GitHubError(Exception):
    """A `gh` command failed, or GitHub answered with an error."""


def subprocess_runner(args: list[str], input: str | None = None) -> str:
    """Run `gh <args>`; return the standard output, or raise GitHubError."""
    completed = subprocess.run(["gh", *args], input=input, capture_output=True, text=True)
    if completed.returncode != 0:
        raise GitHubError(completed.stderr.strip() or f"gh {args[0]} failed")
    return completed.stdout


class GitHub:
    def __init__(self, runner=subprocess_runner, clock=time.time):
        self._runner = runner
        self._clock = clock
        self._limit: RateLimited | None = None  # the current limit: as long as it lasts, no call leaves

    # --- issues --------------------------------------------------------------

    def get_issue(self, project: str, number: int) -> Issue:
        answer = self._graphql(project, GET_ISSUE, {"number": number})
        node = answer["data"]["repository"]["issue"]
        if node is None:
            raise GitHubError(f"issue #{number} not found in {project}")
        return _issue_from(node)

    def create_issue(self, project: str, title: str, body: str, type: str | None = None,
                     milestone: str | None = None, blocked_by: list[int] | None = None,
                     labels: list[str] | None = None) -> Issue:
        number = self._create_issue(project, title, body, type, milestone, labels or [])
        for blocker in blocked_by or []:
            self._add_blocked_by(project, number, blocker)
        return self.get_issue(project, number)

    def open_issues(self, project: str) -> list[Issue]:
        return self._listed_issues(project, OPEN_ISSUES)

    def issues_with_field(self, project: str, field: str, value: str) -> list[Issue]:
        return [issue for issue in self.open_issues(project) if has_field_value(issue, field, value)]

    def all_issues(self, project: str) -> list[Issue]:
        return self._listed_issues(project, ALL_ISSUES)

    def edit_body(self, project: str, number: int, body: str) -> None:
        self._run(["issue", "edit", str(number), "--repo", project, "--body-file", "-"], body)

    def find_issue_by_title(self, project: str, title: str) -> Issue | None:
        candidates = self._search_issues_by_title(project, title)
        exact = [candidate for candidate in candidates if candidate["title"] == title]
        if not exact:
            return None
        return self.get_issue(project, min(candidate["number"] for candidate in exact))

    def issues_with_label(self, project: str, label: str) -> list[Issue]:
        output = self._run(["issue", "list", "--repo", project, "--label", label, "--state", "all", "--limit", "500",
                            "--json", "number,title,body,state,labels,url"])
        return [Issue(number=item["number"], title=item["title"], body=item.get("body") or "",
                      state=item["state"].lower(), labels=[label["name"] for label in item.get("labels") or []],
                      url=item.get("url", "")) for item in json.loads(output)]

    def reopen_issue(self, project: str, number: int) -> None:
        self._run(["issue", "reopen", str(number), "--repo", project])

    def close_issue(self, project: str, number: int) -> None:
        self._run(["issue", "close", str(number), "--repo", project])

    def set_issue_type(self, project: str, number: int, type: str) -> None:
        self._run(["issue", "edit", str(number), "--repo", project, "--type", type])

    def comment(self, project: str, number: int, body: str) -> str:
        return self._run(["issue", "comment", str(number), "--repo", project, "--body-file", "-"], body).strip()

    def edit_comment(self, project: str, id: int, body: str) -> None:
        self._run(["api", "--method", "PATCH", f"repos/{project}/issues/comments/{id}", "-F", "body=@-"], body)

    def issue_comments(self, project: str, number: int) -> list[IssueComment]:
        """All the comments of the issue, oldest first. No GitHub `since`: it filters on `updated_at`."""
        return [IssueComment(item["body"] or "", item["created_at"], (item.get("user") or {}).get("login", ""),
                             item.get("id", 0), item.get("html_url", ""))
                for item in self._paginated(f"repos/{project}/issues/{number}/comments")]

    def set_field(self, project: str, number: int, name: str, value: str) -> None:
        found = self._issue_field(project, number, name)
        if found is None and name in KNOWN_FIELDS:
            self._create_field(project, number, name)
            found = self._issue_field(project, number, name)
        if found is None:
            self.add_label(project, number, f"{name}:{value}")
            return
        issue_id, field_id, options = found
        if value not in options:
            raise GitHubError(f"the '{name}' field has no option '{value}'")
        self._graphql(project, SET_FIELD, {"issue": issue_id, "field": field_id, "option": options[value]},
                      with_repo=False)

    def add_label(self, project: str, number: int, label: str) -> None:
        self._run(["label", "create", label, "--repo", project, "--force"])
        self._run(["issue", "edit", str(number), "--repo", project, "--add-label", label])

    def labels(self, project: str) -> list[str]:
        output = self._run(["label", "list", "--repo", project, "--limit", "1000", "--json", "name"])
        return [item["name"] for item in json.loads(output)]

    def create_label(self, project: str, label: str) -> None:
        self._run(["label", "create", label, "--repo", project, "--force"])

    def remove_label(self, project: str, number: int, label: str) -> None:
        self._run(["issue", "edit", str(number), "--repo", project, "--remove-label", label])

    # --- milestones ----------------------------------------------------------

    def add_sub_issue(self, project: str, parent: int, child: int) -> None:
        if parent == child:
            raise GitHubError(f"#{parent} cannot be its own sub-issue")
        repository = self._graphql(project, SUB_ISSUE_IDS, {"parent": parent, "child": child})["data"]["repository"]
        if repository["parent"] is None or repository["child"] is None:
            raise GitHubError(f"cannot link #{child} to #{parent}: issue not found in {project}")
        self._graphql(project, ADD_SUB_ISSUE, {"parent": repository["parent"]["id"], "child": repository["child"]["id"]},
                      with_repo=False)

    def sub_issues(self, project: str, number: int) -> list[Issue]:
        issue = self._graphql(project, SUB_ISSUES, {"number": number})["data"]["repository"]["issue"]
        return [_issue_from(node) for node in issue["subIssues"]["nodes"]] if issue else []

    def milestone_issues(self, project: str, title: str) -> list[Issue]:
        answer = self._graphql(project, MILESTONE_ISSUES, {"title": title})
        for milestone in answer["data"]["repository"]["milestones"]["nodes"]:
            if milestone["title"] == title:
                return [_issue_from(node) for node in milestone["issues"]["nodes"]]
        return []

    # --- pull requests, CI, merge --------------------------------------------

    def find_pull_request(self, project: str, branch: str) -> PullRequest | None:
        output = self._run(["pr", "list", "--repo", project, "--head", branch, "--state", "all",
                            "--json", "number,headRefName,state,url,headRefOid", "--limit", "1"])
        found = json.loads(output)
        return _pull_request_from(found[0]) if found else None

    def open_pull_request(self, project: str, branch: str, title: str, body: str) -> PullRequest:
        self._run(["pr", "create", "--repo", project, "--head", branch, "--title", title, "--body-file", "-"], body)
        found = self.find_pull_request(project, branch)
        if found is None:
            raise GitHubError(f"pull request for branch {branch} not found after creation")
        return found

    def ci_status(self, project: str, pr: int) -> str:
        output = self._run(["pr", "view", str(pr), "--repo", project, "--json", "statusCheckRollup"])
        checks = json.loads(output).get("statusCheckRollup") or []
        return _ci_verdict(checks)

    def failed_checks(self, project: str, pr: int) -> list[dict]:
        output = self._run(["pr", "view", str(pr), "--repo", project, "--json", "statusCheckRollup"])
        rollup = json.loads(output).get("statusCheckRollup") or []
        return [self._failed_check(project, check) for check in rollup if _is_failed(check)]

    def _failed_check(self, project: str, check: dict) -> dict:
        link = check.get("detailsUrl") or check.get("targetUrl") or ""
        return {"name": check.get("name") or check.get("context") or "check", "link": link,
                "log": self._failed_log(project, link)[-FAILED_LOG_TAIL:]}

    def _failed_log(self, project: str, link: str) -> str:
        """The log of the failed steps of the job (or run) the check's link points to; empty if it has none."""
        found = re.search(r"/runs/(\d+)(?:/job/(\d+))?", link)
        if not found:
            return ""
        run_id, job_id = found.groups()
        target = ["--job", job_id] if job_id else [run_id]
        try:
            return self._run(["run", "view", *target, "--repo", project, "--log-failed"])
        except GitHubError:
            return ""

    def mergeable(self, project: str, pr: int) -> str:
        output = self._run(["pr", "view", str(pr), "--repo", project, "--json", "mergeable"])
        return (json.loads(output).get("mergeable") or "UNKNOWN").lower()

    def rerun_ci(self, project: str, pr: int) -> None:
        branch = self.pull_request(project, pr).branch
        for run_id in self._failed_run_ids(project, branch):
            self._run(["run", "rerun", str(run_id), "--repo", project, "--failed"])

    def merge(self, project: str, pr: int) -> None:
        self._run(["pr", "merge", str(pr), "--repo", project, "--squash", "--delete-branch"])

    def pull_request(self, project: str, pr: int) -> PullRequest:
        output = self._run(["pr", "view", str(pr), "--repo", project, "--json", "number,headRefName,state,url,headRefOid"])
        return _pull_request_from(json.loads(output))

    # --- project state (runwright doctor) ------------------------------------

    def issue_types(self, project: str) -> list[str]:
        nodes = self._graphql(project, ISSUE_TYPES, {})["data"]["repository"]["issueTypes"]["nodes"]
        return [node["name"] for node in nodes or [] if node]

    def issue_field_options(self, project: str) -> dict[str, list[str]]:
        owner = project.split("/", 1)[0]
        found = self._graphql(project, FIELDS_OF_OWNER, {"owner": owner}, with_repo=False)["data"]["repositoryOwner"]
        if found is None:
            raise GitHubError(f"owner {owner} not found")
        return {node["name"]: [option["name"] for option in node.get("options") or []]
                for node in found["issueFields"]["nodes"] if node and node.get("name")}

    def permission(self, project: str) -> str:
        repository = self._graphql(project, PERMISSION, {})["data"]["repository"]
        return (repository["viewerPermission"] or "").lower()

    def secret_names(self, project: str) -> list[str]:
        output = self._run(["secret", "list", "-R", project, "--json", "name"])
        return [item["name"] for item in json.loads(output)]

    # --- reviews -------------------------------------------------------------

    def change_requests(self, project: str, pr: int) -> list[Review]:
        """The submitted reviews that request changes, the oldest first, with their comments."""
        counted = self._counted_reviews(project, pr)
        if not counted:
            return []
        comments = self._paginated(f"repos/{project}/pulls/{pr}/comments")
        return [_review_from(item, comments) for item in sorted(counted, key=lambda item: item["submitted_at"])]

    def can_write(self, project: str, login: str) -> bool:
        """`permission` maps the role maintain to `write` and triage to `read`. Never cached: a removed right counts at
        once."""
        answer = json.loads(self._run(["api", f"repos/{project}/collaborators/{login}/permission"]))
        return answer["permission"] in WRITE_PERMISSIONS

    def rate_limited_until(self) -> float | None:
        """The end (epoch) of the current rate limit, `None` if there is none (any more)."""
        if self._limit is not None and self._clock() < self._limit.until:
            return self._limit.until
        return None

    # --- private details -----------------------------------------------------

    def _run(self, args: list[str], input: str | None = None) -> str:
        """The only path to `gh`: a current rate limit refuses the call without running it (circuit breaker)."""
        if self.rate_limited_until() is not None:
            raise RateLimited(self._limit.until, self._limit.detail)
        try:
            return self._runner(args, input)
        except GitHubError as error:
            if _is_rate_limit(str(error)):
                raise self._start_limit(str(error)) from error
            raise

    def _start_limit(self, detail: str) -> RateLimited:
        self._limit = RateLimited(self._reset_instant(), detail)
        return self._limit

    def _reset_instant(self) -> float:
        """The end of the limit: the latest of the exhausted resources of `gh api rate_limit` (which does not count in
        the quota), else a short pause (secondary limit, unreadable answer or failed call)."""
        try:
            resources = json.loads(self._runner(["api", "rate_limit"], None))["resources"].values()
            resets = [item["reset"] for item in resources if item.get("remaining") == 0]
        except Exception:
            resets = []
        return float(max(resets)) if resets else self._clock() + SECONDARY_LIMIT_SECONDS

    def _counted_reviews(self, project: str, pr: int) -> list[dict]:
        reviews = self._paginated(f"repos/{project}/pulls/{pr}/reviews")
        author = self._pull_request_author(project, pr)
        return [item for item in reviews
                if asks_for_changes(item["state"], item.get("body") or "", (item.get("user") or {}).get("login") == author)]

    def _pull_request_author(self, project: str, pr: int) -> str:
        output = self._run(["pr", "view", str(pr), "--repo", project, "--json", "author"])
        return json.loads(output)["author"]["login"]

    def _paginated(self, path: str) -> list[dict]:
        """All the pages of a REST list: `gh` may return one JSON array per page, put end to end."""
        output, decoder, items, position = self._run(["api", "--paginate", path]).strip(), json.JSONDecoder(), [], 0
        while position < len(output):
            page, position = decoder.raw_decode(output, position)
            items += page
            position += len(output[position:]) - len(output[position:].lstrip())
        return items

    def _create_issue(self, project, title, body, type, milestone, labels) -> int:
        command = ["issue", "create", "--repo", project, "--title", title, "--body-file", "-"]
        if type:
            command += ["--type", type]
        if milestone:
            command += ["--milestone", milestone]
        for label in labels:  # gh refuses an unknown label before it creates: nothing is filed
            command += ["--label", label]
        url = self._run(command, body).strip()
        return int(url.rsplit("/", 1)[-1])

    def _listed_issues(self, project: str, query: str) -> list[Issue]:
        """The issues the query lists, page by page (100 per GraphQL call)."""
        issues, cursor = [], None
        while True:
            page = self._graphql(project, query, {"after": cursor} if cursor else {})
            listed = page["data"]["repository"]["issues"]
            issues += [_issue_from(node) for node in listed["nodes"]]
            if not listed["pageInfo"]["hasNextPage"]:
                return issues
            cursor = listed["pageInfo"]["endCursor"]

    def _search_issues_by_title(self, project, title) -> list[dict]:
        output = self._run(["issue", "list", "--repo", project, "--state", "all", "--search", f'"{title}" in:title',
                            "--json", "number,title", "--limit", "100"])
        return json.loads(output)

    def _add_blocked_by(self, project, number, blocker) -> None:
        if number == blocker:
            raise GitHubError(f"#{number} cannot be blocked by itself")
        repository = self._graphql(project, ISSUE_IDS, {"issue": number, "blocker": blocker})["data"]["repository"]
        if repository["issue"] is None or repository["blocker"] is None:
            raise GitHubError(f"cannot link #{number} to #{blocker}: issue not found in {project}")
        self._graphql(project, ADD_BLOCKED_BY, {"issue": repository["issue"]["id"],
                                                "blocker": repository["blocker"]["id"]}, with_repo=False)

    def _create_field(self, project, number, name) -> None:
        """Create the field (single select, known options) on the repo owner: user or organisation."""
        owner = self._graphql(project, ISSUE_AND_FIELDS, {"number": number})["data"]["repositoryOwner"]["id"]
        options = ", ".join(f'{{name: "{option}", color: {OPTION_COLORS[index % len(OPTION_COLORS)]}, priority: {index}}}'
                            for index, option in enumerate(KNOWN_FIELDS[name]))
        self._graphql(project, CREATE_FIELD % options, {"owner": owner, "name": name}, with_repo=False)

    def _issue_field(self, project, number, name):
        """(issue id, field id, options name -> id), or None if the field does not exist."""
        data = self._graphql(project, ISSUE_AND_FIELDS, {"number": number})["data"]
        nodes = data["repositoryOwner"]["issueFields"]["nodes"]
        for node in nodes:
            if node and node.get("name") == name:
                options = {option["name"]: option["id"] for option in node["options"]}
                return data["repository"]["issue"]["id"], node["id"], options
        return None

    def _failed_run_ids(self, project, branch) -> list[int]:
        output = self._run(["run", "list", "--repo", project, "--branch", branch,
                            "--json", "databaseId,conclusion", "--limit", "20"])
        return [item["databaseId"] for item in json.loads(output) if item.get("conclusion") == "failure"]

    def _graphql(self, project, query, variables, with_repo=True) -> dict:
        command = ["api", "graphql", "-H", NEXT_GLOBAL_ID, "-f", f"query={query}"]
        if with_repo:
            owner, name = project.split("/", 1)
            command += ["-F", f"owner={owner}", "-F", f"name={name}"]
        for key, value in variables.items():
            command += ["-F" if isinstance(value, int) else "-f", f"{key}={value}"]
        answer = json.loads(self._run(command))
        if answer.get("errors"):
            message = answer["errors"][0]["message"]
            raise self._start_limit(message) if _is_rate_limit(message) else GitHubError(message)
        return answer


def _is_rate_limit(message: str) -> bool:
    return "rate limit" in message.lower()


def _issue_from(node: dict) -> Issue:
    return Issue(
        number=node["number"], title=node["title"], body=node.get("body") or "",
        state=node["state"].lower(),
        labels=[label["name"] for label in (node.get("labels") or {}).get("nodes") or []],
        milestone=(node.get("milestone") or {}).get("title"),
        type=(node.get("issueType") or {}).get("name"),
        fields=_field_values(node),
        blocked_by=[blocker["number"] for blocker in (node.get("blockedBy") or {}).get("nodes") or []],
        url=node.get("url", ""), parent=(node.get("parent") or {}).get("number"))


def _field_values(node: dict) -> dict[str, str]:
    values = {}
    for value in (node.get("issueFieldValues") or {}).get("nodes") or []:
        if value and value.get("field"):
            values[value["field"]["name"]] = value["name"]
    return values


def _pull_request_from(item: dict) -> PullRequest:
    return PullRequest(number=item["number"], branch=item["headRefName"], state=item["state"].lower(),
                       url=item.get("url", ""), head=item.get("headRefOid", ""))


def _review_from(item: dict, comments: list[dict]) -> Review:
    mine = [ReviewComment(c["path"], c.get("line") or c.get("original_line"), c.get("body") or "")
            for c in comments if c.get("pull_request_review_id") == item["id"]]
    return Review(item["id"], without_prefix(item.get("body") or ""), item["submitted_at"], mine,
                  (item.get("user") or {}).get("login", ""), item.get("html_url", ""))


def _ci_verdict(checks: list[dict]) -> str:
    """none without a check; red if one failed; pending if one is not finished; else green."""
    if not checks:
        return "none"
    if any(_is_failed(check) for check in checks):
        return "red"
    if any(not _is_green(check) for check in checks):
        return "pending"
    return "green"


def _is_green(check: dict) -> bool:
    if check.get("__typename") == "StatusContext":
        return check.get("state") == "SUCCESS"
    return check.get("status") == "COMPLETED" and check.get("conclusion") in GREEN_CONCLUSIONS


def _is_failed(check: dict) -> bool:
    """Red, and not merely unfinished: waiting would change nothing."""
    if check.get("__typename") == "StatusContext":
        return check.get("state") in FAILED_STATES
    return check.get("status") == "COMPLETED" and check.get("conclusion") not in GREEN_CONCLUSIONS
