"""Tests de `runwright doctor` : la machine et les projets inscrits, sans jamais lancer un vrai outil."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from runwright.config import FIELD_VALUES
from runwright import doctor, machine, upgrade
from tests.test_launch import make_ports

PROJECT = "FlowNestFR/flownest"
API = "FlowNestFR/flownest-api"
VERSIONS = {"git": "git version 2.50.0", "python3": "Python 3.15.2", "gh": "gh version 2.80.0",
            "claude": "2.1.0 (Claude Code)", "orca": "orca 1.4.0"}


def fields_of(*names):
    return {f"Runwright {name}": list(FIELD_VALUES[name.lower()]) for name in names}


ROOT = Path(__file__).resolve().parent.parent


class DoctorCase(unittest.TestCase):
    """Une machine saine et un projet `flownest` inscrit ; chaque test dérègle ce qu'il regarde."""

    def setUp(self):
        self.ports, self.config = make_ports()
        self.addCleanup(self.ports.store.close)
        self.orch, self.host = self.ports.orchestrator, self.ports.code_host
        self.dead: set[str] = set()
        self.orch.terminal_alive = lambda terminal: terminal not in self.dead
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.home = self.root / "runwright-home"
        patcher = mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": str(self.home), "HOME": str(self.root)})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.versions = dict(VERSIONS)
        self.config["projects"] = {}
        self.healthy_machine()
        self.api = self.root / "flownest-api"
        self.project_dir = self.add_project("flownest", PROJECT,
                                            f'[[repos]]\nname = "flownest-api"\npath = "{self.api}"\nproject = "{API}"\n')
        self.add_workflow_file(self.api, "run: echo ${{ secrets.SPECS_READ_TOKEN }} ${{ secrets.GITHUB_TOKEN }}\n")
        self.host.secrets[API] = ["SPECS_READ_TOKEN"]

    def healthy_machine(self):
        machine.setup(self.ports, self.config, path_env="")
        self.home.mkdir(exist_ok=True)
        (self.home / "version").write_text(upgrade.running_version() + "\n")

    def add_project(self, alias, project, extra="", proof="make test"):
        path = self.root / alias
        (path / ".runwright").mkdir(parents=True)
        (path / ".runwright" / "config.toml").write_text(
            f'project = "{project}"\n[proof]\ncommand = "{proof}"\n{extra}')
        self.config["projects"][alias] = {"project": project, "path": str(path)}
        self.host.issue_fields[project] = fields_of("Status", "Size", "Trust")
        return path

    def add_workflow_file(self, repo, text, name="ci.yml"):
        folder = repo / ".github" / "workflows"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(text)

    def probe(self, args):
        tool = args[0]
        if tool not in self.versions:
            return 127, "not on PATH"
        return 0, self.versions[tool] + "\n"

    def run_doctor(self, project=None):
        checks = doctor.doctor(self.ports, self.config, project, probe=self.probe)
        return checks, doctor.format_report(checks)


class HealthyTest(DoctorCase):
    def test_e1_une_machine_et_un_projet_sains_ne_rendent_que_des_ok(self):
        checks, lines = self.run_doctor()
        self.assertEqual([line for line in lines[:-1] if not line.startswith("ok ")], [])
        self.assertEqual(lines[-1], f"doctor: {len(lines) - 1} ok, 0 warning(s), 0 failing")
        self.assertFalse(doctor.has_failure(checks))
        names = [line.split(": ")[1] for line in lines[:-1]]
        self.assertEqual(names, ["tool git", "tool python3", "tool gh", "tool claude", "tool orca", "gh auth", "home",
                                 "launcher", "version", "terminal first-mate", "terminal monitor",
                                 "terminal dashboard", "mailbox first-mate", "roles", "philosophy", "registry", "config",
                                 "capacity", "triggers", "branches", "workflows", "roles", "philosophy",
                                 "repo flownest-api", "queue field Runwright Status", "queue field Runwright Size",
                                 "queue field Runwright Trust", "ci secrets flownest-api"])


