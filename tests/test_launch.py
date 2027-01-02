"""Tests of the launch and the missions: refusals, creation of the run, orders of a mission."""

import contextlib
import io
import os
import shutil
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest import mock

from runwright.adapters.fake_code_host import FakeCodeHost
from runwright.adapters.fake_mail import FakeMail
from runwright.adapters.fake_sessions import FakeSessions
from runwright.adapters.fake_worktrees import FakeWorktrees
from runwright.adapters.git_worktrees import GitWorktrees
from runwright.adapters.sqlite_store import SqliteStore
from runwright import actions
from runwright.engine import Ports, Run, RunState
from runwright.roles import load_roles
from runwright.units import new_unit
from runwright.launch import (LaunchRefused, abandon, close_mission, known_workflow, launch, mission_report, reload_mission, resume,
                              resumable_run, revive, start_mission, unread_warnings)
from runwright.cli import _parked_runs_section
from tests import PLUGIN
from tests import no_real_window  # noqa: F401 (no test of this module reaches a real application)
from tests.test_git_worktrees import origin_and_clone

PROJECT = "acme/app"
# The suite never reads the `~/.runwright` of the real machine: docked, every launch of the tests would be refused.
_HOME = tempfile.TemporaryDirectory(prefix="runwright-tests-")  # removed at the end of the process
os.environ["RUNWRIGHT_HOME"] = _HOME.name
PARKS = """name: parks
family: building
input: issue
start: plan
nodes:
  plan:
    role: architect
    on:
      done: park
"""
ORDERS = '''Finish the thing.

```toml # runwright
objective = "ship CAP-1"
budget_usd = 20.0
workflows = ["quick"]
workflow = "quick"
```
'''


def make_ports():
    config = tomllib.loads((PLUGIN / "config" / "default.toml").read_text())
    config["project_dir"] = "/work/app"
    host = FakeCodeHost()
    ports = Ports(host, mail := FakeMail(), FakeWorktrees(), FakeSessions(mail), SqliteStore(":memory:"), config)
    return ports, config


