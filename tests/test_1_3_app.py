"""Tests for app 1.3: check intervals by power source, white-button paging, display reports, update from 1.2.

Part 1 calls the app's own functions. Part 2 starts the app and talks to it the way a display,
a browser and Home Assistant do. Run:  python3 tests/test_1_3_app.py
"""
import datetime as dt
import importlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request

import kit

APP = kit.APP
WORK = kit.work("test-1-3")
PASS, FAIL = [], []


def ok(label, cond, detail=""):
    (PASS if cond else FAIL).append(label)
    print(("  ok    " if cond else "  FAIL  ") + label + ((" -> " + str(detail)) if detail and not cond else ""))


def fresh_data(name):
    """A data folder as version 1.2 left it, with enough deadlines for three pages."""
    path = os.path.join(WORK, name)
    shutil.rmtree(path, ignore_errors=True)
    shutil.copytree(os.path.join(kit.FIXTURES, "list-made-by-1.2"), path)
    return path


# ====================================================================== part 1
print("PART 1: the app's own functions")
os.environ["BOARD_DATA"] = fresh_data("unit")
sys.path.insert(0, APP)
board = importlib.import_module("board")

print(" power source from the charger's registers")
ok("nothing reported -> unknown", board.power_of(None, None) == (None, ""))
ok("no power-good, no bus-good -> battery", board.power_of(0x00, 0x00) == ("battery", ""))
ok("power-good + fast charge -> usb, charging", board.power_of(0x14, 0x80) == ("usb", "charging"))
ok("power-good + pre-charge -> usb, charging", board.power_of(0x0C, 0x00) == ("usb", "charging"))
ok("power-good + charge done -> usb, full", board.power_of(0x1C, 0x80) == ("usb", "full"))
ok("power-good, not charging -> usb", board.power_of(0x04, 0x00) == ("usb", ""))
ok("bus-good alone -> usb", board.power_of(0x00, 0x80) == ("usb", ""))
ok("only register 0A read, bus-good -> usb", board.power_of(None, 0x80) == ("usb", ""))
ok("only register 08 read, no power -> battery", board.power_of(0x00, None) == ("battery", ""))
ok("charge bits set but no power -> battery", board.power_of(0x18, 0x00) == ("battery", ""))

print(" which page to show")
P = board.Board.page_to_show
ok("next from 1 of 3", P(3, 77, 1, 77, 1, 3) == 2)
ok("next from 3 of 3 wraps to 1", P(3, 77, 3, 77, 1, 3) == 1)
ok("previous from 1 of 3 wraps to 3", P(3, 77, 1, 77, -1, 4) == 3)
ok("previous from 2", P(3, 77, 2, 77, -1, 4) == 1)
ok("two presses of next from 1", P(3, 77, 1, 77, 2, 3) == 3)
ok("five presses of previous from 1 of 3", P(3, 77, 1, 77, -5, 4) == 2)
ok("green keeps the page", P(3, 77, 2, 77, 0, 2) == 2)
ok("still awake keeps the page", P(3, 77, 3, 77, 0, 5) == 3)
ok("timetable goes back to page 1", P(3, 77, 3, 77, 0, 1) == 1)
ok("switched on shows page 1", P(3, 77, 2, 0, 0, 0) == 1)
ok("changed list shows page 1 even on next", P(3, 78, 2, 77, 1, 3) == 1)
ok("one page only: next stays on 1", P(1, 77, 1, 77, 1, 3) == 1)
ok("shown page beyond the end -> 1", P(2, 77, 5, 77, 0, 2) == 1)
ok("old display software decides for itself", P(3, 77, 2, None, 0, None) == 2)
ok("old display software, page out of range -> 1", P(3, 77, 9, None, 0, None) == 1)


def make_board(options, name="unit"):
    data = os.path.join(WORK, name)
    return board.Board(board.Store(os.path.join(data, "deadlines.json")), options,
                       status_path=os.path.join(data, "displays.json"))


ALL_DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
b = make_board(dict(office_days=ALL_DAYS, office_start="07:00", office_end="19:00"))
ok("defaults: 60 minutes on battery, 10 on USB",
   b.opt["battery_minutes"] == 60 and b.opt["plugged_minutes"] == 10)
ok("1.2 record read: display known, power unknown, no due time",
   b.displays["deadline-display"]["seen"] is not None and b.displays["deadline-display"]["power"] is None
   and b.displays["deadline-display"]["due"] is None and b.displays["deadline-display"]["fw"] is None)

