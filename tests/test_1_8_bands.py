"""Tests for app 1.8: four bands of deadlines, each with a tab of its own colour, and the next working day.

Parts 1 to 6 use the app's own functions. Part 7 talks to the running app as a browser's forms and a
display would. Part 8 drives a real browser.
Run:  python3 tests/test_1_8_bands.py      (TEST_QUICK=1 stops before LibreOffice, the running app and the browser)
"""
import datetime as dt
import glob
import io
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.parse
import urllib.request

import kit

APP = kit.APP
NOW, FOOT, STARTING = kit.VERSION, kit.FOOT, kit.STARTING     # the version under test
QUICK = bool(os.environ.get("TEST_QUICK"))                    # stop before LibreOffice, the running app and the browser
V17 = kit.old_app("1.7.0")
WORK = kit.work("mutant-1-8" if os.environ.get("TEST_APP") else "test-1-8")
os.makedirs(WORK + "/first")
os.environ["BOARD_DATA"] = WORK + "/first"
sys.path.insert(0, APP)
import yaml                                           # noqa: E402
from openpyxl import load_workbook                    # noqa: E402
from PIL import Image, ImageDraw                      # noqa: E402
import board                                          # noqa: E402
import colours                                        # noqa: E402
import workbook                                       # noqa: E402
import rig_8dec as rig                                # noqa: E402

PASS, FAIL = [], []
D = dt.date
TUE, FRI = D(2026, 12, 8), D(2026, 12, 11)            # a Tuesday, and the Friday of the same week
MON_FRI = dict(office_days=["mon", "tue", "wed", "thu", "fri"])
DEVICE = board.INKS["device"]
PAPER, BLACK, RED, YELLOW, BLUE, GREEN = (DEVICE[k] for k in ("paper", "black", "red", "yellow", "blue", "green"))


def ok(label, cond, detail=""):
    (PASS if cond else FAIL).append(label)
    print(("  ok    " if cond else "  FAIL  ") + label + ((" -> " + str(detail)[:600]) if detail and not cond else ""))


def day(base, n):
    return base + dt.timedelta(days=n)


def finish():
    print("\n%d passed, %d failed%s" % (len(PASS), len(FAIL), (": " + "; ".join(FAIL)) if FAIL else ""))
    sys.exit(1 if FAIL else 0)


def run_app(app, code, data):
    """Run a few lines against one copy of the app, in its own process."""
    env = dict(os.environ, BOARD_DATA=data, PYTHONPATH=app)
    r = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True)
    if r.returncode:
        raise SystemExit("helper failed:\n" + r.stderr)
    return r.stdout


# =====================================================================================================
print("PART 1: the next working day, and the bands")
nwd = board.next_working_day
cases = [(D(2026, 12, 8), D(2026, 12, 9), "a Tuesday: Wednesday"),
         (D(2026, 12, 11), D(2026, 12, 14), "a Friday: Monday"),
         (D(2026, 12, 12), D(2026, 12, 14), "a Saturday: Monday"),
         (D(2026, 12, 13), D(2026, 12, 14), "a Sunday: Monday"),
         (D(2026, 12, 24), D(2026, 12, 29), "Christmas Eve 2026, a Thursday: Tuesday 29th, after Christmas Day and the Boxing Day holiday"),
         (D(2026, 12, 31), D(2027, 1, 4), "New Year's Eve 2026: Monday 4 January"),
         (D(2026, 4, 2), D(2026, 4, 7), "the Thursday before Easter 2026: the Tuesday after"),
         (D(2027, 4, 30), D(2027, 5, 4), "the Friday before the early May bank holiday 2027: Tuesday"),
         (D(2027, 5, 21), D(2027, 5, 24), "an ordinary Friday in May 2027: Monday"),
         (D(2027, 5, 28), D(2027, 6, 1), "the Friday before the spring bank holiday 2027: Tuesday"),
         (D(2027, 8, 27), D(2027, 8, 31), "the Friday before the summer bank holiday 2027: Tuesday"),
         (D(2027, 12, 24), D(2027, 12, 29), "Christmas Eve 2027, a Friday: Wednesday 29th")]
for today, want, label in cases:
    got = nwd(today, MON_FRI["office_days"])
    ok("next working day after " + label, got == want and got == nwd(today), got)
known = [D(2026, 1, 1), D(2026, 4, 3), D(2026, 4, 6), D(2026, 5, 4), D(2026, 5, 25), D(2026, 8, 31), D(2026, 12, 25), D(2026, 12, 28),
         D(2027, 1, 1), D(2027, 3, 26), D(2027, 3, 29), D(2027, 5, 3), D(2027, 5, 31), D(2027, 8, 30), D(2027, 12, 27), D(2027, 12, 28),
         D(2028, 1, 3), D(2028, 4, 14), D(2028, 4, 17), D(2028, 5, 1), D(2028, 5, 29), D(2028, 8, 28), D(2028, 12, 25), D(2028, 12, 26)]
ok("the bank holidays of 2026 to 2028 are the eight standard ones of each year", board.bank_holidays(2026) == known,
   [d.isoformat() for d in board.bank_holidays(2026) if d not in known] + [d.isoformat() for d in known if d not in board.bank_holidays(2026)])
ok("no bank holiday listed is a Saturday or Sunday", all(d.weekday() < 5 for d in board.bank_holidays(2026, 12)))
six = ["mon", "tue", "wed", "thu", "fri", "sat"]
ok("an office that works Saturdays: after a Friday comes Saturday", nwd(FRI, six) == D(2026, 12, 12))
ok("an office that works every day still skips a bank holiday", nwd(D(2026, 12, 24), six + ["sun"]) == D(2026, 12, 26)
   and nwd(D(2026, 12, 27), six + ["sun"]) == D(2026, 12, 29))
ok("no office days at all, or none that are days: Monday to Friday is assumed",
   nwd(FRI, []) == nwd(FRI, None) == nwd(FRI, ["someday", 7]) == D(2026, 12, 14) and board.working_days(["Monday", " FRI "]) == {0, 4})
ok("an office that works one day a week gets that day", nwd(TUE, ["thu"]) == D(2026, 12, 10) and nwd(D(2026, 12, 10), ["thu"]) == D(2026, 12, 17))

tier = board.tier_of
bands_tue = [tier(day(TUE, n), TUE, 5, 7, nwd(TUE)) for n in range(-3, 17)]
ok("on a Tuesday: overdue and today, one day for the next working day, five for this week, seven for next week",
   bands_tue == ["today"] * 4 + ["tomorrow"] + ["week"] * 5 + ["next"] * 7 + ["later"] * 3, bands_tue)
bands_fri = [tier(day(FRI, n), FRI, 5, 7, nwd(FRI)) for n in range(-1, 19)]
ok("on a Friday the weekend and the Monday are one band, and the weeks are counted from the Monday",
   bands_fri == ["today"] * 2 + ["tomorrow"] * 3 + ["week"] * 5 + ["next"] * 7 + ["later"] * 3, bands_fri)
xmas = D(2026, 12, 24)
ok("before Christmas the band runs to Tuesday 29 December", [tier(day(xmas, n), xmas, 5, 7, nwd(xmas)) for n in (1, 4, 5, 6, 10, 11, 17, 18)]
   == ["tomorrow", "tomorrow", "tomorrow", "week", "week", "next", "next", "later"])
ok("with no day given for the next working day, it is the day after today",
   [tier(day(FRI, n), FRI, 5, 7) for n in (0, 1, 2, 6, 7, 13, 14)] == ["today", "tomorrow", "week", "week", "next", "next", "later"])