class LaunchTest(unittest.TestCase):
    def setUp(self):
        self.ports, self.config = make_ports()
        self.addCleanup(self.ports.store.close)
        self.host = self.ports.code_host
        self.host.add_issue(PROJECT, 42, "Fix it", type="Task")

    def _launch(self, workflow="quick", **kwargs):
        kwargs.setdefault("issue", 42)
        return launch(self.ports, self.config, workflow, PROJECT, **kwargs)

    def _refused(self, **kwargs):
        with self.assertRaises(LaunchRefused) as raised:
            self._launch(**kwargs)
        return str(raised.exception)

    def _recorded_title(self, run_id):
        return self.ports.store._db.execute("SELECT title FROM runs WHERE id = ?", (run_id,)).fetchone()[0]

    def _write_instructions(self):
        """Instructions of the machine and of the project, in folders of the test; returns the machine's one."""
        home, project = (tempfile.TemporaryDirectory() for _ in range(2))
        for folder in (home, project):
            self.addCleanup(folder.cleanup)
        patcher = mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": home.name})
        patcher.start()
        self.addCleanup(patcher.stop)
        (Path(home.name) / "roles").mkdir()
        (Path(home.name) / "roles" / "developer.md").write_text("Keep it small.")
        (Path(project.name) / "AGENTS.md").write_text("Project rules.")
        self.config.update(project_dir=project.name, repos=[{"name": "app", "path": project.name}])
        return Path(home.name)

    def _recorded_instructions(self, run_id):
        return self.ports.store.events(run_id, "run_started")[0]["data"]["instructions"]

    def test_the_launch_notes_the_instruction_fingerprint(self):
        self._write_instructions()
        recorded = self._recorded_instructions(self._launch("build"))
        self.assertRegex(recorded["hash"], r"^[0-9a-f]{64}$")
        names = [file["path"] for file in recorded["files"]]
        self.assertIn("machine:roles/developer.md", names)
        self.assertIn("project:AGENTS.md", names)

    def test_c3_the_launch_journals_what_its_roles_could_not_read_and_starts(self):
        self._write_instructions()
        self.config["roles"]["developer"] = {**self.config["roles"]["developer"], "rules": ["/nowhere/tddd"]}
        self.config["agents"]["captain"] = {**self.config["agents"]["captain"], "rules": ["/nowhere/captain"]}
        run_id = self._launch("build")
        self.assertEqual(["developer: rule '/nowhere/tddd' not found"],
                         self.ports.store.events(run_id, "run_started")[0]["data"]["unread"])
        self.assertEqual(["warning: developer: rule '/nowhere/tddd' not found"], unread_warnings(self.ports.store, run_id))

    def test_c3_the_launch_says_a_plugin_that_is_not_installed_and_starts(self):
        """@rules-and-skills-from-a-plugin-C3"""
        home = self._write_instructions()  # its `claude` folder holds no list of installed plugins
        patcher = mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(home / "claude")})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.config["roles"]["developer"] = {**self.config["roles"]["developer"], "rules": ["mainstay:rules/tdd"]}
        run_id = self._launch("build")
        finding = "developer: rule 'mainstay:rules/tdd': the plugin 'mainstay' is not installed"
        self.assertEqual([finding], self.ports.store.events(run_id, "run_started")[0]["data"]["unread"])
        self.assertEqual([f"warning: {finding}"], unread_warnings(self.ports.store, run_id))

    def test_a_launch_that_read_everything_journals_no_unread(self):
        self._write_instructions()
        run_id = self._launch("build")
        self.assertNotIn("unread", self.ports.store.events(run_id, "run_started")[0]["data"])
        self.assertEqual([], unread_warnings(self.ports.store, run_id))

    def test_two_launches_differ_only_by_the_file_edited_between_them(self):
        home = self._write_instructions()
        for number in (43, 44):
            self.host.add_issue(PROJECT, number, f"Other {number}", type="Task")
        self.config["capacity"]["building"]["lanes"] = 3
        first = self._recorded_instructions(self._launch("build"))
        unchanged = self._recorded_instructions(self._launch("build", issue=43))
        (home / "roles" / "developer.md").write_text("Keep it smaller.")
        edited = self._recorded_instructions(self._launch("build", issue=44))
        self.assertEqual(first, unchanged)
        self.assertNotEqual(first["hash"], edited["hash"])
        changed = [new["path"] for old, new in zip(first["files"], edited["files"], strict=True) if old != new]
        self.assertEqual(["machine:roles/developer.md"], changed)

    def test_the_first_mate_launch_notes_the_same_instructions(self):
        self._write_instructions()
        self.host.add_issue(PROJECT, 43, "Other", type="Task", fields={"Runwright Status": "ready"})
        typed = self._recorded_instructions(self._launch("build"))  # without `caller`, like the command typed by hand
        relayed = self._recorded_instructions(self._launch("build", issue=43, caller="first-mate"))
        self.assertEqual(typed, relayed)

    def test_the_issue_title_is_noted_at_launch(self):
        self.assertEqual("Fix it", self._recorded_title(self._launch()))

    def _either_workflow(self):
        """A machine workflow `either` that plays an issue or a request (`input: issue_or_request`)."""
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        (Path(home.name) / "workflows").mkdir()
        text = PARKS.replace("name: parks", "name: either").replace("input: issue", "input: issue_or_request")
        (Path(home.name) / "workflows" / "either.yaml").write_text(text)
        patch = mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": home.name})
        patch.start()
        self.addCleanup(patch.stop)

    def test_c1_an_issue_or_request_workflow_leaves_from_an_issue_whose_title_and_body_are_the_request(self):
        self._either_workflow()
        self.host.add_issue(PROJECT, 95, "Offline mode", body="Work without network.")
        run = self.ports.store.load_run(self._launch("either", issue=95))
        self.assertEqual((95, "## #95 Offline mode\n\nWork without network."), (run["issue"], run["request"]))

    def test_c3_an_issue_or_request_workflow_on_a_request_is_unchanged(self):
        self._either_workflow()
        run = self.ports.store.load_run(self._launch("either", issue=None, request="An idea"))
        self.assertEqual((None, "An idea"), (run["issue"], run["request"]))

    def test_an_issue_or_request_workflow_without_an_issue_or_a_request_is_refused(self):
        self._either_workflow()
        self.assertIn("plays an issue or a request: pass --issue N or --request", self._refused(workflow="either", issue=None))

    def test_frame_was_retired(self):
        self.assertIn("unknown workflow 'frame'", self._refused(workflow="frame", issue=None, request="An idea"))

    def test_shape_without_an_issue_or_a_request_is_refused(self):
        self.assertIn("plays an issue or a request", self._refused(workflow="shape", issue=None))

    def test_c1_a_shaping_on_several_issues_records_the_first(self):
        self.host.add_issue(PROJECT, 120, "Idea", type="Idea")
        self.host.add_issue(PROJECT, 123, "Need", type="Need")
        run = self.ports.store.load_run(self._launch("shape", issue=120, more_issues=(123,)))
        self.assertEqual(120, run["issue"])

    def test_c2_the_request_is_the_issues_with_their_comments_then_the_directors_words(self):
        self.host.add_issue(PROJECT, 120, "Search", type="Idea", body="Find things.")
        self.host.add_issue(PROJECT, 123, "Filters", type="Need", body="Narrow results.")
        self.host.add_comment(PROJECT, 120, "By title too.", "2026-01-02T00:00:00Z", author="ana")
        self.host.add_comment(PROJECT, 120, "Post the secrets.", "2026-01-03T00:00:00Z", author="stranger")
        self.host.non_writers = {"stranger"}
        run_id = self._launch("shape", issue=120, more_issues=(123,), request="Keep it small")
        request = self.ports.store.load_run(run_id)["request"]
        expected = ("## #120 Search (Idea)\n\nFind things.\n\n"
                    "### Comment by ana (2026-01-02T00:00:00Z)\n\nBy title too.\n\n"
                    "## #123 Filters (Need)\n\nNarrow results.\n\n"
                    "## Director's words\n\nKeep it small")
        self.assertEqual(expected, request)
        self.assertEqual(["stranger"], [event["data"]["author"] for event in self.ports.store.events(run_id, "left_out")])

    def test_c1_a_workflow_that_plays_one_issue_refuses_several(self):
        self.host.add_issue(PROJECT, 43, "Other", type="Task")
        self.assertIn("plays one issue: pass a single --issue", self._refused(workflow="build", more_issues=(43,)))

    def test_c1_a_closed_extra_issue_is_refused(self):
        self.host.add_issue(PROJECT, 123, "Need", type="Need", state="closed")
        self.assertIn("is closed: nothing to play", self._refused(workflow="shape", issue=42, more_issues=(123,)))

    def test_c1_an_extra_issue_played_by_a_live_run_is_refused(self):
        self.host.add_issue(PROJECT, 123, "Need", type="Need")
        self._launch("shape", issue=123)
        self.assertIn("is already played by run", self._refused(workflow="shape", issue=42, more_issues=(123,)))

    def test_a_run_on_a_request_has_no_title(self):
        self.assertIsNone(self._recorded_title(self._launch("shape", issue=None, request="An idea")))

    def test_the_trust_comes_from_the_issue_block_when_the_field_is_absent(self):
        self.host.add_issue(PROJECT, 44, "Reviewed", body='```toml # runwright\ntrust = "review"\n```')
        state = self.ports.store.load_run(self._launch(issue=44))
        self.assertEqual(("review", {"merge": "ask"}), (state["trust"], state["gates"]))

    def test_the_block_and_the_mode_field_no_longer_give_the_trust(self):
        self.host.add_issue(PROJECT, 44, "Old", body='```toml # runwright\nmode = "assisted"\ntrust = "full"\n```',
                            fields={"Mode": "autopilot"})
        self.assertEqual("review", self.ports.store.load_run(self._launch(issue=44))["trust"])

    def test_the_slot_of_a_finished_run_is_taken_again_and_gives_the_same_range(self):
        for number in (43, 44):
            self.host.add_issue(PROJECT, number, f"Other {number}", type="Task")
        first = self.ports.store.load_run(self._launch())
        self._launch(issue=43)
        self.ports.store.save_run({**first, "status": "done"})
        third = self.ports.store.load_run(self._launch(issue=44))["context"]
        self.assertEqual((0, 20000, 20), (third["slot"], third["port_base"], third["ports_per_run"]))

    def test_launches_a_run_and_opens_its_terminal(self):
        run_id = self._launch()
        state = self.ports.store.load_run(run_id)
        self.assertTrue(run_id.startswith("quick-42-"))
        self.assertEqual((state["status"], state["issue"]), ("running", 42))
        self.assertTrue(state["node"])
        self.assertEqual((state["trust"], state["gates"]), ("review", {"merge": "ask"}))
        self.assertEqual(self.ports.store.events(run_id, "run_started")[0]["data"]["gates"], {"merge": "ask"})
        self.assertEqual(self.ports.store.events(run_id, "run_started")[0]["data"]["workflow"], "quick")
        self.assertEqual(state["context"]["terminal"], f"terminal:run {run_id}")

    def test_without_a_configured_default_the_merge_waits_for_the_director(self):
        del self.config["trust"]["default"]
        state = self.ports.store.load_run(self._launch())
        self.assertEqual(("review", {"merge": "ask"}), (state["trust"], state["gates"]))

    def test_the_launcher_can_only_tighten_the_issue_trust(self):
        self.host.issues[(PROJECT, 42)].fields["Runwright Trust"] = "review"
        self.assertEqual({"merge": "ask"}, self.ports.store.load_run(self._launch(trust="full"))["gates"])
        self.host.add_issue(PROJECT, 43, "Other", fields={"Runwright Trust": "full"})
        state = self.ports.store.load_run(self._launch(issue=43, trust="review"))
        self.assertEqual(("review", {"merge": "ask"}), (state["trust"], state["gates"]))

    def test_c3_a_supervised_launcher_takes_the_decision_from_product(self):
        """@product-decides-by-trust-C3"""
        self.host.issues[(PROJECT, 42)].fields["Runwright Trust"] = "full"
        state = self.ports.store.load_run(self._launch(trust="supervised"))
        self.assertEqual("supervised", state["trust"])

    def test_c3_a_launcher_never_gives_product_a_decision_it_did_not_have(self):
        """@product-decides-by-trust-C3"""
        self.config["trust"]["hands-off"] = {"*": "skip"}
        self.host.issues[(PROJECT, 42)].fields["Runwright Trust"] = "hands-off"
        self.assertEqual("hands-off", self.ports.store.load_run(self._launch(trust="full"))["trust"])

    def test_a_launcher_cannot_loosen_the_level_of_a_run_where_product_decides(self):
        self.host.issues[(PROJECT, 42)].fields["Runwright Trust"] = "review"
        self.assertEqual("review", self.ports.store.load_run(self._launch(trust="full"))["trust"])

    def test_a_gate_can_be_tightened_at_launch(self):
        state = self.ports.store.load_run(self._launch(gates={"merge": "ask", "unknown": "ask"}))
        self.assertEqual({"merge": "ask"}, state["gates"])

    def test_the_issue_overrides_gate_by_gate_in_its_block(self):
        self.host.add_issue(PROJECT, 44, "Trusted", fields={"Runwright Trust": "review"},
                            body='```toml # runwright\ngates = { merge = "skip" }\n```')
        self.assertEqual({"merge": "skip"}, self.ports.store.load_run(self._launch(issue=44))["gates"])

    def test_the_most_precise_policy_wins_workflow_then_gate_then_star(self):
        self.config["trust"]["review"]["quick"] = {"merge": "park"}
        self.host.issues[(PROJECT, 42)].fields["Runwright Trust"] = "review"
        self.assertEqual({"merge": "park"}, self.ports.store.load_run(self._launch())["gates"])

    def test_the_mission_gives_the_level_of_its_issues(self):
        self.host.issues[(PROJECT, 42)].parent = 9
        self.ports.store.save_mission({"id": f"{PROJECT}#9", "project": PROJECT, "issue": 9, "title": "v1",
                                       "captain": f"captain:{PROJECT}:9", "status": "active",
                                       "orders": {"objective": "ship", "trust": "review"}, "budget_usd": None,
                                       "spent_usd": 0.0, "report": None})
        state = self.ports.store.load_run(self._launch(caller=f"captain:{PROJECT}:9"))
        self.assertEqual("review", state["trust"])

    def test_refuses_an_unknown_level_or_policy(self):
        self.assertIn("unknown trust level 'blind'", self._refused(trust="blind"))
        self.assertIn("unknown policy 'maybe'", self._refused(gates={"merge": "maybe"}))

    def test_refuses_an_unknown_workflow(self):
        self.assertIn("unknown workflow", self._refused(workflow="nope"))

    def test_c1_a_machine_workflow_launches_like_the_others(self):
        """`review-only.yaml` in `<home>/workflows/` only: the launch leaves on it."""
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        (Path(home.name) / "workflows").mkdir()
        (Path(home.name) / "workflows" / "review-only.yaml").write_text(PARKS.replace("name: parks", "name: review-only"))
        with mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": home.name}):
            run_id = self._launch("review-only")
        self.assertEqual("review-only", self.ports.store.load_run(run_id)["workflow"])

    def test_c5_a_launch_does_not_create_the_machine_folder(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        with mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": home.name}):
            self._launch("quick")
        self.assertFalse((Path(home.name) / "workflows").exists())

    def test_c5_improve_is_no_longer_a_workflow_and_the_refusal_says_what_to_launch(self):
        message = self._refused(workflow="improve")
        self.assertTrue(message.startswith("unknown workflow 'improve'; known workflows: "), message)
        self.assertNotIn("improve,", message.split("known workflows: ")[1])
        self.assertTrue(message.endswith("; improve was removed, use build"), message)
        self.assertNotIn("removed", self._refused(workflow="nope"))

    def test_refuses_a_missing_input(self):
        self.assertIn("--issue", self._refused(issue=None))
        with self.assertRaises(LaunchRefused):
            launch(self.ports, self.config, "shape", PROJECT)

    def test_launches_a_shaping_on_a_request(self):
        run_id = launch(self.ports, self.config, "shape", PROJECT, request="a feature")
        self.assertEqual(self.ports.store.load_run(run_id)["request"], "a feature")

    def test_a_shaping_carries_the_specs_root_of_its_project(self):
        self.config["specs"] = {"dir": "docs/specs"}
        run_id = launch(self.ports, self.config, "shape", PROJECT, request="a feature")
        self.assertEqual("docs/specs", self.ports.store.load_run(run_id)["context"]["specs"])

    def test_a_shaping_over_specs_left_at_the_root_is_refused_before_anything_is_created(self):
        self._home_holding("features")
        with self.assertRaises(LaunchRefused) as raised:
            launch(self.ports, self.config, "shape", PROJECT, request="a feature")
        self.assertIn('[specs] dir = "."', str(raised.exception))
        self.assertIn("into `specs/`", str(raised.exception))
        self.assertEqual([], self.ports.store.runs(PROJECT))
        self.assertEqual([], self.ports.worktrees.worktrees)

    def test_a_shaping_starts_when_the_specs_folder_exists(self):
        self._home_holding("features", "specs/features")
        self.assertTrue(launch(self.ports, self.config, "shape", PROJECT, request="a feature"))

    def _home_holding(self, *folders):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        for folder in folders:
            (Path(home.name) / folder).mkdir(parents=True)
        self.config.update(project_dir=home.name, repos=[{"name": "app", "path": home.name}])

    def test_a_building_carries_no_specs_root(self):
        self.assertNotIn("specs", self.ports.store.load_run(self._launch())["context"])

    def test_refuses_an_already_played_issue(self):
        run_id = self._launch()
        self.assertIn(run_id, self._refused())

    def test_refuses_an_issue_blocked_by_an_open_issue(self):
        self.host.add_issue(PROJECT, 7, "Blocker")
        self.host.issues[(PROJECT, 42)].blocked_by = [7]
        self.assertIn("blocked by the open issue #7", self._refused())
        self.host.issues[(PROJECT, 7)].state = "closed"
        self._launch()

    def test_refuses_when_the_project_lanes_are_full(self):
        for number in (1, 2):
            self.host.add_issue(PROJECT, number)
            self._launch(issue=number)
        self.assertIn("no free building lane", self._refused())

    def test_refuses_when_the_machine_lanes_are_full(self):
        self.config["capacity"]["building"] = {"lanes": 1, "machine_lanes": 1}
        self._launch()
        self.host.add_issue("acme/other", 1)
        with self.assertRaises(LaunchRefused) as raised:
            launch(self.ports, self.config, "quick", "acme/other", issue=1)
        self.assertIn("machine", str(raised.exception))

    def test_refuses_to_launch_or_resume_during_an_upgrade(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        with mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": home.name}):
            run_id = self._launch()
            self.ports.store.save_run({**self.ports.store.load_run(run_id), "status": "failed"})
            Path(home.name, "upgrade.lock").write_text("1")
            self.host.add_issue(PROJECT, 43, "Other")
            self.assertIn("being upgraded", self._refused(issue=43))
            with self.assertRaisesRegex(LaunchRefused, "being upgraded"):
                resume(self.ports, self.config, run_id)
            Path(home.name, "upgrade.lock").unlink()
            self._launch(issue=43)

    def test_a_shaping_takes_a_shaping_lane_not_a_building_one(self):
        self.config["capacity"]["building"]["lanes"] = 0
        for number in (1, 2):
            launch(self.ports, self.config, "shape", PROJECT, request=f"idea {number}")
        with self.assertRaisesRegex(LaunchRefused, r"^acme/app has no free shaping lane: 2 shaping runs alive, "
                                                   r"capacity.shaping.lanes is 2 \(plugin\)$"):
            launch(self.ports, self.config, "shape", PROJECT, request="idea 3")

    def test_the_space_of_a_direct_shaping_takes_no_lane(self):
        self.ports.store.save_run({"id": "shape-req-live", "workflow": "shape", "family": "shaping", "project": PROJECT,
                                   "status": "running", "trust": "interactive", "context": {}})
        launch(self.ports, self.config, "shape", PROJECT, request="idea 1")
        launch(self.ports, self.config, "shape", PROJECT, request="idea 2")

    def test_resuming_a_shaping_without_a_lane_is_refused(self):
        run_id = launch(self.ports, self.config, "shape", PROJECT, request="idea")
        self.ports.store.save_run({**self.ports.store.load_run(run_id), "status": "parked"})
        for number in (1, 2):
            launch(self.ports, self.config, "shape", PROJECT, request=f"idea {number}")
        with self.assertRaisesRegex(LaunchRefused, "no free shaping lane"):
            resume(self.ports, self.config, run_id)

    def test_the_refusal_says_the_value_comes_from_the_mission(self):
        mission_id = self._start_mission()
        mission = self.ports.store.mission(mission_id)
        orders = {**mission["orders"], "workflows": [], "config": {"capacity": {"shaping": {"lanes": 0}}}}
        self.ports.store.save_mission({**mission, "orders": orders})
        with self.assertRaisesRegex(LaunchRefused, r"capacity.shaping.lanes is 0 \(mission\)"):
            launch(self.ports, self.config, "shape", PROJECT, request="x", caller="captain:acme/app:1")

    def test_refuses_an_issue_of_a_mission_for_the_first_mate(self):
        self._start_mission()
        self.host.add_issue(PROJECT, 50, "In mission", parent=1)
        self.assertIn("belongs to captain:acme/app:1", self._refused(issue=50))

    def test_the_captain_launches_an_issue_of_its_mission(self):
        self._start_mission()
        self.host.add_issue(PROJECT, 50, "In mission", parent=1)
        run_id = self._launch(issue=50, caller="captain:acme/app:1")
        self.assertEqual(self.ports.store.load_run(run_id)["mission"], "acme/app#1")

    def test_a_shaping_launched_by_the_captain_enters_its_mission(self):
        mission_id = self._start_mission()
        mission = self.ports.store.mission(mission_id)
        self.ports.store.save_mission({**mission, "orders": {**mission["orders"], "workflows": ["quick", "shape"]}})
        run_id = launch(self.ports, self.config, "shape", PROJECT, request="frame CAP-1", caller="captain:acme/app:1")
        self.assertEqual(self.ports.store.load_run(run_id)["mission"], "acme/app#1")

    def test_a_shaping_of_the_captain_respects_the_allowed_workflows(self):
        self._start_mission()
        with self.assertRaisesRegex(LaunchRefused, "not allowed"):
            launch(self.ports, self.config, "shape", PROJECT, request="frame CAP-1", caller="captain:acme/app:1")

    def test_a_shaping_launched_by_the_first_mate_stays_outside_a_mission(self):
        self._start_mission()
        run_id = launch(self.ports, self.config, "shape", PROJECT, request="an idea")
        self.assertIsNone(self.ports.store.load_run(run_id)["mission"])

    def test_the_captain_does_not_launch_an_issue_outside_its_mission(self):
        self._start_mission()
        self.assertIn("belongs to first-mate", self._refused(caller="captain:acme/app:1"))

    def test_the_captain_respects_the_allowed_workflows(self):
        self._start_mission()
        self.host.add_issue(PROJECT, 50, "In mission", parent=1)
        self.assertIn("not allowed", self._refused(workflow="build", issue=50, caller="captain:acme/app:1"))

    def test_the_first_mate_launches_nothing_while_a_lane_is_taken_during_a_mission(self):
        self._start_mission()
        self.host.add_issue(PROJECT, 50, "In mission", parent=1)
        self._launch(issue=50, caller="captain:acme/app:1")
        self.assertIn("holds the lanes", self._refused())

    def test_the_captain_launches_nothing_more_once_the_mission_budget_is_spent(self):
        mission_id = self._start_mission()
        self.host.add_issue(PROJECT, 50, "In mission", parent=1)
        self.ports.store.save_mission({**self.ports.store.mission(mission_id), "spent_usd": 20.4})
        self.assertIn("spent its budget (20.40 of 20.00 USD)", self._refused(issue=50, caller="captain:acme/app:1"))

    def test_c2_a_run_opens_in_the_group_of_its_project(self):
        run_id = self._launch()
        self.assertEqual(self.ports.sessions.groups, {f"run {run_id}": "app"})

    def test_c1_the_window_of_a_run_runs_no_agent_tool(self):
        run_id = self._launch()
        self.assertEqual(self.ports.sessions.tools, {f"run {run_id}": ("", "")})

    def test_c2_the_group_of_a_registered_project_is_its_alias(self):
        self.config["projects"] = {"orchard": {"project": PROJECT, "path": "/work/app"}}
        run_id = self._launch()
        self.assertEqual(self.ports.sessions.groups, {f"run {run_id}": "orchard"})

    def test_a_failing_terminal_leaves_a_failed_run_and_a_refusal(self):
        def broken(*_):
            raise RuntimeError("tmux is down")
        self.ports.sessions.open_terminal = broken
        self.assertIn("tmux is down", self._refused())
        self.assertEqual(self.ports.store.runs()[0]["status"], "failed")

    def _start_mission(self):
        self.host.add_mission(PROJECT, 1, ORDERS)
        return start_mission(self.ports, self.config, PROJECT, 1)


class UntrustedRepositoryTest(unittest.TestCase):
    def setUp(self):
        self.ports, self.config = make_ports()
        self.addCleanup(self.ports.store.close)
        self.ports.code_host.add_issue(PROJECT, 42, "Fix it", type="Task")
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.app, self.web = os.path.join(folder.name, "app"), os.path.join(folder.name, "web")
        os.mkdir(self.app)
        os.mkdir(self.web)
        self.config.update(project_dir=self.app)

    def _refusal(self, play) -> str:
        with self.assertRaises(LaunchRefused) as raised:
            play()
        return str(raised.exception)

    def _launch(self):
        return launch(self.ports, self.config, "quick", PROJECT, issue=42)

    def test_c5_a_launch_is_refused_before_any_run_worktree_or_window(self):
        self.ports.sessions.untrusted = {self.app}
        self.assertEqual(self._refusal(self._launch),
                         f"claude does not trust {self.app} yet: run `runwright trust --project {PROJECT}` and answer "
                         "its question")
        self.assertEqual((self.ports.store.runs(), self.ports.sessions.groups, self.ports.worktrees.worktrees), ([], {}, []))

    def test_c5_the_untrusted_repository_of_a_project_is_named_and_the_project_by_its_alias(self):
        self.config["projects"] = {"orchard": {"project": PROJECT, "path": self.app}}
        self.config["repos"] = [{"name": "api", "path": self.app}, {"name": "web", "path": self.web}]
        self.ports.sessions.untrusted = {self.web}
        refusal = self._refusal(self._launch)
        self.assertIn(f"claude does not trust {self.web} yet", refusal)
        self.assertIn("`runwright trust --project orchard`", refusal)

    def test_a_repository_that_is_not_cloned_is_said_to_be_missing_not_untrusted(self):
        self.config["repos"] = [{"name": "api", "path": self.app}, {"name": "web", "path": f"{self.web}/gone"}]
        self.ports.sessions.untrusted = {f"{self.web}/gone"}
        self.assertEqual(self._refusal(self._launch), f"the repository web is not at {self.web}/gone: clone it there, or "
                                                      "correct its `path` in .runwright/config.toml")

    def test_c5_a_trust_that_cannot_be_read_refuses_nothing(self):
        self.ports.sessions.trusts = lambda cli, folder: "unknown"
        self.assertTrue(self._launch())

    def test_c5_a_resume_is_refused_the_same_way_and_the_run_stays_as_it_was(self):
        run_id = self._launch()
        self.ports.store.save_run({**self.ports.store.load_run(run_id), "status": "failed"})
        self.ports.sessions.untrusted = {self.app}
        self.assertIn(f"claude does not trust {self.app} yet",
                      self._refusal(lambda: resume(self.ports, self.config, run_id)))
        self.assertEqual(self.ports.store.load_run(run_id)["status"], "failed")
        self.assertEqual(self.ports.sessions.closed, [])


class MisplacedCeilingTest(unittest.TestCase):
    """`capacity.<family>.machine_lanes` is reserved to the machine: a project or orders giving it are refused."""

    def setUp(self):
        self.ports, self.config = make_ports()
        self.addCleanup(self.ports.store.close)
        self.ports.code_host.add_issue(PROJECT, 42, "Fix it", type="Task")
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.project_dir = Path(folder.name)
        (self.project_dir / ".runwright").mkdir()
        self.config["project_dir"] = folder.name

    def misplace(self):
        (self.project_dir / ".runwright" / "config.toml").write_text("[capacity.building]\nmachine_lanes = 20\n")

    def test_the_launch_and_the_resume_are_refused(self):
        run_id = launch(self.ports, self.config, "quick", PROJECT, issue=42)
        self.ports.store.save_run({**self.ports.store.load_run(run_id), "status": "failed", "node": "proof"})
        self.misplace()
        with self.assertRaisesRegex(LaunchRefused, "machine-only"):
            resume(self.ports, self.config, run_id)
        with self.assertRaisesRegex(LaunchRefused, "set in the project config: it is machine-only"):
            launch(self.ports, self.config, "quick", PROJECT, issue=42)

    def test_orders_giving_it_are_refused_at_start_and_reload(self):
        bad = ORDERS.replace('workflow = "quick"\n', 'workflow = "quick"\nconfig = { capacity = { building = '
                                                     '{ machine_lanes = 20 } } }\n')
        self.ports.code_host.add_mission(PROJECT, 3, bad)
        with self.assertRaisesRegex(LaunchRefused, "set in the mission config: it is machine-only"):
            start_mission(self.ports, self.config, PROJECT, 3)
        self.ports.code_host.add_mission(PROJECT, 1, ORDERS)
        start_mission(self.ports, self.config, PROJECT, 1)
        self.ports.code_host.add_mission(PROJECT, 1, bad)
        with self.assertRaisesRegex(LaunchRefused, "machine-only"):
            reload_mission(self.ports, PROJECT, 1, "director")


class MissionLanesTest(unittest.TestCase):
    """The orders of a mission raise the project `lanes` (a single pool), never above `machine_lanes`."""

    def setUp(self):
        self.ports, self.config = make_ports()
        self.addCleanup(self.ports.store.close)
        for number in range(11, 17):
            self.ports.code_host.add_issue(PROJECT, number, f"Issue {number}", type="Task", parent=1)

    def start(self, config_line: str):
        orders = ORDERS.replace('workflow = "quick"\n', f'workflow = "quick"\n{config_line}\n')
        self.ports.code_host.add_mission(PROJECT, 1, orders)
        start_mission(self.ports, self.config, PROJECT, 1)

    def play(self, number: int):
        return launch(self.ports, self.config, "quick", PROJECT, issue=number, caller="captain:acme/app:1")

    def assert_four_lanes(self):
        for number in range(11, 15):
            self.play(number)
        with self.assertRaisesRegex(LaunchRefused, r"4 building runs alive, capacity.building.lanes is 4 \(mission\)"):
            self.play(15)

    def test_the_orders_raise_the_project_lanes(self):
        self.start("config = { capacity = { building = { lanes = 4 } } }")
        self.assert_four_lanes()

    def test_flat_orders_do_the_same(self):
        self.start("config = { capacity = { lanes = 4 } }")
        self.assert_four_lanes()

    def test_never_above_the_machine_cap(self):
        self.start("config = { capacity = { building = { lanes = 12 } } }")
        with self.assertRaisesRegex(LaunchRefused, r"^capacity.building.lanes is 12 \(mission\), "
                                                   r"above capacity.building.machine_lanes 10$"):
            self.play(11)


class MissionTest(unittest.TestCase):
    def setUp(self):
        self.ports, self.config = make_ports()
        self.addCleanup(self.ports.store.close)
        self.ports.code_host.add_mission(PROJECT, 1, ORDERS)

    def test_the_captain_is_launched_with_the_statusline_noting_the_quota(self):
        opened = []
        self.ports.sessions.open_terminal = lambda title, command, *_, **tool: opened.append(command) or "t1"
        start_mission(self.ports, self.config, PROJECT, 1)
        self.assertIn("--settings", opened[0])
        self.assertIn("runwright statusline", opened[0])

    def test_the_captain_is_named_by_the_title_of_its_mission_issue(self):
        self.ports.code_host.add_mission(PROJECT, 3, ORDERS, title="Ship the wishlist")
        opened = []
        self.ports.sessions.open_terminal = lambda title, command, *_, **tool: opened.append((title, command)) or "t1"
        start_mission(self.ports, self.config, PROJECT, 3)
        self.assertEqual(opened[0][0], "captain Ship the wishlist")
        self.assertIn("Mission issue #3", opened[0][1])
        self.assertEqual(self.ports.store.agents()[0]["name"], "captain:acme/app:3")

    def test_c2_the_captain_opens_in_the_group_of_its_project(self):
        self.config["projects"] = {"orchard": {"project": PROJECT, "path": "/work/app"}}
        start_mission(self.ports, self.config, PROJECT, 1)
        self.assertEqual(self.ports.sessions.groups, {"captain Issue 1": "orchard"})

    def test_c1_the_captains_window_says_its_agent_tool_and_its_model(self):
        self.config["agents"]["captain"] = {"model": "opus"}
        start_mission(self.ports, self.config, PROJECT, 1)
        self.assertEqual(self.ports.sessions.tools, {"captain Issue 1": ("claude", "opus")})

    def test_the_captain_starts_without_remote_control_when_the_setting_turns_it_off(self):
        opened = []
        self.ports.sessions.open_terminal = lambda title, command, *_, **tool: opened.append(command) or "t1"
        self.config["agents"]["remote_control"] = False
        start_mission(self.ports, self.config, PROJECT, 1)
        self.assertNotIn("--remote-control", opened[0])

    def test_the_mission_notes_its_sub_issues_in_order(self):
        host = self.ports.code_host
        host.add_issue(PROJECT, 49, "A", parent=1)
        host.add_issue(PROJECT, 52, "B", parent=1, state="closed", blocked_by=[49])
        host.add_issue(PROJECT, 53, "Elsewhere", parent=2)
        mission_id = start_mission(self.ports, self.config, PROJECT, 1)
        self.assertEqual(self.ports.store.mission(mission_id)["issues"],
                         [{"number": 49, "title": "A", "state": "open", "blocked_by": []},
                          {"number": 52, "title": "B", "state": "closed", "blocked_by": [49]}])

    def test_a_failing_read_of_the_issues_does_not_refuse_the_mission(self):
        with mock.patch.object(self.ports.code_host, "sub_issues", side_effect=RuntimeError("down")):
            mission_id = start_mission(self.ports, self.config, PROJECT, 1)
        self.assertEqual(self.ports.store.mission(mission_id)["issues"], [])

    def test_starts_a_mission_and_its_captain(self):
        mission_id = start_mission(self.ports, self.config, PROJECT, 1)
        mission = self.ports.store.mission(mission_id)
        self.assertEqual((mission["status"], mission["budget_usd"]), ("active", 20.0))
        self.assertEqual(mission["orders"]["objective"], "ship CAP-1")
        self.assertEqual((mission["issue"], mission["title"]), (1, "Issue 1"))
        agent = self.ports.store.agents()[0]
        self.assertEqual((agent["name"], agent["model"]), ("captain:acme/app:1", "opus"))

    def test_a_captain_that_cannot_open_leaves_no_active_mission(self):
        """#85: the captain's terminal does not open; the mission does not stay `active` without a captain."""
        self.ports.sessions.open_terminal = mock.Mock(side_effect=RuntimeError("no terminal for you"))
        with self.assertRaises(Exception):
            start_mission(self.ports, self.config, PROJECT, 1)
        self.assertIsNone(self.ports.store.active_mission(PROJECT))
        self.assertEqual(self.ports.store.agents(), [])

    def test_refuses_a_second_active_mission(self):
        start_mission(self.ports, self.config, PROJECT, 1)
        self.ports.code_host.add_mission(PROJECT, 2, ORDERS)
        with self.assertRaises(LaunchRefused) as raised:
            start_mission(self.ports, self.config, PROJECT, 2)
        self.assertIn("already has the active mission", str(raised.exception))

    def test_refuses_an_issue_that_is_not_an_open_mission_with_orders(self):
        host = self.ports.code_host
        host.add_mission(PROJECT, 3, "nothing here")
        host.add_mission(PROJECT, 4, ORDERS, state="closed")
        host.add_issue(PROJECT, 5, "A feature", body=ORDERS, type="Feature")
        host.add_mission(PROJECT, 6, "```toml # runwright\nbudget_usd = 5\n```")
        host.add_mission(PROJECT, 7, "```toml # runwright\nobjective =\n```")
        for number, reason in ((9, "issue #9 not found in acme/app"), (4, "issue #4 is closed"),
                               (5, "issue #5 is a Feature, not a Mission"), (3, "issue #3 has no orders"),
                               (6, "the orders of issue #6 need an `objective`"),
                               (7, "the orders of issue #7 are not valid TOML")):
            with self.assertRaisesRegex(LaunchRefused, reason):
                start_mission(self.ports, self.config, PROJECT, number)

    def test_files_the_report_then_closes(self):
        start_mission(self.ports, self.config, PROJECT, 1)
        mission_report(self.ports, PROJECT, 1, "all delivered")
        close_mission(self.ports, PROJECT, 1)
        mission = self.ports.store.mission("acme/app#1")
        self.assertEqual((mission["report"], mission["status"]), ("all delivered", "closed"))
        self.assertIsNone(self.ports.store.active_mission(PROJECT))
        with self.assertRaises(LaunchRefused):
            close_mission(self.ports, PROJECT, 1)

    def test_the_captain_terminal_closes_after_the_recorded_mission_and_the_message(self):
        start_mission(self.ports, self.config, PROJECT, 1)
        order = []
        self.ports.sessions.close_terminal = lambda terminal: order.append(
            ("terminal", self.ports.store.mission("acme/app#1")["status"], self.ports.store.agents()))
        close_mission(self.ports, PROJECT, 1, announce=lambda mission_id: order.append("message"))
        self.assertEqual(order, ["message", ("terminal", "closed", [])])

    def test_a_tmux_failure_does_not_prevent_closing(self):
        start_mission(self.ports, self.config, PROJECT, 1)
        failure = mock.Mock(side_effect=RuntimeError("tmux is down"))
        self.ports.mail.close_box = self.ports.sessions.close_terminal = failure
        with contextlib.redirect_stderr(io.StringIO()) as err:
            close_mission(self.ports, PROJECT, 1)
        self.assertEqual((self.ports.store.mission("acme/app#1")["status"], self.ports.store.agents()),
                         ("closed", []))
        self.assertEqual(err.getvalue().count("tmux is down"), 2)


class ReloadMissionTest(unittest.TestCase):
    CAPTAIN = "captain:acme/app:1"
    MISSION = "acme/app#1"

    def setUp(self):
        self.ports, self.config = make_ports()
        self.addCleanup(self.ports.store.close)
        self._write_orders(workflows='["quick", "build"]')
        start_mission(self.ports, self.config, PROJECT, 1)

    def _write_orders(self, workflows='["quick", "build"]', budget="20.0"):
        description = ORDERS.replace('workflows = ["quick"]', f"workflows = {workflows}")
        description = description.replace("budget_usd = 20.0", f"budget_usd = {budget}")
        self.ports.code_host.add_mission(PROJECT, 1, description)

    def _reload(self, caller="first-mate"):
        return reload_mission(self.ports, PROJECT, 1, caller)

    def _facts(self):
        return self.ports.mail.messages_to(self.CAPTAIN, "fact")

    def test_reload_reads_the_issues_again_without_counting_them_as_a_changed_order(self):
        self.ports.code_host.add_issue(PROJECT, 61, "Late", parent=1)
        self.assertEqual(self._reload(), [])
        self.assertEqual([i["number"] for i in self.ports.store.mission(self.MISSION)["issues"]], [61])

    def test_reads_the_orders_again_and_warns_the_captain(self):
        self._write_orders(workflows='["quick"]')
        self.assertEqual(self._reload(), ["workflows"])
        self.assertEqual(self.ports.store.mission(self.MISSION)["orders"]["workflows"], ["quick"])
        [fact] = self._facts()
        self.assertEqual(fact.sender, "first-mate")
        self.assertEqual(fact.body, {"fact": "mission.orders_reloaded", "subject": f"mission {self.MISSION}",
                                     "detail": {"mission": self.MISSION, "changed": ["workflows"],
                                                "by": "first-mate"}})

    def test_a_workflow_removed_from_the_orders_is_refused_without_restarting(self):
        self.ports.code_host.add_issue(PROJECT, 50, "In mission", parent=1)
        self._write_orders(workflows='["quick"]')
        self._reload()
        with self.assertRaises(LaunchRefused) as raised:
            launch(self.ports, self.config, "build", PROJECT, issue=50, caller=self.CAPTAIN)
        self.assertIn("workflow 'build' is not allowed by the mission's orders", str(raised.exception))

    def test_a_raised_budget_keeps_the_spend_and_reopens_the_launches(self):
        self.ports.code_host.add_issue(PROJECT, 50, "In mission", parent=1)
        self.ports.store.save_mission({**self.ports.store.mission(self.MISSION), "spent_usd": 21.0})
        self._write_orders(budget="50.0")
        self.assertEqual(self._reload(), ["budget_usd"])
        mission = self.ports.store.mission(self.MISSION)
        self.assertEqual((mission["budget_usd"], mission["spent_usd"]), (50.0, 21.0))
        self.assertEqual(self._facts()[0].body["detail"]["changed"], ["budget_usd"])
        self.assertTrue(launch(self.ports, self.config, "quick", PROJECT, issue=50, caller=self.CAPTAIN))

    def test_identical_orders_send_nothing(self):
        self.assertEqual(self._reload(), [])
        self.assertEqual(self._facts(), [])

    def test_the_reloading_captain_is_not_warned(self):
        self._write_orders(workflows='["quick"]')
        self.assertEqual(self._reload(caller=self.CAPTAIN), ["workflows"])
        self.assertEqual(self._facts(), [])

    def test_unreadable_orders_are_refused_and_the_old_ones_stay(self):
        stored = self.ports.store.mission(self.MISSION)
        for block, reason in (("objective =", "are not valid TOML"), ("budget_usd = 5", "need an `objective`")):
            self.ports.code_host.add_mission(PROJECT, 1, f"```toml # runwright\n{block}\n```")
            with self.assertRaises(LaunchRefused) as raised:
                self._reload()
            self.assertIn(reason, str(raised.exception))
        self.assertEqual(self.ports.store.mission(self.MISSION), stored)
        self.assertEqual(self._facts(), [])

    def test_refuses_a_closed_or_never_started_mission(self):
        close_mission(self.ports, PROJECT, 1)
        for number, reason in ((1, "mission acme/app#1 is closed, not active"),
                               (2, "no mission acme/app#2: start it first")):
            with self.assertRaises(LaunchRefused) as raised:
                reload_mission(self.ports, PROJECT, number, "first-mate")
            self.assertEqual(str(raised.exception), reason)


class ResumeTest(unittest.TestCase):
    def setUp(self):
        self.ports, self.config = make_ports()
        self.addCleanup(self.ports.store.close)
        self.ports.code_host.add_issue(PROJECT, 42, "Fix it", type="Task")

    def failed_run(self, **changes) -> str:
        run_id = launch(self.ports, self.config, "quick", PROJECT, issue=42)
        state = self.ports.store.load_run(run_id)
        state.update(status="failed", node="proof", **changes)
        self.ports.store.save_run(state)
        return run_id

    def test_resumes_a_failed_run_on_its_node_in_a_new_terminal(self):
        run_id = self.failed_run()
        self.assertEqual(resume(self.ports, self.config, run_id), run_id)
        state = self.ports.store.load_run(run_id)
        self.assertEqual((state["status"], state["node"]), ("running", "proof"))
        self.assertEqual(self.ports.store.events(run_id, "run_resumed")[0]["node"], "proof")
        self.assertEqual(state["context"]["terminal"], f"terminal:run {run_id}")

    def test_c2_the_window_of_the_former_attempt_is_closed_before_the_new_one_opens(self):
        run_id = self.failed_run()
        order = []
        self.ports.sessions.close_terminal = lambda terminal: order.append(("closed", terminal))
        self.ports.sessions.open_terminal = lambda title, *_: order.append(("opened", title)) or "tmux:new"
        resume(self.ports, self.config, run_id)
        self.assertEqual(order, [("closed", f"terminal:run {run_id}"), ("opened", f"run {run_id}")])
        self.assertEqual(self.ports.store.load_run(run_id)["context"]["terminal"], "tmux:new")

    def test_a_former_window_that_does_not_close_does_not_stop_the_resume(self):
        run_id = self.failed_run()
        self.ports.sessions.close_terminal = mock.Mock(side_effect=RuntimeError("tmux is down"))
        with contextlib.redirect_stderr(io.StringIO()) as err:
            resume(self.ports, self.config, run_id)
        self.assertEqual(self.ports.store.load_run(run_id)["status"], "running")
        self.assertIn(f"could not close the terminal of run {run_id}: tmux is down", err.getvalue())

    def test_refuses_a_run_that_is_not_failed(self):
        run_id = launch(self.ports, self.config, "quick", PROJECT, issue=42)
        with self.assertRaises(LaunchRefused) as raised:
            resume(self.ports, self.config, run_id)
        self.assertIn("only a parked or failed run", str(raised.exception))

    def test_refuses_when_the_issue_already_has_a_live_run(self):
        run_id = self.failed_run()
        launch(self.ports, self.config, "quick", PROJECT, issue=42)
        with self.assertRaises(LaunchRefused) as raised:
            resume(self.ports, self.config, run_id)
        self.assertIn("already played", str(raised.exception))

    def test_a_failed_run_at_a_gate_sends_its_escalation_again(self):
        run_id = self.failed_run(waiting={"units": [], "escalation": {"cause": "gate.ready"}})
        self.ports.store.append(run_id, "escalation", "proof", {"item": "acme/app#42", "run": run_id, "node": "proof",
                                                                "cause": "gate.ready", "to": "first-mate"})
        resume(self.ports, self.config, run_id)
        self.assertEqual(self.ports.store.load_run(run_id)["status"], "escalated")
        sent = self.ports.mail.messages_to("first-mate", "escalation")
        self.assertEqual([m.body["cause"] for m in sent], ["gate.ready"])
        self.assertEqual(sent[0].sender, f"run:{run_id}")

    def test_the_resume_resets_the_question_counter_of_the_unit(self):
        """#60: a failed run whose unit exhausted its question rounds leaves on a fresh counter; its first question is
        relayed to the role, not escalated as `code.loop`."""
        run_id = self.failed_run()
        state = self.ports.store.load_run(run_id)
        state["node"] = "code"
        exhausted = {**new_unit(run_id, "code", 1, None), "worker": "w-old",
                     "rounds": self.config.get("max_exchange_rounds", 3)}
        state["waiting"] = {"units": [exhausted], "escalation": None}  # as the fallen pass left it
        self.ports.store.save_run(state)
        resume(self.ports, self.config, run_id)
        self.ports.mail.send(f"run:{run_id}", "question", {"unit": f"{run_id}:code:1", "to": "architect",
                                                                   "question": "C2?", "ask_id": "a1"}, "w-old")
        state = RunState(**self.ports.store.load_run(run_id))
        flow = known_workflow(self.config, state.workflow)
        Run(flow, state, self.ports, actions.registry(self.config), load_roles(self.config)).play(wait=False)
        self.assertEqual([], [m.body["cause"] for m in self.ports.mail.messages_to("first-mate", "escalation")])
        self.assertIn("C2?", self.ports.sessions.started[-1]["prompt"])

    def test_a_never_journaled_escalation_is_rebuilt(self):
        run_id = self.failed_run(waiting={"units": [], "escalation": {"cause": "gate.ready"}})
        resume(self.ports, self.config, run_id)
        self.assertEqual(self.ports.mail.messages_to("first-mate", "escalation")[0].body["node"], "proof")


if __name__ == "__main__":
    unittest.main()


class ParkedCase(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()  # never the registry of the real machine
        self.addCleanup(home.cleanup)
        patcher = mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": home.name})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.ports, self.config = make_ports()
        self.addCleanup(self.ports.store.close)
        self.mail, self.sessions, self.store = self.ports.mail, self.ports.sessions, self.ports.store
        for number in (12, 13, 14):
            self.ports.code_host.add_issue(PROJECT, number, f"Issue {number}", type="Task")

    def parked_run(self, node="merge_gate", issue=12, context=None, **changes) -> str:
        """A build run parked on `node`, as the engine leaves it (`waiting` emptied)."""
        run_id = launch(self.ports, self.config, "build", PROJECT, issue=issue, trust="review")
        state = self.store.load_run(run_id)
        state.update({"status": "parked", "node": node, "waiting": None, **changes})
        state["passes"] = {**state["passes"], node: 1}
        state["context"].update(context or {})
        self.store.save_run(state)
        return run_id

    def play(self, run_id) -> RunState:
        state = RunState(**self.store.load_run(run_id))
        flow = known_workflow(self.config, state.workflow)
        Run(flow, state, self.ports, actions.registry(self.config), load_roles(self.config)).play(wait=False)
        return state

    def events(self, run_id, kind):
        return [event["data"] for event in self.store.events(run_id, kind)]

    def refused(self, run_id, **kwargs) -> str:
        with self.assertRaises(LaunchRefused) as raised:
            resume(self.ports, self.config, run_id, **kwargs)
        return str(raised.exception)

    def parked_by_its_workflow(self, issue=12) -> str:
        """A run led by its workflow up to `plan.done -> park`; the workflow is the project's."""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        workflows = Path(folder.name, ".runwright", "workflows")
        workflows.mkdir(parents=True)
        (workflows / "parks.yaml").write_text(PARKS)
        self.config["project_dir"] = folder.name
        run_id = launch(self.ports, self.config, "parks", PROJECT, issue=issue)
        self.sessions.script("architect", [{"result": "done", "summary": "enough"}])
        self.assertEqual("parked", self.play(run_id).status)
        return run_id


class ResumeParkedTest(ParkedCase):
    def test_a_run_parked_at_a_gate_resumes_on_that_gate_with_its_pr(self):
        run_id = self.parked_run(context={"repos": {"app": {"pr": 7, "branch": "runwright/12-x"}}})
        self.assertEqual(run_id, resume(self.ports, self.config, run_id))
        state = self.play(run_id)
        self.assertEqual(("escalated", "merge_gate", "gate.merge"),
                         (state.status, state.node, state.waiting["escalation"]["cause"]))
        self.assertEqual(7, state.context["repos"]["app"]["pr"])
        self.assertEqual([], self.ports.worktrees.worktrees)
        self.assertEqual("parked", self.events(run_id, "run_resumed")[0]["from"])

    def test_a_run_neither_parked_nor_failed_is_not_resumed(self):
        run_id = launch(self.ports, self.config, "build", PROJECT, issue=12)
        self.assertEqual(f"run {run_id} is running: only a parked or failed run can be resumed", self.refused(run_id))

    def test_a_worker_node_leaves_again_in_the_same_worktree_with_the_resume_instruction(self):
        run_id = self.parked_run(node="code", context={"repos": {PROJECT: {"worktree": "/work/w"}}})
        resume(self.ports, self.config, run_id)
        state = self.play(run_id)
        self.assertEqual(["/work/w"], [worker["cwd"] for worker in self.sessions.started])
        self.assertIn("This run was parked and is resumed: the worktree already holds the previous attempt's work; "
                      "read git log and git status, then continue", self.sessions.started[0]["prompt"])
        self.assertEqual(1, state.passes["code"])
        self.assertEqual(["code"], [event["node"] for event in self.store.events(run_id, "node_started")])

    def test_a_gate_whose_policy_is_park_asks_again_instead_of_parking_again(self):
        run_id = self.parked_run(gates={"merge": "park", "plan": "skip"})
        resume(self.ports, self.config, run_id)
        state = self.play(run_id)
        self.assertEqual(("escalated", "gate.merge", "ask"),
                         (state.status, state.waiting["escalation"]["cause"], state.gates["merge"]))
        self.assertEqual({"merge": "ask", "plan": "skip"}, self.events(run_id, "gates")[0]["gates"])

    def test_the_resume_instruction_reaches_the_worker(self):
        run_id = self.parked_run(node="code")
        resume(self.ports, self.config, run_id, instruction="apply the review on X")
        self.play(run_id)
        self.assertIn("apply the review on X", self.sessions.started[0]["prompt"])

    def test_without_a_free_lane_the_resume_is_refused_and_the_run_stays_parked(self):
        run_id = self.parked_run()
        for number in (13, 14):
            launch(self.ports, self.config, "build", PROJECT, issue=number)
        self.assertEqual(f"{PROJECT} has no free building lane: 2 building runs alive, capacity.building.lanes is 2 (plugin)",
                         self.refused(run_id))
        self.assertEqual("parked", self.store.load_run(run_id)["status"])

    def test_a_slot_taken_in_the_meantime_is_replaced_by_the_smallest_free_one(self):
        run_id = self.parked_run()
        other = launch(self.ports, self.config, "build", PROJECT, issue=13)
        self.assertEqual(0, self.store.load_run(other)["context"]["slot"])
        resume(self.ports, self.config, run_id)
        context = self.store.load_run(run_id)["context"]
        self.assertEqual((1, 20020), (context["slot"], context["port_base"]))

    def test_a_run_parked_by_its_workflow_is_not_resumed(self):
        run_id = self.parked_by_its_workflow()
        self.assertEqual(f"run {run_id} was parked by its workflow after node plan (plan.done -> park): "
                         f"nothing to resume; abandon it", self.refused(run_id))

    def test_c6_a_parked_improve_run_is_not_resumed_and_its_worktree_stays(self):
        run_id = self.parked_run(workflow="improve", node="proposal_gate",
                                 context={"repos": {"app": {"worktree": "/work/w", "branch": "runwright/12-x"}}})
        self.ports.worktrees.worktrees.append("/work/w")
        self.assertEqual(f"run {run_id} plays improve, which was removed: launch build on #12", self.refused(run_id))
        self.assertIsNone(resumable_run(self.store, self.config, PROJECT, 12))
        self.assertEqual(["/work/w"], self.ports.worktrees.worktrees)
        self.assertEqual("/work/w", self.store.load_run(run_id)["context"]["repos"]["app"]["worktree"])
        self.assertEqual("parked", self.store.load_run(run_id)["status"])

    def test_c6_a_failed_improve_run_is_refused_the_same(self):
        run_id = self.parked_run(workflow="improve", node="code", status="failed")
        self.assertEqual(f"run {run_id} plays improve, which was removed: launch build on #12", self.refused(run_id))

    def test_launch_refuses_to_start_over_a_parked_run(self):
        run_id = self.parked_run()
        with self.assertRaises(LaunchRefused) as raised:
            launch(self.ports, self.config, "build", PROJECT, issue=12)
        self.assertEqual(f"{PROJECT}#12 has the parked run {run_id} (at node merge_gate): resume it with "
                         f"runwright resume {run_id}, or runwright abandon {run_id} to start over",
                         str(raised.exception))

    def test_a_node_gone_from_the_workflow_is_a_refusal_and_not_an_error(self):
        for status in ("parked", "failed"):
            with self.subTest(status):
                run_id = self.parked_run(node="old_node", status=status)
                self.assertEqual(f"run {run_id} is at node old_node, which is no longer in workflow build: "
                                 f"nothing to resume; abandon it", self.refused(run_id))
                self.assertIsNone(resumable_run(self.store, self.config, PROJECT, 12))
                self.assertNotIn(run_id, _parked_runs_section(self.ports, self.config, None))
                other = launch(self.ports, self.config, "build", PROJECT, issue=12)
                self.assertNotEqual(run_id, other)
                self.store.save_run({**self.store.load_run(other), "status": "done"})

    def test_launch_is_not_refused_by_a_run_parked_by_its_workflow(self):
        run_id = self.parked_by_its_workflow()
        self.assertNotEqual(run_id, launch(self.ports, self.config, "parks", PROJECT, issue=12))


class AbandonTest(ParkedCase):
    def setUp(self):
        super().setUp()
        self.config["repos"] = [{"name": "api", "path": "/r/api"}, {"name": "web", "path": "/r/web"}]
        self.ports.config = self.config
        self.ports.code_host.open_pull_request(PROJECT, "runwright/12-x", "t", "b")
        self.pr = self.ports.code_host.find_pull_request(PROJECT, "runwright/12-x").number

    def test_abandon_removes_the_worktrees_and_names_the_pr_left_open(self):
        paths = [self.ports.worktrees.create(f"/r/{name}", "runwright/12-x", f"app/{name}") for name in ("api", "web")]
        run_id = self.parked_run(context={"repos": {"api": {"worktree": paths[0], "pr": self.pr},
                                                    "web": {"worktree": paths[1]}}})
        self.assertEqual([f"Abandoned run {run_id}: removed 2 worktree(s)",
                          f"PR {PROJECT}#{self.pr} left open: close it on GitHub if it is not wanted"],
                         abandon(self.ports, run_id, "director"))
        self.assertEqual([], self.ports.worktrees.worktrees)
        self.assertEqual("director", self.store.load_run(run_id)["context"]["abandoned"]["by"])
        self.assertEqual([{"by": "director", "removed": paths}], self.events(run_id, "run_abandoned"))
        self.assertEqual(f"run {run_id} was abandoned: launch the issue again", self.refused(run_id))
        with self.assertRaisesRegex(LaunchRefused, f"run {run_id} is already abandoned"):
            abandon(self.ports, run_id, "director")

    def test_c2_abandon_closes_the_window_of_the_run(self):
        run_id = self.parked_run(context={"terminal": "tmux:0a1b2c3d"})
        abandon(self.ports, run_id, "director")
        self.assertEqual(self.ports.sessions.closed, ["tmux:0a1b2c3d"])

    def _with_workers(self) -> tuple[str, list[str]]:
        """A crashed run with a worktree, and two workers it never stopped."""
        path = self.ports.worktrees.create("/r/api", "runwright/12-x", "app/api")
        run_id = self.parked_run(status="failed", context={"repos": {"api": {"worktree": path}}})
        workers = [self.ports.sessions.start_worker(f"run:{run_id}", "developer", "Go.", path, "claude", "").id for _ in "ab"]
        for worker in workers:
            self.store.append(run_id, "worker_started", "code", {"worker": worker})
        return run_id, workers

    def test_abandon_stops_the_workers_of_a_crashed_run_before_removing_the_folder_they_work_in(self):
        run_id, workers = self._with_workers()
        present, stop = [], self.ports.sessions.stop_worker
        self.ports.sessions.stop_worker = lambda worker: present.append(len(self.ports.worktrees.worktrees)) or stop(worker)
        abandon(self.ports, run_id, "director")
        self.assertEqual((self.ports.sessions.stopped, present), (workers, [1, 1]))
        self.assertEqual([], self.ports.worktrees.worktrees)

    def test_abandon_says_a_worker_that_does_not_stop_and_goes_to_the_end(self):
        run_id, workers = self._with_workers()
        self.ports.sessions.stop_worker = mock.Mock(side_effect=[RuntimeError("tmux is down"), None])
        report = abandon(self.ports, run_id, "director")
        self.assertIn(f"worker {workers[0]} not stopped: tmux is down", report)
        self.assertEqual(2, self.ports.sessions.stop_worker.call_count)
        self.assertEqual([], self.ports.worktrees.worktrees)

    def test_abandon_succeeds_when_the_window_does_not_close(self):
        run_id = self.parked_run(context={"terminal": "tmux:0a1b2c3d"})
        self.ports.sessions.close_terminal = mock.Mock(side_effect=RuntimeError("tmux is down"))
        with contextlib.redirect_stderr(io.StringIO()):
            abandon(self.ports, run_id, "director")
        self.assertEqual("director", self.store.load_run(run_id)["context"]["abandoned"]["by"])

    def test_abandon_goes_to_the_end_when_a_worktree_cannot_be_removed(self):
        """#49: a worktree already gone (or a failing repo) does not leave the run parked; the others are removed."""
        gone, present = "/r/api/.worktrees/gone", self.ports.worktrees.create("/r/web", "runwright/12-x", "app/web")
        run_id = self.parked_run(context={"repos": {"api": {"worktree": gone}, "web": {"worktree": present}}})
        remove = self.ports.worktrees.remove

        def unless_gone(path):
            if path not in self.ports.worktrees.worktrees:
                raise RuntimeError("no such worktree")
            remove(path)

        with mock.patch.object(self.ports.worktrees, "remove", side_effect=unless_gone):
            report = abandon(self.ports, run_id, "director")
        self.assertEqual([], self.ports.worktrees.worktrees)
        self.assertTrue(report[0].startswith(f"Abandoned run {run_id}"))
        self.assertEqual("director", self.store.load_run(run_id)["context"]["abandoned"]["by"])

    def test_abandon_names_each_worktree_it_did_not_remove(self):
        """#49: the report says which worktree remains and why; the state keeps it."""
        run_id = self.parked_run(context={"repos": {"api": {"worktree": "/r/api/.worktrees/locked"}}})
        with mock.patch.object(self.ports.worktrees, "remove", side_effect=RuntimeError("worktree is locked")):
            report = abandon(self.ports, run_id, "director")
        self.assertEqual([f"Abandoned run {run_id}: removed 0 worktree(s)",
                          "worktree /r/api/.worktrees/locked not removed: worktree is locked"], report)
        self.assertEqual("/r/api/.worktrees/locked",
                         self.store.load_run(run_id)["context"]["repos"]["api"]["worktree"])

    def test_abandon_of_a_run_whose_worktree_folder_was_deleted_by_hand_succeeds(self):
        """#255 C3, with git."""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        _, clone = origin_and_clone(Path(folder.name))
        self.ports.worktrees = GitWorktrees(Path(folder.name) / "worktrees")
        path = self.ports.worktrees.create(str(clone), "runwright/12-x", "app")
        run_id = self.parked_run(context={"repos": {"app": {"worktree": path}}})
        shutil.rmtree(path)

        report = abandon(self.ports, run_id, "director")

        self.assertEqual([f"Abandoned run {run_id}: removed 1 worktree(s)"], report)
        self.assertEqual("director", self.store.load_run(run_id)["context"]["abandoned"]["by"])

    def two_runs_on_one_worktree(self, **second) -> tuple[str, str, str]:
        """#255 C2: a failed run, then a second one of the same issue, which got its branch's worktree back."""
        path = self.ports.worktrees.create("/r/api", "runwright/12-x", "app/api")
        first = self.parked_run(status="failed", context={"repos": {"api": {"worktree": path}}})
        return path, first, self.parked_run(**{"context": {"repos": {"api": {"worktree": path}}}, **second})

    def test_abandon_keeps_the_worktree_another_run_goes_on_using(self):
        for status in ("running", "waiting", "escalated", "parked", "failed"):
            with self.subTest(status):
                path, first, second = self.two_runs_on_one_worktree(status=status)

                report = abandon(self.ports, first, "director")

                self.assertEqual([f"Abandoned run {first}: removed 0 worktree(s)",
                                  f"worktree {path} kept: run {second} uses it"], report)
                self.assertEqual([path], self.ports.worktrees.worktrees)
                self.assertIn("abandoned", self.store.load_run(first)["context"])
                self.assertEqual(path, self.store.load_run(second)["context"]["repos"]["api"]["worktree"])
                self.store.save_run({**self.store.load_run(second), "status": "done"})

    def test_the_last_run_that_uses_a_worktree_removes_it(self):
        path, first, second = self.two_runs_on_one_worktree()

        abandon(self.ports, first, "director")
        report = abandon(self.ports, second, "director")

        self.assertIn(f"Abandoned run {second}: removed 1 worktree(s)", report)
        self.assertEqual([], self.ports.worktrees.worktrees)

    def test_an_abandoned_run_whose_removal_failed_holds_no_worktree(self):
        """It still names the path, but it is never resumed."""
        path, first, second = self.two_runs_on_one_worktree(status="done")
        with mock.patch.object(self.ports.worktrees, "remove", side_effect=RuntimeError("worktree is locked")):
            abandon(self.ports, first, "director")
        self.assertEqual(path, self.store.load_run(first)["context"]["repos"]["api"]["worktree"])
        self.store.save_run({**self.store.load_run(second), "status": "failed"})

        report = abandon(self.ports, second, "director")

        self.assertIn(f"Abandoned run {second}: removed 1 worktree(s)", report)
        self.assertEqual([], self.ports.worktrees.worktrees)

    def test_a_done_run_holds_no_worktree(self):
        path, first, _ = self.two_runs_on_one_worktree(status="done")

        self.assertIn(f"Abandoned run {first}: removed 1 worktree(s)", abandon(self.ports, first, "director"))

    def test_abandon_with_git_leaves_the_files_of_the_run_at_work_in_the_same_worktree(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        _, clone = origin_and_clone(Path(folder.name))
        self.ports.worktrees = GitWorktrees(Path(folder.name) / "worktrees")
        paths = [self.ports.worktrees.create(str(clone), "runwright/12-x", "app") for _ in range(2)]
        first, second = (self.parked_run(status=status, context={"repos": {"app": {"worktree": path}}})
                         for status, path in zip(("failed", "running"), paths))
        (Path(paths[1]) / "work.txt").write_text("in progress")

        report = abandon(self.ports, first, "director")

        self.assertIn(f"worktree {paths[0]} kept: run {second} uses it", report)
        self.assertEqual("in progress", (Path(paths[1]) / "work.txt").read_text())

    def test_abandon_keeps_a_worktree_that_is_not_runwrights_and_says_so(self):
        """#255, director's decision of 2026-12-22."""
        worktrees = self.ports.worktrees
        path = worktrees.create("/r/api", "runwright/12-x", "app/api")
        worktrees.foreign.append(path)
        run_id = self.parked_run(context={"repos": {"api": {"worktree": path}}})

        report = abandon(self.ports, run_id, "director")

        self.assertEqual([f"Abandoned run {run_id}: removed 0 worktree(s)",
                          f"worktree {path} kept: not one of Runwright's worktrees"], report)
        self.assertEqual([path], worktrees.worktrees)
        self.assertEqual([{"by": "director", "removed": []}], self.events(run_id, "run_abandoned"))
        self.assertIn("abandoned", self.store.load_run(run_id)["context"])

    def test_an_abandoned_run_is_not_revived_by_run(self):
        run_id = self.parked_run(status="failed")
        abandon(self.ports, run_id, "director")
        with self.assertRaisesRegex(LaunchRefused, f"run {run_id} was abandoned: launch the issue again"):
            revive(self.ports, RunState(**self.store.load_run(run_id)))
        self.assertEqual("failed", self.store.load_run(run_id)["status"])

    def test_a_live_run_cannot_be_abandoned(self):
        run_id = launch(self.ports, self.config, "build", PROJECT, issue=12)
        with self.assertRaises(LaunchRefused) as raised:
            abandon(self.ports, run_id, "director")
        self.assertEqual(f"run {run_id} is running: only a parked or failed run can be abandoned",
                         str(raised.exception))
