"""Tests for app 1.10: buttons that fill in the new date when an extension is recorded.

On the Edit or extend page, four buttons fill in the date 7, 14, 21 or 28 days after the date now due.
Parts 1 to 3 use the app's own functions. Part 4 talks to the running app as a browser's forms would.
Part 5 opens the page in a real browser, with scripts on and with scripts off.
Run:  python3 tests/test_1_10_extend.py          (TEST_QUICK=1 stops before parts 4 and 5)
"""
import datetime as dt
import html
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request

import kit

APP = kit.APP
V19 = kit.old_app("1.9.0")
WORK = kit.work("mutant-1-10" if os.environ.get("TEST_APP") else "test-1-10")
os.makedirs(WORK + "/first")
os.environ["BOARD_DATA"] = WORK + "/first"
os.environ["RIG_APP"] = APP
sys.path.insert(0, APP)
import yaml                                           # noqa: E402
import board                                          # noqa: E402
import rig                                            # noqa: E402

checks = kit.Checks()
ok = checks.ok
# The four dates the buttons give for a deadline due on Friday 18 December 2026, and what the page says of
# each. They are written out here, not worked out with the app's own functions, so that a slip in the app's
# arithmetic cannot hide behind the same slip in the test.
FRIDAY = {7: ("2026-12-25", "Filled in Fri 25 December 2026, which is 7 days after the date now due. "
                            "That is the Christmas Day bank holiday. Select Extend to record it."),
          14: ("2027-01-01", "Filled in Fri 1 January 2027, which is 14 days after the date now due. "
                             "That is the New Year bank holiday. Select Extend to record it."),
          21: ("2027-01-08", "Filled in Fri 8 January 2027, which is 21 days after the date now due. "
                             "Select Extend to record it."),
          28: ("2027-01-15", "Filled in Fri 15 January 2027, which is 28 days after the date now due. "
                             "Select Extend to record it.")}

# =====================================================================================================
print("PART 1: the version, and what the buttons are made from")
ok("the days offered are 7, 14, 21 and 28", board.EXTEND_DAYS == (7, 14, 21, 28))
ok("a date is put into words as Mon 11 January 2027", board.long_date(dt.date(2027, 1, 11)) == "Mon 11 January 2027"
   and board.long_date(dt.date(2026, 12, 25)) == "Fri 25 December 2026" and board.long_date(dt.date(2027, 2, 3)) == "Wed 3 February 2027")
ok("the dates written into this test are what they say: each a Friday, 7 days apart",
   [dt.date.fromisoformat(FRIDAY[n][0]) - dt.date(2026, 12, 18) for n in (7, 14, 21, 28)] == [dt.timedelta(days=n) for n in (7, 14, 21, 28)]
   and all(dt.date.fromisoformat(d).strftime("%A") == "Friday" for d, _ in FRIDAY.values()) and dt.date(2026, 12, 18).strftime("%A") == "Friday")
config = yaml.safe_load(open(APP + "/../config.yaml", encoding="utf-8"))
old_config = yaml.safe_load(open(V19 + "/../config.yaml", encoding="utf-8"))
ok("the same settings on the Configuration tab as 1.9",
   config["version"] == kit.VERSION == board.VERSION and config["options"] == old_config["options"] and config["schema"] == old_config["schema"]
   and open(APP + "/../translations/en.yaml").read() == open(V19 + "/../translations/en.yaml").read())
log = board.read_changes()
entries = log.split("## ")[1:]
at = [e.split(" ")[0] for e in entries].index("1.10.0")
ok("the list of changes has 1.10.0, dated Monday 28 December 2026, and 1.9.0 after it",
   entries[at].startswith("1.10.0 (28 December 2026)") and "Extension buttons" in entries[at]
   and entries[at + 1].startswith("1.9.0 (14 December 2026)") and dt.date(2026, 12, 28).strftime("%A") == "Monday")
