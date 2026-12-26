"""End-to-end tests: the built-in workflows, the real engine, the real actions, fakes at the ports."""

import json
import os
import tempfile
import threading
import unittest
import urllib.request
from dataclasses import asdict
from pathlib import Path
from unittest import mock

from runwright import trust, actions, building, choices, monitor, workflow
from runwright.adapters.fake_code_host import FakeCodeHost
from runwright.adapters.fake_mail import FakeMail
from runwright.adapters.fake_sessions import FakeSessions
from runwright.adapters.fake_worktrees import FakeWorktrees
from runwright.adapters.sqlite_store import SqliteStore
from runwright.config import load_config
from runwright.dashboard import demo
from runwright.dashboard.server import make_server
from runwright.engine import Ports, Run, RunState
from runwright.roles import load_roles

PROJECT = "acme/app"
REPO = "/repo"
WORKFLOWS = Path(__file__).resolve().parent.parent / "workflows"


def done(summary="ok", **data):
    return {"result": "done", "summary": summary, **({"data": data} if data else {})}


def _size_order(line):
    return 0 if "(strict-quick:" in line else 1


class Bench:
    """All that is needed to play a workflow: config, fakes, database, and a scripted process `_run`."""

    def __init__(self, db_path=":memory:", proofs=(), repos=None, red_in=None):
        with tempfile.TemporaryDirectory() as home, mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": home}):
            self.config = load_config(None)  # the plugin defaults, never the config of the real machine
        self.config["repos"] = repos or [{"name": "app", "path": REPO}]
        self.red_in = dict(red_in or {})  # folder prefix -> number of red proofs left
        self.config["proof"] = {"command": "make test"}
        self.roles = load_roles(self.config)
        self.registry = actions.registry(self.config)
        self.host, self.mail, self.store = FakeCodeHost(), FakeMail(), SqliteStore(db_path)
        self.worktrees = FakeWorktrees()
        self.sessions = FakeSessions(self.mail)
        unittest.addModuleCleanup(self.store.close)  # a bench lives at most as long as the module
        self.ports = Ports(self.host, self.mail, self.worktrees, self.sessions, self.store, self.config)
        self.proofs = list(proofs)  # successive exit codes of the proof
        self.processes: list = []
        self.behind: set = set()  # folders whose branch is behind the default branch
        self.conflicts: set = set()  # folders whose base merge ends in conflict

    def fake_run(self, args, cwd, shell=False, timeout=0, env=None):
        self.processes.append((args, cwd))
        if not shell and args[:2] == ["git", "merge-base"]:
            return (1 if cwd in self.behind else 0), ""
        if not shell and args[:2] == ["git", "merge"] and args[2] != "--abort" and cwd in self.conflicts:
            return 1, "CONFLICT (content)"
        if shell and self._is_red_here(cwd):
            return 1, "proof output"
        if shell:
            return (self.proofs.pop(0) if self.proofs else 0), "proof output"
        return 0, ""

    def _is_red_here(self, cwd):
        for prefix, left in self.red_in.items():
            if cwd.startswith(prefix) and left > 0:
                self.red_in[prefix] = left - 1
                return True
        return False

    def workflow(self, name):
        return workflow.load(WORKFLOWS / f"{name}.yaml", set(self.roles), set(self.registry))

    def state(self, name, run_id, issue=None, request=None, mode="autopilot", mission=None, owner=None):
        """`mode`: an old name (autopilot, assisted) or a trust level; the gates are resolved as at
        launch, with the bench config; `owner` is the one the launch sets."""
        flow = self.workflow(name)
        level = trust.known_level(self.config, mode)
        return RunState(id=run_id, workflow=name, family=flow.family, project=PROJECT, issue=issue,
                        request=request, mission=mission, trust=level, owner=owner,
                        gates=trust.gates_for(flow, level, self.config))

    def run(self, name, state):
        return Run(self.workflow(name), state, self.ports, self.registry, self.roles)

    def play(self, run, wait=False):
        with mock.patch.object(actions, "_run", self.fake_run), mock.patch("time.sleep"):  # the grace period of the CI
            return run.play(wait=wait)

    def reload(self, name, run_id):
        """A new Run object on the state read back from the database (the previous process is dead)."""
        return self.run(name, RunState(**self.store.load_run(run_id)))

    def kinds(self, run_id):
        return [event["kind"] for event in self.store.events(run_id)]

    def results(self, run_id):
        return [(e["node"], e["data"]["result"]) for e in self.store.events(run_id, "node_result")]

    def remedy(self, run_id, **body):
        self.mail.send(f"run:{run_id}", "remedy", body, "first-mate")


