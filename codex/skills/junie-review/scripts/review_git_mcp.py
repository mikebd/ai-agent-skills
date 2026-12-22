#!/usr/bin/env python3
"""Fixed-worktree, local, read-only Git tools over MCP stdio."""

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

MAX_OUTPUT = 64 * 1024
TIMEOUT = 30
VERSIONS = {"2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25"}
REVISION = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_./+-]*(?:[~^][0-9]*)*\Z")
FILTER_KEY = re.compile(rb"filter\..+\.(?:clean|smudge|process|required)\Z", re.IGNORECASE | re.DOTALL)
DIFF_FLAGS = ("--no-ext-diff", "--no-textconv", "--no-color", "--no-renames",
              "--ignore-submodules=dirty", "--submodule=short")


class GitReadError(Exception):
    pass


def git_environment():
    # No caller-controlled Git repository, index, configuration or executable
    # overrides. Keep the user's normal ignore/attributes configuration, but
    # do not pass unrelated credential or Python startup variables to Git.
    env = {key: os.environ[key] for key in ("HOME", "PATH", "XDG_CONFIG_HOME", "LANG", "LC_ALL", "TMPDIR")
           if key in os.environ}
    env.update(GIT_OPTIONAL_LOCKS="0", GIT_LITERAL_PATHSPECS="1", GIT_NO_LAZY_FETCH="1",
               GIT_NO_REPLACE_OBJECTS="1", GIT_TERMINAL_PROMPT="0", GIT_ALLOW_PROTOCOL="")
    return env


def git_command(project):
    env = git_environment()
    cmd = ["git", "--no-pager", "-C", str(project)]
    for setting in ("core.fsmonitor=false", "core.hooksPath=/dev/null", "diff.external=",
                    "log.showSignature=false", "status.submoduleSummary=false", "submodule.recurse=false",
                    "diff.ignoreSubmodules=dirty", "diff.submodule=short", "blame.ignoreRevsFile=",
                    "protocol.allow=never"):
        cmd.extend(("-c", setting))
    # Even status/diff can execute a repository's clean or process filter.
    # Discover names only and override all effective filter drivers, including
    # ones inherited through Git config includes. Never evaluate their values.
    try:
        result = subprocess.run([*cmd, "config", "--null", "--name-only", "--get-regexp", "^filter\\."],
                                env=env, capture_output=True, timeout=TIMEOUT, check=False)
    except (OSError, subprocess.SubprocessError):
        raise GitReadError("Could not inspect Git filter configuration.") from None
    if result.returncode not in (0, 1) or (result.returncode == 1 and result.stderr):
        raise GitReadError("Could not inspect Git filter configuration.")
    keys = sorted({name for name in result.stdout.split(b"\0") if FILTER_KEY.fullmatch(name)})
    # Pass key and value separately: a driver subsection may itself contain
    # '=', which would otherwise end the key prematurely in a -c assignment.
    env["GIT_CONFIG_COUNT"] = str(len(keys))
    for index, name in enumerate(keys):
        key = os.fsdecode(name)
        env[f"GIT_CONFIG_KEY_{index}"] = key
        env[f"GIT_CONFIG_VALUE_{index}"] = "false" if key.lower().endswith(".required") else ""
    return cmd, env


def git_bytes(project, *args, max_output=None):
    """Internal fixed-command backend; never expose arbitrary argv to MCP."""
    cmd, env = git_command(project)
    try:
        with tempfile.TemporaryFile() as output:
            result = subprocess.run([*cmd, *args], env=env, stdin=subprocess.DEVNULL,
                                    stdout=output, stderr=subprocess.DEVNULL, timeout=TIMEOUT, check=False)
            if result.returncode:
                raise GitReadError(f"Git {args[0]} failed (exit {result.returncode}).")
            output.seek(0)
            if max_output is None:
                return output.read()
            data = output.read(max_output + 1)
            return (data[:max_output], len(data) > max_output)
    except (OSError, subprocess.SubprocessError):
        raise GitReadError(f"Git {args[0]} could not complete.") from None