ok("either number of days can be 0, which leaves that band out",
   [tier(day(TUE, n), TUE, 0, 7, nwd(TUE)) for n in (1, 2, 8, 9)] == ["tomorrow", "next", "next", "later"]
   and [tier(day(TUE, n), TUE, 5, 0, nwd(TUE)) for n in (1, 2, 6, 7)] == ["tomorrow", "week", "week", "later"]
   and [tier(day(TUE, n), TUE, 0, 0, nwd(TUE)) for n in (0, 1, 2)] == ["today", "tomorrow", "later"])
ok("the label of a date: Today, and otherwise the day and date, with no word Tomorrow",
   [board.date_label(day(TUE, n), TUE) for n in (-4, 0, 1, 2)] == ["04.12", "Today", "Wed 09.12", "Thu 10.12"])
ok("the next working day is drawn in the largest rows, next week in the smallest",
   board.SIZE_OF == dict(today="today", tomorrow="today", week="week", next="later", later="later")
   and board.TAB_DEFAULTS == dict(today="Red", tomorrow="Red", week="Amber", next="Gold") and board.BANDS == ("today", "tomorrow", "week", "next"))
rows = [dict(date=D(2026, 12, 14)) for _ in range(12)]
ok("twelve deadlines due on the Monday fill a Friday's pages as twelve due today would",
   [len(p) for p in board.paginate(rows, FRI, 5, footer=True, tomorrow=D(2026, 12, 14))] == [9, 3]
   == [len(p) for p in board.paginate([dict(date=FRI)] * 12, FRI, 5, footer=True)]
   and [len(p) for p in board.paginate(rows, FRI, 5, footer=True)] == [11, 1])

store = board.Store(WORK + "/first/deadlines.json")
b = board.Board(store, dict(MON_FRI), today=FRI, status_path=WORK + "/first/displays.json")
ok("a new installation: five days for this week, seven for next week, tabs of red, red, amber and gold",
   (b.days("this_week_days"), b.days("next_week_days")) == (5, 7) and store.tabs() == board.TAB_DEFAULTS
   and "tabs" not in store.data and "week_tab" not in store.data and "week_days" not in board.DEFAULT_OPTIONS)
for value, want in ((0, 0), (31, 31), (40, 31), (-3, 0), ("9", 9), (None, 5), ("", 5), ("many", 5), ([], 5)):
    b.opt["this_week_days"] = value
    if b.days("this_week_days") != want:
        break
ok("a number of days that is empty or not a number falls back to its starting value, and is kept within 0 to 31",
   b.days("this_week_days") == want, (value, b.days("this_week_days")))
b.opt["this_week_days"] = 5

# =====================================================================================================
print("PART 2: the picture on a Friday")
ROWS = [(-2, "123401.001", "File directions questionnaire", "Directions Questionnaire"),
        (0, "123402.001", "Serve medical report", "Medical"),
        (1, "123403.001", "Limitation expires", "Limitation"),          # Saturday
        (3, "123402.001", "Serve medical report", "Medical"),           # Monday: the next working day
        (4, "123405.001", "Pay hearing fee", "Court fee"),               # Tuesday: this week
        (8, "123406.001", "Trial bundle to court", "Court deadline"),    # Saturday: this week
        (9, "123407.001", "Reply to defence", "Defence"),                # Sunday: next week
        (15, "123408.001", "Stage 3 hearing", "Stage 3 hearing"),        # Saturday: next week
        (16, "123409.001", "Disclosure by list", "Disclosure"),          # Sunday: later
        (40, "123410.001", "Trial (1 day)", "Trial")]
for n, ref, text, kind in ROWS:
    store.add("Test", day(FRI, n), ref, text, kind)
v = b.view()
want_bands = ["today", "today", "tomorrow", "tomorrow", "week", "week", "next", "next", "later", "later"]
ok("the screen's list knows the next working day and the bands",
   v["tomorrow"] == D(2026, 12, 14) and (v["week_days"], v["next_days"]) == (5, 7) and len(v["pages"]) == 1
   and v["tabs"] == dict(today="red", tomorrow="red", week="amber", next="gold")
   and [tier(r["date"], v["today"], v["week_days"], v["next_days"], v["tomorrow"]) for r in v["rows"]] == want_bands)
page = board.draw_page(v, 1, "device")
px = page.load()
tops, y = [], board.HEADER_H
for band in want_bands:
    tops.append(y)
    y += board.TIERS[board.SIZE_OF[band]]["row"]


def tab_of(px, n, height=None):
    """The pixels of the tab of row n, as {(x, y): colour}."""
    height = height or board.TIERS[board.SIZE_OF[want_bands[n]]]["row"]
    return {(x, yy): px[x, yy] for yy in range(tops[n] + 1, tops[n] + height) for x in range(board.TAB_W)}


def solid(px, n, colour):
    return set(tab_of(px, n).values()) == {colour}


def chequer(px, n, first, second):
    return all(c == (second if (x + yy) % 2 else first) for (x, yy), c in tab_of(px, n).items())


def one_in_four(px, n, main, other):
    return all(c == (other if x % 2 == 0 and yy % 2 == 0 else main) for (x, yy), c in tab_of(px, n).items())


ok("the page is drawn in the six pure inks, with no stand-in colour left", {c for _, c in page.getcolors(1 << 20)} <= set(DEVICE.values()))
ok("overdue, today, the Saturday and the Monday all have a solid red tab", all(solid(px, n, RED) for n in range(4)))
ok("this week's tabs are amber: red and yellow in a chequer", chequer(px, 4, RED, YELLOW) and chequer(px, 5, RED, YELLOW))
ok("next week's tabs are gold: yellow with one pixel in four red", one_in_four(px, 6, YELLOW, RED) and one_in_four(px, 7, YELLOW, RED))
ok("later deadlines have no tab", solid(px, 8, PAPER) and solid(px, 9, PAPER))
ok("the rows are 46, 36 and 30 pixels high as their bands say: the first row line of each is where it should be",
   all(px[board.MARGIN, tops[n]] == BLACK and px[board.MARGIN + 1, tops[n]] == PAPER for n in range(1, len(tops))))
pen = board.Pen(ImageDraw.Draw(Image.new("RGB", (8, 8))), board.STYLES["terminus"])
slot_end = int(board.MARGIN + pen.width("Today", 28) + 14)          # where the case reference starts in a large row
tag_x = 800 - 12 - board.TAG_W


def inked(px, n, x0, x1):
    """The rows of pixels of row n that hold any ink between two columns, as numbers counted from the row's top."""
    height = board.TIERS[board.SIZE_OF[want_bands[n]]]["row"]
    return [yy - tops[n] for yy in range(tops[n] + 1, tops[n] + height) if any(px[x, yy] != PAPER for x in range(x0, x1))]


def stacked(px, n, slot):
    """Whether row n's date is two lines of black lettering, one above the other, that stop short of the reference."""
    lines = inked(px, n, board.MARGIN, slot - 8)
    gaps = [i for i in range(1, len(lines)) if lines[i] != lines[i - 1] + 1]
    right = max((x for x in range(board.MARGIN, slot) for yy in range(tops[n] + 1, tops[n] + 46) if px[x, yy] != PAPER), default=0)
    black = {px[x, yy] for x in range(board.MARGIN, slot - 8) for yy in range(tops[n] + 1, tops[n] + 46)} == {PAPER, BLACK}
    return (len(gaps) == 1 and lines[gaps[0]] - lines[gaps[0] - 1] >= 3 and lines[0] >= 4 and lines[-1] <= 42
            and right < slot - 8 and black)


