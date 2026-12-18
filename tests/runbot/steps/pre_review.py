def run():
  bundle = build.params_id.create_batch_id.bundle_id
  build._log('', f'{bundle.is_base} {bundle.name} Pre-review')

  def done(mode, **values):
    # read back by pre_review_result.py once the step is over
    values['mode'] = mode
    build._write_file('psae/state.json', json.dumps(values))

  if bundle.is_base:
    build._log('', 'Bundle is a base, skipping')
    return done('skip', note='base bundle, nothing to review')

  if not self._check_limits(build):
    return done('skip', result='ko', note='too many commits or modified files')

  # The PR whose head is the commit of this build. A bundle can also hold an
  # older PR of the same branch that runbot still thinks open: never that one.
  build_commits = build.params_id.commit_link_ids.commit_id
  prs = bundle.branch_ids.filtered(lambda b: b.is_pr and b.alive and b.head in build_commits)
  prs = prs.sorted(lambda b: int(b.name), reverse=True)
  if not prs:
    build._log('', 'No open pull request, skipping')
    return done('skip', note='no open pull request')

  pr = prs[0]
  commit = pr.head
  repo = commit.repo_id
  owner, name = pr.remote_id.owner, pr.remote_id.repo_name
  params = {p.key: p.value for p in self.env['ir.config_parameter'].sudo().search([('key', '=like', 'psae.%')])}
  # a manual rebuild of the same params reviews again instead of reusing the verdict
  force = bool(self.env['runbot.build'].search_count([('params_id', '=', build.params_id.id), ('id', '<', build.id)]))
  build._log('', 'Pull request [%s](%s) at `%s`' % (pr.dname, pr.branch_url, commit.name[:7]), log_type='markdown')

  # GitHub: ONE read for everything git does not have. Code and diff come from
  # runbot's own clone of the repository, which costs no API call.
  query = '''
  query($owner: String!, $name: String!, $number: Int!) {
    viewer { login }
    repository(owner: $owner, name: $name) {
      pullRequest(number: $number) {
        title body baseRefName headRefName
        commits(first: 100) { nodes { commit { oid messageHeadline messageBody parents { totalCount } } } }
        reviews(first: 100) { nodes { databaseId body author { login }
          comments(first: 100) { nodes { path line originalLine } } } }
      }
    }
  }'''
  response = requests.post('https://api.github.com/graphql', timeout=30,
    headers={'Authorization': 'Bearer %s' % params.get('psae.github_token')},
    json={'query': query, 'variables': {'owner': owner, 'name': name, 'number': int(pr.name)}})
  response.raise_for_status()
  data = response.json()['data']
  me = data['viewer']['login']
  pull = data['repository']['pullRequest']

  marker = '<!-- psae-pre-review -->'
  mine = [r for r in pull['reviews']['nodes'] if r['author'] and r['author']['login'] == me]
  existing = False
  for review in mine:
    if review['body'].startswith(marker):
      existing = review
      break
  commits = [{'sha': n['commit']['oid'], 'subject': n['commit']['messageHeadline'], 'body': n['commit']['messageBody'] or '',
              'merge_commit': n['commit']['parents']['totalCount'] > 1} for n in pull['commits']['nodes']]
  state = {
    'repo': '%s/%s' % (owner, name), 'number': int(pr.name), 'head': commit.name,
    'existing_review': existing and existing['databaseId'],
    'commented': sorted({'%s:%s' % (c['path'], c['line'] or c['originalLine']) for r in mine for c in r['comments']['nodes']}),
    'description': pull['body'] or '', 'commits': commits,
  }

  # Same commit already reviewed (branch and PR ref, or a second batch): reuse
  # the verdict posted then. No Claude run, no write.
  if existing and not force and '`%s`' % commit.name[:7] in existing['body']:
    findings = [line[2:] for line in existing['body'].split('\n') if line.startswith('- ')]
    passed = '✅' in existing['body']
    return done('reuse', state=state, result='ok' if passed else 'ko', findings=findings,
                note='commit %s already reviewed, %s (rebuild to review again)' % (
                  commit.name[:7], 'passed' if passed else '%s issue(s)' % len(findings)))

  # What the PR changes: from the merge base with its target branch to its head.
  target = self.env['runbot.branch'].search([
    ('remote_id', '=', pr.remote_id.id), ('name', '=', pr.target_branch_name), ('is_pr', '=', False)], limit=1)
  if not target.head:
    return done('skip', result='ko', note='target branch %s unknown to runbot' % pr.target_branch_name)
  repo._fetch(commit.name)
  base = repo._git(['merge-base', target.head.name, commit.name]).strip()
  exports = build._checkout()
  source = list(exports)[0]
  volumes = dict(exports)
  volumes['repo.git'] = repo.path  # runbot's clone of the repository, read-only
  build._log('', 'Reviewing `%s..%s`' % (base[:7], commit.name[:7]), log_type='markdown')

  pr_data = {
    'url': 'https://github.com/%s/%s/pull/%s' % (owner, name, pr.name),
    'title': pull['title'], 'description': pull['body'] or '',
    'base_branch': pull['baseRefName'], 'head_branch': pull['headRefName'],
    'commits': commits,
  }
  # Appended to SKILL.md (baked into the psae_ai image) by the container command.
  prompt = '''
Pull request: %(url)s

How to apply these instructions here:
- There is no checked-out merge commit. The pull request is `git diff %(base)s %(head)s`
  (merge base with its target branch, then its head). Wherever the instructions say
  `HEAD^1` use `%(base)s`, and wherever they say `HEAD` use `%(head)s`, for example
  `git show %(base)s:<module>/__manifest__.py`.
- The files of the pull request head are in `/data/build/%(source)s`.
- The title, description, base and head branches and every commit with its full
  message are in `/data/build/psae/pr.json`. Wherever the instructions say to run
  `gh`, read that file instead: `gh` and the GitHub API are not available.

Tool use: Bash is available for exactly these commands, run one per call in plain
form, without pipes (`|`), `&&`, `;`, `cd` or redirections: `git diff`, `git log`,
`git show`. A command written any other way is denied; when one is denied, run it
again in plain form instead of stopping. Use Read, Glob and Grep for files.

Output style: each finding is one short sentence, at most about 20 words: the
location (`file:line` or commit short hash) and what to change. No explanations of
why the rule exists. Inline comment bodies follow the same rule. The summary is one
sentence.
''' % {'url': pr_data['url'], 'base': base, 'head': commit.name, 'source': source}
  schema = {
    'type': 'object', 'additionalProperties': False,
    'required': ['status', 'target_version', 'summary', 'findings', 'inline_comments', 'reviewers_requested'],
    'properties': {
      'status': {'type': 'string', 'enum': ['pass', 'fail']},
      'target_version': {'type': 'string'},
      'summary': {'type': 'string'},
      'findings': {'type': 'array', 'items': {'type': 'string'}},
      'inline_comments': {'type': 'array', 'items': {
        'type': 'object', 'additionalProperties': False, 'required': ['path', 'line', 'body'],
        'properties': {'path': {'type': 'string'}, 'line': {'type': 'integer'},
                       'start_line': {'type': 'integer'}, 'body': {'type': 'string'}}}},
      'reviewers_requested': {'type': 'array', 'items': {'type': 'string'}},
    },
  }
  done('review', state=state)

  cmd = Command([], [
    'claude', '-p', '$(sed 1,/^---$/d /opt/psae/SKILL.md; cat /data/build/psae/prompt.txt)',
    '--model', params.get('psae.claude_model') or 'sonnet',
    '--max-turns', '40',
    '--permission-mode', 'dontAsk',
    '--disallowedTools', 'Edit,Write',
    '--allowedTools', 'Read,Glob,Grep,WebFetch,Bash(git diff:*),Bash(git log:*),Bash(git show:*)',
    '--json-schema', '$(cat /data/build/psae/schema.json)',
    '--output-format', 'json',
    '>', '/data/build/psae/claude.json', '2>', '/data/build/psae/claude.err',
  ], [], files={
    'psae/prompt.txt': prompt,
    'psae/schema.json': json.dumps(schema),
    'psae/pr.json': json.dumps(pr_data, indent=2),
  })
  return dict(
    cmd=cmd,
    network_enabled=True,
    ro_volumes=volumes,
    env_variables=[
      'CLAUDE_CODE_OAUTH_TOKEN=%s' % params.get('psae.claude_token'),
      # plain `git diff`, `git show` and `git log` work on the mounted clone
      'GIT_DIR=/data/build/repo.git',
      'GIT_CONFIG_COUNT=1', 'GIT_CONFIG_KEY_0=safe.directory', 'GIT_CONFIG_VALUE_0=*',
    ],
  )
