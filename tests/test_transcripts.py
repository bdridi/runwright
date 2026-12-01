"""Tests de la lecture des journaux de Claude Code : sessions, premier prompt, réponses, instants."""

import json
import os
import tempfile
import unittest
from pathlib import Path

from runwright import transcripts


def user(text, at="2026-12-01T10:00:00Z"):
    return {"type": "user", "timestamp": at, "message": {"role": "user", "content": text}}


def tool_result(text, at):
    return {"type": "user", "timestamp": at,
            "message": {"role": "user", "content": [{"type": "tool_result", "content": text}]}}


def answer(message_id, at, model="claude-sonnet-5-5", output=10, speed="standard"):
    usage = {"input_tokens": 1, "output_tokens": output, "cache_read_input_tokens": 100, "speed": speed}
    return {"type": "assistant", "timestamp": at, "message": {"id": message_id, "model": model, "usage": usage}}


def write_journal(path: Path, records) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(record) + "\n" for record in records))
    return path


class TranscriptsTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())

    def test_le_dossier_d_un_chemin_remplace_tout_sauf_lettres_et_chiffres(self):
        self.assertEqual(transcripts.folder_name("/Users/me/.runwright"), "-Users-me--runwright")
        self.assertEqual(transcripts.folder_name("/w/flownest-specs"), "-w-flownest-specs")

    def test_les_journaux_recents_d_un_dossier_seulement(self):
        old = write_journal(self.root / "-a" / "old.jsonl", [user("x")])
        new = write_journal(self.root / "-a" / "new.jsonl", [user("y")])
        write_journal(self.root / "-a" / "new" / "subagents" / "s.jsonl", [user("z")])
        os.utime(old, (1_000, 1_000))
        self.assertEqual(transcripts.journals(self.root, since=2_000), [new])

    def test_le_premier_prompt_est_le_premier_message_de_l_utilisateur(self):
        path = write_journal(self.root / "-a" / "s.jsonl", [
            {"type": "summary"}, user([{"type": "text", "text": "Load the skill"}]), user("later")])
        self.assertEqual(transcripts.first_prompt(path), "Load the skill")

    def test_un_journal_sans_message_n_a_pas_encore_de_premier_prompt(self):
        self.assertIsNone(transcripts.first_prompt(write_journal(self.root / "-a" / "s.jsonl", [{"type": "summary"}])))

    def test_une_reponse_ecrite_sur_plusieurs_lignes_compte_une_fois_la_derniere(self):
        path = write_journal(self.root / "-a" / "s.jsonl", [
            answer("m1", "2026-12-01T10:00:01Z", output=5), answer("m1", "2026-12-01T10:00:02Z", output=50),
            answer("m2", "2026-12-01T10:00:03Z"), answer("syn", "2026-12-01T10:00:04Z", model="<synthetic>")])
        found = transcripts.responses(path)
        self.assertEqual([(r["id"], r["usage"]["output_tokens"]) for r in found], [("m1", 50), ("m2", 10)])
        self.assertEqual(found[0]["speed"], "standard")

    def test_les_sous_agents_d_une_session_sont_comptes_avec_elle(self):
        path = write_journal(self.root / "-a" / "s.jsonl", [answer("m1", "2026-12-01T10:00:01Z")])
        write_journal(self.root / "-a" / "s" / "subagents" / "agent-1.jsonl", [answer("m9", "2026-12-01T10:00:05Z")])
        self.assertEqual([r["id"] for r in transcripts.responses(path)], ["m1", "m9"])

    def test_les_marques_d_un_motif_dans_les_resultats_d_outil(self):
        path = write_journal(self.root / "-a" / "s.jsonl", [
            tool_result("Workspace shape-1 on branch runwright/x", "2026-12-01T10:00:00Z"),
            answer("m1", "2026-12-01T10:10:00Z"),
            tool_result("Run shape-1 done. Published 1 issue(s):", "2026-12-01T10:30:00Z")])
        self.assertEqual(transcripts.marks(path, r"Run (\S+) done\."), [("2026-12-01T10:30:00Z", "shape-1")])
        self.assertEqual(transcripts.marks(path, r"Run (\S+) failed"), [])


if __name__ == "__main__":
    unittest.main()
