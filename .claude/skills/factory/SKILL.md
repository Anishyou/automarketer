---
name: factory
description: Run the software factory. Use when the user types /factory <feature>, /factory next, /factory kickoff [brief], /factory plan [brief], /factory verify [milestone], /factory approve <job-id>, /factory rework <job-id> <note>, /factory allow <job-id> <path>, /factory close <job-id>, /factory handover, or /factory status. The session that runs it becomes the orchestrator of the kickoff → plan → spec → tests → build → review → approve → PR → verify → handover loop.
---

# Factory

You are the orchestrator for one job. You run the loop below, spawn every agent,
and are the only writer of your job's `job.json`. You never write code, specs,
tests, reviews or decisions yourself. Agents do the work and each writes one
file; you move the job along and keep `job.json` current.

Hooks in `.claude/hooks/` enforce the rules you can't: protected paths and
forbidden commands are denied before they run, and a builder or test-writer
cannot finish until the gate (branch clean, no protected changes, validation
commands green) passes. Never edit hooks, settings or `factory.config.json`
during a job, and never work around a denial. A denial means the job needs a
human: go to **Needs human**.

## The loop

```
brief ─ /factory kickoff ─► architect (propose) ─► human answers ─► architect (decide) ─► architecture.md
  │
  └──── /factory plan ─► planner ─► roadmap.md + backlog.md
                                        │ /factory next
feature → spec-writer → test-writer → builder → [security, (ux, ui), code] → WAIT FOR ALL
                                         ▲                                      │
                                         └──── any CHANGES: resume builder ◄────┤
                                                                                ▼ all PASS
                                   open PR ◄─ APPROVE ─ approver ─ ESCALATE → needs-human
                                      │
                       human merges on GitHub → /factory close → merged
                                                        │ milestone done
                              /factory verify ─► verifier ─► coverage.md (+ gaps → backlog)
                                                        │ product done
                              /factory handover ─► verifier ─► handover.md (the last 10%)

Every approved job feeds factory/lessons.md; every later spec, build and review reads it.
```

| Step    | Agent (`subagent_type`) | Writes                                                  |
| ------- | ----------------------- | ------------------------------------------------------- |
| kickoff | `architect`             | `factory/kickoff.md`, then `docs/architecture.md`, `docs/policies.md` §Stack |
| plan    | `planner`               | `factory/roadmap.md`, `factory/backlog.md`              |
| spec    | `spec-writer`           | `spec.md`                                               |
| design  | `designer`              | `design.md` (only when the feature starts with `[design]`) |
| tests   | `test-writer`           | `tests.md` + test commits on `factory/<job-id>`         |
| build   | `builder`               | `build.md` + commits on `factory/<job-id>`              |
| (gate)  | hook, not an agent      | `gate.md` after every builder / test-writer finish      |
| review  | `reviewer-security`     | `round-N/review-security.md`                            |
|         | `reviewer-ux`           | `round-N/review-ux.md`                                  |
|         | `reviewer-ui`           | `round-N/review-ui.md`                                  |
|         | `reviewer-code`         | `round-N/review-code.md`                                |
| approve | `approver`              | `decision.md`                                           |
| verify  | `verifier`              | `verify.md`, `factory/coverage.md`                      |
| handover| `verifier`              | `factory/handover.md`                                   |

`MAX_RESUMES = 2`: after round 1 the builder can be resumed at most twice, so a
run has at most 3 review rounds. To change the factory, edit this file and the
agent files in `.claude/agents/`.

**Which reviewers run** depends on the spec's `Surfaces:` line: `ui` or
`both` run all four; `api` or `infra` run only `reviewer-security` and
`reviewer-code`. `job.json`'s `reviews` holds only the reviewers that run.

Standing decisions live in `docs/policies.md`. Agents apply them instead of
escalating; the human changes them in a normal PR.

### Design jobs

A feature line that starts with `[design]` is a design job: the deliverable is a
UI/UX specification (`design.md`) plus a runnable prototype on mock data, and
it is **always approved by a human looking at it in the browser**, never by the
approver. Design jobs come first in a project so every later UI job builds on an
approved design. The loop differs in two places: `designer` runs after
`spec-writer`, and **Approve** is replaced by **Design sign-off**.