ok("a deadline due on the Saturday or the Monday shows its day above its date, in two lines of black lettering",
   stacked(px, 2, slot_end) and stacked(px, 3, slot_end), (inked(px, 3, board.MARGIN, slot_end - 8), slot_end))
ok("... and one due today still says Today on one line", len(inked(px, 1, board.MARGIN, slot_end - 8)) >= 14
   and not stacked(px, 1, slot_end))
mon = page.crop((board.MARGIN, tops[3] + 1, slot_end - 8, tops[3] + 46))
sat = page.crop((board.MARGIN, tops[2] + 1, slot_end - 8, tops[2] + 46))
ok("the Saturday's and the Monday's dates are different pictures", mon.tobytes() != sat.tobytes())
same = [page.crop((slot_end - 2, tops[n] + 1, 800, tops[n] + 46)).tobytes() for n in (1, 3)]
ok("from the case reference to the tag, a row due on the Monday is drawn exactly as the same deadline due today", same[0] == same[1])
ok("the overdue date is still red, in the large lettering on one line",
   RED in {px[x, yy] for x in range(board.MARGIN, slot_end - 14) for yy in range(tops[0] + 1, tops[0] + 46)}
   and not stacked(px, 0, slot_end))
soft = board.draw_page(v, 1, "preview")
like = board.INKS["preview"]
ok("the likeness for a web page shows amber and gold as their blends",
   {colours.blend(like["red"], like["yellow"], 2), colours.blend(like["yellow"], like["red"], 1)}
   <= {c for _, c in soft.getcolors(1 << 20)} and soft.getpixel((3, tops[4] + 10)) == colours.blend(like["red"], like["yellow"], 2)
   and soft.getpixel((3, tops[6] + 10)) == colours.blend(like["yellow"], like["red"], 1) and soft.getpixel((3, tops[2] + 10)) == like["red"])

version = v["version"]
store.data["tabs"] = dict(today="Blue", tomorrow="Purple", week="Grey", next="Teal")
v2 = b.view()
px2 = board.draw_page(v2, 1, "device").load()
ok("each of the four tabs takes the colour chosen for it, plain or mixed, and the displays are told to redraw",
   v2["version"] != version and solid(px2, 0, BLUE) and solid(px2, 1, BLUE) and chequer(px2, 2, RED, BLUE) and chequer(px2, 3, RED, BLUE)
   and chequer(px2, 4, BLACK, PAPER) and chequer(px2, 6, BLUE, GREEN) and solid(px2, 8, PAPER))
for bad in ("White", "Magenta", "", None, 7, ["Red"]):
    store.data["tabs"] = dict(today=bad, tomorrow=bad, week=bad, next=bad)
    if store.tabs() != board.TAB_DEFAULTS:
        break
ok("white, or anything that is not a colour, falls back to the colour the tab starts with", store.tabs() == board.TAB_DEFAULTS, bad)
store.data["tabs"] = "nonsense"
ok("... and so does a tabs entry that is not a list of colours at all", store.tabs() == board.TAB_DEFAULTS and b.view()["version"] == version)
store.data.pop("tabs")
b.opt["this_week_days"] = 3
v3 = b.view()
ok("changing a number of days changes the picture's version and the bands",
   v3["version"] != version and tier(day(FRI, 8), FRI, v3["week_days"], v3["next_days"], v3["tomorrow"]) == "next")
b.opt["this_week_days"] = 5
b.opt["office_days"] = six
v4 = b.view()
ok("changing the Office days moves the next working day, and the displays redraw",
   v4["tomorrow"] == D(2026, 12, 12) and v4["version"] != version
   and [tier(r["date"], FRI, 5, 7, v4["tomorrow"]) for r in v4["rows"]][2:5] == ["tomorrow", "week", "week"])
b.opt["office_days"] = MON_FRI["office_days"]

for kind in ("e1001", "trmnl"):
    screen = dict(board.screen_of(dict(kind=kind)), title="x")
    img = board.draw_page(b.view("", False, screen), 1, "device", screen)
    mono = img.load()
    stripes = lambda n, step: [mono[3, tops[n] + 2 + i] == BLACK for i in range(2 * step)]       # noqa: E731
    ok("%s, black and white: black tabs to the next working day, close stripes for this week, wider apart for next week" % kind,
       {c for _, c in img.getcolors(1 << 20)} == {PAPER, BLACK} and all(solid(mono, n, BLACK) for n in range(4))
       and stripes(4, 4) == [True, True, False, False] * 2 and stripes(6, 8) == [True, True] + [False] * 6 + [True, True] + [False] * 6
       and solid(mono, 8, PAPER), (stripes(4, 4), stripes(6, 8)))
    ok("%s: the date of the Monday is stacked there too, and the overdue date is white on black" % kind,
       stacked(mono, 3, slot_end) and mono[board.MARGIN - 3, tops[0] + 24] == BLACK)
screen = dict(board.screen_of(dict(kind="epaper", inks="bwr")), title="x")
bwr = board.draw_page(b.view("", False, screen), 1, "device", screen).load()
ok("a black, white and red screen: red tabs to the next working day, striped tabs for the weeks, which need yellow",
   solid(bwr, 1, RED) and solid(bwr, 3, RED) and [bwr[3, tops[4] + 2 + i] == BLACK for i in range(4)] == [True, True, False, False]
   and [bwr[3, tops[6] + 2 + i] == BLACK for i in range(8)] == [True, True] + [False] * 6)
screen = dict(board.screen_of(dict(kind="epaper", inks="bwry")), title="x")
bwry = board.draw_page(b.view("", False, screen), 1, "device", screen).load()
ok("a black, white, red and yellow screen has every tab in its own colour", solid(bwry, 3, RED) and chequer(bwry, 4, RED, YELLOW)
   and one_in_four(bwry, 6, YELLOW, RED))
store.data["tabs"] = dict(today="Yellow", tomorrow="Light green")
screen = dict(board.screen_of(dict(kind="e1001")), title="x")
mono = board.draw_page(b.view("", False, screen), 1, "device", screen).load()
ok("a tab colour the screen cannot draw is never left blank: today's and the next working day's are black",
   solid(mono, 1, BLACK) and solid(mono, 3, BLACK))
six_px = board.draw_page(b.view(), 1, "device").load()
ok("... and on the six-colour screen they are the colours chosen", solid(six_px, 1, YELLOW) and chequer(six_px, 3, GREEN, PAPER))
store.data.pop("tabs")
screen = dict(board.screen_of(dict(kind="e1004")), title="x")
big = board.draw_page(b.view("", False, screen), 1, "device", screen)
bpx = big.load()
ok("a screen enlarged twice: the tabs are twice the size, and the mixed ones are laid at the screen's own pixels",
   big.size == (1600, 1200) and all(bpx[x, yy] == RED for x in range(24) for yy in range(2 * tops[3] + 2, 2 * tops[3] + 90))
   and all(bpx[x, yy] == (YELLOW if (x + yy) % 2 else RED) for x in range(24) for yy in range(2 * tops[4] + 2, 2 * tops[4] + 70))
   and all(bpx[x, yy] == (RED if x % 2 == 0 and yy % 2 == 0 else YELLOW) for x in range(24) for yy in range(2 * tops[6] + 2, 2 * tops[6] + 58)))
