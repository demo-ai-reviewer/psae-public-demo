def run():
  bundle = build.params_id.create_batch_id.bundle_id
  build._log('', f'{bundle.is_base} {bundle.name} Request review')
  if bundle.is_base:
    build._log('', 'Bundle is a base, skipping')
    return

  # The PR whose head is the commit of this build. A bundle can also hold an
  # older PR of the same branch that runbot still thinks open: never that one.
  build_commits = build.params_id.commit_link_ids.commit_id
  prs = bundle.branch_ids.filtered(lambda b: b.is_pr and b.alive and b.head in build_commits)
  prs = prs.sorted(lambda b: int(b.name), reverse=True)
  if not prs:
    build._log('', 'No open pull request, skipping')
    return

  # Runs only when every required build of the batch is green (trigger
  # "starts after"). Requests the review team(s), never merges.
  # GitHub API budget: ONE read and at most ONE write.
  pr = prs[0]
  commit = pr.head
  owner, name = pr.remote_id.owner, pr.remote_id.repo_name
  token = self.env['ir.config_parameter'].sudo().get_param('psae.github_token')
  headers = {'Authorization': 'Bearer %s' % token, 'Accept': 'application/vnd.github+json'}
  query = '''
  query($owner: String!, $name: String!, $number: Int!) {
    repository(owner: $owner, name: $name) {
      pullRequest(number: $number) {
        state isDraft headRefOid
        files(first: 100) { totalCount nodes { path } }
        reviewRequests(first: 50) { nodes { requestedReviewer { ... on Team { slug } } } }
      }
    }
  }'''
  response = requests.post('https://api.github.com/graphql', headers=headers, timeout=30,
    json={'query': query, 'variables': {'owner': owner, 'name': name, 'number': int(pr.name)}})
  response.raise_for_status()
  pull = response.json()['data']['repository']['pullRequest']
  link = '[%s](%s)' % (pr.dname, pr.branch_url)

  if pull['state'] != 'OPEN' or pull['isDraft']:
    build._log('', '%s is closed or draft, nobody requested' % link, log_type='markdown')
    return
  if pull['headRefOid'] != commit.name:
    build._log('', '%s moved past `%s`, the newer batch decides' % (link, commit.name[:7]), log_type='markdown')
    return

  paths = [f['path'] for f in pull['files']['nodes']]
  js = [p for p in paths if re.search(r'\.[mc]?js$', p)]
  teams = []
  if js:
    teams.append('psae-js-reviewer')
  if not paths or len(js) < pull['files']['totalCount']:
    teams.append('psae-reviewer')
  requested = [r['requestedReviewer'].get('slug') for r in pull['reviewRequests']['nodes'] if r['requestedReviewer']]
  missing = [t for t in teams if t not in requested]
  if not missing:
    build._log('', '%s: every check green, %s already requested' % (link, ', '.join(teams)), log_type='markdown')
    return

  response = requests.post('https://api.github.com/repos/%s/%s/pulls/%s/requested_reviewers' % (owner, name, pr.name),
    headers=headers, timeout=30, json={'team_reviewers': missing})
  response.raise_for_status()
  # GitHub ignores team requests it cannot honour (private repo on a Free
  # plan, team without access): check what it really did.
  got = [t['slug'] for t in response.json().get('requested_teams', [])]
  lost = [t for t in missing if t not in got]
  if lost:
    build._log('', '%s: GitHub did not request %s' % (link, ', '.join(lost)), level='ERROR', log_type='markdown')
    build['local_result'] = build._get_worst_result([build.local_result, 'ko'])
    return
  build._log('', '%s: every check green, requested **%s**' % (link, ', '.join(missing)), log_type='markdown')
  build['local_result'] = build._get_worst_result([build.local_result, 'ok'])
