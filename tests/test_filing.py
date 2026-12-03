"""Tests du dépôt d'une issue ordinaire (`runwright file-issue` sans observation) : tous les types."""

from runwright import defects, filing, issue_block
from tests.test_defects import NOW, RUNWRIGHT, DefectCase, refuse_trust


class TestDepotOrdinaire(DefectCase):
    def plain(self, **changes):
        fields = {"project": RUNWRIGHT, "type": "Opportunity", "title": "Dark mode", "body": "I want it dark."}
        return filing.file_plain(self.ports, self.config, filing.Plain(**{**fields, **changes}), NOW)

    def test_chaque_type_est_depose_proposed_avec_les_mots_du_director(self):
        for kind in filing.TYPES:
            line = self.plain(type=kind, title=f"A {kind}")
            issue = self.host.find_issue_by_title(RUNWRIGHT, f"A {kind}")
            self.assertTrue(line.startswith(f"Filed #{issue.number} ({kind}, proposed)"), line)
            self.assertEqual((issue.type, issue.labels), (kind, ["filed-by:first-mate"]))
            self.assertTrue(issue.body.startswith("I want it dark.\n\n## Context"), issue.body)
            self.assertIn("- Filed by: first-mate", issue.body)
            self.assertEqual(issue.fields["Runwright: Status"], "proposed")

    def test_etat_taille_milestone_et_confiance_sont_poses(self):
        self.plain(state="ready", size="large", milestone="v1", trust="supervised", caller="captain:acme/app:v1")
        issue = self.only_issue()
        self.assertEqual((issue.fields["Runwright: Status"], issue.fields["Runwright: Size"], issue.milestone), ("ready", "large", "v1"))
        self.assertEqual((issue.fields["Runwright: Trust"], issue_block.read(issue.body)), ("supervised", {}))
        self.assertEqual(issue.labels, ["filed-by:captain"])

    def test_la_confiance_n_est_jamais_plus_lache(self):
        self.config["trust"] = {**self.config.get("trust", {}), "default": "review"}
        with self.assertRaises(defects.DefectRefused):
            self.plain(trust="full")

    def test_le_journal_garde_le_depot(self):
        self.plain()
        [event] = self.store.events(f"defects:{RUNWRIGHT}", "issue_filed")
        self.assertEqual((event["data"]["type"], event["data"]["state"], event["data"]["by"]),
                         ("Opportunity", "proposed", "first-mate"))

    def test_sans_titre_c_est_refuse(self):
        with self.assertRaises(defects.DefectRefused):
            self.plain(title=" ")

    def test_la_confiance_est_posee_avant_le_statut(self):
        self.plain(state="ready", trust="supervised")
        written = [call[3] for call in self.host.calls if call[0] == "set_field"]
        self.assertLess(written.index("Runwright: Trust"), written.index("Runwright: Status"))

    def test_un_champ_de_confiance_renomme_et_absent_ne_laisse_pas_ready(self):
        self.config["fields"] = {**self.config.get("fields", {}), "trust": "Autonomy"}
        line = self.plain(state="ready", trust="supervised")
        self.assertEqual(self.only_issue().fields["Runwright: Status"], "proposed")
        self.assertIn("cannot set 'Autonomy': no such field", line)

    def test_sans_sa_confiance_une_issue_n_est_pas_ready(self):
        refuse_trust(self.host)
        line = self.plain(state="ready", trust="supervised")
        self.assertEqual(self.only_issue().fields["Runwright: Status"], "proposed")
        self.assertIn("(Opportunity, proposed)", line)
        self.assertIn("cannot set 'Runwright: Trust'", line)
        [event] = self.store.events(f"defects:{RUNWRIGHT}", "issue_filed")
        self.assertEqual(event["data"]["state"], "proposed")
