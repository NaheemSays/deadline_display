"""Tests for app 1.5. Part 1: Terminus, the starter file, renaming types (VD/Hire), backup and restore,
and updates from a list made by version 1.4, including a later barebones version.
Run:  python3 tests/test_1_5_app.py
"""
import datetime as dt
import importlib
import io
import json
import os
import shutil
import subprocess
import sys

import kit

APP = kit.APP
OLD = kit.old_app("1.4.0")
WORK = kit.work("test-1-5")
PASS, FAIL = [], []


def ok(label, cond, detail=""):
    (PASS if cond else FAIL).append(label)
    print(("  ok    " if cond else "  FAIL  ") + label + ((" -> " + str(detail)) if detail and not cond else ""))


def run_app(app, code, data):
    """Run a few lines against one copy of the app, in its own process."""
    env = dict(os.environ, BOARD_DATA=data, PYTHONPATH=app)
    r = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True)
    if r.returncode:
        raise SystemExit("helper failed:\n" + r.stderr)
    return r.stdout


MAKE_14 = '''
import board, datetime as dt, json, os
s = board.Store(os.path.join(os.environ["BOARD_DATA"], "deadlines.json"))
day = dt.date(2026, 12, 4)
rows = [(0, "123401.001", "Trial (1 day)", "Trial"), (1, "123402.001", "Hire invoice due", "Hire"),
        (3, "123403.001", "Repair estimate", "Hire"), (5, "123404.001", "Serve medical report", "Medical"),
        (9, "123405.001", "Liability decision", "Liability decision time"), (12, "123406.001", "Stage 2 pack", "Portal deadline")]
for days, ref, text, kind in rows:
    s.add("Test", day + dt.timedelta(days=days), ref, text, kind)
done = s.add("Test", day - dt.timedelta(days=30), "123407.001", "Old hire matter", "Hire")
done.update(done=True, done_at="2026-11-20T10:00:00", done_by="Test")
s.data["types"].append(dict(name="Costs budget", family="Other", fill="Yellow", edge="Red", colour="Yellow", label="Budget"))
s.data["dashboards"] = [dict(key="money", name="Money", types=["Court fee", "Hire"]),
                        dict(key="pre", name="Pre-issue", types=["Liability decision time", "Portal deadline"])]
%s
s.save()
print(len(s.data["types"]))
'''



def made_by_14(name, extra=""):
    folder = os.path.join(WORK, name)
    os.makedirs(folder)
    run_app(OLD, MAKE_14 % extra, folder)
    return folder


# ------------------------------------------------------------------ update from 1.4
d14 = made_by_14("from14")
path = os.path.join(d14, "deadlines.json")
raw14 = open(path, "rb").read()
before = json.loads(raw14)
ok("1.4 list made: 25 types, Hire among them, no version marker",
   len(before["types"]) == 25 and "Hire" in [t["name"] for t in before["types"]] and "app" not in before)

os.environ["BOARD_DATA"] = d14
sys.path.insert(0, APP)
board = importlib.import_module("board")
ok("the app is the version under test", board.VERSION == kit.VERSION)
ok("starter file read: 24 types, VD/Hire third", len(board.DEFAULT_TYPES) == 24 and board.DEFAULT_TYPES[2][0] == "VD/Hire"
   and "Hire" not in [t[0] for t in board.DEFAULT_TYPES])
store = board.Store(path)
names = store.type_names()
copy = path + ".before-" + kit.VERSION
ok("a copy of the 1.4 file is kept, byte for byte", os.path.exists(copy) and open(copy, "rb").read() == raw14)
ok("Hire has become VD/Hire", "Hire" not in names and "VD/Hire" in names)
vd = next(t for t in store.data["types"] if t["name"] == "VD/Hire")
ok("VD/Hire is Pre-issue, white with a blue outline, labelled VD/Hire",
   (vd["family"], vd["fill"], vd["edge"], vd["label"]) == ("Pre-issue", "White", "Blue", "VD/Hire"), vd)
ok("VD/Hire sits after the other Pre-issue types", names[:3] == ["Liability decision time", "Portal deadline", "VD/Hire"], names[:4])
ok("no type lost: the other 24 are all still there, the firm's own included",
   len(names) == 25 and "Costs budget" in names and set(names) - {"VD/Hire"} == {t["name"] for t in before["types"]} - {"Hire"})
kinds = [(i["ref"], i["type"], bool(i.get("done"))) for i in store.data["items"]]
ok("live and completed Hire deadlines carried over", [k for k in kinds if k[1] == "VD/Hire"] ==
   [("123402.001", "VD/Hire", False), ("123403.001", "VD/Hire", False), ("123407.001", "VD/Hire", True)]
   and not [k for k in kinds if k[1] == "Hire"], kinds)