class MachineTest(DoctorCase):
    def test_e2_un_terminal_mort_est_en_echec_avec_setup(self):
        self.dead.add("terminal:monitor")
        checks, lines = self.run_doctor()
        self.assertIn("failing machine: terminal monitor: not alive -> runwright setup", lines)
        self.assertTrue(doctor.has_failure(checks))

    def test_e3_une_boite_cloturee_est_en_echec_sans_arreter_les_controles_ni_rien_consommer(self):
        self.orch.send("first-mate", "fact", {"fact": "x"}, "monitor")
        before = list(self.orch.boxes["first-mate"])

        def check(address, wait=False, timeout=0):
            self.assertFalse(wait)
            raise RuntimeError("consumer_fenced: bound to\nanother caller")

        self.orch.check = check
        self.orch.ack = lambda *_: self.fail("doctor must not ack")
        _, lines = self.run_doctor()
        self.assertIn("failing machine: mailbox first-mate: consumer_fenced: bound to another caller", lines)
        self.assertTrue(any(line.startswith("ok      flownest: ci secrets") for line in lines))
        self.assertEqual(self.orch.boxes["first-mate"], before)

    def test_du_courrier_acquitte_reste_non_lu_dans_orca_est_un_avertissement(self):
        self.orch.unread_acked = lambda address: (3, "consumer_fenced")
        checks, lines = self.run_doctor()
        self.assertIn("warning machine: mailbox first-mate: 3 acked message(s) still unread in Orca (last error: "
                      "consumer_fenced) -> new mail is still delivered; check the box terminal's binding to its Run "
                      "(`orca orchestration run-use`)", lines)
        self.assertFalse(doctor.has_failure(checks))

    def test_un_captain_inscrit_a_sa_boite_et_son_terminal_controles(self):
        address = f"captain:{PROJECT}:M1"
        self.ports.store.save_agent(address, "terminal:captain", "running", "opus")
        self.ports.store.save_mission({"id": f"{PROJECT}:M1", "project": PROJECT, "milestone": "M1",
                                       "captain": address, "status": "active", "orders": {}, "budget_usd": None,
                                       "spent_usd": 0, "report": ""})
        self.dead.add("terminal:captain")
        _, lines = self.run_doctor()
        self.assertIn(f"ok      machine: mailbox {address}: readable", lines)
        self.assertIn("failing machine: captain M1: terminal not alive -> ask the first-mate to restart the captain, "
                      "or `runwright upgrade --restart-sessions`", lines)

    def test_e4_une_version_installee_en_retard_est_un_avertissement(self):
        (self.home / "version").write_text("0.13.1\n")
        with mock.patch("runwright.upgrade.running_version", return_value="0.14.0"):
            checks, lines = self.run_doctor()
        self.assertIn("warning machine: version: installed 0.13.1, running 0.14.0 -> runwright upgrade", lines)
        self.assertFalse(doctor.has_failure(checks))

    def test_un_lanceur_absent_etranger_ou_perime(self):
        launcher = machine.launcher_path()
        launcher.write_text(f"#!/usr/bin/env python3\n{machine.LAUNCHER_MARK}\nold\n")
        self.assertIn(f"warning machine: launcher: {launcher} differs from the plugin's launcher -> runwright upgrade",
                      self.run_doctor()[1])
        launcher.write_text("mine")
        self.assertIn(f"failing machine: launcher: {launcher} is not runwright's launcher -> runwright setup",
                      self.run_doctor()[1])
        launcher.unlink()
        self.assertIn(f"failing machine: launcher: {launcher} is missing -> runwright setup", self.run_doctor()[1])

    def test_gh_non_connecte_et_python_trop_ancien_sont_en_echec(self):
        self.versions["python3"] = "Python 3.9.6"
        probe = self.probe
        self.probe = lambda args: (1, "You are not logged in") if args[1] == "auth" else probe(args)
        _, lines = self.run_doctor()
        self.assertIn("failing machine: gh auth: You are not logged in -> gh auth login", lines)
        self.assertIn("failing machine: tool python3: Python 3.9.6: Python 3.15 or later is required", lines)


