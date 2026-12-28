"""Tests for app 1.4: two tag colours for each type, the new types, families, the changelog,
and an update from a list made by version 1.3.  Run:  python3 tests/test_1_4_types.py
"""
import datetime as dt
import importlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.parse
import urllib.request

import kit

APP = kit.APP
OLD = kit.old_app("1.3.0")
WORK = kit.work("test-1-4")
PASS, FAIL = [], []


def ok(label, cond, detail=""):
    (PASS if cond else FAIL).append(label)
    print(("  ok    " if cond else "  FAIL  ") + label + ((" -> " + str(detail)) if detail and not cond else ""))


def run_old(code, data):
    """Run a few lines against the version 1.3 app, in its own process."""
    env = dict(os.environ, BOARD_DATA=data, PYTHONPATH=OLD)
    r = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True)
    if r.returncode:
        raise SystemExit("version 1.3 helper failed:\n" + r.stderr)
    return r.stdout


# ------------------------------------------------------------------ a list as version 1.3 leaves it
data13 = os.path.join(WORK, "from13")
os.makedirs(data13)
run_old('''
import board, datetime as dt, json, os
s = board.Store(os.path.join(os.environ["BOARD_DATA"], "deadlines.json"))
day = dt.date(2026, 12, 3)
rows = [(0, "123453.001", "Trial (1 day)", "Trial"), (0, "123454.001", "File directions questionnaire", "Directions Questionnaire"),
        (2, "123455.001", "Pay hearing fee", "Court fee"), (4, "123457.001", "Exchange witness statements", "Witness statements"),
        (6, "123458.001", "Serve medical report", "Medical"), (9, "123459.001", "Limitation expires", "Limitation"),
        (12, "123460.001", "Agree locus plans", "Agree locus plans"), (15, "123461.001", "Hire invoice due", "Hire"),
        (20, "123462.001", "CCMC", "CCMC hearing"), (25, "123463.001", "Serve defence", "Defence")]
for days, ref, text, kind in rows:
    s.add("Test", day + dt.timedelta(days=days), ref, text, kind)
# the firm has made its own changes: a colour, a label, a type of its own, and one standard type removed
types = {t["name"]: t for t in s.data["types"]}
types["Hire"]["colour"] = "Red"
types["Disclosure"]["label"] = "Disclose"
s.data["types"].insert(3, dict(name="Costs budget", family="Defence and directions", colour="Outlined", label="Budget"))
s.data["types"] = [t for t in s.data["types"] if t["name"] != "Joint report"]
s.data["dashboards"] = [
    dict(key="hearings", name="Trials and hearings", types=["Trial", "CCMC hearing", "Application hearing", "Other hearing"]),
    dict(key="trial_only", name="Trials", types=["Trial"]),
    dict(key="directions", name="Directions", types=["Defence", "Directions Questionnaire", "Costs budget", "Disclosure"]),
    dict(key="defence_only", name="Defences", types=["Defence"]),
]
s.save()
print(len(s.data["types"]))
''', data13)
before = json.load(open(os.path.join(data13, "deadlines.json")))
ok("1.3 list made: 19 types, one colour each", len(before["types"]) == 19 and "fill" not in before["types"][0])

os.environ["BOARD_DATA"] = data13
sys.path.insert(0, APP)
board = importlib.import_module("board")

print("PART 1: colours")
T = board.tag_colours
ok("Outlined becomes white with a black outline", T(dict(colour="Outlined")) == ("White", "Black"))
ok("a solid colour stays solid", T(dict(colour="Green")) == ("Green", "Green"))
ok("no colour at all: white with a black outline", T({}) == ("White", "Black"))
ok("small letters are understood", T(dict(colour="yellow")) == ("Yellow", "Yellow"))
ok("nonsense colour: white with a black outline", T(dict(colour="Magenta")) == ("White", "Black"))
ok("two colours are kept", T(dict(fill="White", edge="Blue")) == ("White", "Blue"))
ok("two colours win over the old one", T(dict(fill="Black", edge="Yellow", colour="Red")) == ("Black", "Yellow"))
ok("no outline given: solid", T(dict(fill="Red", edge="")) == ("Red", "Red"))
ok("white on white gets a black outline", T(dict(fill="White", edge="White")) == ("White", "Black"))
ok("old single colour kept for older versions", board.new_type("a", "b", "White", "Blue", "c")["colour"] == "Outlined"
   and board.new_type("a", "b", "Green", "Blue", "c")["colour"] == "Green")