ok("dashboards carried over; one that showed every Pre-issue type now shows VD/Hire too",
   store.dashboard("money")["types"] == ["Court fee", "VD/Hire"]
   and store.dashboard("pre")["types"] == ["Liability decision time", "Portal deadline", "VD/Hire"])
looks = {t["name"]: (t["family"], t["fill"], t["edge"], t["label"]) for t in store.data["types"]}
ok("Agree locus plans and Updated schedule are now Defence and directions, in green",
   looks["Agree locus plans"] == ("Defence and directions", "Green", "Green", "Locus plans")
   and looks["Updated schedule"] == ("Defence and directions", "Green", "Green", "Upd. schedule"), looks)
at = names.index("Court deadline")
ok("... and listed straight after Court deadline", names[at:at + 3] == ["Court deadline", "Agree locus plans", "Updated schedule"],
   names[at:at + 4])
ok("each one-off change is recorded as done", store.data["changes_done"] ==
   ["1.5.0 Hire", "1.5.0 Agree locus plans", "1.5.0 Updated schedule", "1.6.0 Experts"])
ok("the rename is remembered and noted in History", store.data["renamed"] == {"Hire": "VD/Hire"}
   and any("Renamed the type Hire to VD/Hire (3 deadlines" in h["what"] for h in store.data["history"])
   and any("VD/Hire is now in the family Pre-issue" in h["what"] for h in store.data["history"]))
saved = json.load(open(path))
ok("the file now says which version wrote it and holds every type", saved.get("app") == kit.VERSION and len(saved["types"]) == 25)
history = len(store.data["history"])
again = board.Store(path)
ok("starting again changes nothing", again.data == saved and len(again.data["history"]) == history)

# the firm had changed Hire: it keeps the firm's choices
d2 = made_by_14("own_hire", 't = [t for t in s.data["types"] if t["name"] == "Hire"][0]; t.update(fill="Red", edge="Red", colour="Red", label="HIRE")')
s2 = board.Store(os.path.join(d2, "deadlines.json"))
t2 = next(t for t in s2.data["types"] if t["name"] == "VD/Hire")
ok("a Hire type the firm had restyled keeps its family, colours and label",
   (t2["family"], t2["fill"], t2["edge"], t2["label"]) == ("Hire", "Red", "Red", "HIRE"), t2)

s2.data["types"][[t["name"] for t in s2.data["types"]].index("Updated schedule")].update(family="Other", fill="White", edge="Black")
s2.save()
back = board.Store(os.path.join(d2, "deadlines.json"))
ok("a change is made once only: a type put back by hand afterwards stays as the firm set it",
   next(t for t in back.data["types"] if t["name"] == "Updated schedule")["family"] == "Other")

# the firm had removed Hire on purpose: it is not brought back under the new name
d3 = made_by_14("no_hire", 's.data["types"] = [t for t in s.data["types"] if t["name"] != "Hire"]\n'
                           't = [t for t in s.data["types"] if t["name"] == "Agree locus plans"][0]; t["label"] = "Plans"\n'
                           's.data["items"] = [i for i in s.data["items"] if i["type"] != "Hire"]')
s3 = board.Store(os.path.join(d3, "deadlines.json"))
ok("a Hire type removed on purpose does not come back as VD/Hire",
   "VD/Hire" not in s3.type_names() and "Hire" not in s3.type_names() and len(s3.type_names()) == 24)
t3 = next(t for t in s3.data["types"] if t["name"] == "Agree locus plans")
ok("a type whose label the firm had changed keeps its family and colours",
   (t3["family"], t3["fill"], t3["edge"], t3["label"]) == ("Other", "White", "Black", "Plans"), t3)

# ------------------------------------------------------------------ a later barebones version
bare = os.path.join(WORK, "bare_app")
shutil.copytree(APP, bare, ignore=shutil.ignore_patterns("__pycache__"))
json.dump({"types": [["Other", "Other", "White", "Black", "Other"]], "first_types": [], "renames": []},
          open(os.path.join(bare, "starter.json"), "w"))
bare_before = open(path, "rb").read()
LOOK = '''
import board, json, os
s = board.Store(os.path.join(os.environ["BOARD_DATA"], "deadlines.json"))
print(json.dumps(dict(defaults=[t[0] for t in board.DEFAULT_TYPES], names=s.type_names(), history=len(s.data["history"]),
                      kinds=sorted({i["type"] for i in s.data["items"]}), dash=[d["types"] for d in s.data["dashboards"]])))
'''
seen = json.loads(run_app(bare, LOOK, d14))
ok("barebones copy of the app starts from one type", seen["defaults"] == ["Other"])
ok("an existing list run by the barebones app keeps all 25 types", seen["names"] == names, seen["names"])
ok("... and its deadlines, dashboards and history are untouched",
   seen["kinds"] == sorted({i["type"] for i in store.data["items"]}) and seen["history"] == history
   and seen["dash"] == [d["types"] for d in store.data["dashboards"]])
