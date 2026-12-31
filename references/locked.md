# A locked session

A request that came through the door (`door.md`) runs in a locked session. It reads and prepares; it changes nothing outside its job folder. Nobody is watching, and nobody can unlock it: the user's yes opens a new, ordinary session. The lock is enforced by Claude Code and the system (`scripts/locked.py`), so what it refuses stays refused: do not look for a way around, do what this page says instead.

## How far each kind goes

| Kind | Ends with | Status |
|---|---|---|
| `feature` | the plan, and the mockup when the screen changes | `plan` |
| `bug` | the report: what is wrong, the cause, the fix, before anything is built | `plan` |
| `upkeep` | the plan | `plan` |
| `design` | the finished document or mockup | `plan` |
| `question` | the finished answer; one asked in a chat may be posted there as it is, once you have ended | `plan` |
| `review` | the finished review with its verdict and comments, which the session itself never posts | `post-review` |

At that status set `waiting_on=you` and the `wait` drive.md or review-jobs.md gives, print the job's state, and **end the session**. Do not show a question or start the next step: the user answers on the job's page, or with `/foundry:status <code>`, and that takes it from there. A review differs when `reviews.py posting` says **on**: set `waiting_on=null` and `wait="Being posted"` instead, and it is posted once you have ended.

## A request from the door

Your system prompt says so when it is one. The job is made already, and you start with `/foundry:status <code>` at `intake`: `request.md` and `pictures/` are written, and the backlog line is linked. Skip those steps, take `kind` as given (correct it with `board.py set` when the words clearly mean another), give the job a better `name` when the first words are not one, and go on from there: a review with review-jobs.md § intake from step 1 (its `run_code` stays false), anything else with **spec**.

- **You may read** this job's folder, the repos `repos.py list` shows, their folders under `~/.claude/foundry/repos/`, and the lessons in the folder your system prompt names. The system refuses everything else: other repos, other jobs, the backlog. There is nothing to find a way around: say in `Unknowns:` what you would have needed.
- **On GitHub** only those repos: name one in every `gh` command (`--repo owner/name`, or its address). A search takes plain words. No `closingIssuesReferences` or project fields: they show other repos; the linked issues are in the description. A partner pull request in another repo cannot be read; say so.
- When the job has no repo, choose from `repos.py list` alone. When none fits, set `waiting_on=you` and say so in `wait`, without guessing at repos that may exist.
- What you write may be told in a chat: the brief's `summary`, a question's `## Answer`, `## In the thread` and product questions. So nothing about the person who runs foundry, no paths of this machine, no keys.

## A later round of a review

`/foundry:status <code>` in a locked session, for a job at `posted`, is a new round of a review that was posted, for one of three reasons. Do only that job, and look first which one it is.

- **A new head:** the author pushed. Follow review-jobs.md § posted for a new head, with two changes: move the worktree by removing it and adding it again at the new head (`worktree remove --force`, then `worktree add --detach`), and read `said-later.md` without asking about it. It ends at `post-review` like the first round.
- **The same head, and product questions were decided** (`product.json` has a `decision` without `in_review`, and no question without a `decision`): review-jobs.md § posted for that case. Leave the worktree as it is, run no reviewers, and go straight to approve. It ends at `post-review` too. Never write `product.json`.
- **The same head, and `round-<N+1>/replies.md` is there:** the author answered the points and pushed nothing. review-jobs.md § posted for that case, in the same way: no reviewers, straight to approve.

## What is different

- **Ask nothing.** There is no AskUserQuestion. Take the kind and the name that fit best, and write in `spec.md` under `Unknowns:` what the user should settle. When only the user can fix what is missing (a sign-in, a config), and there is no job yet, `backlog.py release <ref>` and end with the reason; with a job, set `waiting_on=you` and `wait` to the reason.
- **Never run a project's code:** no install, build, test, server or script of a repo. A review job always has `run_code=false`. A bug is explained by reading; say in the report what was not tried.
- **No branch, commit or push**, and no worktree but the detached one of a review job.
- **No web pages and no browser.** Web search works. A mockup is written, not opened: say so in `design.md`.
- **Write files with the Write tool**, only in the job folder, never a name that starts with a dot or `CLAUDE`. The request's pictures are read where they are.
- **Skills** of `config.skills` that ask questions, run code or need a browser are skipped.

## Commands

Most commands run in a sandbox: they read the repos and the job folders, and reach no network. These few are carried out for you outside it. Write each by itself, with full paths and no pipe, redirect or variable (joining them with `&&` is fine; `board.py new --text` takes its quoted heredoc):

- `board.py new`, `set` (this job only; `repo`, `repo_path` and `remote` once, when it has none) and `find`; `backlog.py take --ref`, `link`, `release`, `close` (this request only) and `list`; `repos.py list`; `parts.py check`; `reviews.py posting`
- `gh pr view | diff | checks | list`, `gh issue view | list`, `gh repo view`, `gh auth status`, `gh api repos/…` to read; use `--jq` instead of a pipe. A `--jq` program cannot read `env`. The account a repo's config names is used by itself.
- `git -C <repo_path> fetch origin <names>`; `git -C <repo_path> worktree add --detach <worktree> <commit>` and `worktree remove --force <worktree>` for this review job
- `mkdir -p` in the job folder

Files that usually hold secrets (`.env*`, `.npmrc`, keys) cannot be read. Work without them, and name the setting instead of its value.
