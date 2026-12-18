# Runbot config

This directory holds everything needed to run the PSAE checks on runbot (psxrunbot): the
build config runbot reads from this repository, the Python code of the runbot steps, the
Dockerfile of the image they run in, and the review rules. It replaces the GitHub Actions
pre-review (`.github/workflows/pre-review.yml`, removed): runbot triggers start the checks.

On each push to a pull request:

| Check | GitHub status | What it does |
|---|---|---|
| CI lint | `ci/local` | Every Python file compiles, every XML file parses. A local stand-in: on psxrunbot, `ci/psxrunbot` already does this, skip it there. |
| Pre-review | `psae/pre-review` | Claude checks the pull request against `SKILL.md` and posts **one** GitHub review (edited in place on later pushes), with inline comments and suggested changes. |
| Request review | none (hidden) | Starts only when every other check of the batch is green. Requests `psae-reviewer`, and `psae-js-reviewer` when JavaScript changed. Never merges. |

## Files

| File | Goes into psxrunbot as | What it is |
|---|---|---|
| `steps/pre_review.py` | *Python code* of the `psae_pre_review` step | Finds the pull request of the build, reads it from GitHub (one GraphQL call), reuses the verdict if this commit was already reviewed, otherwise computes the diff (merge base with the target branch) and returns the command that runs Claude in the `psae_ai` image. |
| `steps/pre_review_result.py` | *Python result code* of the same step | After the container: reads Claude's answer, checks the pull request and commit descriptions itself, posts or edits the review, logs the findings and sets the build result. |
| `steps/request_review.py` | *Python code* of the `psae_request_review` step | Runs in the builder, no container: one GitHub read, then requests the missing review team(s) and checks GitHub really added them. |
| `psae_ai.Dockerfile` | *Dockerfile* `psae_ai`, one raw layer | Node 22, git, Claude Code. `SKILL.md` and `ci_lint.py` are baked in as base64, like the pre-commit config in the psxrunbot pre-commit image. No scripts. |
| `SKILL.md` | baked into the image (`/opt/psae/SKILL.md`) | The review rules: target version, XML guidelines, final newlines, pull request and commit descriptions, manifest version bump, which team to request. |
| `ci_lint.py` | baked into the image (`/opt/psae/ci-lint.py`) | The `ci/local` lint. |
| `ci_lint.json` | read from this repository by the `ci/local` config | Runbot dynamic config: one `command` step that runs the lint. A line logged as `ERROR` fails the build; `psae ci-lint done` must be in the log, so a crash halfway fails too. |

The steps follow the psxrunbot shape: a `def run():` that runbot calls, a first log line
`<is_base> <bundle> <step>`, base bundles skipped, `self._check_limits(build)`, results set
with `build._get_worst_result`. The GitHub calls run in the builder (runbot gives step code a
`requests` session); only Claude runs in the container. Runbot writes the prompt, the JSON
schema and the pull request data into the build folder before the container starts
(`Command(files=...)`), and mounts its own clone of the repository read-only, so Claude
runs plain `git diff`, `git show` and `git log` without a clone or a GitHub token.

## Setting it up on psxrunbot

Done in the runbot backend. Python steps can only be saved by a user in the
*Build config administrator* group.

### 1. System parameters

*Settings > Technical > System Parameters*:

| Key | Value |
|---|---|
| `psae.github_token` | Token of the account that posts the reviews and requests the teams. Needs access to every repository the triggers run on (pull requests: read and write). |
| `psae.claude_token` | Claude Code OAuth token, given only to the Claude container. |
| `psae.claude_model` | Optional. Claude model, `sonnet` by default. |

### 2. Dockerfile

*Runbot > Docker > Dockerfiles*: create `psae_ai`, one *raw* layer with the content of
`psae_ai.Dockerfile`, *To Build* checked. Wait for the builder to build it (*Docker build
results*).

The `useradd` line uses uid **10000**. It must be the uid of the builder's user: the
container writes Claude's answer into the build folder and the step reads it back. Change
it if psxrunbot's builder runs with another uid.

### 3. Build config steps

*Runbot > Configs > Build Config Steps*:

| Step | Job type | Python code | Python result code | Dockerfile | Test enable |
|---|---|---|---|---|---|
| `psae_pre_review` | Python | `steps/pre_review.py` | `steps/pre_review_result.py` | `psae_ai` | off |
| `psae_request_review` | Python | `steps/request_review.py` | empty | none needed | off |

