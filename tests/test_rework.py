"""Tests du retour du director (`rework`, issue #118, ADR 0001 décision 5) : le workflow rejoué, ses commentaires comme consigne,
le refus sans run précédent et la réponse à un run qui attend."""

from datetime import datetime, timedelta

from runwright import building, launch as launching, monitor, rework
from runwright.ports.code_host import IssueComment
from tests.test_building import PROJECT, BuildingCase

STATUS = "Runwright Status"
FAMILIES = {"qualify": "shaping", "build": "building", "strict-quick": "building", "heal": "building"}


def shifted(at: str, seconds: int) -> str:
    """L'instant `at` décalé, écrit comme GitHub (à la seconde, sans millisecondes)."""
    return (datetime.fromisoformat(at) + timedelta(seconds=seconds)).strftime("%Y-%m-%dT%H:%M:%SZ")


class ReworkCase(BuildingCase):
    def past_run(self, number, workflow, status="done", **changes) -> str:
        """Un run fini de l'issue, avec son `run_finished` ; rend l'id."""
        run_id = f"{workflow}-{number}-{status}"
        self.store.save_run({"id": run_id, "workflow": workflow, "family": FAMILIES[workflow], "project": PROJECT,
                             "issue": number, "node": "code", "status": status, "context": {}, **changes})
        self.store.append(run_id, "run_finished", "code", {"status": status})
        return run_id

    def ended(self, run_id) -> str:
        return self.store.events(run_id, "run_finished")[-1]["at"]

    def comment_after(self, run_id, body, number, seconds=2, author="director"):
        self.host.add_comment(PROJECT, number, body, shifted(self.ended(run_id), seconds), author)

    def rework(self, number, **kwargs):
        self.host.add_issue(PROJECT, number, **{"fields": {}, **kwargs})
        self.host.set_field(PROJECT, number, STATUS, "rework")

    def instructions_of(self, line) -> dict:
        run_id = line.split()[1]
        return self.store.load_run(run_id)["context"].get("instructions", {})


class ReplayTest(ReworkCase):
    def test_c1_une_opportunity_rejoue_qualify_avec_le_commentaire_du_director(self):
        self.rework(80, type="Opportunity")
        run_id = self.past_run(80, "qualify")
        self.comment_after(run_id, "the value is for the director, not the captain", 80)
        (found,) = building.triggered_issues(self.ports, self.config, PROJECT)
        self.assertEqual((80, "qualify", "shaping"), (found.issue.number, found.route.workflow, found.family))
        (line,) = self.next_lines()
        self.assertRegex(line, rf"^launched qualify-80-\w+ \(qualify: rework of {run_id}; triggers rework\.\*, plugin\)$")
        self.assertIn("the value is for the director, not the captain", self.instructions_of(line)["draft"])

    def test_c1_une_task_dont_le_build_a_echoue_repart_en_build_avec_le_commentaire(self):
        self.rework(81, type="Task")
        run_id = self.past_run(81, "build", "failed")
        self.comment_after(run_id, "use the existing helper", 81)
        (line,) = self.next_lines()
        self.assertRegex(line, r"^launched build-81-\w+ \(build: rework of build-81-failed; ")
        self.assertIn("use the existing helper", self.instructions_of(line)["plan"])
        self.assertIn("The director sent #81 back (rework)", self.instructions_of(line)["plan"])

    def test_c1_seuls_les_commentaires_apres_la_fin_du_run_comptent_quel_que_soit_l_auteur(self):
        self.rework(81, type="Task")
        run_id = self.past_run(81, "build", "failed")
        self.comment_after(run_id, "the run's own report", 81, seconds=-2, author="same-account")
        self.comment_after(run_id, "go on with this", 81, seconds=2, author="same-account")
        (line,) = self.next_lines()
        text = self.instructions_of(line)["plan"]
        self.assertIn("same-account at ", text)
        self.assertIn("go on with this", text)
        self.assertNotIn("the run's own report", text)

    def test_c1_sans_commentaire_depuis_le_run_la_consigne_dit_de_relire_l_issue(self):
        self.rework(81, type="Task")
        run_id = self.past_run(81, "build", "failed")
        self.comment_after(run_id, "old", 81, seconds=-5)
        (line,) = self.next_lines()
        self.assertEqual("The director sent #81 back (rework) with no new comment on the issue: "
                         "read the issue again and redo the work.", self.instructions_of(line)["plan"])

    def test_c1_une_cellule_du_projet_qui_nomme_un_workflow_le_lance_avec_les_commentaires(self):
        self.config["triggers"] = {**self.config["triggers"], "rework.Task": "build"}
        self.rework(81, type="Task")
        run_id = self.past_run(81, "strict-quick")
        self.comment_after(run_id, "redo it properly", 81)
        (line,) = self.next_lines()
        self.assertRegex(line, r"^launched build-81-\w+ \(build: triggers rework\.Task")
        self.assertIn("redo it properly", self.instructions_of(line)["plan"])

    def test_c1_le_workflow_du_bloc_ne_remplace_pas_last(self):
        self.rework(81, type="Task", body='```toml # runwright\nworkflow = "heal"\n```')
        self.past_run(81, "build", "failed")
        (line,) = self.next_lines()
        self.assertRegex(line, r"^launched build-81-\w+ \(build: rework of build-81-failed; triggers rework\.\*, plugin\)$")

    def test_c1_un_run_parque_se_reprend_avec_le_commentaire(self):
        self.rework(82, type="Task")
        run_id = launching.launch(self.ports, self.config, "build", PROJECT, 82)
        state = self.store.load_run(run_id)
        self.store.save_run({**state, "status": "parked", "node": "code"})
        self.store.append(run_id, "run_finished", "code", {"status": "parked"})
        self.comment_after(run_id, "merge it after the rebase", 82)
        self.host.set_field(PROJECT, 82, STATUS, "rework")
        self.assertEqual([f"resumed {run_id} at code"], self.next_lines())
        self.assertIn("merge it after the rebase", self.store.load_run(run_id)["context"]["instructions"]["code"])