ok("version numbers agree",
   board.VERSION == kit.VERSION and 'version: "%s"' % kit.VERSION in open(os.path.join(APP, "../config.yaml")).read()
   and board.read_changes().split("## ")[1].startswith(kit.VERSION + " ("))

print("PART 2: the update from 1.3")
store = board.Store(os.path.join(data13, "deadlines.json"))
names = store.type_names()
types = {t["name"]: t for t in store.data["types"]}
ok("five types added: 24 in all", len(names) == 24, len(names))
ok("every type has both colours", all(t["fill"] in board.TAG_COLOURS and t["edge"] in board.TAG_COLOURS
                                       for t in store.data["types"]))
ok("existing solid types look the same", (types["Defence"]["fill"], types["Defence"]["edge"]) == ("Green", "Green")
   and (types["Trial"]["fill"], types["Trial"]["edge"]) == ("Black", "Black"))
ok("existing outlined types look the same", (types["Other"]["fill"], types["Other"]["edge"]) == ("White", "Black"))
ok("the firm's own colour is kept", (types["VD/Hire"]["fill"], types["VD/Hire"]["edge"]) == ("Red", "Red"))
ok("the firm's own label is kept", types["Disclosure"]["label"] == "Disclose")
ok("the firm's own type is kept", (types["Costs budget"]["fill"], types["Costs budget"]["edge"]) == ("White", "Black"))
ok("a type the firm removed stays removed", "Joint report" not in names)
ok("Pre-issue types come first", names[:2] == ["Liability decision time", "Portal deadline"], names[:3])
ok("Pre-issue family and colours", types["Portal deadline"]["family"] == "Pre-issue"
   and (types["Liability decision time"]["fill"], types["Liability decision time"]["edge"]) == ("White", "Blue"))
ok("Court deadline is green and sits after Directions Questionnaire",
   (types["Court deadline"]["fill"], types["Court deadline"]["edge"]) == ("Green", "Green")
   and names.index("Court deadline") == names.index("Directions Questionnaire") + 1)
ok("the two hearings sit with the hearings, before Other hearing",
   names.index("Stage 3 hearing") == names.index("Application hearing") + 1
   and names.index("OIC hearing") == names.index("Stage 3 hearing") + 1
   and names.index("Other hearing") == names.index("OIC hearing") + 1, names)
ok("the hearings are black like the others", types["Stage 3 hearing"]["fill"] == "Black"
   and types["OIC hearing"]["label"] == "OIC hearing" and types["Stage 3 hearing"]["family"] == "Trial and hearings")
dash = {d["key"]: d["types"] for d in store.data["dashboards"]}
ok("dashboard with every hearing type gets both new hearings",
   "Stage 3 hearing" in dash["hearings"] and "OIC hearing" in dash["hearings"])
ok("dashboard with only Trial is left alone", dash["trial_only"] == ["Trial"])
ok("dashboard with every Defence and directions type gets Court deadline", "Court deadline" in dash["directions"])
ok("dashboard with only Defence is left alone", dash["defence_only"] == ["Defence"])
ok("no dashboard gets the Pre-issue types", not any("Portal deadline" in d or "Liability decision time" in d
                                                    for d in dash.values()))
last = store.data["history"][-1]["what"]
ok("History says what was added and where", "Stage 3 hearing (also put on the dashboard Trials and hearings)" in last
   and "Court deadline (also put on the dashboard Directions)" in last and "Liability decision time;" in last, last)
store.data["types"] = [t for t in store.data["types"] if t["name"] != "Portal deadline"]
store.save()
again = board.Store(os.path.join(data13, "deadlines.json"))
ok("a second start adds nothing more, and a removed new type stays removed",
   len(again.type_names()) == 23 and len(again.data["history"]) == len(store.data["history"]))