ok("... and the file on disk is unchanged by it", open(path, "rb").read() == bare_before)
fresh = os.path.join(WORK, "bare_new")
os.makedirs(fresh)
seen = json.loads(run_app(bare, LOOK, fresh))
ok("a new installation of the barebones app has the single type Other", seen["names"] == ["Other"])
os.remove(os.path.join(bare, "starter.json"))
seen = json.loads(run_app(bare, LOOK, d14))
ok("with no starter file at all, an existing list still keeps its types", seen["names"] == names)
open(os.path.join(bare, "starter.json"), "w").write("{ this is not json")
seen = json.loads(run_app(bare, LOOK, d14))
ok("with a damaged starter file, an existing list still keeps its types", seen["names"] == names)

# ------------------------------------------------------------------ renaming by hand
ok("rename to a name in use is refused", store.rename_type("Medical", "Trial").startswith("There is already"))
ok("rename of an unknown type is refused", store.rename_type("Nothing", "X") == "That type was not found.")
ok("rename to the same or an empty name does nothing", store.rename_type("Medical", "Medical") == "" and
   store.rename_type("Medical", "  ") == "" and "Medical" in store.type_names())
ok("rename works", store.rename_type("Medical", "Medical evidence", "Tester") == "" and
   [i["type"] for i in store.data["items"] if i["ref"] == "123404.001"] == ["Medical evidence"])
med = next(t for t in store.data["types"] if t["name"] == "Medical evidence")
ok("a label that was the name follows it, cut to 13 letters", med["label"] == "Medical evide", med["label"])
store.rename_type("Medical evidence", "Medical reports")
ok("a chain of renames leads to the newest name", store.data["renamed"] == {"Hire": "VD/Hire", "Medical": "Medical reports",
                                                                             "Medical evidence": "Medical reports"})

# ------------------------------------------------------------------ Excel made before the renames
b = board.Board(store, {}, today=dt.date(2026, 12, 4))
name, data = board.export_workbook(b, "Tester")
from openpyxl import load_workbook
wb = load_workbook(io.BytesIO(data))
ws = wb["Deadlines"]
last = ws.max_row + 1
ws.cell(last, 1, dt.date(2027, 1, 20)); ws.cell(last, 2, "123499.001"); ws.cell(last, 3, "Old workbook row"); ws.cell(last, 4, "Hire")
tw = wb["Types"]
tw.append(["Hire", "Hire", "Blue", "Blue", "Hire"])
out = io.BytesIO(); wb.save(out)
worked, message = board.import_workbook(b, "Tester", out.getvalue(), "old.xlsx")
ok("a workbook that still says Hire imports under VD/Hire, and Hire is not re-created",
   worked and "Hire" not in store.type_names()
   and [i["type"] for i in store.data["items"] if i["ref"] == "123499.001"] == ["VD/Hire"], message)

# ------------------------------------------------------------------ backup and restore
whole = json.dumps(store.data).encode()
d5 = os.path.join(WORK, "restored"); os.makedirs(d5)
s5 = board.Store(os.path.join(d5, "deadlines.json"))
s5.add("Someone", dt.date(2026, 12, 25), "999999.001", "Will be replaced", "Other")
ok("a file that is not a backup is refused and nothing changes",
   s5.restore(b"{\"items\": 3}", "T", "x.json").startswith("That file is not a backup") and
   s5.restore(b"not json", "T", "x.json").startswith("That file is not a backup") and len(s5.data["items"]) == 1)
ok("restore works", s5.restore(whole, "Tester", "backup.json") == "")
ok("restored list equals the original: deadlines, types, dashboards, renames",
   s5.data["items"] == store.data["items"] and s5.data["types"] == store.data["types"]
   and s5.data["dashboards"] == store.data["dashboards"] and s5.data["renamed"] == store.data["renamed"])
ok("the replaced list was set aside first, and new numbers do not clash",
   os.path.exists(os.path.join(d5, "deadlines.json.before-restore"))
   and s5.data["next_id"] > max(i["id"] for i in s5.data["items"]))
ok("the restored file reads back the same", board.Store(os.path.join(d5, "deadlines.json")).data["items"] == store.data["items"])