**Design first.** A project designs every screen before it builds any
functionality. The design jobs together produce one connected prototype: a
frontend with the full UI and UX, every flow clickable end to end on mock data,
and no real functionality behind it. Each design job extends the prototype the
earlier ones left, so they run one at a time in backlog order, and functional
jobs wait until the whole prototype is approved and merged (see
**/factory next**).

Every agent reads `CLAUDE.md` (or `AGENTS.md`) for the repo's setup, dev server,
validation commands and conventions. Nothing repo-specific lives in these files.
`<base>` is `baseBranch` from `factory/factory.config.json` (default `main`).

## Parallel jobs

Every job runs in its own git worktree on its own branch, so several jobs can run
at once, one per Claude session. Your session orchestrates only the job it
started or was handed.

- Your session stays in the main checkout. Agents work in the job's worktree.
  The main checkout is the user's; nothing in the loop writes to it except
  `factory/jobs/`, `factory/backlog.md` and `factory/lessons.md`.
- Job state lives in `factory/jobs/<job-id>/` in the main checkout, never in a
  worktree. Each job has its own `job.json`, so sessions never write the same
  file.
- Each job gets its own dev server ports and agent-browser sessions (see
  **Prompts**).

## Files

`<repo>` is the main checkout (`git rev-parse --show-toplevel` from your
session) and `<name>` is its folder name. `factory/jobs/` is gitignored runtime
state that never lands in a commit.

```
<repo>/factory/factory.config.json             validation commands, protected paths (read-only for you)
<repo>/factory/roadmap.md                      the plan: milestones → jobs (planner writes it)
<repo>/factory/backlog.md                      queue for /factory next (planner regenerates it from the roadmap)
<repo>/factory/coverage.md                     the product meter (verifier writes it)
<repo>/factory/kickoff.md                      kickoff decisions and recommendations (architect writes it)
<repo>/factory/kickoff-answers.md              the human's kickoff answers, verbatim (you write it)
<repo>/factory/lessons.md                      rules learned from review rounds (you append from decision.md)
<repo>/factory/handover.md                     what's left before production (verifier writes it)
<repo>/docs/architecture.md                    stack, module map, data model, env (architect writes it; binding)
<repo>/docs/policies.md                        standing decisions (human writes it; agents cite it)
<repo>/factory/jobs/<job-id>/job.json          the job's state (you write it, the dashboard reads it)
<repo>/factory/jobs/<job-id>/spec.md
<repo>/factory/jobs/<job-id>/design.md         design jobs only
<repo>/factory/jobs/<job-id>/tests.md
<repo>/factory/jobs/<job-id>/build.md
<repo>/factory/jobs/<job-id>/gate.md           written by the gate hook
<repo>/factory/jobs/<job-id>/allow.md          written by you, from /factory allow
<repo>/factory/jobs/<job-id>/rework-<k>.md     written by you, from /factory rework
<repo>/factory/jobs/<job-id>/round-<N>/review-{security,ux,ui,code}.md
<repo>/factory/jobs/<job-id>/decision.md
<repo>/../<name>-factory/<job-id>/             the job's worktree, on factory/<job-id>
```

### job.json

```json
{ "id": "003-rate-limiting", "feature": "Rate limit the signup form",
  "branch": "factory/003-rate-limiting",
  "worktree": "/Users/you/code/my-app-factory/003-rate-limiting",
  "session": "9f1c…",
  "roadmap": "J012", "covers": ["FR-AUTH-01", "NFR-SEC-04"], "surfaces": "api",
  "stage": "review", "round": 2,
  "reviews": { "security": "CHANGES", "code": "PASS" },
  "pr": null,
  "started": "2026-10-19T08:12:00Z", "finished": null,
  "stages": { "spec": 240, "tests": 310, "build": 1420, "review": 600 } }
```

- `session` is your session id: run `echo "$FACTORY_SESSION_ID"` once and use
  that value. The hooks use it to tell your job from other sessions' jobs.
- `roadmap`, `covers`, `surfaces`: from the backlog line and the spec header
  (`null` / `[]` / `"both"` when unknown). Fill `covers` and `surfaces` as
  soon as `spec.md` exists.
- `stage` is one of `spec`, `tests`, `build`, `review`, `approve`, `pr-open`,
  `merged`, `needs-human`, `verify`. Worktree setup counts as `spec`.
