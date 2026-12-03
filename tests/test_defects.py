"""Tests du dépôt d'un défaut (`runwright file-issue`) : signature, dédoublonnage, récidive, gabarit, file, disjoncteur."""

import tomllib
import unittest
from datetime import datetime, timezone
from pathlib import Path

from runwright import defects, issue_block
from runwright.adapters.fake_code_host import FakeCodeHost
from runwright.adapters.fake_orchestrator import FakeOrchestrator
from runwright.adapters.sqlite_store import SqliteStore
from runwright.engine import Ports

ROOT = Path(__file__).resolve().parent.parent
RUNWRIGHT = "bdridi/runwright"
NOW = datetime(2026, 12, 2, 10, tzinfo=timezone.utc)
RELEASE = "# Release notes\n\n## 0.8.1\n\n- fix (#5)\n\n## 0.8.0\n\n- other (#4)\n"


def refuse_trust(host) -> None:
    """Le champ de confiance refuse toute écriture ; les autres champs répondent."""
    write = host.set_field

    def set_field(project, number, name, value):
        if name == "Runwright: Trust":
            raise RuntimeError("no option")
        write(project, number, name, value)

    host.set_field = set_field


class DefectCase(unittest.TestCase):
    def setUp(self):
        self.config = tomllib.loads((ROOT / "config" / "default.toml").read_text())
        self.host, self.store = FakeCodeHost(), SqliteStore(":memory:")
        self.addCleanup(self.store.close)
        self.ports = Ports(self.host, FakeOrchestrator(), self.store, self.config)

    def defect(self, **changes):
        fields = {"project": RUNWRIGHT, "type": "Bug", "title": "proof returns ok in 2 ms",
                  "observation": "The proof node returned ok without running.", "recommendation": "Escalate instead."}
        return defects.Defect(**{**fields, **changes})

    def file(self, **changes):
        return defects.file_issue(self.ports, self.config, self.defect(**changes), RELEASE, NOW)

    def escalated_run(self, version="0.8.0"):
        self.store.save_run({"id": "build-44-ab12", "workflow": "build", "family": "building", "project": "acme/app",
                             "issue": 44, "trust": "full", "node": "code", "status": "escalated"})
        self.store.append("build-44-ab12", "run_started", None, {"workflow": "build", "version": version})
        self.store.append("build-44-ab12", "escalation", "code", {"cause": "repos.unknown", "context": "no repo"})

    def only_issue(self):
        [issue] = [i for (p, _), i in self.host.issues.items() if p == RUNWRIGHT]
        return issue


class TestDepot(DefectCase):
    def test_un_bug_est_depose_ready_avec_son_label_et_son_gabarit(self):
        self.config["queue"] = {"file_as": {"Bug": "ready"}}
        line = self.file()
        issue = self.only_issue()
        self.assertTrue(line.startswith(f"Filed #{issue.number} (Bug, ready)"), line)
        self.assertEqual((issue.type, issue.labels), ("Bug", [defects.LABEL, "filed-by:first-mate"]))
        self.assertEqual(issue.fields["Runwright: Status"], "ready")
        for part in ("## Observation", "## Recommendation", "- Filed by: first-mate"):
            self.assertIn(part, issue.body)

    def test_par_defaut_un_bug_d_un_projet_attend_le_oui_du_director(self):
        self.file(project="acme/app", caller="captain:acme/app:v1")
        [issue] = self.host.issues.values()
        self.assertEqual(issue.fields["Runwright: Status"], "proposed")
        self.assertIn("filed-by:captain", issue.labels)

    def test_une_task_attend_le_oui_du_director(self):
        self.file(type="Task")
        self.assertEqual(self.only_issue().fields["Runwright: Status"], "proposed")

    def test_le_run_donne_sa_signature_sa_version_et_son_journal(self):
        self.escalated_run()
        self.file(run="build-44-ab12")
        issue = self.only_issue()
        self.assertEqual(issue_block.read(issue.body)["signature"], "repos.unknown@build.code")
        self.assertEqual(issue_block.read(issue.body)["run"], "build-44-ab12")
        for part in ("- Runwright: 0.8.0", "`build-44-ab12` (build, node `code`) on acme/app#44", "`repos.unknown`"):
            self.assertIn(part, issue.body)

    def test_au_dela_du_plafond_du_jour_un_bug_arrive_proposed(self):
        self.config["defects"]["daily_ready"] = 1
        self.config["queue"] = {"file_as": {"Bug": "ready"}}
        self.file(signature="a@x.y")
        self.file(signature="b@x.y", title="another")
        states = sorted(i.fields["Runwright: Status"] for i in self.host.issues.values())
        self.assertEqual(states, ["proposed", "ready"])

    def test_refuse_un_type_inconnu_ou_une_confiance_plus_lache_que_le_defaut(self):
        with self.assertRaises(defects.DefectRefused):
            self.file(type="Feature")
        self.config["trust"]["default"] = "review"
        with self.assertRaisesRegex(defects.DefectRefused, "looser than the project's default 'review'"):
            self.file(trust="full")
        self.config["trust"]["sneaky"] = {"*": "ask", "heal": {"merge": "skip"}}
        with self.assertRaisesRegex(defects.DefectRefused, "looser"):
            self.file(trust="sneaky")
        self.file(trust="supervised")
        self.assertEqual(self.only_issue().fields["Runwright: Trust"], "supervised")
        self.assertNotIn("trust", issue_block.read(self.only_issue().body))


