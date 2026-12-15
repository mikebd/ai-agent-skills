# Branch Context

Branch Context (`BC`) is optional, branch-scoped persistent working context
for coding-agent workflows. It improves resumability, decision traceability,
durable work decomposition, cross-session continuity, navigation, handoffs,
and reproducible investigation context without requiring every repository or
developer to adopt it.

## When to use this reference

Read and follow this reference only when the active agent bootstrap explicitly
sources it. BC is intentionally separate from general agent runtime guidance:
consumers opt in through their normal startup/bootstrap mechanism, and may use
runtime guidance without enabling BC. (One section, "Claude Code: BC vs. agent
memory," is specific to Claude Code; the rest is agent-neutral.)

When this reference is sourced, BC is enabled only if a root resolves for the
working repository. If no root resolves, proceed normally without BC.

## Quick index

- [Root resolution](#root-resolution)
- [Terms and paths](#terms-and-paths)
- [Lane model](#lane-model)
- [Structure](#structure)
- [File roles](#file-roles)
- [Product insulation](#product-insulation)
  - [PR description exception](#pr-description-exception)
  - [Issue tracker exception](#issue-tracker-exception)
- [Reading](#reading)
- [Variant branches](#variant-branches)
- [Instruction freshness](#instruction-freshness)
- [Writing and lifecycle](#writing-and-lifecycle)
- [Work breakdown structures](#work-breakdown-structures)
- [Plan capture](#plan-capture)
- [Methods and artifacts](#methods-and-artifacts)
- [Claude Code: BC vs. agent memory](#claude-code-bc-vs-agent-memory)
- [Links and commits](#links-and-commits)

## Root resolution

Resolve the BC root in this order:

1. Explicit runtime override.
2. Bootstrap or developer-instruction override.
3. Repository-local `.context`.
4. Otherwise, BC is unresolved and disabled.

An override may be absolute or relative to the main repository root. If
`.context` is a symlink, access must include the resolved target, not only the
link path.

## Terms and paths

- `<branch-path>` is the exact output of `git branch --show-current`, including
  slashes.
- `<lane>` is the BC lane that contains branch-scoped context.
- `<individual-bc>` is the directory containing the BC files for one shared or
  repository-local scope.
- `<repo-name>` is the canonical repository identity: an explicit override, or
  otherwise the repository root basename. Never derive it from a worktree
  directory name.
- `<work-package-id>` is a stable identifier local to one WBS, written as a
  zero-padded `WP-NNN` value such as `WP-001`.

## Lane model

All lane-managed BC content lives under a lane. Do not store lane-managed
content outside lanes, and do not pre-create lanes a repository does not need.

Workflow-state lanes:

- `_active`: current work in progress.
- `_done`: completed work retained for handoff and later reference.
- `_todo`: planned work not yet active.
- `_hold`: work paused for an external input or dependency.
- `_deferred`: intentionally postponed, lower-priority work.
- `_idea`: speculative proposals not ready for committed work.
- `_research`: exploratory investigation.
- `_rejected`: considered work that is not proceeding.

Persistent non-workflow lanes:

- `__audit`: ongoing system health, periodic checks, and operational audits.
- `__discovery`: durable environment, system, or infrastructure discovery
  findings that outlive any single branch of work.
- `__documentation`: documentation developed as a deliverable for readers
  other than the BC's own sessions, such as a primer, guide or presentation.
  It is derived from the working records, not authoritative: sessions in the
  same root take no direction from it, and its content is acted on only when
  editing it.
- `__incident`: the response to an incident that arrives from outside, such
  as a vendor or upstream security disclosure or a third-party outage: what
  it means for us, what is exposed, what has to change, and the record of
  changing it. Distinct from `__triage`, which starts from a failure that
  surfaced in our own systems.
  - Incident BCs are usually named for the incident rather than a branch, so
    they are selected by explicit direction rather than branch resolution.
  - One workable layout, not a requirement:
    `__incident/<YYYY-MM-DD>/<topic>/`. Date it by the day the incident was
    disclosed, not the day the BC was opened.
  - Keep what the source claims apart from what we verified ourselves.
- `__operations`: durable operational knowledge: safe and effective
  procedures for running, maintaining, and intervening in systems, and the
  tooling that supports them, informed by their infrastructure, code, data,
  and workloads (request serving, batch and scheduled jobs, queues). Often
  paired with `__discovery`, which holds the facts these procedures rely on;
  distinct from `__audit`'s periodic health checks.
- `__review`: review work on other developers' branches.
- `__triage`: first-response investigation of a reported failure or
  incident, such as a broken CI run: its cause, impact and owner, and the
  disposition (a fix in the owning repository, a ticket, follow-up work, or
  closing it as a one-off). Reactive, unlike `_research`. A failure that
  arrives from outside belongs in `__incident`.
  - Triage BCs are usually named for the incident rather than a branch, so
    they are selected by explicit direction rather than branch resolution.
  - One workable layout, not a requirement:
    `__triage/<YYYY-MM-DD>/<repo-name>_<topic>/`. Date it by the day triage
    began, use the repository where the problem surfaced, and name the topic
    after the symptom rather than a presumed cause.
  - A triage BC normally stays in place as the record of the investigation.
    Follow-up implementation gets its own BC, linked with `Prev BC` and
    `Next BC`.
- `__util`: BC-local scripts, binaries, their source code, and supporting
  material, including experimental or branch-specific tools not delivered for
  teammates' active product use.
- Other double-underscore persistent lanes may be added when a durable purpose
  warrants them.

Use semantic lane names in prompts and interpretation (`active`, `done`,
`audit`, `discovery`, `review`, and so on); the underscore-prefixed directory
names are implementation details.

Persistent lanes are intentionally longer-lived than workflow-state lanes. A
BC may be promoted into one when stable scripts, outputs, recurring audits,
recurring review work, reusable utilities, or other durable reference material
matter more than its transient workflow state. Treat the promoted lane as the
canonical location unless the user explicitly requests another transition.

## Structure

For a single repository, the usual active BC is:

```text
<bc-root>/_active/<branch-path>/CONTEXT.md
<bc-root>/_active/<branch-path>/STATE.md
```

For shared multi-repository work, use a shared branch layer:

```text
<bc-root>/<lane>/<branch-path>/CONTEXT.md
<bc-root>/<lane>/<branch-path>/STATE.md
```

Nest each repository-local layer beneath it:

```text
<bc-root>/<lane>/<branch-path>/<repo-name>/CONTEXT.md
<bc-root>/<lane>/<branch-path>/<repo-name>/STATE.md
```

Shared files carry cross-repository goals, coordination, and conclusions.
Repository-local files carry concrete implementation constraints, findings,
audit detail, and progress. The default shared-work assumption is that
participating repositories use the same `<branch-path>`; different branch
names are an advanced, explicitly managed case.

An individual BC may also contain an optional work breakdown structure:

```text
<individual-bc>/WBS.md
```

Do not pre-create `WBS.md`; create it only under the policy in
[Work breakdown structures](#work-breakdown-structures).

## File roles

Use `CONTEXT.md` for durable framing, working agreements, stable assumptions,
and cross-session decisions. Use `STATE.md` for current progress, findings,
handoff notes, next steps, and active status.

Use `WBS.md` for durable deliverable-oriented decomposition, package
relationships, and package status when the work benefits from that structure.
Use `plans/` for approved implementation baselines. Do not duplicate the full
WBS in `STATE.md` or turn the WBS into an implementation-task checklist.

The formal BC documents (`CONTEXT.md`, `STATE.md`, `WBS.md`, and captured
plans) are the BC base protocol. Do not split, relocate, or restructure them
because of size or line count; thresholds that guide splitting or refactoring
source code do not apply to them, and exceeding one is not a reason to
recommend a split. Change their structure only under the rules in this
reference (for example, lineage for WBS work packages). Other documentation
in a BC, such as reference notes or audit write-ups, should stay cohesive and
be decomposed only when that helps the reader, not because a size threshold
was crossed.

Prefer concise, dated, decision-first notes over diary-style logging. For
material findings, record enough evidence to re-derive the conclusion, such as
identifiers, time windows, exact scripts or commands, source paths, or artifact
references. Record negative findings when they materially affect conclusions.

## Product insulation

BC is a one-way working layer: it may reference product artifacts, but product
artifacts must not reference, link to, or require a BC root, lane, WBS, work
package, or plan. Product source, tests, CI, contracts, configuration,
documentation, runbooks, release artifacts, and ADRs must remain understandable
and usable without BC access. Record durable product decisions and rationale
in the product repository itself, not only in BC.

Product tools may accept caller-provided input or output paths, or equivalent
configuration, that happen to point into BC. Treat those locations as opaque
artifact paths: do not discover, default to, traverse, parse, link to, or
derive product behavior from BC. Product-facing documentation may describe the
generic path or configuration interface, but must not require or prescribe a
BC location. Generic local worktree tooling may also create or repair a
`.context` link as workspace plumbing, provided it does not read BC content or
affect product behavior.

### PR description exception

A pull request description (or equivalent host-platform proposal description,
such as a merge request) is host-platform collaboration metadata, not
committed product source. It need not remain independently usable without BC
access the way source, tests, CI, contracts, configuration, documentation,
runbooks, release artifacts, and ADRs must. A PR description may therefore
include a Branch Context link as a convenience for reviewers. When a BC is in
use for the work, put the link as the first line of the description, in
Markdown form: `[Branch Context](<url>)`. `<url>` is the remote `tree` URL of
the BC directory (the BC's origin path, not a specific file) on the BC
repository's branch. Keep the angle brackets so paths with spaces or
parentheses still resolve. A lane transition changes the path, so update the
link if the BC moves after the PR is opened.

This exception and the [issue tracker exception](#issue-tracker-exception)
are narrow. They cover only the PR/MR description field and issue-tracker
tickets. Commit messages, code comments, and any other committed repository
content remain covered by the insulation rule above and must not reference
BC.

### Issue tracker exception

An issue-tracker ticket, such as a Jira issue or a GitHub issue, is
collaboration metadata in the same sense as a PR description. It may link a
BC as a convenience for whoever works the ticket.

- Prefer the tracker's native web-link field, where one exists (for example,
  Jira's web links), over the ticket body. Give the link a short title that
  names the BC's role, such as `Triage BC`. Without such a field, put the
  link in the ticket body in the PR description's Markdown form.
- Use the same `<url>` as for a PR description: the remote `tree` URL of the
  BC directory.
- Add the link once the BC content is pushed, so it resolves, and update it
  if the BC moves lanes.

The link is a convenience, not a dependency. The ticket's own text must state
the problem, evidence and decision well enough to act on without BC access.

## Reading

When reading shared multi-repository BC:

1. Resolve `<branch-path>`.
2. Read shared `CONTEXT.md` and `STATE.md` first when present.
3. Read repository-local `CONTEXT.md` and `STATE.md` for `<repo-name>` when
   present.

Resolve every candidate at the current `<branch-path>`. If no active BC exists
at that path, search fallback lanes at the same path in this order: `__audit`,
`__review`, `_todo`, `_hold`, `_deferred`, `_research`, `_idea`, `_done`, and
`_rejected`. Within a lane, preserve the applicable repository scope and
prefer shared files, then repository-local files. Do not select a BC because
its branch name is similar, its topic, WBS, or history appears relevant, or it
happens to be in a fallback lane. A different branch path may be selected only
through an explicit user, runtime, or bootstrap override, or when the BC
declares the current branch as one of its
[variant branches](#variant-branches). Inspect other files under the resolved
BC path only when they are relevant to the task.

When an effective individual BC contains `WBS.md`, read it after `CONTEXT.md`
and `STATE.md` before selecting, planning, or implementing work. Read only the
captured plans relevant to the selected work packages or directly relevant
unassociated work unless broader plan history is needed.

## Variant branches

One branch per BC is the default. A BC may also serve several product
branches when one body of work is delivered in slices: a branch per target
(such as an environment, region or account) as a change is rolled out, or a
separate branch for a slice that should merge on its own. Work with its own
goal and decisions gets its own BC instead, linked with `Prev BC` and
`Next BC`.

- Name a variant `<branch-path>-<suffix>`, where `<branch-path>` is the BC's
  own path (the base). The suffix is one or more hyphen-separated parts:
  a slug naming a deliverable, labels whose values the work is delivered
  across (an environment is one such label), or a slug followed by labels.
  Use the product repository's own names for label values; where it has
  more than one name for a value, the declaration settles which. Do not use
  work-package identifiers in suffixes: they mean nothing outside the BC.
- A BC opts in by declaring, in a `Variant branches` entry near the top of
  its `CONTEXT.md`, the variant names or the pattern it accepts, for
  example `<branch-path>[-<slug>]-<env>` with the values `<env>` takes.
  Track each variant's status in `STATE.md`.
- The base branch need not exist in the product repository.
- A variant has no BC of its own. Keep all content at the base path, never
  create BC directories at a variant's path, and move the base BC as a whole
  in lane transitions.
- A variant may deliver one or more work packages, or none of them. Where it
  does deliver packages, name the branch in their delivery boundary; neither
  the branch nor the package needs a one-to-one counterpart.

To resolve from a variant: when no BC exists at the current `<branch-path>`
in any lane, drop trailing `-<segment>` parts one at a time, never past a
`/`, and search each shorter path in the lane order given in
[Reading](#reading). Stop at the first path that holds a BC. Select it only
if its `CONTEXT.md` declares variant branches and the current branch matches
the declaration; otherwise BC is unresolved. The base path then stands in
for `<branch-path>` in reading, writing, plan capture and links.

## Instruction freshness

When an agent edits an instruction document that applies to its current work,
it must reread that document before continuing. The edited instructions take
effect immediately in the current session; do not require a manual reload or
session restart.

## Writing and lifecycle

Write to the active lane by default. Update shared branch files only when the
user explicitly requests a shared or cross-repository change. Create missing
branch and repository directories as needed, but do not infer lane transitions.

Treat requests to create or capture a BC as requests for a new BC artifact or
path by default, rather than an update to an existing lane copy. Keep at most
one canonical copy of a `CONTEXT.md` or `STATE.md` for a given lane, branch,
and repository scope.

When transitioning lanes, move rather than copy unless the user requests
otherwise, preserve the `<branch-path>` suffix, and update self-references in
the moved content, including script paths and examples. Do not rewrite
historical records that intentionally describe the original move.

Move a BC with a move command, never by writing new copies and deleting the
originals: recreated files can drift from the originals and break Git's
rename tracking. When the BC is in a Git working tree, use `git mv` (as
`git -C <bc-root> mv` when the BC root is its own repository), creating the
destination's parent directories first. It moves the files unchanged, along
with any untracked files in a moved directory, and stages the move so Git
reports it as a rename. Otherwise, use a filesystem move. Update
self-references after the move, not during it.

## Work breakdown structures

A BC work breakdown structure (`WBS`) is an optional, living delivery map for
work that benefits from multiple independently planned or delivered packages,
dependencies, delivery boundaries, or repository scopes. It is a lightweight
software-delivery aid, not a formal project-management system.

Use a WBS principally for up-front planning of a BC's implementation. It is
not a ledger that must represent every later plan, refactor, polish item, or
unexpected change. A later explicit plan may remain unassociated with any
work package when recording it in the WBS would add no durable delivery or
dependency clarity.

Create `WBS.md` only when the user requests it or approves an agent's
recommendation to decompose the work. Do not require a WBS merely because work
may span multiple files or commits; keep straightforward work in the normal
BC files and approved plans.

Keep at most one canonical `WBS.md` per individual BC. Put cross-repository
decomposition at the shared scope and repository-specific decomposition at the
repository-local scope. Link related packages across scopes rather than
duplicating ownership of the same work.

### Work packages

Describe deliverables rather than low-level implementation tasks. Assign each
work package the next sequential `<work-package-id>` and never renumber or
reuse an existing identifier. Each package records:

- Outcome and acceptance criteria.
- `Parent`, or `none`.
- `Depends on`, or `none`.
- Status: `planned`, `in progress`, `blocked`, `complete`, `deferred`,
  `cancelled`, or `superseded`.
- Links to associated plans, or `none` until plans exist.
- Scope, delivery boundary, or lineage when it is not otherwise clear.

Use a flat WBS by default. Add parent-child relationships when they improve
decomposition or rollup. Explicit `Parent` fields are authoritative. When any
parent-child relationships exist, maintain a concise hierarchy tree as a
secondary view and update it in the same change as the package records.

Hierarchy does not imply delivery order. Record ordering constraints through
explicit `Depends on` fields; package numbering and document order imply
neither dependency nor priority. Packages without unmet dependencies may
proceed in parallel. An optional sequence or delivery-wave view may summarize
the dependency graph, but the package fields remain authoritative.

Treat non-leaf packages as rollups and normally plan actionable leaf packages.
A parent is complete only when its required children and its own acceptance
criteria are complete.

### Lifecycle and lineage

Keep the WBS current as delivery proceeds. Update package status directly and
append concise dated history for material additions, splits, transfers,
cancellations, acceptance changes, or dependency changes. Preserve the prior
identifiers and relationships needed to reconstruct those changes. Use
`STATE.md` for the current focus and handoff rather than copying the WBS.

Use lineage relationships for structural changes; do not use `split` or
`transferred` as execution statuses:

- A transfer moves the selected package's remaining scope to another BC. It
  does not imply moving any other non-terminal packages. Mark the source
  `superseded`. If the destination has or independently warrants a WBS, assign
  the receiving package its own local identifier and add reciprocal
  `Transferred to` and `Transferred from` links. Otherwise, link the source
  package to the destination BC's customary `CONTEXT.md` or `STATE.md` and
  record the source lineage there. Do not create a destination WBS solely to
  receive a transfer.
- A full split partitions one package into multiple successors. Mark the
  source `superseded` and add reciprocal `Split to` and `Split from` links.
- A partial split extracts only part of a package. Keep the source active,
  revise its remaining outcome and acceptance criteria, record the dated scope
  change, and link each extracted successor with reciprocal split links.

Work-package identifiers are local to their WBS, so cross-BC lineage identifies
the other BC and its local package when one exists. Ensure that transferred
scope has only one authoritative active location.

### Plans, runtime tools, and commits

A work package may require multiple plans, and one plan may advance multiple
tightly coupled packages. Link both directions when practical. Plan numbering
remains chronological and independent of work-package identifiers. Completing
a plan does not complete a package unless the package's acceptance criteria
are satisfied.

WBS work packages are durable BC concepts, distinct from agent runtime goals,
tasks, checklists, and tool-managed plans. An agent may project a selected
package into runtime tooling and derive temporary tasks from approved plans,
but runtime state does not replace or automatically synchronize with
`WBS.md`.

Treat package and plan delivery boundaries as guidance for atomic commits, not
as mandatory one-to-one mappings. A package may span multiple product commits,
and a tightly coupled commit may advance multiple packages. BC may record
product commit identifiers as delivery evidence; product commit messages must
not depend on BC or work-package identifiers.

## Plan capture

Unless the resolved BC explicitly overrides this policy, capture only
decision-complete plans created in explicit Plan Mode and approved for
implementation. Capture an approved plan automatically on the first
subsequent turn that permits writes, before implementation or other changes;
do not wait for a separate capture request. Do not capture implicit planning
performed during ordinary agent execution. This capture policy applies only
when an effective individual BC is already in use for the work. If no current
BC is in use, explicit Plan Mode and plan approval proceed without creating or
selecting a BC just to store the plan.

For this purpose, an effective individual BC is the one selected for the
current task during normal BC resolution before explicit Plan Mode. It must be
at the current `<branch-path>`, or at the base path of a declared
[variant branch](#variant-branches), unless an explicit user, runtime, or
bootstrap override selected another branch path. Reading a historical or
fallback record does not by itself make it an effective capture target; do not
search for or select a BC after plan approval merely to store the plan.

The lane does not affect capture eligibility. When the effective individual BC
is in `_done`, capture an approved review or follow-up plan there rather than
moving the BC back to `_active` solely to store the plan. This preserves a
stable done-lane path for links from the related pull request and other
references.

When an approved explicit plan creates a new BC, do not create a `plans/`
directory or consume `plans/001-...` in that new BC merely to capture the
plan. Create only the customary `CONTEXT.md` and `STATE.md`, plus any unique
artifacts called for by the approved plan, which may include an approved
`WBS.md`. If a different effective BC was already in use when the plan was
approved, capture the plan in that originating BC as usual.

Store plans inside the individual BC, never at the BC root:

```text
<individual-bc>/plans/001-brief-slug.md
```

Use a sequential, zero-padded number beginning at `001`; determine the next
number from existing plan files and do not renumber prior plans.

When an effective individual BC is in use, the plan presented for approval
must state the plan number and slug under which it will be persisted (for
example, `plans/004-brief-slug.md`), so the approver sees the capture path
before approving. Capture uses exactly the stated number and slug. This does
not apply when the plan creates a new BC, because no plan is captured there.

At capture, append an `## Original prompt` addendum to the captured plan,
recording the input that led to it. The purpose is to give reviewers the
literal input behind the approved plan, not only the final plan, so they can
consider alternative inputs or be inspired by the one used. Record:

- Each agent response the prompt builds on, oldest first, under an
  `### Agent response` heading. A prompt builds on a response when it cannot
  be understood without it: it accepts, amends or refers to what the response
  proposed (for example `make the change` or `do option 2, but skip the
  tests`). The response is then often the real input to the plan. Record the
  response's text as the user saw it, in full, without tool calls or their
  output. A prompt that stands on its own needs no response.
- Then, under a `### User prompt` heading, the user's exact, unedited prompt
  that initiated the explicit Plan Mode request.

Put each item in its own fenced block, using a fence longer than any fence
inside it. Do not paraphrase, summarize, or correct any of them. If a
response the prompt builds on is no longer available verbatim, for example
after context compaction, say so in place of its block rather than
reconstructing it. The addendum is a provenance record, not part of the plan's
substantive content: it is written once at capture and is not revised as the
plan is groomed.

When a WBS exists, link a plan to each existing work package it materially
advances. Do not create a work package solely to capture or attach a plan,
including after that plan has completed. Create a new package only when it
improves the durable WBS structure, such as by clarifying future delivery or
dependencies that follow from the completed plan. The relationship is
many-to-many; a plan may remain unassociated, and neither a plan nor a package
must have a one-to-one counterpart.

### Plan lifecycle and amendments

A captured plan may be rewritten while it is being groomed and before its
implementation begins. When implementation begins, its substantive content is
the frozen baseline that governed the work. Do not rewrite that baseline to
make the plan appear to have anticipated later facts, decisions, or outcomes.
Substantive content includes the goal, decisions, scope, boundaries,
implementation approach, and acceptance criteria. The `## Original prompt`
addendum is excluded from substantive content: it is never edited after
capture, including for typo or formatting repairs, because exactness is its
purpose.

This lifecycle applies to captured `plans/` records only. It does not freeze a
living WBS, prescribe the contents of a new BC, or add plan-capture artifacts
to a new BC created by a plan.

After the baseline freezes:

- A compact current status field may change. Record implementation start,
  completion, abandonment, and other material lifecycle transitions in dated
  entries so the history remains reconstructable.
- Correct typos, formatting, and broken paths or links in the frozen content
  only when the edit does not change meaning. Append a dated maintenance note
  identifying the repair.
- Append a dated amendment when a stale assertion, assumption, or decision
  needs current clarification. State what changed and why, preserve the
  original content, and distinguish the historical implementation baseline
  from the guidance that applies to future work.
- An explicitly approved amendment may authorize a minor corrective follow-up
  only when it preserves the original goal and does not change architecture,
  public or private APIs, schemas, migrations, security boundaries,
  authorization boundaries, or other material commitments. The amendment's
  substantive content freezes when its implementation begins.
- Capture any material new outcome, boundary change, or independently useful
  follow-up as the next sequential approved plan rather than extending the
  frozen plan.

When applying this lifecycle to a plan already marked implemented, treat its
last committed implemented form as the frozen baseline. If no such version is
available, use the last reliably recorded form known to have governed the
implementation. Do not reconstruct earlier history by default.

## Methods and artifacts

When a workflow repeats, preserve its method as well as its outputs. This can
include reusable scripts, stable command patterns, manifests, and signal
definitions. Keep bulky raw artifacts repository-local by default, and reserve
shared branch files for genuinely shared conclusions and coordination.

Do not put reusable agent workflow instructions in `__util`; keep root-wide
instructions at the BC root.

Compress large BC log or audit exports in place. Read them with gzip-aware
tools such as `zcat`, `gunzip -c`, or `jq <(gunzip -c ...)` rather than assuming
plain-text or uncompressed JSON inputs. Small control and summary artifacts do
not need compression by default.

## Claude Code: BC vs. agent memory

Claude Code maintains its own persistent memory system
(`~/.claude/projects/.../memory/`, indexed by `MEMORY.md`). That system is
private to the individual user's machine and account: it is never
team-shared, never visible to teammates or other sessions, and does not
travel with the branch or repository the way BC does.

When an effective BC is in use for the current work (see
[Reading](#reading)), a finding, decision, reference, or piece of context
that another teammate or a future session would need is a BC write, not
an agent-memory write — even when it would also fit one of Claude's memory
categories (user, feedback, project, reference). Claude's own habit of
saving to memory must not substitute for recording something in the BC.

Concretely:

- If the user says "capture this to BC," "record this to BC," "save this
  to BC," or similar, and the content concerns the branch or repository
  the effective BC covers, write it into the BC (`CONTEXT.md`,
  `STATE.md`, or a dedicated reference file) — not into agent memory.
- Reserve agent memory for what genuinely stays personal-scale even with a
  BC in use: this session's own transient working state, tool preferences
  unrelated to any BC, or feedback about how the agent should collaborate
  with this user across repositories in general.
- When content is both durable/team-discoverable and genuinely
  user-specific, write the durable part to the BC and only mirror the
  user-specific residue to agent memory.
- Default to the BC without asking when content is clearly
  team-discoverable (findings, references, mappings, decisions); don't
  make the user choose between BC and memory for that content.

## Links and commits

Preserve reciprocal `Prev BC` and `Next BC` links when a BC chain matters for
later reconstruction. Use relative Markdown links in `CONTEXT.md` or
`STATE.md`, target a navigable document in the neighboring lane, and update
those links when moving a BC. Do not use filesystem symlinks or pointer files
for BC navigation.

BC commit hygiene can be lighter than product-code commit hygiene, especially
for solo work. When the BC root is its own Git repository, use
`git -C <bc-root> ...` for BC operations and keep BC commits separate from
product-code commits unless the user explicitly requests otherwise.
