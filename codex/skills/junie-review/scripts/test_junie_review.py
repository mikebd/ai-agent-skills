import contextlib
import fcntl
import io
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

import junie_review as review


def repo_git(root, *args):
    return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)


def fixture(root):
    repo_git(root, "init", "-q")
    repo_git(root, "config", "user.name", "Review Test")
    repo_git(root, "config", "user.email", "review@example.invalid")
    (root / "calculator.py").write_text("def total(a, b):\n    return a + b\n")
    (root / ".gitignore").write_text("ignored.txt\n")
    repo_git(root, "add", "--", "calculator.py", ".gitignore")
    repo_git(root, "commit", "-qm", "test: establish baseline")
    (root / "calculator.py").write_text("def total(a, b):\n    return a - b\n")
    (root / "extra.py").write_text("# new file\n")
    (root / "ignored.txt").write_text("test-ignored-marker\n")


def start_event(task):
    return {"kind": "TaskStartedEvent", "taskId": task}


def model_event(task, model=review.MODEL):
    return {"taskId": task, "event": {"agentEvent": {"kind": "ContextWindowReportEvent",
            "agent": {"kind": "MainAgent"}, "snapshot": {"model": model}}}}


def cost_event(task, cost, unit="USD"):
    return {"taskId": task, "completion": {"taskCostUsd": cost, "quota": {
        "type": "example.TaskQuotaSnapshot.JetBrains", "balanceUnit": unit}}}


def catalog():
    return {"models": [{"id": review.MODEL, "displayName": "Gemini Helium", "efforts": ["high"]}]}


