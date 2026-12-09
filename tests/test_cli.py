"""Tests de la CLI : `main([...])` avec des ports injectés, ou avec `RUNWRIGHT_FAKE=1`."""

import contextlib
import gc
import io
import json
import os
import sqlite3
import tempfile
import unittest
import warnings
from pathlib import Path
from unittest import mock

from runwright import cli, launch as launching, monitor
from runwright.adapters.sqlite_store import SqliteStore
from runwright.config import plugin_root
from runwright.dashboard import server
from runwright.launch import launch
from tests.test_launch import ORDERS, PROJECT, make_ports


class _LacheUneBaseOuverte:
    """Un env vide qui tient la seule référence à une connexion ouverte, la lâche dès qu'on le lit et fait passer le
    ramasse-miettes à cet instant précis (une connexion SQLite n'est finalisée que par lui) : une base oubliée,
    ramassée au mauvais moment."""

    def __init__(self, connection):
        self._connection = connection

    def keys(self):
        self._connection = None
        gc.collect()
        return []

    def __getitem__(self, key):
        raise KeyError(key)

    def __bool__(self):
        return True


class CliTest(unittest.TestCase):
    def setUp(self):
        self.ports, self.config = make_ports()
        self.addCleanup(self.ports.store.close)
        self.ports.code_host.add_issue(PROJECT, 42, "Fix it")
        home = tempfile.TemporaryDirectory()  # jamais le registre ni le ~/.local/bin de la vraie machine
        self.addCleanup(home.cleanup)
        self.home = home.name
        patcher = mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": home.name, "HOME": home.name})
        patcher.start()
        self.addCleanup(patcher.stop)
        tools = mock.patch("runwright.doctor.subprocess")  # doctor, setup et upgrade : jamais les vrais outils
        tools.start().run.return_value = mock.Mock(returncode=0, stdout="Python 3.15.2\n", stderr="")
        self.addCleanup(tools.stop)

    def call(self, *argv, env=None):
        out, err = io.StringIO(), io.StringIO()
        # filtré avant la redirection : le ramasse-miettes peut passer à tout instant sur une base qu'un autre test a
        # laissée ouverte, et son avertissement n'est pas une sortie du CLI
        with warnings.catch_warnings(action="ignore", category=ResourceWarning), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), \
                mock.patch.dict(os.environ, env or {}), mock.patch("runwright.actions._run", return_value=(0, "")):
            code = cli.main(list(argv), wiring=lambda _dir: (self.ports, self.config))
        return code, out.getvalue(), err.getvalue()

    def close_wired_stores(self):
        """`cli.wire` ouvre sa base et ne la ferme pas (le processus s'arrête après) : le test ferme les siennes."""
        def opened(path):
            store = SqliteStore(path)
            self.addCleanup(store.close)
            return store

        patcher = mock.patch.object(cli, "SqliteStore", opened)
        patcher.start()
        self.addCleanup(patcher.stop)

    def launched(self):
        return launch(self.ports, self.config, "quick", PROJECT, issue=42)

    def test_file_issue_sans_observation_depose_une_issue_ordinaire(self):
        code, out, _ = self.call("file-issue", "--project", PROJECT, "--type", "Opportunity", "--title", "Dark mode",
                                 "--body", "I want it dark.", "--size", "large", "--status", "ready", "--milestone", "v1")
        self.assertEqual(code, 0, out)
        issue = self.ports.code_host.find_issue_by_title(PROJECT, "Dark mode")
        self.assertEqual((issue.type, issue.milestone, issue.fields["Runwright Size"], issue.fields["Runwright Status"]),
                         ("Opportunity", "v1", "large", "ready"))

    def test_file_issue_refuse_un_run_sans_observation(self):
        code, _, err = self.call("file-issue", "--project", PROJECT, "--type", "Task", "--title", "t", "--run", "x")
        self.assertEqual((code, err), (1, "error: a plain issue (no --observation-file) does not take --run\n"))

    def test_file_issue_refuse_un_defaut_d_un_autre_type(self):
        path = os.path.join(self.home, "o.md")
        with open(path, "w") as file:
            file.write("seen")
        code, _, err = self.call("file-issue", "--project", PROJECT, "--type", "Feature", "--title", "t",
                                 "--observation-file", path, "--recommendation-file", path)
        self.assertEqual(code, 1)
        self.assertIn("unknown type 'Feature'", err)

    def test_launch_affiche_l_id_du_run(self):
        code, out, _ = self.call("launch", "quick", "--project", PROJECT, "--issue", "42")
        self.assertEqual(code, 0)
        self.assertIn("Launched run quick-42-", out)

    def test_launch_refuse_en_anglais_avec_un_code_1(self):
        code, _, err = self.call("launch", "quick", "--project", PROJECT)
        self.assertEqual(code, 1)
        self.assertIn("refused:", err)

    def test_config_effective_affiche_chaque_cle_et_sa_couche(self):
        code, out, _ = self.call("config", "--effective", "--project", PROJECT, "--project-dir", self.home)
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith(f"Config of {PROJECT} ("), out)
        self.assertRegex(out, r"\ncapacity\.building\.lanes +2 +plugin\n")

    def test_config_issue_sans_project_est_une_erreur(self):
        code, _, err = self.call("config", "--effective", "--issue", "5")
        self.assertEqual((1, "error: --issue needs --project\n"), (code, err))

    def test_config_issue_au_bloc_illisible_est_une_erreur(self):
        self.ports.code_host.add_issue(PROJECT, 43, "Broken", body="```toml # runwright\nworkflow =\n```", fields={"Runwright Status": "ready"})
        code, _, err = self.call("config", "--effective", "--project", PROJECT, "--issue", "43")
        self.assertEqual(code, 1)
        self.assertTrue(err.startswith("error: unreadable ```toml # runwright block: "), err)

    def test_config_issue_introuvable_est_une_erreur(self):
        code, _, err = self.call("config", "--effective", "--project", PROJECT, "--issue", "999")
        self.assertEqual(code, 1)
        self.assertTrue(err.startswith(f"error: cannot read {PROJECT}#999: "), err)

    def test_config_issue_au_workflow_inconnu_le_montre_puis_refuse(self):
        self.ports.code_host.add_issue(PROJECT, 43, "Odd", body='```toml # runwright\nworkflow = "nope"\n```', fields={"Runwright Status": "ready"})
        code, out, err = self.call("config", "--effective", "--project", PROJECT, "--issue", "43")
        self.assertEqual(code, 1)
        self.assertIn("workflow  nope  (issue block workflow)", out)
        self.assertTrue(err.startswith("error: unknown workflow 'nope'"), err)

    def test_config_issue_affiche_le_lancement_apres_la_config(self):
        code, out, _ = self.call("config", "--effective", "--project", PROJECT, "--issue", "42")
        self.assertEqual(code, 0)
        self.assertLess(out.index("capacity.building.lanes"), out.index(f"Launch of {PROJECT}#42"))

    def test_report_envoie_au_run_avec_l_identite_du_worker(self):
        run_id = self.launched()
        data = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
        json.dump({"drafts": []}, data)
        data.close()
        self.addCleanup(os.unlink, data.name)
        code, _, _ = self.call("report", "--run", run_id, "--unit", "u:1", "--result", "done", "--summary", "ok",
                               "--data-file", data.name, env={"RUNWRIGHT_WORKER": "w9"})
        sent = self.ports.orchestrator.messages_to(f"run:{run_id}", "report")[0]
        self.assertEqual((code, sent.sender, sent.body["data"]), (0, "w9", {"drafts": []}))

    def test_report_sans_identite_signe_worker_unknown(self):
        run_id = self.launched()
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("RUNWRIGHT_WORKER", None)
            os.environ.pop("ORCA_DISPATCH_ID", None)
            self.call("report", "--run", run_id, "--unit", "u:1", "--result", "done", "--summary", "ok")
        self.assertEqual(self.ports.orchestrator.messages_to(f"run:{run_id}")[0].sender, "worker:unknown")

    def test_report_d_un_run_inconnu_est_une_erreur(self):
        code, _, err = self.call("report", "--run", "ghost", "--unit", "u:1", "--result", "done", "--summary", "x")
        self.assertEqual(code, 1)
        self.assertIn("unknown run", err)

    def test_report_et_ask_renvoient_la_cle_d_unite(self):
        run_id = self.launched()
        self.call("report", "--run", run_id, "--unit", "u:1", "--result", "done", "--summary", "ok")
        self.call("ask", "--run", run_id, "--unit", "u:1", "--to", "owner", "?")
        orch = self.ports.orchestrator
        self.assertEqual(orch.messages_to(f"run:{run_id}", "report")[0].body["unit"], "u:1")
        self.assertEqual(orch.messages_to(f"run:{run_id}", "question")[0].body["unit"], "u:1")

    def test_ask_affiche_la_reponse(self):
        run_id = self.launched()
        self.ports.orchestrator.answers_to_ask.append("use sqlite")
        code, out, _ = self.call("ask", "--run", run_id, "--unit", "u:1", "--to", "architect", "which db?")
        self.assertEqual((code, out.strip()), (0, "use sqlite"))

    def test_ask_sans_reponse_le_dit_et_sort_en_1(self):
        run_id = self.launched()
        code, out, _ = self.call("ask", "--run", run_id, "--unit", "u:1", "--to", "architect", "which db?")
        self.assertEqual(code, 1)
        self.assertIn("No answer yet", out)

    def test_monitor_joue_une_boucle(self):
        self.config["monitor"] = {"interval_seconds": 0}
        loops = iter([True, False])
        with mock.patch.object(cli, "_monitor_keep_going", lambda: next(loops)), \
                mock.patch("runwright.doctor.doctor", return_value=[]):  # sa sonde ne doit pas sonder la machine
            code, _, _ = self.call("monitor")
        self.assertEqual(code, 0)
        self.assertEqual([a["name"] for a in self.ports.store.agents()], ["monitor"])

    def test_dashboard_sert_la_base_sur_le_port_demande(self):
        with mock.patch("runwright.dashboard.server.serve") as serve:
            code, _, _ = self.call("dashboard", "--port", "7911")
        self.assertEqual(code, 0)
        self.assertEqual(serve.call_args.args[1], 7911)

    def test_dashboard_migre_la_base_avant_de_la_servir(self):
        columns = []

        def read(db_path, *_, **__):
            with contextlib.closing(sqlite3.connect(db_path)) as base:
                columns.extend(row[1] for row in base.execute("PRAGMA table_info(runs)"))

        with mock.patch("runwright.dashboard.server.serve", read):
            self.call("dashboard", env={"RUNWRIGHT_DB": str(Path(self.home) / "base.db")})
        self.assertIn("title", columns)

    def test_dashboard_donne_au_serveur_le_charter_du_captain_lu_dans_la_config_de_son_projet(self):
        folder = Path(self.home) / "shop"
        (folder / ".runwright").mkdir(parents=True)
        (folder / ".runwright" / "config.toml").write_text('[charters.captain]\nnever = ["deploy on a Friday"]\n')
        Path(self.home, "config.toml").write_text(f'[projects.shop]\nproject = "me/shop"\npath = "{folder}"\n')
        with mock.patch("runwright.dashboard.server.serve") as serve:
            self.call("dashboard")
        never = serve.call_args.args[-1]
        self.assertEqual(never("me/shop", {"charter": ["push"]}), ["deploy on a Friday", "push"])

    def test_dashboard_donne_au_serveur_le_fichier_de_la_file_en_attente(self):
        with mock.patch("runwright.dashboard.server.serve") as serve:
            self.call("dashboard")
        self.assertEqual("waiting.json", serve.call_args.kwargs["waiting_path"].name)

    def test_dashboard_donne_au_serveur_les_lectures_du_shipyard(self):
        with mock.patch("runwright.dashboard.server.serve") as serve:
            self.call("dashboard")
        shipyard = serve.call_args.kwargs["shipyard"]
        self.assertEqual({"workflows", "workflow", "blocks", "commands", "check", "save", "delete"}, set(shipyard))
        self.assertTrue(shipyard["workflows"](None)["workflows"])
        self.assertEqual(14, len(shipyard["blocks"](None)["actions"]))
        self.assertEqual((5, 16), tuple(len(shipyard["commands"](None)[kind]) for kind in ("slash", "terminal")))

    def test_l_enregistrement_du_shipyard_traduit_le_refus_avec_ses_runs(self):
        save = cli._shipyard_write(cli.shipyard.save, self.home, lambda _dir: (self.ports, self.config), server.Refused)
        body = {"project": None, "layer": "plugin", "name": "build", "text": "", "mode": "new"}
        with self.assertRaisesRegex(server.Refused, "only a machine or project workflow can be written"):
            save(body)
        refusal = cli.shipyard.Refused("2 live runs use x", [{"id": "r1"}])
        refusing = cli._shipyard_write(mock.Mock(side_effect=refusal), self.home,
                                       lambda _dir: (self.ports, self.config), server.Refused)
        with self.assertRaises(server.Refused) as raised:
            refusing(body)
        self.assertEqual([{"id": "r1"}], raised.exception.runs)

    def test_ask_envoie_une_question_avec_son_ask_id(self):
        run_id = self.launched()
        code, _, _ = self.call("ask", "--run", run_id, "--unit", "u:1", "--to", "architect", "how?")
        self.assertEqual(code, 1)
        body = self.ports.orchestrator.messages_to(f"run:{run_id}", "question")[0].body
        self.assertEqual((code, body["to"], body["question"]), (1, "architect", "how?"))
        self.assertTrue(body["ask_id"])

    def test_ask_refuse_un_destinataire_inconnu(self):
        run_id = self.launched()
        self.assertEqual(self.call("ask", "--run", run_id, "--unit", "u:1", "--to", "wizard", "?")[0], 1)

    def test_remedy_envoie_un_remede_valide(self):
        run_id = self.launched()
        code, _, _ = self.call("remedy", run_id, "retry", "--instruction", "again", "--decided-alone")
        body = self.ports.orchestrator.messages_to(f"run:{run_id}", "remedy")[0].body
        self.assertEqual((code, body), (0, {"remedy": "retry", "instruction": "again", "decided_alone": True}))

    def test_remedy_refuse_un_remede_inconnu(self):
        run_id = self.launched()
        code, _, err = self.call("remedy", run_id, "explode")
        self.assertEqual(code, 1)
        self.assertIn("unknown remedy", err)

    def test_remedy_answer_sans_answer_est_refuse_et_pointe_vers_answer(self):
        """#14 : `answer --instruction` passait la CLI puis tuait le run (`Missing --body` côté Orca)."""
        run_id = self.launched()
        code, _, err = self.call("remedy", run_id, "answer", "--instruction", "use sqlite")
        self.assertEqual(code, 1)
        self.assertIn("--answer", err)
        self.assertEqual(self.ports.orchestrator.messages_to(f"run:{run_id}", "remedy"), [])

    def test_remedy_retry_avec_node_est_refuse_et_pointe_vers_send_back(self):
        """#23 : `retry --node code` répondait « sent » puis rejouait le nœud courant, `--node` ignoré."""
        run_id = self.launched()
        code, _, err = self.call("remedy", run_id, "retry", "--node", "code", "--instruction", "rebase")
        self.assertEqual(code, 1)
        self.assertIn("send_back", err)
        self.assertEqual(self.ports.orchestrator.messages_to(f"run:{run_id}", "remedy"), [])

    def test_status_montre_runs_escalades_et_missions(self):
        run_id = self.launched()
        state = self.ports.store.load_run(run_id)
        state.update(status="escalated")
        self.ports.store.save_run(state)
        self.ports.store.append(run_id, "escalation", "code", {"cause": "code.blocked", "context": "stuck",
                                                              "tried": {"passes": 1}, "to": "first-mate"})
        self.ports.code_host.add_milestone(PROJECT, "CAP-1", ORDERS)
        self.call("mission", "start", "--project", PROJECT, "--milestone", "CAP-1")
        _, out, _ = self.call("status", "--project", PROJECT)
        for text in (run_id, "cause code.blocked", "stuck", "acme/app:CAP-1", "ship CAP-1"):
            self.assertIn(text, out)

    def test_status_liste_les_runs_parques_qui_se_reprennent(self):
        self.assertIn("Parked runs:\n  (none)\n", self.call("status")[1])
        run_id = self.launched()
        parked = {**self.ports.store.load_run(run_id), "status": "parked", "node": "code"}
        self.ports.store.save_run(parked)
        self.assertIn(f"Parked runs:\n  {run_id} ({PROJECT}#42) at code: runwright resume {run_id}\n",
                      self.call("status", "--project", PROJECT)[1])
        self.ports.store.save_run({**parked, "context": {**parked["context"], "abandoned": {"by": "director"}}})
        self.assertIn("Parked runs:\n  (none)\n", self.call("status")[1])

    def test_status_tait_un_run_parque_par_son_workflow(self):
        run_id = self.launched()
        self.ports.store.save_run({**self.ports.store.load_run(run_id), "status": "parked", "node": "code",
                                   "history": [{"node": "code", "result": "done", "at": 0}]})
        flow = launching.known_workflow(self.config, "quick")
        flow.nodes["code"].on["done"].next = "park"
        with mock.patch.object(launching, "known_workflow", return_value=flow):
            self.assertIn("Parked runs:\n  (none)\n", self.call("status")[1])

    def test_dock_et_sail_affichent_leur_rapport_et_status_dit_l_etat(self):
        _, out, _ = self.call("status")
        self.assertTrue(out.startswith("Machine: sailing\n"), out)
        run_id = self.launched()
        code, out, _ = self.call("dock", "--caller", "director")
        self.assertEqual(0, code)
        self.assertIn(run_id, out)
        self.assertIn(f"Machine: docking (1 run finishing: {run_id})", self.call("status")[1])
        code, out, _ = self.call("sail", "--caller", "director")
        self.assertEqual(0, code)
        self.assertIn("Machine: sailing", self.call("status")[1])

    def test_sans_appelant_dock_et_sail_sont_du_director_et_le_first_mate_l_apprend(self):
        with mock.patch.dict(os.environ):
            os.environ.pop("RUNWRIGHT_CALLER", None)
            self.call("dock")
            self.call("sail")
        facts = [(m.to, m.body["fact"]) for m in self.ports.orchestrator.sent if m.kind == "fact"]
        self.assertEqual([("first-mate", "machine.docking"), ("first-mate", "machine.sailing")], facts)
        self.assertEqual(["director", "director"], [e["data"]["by"] for e in self.ports.store.events("machine", "dock")])

    def test_les_boutons_du_dashboard_jouent_dock_et_sail_et_traduisent_le_refus(self):
        commands = cli._dock_commands(self.home, lambda _dir: (self.ports, self.config), server.Refused)
        run_id = self.launched()
        self.assertIn(run_id, commands["dock"](True)[0])
        self.assertEqual("sailing", commands["sail"]()[0])
        by = [e["data"]["by"] for e in self.ports.store.events("machine", "dock")]
        self.assertEqual(["director (dashboard)"] * 2, by)
        with mock.patch.object(cli.docking, "dock", side_effect=cli.docking.DockRefused("no")):
            with self.assertRaisesRegex(server.Refused, "no"):
                commands["dock"](False)

    def test_dock_est_refuse_a_un_captain(self):
        code, _, err = self.call("dock", "--park-gated", env={"RUNWRIGHT_CALLER": "captain:acme/app:CAP-1"})
        self.assertEqual(1, code)
        self.assertTrue(err.startswith("refused: a captain cannot dock or sail"), err)

    def test_le_journal_de_la_machine_dit_qui_a_mis_a_quai(self):
        self.call("dock", "--caller", "director")
        self.call("sail", "--caller", "first-mate")
        code, out, _ = self.call("journal", "machine", "--full")
        self.assertEqual(0, code)
        for text in ("dock", "docking", "director", "sailing", "first-mate"):
            self.assertIn(text, out)

    def journaled(self, *events):
        """Un run lancé (son `run_started`), puis les événements donnés : (kind, node, data)."""
        run_id = self.launched()
        for kind, node, data in events:
            self.ports.store.append(run_id, kind, node, data)
        return run_id

    def test_journal_affiche_l_en_tete_puis_une_ligne_par_evenement(self):
        run_id = self.journaled(("node_started", "frame", {"passage": 1}),
                                ("worker_started", "frame", {"worker": "w1", "role": "product", "repo": None}),
                                ("worker_report", "frame", {"result": "done", "summary": "Framed.", "repo": None}))
        state, last = self.ports.store.load_run(run_id), self.ports.store.events(run_id)[-1]
        code, out, _ = self.call("journal", run_id)
        header, *lines = out.splitlines()
        self.assertEqual((code, header), (0, f"Journal of run {run_id}: quick on {PROJECT}#42, {state['status']} "
                                             f"at node {state['node']}, 4 event(s)"))
        self.assertEqual(len(lines), 4)
        self.assertEqual(lines[-1], f"{last['id']}  {last['at']}  worker_report  frame  done: Framed.")

    def test_journal_coupe_un_long_resume_sauf_avec_full(self):
        summary = "\n".join(["a" * 133, "b" * 133, "c" * 132])
        run_id = self.journaled(("worker_report", "frame", {"result": "done", "summary": summary}))
        _, out, _ = self.call("journal", run_id)
        line = out.splitlines()[-1]
        self.assertEqual(len(out.splitlines()), 3)
        self.assertEqual(line.split("  ", 4)[4], "done: " + "a" * 113 + "…")
        _, out, _ = self.call("journal", run_id, "--full")
        self.assertIn(f"    summary: {'a' * 133}\n      {'b' * 133}\n      {'c' * 132}\n", out)

    def test_journal_montre_une_escalade_non_livree_entiere_avec_full(self):
        context = "x" * 900
        run_id = self.journaled(("escalation", "review", {"cause": "review.bad_report", "context": context,
                                                          "tried": {"passes": 1}, "to": "first-mate",
                                                          "undelivered": True, "error": "box closed"}))
        _, out, _ = self.call("journal", run_id, "--kind", "escalation", "--full")
        header, line, *block = out.splitlines()
        self.assertIn("1 event(s)", header)
        self.assertEqual(line.split("  ", 4)[4],
                         f"review.bad_report to first-mate: {context} (undelivered: box closed)")
        for expected in (f"    context: {context}", '    tried: {"passes": 1}', "    undelivered: true",
                         "    error: box closed"):
            self.assertIn(expected, block)
        _, out, _ = self.call("journal", run_id, "--kind", "escalation")
        summary = out.splitlines()[-1].split("  ", 4)[4]
        self.assertEqual((len(summary), summary[-1]), (120, "…"))

    def test_journal_ne_montre_que_les_evenements_du_noeud_demande(self):
        run_id = self.journaled(*(("node_started", node, {"passage": 1}) for node in ("frame", "plan", "review")),
                                ("node_result", "plan", {"result": "done"}))
        _, out, _ = self.call("journal", run_id, "--node", "plan")
        header, *lines = out.splitlines()
        self.assertTrue(header.endswith(", 2 event(s)"), header)
        self.assertEqual([line.split("  ")[2:4] for line in lines],
                         [["node_started", "plan"], ["node_result", "plan"]])

    def test_journal_ne_montre_que_les_derniers_evenements_apres_les_filtres(self):
        run_id = self.journaled(*(("remedy" if n % 7 == 0 else "node_result", "code", {"remedy": "retry"})
                                  for n in range(29)))
        ids = [event["id"] for event in self.ports.store.events(run_id)]
        remedies = [event["id"] for event in self.ports.store.events(run_id, "remedy")]
        for options, expected in ((("--last", "5"), ids[-5:]), (("--kind", "remedy", "--last", "2"), remedies[-2:])):
            _, out, _ = self.call("journal", run_id, *options)
            header, *lines = out.splitlines()
            self.assertTrue(header.endswith(f", {len(expected)} event(s)"), header)
            self.assertEqual([int(line.split("  ")[0]) for line in lines], expected)

    def test_journal_dit_ce_que_le_run_a_ignore(self):
        run_id = self.journaled(("remedy", "code", {"ignored": "no escalation open"}),
                                ("fact", "code", {"ignored": "report", "sender": "worker:ctx_1"}))
        _, out, _ = self.call("journal", run_id)
        self.assertEqual([line.split("  ", 4)[4] for line in out.splitlines()[-2:]],
                         ["ignored: no escalation open", "ignored report from worker:ctx_1"])

    def test_journal_d_un_id_inconnu_est_une_erreur(self):
        code, out, err = self.call("journal", "nope")
        self.assertEqual((code, out, err), (1, "", "error: unknown run 'nope'\n"))

    def test_journal_lit_un_journal_qui_n_est_pas_un_run(self):
        for issue in (1, 2):
            self.ports.store.append("defects:o/p", "issue_filed", None, {"issue": issue})
        code, out, _ = self.call("journal", "defects:o/p")
        header, *lines = out.splitlines()
        self.assertEqual((code, header), (0, "Journal defects:o/p: 2 event(s)"))
        self.assertEqual([line.split("  ", 2)[2] for line in lines],
                         ['issue_filed  -  {"issue":1}', 'issue_filed  -  {"issue":2}'])

    def test_journal_sans_evenement_apres_les_filtres_dit_none(self):
        run_id = self.launched()
        code, out, _ = self.call("journal", run_id, "--kind", "nothing_like_this")
        header, *lines = out.splitlines()
        self.assertEqual((code, lines), (0, ["  none"]))
        self.assertTrue(header.endswith(", 0 event(s)"), header)

    def test_journal_refuse_un_last_nul(self):
        with self.assertRaises(SystemExit) as refused:
            self.call("journal", "r", "--last", "0")
        self.assertEqual(refused.exception.code, 2)

    def test_progress_envoie_une_note_au_run(self):
        run_id = self.launched()
        code, _, _ = self.call("progress", "--run", run_id, "--unit", "u:1", "starting Docker")
        sent = self.ports.orchestrator.messages_to(f"run:{run_id}", "fact")[0]
        self.assertEqual((code, sent.body), (0, {"fact": "worker.progress", "text": "starting Docker", "unit": "u:1"}))

    def test_status_dit_quel_worker_le_run_attend_et_sa_derniere_note(self):
        run_id = self.launched()
        state = self.ports.store.load_run(run_id)
        state.update(status="waiting", waiting={"units": [
            {"key": "u:1", "worker": "w7", "result": None, "repo": {"name": "web"}, "active_at": 0}]})
        self.ports.store.save_run(state)
        self.ports.store.append(run_id, "fact", "code", {"fact": "worker.progress", "text": "starting Docker",
                                                         "unit": "u:1"})
        _, out, _ = self.call("status", "--project", PROJECT)
        self.assertIn("waiting for worker w7 on web, silent", out)
        self.assertIn("last progress: starting Docker", out)

    def test_check_affiche_puis_acquitte_le_non_lu(self):
        self.ports.orchestrator.send("first-mate", "fact", {"fact": "ci.red", "subject": "pr 3"}, "monitor")
        _, out, _ = self.call("check")
        self.assertIn("ci.red", out)
        self.assertFalse(self.ports.orchestrator.has_unread("first-mate"))
        self.assertIn("No unread", self.call("check")[1])

    def test_check_lit_la_boite_d_un_captain(self):
        address = "captain:acme/app:CAP-1"
        self.ports.orchestrator.send(address, "escalation", {"run": "r1", "node": "code", "cause": "x",
                                                             "context": "c", "tried": {}}, "run:r1")
        _, out, _ = self.call("check", "--as", address)
        self.assertIn("cause x", out)

    def test_mission_start_report_close(self):
        self.ports.code_host.add_milestone(PROJECT, "CAP-1", ORDERS)
        self.assertEqual(self.call("mission", "start", "--project", PROJECT, "--milestone", "CAP-1")[0], 0)
        self.assertEqual(self.call("mission", "report", "--project", PROJECT, "--milestone", "CAP-1",
                                   "--text", "done")[0], 0)
        self.assertEqual(self.call("mission", "close", "--project", PROJECT, "--milestone", "CAP-1")[0], 0)
        self.assertEqual(self.ports.store.mission("acme/app:CAP-1")["status"], "closed")

    def test_mission_start_dit_le_refus_d_orca_sans_trace(self):
        """#85 : une erreur Orca à l'ouverture du captain est dite en une ligne, pas en traceback."""
        from runwright.adapters.orca import OrcaError
        self.ports.code_host.add_milestone(PROJECT, "CAP-1", ORDERS)
        self.ports.orchestrator.open_box = mock.Mock(side_effect=OrcaError("orca orchestration run-create failed: "
                                                                           "error: consumer_fenced"))
        code, _, err = self.call("mission", "start", "--project", PROJECT, "--milestone", "CAP-1")
        self.assertEqual(code, 1)
        self.assertIn("consumer_fenced", err)

    def test_mission_reload_dit_les_cles_changees(self):
        self.ports.code_host.add_milestone(PROJECT, "CAP-1", ORDERS)
        self.call("mission", "start", "--project", PROJECT, "--milestone", "CAP-1")
        self.ports.code_host.add_milestone(PROJECT, "CAP-1", ORDERS.replace('["quick"]', '["quick", "build"]'))
        code, out, _ = self.call("mission", "reload", "--project", PROJECT, "--milestone", "CAP-1")
        self.assertEqual((code, out), (0, "Reloaded the orders of mission acme/app:CAP-1: changed workflows.\n"))

    def test_mission_reload_sans_changement_le_dit(self):
        self.ports.code_host.add_milestone(PROJECT, "CAP-1", ORDERS)
        self.call("mission", "start", "--project", PROJECT, "--milestone", "CAP-1")
        code, out, _ = self.call("mission", "reload", "--project", PROJECT, "--milestone", "CAP-1")
        self.assertEqual((code, out), (0, "Orders of mission acme/app:CAP-1 unchanged.\n"))

    def test_tell_depose_une_note_que_le_monitor_signale(self):
        address = "captain:acme/app:CAP-1"
        self.ports.store.save_agent(address, "term_c", "running")
        text = "Pause the build of #50, I review it first"
        code, out, _ = self.call("tell", address, text, "--as", "director")
        self.assertEqual((code, out), (0, f"Told {address}.\n"))
        [note] = self.ports.orchestrator.messages_to(address)
        self.assertEqual((note.kind, note.sender), ("fact", "director"))
        self.assertEqual(note.body, {"fact": "note", "subject": "director", "detail": {"text": text}})
        self.assertEqual(monitor.wake_agents(self.ports, {}), [f"woke {address} (1 unread)"])

    def test_tell_parle_au_nom_de_l_appelant_par_defaut(self):
        self.ports.store.save_agent("first-mate", "term_f", "running")
        self.call("tell", "first-mate", "hi", env={"RUNWRIGHT_CALLER": "captain:acme/app:CAP-1"})
        self.assertEqual(self.ports.orchestrator.messages_to("first-mate")[0].sender, "captain:acme/app:CAP-1")

    def test_check_affiche_une_note_lisible(self):
        address = "captain:acme/app:CAP-1"
        self.ports.store.save_agent(address, "term_c", "running")
        self.call("tell", address, "Pause the build of #50, I review it first", "--as", "director")
        _, out, _ = self.call("check", "--as", address)
        self.assertIn("\n    note from director: Pause the build of #50, I review it first\n", out)

    def test_tell_refuse_une_adresse_inconnue_ou_un_message_vide(self):
        self.ports.store.save_agent("first-mate", "term_f", "running")
        self.ports.store.save_agent("monitor", "term_m", "running")
        self.ports.store.save_agent("captain:acme/app:OLD", "term_o", "closed")
        for address in ("captain:acme/app:OLD", "captain:acme/app:NEVER", "run:improve-1", "monitor"):
            code, _, err = self.call("tell", address, "hi")
            self.assertEqual((code, err), (1, f"refused: unknown agent {address}: tell reaches the first-mate or "
                                              f"the captain of an active mission\n"))
        code, _, err = self.call("tell", "first-mate", "  ")
        self.assertEqual((code, err), (1, "refused: the message is empty\n"))
        self.assertEqual(self.ports.orchestrator.sent, [])

    def test_workflows_valide_les_workflows_integres(self):
        code, out, _ = self.call("workflows")
        self.assertEqual(code, 0)
        self.assertIn("quick: ok", out)

    def _machine_workflow(self, name, text):
        """Un workflow dans `<home>/workflows/` d'un home propre au test ; rend le chemin du fichier."""
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        patcher = mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": home.name})
        patcher.start()
        self.addCleanup(patcher.stop)
        (Path(home.name) / "workflows").mkdir()
        file = Path(home.name) / "workflows" / f"{name}.yaml"
        file.write_text(text)
        return file

    def test_c3_workflows_dit_la_couche_de_chaque_fichier(self):
        self._machine_workflow("build", (plugin_root() / "workflows" / "build.yaml").read_text())
        code, out, _ = self.call("workflows")
        lines = out.splitlines()
        self.assertEqual(0, code, out)
        self.assertTrue(any(l.startswith("build: ok (building, input: issue) [machine, overrides plugin]") for l in lines))
        self.assertTrue(any(l.startswith("build: ok (building, input: issue) [plugin, overridden by machine]") for l in lines))
        self.assertTrue(any(l.startswith("quick: ok") and "[plugin]" in l for l in lines))

    def test_c3_un_workflow_invalide_de_la_machine_dit_son_fichier_et_sa_ligne_et_sort_en_1(self):
        file = self._machine_workflow("broken", "name: broken\nfamily: nope\n")
        code, out, _ = self.call("workflows")
        self.assertEqual(1, code)
        self.assertIn(f"broken: INVALID [machine], {file}: missing key 'input'", out)

    def test_c4_un_workflow_de_la_machine_n_utilise_pas_une_action_de_projet(self):
        """`reindex` n'est déclarée que dans la config du projet : le workflow partagé est invalide."""
        self.config.setdefault("actions", {})["reindex"] = {"run": "echo"}
        file = self._machine_workflow("shared", "name: shared\nfamily: building\ninput: issue\nstart: index\n"
                                                "nodes:\n  index:\n    action: reindex\n    on:\n      ok: done\n")
        code, out, _ = self.call("workflows")
        self.assertEqual(1, code)
        self.assertIn(f"shared: INVALID [machine], {file}: line 7: unknown action 'reindex' in node 'index'", out)

    def test_c5_workflows_ne_cree_pas_le_dossier_de_la_machine(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        with mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": home.name}):
            code, out, _ = self.call("workflows")
        self.assertEqual(0, code, out)
        self.assertFalse((Path(home.name) / "workflows").exists())

    def test_run_joue_un_run_jusqu_a_sa_fin_et_note_son_processus(self):
        run_id = launch(self.ports, self.config, "shape", PROJECT, request="idea")
        self.ports.orchestrator.script("product", [{"result": "done", "summary": "ready"}])
        self.ports.orchestrator.script("architect", [{"result": "agreed", "summary": "S"}])
        code, out, _ = self.call("run", run_id, env={"ORCA_TERMINAL_HANDLE": "term_9"})
        self.assertEqual(self.ports.store.load_run(run_id)["status"], "done", out)
        self.assertEqual(code, 0)
        self.assertEqual(self.ports.store.events(run_id, "run_finished")[0]["data"]["status"], "done")

    def test_run_sur_un_run_failed_le_rejoue_depuis_son_noeud_sans_rejouer_les_passes(self):
        run_id = launch(self.ports, self.config, "shape", PROJECT, request="idea")
        self.ports.orchestrator.script("product", [{"result": "done", "summary": "ready"}])
        state = self.ports.store.load_run(run_id)
        state.update(status="failed", node="advice", passes={"frame": 1, "advice": 1},
                     context={"repos": {PROJECT: {"branch": "runwright/shape-x", "worktree": "/work/app-wt"}}})
        self.ports.store.save_run(state)
        self.ports.orchestrator.script("architect", [{"result": "agreed", "summary": "S"}])
        code, out, err = self.call("run", run_id)
        self.assertIn("resumed at node advice", out, err)
        self.assertEqual((code, self.ports.store.load_run(run_id)["status"]), (0, "done"), err)
        self.assertEqual([w["role"] for w in self.ports.orchestrator.started], ["architect"])

    def test_run_et_resume_prennent_la_config_du_projet_du_run_meme_lances_depuis_la_machine(self):
        with tempfile.TemporaryDirectory() as project_dir:
            os.makedirs(os.path.join(project_dir, ".runwright"))
            with open(os.path.join(project_dir, ".runwright", "config.toml"), "w") as handle:
                handle.write(f'project = "{PROJECT}"\n[[repos]]\nname = "api"\npath = "/r/api"\n')
            self.config["projects"] = {"app": {"project": PROJECT, "path": project_dir}}
            run_id = launch(self.ports, self.config, "shape", PROJECT, request="idea")
            self.ports.store.save_run({**self.ports.store.load_run(run_id), "status": "failed"})
            cwds, configs = [], []
            self.ports.orchestrator.open_terminal = lambda title, command, cwd: cwds.append(cwd) or "term_1"
            self.assertEqual(self.call("resume", run_id)[0], 0)
            self.assertEqual(cwds, [project_dir])
            with mock.patch("runwright.cli._play", lambda ports, config, state: configs.append(ports.config) or "done"):
                self.call("run", run_id)
            self.assertEqual([repo["name"] for repo in configs[0]["repos"]], ["api"])

    def test_resume_ouvre_un_terminal_pour_un_run_failed(self):
        run_id = launch(self.ports, self.config, "shape", PROJECT, request="idea")
        state = self.ports.store.load_run(run_id)
        self.ports.store.save_run({**state, "status": "failed"})
        code, out, _ = self.call("resume", run_id)
        self.assertEqual(code, 0, out)
        self.assertEqual(self.ports.store.load_run(run_id)["status"], "running")

    def test_resume_transmet_son_instruction_au_noeud_repris(self):
        run_id = self.launched()
        self.ports.store.save_run({**self.ports.store.load_run(run_id), "status": "parked", "node": "code"})
        code, _, err = self.call("resume", run_id, "--instruction", "apply the review on X")
        self.assertEqual(0, code, err)
        state = self.ports.store.load_run(run_id)
        self.assertIn("apply the review on X", state["context"]["instructions"]["code"])

    def test_abandon_affiche_le_rapport(self):
        run_id = self.launched()
        self.ports.store.save_run({**self.ports.store.load_run(run_id), "status": "parked"})
        code, out, err = self.call("abandon", run_id, "--caller", "director")
        self.assertEqual((0, f"Abandoned run {run_id}: removed 0 worktree(s)\n"), (code, out), err)
        self.assertEqual("director", self.ports.store.load_run(run_id)["context"]["abandoned"]["by"])

    def test_abandon_accepte_un_shaping_interactif_ouvert(self):
        self.ports.store.save_run({**self.ports.store.load_run(self.launched()), "id": "shape-req-0001",
                                   "trust": "interactive", "status": "running", "context": {}})
        code, out, err = self.call("abandon", "shape-req-0001", "--caller", "director")
        self.assertEqual((0, "Abandoned run shape-req-0001: removed 0 worktree(s)\n"), (code, out), err)
        self.assertEqual("parked", self.ports.store.load_run("shape-req-0001")["status"])

    def test_resume_d_un_run_vivant_est_refuse(self):
        run_id = launch(self.ports, self.config, "shape", PROJECT, request="idea")
        code, _, err = self.call("resume", run_id)
        self.assertEqual(code, 1)
        self.assertIn("only a parked or failed run", err)

    def test_setup_affiche_ce_qui_est_cree_puis_ce_qui_existait(self):
        with tempfile.TemporaryDirectory() as home:
            code, out, _ = self.call("setup", env={"RUNWRIGHT_HOME": home})
            self.assertEqual(code, 0)
            self.assertIn("first-mate terminal: created", out)
            self.assertIn(f"launcher {os.environ['HOME']}/.local/bin/runwright: installed", out)
            _, again, _ = self.call("setup", env={"RUNWRIGHT_HOME": home})
            self.assertIn("first-mate terminal: already alive", again)
            self.assertIn("already there", again)

    def test_upgrade_affiche_son_rapport_puis_refuse_depuis_un_agent(self):
        code, out, _ = self.call("upgrade")
        self.assertEqual(code, 0)
        self.assertIn("version: unknown -> ", out)
        code, _, err = self.call("upgrade", env={"RUNWRIGHT_CALLER": "first-mate"})
        self.assertEqual(code, 1)
        self.assertIn("refused: runwright upgrade must run from the director's own session", err)

    def test_upgrade_restart_sessions_rouvre_la_session_du_first_mate(self):
        code, out, _ = self.call("upgrade", "--restart-sessions")
        self.assertEqual(code, 0)
        self.assertIn("first-mate: session restarted in a new terminal", out)

    def test_project_trouve_le_dossier_du_projet_dans_le_registre_de_la_machine(self):
        with tempfile.TemporaryDirectory() as home:
            with open(os.path.join(home, "config.toml"), "w") as handle:
                handle.write(f'[projects.app]\nproject = "{PROJECT}"\npath = "/work/app"\n')
            dirs = []
            with mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": home}), contextlib.redirect_stdout(io.StringIO()):
                cli.main(["next", "--project", PROJECT], wiring=lambda d: dirs.append(d) or (self.ports, self.config))
                cli.main(["--project-dir", "/elsewhere", "next", "--project", PROJECT],
                         wiring=lambda d: dirs.append(d) or (self.ports, self.config))
                cli.main(["next", "--project", "acme/unknown"],
                         wiring=lambda d: dirs.append(d) or (self.ports, self.config))
        self.assertEqual(dirs, ["/work/app", "/elsewhere", os.getcwd()])

    def test_doctor_sort_en_1_des_qu_un_controle_est_en_echec(self):
        code, out, _ = self.call("doctor")
        self.assertEqual(code, 1, out)
        self.assertIn("failing machine: terminal monitor: not alive -> runwright setup\n", out)
        self.assertRegex(out, r"\ndoctor: \d+ ok, \d+ warning\(s\), \d+ failing\n$")

    def test_doctor_sans_dossier_runwright_le_dit_et_ne_cree_rien(self):
        # le vrai assemblage (`cli.wire`), sur un HOME vide ; seuls les outils sont simulés
        self.close_wired_stores()
        with tempfile.TemporaryDirectory() as home, mock.patch.dict(os.environ, {"HOME": home}), \
                mock.patch("runwright.adapters.orca.subprocess") as orca, \
                contextlib.redirect_stdout(io.StringIO()) as out:
            for variable in ("RUNWRIGHT_HOME", "RUNWRIGHT_DB", "RUNWRIGHT_FAKE"):
                os.environ.pop(variable, None)  # `patch.dict` les remet en sortant
            orca.run.return_value = mock.Mock(returncode=1, stdout="", stderr="no orca")
            code = cli.main(["doctor"])
            created = os.listdir(home)
        self.assertEqual(code, 1)
        self.assertIn(f"failing machine: home: {home}/.runwright does not exist -> runwright setup\n", out.getvalue())
        self.assertIn("failing machine: terminal monitor: not alive -> runwright setup\n", out.getvalue())
        self.assertIn("failing machine: mailbox first-mate: ", out.getvalue())
        self.assertEqual(created, [])

    def two_projects(self):
        self.config["projects"] = {"flownest": {"project": "FlowNestFR/flownest", "path": "/gone/flownest"},
                                   "app": {"project": PROJECT, "path": "/gone/app"}}

    def test_e8_doctor_project_garde_la_machine_et_ce_seul_projet(self):
        self.two_projects()
        for name in ("flownest", "FlowNestFR/flownest"):
            _, out, _ = self.call("doctor", "--project", name)
            self.assertIn(" machine: tool git: ", out)
            self.assertIn("failing flownest: registry: ", out)
            self.assertNotIn(" app: ", out)
        _, out, _ = self.call("doctor")
        self.assertIn(" app: ", out)

    def test_e8_doctor_d_un_projet_inconnu_est_une_erreur(self):
        self.two_projects()
        self.assertEqual(self.call("doctor", "--project", "nope"),
                         (1, "", "error: nope is not a registered project\n"))

    def test_e8_une_base_oubliee_ailleurs_ne_salit_pas_le_stderr_du_doctor(self):
        """#43 : le ramasse-miettes finalise une connexion SQLite qu'un autre test a laissée ouverte pendant que `call`
        entre dans son `with` (stderr déjà capturé, filtre des ResourceWarning pas encore posé) : l'avertissement
        atterrit dans le stderr du CLI. On rejoue ce moment de façon déterministe : l'env passé à `call` lâche la
        dernière référence à une connexion ouverte et lance le ramasse-miettes quand `mock.patch.dict` le copie."""
        self.two_projects()
        env = _LacheUneBaseOuverte(sqlite3.connect(":memory:"))
        with warnings.catch_warnings():
            warnings.simplefilter("default", ResourceWarning)  # comme le lanceur de unittest, sans -W
            result = self.call("doctor", "--project", "nope", env=env)
        self.assertEqual(result, (1, "", "error: nope is not a registered project\n"))

    def test_e9_setup_et_upgrade_finissent_par_le_doctor_sans_changer_leur_code(self):
        for command, own in (("setup", "dashboard terminal: "), ("upgrade", "version: unknown -> ")):
            with self.subTest(command), tempfile.TemporaryDirectory() as home:
                self.ports.store.save_agent("monitor", "dead", "running", "")
                self.ports.orchestrator.terminal_alive = lambda terminal: terminal != "dead"
                self.two_projects()  # deux dossiers disparus : des échecs, mais un code de sortie 0
                code, out, _ = self.call(command, env={"RUNWRIGHT_HOME": home})
                report, doctor_lines = out.split("\n\n", 1)
                self.assertEqual(code, 0, out)
                self.assertIn(own, report)
                self.assertNotIn(" machine: ", report)
                self.assertIn("ok      machine: terminal monitor: alive", doctor_lines)
                self.assertIn("failing app: registry: ", doctor_lines)
                self.assertRegex(doctor_lines, r"\ndoctor: \d+ ok, \d+ warning\(s\), [1-9]\d* failing\n$")

    def test_statusline_ne_casse_jamais_et_sort_avec_0(self):
        with mock.patch("sys.stdin", io.StringIO("pas du json")):
            code, out, err = self.call("statusline")
        self.assertEqual((code, err), (0, ""))

    def test_run_inconnu_est_une_erreur(self):
        self.assertEqual(self.call("run", "ghost")[0], 1)

    def test_runwright_fake_assemble_les_fakes(self):
        self.close_wired_stores()
        with mock.patch.dict(os.environ, {"RUNWRIGHT_FAKE": "1"}), contextlib.redirect_stdout(io.StringIO()) as out:
            code = cli.main(["launch", "shape", "--project", PROJECT, "--request", "an idea"])
        self.assertEqual(code, 0)
        self.assertIn("Launched run shape-req-", out.getvalue())

    def test_un_run_qui_plante_envoie_run_done_failed(self):
        run_id = self.launched()
        with mock.patch("runwright.cli.Run.play", side_effect=RuntimeError("boom")):
            code, _, _ = self.call("run", run_id)
        (fait,) = [m for m in self.ports.orchestrator.messages_to("first-mate", "fact") if m.body["fact"] == "run.done"]
        self.assertEqual((code, fait.body["detail"]["status"]), (1, "failed"))


class InstructionsCommandTest(unittest.TestCase):
    """`runwright instructions` : ce que lit un agent hors prompt, résolu comme pour un tour de rôle."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        self.user_home, self.home, self.project = root / "user", root / "user" / ".runwright", root / "p"
        self.write(self.home / "config.toml", f'[projects.p]\nproject = "acme/p"\npath = "{self.project}"\n')
        self.write(self.project / ".runwright" / "config.toml", 'project = "acme/p"\n')
        patcher = mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": str(self.home)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def write(self, path: Path, content: str = "mine\n") -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
        return path

    def call(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(list(argv), wiring=lambda _dir: self.fail("instructions wires nothing"))
        return code, out.getvalue(), err.getvalue()

    def test_le_captain_lit_son_core_sa_methode_puis_les_ajouts_avec_la_preseance(self):
        extend = self.write(self.home / "roles" / "captain.extend.md")
        code, out, err = self.call("instructions", "--role", "captain", "--project", "p")
        self.assertEqual(0, code, err)
        skill = plugin_root() / "skills" / "captain"
        places = [out.index(each) for each in (f"Core: the skill /runwright:captain ({skill / 'SKILL.md'})",
                                               f"method (plugin): {skill / 'method.md'}",
                                               f"extend (machine): {extend}", "Precedence:")]
        self.assertEqual(sorted(places), places)

    def test_le_projet_du_message_ajoute_sa_couche_au_first_mate(self):
        extend = self.write(self.project / ".runwright" / "roles" / "first-mate.extend.md")
        _, out, _ = self.call("instructions", "--role", "first-mate", "--project", "p")
        self.assertIn(f"- extend (project): {extend}", out)

    def test_ni_le_dossier_de_la_machine_ni_celui_qui_le_contient_ne_sont_un_projet(self):
        self.write(self.home / "roles" / "first-mate.extend.md")
        for folder in (self.home, self.user_home):
            with self.subTest(folder=folder.name):
                code, out, _ = self.call("--project-dir", str(folder), "instructions", "--role", "first-mate")
                self.assertEqual(0, code)
                self.assertIn("extend (machine)", out)
                self.assertNotIn("(project", out)

    def test_un_role_inconnu_est_refuse_avec_les_noms_connus(self):
        code, _, err = self.call("instructions", "--role", "nobody")
        self.assertEqual(1, code)
        self.assertIn("unknown role 'nobody' (one of: product, architect, developer, diagnoser, reviewer, first-mate, "
                      "captain)", err)

    def test_les_agents_et_le_shaping_demandent_leurs_fichiers_a_la_commande(self):
        def skill(name):
            return (plugin_root() / "skills" / name / "SKILL.md").read_text(encoding="utf-8")

        for agent in ("first-mate", "captain"):
            self.assertIn(f"runwright instructions --role {agent}", skill(agent))
            self.assertNotIn(f"roles/{agent}.md", skill(agent))
        for role in ("product", "architect"):
            self.assertIn(f"runwright instructions --role {role}", skill("shape"))


if __name__ == "__main__":
    unittest.main()
