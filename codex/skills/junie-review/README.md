# Independent Junie review

`junie-review` lets Codex engage [JetBrains Junie CLI](https://junie.jetbrains.com/docs/junie-cli.html)
as an independent reviewer of uncommitted changes before opening a pull
request. It replaces manual copying of patches, findings and follow-up
responses between agents, while keeping implementation decisions and fixes
with Codex.

## Table of contents

- [Getting started](#getting-started)
- [How it works](#how-it-works)
- [Why Git MCP?](#why-git-mcp)
- [Safety and costs](#safety-and-costs)
- [Troubleshooting](#troubleshooting)
- [Alternatives](#alternatives)
- [Development](#development)

## Getting started

Requirements:

- Codex with this skill installed, Git, and Python 3.10+ (standard library
  only, on a Unix-like system).
- An installed, authenticated Junie CLI with network access, available
  JetBrains AI credits, and access to Gemini Helium at High effort.
- A Git worktree containing the changes to review. A captured approved
  Branch Context plan is useful but optional.

Install using the repository's Codex skill sync, then explicitly invoke the
skill in a Codex session. For example:

```text
$junie-review
$junie-review the uncommitted changes in /path/to/worktree
$junie-review the current changes; review only, make no changes
```

By default, Codex verifies Junie's findings, fixes worthwhile issues within
the authorized scope, validates the fixes and requests follow-up review when
useful. Specify `review only, make no changes` to override that default:
Codex assesses and reports the findings without applying fixes. Junie remains
read-only in both modes.

Codex establishes the scope, identifies the relevant approved plan if one
exists, and checks that the material is safe to send to JetBrains AI. It may
need an execution approval for the installed runner; a saved approval for that
specific executable avoids repeatedly approving different prompts or sessions.
See [runner usage](references/runner.md) for invocation and approval details.

## How it works

```text
Codex -- patch, scope, optional plan --> Review runner --> Junie CLI
  ^                                      |                  |
  |                                      | verifies         | read-only queries
  |                                      | session and      v
  |                                      | Git state     Git MCP
  |                                      |                  |
  |                                      v                  v
  +--- findings, evidence, usage ---- Review result     Local worktree
```

Codex evaluates each finding against the actual implementation, plan and
tests. Follow-up reviews reuse the same dedicated session. Very low-value
findings may be dismissed even when technically correct if the expected
benefit does not justify the additional time, tokens and review credits.
A review does not replace normal testing or authorize a commit, push or PR
update.

| Component | Responsibility |
| --- | --- |
| [SKILL.md](SKILL.md) | Codex's review workflow, scope, adjudication and reporting. |
| [junie_review.py](scripts/junie_review.py) | Bounded review rounds, private configuration, model/session verification, change detection and credit estimates. |
| [Reviewer profile](references/junie-agents/codex-independent-reviewer.md) | Junie's independent review role and available tools. |
| [review_git_mcp.py](scripts/review_git_mcp.py) | Local typed Git operations and the hardened Git backend shared with the runner. |

## Why Git MCP?

An independent reviewer benefits from inspecting Git history, diffs and line
attribution directly. Granting generic shell access to run ostensibly read-only
Git commands would require policing arbitrary arguments, repository selection
and configuration that can execute other programs.

The bundled Model Context Protocol (MCP) server instead exposes six narrow
operations: blame, diff, log, revision resolution, show and status. It binds
them to the selected worktree, validates arguments and bounds output. The
runner creates the MCP configuration for the dedicated session; there is no
global MCP installation or additional Git permission grant. Codex can supply
specific missing evidence when the interface cannot answer a question.

## Safety and costs

- The reviewer profile permits file reading, searching and the dedicated Git
  MCP server. Brave Mode reduces approval interruptions for those tools;
  it does not grant additional capabilities or provide OS-level isolation.
- The runner checks actual model, effort and session evidence. If the requested
  model becomes unavailable or evidence is incomplete, the review stops.
- Before and after each round, the runner checks worktree and Git index state.
  For manual visual-diff preparation before or during review, use
  `git add -N --ignore-removal .`. Plain `git add -N .` can stage deletions of
  tracked files, even though new files receive only intent-to-add markers.
  Real staging changes or detected content changes interrupt the review;
  nothing is automatically restored.
- Review inputs are sent to JetBrains AI. Local private artifacts and Junie
  session history may contain source and review evidence. Do not share secrets,
  unrelated history or raw diagnostics indiscriminately. The runner is not a
  secret scanner or a filesystem sandbox.
- The default budget is three paid rounds, with explicit approval required
  for each additional round. The final report includes an estimated credit
  total when available, not a verified billing balance.

## Troubleshooting

| Symptom | What to do |
| --- | --- |
| Model, effort, authentication or quota failure | Check Junie access and entitlement. Do not substitute a different model or silently retry. |
| Worktree or session verification fails | Inspect the private diagnostics and clarify the scope before proceeding. Do not reset the index. |
| Git MCP or plan evidence is unavailable | Have Codex supply relevant, non-sensitive evidence or report the coverage gap. Do not widen the reviewer's permissions. |
| Unexpected differences in filtered files | The read-only Git backend disables command-bearing filters. Compare raw changes before treating them as product defects. |
| Partial or unavailable cost estimate | Report the accounting gap; inspect the review evidence separately. |

For detailed runner behavior, see [runner.md](references/runner.md).

## Alternatives

This skill is tailored to Codex-driven implementation with Junie as a
separate reviewer. Other open-source tools may be a better fit depending on
the agents, review workflow and permissions you prefer:

| Project | License | Consider it when you want... |
| --- | --- | --- |
| [acRelay](https://github.com/kyungseo/acrelay) | Apache-2.0 | Bounded, traceable reviews of plans or selected files between Claude Code and Codex. |
| [Adversarial Review](https://github.com/ng/adversarial-review) | MIT | Multiple reviewers challenging each other's findings, with automated fixes and verification. |
| [codex-review](https://github.com/cloudsignal/codex-review) | MIT | Read-only Codex reviews of plans and implementations, with resumable threads and usage reporting. |
| [OpenAI Codex plugin for Claude Code](https://github.com/openai/codex-plugin-cc) | Apache-2.0 | Codex as an external reviewer within an existing Claude Code workflow. |
| [second-opinion](https://github.com/jensvanbellen/second-opinion) | MIT | A lightweight reciprocal second opinion between Claude Code and Codex. |
| [Vet](https://github.com/imbue-ai/vet) | AGPL-3.0 | Model-flexible verification of code changes and alignment with user intent. |

Junie also offers [native review and review-fix workflows](https://junie.jetbrains.com/docs/parameters.html#version-control-options).
Consider these when Junie is your primary agent or you want Junie to own the
fixes as well as the review.

These are alternatives based on their documented capabilities, not tested
drop-in replacements or endorsements. Check each project's current model
support, cost, data handling, permissions and Git behavior before adoption.

## Development

Read the [maintenance guide](AGENTS.md) before changing the skill. From this
directory, run the offline regression suite:

```sh
python3 -B -m unittest discover -s scripts -v
```

The suite uses disposable Git repositories and simulated Junie sessions; it
does not spend JetBrains AI credits. Live review integration tests require
separate authorization.