def path_in_project(project, value):
    if not isinstance(value, str) or not value or "\0" in value or "\n" in value or "\r" in value:
        raise GitReadError("Supply a literal repository-relative path.")
    path = Path(value)
    if path.is_absolute() or ".." in path.parts or ".git" in path.parts:
        raise GitReadError("Path must stay within the reviewed repository, outside Git metadata.")
    try:
        resolved = (project / path).resolve()
        if not resolved.is_relative_to(project):
            raise GitReadError("Path escapes the reviewed worktree.")
        if ".git" in resolved.relative_to(project).parts:
            raise GitReadError("Path resolves into Git metadata.")
    except (OSError, RuntimeError, ValueError):
        raise GitReadError("Could not resolve review path.") from None
    return path


def tool(name, description, properties=None, required=()):
    return {"name": name, "description": description,
            "inputSchema": {"type": "object", "properties": properties or {}, "required": list(required),
                            "additionalProperties": False},
            "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False}}


PATH = {"type": "string", "description": "Literal repository-relative path."}
REV = {"type": "string", "description": "Local commit ID, branch/tag, HEAD or simple ancestry (HEAD~2)."}
TOOLS = [
    tool("blame", "Read committed line attribution (default HEAD), optionally for a numeric line range.",
         {"path": PATH, "revision": REV, "start_line": {"type": "integer", "minimum": 1},
          "end_line": {"type": "integer", "minimum": 1}}, ("path",)),
    tool("diff", "Read staged, unstaged, or combined working-tree changes in the review scope, or compare two local commits.",
         {"kind": {"type": "string", "enum": ["staged", "unstaged", "working", "commits"]},
          "path": PATH, "base": REV, "target": REV}, ("kind",)),
    tool("log", "Read local commit history; optionally filter by path and starting revision.",
         {"path": PATH, "revision": REV, "limit": {"type": "integer", "minimum": 1, "maximum": 100}}),
    tool("revision", "Read the current branch and resolve a local commit revision.", {"revision": REV}),
    tool("show", "Read a local commit's message and patch, optionally for one path.", {"revision": REV, "path": PATH}, ("revision",)),
    tool("status", "Read current worktree Git status within the review scope, including non-ignored untracked files."),
]
TOOL_SCHEMAS = {item["name"]: item["inputSchema"] for item in TOOLS}


class GitTools:
    def __init__(self, project, paths=()):
        self.project = Path(project).resolve(strict=True)
        root = git_bytes(self.project, "rev-parse", "--show-toplevel").rstrip(b"\n")
        if Path(os.fsdecode(root)).resolve() != self.project:
            raise GitReadError("Expected the exact reviewed Git worktree root.")
        self.paths = [path_in_project(self.project, path) for path in paths]

    def revision(self, value="HEAD"):
        if not isinstance(value, str) or not REVISION.fullmatch(value) or ".." in value:
            raise GitReadError("Expected a local commit, ref, or simple ancestry expression.")
        result = git_bytes(self.project, "rev-parse", "--verify", "--end-of-options", value + "^{commit}")
        sha = result.decode("ascii").strip()
        if not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", sha):
            raise GitReadError("Could not resolve a local commit.")
        return sha

    def path_args(self, path, scoped=False):
        if path is None:
            return ["--", *map(str, self.paths)] if scoped else ["--"]
        selected = path_in_project(self.project, path)
        if scoped and self.paths and not any(selected.is_relative_to(p) for p in self.paths):
            raise GitReadError("Path is outside the selected uncommitted review scope.")
        return ["--", str(selected)]

    def call(self, name, arguments):
        if not isinstance(name, str) or name not in TOOL_SCHEMAS or not isinstance(arguments, dict):
            raise GitReadError("Unsupported read-only Git tool or arguments.")
        schema = TOOL_SCHEMAS[name]
        if arguments.keys() - schema["properties"].keys() or set(schema["required"]) - arguments.keys():
            raise GitReadError("Unexpected or missing Git tool arguments.")
        for key, value in arguments.items():
            rule = schema["properties"][key]
            if rule["type"] == "string" and not isinstance(value, str):
                raise GitReadError("Expected a string argument.")
            if rule["type"] == "integer" and (type(value) is not int or not rule["minimum"] <= value <= rule.get("maximum", 10000000)):
                raise GitReadError("Integer argument is outside its supported range.")
            if "enum" in rule and value not in rule["enum"]:
                raise GitReadError("Unsupported Git diff kind.")
        path = arguments.get("path")
        if name == "status":
            args = ["status", "--porcelain=v1", "--untracked-files=all", "--ignore-submodules=dirty", *self.path_args(None, True)]
        elif name == "revision":
            branch = git_bytes(self.project, "branch", "--show-current").decode(errors="replace").strip()
            return f"Branch: {branch or '(detached)'}\nCommit: {self.revision(arguments.get('revision', 'HEAD'))}"
        elif name == "diff":
            kind = arguments["kind"]
            args = ["diff", *DIFF_FLAGS]
            if kind == "commits":
                if not {"base", "target"}.issubset(arguments):
                    raise GitReadError("Commit comparison requires base and target revisions.")
                args += [self.revision(arguments["base"]), self.revision(arguments["target"])]
            else:
                if "base" in arguments or "target" in arguments:
                    raise GitReadError("Base and target apply only to commit comparisons.")
                args += {"staged": ["--cached"], "unstaged": [], "working": ["HEAD"]}[kind]
            args += self.path_args(path, kind != "commits")
        elif name == "log":
            args = ["log", "--no-patch", "--no-notes", "--no-show-signature", "--no-decorate",
                    "--format=%H %ad %s", "--date=short", f"--max-count={arguments.get('limit', 20)}",
                    self.revision(arguments.get("revision", "HEAD")), *self.path_args(path)]
        elif name == "show":
            args = ["show", *DIFF_FLAGS, "--no-notes", "--no-show-signature", "--format=fuller",
                    self.revision(arguments["revision"]), *self.path_args(path)]
        else:  # blame, on a committed file only (never a caller-supplied --contents file).
            start = arguments.get("start_line")
            end = arguments.get("end_line")
            if (start is None) != (end is None) or (start is not None and end < start):
                raise GitReadError("Supply both line bounds in ascending order, or neither.")
            args = ["blame", "--no-progress", "--no-color-lines", "--no-textconv"]
            if start is not None:
                args += ["-L", f"{start},{end}"]
            args += [self.revision(arguments.get("revision", "HEAD")), *self.path_args(path)]
        data, truncated = git_bytes(self.project, *args, max_output=MAX_OUTPUT)
        return data.decode("utf-8", errors="replace") + ("\n[output truncated; narrow the path, revision or range]" if truncated else "")


def respond(server, request):
    if not isinstance(request, dict) or request.get("jsonrpc") != "2.0":
        return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid request"}}
    if "id" not in request:
        return None  # Notifications never execute Git tools.
    response = {"jsonrpc": "2.0", "id": request["id"]}
    method = request.get("method")
    params = request.get("params", {})
    if not isinstance(params, dict):
        return dict(response, error={"code": -32602, "message": "Invalid parameters"})
    if method == "initialize":
        version = params.get("protocolVersion")
        version = version if isinstance(version, str) and version in VERSIONS else "2025-11-25"
        return dict(response, result={"protocolVersion": version, "capabilities": {"tools": {}},
                                     "serverInfo": {"name": "review-git", "version": "1.0.0"}})
    if method == "ping":
        return dict(response, result={})
    if method == "tools/list":
        return dict(response, result={"tools": TOOLS})
    if method == "tools/call":
        try:
            text = server.call(params.get("name"), params.get("arguments", {}))
            return dict(response, result={"content": [{"type": "text", "text": text}], "isError": False})
        except (GitReadError, OSError, ValueError, UnicodeError):
            return dict(response, result={"content": [{"type": "text", "text": "Read-only Git request rejected or failed. Check the tool schema, scope and local revision."}], "isError": True})
    return dict(response, error={"code": -32601, "message": "Method not found"})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True)
    parser.add_argument("--path", action="append", default=[])
    args = parser.parse_args()
    try:
        server = GitTools(args.project, args.path)
    except (GitReadError, OSError, ValueError):
        print("Could not initialize the scoped read-only Git server.", file=sys.stderr)
        return 1
    for line in sys.stdin:
        try:
            request = json.loads(line)
        except ValueError:
            response = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}
        else:
            response = respond(server, request)
        if response is not None:
            print(json.dumps(response, ensure_ascii=True), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