print(" how long to sleep")
day = dt.date(2026, 12, 2)                     # a Wednesday


def at(hh, mm, d=day):
    b.now = lambda: dt.datetime.combine(d, dt.time(hh, mm))


at(10, 0)
b.checked_in("deadline-display", 3.9, "", 0x00, 0x00, 1, 13, True)
ok("battery at 10:00 -> 60 min", b.sleep_seconds("deadline-display") == 3600, b.sleep_seconds("deadline-display"))
b.checked_in("deadline-display", 4.1, "", 0x14, 0x80, 1, 13, True)
ok("USB at 10:00 -> 10 min", b.sleep_seconds("deadline-display") == 600, b.sleep_seconds("deadline-display"))
ok("USB, on page 2 -> 5 min", b.sleep_seconds("deadline-display", 2) == 300)
b.opt["plugged_minutes"] = 3
ok("USB every 3 min, on page 2 -> 3 min", b.sleep_seconds("deadline-display", 2) == 180)
b.opt["plugged_minutes"] = 10
at(18, 55)
ok("USB at 18:55 -> next first check 07:00 (12h05)", b.sleep_seconds("deadline-display") == 12 * 3600 + 300,
   b.sleep_seconds("deadline-display"))
at(18, 45)
ok("USB at 18:45 -> 10 min", b.sleep_seconds("deadline-display") == 600)
b.checked_in("deadline-display", 3.9, "", 0x00, 0x00, 1, 13, True)
at(18, 5)
ok("battery at 18:05 -> next first check (12h55)", b.sleep_seconds("deadline-display") == 12 * 3600 + 55 * 60,
   b.sleep_seconds("deadline-display"))
at(17, 55)
ok("battery at 17:55 -> 60 min", b.sleep_seconds("deadline-display") == 3600)
at(18, 5)
ok("battery at 18:05 on page 3 -> 5 min", b.sleep_seconds("deadline-display", 3) == 300)
at(22, 0)
ok("22:00 -> 07:00 next day (9h)", b.sleep_seconds("deadline-display") == 9 * 3600)
ok("22:00 on page 2 -> 5 min", b.sleep_seconds("deadline-display", 2) == 300)
at(3, 0)
ok("03:00 -> 07:00 the same day (4h)", b.sleep_seconds("deadline-display") == 4 * 3600)
b.opt["office_days"] = ["mon", "tue", "wed", "thu", "fri"]
at(10, 0, dt.date(2026, 12, 5))                # a Saturday
ok("Saturday 10:00 -> Sunday 07:00 (21h)", b.sleep_seconds("deadline-display") == 21 * 3600)
b.opt["office_days"] = ALL_DAYS
at(10, 0)
b.opt["keep_display_awake"] = True
ok("keep awake -> 0", b.sleep_seconds("deadline-display") == 0 and b.sleep_seconds("deadline-display", 2) == 0)
b.opt["keep_display_awake"] = False
b.checked_in("old-one", 3.9, "")               # display software 1.2: reports nothing about power
ok("display that says nothing -> battery interval", b.sleep_seconds("old-one") == 3600)
ok("unknown display name -> battery interval", b.sleep_seconds("never-seen") == 3600)
b.opt.update(battery_minutes=120, plugged_minutes=5)
ok("settings 120 / 5 are used", b.sleep_seconds("old-one") == 7200 and b.check_minutes("old-one") == 120)
b.checked_in("deadline-display", 4.1, "", 0x1C, 0x80, 1, 13, True)
ok("settings 5 on USB", b.sleep_seconds("deadline-display") == 300)
b.opt.update(battery_minutes=60, plugged_minutes=10)
del b.now

print(" missed checks (uses the real clock)")
now = dt.datetime.now()
late_evening = now.time() >= dt.time(23, 58) or now.time() < dt.time(1, 5)
if late_evening:
    print("  (skipped: too close to midnight for these)")
