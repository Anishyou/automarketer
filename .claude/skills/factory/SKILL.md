---
name: factory
description: Run the software factory. Use when the user types /factory <feature>, /factory next, /factory approve <job-id>, /factory rework <job-id> <note>, /factory allow <job-id> <path>, /factory close <job-id>, or /factory status. The session that runs it becomes the orchestrator of the spec → tests → build → review → approve → PR loop.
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
feature → spec-writer → test-writer → builder → [security, ux, ui, code] → WAIT FOR ALL
                                         ▲                                      │
                                         └──── any CHANGES: resume builder ◄────┤
                                                                                ▼ all PASS
                                   open PR ◄─ APPROVE ─ approver ─ ESCALATE → needs-human
                                      │
                       human merges on GitHub → /factory close → merged
```

| Step    | Agent (`subagent_type`) | Writes                                                  |
| ------- | ----------------------- | ------------------------------------------------------- |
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

`MAX_RESUMES = 2`: after round 1 the builder can be resumed at most twice, so a
run has at most 3 review rounds. To change the factory, edit this file and the
agent files in `.claude/agents/`.

### Design jobs

A feature line that starts with `[design]` is a design job: the deliverable is a
UI/UX specification (`design.md`) plus a runnable prototype on mock data, and
it is **always approved by a human looking at it in the browser**, never by the
approver. Design jobs come first in a project so every later UI job builds on an
approved design. The loop differs in two places: `designer` runs after
`spec-writer`, and **Approve** is replaced by **Design sign-off**.

Every agent reads `CLAUDE.md` (or `AGENTS.md`) for the repo's setup, dev server,
validation commands and conventions. Nothing repo-specific lives in these files.
`<base>` is `baseBranch` from `factory/factory.config.json` (default `main`).

## Parallel jobs

Every job runs in its own git worktree on its own branch, so several jobs can run
at once, one per Claude session. Your session orchestrates only the job it
started or was handed.

- Your session stays in the main checkout. Agents work in the job's worktree.
  The main checkout is the user's; nothing in the loop writes to it except
  `factory/jobs/` and `factory/backlog.md`.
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
<repo>/factory/backlog.md                      queue for /factory next
<repo>/factory/jobs/<job-id>/job.json          the job's state (you write it, the dashboard reads it)
<repo>/factory/jobs/<job-id>/spec.md
<repo>/factory/jobs/<job-id>/design.md        design jobs only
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
  "stage": "review", "round": 2,
  "reviews": { "security": "CHANGES", "ux": "PASS", "ui": "pending", "code": "PASS" },
  "pr": null }
```

- `session` is your session id: run `echo "$FACTORY_SESSION_ID"` once and use
  that value. The hooks use it to tell your job from other sessions' jobs.
- `stage` is one of `spec`, `tests`, `build`, `review`, `approve`, `pr-open`,
  `merged`, `needs-human`. Worktree setup counts as `spec`.
- `round` is the current review round (0 until the first round starts).
- `reviews` holds the current round only. Each value is `pending`, `PASS` or
  `CHANGES`. Earlier rounds live in their `round-<N>/` folders.
- `pr` is the pull request URL once one is open, otherwise `null`.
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
   The worktree path is `$(cd .. && pwd)/$(basename "$PWD")-factory/<job-id>`,
   run from `<repo>`. Write `job.json` with that `worktree`, your `session`,
   `stage: "spec"`, `round: 0`, all reviews `pending` and `pr: null`.
2. **Worktree.** Fetch and create the branch and its worktree from `<base>`:
   ```bash
   git fetch origin <base> 2>/dev/null || true
   git worktree add -b factory/<job-id> <worktree> <base>
   ```
   Then, in the worktree, run the setup CLAUDE.md gives for a fresh checkout
   (installing dependencies, for example). If any of it fails, stop and tell
   the user.
3. **Spec.** Spawn `spec-writer` with the prompt
   `<paths> Feature: <feature, verbatim>`.
   Wait for it to finish, then check that `spec.md` exists.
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

1. Set `stage: "review"`, `round: N` and all four reviews to `pending`. Create
   `factory/jobs/<job-id>/round-<N>/`.
2. Spawn all four reviewers **in one message**, so they run in parallel. Each
   gets the prompt `<paths> Review round N.`, plus its port for `reviewer-ux`
   and `reviewer-ui`.
3. **WAIT FOR ALL.** Each time a reviewer finishes, read the first line of its
   file (`VERDICT: PASS` or `VERDICT: CHANGES`) and write that verdict to
   `job.json` straight away, so the dashboard chips fill in as they land. The
   round is done only when all four `review-*.md` files exist in `round-<N>/`.
   Never resume the builder mid-round. If a reviewer finishes without writing
   its file, or writes a first line that isn't a verdict, stop and tell the user.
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

Design jobs skip the approver: the four reviews passed, now a human decides.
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
reads `Design approved by human in the browser`.

### Open PR

The factory never merges locally and never pushes `<base>`. A human merges on
the git host; branch protection and CI are the last gate.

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
   - Tests: <first line of tests.md>
   - Gate: <first line of gate.md>
   - Reviews (round N): security PASS · ux PASS · ui PASS · code PASS
   - Decision: <the Why section of decision.md>
   - Job folder: factory/jobs/<job-id>/ (local, not committed)

   🤖 Generated with [Claude Code](https://claude.com/claude-code) software factory
   ```
3. `gh pr create --base <base> --head factory/<job-id> --title "<spec title>" --body-file factory/jobs/<job-id>/pr.md`
   plus `--label <each label>` from `pr.labels` and `--draft` if `pr.draft` is
   true. If `gh` is missing or fails, set `stage: "needs-human"`, keep the
   branch pushed, and tell the user to open the PR by hand from
   `factory/<job-id>` with the body in `pr.md`.
4. Put the PR URL in `job.json` as `pr` and set `stage: "pr-open"`. Tell the
   user the PR is open and that `/factory close <job-id>` cleans up after they
   merge it.

### Needs human

Set `stage: "needs-human"`. The branch and its worktree stay for the human to
inspect. Tell the user which job is waiting, give the worktree path, and quote
`decision.md` (or the BLOCKED reason from `build.md`, or the hook denial).

## /factory next

Read `factory/backlog.md` and take the first `- [ ]` item. Claim it with one
Edit that replaces its exact line with `- [x] <item> → claimed`. If the Edit
fails because the line changed, another session claimed it: re-read the backlog
and try the next `- [ ]` item. If none is left, say so and stop.

Run `/factory <item>`, and once step 1 has given it a job id, replace `claimed`
on its backlog line with the job id.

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

List every job in `factory/jobs/` as one line each:
`<job-id>  <stage>  round <N>  <reviews>  <pr or ->`, newest first, and
remind the user of the commands for any `needs-human` or `pr-open` job.

## Reporting

Keep the user posted with one short line per transition, for example
`003-rate-limiting: round 2, security CHANGES, ux/ui/code PASS → resuming builder`.
When the job ends, say whether a PR is open or a human is needed, and why.
