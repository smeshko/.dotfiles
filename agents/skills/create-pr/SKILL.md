---
name: create-pr
description: Open a GitHub pull request from the current branch via the gh CLI. Use when the user asks to open/create/submit a PR, raise a pull request, or push for review. It runs without the conversation, so pass as arguments the ticket id and any context the commits don't show.
argument-hint: "<--base <base-branch>> <--draft> <ticket id and context>"
context: fork
background: false
model: sonnet
effort: low
---

# Create Pull Request

Open a GitHub pull request from the current branch.

This skill runs as a subagent: it sees the repo and its arguments, not the conversation, and it cannot ask the user. Free text in the arguments is context for the title and body. Where a step needs the user, **hand back**: stop, and return what you found plus the exact question or next action.

## Workflow

### Step 1: Gather context

```bash
bash ~/.claude/skills/create-pr/scripts/get_pr_context.sh
```

The script prints, in order:

- `BRANCH` — current branch
- `BASE` — base branch resolved from `origin/HEAD` (or `(unknown)` if not set — pass `--base` to step 3 in that case)
- `EXISTING PR` — URL of an open PR for this branch if one exists, else `(none)`
- `LINEAR ISSUE` — the issue id embedded in the branch name, else the `Linear:` field of the plan whose `Branch:` is this branch, else `(none — not a Linear-tracked branch)`. On `(none)`, a ticket id passed in the arguments stands in for it.
- `COMMITS` — commits since base, oldest first (`<sha> <subject>`)
- `FILES` — files changed vs base
- `PUSH STATUS` — `unpushed | up-to-date | ahead (N) | behind-remote (N) | diverged`

**If `PUSH STATUS` is `behind-remote` or `diverged`, hand back:** the user reconciles (pull/rebase) before the PR opens.

**If `EXISTING PR` is not `(none)`:** check `gh pr view <url> --json isDraft`. If it's a draft for this branch, this skill's job is to *finish* it — push the local commits (`git push`), compose the real title/body (Step 2), apply with `gh pr edit <number> --title ... --body ...`, then flip with `gh pr ready <number>`, skipping Step 3. If it's a non-draft PR, stop and report the URL — don't create a duplicate.

### Step 2: Compose title and body

**Title:**
- Single commit since base → use its subject line verbatim
- Multiple commits → write a concise imperative summary (`<type>(<scope>): <description>` if the project uses Conventional Commits, otherwise plain imperative)

**Body** — resolved in this order:

1. If the repo has a PR template at `.github/pull_request_template.md` (or `.github/PULL_REQUEST_TEMPLATE.md`), read it and fill it in.
2. Otherwise, use the bundled template at `~/.claude/skills/create-pr/references/pr_template.md` (Summary + Test plan are required; Screenshots / Related / Breaking changes are optional — delete unused sections).

**Linear linking:** with a `LINEAR ISSUE` id resolved, put it in the two places Linear reads a PR — the title and the body. Linear ignores ids in PR comments, and a bare id in the body links nothing.

- **Title:** end it with ` (<ID>)`, e.g. `feat(auth): add login (ABC-45)`.
- **Body:** `Closes <ID>` on its own line, in the Summary or the Related section — the closing magic word moves the issue to Done when the PR merges. Use `Part of <ID>` instead when this PR leaves the issue unfinished and more PRs will follow.

Skip both when the id is `(none)`.

### Step 3: Create the PR

```bash
bash ~/.claude/skills/create-pr/scripts/create_pr.sh "<title>" "<body>" [--base <base>] [--draft]
```

The script:
1. Pushes the branch if it has no upstream or is ahead of remote.
2. Invokes `gh pr create` with the title, body, and (optionally) base/draft flags.
3. Prints the PR URL on success.

### Step 4: Confirm the Linear link

Skip when no Linear id was resolved or Linear isn't wired (no `mcp__linear-server__*` tools).

`mcp__linear-server__get_issue <ID>` → the issue's `attachments` include the PR URL. Linear attaches within seconds of the PR opening or being edited, so one miss can be lag — check once more before acting on it. Still missing:

1. `gh pr view <number> --json title,body` lacks the id → `gh pr edit` it into the title and body per Step 2; Linear re-reads a PR on save. Check again.
2. The id is there and the attachment still isn't → Linear's GitHub integration isn't watching this repo. Report it; the `linear` skill's `add_pr_link.py <ID> <PR URL>` attaches the PR by hand.

Done when: the issue's attachments include the PR URL, or the miss is reported.

### Step 5: Report

Return the PR URL and the Linear link outcome, then name the next step. If the repo runs CI on PRs, that is watching it
(`gh pr checks <number> --watch`).

## Behaviour Constraints

- **Don't duplicate.** If a PR already exists for the branch, surface it instead of opening a new one.
- **Don't push over divergence.** Behind-remote or diverged states need user attention first.
- **Link only a resolved Linear issue.** With no id resolved, impose no work-item linking, no required branch pattern, and no required verifications. Pre-commit hooks and CI handle quality gates.
- **Body is optional.** Pass an empty string `""` to omit; `gh pr create` opens with an empty body in that case.
