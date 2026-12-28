"""Keep the app as it is now as an earlier version for the tests: tests/old_versions/deadline_board-X.Y.Z.zip.

Run this once a version has been released, before work starts on the next one, so that the next version's
tests can check an update from it:   python3 tools/keep_version.py

The zip holds the deadline_board folder without the two font files, which do not change (tests/kit.py copies
them back in when it unpacks a version). It refuses to replace a version that is already kept.
"""
import os
import re
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BOARD = os.path.join(ROOT, "deadline_board")
version = re.search(r'^version:\s*"?([0-9][0-9.]*)"?\s*$', open(os.path.join(BOARD, "config.yaml"), encoding="utf-8").read(), re.M).group(1)
path = os.path.join(ROOT, "tests", "old_versions", "deadline_board-%s.zip" % version)
if os.path.exists(path):
    sys.exit("%s is already kept: %s" % (version, os.path.relpath(path, ROOT)))
count = 0
with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
    for folder, dirs, files in os.walk(BOARD):
        dirs[:] = sorted(d for d in dirs if d != "__pycache__")
        for name in sorted(files):
            if name.endswith((".ttf", ".pyc")):
                continue
            full = os.path.join(folder, name)
            info = zipfile.ZipInfo(os.path.relpath(full, ROOT).replace(os.sep, "/"), date_time=(2026, 12, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            with open(full, "rb") as f:
                z.writestr(info, f.read())
            count += 1
print("kept %s: %d files, %d bytes, in %s" % (version, count, os.path.getsize(path), os.path.relpath(path, ROOT)))