class CommentsSinceTest(ReworkCase):
    def test_c1_un_run_sans_evenement_garde_tous_les_commentaires(self):
        self.host.add_comment(PROJECT, 1, "first", "2026-12-01T10:00:00Z")
        self.assertEqual(["first"], [c.body for c in rework.comments_since(self.host, PROJECT, 1, None)])

    def test_c1_les_instants_se_comparent_en_dates_pas_en_texte(self):
        """Le store écrit des millisecondes, GitHub non : « 10:00:00Z » > « 10:00:00.500Z » en texte, pas en date."""
        self.host.add_comment(PROJECT, 1, "before", "2026-12-01T10:00:00Z")
        self.host.add_comment(PROJECT, 1, "after", "2026-12-01T10:00:01Z")
        found = rework.comments_since(self.host, PROJECT, 1, "2026-12-01T10:00:00.500Z")
        self.assertEqual(["after"], [c.body for c in found])

    def test_c1_le_fake_garde_ce_qui_est_commente_par_comment(self):
        self.host.comment(PROJECT, 1, "report")
        (found,) = self.host.issue_comments(PROJECT, 1)
        self.assertIsInstance(found, IssueComment)
        self.assertEqual("report", found.body)


class NoPreviousRunTest(ReworkCase):
    def test_c2_un_rework_sans_run_ne_lance_rien_et_le_dit(self):
        self.rework(83, type="Task")
        (found,) = building.triggered_issues(self.ports, self.config, PROJECT)
        self.assertEqual(("last", "building"), (found.route.workflow, found.family))
        self.assertEqual(["waiting: rework on #83: no previous run to rework"], self.next_lines(83))
        self.assertEqual([], self.store.runs(PROJECT))
        self.assertEqual("rework", self.host.issues[(PROJECT, 83)].fields[STATUS])


