import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import junie_review as review
import review_git_mcp as mcp
from test_junie_review import fixture, repo_git


class GitMCPTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.project = self.root / "project"
        self.project.mkdir()
        fixture(self.project)
        self.server = mcp.GitTools(self.project)

    def call(self, name, **arguments):
        return self.server.call(name, arguments)

    def test_read_operations_preserve_worktree_index_and_refs(self):
        repo_git(self.project, "add", "calculator.py")
        (self.project / "calculator.py").write_text("def total(a, b):\n    return 0\n")
        before = review.snapshot(self.project)
        refs = repo_git(self.project, "show-ref").stdout
        self.assertIn("calculator.py", self.call("status"))
        self.assertIn("extra.py", self.call("status"))
        self.assertIn("return a - b", self.call("diff", kind="staged"))
        self.assertIn("return 0", self.call("diff", kind="unstaged"))
        self.assertIn("return 0", self.call("diff", kind="working"))
        self.assertIn("establish baseline", self.call("log"))
        self.assertIn("return a + b", self.call("show", revision="HEAD"))
        self.assertIn("return a + b", self.call("blame", path="calculator.py", start_line=2, end_line=2))
        self.assertIn(before["head"], self.call("revision"))
        self.assertEqual(before, review.snapshot(self.project))
        self.assertEqual(refs, repo_git(self.project, "show-ref").stdout)

    def test_history_and_worktree_scope(self):
        self.server = mcp.GitTools(self.project, paths=["calculator.py"])
        self.assertNotIn("extra.py", self.call("status"))
        with self.assertRaisesRegex(mcp.GitReadError, "outside the selected uncommitted review scope"):
            self.call("diff", kind="unstaged", path="extra.py")
        self.assertIn("establish baseline", self.call("log", path=".gitignore"))
        with self.assertRaises(mcp.GitReadError):
            mcp.GitTools(self.project / "extra.py")

    def test_commit_comparison_resolves_local_revisions(self):
        repo_git(self.project, "add", "calculator.py")
        repo_git(self.project, "commit", "-qm", "test: change calculation")
        self.assertIn("return a - b", self.call("diff", kind="commits", base="HEAD~1", target="HEAD"))
        self.assertIn("establish baseline", self.call("show", revision="HEAD~1"))

    def test_rejects_write_tools_arguments_and_path_escapes(self):
        outside = self.root / "outside"
        outside.mkdir()
        (self.project / "link").symlink_to(outside, target_is_directory=True)
        (self.project / "metadata").symlink_to(self.project / ".git", target_is_directory=True)
        for tool, args in [("add", {}), ("commit", {}), ("status", {"repo_path": str(outside)}),
                           ("diff", {"args": ["--no-index", "/etc/passwd"]}),
                           ("diff", {"kind": "--output=pwned"}),
                           ("show", {"revision": "--output=pwned"}),
                           ("show", {"revision": "HEAD:../../other"}),
                           ("blame", {"path": ".git/config"}), ("blame", {"path": "link"}),
                           ("log", {"limit": True}), ("log", {"limit": 10000}),
                           ("blame", {"path": "calculator.py", "start_line": 2, "end_line": 1})]:
            with self.subTest(tool=tool, args=args), self.assertRaises(mcp.GitReadError):
                self.server.call(tool, args)
        for path, message in (("../outside", "Path must stay within"),
                              (str(outside), "Path must stay within"),
                              ("link/file", "Path escapes"),
                              ("metadata/config", "Path resolves into Git metadata")):
            with self.subTest(path=path), self.assertRaisesRegex(mcp.GitReadError, message):
                self.call("diff", kind="unstaged", path=path)

    def test_dangerous_git_config_does_not_execute_programs(self):
        marker = self.root / "executed"
        command = f"touch {shlex.quote(str(marker))}"
        (self.project / ".gitattributes").write_text("*.py filter=demo diff=demo\n")
        cases = (
            ("core.fsmonitor", ("status",), command),
            ("diff.demo.command", ("diff", "--ext-diff"), command),
            ("diff.demo.textconv", ("diff", "--textconv"), command),
            ("diff.external", ("diff", "--ext-diff"), command),
            ("filter.demo.clean", ("status",), command + "; cat"),
            ("filter.demo.process", ("status",), command + "; exit 1"),
        )
        for key, args, value in cases:
            with self.subTest(key=key):
                repo_git(self.project, "config", key, value)
                try:
                    # A deliberately invalid filter protocol may fail Git. The
                    # marker proves the configured command was actually reached.
                    subprocess.run(["git", "-C", str(self.project), *args], capture_output=True,
                                   timeout=30, check=False)
                    self.assertTrue(marker.exists())
                    marker.unlink()
                    self.call("status")
                    self.call("diff", kind="unstaged")
                    self.call("show", revision="HEAD")
                    self.call("log")
                    self.call("blame", path="calculator.py")
                    # The runner's snapshots share the hardened backend.
                    review.snapshot(self.project)
                    self.assertFalse(marker.exists())
                finally:
                    repo_git(self.project, "config", "--unset", key)
                    marker.unlink(missing_ok=True)
        repo_git(self.project, "config", "filter.demo.clean", command + "; cat")
        repo_git(self.project, "config", "filter.demo.required", "true")
        self.call("status")
        self.assertFalse(marker.exists())

    def test_filter_name_with_equals_cannot_bypass_overrides(self):
        marker = self.root / "executed"
        repo_git(self.project, "config", "filter.a=b.clean", f"touch {shlex.quote(str(marker))}; cat")
        (self.project / ".gitattributes").write_text("*.py filter=a=b\n")
        repo_git(self.project, "status")
        self.assertTrue(marker.exists())
        for operation in (lambda: self.call("status"), lambda: self.call("diff", kind="unstaged"),
                          lambda: review.snapshot(self.project)):
            with self.subTest(operation=operation):
                marker.unlink(missing_ok=True)
                operation()
                self.assertFalse(marker.exists())

    def test_signature_verifier_is_not_executed(self):
        # Synthetic commit header; no real signing key or signature is needed.
        raw = repo_git(self.project, "cat-file", "commit", "HEAD").stdout
        headers, body = raw.split(b"\n\n", 1)
        signed = headers + b"\ngpgsig -----BEGIN PGP SIGNATURE-----\n synthetic\n -----END PGP SIGNATURE-----\n\n" + body
        sha = subprocess.run(["git", "-C", str(self.project), "hash-object", "-t", "commit", "-w", "--stdin"],
                             input=signed, capture_output=True, check=True).stdout.decode().strip()
        repo_git(self.project, "update-ref", "HEAD", sha)
        marker = self.root / "executed"
        verifier = self.root / "verifier"
        verifier.write_text(f"#!/bin/sh\ntouch {shlex.quote(str(marker))}\nexit 1\n")
        verifier.chmod(0o700)
        repo_git(self.project, "config", "gpg.program", str(verifier))
        repo_git(self.project, "config", "log.showSignature", "true")
        # Verify that the synthetic commit actually triggers the configured verifier.
        repo_git(self.project, "log", "--show-signature", "-1")
        self.assertTrue(marker.exists())
        marker.unlink()
        self.call("log")
        self.call("show", revision="HEAD")
        review.snapshot(self.project)
        self.assertFalse(marker.exists())

    def test_ambient_git_overrides_are_not_inherited(self):
        with patch.dict(os.environ, {"GIT_DIR": str(self.root / "incorrect"),
                                      "GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "core.fsmonitor",
                                      "GIT_CONFIG_VALUE_0": "false", "GIT_INDEX_FILE": "incorrect"}):
            self.assertIn("calculator.py", self.call("status"))

    def test_stdio_protocol_and_bounded_tools(self):
        requests = [
            {"id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18",
                "capabilities": {}, "clientInfo": {"name": "test", "version": "1"}}},
            {"method": "notifications/initialized"}, {"id": 2, "method": "tools/list"},
            {"id": 3, "method": "tools/call", "params": {"name": "status", "arguments": {}}},
            {"id": 4, "method": "tools/call", "params": {"name": "commit", "arguments": {}}},
            {"id": 5, "method": "tools/call", "params": {"name": "status", "arguments": {"args": []}}},
        ]
        data = "".join(json.dumps(dict(request, jsonrpc="2.0")) + "\n" for request in requests)
        proc = subprocess.run([sys.executable, "-I", "-B", str(Path(mcp.__file__)),
                               "--project", str(self.project)], input=data, text=True,
                              capture_output=True, timeout=30, check=True)
        results = {item["id"]: item for item in map(json.loads, proc.stdout.splitlines())}
        self.assertEqual("2025-06-18", results[1]["result"]["protocolVersion"])
        tools = results[2]["result"]["tools"]
        self.assertEqual({"status", "diff", "log", "show", "blame", "revision"}, {tool["name"] for tool in tools})
        self.assertTrue(all(tool["annotations"]["readOnlyHint"] for tool in tools))
        self.assertIn("extra.py", results[3]["result"]["content"][0]["text"])
        self.assertTrue(results[4]["result"]["isError"])
        self.assertTrue(results[5]["result"]["isError"])

    def test_linked_worktree_is_bound_to_its_own_index(self):
        linked = self.root / "linked"
        repo_git(self.project, "worktree", "add", "-b", "linked", str(linked))
        (linked / "other.py").write_text("# linked only\n")
        server = mcp.GitTools(linked)
        self.assertIn("other.py", server.call("status", {}))
        self.assertNotIn("extra.py", server.call("status", {}))
        self.assertIn("linked", server.call("revision", {}))

    def test_large_response_is_explicitly_truncated(self):
        with patch.object(mcp, "MAX_OUTPUT", 100):
            self.assertIn("[output truncated", self.call("show", revision="HEAD"))


if __name__ == "__main__":
    unittest.main()