b.opt["font"] = "DejaVu"
dv = b.view()
dpx = board.draw_page(dv, 1, "device").load()
dpen = board.Pen(ImageDraw.Draw(Image.new("RGB", (8, 8))), board.STYLES["dejavu"])
dslot = int(board.MARGIN + dpen.width("Today", 23) + 14)
ok("in the DejaVu lettering the day and date are stacked as well, clear of the reference",
   dv["style"] == "dejavu" and stacked(dpx, 3, dslot) and stacked(dpx, 2, dslot) and solid(dpx, 3, RED), inked(dpx, 3, board.MARGIN, dslot - 8))
b.opt["font"] = "Terminus"

# =====================================================================================================
print("PART 3: what must not change")
MAKE = '''
import board, datetime as dt, json, os, sys
board.Board.now = lambda self: dt.datetime(2026, 12, 8, 9, 30)       # the top bar says when the list changed
store = board.Store(os.path.join(os.environ["BOARD_DATA"], "deadlines.json"))
today = dt.date(2026, 12, 8)
for n, ref, text, kind in [(-3, "123401.001", "File directions questionnaire", "Directions Questionnaire"),
                           (0, "123402.001", "Trial (1 day)", "Trial"), (0, "123403.001", "Stage 2 pack: response due", "Portal deadline"),
                           (2, "123404.001", "Serve medical report", "Medical"), (3, "123405.001", "Pay hearing fee", "Court fee"),
                           (6, "123406.001", "Exchange witness statements", "Witness statements"),
                           (14, "123407.001", "Limitation expires", "Limitation"), (20, "123408.001", "Questions to the engineer", "Questions to experts"),
                           (21, "123409.001", "Vehicle damage: hire ends", "VD/Hire"), (40, "123410.001", "Costs budget", "Other"),
                           (200, "123411.001", "Trial window opens", "Trial")]:
    it = store.add("Test", today + dt.timedelta(days=n), ref, text, kind)
    if n == 6:
        it["orig"] = (today - dt.timedelta(days=7)).isoformat()
new = hasattr(board, "next_working_day")
if new:
    store.data["tabs"] = {"week": "Orange"}
out = sys.argv[1]
os.makedirs(out, exist_ok=True)
count = 0
for font in ("Terminus", "DejaVu"):
    opts = dict(font=font, this_week_days=5, next_week_days=7) if new else dict(font=font, week_days=7)
    b = board.Board(store, opts, today=today)
    for kind in board.KINDS:
        if board.KINDS[kind]["how"] == "web":
            continue
        screen = dict(board.screen_of(dict(kind=kind)), title="All deadlines")
        for palette in ("device", "preview"):
            open(os.path.join(out, "%s-%s-%s.png" % (font, kind, palette)), "wb").write(b.png(1, palette, "", False, False, screen, "white"))
            count += 1
print(count)
'''
for name, app in (("v17", V17), ("v18", APP)):
    data = WORK + "/same-" + name
    os.makedirs(data)
    env = dict(os.environ, BOARD_DATA=data, PYTHONPATH=app)
    r = subprocess.run([sys.executable, "-c", MAKE, WORK + "/pictures-" + name], env=env, capture_output=True, text=True)
    if r.returncode:
        raise SystemExit("picture helper failed for %s:\n%s" % (name, r.stderr))
old = sorted(os.listdir(WORK + "/pictures-v17"))
differ = [f for f in old if open(WORK + "/pictures-v17/" + f, "rb").read() != open(WORK + "/pictures-v18/" + f, "rb").read()]
ok("a list with nothing due on the next working day or in next week, and this week's tab set to orange, is drawn "
   "exactly as version 1.7 drew it: %d pictures, every kind of screen, both letterings" % len(old),
   len(old) == 28 and old == sorted(os.listdir(WORK + "/pictures-v18")) and not differ, differ[:6])

# =====================================================================================================
print("PART 4: updating a list made by version 1.7")
MAKE_17 = '''
import board, datetime as dt, json, os
s = board.Store(os.path.join(os.environ["BOARD_DATA"], "deadlines.json"))
day = dt.date(2026, 12, 8)
for n, ref, text, kind in [(0, "123401.001", "Trial (1 day)", "Trial"), (1, "123402.001", "Serve medical report", "Medical"),
                           (4, "123403.001", "Joint statement", "Joint report"), (9, "123404.001", "Stage 2 pack", "Portal deadline")]:
    s.add("Test", day + dt.timedelta(days=n), ref, text, kind)
s.data["dashboards"] = [dict(key="experts", name="Experts", types=["Medical", "Expert report"])]
tab = json.loads(os.environ["WEEK_TAB"])
if tab is not None:
    s.data["week_tab"] = tab
s.save()
print(board.VERSION)
'''
for label, tab, want_tabs, noted in (("no colour chosen for this week's tab", None, {}, False),
                                     ("this week's tab set to Orange", "Orange", {}, True),
                                     ("this week's tab set to Lime", "Lime", {"week": "Lime"}, False),
                                     ("this week's tab already Amber", "Amber", {}, False),
                                     ("a tab entry that is not a colour", 7, {}, False)):
    folder = WORK + "/from17-" + re.sub(r"\W+", "-", label)
    os.makedirs(folder)
    os.environ["WEEK_TAB"] = json.dumps(tab)
    made = run_app(V17, MAKE_17, folder).strip()
    path = folder + "/deadlines.json"
    raw = open(path, "rb").read()
    before = json.loads(raw)
    s2 = board.Store(path)
    after = json.load(open(path))
    notes = [h["what"] for h in after["history"] if "tab" in h["what"].lower()]
    ok("a 1.7 list with %s: %s" % (label, "amber, with a line in the History" if noted else
                                    ("the colour is kept" if want_tabs else "amber, with nothing to record")),
       made == "1.7.0" and before.get("week_tab") == tab and "week_tab" not in after and (after.get("tabs") or {}) == want_tabs
       and s2.tabs() == dict(board.TAB_DEFAULTS, **want_tabs) and after["app"] == NOW
       and (notes == ["The tab for deadlines due this week is now amber. It had been set to orange, the colour it started "
                      "with before version 1.8"] if noted else notes == []), (after.get("tabs"), notes))
    if tab == "Orange":
        ok("... the copy of the list as 1.7 left it is kept, and nothing else in the list is touched",
           open(path + ".before-" + NOW, "rb").read() == raw and after["items"] == before["items"] and after["types"] == before["types"]
           and after["dashboards"] == before["dashboards"] and after["changes_done"] == before["changes_done"]
           and len(after["history"]) == len(before["history"]) + 1)
        raw2 = open(path, "rb").read()
        board.Store(path)
        ok("... and starting the app again changes nothing more", open(path, "rb").read() == raw2)
        backup = json.dumps(before).encode()
        err = s2.restore(backup, "Test", "backup-from-1.7.json")
        ok("restoring a backup made by 1.7 carries the tab over in the same way",
           err == "" and "week_tab" not in s2.data and s2.tabs() == board.TAB_DEFAULTS
           and sum("is now amber" in h["what"] for h in s2.data["history"]) == 1)
changes = json.load(open(APP + "/starter.json"))["changes"]
ok("the starter file's one-off changes are the same four as in 1.7", [c["id"] for c in changes] == [c["id"] for c in json.load(open(V17 + "/starter.json"))["changes"]]
   and open(APP + "/starter.json").read() == open(V17 + "/starter.json").read()
   and open(APP + "/display/reterminal-e1002.yaml").read() == open(V17 + "/display/reterminal-e1002.yaml").read()
   and open(APP + "/colours.py").read() == open(V17 + "/colours.py").read())

# =====================================================================================================
print("PART 5: figures, the Home Assistant card, the TV page and custom pages")
c = b.counts()
ok("the figures: 1 overdue, 1 today, 2 by the next working day, 2 this week, 2 next week",
   c == dict(live=10, overdue=1, today=1, tomorrow=2, this_week=2, next_week=2, pages=1), c)