class BenchWithoutCi(Bench):
    """A project without CI declares it: `[ci] required = false`, otherwise `wait_ci` escalates."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.config["ci"] = {**self.config["ci"], "required": False}


class TestConflictingPr(unittest.TestCase):
    def test_a_conflicting_pr_goes_through_resolve_then_the_proof(self):
        bench = BenchWithoutCi()
        bench.host.add_issue(PROJECT, 9, "Proof returns ok in 2 ms")
        state_list = iter(["conflicting"])
        bench.host.mergeable = lambda project, pr: next(state_list, "mergeable")
        bench.host.set_ci_after_open(PROJECT, "green")
        bench.sessions.script("developer", [done("fixed"), done("merged main")])

        self.assertEqual("done", bench.play(bench.run("quick", bench.state("quick", "q1", issue=9))))

        nodes = [node for node, _ in bench.results("q1")]
        self.assertEqual(["wait_ci", "resolve", "proof", "publish", "wait_ci"], nodes[nodes.index("wait_ci"):][:5])


class TestHeal(unittest.TestCase):
    """The fix loop: diagnosis (red test), remedy, revalidation, PR; the reports on the issue."""

    def setUp(self):
        self.bench = BenchWithoutCi()
        self.bench.host.add_issue(PROJECT, 9, "Proof returns ok in 2 ms", type="Bug")

    def diagnosis(self, result="reproduced", **data):
        return {"result": result, "summary": f"Qualification: defect. {result}", **({"data": data} if data else {})}

    def test_reproduced_fixed_revalidated_then_merged_at_full_trust(self):
        bench = self.bench
        bench.sessions.script("diagnoser", [self.diagnosis()])
        bench.sessions.script("developer", [done("fixed")])
        bench.sessions.script("reviewer", [{"result": "approved", "summary": "red before, green now"}])

        self.assertEqual("done", bench.play(bench.run("heal", bench.state("heal", "h1", issue=9))))

        self.assertEqual([n for n, _ in bench.results("h1")],
                         ["home_worktree", "worktree", "diagnose", "report_diagnosis", "diagnosis_gate", "remedy",
                          "sync_base", "proof", "validate", "publish", "report_validation", "wait_ci", "choices", "merge_gate", "merge", "cleanup",
                          "home_cleanup"])
        comments = [body for _, number, body in bench.host.comments if number == 9]
        self.assertEqual(["**reproduced** — Qualification: defect. reproduced", "**approved** — red before, green now"],
                         comments)
        self.assertEqual("merged", next(iter(bench.host.pulls.values())).state)

    def test_a_branch_behind_is_merged_before_the_proof_without_resolve(self):
        bench = self.bench
        bench.sessions.script("diagnoser", [self.diagnosis()])
        bench.sessions.script("developer", [done("fixed")])
        bench.sessions.script("reviewer", [{"result": "approved", "summary": "red before, green now"}])
        bench.behind.add(f"{REPO}/.worktrees/fix/9-proof-returns-ok-in-2-ms")

        self.assertEqual("done", bench.play(bench.run("heal", bench.state("heal", "h1", issue=9))))

        nodes = [n for n, _ in bench.results("h1")]
        self.assertEqual(["remedy", "sync_base", "proof"], nodes[5:8])
        self.assertNotIn("resolve", nodes)
        commands = [args for args, _ in bench.processes]
        merge = next(i for i, args in enumerate(commands) if args[:2] == ["git", "merge"])
        self.assertLess(merge, commands.index("make test"))

    def test_in_review_the_pr_waits_for_the_director(self):
        bench = self.bench
        bench.sessions.script("diagnoser", [self.diagnosis()])
        bench.sessions.script("developer", [done("fixed")])
        bench.sessions.script("reviewer", [{"result": "approved", "summary": "ok"}])

        self.assertEqual("escalated", bench.play(bench.run("heal", bench.state("heal", "h1", issue=9, mode="review"))))
        self.assertEqual("gate.merge", bench.mail.messages_to("first-mate", "escalation")[-1].body["cause"])
        self.assertEqual("open", next(iter(bench.host.pulls.values())).state)

    def test_the_diagnoser_tightens_the_merge_of_a_full_trust_run(self):
        bench = self.bench
        bench.sessions.script("diagnoser", [self.diagnosis(gates={"merge": "ask"})])
        bench.sessions.script("developer", [done("fixed")])
        bench.sessions.script("reviewer", [{"result": "approved", "summary": "ok"}])

        self.assertEqual("escalated", bench.play(bench.run("heal", bench.state("heal", "h1", issue=9))))
        self.assertEqual("merge_gate", bench.store.load_run("h1")["node"])

    def test_not_reproduced_the_report_goes_on_the_issue_and_nothing_is_fixed(self):
        bench = self.bench
        bench.sessions.script("diagnoser", [self.diagnosis("not_reproduced")])

        self.assertEqual("done", bench.play(bench.run("heal", bench.state("heal", "h1", issue=9))))
        self.assertEqual(["diagnoser"], [w["role"] for w in bench.sessions.started])
        self.assertEqual([], list(bench.host.pulls.values()))
        self.assertIn("not_reproduced", bench.host.comments[-1][2])
        self.assertEqual([], bench.worktrees.worktrees)

    def test_c4_a_heal_with_nothing_to_fix_still_lists_its_choices_on_the_issue(self):
        """@product-decides-by-trust-C4"""
        choice = {"question": "Is 2 ms too fast?", "choice": "it is expected", "reason": "cached",
                  "refused": "slow it", "spec": "issue", "by": "product"}
        for result in ("not_a_bug", "not_reproduced"):
            with self.subTest(result):
                self.setUp()
                self.bench.sessions.script("diagnoser", [self.diagnosis(result, choices=[choice])])

                self.bench.play(self.bench.run("heal", self.bench.state("heal", "h1", issue=9)))

                listed = [comment.body for comment in self.bench.host.issue_comments(PROJECT, 9)
                          if choices.is_comment(comment.body)]
                self.assertEqual(1, len(listed))
                self.assertIn("**Is 2 ms too fast?**", listed[0])


class TestQuick(unittest.TestCase):
    def test_happy_quick_up_to_the_merge(self):
        bench = BenchWithoutCi()
        bench.host.add_issue(PROJECT, 7, "Add a wishlist")
        bench.sessions.script("developer", [done("coded")])
        run = bench.run("quick", bench.state("quick", "q1", issue=7))

        self.assertEqual("done", bench.play(run))

        self.assertEqual([("home_worktree", "ok"), ("worktree", "ok"), ("code", "done"), ("sync_base", "ok"),
                          ("proof", "ok"), ("publish", "ok"),
                          ("wait_ci", "ok"), ("choices", "ok"), ("merge_gate", "approve"), ("merge", "ok"), ("cleanup", "ok"),
                          ("home_cleanup", "ok")],
                         bench.results("q1"))
        pr = next(iter(bench.host.pulls.values()))
        self.assertEqual("merged", pr.state)
        self.assertEqual("chore/7-add-a-wishlist", pr.branch)
        self.assertEqual([], bench.worktrees.worktrees)
        self.assertIn(["git", "push", "-u", "origin", "HEAD:refs/heads/chore/7-add-a-wishlist"], [p[0] for p in bench.processes])
        self.assertEqual("run_finished", bench.kinds("q1")[-1])
        self.assertEqual("done", bench.store.load_run("q1")["status"])

    def test_quick_with_a_red_then_green_proof(self):
        bench = BenchWithoutCi(proofs=[1, 0])
        bench.host.add_issue(PROJECT, 7, "Fix rounding")
        bench.sessions.script("developer", [done("first try"), done("second try")])
        run = bench.run("quick", bench.state("quick", "q1", issue=7))

        self.assertEqual("done", bench.play(run))

        self.assertEqual([("proof", "red"), ("proof", "ok")], [r for r in bench.results("q1") if r[0] == "proof"])
        self.assertEqual(2, len(bench.sessions.started))
        self.assertEqual(1, [c[0] for c in bench.host.calls].count("merge"))

    def test_quick_escalates_to_the_first_mate_when_the_developer_is_blocked(self):
        bench = BenchWithoutCi()
        bench.host.add_issue(PROJECT, 7, "Hard one")
        bench.sessions.script("developer", [{"result": "blocked", "summary": "no idea"}])
        run = bench.run("quick", bench.state("quick", "q1", issue=7))

        self.assertEqual("escalated", bench.play(run))

        [escalation] = bench.mail.messages_to("first-mate", "escalation")
        self.assertEqual("code.blocked", escalation.body["cause"])
        self.assertEqual(f"{PROJECT}#7", escalation.body["item"])

    def test_an_issue_of_an_active_mission_escalates_to_the_captain(self):
        bench = BenchWithoutCi()
        bench.host.add_issue(PROJECT, 7, "In mission", parent=10)
        bench.store.save_mission({"id": "mi1", "project": PROJECT, "issue": 10,
                                 "captain": f"captain:{PROJECT}:10", "status": "active"})
        bench.sessions.script("developer", [{"result": "blocked", "summary": "stuck"}])
        run = bench.run("quick", bench.state("quick", "q1", issue=7, mission="v1"))

        self.assertEqual("escalated", bench.play(run))

        self.assertEqual(1, len(bench.mail.messages_to(f"captain:{PROJECT}:10", "escalation")))
        self.assertEqual([], bench.mail.messages_to("first-mate", "escalation"))
        self.assertEqual(f"captain:{PROJECT}:10", bench.store.events("q1", "escalation")[0]["data"]["to"])

    def test_quick_does_not_merge_a_pr_whose_ci_is_red(self):
        """#5: at full trust, quick merges right after publish, without reading the CI of the PR."""
        bench = BenchWithoutCi()
        bench.host.add_issue(PROJECT, 7, "Add a wishlist")
        bench.sessions.script("developer", [done("coded"), done("fixed ci")])
        bench.host.set_ci(PROJECT, 8, "red")
        run = bench.run("quick", bench.state("quick", "q1", issue=7))

        bench.play(run)

        self.assertNotEqual("merged", bench.host.pulls[(PROJECT, 8)].state)
        self.assertNotIn("merge", [c[0] for c in bench.host.calls])

    def test_quick_waits_for_a_running_ci_before_merging(self):
        """#5: a running CI must make the run wait, not let it merge."""
        bench = BenchWithoutCi()
        bench.host.add_issue(PROJECT, 7, "Add a wishlist")
        bench.sessions.script("developer", [done("coded")])
        bench.host.set_ci(PROJECT, 8, "pending")
        run = bench.run("quick", bench.state("quick", "q1", issue=7))

        self.assertEqual("waiting", bench.play(run))

        self.assertNotEqual("merged", bench.host.pulls[(PROJECT, 8)].state)

    def test_quick_does_not_merge_before_ci_green_when_the_checks_arrive_after_opening(self):
        """#7: at full trust, the checks of a new PR are not there yet at the first read."""
        bench = BenchWithoutCi()
        bench.host.add_issue(PROJECT, 7, "Add a wishlist")
        bench.sessions.script("developer", [done("coded")])
        bench.host.set_ci_after_open(PROJECT, "pending")

        self.assertEqual("waiting", bench.play(bench.run("quick", bench.state("quick", "q1", issue=7, mode="full"))))
        self.assertEqual("wait_ci", bench.store.load_run("q1")["node"])
        self.assertNotIn("merge", [c[0] for c in bench.host.calls])

        bench.host.set_ci(PROJECT, 8, "green")
        bench.mail.send("run:q1", "fact", {"fact": "ci.green", "subject": "pr 8"}, "monitor")

        self.assertEqual("done", bench.play(bench.reload("quick", "q1")))
        self.assertEqual("merged", bench.host.pulls[(PROJECT, 8)].state)


