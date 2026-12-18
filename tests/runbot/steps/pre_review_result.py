def result():
  if not glob(build._path('psae/state.json')):
    return 'ko', 'the step stopped before the review started, see the log', []
  state = json_loads(build._read_file('psae/state.json'))
  if state['mode'] != 'review':
    return state.get('result', 'ok'), state['note'], state.get('findings', [])
  pr = state['state']

  claude = {}
  if glob(build._path('psae/claude.json')):
    claude = json_loads(build._read_file('psae/claude.json') or '{}')
  review = claude.get('structured_output')
  build._log('', 'Claude: %s turn(s), %.2f USD, %s' % (
    claude.get('num_turns'), claude.get('total_cost_usd') or 0, claude.get('subtype', 'no output')))
  if not review:
    error = build._read_file('psae/claude.err') if glob(build._path('psae/claude.err')) else ''
    if error:
      build._log('', error[-2000:], level='ERROR')
    return 'ko', 'Claude returned no structured pre-review result', []

  # Descriptions are verified here too, from the same data, so a miss by the
  # reviewer cannot let an undocumented pull request or commit through.
  findings = list(review['findings'])
  reported = '\n'.join(findings).lower()
  if not pr['description'].strip() and not re.search(r'pull request.*description|description.*pull request', reported):
    findings.append('The pull request has no description: add what it changes and why.')
  for commit in pr['commits']:
    text = [line for line in commit['body'].split('\n') if not re.match(r'^[A-Za-z][A-Za-z-]*: ', line)]
    if not commit['merge_commit'] and not ''.join(text).strip() and commit['sha'][:7] not in reported:
      findings.append('Commit `%s` has no description: add one below the subject.' % commit['sha'][:7])
  passed = review['status'] == 'pass' and not findings
  if not passed and not findings:
    findings = ['The review failed, see the runbot build.']

  # The one write: post ONE review, or edit the earlier one in place. Only when
  # an edit also has new inline comments does a second review get posted.
  token = self.env['ir.config_parameter'].sudo().get_param('psae.github_token')
  headers = {'Authorization': 'Bearer %s' % token, 'Accept': 'application/vnd.github+json'}
  reviews_url = 'https://api.github.com/repos/%s/pulls/%s/reviews' % (pr['repo'], pr['number'])
  marker = '<!-- psae-pre-review -->'
  head = pr['head'][:7]
  if passed:
    body = '%s\n✅ **PSAE pre-review passed** on `%s`' % (marker, head)
  else:
    body = '%s\n❌ **PSAE pre-review: %s issue(s)** on `%s`\n%s' % (
      marker, len(findings), head, '\n'.join('- %s' % f for f in findings))
  comments = []
  if not passed:
    for c in review['inline_comments']:
      if '%s:%s' % (c['path'], c['line']) in pr['commented']:
        continue  # this reviewer already commented that line in an earlier run
      comment = {'path': c['path'], 'line': c['line'], 'side': 'RIGHT', 'body': c['body']}
      if c.get('start_line') and c['start_line'] != c['line']:
        comment.update(start_line=c['start_line'], start_side='RIGHT')
      comments.append(comment)
  if pr['existing_review']:
    requests.put('%s/%s' % (reviews_url, pr['existing_review']), json={'body': body},
                 headers=headers, timeout=30).raise_for_status()
    body = 'New issue(s) on `%s`.' % head
  if comments or not pr['existing_review']:
    response = requests.post(reviews_url, headers=headers, timeout=30, json={
      'commit_id': pr['head'], 'event': 'COMMENT', 'body': body, 'comments': comments})
    if not response.ok:
      # A comment GitHub cannot anchor on the diff rejects the whole review:
      # post it again with the comments listed in the body.
      extra = '\n'.join('- `%s:%s`: %s' % (c['path'], c['line'], c['body'].replace('\n', ' ')) for c in comments)
      requests.post(reviews_url, headers=headers, timeout=30, json={
        'commit_id': pr['head'], 'event': 'COMMENT', 'body': '%s\n\n**Comments:**\n%s' % (body, extra),
      }).raise_for_status()

  if passed:
    return 'ok', 'pre-review passed: %s' % review['summary'], []
  return 'ko', '%s issue(s) found: %s' % (len(findings), review['summary']), findings


result, note, findings = result()
if result == 'ok':
  build._log('', '**Passed**: %s' % markdown_escape(note), log_type='markdown')
else:
  build._log('', '**Failed**: %s' % markdown_escape(note), level='ERROR', log_type='markdown')
for finding in findings:
  build._log('', '- %s' % markdown_escape(finding), level='ERROR', log_type='markdown')
return_value = {'local_result': build._get_worst_result([build.local_result, result])}
