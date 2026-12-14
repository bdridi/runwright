"""Tests of filing an ordinary issue (`runwright file-issue` without an observation): every type."""

from runwright import defects, filing, issue_block
from tests.test_defects import NOW, RUNWRIGHT, DefectCase, refuse_trust


class TestOrdinaryFiling(DefectCase):
    def plain(self, **changes):
        fields = {"project": RUNWRIGHT, "type": "Opportunity", "title": "Dark mode", "body": "I want it dark."}
        return filing.file_plain(self.ports, self.config, filing.Plain(**{**fields, **changes}), NOW)

    def test_each_type_is_filed_proposed_with_the_director_s_words(self):
        for kind in [t for t in filing.TYPES if t not in filing.UNQUEUED]:
            line = self.plain(type=kind, title=f"A {kind}")
            issue = self.host.find_issue_by_title(RUNWRIGHT, f"A {kind}")
            self.assertTrue(line.startswith(f"Filed #{issue.number} ({kind}, proposed)"), line)
            self.assertEqual((issue.type, issue.labels), (kind, ["filed-by:first-mate"]))
            self.assertTrue(issue.body.startswith("I want it dark.\n\n## Context"), issue.body)
            self.assertIn("- Filed by: first-mate", issue.body)
            self.assertEqual(issue.fields["Runwright Status"], "proposed")

    def test_a_body_ending_with_a_context_section_gets_the_lines_in_it(self):
        self.plain(body="Problem.\n\n## Context\n\n- Journey: onboarding")
        body = self.only_issue().body
        self.assertEqual(body.count("## Context"), 1, body)
        self.assertTrue(body.startswith("Problem.\n\n## Context\n\n- Journey: onboarding\n- Filed by: first-mate\n- Runwright: "), body)

    def test_a_context_section_followed_by_another_gets_the_footer_as_before(self):
        self.plain(body="## Context\n\n- a\n\n## Other\n\nx")
        body = self.only_issue().body
        self.assertEqual(body.count("## Context"), 2, body)
        self.assertIn("## Other\n\nx\n\n## Context\n\n- Filed by: first-mate", body)

    def test_labels_are_given_at_creation_next_to_the_source_label(self):
        self.plain(labels=["journey:x", "capability:y"])
        self.assertEqual(self.only_issue().labels, ["journey:x", "capability:y", "filed-by:first-mate"])

    def test_an_unknown_label_files_nothing(self):
        self.host.repo_labels[RUNWRIGHT] = {"journey:x"}
        with self.assertRaises(KeyError):
            self.plain(labels=["journey:x", "nope"])
        self.assertEqual(self.host.issues, {})

    def test_an_unknown_prefixed_label_files_nothing(self):
        self.host.repo_labels[RUNWRIGHT] = {"journey:x"}
        with self.assertRaises(KeyError):
            self.plain(labels=["journey:unknown"])
        self.assertEqual(self.host.issues, {})

    def test_state_size_milestone_and_trust_are_set(self):
        self.plain(state="ready", size="large", milestone="v1", trust="supervised", caller="captain:acme/app:v1")
        issue = self.only_issue()
        self.assertEqual((issue.fields["Runwright Status"], issue.fields["Runwright Size"], issue.milestone), ("ready", "large", "v1"))
        self.assertEqual((issue.fields["Runwright Trust"], issue_block.read(issue.body)), ("supervised", {}))
        self.assertEqual(issue.labels, ["filed-by:captain"])

    def test_the_trust_is_never_looser(self):
        self.config["trust"] = {**self.config.get("trust", {}), "default": "review"}
        with self.assertRaises(defects.DefectRefused):
            self.plain(trust="full")

    def test_the_journal_keeps_the_filing(self):
        self.plain()
        [event] = self.store.events(f"defects:{RUNWRIGHT}", "issue_filed")
        self.assertEqual((event["data"]["type"], event["data"]["state"], event["data"]["by"]),
                         ("Opportunity", "proposed", "first-mate"))

    def test_an_idea_and_a_need_are_filed_and_an_unknown_type_names_them(self):
        for kind in ("Idea", "Need"):
            self.assertIn(f"({kind}, no status)", self.plain(type=kind, title=f"A {kind}"))
        with self.assertRaisesRegex(defects.DefectRefused, "Opportunity, Idea, Need, Spike"):
            self.plain(type="Wish")

    def test_an_idea_and_a_need_have_no_status_by_default(self):
        self.plain(type="Need", title="N")
        issue = self.only_issue()
        self.assertNotIn("Runwright Status", issue.fields)
        self.assertEqual(self.store.events(f"defects:{RUNWRIGHT}", "issue_filed")[0]["data"]["state"], "none")

    def test_status_none_files_a_feature_with_no_status_but_keeps_the_trust(self):
        line = self.plain(type="Feature", state="none", trust="supervised")
        issue = self.only_issue()
        self.assertNotIn("Runwright Status", issue.fields)
        self.assertEqual(issue.fields["Runwright Trust"], "supervised")
        self.assertIn("(Feature, no status)", line)

    def test_an_explicit_status_wins_on_a_need(self):
        self.plain(type="Need", state="proposed")
        self.assertEqual(self.only_issue().fields["Runwright Status"], "proposed")

    def test_the_product_files_as_itself(self):
        self.plain(type="Need", caller="product")
        issue = self.only_issue()
        self.assertEqual(issue.labels, ["filed-by:product"])
        self.assertIn("- Filed by: product", issue.body)

    def test_without_a_title_it_is_refused(self):
        with self.assertRaises(defects.DefectRefused):
            self.plain(title=" ")

    def test_the_trust_is_set_before_the_status(self):
        self.plain(state="ready", trust="supervised")
        written = [call[3] for call in self.host.calls if call[0] == "set_field"]
        self.assertLess(written.index("Runwright Trust"), written.index("Runwright Status"))

    def test_a_renamed_and_missing_trust_field_does_not_leave_ready(self):
        self.config["fields"] = {**self.config.get("fields", {}), "trust": "Autonomy"}
        line = self.plain(state="ready", trust="supervised")
        self.assertEqual(self.only_issue().fields["Runwright Status"], "proposed")
        self.assertIn("cannot set 'Autonomy': no such field", line)

    def test_without_its_trust_an_issue_is_not_ready(self):
        refuse_trust(self.host)
        line = self.plain(state="ready", trust="supervised")
        self.assertEqual(self.only_issue().fields["Runwright Status"], "proposed")
        self.assertIn("(Opportunity, proposed)", line)
        self.assertIn("cannot set 'Runwright Trust'", line)
        [event] = self.store.events(f"defects:{RUNWRIGHT}", "issue_filed")
        self.assertEqual(event["data"]["state"], "proposed")