card = board.card_markdown(b.view()).split("\n")
ok("the card marks today and the next working day in red and bold, this week orange (the nearest to amber), next week yellow",
   card[2].startswith("| \U0001F7E5 | **Wed 09.12.26 overdue** |") and card[3].startswith("| \U0001F7E5 | **Today** |")
   and card[4].startswith("| \U0001F7E5 | **Sat 12.12.26** | **123403.001** |") and card[5].startswith("| \U0001F7E5 | **Mon 14.12.26** |")
   and card[6].startswith("| \U0001F7E7 | Tue 15.12.26 |") and card[8].startswith("| \U0001F7E8 | Sun 20.12.26 |")
   and card[10].startswith("|  | Sun 27.12.26 |") and "Tomorrow" not in "\n".join(card), card[2:11])
tv = board.tv_data(b, "")
ok("the TV page is given each row's band, its date, and the four tab colours",
   [r["tier"] for r in tv["rows"]] == want_bands and tv["tabs"] == dict(today="red", tomorrow="red", week="amber", next="gold")
   and [r["date"] for r in tv["rows"]][:5] == ["09.12", "Today", "Sat 12.12", "Mon 14.12", "Tue 15.12"] and "week" not in tv
   and tv["app"] == NOW, [(r["tier"], r["date"]) for r in tv["rows"]][:5])
states, _ = board.gather_states(b)
attrs = states["sensor.deadline_board_live_deadlines"][1]
ok("Home Assistant is told the same figures, with two new attributes",
   (attrs["overdue"], attrs["due_today"], attrs["next_working_day"], attrs["this_week"], attrs["next_week"]) == (1, 1, 2, 2, 2)
   and states["sensor.deadline_board_live_deadlines"][0] == 10 and "Sat 12.12.26" in attrs["card"])
store.data["dashboards"] = [dict(key="court", name="Court", types=["Limitation", "Court deadline", "Court fee"])]
dash = board.gather_states(b)[0]["sensor.deadline_dashboard_court"][1]
ok("... for a dashboard too", (dash["next_working_day"], dash["this_week"], dash["next_week"], dash["due_today"]) == (1, 2, 0, 0), dash)
words = board.render_page(b, dict(name="Figures", html="o{{overdue}} t{{today}} n{{nextday}} w{{week}} x{{nextweek}} l{{live}} "
                                                             "c{{nextday:court}} {{tomorrow}} | {{next}} | {{deadlines}}"))
ok("a custom page can show each figure, and names the date of a deadline due on the next working day",
   "o1 t1 n2 w2 x2 l10 c1 {{tomorrow}} |" in words and "09.12  123401.001" in words and "<td>Sat 12.12</td>" in words
   and "<td>Mon 14.12</td>" in words and "Tomorrow" not in words, words[words.find("<body>"):][:400])
ok("the page that explains custom pages lists the new words", {"{{nextday}}", "{{week}}", "{{nextweek}}"} <= {w for w, _ in board.PAGE_HELP}
   and "{{tomorrow}}" not in {w for w, _ in board.PAGE_HELP})
store.data["dashboards"] = []

# =====================================================================================================
print("PART 6: the settings, the documents and the Excel workbook")
config = yaml.safe_load(open(APP + "/../config.yaml", encoding="utf-8"))
wording = yaml.safe_load(open(APP + "/../translations/en.yaml", encoding="utf-8"))
ok("the settings file is valid, with the two numbers of days in place of the old one",
   config["version"] == NOW == board.VERSION and config["options"]["this_week_days"] == 5 and config["options"]["next_week_days"] == 7
   and config["schema"]["this_week_days"] == "int(0,31)?" == config["schema"]["next_week_days"]
   and "week_days" not in config["options"] and "week_days" not in config["schema"])
ok("the file that names the settings can be read, and names every setting and nothing else",
   set(wording["configuration"]) == set(config["schema"]) and set(config["options"]) <= set(config["schema"])
   and all(set(w) == {"name", "description"} and all(isinstance(x, str) and x.strip() for x in w.values())
           for w in wording["configuration"].values())
   and wording["network"] == {"8080/tcp": config["ports_description"]["8080/tcp"]})
ok("... it says what the two numbers count from, and that Office days decide the next working day",
   wording["configuration"]["this_week_days"]["name"] == "Days counted as this week, after the next working day"
   and "next working day" in wording["configuration"]["office_days"]["description"]
   and wording["configuration"]["next_week_days"]["name"] == "Days counted as next week")
bad_17 = None
try:
    yaml.safe_load(open(V17 + "/../translations/en.yaml", encoding="utf-8"))
except yaml.YAMLError as exc:
    bad_17 = str(exc)
ok("(the same file in version 1.7 could not be read, which is the fault this version mends)", bool(bad_17))
ok("every option the app reads has a starting value, and no code reads the old setting",
   set(config["options"]) == set(board.DEFAULT_OPTIONS) and 'opt["week_days"]' not in open(APP + "/board.py").read()
   and 'opt.get("week_days")' not in open(APP + "/board.py").read())
log = board.read_changes()
ok("the list of changes still has 1.8.0 and describes the bands, the next working day and the mended settings names",
   "## 1.8.0 (8 December 2026)" in log and "Four bands" in log and "next working day" in log
   and "Mended: the names of the settings" in log and D(2026, 12, 8).strftime("%A") == "Tuesday")
ok("the app's documentation page and its copy are the same, and describe the bands",
   open(APP + "/../DOCS.md").read() == open(APP + "/../README.md").read() and "**Bands.**" in open(APP + "/../DOCS.md").read())

name, blob = board.export_workbook(b, "Test")
wb = load_workbook(io.BytesIO(blob))
ss = wb["Settings"]
listed = [cell.value.date() for cell in ss["E"][1:] if cell.value]
ok("the workbook's Settings sheet has the two numbers of days, the next working day and three years of bank holidays",
   [ss["A%d" % r].value for r in (2, 3, 4)] == ["Days counted as this week, after the next working day", "Days counted as next week", "Next working day"]
   and (ss["B2"].value, ss["B3"].value) == (5, 7) and ss["B4"].value == "=WORKDAY(TODAY(),1,Settings!$E$2:$E$25)"
   and listed == board.bank_holidays(dt.date.today().year) and len(listed) == 24, (ss["B4"].value, len(listed)))
shows = wb["Deadlines"]["I2"].value
ok("its Shows as column names the same bands as the Deadlines page",
   all(w in shows for w in ('"Overdue"', '"Today"', '"Next working day"', '"This week"', '"Next week"', '"Later"', "Settings!$B$4"))
   and "Tomorrow" not in shows, shows)
b.opt["office_days"] = ["sun", "mon", "tue", "wed", "thu"]
other = load_workbook(io.BytesIO(board.export_workbook(b, "Test", blank=True)[1]))
ok("an office with other days gets them in the workbook too",
   other["Settings"]["B4"].value == '=WORKDAY.INTL(TODAY(),1,"0000110",Settings!$E$2:$E$25)', other["Settings"]["B4"].value)
b.opt["office_days"] = MON_FRI["office_days"]
ok("the workbook's notes say 35 characters, as the Deadlines page does",
   "about 35 characters" in " ".join(str(c.value) for row in wb["How to use"].iter_rows() for c in row if c.value)
   and "Excel and backup" in " ".join(str(c.value) for row in wb["How to use"].iter_rows() for c in row if c.value))
if QUICK:
    finish()