class ProjectTest(DoctorCase):
    def test_e5_un_secret_lu_par_un_workflow_et_absent_du_repo_est_un_avertissement(self):
        self.host.secrets[API] = []
        checks, lines = self.run_doctor()
        self.assertIn("warning flownest: ci secrets flownest-api: SPECS_READ_TOKEN not among the repo's secrets "
                      "(organization and environment secrets are not seen) -> gh secret set SPECS_READ_TOKEN "
                      "-R FlowNestFR/flownest-api", lines)
        self.assertFalse(doctor.has_failure(checks))

    def test_une_ligne_par_secret_manquant_et_yaml_est_lu_aussi(self):
        self.add_workflow_file(self.api, "x: ${{ secrets.OTHER }}\n", "cd.yaml")
        self.host.secrets[API] = []
        _, lines = self.run_doctor()
        self.assertEqual(len([line for line in lines if "ci secrets flownest-api" in line]), 2)

    def test_sans_secret_lu_github_n_est_pas_interroge(self):
        self.add_workflow_file(self.api, "run: make ${{ secrets.GITHUB_TOKEN }}\n")
        self.host.secret_names = lambda project: self.fail("not needed")
        _, lines = self.run_doctor()
        self.assertIn("ok      flownest: ci secrets flownest-api: no secret used", lines)

    def test_e6_le_champ_de_file_absent_est_en_echec_la_taille_seule_un_avertissement(self):
        self.host.issue_fields[PROJECT] = fields_of("Size", "Trust")
        checks, lines = self.run_doctor()
        self.assertIn("failing flownest: queue field Runwright Status: missing -> /runwright:init-project", lines)
        self.assertTrue(doctor.has_failure(checks))
        self.host.issue_fields[PROJECT] = fields_of("Status", "Trust")
        checks, lines = self.run_doctor()
        self.assertIn("warning flownest: queue field Runwright Size: missing -> /runwright:init-project", lines)
        self.assertFalse(doctor.has_failure(checks))

    def test_une_valeur_manquante_est_nommee(self):
        self.host.issue_fields[PROJECT]["Runwright Status"].remove("blocked")
        checks, lines = self.run_doctor()
        self.assertIn("failing flownest: queue field Runwright Status: lacks blocked -> add the option(s) in the "
                      "owner's issue field settings on GitHub", lines)

    def test_e7_un_projet_au_dossier_disparu_n_a_que_sa_ligne_et_le_suivant_est_controle(self):
        self.config["projects"] = {"gone": {"project": "acme/gone", "path": str(self.root / "gone")},
                                   **self.config["projects"]}
        _, lines = self.run_doctor()
        self.assertEqual([line for line in lines if " gone: " in line],
                         [f"failing gone: registry: {self.root / 'gone'} has no .runwright/config.toml -> "
                          "fix [projects.gone] in ~/.runwright/config.toml"])
        self.assertIn("ok      flownest: ci secrets flownest-api: 1 secret(s) present", lines)

    def test_un_projet_different_de_celui_inscrit_est_en_echec_et_ses_controles_sautes(self):
        self.config["projects"]["flownest"]["project"] = "acme/other"
        _, lines = self.run_doctor()
        found = [line for line in lines if " flownest: " in line]
        self.assertEqual(len(found), 1)
        self.assertIn(f"failing flownest: registry: {self.project_dir} holds {PROJECT}, not acme/other", found[0])

    def test_un_toml_illisible_est_un_echec_de_config(self):
        (self.project_dir / ".runwright" / "config.toml").write_text("project =\n")
        _, lines = self.run_doctor()
        found = [line for line in lines if " flownest: " in line]
        self.assertEqual(len(found), 1)
        self.assertTrue(found[0].startswith("failing flownest: config: "), found[0])

    def test_preuve_vide_workflow_invalide_et_repo_absent(self):
        folder = self.add_project("app", "acme/app", '[[repos]]\nname = "web"\npath = "/nowhere"\n', proof="")
        (folder / ".runwright" / "workflows").mkdir()
        (folder / ".runwright" / "workflows" / "bad.yaml").write_text("name: bad\n")
        _, lines = self.run_doctor()
        self.assertIn("warning app: config: [proof] command is empty -> set [proof] command in "
                      ".runwright/config.toml", lines)
        self.assertTrue(any(line.startswith("failing app: workflows: bad: ") for line in lines), lines)
        self.assertIn("failing app: repo web: /nowhere does not exist -> fix its path in .runwright/config.toml",
                      lines)
        self.assertFalse(any("app: ci secrets web" in line for line in lines))


    def test_un_repo_sans_path_dit_quoi_corriger_et_une_seule_fois(self):
        self.add_project("app", "acme/app", '[[repos]]\nname = "web"\n')
        _, lines = self.run_doctor()
        self.assertEqual([line for line in lines if " app: " in line and " web: " in line],
                         ["failing app: repo web: no path -> fix its [[repos]] entry in .runwright/config.toml"])


