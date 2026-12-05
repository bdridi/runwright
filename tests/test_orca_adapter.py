"""Tests de l'adapter Orca avec un runner factice : commandes construites et sorties JSON lues."""

import contextlib
import io
import json
import tempfile
import threading
import unittest
from pathlib import Path

from runwright.adapters.orca import Orca, OrcaError, caller_env, decode_message, encode_message


class FauxRunner:
    """Enregistre les commandes ; répond par la première réponse dont le préfixe correspond."""

    def __init__(self, answers=None):
        self.calls = []
        self.answers = answers or {}

    def __call__(self, args, input=None):
        self.calls.append((list(args), input))
        for prefix, answer in self.answers.items():
            if " ".join(args).startswith(prefix):
                if isinstance(answer, Exception):
                    raise answer
                return answer if isinstance(answer, str) else json.dumps(answer)
        return "{}"

    def last(self):
        return self.calls[-1][0]


class OrcaAdapterTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.boxes = str(Path(self.dir.name) / "boxes.json")

    def orca(self, answers=None):
        self.runner = FauxRunner(answers)
        return Orca(self.runner, boxes_path=self.boxes)

    def test_une_boite_de_run_cree_une_run_orca_sans_terminal(self):
        orca = self.orca({"orchestration run-create": {"result": {"run": {"id": "run_abc"}}}})
        orca.open_box("run:r1", "Run r1")
        self.assertEqual(self.runner.last(), ["orchestration", "run-create", "--objective", "Run r1", "--json"])
        self.assertEqual(json.loads(Path(self.boxes).read_text())["boxes"], {"run:r1": {"run": "run_abc"}})

    def test_une_boite_nommee_cree_un_terminal_puis_une_run_liee(self):
        orca = self.orca({"terminal create": {"result": {"terminal": {"handle": "term_9"}}},
                          "orchestration run-create": {"result": {"id": "run_fm"}}})
        orca.open_box("first-mate", "First mate")
        self.assertEqual(self.runner.calls[0][0], ["terminal", "create", "--title", "First mate",
                                                   "--worktree", f"path:{self.dir.name}", "--json"])
        self.assertEqual(self.runner.last(), ["orchestration", "run-create", "--objective", "First mate",
                                              "--from", "term_9", "--json"])

    def test_une_boite_nommee_ratee_ferme_son_terminal_et_n_est_pas_retenue(self):
        orca = self.orca({"terminal create": {"result": {"terminal": {"handle": "term_9"}}},
                          "orchestration run-create": OrcaError("consumer_fenced")})
        with self.assertRaises(OrcaError):
            orca.open_box("first-mate", "First mate")
        self.assertEqual(self.runner.last(), ["terminal", "close", "--terminal", "term_9", "--json"])
        self.assertFalse(Path(self.boxes).exists() and "first-mate" in Path(self.boxes).read_text())

    def test_une_commande_qui_nomme_son_appelant_ne_porte_pas_l_identite_de_la_session_agent(self):
        session = {"PATH": "/bin", "ORCA_AGENT_SESSION_ID": "s1", "ORCA_AGENT_SESSION_SPAWN_TOKEN": "t",
                   "ORCA_STRUCTURED_SESSION": "1"}
        self.assertEqual(caller_env(["orchestration", "run-create", "--from", "term_9"], session), {"PATH": "/bin"})
        self.assertEqual(caller_env(["orchestration", "check", "--terminal", "term_9", "--run", "run_fm"], session),
                         {"PATH": "/bin"})
        self.assertEqual(caller_env(["orchestration", "check", "--run", "run_fm"], session), session)
        self.assertEqual(caller_env(["terminal", "read", "--terminal", "term_9"], session), session)

    def test_une_commande_qui_nomme_son_appelant_ne_porte_pas_le_terminal_de_la_session_agent(self):
        """#85 : la CLI orca atteste l'appelant par ORCA_TERMINAL_HANDLE (et ORCA_PANE_KEY, ORCA_AGENT_LAUNCH_TOKEN) ;
        gardés, `run-create --from <boîte du captain>` lancé depuis le terminal du first-mate est refusé (consumer_fenced)."""
        session = {"PATH": "/bin", "ORCA_AGENT_SESSION_ID": "s1", "ORCA_TERMINAL_HANDLE": "term_fm",
                   "ORCA_PANE_KEY": "pane_fm", "ORCA_AGENT_LAUNCH_TOKEN": "l1"}
        self.assertEqual(caller_env(["orchestration", "run-create", "--from", "term_9"], session), {"PATH": "/bin"})

    def test_ouvrir_deux_fois_la_meme_boite_ne_recree_rien(self):
        orca = self.orca({"orchestration run-create": {"id": "run_abc"}})
        orca.open_box("run:r1", "Run r1")
        orca.open_box("run:r1", "Run r1")
        self.assertEqual(len(self.runner.calls), 2)

    def test_une_run_reprise_dans_un_nouveau_process_se_rattache_au_nouveau_terminal(self):
        self.orca({"orchestration run-create": {"id": "run_abc"}}).open_box("run:r1", "Run r1")
        self.runner.calls.clear()
        self.orca().open_box("run:r1", "Run r1")
        self.assertEqual(self.runner.last(), ["orchestration", "run-use", "--id", "run_abc", "--json"])

    def test_rendre_une_boite_l_oublie_et_ferme_son_terminal_une_seule_fois(self):
        orca = self.orca({"terminal create": {"result": {"terminal": {"handle": "term_9"}}},
                          "orchestration run-create": {"id": "run_c"}})
        orca.open_box("captain:acme/app:M1", "captain M1")
        orca.ack("captain:acme/app:M1", "msg_1")
        self.runner.calls.clear()
        orca.close_box("captain:acme/app:M1")
        orca.close_box("captain:acme/app:M1")
        self.assertEqual([call[0] for call in self.runner.calls],
                         [["terminal", "close", "--terminal", "term_9", "--json"]])
        saved = json.loads(Path(self.boxes).read_text())
        for part in ("boxes", "acked", "held", "failures"):
            self.assertNotIn("captain:acme/app:M1", saved[part])

    def test_rendre_une_boite_tolere_un_terminal_deja_disparu(self):
        orca = self.orca({"terminal create": {"result": {"terminal": {"handle": "term_9"}}},
                          "orchestration run-create": {"id": "run_c"},
                          "terminal close": OrcaError("terminal_not_found")})
        orca.open_box("captain:acme/app:M1", "captain M1")
        with contextlib.redirect_stderr(io.StringIO()):
            orca.close_box("captain:acme/app:M1")
        self.assertEqual(json.loads(Path(self.boxes).read_text())["boxes"], {})

    def test_le_message_est_encode_avec_une_ligne_d_en_tete(self):
        text = encode_message("report", {"result": "done"}, "worker:d1", "run:r1")
        first, second = text.split("\n")
        self.assertEqual(json.loads(first), {"runwright": "message", "kind": "report", "from": "worker:d1", "to": "run:r1"})
        self.assertEqual(json.loads(second), {"result": "done"})

    def test_send_ecrit_dans_la_run_orca_de_l_adresse(self):
        orca = self.orca({"orchestration run-create": {"id": "run_abc"},
                          "orchestration send": {"result": {"message": {"id": "msg_1"}}}})
        orca.open_box("run:r1", "Run r1")
        message_id = orca.send("run:r1", "report", {"result": "done"}, "worker:d1")
        command = self.runner.last()
        self.assertEqual(message_id, "msg_1")
        self.assertEqual(command[:6], ["orchestration", "send", "--to", "run:run_abc", "--type", "status"])
        self.assertIn("report from worker:d1", command)
        self.assertEqual(json.loads(command[command.index("--body") + 1].split("\n")[1]), {"result": "done"})

    def test_une_question_passe_par_le_ask_natif(self):
        orca = self.orca({"orchestration run-create": {"id": "run_abc"}, "orchestration ask": {"id": "msg_q"}})
        orca.open_box("run:r1", "Run r1")
        orca.send("run:r1", "question", {"question": "why?"}, "worker:d1")
        self.assertEqual(self.runner.last()[:2], ["orchestration", "ask"])
        self.assertIn("run:run_abc", self.runner.last())

    def test_ask_bloque_et_rend_la_reponse(self):
        orca = self.orca({"orchestration run-create": {"id": "run_abc"},
                          "orchestration ask": {"result": {"answer": "use sqlite"}}})
        orca.open_box("run:r1", "Run r1")
        answer = orca.ask("run:r1", {"question": "which db?", "unit": "r1:code:1"}, "worker:d1")
        self.assertEqual(answer, "use sqlite")
        self.assertIn("--wait", self.runner.last())
        self.assertIn("run:run_abc", self.runner.last())

    def test_ask_sans_reponse_avant_le_delai_rend_none(self):
        orca = self.orca({"orchestration run-create": {"id": "run_abc"},
                          "orchestration ask": OrcaError("orca orchestration ask failed: timed out")})
        orca.open_box("run:r1", "Run r1")
        self.assertIsNone(orca.ask("run:r1", {"question": "q"}, "worker:d1"))

    def test_un_message_ecrit_avant_le_renommage_en_tete_adze_est_encore_decode(self):
        header = {"adze": "message", "kind": "escalation", "from": "run:r1", "to": "first-mate"}
        item = {"id": "m1", "body": json.dumps(header) + "\n" + json.dumps({"cause": "review.ok"})}
        message = decode_message(item, "first-mate")
        self.assertEqual((message.kind, message.sender, message.body), ("escalation", "run:r1", {"cause": "review.ok"}))

    def test_une_question_runwright_a_pour_ask_id_l_id_du_message_orca(self):
        header = {"runwright": "message", "kind": "question", "from": "worker:d1", "to": "run:r1"}
        text = json.dumps(header) + "\n" + json.dumps({"to": "owner", "question": "q", "ask_id": "abc"})
        message = decode_message({"id": "msg_9", "body": text}, "run:r1")
        self.assertEqual(message.body["ask_id"], "msg_9")

    def test_envoyer_a_une_adresse_inconnue_est_refuse(self):
        with self.assertRaisesRegex(OrcaError, "unknown address"):
            self.orca().send("captain:x:m1", "fact", {}, "monitor")

    def test_check_lit_en_peek_et_decode_les_messages_runwright(self):
        header = {"runwright": "message", "kind": "report", "from": "worker:d1", "to": "run:r1"}
        inbox = {"result": {"messages": [{"id": "m1", "body": json.dumps(header) + '\n{"result": "done"}',
                                           "createdAt": "2026-11-30T10:00:00Z"}]}}
        orca = self.orca({"orchestration run-create": {"id": "run_abc"}, "orchestration check": inbox})
        orca.open_box("run:r1", "Run r1")
        messages = orca.check("run:r1")
        self.assertEqual(self.runner.last(), ["orchestration", "check", "--run", "run_abc", "--peek", "--json"])
        self.assertEqual((messages[0].id, messages[0].sender, messages[0].kind, messages[0].body, messages[0].at),
                         ("m1", "worker:d1", "report", {"result": "done"}, "2026-11-30T10:00:00Z"))

    def test_check_d_une_boite_nommee_nomme_son_terminal_et_son_attente(self):
        orca = self.orca({"terminal create": {"handle": "term_9"}, "orchestration run-create": {"id": "run_fm"},
                          "orchestration check": {"result": {"messages": []}}})
        orca.open_box("first-mate", "First mate")
        orca.check("first-mate", wait=True, timeout=30)
        self.assertEqual(self.runner.last(), ["orchestration", "check", "--terminal", "term_9", "--run", "run_fm",
                                              "--peek", "--json", "--wait", "--timeout-ms", "30000"])

    def test_une_attente_expiree_rend_une_liste_vide(self):
        orca = self.orca({"orchestration run-create": {"id": "run_abc"},
                          "orchestration check": OrcaError("orca check failed: timed out")})
        orca.open_box("run:r1", "Run r1")
        self.assertEqual(orca.check("run:r1", wait=True, timeout=1), [])

    def test_un_message_acquitte_n_est_plus_rendu(self):
        inbox = {"result": {"messages": [{"id": "m1", "type": "status", "body": "hello"}]}}
        orca = self.orca({"orchestration run-create": {"id": "run_abc"}, "orchestration check": inbox})
        orca.open_box("run:r1", "Run r1")
        self.assertTrue(orca.has_unread("run:r1"))
        orca.ack("run:r1", "m1")
        self.assertFalse(orca.has_unread("run:r1"))

    def test_les_messages_natifs_d_orca_sont_traduits(self):
        done = decode_message({"id": "m1", "type": "worker_done", "body": "all good",
                               "payload": json.dumps({"dispatchId": "d1", "outcome": "succeeded"})}, "run:r1")
        self.assertEqual((done.kind, done.sender, done.body), ("report", "worker:d1",
                                                               {"result": "done", "summary": "all good"}))
        question = decode_message({"id": "m2", "type": "question", "body": "which db?", "from_handle": "h"}, "run:r1")
        self.assertEqual((question.kind, question.body["ask_id"]), ("question", "m2"))

    def test_create_worktree_lit_le_chemin_du_recu(self):
        orca = self.orca({"worktree create": {"result": {"worktree": {"path": "/tmp/wt"}}}})
        self.assertEqual(orca.create_worktree("/repo", "feat/x.1"), "/tmp/wt")
        self.assertEqual(self.runner.last(), ["worktree", "create", "--name", "feat-x-1", "--repo", "path:/repo",
                                              "--base-branch", "origin/main", "--branch", "feat/x.1",
                                              "--no-parent", "--json"])

    def test_create_worktree_retombe_sur_worktree_show(self):
        orca = self.orca({"worktree create": {"ok": True}, "worktree show": {"worktree": {"path": "/tmp/wt2"}}})
        self.assertEqual(orca.create_worktree("/repo", "b"), "/tmp/wt2")

    def test_remove_worktree_vise_le_chemin(self):
        self.orca().remove_worktree("/tmp/wt")
        self.assertEqual(self.runner.last(), ["worktree", "rm", "--worktree", "path:/tmp/wt", "--force", "--json"])

    def test_remove_worktree_deja_parti_n_est_pas_une_erreur(self):
        """#49 : Orca répond `selector_not_found` pour un worktree déjà retiré ; le retrait est idempotent, comme le fake."""
        gone = OrcaError('orca worktree rm --worktree failed: {"ok": false, "error": {"code": "selector_not_found"}}')
        self.orca({"worktree rm": gone}).remove_worktree("/tmp/gone")

    def test_start_worker_envoie_le_prompt_et_retient_le_dispatch(self):
        orca = self.orca({"orchestration run-create": {"id": "run_abc"},
                          "orchestration worker-start": {"result": {"dispatchId": "d1", "terminalHandle": "term_w"}}})
        orca.open_box("run:r1", "Run r1")
        worker = orca.start_worker("run:r1", "developer", "do it", "/tmp/wt", "claude", "opus")
        command, stdin = self.runner.calls[-1]
        self.assertEqual(stdin, "do it")
        self.assertEqual(command, ["orchestration", "worker-start", "--spec-file", "-", "--run", "run_abc",
                                   "--worktree", "path:/tmp/wt", "--agent", "claude", "--task-title", "developer",
                                   "--json", "--model", "opus"])
        self.assertEqual((worker.id, worker.run, worker.role, worker.terminal), ("d1", "run:r1", "developer", "term_w"))

    def test_worker_traduit_l_etat_d_orca(self):
        orca = self.orca({"orchestration worker-show": {"dispatch": {"status": "completed"}}})
        self.assertEqual(orca.worker("d1").status, "done")
        orca = self.orca({"orchestration worker-show": {"dispatch": {"status": "fenced"}}})
        self.assertEqual(orca.worker("d1").status, "dead")
        orca = self.orca({"orchestration worker-show": {"dispatch": {"status": "running"}}})
        self.assertEqual(orca.worker("d1").status, "running")

    def test_answer_worker_utilise_le_reply_natif(self):
        self.orca().answer_worker("d1", "msg_q", "use sqlite")
        self.assertEqual(self.runner.last(), ["orchestration", "reply", "--id", "msg_q", "--body", "use sqlite",
                                              "--json"])

    def test_stop_worker_vise_le_dispatch(self):
        self.orca().stop_worker("d1")
        self.assertEqual(self.runner.last(), ["orchestration", "worker-stop", "--dispatch", "d1", "--json"])

    def test_nudge_worker_ecrit_dans_son_terminal(self):
        orca = self.orca({"orchestration worker-show": {"terminalHandle": "term_w", "status": "running"}})
        orca.nudge_worker("d1", "resume")
        self.assertEqual(self.runner.last(), ["terminal", "send", "--terminal", "term_w", "--text", "resume",
                                              "--enter"])

    def test_nudge_d_un_worker_de_chat_passe_par_orchestration_send(self):
        orca = self.orca({"orchestration worker-show": {"terminalHandle": "structworker_1", "status": "running"}})
        orca.nudge_worker("d1", "resume")
        self.assertEqual(self.runner.last(), ["orchestration", "send", "--to", "dispatch:d1", "--subject", "nudge",
                                              "--body", "resume", "--json"])

    def test_nudge_d_un_worker_sans_terminal_passe_par_orchestration_send(self):
        self.orca().nudge_worker("d1", "resume")
        self.assertEqual(self.runner.last()[:4], ["orchestration", "send", "--to", "dispatch:d1"])

    def test_open_terminal_rend_le_handle(self):
        orca = self.orca({"terminal create": {"result": {"terminal": {"handle": "term_7"}}}})
        self.assertEqual(orca.open_terminal("Monitor", "runwright monitor", "/work"), "term_7")
        self.assertEqual(self.runner.last(), ["terminal", "create", "--title", "Monitor", "--keep-open", "--json",
                                              "--command", "runwright monitor", "--worktree", "path:/work"])

    def test_terminal_alive_cherche_le_handle_dans_la_liste(self):
        orca = self.orca({"terminal list": {"result": {"terminals": [{"handle": "term_1"}]}}})
        self.assertTrue(orca.terminal_alive("term_1"))
        self.assertFalse(orca.terminal_alive("term_2"))

    def test_restart_in_terminal_interrompt_laisse_la_main_au_shell_puis_relance(self):
        pauses = []
        orca = Orca(FauxRunner(), boxes_path=self.boxes, sleep=pauses.append)
        runner = orca._runner
        orca.restart_in_terminal("term_9", "runwright monitor")
        self.assertEqual([call[0] for call in runner.calls], [
            ["terminal", "send", "--terminal", "term_9", "--interrupt", "--text", "\x03"],
            ["terminal", "send", "--terminal", "term_9", "--text", "runwright monitor", "--enter"]])
        self.assertEqual(pauses, [2])

    def test_close_terminal_ferme_le_terminal_par_orca(self):
        orca = Orca(FauxRunner(), boxes_path=self.boxes)
        orca.close_terminal("term_9")
        self.assertEqual([call[0] for call in orca._runner.calls], [["terminal", "close", "--terminal", "term_9"]])


