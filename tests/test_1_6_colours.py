"""Tests for app 1.6: mixed colours, the gold Experts family, the tab for this week, the colour chart.

Part 1 calls the app's own functions. Part 2 starts the app and talks to it the way a display,
a browser and a TRMNL device do.   Run:  python3 tests/test_1_6_colours.py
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

from PIL import Image, ImageDraw

import kit

APP = kit.APP
V15 = kit.old_app("1.5.0")
WORK = kit.work("test-1-6")
PASS, FAIL = [], []
TODAY = dt.date(2026, 12, 4)
# 4 December 2026 is a Friday. These tests are about colours, and count days from it: with an office
# that works every day, the next working day is simply the day after.
EVERY_DAY = dict(office_days=["mon", "tue", "wed", "thu", "fri", "sat", "sun"])


def ok(label, cond, detail=""):
    (PASS if cond else FAIL).append(label)
    print(("  ok    " if cond else "  FAIL  ") + label + ((" -> " + str(detail)[:400]) if detail and not cond else ""))


def run_app(app, code, data):
    """Run a few lines against one copy of the app, in its own process."""
    env = dict(os.environ, BOARD_DATA=data, PYTHONPATH=app)
    r = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True)
    if r.returncode:
        raise SystemExit("helper failed:\n" + r.stderr)
    return r.stdout


first = os.path.join(WORK, "first")
os.makedirs(first)
os.environ["BOARD_DATA"] = first
sys.path.insert(0, APP)
import board            # noqa: E402
import colours          # noqa: E402

DEVICE = board.INKS["device"]
PAPER, BLACK, RED, YELLOW = DEVICE["paper"], DEVICE["black"], DEVICE["red"], DEVICE["yellow"]

print("PART 1: the colours")
mixes = colours.MIXES
ok("22 colours: the six inks and sixteen mixed ones, no name twice",
   len(board.TAG_COLOURS) == 22 == len(set(board.TAG_COLOURS)) and board.TAG_COLOURS[:6] == board.PLAIN_COLOURS
   and len(mixes) == 16, board.TAG_COLOURS)
ok("every mixed colour is two different inks, the second on one or two pixels in four",
   all(a != b and {a, b} <= set(DEVICE) and share in (1, 2) for a, b, share in mixes.values()))
ok("no two mixed colours are the same mixture",
   len({(frozenset((a, b)), share if share == 2 else (a, share)) for a, b, share in mixes.values()}) == 16)
ok("Gold is yellow with one pixel in four red, Orange is red with one in four yellow, Amber is half of each",
   mixes["Gold"] == ("yellow", "red", 1) and mixes["Orange"] == ("red", "yellow", 1) and set(mixes["Amber"][:2]) == {"red", "yellow"}
   and mixes["Amber"][2] == 2)
ok("every colour has a likeness for a web page", all(re.fullmatch(r"#[0-9a-f]{3}([0-9a-f]{3})?", board.WEB_INK[c]) for c in board.TAG_COLOURS))
ok("the likeness of yellow is the lighter one", board.WEB_INK["Yellow"] == "#f0de3c" and board.INKS["preview"]["yellow"] == (240, 222, 60))
ok("the likeness of a mixture adds up light: black and white in a chequer are light grey, not mid grey",
   colours.blend((0, 0, 0), (255, 255, 255)) == (188, 188, 188) and colours.blend((255, 255, 255), (0, 0, 0), 1) == (225, 225, 225)
   and colours.blend((10, 20, 30), (10, 20, 30)) == (10, 20, 30))
grey = colours._rgb(board.WEB_INK["Grey"])
ok("... so Grey is shown light, between black and white", grey[0] == grey[1] == grey[2] and 170 < grey[0] < 200, grey)
letters = {c: board.dark(c) for c in board.TAG_COLOURS}
ok("white lettering on the dark colours, black on the light ones",
   [c for c in board.TAG_COLOURS if letters[c]] == ["Red", "Black", "Blue", "Green", "Purple", "Teal", "Brown", "Maroon", "Navy", "Dark green"],
   [c for c in board.TAG_COLOURS if letters[c]])
ok("the lettering is found by a colour's drawing name too", board.dark("dark green") and not board.dark("light blue")
   and not board.dark("paper") and not board.dark("gold"))
six, mono, bwr, bwry = (board.INK_HAS[k] for k in ("six", "mono", "bwr", "bwry"))
ok("a six-ink screen draws a mixed colour in its two inks", board.inks_of("amber", six) == ["red", "yellow"]
   and board.inks_of("gold", six) == ["yellow", "red"] and board.inks_of("green", six) == ["green"])
ok("a black-and-white screen draws it from black and white", board.inks_of("amber", mono) == ["black", "paper"]
   and board.inks_of("purple", mono) == ["black"] and board.inks_of("cream", mono) == ["paper"]
   and board.inks_of("gold", mono) == ["paper", "black"] and board.inks_of("grey", mono) == ["black", "paper"])
ok("a screen with red but no yellow keeps the red", board.inks_of("amber", bwr) == ["red", "paper"]
   and board.inks_of("brown", bwr) == ["red", "black"] and board.inks_of("purple", bwry) == ["red", "black"])
ok("an older version reading the list finds a plain colour to fall back on",
   [board.new_type("x", "f", c, c, "x")["colour"] for c in ("Gold", "Amber", "Orange", "Pink", "Grey", "Cream", "Light blue", "White", "Green")]
   == ["Yellow", "Red", "Red", "Red", "Black", "Yellow", "Blue", "Outlined", "Green"])
ok("a type keeps a mixed background and outline", board.tag_colours(dict(fill="Gold", edge="Dark green")) == ("Gold", "Dark green")
   and board.tag_colours(dict(fill="Light blue")) == ("Light blue", "Light blue")
   and board.tag_colours(dict(fill="Magenta", edge="Gold")) == ("White", "Black"))

print("PART 2: a tag, pixel by pixel")


def second_at(x, y, share):
    return (x + y) % 2 == 1 if share == 2 else (x % 2 == 0 and y % 2 == 0)


def tag(fill, edge, label, style, height, sizes, kind="e1002", line=2, scale=1):
    """One tag drawn alone, with the letters it should hold: (picture, set of letter pixels, the box)."""
    screen = board.screen_of(dict(kind=kind))
    ink, has = board.inks_for("device", screen["inks"]), board.INK_HAS[screen["inks"]]
    img = Image.new("RGB", (200, 60), ink["paper"])
    d = ImageDraw.Draw(img)
    d.fontmode = "1"
    pen, marks = board.Pen(d, board.STYLES[style]), []
    board.draw_tag(d, pen, ink, has, marks, 21, 31, height, fill, edge, label, sizes, line)
    plain = Image.new("RGB", (200, 60), (255, 255, 255))
    d2 = ImageDraw.Draw(plain)
    d2.fontmode = "1"
    pen2 = board.Pen(d2, board.STYLES[style])
    text, size = pen2.fit(label, sizes, board.TAG_W - 8 - 2 * line)
    pen2.put(21 + board.TAG_W // 2, 31, text, size, (0, 0, 0), "m")
    px = plain.load()
    mask = {(x, y) for y in range(60) for x in range(200) if px[x, y] == (0, 0, 0)}
    if scale > 1:
        img = img.resize((200 * scale, 60 * scale), Image.NEAREST)
    board.lay_mixes(img, marks, scale, ink)
    top = 31 - height // 2
    return img, mask, (21, top, 21 + board.TAG_W - 1, top + height - 1), ink


def tag_wrong(name, style, height, sizes):
    """Check one solid tag in a mixed colour against its whole specification. Returns what is wrong, or ""."""
    a, b, share = mixes[name]
    img, mask, box, ink = tag(name.lower(), name.lower(), name, style, height, sizes)
    white = board.dark(name)
    letter = ink["paper"] if white else ink["black"]
    edging = ink["black"] if white else ink[max((a, b), key=colours.LIGHTNESS.get)]
    px = img.load()
    if not mask:
        return "no letters"
    for y in range(60):
        for x in range(200):
            inside = box[0] <= x <= box[2] and box[1] <= y <= box[3]
            if not inside:
                want = ink["paper"]
            elif (x, y) in mask:
                want = letter
            elif any((x + dx, y + dy) in mask for dx in (-1, 0, 1) for dy in (-1, 0, 1)):
                want = edging
            else:
                want = ink[b] if second_at(x, y, share) else ink[a]
            if px[x, y] != want:
                return "%s at %d,%d is %s, not %s" % (name, x, y, px[x, y], want)
    return ""


for style in ("terminus", "dejavu"):
    for tier in ("today", "week", "later"):
        wrong = [w for w in (tag_wrong(n, style, board.TIERS[tier]["tag_h"], board.STYLES[style][tier]["tag_sizes"]) for n in mixes) if w]
        ok("%s, %s size: all sixteen mixed tags are their two inks in the right pattern, with edged letters" % (style, tier),
           not wrong, wrong[:3])
img, mask, box, ink = tag("green", "green", "Court", "terminus", 22, (16, 14))
px = img.load()
ok("a plain tag has no edge round its letters",
   {px[x, y] for y in range(box[1], box[3] + 1) for x in range(box[0], box[2] + 1)} == {ink["green"], ink["paper"]}
   and all(px[x, y] == ink["paper"] for x, y in mask))
img, mask, box, ink = tag("paper", "purple", "Portal", "terminus", 22, (16, 14))
px = img.load()
ring = [(x, y) for y in range(box[1], box[3] + 1) for x in range(box[0], box[2] + 1)
        if x < box[0] + 2 or x > box[2] - 2 or y < box[1] + 2 or y > box[3] - 2]
ok("a mixed outline round a white tag: a two-pixel ring of the two inks in turn, black letters without an edge",
   all(px[x, y] == (ink["blue"] if (x + y) % 2 else ink["red"]) for x, y in ring)
   and {px[x, y] for y in range(box[1] + 2, box[3] - 1) for x in range(box[0] + 2, box[2] - 1)} == {ink["paper"], ink["black"]})
img, mask, box, ink = tag("amber", "navy", "Mixed", "terminus", 26, (18, 16), line=3)
px = img.load()
ok("a mixed background inside a different mixed outline: both patterns run on without a seam",
   all(px[x, box[1]] == (ink["black"] if (x + box[1]) % 2 else ink["blue"]) for x in range(box[0], box[2] + 1))
   and all(px[x, box[1] + 3] in ((ink["yellow"] if (x + box[1] + 3) % 2 else ink["red"]),) for x in range(box[0] + 3, box[0] + 20)))
img, mask, box, ink = tag("amber", "amber", "Amber", "terminus", 22, (16, 14), kind="e1004", scale=2)
px = img.load()
ok("on a screen enlarged twice the pattern is laid at the screen's own pixels, not doubled",
   all(px[x, y] == (ink["yellow"] if (x + y) % 2 else ink["red"]) for y in range(box[1] * 2, box[1] * 2 + 8)
       for x in range(box[0] * 2, box[0] * 2 + 40)))
img, mask, box, ink = tag("purple", "purple", "Purple", "terminus", 22, (16, 14), kind="e1001")
px = img.load()
ok("black and white screen: Purple is a solid black tag with white letters",
   {px[x, y] for y in range(60) for x in range(200)} == {ink["paper"], ink["black"]}
   and all(px[x, y] == ink["paper"] for x, y in mask) and px[box[0] + 3, box[1] + 3] == ink["black"] == px[box[0] + 4, box[1] + 3])
img, mask, box, ink = tag("amber", "amber", "Amber", "terminus", 22, (16, 14), kind="e1001")
px = img.load()
ok("black and white screen: Amber is black and white in a chequer, with black letters edged in white",
   all(px[x, y] == ink["black"] for x, y in mask) and px[box[0] + 2, box[1] + 2] != px[box[0] + 3, box[1] + 2]
   and {px[x, y] for y in range(60) for x in range(200)} == {ink["paper"], ink["black"]})

print("PART 3: whole pages")
store = board.Store(os.path.join(first, "deadlines.json"))
b = board.Board(store, EVERY_DAY, today=TODAY, status_path=os.path.join(first, "displays.json"))
types = {t["name"]: t for t in store.data["types"]}
ok("a new installation starts with the Experts family in gold and every other type as it was in 1.5",
   {(t["fill"], t["edge"]) for t in store.data["types"] if t["family"] == "Experts"} == {("Gold", "Gold")}
   and len([t for t in store.data["types"] if t["family"] == "Experts"]) == 5
   and (types["Court deadline"]["fill"], types["VD/Hire"]["edge"], types["Trial"]["fill"], types["Limitation"]["fill"],
        types["Court fee"]["fill"], types["Other"]["edge"]) == ("Green", "Blue", "Black", "Red", "Blue", "Black"))
ok("... and has nothing left to change", store.data["changes_done"][-1] == "1.6.0 Experts" and len(store.data["changes_done"]) == 4
   and not any("gold" in h["what"] for h in store.data["history"]))
ok("the tabs start as red, red, amber and gold", store.tabs() == dict(today="Red", tomorrow="Red", week="Amber", next="Gold")
   and store.week_tab() == "Amber" and b.view()["tabs"] == dict(today="red", tomorrow="red", week="amber", next="gold"))
rows = [(0, "Trial (1 day)", "Trial"), (2, "Serve medical report", "Medical"), (3, "Unless order", "Court deadline"),
        (5, "Joint statement", "Joint report"), (10, "Questions to the engineer", "Questions to experts"), (12, "Pay hearing fee", "Court fee"),
        (20, "Stage 2 pack", "Portal deadline")]
for n, (days, text, kind) in enumerate(rows, start=1):
    store.add("Test", TODAY + dt.timedelta(days=days), "1234%02d.001" % n, text, kind)


def chequers(img):
    """The mixtures in a picture: every 4 by 4 patch that is two inks half and half in a chequer, or
    one ink with the other on one pixel in four. Lettering never makes such a patch."""
    px, found = img.load(), set()
    w, h = img.size
    for y in range(0, h - 3):
        for x in range(0, w - 3):
            a, c = px[x, y], px[x + 1, y]
            if a == c:
                continue
            if all(px[x + i, y + j] == (a if (i + j) % 2 == 0 else c) for i in range(4) for j in range(4)):
                found.add((frozenset((a, c)), 2))
            elif x % 2 == 0 and y % 2 == 0 and all(px[x + i, y + j] == (a if i % 2 == 0 and j % 2 == 0 else c)
                                                   for i in range(4) for j in range(4)):
                found.add((c, a, 1))               # the main ink, the one on every fourth pixel
    return found


def wanted(names, ink):
    out = set()
    for n in names:
        a, c, share = mixes[n]
        out.add((frozenset((ink[a], ink[c])), 2) if share == 2 else (ink[a], ink[c], 1))
    return out


v = b.view()
page = board.draw_page(v, 1, "device")
ok("the page is drawn in the six pure inks only, with no stand-in colour left",
   {c for _, c in page.getcolors(1 << 20)} <= set(DEVICE.values()) and len(v["pages"]) == 1)
ok("the mixtures on it are the amber tab, the gold tags and tabs, and no other", chequers(page) == wanted(["Amber", "Gold"], DEVICE), chequers(page))
px = page.load()
y0 = board.HEADER_H + board.TIERS["today"]["row"]            # the second row: due this week
tab = [(x, y) for y in range(y0 + 1, y0 + board.TIERS["week"]["row"]) for x in range(board.TAB_W)]
ok("this week's tab is red and yellow in a chequer", all(px[x, y] == (YELLOW if (x + y) % 2 else RED) for x, y in tab)
   and px[board.TAB_W, y0 + 5] == PAPER)
ok("today's tab is still solid red", all(px[x, y] == RED for y in range(board.HEADER_H + 1, y0) for x in range(board.TAB_W)))
soft = board.draw_page(v, 1, "preview")
like = board.INKS["preview"]
shades = {c for _, c in soft.getcolors(1 << 20)}
ok("the likeness for a web page shows each mixture as one blended colour, not as a pattern",
   shades == set(like.values()) | {colours.blend(like["red"], like["yellow"], 2), colours.blend(like["yellow"], like["red"], 1)}
   and not chequers(soft), shades - set(like.values()))
ok("... and its blends are the colours the pages use", "#%02x%02x%02x" % colours.blend(like["red"], like["yellow"], 1) == board.WEB_INK["Orange"]
   and "#%02x%02x%02x" % colours.blend(like["red"], like["yellow"], 2) == board.WEB_INK["Amber"]
   and "#%02x%02x%02x" % colours.blend(like["yellow"], like["red"], 1) == board.WEB_INK["Gold"] and like["yellow"] == (240, 222, 60))
for kind in ("e1001", "trmnl", "e1003", "trmnl_x"):
    screen = dict(board.screen_of(dict(kind=kind)), title="x")
    img = board.draw_page(b.view("", False, screen), 1, "device", screen)
    ok("%s: black and white only, with the striped tab for this week as before" % kind,
       {c for _, c in img.getcolors(1 << 20)} == {PAPER, BLACK} and img.size == (screen["w"], screen["h"]))
screen = dict(board.screen_of(dict(kind="e1001")), title="x")
img = board.draw_page(b.view("", False, screen), 1, "device", screen)
px = img.load()
ok("... the stripes are two black rows in every four", [px[3, y] == BLACK for y in range(y0 + 2, y0 + 10)] == [True, True, False, False] * 2)
screen = dict(board.screen_of(dict(kind="epaper", inks="bwry")), title="x")
img = board.draw_page(b.view("", False, screen), 1, "device", screen)
ok("a black, white, red and yellow screen has the amber tab and gold tags too",
   chequers(img) == wanted(["Amber", "Gold"], DEVICE) and {c for _, c in img.getcolors(1 << 20)} <= {PAPER, BLACK, RED, YELLOW})
screen = dict(board.screen_of(dict(kind="epaper", inks="bwr")), title="x")
img = board.draw_page(b.view("", False, screen), 1, "device", screen)
px = img.load()
ok("a black, white and red screen keeps the striped tab, and draws gold as white with red pixels",
   [px[3, y] == BLACK for y in range(y0 + 2, y0 + 6)] == [True, True, False, False]
   and chequers(img) == {(PAPER, RED, 1)} and {c for _, c in img.getcolors(1 << 20)} <= {PAPER, BLACK, RED}, chequers(img))
screen = dict(board.screen_of(dict(kind="e1004")), title="x")
img = board.draw_page(b.view("", False, screen), 1, "device", screen)
ok("a 1600 by 1200 six-ink screen: the same mixtures at its own pixels", img.size == (1600, 1200)
   and chequers(img.crop((0, 0, 1600, 400))) == wanted(["Amber", "Gold"], DEVICE))
screen = dict(board.screen_of(dict(kind="epaper", w=1200, h=825, turn=90, inks="six")), title="x")
img = board.draw_page(b.view("", False, screen), 1, "device", screen)
ok("a screen fitted on its side: turned, and still in pure inks", img.size == (825, 1200)
   and {c for _, c in img.getcolors(1 << 20)} <= set(DEVICE.values()))
png = b.png(1, "device", "", False, False, board.screen_of(dict(kind="trmnl")), "none", bits=1)
one = Image.open(io.BytesIO(png))
ok("a TRMNL file is one bit deep and under its size limit", one.mode == "1" and one.size == (800, 480) and len(png) < 90000, (one.mode, len(png)))
colour_png = b.png(1, "device")
every = dict(v, types={n: ("amber", "grey", l) for n, (f, e, l) in v["types"].items()})
buf = io.BytesIO()
board.draw_page(every, 1, "device").save(buf, "PNG")
ok("the six-colour file stays small, even with every tag in two mixed colours", len(colour_png) < 30000 and len(buf.getvalue()) < 40000,
   (len(colour_png), len(buf.getvalue())))

print("PART 4: this week's tab as a setting")
version = b.view()["version"]
store.data["tabs"] = {"week": "Blue"}
ok("a plain colour can be chosen for the tab, and the displays redraw", store.week_tab() == "Blue" and b.view()["version"] != version)
px = board.draw_page(b.view(), 1, "device").load()
ok("... the tab is then solid blue", all(px[x, y] == DEVICE["blue"] for x, y in tab))
store.data["tabs"] = {"week": "Grey"}
px = board.draw_page(b.view(), 1, "device").load()
ok("... or any mixed colour", all(px[x, y] == (PAPER if (x + y) % 2 else BLACK) for x, y in tab))
screen = dict(board.screen_of(dict(kind="e1001")), title="x")
px = board.draw_page(b.view("", False, screen), 1, "device", screen).load()
ok("a black-and-white screen can draw a grey tab, so it does", all(px[x, y] == (PAPER if (x + y) % 2 else BLACK) for x, y in tab))
for bad in ("White", "Magenta", "", None, 7):
    store.data["tabs"] = {"week": bad}
    if store.week_tab() != "Amber":
        break
store.data["tabs"] = "Blue"                           # not even the right kind of thing
ok("white, or a colour that does not exist, falls back to Amber", store.week_tab() == "Amber" and bad == 7, bad)
store.data.pop("tabs", None)
card = board.card_markdown(b.view())
ok("the Home Assistant card marks this week with an orange square, the nearest to amber, and gold tags with a yellow one",
   "| \U0001F7E7 | " in card and "\U0001F7E8 Medical" in card and "| \U0001F7E5 | " in card, card[:600])
ok("the card has a square for every colour, and the TV page a likeness", {board.ink_of(c) for c in board.TAG_COLOURS} <= set(board.SQUARE)
   and set(board.WEB_INK) == set(board.TAG_COLOURS))
tv = board.tv_data(b, "")
gold = [r for r in tv["rows"] if r["label"] == "Medical"][0]
ok("the TV page is told the tab colours and each tag's lettering",
   tv["tabs"] == dict(today="red", tomorrow="red", week="amber", next="gold") and gold["fill"] == "gold"
   and gold["white"] is False and [r for r in tv["rows"] if r["label"] == "Trial"][0]["white"] is True)

print("PART 5: an update from 1.5")
MAKE_15 = '''
import board, datetime as dt, json, os
s = board.Store(os.path.join(os.environ["BOARD_DATA"], "deadlines.json"))
day = dt.date(2026, 12, 4)
for days, ref, text, kind in [(0, "123401.001", "Trial (1 day)", "Trial"), (2, "123402.001", "Serve medical report", "Medical"),
                              (9, "123403.001", "Joint statement", "Joint report"), (12, "123404.001", "Stage 2 pack", "Portal deadline")]:
    s.add("Test", day + dt.timedelta(days=days), ref, text, kind)
t = {x["name"]: x for x in s.data["types"]}
t["Expert report"].update(board.new_type("Expert report", "Experts", "Yellow", "Red", "Expert report"))     # restyled: red outline
t["Questions to experts"].update(board.new_type("Questions to experts", "Experts", "Blue", "Blue", "Expert Qs"))  # restyled: blue
t["Joint report"].update(board.new_type("Joint report", "Reports", "Yellow", "Yellow", "Joint report"))       # moved out of the family
s.data["types"].append(board.new_type("Engineer's report", "Experts", "Yellow", "Yellow", "Engineer"))        # the firm's own
s.data["types"].append(board.new_type("Costs budget", "Other", "Yellow", "Black", "Budget"))
s.data["dashboards"] = [dict(key="experts", name="Experts", types=["Medical", "Expert report"])]
s.save()
print(board.VERSION)
'''
d15 = os.path.join(WORK, "from15")
os.makedirs(d15)
made = run_app(V15, MAKE_15, d15).strip()
path = os.path.join(d15, "deadlines.json")
raw15 = open(path, "rb").read()
before = json.loads(raw15)
ok("a list made by 1.5: the Experts family in yellow, no tab setting", made == "1.5.0" and before["app"] == "1.5.0"
   and "week_tab" not in before and [t["fill"] for t in before["types"] if t["name"] == "Medical"] == ["Yellow"])
s2 = board.Store(path)
after = {t["name"]: t for t in s2.data["types"]}
was = {t["name"]: t for t in before["types"]}
ok("the copy of the list as 1.5 left it is kept", open(path + ".before-" + kit.VERSION, "rb").read() == raw15)
ok("yellow Experts types are now gold: the standard ones and the firm's own",
   [(after[n]["fill"], after[n]["edge"]) for n in ("Medical", "Responses from experts", "Engineer's report")] == [("Gold", "Gold")] * 3)
ok("an Experts type with a yellow background and another outline keeps the outline",
   (after["Expert report"]["fill"], after["Expert report"]["edge"]) == ("Gold", "Red"))
ok("an Experts type the firm had made blue stays blue", (after["Questions to experts"]["fill"], after["Questions to experts"]["edge"]) == ("Blue", "Blue"))
ok("a yellow type outside the Experts family stays yellow",
   (after["Joint report"]["fill"], after["Costs budget"]["fill"], after["Costs budget"]["edge"]) == ("Yellow", "Yellow", "Black"))
changed = {"Medical", "Responses from experts", "Engineer's report", "Expert report"}
ok("no other type changes in any way, and the order of the types is the same",
   [t["name"] for t in s2.data["types"]] == [t["name"] for t in before["types"]]
   and all(after[n] == was[n] for n in was if n not in changed)
   and all({k: v for k, v in after[n].items() if k not in ("fill", "edge", "colour")}
           == {k: v for k, v in was[n].items() if k not in ("fill", "edge", "colour")} for n in changed))
notes = [h["what"] for h in s2.data["history"] if "gold" in h["what"]]
ok("the History page records the change once, naming the types",
   len(notes) == 1 and notes[0].startswith("In the family Experts, gold replaces yellow on the tags of Medical, Expert report, ")
   and "Engineer's report" in notes[0] and "Joint report" not in notes[0], notes)
ok("deadlines, dashboards and everything else are untouched",
   s2.data["items"] == before["items"] and s2.data["dashboards"] == before["dashboards"] and s2.data["app"] == kit.VERSION
   and s2.data["changes_done"] == before["changes_done"] + ["1.6.0 Experts"])
img = board.draw_page(board.Board(s2, EVERY_DAY, today=TODAY).view(), 1, "device")
ok("the updated list draws in pure inks, with the gold tags and tabs and the amber tab",
   {c for _, c in img.getcolors(1 << 20)} <= set(DEVICE.values()) and chequers(img) == wanted(["Gold", "Amber"], DEVICE), chequers(img))
for name in ("Medical", "Responses from experts"):
    after[name].update(board.new_type(name, "Experts", "Yellow", "Yellow", after[name]["label"]))
s2.save()
s3 = board.Store(path)
ok("a type put back to yellow afterwards stays yellow: the change is made once only",
   [t["fill"] for t in s3.data["types"] if t["name"] in ("Medical", "Responses from experts")] == ["Yellow", "Yellow"]
   and len([h for h in s3.data["history"] if "gold" in h["what"]]) == 1)
s4dir = os.path.join(WORK, "restore")
os.makedirs(s4dir)
s4 = board.Store(os.path.join(s4dir, "deadlines.json"))
ok("restoring a backup made by 1.5 makes the same change", s4.restore(raw15, "Tester", "old.json") == ""
   and [t["fill"] for t in s4.data["types"] if t["name"] == "Medical"] == ["Gold"]
   and [t["fill"] for t in s4.data["types"] if t["name"] == "Costs budget"] == ["Yellow"])

print("PART 6: the colour chart")
chart_at = dt.datetime(2026, 12, 4, 21, 45)
six_screen = dict(board.screen_of(), title="x")
chart = board.draw_chart(dict(chart=True, until=chart_at, style="terminus", tag_outline=2), "device", six_screen)
ok("the chart for the six-ink display is 800 by 480 in pure inks", chart.size == (800, 480) and {c for _, c in chart.getcolors(1 << 20)} == set(DEVICE.values()))
ok("it shows every one of the sixteen mixtures, and nothing else mixed", chequers(chart) == wanted(list(mixes), DEVICE),
   chequers(chart) ^ wanted(list(mixes), DEVICE))
for kind, settings in (("e1001", dict(kind="e1001")), ("e1004", dict(kind="e1004")), ("trmnl_x", dict(kind="trmnl_x")),
                       ("smallest", dict(kind="epaper", w=600, h=240, inks="six")), ("tall", dict(kind="epaper", w=600, h=1000, inks="six")),
                       ("on its side", dict(kind="epaper", w=1200, h=825, turn=90, inks="bwry"))):
    for style in ("terminus", "dejavu"):
        sc = dict(board.screen_of(settings), title="x")
        img = board.draw_chart(dict(chart=True, until=chart_at, style=style, tag_outline=2), "device", sc)
        size = (sc["h"], sc["w"]) if sc["turn"] in (90, 270) else (sc["w"], sc["h"])
        good = img.size == size and {c for _, c in img.getcolors(1 << 20)} <= set(board.inks_for("device", sc["inks"]).values())
        if not good:
            break
    ok("a chart is drawn for the screen %s, in its own inks and size" % kind, good, (kind, style, img.size))
name = board.MAIN_DISPLAY
list_view = b.view("", False, b.screen(name))
ok("no chart to begin with", b.chart_until(name) is None and b.screen(name)["chart"] is None and not list_view.get("chart"))
until = b.show_chart(name)
left = (until - dt.datetime.now()).total_seconds()
ok("the chart is set for 30 minutes", board.CHART_MINUTES == 30 and 1790 < left <= 1800 and b.chart_until(name) == until)
chart_view = b.view("", False, b.screen(name))
ok("the display's view is then the chart: one page, and a version of its own",
   chart_view.get("chart") is True and len(chart_view["pages"]) == 1 and chart_view["version"] not in (list_view["version"], 0)
   and chart_view["until"] == until)
ok("the picture sent to the display is the chart",
   Image.open(io.BytesIO(b.png(1, "device", "", False, False, b.screen(name)))).tobytes()
   == board.draw_chart(dict(chart=True, until=until, style="terminus", tag_outline=2), "device", b.screen(name)).tobytes())
ok("a page number beyond the chart's one page still gives the chart",
   b.png(3, "device", "", False, False, b.screen(name)) == b.png(1, "device", "", False, False, b.screen(name)))
ok("other screens and the pages keep the list", not b.view().get("chart") and not b.view("", False, b.screen("another")).get("chart"))
ok("a display showing the chart is asked back when the chart ends",
   b.chart_wait(b.screen(name), 3600) in range(int(left) + 20, int(left) + 32) and b.chart_wait(b.screen(name), 600) == 600
   and b.chart_wait(b.screen(name), 0) == 0 and b.chart_wait(b.screen("another"), 3600) == 3600)
b.charts[name] = dt.datetime.now() + dt.timedelta(seconds=20)
ok("... and never sooner than a minute", b.chart_wait(b.screen(name), 3600) == 60)
again = b.show_chart(name)
ok("showing it again starts the 30 minutes afresh, with a new version so the display redraws",
   again >= until and (again == until or b.view("", False, b.screen(name))["version"] != chart_view["version"]))
b.charts[name] = dt.datetime.now() - dt.timedelta(seconds=1)
back = b.view("", False, b.screen(name))
ok("when the time is up the list is back, with the version it had", b.chart_until(name) is None and not back.get("chart")
   and back["version"] == list_view["version"] and name not in b.charts)
b.show_chart(name)
b.show_chart(name, False)
ok("the chart can be taken off early", b.chart_until(name) is None)
b.show_chart(name)
fresh = board.Board(board.Store(os.path.join(first, "deadlines.json")), EVERY_DAY, today=TODAY, status_path=os.path.join(first, "displays.json"))
ok("the chart is not kept through a restart of the app: the list is back", fresh.chart_until(name) is None and "charts" not in fresh.store.data)
b.show_chart(name, False)
b.displays["spare"] = b.new_display()
b.show_chart("spare")
b.forget_display("spare")
ok("forgetting a display forgets its chart", "spare" not in b.charts and "spare" not in b.displays)
store.data.setdefault("screens", {})["wall"] = dict(kind="web", items=["list:"])
ok("a web screen is not offered the chart", "wall" not in b.e_paper() and name in b.e_paper() and b.screen("wall")["chart"] is None)
b.show_chart("wall")
ok("... and would not show it", b.screen("wall")["chart"] is None)
b.show_chart("wall", False)
store.data["screens"].pop("wall")

print("PART 7: Excel")
from openpyxl import load_workbook          # noqa: E402
types["Court fee"].update(board.new_type("Court fee", "Fees", "Navy", "Light blue", "Fees"))
name_x, blob = board.export_workbook(b, "Test")
open(os.path.join(WORK, "export.xlsx"), "wb").write(blob)
wb = load_workbook(io.BytesIO(blob))
ts = wb["Types"]
lists = [dv.formula1 for dv in ts.data_validations.dataValidation if dv.type == "list"]
ok("the Types sheet offers all 22 colours for the background and the outline",
   lists.count('"%s"' % ",".join(board.TAG_COLOURS)) == 2 and len(",".join(board.TAG_COLOURS)) < 250, lists)
rows_x = {r[0]: r for r in ts.iter_rows(min_row=2, max_col=5, values_only=True) if r[0]}
ok("the sheet lists the types with their mixed colours", rows_x["Medical"][2:4] == ("Gold", "Gold") and rows_x["Court fee"][2:4] == ("Navy", "Light blue"))
fills = {}
for rng in ts.conditional_formatting:
    for rule in rng.rules:
        m = re.search(r'="([^"]+)"', rule.formula[0])
        if m and rule.dxf and rule.dxf.fill and rule.dxf.fill.bgColor is not None:
            fills[m.group(1)] = (rule.dxf.fill.bgColor.rgb, rule.dxf.font.color.rgb)
ok("each colour but White is shown in its likeness, with lettering that can be read",
   set(fills) == set(board.TAG_COLOURS) - {"White"} and fills["Gold"][0].endswith(board.WEB_INK["Gold"][1:].upper())
   and fills["Gold"][1].endswith("1C1C1C") and fills["Navy"][1].endswith("FFFFFF") and fills["Olive"][1].endswith("1C1C1C"), fills)
ws = wb["Types"]
nxt = max(r for r in range(2, 80) if ws.cell(row=r, column=1).value) + 1
for col, value in enumerate(("Costs hearing", "Costs", "light GREEN", "dark green", "Costs"), start=1):
    ws.cell(row=nxt, column=col, value=value)
for col, value in enumerate(("Odd colours", "Costs", "Magenta", "Gold", "Odd"), start=1):
    ws.cell(row=nxt + 1, column=col, value=value)
buf = io.BytesIO()
wb.save(buf)
worked, msg = board.import_workbook(b, "Test", buf.getvalue(), "edited.xlsx")
new = {t["name"]: t for t in store.data["types"]}
ok("a type typed into the workbook with mixed colours is imported, however the colour is capitalised",
   worked and (new["Costs hearing"]["fill"], new["Costs hearing"]["edge"]) == ("Light green", "Dark green"), msg)
ok("a colour that does not exist gives the plain white tag", (new["Odd colours"]["fill"], new["Odd colours"]["edge"]) == ("White", "Black"))
store.data["types"] = [t for t in store.data["types"] if t["name"] not in ("Costs hearing", "Odd colours")]
types["Court fee"].update(board.new_type("Court fee", "Fees", "Blue", "Blue", "Fees"))
store.save()

print("PART 8: the app running")
live = os.path.join(WORK, "live")
os.makedirs(live)
shutil.copyfile(os.path.join(first, "deadlines.json"), os.path.join(live, "deadlines.json"))
json.dump(dict(office_days=["mon", "tue", "wed", "thu", "fri", "sat", "sun"], office_start="00:00", office_end="23:59",
               battery_minutes=60, plugged_minutes=10, this_week_days=5, next_week_days=7, hearing_fee_days=28,
               low_battery_volts=3.5, editors=["tester"], keep_display_awake=False), open(os.path.join(live, "options.json"), "w"))
DISPLAY, PAGE = 18580, 18599
env = dict(os.environ, BOARD_DATA=live, BOARD_DISPLAY_PORT=str(DISPLAY), BOARD_PAGE_PORT=str(PAGE), BOARD_ALLOW_ANY="1",
           BOARD_TODAY="2026-12-04")
env.pop("SUPERVISOR_TOKEN", None)
log = open(os.path.join(WORK, "app.log"), "w")
app = subprocess.Popen([sys.executable, "-u", os.path.join(APP, "board.py")], env=env, stdout=log, stderr=log)


def get(port, path, headers=None):
    req = urllib.request.Request("http://127.0.0.1:%d%s" % (port, path), headers=headers or {})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.status, r.read()


def who(user):
    return {"X-Remote-User-Name": user, "Host": "homeassistant.local:8123"}


def page(path, user="tester"):
    return get(PAGE, path, who(user))[1].decode()


def post(path, user="tester", **fields):
    req = urllib.request.Request("http://127.0.0.1:%d%s" % (PAGE, path), method="POST",
                                 data=urllib.parse.urlencode(fields).encode(),
                                 headers=dict(who(user), **{"Content-Type": "application/x-www-form-urlencoded"}))
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return urllib.parse.unquote(r.geturl())
    except urllib.error.HTTPError as exc:
        return "error %d" % exc.code


def picture(path, port=DISPLAY):
    return Image.open(io.BytesIO(get(port, path)[1])).convert("RGB")


def check(name="deadline-display", extra=""):
    """What a display is told: (version, seconds to sleep, pages, page to show)."""
    return [int(n) for n in get(DISPLAY, "/check?id=%s&battery=4.05&fw=13&wake=2&had=1&page=1%s" % (name, extra))[1].split()]


def saved():
    return json.load(open(os.path.join(live, "deadlines.json")))


for _ in range(80):
    try:
        get(DISPLAY, "/")
        break
    except Exception:
        time.sleep(0.2)
try:
    types_page = page("/types")
    ok("the Types page offers the six inks and then the mixed colours, for each type and for a new one",
       types_page.count('<optgroup label="Mixed from two inks">') >= 2 * len(saved()["types"]) + 2
       and "<option selected>Gold</option>" in types_page and "<option>Dark green</option>" in types_page)
    ok("it shows a gold tag as its blend with black lettering",
       'style="background:%s;color:#1c1c1c;border-color:%s">Medical</span>' % (board.WEB_INK["Gold"], board.WEB_INK["Gold"]) in types_page)
    ok("it has the cards for the tabs and for the colour chart, and explains the mixed colours",
       "Tabs for deadlines due soon" in types_page and "See the colours on a display" in types_page
       and "two of the inks side by side, pixel by pixel" in types_page and "updating the app never removes or resets them" in types_page)
    picks = {band: re.search(r'<select name="tab_%s">(.*?)</select>' % band, types_page, re.S).group(1)
             for band in ("today", "tomorrow", "week", "next")}
    ok("the tab card offers every colour but White for each of the four tabs, with red, red, amber and gold chosen",
       all(p.count("<option") == 21 and "White" not in p for p in picks.values())
       and [re.search(r"<option selected>(.*?)</option>", picks[band]).group(1) for band in ("today", "tomorrow", "week", "next")]
       == ["Red", "Red", "Amber", "Gold"], picks["week"][:200])
    n_fee = [t["name"] for t in saved()["types"]].index("Court fee")
    where = post("/types", n=n_fee, rename="Court fee", family="Fees", fill="Teal", edge="Light blue", label="Fees")
    fee = [t for t in saved()["types"] if t["name"] == "Court fee"][0]
    ok("a type can be given a mixed background and outline", "msg=Type saved" in where
       and (fee["fill"], fee["edge"], fee["colour"]) == ("Teal", "Light blue", "Blue"), (where, fee))
    ok("the History page records it", "Changed type Court fee (family Fees, Teal background, Light blue outline, label Fees)" in page("/history"))
    where = post("/types", name="Costs hearing", family="Costs", fill="Maroon", edge="", label="Costs")
    new_t = [t for t in saved()["types"] if t["name"] == "Costs hearing"][0]
    ok("a new type can start with a mixed colour", "msg=Type added" in where and (new_t["fill"], new_t["edge"]) == ("Maroon", "Black"), new_t)
    where = post("/types", n=n_fee, rename="Court fee", family="Fees", fill="Magenta", edge="Gold", label="Fees")
    fee = [t for t in saved()["types"] if t["name"] == "Court fee"][0]
    ok("a colour that does not exist changes nothing of that half", (fee["fill"], fee["edge"]) == ("Teal", "Gold"), fee)
    panel = picture("/panel.png?id=deadline-display")
    ok("the display's picture is in pure inks and carries the new mixtures",
       {c for _, c in panel.getcolors(1 << 20)} <= set(DEVICE.values())
       and wanted(["Amber", "Gold", "Teal"], DEVICE) <= chequers(panel), chequers(panel))
    home = page("/")
    ok("the Deadlines page marks this week in the amber likeness and shows its version",
       'style="background:%s"' % board.WEB_INK["Amber"] in home and kit.FOOT in home, re.findall(r'class="tab"[^>]*>', home)[:4])
    tv_html = get(DISPLAY, "/tv")[1].decode()
    inks_js = json.loads(re.search(r"var INK = (\{.*?\});", tv_html).group(1))
    ok("the TV page knows every colour's likeness, by its drawing name",
       "__" not in tv_html and inks_js["gold"] == board.WEB_INK["Gold"] and inks_js["light blue"] == board.WEB_INK["Light blue"]
       and inks_js["paper"] == "#fff" and len(inks_js) == 22 and "INK[data.tabs[r.tier]]" in tv_html)
    tv = json.loads(get(DISPLAY, "/tv?data=1")[1])
    ok("... and is sent the tab colours and each tag's lettering", tv["tabs"]["week"] == "amber" and tv["app"] == kit.VERSION
       and {r["label"]: (r["fill"], r["edge"], r["white"]) for r in tv["rows"]}["Fees"] == ("teal", "gold", True))

    # ---- this week's tab
    v_before = check()[0]
    where = post("/types", tab_today="Red", tab_tomorrow="Red", tab_week="Lime", tab_next="Gold")
    ok("the tab's colour can be changed on the Types page", "msg=Tab colours saved" in where and saved()["tabs"] == {"week": "Lime"}
       and "Changed the tab for deadlines due this week to Lime" in page("/history"))
    v_after = check()[0]
    panel = picture("/panel.png?id=deadline-display")
    px = panel.load()
    ok("the display is told its picture has changed, and the tab is then green and yellow in a chequer",
       v_after != v_before and all(px[x, y] == (YELLOW if (x + y) % 2 else DEVICE["green"]) for x, y in tab))
    ok("the TV page and the Deadlines page follow", json.loads(get(DISPLAY, "/tv?data=1")[1])["tabs"]["week"] == "lime"
       and 'style="background:%s"' % board.WEB_INK["Lime"] in page("/"))
    ok("white, or a colour that does not exist, is refused",
       "err=Choose one of the colours" in post("/types", tab_week="White") and "err=Choose one of the colours" in post("/types", tab_week="Magenta")
       and saved()["tabs"] == {"week": "Lime"})
    post("/types", week_tab="Orange")
    ok("the form of versions 1.6 and 1.7, sent from a page left open, still sets this week's tab",
       saved()["tabs"] == {"week": "Orange"} and check()[0] != v_after)
    where = post("/types", standard="1")
    ok("... and one button puts the tabs back to their starting colours", "msg=The tabs are back to their starting colours" in where
       and saved()["tabs"] == {} and "Changed the tab for deadlines due this week to Amber" in page("/history"), where)

    # ---- the colour chart on a display
    list_check = check()
    list_panel = get(DISPLAY, "/panel.png?id=deadline-display")[1]
    get(DISPLAY, "/check?id=second&battery=4.0&fw=13&wake=1&had=1&page=1")
    second_panel = get(DISPLAY, "/panel.png?id=second")[1]
    card = re.search(r"<h2>See the colours on a display</h2>.*?</form>", page("/types"), re.S).group(0)
    ok("with two displays the chart card asks which one", '<select name="display">' in card and ">deadline-display</option>" in card
       and ">second</option>" in card and 'name="chart" value="on"' in card)
    where = post("/types", chart="on", display="deadline-display")
    ok("the chart can be put on a display", "msg=The colour chart is set until" in where and "green button" in where, where)
    told = check()
    ok("the display is told of a new picture with one page, and to come back within 30 minutes",
       told[0] not in (list_check[0], 0) and told[2:] == [1, 1] and 60 <= told[1] <= 1830 and list_check[1] > 1830, (told, list_check))
    chart_panel = picture("/panel.png?id=deadline-display")
    ok("its picture is the chart: every mixture, in pure inks", chequers(chart_panel) == wanted(list(mixes), DEVICE)
       and {c for _, c in chart_panel.getcolors(1 << 20)} == set(DEVICE.values()))
    ok("the white buttons cannot turn it to another page", check(extra="&turn=1")[2:] == [1, 1])
    ok("the other display keeps its list", get(DISPLAY, "/panel.png?id=second")[1] == second_panel
       and check("second")[1] > 1830)
    preview = Image.open(io.BytesIO(get(PAGE, "/preview.png?id=deadline-display", who("tester"))[1])).convert("RGB")
    like = board.INKS["preview"]
    blends = {colours.blend(like[a], like[c], share) for a, c, share in mixes.values()}
    ok("the Screens page preview shows the chart too, each mixture as its blend",
       {c for _, c in preview.getcolors(1 << 20)} == set(like.values()) | blends and not chequers(preview))
    types_now, home, screens = page("/types"), page("/"), page("/displays")
    ok("the Types, Deadlines and Screens pages all say the chart is on, and until when",
       'is set to show the colour chart until' in types_now and 'name="chart" value="off"' in types_now
       and "is set to show the colour chart in place of its list until" in home and "is set to show the colour chart in place of its list until" in screens)
    ok("the History page records it", re.search(r"Put the colour chart on the display deadline-display until \d\d:\d\d", page("/history")) is not None)
    ok("the app's own pages and the TV page still show the list",
       len(json.loads(get(DISPLAY, "/tv?data=1")[1])["rows"]) == 7 and "Serve medical report" in home)
    where = post("/types", chart="off", display="deadline-display")
    ok("the chart can be taken off, and the display then gets its list back, exactly as it was",
       "msg=The colour chart is off" in where and check()[0] == list_check[0]
       and get(DISPLAY, "/panel.png?id=deadline-display")[1] == list_panel
       and "is set to show the colour chart" not in page("/types"))
    ok("a display that is not known is refused", "err=That display was not found" in post("/types", chart="on", display="nobody"))
    post("/screen-add", name="wall", kind="web")
    ok("a web screen is refused, and is not offered", "err=That display was not found" in post("/types", chart="on", display="wall")
       and ">wall</option>" not in re.search(r"<h2>See the colours on a display</h2>.*?</form>", page("/types"), re.S).group(0))
    trainee = page("/types", "trainee")
    ok("a view-only user sees the colours but none of the cards",
       "See the colours on a display" not in trainee and "Tabs for deadlines due soon" not in trainee and ">Gold<" in trainee)
    ok("... and cannot put the chart on a display or change the tab",
       "err=Your account can view" in post("/types", "trainee", chart="on", display="deadline-display")
       and "err=Your account can view" in post("/types", "trainee", tab_week="Blue")
       and check()[0] == list_check[0] and saved()["tabs"] == {})

    # ---- a TRMNL device
    og = {"ID": "AA:BB:CC:DD:EE:FF", "FW-Version": "1.8.16", "Model": "og"}
    get(DISPLAY, "/api/setup", og)
    ask = dict(og, **{"Battery-Voltage": "4.02"})
    told = json.loads(get(DISPLAY, "/api/display", ask)[1])
    list_file = get(DISPLAY, urllib.parse.urlparse(told["image_url"]).path)[1]
    time.sleep(1.1)                          # its file names are told apart by the second
    post("/types", chart="on", display="trmnl-ddeeff")
    told2 = json.loads(get(DISPLAY, "/api/display", ask)[1])
    chart_raw = get(DISPLAY, urllib.parse.urlparse(told2["image_url"]).path)[1]
    chart_file = Image.open(io.BytesIO(chart_raw))
    ok("a TRMNL device is given the chart as a new one-bit file, and asked back within 30 minutes",
       told2["filename"] != told["filename"] and 60 <= told2["refresh_rate"] <= 1830 and chart_file.mode == "1"
       and chart_file.size == (800, 480) and len(chart_raw) < 90000
       and chequers(chart_file.convert("RGB")) >= {(frozenset((PAPER, BLACK)), 2)}, told2)
    time.sleep(1.1)
    post("/types", chart="off", display="trmnl-ddeeff")
    told3 = json.loads(get(DISPLAY, "/api/display", ask)[1])
    ok("... and its list again afterwards", told3["filename"] not in (told2["filename"],)
       and get(DISPLAY, urllib.parse.urlparse(told3["image_url"]).path)[1] == list_file)

    # ---- Excel and the rest
    status, blob = get(PAGE, "/export.xlsx", who("tester"))
    wb = load_workbook(io.BytesIO(blob))
    ok("the workbook downloads with the mixed colours in it",
       status == 200 and {r[0]: r[2:4] for r in wb["Types"].iter_rows(min_row=2, max_col=4, values_only=True) if r[0]}["Court fee"] == ("Teal", "Gold"))
    changes = page("/changes")
    ok("the list of changes describes 1.6.0", "<h2>1.6.0" in changes and "Mixed colours" in changes and "The Experts family is gold" in changes
       and "tab is orange" in changes and "Colour chart" in changes)
    for p in ("/", "/completed", "/history", "/excel", "/types", "/displays", "/pages", "/dashboards", "/changes"):
        status, _ = get(PAGE, p, who("tester"))
        if status != 200:
            break
    ok("every page opens", status == 200, p)
finally:
    app.terminate()
    app.wait()
text = open(os.path.join(WORK, "app.log")).read()
ok("the app's log names the version and has no errors", kit.STARTING in text and "Traceback" not in text, text[-800:])
ok("... and says when a display was showing the chart", "showing the colour chart" in text)

print("\n%d passed, %d failed%s" % (len(PASS), len(FAIL), (": " + "; ".join(FAIL)) if FAIL else ""))
sys.exit(1 if FAIL else 0)