class RoleFilesTest(DoctorCase):
    """La structure des fichiers de rôle : leurs noms et les titres des overrides, jamais leur prose."""

    def project_role_file(self, name, text="mine\n"):
        return self.role_file(self.project_dir / ".runwright" / "roles", name, text)

    def machine_role_file(self, name, text="mine\n"):
        return self.role_file(self.home / "roles", name, text)

    def role_file(self, folder, name, text):
        folder.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(text)

    def role_lines(self, scope):
        _, lines = self.run_doctor()
        return [line for line in lines if f" {scope}: roles: " in line]

    def test_un_override_qui_redefinit_une_section_du_core_est_un_avertissement(self):
        self.project_role_file("reviewer.override.md", "## Finish\n\nSay it your way.\n")
        self.assertEqual(["warning flownest: roles: reviewer.override.md: an override cannot redefine the core section "
                          "'Finish' -> drop that section: the core always wins"], self.role_lines("flownest"))

    def test_un_override_qui_n_a_que_ses_propres_titres_est_sain(self):
        self.project_role_file("reviewer.override.md", "## My way\n\nRead twice.\n")
        self.assertEqual(["ok      flownest: roles: 1 role file(s)"], self.role_lines("flownest"))

    def test_le_titre_se_compare_sans_casse_et_pas_dans_un_bloc_de_code(self):
        self.project_role_file("reviewer.override.md", "```\n## Decide\n```\n### FINISH\n")
        self.assertEqual(["warning flownest: roles: reviewer.override.md: an override cannot redefine the core section "
                          "'Finish' -> drop that section: the core always wins"], self.role_lines("flownest"))

    def test_la_prose_d_un_override_n_est_jamais_jugee(self):
        self.project_role_file("developer.override.md", "## Pushing\n\nAlways push your branch.\n")
        self.assertEqual(["ok      flownest: roles: 1 role file(s)"], self.role_lines("flownest"))

    def test_un_suffixe_inconnu_est_un_avertissement(self):
        self.project_role_file("developer.replace.md")
        self.assertEqual(["warning flownest: roles: developer.replace.md: unknown suffix '.replace.md' -> name it "
                          "developer.override.md, developer.extend.md or developer.md"], self.role_lines("flownest"))

    def test_deux_fichiers_qui_etendent_le_meme_role_sont_a_fusionner(self):
        self.machine_role_file("developer.md")
        self.machine_role_file("developer.extend.md")
        self.assertEqual(["warning machine: roles: developer.md and developer.extend.md both extend developer -> merge "
                          "them into developer.extend.md"], self.role_lines("machine"))