class WaitingRunTest(ReworkCase):
    """Un run vivant qui attend : le director met l'issue en `rework`, le monitor répond avec ses commentaires."""

    def waiting(self, number, cause, workflow="build", family="building") -> str:
        run_id = f"{workflow}-{number}-live"
        self.store.save_run({"id": run_id, "workflow": workflow, "family": family, "project": PROJECT, "issue": number,
                             "node": "merge_gate", "status": "escalated", "passes": {"merge_gate": 1}, "context": {},
                             "waiting": {"units": [], "escalation": {"cause": cause}}})
        self.store.append(run_id, "escalation", "merge_gate", {"cause": cause, "to": "first-mate"})
        return run_id

    def at_wait(self, run_id, seconds=2) -> str:
        return shifted(self.store.events(run_id, "escalation")[-1]["at"], seconds)

    def sent(self, run_id) -> list[dict]:
        return [message.body for message in self.orch.messages_to(f"run:{run_id}", "remedy")]

    def tick(self) -> list[str]:
        return monitor.watch_runs(self.ports, lambda pid: True, self.config)

    def status(self, number) -> str:
        return self.host.issues[(PROJECT, number)].fields.get(STATUS)

    def test_c3_un_gate_qui_attend_recoit_les_commentaires_en_revise_une_seule_fois(self):
        self.rework(84, type="Task")
        run_id = self.waiting(84, "gate.merge")
        self.host.add_comment(PROJECT, 84, "squash the commits", self.at_wait(run_id))
        self.assertEqual([f"sent the director's rework to run:{run_id} (revise)", f"marked {PROJECT}#84 'running'"], self.tick())
        (remedy,) = self.sent(run_id)
        self.assertEqual("revise", remedy["remedy"])
        self.assertIn("squash the commits", remedy["instruction"])
        self.assertEqual("running", self.status(84))
        self.assertEqual([], self.tick())  # le run n'a pas lu le remède : ni nouvel envoi, ni to-approve
        self.assertEqual(1, len(self.sent(run_id)))
        self.assertEqual("running", self.status(84))
        self.assertEqual(["waiting"], [line.split(":")[0] for line in self.next_lines(84)])

    def test_c3_un_blocage_repart_avec_le_commentaire_et_une_question_recoit_sa_reponse(self):
        for number, cause, expected in ((85, "developer.blocked", "retry"), (86, "question", "answer")):
            with self.subTest(cause=cause):
                self.rework(number, type="Task")
                run_id = self.waiting(number, cause)
                self.host.add_comment(PROJECT, number, "use the v2 endpoint", self.at_wait(run_id))
                self.tick()
                (remedy,) = self.sent(run_id)
                self.assertEqual(expected, remedy["remedy"])
                self.assertIn("use the v2 endpoint", remedy["instruction" if expected == "retry" else "answer"])
                self.tick()
                self.assertEqual(1, len(self.sent(run_id)))
                self.assertEqual("running", self.status(number))

    def test_c3_un_commentaire_d_avant_l_escalade_n_est_pas_porte(self):
        self.rework(84, type="Task")
        run_id = self.waiting(84, "gate.merge")
        self.host.add_comment(PROJECT, 84, "an old remark", self.at_wait(run_id, -5))
        self.tick()
        (remedy,) = self.sent(run_id)
        self.assertNotIn("an old remark", remedy["instruction"])
        self.assertIn("with no new comment", remedy["instruction"])

    def test_c3_un_run_de_shaping_qui_attend_est_aussi_repondu(self):
        self.rework(80, type="Opportunity")
        run_id = self.waiting(80, "gate.ready", "qualify", "shaping")
        self.host.add_comment(PROJECT, 80, "rather medium", self.at_wait(run_id))
        self.tick()
        (remedy,) = self.sent(run_id)
        self.assertEqual("revise", remedy["remedy"])

    def test_c3_un_run_qui_tourne_n_est_pas_touche(self):
        self.rework(84, type="Task")
        self.store.save_run({"id": "build-84-live", "workflow": "build", "family": "building", "project": PROJECT,
                             "issue": 84, "node": "code", "status": "running", "context": {}})
        self.assertEqual([], self.tick())
        self.assertEqual([], self.sent("build-84-live"))

    def test_c3_sans_rework_un_gate_qui_attend_reste_to_approve(self):
        self.host.add_issue(PROJECT, 84, type="Task", fields={STATUS: "running"})
        run_id = self.waiting(84, "gate.merge")
        self.tick()
        self.assertEqual([], self.sent(run_id))
        self.assertEqual("to-approve", self.status(84))
