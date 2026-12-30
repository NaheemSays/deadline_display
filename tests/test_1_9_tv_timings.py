"""Tests for app 1.9: on a TV the first page and the pages after it each have a time of their own.

Parts 1 to 3 use the app's own functions. Part 4 talks to the running app as a browser's forms would.
Part 5 opens the TV pages in a real browser and times what is on the screen.
Run:  python3 tests/test_1_9_tv_timings.py      (TEST_QUICK=1 stops before parts 4 and 5; about four minutes whole)
"""
import datetime as dt
import json
import os
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request

import kit

APP = kit.APP
NOW, FOOT, STARTING = kit.VERSION, kit.FOOT, kit.STARTING     # the version under test
QUICK = bool(os.environ.get("TEST_QUICK"))                    # stop before the running app and the browser
V18 = kit.old_app("1.8.0")
WORK = kit.work("mutant-1-9" if os.environ.get("TEST_APP") else "test-1-9")
os.makedirs(WORK + "/first")
os.environ["BOARD_DATA"] = WORK + "/first"
os.environ["RIG_APP"] = APP
sys.path.insert(0, APP)
import yaml                                           # noqa: E402
import board                                          # noqa: E402
import rig                                            # noqa: E402
import watch                                          # noqa: E402

PASS, FAIL = [], []
MON = dt.date(2026, 12, 14)


def ok(label, cond, detail=""):
    (PASS if cond else FAIL).append(label)
    print(("  ok    " if cond else "  FAIL  ") + label + ((" -> " + str(detail)[:700]) if detail and not cond else ""), flush=True)
    if not cond and os.environ.get("TEST_STOP"):
        raise SystemExit(1)                           # the finally blocks still stop the app


def finish():
    print("\n%d passed, %d failed%s" % (len(PASS), len(FAIL), (": " + "; ".join(FAIL)) if FAIL else ""))
    sys.exit(1 if FAIL else 0)


def near(got, want, slack=0.6):
    return abs(got - want) <= slack


# =====================================================================================================
print("PART 1: the two numbers, and what the TV pages are told")
store = board.Store(WORK + "/first/deadlines.json")
b = board.Board(store, {}, today=MON, status_path=WORK + "/first/displays.json")
for n, ref, text, kind in ((0, "123401.001", "Trial (1 day)", "Trial"), (1, "123402.001", "Serve medical report", "Medical"),
                           (9, "123403.001", "Standard disclosure by list", "Disclosure")):
    store.add("Test", MON + dt.timedelta(days=n), ref, text, kind)
ok("a TV that opens a list by its address starts with 20 seconds on every page, as it always had",
   store.tv_times() == (20, 20) and "tv" not in store.data and board.TV_SECONDS == (20, 20) and board.SECONDS == (5, 3600))
store.data["tv"] = dict(first=60, next=15)
ok("its two numbers are kept in the list file", store.tv_times() == (60, 15))
for bad in (4, 3601, "60", None, True, 12.5, [60], -20):
    store.data["tv"] = dict(first=bad, next=bad)
    if store.tv_times() != (20, 20):
        break
ok("a number that is out of range, or not a whole number, falls back to 20", store.tv_times() == (20, 20), bad)
store.data["tv"] = dict(first=90)
one = store.tv_times()
store.data["tv"] = "nonsense"
ok("... each of the two by itself, and so does an entry that is not a pair of numbers at all", one == (90, 20) and store.tv_times() == (20, 20))
store.data["tv"] = dict(first=60, next=15)

sc = board.screen_of
ok("a rotating screen starts with 30 seconds for both", (sc(dict(kind="web"))["first_seconds"], sc(dict(kind="web"))["seconds"]) == (30, 30))
ok("a rotating screen set up before this version keeps its one number for both",
   (sc(dict(kind="web", seconds=45))["first_seconds"], sc(dict(kind="web", seconds=45))["seconds"]) == (45, 45))