class PhilosophyTest(DoctorCase):
    """La structure de la philosophie d'une couche : noms, front matter, moments et plafond, jamais la prose."""

    def project_text(self, name, content="mine\n"):
        self.text(self.project_dir / ".runwright" / "philosophy" / name, content)

    def machine_text(self, name, content="mine\n"):
        self.text(self.home / "philosophy" / name, content)

    def text(self, path, content):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)

    def meditation(self, name, when="[red]"):
        self.project_text(f"meditations/{name}.md", f"---\nline: A line.\nwhen: {when}\n---\nWhy.\n")

    def philosophy_lines(self, scope="flownest"):
        checks, lines = self.run_doctor()
        self.assertFalse(doctor.has_failure(checks))
        return [line for line in lines if f" {scope}: philosophy: " in line]

    def test_une_regle_sans_id_dans_son_nom_est_un_avertissement(self):
        self.project_text("rules/red-test.md")
        self.assertEqual(["warning flownest: philosophy: rules/red-test.md: a rule with no id in its file name -> name "
                          "it R-<kebab-case>.md, e.g. R-red-test.md"], self.philosophy_lines())

    def test_un_moment_inconnu_est_un_avertissement(self):
        self.meditation("patience", "[later]")
        self.assertEqual(["warning flownest: philosophy: meditations/patience.md: unknown moment 'later' -> use one of: "
                          "start, scope, ask, blocked, red, report"], self.philosophy_lines())

    def test_une_meditation_sans_ligne_est_un_avertissement(self):
        self.project_text("meditations/patience.md", "---\nwhen: [red]\n---\nWhy.\n")
        self.assertEqual(["warning flownest: philosophy: meditations/patience.md: a meditation with no line -> add "
                          "'line: <one sentence>' to its front matter"], self.philosophy_lines())

    def test_un_fichier_off_n_a_pas_besoin_de_ligne(self):
        self.project_text("meditations/amor-fati.md", "---\noff: true\n---\n")
        self.assertEqual(["ok      flownest: philosophy: 0 rule(s), 1 meditation(s)"], self.philosophy_lines())

    def test_plus_de_meditations_en_vigueur_que_le_plafond_est_un_avertissement(self):
        for number in range(4):  # 9 méditations du plugin, 4 du projet
            self.meditation(f"mine-{number}")
        self.assertEqual(["warning flownest: philosophy: meditations/: 13 meditations in effect, the cap is 12 -> "
                          "remove one, or turn one off with a file of the same name holding 'off: true'"],
                         self.philosophy_lines())

    def test_le_plafond_se_compte_apres_la_fusion_sans_les_off(self):
        for number in range(4):
            self.meditation(f"mine-{number}")
        self.project_text("meditations/amor-fati.md", "---\noff: true\n---\n")
        self.assertEqual(["ok      flownest: philosophy: 0 rule(s), 5 meditation(s)"], self.philosophy_lines())

    def test_un_front_matter_mal_forme_est_un_avertissement(self):
        self.project_text("values.md", "---\nnever closed\n")
        self.assertEqual(["warning flownest: philosophy: values.md: malformed front matter -> close the block with '---' "
                          "and write each of its lines as 'key: value'"], self.philosophy_lines())

    def test_la_couche_de_la_machine_est_controlee_sous_la_machine(self):
        self.machine_text("rules/red-test.md")
        self.assertEqual(["warning machine: philosophy: rules/red-test.md: a rule with no id in its file name -> name "
                          "it R-<kebab-case>.md, e.g. R-red-test.md"], self.philosophy_lines("machine"))
        self.assertEqual(["ok      flownest: philosophy: none of its own, inherits the machine's"],
                         self.philosophy_lines())

    def test_une_couche_sans_texte_dit_qu_elle_herite_du_plugin(self):
        for scope in ("machine", "flownest"):
            with self.subTest(scope=scope):
                self.assertEqual([f"ok      {scope}: philosophy: none of its own, inherits the plugin's"],
                                 self.philosophy_lines(scope))

    def test_une_couche_qui_n_a_que_des_valeurs_ne_compte_ni_regle_ni_meditation_de_trop(self):
        self.machine_text("values.md", "Readability first.\n")
        self.assertEqual(["ok      machine: philosophy: values, 0 rule(s), 0 meditation(s)"],
                         self.philosophy_lines("machine"))

    def test_une_couche_saine_est_ok(self):
        self.project_text("values.md", "Readability first.\n")
        self.project_text("rules/R-red-test.md", "Anything at all, never judged.\n")
        self.meditation("patience")
        self.assertEqual(["ok      flownest: philosophy: values, 1 rule(s), 1 meditation(s)"], self.philosophy_lines())