class TestChoices(unittest.TestCase):
    """@product-decides-by-trust-C2: the choices of a run are listed before the merge gate, which may hold them."""

    def play_full(self, **choice) -> Bench:
        bench = BenchWithoutCi()
        bench.host.add_issue(PROJECT, 7, "Accounts list")
        listed = {"question": "Closed accounts?", "choice": "erase them", "reason": "asked", "refused": "keep them",
                  "spec": "issue", "by": "product", "effect": "the closed accounts", **choice}
        # as `runwright report` does: the fake sessions send a report straight to the mailbox
        data = choices.checked({"choices": [listed]}, {"id": "q1", "trust": "full"}, [], "q1:code:1:app")
        bench.sessions.script("developer", [{**done("coded"), "data": data}])
        bench.play(bench.run("quick", bench.state("quick", "q1", issue=7, mode="full")))
        return bench

    def test_c2_an_irreversible_choice_holds_the_merge_under_full_with_the_reason(self):
        """@product-decides-by-trust-C2"""
        bench = self.play_full(irreversible="stored-data")
        self.assertEqual("merge_gate", bench.store.load_run("q1")["node"])
        [escalation] = bench.store.events("q1", "escalation")
        self.assertIn("Cannot be undone: Closed accounts? → erase them (stored user data: the closed accounts).",
                      escalation["data"]["context"])
        self.assertIn("**Closed accounts?**", bench.host.issue_comments(PROJECT, 7)[0].body)

    def test_c2_a_choice_that_can_be_undone_holds_nothing_under_full(self):
        """@product-decides-by-trust-C2"""
        bench = self.play_full(question="Empty account?", choice="it shows 0 €")
        self.assertEqual("done", bench.store.load_run("q1")["status"])
        self.assertIn("**Empty account?**", bench.host.issue_comments(PROJECT, 7)[0].body)

    def test_c1_the_developer_gets_products_choice_and_goes_on_without_leaving_the_run(self):
        """@product-decides-by-trust-C1"""
        for level, status, escalated in (("full", "done", []), ("review", "escalated", ["gate.merge"])):
            with self.subTest(level):
                bench = BenchWithoutCi()
                bench.host.add_issue(PROJECT, 7, "Accounts list")
                bench.sessions.script("developer", [{"question": "An empty account?", "to": "product", "ask_id": "q1"},
                                                    done("coded")])
                bench.sessions.script("product", [done("it shows 0 €")])

                self.assertEqual(status, bench.play(bench.run("quick", bench.state("quick", "q1", issue=7, mode=level))))

                self.assertEqual(("q1", "it shows 0 €"), bench.mail.answers[0])
                self.assertEqual(escalated, [e["data"]["cause"] for e in bench.store.events("q1", "escalation")])


class TestArchitectChoices(unittest.TestCase):
    """The choices of the architect's plan, through a whole `build`."""

    AMENDED = {"question": "One table per owner?", "choice": "yes", "reason": "asked", "refused": "one table",
               "spec": "docs/adr/0004-accounts.md", "by": "architect"}
    ERASING = {**AMENDED, "question": "Is the note column kept?", "choice": "it is dropped", "spec": "issue",
               "irreversible": "stored-data", "effect": "the owner's note of every account"}

    def play_build(self, level: str, *plans: dict) -> Bench:
        """A build whose architect plans once per entry of `plans`, each the choice of that plan, or None."""
        bench = BenchWithoutCi()
        bench.host.add_issue(PROJECT, 7, "Accounts list")
        bench.sessions.script("architect", [self.plan(level, choice) for choice in plans])
        bench.sessions.script("developer", [done("coded") for _ in plans])
        bench.sessions.script("reviewer", [{"result": "approved", "summary": "good"} for _ in plans])
        bench.play(bench.run("build", bench.state("build", "b1", issue=7, mode=level)))
        return bench

    def plan(self, level: str, choice: dict | None) -> dict:
        if choice is None:
            return done("plan written")
        # as `runwright report` does: the fake sessions send a report straight to the mailbox
        data = choices.checked({"choices": [choice]}, {"id": "b1", "trust": level}, [], "b1:plan:1")
        return {**done("plan written"), "data": data}

    def comment(self, bench: Bench) -> str:
        [posted] = [each for each in bench.host.issue_comments(PROJECT, 7) if choices.is_comment(each.body)]
        return posted.body

    def test_c1_an_amended_adr_is_listed_and_the_run_asks_nothing_more_than_its_level(self):
        """@architect-decides-by-trust-C1"""
        for level, status, escalated in (("full", "done", []), ("review", "escalated", ["gate.merge"])):
            with self.subTest(level):
                bench = self.play_build(level, self.AMENDED)
                self.assertEqual(status, bench.store.load_run("b1")["status"])
                self.assertEqual(escalated, [e["data"]["cause"] for e in bench.store.events("b1", "escalation")])
                self.assertIn("Decided by the architect.", self.comment(bench))

    def test_c2_an_erasing_plan_holds_the_merge_under_full_and_names_what_is_lost(self):
        """@architect-decides-by-trust-C2"""
        bench = self.play_build("full", self.ERASING)
        self.assertEqual("merge_gate", bench.store.load_run("b1")["node"])
        [escalation] = bench.store.events("b1", "escalation")
        self.assertIn("(stored user data: the owner's note of every account)", escalation["data"]["context"])

    def test_c2_a_revised_plan_is_no_longer_listed_but_the_merge_still_waits(self):
        """@architect-decides-by-trust-C2"""
        bench = self.play_build("full", self.ERASING)
        bench.sessions.script("architect", [done("plan revised: the notes are kept")])
        bench.sessions.script("developer", [done("coded again")])
        bench.sessions.script("reviewer", [{"result": "approved", "summary": "good"}])
        bench.remedy("b1", remedy="send_back", node="plan")

        bench.play(bench.reload("build", "b1"))

        self.assertEqual("merge_gate", bench.store.load_run("b1")["node"])
        self.assertNotIn("Is the note column kept?", self.comment(bench))
        self.assertIn("Held for a choice since dropped: Is the note column kept? → it is dropped",
                      bench.store.events("b1", "escalation")[-1]["data"]["context"])