class BoiteOrca:
    """Un runner qui joue la boîte d'une Run comme Orca : un message reste non lu tant qu'un check sans `--peek` ne
    l'a pas consommé ; `--wait` rend aussitôt s'il reste du non lu, sinon expire (`timed out`)."""

    def __init__(self, messages):
        self.non_lus = list(messages)
        self.attentes_eveillees = 0  # les `--wait` rendus aussitôt, faute de boîte vide côté Orca
        self.reponse_perdue = None  # l'erreur du prochain check consommant : le lot est marqué lu, mais pas rendu

    def __call__(self, args, input=None):
        if args[:2] == ["orchestration", "run-create"]:
            return json.dumps({"id": "run_abc"})
        if args[:2] != ["orchestration", "check"]:
            return "{}"
        rendus = list(self.non_lus)
        if "--wait" in args:
            if not rendus:
                raise OrcaError("orca check failed: timed out")
            self.attentes_eveillees += 1
        if "--peek" not in args and "--all" not in args:
            self.non_lus = []
            if self.reponse_perdue:
                erreur, self.reponse_perdue = self.reponse_perdue, None
                raise erreur
        return json.dumps({"result": {"messages": rendus}})


class TestAttenteSurMessagesAcquittes(unittest.TestCase):
    """Issue #28 : un message appliqué puis acquitté reste non lu côté Orca, et chaque `--wait` du moteur se réveille
    aussitôt sur lui : la boucle d'attente tourne à vide, un CLI Orca par seconde."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)

    def test_un_message_acquitte_ne_reveille_plus_l_attente_de_la_boite(self):
        header = {"runwright": "message", "kind": "report", "from": "worker:d1", "to": "run:r1"}
        boite = BoiteOrca([{"id": "m1", "body": json.dumps(header) + '\n{"result": "done"}'}])
        orca = Orca(boite, boxes_path=str(Path(self.dir.name) / "boxes.json"))
        orca.open_box("run:r1", "Run r1")
        for message in orca.check("run:r1"):  # ce que fait Run._read_mailbox
            orca.ack("run:r1", message.id)
        for _ in range(3):  # ce que fait Run.play quand has_unread est faux et qu'aucun worker n'est en attente
            self.assertEqual(orca.check("run:r1", wait=True, timeout=0), [])
        self.assertEqual(boite.attentes_eveillees, 0, "each --wait woke at once on a message already acked")

    def test_un_message_arrive_avant_l_ack_et_consomme_avec_lui_n_est_pas_perdu(self):
        boxes = str(Path(self.dir.name) / "boxes.json")
        boite = BoiteOrca([{"id": "m1", "type": "status", "body": "un"}])
        orca = Orca(boite, boxes_path=boxes)
        orca.open_box("run:r1", "Run r1")
        orca.check("run:r1")
        boite.non_lus.append({"id": "m2", "type": "status", "body": "deux"})
        orca.ack("run:r1", "m1")
        relu = Orca(boite, boxes_path=boxes)  # gardé sur disque : un autre process le retrouve
        self.assertEqual([m.id for m in relu.check("run:r1", wait=True, timeout=0)], ["m2"])
        relu.ack("run:r1", "m2")
        self.assertEqual(relu.check("run:r1"), [])

    def test_une_consommation_dont_la_reponse_se_perd_ne_perd_pas_le_message(self):
        for panne in ("orca orchestration check timed out", "orca orchestration check failed: socket closed"):
            with self.subTest(panne=panne):
                boite = BoiteOrca([{"id": "m1", "type": "status", "body": "un"}])
                orca = Orca(boite, boxes_path=str(Path(self.dir.name) / f"{len(panne)}.json"))
                orca.open_box("run:r1", "Run r1")
                orca.check("run:r1")
                boite.non_lus.append({"id": "m2", "type": "status", "body": "deux"})
                boite.reponse_perdue = OrcaError(panne)
                with contextlib.redirect_stderr(io.StringIO()) as avertissement:
                    orca.ack("run:r1", "m1")
                self.assertIn(panne, avertissement.getvalue())
                self.assertEqual(boite.non_lus, [])  # Orca l'a bien marqué lu
                self.assertEqual([m.id for m in orca.check("run:r1")], ["m2"])

    def test_une_attente_reveillee_par_du_seul_acquitte_patiente_de_plus_en_plus(self):
        boite, pauses = BoiteOrca([{"id": "m1", "type": "status", "body": "un"}]), []
        boxes = Path(self.dir.name) / "boxes.json"
        orca = Orca(boite, boxes_path=str(boxes), sleep=pauses.append)
        orca.open_box("run:r1", "Run r1")
        state = json.loads(boxes.read_text())
        state["acked"] = {"run:r1": ["m1"]}  # un acquittement seulement local, comme avant le correctif
        boxes.write_text(json.dumps(state))
        for _ in range(6):
            orca.check("run:r1", wait=True)
        orca.check("run:r1", wait=True, timeout=5)
        self.assertEqual(pauses, [2, 4, 8, 16, 30, 30, 5])
        boite.non_lus.append({"id": "m2", "type": "status", "body": "deux"})
        orca.check("run:r1", wait=True)
        boite.non_lus.pop()
        orca.check("run:r1", wait=True)
        self.assertEqual(pauses[-1], 2)  # du courrier neuf remet la pause à son départ


class TestFichierDesBoitesPartage(unittest.TestCase):
    """Le fichier des boîtes sert à toute la machine : une écriture ne doit pas effacer celle d'un autre process."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.boxes = str(Path(self.dir.name) / "boxes.json")

    def test_une_modification_attend_la_fin_de_celle_en_cours(self):
        premier, second = Orca(FauxRunner(), boxes_path=self.boxes), Orca(FauxRunner(), boxes_path=self.boxes)
        autre = threading.Thread(target=second._remember_worker, args=("d2", "run:r2", "developer", ""))
        with premier._updating() as state:
            autre.start()
            autre.join(0.2)
            self.assertTrue(autre.is_alive())
            state["held"]["run:r1"] = [{"id": "m1"}]
        autre.join(5)
        ecrit = json.loads(Path(self.boxes).read_text())
        self.assertEqual((list(ecrit["held"]), list(ecrit["workers"])), (["run:r1"], ["d2"]))

    def test_ouvrir_une_boite_garde_ce_qui_s_est_ecrit_pendant_ses_commandes(self):
        voisin = Orca(FauxRunner(), boxes_path=self.boxes)

        def runner(args, input=None):
            voisin._remember_worker("d2", "run:r2", "developer", "")
            return json.dumps({"id": "run_abc"})

        Orca(runner, boxes_path=self.boxes).open_box("run:r1", "Run r1")
        ecrit = json.loads(Path(self.boxes).read_text())
        self.assertEqual((list(ecrit["boxes"]), list(ecrit["workers"])), (["run:r1"], ["d2"]))


