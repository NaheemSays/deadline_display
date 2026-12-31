"""Plant one fault at a time in a copy of the app and check that the tests notice it.

A test that cannot fail proves nothing, so each test of a new feature is tried against faults planted on
purpose. Run:  python3 tests/mutate.py            every fault (about twenty minutes)
               python3 tests/mutate.py 1_10       only the faults for one suite
               MUTATE_LABEL="bank holiday" python3 tests/mutate.py      only faults whose label contains this

how: "quick" = the parts of the suite that need no running app; "stop" = the whole suite, stopped at its
first failure; "slow" = part B of the slow 1.9 suite.
"""
import os
import shutil
import subprocess
import sys
import time

import kit

SRC = os.path.join(kit.ROOT, "deadline_board")
SUITES = {"1_9": "test_1_9_tv_timings.py", "1_9_slow": "test_1_9_tv_timings_slow.py", "1_10": "test_1_10_extend.py",
          "1_10_1": "test_1_10_1_release.py", "1_10_2": "test_1_10_2_restore.py"}
# suite, how, what the fault is, the text it replaces, the text it puts there
FAULTS_1_9 = [
    ("quick", "the numbers set for a TV at a plain address are ignored",
     '            value = kept.get(key)\n', '            value = None\n'),
    ("quick", "an old rotating screen's first page falls back to 30 seconds",
     '    out["first_seconds"] = out["seconds"]              # the same, until a time of its own is set for it\n',
     '    out["first_seconds"] = 30\n'),
    ("quick", "every list in a rotation is given the first page's time",
     'lead if n == 0 else seconds,', 'lead,'),
    ("quick", "a list in a rotation is never told to hold its last page",
     '"&hold=1" if len(shown) > 1 else ""', '""'),
    ("quick", "an address with turn alone no longer keeps every page the same",
     'lead = number("first", turn if "turn" in q else data["times"][0], *SECONDS)', 'lead = number("first", data["times"][0], *SECONDS)'),
    ("quick", "an address with its own time still follows the Screens page",
     'FOLLOW="false" if "turn" in q or "first" in q else "true",', 'FOLLOW="true",'),
    ("quick", "the list a TV fetches carries 20 and 20 whatever is set",
     'times=list(board.store.tv_times()),', 'times=list(TV_SECONDS),'),
    ("quick", "a time is capped at ten minutes",
     'SECONDS = (5, 3600)', 'SECONDS = (5, 600)'),
    ("stop", "a number out of range is accepted on the Screens page",
     're.fullmatch(r"[0-9]{1,5}", v) and SECONDS[0] <= int(v) <= SECONDS[1] for v in values', 're.fullmatch(r"[0-9]{1,5}", v) for v in values'),
    ("stop", "setting the timings is not recorded in History",
     '                        store.note(self.user, "Set a TV that opens a list by its address to stay %d seconds on its "\n'
     '                                   "first page and %d on each page after it" % times)\n', ''),
    ("stop", "the TV page gives its first page the other pages' time",
     '(page === 0 ? lead : turn) * 1000', 'turn * 1000'),
    ("stop", "the TV page does not follow a change made on the Screens page",
     'if (follow && data.times) {', 'if (false && data.times) {'),
    ("stop", "a list in a rotation does not hold its last page",
     'if (hold && !anyway && page === pages - 1) {', 'if (false && hold && !anyway && page === pages - 1) {'),
    ("stop", "a rotating screen gives its first page the other pages' time",
     '(frontAt === 0 ? (plan.first || plan.seconds) : plan.seconds)', '(frontAt === 0 ? (plan.seconds || plan.first) : plan.seconds)'),
    ("stop", "a rotating screen gives every screen the first page's time",
     'return (frontAt === 0 ? ', 'return ((frontAt === 0 || true) ? '),
    ("slow", "a list that grows is given its whole time again from that moment",
     'later(next, Math.max(1, stay - (new Date().getTime() - since) / 1000));', 'later(next, stay);'),
]