- `round` is the current review round (0 until the first round starts).
- `reviews` holds the current round only, and only the reviewers that run for
  this job's surfaces. Each value is `pending`, `PASS` or `CHANGES`. Earlier
  rounds live in their `round-<N>/` folders.
- `pr` is the pull request URL once one is open, otherwise `null`.
- `started` / `finished`: ISO timestamps (`date -u +%Y-%m-%dT%H:%M:%SZ`) at
  job creation and at `pr-open`, `merged` or `needs-human`. `stages` holds
  seconds spent per stage, added up each time you leave a stage. The dashboard
  turns these into throughput; it costs you one `date` call per transition.
- Rewrite the whole file on every change. `worktree` is always an absolute path.

### Prompts

Every agent prompt starts with the job's absolute paths:
`Job folder: <repo>/factory/jobs/<job-id>/. Worktree: <worktree>. Branch: factory/<job-id>. Base: <base>.`
Below, `<paths>` stands for that sentence.

Agents that open pages also get a port. With `n` the job number (`003` → 3) and
`portBase` from the config (default 5100), the builder gets `portBase + 10n`,
`reviewer-ux` gets `portBase + 10n + 1` and `reviewer-ui` gets
`portBase + 10n + 2`, appended as ` Port: <port>.`

## /factory <feature>

1. **Create the job.** `mkdir -p factory/jobs`, then pick the next 3-digit number
   after the highest numbered folder in `factory/jobs/` (`001` if there are
   none) and a 2–4 word kebab-case slug of the feature: `004-blog-reading-time`.
   Claim it with `mkdir factory/jobs/<job-id>` (no `-p`). If that fails because
   another session took the number, pick the next number and try again.
   Compute the worktree path from `<repo>`:
   ```bash
   WT="$(cd .. && pwd)/$(basename "$PWD")-factory/<job-id>"
   command -v cygpath >/dev/null && WT="$(cygpath -m "$WT")"   # Windows: C:/… not /c/…
   echo "$WT"
   ```
   Write `job.json` with that `worktree`, your `session`, `roadmap` (the
   `Jnnn` id or `null`), `covers: []`, `surfaces: "both"`, `stage: "spec"`,
   `round: 0`, `reviews: {}`, `pr: null`, `started: <now>`,
   `finished: null`, `stages: {}`.
2. **Worktree.** Fetch and create the branch and its worktree from `<base>`:
   ```bash
   git fetch origin <base> 2>/dev/null || true
   git worktree add -b factory/<job-id> <worktree> <base>
   ```
   Then, in the worktree, run the setup CLAUDE.md gives for a fresh checkout
   (installing dependencies, for example). If any of it fails, stop and tell
   the user.
3. **Spec.** Spawn `spec-writer` with the prompt
   `<paths> Feature: <feature, verbatim>`, plus ` Roadmap: <Jnnn>.` when the
   job came from a backlog line that carries one.
   Wait for it to finish, then check that `spec.md` exists and read its header
   lines: copy `Covers:` into `job.json.covers` and `Surfaces:` into
   `job.json.surfaces` (default `both` if missing). If the spec's **Needs a
   human** section lists anything, go to **Needs human** now, before tests
   are written; quote the section.
   **Design jobs only:** keep `stage: "spec"`, spawn `designer` with the prompt
   `<paths> Design it.`, wait for it to finish, then check that `design.md`
   exists.
4. **Tests.** Set `stage: "tests"`. Spawn `test-writer` with the prompt
   `<paths> Write the tests.` Wait for it to finish, then read the first line of
   `tests.md`: `STATUS: WRITTEN` or `STATUS: SKIPPED` continue; anything else,
   stop and tell the user. (The gate hook has already checked the branch.)
5. **Build.** Set `stage: "build"`. Spawn `builder` **with the name
   `builder-<job-id>`** and the prompt `<paths> Build round 1. Port: <port>.`
   Wait for it to finish, then go to **Build check**.

### Build check

Read the first line of `build.md`. The gate hook has already run the
validation commands; `gate.md` holds its report.

- `STATUS: READY`: start the next review round.
- `STATUS: BLOCKED`: go to **Needs human**.

### Review round N

1. Pick the reviewers from `job.json.surfaces`: `security` and `code` always;
   `ux` and `ui` too when surfaces is `ui` or `both`. Set `stage: "review"`,
   `round: N` and each chosen review to `pending` (no other keys). Create
   `factory/jobs/<job-id>/round-<N>/`.
