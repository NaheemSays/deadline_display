"""Print the text of the GitHub release for the version in the repository now: its entry in CHANGELOG.md.

.github/workflows/release.yml runs this when a new version reaches main. It stops with an error, so that
nothing is released, unless config.yaml, board.py and the first entry of the changelog give the same version.

Run:  python3 tools/release_notes.py             the text
      python3 tools/release_notes.py --version   only the version number
RELEASE_APP names another copy of the deadline_board folder, for the tests.
"""
import os
import re
import sys

BOARD = os.environ.get("RELEASE_APP") or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "deadline_board")
UPDATING = """## Updating

In Home Assistant, open Deadline board and press **Update**. Do not uninstall the app: that deletes the deadline list."""


def read(name):
    with open(os.path.join(BOARD, name), encoding="utf-8") as f:
        return f.read()


def first(pattern, text, where):
    found = re.search(pattern, text, re.M)
    if not found:
        sys.exit("no version found in " + where)
    return found.group(1)


changes = read("CHANGELOG.md")
version = first(r'^version: "([0-9]+\.[0-9]+\.[0-9]+)"$', read("config.yaml"), "config.yaml")
for where, other in (("board.py", first(r'^VERSION = "([^"]*)"', read("app/board.py"), "board.py")),
                     ("the first entry of CHANGELOG.md", first(r"^## (\S+)", changes, "CHANGELOG.md"))):
    if other != version:
        sys.exit("config.yaml says %s but %s says %s" % (version, where, other))
entry = re.split(r"(?m)^## .*\n", changes)[1].strip()
if not entry:
    sys.exit("the entry for %s in CHANGELOG.md is empty" % version)
print(version if "--version" in sys.argv[1:] else entry + "\n\n" + UPDATING)