recalc = glob.glob("/root/.claude/skills/synced/*/xlsx/scripts/recalc.py")
if recalc and shutil.which("soffice"):
    types = [dict(name="Other", family="Other", fill="White", edge="Black", label="Other")]
    for today, office in ((dt.date.today(), MON_FRI["office_days"]), (FRI, MON_FRI["office_days"]), (D(2026, 12, 24), MON_FRI["office_days"]),
                          (D(2027, 4, 30), MON_FRI["office_days"]), (FRI, six)):
        rows = [dict(date=day(today, n), ref="1234%02d.001" % (n + 5), text="Day %+d" % n, type="Other", orig=None) for n in range(-2, 24)]
        path = WORK + "/shows-%s-%d.xlsx" % (today.isoformat(), len(office))
        open(path, "wb").write(workbook.build(types, 5, rows, [], dt.datetime.now(), next_days=7,
                                              office_days=sorted(board.working_days(office)), holidays=board.bank_holidays(2026)))
        if today != dt.date.today():
            # the same formulas with that date in place of today's, so that another day can be worked out
            book = load_workbook(path)
            for sheet in book.worksheets:
                for row in sheet.iter_rows():
                    for cell in row:
                        if isinstance(cell.value, str) and cell.value.startswith("=") and "TODAY()" in cell.value:
                            cell.value = cell.value.replace("TODAY()", "DATE(%d,%d,%d)" % (today.year, today.month, today.day))
            book.save(path)
        out = subprocess.run([sys.executable, recalc[0], path, "120"], capture_output=True, text=True).stdout
        book = load_workbook(path, data_only=True)
        got = [r[8] for r in book["Deadlines"].iter_rows(min_row=2, max_row=27, max_col=9, values_only=True)]
        nxt = nwd(today, office)
        want = ["Overdue" if r["date"] < today else board.BAND_NAMES[tier(r["date"], today, 5, 7, nxt)] for r in rows]
        ok("worked out by LibreOffice for %s with %d office days: the workbook's Shows as agrees with the app on every row"
           % (today.strftime("%a %d.%m.%Y"), len(office)),
           '"total_errors": 0' in out and got == want and book["Settings"]["B4"].value.date() == nxt, (out[:120], got[:8], want[:8]))
else:
    print("  (LibreOffice is not here: the workbook's formulas were not worked out)")

# =====================================================================================================
print("PART 7: the app running, on a Tuesday and then on a Friday")
DISPLAY, PAGE = 18680, 18699
URL = "http://127.0.0.1:%d" % PAGE


def get(path, user="nico", port=PAGE):
    req = urllib.request.Request("http://127.0.0.1:%d%s" % (port, path), headers={"X-Remote-User-Name": user})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read().decode()


