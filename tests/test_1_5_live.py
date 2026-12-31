"""Tests for app 1.5, part 2: the app running as it does in Home Assistant, asked over the network.
Screens of other kinds and sizes, display files, TRMNL devices, rotating web screens, custom pages,
renaming on the Types page, backup and restore.   Run:  python3 tests/test_1_5_live.py
"""
import datetime as dt
import io
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

from PIL import Image

import kit
from test_1_5_app import APP, OLD, MAKE_14, run_app, ok, PASS, FAIL       # also runs part 1

WORK = kit.work("test-1-5-live")
live = os.path.join(WORK, "live")
os.makedirs(live)
run_app(OLD, MAKE_14 % "", live)
json.dump(dict(office_days=["mon", "tue", "wed", "thu", "fri", "sat", "sun"], office_start="00:00", office_end="23:59",
               battery_minutes=60, plugged_minutes=10, week_days=7, hearing_fee_days=28, low_battery_volts=3.5,
               editors=[], keep_display_awake=False), open(os.path.join(live, "options.json"), "w"))
DISPLAY, PAGE = 18180, 18199
HOME = "http://homeassistant.local:%d" % DISPLAY
env = dict(os.environ, BOARD_DATA=live, BOARD_DISPLAY_PORT=str(DISPLAY), BOARD_PAGE_PORT=str(PAGE), BOARD_ALLOW_ANY="1",
           BOARD_TODAY="2026-12-04")
env.pop("SUPERVISOR_TOKEN", None)
log = open(os.path.join(WORK, "app.log"), "w")
app = subprocess.Popen([sys.executable, "-u", os.path.join(APP, "board.py")], env=env, stdout=log, stderr=log)
WHO = {"X-Remote-User-Name": "tester", "Host": "homeassistant.local:8123"}
PURE = {"paper": (255, 255, 255), "black": (0, 0, 0), "red": (255, 0, 0), "blue": (0, 0, 255), "green": (0, 255, 0),
        "yellow": (255, 255, 0)}


def get(port, path, headers=None):
    req = urllib.request.Request("http://127.0.0.1:%d%s" % (port, path), headers=headers or {})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.status, r.read()


def page(path):
    return get(PAGE, path, WHO)[1].decode()


def post(path, **fields):
    req = urllib.request.Request("http://127.0.0.1:%d%s" % (PAGE, path), method="POST",
                                 data=urllib.parse.urlencode(fields).encode(),
                                 headers=dict(WHO, **{"Content-Type": "application/x-www-form-urlencoded"}))
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return urllib.parse.unquote(r.geturl())
    except urllib.error.HTTPError as exc:
        return "error %d" % exc.code


def upload(path, filename, data):
    edge = "----testedge"
    body = (("--%s\r\nContent-Disposition: form-data; name=\"file\"; filename=\"%s\"\r\n\r\n" % (edge, filename)).encode()
            + data + ("\r\n--%s--\r\n" % edge).encode())
    req = urllib.request.Request("http://127.0.0.1:%d%s" % (PAGE, path), method="POST", data=body,
                                 headers=dict(WHO, **{"Content-Type": "multipart/form-data; boundary=" + edge}))
    with urllib.request.urlopen(req, timeout=20) as r:
        return urllib.parse.unquote(r.geturl())


def picture(path):
    return Image.open(io.BytesIO(get(DISPLAY, path)[1]))


def inks(img):
    return {c for _, c in img.convert("RGB").getcolors(1 << 24)}


for _ in range(60):
    try:
        get(DISPLAY, "/")
        break
    except Exception:
        time.sleep(0.2)
