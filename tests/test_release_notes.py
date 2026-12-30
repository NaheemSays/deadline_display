"""Tests for tools/release_notes.py, which gives an automatic GitHub release its version and its text.

Run:  python3 tests/test_release_notes.py
"""
import os
import shutil
import subprocess
import sys

import kit

WORK = kit.work("test-release-notes")
checks = kit.Checks()
ok = checks.ok
HERE = os.path.join(kit.ROOT, "deadline_board")


def run(board, *args):
    r = subprocess.run([sys.executable, os.path.join(kit.ROOT, "tools", "release_notes.py")] + list(args),
                       env=dict(os.environ, RELEASE_APP=board), capture_output=True, text=True)
    return r.returncode, r.stdout, r.stderr


def altered(name, file, old, new):
    """A copy of the app with one thing changed in one file."""
    board = os.path.join(WORK, name)
    shutil.copytree(HERE, board, ignore=shutil.ignore_patterns("__pycache__", "*.ttf"))
    path = os.path.join(board, file)
    text = open(path, encoding="utf-8").read()
    assert old in text, (file, old)
    open(path, "w", encoding="utf-8").write(text.replace(old, new, 1))
    return board


now = 'version: "%s"' % subprocess.run([sys.executable, os.path.join(kit.ROOT, "tools", "release_notes.py"), "--version"],
                                       capture_output=True, text=True).stdout.strip()
ok("the version is the one Home Assistant reads", now in open(HERE + "/config.yaml", encoding="utf-8").read().splitlines(), now)
number = now.split('"')[1]
code, text, _ = run(HERE)
changes = open(HERE + "/CHANGELOG.md", encoding="utf-8").read().split("\n## ")
ok("the text is this version's whole entry in the list of changes, and no other version's", code == 0
   and text.startswith(changes[1].split("\n", 1)[1].strip()) and changes[2].split("\n", 1)[1].strip()[:80] not in text, text[:200])
ok("it says to update, and not to uninstall", "press **Update**" in text and "Do not uninstall the app: that deletes the deadline list." in text)
for name, file, old, new in (("config", "config.yaml", now, 'version: "99.0.0"'),
                             ("app", "app/board.py", 'VERSION = "%s"' % number, 'VERSION = "99.0.0"'),
                             ("changes", "CHANGELOG.md", "## %s (" % number, "## 99.0.0 (")):
    code, text, error = run(altered(name, file, old, new))
    ok("nothing is released when the version in %s is not the same as the others" % file, code == 1 and not text and "99.0.0" in error,
       (code, text, error))
code, text, error = run(altered("empty", "CHANGELOG.md", "## %s (" % number, "## %s (today)\n\n## 0.0.1 (" % number))
ok("nothing is released when the version has nothing written about it", code == 1 and not text and "is empty" in error, (code, text, error))
checks.finish()