FAULTS_1_10 = [
    ("quick", "the fourth button is 27 days, not 28",
     'EXTEND_DAYS = (7, 14, 21, 28)', 'EXTEND_DAYS = (7, 14, 21, 27)'),
    ("quick", "a date in words has a nought before a single day: Fri 01 January",
     'return "%s %d %s" % (day.strftime("%a"), day.day, day.strftime("%B %Y"))', 'return day.strftime("%a %d %B %Y")'),
    ("stop", "the buttons count from today, not from the date now due",
     'due = dt.date.fromisoformat(it["date"])\n                try:', 'due = dt.date.today()\n                try:'),
    ("stop", "a bank holiday is not flagged",
     'odd = ("a " + day.strftime("%A")) if day.weekday() >= 5 else bank_holiday(day)',
     'odd = ("a " + day.strftime("%A")) if day.weekday() >= 5 else None'),
    ("stop", "a Saturday or Sunday is not flagged",
     'odd = ("a " + day.strftime("%A")) if day.weekday() >= 5 else bank_holiday(day)', 'odd = bank_holiday(day)'),
    ("stop", "the date box is filled in before any button is chosen",
     '                    if days == by:\n', '                    if days == by or days == 7:\n'),
    ("stop", "a number of days that is not on a button is accepted from the address",
     '                    if days == by:\n', '                    if days == by or by == days + 1:\n'),
    ("stop", "the buttons' addresses lose Home Assistant's prefix",
     "'%d days</a>' % (self.base, it[\"id\"], days, day.isoformat(), esc(words), days))",
     "'%d days</a>' % (\"\", it[\"id\"], days, day.isoformat(), esc(words), days))"),
    ("stop", "the empty note shows as an empty box before a button is chosen",
     '.msg:empty{display:none}', ''),
    ("stop", "a button leaves the page as well as filling the date in",
     '      if (e && e.preventDefault) { e.preventDefault(); }\n      date.value = link.getAttribute("data-date");\n'
     '      while (says.firstChild) { says.removeChild(says.firstChild); }\n'
     '      says.appendChild(document.createTextNode(link.getAttribute("data-says")));\n      return false;\n',
     '      date.value = link.getAttribute("data-date");\n'
     '      while (says.firstChild) { says.removeChild(says.firstChild); }\n'
     '      says.appendChild(document.createTextNode(link.getAttribute("data-says")));\n      return true;\n'),
    ("stop", "the note stays after a date is typed by hand",
     '  date.oninput = date.onchange = function () { while (says.firstChild) { says.removeChild(says.firstChild); } };\n', ''),
    ("stop", "a button fills in the date of the button before it",
     '      date.value = link.getAttribute("data-date");', '      date.value = links[0].getAttribute("data-date");'),
    ("stop", "the extension is recorded from the date now due plus a day",
     '                    it["date"] = new.isoformat()\n', '                    it["date"] = (new + dt.timedelta(days=1)).isoformat()\n'),
    ("stop", "the Edit or extend page fails for a deadline dated in the last four weeks of the year 9999",
     '                    try:\n                        day = due + dt.timedelta(days=days)\n                    except OverflowError:\n',
     '                    try:\n                        day = due + dt.timedelta(days=days)\n                    except ZeroDivisionError:\n'),
    ("stop", "a button with no date to give is offered anyway, with the last date there is",
     '                        # there is no link for it. The page must still open, because it is where the date is put right.\n'
     '                        continue\n',
     '                        # there is no link for it. The page must still open, because it is where the date is put right.\n'
     '                        day = dt.date.max\n'),
    ("stop", "the line about the buttons shows when there is no button",
     '% (offers, long_date(due))) if offers else ""', '% (offers, long_date(due)))'),
    ("stop", "the page after adding a trial fails when the trial is dated in the first days of the year 1",
     '            due = dt.date.fromisoformat(trial["date"]) - dt.timedelta(days=days)\n        except OverflowError:\n',
     '            due = dt.date.fromisoformat(trial["date"]) - dt.timedelta(days=days)\n        except ZeroDivisionError:\n'),
    ("stop", "no trial is offered its hearing fee deadline",
     '            due = dt.date.fromisoformat(trial["date"]) - dt.timedelta(days=days)\n        except OverflowError:\n',
     '            due = dt.date.fromisoformat(trial["date"]) - dt.timedelta(days=days * 400000)\n        except OverflowError:\n'),
    ("stop", "the deadline offered with a trial goes back to its old, shorter wording",
     'text="Hearing fee + Readiness checks"', 'text="Pay hearing fee"'),
]
FAULTS_1_10_1 = [
    ("stop", "a display on display software 1.3 is told to load its software again",
     'DISPLAY_SOFTWARE = 13\n', 'DISPLAY_SOFTWARE = 14\n'),
    ("stop", "the log gives a display on 1.10.1 the old number",
     'software = arg("sw") if re.fullmatch(', 'software = arg("sw") if False and re.fullmatch('),
    ("stop", "whatever is sent as the display software's number goes into the log",
     'if re.fullmatch(r"[0-9]{1,3}(\\.[0-9]{1,3}){1,2}", arg("sw")) else (', 'if arg("sw") else ('),
]
FAULTS_1_10_2 = [
    ("stop", "a backup and a completed deadline share an address again, as from 1.5.0 to 1.10.1",
     'if path == "restore-backup": ', 'if path in ("restore", "restore-backup"): '),
    ("stop", "the button for a backup goes to the address for a completed deadline",
     'action="%s/restore-backup" enctype=', 'action="%s/restore" enctype='),
    ("stop", "a restored deadline loses its original date",
     'it.update(done=False, done_by=None, done_at=None)', 'it.update(done=False, done_by=None, done_at=None, orig=None)'),
    ("stop", "a restored deadline stays completed",
     'it.update(done=False, done_by=None, done_at=None)', 'it.update(done_by=None, done_at=None)'),
]
FAULTS = [("1_9_slow" if how == "slow" else "1_9", how, label, old, new) for how, label, old, new in FAULTS_1_9]
FAULTS += [("1_10", how, label, old, new) for how, label, old, new in FAULTS_1_10]
FAULTS += [("1_10_1", how, label, old, new) for how, label, old, new in FAULTS_1_10_1]
FAULTS += [("1_10_2", how, label, old, new) for how, label, old, new in FAULTS_1_10_2]