saved = json.load(open(os.path.join(data13, "deadlines.json")))
ok("the file still carries the old single colour for older versions",
   all("colour" in t for t in saved["types"]) and {t["name"]: t["colour"] for t in saved["types"]}["Other"] == "Outlined")
r = subprocess.run([sys.executable, "-c", "import board, os; s = board.Store(os.path.join(os.environ['BOARD_DATA'], "
                    "'deadlines.json')); b = board.Board(s, {}); print(len(b.view()['rows']), len(b.png(1, 'device')))"],
                   env=dict(os.environ, BOARD_DATA=data13, PYTHONPATH=OLD), capture_output=True, text=True)
ok("version 1.3 can still open the file and draw it (going back is safe)", r.returncode == 0 and r.stdout.startswith("10 "),
   r.stderr[-300:])

fresh = board.Store(os.path.join(WORK, "fresh.json"))
ok("a new installation starts with the 24 standard types in order",
   fresh.type_names() == [row[0] for row in board.DEFAULT_TYPES] and len(fresh.type_names()) == 24)

print("PART 3: the picture")
# the day this list was written for, so that the test does not depend on the day it is run
b = board.Board(again, dict(office_days=["mon", "tue", "wed", "thu", "fri", "sat", "sun"]), today=dt.date(2026, 12, 3))
again.add("Test", dt.date(2027, 2, 1), "123499.001", "Insurer's liability decision", "Liability decision time")
again.add("Test", dt.date(2027, 2, 2), "123498.001", "Stage 3 hearing", "Stage 3 hearing")
again.add("Test", dt.date(2027, 2, 3), "123497.001", "Unless order: schedule", "Court deadline")
v = b.view()
ok("the view knows each type's two inks and label", v["types"]["Liability decision time"] == ("paper", "blue", "Liability")
   and v["types"]["Court deadline"] == ("green", "green", "Court") and v["tag_outline"] == 2)
from PIL import Image


def tag_pixels(view, type_name, palette="device"):
    """Three pixels of the tag on the row of that type: the corner, one pixel in, and two pixels in."""
    img = board.draw_page(view, 1, palette)
    y = board.HEADER_H
    for r in view["pages"][0]:
        t = board.TIERS[board.tier_of(r["date"], view["today"], view["week_days"])]
        if r["type"] == type_name:
            top = y + t["row"] // 2 + 1 - t["tag_h"] // 2
            return [img.getpixel((board.TAG_X + n, top + n)) for n in (0, 1, 2, 3)], img
        y += t["row"]
    raise SystemExit("type not on page 1: " + type_name)


ink = board.INKS["device"]
px, img = tag_pixels(v, "Liability decision time")
img.save(os.path.join(WORK, "page1_device.png"))
board.draw_page(v, 1, "preview").save(os.path.join(WORK, "page1_preview.png"))
ok("white tag, blue outline, 2 pixels thick", px == [ink["blue"], ink["blue"], ink["paper"], ink["paper"]], px)
px, _ = tag_pixels(v, "Stage 3 hearing")
ok("solid black tag", px == [ink["black"]] * 4, px)
px, _ = tag_pixels(v, "Agree locus plans")
# In 1.3 this type had a white tag with a black outline. The one-off change of 1.5 put it with the Defence and
# directions family, in solid green, for an installation that had not changed it itself.
ok("Agree locus plans, outlined in 1.3, has been solid green since the one-off change of 1.5", px == [ink["green"]] * 4, px)
version = v["version"]
b.opt["tag_outline"] = 3
v3 = b.view()
px, _ = tag_pixels(v3, "Liability decision time")
ok("outline setting of 3 pixels is drawn", px == [ink["blue"]] * 3 + [ink["paper"]], px)
ok("changing the outline setting makes the displays redraw", v3["version"] != version)
b.opt["tag_outline"] = 1
px, _ = tag_pixels(b.view(), "Liability decision time")
ok("outline setting of 1 pixel is drawn", px == [ink["blue"], ink["paper"], ink["paper"], ink["paper"]], px)
b.opt["tag_outline"] = 9
ok("a setting out of range is held to 4", b.view()["tag_outline"] == 4)
b.opt["tag_outline"] = 2
types = {t["name"]: t for t in again.data["types"]}
types["Court deadline"].update(board.new_type("Court deadline", "Defence and directions", "Green", "Yellow", "Court"))
v2 = b.view()
px, img = tag_pixels(v2, "Court deadline")
ok("green tag with a yellow outline", px == [ink["yellow"], ink["yellow"], ink["green"], ink["green"]], px)
ok("changing a type's outline makes the displays redraw", v2["version"] != version)
colours = {c for _, c in img.getcolors(maxcolors=100000)}
ok("the picture uses only the six inks", colours <= set(ink.values()), colours - set(ink.values()))
card = board.card_markdown(v2)
ok("card: one square for a solid tag, two for a tag whose outline is another colour",
   "\U0001F7E9\U0001F7E8 Court deadline" in card and "⬛ Stage 3 hearing" in card
   and "⬜\U0001F7E6 Liability decision time" in card and "\U0001F7E9 Agree locus plans" in card
   and "\U0001F7E9\U0001F7E9 Agree locus plans" not in card, [line for line in card.splitlines() if "locus" in line or "Liability" in line])