class UnlistedSetTest(DoctorCase):
    """Un `AGENTS.md` qui nomme un set que `[philosophy] sets` n'a pas : ses règles ne s'appliquent pas."""

    def agents_md(self, content):
        (self.api / "AGENTS.md").write_text(content)

    def lists(self, written):
        with (self.project_dir / ".runwright" / "config.toml").open("a") as config:
            config.write(f"[philosophy]\nsets = {written}\n")

    def warning(self, name):
        return (f"warning flownest: philosophy: AGENTS.md names '{name}' but [philosophy] sets lacks it -> "
                f'add "{name}" to [philosophy] sets in .runwright/config.toml')

    def philosophy_lines(self):
        _, lines = self.run_doctor()
        return [line for line in lines if " flownest: philosophy: " in line]

    def test_un_set_nomme_et_non_liste_est_un_avertissement(self):
        self.agents_md("We do TDD.\n")
        self.lists('["clean-code"]')
        self.assertEqual([self.warning("tdd")], self.philosophy_lines())

    def test_un_set_nomme_et_liste_n_en_est_pas_un(self):
        self.agents_md("We do TDD.\n")
        self.lists('["tdd"]')
        self.assertEqual(["ok      flownest: philosophy: none of its own, inherits the plugin's"],
                         self.philosophy_lines())

    def test_clean_code_en_prose_compte_mais_pas_un_nom_de_fichier(self):
        self.agents_md("Write clean code; see test_tdd.py and docs/ux-notes.md.\n")
        self.lists("[]")
        self.assertEqual([self.warning("clean-code")], self.philosophy_lines())


class NoOrcaTest(DoctorCase):
    def test_e10_sans_orca_chaque_controle_qui_leve_est_un_echec_et_jamais_une_trace(self):
        def missing(*_, **__):
            raise RuntimeError("the orca CLI was not found on PATH")

        self.orch.terminal_alive = self.orch.check = missing
        real = doctor._probe

        def run(args, **_):
            if args[0] == "orca":
                raise FileNotFoundError(args[0])
            return mock.Mock(returncode=0, stdout=self.versions[args[0]], stderr="")

        with mock.patch("runwright.doctor.subprocess.run", side_effect=run):
            self.probe = real
            _, lines = self.run_doctor()
        self.assertIn("failing machine: tool orca: not on PATH", lines)
        for name in ("terminal first-mate", "terminal monitor", "terminal dashboard", "mailbox first-mate"):
            self.assertIn(f"failing machine: {name}: the orca CLI was not found on PATH", lines)


class GitHubDownTest(DoctorCase):
    def test_e11_github_injoignable_n_est_qu_un_avertissement(self):
        def down(project):
            raise RuntimeError("error connecting to api.github.com")

        self.host.issue_field_options = self.host.secret_names = down
        checks, lines = self.run_doctor()
        for name in ("queue field Runwright Status", "ci secrets flownest-api"):
            self.assertIn(f"warning flownest: {name}: could not check: error connecting to api.github.com", lines)
        self.assertFalse(doctor.has_failure(checks))