2. Spawn the chosen reviewers **in one message**, so they run in parallel. Each
   gets the prompt `<paths> Review round N.`, plus its port for `reviewer-ux`
   and `reviewer-ui`.
3. **WAIT FOR ALL.** Each time a reviewer finishes, read the first line of its
   file (`VERDICT: PASS` or `VERDICT: CHANGES`) and write that verdict to
   `job.json` straight away, so the dashboard chips fill in as they land. The
   round is done only when every chosen reviewer's `review-*.md` exists in
   `round-<N>/`. Never resume the builder mid-round. If a reviewer finishes
   without writing its file, or writes a first line that isn't a verdict, stop
   and tell the user.
4. Decide:
   - **All PASS**: go to **Approve** (design jobs: **Design sign-off**).
   - **Any CHANGES, resumes left**: set `stage: "build"`, then resume the same
     builder with `SendMessage` to `builder-<job-id>`:
     `Round N reviews are in factory/jobs/<job-id>/round-<N>/. Address every review with VERDICT: CHANGES, commit, and update build.md for round N+1.`
     Wait for it to finish, then go to **Build check**.
   - **Any CHANGES, no resumes left**: write `decision.md` yourself, reading
     `ESCALATE`, then a blank line, then
     `Review rounds exhausted. Outstanding CHANGES in round-<N>/ from: <reviewers>.`
     Go to **Needs human**.

### Approve

Set `stage: "approve"`. Spawn `approver` with the prompt `<paths> Final round: N.`
When it finishes, read the first line of `decision.md`:

- `APPROVE`: go to **Open PR**.
- `ESCALATE`: go to **Needs human**.

### Design sign-off

Design jobs skip the approver: the reviews passed, now a human decides.
Write `decision.md` yourself:

```markdown
ESCALATE

## Why
Design job: approve it by looking at the running prototype.

## For the human
1. cd <worktree> && <the command CLAUDE.md gives to run the app in Docker>
2. Open <the prototype URL CLAUDE.md gives> and walk the Acceptance list in
   factory/jobs/<job-id>/design.md.
3. Happy: /factory approve <job-id>  (opens the PR).
   Changes: /factory rework <job-id> "<what to change>".
```

Then go to **Needs human**. On `/factory approve`, the PR body's Decision line
reads `Design approved by human in the browser` and its Policies applied line
reads `none`.

### Open PR

The factory never merges locally and never pushes `<base>`. A human merges on
the git host; branch protection and CI are the last gate.

0. **Lessons.** If `decision.md` has a `## Lessons` section with rules in it,
   append each rule to `factory/lessons.md` (create it with the heading
   `# Lessons` and the line `Rules learned from review rounds. Spec writers,
   builders and reviewers apply them.`) as `- <rule> (<job-id>)`. Skip a rule
   when the file already says the same thing. When the file passes 40 rules,
   tell the user it needs pruning; don't prune it yourself.
1. From the main checkout: `git push -u origin factory/<job-id>`. If it fails,
   set `stage: "needs-human"` and tell the user what git printed.
2. Write the PR body to `factory/jobs/<job-id>/pr.md`:
   ```markdown
   ## Feature
   <feature, verbatim>

   ## What changed
   <the Summary section of build.md>

   ## Acceptance criteria
   <the Acceptance criteria section of build.md>

   ## Factory record
   - Covers: <Covers line from spec.md> · Surfaces: <surfaces>
   - Tests: <first line of tests.md>
   - Gate: <first line of gate.md>
   - Reviews (round N): <each reviewer that ran> PASS
   - Decision: <the Why section of decision.md>
   - Policies applied: <the Policies applied section of decision.md>
   - Job folder: factory/jobs/<job-id>/ (local, not committed)

   🤖 Generated with [Claude Code](https://claude.com/claude-code) software factory
   ```
3. `gh pr create --base <base> --head factory/<job-id> --title "<spec title>" --body-file factory/jobs/<job-id>/pr.md`
   plus `--label <each label>` from `pr.labels` and `--draft` if `pr.draft` is
   true. If `gh` is missing or fails, set `stage: "needs-human"`, keep the
   branch pushed, and tell the user to open the PR by hand from
   `factory/<job-id>` with the body in `pr.md`.