tv = board.tv_data(b, "")
row = [r for r in tv["rows"] if r["label"] == "Court"][0]
ok("TV rows carry both colours, the old one too, and the app version",
   (row["fill"], row["edge"], row["colour"]) == ("green", "yellow", "green") and tv["app"] == kit.VERSION
   and [r for r in tv["rows"] if r["label"] == "Liability"][0]["colour"] == "outline")

print("PART 4: Excel")
from openpyxl import load_workbook
name, blob = board.export_workbook(b, "Test")
open(os.path.join(WORK, "export.xlsx"), "wb").write(blob)
wb = load_workbook(io.BytesIO(blob))
head = [c.value for c in wb["Types"][1][:5]]
ok("Types sheet has Background and Outline columns", head == ["Type", "Family", "Background", "Outline", "Short label"], head)
rows = {r[0].value: [c.value for c in r[:5]] for r in wb["Types"].iter_rows(min_row=2) if r[0].value}
ok("Types sheet lists both colours", rows["Court deadline"] == ["Court deadline", "Defence and directions", "Green", "Yellow", "Court"]
   and rows["Other"][2:4] == ["White", "Black"], rows["Court deadline"])
ok("Deadlines sheet has the 13 live rows", sum(1 for r in wb["Deadlines"].iter_rows(min_row=2, max_col=1) if r[0].value) == 13)
# a new type typed into the next empty row of the Types sheet, in the new layout
ws = wb["Types"]
nxt = max(r for r in range(2, 60) if ws.cell(row=r, column=1).value) + 1
for col, value in enumerate(("Part 36 offer", "Offers", "yellow", "RED", "Part 36"), start=1):
    ws.cell(row=nxt, column=col, value=value)
for col, value in enumerate(("Appeal", "Appeals", "Blue", None, "Appeal"), start=1):
    ws.cell(row=nxt + 1, column=col, value=value)
dw = wb["Deadlines"]
free = max(r for r in range(2, 400) if dw.cell(row=r, column=1).value) + 1
for col, value in enumerate((dt.date(2027, 3, 1), "123501.001", "Part 36 offer expires", "Part 36 offer"), start=1):
    dw.cell(row=free, column=col, value=value)
buf = io.BytesIO()
wb.save(buf)
worked, msg = board.import_workbook(b, "Test", buf.getvalue(), "edited.xlsx")
types = {t["name"]: t for t in again.data["types"]}
ok("import of the new layout adds a type with two colours", worked and (types["Part 36 offer"]["fill"],
   types["Part 36 offer"]["edge"], types["Part 36 offer"]["family"]) == ("Yellow", "Red", "Offers"), msg)