def post(path, user="nico", **fields):
    req = urllib.request.Request(URL + path, method="POST", data=urllib.parse.urlencode(fields).encode(),
                                 headers={"X-Remote-User-Name": user, "Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return urllib.parse.unquote(r.geturl())


def check(extra=""):
    return [int(n) for n in get("/check?id=deadline-display&battery=4.05&fw=13&wake=2&had=1&page=1" + extra, port=DISPLAY).split()]


def panel():
    with urllib.request.urlopen("http://127.0.0.1:%d/panel.png?id=deadline-display" % DISPLAY, timeout=20) as r:
        return Image.open(io.BytesIO(r.read())).convert("RGB")


def table(home):
    """The rows of the Deadlines page: (date, the tab's colour, what Shows as says, whether it counts as urgent)."""
    out = []
    for row in re.findall(r'<tr data-i="\d+" data-date="[^>]*>.*?</tr>', home, re.S):
        cells = re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)
        out.append((re.search(r'data-date="([^"]+)"', row).group(1), re.search(r'class="tab" style="background:([^"]+)"', row).group(1),
                    cells[6], 'data-urgent="1"' in row))
    return out


DATA = WORK + "/live-tuesday"
rig.make(DATA, editors=("nico",))
saved = lambda: json.load(open(DATA + "/deadlines.json"))            # noqa: E731
app = rig.start(DATA, DISPLAY, PAGE)
ink = board.WEB_INK
try:
    home = get("/")
    rows = table(home)
    by_shows = {}
    for date, colour, shows, urgent in rows:
        by_shows.setdefault(shows, []).append((date, colour, urgent))
    ok("the Deadlines page names six states under Shows as",
       FOOT in home and len(rows) == 32
       and list(by_shows) == ["Overdue", "Today", "Next working day", "This week", "Next week", "Later"], list(by_shows))
    ok("... with a red tab to the next working day, amber for this week, gold for next week and none after",
       {c for _, c, _ in by_shows["Overdue"] + by_shows["Today"] + by_shows["Next working day"]} == {ink["Red"]}
       and {c for _, c, _ in by_shows["This week"]} == {ink["Amber"]} and {c for _, c, _ in by_shows["Next week"]} == {ink["Gold"]}
       and {c for _, c, _ in by_shows["Later"]} == {"#fff"})
    ok("... and the right deadlines in each: 1, 2, 2, 3, 4 and 20",
       [len(by_shows[k]) for k in by_shows] == [1, 2, 2, 3, 4, 20] and [d for d, _, _ in by_shows["Next working day"]] == ["2026-12-09"] * 2
       and [d for d, _, _ in by_shows["This week"]] == ["2026-12-10", "2026-12-11", "2026-12-14"]
       and [d for d, _, _ in by_shows["Next week"]] == ["2026-12-15", "2026-12-16", "2026-12-18", "2026-12-21"])
    ok("only what is overdue or due today counts as hidden by a filter in the yellow line, as before",
       sum(1 for r in rows if r[3]) == 3 and all(r[3] for r in rows[:3]))
    types = get("/types")
    card = re.search(r"<h2>Tabs for deadlines due soon</h2>.*?</form>", types, re.S).group(0)
    labels = re.findall(r'<span class="swatch" style="background:([^"]+)"></span>([^<]+)<select name="tab_(\w+)">', card)
    ok("the Types page has one card for the four tabs, each with its colour beside it",
       labels == [(ink["Red"], "Today, and overdue", "today"), (ink["Red"], "Next working day: now Wed 09.12", "tomorrow"),
                  (ink["Amber"], "This week: the 5 days after it", "week"), (ink["Gold"], "Next week: the 7 days after those", "next")]
       and "Tab for deadlines due this week" not in types and ".swatch{" in types, labels)
    ok("... which offers 21 colours for each, explains the next working day and has a button for the starting colours",
       card.count("<option") == 84 and "White" not in card and "The starting colours are red, red, amber, gold." in card
       and "on a Friday that is Monday, or Tuesday after a bank holiday Monday" in card and 'name="standard" value="1"' in card
       and "standard ones in England and Wales" in card)
    v_before = check()[0]
    where = post("/types", tab_today="Red", tab_tomorrow="Purple", tab_week="Lime", tab_next="Gold")
    hist = get("/history")
    ok("saving the card changes only the tabs that differ, and records who changed what",
       "msg=Tab colours saved" in where and saved()["tabs"] == {"tomorrow": "Purple", "week": "Lime"}
       and "Changed the tab for deadlines due on the next working day to Purple; this week to Lime" in hist, where)
    v_after = check()[0]
    px = panel().load()
    y_tomorrow, y_week = 38 + 3 * 46, 38 + 5 * 46
    ok("the display is told its picture has changed, and draws the tabs in the new colours",
       v_after != v_before and all(px[x, yy] == (BLUE if (x + yy) % 2 else RED) for x in range(12) for yy in range(y_tomorrow + 1, y_tomorrow + 46))
       and all(px[x, yy] == (YELLOW if (x + yy) % 2 else GREEN) for x in range(12) for yy in range(y_week + 1, y_week + 36))
       and all(px[x, 38 + 46 + 5] == RED for x in range(12)))
    home = get("/")
    ok("the Deadlines page, the Types card and the TV page follow",
       {c for d, c, s, _ in table(home) if s == "Next working day"} == {ink["Purple"]} and {c for d, c, s, _ in table(home) if s == "This week"} == {ink["Lime"]}
       and "<option selected>Purple</option>" in re.search(r'<select name="tab_tomorrow">.*?</select>', get("/types"), re.S).group(0)
       and json.loads(get("/tv?data=1", port=DISPLAY))["tabs"] == dict(today="red", tomorrow="purple", week="lime", next="gold"))
    again = post("/types", tab_today="Red", tab_tomorrow="Purple", tab_week="Lime", tab_next="Gold")
    ok("saving the same colours again records nothing and leaves the picture alone",
       "msg=Tab colours saved" in again and get("/history").count("Changed the tab for deadlines due") == 1 and check()[0] == v_after)
    ok("white, or a colour that does not exist, is refused for any of the four",
       all("err=Choose one of the colours" in post("/types", **{"tab_" + band: bad})
           for band in ("today", "tomorrow", "week", "next") for bad in ("White", "Magenta"))
       and saved()["tabs"] == {"tomorrow": "Purple", "week": "Lime"})
    where = post("/types", tab_next="Teal")
    ok("one tab can be sent by itself, and the others stay as they are",
       "msg=Tab colours saved" in where and saved()["tabs"] == {"tomorrow": "Purple", "week": "Lime", "next": "Teal"}
       and "Changed the tab for deadlines due next week to Teal" in get("/history"))
    where = post("/types", standard="1")
    ok("one button puts all four back to red, red, amber and gold",
       "msg=The tabs are back to their starting colours" in where and saved()["tabs"] == {}
       and "Changed the tab for deadlines due on the next working day to Red; this week to Amber; next week to Gold" in get("/history")
       and check()[0] == v_before)
    ok("a view-only user sees no card and cannot change a tab",
       "Tabs for deadlines due soon" not in get("/types", "trainee") and "err=Your account can view" in post("/types", "trainee", tab_week="Blue")
       and "err=Your account can view" in post("/types", "trainee", standard="1") and saved()["tabs"] == {})
    tv_html = get("/tv", port=DISPLAY)
    ok("the TV page sizes the next working day like today and next week like later, and takes its tab colours from the app",
       ".today,.tomorrow{font-size:5.2vh;height:9.6vh}" in tv_html and ".next,.later{font-size:3.5vh;height:6.4vh}" in tv_html
       and "INK[data.tabs[r.tier]]" in tv_html and ".tomorrow .d{font-size:.8em}" in tv_html and "__" not in tv_html)
    changes = get("/changes")
    ok("the What changed page still describes 1.8.0", "<h2>1.8.0 (8 December 2026)</h2>" in changes and "<b>Four bands, each with a tab of its own.</b>" in changes
       and "<code>next_working_day</code>" in changes and "<code>{{nextday}}</code>" in changes)
    pages_help = get("/pages")
    ok("the Pages page lists the new words", "{{nextday}}" in pages_help and "{{nextweek}}" in pages_help)
    book = load_workbook(io.BytesIO(urllib.request.urlopen(urllib.request.Request(URL + "/export.xlsx", headers={"X-Remote-User-Name": "nico"})).read()))
    ok("the workbook downloads with the next working day in it", book["Settings"]["A4"].value == "Next working day"
       and "WORKDAY" in book["Settings"]["B4"].value)
    for path in ("/", "/completed", "/history", "/excel", "/types", "/displays", "/pages", "/dashboards", "/changes", "/?d=hearings"):
        if FOOT not in get(path):
            break
    ok("every page opens", FOOT in get(path), path)
finally:
    app.terminate()
    app.wait()
text = open(DATA + "/app.log").read()
ok("the app's log has no errors", STARTING in text and "Traceback" not in text, text[-600:])

# ---- a Friday, in an office that works Monday to Friday, with the options file as version 1.7 left it
DATA = WORK + "/live-friday"
tuesday = (rig.TODAY, list(rig.ROWS))
rig.TODAY = FRI
rig.ROWS = [(n, ref, text, kind) for n, ref, text, kind in ROWS]
rig.make(DATA, editors=("nico",))
opts = json.load(open(DATA + "/options.json"))
opts.update(office_days=["mon", "tue", "wed", "thu", "fri"], week_days=7)       # week_days: left over from 1.7
for key in ("this_week_days", "next_week_days"):
    opts.pop(key)                                                                # and the new settings not there yet
json.dump(opts, open(DATA + "/options.json", "w"))
app = rig.start(DATA, DISPLAY, PAGE)
try:
    rows = table(get("/"))
    ok("on a Friday the Deadlines page shows the Saturday and the Monday as Next working day, in red",
       [(d, s) for d, c, s, _ in rows][:6] == [("2026-12-09", "Overdue"), ("2026-12-11", "Today"), ("2026-12-12", "Next working day"),
                                                ("2026-12-14", "Next working day"), ("2026-12-15", "This week"), ("2026-12-19", "This week")]
       and {c for d, c, s, _ in rows if s == "Next working day"} == {ink["Red"]}, rows[:6])
    ok("... next week runs from the Sunday to the Saturday after, and the settings left over from 1.7 do no harm",
       [(d, s) for d, c, s, _ in rows][6:] == [("2026-12-20", "Next week"), ("2026-12-26", "Next week"), ("2026-12-27", "Later"), ("2027-01-20", "Later")])
    ok("the Types card names the Monday", "Next working day: now Mon 14.12" in get("/types"))
    tv = json.loads(get("/tv?data=1", port=DISPLAY))
    ok("the TV page has the same bands", [r["tier"] for r in tv["rows"]] == want_bands and tv["rows"][3]["date"] == "Mon 14.12")
    px = panel().load()
    ok("the display's picture has red tabs down to the Monday and its day above its date",
       all(solid(px, n, RED) for n in range(4)) and stacked(px, 3, slot_end) and chequer(px, 4, RED, YELLOW) and one_in_four(px, 6, YELLOW, RED))
    sent = check()
    ok("the display is answered as before: a version, a sleep, one page", len(sent) >= 3 and sent[0] > 0 and sent[2] == 1, sent)
finally:
    app.terminate()
    app.wait()
text = open(DATA + "/app.log").read()
ok("the app's log has no errors on the Friday", STARTING in text and "Traceback" not in text, text[-600:])

# =====================================================================================================
print("PART 8: in a browser")
from playwright.sync_api import sync_playwright          # noqa: E402

DATA = WORK + "/browser"
rig.TODAY, rig.ROWS = tuesday
rig.make(DATA, editors=("nico",))
opts = json.load(open(DATA + "/options.json"))
opts.update(office_days=["mon", "tue", "wed", "thu", "fri"])
json.dump(opts, open(DATA + "/options.json", "w"))
saved = lambda: json.load(open(DATA + "/deadlines.json"))            # noqa: E731
app = rig.start(DATA, DISPLAY, PAGE)


def rgb(colour):
    h = colour.lstrip("#")
    h = "".join(ch * 2 for ch in h) if len(h) == 3 else h
    return "rgb(%d, %d, %d)" % tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


try:
    with sync_playwright() as p:
        browser = kit.launch(p)
        ctx = browser.new_context(viewport={"width": 1280, "height": 800}, extra_http_headers={"X-Remote-User-Name": "nico"})
        page = ctx.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        # the browser asks every site for a favicon by itself: the app has none, and inside Home Assistant none is asked for
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" and "favicon" not in m.location.get("url", "") else None)
        page.on("response", lambda r: errors.append("%d %s" % (r.status, r.url)) if r.status >= 400 else None)

        # ---- the TV page
        tv = browser.new_context(viewport={"width": 1920, "height": 1080}).new_page()
        tv.on("pageerror", lambda e: errors.append(str(e)))
        tv.goto("http://127.0.0.1:%d/tv" % DISPLAY)
        tv.wait_for_timeout(300)
        seen = tv.evaluate("""(function () {
            var out = [], rows = document.querySelectorAll("#list .row"), i, r, tab, d;
            for (i = 0; i < rows.length; i++) {
                r = rows[i]; tab = r.querySelector(".tab"); d = r.querySelector(".d");
                out.push([r.className.replace("row ", ""), tab ? getComputedStyle(tab).backgroundColor : "",
                          Math.round(r.getBoundingClientRect().height), d.textContent, d.scrollWidth <= d.clientWidth,
                          parseFloat(getComputedStyle(d).fontSize), r.style.display, parseFloat(getComputedStyle(r).fontSize)]);
            }
            return out;
        })()""")
        by = {}
        for row in seen:
            by.setdefault(row[0], []).append(row)
        ok("TV page: the bands in order, with red, red, amber and gold tabs and none for later",
           [r[0] for r in seen][:13] == ["today"] * 3 + ["tomorrow"] * 2 + ["week"] * 3 + ["next"] * 4 + ["later"]
           and {r[1] for r in by["today"] + by["tomorrow"]} == {rgb(ink["Red"])} and {r[1] for r in by["week"]} == {rgb(ink["Amber"])}
           and {r[1] for r in by["next"]} == {rgb(ink["Gold"])} and {r[1] for r in by["later"]} == {""}, seen[:13])
        on_show = lambda band: {r[2] for r in by[band] if r[6] != "none"}                    # noqa: E731
        ok("TV page: the next working day's rows are as tall as today's, and next week's are lettered as later ones",
           on_show("tomorrow") == on_show("today") == {104} and on_show("week") == {82} and on_show("next") == {69}
           and {r[7] for r in by["next"]} == {r[7] for r in by["later"]} and {r[7] for r in by["tomorrow"]} == {r[7] for r in by["today"]},
           (on_show("today"), on_show("tomorrow"), on_show("week"), on_show("next")))
        ok("TV page: the next working day shows its day and date, whole, a little smaller than Today",
           [r[3] for r in by["tomorrow"]] == ["Wed 09.12"] * 2 and all(r[4] for r in seen if r[6] != "none")
           and by["tomorrow"][0][5] < by["today"][1][5] and "Tomorrow" not in tv.inner_text("body"), by["tomorrow"])
        for width, height in ((1366, 768), (1920, 1200), (3840, 2160), (1280, 1024), (1024, 768)):
            tv.set_viewport_size({"width": width, "height": height})
            tv.wait_for_timeout(200)
            clipped = tv.evaluate("""(function () { var bad = [], d = document.querySelectorAll("#list .row .d, #list .row .r"), i;
                for (i = 0; i < d.length; i++) { if (d[i].offsetParent && d[i].scrollWidth > d[i].clientWidth) { bad.push(d[i].textContent); } }
                return bad; })()""")
            ok("TV page at %d by %d: no date or case reference is cut short" % (width, height), clipped == [], clipped[:5])

        # ---- the Types page
        page.goto(URL + "/types")
        boxes = page.evaluate("""(function () { var out = [], s = document.querySelectorAll("form.card select[name^=tab_]"), i, r;
            for (i = 0; i < s.length; i++) { r = s[i].getBoundingClientRect(); out.push([s[i].name, s[i].value, Math.round(r.top), Math.round(r.width)]); }
            return out; })()""")
        ok("Types page: the four tab colours side by side in one card, with red, red, amber and gold chosen",
           [(n, v) for n, v, _, _ in boxes] == [("tab_today", "Red"), ("tab_tomorrow", "Red"), ("tab_week", "Amber"), ("tab_next", "Gold")]
           and len({t for _, _, t, _ in boxes}) == 1, boxes)
        swatches = page.evaluate("""Array.prototype.map.call(document.querySelectorAll("form.card .swatch"),
            function (e) { var r = e.getBoundingClientRect(); return [getComputedStyle(e).backgroundColor, Math.round(r.width), Math.round(r.height)]; })""")
        ok("... each with a patch of its colour", [s[0] for s in swatches] == [rgb(ink[c]) for c in ("Red", "Red", "Amber", "Gold")]
           and all(s[1] >= 10 and s[2] >= 12 for s in swatches), swatches)
        page.select_option("select[name=tab_week]", "Lime")
        page.select_option("select[name=tab_next]", "Light blue")
        with page.expect_navigation():
            page.click("form.card:has(select[name=tab_week]) button:has-text('Save')")
        ok("choosing two colours and pressing Save changes those two", "Tab colours saved." in page.inner_text(".msg")
           and saved()["tabs"] == {"week": "Lime", "next": "Light blue"}
           and page.input_value("select[name=tab_week]") == "Lime" and page.input_value("select[name=tab_today]") == "Red")
        page.goto(URL + "/")
        cells = page.evaluate("""Array.prototype.map.call(document.querySelectorAll("#list tbody tr"), function (tr) {
            return [tr.children[6].textContent, getComputedStyle(tr.children[0]).backgroundColor]; })""")
        ok("the Deadlines page shows the new colours beside the rows",
           {c for s, c in cells if s == "This week"} == {rgb(ink["Lime"])} and {c for s, c in cells if s == "Next week"} == {rgb(ink["Light blue"])}
           and {c for s, c in cells if s in ("Today", "Overdue", "Next working day")} == {rgb(ink["Red"])}, cells[:9])
        page.goto(URL + "/types")
        with page.expect_navigation():
            page.click("button:has-text('Back to the starting colours')")
        ok("Back to the starting colours puts them back", "back to their starting colours" in page.inner_text(".msg") and saved()["tabs"] == {}
           and page.input_value("select[name=tab_week]") == "Amber" and page.input_value("select[name=tab_next]") == "Gold")
        phone = browser.new_context(viewport={"width": 390, "height": 760}, extra_http_headers={"X-Remote-User-Name": "nico"}).new_page()
        phone.on("pageerror", lambda e: errors.append(str(e)))
        phone.goto(URL + "/types")
        wide = phone.evaluate("""(function () { var c = document.querySelector("form.card select[name=tab_week]").closest("form"), r = c.getBoundingClientRect(),
            s = c.querySelectorAll("select"), i, worst = 0; for (i = 0; i < s.length; i++) { worst = Math.max(worst, s[i].getBoundingClientRect().right); }
            return [Math.round(r.right), Math.round(worst), window.innerWidth]; })()""")
        ok("on a phone the card's four choices wrap inside the card", wide[1] <= wide[0] <= wide[2], wide)
        for path in ("/", "/types", "/history", "/pages", "/changes", "/completed"):
            page.goto(URL + path)
            page.wait_for_timeout(50)
        ok("no page raised a script error", not errors, errors[:3])
        browser.close()
finally:
    app.terminate()
    app.wait()
text = open(DATA + "/app.log").read()
ok("the app's log has no errors after the browser", "Traceback" not in text, text[-600:])

finish()