try:
    home = page("/")
    ok("pages show the version and the Screens and Pages entries",
       kit.FOOT in home and '/displays">Screens</a>' in home and '/pages">Pages</a>' in home)
    ok("VD/Hire is offered under Pre-issue when adding a deadline",
       re.search(r'<optgroup label="Pre-issue">(<option[^>]*>[^<]*</option>)*<option[^>]*>VD/Hire</option>', home) is not None)
    ok("the two moved types are offered under Defence and directions", re.search(
        r'<optgroup label="Defence and directions">.*?<option[^>]*>Agree locus plans</option><option[^>]*>Updated schedule</option>'
        r'</optgroup>', home) is not None)

    # ---- the first display is untouched: same address, same size, six pure inks
    line = get(DISPLAY, "/check?id=deadline-display&view=&fw=13&page=1&wake=1&battery=4.02&st=20&bus=128&keys=1")[1].decode()
    ok("the reTerminal's check still answers four numbers", len(line.split()) == 4 and all(x.isdigit() for x in line.split()), line)
    first = picture("/panel.png?id=deadline-display&view=&page=1")
    ok("its picture is 800 by 480 in the six pure inks", first.size == (800, 480) and inks(first) <= set(PURE.values())
       and PURE["yellow"] in inks(first) and PURE["blue"] in inks(first), (first.size, inks(first)))

    # ---- Types page: rename
    kinds = page("/types")
    row = [r for r in kinds.split("<tr>") if 'name="rename" value="Court fee"' in r]
    n = re.search(r'name="n" value="(\d+)"', row[0]) if row else None
    ok("the Types page offers each type's name for changing", n is not None)
    where = post("/types", n=n.group(1), rename="Court and hearing fees", family="Fees", fill="Blue", edge="Blue", label="Fees")
    after = page("/types")
    ok("renaming a type on the Types page works, and renames that type only", "msg=Type saved" in where
       and 'name="rename" value="Court and hearing fees"' in after and 'name="rename" value="Court fee"' not in after
       and 'name="rename" value="Liability decision time"' in after)
    where = post("/types", n=n.group(1), rename="Trial", family="Fees", fill="Blue", edge="Blue", label="Fees")
    ok("renaming to a name in use is refused", "err=There is already a type called Trial" in where, where)

    # ---- backup and restore
    excel = page("/excel")
    # Since 1.10.2 a backup has an address of its own: it shared /restore with the button for a completed deadline.
    ok("the Excel page offers a backup and a restore", "backup.json" in excel and 'action="/restore-backup"' in excel)
    status, raw = get(PAGE, "/backup.json", WHO)
    whole = json.loads(raw)
    ok("the backup holds the list, its types and its dashboards", len(whole["items"]) == 7 and len(whole["types"]) == 25
       and whole["app"] == kit.VERSION and [d["key"] for d in whole["dashboards"]] == ["money", "pre"])
    post("/add", date="2026-12-30", ref="123450.001", text="Added after the backup", type="Other")
    where = upload("/restore-backup", "backup.json", raw)
    ok("restoring the backup puts the list back as it was", "msg=Restored" in where and "Added after the backup" not in page("/"), where)
    where = upload("/restore-backup", "wrong.json", b"[1, 2, 3]")
    ok("a file that is not a backup is refused", "err=That file is not a backup" in where, where)

    # ---- Screens page and display files
    screens = page("/displays")
    ok("the Screens page lists the first display as a reTerminal E1002, called All deadlines",
       '<h2>All deadlines <span class="note">deadline-display</span></h2>' in screens
       and 'value="e1002" selected' in screens and "display-file?name=deadline-display" in screens)
    status, raw = get(PAGE, "/display-file?name=deadline-display", WHO)
    made = raw.decode()
    original = open(os.path.join(APP, "display", "reterminal-e1002.yaml"), encoding="utf-8").read()
    ok("its display file is the 1.3 file with the address and name filled in",
       '  board_url: "%s"' % HOME in made and '  display_name: "deadline-display"' in made and '  dashboard: ""' in made
       and made.replace(HOME, "http://HOME-ASSISTANT-IP:8080") == original)
    ok("a new mono reTerminal can be added", "msg=Screen added" in post("/screen-add", name="Wall-Mono", kind="e1001"))
    ok("adding the same name again is refused", "err=There is already a screen" in post("/screen-add", name="wall-mono", kind="web"))
    where = post("/screen-save", name="wall-mono", kind="e1001", dash="money", scale="1")
    mono_file = get(PAGE, "/display-file?name=wall-mono", WHO)[1].decode()
    ok("its display file names it, its dashboard and the black-and-white panel", "msg=Screen saved" in where
       and '  display_name: "wall-mono"' in mono_file and '  dashboard: "money"' in mono_file
       and "model: seeed-reterminal-e1001" in mono_file and "Seeed-reTerminal-E1002" not in mono_file)
    open(os.path.join(WORK, "wall-mono.yaml"), "w", encoding="utf-8").write(mono_file)
    open(os.path.join(WORK, "deadline-display.yaml"), "w", encoding="utf-8").write(made)
    mono = picture("/panel.png?id=wall-mono&view=whatever")
    ok("the mono reTerminal's picture is 800 by 480 in black and white only",
       mono.size == (800, 480) and inks(mono) == {PURE["paper"], PURE["black"]}, inks(mono))
    money = get(DISPLAY, "/check?id=wall-mono&view=&fw=13&page=1&wake=1")[1].decode().split()
    allrows = get(DISPLAY, "/check?id=deadline-display&view=&fw=13&page=1&wake=1")[1].decode().split()
    ok("the dashboard chosen on the Screens page wins over the one the display asks for", money[0] != allrows[0])

    # ---- the name in the top bar
    shown = page("/displays")
    ok("the Screens page offers the name shown on each e-paper screen, starting as the screen's own name",
       'name="label" value="wall-mono"' in shown and 'name="label" value="All deadlines"' in shown)
    before = get(DISPLAY, "/check?id=wall-mono&fw=13&page=1&wake=1")[1].decode().split()[0]
    post("/screen-save", name="wall-mono", kind="e1001", dash="money", scale="1", label="Litigation")
    after = get(DISPLAY, "/check?id=wall-mono&fw=13&page=1&wake=1")[1].decode().split()[0]
    kept = json.loads(get(PAGE, "/backup.json", WHO)[1])["screens"]["wall-mono"]
    ok("a new name is saved and makes the display redraw", before != after and kept["label"] == "Litigation"
       and 'name="label" value="Litigation"' in page("/displays")
       and '<h2>Litigation <span class="note">wall-mono</span></h2>' in page("/displays"), kept)
    post("/screen-save", name="wall-mono", kind="e1001", dash="money", scale="1", label="")
    ok("an emptied name shows none", json.loads(get(PAGE, "/backup.json", WHO)[1])["screens"]["wall-mono"]["label"] == "")
    post("/screen-save", name="wall-mono", kind="e1001", dash="money", scale="1", label="wall-mono")
    ok("the screen's own name typed back in is the starting state again",
       "label" not in json.loads(get(PAGE, "/backup.json", WHO)[1])["screens"]["wall-mono"])
    post("/screen-save", name="deadline-display", kind="e1002", dash="-", scale="1", label="All deadlines")
    ok("saving the first display as it stands does not fix its name",
       "label" not in json.loads(get(PAGE, "/backup.json", WHO)[1])["screens"]["deadline-display"])
    post("/screen-save", name="deadline-display", kind="e1002", dash="money", scale="1", label="All deadlines")
    ok("set to one dashboard with its name left alone, the first display goes by its own name, not All deadlines",
       'name="label" value="deadline-display"' in page("/displays"))
    post("/screen-save", name="deadline-display", kind="e1002", dash="-", scale="1", label="deadline-display")
    ok("... and is All deadlines again once it shows every deadline", 'name="label" value="All deadlines"' in page("/displays")
       and "label" not in json.loads(get(PAGE, "/backup.json", WHO)[1])["screens"]["deadline-display"])

    # ---- other sizes and colour sets
    post("/screen-add", name="big-colour", kind="e1004")
    big = picture("/panel.png?id=big-colour")
    ok("a reTerminal E1004 gets a 1600 by 1200 picture in the six inks", big.size == (1600, 1200) and inks(big) <= set(PURE.values()))
    # all but the tab column and the tag column, where 1.6 lays mixed colours at the screen's own pixels
    rest = big.crop((24, 0, 1320, 1200))
    small = rest.resize((648, 600), Image.NEAREST).resize((1296, 1200), Image.NEAREST)
    ok("... made of whole double-size pixels, so the lettering stays sharp", small.tobytes() == rest.tobytes())
    post("/screen-add", name="odd", kind="epaper")
    where = post("/screen-save", name="odd", kind="epaper", dash="", scale="1", turn="90", w="1200", h="825", inks="bwr")
    odd = picture("/panel.png?id=odd")
    ok("a custom screen: its size, turned a quarter, in black, white and red only",
       odd.size == (825, 1200) and inks(odd) <= {PURE["paper"], PURE["black"], PURE["red"]}, (odd.size, inks(odd)))
    ok("the preview of a turned screen is the right way up", picture("/preview.png?id=odd").size == (1200, 825))
    post("/screen-save", name="odd", kind="epaper", dash="", scale="4", turn="0", w="1200", h="825", inks="mono")
    shown = page("/displays")
    ok("lettering too large for the screen is brought down to what fits", re.search(
        r'<h2>odd</h2>.*?<option value="2" selected>Double</option>', shown, re.S) is not None)
    ok("the Screens page shows each e-paper screen's picture and address", "preview.png?id=odd" in shown
       and "%s/panel.png?id=odd" % HOME in shown and "%s/panel.png?id=big-colour" % HOME in shown)

    # ---- TRMNL devices
    og = {"ID": "AA:BB:CC:DD:EE:FF", "FW-Version": "1.8.16", "Model": "og"}
    setup = json.loads(get(DISPLAY, "/api/setup", og)[1])
    ok("a TRMNL device is set up: status 200, a key, its short name", setup["status"] == 200 and len(setup["api_key"]) == 32
       and setup["friendly_id"] == "DDEEFF" and setup["image_url"].startswith("http://127.0.0.1:%d/trmnl/trmnl-ddeeff/" % DISPLAY), setup)
    ask = dict(og, **{"Access-Token": setup["api_key"], "Battery-Voltage": "4.02", "RSSI": "-60", "Width": "800",
                      "Height": "480", "Refresh-Rate": "900"})
    told = json.loads(get(DISPLAY, "/api/display", ask)[1])
    ok("it is told what to show, in the fields its firmware reads",
       told["status"] == 0 and told["filename"].startswith("screen-ddeeff-") and len(told["filename"]) <= 31
       and told["image_url"] == "http://127.0.0.1:%d/trmnl/trmnl-ddeeff/%s.png" % (DISPLAY, told["filename"])
       and type(told["refresh_rate"]) is int and 60 <= told["refresh_rate"] <= 3600 and told["update_firmware"] is False
       and told["reset_firmware"] is False and told["firmware_url"] is None and told["special_function"] == "none", told)
    status, raw = get(DISPLAY, urllib.parse.urlparse(told["image_url"]).path)
    shot = Image.open(io.BytesIO(raw))
    ok("its picture is a one-bit PNG of 800 by 480, well under the device's limit",
       shot.mode == "1" and shot.size == (800, 480) and raw[:4] == b"\x89PNG" and len(raw) < 90000, (shot.mode, shot.size, len(raw)))
    again = json.loads(get(DISPLAY, "/api/display", ask)[1])
    ok("the file name stays the same while the picture does", again["filename"] == told["filename"])
    time.sleep(1.1)
    post("/add", date="2026-12-01", ref="123460.001", text="An overdue thing", type="Other")
    changed = json.loads(get(DISPLAY, "/api/display", ask)[1])
    ok("... and changes when the list changes", changed["filename"] != told["filename"])
    x = {"ID": "11:22:33:44:55:66", "Model": "x", "Width": "1872", "Height": "1404", "Battery-Voltage": "3.9"}
    get(DISPLAY, "/api/setup", x)
    told_x = json.loads(get(DISPLAY, "/api/display", x)[1])
    status, raw = get(DISPLAY, urllib.parse.urlparse(told_x["image_url"]).path)
    shot = Image.open(io.BytesIO(raw))
    ok("a TRMNL X gets a one-bit 1872 by 1404 picture under its limit", shot.mode == "1" and shot.size == (1872, 1404)
       and len(raw) < 750000, (shot.size, len(raw)))
    req = urllib.request.Request("http://127.0.0.1:%d/api/log" % DISPLAY, method="POST",
                                 data=json.dumps({"logs": [{"message": "hello from the device"}]}).encode(),
                                 headers={"ID": og["ID"], "Content-Type": "application/json"})
    ok("the device's log lines are accepted", urllib.request.urlopen(req, timeout=10).status == 200)
    shown = page("/displays")
    ok("both devices appear on the Screens page with their battery", "<h2>trmnl-ddeeff</h2>" in shown and "<h2>trmnl-445566</h2>" in shown
       and "Battery: 4.02 V" in shown and 'value="trmnl_x" selected' in shown)
    ok("a request with no device ID is turned away politely", json.loads(get(DISPLAY, "/api/display", {})[1])["status"] == 202)
    ok("nothing warns that a TRMNL runs old display software", "display software from before" not in shown)

    # ---- custom pages and rotating web screens
    ok("a page can be added", "msg=Page added" in post("/page-add", name="Office notices"))
    post("/page-add", name="Late")
    where = post("/page-save", key="office_notices", name="Office notices", when="always",
                 html="<h1>Notices</h1><p id=a>{{overdue}} overdue of {{live}}; money {{live:money}}; {{nothing}}</p>{{warnings}}{{deadlines:money}}<p id=n>{{next}}</p>")
    post("/page-save", key="late", name="Late", when="overdue", html="<h1 class=red>{{overdue}} OVERDUE</h1>")
    notice = get(DISPLAY, "/page/office_notices")[1].decode()
    ok("a page's words are filled in from the list", "msg=Page saved" in where and "<p id=a>1 overdue of 7; money 2; {{nothing}}</p>" in notice, notice[-900:])
    ok("... with a warning box, a table of the dashboard's deadlines and the next deadline",
       '<p class="warning">1 deadline is overdue</p>' in notice and notice.count("<tr>") == 2 and "VD/Hire" in notice
       and "<p id=n>01.12  123460.001  An overdue thing</p>" in notice)
    req = urllib.request.Request("http://127.0.0.1:%d/page-view?key=office_notices" % PAGE, headers=WHO)
    with urllib.request.urlopen(req, timeout=10) as r:
        seen_page, policy = r.read().decode(), r.headers.get("Content-Security-Policy")
    ok("the page can be seen from the Pages page too, shut off from Home Assistant", "<h1>Notices</h1>" in seen_page
       and policy == "sandbox allow-scripts" and "%s/page/office_notices" % HOME in page("/pages"), policy)
    web_picture = picture("/panel.png?id=reception-tv") if False else None
    post("/screen-add", name="reception-tv", kind="web")
    where = post("/screen-save", name="reception-tv", kind="web", first_seconds="15", seconds="15", order_0="2", item_0="list:", order_1="1",
                 item_1="page:office_notices", order_2="3", item_2="page:late", order_3="", item_3="warnings", order_4="4",
                 item_4="list:money")
    plan = json.loads(get(DISPLAY, "/show/reception-tv?data=1")[1])
    ok("a web screen rotates between the chosen screens in the chosen order", "msg=Screen saved" in where and plan == dict(
        app=kit.VERSION, seconds=15, first=15, items=["/page/office_notices", "/tv/all?turn=15&first=15&hold=1", "/page/late",
                                              "/tv/money?turn=15&first=15&hold=1"]), plan)
    post("/complete", id="8")
    done = [i for i in json.loads(get(PAGE, "/backup.json", WHO)[1])["items"] if i["ref"] == "123460.001"]
    plan = json.loads(get(DISPLAY, "/show/reception-tv?data=1")[1])
    ok("a page shown only while something is overdue drops out when nothing is", done and done[0].get("done")
       and plan["items"] == ["/page/office_notices", "/tv/all?turn=15&first=15&hold=1", "/tv/money?turn=15&first=15&hold=1"], plan)
    shell = get(DISPLAY, "/show/reception-tv")[1].decode()
    ok("the rotating page carries its plan and asks for changes", '"/page/office_notices"' in shell and "/show/reception-tv?data=1&" in shell
       and "<iframe" in shell)
    tv = get(DISPLAY, "/tv/all?turn=15&frame=1")[1].decode()
    ok("a list inside a rotating screen reports its pages", "postMessage({deadlineBoard: 1, pages: pages}" in tv and "turn = 15" in tv)
    ok("a screen with nothing chosen shows the whole list", json.loads(get(DISPLAY, "/show/never-set-up?data=1")[1])["items"] == ["/tv/all?turn=30&first=30"])
    shown = page("/displays")
    ok("the Screens page gives the web screen's address and its numbered choices", "%s/show/reception-tv" % HOME in shown
       and re.search(r'name="order_0" value="1"><input type="hidden" name="item_0" value="page:office_notices">', shown) is not None)
    index = get(DISPLAY, "/")[1].decode()
    ok("the open port's index lists the rotating screen and the pages", '/show/reception-tv' in index and '/page/office_notices' in index)
    post("/page-save", key="late", remove="1")
    ok("removing a page takes it off the screens that showed it", "page:late" not in json.dumps(json.loads(get(PAGE, "/backup.json", WHO)[1])["screens"]))
    ok("the built-in warnings page exists", "<h1>Warnings</h1>" in get(DISPLAY, "/page/-warnings")[1].decode())
    ok("a web screen asked for a picture gets the ordinary one rather than an error", picture("/panel.png?id=reception-tv").size == (800, 480))
    ok("the Screens page names the lettering in use", "lettered in Terminus Bold" in page("/displays"))
    try:
        get(DISPLAY, "/page/nothing-here")
        ok("an unknown page is not found", False)
    except urllib.error.HTTPError as exc:
        ok("an unknown page is not found", exc.code == 404)

    # ---- forgetting
    where = post("/screen-save", name="odd", kind="epaper", forget="1")
    ok("a screen can be forgotten", "msg=Screen forgotten" in where and "<h2>odd</h2>" not in page("/displays"))
    dash = page("/dashboards")
    ok("the Dashboards page points to the Screens page", '/displays">Screens page</a>' in dash)
    ok("the app's log has no errors", "Traceback" not in open(os.path.join(WORK, "app.log")).read())
finally:
    app.terminate()
    app.wait()

if __name__ == "__main__":
    print("\n%d passed, %d failed%s" % (len(PASS), len(FAIL), (": " + "; ".join(FAIL)) if FAIL else ""))
    sys.exit(1 if FAIL else 0)