class TestFoundLosses(unittest.TestCase):
    """@one-list-for-every-role-C1, C3: a loss a role found holds the merge of a whole run in `full`."""

    FOUND = {"irreversible": "stored-data", "effect": "the owner's note of every account", "by": "reviewer"}

    def setUp(self):
        self.bench = BenchWithoutCi()
        self.bench.host.add_issue(PROJECT, 9, "Accounts list", type="Bug")

    def holding(self, report: dict, *holds: dict) -> dict:
        # as `runwright report` does: the fake sessions send a report straight to the mailbox
        data = choices.checked({"holds": list(holds)}, {"id": "r1", "trust": "full"}, [], "r1:node:1:app")
        return {**report, "data": data}

    def play(self, workflow_name: str) -> str:
        self.bench.play(self.bench.run(workflow_name, self.bench.state(workflow_name, "r1", issue=9, mode="full")))
        return self.bench.store.load_run("r1")["status"]

    def build(self, plan: dict) -> str:
        self.bench.sessions.script("architect", [plan])
        self.bench.sessions.script("developer", [done("coded")])
        self.bench.sessions.script("reviewer", [self.holding({"result": "approved", "summary": "good"}, self.FOUND)])
        return self.play("build")

    def heal(self, *holds: dict) -> str:
        self.bench.sessions.script("diagnoser", [self.holding({"result": "reproduced", "summary": "defect"}, *holds)])
        self.bench.sessions.script("developer", [done("fixed")])
        self.bench.sessions.script("reviewer", [{"result": "approved", "summary": "ok"}])
        return self.play("heal")

    def reason_at_the_merge(self) -> str:
        self.assertEqual("merge_gate", self.bench.store.load_run("r1")["node"])
        self.assertEqual("open", next(iter(self.bench.host.pulls.values())).state)
        [escalation] = self.bench.store.events("r1", "escalation")
        return escalation["data"]["context"]

    def test_c1_a_loss_nobody_declared_holds_the_merge_of_a_build_with_the_reviewer_s_reason(self):
        """@one-list-for-every-role-C1"""
        self.assertEqual("escalated", self.build(done("plan written")))
        self.assertIn("Found by the reviewer: the owner's note of every account (stored user data)",
                      self.reason_at_the_merge())

    def test_c1_a_loss_the_architect_declared_and_the_reviewer_found_waits_once(self):
        """@one-list-for-every-role-C1"""
        declared = choices.checked({"choices": [TestArchitectChoices.ERASING]}, {"id": "r1", "trust": "full"}, [],
                                   "r1:plan:1")

        self.assertEqual("escalated", self.build({**done("plan written"), "data": declared}))

        reason = self.reason_at_the_merge()
        self.assertIn("Cannot be undone: Is the note column kept?", reason)
        self.assertIn("Found by the reviewer:", reason)

    def test_c3_a_heal_that_loses_stored_accounts_opens_its_pull_request_then_waits(self):
        """@one-list-for-every-role-C3"""
        erased = {"irreversible": "stored-data", "effect": "the stored accounts", "by": "diagnoser"}
        self.assertEqual("escalated", self.heal(erased))
        self.assertIn("Found by the diagnoser: the stored accounts", self.reason_at_the_merge())

    def test_c3_a_heal_that_names_no_loss_waits_for_nobody(self):
        """@one-list-for-every-role-C3"""
        self.assertEqual("done", self.heal())
        self.assertEqual([], self.bench.store.events("r1", "escalation"))


class TestBuild(unittest.TestCase):
    def build(self, bench, **kwargs):
        bench.host.add_issue(PROJECT, 7, "Add a wishlist")
        return bench.run("build", bench.state("build", "b1", issue=7, **kwargs))

    def test_build_autopilot_review_rejected_then_approved(self):
        bench = BenchWithoutCi()
        bench.sessions.script("architect", [done("plan written")])
        bench.sessions.script("developer", [done("coded"), done("fixed")])
        bench.sessions.script("reviewer", [{"result": "rejected", "summary": "missing test"},
                                      {"result": "approved", "summary": "good"}])
        bench.host.set_ci(PROJECT, 8, "green")  # the PR number: the one after issue 7
        run = self.build(bench)

        self.assertEqual("done", bench.play(run))

        nodes = [n for n, _ in bench.results("b1")]
        self.assertEqual(["home_worktree", "plan", "plan_gate", "worktree", "code", "sync_base", "proof",
                          "publish", "review", "code", "sync_base", "proof", "publish", "review", "wait_ci",
                          "choices", "merge_gate", "merge", "cleanup", "home_cleanup"], nodes)
        self.assertIn(("plan_gate", "approve"), bench.results("b1"))
        self.assertEqual(["gate", "gate"], [k for k in bench.kinds("b1") if k == "gate"])  # plan and merge, passed
        self.assertEqual("merged", bench.host.pulls[(PROJECT, 8)].state)
        self.assertEqual(1, len([c for c in bench.host.calls if c[0] == "open_pull_request"]))
        codes = [e for e in bench.store.events("b1", "worker_report") if e["node"] == "code"]
        self.assertEqual(2, len(codes))

    def test_build_a_branch_behind_is_merged_before_the_proof_with_no_agent(self):
        bench = BenchWithoutCi()
        bench.sessions.script("architect", [done("plan")])
        bench.sessions.script("developer", [done("coded")])
        bench.sessions.script("reviewer", [{"result": "approved", "summary": "good"}])
        bench.behind.add(f"{REPO}/.worktrees/chore/7-add-a-wishlist")
        run = self.build(bench)

        self.assertEqual("done", bench.play(run))

        nodes = [node for node, _ in bench.results("b1")]
        self.assertEqual(["code", "sync_base", "proof"], nodes[4:7])
        self.assertNotIn("resolve", nodes)
        self.assertEqual([], bench.mail.messages_to("first-mate", "escalation"))

    def test_build_a_conflict_of_the_base_merge_goes_to_resolve_then_to_the_proof(self):
        bench = BenchWithoutCi()
        bench.sessions.script("architect", [done("plan")])
        bench.sessions.script("developer", [done("coded"), done("resolved")])
        bench.sessions.script("reviewer", [{"result": "approved", "summary": "good"}])
        worktree = f"{REPO}/.worktrees/chore/7-add-a-wishlist"
        bench.behind.add(worktree)
        bench.conflicts.add(worktree)
        run = self.build(bench)

        bench.play(run)

        nodes = [node for node, _ in bench.results("b1")]
        self.assertEqual(["code", "sync_base", "resolve", "proof"], nodes[4:8])
        self.assertIn(("sync_base", "conflict"), bench.results("b1"))

    def test_build_assisted_plan_gate_escalates_then_approve(self):
        bench = BenchWithoutCi()
        bench.sessions.script("architect", [done("plan")])
        bench.sessions.script("developer", [done("coded")])
        bench.sessions.script("reviewer", [{"result": "approved", "summary": "good"}])
        run = self.build(bench, mode="assisted")

        self.assertEqual("escalated", bench.play(run))
        [escalation] = bench.mail.messages_to("first-mate", "escalation")
        self.assertEqual("gate.plan", escalation.body["cause"])
        self.assertEqual("plan_gate", escalation.body["node"])
        self.assertEqual(["architect"], [w["role"] for w in bench.sessions.started])  # the developer waits for the gate

        bench.remedy("b1", remedy="approve")
        self.assertEqual("escalated", bench.play(bench.reload("build", "b1")))  # supervised: the merge waits too
        self.assertEqual("gate.merge", bench.mail.messages_to("first-mate", "escalation")[-1].body["cause"])
        self.assertEqual("open", next(iter(bench.host.pulls.values())).state)

        bench.remedy("b1", remedy="approve")
        self.assertEqual("done", bench.play(bench.reload("build", "b1")))
        self.assertIn(("plan_gate", "approve"), bench.results("b1"))
        self.assertEqual(["remedy", "remedy"], [k for k in bench.kinds("b1") if k == "remedy"])
        self.assertEqual("merged", next(iter(bench.host.pulls.values())).state)

    def test_build_with_a_question_from_the_developer_to_the_architect(self):
        bench = BenchWithoutCi()
        bench.sessions.script("architect", [done("plan"), done("use the existing table")])
        bench.sessions.script("developer", [{"question": "which table?", "to": "architect", "ask_id": "a1"},
                                       done("coded")])
        bench.sessions.script("reviewer", [{"result": "approved", "summary": "good"}])
        run = self.build(bench)

        self.assertEqual("done", bench.play(run))

        self.assertEqual(1, len(bench.mail.answers))
        self.assertEqual(("a1", "use the existing table"), bench.mail.answers[0])
        kinds = bench.kinds("b1")
        self.assertIn("question", kinds)
        self.assertIn("answer", kinds)
        self.assertEqual([], bench.mail.messages_to("first-mate", "escalation"))

    def test_build_red_ci_sends_back_to_the_developer(self):
        bench = BenchWithoutCi()
        bench.sessions.script("architect", [done("plan")])
        bench.sessions.script("developer", [done("coded"), done("fixed ci")])
        bench.sessions.script("reviewer", [{"result": "approved", "summary": "ok"}] * 2)
        bench.host.set_ci(PROJECT, 8, "red")
        run = self.build(bench)

        self.assertEqual("escalated", bench.play(run))
        # the CI stays red: after one return to code, the cap (max 1) escalates
        self.assertEqual("escalated", bench.store.load_run("b1")["status"])
        [escalation] = bench.mail.messages_to("first-mate", "escalation")
        self.assertEqual("wait_ci.loop", escalation.body["cause"])

    def test_red_ci_the_developer_sent_back_to_code_learns_the_ci_is_red(self):
        """#172: sent back to code by `wait_ci.red`, the developer only sees green reports (code, validate); nothing
        tells it that the CI of the PR is red, it changes nothing and the same branch leaves again."""
        bench = BenchWithoutCi()
        bench.host.add_issue(PROJECT, 7, "Add a wishlist")
        bench.sessions.script("developer", [done("coded"), done("nothing blocking, no change")])
        bench.sessions.script("reviewer", [{"result": "approved", "summary": "ok"}] * 2)
        bench.host.set_ci(PROJECT, 8, "red")

        bench.play(bench.run("strict-quick", bench.state("strict-quick", "s1", issue=7)))

        [_, returned_value] = [w["prompt"] for w in bench.sessions.started if w["role"] == "developer"]
        self.assertRegex(returned_value, r"CI[^\n]*\bred\b")


    def test_build_running_ci_waits_for_the_fact_then_merges(self):
        bench = BenchWithoutCi()
        bench.sessions.script("architect", [done("plan")])
        bench.sessions.script("developer", [done("coded")])
        bench.sessions.script("reviewer", [{"result": "approved", "summary": "ok"}])
        bench.host.set_ci(PROJECT, 8, "pending")
        run = self.build(bench)
        self.assertEqual("waiting", bench.play(run))
        self.assertEqual("wait_ci", bench.store.load_run("b1")["node"])

        bench.host.set_ci(PROJECT, 8, "green")
        bench.mail.send("run:b1", "fact", {"fact": "ci.green", "subject": "pr 8"}, "monitor")

        self.assertEqual("done", bench.play(bench.reload("build", "b1")))
        self.assertEqual("merged", bench.host.pulls[(PROJECT, 8)].state)

    def test_question_to_the_owner_escalates_then_remedy_answer(self):
        bench = BenchWithoutCi()
        bench.host.add_issue(PROJECT, 7, "Add a wishlist")
        bench.sessions.script("developer", [{"question": "which colour?", "to": "owner", "ask_id": "a1"}, done("coded")])
        run = bench.run("quick", bench.state("quick", "q1", issue=7))
        self.assertEqual("escalated", bench.play(run))
        [escalation] = bench.mail.messages_to("first-mate", "escalation")
        self.assertEqual("question", escalation.body["cause"])

        bench.remedy("q1", remedy="answer", answer="blue", decided_alone=True)

        self.assertEqual("done", bench.play(bench.reload("quick", "q1")))
        self.assertEqual(("a1", "blue"), bench.mail.answers[0])
        self.assertIn("decided-alone", bench.host.issues[(PROJECT, 7)].labels)
        self.assertIn("decided_alone", bench.kinds("q1"))