# ------------------------------------------------------------------ the font
ok("this system draws Terminus from its own pixel shapes", board.terminus_ok())
ok("the display font is Terminus unless DejaVu is chosen", b.style() == "terminus"
   and board.Board(store, {"font": "DejaVu"}).style() == "dejavu" and b.view()["style"] == "terminus")
import sample
from PIL import Image, ImageChops
shot = Image.open(os.path.join(kit.FIXTURES, "terminus-exact-pixels.png")).convert("RGB")
drawn = board.draw_page(sample.view(board, style="terminus"), 1, "preview")


def same_but_for_16(a, b):
    """1.6 changed two things on purpose: this week's tab is orange, and the likeness of yellow is lighter."""
    pa, pb = a.load(), b.load()
    return all(pa[x, y] == pb[x, y] or x < board.TAB_W or (pa[x, y], pb[x, y]) == ((226, 194, 0), (240, 222, 60))
               for y in range(a.height) for x in range(a.width))


ok("the app's Terminus picture is the screenshot the font was chosen from, but for this week's tab and the lighter yellow",
   shot.size == drawn.size and same_but_for_16(shot, drawn) and ImageChops.difference(shot, drawn).getbbox() is not None)


def bar(title, part, low=False, settings=None):
    """The picture's top bar for a screen with this name: (paper pixels left of the middle, right of it)."""
    screen = dict(board.screen_of(settings or {}), title=title)
    v = sample.view(board, style="terminus", screen=screen)
    v["title"], v["battery_low"] = ("Trials and hearings" if part else ""), low
    top = board.draw_page(v, 1, "device", screen).crop((0, 0, screen["w"], 38)).convert("L")
    edge = 24 + 19 * 14 + 8                     # just past the date, which is 19 letters of 14 pixels
    count = lambda box: sum(1 for p in top.crop(box).tobytes() if p > 128)
    return count((edge, 0, 470, 38)), count((470, 0, 650, 38)), count((0, 0, edge, 38))


plain, named, part, part_named = bar("", False), bar("Litigation", False), bar("", True), bar("Litigation", True)
ok("the top bar carries the screen's name", plain[0] == 0 and named[0] > 100 and named[1] == plain[1] == 0)
ok("... and says nothing about the dashboard the screen shows", part == plain and part_named == named)
long_name = bar("A very long name for one display that goes on", False)
ok("a name too long for the room is cut short, and the date is untouched", long_name[0] > named[0] and long_name[2] == plain[2] > 500)
low = bar("Litigation", False, True)
ok("a low battery is still warned of, beside the name", low[1] > 100 and low[0] == named[0])
narrow = dict(kind="epaper", w=600, h=400)
ok("on a narrow screen with a low battery the date and the warning stay whole, and the name gives way",
   bar("Litigation", False, True, narrow) == bar("", False, True, narrow) and bar("", False, True, narrow)[2] == plain[2])
ok("the first display is called All deadlines while it shows every deadline",
   b.screen("deadline-display")["title"] == "All deadlines" and b.screen("deadline-display", "")["shows"] == "")
ok("... and goes by its own name when its display file asks for one dashboard",
   b.screen("deadline-display", "money")["title"] == "deadline-display" and b.screen("deadline-display", "money")["shows"] == "money")
store.data.setdefault("screens", {})["deadline-display"] = dict(kind="e1002", dash="money")
ok("... or when one dashboard is chosen for it on the Screens page", b.screen("deadline-display")["title"] == "deadline-display")
store.data["screens"]["deadline-display"] = dict(kind="e1002", dash="money", label="Front desk")
ok("a name given to it is shown whatever it shows", b.screen("deadline-display")["title"] == "Front desk")
del store.data["screens"]["deadline-display"]
store.data["screens"]["wall"] = dict(kind="e1001", label="Litigation")
store.data["screens"]["quiet"] = dict(kind="e1002", label="")
ok("any other screen has its own name, or the name given, or none", b.screen("second-display")["title"] == "second-display"
   and b.screen("wall")["title"] == "Litigation" and b.screen("quiet")["title"] == "")
ok("the name is part of the picture's version, so a new name redraws the display",
   b.view("", False, b.screen("wall"))["version"] != b.view("", False, dict(b.screen("wall"), title="Other"))["version"])
v1 = b.view()["version"]
ok("changing the font changes the picture's version, so the display redraws",
   board.Board(store, {"font": "DejaVu"}, today=dt.date(2026, 12, 4)).view()["version"] != v1)

if __name__ == "__main__":
    print("\n%d passed, %d failed%s" % (len(PASS), len(FAIL), (": " + "; ".join(FAIL)) if FAIL else ""))
    sys.exit(1 if FAIL else 0)