else:
    b.opt.update(office_days=ALL_DAYS, office_start="00:00", office_end="23:59")
    d = b.displays["deadline-display"]

    def case(seen_ago, due_ago):
        d["seen"] = now - dt.timedelta(minutes=seen_ago)
        d["due"] = None if due_ago is None else now - dt.timedelta(minutes=due_ago)
        return b.quiet_since("deadline-display") is not None

    ok("due 10 min ago -> not flagged", not case(20, 10))
    ok("due 59 min ago -> not flagged", not case(69, 59))
    ok("due 61 min ago -> flagged", case(71, 61))
    ok("due in the future -> not flagged", not case(5, -55))
    ok("told to sleep 12 hours, 11 hours ago -> not flagged", not case(660, -60))
    d["power"] = "battery"
    ok("no due time (record from 1.2), seen 119 min ago -> not flagged", not case(119, None))
    ok("no due time (record from 1.2), seen 121 min ago -> flagged", case(121, None))
    ok("message names the time", "has not checked in since" in b.quiet_message("deadline-display"))
    b.opt.update(office_start="00:00", office_end="00:01")
    ok("outside office hours -> never flagged", not case(600, 500))
    early = (now - dt.timedelta(minutes=30)).strftime("%H:%M")
    b.opt.update(office_start=early, office_end="23:59")
    ok("first hour of the office day -> not flagged yet", not case(900, 800))
    b.opt.update(office_start="07:00", office_end="19:00")

print(" notes about a display, and the footer wording")
b.displays.clear()
b.checked_in("deadline-display", 3.9, "")
ok("1.2 display: note says load new software",
   any("before pack 1.3" in n for n in b.display_notes("deadline-display")), b.display_notes("deadline-display"))
ok("1.2 display: green button still turns pages", b.green_pages("deadline-display") and b.green_pages())
ok("1.2 display: power words", b.power_words("deadline-display") == "not reported, so it is treated as on battery and checks every 60 minutes",
   b.power_words("deadline-display"))
b.checked_in("deadline-display", 3.9, "", None, None, 1, 13, True)
ok("1.3 display, charger unreadable: note says so",
   any("could not read its charger chip" in n for n in b.display_notes("deadline-display")))
ok("1.3 display: white buttons wording", not b.green_pages("deadline-display") and not b.green_pages())
b.checked_in("deadline-display", 4.0, "", 0x14, 0x80, 3, 13, True)
ok("1.3 display on USB: nothing to act on", b.display_notes("deadline-display") == [])
ok("power words on USB", b.power_words("deadline-display") == "on USB power (charging), so it checks every 10 minutes",
   b.power_words("deadline-display"))
b.checked_in("deadline-display", 4.0, "", 0x1C, 0x80, 3, 13, True)
ok("power words when full", b.power_words("deadline-display") == "on USB power (battery full), so it checks every 10 minutes")
b.checked_in("deadline-display", 4.0, "", 0x00, 0x00, 3, 13, False)
ok("power words on battery", b.power_words("deadline-display") == "on battery, so it checks every 60 minutes")
ok("white buttons switched off: note says press green",
   any("Press its green button once" in n for n in b.display_notes("deadline-display")))
b.checked_in("second", 3.9, "")
ok("mixed software: preview uses the white wording", not b.green_pages() and b.green_pages("second"))
ok("display never seen: white wording", not b.green_pages("never-seen"))
b.expect_back("deadline-display", 600)
b2 = make_board({})
ok("report kept through a restart",
   b2.displays["deadline-display"]["power"] == "battery" and b2.displays["deadline-display"]["fw"] == 13
   and b2.displays["deadline-display"]["keys"] is False and b2.displays["deadline-display"]["wake"] == 3
   and abs((b2.displays["deadline-display"]["due"] - dt.datetime.now()).total_seconds() - 600) < 5
   and b2.displays["second"]["fw"] is None)

# ====================================================================== part 2
print("PART 2: the running app")
data = fresh_data("live")
store = board.Store(os.path.join(data, "deadlines.json"))
for n in range(24):                                   # enough for three pages on the screen
    store.add("Test", dt.date(2027, 3, 1) + dt.timedelta(days=n), "1236%02d.001" % n, "Test deadline %d" % n, "Other")
store.save()
opts = json.load(open(os.path.join(data, "options.json")))
ok("starting from 1.2 options (check_minutes present, new ones absent)",
   "check_minutes" in opts and "battery_minutes" not in opts)
opts.update(office_days=ALL_DAYS, office_start="00:00", office_end="23:59")
json.dump(opts, open(os.path.join(data, "options.json"), "w"))

DISPLAY, PAGE, HA = 18080, 18099, 18123
ha_log = open(os.path.join(WORK, "ha.log"), "w")
ha = subprocess.Popen([sys.executable, "-u", os.path.join(kit.TESTS, "fake_ha.py"), WORK], stdout=ha_log, stderr=ha_log)
env = dict(os.environ, BOARD_DATA=data, BOARD_DISPLAY_PORT=str(DISPLAY), BOARD_PAGE_PORT=str(PAGE),
           BOARD_ALLOW_ANY="1", BOARD_HA_URL="http://127.0.0.1:%d/api" % HA, SUPERVISOR_TOKEN="test")
