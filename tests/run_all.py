"""Run every test suite, one after another, and say how each went.

Run:  python3 tests/run_all.py            everything (about twelve minutes; most of it is stopwatch work on TV pages)
      python3 tests/run_all.py quick      leave out the two long stopwatch suites (about two minutes)
      python3 tests/run_all.py 1_10 1_8   only the suites whose names contain one of these

The suites are run one at a time on purpose: several of them time what a browser shows to within a
second, and two at once on a small machine would throw those timings off.
"""
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
# name, what it covers. Newest first, so that a fault in the latest work shows soonest.
SUITES = [("test_1_10_2_restore.py", "1.10.2: a completed deadline goes back to the list, and a backup still restores"),
          ("test_1_10_1_release.py", "1.10.1: the display software's new number, an update from 1.10.0"),
          ("test_release_notes.py", "the version and the text of an automatic GitHub release"),
          ("test_1_10_extend.py", "1.10: buttons that fill in the date of an extension"),
          ("smoke.py", "a brand-new installation, every page, a view-only user"),
          ("test_1_8_bands.py", "1.8: the four bands, their tabs and the next working day"),
          ("test_1_7_page.py", "1.7: fixed header, sorting and filtering, several deadlines at once"),
          ("test_1_6_colours.py", "1.6: mixed colours, the colour chart"),
          ("test_1_5_app.py", "1.5: types kept by the installation, screens of other sizes, Terminus"),
          ("test_1_5_live.py", "1.5: screens, pages, TRMNL, backup and restore, with the app running"),
          ("test_1_4_types.py", "1.4: tag colours, new types, an update from 1.3"),
          ("test_1_3_app.py", "1.3: check intervals, the display's buttons and reports, an update from 1.2"),
          ("test_1_9_tv_timings.py", "1.9: how long a TV shows its first page and the others"),
          ("test_1_9_tv_timings_slow.py", "1.9: a TV left on through an update; a list that grows on screen")]
LONG = ("test_1_9_tv_timings.py", "test_1_9_tv_timings_slow.py")

wanted = sys.argv[1:]
quick = "quick" in wanted
wanted = [w for w in wanted if w != "quick"]
logs = os.path.join(HERE, ".work", "logs")
os.makedirs(logs, exist_ok=True)
failed = []
for name, covers in SUITES:
    if (quick and name in LONG) or (wanted and not any(w in name for w in wanted)):
        continue
    began = time.time()
    log = os.path.join(logs, name[:-3] + ".log")
    with open(log, "w") as out:
        code = subprocess.call([sys.executable, os.path.join(HERE, name)], stdout=out, stderr=subprocess.STDOUT,
                               stdin=subprocess.DEVNULL, cwd=os.path.dirname(HERE))
    lines = open(log, errors="replace").read().splitlines()
    result = next((line for line in reversed(lines) if "passed, " in line or line.startswith("SMOKE:")), "no result line")
    print("%-4s %-30s %4ds  %s" % ("ok" if code == 0 else "FAIL", name, time.time() - began, result[:150]), flush=True)
    if code:
        failed.append(name)
        for line in lines:
            if line.lstrip().startswith("FAIL") or "Traceback" in line or "PROBLEMS" in line:
                print("       " + line.strip()[:300])
        print("       the whole log: " + os.path.relpath(log, os.path.dirname(HERE)))
print("\n" + ("Every suite passed." if not failed else "FAILED: " + ", ".join(failed)))
sys.exit(1 if failed else 0)