class CapacityTest(DoctorCase):
    def lines(self, text: str) -> list[str]:
        file = self.project_dir / ".runwright" / "config.toml"
        file.write_text(file.read_text() + text)
        _, lines = self.run_doctor()
        return [line for line in lines if ": capacity: " in line]

    def test_les_couloirs_sains_sont_dits_par_famille(self):
        self.assertEqual(["ok      flownest: capacity: building 2/10, shaping 2/10"], self.lines(""))

    def test_au_dessus_du_plafond_de_la_machine_est_en_echec(self):
        self.assertEqual(["failing flownest: capacity: capacity.building.lanes is 11 (project), above "
                          "capacity.building.machine_lanes 10 -> fix .runwright/config.toml"],
                         self.lines("[capacity.building]\nlanes = 11\n"))

    def test_la_moitie_de_la_machine_est_un_avertissement(self):
        self.assertEqual(["warning flownest: capacity: capacity.shaping.lanes is 5 (project), 50% of "
                          "capacity.shaping.machine_lanes 10: one project can take half the machine -> lower "
                          "capacity.shaping.lanes or raise machine_lanes in ~/.runwright/config.toml"],
                         self.lines("[capacity.shaping]\nlanes = 5\n"))

    def test_machine_lanes_dans_un_projet_est_en_echec(self):
        (line,) = self.lines("[capacity.shaping]\nmachine_lanes = 20\n")
        self.assertTrue(line.startswith("failing flownest: capacity: capacity.shaping.machine_lanes is set in the "
                                        "project config"), line)


class MachineWorkflowsTest(DoctorCase):
    def put(self, name, text, folder=None):
        folder = folder or self.home / "workflows"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{name}.yaml").write_text(text)

    def lines(self, scope):
        return [line for line in self.run_doctor()[1] if f" {scope}: workflows: " in line]

    def test_c5_sans_dossier_il_n_y_a_pas_de_controle_et_rien_n_est_cree(self):
        self.assertEqual([], self.lines("machine"))
        self.assertFalse((self.home / "workflows").exists())

    def test_c3_les_workflows_de_la_machine_valides_sont_ok(self):
        self.put("review-only", (ROOT / "workflows" / "quick.yaml").read_text().replace("name: quick", "name: review-only"))
        self.assertEqual(["ok      machine: workflows: 1 valid"], self.lines("machine"))

    def test_c3_un_workflow_invalide_de_la_machine_dit_son_fichier(self):
        self.put("bad", "name: bad\n")
        (line,) = self.lines("machine")
        self.assertTrue(line.startswith("failing machine: workflows: bad: "), line)
        self.assertTrue(line.endswith(f"-> fix ~/{self.home.name}/workflows/bad.yaml"), line)

    def test_c4_un_workflow_de_la_machine_n_utilise_pas_une_action_de_projet(self):
        """`reindex` n'est déclarée que par `flownest` : la machine le refuse et dit où le mettre."""
        file = self.project_dir / ".runwright" / "config.toml"
        file.write_text(file.read_text() + '[actions.reindex]\nrun = "echo"\n')
        self.put("shared", "name: shared\nfamily: building\ninput: issue\nstart: index\nnodes:\n  index:\n"
                           "    action: reindex\n    on:\n      ok: done\n")
        (line,) = self.lines("machine")
        self.assertEqual("failing machine: workflows: shared: line 7: unknown action 'reindex' in node 'index' -> "
                         "move it to the project's .runwright/workflows/ or declare the action in "
                         "~/.runwright/config.toml", line)

    def test_le_projet_ne_controle_que_ses_propres_workflows(self):
        self.put("bad", "name: bad\n")  # un fichier de la machine invalide n'est pas celui du projet
        self.assertEqual(["ok      flownest: workflows: no project workflow"], self.lines("flownest"))
        self.put("mine", (ROOT / "workflows" / "quick.yaml").read_text().replace("name: quick", "name: mine"),
                 self.project_dir / ".runwright" / "workflows")
        self.assertEqual(["ok      flownest: workflows: 1 valid"], self.lines("flownest"))