app_log = open(os.path.join(WORK, "app.log"), "w")
app = subprocess.Popen([sys.executable, "-u", os.path.join(APP, "board.py")], env=env, stdout=app_log, stderr=app_log)


def get(port, path, headers=None):
    req = urllib.request.Request("http://127.0.0.1:%d%s" % (port, path), headers=headers or {})
    with urllib.request.urlopen(req, timeout=10) as r:
        return r.status, r.read()


for _ in range(50):
    try:
        get(DISPLAY, "/")
        break
    except Exception:
        time.sleep(0.2)


class Display:
    """A stand-in for the display software 1.3, following deadline-display.yaml step for step."""

    def __init__(self, name="deadline-display", view="", st=0x00, bus=0x00):
        self.name, self.view, self.st, self.bus = name, view, st, bus
        self.shown_version, self.shown_page, self.whites_off = 0, 1, False
        self.drew = False

    def check(self, wake, turn=0, redraw=False):
        _, body = get(DISPLAY, "/check?id=%s&view=%s&fw=13&page=%d&had=%d&turn=%d&wake=%d&battery=%.2f&st=%d&bus=%d&keys=%d"
                      % (self.name, self.view, self.shown_page, self.shown_version, turn, wake, 3.95, self.st,
                         self.bus, 0 if self.whites_off else 1))
        v, s, pages, show = [int(x) for x in body.split()]
        self.drew = v != self.shown_version or show != self.shown_page or redraw
        if self.drew:
            status, png = get(DISPLAY, "/panel.png?id=%s&view=%s&page=%d&v=%d&n=1" % (self.name, self.view, show, v))
            assert status == 200 and png[:8] == b"\x89PNG\r\n\x1a\n"
            self.png = png
            self.shown_version, self.shown_page = v, show
        return dict(sleep=s, pages=pages, page=show, drew=self.drew)