class BoiteOrcaFenetree(BoiteOrca):
    """Comme Orca : `--peek` ne rend que les `PEEK_MAX` plus anciens non lus, `inbox` tous les messages, les plus récents
    d'abord, avec leur drapeau `read` ; un check consommant peut être refusé."""

    PEEK_MAX = 100

    def __init__(self, messages, consommation_refusee=None):
        super().__init__(messages)
        self.consommation_refusee = consommation_refusee
        self.lus = []  # des messages déjà lus côté Orca : seul `inbox` les rend encore

    def __call__(self, args, input=None):
        if args[:2] == ["orchestration", "inbox"]:
            rows = [{**m, "read": 1} for m in self.lus] + [{**m, "read": 0} for m in self.non_lus]
            return json.dumps({"result": {"messages": rows[::-1][:int(args[args.index("--limit") + 1])]}})
        if args[:2] == ["orchestration", "check"] and "--peek" not in args and "--all" not in args:
            if self.consommation_refusee:
                raise self.consommation_refusee
        if args[:2] == ["orchestration", "check"] and "--peek" in args:
            return json.dumps({"result": {"messages": self.non_lus[:self.PEEK_MAX]}})
        return super().__call__(args, input)


class TestEscaladeCacheeDerriereDuCourrierAcquitte(unittest.TestCase):
    """Issue #46 : la boîte du first-mate garde, non lus côté Orca, 100 messages que Runwright a acquittés (la
    consommation n'a pas pris). `--peek` ne rend que les 100 plus anciens non lus : une escalade arrivée après est
    dans la boîte Orca (`[unhandled]`), mais ni `runwright check` ni le réveil du monitor (`has_unread`) ne la voient."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.boxes = Path(self.dir.name) / "boxes.json"

    def boite_pleine_d_acquitte(self):
        anciens = [{"id": f"m{n}", "type": "status", "body": f"fait {n}"} for n in range(100)]
        boite = BoiteOrcaFenetree(anciens, consommation_refusee=OrcaError("orca orchestration check failed: fenced"))
        orca = Orca(boite, boxes_path=str(self.boxes))
        orca.open_box("run:fm", "First-mate")
        with contextlib.redirect_stderr(io.StringIO()):
            for message in orca.check("run:fm"):  # ce que fait `runwright check` : chaque message est acquitté
                orca.ack("run:fm", message.id)
        header = {"runwright": "message", "kind": "escalation", "from": "run:improve-20-02de", "to": "first-mate"}
        escalade = {"item": "bdridi/runwright#20", "node": "merge_gate", "cause": "gate.merge"}
        boite.non_lus.append({"id": "escalade", "type": "status",
                              "body": json.dumps(header) + "\n" + json.dumps(escalade)})
        return orca

    def test_une_escalade_arrivee_apres_cent_messages_acquittes_est_rendue_par_check(self):
        orca = self.boite_pleine_d_acquitte()
        self.assertEqual([m.id for m in orca.check("run:fm")], ["escalade"],
                         "the escalation is in Orca's mailbox but check does not return it")

    def test_une_escalade_arrivee_apres_cent_messages_acquittes_reveille_l_agent(self):
        orca = self.boite_pleine_d_acquitte()
        self.assertTrue(orca.has_unread("run:fm"), "the monitor would never wake the agent for this escalation")

    def test_le_courrier_acquitte_reste_non_lu_est_compte_avec_la_panne_de_consommation(self):
        orca = self.boite_pleine_d_acquitte()
        nombre, panne = orca.unread_acked("run:fm")
        self.assertEqual(nombre, 100)
        self.assertIn("fenced", panne)

    def test_une_consommation_qui_reprend_efface_la_panne_notee(self):
        orca = self.boite_pleine_d_acquitte()
        orca._runner.consommation_refusee = None
        orca.ack("run:fm", "escalade")
        self.assertEqual(orca.unread_acked("run:fm")[1], "")

    def test_un_message_deja_lu_cote_orca_ne_revient_pas(self):
        boite = BoiteOrcaFenetree([{"id": "neuf", "type": "status", "body": "neuf"}])
        boite.lus = [{"id": "ancien", "type": "status", "body": "traité avant la liste des acquittés"}]
        orca = Orca(boite, boxes_path=str(self.boxes))
        orca.open_box("run:fm", "First-mate")
        self.assertEqual([m.id for m in orca.check("run:fm")], ["neuf"])


if __name__ == "__main__":
    unittest.main()