SPECS = {"name": "specs", "path": "/specs", "role": "home", "project": "acme/specs"}
API = {"name": "api", "path": "/api", "project": "acme/api"}
WEB = {"name": "web", "path": "/web", "project": "acme/web"}
BLOCK = '```toml # runwright\nrepos = {}\n```'


class TestMonorepo(unittest.TestCase):
    """A single repo, specs and code together: the plan and the code share the worktree, a single PR."""

    def test_contract_and_code_leave_in_a_single_pr_with_or_without_a_home_role(self):
        for repo in ({"name": "app", "path": REPO}, {"name": "app", "path": REPO, "role": "home"}):
            with self.subTest(role=repo.get("role")):
                bench = BenchWithoutCi(repos=[repo])
                bench.host.add_issue(PROJECT, 7, "Add a wishlist")
                bench.sessions.script("architect", [done("plan, contract committed", repos=["app"])])
                bench.sessions.script("developer", [done("contract synced, coded")])
                bench.sessions.script("reviewer", [{"result": "approved", "summary": "ok"}])
                run = bench.run("build", bench.state("build", "b1", issue=7))

                self.assertEqual("done", bench.play(run))

                worktree = f"{REPO}/.worktrees/chore/7-add-a-wishlist"
                self.assertEqual([("architect", worktree), ("developer", worktree), ("reviewer", worktree)],
                                 [(w["role"], w["cwd"]) for w in bench.sessions.started])
                reused = [e["data"].get("reused") for e in bench.store.events("b1", "action_done")
                          if e["node"] == "worktree"]
                self.assertEqual([True], reused)
                self.assertEqual([(PROJECT, 8)], list(bench.host.pulls))
                self.assertEqual(1, len([c for c in bench.host.calls if c[0] == "merge"]))
                self.assertEqual([], bench.worktrees.worktrees)

    def test_a_lone_home_repo_without_repos_in_the_issue_no_longer_escalates(self):
        bench = BenchWithoutCi(repos=[{"name": "app", "path": REPO, "role": "home"}])
        bench.host.add_issue(PROJECT, 7, "Add a wishlist")
        bench.sessions.script("architect", [done("plan")])
        bench.sessions.script("developer", [done("coded")])
        bench.sessions.script("reviewer", [{"result": "approved", "summary": "ok"}])

        self.assertEqual("done", bench.play(bench.run("build", bench.state("build", "b1", issue=7))))
        self.assertEqual([], bench.mail.messages_to("first-mate", "escalation"))


