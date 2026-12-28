"""Slower tests for app 1.9, each of them a real wait in a real browser.

  A. A TV is left on while the app is updated from 1.8: its page must reload itself and carry on.
  B. A list in a rotating screen grows by two pages while it is on the screen: its last page must still
     get its own time and no more before the next screen takes over.
Run:  python3 tests/test_1_9_tv_timings_slow.py      (about four minutes; TEST_ONLY=A or B runs one part)
"""
import datetime as dt
import json
import os
import subprocess
import sys
import time
import urllib.parse
import urllib.request

import kit

APP = kit.APP
NOW, STARTING = kit.VERSION, kit.STARTING             # the version under test
V18 = kit.old_app("1.8.0")
WORK = kit.work("mutant-1-9-slow" if os.environ.get("TEST_APP") else "test-1-9-slow")
os.environ["RIG_APP"] = APP
import rig                                            # noqa: E402
import watch                                          # noqa: E402
from playwright.sync_api import sync_playwright       # noqa: E402

PASS, FAIL = [], []
DISPLAY, PAGE = 19580, 19599
URL = "http://127.0.0.1:%d" % PAGE
TV = "http://127.0.0.1:%d" % DISPLAY
P1, P2, P3 = "page 1 of 3", "page 2 of 3", "page 3 of 3"


def ok(label, cond, detail=""):
    (PASS if cond else FAIL).append(label)
    print(("  ok    " if cond else "  FAIL  ") + label + ((" -> " + str(detail)[:900]) if detail and not cond else ""), flush=True)
    if not cond and os.environ.get("TEST_STOP"):
        raise SystemExit(1)


def near(got, want, slack=0.9):
    return abs(got - want) <= slack


def post(path, **fields):
    req = urllib.request.Request(URL + path, method="POST", data=urllib.parse.urlencode(fields).encode(),
                                 headers={"X-Remote-User-Name": "nico", "Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return urllib.parse.unquote(r.geturl())


def start(app_folder, data):
    """Start one version of the app on the list in this folder."""
    env = dict(os.environ, BOARD_DATA=data, BOARD_DISPLAY_PORT=str(DISPLAY), BOARD_PAGE_PORT=str(PAGE), BOARD_ALLOW_ANY="1",
               BOARD_TODAY=rig.TODAY.isoformat())
    env.pop("SUPERVISOR_TOKEN", None)
    log = open(os.path.join(data, "app.log"), "a")
    app = subprocess.Popen([sys.executable, "-u", app_folder + "/board.py"], env=env, stdout=log, stderr=log)
    for _ in range(80):
        try:
            urllib.request.urlopen(TV + "/", timeout=2)
            break
        except Exception:
            time.sleep(0.2)
    return app


def gone(page, seconds):
    """Wait until the page has reloaded: a mark put on it beforehand is no longer there. Returns the seconds it took, or None."""
    began = time.monotonic()
    while time.monotonic() - began < seconds:
        try:
            if not page.evaluate("window.leftOn === 1"):
                return round(time.monotonic() - began, 1)
        except Exception:
            pass                                      # in the middle of reloading
        time.sleep(0.25)
    return None


ONLY = os.environ.get("TEST_ONLY", "")              # "A" or "B": run that part alone

# =====================================================================================================
if ONLY in ("", "A"):
    print("PART A: a TV left on while the app is updated from 1.8")
    DATA = WORK + "/update"
    made = subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, %r); import rig; rig.make(sys.argv[1], editors=('nico',))"
                           % kit.TESTS, DATA], env=dict(os.environ, RIG_APP=V18), capture_output=True, text=True)
    path = DATA + "/deadlines.json"
    d = json.load(open(path))
    d["pages"] = [dict(key="notices", name="Notices", when="always", html="<h1>Notices</h1><p>A made-up notice.</p>")]
    d["screens"] = {"reception-tv": dict(kind="web", dash="", items=["list:", "page:notices"], seconds=5)}
    json.dump(d, open(path, "w"))
    ok("the list is one made by 1.8", made.returncode == 0 and d["app"] == "1.8.0" and "tv" not in d, made.stderr[-300:])
    app = start(V18, DATA)
    try:
        with sync_playwright() as p:
            browser = kit.launch(p)
            errors = []
            plain = browser.new_context(viewport={"width": 1920, "height": 1080}).new_page()
            turning = browser.new_context(viewport={"width": 1920, "height": 1080}).new_page()
            for one in (plain, turning):
                one.on("pageerror", lambda e: errors.append(str(e)))
            plain.goto(TV + "/tv/all?refresh=15")
            turning.goto(TV + "/show/reception-tv")
            plain.evaluate("window.leftOn = 1")
            turning.evaluate("window.leftOn = 1")
            ok("both TVs are on, showing the pages of 1.8", "turn = " in plain.content() and "lead = " not in plain.content()
               and json.loads(urllib.request.urlopen(TV + "/show/reception-tv?data=1").read())["app"] == "1.8.0")
            app.terminate()
            app.wait()
            app = start(APP, DATA)
            now = json.load(open(path))
            ok("the app is updated underneath them, with the list kept and a copy of it as it was",
               now["app"] == NOW and os.path.exists(path + ".before-" + NOW) and len(now["items"]) == len(d["items"]))
            took = gone(plain, 40)
            ok("the TV at a plain address reloads itself at its next refresh, and has the new page", took is not None and "lead = 20" in plain.content(), took)
            took = gone(turning, 90)
            ok("the rotating screen reloads itself within about a minute", took is not None and took < 75, took)
            seen = [x for x in watch.watch_show(turning, 27) if x[0] != "nothing yet"]
            names = [s for s, _ in seen]
            ok("... and carries on with its old number for every page: the list's three pages and then the notice, 5 seconds each",
               names[:5] == ["/tv/all " + P1, "/tv/all " + P2, "/tv/all " + P3, "/page/notices", "/tv/all " + P1]
               and all(near(t, 5) for _, t in seen[:4]), seen)
            where = post("/tv-times", first="8", next="5")
            seen = watch.watch_list(plain, 52)[1:]
            again = [t for s, t in seen if s == P1]
            ok("the two numbers are then set for the first time: the TV follows by itself, 8 seconds on its first page and 5 on the others",
               "msg=TV timings saved" in where and len(again) >= 1 and near(again[-1], 8) and near(seen[-1][1], 5 if seen[-1][0] != P1 else 8), seen)
            ok("no page raised a script error", not errors, errors[:3])
            browser.close()
    finally:
        app.terminate()
        app.wait()
    text = open(DATA + "/app.log").read()
    ok("neither version's log has an error", "Deadline board 1.8.0 starting" in text and STARTING in text and "Traceback" not in text, text[-600:])

