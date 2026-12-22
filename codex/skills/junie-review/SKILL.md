---
name: junie-review
description: On explicit request, use Junie CLI (Gemini Helium, High effort) as an independent reviewer of uncommitted implementation changes, optionally against an approved Branch Context plan, and iterate on verified fixes owned by Codex.
---

# Independent Junie review

Use only when the user explicitly invokes this skill or requests a Junie
review. It spends JetBrains AI credits. Do not automatically run it for all
approved plans or ordinary reviews. Codex owns the implementation and final
judgment; Junie is a second opinion. Never use Junie's `--ship` or resume a
user's interactive session.

## Establish the scope

- Resolve the requested Git worktree (default: the current one), its branch,
  applicable repository guidance, and existing staged, unstaged and non-ignored
  untracked changes. Do not stage or alter the index. If the patch includes
  unrelated work, keep it out of the review and fixes; stop for clarification
  when a safe scope cannot be identified. The helper accepts explicit paths.
  The user may use `git add -N --ignore-removal .` for visual diff preparation
  during review. Intent-to-add markers alone are not a reason to interrupt;
  actual staging changes, including deletions staged by plain `git add -N .`,
  are. Do not run these commands on the user's behalf without authorization.
- When Branch Context is enabled, resolve it according to `BRANCH_CONTEXT.md`,
  including fallback and done lanes. Read the effective context and select the
  captured approved implementation plan(s) that actually governed the patch;
  use current-session approval, STATE/WBS links and patch evidence, not merely
  the largest plan number. If none exists, review against the known approved
  scope without inventing a plan. Stop if the choice materially affects review
  and cannot be established. Do not change the captured baseline or lane.
- Read the existing global Junie `AGENTS.md` (in `$JUNIE_HOME` or `~/.junie`)
  when present. Preserve it: the reviewer must honor its Branch Context
  bootstrap and review-only rule. Do not change Junie's global settings,
  allowlist, trust or authentication. Apart from the relevant Branch Context
  records, do not share ignored local files. Never share secrets, unrelated
  Branch Context content or credentials with Junie. Stop if the
  intended patch or plan cannot safely be shared with JetBrains AI. Inspect
  the selected changes (including new files) and plan for sensitive material
  before dispatch; the runner is not a secret scanner.

## Conduct the review

Use the bundled [`scripts/junie_review.py`](scripts/junie_review.py) for each
round. Read [runner usage](references/runner.md) before invoking it. The helper
uses a dedicated standalone read-only reviewer profile in the actual worktree,
not an interactive terminal. It pins the exact model and effort, checks actual
selection and Git state, and returns structured results with session usage.
It enables and verifies Brave Mode for the review session without granting
additional tools or changing global Junie settings.
Junie's startup/session persistence and network access normally require
elevated execution. Invoke the installed runner directly by its absolute
executable path and request a reusable approval for that path alone, as
described in the runner reference. Do not widen launcher or agent permissions.
Junie can inspect local Git directly via the dedicated `review-git` MCP
tools, but has no arbitrary shell or Git write access. Supply narrowly
scoped additional evidence if the tools cannot provide it.

1. Start one independent review, giving the approved plan path(s) and review
   scope, without telling Junie what Codex expects it to conclude. Ask it to
   read relevant source, guidance, and plan and report material concerns.
2. Treat every finding as a candidate, independently verify against current
   code, relevant contracts, tests, decisions and repository conventions, and
   re-rate when warranted. Track stable finding IDs across rounds. Reject
   incorrect, duplicate, speculative and out-of-scope findings; dismiss correct
   very-low-value nits when their benefit does not justify time or tokens.
3. Unless the user requests review-only, correct worthwhile verified issues
   within the authorized scope; add focused regression coverage where useful
   and run appropriate validation. Stop and ask for explicit approval before
   materially changing the outcome, architecture, API, schema, security or
   other approved boundary. Preserve unrelated changes. In Plan Mode, do not
   edit. The skill does not authorize Git or remote writes.
4. If further review is worthwhile, continue the same dedicated Junie session,
   sending a concise disposition of each prior finding, the implemented fixes,
   validation evidence and any requested Git evidence. Ask for reassessment of
   remaining issues and any consequential regressions in the updated patch.
   Do not start a new general review merely to debate a dismissed nit.

At most three paid rounds (initial plus two follow-ups) by default. Stop
earlier when no worthwhile concerns remain, no progress is possible, or a
decision is required. Only extend after explicit user approval. If the helper
reports a failure, model/effort mismatch or unavailability, permission issue,
or unexpected changes, stop and report it; never fall back to a different
model, lower effort, unrestricted agent, or unrelated Junie session. Do not
silently retry a paid round. Do not treat missing/partial review evidence as
approval; if a final correction was not independently re-reviewed, say so.

## Report

Summarize each distinct finding (ID or short title, effective severity,
addressed/dismissed/deferred/unresolved, and brief reason or correction).
Include validation outcomes, review coverage gaps, number of rounds, and any
corrections not re-reviewed. Report the dedicated session ID and estimated
total JetBrains AI credits (or explicitly unavailable/partial). Keep low-value
dispositions concise but visible so the user can recognize recurring issues or
reverse a decision. Do not automatically change shared agent instructions or
publish findings to a PR. The user may choose those separately.