class TestMultiRepo(unittest.TestCase):
    def bench(self, repos_of_issue='["api", "web"]', **kwargs):
        bench = BenchWithoutCi(repos=[SPECS, API, WEB], **kwargs)
        body = BLOCK.format(repos_of_issue) if repos_of_issue else ""
        bench.host.add_issue(PROJECT, 7, "Add a wishlist", body=body)
        return bench

    def started(self, bench, role):
        return [w["cwd"] for w in bench.sessions.started if w["role"] == role]

    def test_build_on_api_and_web_opens_two_prs_and_merges_api_then_web(self):
        bench = self.bench()
        bench.sessions.script("architect", [done("plan")])
        bench.sessions.script("developer", [done("api coded"), done("web coded")])
        bench.sessions.script("reviewer", [{"result": "approved", "summary": "ok"}] * 2)
        run = bench.run("build", bench.state("build", "b1", issue=7))

        self.assertEqual("done", bench.play(run))

        merges = [c[1:] for c in bench.host.calls if c[0] == "merge"]
        self.assertEqual([("acme/api", 8), ("acme/web", 9)], merges)
        # the plan is written in the worktree of the home repo, on the run branch, never in its folder
        self.assertEqual(["/specs/.worktrees/chore/7-add-a-wishlist"], self.started(bench, "architect"))
        self.assertEqual(["/api/.worktrees/chore/7-add-a-wishlist", "/web/.worktrees/chore/7-add-a-wishlist"],
                         self.started(bench, "developer"))
        self.assertEqual([], bench.worktrees.worktrees)  # the home one too, removed by `home_cleanup`
        repos = bench.store.load_run("b1")["context"]["repos"]
        self.assertNotIn("pr", repos["specs"])  # out of play, the home repo is never a code repo
        self.assertEqual([8, 9], [repos["api"]["pr"], repos["web"]["pr"]])
        self.assertEqual(["acme/api", "acme/web"], [project for (project, _) in bench.host.pulls])

    def test_red_proof_on_web_only_reruns_web(self):
        bench = self.bench(red_in={"/web": 1})
        bench.sessions.script("architect", [done("plan")])
        bench.sessions.script("developer", [done("api"), done("web"), done("web fixed")])
        bench.sessions.script("reviewer", [{"result": "approved", "summary": "ok"}] * 2)
        run = bench.run("build", bench.state("build", "b1", issue=7))

        self.assertEqual("done", bench.play(run))

        coded = self.started(bench, "developer")
        self.assertEqual(["/api", "/web", "/web"], [c[:c.index("/.")] for c in coded])
        proofs = [cwd for args, cwd in bench.processes if args == "make test"]
        self.assertEqual(1, len([c for c in proofs if c.startswith("/api")]))
        self.assertEqual(2, len([c for c in proofs if c.startswith("/web")]))
        self.assertEqual([], bench.store.load_run("b1")["context"]["focus"])
        self.assertEqual(["merged", "merged"], [pr.state for pr in bench.host.pulls.values()])

    def test_the_wait_ci_loop_on_a_second_repo_moves_the_focus_to_it(self):
        bench = self.bench()
        states = {"acme/api": ["red", "green"], "acme/web": ["red", "green"]}  # the last state repeats
        bench.host.ci_status = lambda project, pr: states[project].pop(0) if len(states[project]) > 1 else states[project][0]
        bench.sessions.script("architect", [done("plan")])
        bench.sessions.script("developer", [done("api"), done("web"), done("api fixed"), done("web fixed")])
        bench.sessions.script("reviewer", [{"result": "approved", "summary": "ok"}] * 4)
        bench.play(bench.run("build", bench.state("build", "b1", issue=7)))
        self.assertEqual("wait_ci.loop", bench.store.load_run("b1")["waiting"]["escalation"]["cause"])
        self.assertEqual(["web"], bench.store.load_run("b1")["context"]["focus"])

        bench.remedy("b1", remedy="send_back", node="code", repo="web")

        self.assertEqual("done", bench.play(bench.reload("build", "b1")))
        coded = [cwd[:cwd.index("/.")] for cwd in self.started(bench, "developer")]
        self.assertEqual(["/api", "/web", "/api", "/web"], coded)

    def test_an_issue_without_repos_in_a_project_with_two_code_repos_escalates(self):
        bench = self.bench(repos_of_issue=None)
        run = bench.run("quick", bench.state("quick", "q1", issue=7))

        self.assertEqual("escalated", bench.play(run))

        [escalation] = bench.mail.messages_to("first-mate", "escalation")
        self.assertEqual("repos.unknown", escalation.body["cause"])
        self.assertEqual([], bench.sessions.started)

    def test_the_architect_plan_corrects_the_repos(self):
        bench = self.bench(repos_of_issue='["api"]')
        bench.sessions.script("architect", [done("plan", repos=["web"])])
        bench.sessions.script("developer", [done("web coded")])
        bench.sessions.script("reviewer", [{"result": "approved", "summary": "ok"}])
        run = bench.run("build", bench.state("build", "b1", issue=7))

        self.assertEqual("done", bench.play(run))

        self.assertEqual(["/web/.worktrees/chore/7-add-a-wishlist"], self.started(bench, "developer"))
        self.assertEqual(["acme/web"], [project for (project, _) in bench.host.pulls])

    def test_a_plan_writing_a_contract_puts_home_in_play_and_merges_it_first(self):
        """The architect commits the contract in the home worktree and adds it to its repos: home plays the whole
        cycle (empty code turn, its own proof, PR, review, CI, merge) before the code repos."""
        specs = {**SPECS, "proof": "make check-contract"}
        bench = BenchWithoutCi(repos=[specs, API, WEB])
        bench.host.add_issue(PROJECT, 7, "Add a wishlist", body=BLOCK.format('["api", "web"]'))
        bench.sessions.script("architect", [done("plan, contract committed", repos=["api", "web", "specs"])])
        bench.sessions.script("developer", [done("nothing to do"), done("api"), done("web")])
        bench.sessions.script("reviewer", [{"result": "approved", "summary": "ok"}] * 3)
        run = bench.run("build", bench.state("build", "b1", issue=7))

        self.assertEqual("done", bench.play(run))

        branch = "chore/7-add-a-wishlist"
        self.assertEqual(["specs", "api", "web"], bench.store.load_run("b1")["context"]["in_play"])
        self.assertEqual([f"/specs/.worktrees/{branch}"], self.started(bench, "architect"))
        self.assertEqual([f"/{name}/.worktrees/{branch}" for name in ("specs", "api", "web")],
                         self.started(bench, "developer"))
        reused = [e["data"].get("reused") for e in bench.store.events("b1", "action_done") if e["node"] == "worktree"]
        self.assertEqual([True, None, None], reused)  # the plan worktree is the home one, not a second one
        proofs = [(args, cwd) for args, cwd in bench.processes if isinstance(args, str)]
        self.assertEqual([("make check-contract", f"/specs/.worktrees/{branch}"),
                          ("make test", f"/api/.worktrees/{branch}"), ("make test", f"/web/.worktrees/{branch}")],
                         proofs)
        pushes = [cwd for args, cwd in bench.processes if args[:2] == ["git", "push"]]
        self.assertEqual([f"/{name}/.worktrees/{branch}" for name in ("specs", "api", "web")], pushes)
        self.assertEqual(3, len(self.started(bench, "reviewer")))
        self.assertEqual(3, len([e for e in bench.store.events("b1", "action_done") if e["node"] == "wait_ci"]))
        merges = [c[1] for c in bench.host.calls if c[0] == "merge"]
        self.assertEqual(["acme/specs", "acme/api", "acme/web"], merges)  # the contract first
        self.assertEqual([], bench.worktrees.worktrees)

    def test_an_issue_naming_the_home_repo_plays_it_as_a_code_repo(self):
        bench = self.bench(repos_of_issue='["specs", "api"]')
        bench.sessions.script("developer", [done("specs"), done("api")])
        run = bench.run("quick", bench.state("quick", "q1", issue=7))

        self.assertEqual("done", bench.play(run))

        self.assertEqual(["/specs", "/api"], [c[:c.index("/.")] for c in self.started(bench, "developer")])