try:
    print(" a display on battery, then plugged in")
    dsp = Display()
    r = dsp.check(0)
    ok("switched on: page 1 of 3, drawn", r["page"] == 1 and r["pages"] == 3 and r["drew"], r)
    ok("on battery: told to sleep an hour", 3590 <= r["sleep"] <= 3600, r)
    open(os.path.join(WORK, "white_p1.png"), "wb").write(dsp.png)
    r = dsp.check(1)
    ok("timetable, nothing changed: no redraw", not r["drew"] and r["page"] == 1)
    dsp.st, dsp.bus = 0x14, 0x80
    r = dsp.check(1)
    ok("plugged in: told to sleep 10 minutes", 590 <= r["sleep"] <= 600 and not r["drew"], r)

    print(" the buttons")
    r = dsp.check(3, 1)
    ok("white (next): page 2, drawn, back in 5 minutes", r["page"] == 2 and r["drew"] and r["sleep"] == 300, r)
    open(os.path.join(WORK, "white_p2.png"), "wb").write(dsp.png)
    r = dsp.check(3, 1)
    ok("white (next): page 3", r["page"] == 3 and r["drew"] and r["sleep"] == 300, r)
    open(os.path.join(WORK, "white_p3.png"), "wb").write(dsp.png)
    r = dsp.check(3, 1)
    ok("white (next) on the last page: back to page 1, normal sleep", r["page"] == 1 and r["drew"] and r["sleep"] > 500, r)
    r = dsp.check(4, -1)
    ok("white (previous) on page 1: page 3", r["page"] == 3 and r["drew"], r)
    r = dsp.check(4, -1)
    ok("white (previous): page 2", r["page"] == 2 and r["drew"], r)
    r = dsp.check(2, 0, redraw=True)
    ok("green: same page, redrawn", r["page"] == 2 and r["drew"] and r["sleep"] == 300, r)
    r = dsp.check(5, 0)
    ok("still awake, nothing pressed: no redraw", r["page"] == 2 and not r["drew"], r)
    r = dsp.check(1)
    ok("timetable: back to page 1, drawn, 10 minutes", r["page"] == 1 and r["drew"] and 590 <= r["sleep"] <= 600, r)
    r = dsp.check(3, 2)
    ok("next pressed twice while busy: page 3", r["page"] == 3, r)
    # the list changes while page 3 is showing
    status, _ = get(PAGE, "/")
    req = urllib.request.Request("http://127.0.0.1:%d/add" % PAGE, method="POST",
                                 data=b"date=2027-06-01&ref=123499.001&text=Added+during+the+test&type=Other",
                                 headers={"Content-Type": "application/x-www-form-urlencoded", "X-Remote-User-Name": "tester"})
    try:
        urllib.request.urlopen(req, timeout=10).read()
    except urllib.error.HTTPError as exc:               # the page answers with a redirect
        ok("add accepted", exc.code in (302, 303), exc.code)
    r = dsp.check(3, 1)
    ok("list changed: next shows page 1 of the new list", r["page"] == 1 and r["drew"], r)

    print(" a display still on software 1.2 (says nothing about power or buttons)")
    _, body = get(DISPLAY, "/check?id=old-display&view=&page=2&battery=3.80")
    parts = body.split()
    ok("answer starts with the three numbers 1.2 reads", len(parts) == 4 and int(parts[2]) == 3, body)
    ok("1.2 display keeps the page it chose, hourly on battery timing", int(parts[3]) == 2 and int(parts[1]) == 300, body)
    _, body = get(DISPLAY, "/check?id=old-display&view=&page=1&battery=3.80")
    ok("1.2 display on page 1: an hour", 3590 <= int(body.split()[1]) <= 3600, body)
    _, old_png = get(DISPLAY, "/panel.png?id=old-display&view=&page=1&v=1")
    open(os.path.join(WORK, "green_p1.png"), "wb").write(old_png)
    _, new_png = get(DISPLAY, "/panel.png?id=deadline-display&view=&page=1&v=1")
    ok("the two displays get different footers", old_png != new_png)

    print(" odd requests")
    _, body = get(DISPLAY, "/check?id=odd&fw=13&page=abc&had=xyz&turn=999&wake=42&battery=nan&st=-1&bus=-1&keys=7")
    ok("nonsense values are ignored, not fatal", len(body.split()) == 4, body)
    _, body = get(DISPLAY, "/check?id=odd&fw=13&page=1&had=0&turn=0&wake=0&battery=3.9&st=-1&bus=-1&keys=1")
    ok("charger unreadable: treated as battery", 3590 <= int(body.split()[1]) <= 3600, body)

    print(" the Deadlines page")
    time.sleep(1.0)
    _, html = get(PAGE, "/", {"X-Remote-User-Name": "tester"})
    html = html.decode()
    open(os.path.join(WORK, "page.html"), "w").write(html)
    ok("table of displays with the new columns", "Woken by" in html and "<th>Power</th>" in html)
    ok("main display: USB power shown", "on USB power (charging), so it checks every 10 minutes" in html)
    ok("old display: note about loading new software", "before pack 1.3" in html and "old-display" in html)
    ok("odd display: charger note", "could not read its charger chip" in html)

    print(" what Home Assistant is told")
    time.sleep(1.5)
    ha_log.flush()
    states = open(os.path.join(WORK, "ha.log")).read()
    ok("plugged-in entity for the main display is on", "STATE binary_sensor.deadline_display_plugged_in = on" in states)
    ok("plugged-in entity for the old display is unknown",
       "STATE binary_sensor.deadline_display_old_display_plugged_in = unknown" in states)
    ok("plugged-in entity for the odd display is unknown",
       "STATE binary_sensor.deadline_display_odd_plugged_in = unknown" in states)

    print(" other pages still work")
    for p in ("/dashboards", "/completed", "/types", "/history", "/excel", "/export.xlsx", "/preview.png?page=2"):
        status, body = get(PAGE, p, {"X-Remote-User-Name": "tester"})
        ok("page %s" % p, status == 200 and len(body) > 200)
    status, body = get(DISPLAY, "/tv")
    ok("TV page", status == 200 and b"<!doctype html>" in body.lower()[:40])
finally:
    app.terminate()
    ha.terminate()
    app.wait(timeout=5)
    app_log.close()

log = open(os.path.join(WORK, "app.log")).read()
ok("no errors in the app log", "Traceback" not in log and "ERROR" not in log, log[-800:])
print("  log sample:", [line for line in log.split("\n") if "asked" in line][3][20:])
print("\n%d passed, %d failed" % (len(PASS), len(FAIL)))
if FAIL:
    print("FAILED:", FAIL)
sys.exit(1 if FAIL else 0)