# =====================================================================================================
if ONLY in ("", "B"):
    print("PART B: a list grows by two pages while it is on a rotating screen")
    DATA = WORK + "/grow"
    board = rig.make(DATA, editors=("nico",))
    path = DATA + "/deadlines.json"
    d = json.load(open(path))
    d["pages"] = [dict(key="notices", name="Notices", when="always", html="<h1>Notices</h1><p>A made-up notice.</p>")]
    d["screens"] = {"reception-tv": dict(kind="web", dash="", items=["list:", "page:notices"], seconds=5, first_seconds=66)}
    json.dump(d, open(path, "w"))
    app = start(APP, DATA)
    try:
        with sync_playwright() as p:
            browser = kit.launch(p)
            errors = []
            page = browser.new_context(viewport={"width": 1920, "height": 1080}).new_page()
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(TV + "/show/reception-tv")
            page.wait_for_timeout(1500)
            first = watch.state_of_show(page)
            for n in range(26):                             # far enough ahead to go at the end of the list
                day = rig.TODAY + dt.timedelta(days=100 + n)
                added = post("/add", date=day.isoformat(), ref="1235%02d.001" % n, text="Made-up later deadline %d" % (n + 1), type="Other")
                if "msg=Added" not in added:
                    raise SystemExit("could not add a deadline: " + added)
            count = len([i for i in json.load(open(path))["items"] if not i.get("done")])
            seen = [x for x in watch.watch_show(page, 97) if x[0] != "nothing yet"]
            names = [s for s, _ in seen]
            ok("the list starts with three pages and 26 deadlines are added to it while its first page is up", first == "/tv/all " + P1 and count == 58, (first, count))
            want = ["/tv/all page 1 of 3", "/tv/all page 1 of 5", "/tv/all page 2 of 5", "/tv/all page 3 of 5", "/tv/all page 4 of 5",
                    "/tv/all page 5 of 5", "/page/notices"]
            ok("at its next refresh it has five pages, and all five are shown in turn before the notice", names[:7] == want, seen)
            ok("the first page still has its 66 seconds in all, and each page after it 5", names[:7] == want and near(seen[0][1] + seen[1][1] + 1.5, 66, 2.5)
               and all(near(t, 5) for _, t in seen[2:5]), seen)
            ok("the last page has its 5 seconds and no more, and the first page does not come back before the notice",
               names[:7] == want and near(seen[5][1], 5, 1.2) and near(seen[6][1], 5), seen)
            ok("no page raised a script error", not errors, errors[:3])
            browser.close()
    finally:
        app.terminate()
        app.wait()
    text = open(DATA + "/app.log").read()
    ok("the app's log has no errors", "Traceback" not in text, text[-600:])

print("\n%d passed, %d failed%s" % (len(PASS), len(FAIL), (": " + "; ".join(FAIL)) if FAIL else ""))
sys.exit(1 if FAIL else 0)