ok("the files the e-paper displays depend on are the same as in 1.9",
   all(open(APP + "/" + f, "rb").read() == open(V19 + "/" + f, "rb").read()
       for f in ("colours.py", "workbook.py", "starter.json", "starter.barebones.json"))
   and kit.display_file_unchanged(APP, V19)          # but for its number, since 1.10.1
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
tv = board.tv_data(b, "")
tv.pop("app")
tv.pop("updated")                                     # when the list was last changed: the time of this run
print(count, v["version"], json.dumps(board.card_markdown(v)), json.dumps(tv, sort_keys=True))
'''
said = {}
for name, app in (("1.9", V19), ("now", APP)):
    data = WORK + "/same-" + name
    os.makedirs(data)
    r = subprocess.run([sys.executable, "-c", MAKE, WORK + "/pictures-" + name], env=dict(os.environ, BOARD_DATA=data, PYTHONPATH=app),
                       capture_output=True, text=True)
    if r.returncode:
        raise SystemExit("picture helper failed for %s:\n%s" % (name, r.stderr))
    said[name] = r.stdout.strip()
old = sorted(os.listdir(WORK + "/pictures-1.9"))
differ = [f for f in old if open(WORK + "/pictures-1.9/" + f, "rb").read() != open(WORK + "/pictures-now/" + f, "rb").read()]
ok("every e-paper picture is exactly as version 1.9 drew it: %d pictures, every kind of screen, both letterings" % len(old),
   len(old) == 28 and old == sorted(os.listdir(WORK + "/pictures-now")) and not differ, differ[:6])
ok("... with the same picture version, so no display redraws because of the update, the same Home Assistant card, and the same list for a TV",
   said["1.9"] == said["now"] and said["now"].startswith("28 "), (said["1.9"][:80], said["now"][:80]))

# =====================================================================================================
print("PART 3: updating a list made by version 1.9")
MAKE_19 = '''
import board, datetime as dt, json, os
s = board.Store(os.path.join(os.environ["BOARD_DATA"], "deadlines.json"))
day = dt.date(2026, 12, 14)
for n, ref, text, kind in [(0, "123401.001", "Trial (1 day)", "Trial"), (1, "123402.001", "Serve medical report", "Medical"),
                           (4, "123403.001", "Joint statement", "Joint report"), (9, "123404.001", "Stage 2 pack", "Portal deadline")]:
    s.add("Test", day + dt.timedelta(days=n), ref, text, kind)
s.find(3).update(orig="2026-12-04")
s.data["dashboards"] = [dict(key="hearings", name="Hearings", types=["Trial"])]
s.data["tabs"] = {"week": "Lime"}
s.data["tv"] = dict(first=60, next=15)
s.data["screens"] = {"reception-tv": dict(kind="web", items=["list:"], seconds=45, first_seconds=90), "deadline-display": dict(kind="e1002", scale=1)}
s.save()
print(board.VERSION)
'''
folder = WORK + "/from19"
os.makedirs(folder)
made = subprocess.run([sys.executable, "-c", MAKE_19], env=dict(os.environ, BOARD_DATA=folder, PYTHONPATH=V19), capture_output=True, text=True)
path = folder + "/deadlines.json"
raw = open(path, "rb").read()
before = json.loads(raw)
s2 = board.Store(path)
after = json.load(open(path))
ok("a list made by 1.9 opens in 1.10 with nothing changed but the version, and a copy of it as it was is kept",
   made.stdout.strip() == "1.9.0" and after["app"] == kit.VERSION and open(path + ".before-" + kit.VERSION, "rb").read() == raw
   and {k: v for k, v in after.items() if k != "app"} == {k: v for k, v in before.items() if k != "app"}, made.stderr[-300:])
raw2 = open(path, "rb").read()
board.Store(path)
ok("starting the app again changes nothing more", open(path, "rb").read() == raw2)

if os.environ.get("TEST_QUICK"):
    checks.finish()

# =====================================================================================================
print("PART 4: the app running: the Edit or extend page")
DISPLAY, PAGE = 19180, 19199
URL = "http://127.0.0.1:%d" % PAGE


def get(path, user="nico", **headers):
    req = urllib.request.Request(URL + path, headers=dict({"X-Remote-User-Name": user}, **headers))
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read().decode(), urllib.parse.unquote(r.geturl())


def post(path, user="nico", **fields):
    req = urllib.request.Request(URL + path, method="POST", data=urllib.parse.urlencode(fields).encode(),
                                 headers={"X-Remote-User-Name": user, "Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return urllib.parse.unquote(r.geturl())


def fetch(path, user="nico", **fields):
    """A page's status, its text and the address it ended at; sent as a form when fields are given. Unlike get
    and post it does not stop the tests when the page fails, so that a page that fails is a failed check with a
    name."""
    headers = {"X-Remote-User-Name": user}
    if fields:
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    req = urllib.request.Request(URL + path, data=urllib.parse.urlencode(fields).encode() if fields else None, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, r.read().decode(), urllib.parse.unquote(r.geturl())
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace"), urllib.parse.unquote(e.geturl() or "")


def card(page):
    """What the extension card of an Edit or extend page holds: the value in its date box, its four
    buttons as [(days on the button, address, date it fills in, what it then says)], and the note shown."""
    form = re.search(r'<form class="card" id="extend".*?</form>', page, re.S).group(0)
    box = re.search(r'<input type="date" name="date" value="([^"]*)" required>', form).group(1)
    links = [(int(days), html.unescape(href), date, html.unescape(says)) for href, date, says, days in re.findall(
        r'<a class="button quiet" href="([^"]+)" data-date="([^"]+)" data-says="([^"]*)">(\d+) days</a>', form)]
    note = html.unescape(re.search(r'<p class="msg" id="extend-says" aria-live="polite">(.*?)</p>', form, re.S).group(1))
    return box, links, note, form


DATA = WORK + "/live"
rig.make(DATA, editors=("nico",))
LIST = DATA + "/deadlines.json"
saved = lambda: json.load(open(LIST))                 # noqa: E731
item = lambda n: [i for i in saved()["items"] if i["id"] == n][0]      # noqa: E731
app = rig.start(DATA, DISPLAY, PAGE)
try:
    friday = [i for i in saved()["items"] if i["text"] == "Exchange witness statements"][0]
    FID = friday["id"]
    as_it_was = open(LIST, "rb").read()
    page, _ = get("/edit?id=%d" % FID)
    box, links, note, form = card(page)
    ok("the deadline used here is due on Friday 18 December 2026", friday["date"] == "2026-12-18" and not friday.get("orig"))
    ok("the extension card has four buttons: 7, 14, 21 and 28 days", [d for d, _, _, _ in links] == [7, 14, 21, 28], links)
    ok("each fills in the date that many days after the date now due", [(d, date) for d, _, date, _ in links] == [(n, FRIDAY[n][0]) for n in (7, 14, 21, 28)], links)
    ok("... and says which day that is, and when it is a bank holiday", [says for _, _, _, says in links] == [FRIDAY[n][1] for n in (7, 14, 21, 28)], links)
    ok("each button is also a link that brings the page back with the date filled in, for a browser with scripts off",
       [href for _, href, _, _ in links] == ["/edit?id=%d&by=%d" % (FID, n) for n in (7, 14, 21, 28)], links)
    ok("until one is chosen the date box is empty and no note shows", box == "" and note == "" and ".msg:empty{display:none}" in page)
    ok("the card says which date the buttons count from, and that nothing is recorded until Extend is selected",
       "Each fills in the date that many days after the date now due, Fri 18 December 2026. Nothing is recorded until you select Extend." in form
       and "<p>Extend by <a " in form and "The current date is kept as the original date." in form)
    ok("the page says which version it is", kit.FOOT in page)

    for n in (7, 14, 21, 28):
        box, links, note, _ = card(get("/edit?id=%d&by=%d" % (FID, n))[0])
        if (box, note) != FRIDAY[n] or [d for d, _, _, _ in links] != [7, 14, 21, 28]:
            break
    ok("opened with a button's address, the page has that date in the box and the note beneath it", (box, note) == FRIDAY[n], (n, box, note))
    odd = [card(get("/edit?id=%d&by=%s" % (FID, by))[0])[:3:2] for by in ("15", "0", "-7", "abc", "", "7.5", "700", "%C2%B2", "14x")]
    ok("an address with any other number of days fills nothing in", all(one == ("", "") for one in odd), odd)
    ok("looking at the page, with or without a date filled in, records nothing", open(LIST, "rb").read() == as_it_was)

    behind = card(get("/edit?id=%d" % FID, **{"X-Ingress-Path": "/api/hassio_ingress/made-up-token"})[0])[1]
    ok("inside Home Assistant the buttons' addresses carry Home Assistant's own prefix",
       [href for _, href, _, _ in behind] == ["/api/hassio_ingress/made-up-token/edit?id=%d&by=%d" % (FID, n) for n in (7, 14, 21, 28)], behind)

    monday = [i for i in saved()["items"] if i["text"] == "Trial (1 day)"][0]
    _, links, _, form = card(get("/edit?id=%d" % monday["id"])[0])
    ok("a deadline due on Monday 14 December 2026: 14 days on is Monday 28 December, which is flagged as a bank holiday, and 21 days on is not",
       monday["date"] == "2026-12-14" and [date for _, _, date, _ in links] == ["2026-12-21", "2026-12-28", "2027-01-04", "2027-01-11"]
       and links[1][3] == "Filled in Mon 28 December 2026, which is 14 days after the date now due. That is the Boxing Day bank holiday. Select Extend to record it."
       and links[0][3] == "Filled in Mon 21 December 2026, which is 7 days after the date now due. Select Extend to record it."
       and links[2][3] == "Filled in Mon 4 January 2027, which is 21 days after the date now due. Select Extend to record it."
       and "the date now due, Mon 14 December 2026." in form, links)
    post("/add", date="2026-12-19", ref="123420.001", text="Made-up Saturday deadline", type="Other")
    post("/add", date="2026-12-20", ref="123421.001", text="Made-up Sunday deadline", type="Other")
    weekend = {i["text"]: i["id"] for i in saved()["items"] if i["text"].startswith("Made-up S")}
    sat = card(get("/edit?id=%d&by=7" % weekend["Made-up Saturday deadline"])[0])
    sun = card(get("/edit?id=%d&by=28" % weekend["Made-up Sunday deadline"])[0])
    ok("a date that falls on a Saturday or a Sunday is flagged too",
       sat[::2] == ("2026-12-26", "Filled in Sat 26 December 2026, which is 7 days after the date now due. That is a Saturday. Select Extend to record it.")
       and sun[::2] == ("2027-01-17", "Filled in Sun 17 January 2027, which is 28 days after the date now due. That is a Sunday. Select Extend to record it."),
       (sat[::2], sun[::2]))

    where = post("/extend", id=str(FID), date=FRIDAY[14][0])
    history = get("/history")[0]
    ok("selecting Extend with the date a button filled in records the extension, as it always did",
       "msg=Extension recorded." in where and item(FID)["date"] == "2027-01-01" and item(FID)["orig"] == "2026-12-18"
       and "Extended 123401.001 Exchange witness statements from Fri 18.12.26 to Fri 01.01.27" in history, where)
    _, links, _, form = card(get("/edit?id=%d" % FID)[0])
    ok("for a deadline that has been extended, the buttons count from the date it is now due, not from the original date",
       [date for _, _, date, _ in links] == ["2027-01-08", "2027-01-15", "2027-01-22", "2027-01-29"]
       and "the date now due, Fri 1 January 2027." in form, links)
    post("/extend", id=str(FID), date="2027-01-15")
    ok("a second extension keeps the first original date", item(FID)["date"] == "2027-01-15" and item(FID)["orig"] == "2026-12-18")
    listing = get("/")[0]
    row = re.search(r'<tr[^>]*data-orig="2026-12-18"[^>]*>.*?</tr>', listing, re.S)
    ok("the Deadlines page shows the new date and the original date", bool(row) and "Exchange witness statements" in row.group(0)
       and "18.12.26" in row.group(0), row and row.group(0)[:300])

    page, landed = get("/edit?id=%d&by=14" % monday["id"], "trainee")
    ok("a view-only user is not given the page, with or without a date filled in", "err=That deadline is not available to edit." in landed
       and 'id="extend"' not in page)
    post("/complete", id=str(monday["id"]))
    page, landed = get("/edit?id=%d&by=14" % monday["id"])
    ok("nor is a completed deadline", "err=That deadline is not available to edit." in landed and 'id="extend"' not in page)
    for path in ("/", "/completed", "/history", "/excel", "/types", "/displays", "/pages", "/dashboards", "/changes"):
        if kit.FOOT not in get(path)[0]:
            break
    ok("every page opens", kit.FOOT in get(path)[0], path)
    changes = get("/changes")[0]
    ok("the What changed page describes 1.10.0", "<h2>1.10.0 (28 December 2026)</h2>" in changes and "<b>Extension buttons.</b>" in changes)

    # Dates typed with the wrong year. The first and the last dates there are, are 1 January of the year 1 and
    # 31 December 9999, and counting days past either end must not stop a page opening: the Edit or extend page
    # is where a mistyped date is put right.
    post("/add", date="9999-12-10", ref="123422.001", text="Made-up year 9999 deadline", type="Other")
    post("/add", date="9999-12-31", ref="123423.001", text="Made-up last day deadline", type="Other")
    far = {i["text"]: i["id"] for i in saved()["items"] if i["date"].startswith("9999")}
    code, page, _ = fetch("/edit?id=%d" % far["Made-up year 9999 deadline"])
    links = card(page)[1] if code == 200 else []
    ok("a deadline dated 10 December 9999 by mistake: its page opens, with the three buttons that have a date to give",
       code == 200 and [(d, date) for d, _, date, _ in links] == [(7, "9999-12-17"), (14, "9999-12-24"), (21, "9999-12-31")]
       and "<h2>Correct the details</h2>" in page and "<h2>Entered by mistake?</h2>" in page, (code, links))
    code, page, _ = fetch("/edit?id=%d&by=28" % far["Made-up year 9999 deadline"])
    ok("... and the address of the button that is not there fills nothing in", code == 200 and card(page)[:3:2] == ("", ""), code)
    code, page, _ = fetch("/edit?id=%d&by=7" % far["Made-up last day deadline"])
    form = card(page)[3] if code == 200 else ""
    ok("a deadline dated 31 December 9999: its page opens with no buttons and no line about them, and the date can still be corrected",
       code == 200 and card(page)[:3] == ("", [], "") and "Extend by" not in form and "Each fills in" not in form
       and "<h2>Correct the details</h2>" in page and "<h2>Entered by mistake?</h2>" in page, (code, form[:300]))
    post("/edit", id=str(far["Made-up last day deadline"]), date="2026-12-31", ref="123423.001", text="Made-up last day deadline", type="Other")
    links = card(get("/edit?id=%d" % far["Made-up last day deadline"])[0])[1]
    ok("... and once it is corrected to Thursday 31 December 2026 its four buttons are there",
       item(far["Made-up last day deadline"])["date"] == "2026-12-31" and dt.date(2026, 12, 31).strftime("%A") == "Thursday"
       and [date for _, _, date, _ in links] == ["2027-01-07", "2027-01-14", "2027-01-21", "2027-01-28"], links)
    code, page, landed = fetch("/add", date="0001-01-05", ref="123424.001", text="Made-up year 1 trial", type="Trial")
    ok("a trial dated 5 January of the year 1 by mistake: it is added and the page that follows opens, with no hearing fee "
       "deadline offered, because there is no date 28 days earlier",
       code == 200 and "offer=" in landed and "msg=Added." in landed and "Made-up year 1 trial" in page
       and "Add the hearing fee deadline too?" not in page, (code, landed))
    code, page, landed = fetch("/add", date="2027-04-14", ref="123425.001", text="Made-up trial", type="Trial")
    ok("an ordinary trial is still offered its hearing fee deadline: 28 days before Wednesday 14 April 2027 is Wednesday 17 March 2027",
       code == 200 and "Add the hearing fee deadline too?" in page and "28 days earlier is <b>Wed 17.03.27</b>." in page
       and dt.date(2027, 4, 14) - dt.date(2027, 3, 17) == dt.timedelta(days=28)
       and dt.date(2027, 4, 14).strftime("%A") == "Wednesday" == dt.date(2027, 3, 17).strftime("%A"), (code, landed))
    # Until December 2026 the deadline offered said only "Pay hearing fee". The owner chose these words, which fit
    # on one line of the display and of a TV: "Pay hearing fee + complete Hearing Readiness checks" was cut off.
    offer = re.search(r'<form class="card offer".*?</form>', page, re.S).group(0)
    filled = {k: html.unescape(v) for k, v in re.findall(r'<input[^>]* name="(date|ref|text)" value="([^"]*)"', offer)}
    ok("the deadline offered is filled in as Hearing fee + Readiness checks",
       filled == {"date": "2027-03-17", "ref": "123425.001", "text": "Hearing fee + Readiness checks"}, filled)
    code, page, landed = fetch("/add", type="Court fee", **filled)
    ok("... and accepting it saves it with those words in full, under Court fee",
       code == 200 and [(i["date"], i["text"], i["type"]) for i in json.load(open(DATA + "/deadlines.json"))["items"]
                        if i["ref"] == "123425.001" and i["type"] == "Court fee"]
       == [("2027-03-17", "Hearing fee + Readiness checks", "Court fee")], landed)
    # the words offered must be readable on a display: the end of a longer wording is cut off and shown as "..."
    wording = filled["text"]
    os.makedirs(WORK + "/fits")
    fits = board.Store(WORK + "/fits/deadlines.json")
    monday = dt.date(2026, 12, 14)
    for n in (0, 1, 3, 9, 37):                            # today, the next working day, this week, next week, later
        fits.add("Test", monday + dt.timedelta(days=n), "123426.001", wording, "Court fee")
    drawn, real = [], board.Pen.fit
    board.Pen.fit = lambda self, text, sizes, room: drawn.append((text, real(self, text, sizes, room)[0])) or real(self, text, sizes, room)
    try:
        screen = dict(board.screen_of(dict(kind="e1002")), title="All deadlines")
        board.Board(fits, dict(font="Terminus"), today=monday).png(1, "device", "", False, False, screen, "white")
    finally:
        board.Pen.fit = real
    ok("... and those words are drawn in full on the reTerminal E1002, however soon the deadline is",
       [got for text, got in drawn if text == wording] == [wording] * 5, drawn)
finally:
    app.terminate()
    app.wait()
text = open(DATA + "/app.log").read()
ok("the app's log has no errors", kit.STARTING in text and "Traceback" not in text, text[-600:])

# =====================================================================================================
print("PART 5: in a browser")
from playwright.sync_api import sync_playwright          # noqa: E402

DATA = WORK + "/browser"
rig.make(DATA, editors=("nico",))
LIST = DATA + "/deadlines.json"
app = rig.start(DATA, DISPLAY, PAGE)
BOX, SAYS = "#extend input[name=date]", "#extend-says"
try:
    FID = [i for i in saved()["items"] if i["text"] == "Exchange witness statements"][0]["id"]
    as_it_was = open(LIST, "rb").read()
    with sync_playwright() as p:
        browser = kit.launch(p)
        errors, asked = [], []
        ctx = browser.new_context(viewport={"width": 1100, "height": 900}, extra_http_headers={"X-Remote-User-Name": "nico"})
        page = ctx.new_page()
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("request", lambda r: asked.append(r.url))
        page.goto(URL + "/edit?id=%d" % FID)
        buttons = page.locator("#extend a[data-date]")
        ok("the page shows the four buttons in order, and no note yet",
           [b.strip() for b in buttons.all_inner_texts()] == ["7 days", "14 days", "21 days", "28 days"]
           and all(buttons.nth(k).is_visible() for k in range(4)) and not page.locator(SAYS).is_visible()
           and page.input_value(BOX) == "")
        del asked[:]
        buttons.nth(1).click()
        ok("14 days fills the date box in on the spot and says which day it is",
           page.input_value(BOX) == FRIDAY[14][0] and page.inner_text(SAYS) == FRIDAY[14][1] and page.locator(SAYS).is_visible())
        ok("... without leaving the page or asking the app for anything, and nothing is recorded yet",
           page.url == URL + "/edit?id=%d" % FID and asked == [] and open(LIST, "rb").read() == as_it_was, (page.url, asked))
        seen = []
        for k, n in enumerate((7, 14, 21, 28)):
            buttons.nth(k).click()
            seen.append((page.input_value(BOX), page.inner_text(SAYS)))
        ok("each of the four fills in its own date, and choosing another replaces the one before", seen == [FRIDAY[n] for n in (7, 14, 21, 28)], seen)
        page.fill(BOX, "2027-02-03")
        ok("a date typed by hand afterwards takes the note away, since it no longer describes the date",
           page.input_value(BOX) == "2027-02-03" and page.inner_text(SAYS) == "" and not page.locator(SAYS).is_visible())
        buttons.nth(2).focus()
        page.keyboard.press("Enter")
        ok("a button works from the keyboard as well", page.input_value(BOX) == FRIDAY[21][0] and page.inner_text(SAYS) == FRIDAY[21][1]
           and page.url == URL + "/edit?id=%d" % FID)
        with page.expect_navigation():
            page.click("#extend button")
        now = [i for i in saved()["items"] if i["id"] == FID][0]
        ok("Extend then records the date in the box", "Extension recorded." in page.inner_text(".msg") and now["date"] == FRIDAY[21][0]
           and now["orig"] == "2026-12-18", (page.url, now))

        phone = browser.new_context(viewport={"width": 390, "height": 800}, extra_http_headers={"X-Remote-User-Name": "nico"}).new_page()
        phone.on("pageerror", lambda e: errors.append(str(e)))
        phone.goto(URL + "/edit?id=%d" % FID)
        boxes = [phone.locator("#extend a[data-date]").nth(k).bounding_box() for k in range(4)]
        ok("on a phone the four buttons all fit within the screen", all(b and b["x"] >= 0 and b["x"] + b["width"] <= 390 for b in boxes), boxes)
        phone.locator("#extend a[data-date]").nth(3).click()
        ok("... and work there", phone.input_value(BOX) == "2027-02-05" and "Fri 5 February 2027, which is 28 days after" in phone.inner_text(SAYS),
           (phone.input_value(BOX), phone.inner_text(SAYS)))

        plain = browser.new_context(viewport={"width": 1100, "height": 900}, java_script_enabled=False,
                                    extra_http_headers={"X-Remote-User-Name": "nico"}).new_page()
        plain.goto(URL + "/edit?id=%d" % FID)
        plain.locator("#extend a[data-date]").nth(0).click()
        plain.wait_for_url("**/edit?id=%d&by=7" % FID)
        filled = plain.locator(BOX).get_attribute("value")
        ok("with scripts off, a button brings the page back with its date filled in and the note beneath",
           filled == "2027-01-15" and "Filled in Fri 15 January 2027, which is 7 days after the date now due." in plain.inner_text(SAYS), filled)
        plain.click("#extend button")
        plain.wait_for_url("**/?msg=*")
        now = [i for i in saved()["items"] if i["id"] == FID][0]
        ok("... and Extend records it", now["date"] == "2027-01-15" and now["orig"] == "2026-12-18", now)
        ok("no page raised a script error", not errors, errors[:3])
        browser.close()
finally:
    app.terminate()
    app.wait()
text = open(DATA + "/app.log").read()
ok("the app's log has no errors after the browser", "Traceback" not in text, text[-600:])
checks.finish()
