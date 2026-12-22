# Junie review skill maintenance

These instructions apply when maintaining this skill, not when reviewing an
unrelated project. Read [README.md](README.md), [SKILL.md](SKILL.md), and
[runner.md](references/runner.md) before changing the implementation.

## Ownership and boundaries

- Codex owns scope selection, finding adjudication, implementation and
  validation. Junie provides an independent review, without write authority.
  Preserve explicit-only invocation and optional use of captured approved
  Branch Context plans, including plans in the done lane.
- Preserve the dedicated reviewer profile and exact Gemini Helium / High
  selection. Verify actual execution evidence in addition to requested
  settings; do not fall back to another model, effort or agent. Brave Mode
  suppresses approval prompts for available tools; it is not a sandbox.
- Retain the local read-only Git MCP interface. Do not enable arbitrary shell,
  Git commands, write tools or unrelated MCP servers. Keep the reusable
  execution approval scoped to the installed runner executable, without
  expanding launcher writable roots or changing global Junie settings.
- Keep the paid-round limit, session identity checks, concurrent-run exclusion
  and fail-closed behavior. Persist attempts before dispatch. Never turn an
  incomplete or failed paid attempt into an automatic retry or a clean review.
  Distinguish incomplete cost accounting from incomplete review evidence.

## Read-only Git invariants

- Bind Git operations to the exact reviewed worktree. Accept typed tool
  arguments, not arbitrary command lines, repository overrides or Git options.
  Resolve revisions to local commit IDs and validate literal paths consistently
  in both the runner and MCP server, including startup and follow-up paths.
- Read-only Git subcommands can still execute configured programs or fetch
  objects. Preserve the shared hardened Git backend for both MCP and runner
  snapshots, including environment isolation, suppression of optional writes,
  command-bearing configuration, network access and external helpers. Pass
  dynamic configuration keys and values separately so unusual driver names
  cannot bypass overrides. Keep tool response sizes and execution times bounded.
- Treat the user's index as owned by the user. Snapshot semantic index entries
  and changed file contents, ignoring stat/cache refreshes and intent-to-add
  markers created before or during a review. Detect actual staging changes
  (including deletions), file changes and HEAD/branch changes without restoring
  or resetting anything. A genuinely staged empty file or deletion is not an
  intent-to-add marker. Document `git add -N --ignore-removal .` for visual
  diff preparation; plain `git add -N .` can stage tracked-file deletions.
- Do not present the reviewer profile or change detection as OS-level isolation.
  Preserve secret screening before dispatch and sanitize diagnostics; neither
  Git history nor the temporary review artifacts are inherently safe to share.

## Validation and maintenance

- Keep Python 3.10+ compatibility and the standard-library-only implementation.
  Keep CLI arguments, private run state, reviewer profile and evidence checks
  consistent; update affected references when their contracts change.
- Use focused red/green regression tests for behavior-bearing fixes. Exercise
  real Git and MCP interactions in disposable repositories; simulate paid Junie
  execution and persisted evidence for runner tests. Include negative tests for
  executable Git configuration, invalid paths, model/session mismatches, round
  limits and actual index/content mutations when those boundaries change.
- Run the offline suite from this skill directory:

  ```sh
  python3 -B -m unittest discover -s scripts -v
  ```

  Validate the skill metadata with the skill-creator validator when relevant.
  A live Junie smoke test requires explicit review authorization and costs
  credits; the offline suite does not establish live integration compatibility.
- Edit the repository source of truth first. When installing an update, sync
  the installed copy of this skill and verify parity without modifying unrelated
  installed skills or the user's Git index.

Keep [SKILL.md](SKILL.md) focused on executing reviews, the runner reference on
operational details, and the README on human-facing usage and design. Avoid
duplicating maintenance instructions into the executing skill prompt.