def execution_line(agent=review.AGENT, model=review.MODEL, effort=review.EFFORT):
    return ("2026-12-21 20:24:01.151 [DefaultDispatcher-worker-10] INFO  "
            "c.i.m.l.m.ArtifactRequestExecutorService - "
            f"Executing agent {agent} with parameters AgentParameters(modelParameters="
            f"ModelParameters(model={model}, reasoningEffort={effort})\n")


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.project = self.root / "project"
        self.project.mkdir()
        fixture(self.project)
        self.run = self.root / "run"
        self.run.mkdir()
        self.home = self.root / "home"
        self.session = self.home / "sessions" / "session-test-123"
        self.state = {"project": str(self.project), "plans": [], "paths": [],
                      "round": 0, "failed": False, "session_id": None}
        self.records = []
        self.commands = []

    def fake_execute(self, cmd, project, env, stdout, stderr, prompt=None, timeout=1200):
        if cmd == ["junie", "list-models"]:
            stdout.write_text(json.dumps(catalog()))
            return 0
        self.commands.append(cmd)
        self.session.mkdir(parents=True, exist_ok=True)
        logs = self.home / "logs"
        logs.mkdir(exist_ok=True)
        log = logs / f"run-{len(self.commands)}.log"
        log.write_text(execution_line())
        stderr.write_text(f"Junie version (pid=123): log file: {log}\n")
        (self.session / "summary.json").write_text(json.dumps({"sessionId": self.session.name,
            "projectDir": str(project)}))
        (self.session / "settings.json").write_text(json.dumps({"braveMode": "ON", "model": {"modelId": review.MODEL,
            "effortWireId": review.EFFORT, "providerCode": "jetbrains-ai"}}))
        task = f"task-{len(self.commands)}"
        self.records.extend([start_event(task), model_event(task), cost_event(task, 0.25),
                             {"kind": "TaskState", "taskId": task, "state": "COMPLETED"}])
        (self.session / "events.jsonl").write_text("\n".join(map(json.dumps, self.records)))
        output = Path(cmd[cmd.index("--json-output-file") + 1])
        output.write_text(json.dumps({"sessionId": self.session.name, "result": "Finding F1", "changes": []}))
        return 0

    def run_fake(self, extend=False, execute=None):
        with patch.object(review, "junie_home", return_value=self.home), \
                patch.object(review, "execute", side_effect=execute or self.fake_execute):
            return review.run_round(self.run, self.state, "Review this", extend)

    def test_scope_and_snapshot_detect_untracked_content_and_index_changes(self):
        before = review.snapshot(self.project)
        self.assertIn("extra.py", before["files"])
        self.assertNotIn("ignored.txt", before["files"])
        (self.project / "extra.py").write_text("# changed\n")
        self.assertNotEqual(before, review.snapshot(self.project))
        repo_git(self.project, "add", "calculator.py")
        (self.project / "calculator.py").write_text("def total(a,b):\n    return 0\n")
        self.assertNotEqual(before["index"], review.snapshot(self.project)["index"])
        staged, unstaged, untracked = review.changes(self.project, ["calculator.py"])
        self.assertIn(b"return a - b", staged)
        self.assertIn(b"return 0", unstaged)
        self.assertEqual(b"", untracked)

    def test_prompt_includes_selected_plan_and_nonignored_inventory(self):
        self.state["plans"] = ["/example/plan.md"]
        text = review.prompt_for(self.project, self.state, "Focus on invariants")
        self.assertIn(b"/example/plan.md", text)
        self.assertIn(b"extra.py", text)
        self.assertIn(b"return a - b", text)
        self.assertNotIn(b"ignored.txt", text)
        self.assertNotIn(b"test-ignored-marker", text)

    def test_catalog_rejects_missing_or_wrong_effort(self):
        review.model_catalog(catalog())
        for data in ({}, {"models": []}, {"models": [{"id": review.MODEL,
                      "displayName": "Gemini Helium", "efforts": ["low"]}]}):
            with self.subTest(data=data), self.assertRaises(review.ReviewError):
                review.model_catalog(data)

    def test_continue_same_model_agent_session_and_round_limit(self):
        for _ in range(3):
            self.assertEqual("Finding F1", self.run_fake())
        self.assertNotIn("--session-id", self.commands[0])
        for cmd in self.commands:
            self.assertEqual(review.MODEL, cmd[cmd.index("--model") + 1])
            self.assertEqual(review.EFFORT, cmd[cmd.index("--effort") + 1])
            self.assertEqual(review.AGENT, cmd[cmd.index("--agent") + 1])
        self.assertEqual(self.session.name, self.commands[1][-1])
        with self.assertRaisesRegex(review.ReviewError, "Three-round limit"):
            self.run_fake()
        self.run_fake(extend=True)
        self.assertEqual(4, self.state["round"])
        with self.assertRaises(review.ReviewError):
            self.run_fake()

    def test_only_scoped_git_mcp_is_configured_for_the_round(self):
        (self.project / "-notes.md").write_text("# review notes\n")
        self.state["paths"] = ["calculator.py", "-notes.md"]
        self.run_fake()
        cmd = self.commands[0]
        self.assertEqual("false", cmd[cmd.index("--mcp-default-locations") + 1])
        directory = Path(cmd[cmd.index("--mcp-location") + 1])
        config = json.loads((directory / "mcp.json").read_text())["mcpServers"]
        self.assertEqual({"review-git"}, set(config))
        args = config["review-git"]["args"]
        self.assertEqual(["-I", "-B"], args[:2])
        self.assertEqual([f"--project={self.project}", "--path=calculator.py", "--path=-notes.md"], args[3:])
        request = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                   "params": {"name": "status", "arguments": {}}}
        result = subprocess.run([config["review-git"]["command"], *args], input=json.dumps(request) + "\n",
                                text=True, capture_output=True, timeout=30, check=True)
        reply = json.loads(result.stdout)["result"]
        self.assertFalse(reply["isError"])
        self.assertIn("-notes.md", reply["content"][0]["text"])
        self.assertNotIn("extra.py", reply["content"][0]["text"])

    def test_abort_wrong_primary_model_even_with_correct_settings(self):
        def mismatch(*args, **kwargs):
            code = self.fake_execute(*args, **kwargs)
            if len(self.commands) and args[0][0:2] != ["junie", "list-models"]:
                self.records.append(model_event("task-1", "other-model"))
                (self.session / "events.jsonl").write_text("\n".join(map(json.dumps, self.records)))
            return code
        with self.assertRaisesRegex(review.ReviewError, "primary model"):
            self.run_fake(execute=mismatch)
        self.assertTrue(review.read_json(self.run / "state.json")["failed"])
        with self.assertRaisesRegex(review.ReviewError, "previously stopped"):
            self.run_fake()

    def test_detect_mutation_and_do_not_restore(self):
        def edit(*args, **kwargs):
            code = self.fake_execute(*args, **kwargs)
            if args[0][0:2] != ["junie", "list-models"]:
                (self.project / "extra.py").write_text("unexpected mutation\n")
            return code
        with self.assertRaisesRegex(review.ReviewError, "Worktree or Git index changed"):
            self.run_fake(execute=edit)
        self.assertEqual("unexpected mutation\n", (self.project / "extra.py").read_text())

    def test_intent_to_add_during_review_is_not_a_content_change(self):
        (self.project / "empty-new.py").touch()
        before = review.snapshot(self.project)
        def manual_compare(*args, **kwargs):
            code = self.fake_execute(*args, **kwargs)
            if "--json-output-file" in args[0]:
                repo_git(self.project, "add", "-N", ".")
            return code
        self.assertEqual("Finding F1", self.run_fake(execute=manual_compare))
        self.assertEqual(before, review.snapshot(self.project))
        self.assertIn(b" A extra.py", repo_git(self.project, "status", "--porcelain=v1").stdout)
        self.assertEqual(b"", repo_git(self.project, "diff", "--cached").stdout)

    def test_intent_to_add_does_not_hide_file_changes_or_real_staging(self):
        before = review.snapshot(self.project)
        repo_git(self.project, "add", "-N", ".")
        self.assertEqual(before, review.snapshot(self.project))
        (self.project / "extra.py").write_text("# edited during review\n")
        self.assertNotEqual(before, review.snapshot(self.project))
        (self.project / "extra.py").write_text("# new file\n")
        repo_git(self.project, "add", "extra.py")
        self.assertNotEqual(before, review.snapshot(self.project))
        self.assertNotEqual(before["index"], review.snapshot(self.project)["index"])

    def test_visual_diff_preparation_preserves_unstaged_rename(self):
        (self.project / "calculator.py").rename(self.project / "renamed.py")
        before = review.snapshot(self.project)

        def manual_compare(*args, **kwargs):
            code = self.fake_execute(*args, **kwargs)
            if "--json-output-file" in args[0]:
                repo_git(self.project, "add", "-N", "--ignore-removal", ".")
            return code

        self.assertEqual("Finding F1", self.run_fake(execute=manual_compare))
        self.assertEqual(before, review.snapshot(self.project))
        self.assertEqual(b"", repo_git(self.project, "diff", "--cached").stdout)
        self.assertIn(b"renamed.py", repo_git(self.project, "ls-files", "--stage", "--", "renamed.py").stdout)

    def test_plain_intent_to_add_stages_deletion_and_halts_review(self):
        (self.project / "calculator.py").rename(self.project / "renamed.py")
        before = review.snapshot(self.project)

        def manual_compare(*args, **kwargs):
            code = self.fake_execute(*args, **kwargs)
            if "--json-output-file" in args[0]:
                repo_git(self.project, "add", "-N", ".")
            return code

        with self.assertRaisesRegex(review.ReviewError, "Worktree or Git index changed"):
            self.run_fake(execute=manual_compare)
        after = review.snapshot(self.project)
        self.assertEqual(before["files"], after["files"])
        self.assertNotEqual(before["staged"], after["staged"])
        self.assertEqual(b"D\tcalculator.py\n", repo_git(self.project, "diff", "--cached", "--name-status").stdout)

    def test_staged_empty_file_is_not_an_intent_to_add_marker(self):
        (self.project / "empty.py").touch()
        before = review.snapshot(self.project)
        repo_git(self.project, "add", "-N", "empty.py")
        self.assertEqual(before, review.snapshot(self.project))
        repo_git(self.project, "add", "empty.py")
        self.assertNotEqual(before, review.snapshot(self.project))

    def test_intent_to_add_for_path_removed_from_index(self):
        repo_git(self.project, "rm", "--cached", "calculator.py")
        before = review.snapshot(self.project)
        repo_git(self.project, "add", "-N", "calculator.py")
        self.assertEqual(before, review.snapshot(self.project))
        repo_git(self.project, "add", "calculator.py")
        self.assertNotEqual(before, review.snapshot(self.project))

    def test_index_changes_during_snapshot_collection(self):
        for intent_only in (True, False):
            with self.subTest(intent_only=intent_only):
                name = f"new-{intent_only}.py"
                (self.project / name).touch()
                before = review.snapshot(self.project)
                git = review.git
                injected = False

                def concurrent_add(project, *args):
                    nonlocal injected
                    result = git(project, *args)
                    if "--ita-visible-in-index" in args and not injected:
                        injected = True
                        repo_git(self.project, "add", *(["-N"] if intent_only else []), "--", name)
                    return result

                with patch.object(review, "git", side_effect=concurrent_add):
                    after = review.snapshot(self.project)
                self.assertTrue(injected)
                self.assertEqual(after, review.snapshot(self.project))
                self.assertEqual(intent_only, before == after)

    def test_unstable_index_during_snapshot_fails_closed(self):
        git = review.git
        changes = 0

        def change_index(project, *args):
            nonlocal changes
            result = git(project, *args)
            if "--ita-visible-in-index" in args:
                changes += 1
                flag = "--assume-unchanged" if changes % 2 else "--no-assume-unchanged"
                repo_git(self.project, "update-index", flag, "calculator.py")
            return result

        with patch.object(review, "git", side_effect=change_index):
            with self.assertRaisesRegex(review.ReviewError, "index.*changed.*snapshot"):
                review.snapshot(self.project)
        self.assertEqual(3, changes)

    def test_usage_uses_latest_per_task_not_cumulative_events(self):
        records = [cost_event("a", 0.11), cost_event("a", 0.12), cost_event("a", 0.12),
                   cost_event("b", 0.23)]
        self.assertEqual(0.35, review.usage(records, 2)["estimated_credits"])
        self.assertEqual("complete", review.usage(records, 2)["status"])
        self.assertEqual("partial", review.usage(records, 3)["status"])
        self.assertEqual("unavailable", review.usage([], 1)["status"])

    def test_usage_accepts_credits_quota_units(self):
        # The quota balance unit may change between rounds; taskCostUsd
        # remains a USD amount in both record formats.
        records = [cost_event("a", 0.12), cost_event("b", 0.20, "CREDITS"),
                   cost_event("b", 0.23, "CREDITS"), cost_event("b", 0.23, "CREDITS")]
        self.assertEqual({"estimated_credits": 0.35, "completed_tasks_with_cost": 2,
                          "status": "complete"}, review.usage(records, 2))
        self.assertEqual({"estimated_credits": 0.23, "completed_tasks_with_cost": 1,
                          "status": "complete"}, review.usage(records[1:], 1))

    def test_usage_rejects_unknown_quota_units_and_providers(self):
        for unit in (None, "TOKENS", "credits", [], {}):
            with self.subTest(unit=unit):
                records = [cost_event("a", 0.12), cost_event("b", 0.23, unit)]
                self.assertEqual({"estimated_credits": 0.12, "completed_tasks_with_cost": 1,
                                  "status": "partial"}, review.usage(records, 2))
        for unit in ("USD", "CREDITS"):
            with self.subTest(unit=unit):
                record = cost_event("a", 0.12, unit)
                record["completion"]["quota"]["type"] = "example.TaskQuotaSnapshot.OtherProvider"
                self.assertEqual("unavailable", review.usage([record], 1)["status"])

    def test_headless_completion_without_task_id(self):
        completion = cost_event("a", 0.12)
        del completion["taskId"]
        records = [start_event("a"), completion, completion,
                   {"kind": "TaskState", "taskId": "a", "state": "COMPLETED"}]
        self.assertEqual(0.12, review.usage(records, 1)["estimated_credits"])

    def test_execution_log_detects_wrong_effort_or_agent(self):
        def mismatch(*args, **kwargs):
            code = self.fake_execute(*args, **kwargs)
            if args[0][0:2] != ["junie", "list-models"]:
                log = self.home / "logs" / "run-1.log"
                log.write_text(log.read_text().replace("reasoningEffort=high", "reasoningEffort=low"))
            return code
        with self.assertRaisesRegex(review.ReviewError, "exact model/effort"):
            self.run_fake(execute=mismatch)

    def test_incomplete_task_is_not_a_clean_review(self):
        def incomplete(*args, **kwargs):
            code = self.fake_execute(*args, **kwargs)
            if args[0][0:2] != ["junie", "list-models"]:
                self.records[-1]["state"] = "CANCELLED"
                (self.session / "events.jsonl").write_text("\n".join(map(json.dumps, self.records)))
            return code
        with self.assertRaisesRegex(review.ReviewError, "completed review task"):
            self.run_fake(execute=incomplete)

    def test_malformed_result_or_error_exit_is_not_a_clean_review(self):
        def error(*args, **kwargs):
            code = self.fake_execute(*args, **kwargs)
            cmd = args[0]
            if cmd[0:2] != ["junie", "list-models"]:
                Path(cmd[cmd.index("--json-output-file") + 1]).write_text(json.dumps({
                    "sessionId": self.session.name, "errors": ["unavailable"]}))
            return code
        with self.assertRaisesRegex(review.ReviewError, "Junie failed"):
            self.run_fake(execute=error)

    def test_log_rejects_quoted_source_as_execution_evidence(self):
        logs = self.home / "logs"
        logs.mkdir(parents=True)
        log = logs / "test.log"
        stderr = self.run / "stderr"
        stderr.write_text(f"Junie version (pid=123): log file: {log}\n")
        quoted = ('2026-12-21 20:24:12.692 [worker-7] INFO  example.AnalyticsClientImpl - '
                  'source="if Executing agent ... with parameters AgentParameters("\n')
        # Quoted source may contain either malformed or apparently valid metadata.
        log.write_text(quoted + 'source="' + execution_line().strip() + '"\n' + execution_line())
        review.verify_execution_log(stderr, self.home)
        log.write_text(quoted + 'source="' + execution_line().strip() + '"\n')
        with self.assertRaises(review.ReviewError):
            review.verify_execution_log(stderr, self.home)
        log.write_text(execution_line() + execution_line(model="other-model"))
        with self.assertRaisesRegex(review.ReviewError, "exact model/effort"):
            review.verify_execution_log(stderr, self.home)

    def test_nonterminal_task_state_preserves_headless_evidence(self):
        model = model_event("a", "other-model")
        cost = cost_event("a", 0.12)
        for event in (model, cost):
            del event["taskId"]
        records = [start_event("a"), {"kind": "TaskState", "taskId": "a", "state": "RUNNING"},
                   model, cost, {"kind": "TaskState", "taskId": "a", "state": "COMPLETED"}]
        self.assertEqual({"a": {"other-model"}}, review.task_evidence(records)[1])
        self.assertEqual(0.12, review.usage(records, 1)["estimated_credits"])

    def test_brave_mode_is_requested_and_verified(self):
        self.run_fake()
        self.assertIs(True, json.loads((self.run / "config.json").read_text())["brave"])
        settings = self.session / "settings.json"
        data = json.loads(settings.read_text())
        data["braveMode"] = "OFF"
        settings.write_text(json.dumps(data))
        with self.assertRaisesRegex(review.ReviewError, "Brave Mode"):
            review.verify_session(self.session, self.project, self.session.name)

    def test_corrupt_or_incomplete_history_stops_before_paid_followup(self):
        self.run_fake()
        history = self.session / "events.jsonl"
        good = history.read_text()
        for damaged in (good + "\n{broken", "", json.dumps(start_event("task-1"))):
            with self.subTest(damage=len(damaged)):
                history.write_text(damaged)
                with self.assertRaises(review.ReviewError):
                    self.run_fake()
                self.assertEqual(1, len(self.commands))
                self.assertEqual(1, self.state["round"])

    def test_partial_history_preserves_known_costs_not_complete(self):
        self.run_fake()
        history = self.session / "events.jsonl"
        history.write_text(history.read_text() + "\n{broken")
        records, complete = review.events(self.session, allow_partial=True)
        self.assertFalse(complete)
        report = review.usage(records, 1, history_complete=complete)
        self.assertEqual(0.25, report["estimated_credits"])
        self.assertEqual("partial", report["status"])

    def test_interrupt_race_reaps_process_and_preserves_diagnostic(self):
        for force in (False, True):
            with self.subTest(force=force):
                proc = Mock(pid=123)
                proc.communicate.side_effect = subprocess.TimeoutExpired("junie", 1)
                proc.wait.side_effect = [subprocess.TimeoutExpired("junie", 5), 0] if force else [0]
                with patch.object(review.subprocess, "Popen", return_value=proc), \
                        patch.object(review.os, "killpg", side_effect=ProcessLookupError) as kill:
                    with self.assertRaisesRegex(review.ReviewError, "interrupted or timed out"):
                        review.execute(["junie"], self.project, {}, self.run / "out", self.run / "err", timeout=1)
                self.assertEqual([signal.SIGTERM, signal.SIGKILL] if force else [signal.SIGTERM],
                                 [call.args[1] for call in kill.call_args_list])
                self.assertEqual(2 if force else 1, proc.wait.call_count)

    def test_branch_or_head_change_stops_followup(self):
        self.run_fake()
        original = review.snapshot(self.project)
        for key, value in (("branch", "other-branch"), ("head", "different-head")):
            with self.subTest(key=key), patch.object(review, "snapshot", return_value=dict(original, **{key: value})):
                with self.assertRaisesRegex(review.ReviewError, "HEAD or branch changed"):
                    self.run_fake()
        self.assertEqual(1, len(self.commands))

    def test_different_returned_session_is_not_adopted(self):
        self.run_fake()
        def other_session(*args, **kwargs):
            code = self.fake_execute(*args, **kwargs)
            cmd = args[0]
            if "--json-output-file" in cmd:
                output = Path(cmd[cmd.index("--json-output-file") + 1])
                data = json.loads(output.read_text())
                data["sessionId"] = "session-other-123"
                output.write_text(json.dumps(data))
            return code
        with self.assertRaisesRegex(review.ReviewError, "different session"):
            self.run_fake(execute=other_session)
        self.assertEqual(self.session.name, review.read_json(self.run / "state.json")["session_id"])

    def test_session_identity_and_model_mismatches(self):
        self.run_fake()
        for filename, key, value in (("summary.json", "projectDir", "/different"),
                                     ("summary.json", "sessionId", "session-other"),
                                     ("settings.json", "providerCode", "other"),
                                     ("settings.json", "effortWireId", "low"),
                                     ("settings.json", "modelId", "other-model")):
            with self.subTest(key=key):
                path = self.session / filename
                original = path.read_text()
                data = json.loads(original)
                (data if filename == "summary.json" else data["model"])[key] = value
                path.write_text(json.dumps(data))
                with self.assertRaises(review.ReviewError):
                    review.verify_session(self.session, self.project, self.session.name)
                path.write_text(original)

    def test_invalid_results_fail_closed(self):
        for fields, code, remove in (({"changes": ["extra.py"]}, 0, False),
                                     ({"result": "Empty"}, 0, False),
                                     ({"result": "  "}, 0, False), ({}, 2, True)):
            with self.subTest(fields=fields, code=code):
                self.state.update(round=0, failed=False, session_id=None)
                self.records.clear()
                def invalid(*args, **kwargs):
                    result = self.fake_execute(*args, **kwargs)
                    cmd = args[0]
                    if "--json-output-file" not in cmd:
                        return result
                    output = Path(cmd[cmd.index("--json-output-file") + 1])
                    if remove:
                        output.unlink()
                    else:
                        output.write_text(json.dumps(dict(json.loads(output.read_text()), **fields)))
                    return code
                with self.assertRaises(review.ReviewError):
                    self.run_fake(execute=invalid)
                self.assertTrue(self.state["failed"])

    def test_log_path_and_agent_verification(self):
        self.run_fake()
        stderr = self.run / "round-1.stderr"
        log = self.home / "logs" / "run-1.log"
        original = stderr.read_text()
        for content in ("", original * 2, f"Junie version (pid=123): log file: {self.run / 'elsewhere.log'}\n"):
            with self.subTest(content=content):
                (self.run / "elsewhere.log").write_text(execution_line())
                stderr.write_text(content)
                with self.assertRaises(review.ReviewError):
                    review.verify_execution_log(stderr, self.home)
        stderr.write_text(original)
        log.write_text(execution_line(agent="unrestricted-agent"))
        with self.assertRaises(review.ReviewError):
            review.verify_execution_log(stderr, self.home)

    def test_validate_paths_rejects_escape(self):
        (self.project / "outside").symlink_to(self.root)
        (self.project / "metadata").symlink_to(self.project / ".git")
        review.validate_paths(self.project, ["calculator.py", "new/child"])
        for path in ("", "../other", str(self.root), "outside/child", "outside", ".git/config",
                     "metadata/config", "bad\nname", "bad\rname", "bad\0name"):
            with self.subTest(path=path), self.assertRaises(review.ReviewError):
                review.validate_paths(self.project, [path])

    def test_round_revalidates_scope_before_junie_invocation(self):
        self.state["paths"] = ["extra.py"]
        self.run_fake()
        (self.project / "extra.py").unlink()
        (self.project / "extra.py").symlink_to(self.root / "outside")
        with self.assertRaises(review.ReviewError):
            self.run_fake(execute=Mock(side_effect=AssertionError("Junie must not be invoked")))
        self.assertEqual(1, self.state["round"])
        self.assertFalse(self.state["failed"])

    def test_normalized_home_retains_managed_data_and_strips_overrides(self):
        with patch.dict(os.environ, {"JUNIE_HOME": "", "JUNIE_DATA": str(self.root / "managed"),
                                     "JUNIE_MODEL": "other", "JUNIE_CONFIG_LOCATION": "bad"}, clear=True), \
                patch.object(Path, "home", return_value=self.root):
            self.assertEqual(self.root / ".junie", review.junie_home())
            env = review.environment()
            self.assertEqual(str(self.root / ".junie"), env["JUNIE_HOME"])
            self.assertEqual(str(self.root / "managed"), env["JUNIE_DATA"])
            self.assertNotIn("JUNIE_MODEL", env)
            self.assertNotIn("JUNIE_CONFIG_LOCATION", env)

    def test_malformed_catalog_and_quota_shapes(self):
        for efforts in ("high", 1, {"high": True}):
            data = catalog()
            data["models"][0]["efforts"] = efforts
            with self.subTest(efforts=efforts), self.assertRaises(review.ReviewError):
                review.model_catalog(data)
        for quota in ("USD", 1, []):
            record = cost_event("a", 0.1)
            record["completion"]["quota"] = quota
            self.assertEqual("unavailable", review.usage([record], 1)["status"])
        for amount in ("0.1", True, float("inf"), -1, 10 ** 1000):
            with self.subTest(amount_type=type(amount)):
                self.assertEqual("unavailable", review.usage([cost_event("a", amount)], 1)["status"])

    def test_malformed_state_shape_is_not_a_traceback(self):
        records = [start_event("a"), {"kind": "TaskState", "taskId": "a", "state": {}},
                   cost_event("a", 0.25)]
        with self.assertRaises(review.ReviewError):
            review.completed_tasks(records, 1)
        self.assertEqual(0.25, review.usage(records, 1, history_complete=False)["estimated_credits"])

    def test_concurrent_followup_does_not_launch(self):
        self.run_fake()
        message = self.run / "message"
        message.write_text("Follow up")
        with (self.run / "lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with patch.object(sys, "argv", ["junie_review.py", "follow-up", "--run-dir", str(self.run),
                                            "--message-file", str(message)]), \
                    patch.object(review, "junie_home", return_value=self.home), \
                    patch.object(review, "run_round") as run, contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(1, review.main())
                self.assertIn("already running", json.loads(out.getvalue())["error"])
                run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