ok("... and takes a time of its own for the first page", (sc(dict(kind="web", seconds=15, first_seconds=60))["first_seconds"],
                                                           sc(dict(kind="web", seconds=15, first_seconds=60))["seconds"]) == (60, 15)
   and (sc(dict(kind="web", first_seconds=60))["first_seconds"], sc(dict(kind="web", first_seconds=60))["seconds"]) == (60, 30))
for bad in (4, 3601, "x", None):
    if sc(dict(kind="web", seconds=15, first_seconds=bad))["first_seconds"] != 15:
        break
ok("a first-page time that is out of range falls back to the screen's other number",
   sc(dict(kind="web", seconds=15, first_seconds=bad))["first_seconds"] == 15, bad)

store.data["pages"] = [dict(key="notices", name="Notices", when="always", html="<h1>Notices</h1>"),
                       dict(key="late", name="Late", when="overdue", html="<h1>Overdue</h1>")]
store.data["dashboards"] = [dict(key="hearings", name="Hearings", types=["Trial"])]
store.data["screens"] = {
    "tv1": dict(kind="web"),
    "tv2": dict(kind="web", items=["list:", "list:hearings", "page:notices"], seconds=10, first_seconds=60),
    "tv3": dict(kind="web", items=["page:notices", "list:"], seconds=10, first_seconds=60),
    "tv4": dict(kind="web", items=["page:late", "list:"], seconds=10, first_seconds=60),
    "old": dict(kind="web", items=["list:"], seconds=45)}
plan = lambda name: board.show_plan(b, name)                         # noqa: E731
ok("a rotating screen with nothing chosen shows the whole list, which turns its own pages",
   plan("tv1") == dict(app=NOW, seconds=30, first=30, items=["/tv/all?turn=30&first=30"]), plan("tv1"))
ok("the first screen in the order is given the first page's time; the lists after it are not, and hold their last page",
   plan("tv2") == dict(app=NOW, seconds=10, first=60,
                       items=["/tv/all?turn=10&first=60&hold=1", "/tv/hearings?turn=10&first=10&hold=1", "/page/notices"]), plan("tv2"))
ok("where a page comes first, the list after it has the other time on every page",
   plan("tv3")["items"] == ["/page/notices", "/tv/all?turn=10&first=10&hold=1"] and plan("tv3")["first"] == 60, plan("tv3"))
ok("a page that is not on show now is left out, and the list after it is then the first screen",
   plan("tv4")["items"] == ["/tv/all?turn=10&first=60"], plan("tv4"))
late = store.add("Test", MON - dt.timedelta(days=3), "123409.001", "File directions questionnaire", "Directions Questionnaire")
ok("... until it is on show", plan("tv4")["items"] == ["/page/late", "/tv/all?turn=10&first=10&hold=1"], plan("tv4"))
store.data["items"].remove(late)
ok("a screen set up before this version is told its one number for both", plan("old") == dict(app=NOW, seconds=45, first=45,
                                                                                             items=["/tv/all?turn=45&first=45"]))


def tv(query=""):
    """What a TV page is told: (seconds on each later page, seconds on the first page, follows the app, holds its last page)."""
    page = board.tv_page(b, "", urllib.parse.parse_qs(query))
    return re.search(r"turn = (\d+), lead = (\d+);\s+var follow = (\w+), hold = (\w+);", page).groups()


ok("a TV page opened by its plain address has the two numbers from the Screens page, and follows them", tv() == ("15", "60", "true", "false"), tv())
ok("an address with turn alone keeps every page the same, as it always did", tv("turn=10") == ("10", "10", "false", "false"), tv("turn=10"))
ok("an address can give the first page's time by itself", tv("first=45") == ("15", "45", "false", "false"), tv("first=45"))
ok("... or both, and say that the last page is to be held", tv("turn=10&first=45&hold=1") == ("10", "45", "false", "true"))
ok("a time in an address is kept within 5 seconds to an hour", tv("turn=2&first=99999") == ("5", "3600", "false", "false"), tv("turn=2&first=99999"))
ok("a time in an address that is not a number counts for nothing: the number from the Screens page is used in its place", tv("turn=abc") == ("15", "15", "false", "false") and tv("first=x") == ("15", "60", "false", "false"))
ok("the list a TV page fetches each minute carries the two numbers", board.tv_data(b, "")["times"] == [60, 15])
odd = store.add("Test", MON + dt.timedelta(days=30), "123408.001", "__TURN__ __LEAD__ __DATA__ __HOLD__", "Other")
page = board.tv_page(b, "", {})
ok("wording in the list that looks like one of the page's own markers is left as it is",
   re.findall(r"__[A-Z]+__", page) == ["__TURN__", "__LEAD__", "__DATA__", "__HOLD__"] and "turn = 15, lead = 60;" in page)