class TriggersTest(DoctorCase):
    def lines(self, text: str, alias: str = "flownest") -> list[str]:
        file = self.project_dir / ".runwright" / "config.toml"
        file.write_text(file.read_text() + text)
        _, lines = self.run_doctor()
        return [line for line in lines if f"{alias}: triggers: " in line]

    def test_c4_une_table_saine_est_ok(self):
        self.assertEqual(["ok      flownest: triggers: 10 cells"], self.lines(""))

    def test_c1_un_workflow_de_la_machine_n_est_pas_inconnu(self):
        (self.home / "workflows").mkdir(parents=True)
        (self.home / "workflows" / "review-only.yaml").write_text("name: review-only\n")
        self.assertEqual(["ok      flownest: triggers: 11 cells"], self.lines('[triggers]\n"ready.Task.small" = "review-only"\n'))

    def test_c4_un_workflow_inconnu_est_en_echec(self):
        self.assertEqual(['failing flownest: triggers: unknown workflow \'biuld\' in [triggers] "ready.Task.large" (project) '
                          '-> fix .runwright/config.toml'], self.lines('[triggers]\n"ready.Task.large" = "biuld"\n'))

    def test_c1_une_cellule_sur_un_statut_interne_est_en_echec(self):
        self.assertEqual(['failing flownest: triggers: [triggers] "qualified.Opportunity" (project): \'qualified\' is an internal '
                          "status, set by the runs; only director statuses trigger (proposed, ready, rework) "
                          "-> fix .runwright/config.toml"], self.lines('[triggers]\n"qualified.Opportunity" = "shape"\n'))

    def test_c4_un_projet_casse_n_empeche_pas_de_controler_le_suivant(self):
        other = self.add_project("other", "acme/other")
        self.project_dir.joinpath(".runwright", "config.toml").write_text(
            'project = "FlowNestFR/flownest"\n[launch.by_size]\nsmall = "quick"\n')
        _, lines = self.run_doctor()
        self.assertTrue(any(line.startswith("failing flownest: triggers: [launch.by_type] and [launch.by_size] are replaced")
                            for line in lines), lines)
        self.assertIn("ok      other: triggers: 10 cells", lines)


class DirectorStatusesTest(DoctorCase):
    WARNING_LINE = ("warning flownest: director statuses: status 'to-spike' is in [queue] director but not an option of "
                    "the field 'Runwright Status': add it in the field's settings")

    def lines(self, text: str) -> list[str]:
        file = self.project_dir / ".runwright" / "config.toml"
        file.write_text(file.read_text() + text)
        _, lines = self.run_doctor()
        return [line for line in lines if "flownest: director statuses" in line]

    def test_c2_un_statut_du_director_absent_du_champ_est_un_avertissement(self):
        self.assertEqual([self.WARNING_LINE], self.lines('[queue]\ndirector = ["to-spike"]\n'))

    def test_c2_avec_l_option_du_champ_il_n_y_a_pas_de_ligne_en_plus(self):
        self.host.issue_fields[PROJECT]["Runwright Status"].append("to-spike")
        self.assertEqual([], self.lines('[queue]\ndirector = ["to-spike"]\n'))

    def test_c4_sans_l_option_rework_le_plugin_avertit_exactement(self):
        self.host.issue_fields[PROJECT]["Runwright Status"].remove("rework")
        self.assertEqual(["warning flownest: director statuses: status 'rework' is in [queue] director but not an option "
                          "of the field 'Runwright Status': add it in the field's settings"], self.lines(""))

    def test_c2_sans_statut_ajoute_il_n_y_a_pas_de_ligne(self):
        self.assertEqual([], self.lines(""))


class BranchesTest(DoctorCase):
    def test_c5_un_prefixe_invalide_est_en_echec_avec_la_cle_la_valeur_et_la_couche(self):
        file = self.project_dir / ".runwright" / "config.toml"
        file.write_text(file.read_text() + '[branches]\nBug = "my fix"\n')
        checks, lines = self.run_doctor()
        self.assertIn('failing flownest: branches: invalid branch prefix "my fix" for branches.Bug (project): '
                      "use letters, digits, '.', '_', '-' or an inner '/' -> fix [branches] in that layer's config", lines)
        self.assertTrue(doctor.has_failure(checks))


if __name__ == "__main__":
    unittest.main()