class TestShaping(unittest.TestCase):
    DRAFTS = [
        {"key": "B", "title": "Show the wishlist", "body": "Display it", "type": "Feature", "size": "small",
         "milestone": "v1", "blocked_by": ["A"]},
        {"key": "A", "title": "Store the wishlist", "body": "Table", "type": "Feature", "size": "medium", "milestone": "v1"},
    ]

    def test_shape_up_to_publish_issues(self):
        bench = BenchWithoutCi()
        bench.sessions.script("product", [done("drafted", drafts=self.DRAFTS)])
        bench.sessions.script("architect", [{"result": "agreed", "summary": "size S"}])
        run = bench.run("shape", bench.state("shape", "s1", request="A wishlist"))

        self.assertEqual("done", bench.play(run))

        self.assertEqual([("worktree", "ok"), ("frame", "done"), ("advice", "agreed"), ("propose", "ok"),
                          ("ready", "approve"), ("merge", "ok"), ("publish", "ok"), ("cleanup", "ok")],
                         bench.results("s1"))
        self._check_published_issues(bench)

    def test_shape_publishes_proposed_then_ready_triggers_building_by_size(self):
        from datetime import datetime, timezone
        bench = BenchWithoutCi()
        bench.sessions.script("product", [done("drafted", drafts=self.DRAFTS)])
        bench.sessions.script("architect", [{"result": "agreed", "summary": "size S"}])
        bench.play(bench.run("shape", bench.state("shape", "s1", request="A wishlist")))
        by_title = {issue.title: issue for issue in bench.host.issues.values()}
        small, big = by_title["Show the wishlist"], by_title["Store the wishlist"]
        now = datetime(2026, 12, 1, tzinfo=timezone.utc)

        self.assertEqual(["proposed", "proposed"], [small.fields["Runwright Status"], big.fields["Runwright Status"]])
        self.assertEqual([], monitor.probe_issues(bench.ports, bench.config, now))
        self.assertEqual([], building.start_next(bench.ports, bench.config, PROJECT, None, "first-mate"))

        for issue in (small, big):  # the director's yes, on GitHub
            bench.host.set_field(PROJECT, issue.number, "Runwright Status", "ready")
        small.blocked_by = []  # the blocker is not what this test is about
        self.assertEqual(["sent issue.triggered to first-mate"] * 2,
                         monitor.probe_issues(bench.ports, bench.config, now))
        lines = building.start_next(bench.ports, bench.config, PROJECT, None, "first-mate")
        launched = [line.rsplit("(", 1)[1].partition(":")[0] for line in sorted(lines, key=_size_order)]
        self.assertEqual(["strict-quick", "build"], launched)

    def test_shape_objections_send_back_to_the_product(self):
        bench = BenchWithoutCi()
        bench.sessions.script("product", [done("v1", drafts=self.DRAFTS[1:]), done("v2", drafts=self.DRAFTS[1:])])
        bench.sessions.script("architect", [{"result": "objections", "summary": "gaps"},
                                       {"result": "agreed", "summary": "ok"}])
        run = bench.run("shape", bench.state("shape", "s1", request="A wishlist"))

        self.assertEqual("done", bench.play(run))
        self.assertEqual(["product", "architect", "product", "architect"], [w["role"] for w in bench.sessions.started])

    def test_shape_works_in_a_worktree_and_merges_a_specs_pr(self):
        bench = BenchWithoutCi()
        bench.sessions.script("product", [done("drafted", drafts=self.DRAFTS[1:])])
        bench.sessions.script("architect", [{"result": "agreed", "summary": "ok"}])
        run = bench.run("shape", bench.state("shape", "shape-req-ab12", request="A wishlist!"))

        self.assertEqual("done", bench.play(run))

        branch = "shape/ab12-a-wishlist"
        self.assertEqual([f"{REPO}/.worktrees/{branch}"] * 2, [w["cwd"] for w in bench.sessions.started])
        [pr] = bench.host.pulls.values()
        self.assertEqual((branch, "merged"), (pr.branch, pr.state))
        self.assertEqual([], bench.worktrees.worktrees)
        self.assertNotIn("Closes", [c for c in bench.host.calls if c[0] == "open_pull_request"][0][-1])

    def test_two_shapes_in_parallel_two_worktrees_two_prs_the_second_after_merging_the_base(self):
        bench = BenchWithoutCi()
        bench.sessions.script("product", [done("one", drafts=[self._draft("a", "One", "features/one.md")]),
                                     done("two", drafts=[self._draft("b", "Two", "features/two.md")])])
        bench.sessions.script("architect", [{"result": "agreed", "summary": "ok"}] * 2)
        first = bench.run("shape", bench.state("shape", "shape-req-aaaa", request="One", mode="assisted"))
        second = bench.run("shape", bench.state("shape", "shape-req-bbbb", request="Two", mode="assisted"))

        self.assertEqual("escalated", bench.play(first))
        self.assertEqual("escalated", bench.play(second))

        self.assertEqual(2, len(bench.worktrees.worktrees))
        self.assertEqual({"shape/aaaa-one", "shape/bbbb-two"}, {pr.branch for pr in bench.host.pulls.values()})
        bench.behind.add(f"{REPO}/.worktrees/shape/bbbb-two")  # the first merge makes the second fall behind
        for run_id, name in (("shape-req-aaaa", "first"), ("shape-req-bbbb", "second")):
            bench.remedy(run_id, remedy="approve")
            self.assertEqual("done", bench.play(bench.reload("shape", run_id)), name)

        self.assertEqual(["merged", "merged"], [pr.state for pr in bench.host.pulls.values()])
        merges = [(args, cwd) for args, cwd in bench.processes if args[:2] == ["git", "merge"]]
        self.assertEqual([(["git", "merge", "--no-edit", "origin/main"], f"{REPO}/.worktrees/shape/bbbb-two")], merges)
        pushes = [args for args, _ in bench.processes if args[:2] == ["git", "push"] and "shape/bbbb-two" in args[-1]]
        # the publication of the branch, then of its update before the merge
        self.assertEqual([["git", "push", "-u", "origin", "HEAD:refs/heads/shape/bbbb-two"]] * 2, pushes)
        issues = {i.title: i for i in bench.host.issues.values()}
        self.assertIn("Spec: https://github.com/acme/app/blob/main/features/two.md", issues["Two"].body)
        self.assertEqual({"a": issues["One"].number}, bench.store.load_run("shape-req-aaaa")["context"]["published"])

    def test_a_merge_conflict_escalates_merge_conflict_without_merging(self):
        bench = BenchWithoutCi()
        bench.sessions.script("product", [done("one", drafts=[self._draft("a", "One", "features/one.md")])])
        bench.sessions.script("architect", [{"result": "agreed", "summary": "ok"}])
        bench.behind.add(f"{REPO}/.worktrees/shape/aaaa-one")
        bench.conflicts.add(f"{REPO}/.worktrees/shape/aaaa-one")
        run = bench.run("shape", bench.state("shape", "shape-req-aaaa", request="One"))

        self.assertEqual("escalated", bench.play(run))

        [escalation] = bench.mail.messages_to("first-mate", "escalation")
        self.assertEqual("merge.conflict", escalation.body["cause"])
        self.assertEqual("open", next(iter(bench.host.pulls.values())).state)
        self.assertIn(["git", "merge", "--abort"], [args for args, _ in bench.processes])
        self.assertEqual([], [c for c in bench.host.calls if c[0] == "create_issue"])

    def test_a_merge_conflict_of_a_quick_escalates_too(self):
        bench = BenchWithoutCi()
        bench.host.add_issue(PROJECT, 7, "Add a wishlist")
        bench.sessions.script("developer", [done("coded"), done("resolved")])  # resolve of the sync_base conflict
        worktree = f"{REPO}/.worktrees/chore/7-add-a-wishlist"
        bench.behind.add(worktree)
        bench.conflicts.add(worktree)
        run = bench.run("quick", bench.state("quick", "q1", issue=7))

        self.assertEqual("escalated", bench.play(run))

        [escalation] = bench.mail.messages_to("first-mate", "escalation")
        self.assertEqual("merge.conflict", escalation.body["cause"])

    def test_a_branch_behind_is_merged_before_the_proof_with_no_agent(self):
        bench = BenchWithoutCi()
        bench.host.add_issue(PROJECT, 7, "Add a wishlist")
        bench.sessions.script("developer", [done("coded")])
        worktree = f"{REPO}/.worktrees/chore/7-add-a-wishlist"
        bench.behind.add(worktree)
        run = bench.run("quick", bench.state("quick", "q1", issue=7))

        self.assertEqual("done", bench.play(run))

        nodes = [node for node, _ in bench.results("q1")]
        self.assertEqual(["code", "sync_base", "proof"], nodes[2:5])
        self.assertNotIn("resolve", nodes)
        self.assertEqual([], bench.mail.messages_to("first-mate", "escalation"))
        commands = [args for args, _ in bench.processes]
        merge = next(i for i, args in enumerate(commands) if args[:2] == ["git", "merge"])
        self.assertLess(merge, commands.index("make test"))
        self.assertNotIn(["git", "push", "-u", "origin", "HEAD:refs/heads/chore/7-add-a-wishlist"], commands[:merge])

    def test_a_conflict_of_the_base_merge_goes_to_resolve_then_to_the_proof(self):
        bench = BenchWithoutCi()
        bench.host.add_issue(PROJECT, 7, "Add a wishlist")
        bench.sessions.script("developer", [done("coded"), done("resolved")])
        worktree = f"{REPO}/.worktrees/chore/7-add-a-wishlist"
        bench.behind.add(worktree)
        bench.conflicts.add(worktree)
        run = bench.run("quick", bench.state("quick", "q1", issue=7))

        bench.play(run)

        nodes = [node for node, _ in bench.results("q1")]
        self.assertEqual(["code", "sync_base", "resolve", "proof"], nodes[2:6])
        self.assertIn(("sync_base", "conflict"), bench.results("q1"))

    @staticmethod
    def _draft(key, title, spec):
        return {"key": key, "title": title, "body": "Do it", "type": "Feature", "size": "small", "spec": spec}

    def _check_published_issues(self, bench):
        by_title = {issue.title: issue for issue in bench.host.issues.values()}
        store, show = by_title["Store the wishlist"], by_title["Show the wishlist"]
        self.assertEqual([store.number], show.blocked_by)
        self.assertEqual("medium", store.fields["Runwright Size"])
        self.assertEqual("Feature", show.type)
        self.assertEqual("v1", show.milestone)
        self.assertLess(store.number, show.number)