store.data["items"].remove(odd)
store.save()
raw = json.dumps(store.data).encode()
store.data["tv"] = dict(first=5, next=5)
problem = store.restore(raw, "Test", "backup.json")
ok("a backup holds the two numbers, and restoring it brings them back", problem == "" and store.tv_times() == (60, 15))
config = yaml.safe_load(open(APP + "/../config.yaml", encoding="utf-8"))
old_config = yaml.safe_load(open(V18 + "/../config.yaml", encoding="utf-8"))
ok("the settings on the Configuration tab are those of 1.8",
   config["version"] == NOW == board.VERSION and config["options"] == old_config["options"] and config["schema"] == old_config["schema"]
   and open(APP + "/../translations/en.yaml").read() == open(V18 + "/../translations/en.yaml").read())
log = board.read_changes()
ok("the list of changes has 1.9.0, dated Monday 14 December 2026",
   "## 1.9.0 (14 December 2026)" in log and log.split("## ")[1].startswith(NOW + " (") and "Two timings for a TV" in log and MON.strftime("%A") == "Monday")
ok("the files the e-paper displays depend on are the same as in 1.8",
   all(open(APP + "/" + f, "rb").read() == open(V18 + "/" + f, "rb").read()
       for f in ("colours.py", "workbook.py", "starter.json", "starter.barebones.json"))
   and kit.display_file_unchanged(APP, V18)          # but for its number, since 1.10.1
   and open(APP + "/../DOCS.md").read() == open(APP + "/../README.md").read())

# =====================================================================================================
print("PART 2: what must not change")
MAKE = '''
import board, datetime as dt, json, os, sys
board.Board.now = lambda self: dt.datetime(2026, 12, 14, 9, 30)
store = board.Store(os.path.join(os.environ["BOARD_DATA"], "deadlines.json"))
today = dt.date(2026, 12, 14)
for n, ref, text, kind in [(-3, "123401.001", "File directions questionnaire", "Directions Questionnaire"),
                           (0, "123402.001", "Trial (1 day)", "Trial"), (1, "123403.001", "Stage 2 pack: response due", "Portal deadline"),
                           (2, "123404.001", "Serve medical report", "Medical"), (4, "123405.001", "Pay hearing fee", "Court fee"),
                           (8, "123406.001", "Exchange witness statements", "Witness statements"),
                           (10, "123407.001", "Limitation expires", "Limitation"), (20, "123408.001", "Questions to the engineer", "Questions to experts"),
                           (40, "123410.001", "Costs budget", "Other")]:
    it = store.add("Test", today + dt.timedelta(days=n), ref, text, kind)
    if n == 8:
        it["orig"] = (today - dt.timedelta(days=7)).isoformat()
store.data["tabs"] = {"next": "Teal"}
out = sys.argv[1]
os.makedirs(out, exist_ok=True)
count = 0
for font in ("Terminus", "DejaVu"):
    b = board.Board(store, dict(font=font), today=today)
    for kind in board.KINDS:
        if board.KINDS[kind]["how"] == "web":
            continue
        screen = dict(board.screen_of(dict(kind=kind)), title="All deadlines")
        for palette in ("device", "preview"):
            open(os.path.join(out, "%s-%s-%s.png" % (font, kind, palette)), "wb").write(b.png(1, palette, "", False, False, screen, "white"))
            count += 1
v = b.view()
print(count, v["version"], json.dumps(board.card_markdown(v)))
'''
said = {}
for name, app in (("v18", V18), ("v19", APP)):
    data = WORK + "/same-" + name
    os.makedirs(data)
    r = subprocess.run([sys.executable, "-c", MAKE, WORK + "/pictures-" + name], env=dict(os.environ, BOARD_DATA=data, PYTHONPATH=app),
                       capture_output=True, text=True)
    if r.returncode:
        raise SystemExit("picture helper failed for %s:\n%s" % (name, r.stderr))
    said[name] = r.stdout.strip()