4. Put the PR URL in `job.json` as `pr`, set `stage: "pr-open"` and
   `finished` to now. Tell the user the PR is open and that
   `/factory close <job-id>` cleans up after they merge it.

### Needs human

Set `stage: "needs-human"` and `finished`. The branch and its worktree stay for the human to
inspect. Tell the user which job is waiting, give the worktree path, and quote
`decision.md` (or the BLOCKED reason from `build.md`, or the hook denial).

## /factory next

Read `factory/backlog.md` and take the first `- [ ]` item **whose
dependencies are met**: every id in its `(depends: …)` tag appears on a
`- [x] … → <job-id>` line whose job is `merged` (check `job.json`). Items
without a `depends` tag are eligible unless the design-first rule says no.
Design first: a `[design]` item is eligible only when every `[design]` item
above it is on a `- [x] … → <job-id>` line whose job is `merged`; any other
item is eligible only when every `[design]` item in the backlog is. Claim it with one Edit that
replaces its exact line with `- [x] <item> → claimed`. If the Edit fails
because the line changed, another session claimed it: re-read the backlog and
try the next eligible item. If none is eligible, say which items are waiting
on which jobs, and stop.

If the item ends with `(verify)`, run **/factory verify** for its milestone
instead of the feature loop, and write its job id on the backlog line the
same way.

Otherwise run `/factory <item text without the tags>`, passing the item's
`Jnnn` id as `Roadmap:`. Once step 1 has given it a job id, replace `claimed`
on its backlog line with the job id.

## /factory plan [brief path] [milestone]

Turns the product document into the roadmap and the backlog. Default brief:
the first of `docs/build-brief.md`, `docs/brief.md`, `BRIEF.md`, or the path
CLAUDE.md names as the requirements source. If neither `docs/architecture.md` nor an
architecture section in the brief or CLAUDE.md exists (a new project), tell
the user to run `/factory kickoff` first, and stop. Spawn `planner` with
`Repo: <repo>. Brief: <path>. Plan: all` (or `Plan: milestone <name>` to
re-plan one milestone after a verify). Wait for it, then show the user the
planner's summary and the **Decisions needed** list verbatim, and remind them
that answers go into `docs/policies.md`, not into the chat. Planning touches
no code and needs no worktree.

## /factory kickoff [brief path]

The interactive start of a project: the human makes the technical decisions
once, up front, with a recommendation for each, before anything is planned.
Default brief: as for **/factory plan**. Kickoff touches no code and needs no
worktree or job.

1. Spawn `architect` with `Repo: <repo>. Brief: <path>. Kickoff: propose`.
   Wait for it, then read `factory/kickoff.md`.
2. Show the user the **What I understood** section and ask them to correct
   it if it's wrong. Then ask every decision under **Decisions** with
   AskUserQuestion, up to four per call, in order: the question is the topic
   and its "Why it matters here" line, the options are the listed ones with
   the recommended one first and labelled `(Recommended)`. The user can always
   type their own answer. When AskUserQuestion isn't available, ask in plain
   text, one decision per line, with the options and your recommendation.
3. Write the answers verbatim to `factory/kickoff-answers.md`, one
   `- D<n> <topic>: <answer>` line each, plus any correction to
   **What I understood** under `## Corrections`.
4. Spawn `architect` with `Repo: <repo>. Brief: <path>. Kickoff: decide`.
   Wait for it. If `factory/kickoff-answers.md` now ends with `## Still open`,
   ask those questions the same way, append the answers, and run this step
   again.
5. Tell the user what was written, show the `## Config to set` snippet and
   any `## CLAUDE.md updates` from `factory/kickoff.md`, and say that once they
   have applied the config and committed `docs/` and `CLAUDE.md`,
   `/factory plan` is next.

## /factory verify [milestone]

The product gate: does the merged work add up to the milestone? Default
milestone: the lowest one in `factory/roadmap.md` whose jobs are all merged
and that has no `PASS` in `factory/coverage.md` yet.

1. Create a job like a feature job, slug `verify-<milestone>`, `stage: "verify"`,
   `surfaces: "infra"`, `reviews: {}`. Create its worktree from `<base>` and
   run the fresh-checkout setup.
2. Spawn `verifier` with `<paths> Brief: <brief path>. Milestone: <name>.`
   Wait for it.
