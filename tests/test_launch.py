"""Tests du lancement et des missions : refus, création du run, ordres d'une mission."""

import contextlib
import io
import os
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest import mock

from runwright.adapters.fake_code_host import FakeCodeHost
from runwright.adapters.fake_orchestrator import FakeOrchestrator
from runwright.adapters.sqlite_store import SqliteStore
from runwright import actions
from runwright.engine import Ports, Run, RunState
from runwright.roles import load_roles
from runwright.units import new_unit
from runwright.launch import (LaunchRefused, abandon, close_mission, known_workflow, launch, mission_report, reload_mission, resume,
                              resumable_run, revive, start_mission)
from runwright.cli import _parked_runs_section

ROOT = Path(__file__).resolve().parent.parent
PROJECT = "acme/app"
# La suite ne lit jamais le `~/.runwright` de la vraie machine : à quai, tous les lancements des tests seraient refusés.
_HOME = tempfile.TemporaryDirectory(prefix="runwright-tests-")  # retiré à la fin du processus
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
    config = tomllib.loads((ROOT / "config" / "default.toml").read_text())
    config["project_dir"] = "/work/app"
    host = FakeCodeHost()
    ports = Ports(host, FakeOrchestrator(), SqliteStore(":memory:"), config)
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
        """Des instructions de la machine et du projet, dans des dossiers propres au test ; rend celui de la machine."""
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

    def test_le_lancement_note_l_empreinte_des_instructions(self):
        self._write_instructions()
        recorded = self._recorded_instructions(self._launch("build"))
        self.assertRegex(recorded["hash"], r"^[0-9a-f]{64}$")
        names = [file["path"] for file in recorded["files"]]
        self.assertIn("machine:roles/developer.md", names)
        self.assertIn("project:AGENTS.md", names)

    def test_deux_lancements_different_du_seul_fichier_edite_entre_eux(self):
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

    def test_le_lancement_du_first_mate_note_les_memes_instructions(self):
        self._write_instructions()
        self.host.add_issue(PROJECT, 43, "Other", type="Task", fields={"Runwright Status": "ready"})
        typed = self._recorded_instructions(self._launch("build"))  # sans `caller`, comme la commande tapée à la main
        relayed = self._recorded_instructions(self._launch("build", issue=43, caller="first-mate"))
        self.assertEqual(typed, relayed)

    def test_le_titre_de_l_issue_est_note_au_lancement(self):
        self.assertEqual("Fix it", self._recorded_title(self._launch()))

    def test_c1_frame_part_d_une_issue_dont_le_titre_et_le_corps_sont_la_demande(self):
        self.host.add_issue(PROJECT, 95, "Offline mode", type="Capability", body="Work without network.")
        run_id = self._launch("frame", issue=95)
        run = self.ports.store.load_run(run_id)
        self.assertEqual((95, "Offline mode\n\nWork without network."), (run["issue"], run["request"]))

    def test_c3_frame_sur_une_demande_est_inchange(self):
        run = self.ports.store.load_run(self._launch("frame", issue=None, request="An idea"))
        self.assertEqual((None, "An idea"), (run["issue"], run["request"]))

    def test_frame_sans_issue_ni_demande_est_refuse(self):
        self.assertIn("plays an issue or a request: pass --issue N or --request", self._refused(workflow="frame", issue=None))

    def test_shape_reste_sur_une_demande_seule(self):
        self.assertIn("plays a request", self._refused(workflow="shape"))

    def test_un_run_sur_une_demande_n_a_pas_de_titre(self):
        self.assertIsNone(self._recorded_title(self._launch("shape", issue=None, request="An idea")))

    def test_la_confiance_vient_du_bloc_de_l_issue_quand_le_champ_est_absent(self):
        self.host.add_issue(PROJECT, 44, "Reviewed", body='```toml # runwright\ntrust = "review"\n```')
        state = self.ports.store.load_run(self._launch(issue=44))
        self.assertEqual(("review", {"merge": "ask"}), (state["trust"], state["gates"]))

    def test_le_bloc_et_le_champ_mode_ne_donnent_plus_la_confiance(self):
        self.host.add_issue(PROJECT, 44, "Old", body='```toml # runwright\nmode = "assisted"\ntrust = "full"\n```',
                            fields={"Mode": "autopilot"})
        self.assertEqual("review", self.ports.store.load_run(self._launch(issue=44))["trust"])

    def test_le_slot_d_un_run_fini_est_repris_et_donne_la_meme_plage(self):
        for number in (43, 44):
            self.host.add_issue(PROJECT, number, f"Other {number}", type="Task")
        first = self.ports.store.load_run(self._launch())
        self._launch(issue=43)
        self.ports.store.save_run({**first, "status": "done"})
        third = self.ports.store.load_run(self._launch(issue=44))["context"]
        self.assertEqual((0, 20000, 20), (third["slot"], third["port_base"], third["ports_per_run"]))

    def test_lance_un_run_et_ouvre_son_terminal(self):
        run_id = self._launch()
        state = self.ports.store.load_run(run_id)
        self.assertTrue(run_id.startswith("quick-42-"))
        self.assertEqual((state["status"], state["issue"]), ("running", 42))
        self.assertTrue(state["node"])
        self.assertEqual((state["trust"], state["gates"]), ("review", {"merge": "ask"}))
        self.assertEqual(self.ports.store.events(run_id, "run_started")[0]["data"]["gates"], {"merge": "ask"})
        self.assertNotIn(f"run:{run_id}", self.ports.orchestrator.opened)  # Orca lie une Run à qui la crée : `runwright run`
        self.assertEqual(self.ports.store.events(run_id, "run_started")[0]["data"]["workflow"], "quick")
        self.assertEqual(state["context"]["terminal"], f"terminal:run {run_id}")

    def test_sans_defaut_configure_le_merge_attend_le_director(self):
        del self.config["trust"]["default"]
        state = self.ports.store.load_run(self._launch())
        self.assertEqual(("review", {"merge": "ask"}), (state["trust"], state["gates"]))

    def test_le_lanceur_ne_peut_que_serrer_la_confiance_de_l_issue(self):
        self.host.issues[(PROJECT, 42)].fields["Runwright Trust"] = "review"
        self.assertEqual({"merge": "ask"}, self.ports.store.load_run(self._launch(trust="full"))["gates"])
        self.host.add_issue(PROJECT, 43, "Other", fields={"Runwright Trust": "full"})
        state = self.ports.store.load_run(self._launch(issue=43, trust="review"))
        self.assertEqual(("full", {"merge": "ask"}), (state["trust"], state["gates"]))

    def test_un_gate_peut_etre_serre_au_lancement(self):
        state = self.ports.store.load_run(self._launch(gates={"merge": "ask", "unknown": "ask"}))
        self.assertEqual({"merge": "ask"}, state["gates"])

    def test_l_issue_deroge_gate_par_gate_dans_son_bloc(self):
        self.host.add_issue(PROJECT, 44, "Trusted", fields={"Runwright Trust": "review"},
                            body='```toml # runwright\ngates = { merge = "skip" }\n```')
        self.assertEqual({"merge": "skip"}, self.ports.store.load_run(self._launch(issue=44))["gates"])

    def test_la_politique_la_plus_precise_gagne_workflow_puis_gate_puis_etoile(self):
        self.config["trust"]["review"]["quick"] = {"merge": "park"}
        self.host.issues[(PROJECT, 42)].fields["Runwright Trust"] = "review"
        self.assertEqual({"merge": "park"}, self.ports.store.load_run(self._launch())["gates"])

    def test_la_mission_donne_le_niveau_de_ses_issues(self):
        self.host.issues[(PROJECT, 42)].milestone = "v1"
        self.ports.store.save_mission({"id": f"{PROJECT}:v1", "project": PROJECT, "milestone": "v1",
                                       "captain": f"captain:{PROJECT}:v1", "status": "active",
                                       "orders": {"objective": "ship", "trust": "review"}, "budget_usd": None,
                                       "spent_usd": 0.0, "report": None})
        state = self.ports.store.load_run(self._launch(caller=f"captain:{PROJECT}:v1"))
        self.assertEqual("review", state["trust"])

    def test_refuse_un_niveau_ou_une_politique_inconnus(self):
        self.assertIn("unknown trust level 'blind'", self._refused(trust="blind"))
        self.assertIn("unknown policy 'maybe'", self._refused(gates={"merge": "maybe"}))

    def test_refuse_un_workflow_inconnu(self):
        self.assertIn("unknown workflow", self._refused(workflow="nope"))

    def test_c1_un_workflow_de_la_machine_se_lance_comme_les_autres(self):
        """`review-only.yaml` dans `<home>/workflows/` seulement : le lancement part sur lui."""
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        (Path(home.name) / "workflows").mkdir()
        (Path(home.name) / "workflows" / "review-only.yaml").write_text(PARKS.replace("name: parks", "name: review-only"))
        with mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": home.name}):
            run_id = self._launch("review-only")
        self.assertEqual("review-only", self.ports.store.load_run(run_id)["workflow"])

    def test_c5_un_lancement_ne_cree_pas_le_dossier_de_la_machine(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        with mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": home.name}):
            self._launch("quick")
        self.assertFalse((Path(home.name) / "workflows").exists())

    def test_c5_improve_n_est_plus_un_workflow_et_le_refus_dit_quoi_lancer(self):
        message = self._refused(workflow="improve")
        self.assertTrue(message.startswith("unknown workflow 'improve'; known workflows: "), message)
        self.assertNotIn("improve,", message.split("known workflows: ")[1])
        self.assertTrue(message.endswith("; improve was removed, use build"), message)
        self.assertNotIn("removed", self._refused(workflow="nope"))

    def test_refuse_une_entree_manquante(self):
        self.assertIn("--issue", self._refused(issue=None))
        with self.assertRaises(LaunchRefused):
            launch(self.ports, self.config, "shape", PROJECT)

    def test_lance_un_shaping_sur_une_demande(self):
        run_id = launch(self.ports, self.config, "shape", PROJECT, request="a feature")
        self.assertEqual(self.ports.store.load_run(run_id)["request"], "a feature")

    def test_refuse_une_issue_deja_jouee(self):
        run_id = self._launch()
        self.assertIn(run_id, self._refused())

    def test_refuse_une_issue_bloquee_par_une_issue_ouverte(self):
        self.host.add_issue(PROJECT, 7, "Blocker")
        self.host.issues[(PROJECT, 42)].blocked_by = [7]
        self.assertIn("blocked by the open issue #7", self._refused())
        self.host.issues[(PROJECT, 7)].state = "closed"
        self._launch()

    def test_refuse_quand_les_couloirs_du_projet_sont_pleins(self):
        for number in (1, 2):
            self.host.add_issue(PROJECT, number)
            self._launch(issue=number)
        self.assertIn("no free building lane", self._refused())

    def test_refuse_quand_les_couloirs_de_la_machine_sont_pleins(self):
        self.config["capacity"]["building"] = {"lanes": 1, "machine_lanes": 1}
        self._launch()
        self.host.add_issue("acme/other", 1)
        with self.assertRaises(LaunchRefused) as raised:
            launch(self.ports, self.config, "quick", "acme/other", issue=1)
        self.assertIn("machine", str(raised.exception))

    def test_refuse_de_lancer_ou_de_reprendre_pendant_un_upgrade(self):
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

    def test_un_shaping_prend_un_couloir_de_shaping_pas_de_building(self):
        self.config["capacity"]["building"]["lanes"] = 0
        for number in (1, 2):
            launch(self.ports, self.config, "shape", PROJECT, request=f"idea {number}")
        with self.assertRaisesRegex(LaunchRefused, r"^acme/app has no free shaping lane: 2 shaping runs alive, "
                                                   r"capacity.shaping.lanes is 2 \(plugin\)$"):
            launch(self.ports, self.config, "frame", PROJECT, request="idea 3")

    def test_l_espace_d_un_shaping_en_direct_ne_prend_pas_de_couloir(self):
        self.ports.store.save_run({"id": "shape-req-live", "workflow": "shape", "family": "shaping", "project": PROJECT,
                                   "status": "running", "trust": "interactive", "context": {}})
        launch(self.ports, self.config, "shape", PROJECT, request="idea 1")
        launch(self.ports, self.config, "frame", PROJECT, request="idea 2")

    def test_la_reprise_d_un_shaping_sans_couloir_est_refusee(self):
        run_id = launch(self.ports, self.config, "frame", PROJECT, request="idea")
        self.ports.store.save_run({**self.ports.store.load_run(run_id), "status": "parked"})
        for number in (1, 2):
            launch(self.ports, self.config, "shape", PROJECT, request=f"idea {number}")
        with self.assertRaisesRegex(LaunchRefused, "no free shaping lane"):
            resume(self.ports, self.config, run_id)

    def test_le_refus_dit_que_la_valeur_vient_de_la_mission(self):
        mission_id = self._start_mission()
        mission = self.ports.store.mission(mission_id)
        orders = {**mission["orders"], "workflows": [], "config": {"capacity": {"shaping": {"lanes": 0}}}}
        self.ports.store.save_mission({**mission, "orders": orders})
        with self.assertRaisesRegex(LaunchRefused, r"capacity.shaping.lanes is 0 \(mission\)"):
            launch(self.ports, self.config, "frame", PROJECT, request="x", caller="captain:acme/app:CAP-1")

    def test_refuse_une_issue_d_une_mission_pour_le_first_mate(self):
        self._start_mission()
        self.host.add_issue(PROJECT, 50, "In mission", milestone="CAP-1")
        self.assertIn("belongs to captain:acme/app:CAP-1", self._refused(issue=50))

    def test_le_captain_lance_une_issue_de_sa_mission(self):
        self._start_mission()
        self.host.add_issue(PROJECT, 50, "In mission", milestone="CAP-1")
        run_id = self._launch(issue=50, caller="captain:acme/app:CAP-1")
        self.assertEqual(self.ports.store.load_run(run_id)["mission"], "acme/app:CAP-1")

    def test_un_shaping_lance_par_le_captain_entre_dans_sa_mission(self):
        mission_id = self._start_mission()
        mission = self.ports.store.mission(mission_id)
        self.ports.store.save_mission({**mission, "orders": {**mission["orders"], "workflows": ["quick", "shape"]}})
        run_id = launch(self.ports, self.config, "shape", PROJECT, request="frame CAP-1", caller="captain:acme/app:CAP-1")
        self.assertEqual(self.ports.store.load_run(run_id)["mission"], "acme/app:CAP-1")

    def test_un_shaping_du_captain_respecte_les_workflows_autorises(self):
        self._start_mission()
        with self.assertRaisesRegex(LaunchRefused, "not allowed"):
            launch(self.ports, self.config, "shape", PROJECT, request="frame CAP-1", caller="captain:acme/app:CAP-1")

    def test_un_shaping_lance_par_le_first_mate_reste_hors_mission(self):
        self._start_mission()
        run_id = launch(self.ports, self.config, "shape", PROJECT, request="an idea")
        self.assertIsNone(self.ports.store.load_run(run_id)["mission"])

    def test_le_captain_ne_lance_pas_une_issue_hors_mission(self):
        self._start_mission()
        self.assertIn("belongs to first-mate", self._refused(caller="captain:acme/app:CAP-1"))

    def test_le_captain_respecte_les_workflows_autorises(self):
        self._start_mission()
        self.host.add_issue(PROJECT, 50, "In mission", milestone="CAP-1")
        self.assertIn("not allowed", self._refused(workflow="build", issue=50, caller="captain:acme/app:CAP-1"))

    def test_le_first_mate_ne_lance_rien_tant_qu_un_couloir_est_pris_pendant_une_mission(self):
        self._start_mission()
        self.host.add_issue(PROJECT, 50, "In mission", milestone="CAP-1")
        self._launch(issue=50, caller="captain:acme/app:CAP-1")
        self.assertIn("holds the lanes", self._refused())

    def test_le_captain_ne_lance_plus_rien_quand_le_budget_de_la_mission_est_depense(self):
        mission_id = self._start_mission()
        self.host.add_issue(PROJECT, 50, "In mission", milestone="CAP-1")
        self.ports.store.save_mission({**self.ports.store.mission(mission_id), "spent_usd": 20.4})
        self.assertIn("spent its budget (20.40 of 20.00 USD)", self._refused(issue=50, caller="captain:acme/app:CAP-1"))

    def test_un_terminal_qui_echoue_laisse_un_run_failed_et_un_refus(self):
        def broken(*_):
            raise RuntimeError("orca is down")
        self.ports.orchestrator.open_terminal = broken
        self.assertIn("orca is down", self._refused())
        self.assertEqual(self.ports.store.runs()[0]["status"], "failed")

    def _start_mission(self):
        self.host.add_milestone(PROJECT, "CAP-1", ORDERS)
        return start_mission(self.ports, self.config, PROJECT, "CAP-1")


class MisplacedCeilingTest(unittest.TestCase):
    """`capacity.<famille>.machine_lanes` est réservé à la machine : un projet ou des ordres qui le donnent sont refusés."""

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

    def test_le_lancement_et_la_reprise_sont_refuses(self):
        run_id = launch(self.ports, self.config, "quick", PROJECT, issue=42)
        self.ports.store.save_run({**self.ports.store.load_run(run_id), "status": "failed", "node": "proof"})
        self.misplace()
        with self.assertRaisesRegex(LaunchRefused, "machine-only"):
            resume(self.ports, self.config, run_id)
        with self.assertRaisesRegex(LaunchRefused, "set in the project config: it is machine-only"):
            launch(self.ports, self.config, "quick", PROJECT, issue=42)

    def test_des_ordres_qui_le_donnent_sont_refuses_au_start_et_au_reload(self):
        bad = ORDERS.replace('workflow = "quick"\n', 'workflow = "quick"\nconfig = { capacity = { building = '
                                                     '{ machine_lanes = 20 } } }\n')
        self.ports.code_host.add_milestone(PROJECT, "Bad", bad)
        with self.assertRaisesRegex(LaunchRefused, "set in the mission config: it is machine-only"):
            start_mission(self.ports, self.config, PROJECT, "Bad")
        self.ports.code_host.add_milestone(PROJECT, "CAP-1", ORDERS)
        start_mission(self.ports, self.config, PROJECT, "CAP-1")
        self.ports.code_host.add_milestone(PROJECT, "CAP-1", bad)
        with self.assertRaisesRegex(LaunchRefused, "machine-only"):
            reload_mission(self.ports, PROJECT, "CAP-1", "director")


class MissionLanesTest(unittest.TestCase):
    """Les ordres d'une mission montent les `lanes` du projet (un seul pool), jamais au-dessus de `machine_lanes`."""

    def setUp(self):
        self.ports, self.config = make_ports()
        self.addCleanup(self.ports.store.close)
        for number in range(1, 7):
            self.ports.code_host.add_issue(PROJECT, number, f"Issue {number}", type="Task", milestone="CAP-1")

    def start(self, config_line: str):
        orders = ORDERS.replace('workflow = "quick"\n', f'workflow = "quick"\n{config_line}\n')
        self.ports.code_host.add_milestone(PROJECT, "CAP-1", orders)
        start_mission(self.ports, self.config, PROJECT, "CAP-1")

    def play(self, number: int):
        return launch(self.ports, self.config, "quick", PROJECT, issue=number, caller="captain:acme/app:CAP-1")

    def assert_four_lanes(self):
        for number in range(1, 5):
            self.play(number)
        with self.assertRaisesRegex(LaunchRefused, r"4 building runs alive, capacity.building.lanes is 4 \(mission\)"):
            self.play(5)

    def test_les_ordres_montent_les_couloirs_du_projet(self):
        self.start("config = { capacity = { building = { lanes = 4 } } }")
        self.assert_four_lanes()

    def test_des_ordres_a_plat_font_de_meme(self):
        self.start("config = { capacity = { lanes = 4 } }")
        self.assert_four_lanes()

    def test_jamais_au_dessus_du_plafond_de_la_machine(self):
        self.start("config = { capacity = { building = { lanes = 12 } } }")
        with self.assertRaisesRegex(LaunchRefused, r"^capacity.building.lanes is 12 \(mission\), "
                                                   r"above capacity.building.machine_lanes 10$"):
            self.play(1)


class MissionTest(unittest.TestCase):
    def setUp(self):
        self.ports, self.config = make_ports()
        self.addCleanup(self.ports.store.close)
        self.ports.code_host.add_milestone(PROJECT, "CAP-1", ORDERS)

    def test_le_captain_est_lance_avec_la_statusline_qui_note_le_quota(self):
        opened = []
        self.ports.orchestrator.open_terminal = lambda title, command, cwd: opened.append(command) or "t1"
        start_mission(self.ports, self.config, PROJECT, "CAP-1")
        self.assertIn("--settings", opened[0])
        self.assertIn("runwright statusline", opened[0])

    def test_le_captain_demarre_sans_remote_control_quand_le_reglage_le_coupe(self):
        opened = []
        self.ports.orchestrator.open_terminal = lambda title, command, cwd: opened.append(command) or "t1"
        self.config["agents"]["remote_control"] = False
        start_mission(self.ports, self.config, PROJECT, "CAP-1")
        self.assertNotIn("--remote-control", opened[0])

    def test_la_mission_note_les_issues_de_son_milestone(self):
        host = self.ports.code_host
        host.add_issue(PROJECT, 49, "A", milestone="CAP-1")
        host.add_issue(PROJECT, 52, "B", milestone="CAP-1", state="closed", blocked_by=[49])
        mission_id = start_mission(self.ports, self.config, PROJECT, "CAP-1")
        self.assertEqual(self.ports.store.mission(mission_id)["issues"],
                         [{"number": 49, "title": "A", "state": "open", "blocked_by": []},
                          {"number": 52, "title": "B", "state": "closed", "blocked_by": [49]}])

    def test_une_lecture_des_issues_en_echec_ne_refuse_pas_la_mission(self):
        with mock.patch.object(self.ports.code_host, "milestone_issues", side_effect=RuntimeError("down")):
            mission_id = start_mission(self.ports, self.config, PROJECT, "CAP-1")
        self.assertEqual(self.ports.store.mission(mission_id)["issues"], [])

    def test_demarre_une_mission_et_son_captain(self):
        mission_id = start_mission(self.ports, self.config, PROJECT, "CAP-1")
        mission = self.ports.store.mission(mission_id)
        self.assertEqual((mission["status"], mission["budget_usd"]), ("active", 20.0))
        self.assertEqual(mission["orders"]["objective"], "ship CAP-1")
        agent = self.ports.store.agents()[0]
        self.assertEqual((agent["name"], agent["model"]), ("captain:acme/app:CAP-1", "opus"))
        self.assertIn("captain:acme/app:CAP-1", self.ports.orchestrator.boxes)

    def test_un_captain_qui_ne_peut_pas_s_ouvrir_ne_laisse_pas_de_mission_active(self):
        """#85 : Orca refuse la boîte du captain (consumer_fenced) ; la mission ne reste pas `active` sans captain."""
        self.ports.orchestrator.open_box = mock.Mock(side_effect=RuntimeError("consumer_fenced: attested as term_fm"))
        with self.assertRaises(Exception):
            start_mission(self.ports, self.config, PROJECT, "CAP-1")
        self.assertIsNone(self.ports.store.active_mission(PROJECT))
        self.assertEqual(self.ports.store.agents(), [])

    def test_refuse_une_deuxieme_mission_active(self):
        start_mission(self.ports, self.config, PROJECT, "CAP-1")
        self.ports.code_host.add_milestone(PROJECT, "CAP-2", ORDERS)
        with self.assertRaises(LaunchRefused) as raised:
            start_mission(self.ports, self.config, PROJECT, "CAP-2")
        self.assertIn("already has the active mission", str(raised.exception))

    def test_refuse_un_milestone_sans_ordres_ou_inconnu(self):
        self.ports.code_host.add_milestone(PROJECT, "Bare", "nothing here")
        for title in ("Bare", "Ghost"):
            with self.assertRaises(LaunchRefused):
                start_mission(self.ports, self.config, PROJECT, title)

    def test_range_le_rapport_puis_cloture(self):
        start_mission(self.ports, self.config, PROJECT, "CAP-1")
        mission_report(self.ports, PROJECT, "CAP-1", "all delivered")
        close_mission(self.ports, PROJECT, "CAP-1")
        mission = self.ports.store.mission("acme/app:CAP-1")
        self.assertEqual((mission["report"], mission["status"]), ("all delivered", "closed"))
        self.assertIsNone(self.ports.store.active_mission(PROJECT))
        with self.assertRaises(LaunchRefused):
            close_mission(self.ports, PROJECT, "CAP-1")

    def test_le_terminal_du_captain_se_ferme_apres_la_mission_enregistree_et_le_message(self):
        start_mission(self.ports, self.config, PROJECT, "CAP-1")
        ordre = []
        self.ports.orchestrator.close_terminal = lambda terminal: ordre.append(
            ("terminal", self.ports.store.mission("acme/app:CAP-1")["status"], self.ports.store.agents()))
        close_mission(self.ports, PROJECT, "CAP-1", announce=lambda: ordre.append("message"))
        self.assertEqual(ordre, ["message", ("terminal", "closed", [])])

    def test_une_panne_d_orca_n_empeche_pas_la_cloture(self):
        start_mission(self.ports, self.config, PROJECT, "CAP-1")
        panne = mock.Mock(side_effect=RuntimeError("orca is down"))
        self.ports.orchestrator.close_box = self.ports.orchestrator.close_terminal = panne
        with contextlib.redirect_stderr(io.StringIO()) as err:
            close_mission(self.ports, PROJECT, "CAP-1")
        self.assertEqual((self.ports.store.mission("acme/app:CAP-1")["status"], self.ports.store.agents()),
                         ("closed", []))
        self.assertEqual(err.getvalue().count("orca is down"), 2)


class ReloadMissionTest(unittest.TestCase):
    CAPTAIN = "captain:acme/app:CAP-1"
    MISSION = "acme/app:CAP-1"

    def setUp(self):
        self.ports, self.config = make_ports()
        self.addCleanup(self.ports.store.close)
        self._write_orders(workflows='["quick", "build"]')
        start_mission(self.ports, self.config, PROJECT, "CAP-1")

    def _write_orders(self, workflows='["quick", "build"]', budget="20.0"):
        description = ORDERS.replace('workflows = ["quick"]', f"workflows = {workflows}")
        description = description.replace("budget_usd = 20.0", f"budget_usd = {budget}")
        self.ports.code_host.add_milestone(PROJECT, "CAP-1", description)

    def _reload(self, caller="first-mate"):
        return reload_mission(self.ports, PROJECT, "CAP-1", caller)

    def _facts(self):
        return self.ports.orchestrator.messages_to(self.CAPTAIN, "fact")

    def test_reload_relit_les_issues_sans_les_compter_comme_un_ordre_change(self):
        self.ports.code_host.add_issue(PROJECT, 61, "Late", milestone="CAP-1")
        self.assertEqual(self._reload(), [])
        self.assertEqual([i["number"] for i in self.ports.store.mission(self.MISSION)["issues"]], [61])

    def test_relit_les_ordres_et_previent_le_captain(self):
        self._write_orders(workflows='["quick"]')
        self.assertEqual(self._reload(), ["workflows"])
        self.assertEqual(self.ports.store.mission(self.MISSION)["orders"]["workflows"], ["quick"])
        [fact] = self._facts()
        self.assertEqual(fact.sender, "first-mate")
        self.assertEqual(fact.body, {"fact": "mission.orders_reloaded", "subject": f"mission {self.MISSION}",
                                     "detail": {"mission": self.MISSION, "changed": ["workflows"],
                                                "by": "first-mate"}})

    def test_un_workflow_retire_des_ordres_est_refuse_sans_redemarrer(self):
        self.ports.code_host.add_issue(PROJECT, 50, "In mission", milestone="CAP-1")
        self._write_orders(workflows='["quick"]')
        self._reload()
        with self.assertRaises(LaunchRefused) as raised:
            launch(self.ports, self.config, "build", PROJECT, issue=50, caller=self.CAPTAIN)
        self.assertIn("workflow 'build' is not allowed by the mission's orders", str(raised.exception))

    def test_un_budget_releve_garde_la_depense_et_rouvre_les_lancements(self):
        self.ports.code_host.add_issue(PROJECT, 50, "In mission", milestone="CAP-1")
        self.ports.store.save_mission({**self.ports.store.mission(self.MISSION), "spent_usd": 21.0})
        self._write_orders(budget="50.0")
        self.assertEqual(self._reload(), ["budget_usd"])
        mission = self.ports.store.mission(self.MISSION)
        self.assertEqual((mission["budget_usd"], mission["spent_usd"]), (50.0, 21.0))
        self.assertEqual(self._facts()[0].body["detail"]["changed"], ["budget_usd"])
        self.assertTrue(launch(self.ports, self.config, "quick", PROJECT, issue=50, caller=self.CAPTAIN))

    def test_des_ordres_identiques_n_envoient_rien(self):
        self.assertEqual(self._reload(), [])
        self.assertEqual(self._facts(), [])

    def test_le_captain_qui_recharge_n_est_pas_prevenu(self):
        self._write_orders(workflows='["quick"]')
        self.assertEqual(self._reload(caller=self.CAPTAIN), ["workflows"])
        self.assertEqual(self._facts(), [])

    def test_des_ordres_illisibles_sont_refuses_et_les_anciens_restent(self):
        stored = self.ports.store.mission(self.MISSION)
        for block, reason in (("objective =", "are not valid TOML"), ("budget_usd = 5", "need an `objective`")):
            self.ports.code_host.add_milestone(PROJECT, "CAP-1", f"```toml # runwright\n{block}\n```")
            with self.assertRaises(LaunchRefused) as raised:
                self._reload()
            self.assertIn(reason, str(raised.exception))
        self.assertEqual(self.ports.store.mission(self.MISSION), stored)
        self.assertEqual(self._facts(), [])

    def test_refuse_une_mission_close_ou_jamais_demarree(self):
        close_mission(self.ports, PROJECT, "CAP-1")
        for milestone, reason in (("CAP-1", "mission acme/app:CAP-1 is closed, not active"),
                                  ("CAP-2", "no mission acme/app:CAP-2: start it first")):
            with self.assertRaises(LaunchRefused) as raised:
                reload_mission(self.ports, PROJECT, milestone, "first-mate")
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

    def test_reprend_un_run_failed_sur_son_noeud_dans_un_nouveau_terminal(self):
        run_id = self.failed_run()
        self.assertEqual(resume(self.ports, self.config, run_id), run_id)
        state = self.ports.store.load_run(run_id)
        self.assertEqual((state["status"], state["node"]), ("running", "proof"))
        self.assertEqual(self.ports.store.events(run_id, "run_resumed")[0]["node"], "proof")
        self.assertEqual(state["context"]["terminal"], f"terminal:run {run_id}")

    def test_refuse_un_run_qui_n_est_pas_failed(self):
        run_id = launch(self.ports, self.config, "quick", PROJECT, issue=42)
        with self.assertRaises(LaunchRefused) as raised:
            resume(self.ports, self.config, run_id)
        self.assertIn("only a parked or failed run", str(raised.exception))

    def test_refuse_quand_l_issue_a_deja_un_run_vivant(self):
        run_id = self.failed_run()
        launch(self.ports, self.config, "quick", PROJECT, issue=42)
        with self.assertRaises(LaunchRefused) as raised:
            resume(self.ports, self.config, run_id)
        self.assertIn("already played", str(raised.exception))

    def test_un_run_failed_en_gate_renvoie_son_escalade(self):
        run_id = self.failed_run(waiting={"units": [], "escalation": {"cause": "gate.ready"}})
        self.ports.store.append(run_id, "escalation", "proof", {"item": "acme/app#42", "run": run_id, "node": "proof",
                                                                "cause": "gate.ready", "to": "first-mate"})
        resume(self.ports, self.config, run_id)
        self.assertEqual(self.ports.store.load_run(run_id)["status"], "escalated")
        sent = self.ports.orchestrator.messages_to("first-mate", "escalation")
        self.assertEqual([m.body["cause"] for m in sent], ["gate.ready"])
        self.assertEqual(sent[0].sender, f"run:{run_id}")

    def test_la_reprise_remet_a_zero_le_compteur_de_questions_de_l_unite(self):
        """#60 : un run failed dont l'unité a épuisé ses tours de questions repart sur un compteur neuf ; sa première
        question est relayée au rôle, pas escaladée en `code.loop`."""
        run_id = self.failed_run()
        state = self.ports.store.load_run(run_id)
        state["node"] = "code"
        exhausted = {**new_unit(run_id, "code", 1, None), "worker": "w-old",
                     "rounds": self.config.get("max_exchange_rounds", 3)}
        state["waiting"] = {"units": [exhausted], "escalation": None}  # comme l'a laissé le passage tombé
        self.ports.store.save_run(state)
        resume(self.ports, self.config, run_id)
        self.ports.orchestrator.send(f"run:{run_id}", "question", {"unit": f"{run_id}:code:1", "to": "architect",
                                                                   "question": "C2?", "ask_id": "a1"}, "w-old")
        state = RunState(**self.ports.store.load_run(run_id))
        flow = known_workflow(self.config, state.workflow)
        Run(flow, state, self.ports, actions.registry(self.config), load_roles(self.config)).play(wait=False)
        self.assertEqual([], [m.body["cause"] for m in self.ports.orchestrator.messages_to("first-mate", "escalation")])
        self.assertIn("C2?", self.ports.orchestrator.started[-1]["prompt"])

    def test_une_escalade_jamais_journalisee_est_reconstruite(self):
        run_id = self.failed_run(waiting={"units": [], "escalation": {"cause": "gate.ready"}})
        resume(self.ports, self.config, run_id)
        self.assertEqual(self.ports.orchestrator.messages_to("first-mate", "escalation")[0].body["node"], "proof")


if __name__ == "__main__":
    unittest.main()


class ParkedCase(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()  # jamais le registre de la vraie machine
        self.addCleanup(home.cleanup)
        patcher = mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": home.name})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.ports, self.config = make_ports()
        self.addCleanup(self.ports.store.close)
        self.orch, self.store = self.ports.orchestrator, self.ports.store
        for number in (12, 13, 14):
            self.ports.code_host.add_issue(PROJECT, number, f"Issue {number}", type="Task")

    def parked_run(self, node="merge_gate", issue=12, context=None, **changes) -> str:
        """Un run de build parqué sur `node`, comme le laisse le moteur (`waiting` vidé)."""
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
        """Un run mené par son workflow jusqu'à `plan.done -> park` ; le workflow est celui du projet."""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        workflows = Path(folder.name, ".runwright", "workflows")
        workflows.mkdir(parents=True)
        (workflows / "parks.yaml").write_text(PARKS)
        self.config["project_dir"] = folder.name
        run_id = launch(self.ports, self.config, "parks", PROJECT, issue=issue)
        self.orch.script("architect", [{"result": "done", "summary": "enough"}])
        self.assertEqual("parked", self.play(run_id).status)
        return run_id


class ResumeParkedTest(ParkedCase):
    def test_un_run_parque_en_gate_reprend_sur_ce_gate_avec_sa_pr(self):
        run_id = self.parked_run(context={"repos": {"app": {"pr": 7, "branch": "runwright/12-x"}}})
        self.assertEqual(run_id, resume(self.ports, self.config, run_id))
        state = self.play(run_id)
        self.assertEqual(("escalated", "merge_gate", "gate.merge"),
                         (state.status, state.node, state.waiting["escalation"]["cause"]))
        self.assertEqual(7, state.context["repos"]["app"]["pr"])
        self.assertEqual([], self.orch.worktrees)
        self.assertEqual("parked", self.events(run_id, "run_resumed")[0]["from"])

    def test_un_run_ni_parque_ni_failed_n_est_pas_repris(self):
        run_id = launch(self.ports, self.config, "build", PROJECT, issue=12)
        self.assertEqual(f"run {run_id} is running: only a parked or failed run can be resumed", self.refused(run_id))

    def test_un_noeud_de_worker_repart_dans_le_meme_worktree_avec_la_consigne_de_reprise(self):
        run_id = self.parked_run(node="code", context={"repos": {PROJECT: {"worktree": "/work/w"}}})
        resume(self.ports, self.config, run_id)
        state = self.play(run_id)
        self.assertEqual(["/work/w"], [worker["cwd"] for worker in self.orch.started])
        self.assertIn("This run was parked and is resumed: the worktree already holds the previous attempt's work; "
                      "read git log and git status, then continue", self.orch.started[0]["prompt"])
        self.assertEqual(1, state.passes["code"])
        self.assertEqual(["code"], [event["node"] for event in self.store.events(run_id, "node_started")])

    def test_un_gate_dont_la_politique_est_park_redemande_au_lieu_de_reparquer(self):
        run_id = self.parked_run(gates={"merge": "park", "plan": "skip"})
        resume(self.ports, self.config, run_id)
        state = self.play(run_id)
        self.assertEqual(("escalated", "gate.merge", "ask"),
                         (state.status, state.waiting["escalation"]["cause"], state.gates["merge"]))
        self.assertEqual({"merge": "ask", "plan": "skip"}, self.events(run_id, "gates")[0]["gates"])

    def test_l_instruction_de_la_reprise_arrive_au_worker(self):
        run_id = self.parked_run(node="code")
        resume(self.ports, self.config, run_id, instruction="apply the review on X")
        self.play(run_id)
        self.assertIn("apply the review on X", self.orch.started[0]["prompt"])

    def test_sans_couloir_libre_la_reprise_est_refusee_et_le_run_reste_parque(self):
        run_id = self.parked_run()
        for number in (13, 14):
            launch(self.ports, self.config, "build", PROJECT, issue=number)
        self.assertEqual(f"{PROJECT} has no free building lane: 2 building runs alive, capacity.building.lanes is 2 (plugin)",
                         self.refused(run_id))
        self.assertEqual("parked", self.store.load_run(run_id)["status"])

    def test_un_slot_repris_entre_temps_est_remplace_par_le_plus_petit_libre(self):
        run_id = self.parked_run()
        other = launch(self.ports, self.config, "build", PROJECT, issue=13)
        self.assertEqual(0, self.store.load_run(other)["context"]["slot"])
        resume(self.ports, self.config, run_id)
        context = self.store.load_run(run_id)["context"]
        self.assertEqual((1, 20020), (context["slot"], context["port_base"]))

    def test_un_run_parque_par_son_workflow_ne_se_reprend_pas(self):
        run_id = self.parked_by_its_workflow()
        self.assertEqual(f"run {run_id} was parked by its workflow after node plan (plan.done -> park): "
                         f"nothing to resume; abandon it", self.refused(run_id))

    def test_c6_un_run_improve_parque_ne_se_reprend_pas_et_son_worktree_reste(self):
        run_id = self.parked_run(workflow="improve", node="proposal_gate",
                                 context={"repos": {"app": {"worktree": "/work/w", "branch": "runwright/12-x"}}})
        self.orch.worktrees.append("/work/w")
        self.assertEqual(f"run {run_id} plays improve, which was removed: launch build on #12", self.refused(run_id))
        self.assertIsNone(resumable_run(self.store, self.config, PROJECT, 12))
        self.assertEqual(["/work/w"], self.orch.worktrees)
        self.assertEqual("/work/w", self.store.load_run(run_id)["context"]["repos"]["app"]["worktree"])
        self.assertEqual("parked", self.store.load_run(run_id)["status"])

    def test_c6_un_run_improve_failed_est_refuse_de_meme(self):
        run_id = self.parked_run(workflow="improve", node="code", status="failed")
        self.assertEqual(f"run {run_id} plays improve, which was removed: launch build on #12", self.refused(run_id))

    def test_launch_refuse_de_repartir_par_dessus_un_run_parque(self):
        run_id = self.parked_run()
        with self.assertRaises(LaunchRefused) as raised:
            launch(self.ports, self.config, "build", PROJECT, issue=12)
        self.assertEqual(f"{PROJECT}#12 has the parked run {run_id} (at node merge_gate): resume it with "
                         f"runwright resume {run_id}, or runwright abandon {run_id} to start over",
                         str(raised.exception))

    def test_un_noeud_disparu_du_workflow_est_un_refus_et_non_une_erreur(self):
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

    def test_launch_n_est_pas_refuse_par_un_run_parque_par_son_workflow(self):
        run_id = self.parked_by_its_workflow()
        self.assertNotEqual(run_id, launch(self.ports, self.config, "parks", PROJECT, issue=12))


class AbandonTest(ParkedCase):
    def setUp(self):
        super().setUp()
        self.config["repos"] = [{"name": "api", "path": "/r/api"}, {"name": "web", "path": "/r/web"}]
        self.ports.config = self.config
        self.ports.code_host.open_pull_request(PROJECT, "runwright/12-x", "t", "b")
        self.pr = self.ports.code_host.find_pull_request(PROJECT, "runwright/12-x").number

    def test_abandon_retire_les_worktrees_et_nomme_la_pr_laissee_ouverte(self):
        paths = [self.orch.create_worktree(f"/r/{name}", "runwright/12-x") for name in ("api", "web")]
        run_id = self.parked_run(context={"repos": {"api": {"worktree": paths[0], "pr": self.pr},
                                                    "web": {"worktree": paths[1]}}})
        self.assertEqual([f"Abandoned run {run_id}: removed 2 worktree(s)",
                          f"PR {PROJECT}#{self.pr} left open: close it on GitHub if it is not wanted"],
                         abandon(self.ports, run_id, "director"))
        self.assertEqual([], self.orch.worktrees)
        self.assertEqual("director", self.store.load_run(run_id)["context"]["abandoned"]["by"])
        self.assertEqual([{"by": "director", "removed": paths}], self.events(run_id, "run_abandoned"))
        self.assertEqual(f"run {run_id} was abandoned: launch the issue again", self.refused(run_id))
        with self.assertRaisesRegex(LaunchRefused, f"run {run_id} is already abandoned"):
            abandon(self.ports, run_id, "director")

    def test_abandon_va_au_bout_quand_un_worktree_ne_se_retire_pas(self):
        """#49 : un worktree déjà parti (ou un repo en échec) ne laisse pas le run parqué ; les autres sont retirés."""
        gone, present = "/r/api/.worktrees/gone", self.orch.create_worktree("/r/web", "runwright/12-x")
        run_id = self.parked_run(context={"repos": {"api": {"worktree": gone}, "web": {"worktree": present}}})
        remove = self.orch.remove_worktree

        def like_orca(path):
            if path not in self.orch.worktrees:
                raise RuntimeError('orca worktree rm --worktree failed: {"code": "selector_not_found"}')
            remove(path)

        with mock.patch.object(self.orch, "remove_worktree", side_effect=like_orca):
            report = abandon(self.ports, run_id, "director")
        self.assertEqual([], self.orch.worktrees)
        self.assertTrue(report[0].startswith(f"Abandoned run {run_id}"))
        self.assertEqual("director", self.store.load_run(run_id)["context"]["abandoned"]["by"])

    def test_abandon_nomme_chaque_worktree_qu_il_n_a_pas_retire(self):
        """#49 : le rapport dit quel worktree reste et pourquoi ; l'état le garde."""
        run_id = self.parked_run(context={"repos": {"api": {"worktree": "/r/api/.worktrees/locked"}}})
        with mock.patch.object(self.orch, "remove_worktree", side_effect=RuntimeError("worktree is locked")):
            report = abandon(self.ports, run_id, "director")
        self.assertEqual([f"Abandoned run {run_id}: removed 0 worktree(s)",
                          "worktree /r/api/.worktrees/locked not removed: worktree is locked"], report)
        self.assertEqual("/r/api/.worktrees/locked",
                         self.store.load_run(run_id)["context"]["repos"]["api"]["worktree"])

    def test_un_run_abandonne_n_est_pas_ranime_par_run(self):
        run_id = self.parked_run(status="failed")
        abandon(self.ports, run_id, "director")
        with self.assertRaisesRegex(LaunchRefused, f"run {run_id} was abandoned: launch the issue again"):
            revive(self.ports, RunState(**self.store.load_run(run_id)))
        self.assertEqual("failed", self.store.load_run(run_id)["status"])

    def test_un_run_vivant_ne_s_abandonne_pas(self):
        run_id = launch(self.ports, self.config, "build", PROJECT, issue=12)
        with self.assertRaises(LaunchRefused) as raised:
            abandon(self.ports, run_id, "director")
        self.assertEqual(f"run {run_id} is running: only a parked or failed run can be abandoned",
                         str(raised.exception))