old = sorted(os.listdir(WORK + "/pictures-v18"))
differ = [f for f in old if open(WORK + "/pictures-v18/" + f, "rb").read() != open(WORK + "/pictures-v19/" + f, "rb").read()]
ok("every e-paper picture is exactly as version 1.8 drew it: %d pictures, every kind of screen, both letterings" % len(old),
   len(old) == 28 and old == sorted(os.listdir(WORK + "/pictures-v19")) and not differ, differ[:6])
ok("... with the same picture version, so no display redraws because of the update, and the same Home Assistant card",
   said["v18"] == said["v19"] and said["v19"].startswith("28 "), (said["v18"][:60], said["v19"][:60]))

# =====================================================================================================
print("PART 3: updating a list made by version 1.8")
MAKE_18 = '''
import board, datetime as dt, json, os
s = board.Store(os.path.join(os.environ["BOARD_DATA"], "deadlines.json"))
day = dt.date(2026, 12, 14)
for n, ref, text, kind in [(0, "123401.001", "Trial (1 day)", "Trial"), (1, "123402.001", "Serve medical report", "Medical"),
                           (4, "123403.001", "Joint statement", "Joint report"), (9, "123404.001", "Stage 2 pack", "Portal deadline")]:
    s.add("Test", day + dt.timedelta(days=n), ref, text, kind)
s.data["dashboards"] = [dict(key="hearings", name="Hearings", types=["Trial"])]
s.data["tabs"] = {"week": "Lime"}
s.data["pages"] = [dict(key="notices", name="Notices", when="always", html="<h1>Notices</h1>")]
s.data["screens"] = {"reception-tv": dict(kind="web", items=["list:", "page:notices"], seconds=45), "deadline-display": dict(kind="e1002", scale=1)}
s.save()
print(board.VERSION)
'''
folder = WORK + "/from18"
os.makedirs(folder)
made = subprocess.run([sys.executable, "-c", MAKE_18], env=dict(os.environ, BOARD_DATA=folder, PYTHONPATH=V18), capture_output=True, text=True)
path = folder + "/deadlines.json"
raw = open(path, "rb").read()
before = json.loads(raw)
s2 = board.Store(path)
after = json.load(open(path))
ok("a list made by 1.8 opens in this version with nothing changed but the version, and a copy of it as it was is kept",
   made.stdout.strip() == "1.8.0" and after["app"] == NOW and open(path + ".before-" + NOW, "rb").read() == raw
   and {k: v for k, v in after.items() if k != "app"} == {k: v for k, v in before.items() if k != "app"}, made.stderr[-300:])
b2 = board.Board(s2, {}, today=MON)
ok("its TV pages behave as before: 20 seconds a page at a plain address, and the rotating screen's 45 seconds for every page",
   "tv" not in after and s2.tv_times() == (20, 20)
   and board.show_plan(b2, "reception-tv") == dict(app=NOW, seconds=45, first=45, items=["/tv/all?turn=45&first=45&hold=1", "/page/notices"])
   and re.search(r"turn = 20, lead = 20;\s+var follow = true, hold = false;", board.tv_page(b2, "", {})))
raw2 = open(path, "rb").read()
board.Store(path)
ok("starting the app again changes nothing more", open(path, "rb").read() == raw2)

if QUICK:
    finish()