only = sys.argv[1:]                                   # e.g. "1_10", to plant only that suite's faults
caught = planted = 0
for suite, how, label, old, new in FAULTS:
    if only and not any(suite.startswith(o) for o in only):
        continue
    if os.environ.get("MUTATE_LABEL") and os.environ["MUTATE_LABEL"] not in label:
        continue
    planted += 1
    copy = os.path.join(kit.WORK, "mutant", "deadline_board")
    shutil.rmtree(os.path.dirname(copy), ignore_errors=True)
    shutil.copytree(SRC, copy, ignore=shutil.ignore_patterns("__pycache__"))
    path = os.path.join(copy, "app", "board.py")
    text = open(path, encoding="utf-8").read()
    if text.count(old) != 1:
        raise SystemExit("the text of the fault %r is in the app %d times, not once: the app has changed, so "
                         "bring this fault up to date" % (label, text.count(old)))
    open(path, "w", encoding="utf-8").write(text.replace(old, new))
    env = dict(os.environ, TEST_APP=os.path.join(copy, "app"), TEST_WORK=os.path.join(kit.WORK, "mutant-run"))
    env["TEST_QUICK" if how == "quick" else "TEST_STOP"] = "1"
    if how == "slow":
        env["TEST_ONLY"] = "B"
    began = time.time()
    r = subprocess.run([sys.executable, os.path.join(kit.TESTS, SUITES[suite])], env=env, capture_output=True, text=True,
                       stdin=subprocess.DEVNULL)
    fails = [line.strip()[6:96] for line in r.stdout.splitlines() if line.startswith("  FAIL")]
    crashed = "Traceback" in r.stderr
    caught += bool(fails or crashed)
    print("%-72s %s  (%ds)" % (label, ("caught: " + fails[0]) if fails else
                               ("caught: the tests stopped (%s)" % r.stderr.strip().splitlines()[-1][:60] if crashed else "NOT CAUGHT"),
                               time.time() - began), flush=True)
print("%d of %d planted faults caught" % (caught, planted), flush=True)
sys.exit(0 if caught == planted else 1)