ok("import: no outline given means a solid tag", (types["Appeal"]["fill"], types["Appeal"]["edge"]) == ("Blue", "Blue"))
ok("import adds the new deadline only", "1 deadline" in msg and len(again.live()) == 14, msg)
# a workbook exported by version 1.3 (one Screen colour column), with a new type typed in
old_file = os.path.join(WORK, "from13.xlsx")
run_old('''
import board, os, io
from openpyxl import load_workbook
s = board.Store(os.path.join(os.environ["BOARD_DATA"], "old.json"))
b = board.Board(s, {})
name, blob = board.export_workbook(b, "Test", blank=True)
wb = load_workbook(io.BytesIO(blob))
ws = wb["Types"]
print([c.value for c in ws[1][:4]])
row = max(r for r in range(2, 60) if ws.cell(row=r, column=1).value) + 1
for col, value in enumerate(("Inquest", "Inquests", "Blue", "Inquest"), start=1):
    ws.cell(row=row, column=col, value=value)
for col, value in enumerate(("Mediation", "ADR", "Outlined", "Mediation"), start=1):
    ws.cell(row=row + 1, column=col, value=value)
import datetime as dt
d = wb["Deadlines"]
for col, value in enumerate((dt.date(2027, 4, 1), "123502.001", "Inquest hearing", "Inquest"), start=1):
    d.cell(row=2, column=col, value=value)
wb.save("%s")
''' % old_file, WORK)
worked, msg = board.import_workbook(b, "Test", open(old_file, "rb").read(), "from13.xlsx")
types = {t["name"]: t for t in again.data["types"]}
ok("a workbook from version 1.3 still imports", worked and "1 deadline" in msg, msg)
ok("its single colours are converted", (types["Inquest"]["fill"], types["Inquest"]["edge"]) == ("Blue", "Blue")
   and (types["Mediation"]["fill"], types["Mediation"]["edge"]) == ("White", "Black"))
name, blank = board.export_workbook(b, "Test", blank=True)
open(os.path.join(WORK, "blank.xlsx"), "wb").write(blank)

print("PART 5: the running app")
again.save()
live = os.path.join(WORK, "live")
shutil.copytree(data13, live)
json.dump(dict(office_days=["mon", "tue", "wed", "thu", "fri", "sat", "sun"], office_start="00:00", office_end="23:59",
               battery_minutes=60, plugged_minutes=10, week_days=7, hearing_fee_days=28, low_battery_volts=3.5,
               editors=[], keep_display_awake=False), open(os.path.join(live, "options.json"), "w"))
DISPLAY, PAGE = 18080, 18099
env = dict(os.environ, BOARD_DATA=live, BOARD_DISPLAY_PORT=str(DISPLAY), BOARD_PAGE_PORT=str(PAGE), BOARD_ALLOW_ANY="1")
env.pop("SUPERVISOR_TOKEN", None)
log = open(os.path.join(WORK, "app.log"), "w")
app = subprocess.Popen([sys.executable, "-u", os.path.join(APP, "board.py")], env=env, stdout=log, stderr=log)
WHO = {"X-Remote-User-Name": "tester"}


def get(port, path, headers=None):
    req = urllib.request.Request("http://127.0.0.1:%d%s" % (port, path), headers=headers or {})
    with urllib.request.urlopen(req, timeout=10) as r:
        return r.status, r.read()


def post(path, **fields):
    req = urllib.request.Request("http://127.0.0.1:%d%s" % (PAGE, path), method="POST",
                                 data=urllib.parse.urlencode(fields).encode(),
                                 headers=dict(WHO, **{"Content-Type": "application/x-www-form-urlencoded"}))
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.geturl()
    except urllib.error.HTTPError as exc:
        return "error %d" % exc.code


for _ in range(50):
    try:
        get(DISPLAY, "/")
        break
    except Exception:
        time.sleep(0.2)