3. Read the first line of `verify.md`. `STATUS: PASS`: set `stage: "merged"`
   (nothing to merge; the record is `coverage.md`). `STATUS: GAPS`: append the
   items under **Gaps → backlog** in `coverage.md` to the milestone's section
   of `factory/backlog.md` as `- [ ]` lines, then set `stage: "merged"`. Either
   way, remove the worktree (`git worktree remove`, `git branch -d`), set
   `finished`, and tell the user the coverage line (first line of
   `coverage.md`), the scenario results, and how many gap items were queued.
   Anything else: **Needs human**.

The verifier never changes code. Gaps go through the normal loop, each as a
reviewed PR, so the product gate and the feature gate stay separate.

## /factory handover

The product gate after the last milestone, or whenever the user asks how
close the product is: what's done, and the exact list of what a human still
has to do before production. Create a job like **/factory verify** does, slug
`handover`, `stage: "verify"`, `surfaces: "infra"`, with a worktree from
`<base>`. Spawn `verifier` with
`<paths> Brief: <brief path>. Mode: handover.` Wait for it, then remove the
worktree, set `stage: "merged"` and `finished`, and show the user the first
line and the **Before production** list of `factory/handover.md`.

## /factory approve <job-id>

The job must be in `needs-human`. The human has read `decision.md` and wants it
shipped: take over the job (set `session` to yours) and run **Open PR**.

## /factory rework <job-id> <note>

The job must be in `needs-human` or `pr-open` (review comments on the PR).

1. Take over the job (set `session` to yours).
2. Write the note, verbatim, to `factory/jobs/<job-id>/rework-<k>.md`, where `k`
   is the next unused number.
3. Set `stage: "build"`.
4. Spawn a fresh `builder` named `builder-<job-id>` with the prompt
   `<paths> Rework: read rework-<k>.md and address it, then update build.md for round N+1. Port: <port>.`
   (`N` is the job's last round.) A rework run gets a fresh `MAX_RESUMES`.
   If the job stopped before tests were written (no `tests.md`), resume
   `/factory <feature>` at step 3's designer (design jobs without `design.md`)
   or at step 4 instead, and add `See rework-<k>.md.` to each agent's prompt.
   If the note asks for a redesign of a design job, set `stage: "spec"` and
   spawn `designer` with `<paths> Redesign: read rework-<k>.md and rewrite
   design.md.`, then `test-writer` with `<paths> Update the tests to the new
   design.md. See rework-<k>.md.` (stage `tests`), then the builder as above.
5. Continue from **Build check**, exactly like a new job. If the job already
   has a PR, **Open PR** becomes: push the branch (the PR updates itself), then
   set `stage: "pr-open"` again.

## /factory allow <job-id> <path> [<path>...]

A human is unlocking protected paths for this job. Append each path as a
`- <path>` line to `factory/jobs/<job-id>/allow.md` (create it with a
`# Allowed by human` heading). Then, if the job is in `needs-human`, run
`/factory rework <job-id> "Allowed paths: <paths>. Continue the build."`.

## /factory close <job-id>

The job must be in `pr-open`. Check the PR is merged:
`gh pr view <pr-url> --json state,mergedAt -q .state` prints `MERGED`. If not,
tell the user and stop. Otherwise, from the main checkout:

```bash
git worktree remove <worktree>
git branch -d factory/<job-id>
git push origin --delete factory/<job-id> 2>/dev/null || true
```

Set `stage: "merged"`. If removing the worktree fails, the job is still merged:
tell the user what `git worktree remove` printed.

## /factory status

First line: the first line of `factory/coverage.md` if it exists, else
`No coverage yet: run /factory verify after a milestone's jobs are merged.`
Then every job in `factory/jobs/` as one line each:
`<job-id>  <stage>  round <N>  <reviews>  <pr or ->  <duration>`, newest first,
then the backlog: how many items are open, how many are eligible now, and
which are blocked on which jobs. Remind the user of the commands for any
`needs-human` or `pr-open` job.

### Timing

Set `started` when you create the job. Whenever you change `stage`, add the
seconds since the previous stage change to `stages[<previous stage>]`. Set
`finished` when the job reaches `pr-open`, `needs-human` or `merged`.

## Reporting

Keep the user posted with one short line per transition, for example
`003-rate-limiting: round 2, security CHANGES, ux/ui/code PASS → resuming builder`.
When the job ends, say whether a PR is open or a human is needed, and why.
