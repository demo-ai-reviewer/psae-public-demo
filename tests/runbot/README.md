# Runbot config

This directory holds the configuration runbot loads from this repository to build its pull
requests. It replaces the GitHub Actions pre-review (`.github/workflows/pre-review.yml`, now
removed): runbot triggers start the checks, not a GitHub `pull_request` webhook to Actions.

Two kinds of checks run on each push:

| Check (GitHub status) | Defined where | What it does |
|---|---|---|
| `ci/local` | `ci_lint.json`, in this repository | Every Python file compiles, every XML file parses |
| pre-review and review request | Python steps on the runbot server | Claude reviews the pull request, then requests the PSAE review team |

The pre-review is not described here because it needs tokens (the reviewer account's GitHub
token, the Claude token), and a `command` step cannot receive environment variables. Those
steps, and their secrets, live on the runbot server only.

## Files

- `ci_lint.json` — a runbot *dynamic config*. Runbot reads it from the commit being built,
  so a pull request can change its own check. One `command` step:
  - runs `python3 /opt/psae/ci-lint.py /data/build/{{exports}}`. `ci-lint.py` ships in the
    `psae_ai` docker image, not in this repository. `{{exports}}` is replaced by the names
    of the repositories checked out in the build; runbot mounts each one at
    `/data/build/<repo name>`;
  - `check_logs: ["ERROR"]` — a line logged as `ERROR` fails the build;
  - `expected_logs: ["psae ci-lint done"]` — this line must be in the log, it proves the
    script ran to the end. A crash halfway therefore fails instead of passing silently.
- `README.md` — this file.

## Setting it up on the PS runbot

Everything below is done in the runbot backend by a runbot administrator (group
*Runbot administrator*). Names in *italics* are runbot menus and fields.

### 1. Repository and remote

1. *Runbot > Configuration > Repositories*: create (or open) the repository, e.g.
   `psae-public-demo`, in the PS project.
2. Add its remote: `https://github.com/demo-ai-reviewer/psae-public-demo`, with
   - *Fetch branches* and *Fetch PR* checked, so pull requests get built;
   - *Send status* checked, so the result shows up as a check on the pull request;
   - *Github token*: a token of the account that posts the statuses (repo scope);
   - *Webhook secret*, if you use the GitHub webhook to tell runbot about new pushes
     (otherwise runbot polls).
3. On GitHub, in the repository settings, add the runbot webhook
   (`https://<runbot host>/runbot/hook`, content type JSON, same secret, *push* and
   *pull request* events). This only tells runbot to fetch; it does not run anything on
   GitHub's side.

### 2. Docker image

`ci_lint.json` calls `/opt/psae/ci-lint.py`, so the build must run in the `psae_ai` image.
In *Runbot > Docker > Dockerfiles*, make sure a Dockerfile builds that image, then select
it either on the config step (step 3), or on the project or bundle (*Dockerfile* field).
Without it the build fails with `No such file or directory`.

### 3. Build config for `ci/local`

1. *Runbot > Configuration > Build configs*: create `PSAE CI local`.
2. Set *Dynamic Config File Path* to
   `psae-public-demo:tests/runbot/ci_lint.json`
   (`<repo>:<path>`; the prefix keeps runbot from looking for the file in other repos).
3. Add one step, *Job type* = `Dynamic` (it executes the steps of the JSON file).
   Set its *Dockerfile* to the `psae_ai` one if it is not set on the project.

### 4. Trigger for `ci/local`

*Runbot > Configuration > Triggers*: create `PSAE CI local`:

- *Project*: the PS project;
- *Triggers* (repositories): `psae-public-demo` **only**, and no *Dependencies*: see the
  caveat below;
- *Config*: `PSAE CI local`;
- *CI context*: `ci/local`.

### 5. Pre-review and review request

These are *Python code* steps written on the server, not files in this repository. Each one
needs a build config with the Python step, and a trigger with its own *CI context*
(e.g. `ci/pre-review`) on the same repository. Keep the tokens out of the step code: store
them as system parameters (*Settings > Technical > System Parameters*) and read them from
the step. Check that the trigger is active and posts its status before relying on it: since
the GitHub workflow is gone, nothing else reviews the pull requests.

### 6. Make the checks required (optional)

In the GitHub repository's branch protection for `main`, add `ci/local` (and the pre-review
context) as required status checks once they have run at least once.

### 7. Check it works

Push a branch and open a pull request. Within a few minutes:

- the bundle appears on the runbot frontend with a `PSAE CI local` build;
- the build log shows the `lint` step and `psae ci-lint done`;
- the pull request shows the `ci/local` check (and the pre-review one).

To test a failure, push an XML file that does not parse: the build must go red and the
check must fail.

## Caveat: one repository per build

`{{exports}}` lists the names of *all* repositories checked out in the build, joined by
commas. With only `psae-public-demo` in the trigger it becomes
`/data/build/psae-public-demo`. If the trigger also checks out `odoo` or `enterprise`, it
becomes `/data/build/odoo,psae-public-demo` and the lint gets a path that does not exist.
In that case, write the path out instead:
`python3 /opt/psae/ci-lint.py /data/build/psae-public-demo`.