try:
    _, home = get(PAGE, "/", WHO)
    home = home.decode()
    ok("add form lists types under their families",
       '<optgroup label="Pre-issue"><option>Liability decision time</option>' in home
       and '<optgroup label="Trial and hearings">' in home and "<option>OIC hearing</option>" in home)
    ok("every page shows the version and a link to the changes",
       kit.FOOT in home and '/changes">What changed in each version</a>' in home)
    _, page = get(PAGE, "/changes", WHO)
    page = page.decode()
    ok("changes page lists every version", all("<h2>%s" % n in page for n in (kit.VERSION, "1.6.0", "1.5.0", "1.3.0", "1.2.0", "1.1.0", "1.0.0"))
       and "<b>Two colours for each type.</b>" in page and "<code>binary_sensor.deadline_display_plugged_in</code>" in page)
    _, page = get(PAGE, "/types", WHO)
    page = page.decode()
    ok("Types page has Background and Outline", "<th>Background</th><th>Outline</th>" in page
       and '<select name="fill">' in page and '<select name="edge">' in page and 'list="families"' in page)
    _, page = get(PAGE, "/dashboards", WHO)
    page = page.decode()
    ok("Dashboards page ticks are under family headings", "<p>Pre-issue</p>" in page and "<p>Experts</p>" in page)
    _, first = get(DISPLAY, "/check?id=deadline-display&view=&fw=13&page=1&had=0&turn=0&wake=0&battery=3.95&st=0&bus=0&keys=1")
    version = first.split()[0]
    stored = json.load(open(os.path.join(live, "deadlines.json")))["types"]
    n = [t["name"] for t in stored].index("Limitation")
    where = post("/types", n=n, family="Limitation", fill="Red", edge="Yellow", label="Limitation")
    ok("a type's colours can be changed on the Types page", "msg=Type" in where, where)
    stored = {t["name"]: t for t in json.load(open(os.path.join(live, "deadlines.json")))["types"]}
    ok("both colours are saved", (stored["Limitation"]["fill"], stored["Limitation"]["edge"]) == ("Red", "Yellow"))
    _, second = get(DISPLAY, "/check?id=deadline-display&view=&fw=13&page=1&had=%s&turn=0&wake=1&battery=3.95&st=0&bus=0&keys=1" % version)
    ok("the display is told the picture has changed", second.split()[0] != version)
    where = post("/types", name="Costs hearing", family="Trial and hearings", fill="Black", edge="Yellow", label="Costs")
    stored = json.load(open(os.path.join(live, "deadlines.json")))["types"]
    ok("a new type can be added with two colours", "msg=Type" in where
       and [t for t in stored if t["name"] == "Costs hearing"][0]["edge"] == "Yellow", where)
    where = post("/types", n=n, family="Limitation", fill="Magenta", edge="Yellow", label="Limitation")
    stored = {t["name"]: t for t in json.load(open(os.path.join(live, "deadlines.json")))["types"]}
    ok("a colour the screen does not have changes nothing",
       (stored["Limitation"]["fill"], stored["Limitation"]["edge"]) == ("Red", "Yellow"), stored["Limitation"])
    where = post("/types", name="Odd one", family="Other", fill="Magenta", edge="", label="Odd")
    stored = {t["name"]: t for t in json.load(open(os.path.join(live, "deadlines.json")))["types"]}
    ok("a new type with a colour the screen does not have starts white with a black outline",
       (stored["Odd one"]["fill"], stored["Odd one"]["edge"]) == ("White", "Black"), stored.get("Odd one"))
    where = post("/add", date="2027-01-11", ref="123503.001", text="Liability decision due", type="Liability decision time")
    _, home = get(PAGE, "/", WHO)
    ok("a deadline of a new type can be added", b"Liability decision due" in home, where)
    _, png = get(DISPLAY, "/panel.png?id=deadline-display&view=&page=1&v=1")
    open(os.path.join(WORK, "live_panel.png"), "wb").write(png)
    _, tvp = get(DISPLAY, "/tv")
    ok("TV page colours tags from the two colours", b"tag.style.borderColor = INK[r.edge]" in tvp and b'"fill": "red"' in tvp
       and b'"edge": "yellow"' in tvp and b"data.app !== first.app" in tvp)
    for p in ("/completed", "/history", "/excel", "/export.xlsx", "/blank.xlsx", "/preview.png?page=1"):
        status, body = get(PAGE, p, WHO)
        ok("page %s" % p, status == 200 and len(body) > 200)
    _, hist = get(PAGE, "/history", WHO)
    ok("History records the colour change in words", b"Red background, Yellow outline" in hist)
finally:
    app.terminate()
    app.wait(timeout=5)
    log.close()
text = open(os.path.join(WORK, "app.log")).read()
ok("the log names the version and has no errors", kit.STARTING in text and "Traceback" not in text, text[-600:])

print("\n%d passed, %d failed" % (len(PASS), len(FAIL)))
if FAIL:
    print("FAILED:", FAIL)
sys.exit(1 if FAIL else 0)
