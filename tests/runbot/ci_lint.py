"""Local stand-in for ci/psxrunbot, run by a standard dynamic `command` step.

Every Python file must compile and every XML file must parse. Problems are
printed in Odoo log format, so runbot's standard log check ("check_logs":
["ERROR"]) fails the build and copies them onto the build page. The last line
is the "expected_logs" marker that proves the check ran to the end.

Usage: python3 /opt/psae/ci-lint.py /data/build/<repo>

Baked into the psae_ai image as /opt/psae/ci-lint.py (see psae_ai.Dockerfile).
"""
import os
import sys
import time
import xml.dom.minidom

src = sys.argv[1]
errors = []
checked = 0
for root, _dirs, files in os.walk(src):
    for name in sorted(files):
        if not name.endswith(('.py', '.xml')):
            continue
        path = os.path.join(root, name)
        rel = os.path.relpath(path, src)
        checked += 1
        try:
            if name.endswith('.py'):
                with open(path) as f:
                    compile(f.read(), rel, 'exec')  # compile(), not py_compile: the sources are read-only
            else:
                xml.dom.minidom.parse(path)
        except SyntaxError as e:
            errors.append(f'{rel}:{e.lineno}: Python syntax error: {e.msg}')
        except Exception as e:
            errors.append(f'{rel}: {type(e).__name__}: {e}')

stamp = time.strftime('%Y-%m-%d %H:%M:%S') + ',000 1'
for error in errors:
    print(f'{stamp} ERROR psae.ci_lint: {error}')
print(f'psae ci-lint done: {checked} file(s) checked, {len(errors)} failed')