class TestQualify(unittest.TestCase):
    def test_draft_advice_verdict_comment_then_qualified_without_a_worktree(self):
        bench = BenchWithoutCi()
        bench.host.add_issue(PROJECT, 5, "Dark mode", type="Opportunity")
        bench.sessions.script("product", [done("draft"), done("Verdict: pursue", verdict="pursue")])
        bench.sessions.script("architect", [{"result": "objections", "summary": "risky"}])

        self.assertEqual("done", bench.play(bench.run("qualify", bench.state("qualify", "q5", issue=5))))

        self.assertEqual([("draft", "done"), ("advice", "objections"), ("verdict", "done"), ("label", "ok"),
                          ("report", "ok"), ("mark", "ok")], bench.results("q5"))
        self.assertEqual(["**done** — Verdict: pursue"], [body for _, _, body in bench.host.comments])
        self.assertEqual("qualified", bench.host.get_issue(PROJECT, 5).fields["Runwright Status"])
        self.assertEqual("open", bench.host.get_issue(PROJECT, 5).state)
        self.assertEqual([], bench.worktrees.worktrees)
        self.assertEqual([REPO] * 3, [w["cwd"] for w in bench.sessions.started])


class TestResume(unittest.TestCase):
    def test_a_run_interrupted_during_the_merge_resumes_without_replaying_the_merge(self):
        bench = BenchWithoutCi()
        bench.host.add_issue(PROJECT, 7, "Add a wishlist")
        bench.sessions.script("developer", [done("coded")])
        run = bench.run("quick", bench.state("quick", "q1", issue=7))
        real_merge = bench.host.merge

        def merge_then_die(project, pr):
            real_merge(project, pr)
            raise KeyboardInterrupt("the process dies right after the merge")

        bench.host.merge = merge_then_die
        with self.assertRaises(KeyboardInterrupt):
            bench.play(run)
        bench.host.merge = real_merge
        self.assertEqual("merge", bench.store.load_run("q1")["node"])

        self.assertEqual("done", bench.play(bench.reload("quick", "q1")))

        self.assertEqual(1, [c[0] for c in bench.host.calls].count("merge"))
        self.assertEqual(1, len(bench.sessions.started))
        self.assertEqual(1, len(bench.host.pulls))
        self.assertEqual("done", bench.store.load_run("q1")["status"])

    def test_a_run_waiting_for_a_worker_resumes_on_the_state_read_back(self):
        bench = BenchWithoutCi()
        bench.host.add_issue(PROJECT, 7, "Add a wishlist")
        bench.sessions.script("developer", [{"silent": True}])
        run = bench.run("quick", bench.state("quick", "q1", issue=7))
        self.assertEqual("waiting", bench.play(run))

        worker = bench.sessions.started[0]["worker"]
        unit = bench.sessions.started[0]["prompt"].split("--unit ")[1].split()[0]
        bench.mail.send("run:q1", "report", {**done("late report"), "unit": unit}, worker)
        self.assertEqual("done", bench.play(bench.reload("quick", "q1")))

        self.assertEqual(1, len(bench.sessions.started))
        self.assertEqual("merged", next(iter(bench.host.pulls.values())).state)


class TestDashboard(unittest.TestCase):
    def test_the_dashboard_reads_what_the_engine_writes(self):
        with tempfile.TemporaryDirectory() as folder:
            db = str(Path(folder) / "runwright.db")
            bench = BenchWithoutCi(db)
            bench.host.add_issue(PROJECT, 7, "Add a wishlist", parent=10)
            bench.store.save_mission({"id": "mi1", "project": PROJECT, "issue": 10, "title": "v1",
                                     "captain": f"captain:{PROJECT}:10", "status": "active"})
            bench.sessions.script("architect", [done("plan written")])
            run = bench.run("build", bench.state("build", "b1", issue=7, mode="assisted", mission="mi1",
                                                owner=f"captain:{PROJECT}:10"))
            self.assertEqual("escalated", bench.play(run))

            server = make_server(db, 0)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                base = f"http://127.0.0.1:{server.server_address[1]}"
                detail = self._get(base, "/api/run/b1")
                overview = self._get(base, "/api/overview")
                missions = self._get(base, "/api/missions")
            finally:
                bench.store.close()
                server.shutdown()
                server.server_close()
                thread.join()

        started = [e["node"] for e in detail["events"] if e["kind"] == "node_started"]
        self.assertEqual(["home_worktree", "plan", "plan_gate"], started)
        node_results = [(e["node"], e["data"]["result"]) for e in detail["events"] if e["kind"] == "node_result"]
        self.assertEqual([("home_worktree", "ok"), ("plan", "done")], node_results)
        self.assertEqual([("plan", "done", "plan written")],
                         [(r["node"], r["result"], r["summary"]) for r in detail["reports"]])
        self.assertEqual("gate.plan", detail["escalation"]["cause"])
        self.assertEqual("plan_gate", detail["escalation"]["node"])
        self.assertEqual("escalated", detail["run"]["status"])
        self.assertEqual(f"captain:{PROJECT}:10", detail["run"]["owner"])
        self.assertEqual("b1", overview["escalations"][0]["run"])
        self.assertEqual(["b1"], [r["id"] for r in missions["missions"][0]["runs"]])

    def test_the_demo_writes_data_of_the_engine_shape(self):
        with tempfile.TemporaryDirectory() as folder:
            db = str(Path(folder) / "demo.db")
            demo.seed(db)
            store = SqliteStore(db)
            bench = BenchWithoutCi()
            for state in store.runs():
                RunState(**state)  # the same shape as the one the engine serializes
                nodes = bench.workflow(state["workflow"]).nodes
                for event in store.events(state["id"]):
                    if event["kind"] in ("node_started", "node_result", "gate"):
                        self.assertIn(event["node"], nodes, f"{state['id']}: {event['kind']}")
            store.close()

    def _get(self, base, path):
        with urllib.request.urlopen(base + path) as response:
            return json.loads(response.read())


if __name__ == "__main__":
    unittest.main()
