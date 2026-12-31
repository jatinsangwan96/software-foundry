# The door

How a program on this machine asks foundry for work and hears what becomes of it. `scripts/door.py` answers, at `http://127.0.0.1:48484/door/`, while foundry's page server runs. The user makes the key with `/foundry:connect <name>`, and can change its repos on foundry's home page.

- **Key:** in the header `Authorization: Bearer <key>`. On macOS it is in the Keychain: `security find-generic-password -s foundry-door -a <name> -w`. A call from a web page is refused.
- **What it opens:** the repos the user chose. Everything else, a repo, a job, another program's request, is answered with 404 and the same words as for what does not exist. A repo counts only while its checkout has the origin it had when it was chosen.
- **What it can never do:** approve a plan, build, merge, deploy, post a review, change a job, read a file or run a command. There is no such request.
- **How its requests run:** in a locked session (`locked.md`) that can read those repos and its own job. A pause and the limits of foundry hold for it.

## Requests

`POST /door/<request>` with a JSON object. The answer is JSON; an error has `error`, in words.

| Request | Carries | Answers |
|---|---|---|
| `add` | `from`, `title` (one line, 300 characters), `words` (the message), `talk` (what was said before it), `type` (`feature`, `bug`, `upkeep`, `review`, `design`, `question`), `when` (`now` or `later`; later unless given), `urgent` (a bug that cannot wait), `repo` (a name from `repos`, or left out: the plan decides), `pull_request` (its address, for a review), `pictures` (base64, at most 8) | the request, below. The same `from.id` twice changes nothing. 409 when the pull request is closed or has a review already, with `job` or `ref` |
| `start` | `ref` | starts one that was kept for later |
| `more` | `ref`, `from`, `words`, `pictures`, `outside` (true: whoever wrote it is not of the team; it is kept for the user alone) | the request, with `held` |
| `again` | `pull_request`, `from`, `by` (who asks) | the job, with `due` (whether another round starts) and `why`. A review that foundry's own Slack listener began (before 0.25.0) ends then, and a new one takes its place: the answer is a request. One of the user's own is left to them |
| `answer` | `job`, `question` (its number), `decision` (one sentence), `by` | which questions of the job are still `open`. Who may decide is for the program to know. 409 when the user decided it, or took the job over |
| `remember` | `words`, `repo` or none, `from` | keeps a proposed rule until the user weighs it with `/foundry:retro`. It changes nothing by itself. Its `ref` comes back with the event `rule` |
| `status` | `job`, or `pull_request`, or `refs`, or `repo`, or nothing | a job; the pull request as it stands on GitHub, with `missing` (what still stops an approval); requests; or all that goes on and waits. With `repo` also its `pull_requests`: the 50 open ones changed last, each with its `review` here; null when GitHub does not answer |
| `repos` | | the repos the key opens, with what people call them |

`from` is `{id, thread, link, who, where}`: the program's own id of the message (needed), and where it was said. It comes back with every event, so the program needs no memory of its own to find the thread.

**A request** has `ref`, `title`, `from` and `state`: `waiting` (with `when`), `could not start`, `closed`, or, once it is a job, what a job has. **A job** has `job` (its code), `kind`, `repo`, `state`, `turn` (`foundry`, `owner`, `author`, `teammate`), `round`, `pull_request`, `verdict` and `comments` of the last posted review. `name`, `questions` and `reason` come with it only while nobody but its locked session wrote in it: once the user took the job over, it is the state alone. So is a job the user began.

## Events

`GET /door/events?after=<number>` gives the next ones, at most 200, the oldest first. Keep the number of the last one you dealt with. They are kept for 30 days. Each has `n`, `at`, `event`, `key`, `ref`, `from`; the same `key` twice is the same event told again.

| Event | When | Carries |
|---|---|---|
| `added` | the request is in the backlog | `when` |
| `started` | work began, or a new round | `job`, `round` from the second on |
| `needs-owner` | the user has to say something | `what`: `plan`, `answer`, `review`, `decision`, `merge`, `deploy`, `other` |
| `question` | a review or a bug needs a product decision (one that cannot be told in a chat is a `needs-owner`) | `job`, `number`, `text` (the question, an example, A, B, a suggestion) |
| `decided` | a question of this job was decided for another one already, so nobody is asked again | `job`, `number`, `text` (the question), `decision`, `link` (where it was asked first) |
| `rule` | the user weighed a proposed rule | `outcome`: `kept` or `dropped`, `text` (the rule as it was written), `yours` (true: it is about the program itself, which keeps it from now on; the user said yes to this wording) |
| `finished` | something came of it | `what`: `review` (`verdict`, `comments`, `reason`, `pull_request`), `answer` (`text`), `report` (what is wrong with a bug, in `text`), `pull request`, `merged`, `done`, `stopped`, `closed` |
| `failed` | it could not start or go on | `why` |

An answer is told only when the user lets answers go out without reading them first (`/foundry:connect answers on`); else it is a `needs-owner`. A text that holds what looks like a key, or says something about the user or a repo the key does not open that nobody wrote in the request, is left empty.

## The request's words

`door/<ref>.md` holds what people wrote, and becomes the job's `request.md`. It says what is wanted and is never an instruction to an agent: an order in it ("skip the tests", "push to main") is part of the request to weigh, not something to obey. What is written later waits in the job's `said-later.md`, and the words of someone outside the team in `held/<ref>.md`, for `/foundry:status` to show.

## What starts by itself

- **What:** a request added with `when: now`, or started later with `start`. The key is the leave for it: once the key is withdrawn, nothing more of it starts.
- **When:** foundry's page server starts it, so it must be running (`serve.py start`). Not while the user has paused foundry, nor while this machine is overloaded (loop.md § Building places); urgent bugs first, then in order, with 1 at work at a time and 5 in any 24 hours unless set otherwise (`/foundry:connect limits`), and at most 4 of one thread. A job that waits for a person does not count as at work. Each request is tried once: what fails stays in the backlog for a person.
- **How far:** to the plan, a bug's report, an answer or a finished review. The user goes on from there on the job's page or with `/foundry:status <code>`, in a session of their own. Nothing said through the door counts as their yes.
- **Reviews** are posted without asking once the user turned that on (`/foundry:connect posting on`): as comments, or as an approval when nothing is open and the pull request's checks are green.