class TestConfianceAvantLaFile(DefectCase):
    def setUp(self):
        super().setUp()
        self.config.setdefault("queue", {})["file_as"] = {"Bug": "ready"}

    def test_la_confiance_est_posee_avant_le_statut(self):
        self.file(trust="supervised")
        written = [call[3] for call in self.host.calls if call[0] == "set_field"]
        self.assertLess(written.index("Runwright: Trust"), written.index("Runwright: Status"))

    def test_sans_sa_confiance_un_defaut_n_est_pas_ready(self):
        refuse_trust(self.host)
        line = self.file(trust="supervised")
        self.assertEqual(self.only_issue().fields["Runwright: Status"], "proposed")
        self.assertIn("(Bug, proposed)", line)
        self.assertIn("cannot set 'Runwright: Trust'", line)


class TestDedoublonnage(DefectCase):
    def test_la_meme_signature_ouverte_devient_un_commentaire(self):
        self.file(signature="repos.unknown@build.code")
        line = self.file(signature="repos.unknown@build.code", title="same again")
        self.assertIn("Seen again: commented", line)
        self.assertEqual(len(self.host.issues), 1)
        self.assertEqual(len(self.host.comments), 1)

    def test_une_issue_fermee_qui_revient_est_rouverte(self):
        self.file(signature="repos.unknown@build.code")
        issue = self.only_issue()
        issue.state = "closed"  # aucune note de release ne la cite : le correctif n'est pas connu
        self.escalated_run(version="0.9.0")
        line = self.file(run="build-44-ab12")
        self.assertIn(f"Recurred: reopened #{issue.number}", line)
        self.assertEqual(issue.state, "open")
        self.assertIn("**Recurred.**", self.host.comments[-1][2])

    def test_vu_sur_une_version_plus_ancienne_que_le_correctif_on_conseille_l_upgrade(self):
        self.host.add_issue(RUNWRIGHT, 5, "old defect", state="closed", labels=[defects.LABEL],
                            body=issue_block.write("", {"signature": "repos.unknown@build.code"}))
        self.escalated_run(version="0.8.0")
        line = self.file(run="build-44-ab12")
        self.assertIn("shipped in 0.8.1, the defect was seen on 0.8.0. Upgrade.", line)
        self.assertEqual(self.host.issues[(RUNWRIGHT, 5)].state, "closed")


class TestNotes(unittest.TestCase):
    def test_la_premiere_version_qui_cite_l_issue_porte_le_correctif(self):
        text = "## 0.9.0\n\n- again #12\n\n## 0.8.2\n\n- fix (#12)\n\n## 0.8.1\n\n- #120 is not #12x\n"
        self.assertEqual(defects.fixed_in(text, 12), "0.8.2")
        self.assertIsNone(defects.fixed_in(text, 7))


if __name__ == "__main__":
    unittest.main()