# =====================================================================================================
print("PART 4: the app running: the settings on the Screens page")
DISPLAY, PAGE = 19280, 19299
URL = "http://127.0.0.1:%d" % PAGE
TV = "http://127.0.0.1:%d" % DISPLAY


def get(path, user="nico", port=PAGE):
    req = urllib.request.Request("http://127.0.0.1:%d%s" % (port, path), headers={"X-Remote-User-Name": user})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read().decode()


def post(path, user="nico", **fields):
    req = urllib.request.Request(URL + path, method="POST", data=urllib.parse.urlencode(fields).encode(),
                                 headers={"X-Remote-User-Name": user, "Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return urllib.parse.unquote(r.geturl())


def told(path):
    """The two times a TV page at this address is given: (first page, each page after it, whether it follows the app)."""
    found = re.search(r"turn = (\d+), lead = (\d+);\s+var follow = (\w+)", get(path, port=DISPLAY))
    return int(found.group(2)), int(found.group(1)), found.group(3) == "true"


def field(page, name):
    """One number field of a form on a page: (value, min, max)."""
    tag = re.search(r'<input[^>]*name="%s"[^>]*>' % name, page).group(0)
    return tuple(int(re.search(r'%s="(\d+)"' % k, tag).group(1)) for k in ("value", "min", "max"))


DATA = WORK + "/live"
rig.make(DATA, editors=("nico",))
saved = lambda: json.load(open(DATA + "/deadlines.json"))            # noqa: E731
app = rig.start(DATA, DISPLAY, PAGE)
try:
    screens = get("/displays")
    card = re.search(r"<h2>A TV that opens a list by its address</h2>.*?</form>", screens, re.S).group(0)
    ok("the Screens page has a card for a TV that opens a list by its address, with 20 and 20 to start",
       FOOT in screens and field(card, "first") == (20, 5, 3600) and field(card, "next") == (20, 5, 3600)
       and "Seconds on the first page" in card and "Seconds on each page after it" in card and "/tv/all</code>" in card)
    ok("until the numbers are changed a TV page turns every 20 seconds, as before", told("/tv/all") == (20, 20, True) and "tv" not in saved())
    where = post("/tv-times", first="60", next="15")
    hist = get("/history")
    ok("the two numbers can be set, and the change is recorded",
       "msg=TV timings saved" in where and saved()["tv"] == dict(first=60, next=15)
       and "Set a TV that opens a list by its address to stay 60 seconds on its first page and 15 on each page after it" in hist, where)
    ok("a TV page then gets 60 seconds for its first page and 15 for the others, for the whole list and for a dashboard",
       told("/tv/all") == (60, 15, True) and told("/tv/hearings") == (60, 15, True) and told("/tv") == (60, 15, True)
       and json.loads(get("/tv/all?data=1", port=DISPLAY))["times"] == [60, 15])
    ok("an address that gives its own time keeps it", told("/tv/all?turn=10") == (10, 10, False) and told("/tv/all?turn=10&first=30") == (30, 10, False))
    card = re.search(r"<h2>A TV that opens a list by its address</h2>.*?</form>", get("/displays"), re.S).group(0)
    ok("the card shows the numbers as they now are", field(card, "first")[0] == 60 and field(card, "next")[0] == 15)
    post("/tv-times", first="60", next="15")
    ok("saving the same numbers again records nothing", get("/history").count("Set a TV that opens a list by its address") == 1)
    refused = [post("/tv-times", **fields) for fields in (dict(first="4", next="15"), dict(first="60", next="3601"), dict(first="", next="15"),
                                                          dict(first="sixty", next="15"), dict(first="60"), dict(first="12.5", next="15"),
                                                          dict(first="-60", next="15"), dict(first="\u00b2", next="15"),
                                                          dict(first="60 ", next="1 5"), dict(first="600000", next="15"))]
    ok("a number below 5, above 3600, missing or not whole is refused, and nothing changes",
       all("err=Enter a whole number of seconds from 5 to 3600 for each" in r for r in refused) and saved()["tv"] == dict(first=60, next=15)
       and told("/tv/all") == (60, 15, True), refused[0])
    viewer = get("/displays", "trainee")
    ok("a view-only user sees the two numbers but cannot change them",
       "Its first page stays for 60 seconds, and each page after it for 15." in viewer and 'action="/tv-times"' not in viewer
       and "err=Your account can view" in post("/tv-times", "trainee", first="30", next="30") and saved()["tv"] == dict(first=60, next=15))

    where = post("/screen-add", name="reception-tv", kind="web")
    screens = get("/displays")
    mine = re.search(r"<h2>reception-tv</h2>.*?</form>", screens, re.S).group(0)
    ok("a rotating screen added on the page has two numbers of its own, 30 and 30 to start",
       "msg=Screen added" in where and field(mine, "first_seconds") == (30, 5, 3600) and field(mine, "seconds") == (30, 5, 3600)
       and "Seconds on each screen, and on each page of a long list" not in screens and "The first page is the first page of the first screen in the order" in mine)
    items = re.findall(r'name="item_(\d+)" value="([^"]+)"', mine)
    number = {item: n for n, item in items}
    where = post("/screen-save", name="reception-tv", kind="web", first_seconds="40", seconds="10",
                 **{"order_" + number["list:"]: "1", "item_" + number["list:"]: "list:",
                    "order_" + number["list:hearings"]: "2", "item_" + number["list:hearings"]: "list:hearings"})
    plan = json.loads(get("/show/reception-tv?data=1", port=DISPLAY))
    ok("its two numbers are saved with its other settings, and its page is told them",
       "msg=Screen saved" in where and saved()["screens"]["reception-tv"] == dict(kind="web", dash="", seconds=10, first_seconds=40,
                                                                                  items=["list:", "list:hearings"])
       and plan == dict(app=NOW, seconds=10, first=40, items=["/tv/all?turn=10&first=40&hold=1", "/tv/hearings?turn=10&first=10&hold=1"]),
       (saved()["screens"]["reception-tv"], plan))
    mine = re.search(r"<h2>reception-tv</h2>.*?</form>", get("/displays"), re.S).group(0)
    ok("... and the Screens page shows them", field(mine, "first_seconds")[0] == 40 and field(mine, "seconds")[0] == 10)
    ok("the lists of that screen are given their times in their addresses, and do not follow the other card",
       told("/tv/all?turn=10&first=40&hold=1") == (40, 10, False) and told("/tv/hearings?turn=10&first=10&hold=1") == (10, 10, False))
    post("/screen-save", name="reception-tv", kind="web", first_seconds="3", seconds="12",
         **{"order_" + number["list:"]: "1", "item_" + number["list:"]: "list:"})
    ok("a first-page time that is out of range leaves the one already set",
       saved()["screens"]["reception-tv"]["first_seconds"] == 40 and saved()["screens"]["reception-tv"]["seconds"] == 12)
    show = get("/show/reception-tv", port=DISPLAY)
    ok("the rotating screen's page works out each stay from the two numbers", "plan.first" in show and "frontAt === 0" in show and "__" not in show)
    ok("the Dashboards page says where the times are set, for the whole list and for each dashboard",
       get("/dashboards").count('How long each page stays is set on the <a href="/displays">Screens page</a>.') == 2)
    changes = get("/changes")
    ok("the What changed page describes 1.9.0", "<h2>1.9.0 (14 December 2026)</h2>" in changes and "<b>Two timings for a TV.</b>" in changes
       and "<code>?first=</code>" in changes)
    for path in ("/", "/completed", "/history", "/excel", "/types", "/displays", "/pages", "/dashboards", "/changes", "/?d=hearings"):
        if FOOT not in get(path):
            break
    ok("every page opens", FOOT in get(path), path)
    backup = json.loads(get("/backup.json"))
    ok("the backup file holds the TV's numbers and the screen's", backup["tv"] == dict(first=60, next=15) and backup["screens"]["reception-tv"]["first_seconds"] == 40)
finally:
    app.terminate()
    app.wait()
text = open(DATA + "/app.log").read()
ok("the app's log has no errors", STARTING in text and "Traceback" not in text, text[-600:])

# =====================================================================================================
print("PART 5: in a browser, with a stopwatch")
from playwright.sync_api import sync_playwright          # noqa: E402

DATA = WORK + "/browser"
rig.make(DATA, editors=("nico",))
path = DATA + "/deadlines.json"
d = json.load(open(path))
d["tv"] = dict(first=8, next=5)
d["pages"] = [dict(key="notices", name="Notices", when="always", html="<h1>Notices</h1><p>A made-up notice.</p>")]
d["screens"] = {"list-then-page": dict(kind="web", items=["list:", "page:notices"], seconds=5, first_seconds=9),
                "page-then-list": dict(kind="web", items=["page:notices", "list:"], seconds=5, first_seconds=9),
                "list-alone": dict(kind="web", items=["list:"], seconds=5, first_seconds=7)}
json.dump(d, open(path, "w"))
app = rig.start(DATA, DISPLAY, PAGE)
P1, P2, P3 = "page 1 of 3", "page 2 of 3", "page 3 of 3"
# Put into every frame before its own script runs. A list notes each change of the page it shows, and a
# rotating screen each change of the screen in front, with the time, in one record kept by the top window.
RECORD = """(function () {
  var top, me = Math.random().toString(36).slice(2, 8), last = null;
  try { top = window.top; top.__seen = top.__seen || []; } catch (e) { return; }
  function note(kind, what) { if (what && what !== last) { last = what; top.__seen.push([new Date().getTime(), kind, me, what]); } }
  if (location.pathname.indexOf("/tv/") === 0) {
    new MutationObserver(function () {
      var foot = document.getElementById("foot"), text = foot ? foot.textContent : "";
      var m = /^Page (\\d+) of (\\d+)/.exec(text);
      note("list", m ? m[1] + "/" + m[2] : (text ? "1/1" : ""));
    }).observe(document, {subtree: true, childList: true, characterData: true});
  } else if (location.pathname.indexOf("/show/") === 0) {
    new MutationObserver(function () {
      var ids = ["a", "b"], i, f, now = "";
      for (i = 0; i < 2; i++) {
        f = document.getElementById(ids[i]);
        if (f && f.style.visibility !== "hidden" && f.getAttribute("data-url")) { now = f.getAttribute("data-url").split("?")[0]; break; }
      }
      note("front", now);
    }).observe(document, {subtree: true, attributes: true, attributeFilter: ["style", "data-url"]});
  }
}());"""
try:
    with sync_playwright() as p:
        browser = kit.launch(p)
        errors = []

        def fresh(script=None):
            context = browser.new_context(viewport={"width": 1920, "height": 1080})
            if script:
                context.add_init_script(script)
            page = context.new_page()
            page.on("pageerror", lambda e: errors.append(str(e)))
            return page

        page = fresh()
        page.goto(TV + "/tv/all?refresh=15")
        seen = watch.watch_list(page, 19.5)
        ok("a TV at its plain address: the first page stays 8 seconds and each page after it 5",
           [s for s, _ in seen[:3]] == [P1, P2, P3] and near(seen[0][1], 8) and near(seen[1][1], 5) and near(seen[2][1], 5), seen)
        post("/tv-times", first="11", next="5")
        seen = watch.watch_list(page, 30)[1:]            # the first state seen was already part-way through
        again = [t for s, t in seen if s == P1]
        ok("the numbers are changed on the Screens page while the TV is on: within a minute its first page stays 11 seconds, with nothing done at the TV",
           bool(again) and near(again[-1], 11) and all(near(t, 5) for s, t in seen if s != P1), seen)
        page.close()

        page = fresh()
        page.goto(TV + "/tv/all?turn=5")
        seen = watch.watch_list(page, 11.5)
        ok("an address with turn=5 alone: every page 5 seconds, the first included", [s for s, _ in seen[:2]] == [P1, P2]
           and near(seen[0][1], 5) and near(seen[1][1], 5), seen)
        page.goto(TV + "/tv/all?turn=5&first=7")
        seen = watch.watch_list(page, 13.5)
        ok("an address with turn=5 and first=7: 7 seconds, then 5", [s for s, _ in seen[:2]] == [P1, P2] and near(seen[0][1], 7) and near(seen[1][1], 5), seen)
        page.close()

        page = fresh(RECORD)
        page.goto(TV + "/show/list-then-page")
        seen = [x for x in watch.watch_show(page, 36) if x[0] != "nothing yet"]
        names = [s for s, _ in seen]
        ok("a rotating screen, list then page, 9 and 5: the list's first page 9 seconds, its other pages 5 each, then the page 5",
           names[:5] == ["/tv/all " + P1, "/tv/all " + P2, "/tv/all " + P3, "/page/notices", "/tv/all " + P1]
           and near(seen[0][1], 9, 0.9) and all(near(t, 5, 0.9) for _, t in seen[1:4]) and near(seen[4][1], 9, 0.9), seen)
        # Looking every twentieth of a second can miss a page that is up for less than that, so the pages
        # themselves keep a record of every change (RECORD): which page of the list was up at the moment
        # the notices page took over?
        events = page.evaluate("window.__seen || []")
        up_before, last = [], None
        for when, kind, who, what in events:
            if kind == "list":
                last = what
            elif kind == "front" and what == "/page/notices":
                up_before.append(last)
        ok("... and the list's last page is still up when the page takes over: its first page does not come back for a moment",
           len(up_before) >= 1 and all(one == "3/3" for one in up_before), (up_before, [e[1:] for e in events]))
        page.close()

        page = fresh()
        page.goto(TV + "/show/page-then-list")
        seen = [x for x in watch.watch_show(page, 27) if x[0] != "nothing yet"]
        ok("a rotating screen, page then list: the page is the first page and stays 9 seconds, and every page of the list 5",
           [s for s, _ in seen[:4]] == ["/page/notices", "/tv/all " + P1, "/tv/all " + P2, "/tv/all " + P3]
           and near(seen[0][1], 9, 0.9) and all(near(t, 5, 0.9) for _, t in seen[1:4]), seen)
        page.close()

        page = fresh()
        page.goto(TV + "/show/list-alone")
        seen = [x for x in watch.watch_show(page, 27) if x[0] != "nothing yet"]
        ok("a rotating screen with the list alone, 7 and 5: its pages go round by themselves, 7 seconds then 5 and 5, and 7 again",
           [s for s, _ in seen[:4]] == ["/tv/all " + P1, "/tv/all " + P2, "/tv/all " + P3, "/tv/all " + P1]
           and near(seen[0][1], 7, 0.9) and near(seen[1][1], 5) and near(seen[2][1], 5) and near(seen[3][1], 7), seen)
        page.close()

        page = browser.new_context(viewport={"width": 1280, "height": 900}, extra_http_headers={"X-Remote-User-Name": "nico"}).new_page()
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(URL + "/displays")
        page.fill("form[action$='/tv-times'] input[name=first]", "45")
        page.fill("form[action$='/tv-times'] input[name=next]", "12")
        with page.expect_navigation():
            page.click("form[action$='/tv-times'] button")
        ok("the card on the Screens page saves from a browser", "TV timings saved." in page.inner_text(".msg")
           and json.load(open(path))["tv"] == dict(first=45, next=12) and page.input_value("form[action$='/tv-times'] input[name=first]") == "45")
        page.fill("form[action$='/tv-times'] input[name=first]", "3")
        page.click("form[action$='/tv-times'] button")
        page.wait_for_timeout(300)
        ok("... and a number below 5 typed there changes nothing", json.load(open(path))["tv"] == dict(first=45, next=12))
        ok("no page raised a script error", not errors, errors[:3])
        browser.close()
finally:
    app.terminate()
    app.wait()
text = open(DATA + "/app.log").read()
ok("the app's log has no errors after the browser", "Traceback" not in text, text[-600:])
finish()