*Test enable* must be off: with it on, runbot reads an Odoo test log that these steps do
not produce. The default commit and file limits (50 commits, 450 files) apply to the
pre-review through `_check_limits`.

### 4. Build configs

*Runbot > Configs > Build Configs*: `psae_pre_review` and `psae_request_review`, one step
each (the step of the same name).

### 5. Triggers

*Runbot > Triggers*, both in the PS project, on the customer repositories (*Triggers*
field), no *Dependencies*:

| Field | PSAE pre-review | PSAE request review |
|---|---|---|
| Config | `psae_pre_review` | `psae_request_review` |
| CI context | `psae/pre-review` | empty (it posts no status) |
| On dev / on base / on staging | yes / no / no | yes / no / no |
| Network enabled | yes (Claude API, Odoo guidelines page) | yes |
| Use extra slot | yes | yes |
| Batch dependent | yes | yes |
| Hide | no | yes |
| Starts after | — | PSAE pre-review and every other required trigger of the project (check the names on psxrunbot: e.g. the CI, pre-commit and security ones) |
| Starts after failure / pending | — | no / no |

*Batch dependent* matters: the steps decide whether to review again from the builds of
the same batch, and a rebuild (*Rebuild* button) forces a new review instead of reusing
the verdict already posted.

### 6. Review teams

`psae-reviewer` and `psae-js-reviewer` must exist in the GitHub organization of the
repository and have access to it. GitHub silently ignores a team it cannot request; the
request step checks what GitHub really did and fails the build if a team was dropped.

### 7. `ci/local` (local runbot only)

Only where no `ci/psxrunbot` runs: a config `PSAE CI local` with *Dynamic Config File
Path* `psae-public-demo:tests/runbot/ci_lint.json` and one step of job type *Dynamic*
(Dockerfile `psae_ai`), and a trigger on this repository only, *CI context* `ci/local`.
The trigger must check out this repository alone: `{{exports}}` in `ci_lint.json` lists
every checked-out repository, so with `odoo` or `enterprise` added it becomes a path that
does not exist. Then write the path out instead of `{{exports}}`.

### 8. Make the checks required (optional)

In GitHub branch protection, add `psae/pre-review` (and the CI contexts) as required status
checks once they have run at least once.

## Check it works

Push a branch and open a pull request. Within a few minutes the bundle shows the builds,
the pre-review build log shows `Reviewing <base>..<head>`, `Claude: <n> turn(s), <cost>
USD`, then `Passed` or `Failed` with the findings, and the pull request gets the review and
the `psae/pre-review` status. Each case was tested on this repository (pull requests
#28 to #35):

| Case | Expected |
|---|---|
| Everything right | pre-review passes, `psae-reviewer` requested |
| Python syntax error | CI red, pre-review passes, nobody requested |
| XML guideline violations | pre-review fails, inline comments with suggested changes |
| Missing final newline | pre-review fails, one inline comment |
| Empty pull request description | pre-review fails |
| Commit subject not `[TAG][TASK_ID] module: summary`, no commit body | pre-review fails |
| Existing module changed without a manifest version bump | pre-review fails |
| Python and JavaScript | pre-review passes, `psae-reviewer` and `psae-js-reviewer` requested |

Runbot holds GitHub statuses for about two minutes after a build ends before sending them.

## Changing it

- **Review rules**: edit `SKILL.md`, then replace the base64 in its line of
  `psae_ai.Dockerfile` with the output of `base64 -w0 tests/runbot/SKILL.md`, and paste the
  new Dockerfile into the `psae_ai` record. Runbot rebuilds the image. Same for
  `ci_lint.py`.
- **Step code**: edit the file here, then paste it into the step's field.
- Keep this directory and the records on psxrunbot in step: the files here are the
  reference, runbot only knows what was pasted.

## Cost and limits

- GitHub: the pre-review makes one read, then one write (edit or post the review); a second
  write only when an edited review gets new inline comments. A commit already reviewed
  (runbot often builds the same commit for the branch and the pull request) makes no write
  and no Claude run. The request step makes one read and at most one write.
- Claude: about 0.04 USD per review with `sonnet`, at most 40 turns.
- If the image build fails once (for example a containerd error), runbot marks the
  Dockerfile *In error* and stops building it: untick it to build again.
