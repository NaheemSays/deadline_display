#!/usr/bin/env python3
"""Deadline board, a Home Assistant app.

Keeps a deadline list, lets signed-in Home Assistant users edit it on a page in
the sidebar, and draws it for e-paper screens of any size (no smoothing: every
pixel is one of the screen's inks) and for TVs and monitors.

Two web servers run side by side:
  port 8099  the Deadlines pages, reached only through Home Assistant
  port 8080  read-only addresses for screens: /check and /panel.png for an
             e-paper display, /api/... for a TRMNL device, /tv for a list,
             /show/NAME for a rotating web screen, /page/NAME for a custom page
"""
import datetime as dt
import html
import io
import json
import logging
import os
import re
import secrets
import shutil
import threading
import time
import urllib.error
import urllib.request
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlparse

from PIL import Image, ImageChops, ImageDraw, ImageFont

from colours import LIGHTNESS, MIX_INKS, MIX_SHARE, MIXES, PLAIN_COLOURS, TAG_COLOURS, WEB_INK, blend, dark

HERE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.environ.get("BOARD_DATA", "/data")
DISPLAY_PORT = int(os.environ.get("BOARD_DISPLAY_PORT", "8080"))
PAGE_PORT = int(os.environ.get("BOARD_PAGE_PORT", "8099"))
ANY_CLIENT = os.environ.get("BOARD_ALLOW_ANY") == "1"   # testing only
INGRESS_GATEWAY = "172.30.32.2"
FONT_DIR = os.path.join(HERE, "fonts")
HA_URL = os.environ.get("BOARD_HA_URL", "http://supervisor/core/api")
LOG = logging.getLogger("board")


def container_env(name):
    """A value Home Assistant hands to the app (its access token, the time zone)."""
    value = os.environ.get(name)
    if value:
        return value
    try:
        with open("/run/s6/container_environment/" + name, encoding="utf-8") as f:
            return f.read().strip() or None
    except OSError:
        return None

# ----------------------------------------------------------------- the screen
W, H = 800, 480
INKS = {
    "device": dict(paper=(255, 255, 255), black=(0, 0, 0), red=(255, 0, 0),
                   blue=(0, 0, 255), green=(0, 255, 0), yellow=(255, 255, 0)),
    "preview": dict(paper=(237, 237, 232), black=(28, 28, 28), red=(180, 40, 30),
                    blue=(31, 78, 158), green=(42, 115, 65), yellow=(240, 222, 60)),
}
HEADER_H, FOOT_H = 38, 24
TAB_W = 12
MARGIN = 24
RIGHT = W - 12
TAG_W = 128
TAG_X = RIGHT - TAG_W
TEXT_X = 258
REF_X = 136
# The three sizes of row.
TIERS = {
    "today": dict(row=46, tag_h=32),
    "week": dict(row=36, tag_h=26),
    "later": dict(row=30, tag_h=22),
}
# The bands a deadline can be in, soonest first:
#   today     today, and anything overdue
#   tomorrow  the next working day (next_working_day), and any day between today and it: on a Friday
#             that is the weekend and the Monday
#   week      the days counted as this week, which follow the next working day
#   next      the days counted as next week, which follow those
#   later     anything further off
# SIZE_OF: the size of row each band is drawn in. Every band but "later" has a tab at the left of its
# rows, in a colour chosen on the Types page (Store.tabs); TAB_DEFAULTS is what each starts as.
SIZE_OF = {"today": "today", "tomorrow": "today", "week": "week", "next": "later", "later": "later"}
BANDS = ("today", "tomorrow", "week", "next")
TAB_DEFAULTS = {"today": "Red", "tomorrow": "Red", "week": "Amber", "next": "Gold"}
BAND_NAMES = {"today": "Today", "tomorrow": "Next working day", "week": "This week", "next": "Next week",
              "later": "Later"}
BAND_DUE = {"today": "today", "tomorrow": "on the next working day", "week": "this week", "next": "next week"}
WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
# How the picture is lettered. Every size is in pixels. The picture has no smoothing, so a font is
# only as good as its plain two-tone shapes at exactly these sizes.
#   head, head_small: the top bar.  title: the dashboard name there, largest first.
#   big, note: messages when there is nothing to list.  was: the "was 01.12" note.
#   foot: the page line at the bottom, largest first.
#   today, week, later: for each row size, the sizes tried for the wording and for the tag's label.
#   stack: the day and the date, one above the other, on a row due on the next working day.
#   caps: centre the capital letters on the row (False: the font's own middle line, as before 1.5).
#   basic: set the text out with Pillow's basic layout, which every system has (None: Pillow's choice).
STYLES = {
    "dejavu": dict(
        name="DejaVu Sans Condensed Bold", file="DejaVuSansCondensed-Bold.ttf", caps=False, basic=False,
        head=23, head_small=17, title=(19, 18, 17, 16, 15), big=23, note=18, was=15, foot=(15,), stack=18,
        today=dict(sizes=(23, 22, 21, 20, 19, 18), tag_sizes=(18, 17, 16, 15)),
        week=dict(sizes=(18,), tag_sizes=(16, 15)),
        later=dict(sizes=(16,), tag_sizes=(15, 14)),
    ),
    # Terminus is a pixel font: each size below is one of its hand-drawn sizes, used as drawn.
    "terminus": dict(
        name="Terminus Bold", file="TerminusTTF-Bold-4.49.3.ttf", caps=True, basic=True,
        head=28, head_small=20, title=(24, 22, 20, 16), big=28, note=22, was=16, foot=(16, 14), stack=20,
        today=dict(sizes=(28, 24, 22, 20), tag_sizes=(22, 20, 16)),
        week=dict(sizes=(22,), tag_sizes=(18, 16)),
        later=dict(sizes=(18,), tag_sizes=(16, 14)),
    ),
}
DEFAULT_STYLE = "terminus"
TERMINUS_H = ["##...##"] * 4 + ["#######"] + ["##...##"] * 5      # its capital H at 16 pixels
VERSION = "1.10.2"                 # the same as config.yaml and the first heading of CHANGELOG.md
# A type's tag has a background and an outline, each one of TAG_COLOURS: the screen's six inks, or a
# mixed colour made of two of them (colours.py).
STARTER = os.path.join(HERE, "starter.json")
PLAIN_TYPE = ("Other", "Other", "White", "Black", "Other")


def read_starter(path=STARTER):
    """The types a brand-new installation starts with, read from starter.json beside this file.

    Each is (name, family, background, outline, short label). An installation that already has
    a list keeps its own types whatever the file says: the file is only used to start a new
    list, to offer an existing list the types added to it later, and to carry out, once, the
    changes it lists. With no file, or an empty one, a new list starts with the single type Other.
    Returns (types, the types of versions 1.0 and 1.1, changes).
    """
    types, first, changes = [], [], []
    try:
        with open(path, encoding="utf-8") as f:
            raw = json.load(f)
        for row in raw.get("types") or []:
            name, family, fill, edge, label = [str(c).strip() for c in row]
            if name and name not in [t[0] for t in types] and fill in TAG_COLOURS and edge in TAG_COLOURS:
                types.append((name[:40], family[:40] or "Other", fill, edge, (label or name)[:13]))
        first = [str(x) for x in raw.get("first_types") or []]
        changes = [c for c in raw.get("changes") or [] if isinstance(c, dict) and c.get("id")
                   and (c.get("type") or c.get("family"))]
    except FileNotFoundError:
        pass
    except (OSError, ValueError, TypeError, AttributeError) as exc:
        LOG.warning("starter.json could not be read (%s): a new list would start with the type Other", exc)
    return types or [PLAIN_TYPE], first, changes


DEFAULT_TYPES, FIRST_TYPES, CHANGES = read_starter()
DEFAULT_OPTIONS = dict(office_days=["mon", "tue", "wed", "thu", "fri"], office_start="07:00", office_end="19:00",
                       battery_minutes=60, plugged_minutes=10, this_week_days=5, next_week_days=7,
                       hearing_fee_days=28,
                       tag_outline=2, low_battery_volts=3.5, editors=[], keep_display_awake=False, font="Terminus")
MAIN_DISPLAY = "deadline-display"
# What a display can do, as it reports in "fw": 13 since display software 1.3. It is not the display software's
# version, which a display sends beside it, in "sw", from 1.10.1 on. Raise it only when a display has to be
# loaded again: any display that reports less is then said to need it.
DISPLAY_SOFTWARE = 13
PAGE_BACK_SECONDS = 300        # a display left on a later page goes back to page 1 after this long
CHART_MINUTES = 30             # a colour chart put on a display gives way to its list again after this long
OLD_WEEK_TAB = "Orange"        # what the tab for this week started as in versions 1.6 and 1.7
SEVERAL_ROWS = 5               # rows the form for several deadlines of one case starts with
SEVERAL_MAX = 30               # the most deadlines it takes in one go
DRAFT_SECONDS = 3600           # how long a form that could not be accepted is held, to show it again
DRAFT_LIMIT = 40               # how many such forms are held at once
RETRY_MINUTES = 30             # a display that gets no answer tries again after this long
WHITE_LIMIT = 20               # white-button wake-ups in a row before a display switches those buttons off
# What woke a display, as it reports with each check.
WAKES = {0: "being switched on", 1: "its timetable", 2: "the green button", 3: "a white button (next page)",
         4: "a white button (previous page)", 5: "nothing, it was already awake", 6: "a white button"}
SYSTEM = "Deadline board"          # the name recorded against changes the app makes itself


def slug(text, limit=30):
    """A short name made of small letters, digits and underscores, for addresses and entity names."""
    return re.sub(r"[^a-z0-9]+", "_", (text or "").lower()).strip("_")[:limit].strip("_")


def ink_of(colour):
    """The drawing name of a colour offered on the Types page. White is the paper."""
    c = (colour or "").strip().lower()
    return "paper" if c in ("white", "") else c


def tag_colours(t):
    """A type's (background, outline), whichever version wrote it.

    Before 1.4 a type had one "colour": a solid colour, or Outlined for white with a black outline.
    """
    fill, edge = t.get("fill"), t.get("edge")
    if fill not in TAG_COLOURS:
        old = str(t.get("colour") or "Outlined").strip().capitalize()
        return (old, old) if old in TAG_COLOURS and old != "White" else ("White", "Black")
    if edge not in TAG_COLOURS:
        edge = fill                                   # no outline given: a solid tag
    if fill == "White" and edge == "White":
        edge = "Black"                                # white on white could not be seen
    return fill, edge


def new_type(name, family, fill, edge, label):
    """A type as it is kept. "colour" is the nearest single colour, for versions before 1.4."""
    old = fill if fill in PLAIN_COLOURS else MIXES[fill][0].capitalize()      # a mixed colour: its first ink
    return dict(name=name, family=family, fill=fill, edge=edge,
                colour="Outlined" if old in ("White", "Paper") else old, label=label)


def inks_of(colour, has):
    """The ink a colour is drawn in on a screen that has these inks, or the two inks it is mixed from.

    An ink the screen lacks is replaced as everywhere else: yellow by paper, the others by black.
    A mixed colour whose two inks come out the same is simply that ink.
    """
    out = []
    for c in MIX_INKS.get(colour, (colour,)):
        c = c if c == "paper" or c in has else ("paper" if c == "yellow" else "black")
        if c not in out:
            out.append(c)
    return out


def scatter(w, h, share=2):
    """Where the second ink of a mixed colour goes, as a mask: on two pixels in every four, which
    makes a chequer, or on one pixel in every four."""
    one, two = ([0, 255], [255, 0]) if share == 2 else ([255, 0], [0, 0])
    rows = (bytes(one * (w // 2 + 1))[:w], bytes(two * (w // 2 + 1))[:w])
    return Image.frombytes("L", (w, h), b"".join(rows[y % 2] for y in range(h)))


def stand_in(n):
    """A colour no ink has, to mark the nth mixed surface of a page until its two inks are laid."""
    return (254, n // 256, n % 256)                   # no ink has 254 red


def lay_mixes(img, mixes, scale, ink, blended=False):
    """Turn each stand-in colour into its two inks, pixel by pixel, at the screen's own pixels.

    mixes: (box on the page as laid out, stand-in colour, the two ink names, the second ink's share
    of every four pixels). Lettering drawn over a surface is no longer the stand-in colour, so it
    is left as it is. blended: fill each surface instead with the one colour its two inks make to
    the eye. That is for the likeness shown on a web page, where a pattern of single pixels would
    not survive the browser resizing the picture.
    """
    masks = {}
    for box, marker, (first, second), share in mixes:
        area = (box[0] * scale, box[1] * scale, (box[2] + 1) * scale, (box[3] + 1) * scale)
        here = None
        for band, value in zip(img.crop(area).split(), marker):
            one = band.point([255 if v == value else 0 for v in range(256)])
            here = one if here is None else ImageChops.darker(here, one)
        if blended:
            img.paste(blend(ink[first], ink[second], share), area, here)
            continue
        turns = masks.get(share)
        if turns is None:
            turns = masks[share] = scatter(img.width, img.height, share)
        img.paste(ink[first], area, here)
        img.paste(ink[second], area, ImageChops.darker(here, turns.crop(area)))


def paint(d, ink, mixes, box, colour, has):
    """Fill a box with a colour, given by its drawing name, on a screen that has these inks.

    A colour of two inks is painted in a stand-in colour and noted in mixes, for lay_mixes.
    Returns the ink the box is in, or its two inks.
    """
    inks = inks_of(colour, has)
    if len(inks) > 1:
        mixes.append((box, stand_in(len(mixes)), inks, MIX_SHARE.get(colour, 2)))
    d.rectangle(box, fill=mixes[-1][1] if len(inks) > 1 else ink[inks[0]])
    return inks


def draw_tag(d, pen, ink, has, mixes, x, cy, height, fill, edge, label, sizes, line):
    """One type tag with its middle at cy: an outline, a background inside it, and the short label.

    fill, edge: the drawing names of two colours, plain or mixed. has: the inks of the screen.
    A surface in two inks is painted in a stand-in colour and noted in mixes, for lay_mixes.
    """
    white = dark(fill)                                # the lettering of the colour as it was chosen
    if inks_of(fill, has) == ["paper"] and inks_of(edge, has) == ["paper"]:
        edge = "black"                                # white on white could not be seen
    top = cy - height // 2
    paint(d, ink, mixes, (x, top, x + TAG_W - 1, top + height - 1), edge, has)
    fill = paint(d, ink, mixes, (x + line, top + line, x + TAG_W - 1 - line, top + height - 1 - line), fill, has)
    label, size = pen.fit(label, sizes, TAG_W - 8 - 2 * line)
    if len(fill) > 1:
        # on two inks the letters are edged to set them off: white letters in black, black letters in
        # the lighter of the two inks
        edging = "black" if white else max(fill, key=LIGHTNESS.get)
        pen.put(x + TAG_W // 2, cy, label, size, ink["paper"] if white else ink["black"], "m", ink[edging])
    else:
        pen.put(x + TAG_W // 2, cy, label, size, ink["paper"] if dark(fill[0]) else ink["black"], "m")


def finished(img, mixes, ink, palette, screen):
    """A page as laid out, made into the picture for its screen: enlarged, its mixed colours laid, turned."""
    scale = screen["scale"]
    if scale > 1:
        img = img.resize((img.width * scale, img.height * scale), Image.NEAREST)
    lay_mixes(img, mixes, scale, ink, blended=palette != "device")
    if img.size != (screen["w"], screen["h"]):
        whole = Image.new("RGB", (screen["w"], screen["h"]), ink["paper"])
        whole.paste(img, (0, 0))
        img = whole
    if palette == "device" and screen["turn"]:
        img = img.rotate(-screen["turn"], expand=True)
    return img


class Pen:
    """Draws text with no smoothing, so every pixel is one ink."""

    def __init__(self, draw, style=None):
        self.d = draw
        self.style = style or STYLES[DEFAULT_STYLE]
        self._fonts = {}
        self._drop = {}

    def font(self, size):
        if size not in self._fonts:
            path = os.path.join(FONT_DIR, self.style["file"])
            if self.style["basic"]:
                self._fonts[size] = ImageFont.truetype(path, size, layout_engine=ImageFont.Layout.BASIC)
            else:
                self._fonts[size] = ImageFont.truetype(path, size)
        return self._fonts[size]

    def drop(self, size):
        """From the middle of a capital letter down to the line the letters stand on, in pixels."""
        if size not in self._drop:
            top = self.font(size).getbbox("H", mode="1", anchor="ls")[1]
            self._drop[size] = int(-top) // 2
        return self._drop[size]

    def width(self, text, size):
        return self.d.textlength(text, font=self.font(size))

    def put(self, x, cy, text, size, fill, anchor="l", edging=None):
        """Draw text with its middle at cy. edging: an ink for a one-pixel edge round every letter,
        which keeps lettering clean on a background of two inks."""
        w = self.width(text, size)
        if anchor == "r":
            x -= w
        elif anchor == "m":
            x -= w / 2
        x = int(round(x))
        y, how = (cy + self.drop(size), "ls") if self.style["caps"] else (cy, "lm")
        if edging is not None:
            for dx, dy in ((-1, -1), (0, -1), (1, -1), (-1, 0), (1, 0), (-1, 1), (0, 1), (1, 1)):
                self.d.text((x + dx, y + dy), text, font=self.font(size), fill=edging, anchor=how)
        self.d.text((x, y), text, font=self.font(size), fill=fill, anchor=how)
        return w

    def fit(self, text, sizes, max_w):
        for s in sizes:
            if self.width(text, s) <= max_w:
                return text, s
        s = sizes[-1]
        while text and self.width(text + "...", s) > max_w:
            text = text[:-1]
        return text.rstrip() + "...", s


# ------------------------------------------------------------ kinds of screen
INK_SETS = {"six": "Six colours", "bwry": "Black, white, red and yellow", "bwr": "Black, white and red",
            "mono": "Black and white"}
INK_HAS = {"six": ("black", "red", "blue", "green", "yellow"), "bwry": ("black", "red", "yellow"),
           "bwr": ("black", "red"), "mono": ("black",)}
# how a screen gets its picture:
#   "esphome"  from a display file that the app hands out, with page buttons and a timetable
#   "trmnl"    a TRMNL device, which asks the app itself (addresses under /api)
#   "picture"  any device that can fetch a picture of its own size from /panel.png
#   "web"      a browser, which opens a page
KINDS = {
    "e1002": dict(name="reTerminal E1002: 7.3 inch, six colours", w=800, h=480, inks="six", scale=1, how="esphome"),
    "e1001": dict(name="reTerminal E1001: 7.5 inch, black and white", w=800, h=480, inks="mono", scale=1, how="esphome"),
    "e1004": dict(name="reTerminal E1004: 13.3 inch, six colours", w=1600, h=1200, inks="six", scale=2, how="picture"),
    "e1003": dict(name="reTerminal E1003: 10.3 inch, black and white", w=1872, h=1404, inks="mono", scale=2,
                  how="picture"),
    "trmnl": dict(name="TRMNL: 7.5 inch, black and white", w=800, h=480, inks="mono", scale=1, how="trmnl"),
    "trmnl_x": dict(name="TRMNL X: 10.3 inch, black and white", w=1872, h=1404, inks="mono", scale=2, how="trmnl"),
    "epaper": dict(name="Another e-paper screen: set its size and colours", w=800, h=480, inks="mono", scale=1,
                   how="picture"),
    "web": dict(name="TV, monitor or tablet: a web page", w=0, h=0, inks="six", scale=1, how="web"),
}
MIN_W, MIN_H = 600, 240           # the smallest picture the list can be laid out on, before any enlargement
SECONDS = (5, 3600)               # the shortest and longest time a page can be set to stay on a TV
SIZES = {1: "Normal", 2: "Double", 3: "Three times", 4: "Four times"}


def screen_of(settings=None):
    """A screen's full settings: those of its kind, with whatever has been set for this one.

    w, h: the picture in pixels as it is looked at. inks: a key of INK_SETS. scale: how many times
    the lettering is enlarged. turn: degrees the picture is turned for a screen fitted on its side.
    dash: None for whatever the display itself asks for, "" for every deadline, or a dashboard's key.
    label: the name shown in the picture's top bar; None for the screen's own name, "" for none.
    items: for a web screen, what it rotates between. first_seconds: how long its first page stays,
    which is the first page of the first of those. seconds: how long every page after that stays.
    """
    settings = settings or {}
    kind = settings.get("kind") if settings.get("kind") in KINDS else "e1002"
    out = dict(KINDS[kind], kind=kind, turn=0)

    def whole(key, low, high):
        try:
            value = int(settings.get(key))
        except (TypeError, ValueError):
            return
        if low <= value <= high:
            out[key] = value

    if kind == "epaper" or settings.get("sized"):          # sized: the device itself has said how big it is
        whole("w", MIN_W, 4000)
        whole("h", MIN_H, 4000)
    if kind == "epaper" and settings.get("inks") in INK_SETS:
        out["inks"] = settings["inks"]
    whole("scale", 1, 4)
    whole("turn", 0, 270)
    if out["turn"] not in (0, 90, 180, 270):
        out["turn"] = 0
    while out["how"] != "web" and out["scale"] > 1 and (out["w"] // out["scale"] < MIN_W
                                                         or out["h"] // out["scale"] < MIN_H):
        out["scale"] -= 1
    dash = settings.get("dash")
    out["dash"] = slug(dash) if isinstance(dash, str) else None
    label = settings.get("label")
    out["label"] = label.strip()[:30] if isinstance(label, str) else None
    out["items"] = [str(i) for i in settings.get("items") or [] if isinstance(i, str)]
    out["seconds"] = 30
    whole("seconds", *SECONDS)
    out["first_seconds"] = out["seconds"]              # the same, until a time of its own is set for it
    whole("first_seconds", *SECONDS)
    return out


ALL_NAME = "All deadlines"         # what the first display is called while it shows every deadline
# A TV that opens a list by its address: the seconds its first page stays and the seconds each page
# after it stays, unless other numbers are set on the Screens page (Store.tv_times).
TV_SECONDS = (20, 20)


def default_title(name, shows):
    """The name in a screen's top bar when none has been given to it: its own name.

    The first display is the exception. It is called All deadlines, but only while that is true:
    set to one dashboard, it goes back to its own name.
    """
    return ALL_NAME if name == MAIN_DISPLAY and not shows else name


def inks_for(palette, ink_set):
    """The six ink names as colours, for a screen that may not have them all.

    A missing red, blue or green is drawn in black. A missing yellow is left as paper.
    """
    ink, has = dict(INKS[palette]), INK_HAS.get(ink_set, INK_HAS["six"])
    for name in ("red", "blue", "green"):
        if name not in has:
            ink[name] = ink["black"]
    if "yellow" not in has:
        ink["yellow"] = ink["paper"]
    return ink


def terminus_ok():
    """Whether this system draws Terminus from the font's own pixel shapes, which is what the screen needs."""
    try:
        im = Image.new("1", (20, 24), 0)
        d = ImageDraw.Draw(im)
        d.fontmode = "1"
        pen = Pen(d, STYLES["terminus"])
        d.text((2, 18), "H", font=pen.font(16), fill=1, anchor="ls")
        box = im.getbbox()
        rows = ["".join("#" if im.getpixel((x, y)) else "." for x in range(box[0], box[2]))
                for y in range(box[1], box[3])]
        return rows == TERMINUS_H and pen.width("H", 14) == 8 and pen.width("H", 18) == 10
    except Exception as exc:
        LOG.warning("Terminus could not be drawn: %s", exc)
        return False


def tier_of(date, today, week_days, next_days=0, tomorrow=None):
    """The band a deadline is in.

    "today" takes in anything overdue. "tomorrow" runs to the next working day, whose date is given
    as tomorrow (left out: the day after today), so it takes in a weekend that falls before it.
    "week" is the week_days that follow that day, "next" the next_days that follow those, and
    anything further off is "later".
    """
    delta = (date - today).days
    if delta <= 0:
        return "today"
    first = max(1, (tomorrow - today).days) if tomorrow else 1
    if delta <= first:
        return "tomorrow"
    if delta <= first + week_days:
        return "week"
    return "next" if delta <= first + week_days + next_days else "later"


def date_label(date, today):
    delta = (date - today).days
    if delta == 0:
        return "Today"
    if delta < 0:
        return date.strftime("%d.%m")
    if delta < 180:
        return date.strftime("%a %d.%m")
    return date.strftime("%d.%m.%y")


def paginate(rows, today, week_days, footer, height=H, tomorrow=None):
    limit = height - (FOOT_H if footer else 0)
    pages, page, y = [], [], HEADER_H
    for r in rows:
        h = TIERS[SIZE_OF[tier_of(r["date"], today, week_days, 0, tomorrow)]]["row"]
        if y + h > limit and page:
            pages.append(page)
            page, y = [], HEADER_H
        page.append(r)
        y += h
    if page or not pages:
        pages.append(page)
    return pages


def draw_page(view, page_no, palette, screen=None):
    """One page of the list as a picture, for a screen of any size and set of inks.

    The list is laid out at the screen's size divided by its enlargement, and then enlarged
    without smoothing, so every pixel of the lettering stays one ink. The palette "device"
    gives the pure inks, turned as the screen needs; "preview" gives a likeness for a web page,
    with each mixed colour as the blend the eye sees.
    """
    screen = screen or view.get("screen") or screen_of()
    if view.get("chart"):
        return draw_chart(view, palette, screen)
    scale = screen["scale"]
    w, h = screen["w"] // scale, screen["h"] // scale
    right = w - 12
    tag_x = right - TAG_W
    has = INK_HAS[screen["inks"]]
    ink = inks_for(palette, screen["inks"])
    img = Image.new("RGB", (w, h), ink["paper"])
    d = ImageDraw.Draw(img)
    d.fontmode = "1"
    style = STYLES.get(view.get("style")) or STYLES[DEFAULT_STYLE]
    pen = Pen(d, style)
    today, week_days, next_days = view["today"], view["week_days"], view.get("next_days", 0)
    tomorrow = view.get("tomorrow")
    tabs = view.get("tabs") or {band: ink_of(colour) for band, colour in TAB_DEFAULTS.items()}
    pages = view["pages"]
    page_no = max(1, min(page_no, len(pages)))
    rows = pages[page_no - 1]

    d.rectangle((0, 0, w - 1, HEADER_H - 1), fill=ink["black"])
    small = style["head_small"]
    updated = "Updated " + view["updated"].strftime("%H:%M")
    low = "Battery low" if view["battery_low"] else ""
    day = "%s %d" % (today.strftime("%a"), today.day)
    # The right of the top bar says when the list last changed, and warns of a low battery. On a
    # narrow screen the date is shortened to keep room for both.
    for date in (day + today.strftime(" %B %Y"), day + today.strftime(" %b")):
        need = (MARGIN + pen.width(date, style["head"]) + 24 + ((18 + pen.width(low, small)) if low else 0)
                + pen.width(updated, small) + w - right)
        if need <= w:
            break
    left = MARGIN + pen.put(MARGIN, HEADER_H // 2, date, style["head"], ink["paper"])
    x = right - pen.put(right, HEADER_H // 2, updated, small, ink["paper"], "r")
    if low:
        x -= 18 + pen.put(x - 18, HEADER_H // 2, low, small, ink["yellow"], "r")
    shown = str(screen.get("title") or "").strip()
    room = x - left - 46
    if shown and room >= pen.width("mmmmmm", style["title"][-1]):
        # the screen's own name, in the room that is left
        d.rectangle((left + 13, 9, left + 15, HEADER_H - 10), fill=ink["paper"])
        name, size = pen.fit(shown, style["title"], room)
        pen.put(left + 28, HEADER_H // 2, name, size, ink["paper"])

    middle = h // 2
    if view["missing"]:
        big = style["big"]
        pen.put(w // 2, middle - 50, "This display is set to a dashboard", big, ink["red"], "m")
        pen.put(w // 2, middle - 14, "that is not in the app: " + pen.fit(view["dash"], (big,), 300)[0], big,
                ink["red"], "m")
        words, size = pen.fit("The names are listed on the Dashboards page in Home Assistant.",
                              (style["note"], style["was"]), right - MARGIN)
        pen.put(w // 2, middle + 36, words, size, ink["black"], "m")
    elif not any(pages):
        pen.put(w // 2, middle - 20, "No deadlines of these types" if view["title"] else "No deadlines in the list",
                style["big"], ink["black"], "m")

    today_ref_x = MARGIN + pen.width("Today", style["today"]["sizes"][0]) + 14
    # A deadline due on the next working day is drawn like one due today, and shows its day and date.
    # In the largest lettering those do not fit in front of the case reference, which starts where it
    # does after "Today". So they are written on two lines, the day above the date.
    stack_size = style["stack"]
    mixes = []                                        # surfaces in a mixed colour, finished by lay_mixes
    y = HEADER_H
    for i, r in enumerate(rows):
        tier = tier_of(r["date"], today, week_days, next_days, tomorrow)
        big = tier in ("today", "tomorrow")
        t, sizes = TIERS[SIZE_OF[tier]], style[SIZE_OF[tier]]
        size = sizes["sizes"][0]
        cy = y + t["row"] // 2 + 1
        if i:
            for px in range(MARGIN, right, 3):
                d.point((px, y), fill=ink["black"])
        tab = tabs.get(tier)
        if tab and all(p == "paper" or p in has for p in MIX_INKS.get(tab, (tab,))):
            # the colour chosen for this band on the Types page. A mixed colour is two inks, pixel by pixel
            paint(d, ink, mixes, (0, y + 1, TAB_W - 1, y + t["row"] - 1), tab, has)
        elif tab and big:
            # a screen without the inks of that colour: the tab for today or tomorrow is black
            d.rectangle((0, y + 1, TAB_W - 1, y + t["row"] - 1), fill=ink["black"])
        elif tab:
            # and the tab for either week is striped: close stripes for this week, wider apart for next week
            for sy in range(y + 2, y + t["row"] - 1, 4 if tier == "week" else 8):
                d.rectangle((0, sy, TAB_W - 1, sy + 1), fill=ink["black"])
        overdue = r["date"] < today
        when = date_label(r["date"], today)
        if overdue and "red" not in has:
            # a screen with no red ink: an overdue date is white on black instead
            half = pen.drop(size) + 4
            d.rectangle((MARGIN - 4, cy - half, MARGIN + int(pen.width(when, size)) + 3, cy + half - 1),
                        fill=ink["black"])
            pen.put(MARGIN, cy, when, size, ink["paper"])
        elif tier == "tomorrow":
            half = pen.drop(stack_size) + 2
            pen.put(MARGIN, cy - half, r["date"].strftime("%a"), stack_size, ink["black"])
            pen.put(MARGIN, cy + half, r["date"].strftime("%d.%m"), stack_size, ink["black"])
        else:
            pen.put(MARGIN, cy, when, size, ink["red"] if overdue else ink["black"])
        pen.put(today_ref_x if big else REF_X, cy, r["ref"], size, ink["black"])

        fill, edge, label = view["types"].get(r["type"], ("paper", "black", r["type"] or "Other"))
        draw_tag(d, pen, ink, has, mixes, tag_x, cy, t["tag_h"], fill, edge, label, sizes["tag_sizes"],
                 view.get("tag_outline", 2))

        limit = tag_x - 14
        if r["orig"]:
            near = abs((r["date"] - r["orig"]).days) < 180
            was = "was " + r["orig"].strftime("%d.%m" if near else "%d.%m.%y")
            limit -= pen.put(tag_x - 12, cy, was, style["was"], ink["black"], "r") + 12
        text, text_size = pen.fit(r["text"], sizes["sizes"], limit - TEXT_X)
        pen.put(TEXT_X, cy, text, text_size, ink["black"])
        y += t["row"]

    if len(pages) > 1:
        fy = h - FOOT_H
        d.rectangle((0, fy, w - 1, fy + 1), fill=ink["black"])
        later = sum(len(p) for p in pages[page_no:])
        turns = view.get("turns") or ("green" if view.get("green_pages") else "white")
        if turns == "green":
            # display software before 1.3, where the green button turns the page
            words = ("%d more: press the green button" % later) if later else "Last page: press green for page 1"
            words = "Page %d of %d.  %s" % (page_no, len(pages), words)
        elif turns == "none":
            # a screen with no page buttons shows the most urgent page only
            words = "The %d most urgent of %d deadlines.  %d more do not fit on this screen." % (
                len(rows), sum(len(p) for p in pages), later)
        else:
            words = "Page %d of %d, %s.  White buttons: next / previous page.  Green button: refresh." % (
                page_no, len(pages), ("%d more to come" % later) if later else "the last")
        words, size = pen.fit(words, style["foot"], right - MARGIN)
        pen.put(right, fy + 2 + (FOOT_H - 2) // 2, words, size, ink["black"], "r")
    return finished(img, mixes, ink, palette, screen)


def draw_chart(view, palette, screen=None):
    """Every tag colour as one screen draws it, in place of the list: for choosing colours by the look of the inks.

    Each colour is a solid tag at the largest and the smallest size the list uses, with the inks it is
    drawn in beside it. A screen too small for that shows the tags without the words, or the small tags alone.
    """
    screen = screen or view.get("screen") or screen_of()
    scale = screen["scale"]
    w, h = screen["w"] // scale, screen["h"] // scale
    has = INK_HAS[screen["inks"]]
    ink = inks_for(palette, screen["inks"])
    img = Image.new("RGB", (w, h), ink["paper"])
    d = ImageDraw.Draw(img)
    d.fontmode = "1"
    style = STYLES.get(view.get("style")) or STYLES[DEFAULT_STYLE]
    pen = Pen(d, style)
    right = w - 12
    d.rectangle((0, 0, w - 1, HEADER_H - 1), fill=ink["black"])
    left = MARGIN + pen.put(MARGIN, HEADER_H // 2, "Colour chart", style["head"], ink["paper"])
    until = view.get("until")
    if until:
        back, size = pen.fit("The list returns at " + until.strftime("%H:%M"), (style["head_small"],), right - left - 24)
        pen.put(right, HEADER_H // 2, back, size, ink["paper"], "r")
    fy = h - FOOT_H
    d.rectangle((0, fy, w - 1, fy + 1), fill=ink["black"])
    for words in ("A mixed colour is two inks side by side, pixel by pixel. Judge it from where the display is read.",
                  "A mixed colour is two inks side by side, pixel by pixel.", "Mixed colours: two inks, pixel by pixel."):
        if pen.width(words, style["foot"][-1]) <= right - MARGIN:
            break
    words, size = pen.fit(words, style["foot"], right - MARGIN)
    pen.put(right, fy + 2 + (FOOT_H - 2) // 2, words, size, ink["black"], "r")

    colours = []                                      # (name, drawing name, the inks this screen draws it in)
    for name in TAG_COLOURS:
        inks = ["white" if i == "paper" else i for i in inks_of(ink_of(name), has)]
        said = (" + " if MIX_SHARE.get(ink_of(name), 2) == 2 else " 3:1 ").join(inks)
        colours.append((name, ink_of(name), "" if inks == [name.lower()] else said))
    big, small = TIERS["today"]["tag_h"], TIERS["later"]["tag_h"]
    foot = style["foot"][-1]
    said_w = int(max(pen.width(c[2], foot) for c in colours))
    line = view.get("tag_outline", 2)
    body = fy - HEADER_H
    # each layout: the width of one colour's cell, the height of its row, and what the cell holds
    for cell, row, parts in ((2 * TAG_W + 24 + said_w, big + 6, "both said"), (2 * TAG_W + 16, big + 6, "both"),
                             (TAG_W + 8, small + 4, "small")):
        across, down = max(1, (w - 10) // cell), max(1, body // row)
        if across * down >= len(colours):
            break
    across = min(across, -(-len(colours) // down))    # no more columns than the colours need
    down = min(down, -(-len(colours) // across))
    row = min(row + 12, body // down)                 # a taller screen spreads the rows a little
    cell = max(cell, (w - 10) // across) if parts == "both said" else cell
    mixes = []
    for i, (name, colour, said) in enumerate(colours[:across * down]):
        x = 10 + (i // down) * cell
        cy = HEADER_H + (body - down * row) // 2 + (i % down) * row + row // 2
        if parts != "small":
            draw_tag(d, pen, ink, has, mixes, x, cy, big, colour, colour, name, style["today"]["tag_sizes"], line)
            x += TAG_W + 6
        draw_tag(d, pen, ink, has, mixes, x, cy, small, colour, colour, name, style["later"]["tag_sizes"], line)
        if parts == "both said" and said:
            pen.put(x + TAG_W + 8, cy, said, foot, ink["black"])
    return finished(img, mixes, ink, palette, screen)


def power_of(st, bus):
    """Where a display's power is coming from, worked out from its charger chip's two status registers.

    The chip is a Silergy SY6974B. In register 08, bit 2 says the incoming power is good and bits 4 and 3
    give the charging state (1 or 2 charging, 3 finished). In register 0A, bit 7 says the USB voltage is good.
    Returns (power, charge). power is "usb", "battery", or None when the display sent neither register.
    """
    if st is None and bus is None:
        return None, ""
    if not ((st or 0) & 0x04 or (bus or 0) & 0x80):
        return "battery", ""
    return "usb", {1: "charging", 2: "charging", 3: "full"}.get(((st or 0) >> 3) & 3, "")


# ------------------------------------------------------------------ the list
def bank_holiday(day):
    """The standard England and Wales bank holiday that falls on a date, or None.

    Used as a hint when a date is suggested, and to find the next working day. One-off holidays
    are not known to it.
    """
    y = day.year
    a, b, c = y % 19, y // 100, y % 100
    h = (19 * a + b - b // 4 - (b - (b + 8) // 25 + 1) // 3 + 15) % 30
    n = (32 + 2 * (b % 4) + 2 * (c // 4) - h - c % 4) % 7
    m = (a + 11 * h + 22 * n) // 451
    easter = dt.date(y, (h + n - 7 * m + 114) // 31, (h + n - 7 * m + 114) % 31 + 1)

    def monday(month, last):
        date = dt.date(y, month, 31 if last else 1)
        while date.weekday() != 0:
            date += dt.timedelta(days=-1 if last else 1)
        return date

    new_year = dt.date(y, 1, 1)
    new_year += dt.timedelta(days={5: 2, 6: 1}.get(new_year.weekday(), 0))
    christmas, boxing = {5: (27, 28), 6: (27, 26), 4: (25, 28)}.get(dt.date(y, 12, 25).weekday(), (25, 26))
    return {new_year: "the New Year bank holiday", easter - dt.timedelta(days=2): "Good Friday",
            easter + dt.timedelta(days=1): "Easter Monday", monday(5, False): "the early May bank holiday",
            monday(5, True): "the spring bank holiday", monday(8, True): "the summer bank holiday",
            dt.date(y, 12, christmas): "the Christmas Day bank holiday",
            dt.date(y, 12, boxing): "the Boxing Day bank holiday"}.get(day)


def working_days(office_days):
    """The days of the week on which the office works, as numbers with Monday as 0: the Office days
    setting, or Monday to Friday where that names no day."""
    days = {WEEKDAYS.index(str(d).strip().lower()[:3]) for d in office_days or []
            if str(d).strip().lower()[:3] in WEEKDAYS}
    return days or {0, 1, 2, 3, 4}


def next_working_day(today, office_days=None):
    """The first day after today on which the office works and which is not a bank holiday."""
    works = working_days(office_days)
    day = today
    for _ in range(21):
        day += dt.timedelta(days=1)
        if day.weekday() in works and not bank_holiday(day):
            return day
    return today + dt.timedelta(days=1)


def bank_holidays(first_year, years=3):
    """Every standard bank holiday of some years in a row, in order."""
    day, out = dt.date(first_year, 1, 1), []
    while day.year < first_year + years:
        if bank_holiday(day):
            out.append(day)
        day += dt.timedelta(days=1)
    return out


def parse_date(text):
    try:
        return dt.date.fromisoformat((text or "").strip())
    except ValueError:
        return None


class Store:
    """The deadline list, kept as one JSON file in the app's private data folder."""

    def __init__(self, path):
        self.path = path
        self.lock = threading.RLock()
        self.data = dict(next_id=1, items=[], history=[], dashboards=[],
                         types=[new_type(*row) for row in DEFAULT_TYPES],
                         defaults_offered=[row[0] for row in DEFAULT_TYPES], renamed={}, app=VERSION,
                         changes_done=[str(c["id"]) for c in CHANGES])
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                loaded = json.load(f)
            self.keep_copy(loaded.get("app"))
            loaded.setdefault("defaults_offered", list(FIRST_TYPES))
            loaded.setdefault("changes_done", [])      # a list from before 1.5 has had none of the one-off changes
            self.data.update(loaded)
            self.tidy()
            if self.data.get("app") != VERSION:
                # From here on the file says which version wrote it. The types in it are this
                # installation's own: no later version takes any away, whatever its starter file holds.
                self.data["app"] = VERSION
                self.save()

    def keep_copy(self, written_by):
        """Before a new version first touches the list, keep a copy of the file as the old version left it."""
        if written_by == VERSION:
            return
        try:
            folder, name = os.path.split(self.path)
            copy = "%s.before-%s" % (self.path, VERSION)
            if not os.path.exists(copy):
                shutil.copyfile(self.path, copy)
                LOG.info("kept a copy of the list as it was before version %s: %s", VERSION, copy)
            copies = sorted((f for f in os.listdir(folder) if f.startswith(name + ".before-") and "restore" not in f),
                            key=lambda f: os.path.getmtime(os.path.join(folder, f)))
            for f in copies[:-5]:
                os.remove(os.path.join(folder, f))
        except OSError as exc:
            LOG.warning("could not keep a copy of the list before updating it: %s", exc)

    def tidy(self):
        """Bring a list that was just read into the shape this version works with."""
        self.data.setdefault("renamed", {})
        if "week_tab" in self.data:
            # Versions 1.6 and 1.7 kept one tab colour, for this week, which started as orange. A colour
            # the firm chose for itself is kept. Orange gives way to the colour this week now starts with.
            old = self.data.pop("week_tab")
            if old in TAG_COLOURS and old not in ("White", OLD_WEEK_TAB, TAB_DEFAULTS["week"]):
                kept = self.data.get("tabs")
                if not isinstance(kept, dict):
                    kept = self.data["tabs"] = {}
                kept.setdefault("week", old)
            elif old == OLD_WEEK_TAB:
                self.note(SYSTEM, "The tab for deadlines due this week is now %s. It had been set to %s, the "
                          "colour it started with before version 1.8"
                          % (TAB_DEFAULTS["week"].lower(), old.lower()))
        for t in self.data["types"]:
            # a list from before 1.4 has one colour for each type: give each its two
            t.update(new_type(t["name"], t.get("family") or "Other", *tag_colours(t), t.get("label") or t["name"]))
        self.carry_out_changes()
        self.offer_new_types()

    def rename_type(self, old, new, user=SYSTEM):
        """Give a type a new name everywhere it is used. Returns an error message, or "" when done."""
        new = (new or "").strip()[:40]
        names = self.type_names()
        if old not in names:
            return "That type was not found."
        if not new or new == old:
            return ""
        if new in names:
            return "There is already a type called %s." % new
        for t in self.data["types"]:
            if t["name"] == old:
                if t["label"] == old[:13]:
                    t["label"] = new[:13]            # a label that was simply the name follows it
                t["name"] = new
        count = 0
        for it in self.data["items"]:
            if it["type"] == old:
                it["type"] = new
                count += 1
        for d in self.data["dashboards"]:
            d["types"] = [new if x == old else x for x in d["types"]]
        if old in self.data["defaults_offered"] and new not in self.data["defaults_offered"]:
            self.data["defaults_offered"].append(new)
        renamed = self.data.setdefault("renamed", {})
        for earlier in list(renamed):
            if renamed[earlier] == old:
                renamed[earlier] = new                # an older name now leads straight to the newest
        renamed[old] = new
        renamed.pop(new, None)
        self.note(user, "Renamed the type %s to %s (%d deadline%s carried over, live and completed)"
                  % (old, new, count, "" if count == 1 else "s"))
        return ""

    def carry_out_changes(self):
        """The one-off changes the starter file lists, each tried once on a list made before it.

        A change may rename a type. Where the type still has its old standard family, colours and
        label it is given the new ones, moved beside its new family, and added to any dashboard
        that already shows every other type of that family. A type the firm had changed keeps
        the firm's choices. A change may instead recolour a family: on every type of that family,
        each colour it names becomes another.
        """
        done = self.data.setdefault("changes_done", [])
        for c in CHANGES:
            if str(c["id"]) in done:
                continue
            done.append(str(c["id"]))
            if c.get("family"):
                swap = {str(a): str(b) for a, b in (c.get("recolour") or {}).items() if str(b) in TAG_COLOURS}
                changed = []
                for t in self.data["types"]:
                    fill, edge = tag_colours(t)
                    if t["family"] == str(c["family"]) and (fill in swap or edge in swap):
                        fill, edge = tag_colours(dict(fill=swap.get(fill, fill), edge=swap.get(edge, edge)))
                        t.update(new_type(t["name"], t["family"], fill, edge, t["label"]))
                        changed.append(t["name"])
                if changed:
                    self.note(SYSTEM, "In the family %s, %s on the tag%s of %s" % (
                        c["family"], " and ".join("%s replaces %s" % (b.lower(), a.lower()) for a, b in swap.items()),
                        "" if len(changed) == 1 else "s", ", ".join(changed)))
                continue
            old = str(c["type"])
            new = str(c.get("rename") or old).strip()[:40]
            offered = self.data["defaults_offered"]
            if new != old and old in offered and new not in offered:
                offered.append(new)                   # so that a type removed on purpose is not brought back
            kind = next((t for t in self.data["types"] if t["name"] == old), None)
            if kind is None or (new != old and new in self.type_names()):
                continue
            was = [kind["family"], kind["fill"], kind["edge"], kind["label"]]
            if new != old:
                self.rename_type(old, new)
            now = c.get("now")
            if was != c.get("was") or not isinstance(now, list) or len(now) != 4:
                continue
            family, fill, edge, label = [str(x) for x in now]
            fill, edge = tag_colours(dict(fill=fill, edge=edge))
            kind.update(new_type(new, family[:40] or "Other", fill, edge, label[:13] or new[:13]))
            rest = [t for t in self.data["types"] if t is not kind]
            same = [i for i, t in enumerate(rest) if t["family"] == kind["family"]]
            if same:
                rest.insert(same[-1] + 1, kind)
                self.data["types"] = rest
            joined = []
            relatives = [t["name"] for t in rest if t is not kind and t["family"] == kind["family"]]
            for d in self.data["dashboards"]:
                if was[0] != kind["family"] and relatives and new not in d["types"] and all(
                        r in d["types"] for r in relatives):
                    d["types"].append(new)
                    joined.append(d["name"])
            self.note(SYSTEM, "%s is now in the family %s, with a %s tag outlined in %s%s"
                      % (new, kind["family"], fill.lower(), edge.lower(),
                         (" (also put on the dashboard%s %s)" % ("s" if len(joined) > 1 else "", ", ".join(joined)))
                         if joined else ""))

    def restore(self, raw, user, filename):
        """Replace the whole list with the content of a backup file. Returns an error message, or "" when done."""
        try:
            loaded = json.loads(raw.decode("utf-8"))
            good = (isinstance(loaded, dict) and isinstance(loaded.get("items"), list)
                    and isinstance(loaded.get("types"), list) and bool(loaded["types"])
                    and all(isinstance(t, dict) and t.get("name") for t in loaded["types"])
                    and all(isinstance(i, dict) and {"id", "date", "ref", "text", "type"} <= set(i)
                            for i in loaded["items"]))
            for i in loaded["items"] if good else []:
                dt.date.fromisoformat(i["date"])
                int(i["id"])
        except (ValueError, TypeError, AttributeError, KeyError):
            good = False
        if not good:
            return "That file is not a backup made by this app, so nothing was changed."
        with self.lock:
            try:
                if os.path.exists(self.path):
                    shutil.copyfile(self.path, self.path + ".before-restore")
            except OSError as exc:
                return "The list as it is now could not be set aside first (%s), so nothing was changed." % exc
            fresh = dict(next_id=1, items=[], history=[], dashboards=[], types=[], defaults_offered=[], renamed={})
            fresh.update(loaded)
            fresh["next_id"] = max([int(fresh.get("next_id") or 1)] + [int(i["id"]) + 1 for i in fresh["items"]])
            fresh["app"] = VERSION
            self.data = fresh
            self.tidy()
            self.note(user, "Restored everything from %s: %d live deadlines, %d types"
                      % (filename, len(self.live()), len(self.data["types"])))
        return ""

    def offer_new_types(self):
        """Add the types that are new in this version to a list made by an earlier one.

        Each goes after the nearest type that comes before it in the standard list, so that it
        sits with its family. A dashboard that already shows every other type of that family
        is given the new type too, so that nothing goes missing from a screen that covers it.
        """
        added = []
        standard = [row[0] for row in DEFAULT_TYPES]
        for n, (name, family, fill, edge, label) in enumerate(DEFAULT_TYPES):
            if name in self.data["defaults_offered"]:
                continue
            self.data["defaults_offered"].append(name)
            have = self.type_names()
            if name in have:
                continue
            before = [x for x in reversed(standard[:n]) if x in have]
            relatives = [t["name"] for t in self.data["types"] if t["family"] == family]
            self.data["types"].insert(have.index(before[0]) + 1 if before else 0,
                                      new_type(name, family, fill, edge, label))
            joined = []
            for d in self.data["dashboards"]:
                if relatives and name not in d["types"] and all(r in d["types"] for r in relatives):
                    d["types"].append(name)
                    joined.append(d["name"])
            added.append(name + (" (also put on the dashboard%s %s)" % ("s" if len(joined) > 1 else "",
                                                                         ", ".join(joined)) if joined else ""))
        if added:
            self.note(SYSTEM, "Added the new types " + "; ".join(added))

    def dashboard(self, key):
        for d in self.data["dashboards"]:
            if d["key"] == key:
                return d
        return None

    def trial_type(self, name):
        return "trial" in (name or "").lower()

    def fee_type(self):
        """The type a hearing fee deadline is filed under."""
        names = self.type_names()
        for n in names:
            if "fee" in n.lower():
                return n
        return "Other" if "Other" in names else (names[0] if names else "")

    def save(self):
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.data, f, indent=1)
        os.replace(tmp, self.path)

    def note(self, user, what):
        self.data["history"].append(dict(at=dt.datetime.now().isoformat(timespec="seconds"), by=user, what=what))
        del self.data["history"][:-500]
        self.save()
        LOG.info("%s: %s", user, what)

    def type_names(self):
        return [t["name"] for t in self.data["types"]]

    def tabs(self):
        """The colour of the tab beside the deadlines of each band, as the name of a tag colour:
        the one chosen on the Types page, or the colour that band starts with."""
        chosen = self.data.get("tabs")
        chosen = chosen if isinstance(chosen, dict) else {}
        return {band: chosen[band] if chosen.get(band) in TAG_COLOURS and chosen[band] != "White" else standard
                for band, standard in TAB_DEFAULTS.items()}

    def week_tab(self):
        """The colour of the tab beside a deadline due this week."""
        return self.tabs()["week"]

    def tv_times(self):
        """For a TV that opens a list by its address: the seconds its first page stays, and the
        seconds each page after it stays."""
        kept = self.data.get("tv")
        kept = kept if isinstance(kept, dict) else {}
        out = []
        for key, standard in zip(("first", "next"), TV_SECONDS):
            value = kept.get(key)
            out.append(value if isinstance(value, int) and not isinstance(value, bool)
                       and SECONDS[0] <= value <= SECONDS[1] else standard)
        return tuple(out)

    def find(self, item_id):
        for it in self.data["items"]:
            if it["id"] == item_id:
                return it
        return None

    def live(self):
        return sorted((it for it in self.data["items"] if not it.get("done")), key=lambda i: (i["date"], i["ref"]))

    def describe(self, it):
        return "%s %s (%s, due %s)" % (it["ref"], it["text"], it["type"],
                                        dt.date.fromisoformat(it["date"]).strftime("%d.%m.%y"))

    def add(self, user, date, ref, text, type_name, orig=None, quiet=False):
        it = dict(id=self.data["next_id"], date=date.isoformat(), ref=ref, text=text, type=type_name,
                  orig=orig.isoformat() if orig else None, done=False, added_by=user,
                  added_at=dt.datetime.now().isoformat(timespec="seconds"))
        self.data["next_id"] += 1
        self.data["items"].append(it)
        if not quiet:
            self.note(user, "Added " + self.describe(it))
        return it


def check_fields(store, form):
    """Return (values, error) from a submitted add or edit form."""
    date = parse_date(form.get("date"))
    ref = (form.get("ref") or "").strip()
    text = (form.get("text") or "").strip()
    type_name = (form.get("type") or "").strip()
    orig_text = (form.get("orig") or "").strip()
    orig = parse_date(orig_text) if orig_text else None
    if date is None:
        return None, "Enter the date due."
    if not ref or len(ref) > 20:
        return None, "Enter a case reference of up to 20 characters."
    if not text or len(text) > 60:
        return None, "Enter the deadline in up to 60 characters."
    if type_name not in store.type_names():
        return None, "Choose a type from the list."
    if orig_text and orig is None:
        return None, "The original date is not a valid date."
    return dict(date=date, ref=ref, text=text, type=type_name, orig=orig), None


# ------------------------------------------------------------------ the board
class Board:
    def __init__(self, store, options, today=None, status_path=None):
        self.store = store
        self.opt = dict(DEFAULT_OPTIONS, **options)
        self.fixed_today = today
        self.changed = {}         # dashboard and screen shape -> (what the list held, when that last changed)
        self.displays = {}        # display name -> what it last reported
        self.charts = {}          # display name -> when the colour chart on it gives way to its list again
        self.drafts = {}          # key -> (when, what someone typed into a form that could not be accepted)
        self.sent = {}            # the mark of a form that has been accepted -> when, so that it is not accepted twice
        self.status_path = status_path
        self.load_status()
        if not self.displays:
            self.displays[MAIN_DISPLAY] = self.new_display()
        self.terminus = terminus_ok()
        if not self.terminus:
            LOG.warning("this system does not draw Terminus from its pixel shapes, so the screens use DejaVu Sans")

    def days(self, key):
        """A setting that is a number of days, or what it starts as where it is empty or not a number."""
        try:
            return max(0, min(31, int(self.opt.get(key))))
        except (TypeError, ValueError):
            return DEFAULT_OPTIONS[key]

    def style(self):
        """The lettering of the e-paper picture: a key of STYLES."""
        if str(self.opt.get("font") or "").strip().lower().startswith("dejavu") or not self.terminus:
            return "dejavu"
        return "terminus"

    # ---- the displays
    @staticmethod
    def new_display():
        """What a display last reported.

        seen: when it last asked. battery: volts. low: the warning is showing. view: its dashboard.
        power: "usb", "battery", or None if it did not say. charge: "charging", "full" or "".
        wake: what woke it (a key of WAKES). fw: what it can do (13 since display software 1.3), None if older.
        keys: False once its white buttons have switched themselves off. due: when it should ask again.
        """
        return dict(seen=None, battery=None, low=False, view="", power=None, charge="", wake=None, fw=None,
                    keys=None, due=None)

    def load_status(self):
        """What each display last reported, kept so that a restart does not forget it."""
        if not self.status_path:
            return
        old = os.path.join(os.path.dirname(self.status_path), "display.json")      # versions 1.0 and 1.1
        try:
            if os.path.exists(self.status_path):
                with open(self.status_path, encoding="utf-8") as f:
                    saved = json.load(f)
            elif os.path.exists(old):
                with open(old, encoding="utf-8") as f:
                    saved = {MAIN_DISPLAY: json.load(f)}
            else:
                return
            for name, s in saved.items():
                d = self.new_display()
                d["seen"] = dt.datetime.fromisoformat(s["seen"]) if s.get("seen") else None
                d["battery"] = float(s["battery"]) if s.get("battery") is not None else None
                d["low"] = bool(s.get("low"))
                d["view"] = str(s.get("view") or "")
                d["power"] = s.get("power") if s.get("power") in ("usb", "battery") else None
                d["charge"] = str(s.get("charge") or "")
                d["wake"] = s.get("wake") if s.get("wake") in WAKES else None
                d["fw"] = int(s["fw"]) if s.get("fw") else None
                d["keys"] = s.get("keys") if isinstance(s.get("keys"), bool) else None
                d["due"] = dt.datetime.fromisoformat(s["due"]) if s.get("due") else None
                self.displays[name] = d
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
            LOG.warning("could not read the displays' last reports: %s", exc)

    def save_status(self):
        if not self.status_path:
            return
        try:
            tmp = self.status_path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({name: dict(seen=d["seen"].isoformat(timespec="seconds") if d["seen"] else None,
                                      battery=d["battery"], low=d["low"], view=d["view"], power=d["power"],
                                      charge=d["charge"], wake=d["wake"], fw=d["fw"], keys=d["keys"],
                                      due=d["due"].isoformat(timespec="seconds") if d["due"] else None)
                           for name, d in self.displays.items()}, f)
            os.replace(tmp, self.status_path)
        except OSError as exc:
            LOG.warning("could not save %s: %s", self.status_path, exc)

    def checked_in(self, name=MAIN_DISPLAY, volts=None, view="", st=None, bus=None, wake=None, fw=None, keys=None):
        """A display has just asked. Note the time and everything it reported.

        st and bus are its charger chip's status registers 08 and 0A (see power_of).
        """
        with self.store.lock:
            d = self.displays.setdefault(name, self.new_display())
            d["seen"] = dt.datetime.now()
            d["view"] = view
            d["power"], d["charge"] = power_of(st, bus)
            d["wake"], d["fw"], d["keys"] = wake, fw, keys
            if volts is not None:
                d["battery"] = round(volts, 2)
                limit = float(self.opt["low_battery_volts"])
                if d["battery"] < limit:
                    d["low"] = True
                elif d["battery"] >= limit + 0.15:   # a margin, so the warning does not flicker on and off
                    d["low"] = False
            self.save_status()
            return d

    def expect_back(self, name, seconds):
        """Note when a display has been told to ask again."""
        with self.store.lock:
            d = self.displays.get(name)
            if d:
                d["due"] = dt.datetime.now() + dt.timedelta(seconds=seconds or 60)
                self.save_status()

    def check_minutes(self, name):
        """Minutes between one display's checks: one setting on USB power, another on battery.

        A display that does not say how it is powered is treated as running on its battery.
        """
        on_usb = (self.displays.get(name) or {}).get("power") == "usb"
        return max(1, int(self.opt["plugged_minutes" if on_usb else "battery_minutes"]))

    def power_words(self, name):
        """How one display is powered and how often it therefore checks, in a few words."""
        d = self.displays.get(name) or {}
        if d.get("seen") is None:
            return "not yet reported"
        every = "it checks every %d minutes" % self.check_minutes(name)
        if d.get("power") == "usb":
            return "on USB power%s, so %s" % (
                {"charging": " (charging)", "full": " (battery full)"}.get(d.get("charge"), ""), every)
        if d.get("power") == "battery":
            return "on battery, so " + every
        return "not reported, so it is treated as on battery and " + every[3:]

    def green_pages(self, name=None):
        """True where the green button still turns the page: display software before 1.3.

        Given a name, that display. Without one, whether that is so for every display that has checked in.
        """
        def old(d):
            return d.get("seen") is not None and not d.get("fw")
        if name is not None:
            return old(self.displays.get(name) or {})
        seen = [d for n, d in self.displays.items() if d.get("seen") is not None and self.screen(n)["how"] == "esphome"]
        return bool(seen) and all(old(d) for d in seen)

    def display_notes(self, name):
        """Things about one display that someone needs to act on."""
        d = self.displays.get(name) or {}
        label, notes = self.display_label(name), []
        if d.get("seen") is None or self.screen(name)["how"] != "esphome":
            return notes
        if (d.get("fw") or 0) < DISPLAY_SOFTWARE:
            notes.append("%s is running display software from before pack %d.%d. Until the new display software is "
                         "loaded onto it, it cannot say whether it is plugged in (so it checks every %d minutes), "
                         "its white buttons do nothing, and its green button turns the page."
                         % ((label,) + divmod(DISPLAY_SOFTWARE, 10) + (self.check_minutes(name),)))
        elif d.get("power") is None:
            notes.append("%s could not read its charger chip, so it cannot say whether it is plugged in. It is "
                         "treated as running on its battery and checks every %d minutes."
                         % (label, self.check_minutes(name)))
        if d.get("keys") is False:
            notes.append("%s has switched its white buttons off, because they woke it %d times in a row, which "
                         "points to a stuck button. Press its green button once to switch them back on."
                         % (label, WHITE_LIMIT))
        return notes

    def forget_display(self, name):
        with self.store.lock:
            if (self.store.data.get("screens") or {}).pop(name, None) is not None:
                self.store.save()
            self.displays.pop(name, None)
            self.charts.pop(name, None)
            if not self.displays:
                self.displays[MAIN_DISPLAY] = self.new_display()
            self.save_status()

    def display_label(self, name):
        """How a display is named in messages."""
        if len(self.displays) == 1:
            return "The deadline display"
        return "The display \"%s\"" % name

    def office_hours(self, now):
        start = dt.datetime.strptime(self.opt["office_start"], "%H:%M").time()
        end = dt.datetime.strptime(self.opt["office_end"], "%H:%M").time()
        office_day = now.strftime("%a").lower() in [d.lower()[:3] for d in self.opt["office_days"]]
        return office_day and start <= now.time() < end, start, end

    def quiet_since(self, name):
        """If a display has missed its checks, the time it last checked in. Otherwise None.

        Judged only in office hours, once the display has had time to check in that
        day, and only after it has checked in at least once (so not during set-up).
        """
        d = self.displays.get(name) or {}
        seen = d.get("seen")
        now = dt.datetime.now()
        in_hours, start, _ = self.office_hours(now)
        if not in_hours or seen is None:
            return None
        # A display that gets no answer tries again half an hour later. Allow for the check
        # that was due, one more try after it, and a margin.
        grace = dt.timedelta(minutes=2 * RETRY_MINUTES)
        due = d.get("due") or seen + dt.timedelta(minutes=self.check_minutes(name))
        if now - dt.datetime.combine(now.date(), start) < grace or now <= due + grace:
            return None
        return seen

    def quiet_message(self, name):
        since = self.quiet_since(name)
        if not since:
            return ""
        return ("%s has not checked in since %s. It may be showing an old list. Check that it is charged and "
                "within reach of the Wi-Fi, then press its green button."
                % (self.display_label(name), since.strftime("%a %d.%m.%y %H:%M")))

    def battery_message(self, name):
        if not self.displays.get(name, {}).get("low"):
            return ""
        return "%s has a low battery. Charge it with a USB-C cable." % self.display_label(name)

    def warnings(self):
        """Everything a wall screen should warn about: displays that need attention, and overdue deadlines."""
        late = self.counts()["overdue"]
        return self.alerts() + (["%d deadline%s overdue" % (late, " is" if late == 1 else "s are")] if late else [])

    def page_due(self, page):
        """Whether a custom page should be on show now."""
        when = page.get("when")
        if when == "warnings":
            return bool(self.warnings())
        if when == "overdue":
            return self.counts()["overdue"] > 0
        return True

    def alerts(self):
        return [m for name in sorted(self.displays) for m in (self.quiet_message(name), self.battery_message(name)) if m]

    def now(self):
        n = dt.datetime.now()
        if self.fixed_today:
            n = dt.datetime.combine(self.fixed_today, n.time())
        return n

    def can_edit(self, user):
        editors = [e.strip().lower() for e in self.opt["editors"] if e.strip()]
        return not editors or (user or "").strip().lower() in editors

    # ---- a form that could not be accepted
    def keep_draft(self, draft):
        """Hold what someone typed, so that the page can show it again for correcting. Returns its key.

        Held in memory only, for DRAFT_SECONDS: nothing typed into a refused form reaches the list.
        """
        with self.store.lock:
            now = time.time()
            for key in [k for k, (at, _) in self.drafts.items() if now - at > DRAFT_SECONDS]:
                del self.drafts[key]
            while len(self.drafts) >= DRAFT_LIMIT:
                del self.drafts[min(self.drafts, key=lambda k: self.drafts[k][0])]
            key = secrets.token_urlsafe(9)
            self.drafts[key] = (now, draft)
            return key

    def draft(self, key):
        with self.store.lock:
            held = self.drafts.get(key or "")
            return held[1] if held and time.time() - held[0] <= DRAFT_SECONDS else None

    def accepted(self, mark, now_too=False):
        """Whether the form carrying this mark was accepted before. now_too: note that it has been.

        Each form that adds several deadlines carries a mark of its own, so that the same form sent
        twice, by a double click or by going back and sending again, adds its deadlines once.
        """
        with self.store.lock:
            now = time.time()
            for old in [m for m, at in self.sent.items() if now - at > DRAFT_SECONDS]:
                del self.sent[old]
            before = bool(mark) and mark in self.sent
            if now_too and mark:
                while len(self.sent) >= 20 * DRAFT_LIMIT:
                    del self.sent[min(self.sent, key=self.sent.get)]
                self.sent[mark] = now
            return before

    # ---- the colour chart
    def chart_until(self, name):
        """When the colour chart on a display ends, or None while the display shows its list.

        The chart is kept in memory only, so restarting the app also brings every list back.
        """
        with self.store.lock:
            until = self.charts.get(name)
            if until and until <= dt.datetime.now():
                del self.charts[name]
                until = None
            return until

    def show_chart(self, name, on=True):
        """Put the colour chart on a display for CHART_MINUTES, or take it off. Returns when it ends."""
        with self.store.lock:
            self.charts.pop(name, None)
            if on:
                self.charts[name] = dt.datetime.now().replace(microsecond=0) + dt.timedelta(minutes=CHART_MINUTES)
            return self.charts.get(name)

    @staticmethod
    def chart_wait(screen, wait):
        """How long a display showing the colour chart should sleep: no longer than the chart lasts,
        so that it wakes and fetches its list again without anyone pressing a button."""
        until = screen.get("chart")
        if not until or not wait:
            return wait
        return max(60, min(wait, int((until - dt.datetime.now()).total_seconds()) + 30))

    def e_paper(self):
        """The names of the displays that are sent a picture: every screen but the web ones."""
        with self.store.lock:
            names = set(self.displays) | set(self.store.data.get("screens") or {})
        return sorted((n for n in names if self.screen(n)["how"] != "web"), key=lambda n: (n != MAIN_DISPLAY, n))

    # ---- what a screen shows
    def screen(self, name, asked=None):
        """The settings of the screen with this name. One never set up is a reTerminal E1002.

        asked: the dashboard the display itself asks for, which counts where none is chosen for it
        on the Screens page (left out: what it asked for last time). Three things are added:
        "shows", the dashboard it shows ("" for every deadline), "title", the name in its top bar,
        and "chart", when the colour chart on it ends (None while it shows its list).
        """
        with self.store.lock:
            screen = screen_of((self.store.data.get("screens") or {}).get(name))
            if asked is None:
                asked = (self.displays.get(name) or {}).get("view") or ""
            screen["chart"] = self.chart_until(name) if screen["how"] != "web" else None
        screen["shows"] = asked if screen["dash"] is None else screen["dash"]
        screen["title"] = default_title(name, screen["shows"]) if screen["label"] is None else screen["label"]
        return screen

    def turns(self, name):
        """How a screen's pages are turned: "white" buttons, the "green" button, or "none" at all."""
        if self.screen(name)["how"] != "esphome":
            return "none"
        return "green" if self.green_pages(name) else "white"

    def view(self, dash="", low=False, screen=None):
        """The deadlines for one screen: every live deadline, or those of one dashboard's types."""
        with self.store.lock:
            today = self.now().date()
            week_days, next_days = self.days("this_week_days"), self.days("next_week_days")
            tomorrow = next_working_day(today, self.opt.get("office_days"))
            tabs = {band: ink_of(colour) for band, colour in self.store.tabs().items()}
            line = max(1, min(4, int(self.opt["tag_outline"])))
            style = self.style()
            screen = screen or screen_of()
            height = (screen["h"] // screen["scale"]) or H
            shape = [screen["w"], screen["h"], screen["inks"], screen["scale"], screen["turn"],
                     screen.get("title") or ""]
            if screen.get("chart"):
                # the colour chart in place of the list: one page, and a version of its own so that the
                # display fetches it, and fetches the list again when the chart ends
                until = screen["chart"]
                mark = "colour chart %s %s %s %s" % (until.isoformat(), line, style, shape[:5])
                return dict(chart=True, until=until, today=today, week_days=week_days, next_days=next_days,
                            tomorrow=tomorrow, tabs=tabs, types={}, pages=[[]], rows=[],
                            dash=dash, tag_outline=line, style=style, screen=screen, title="", missing=False,
                            battery_low=bool(low), updated=self.now(), version=zlib.crc32(mark.encode()) or 1)
            key = "%s|%s" % (dash, shape)
            types = {}
            for t in self.store.data["types"]:
                fill, edge = tag_colours(t)
                types[t["name"]] = (ink_of(fill), ink_of(edge), t["label"] or t["name"])
            board = self.store.dashboard(dash) if dash else None
            missing = bool(dash) and board is None
            title = board["name"] if board else ""
            wanted = set(board["types"]) if board else None
            rows = [dict(date=dt.date.fromisoformat(i["date"]), ref=i["ref"], text=i["text"], type=i["type"],
                         orig=dt.date.fromisoformat(i["orig"]) if i.get("orig") else None, id=i["id"])
                    for i in self.store.live() if not missing and (wanted is None or i["type"] in wanted)]
            pages = paginate(rows, today, week_days, footer=False, height=height, tomorrow=tomorrow)
            if len(pages) > 1:
                pages = paginate(rows, today, week_days, footer=True, height=height, tomorrow=tomorrow)
            held = json.dumps([today.isoformat(), tomorrow.isoformat(), week_days, next_days, dash, title, missing,
                               line, style, shape,
                               [tabs[band] for band in BANDS],
                               [[r["date"].isoformat(), r["ref"], r["text"], r["type"],
                                 r["orig"].isoformat() if r["orig"] else "", list(types.get(r["type"], ()))]
                                for r in rows]])
            if self.changed.get(key, ("", None))[0] != held:
                self.changed[key] = (held, self.now())
            return dict(today=today, tomorrow=tomorrow, week_days=week_days, next_days=next_days, types=types,
                        pages=pages,
                        rows=rows, dash=dash, tag_outline=line, style=style, screen=screen, tabs=tabs,
                        title=title, missing=missing, battery_low=bool(low), updated=self.changed[key][1],
                        version=zlib.crc32((held + ("low" if low else "")).encode()) or 1)

    def sleep_seconds(self, name=MAIN_DISPLAY, page=1):
        """How long a display should sleep before it asks again (0 = stay awake).

        In office hours that is its check interval, which depends on how it is powered.
        Outside them it sleeps until the next first check of the day. A display showing a
        later page is woken sooner, so that it goes back to page 1.
        """
        if self.opt.get("keep_display_awake"):
            return 0
        now = self.now()
        in_hours, start, end = self.office_hours(now)
        wait = None
        if in_hours:
            nxt = now + dt.timedelta(minutes=self.check_minutes(name))
            if nxt.time() < end and nxt.date() == now.date():
                wait = max(60, int((nxt - now).total_seconds()))
        if wait is None:
            first = dt.datetime.combine(now.date(), start)
            if now >= first:
                first += dt.timedelta(days=1)
            wait = max(60, min(86400, int((first - now).total_seconds())))
        return min(wait, PAGE_BACK_SECONDS) if page > 1 else wait

    @staticmethod
    def page_to_show(pages, version, shown, had, turn, wake):
        """Which page a display should show now.

        pages: how many there are. version: the list as it stands. shown: the page on the screen.
        had: the list version on the screen. turn: pages to move, from the white buttons.
        wake: what woke the display. A display with software before 1.3 sends no "had" and
        decides for itself, so "shown" is then the page it has chosen.
        """
        if had is None:
            return shown if 1 <= shown <= pages else 1
        if had != version or wake in (0, 1) or not 1 <= shown <= pages:
            return 1                     # a changed list, a routine check or a fresh start: page 1
        return (shown - 1 + turn) % pages + 1

    def png(self, page, palette, dash="", low=False, green_pages=False, screen=None, turns=None, bits=24):
        """One page as a PNG file. bits=1 gives the one-bit file a black-and-white device wants."""
        buf = io.BytesIO()
        screen = screen or screen_of()
        if not screen["w"]:
            screen = dict(screen_of(), dash=screen.get("dash"), title=screen.get("title", ""))
        v = dict(self.view(dash, low, screen), green_pages=green_pages)
        if turns:
            v["turns"] = turns
        img = draw_page(v, page, palette, screen)
        if bits == 1:
            img = img.convert("L").point(lambda p: 255 if p >= 128 else 0).convert("1", dither=Image.Dither.NONE)
        # the full-colour file is written exactly as before 1.5, so a display's software reads it as it always has
        img.save(buf, "PNG", optimize=(bits == 1))
        return buf.getvalue()

    def trmnl_screen(self, mac, model="", width=None, height=None):
        """The screen of a TRMNL device, set up the first time the device calls. Returns its name, or None."""
        tail = re.sub(r"[^0-9a-f]", "", (mac or "").lower())[-6:]
        if len(tail) < 6:
            return None
        name = "trmnl-" + tail
        with self.store.lock:
            screens = self.store.data.setdefault("screens", {})
            mine = screens.get(name)
            if mine is None:
                if len([k for k in screens if k.startswith("trmnl-")]) >= 20:
                    return None                       # a limit, so that stray requests cannot fill the list
                big = str(model or "").strip().lower() == "x" or (width or 0) > 1000
                mine = screens[name] = dict(kind="trmnl_x" if big else "trmnl", dash="", key=secrets.token_hex(16),
                                            mac=str(mac)[:40])
                self.store.note(SYSTEM, "A TRMNL device has registered itself as the screen %s" % name)
            if (width and height and MIN_W <= width <= 4000 and MIN_H <= height <= 4000
                    and (mine.get("w"), mine.get("h")) != (width, height)):
                mine.update(w=width, h=height, sized=True)
                self.store.save()
        return name

    def trmnl_answer(self, name, volts, host):
        """What a TRMNL device is told when it asks what to show: the fields its firmware reads."""
        with self.store.lock:
            screen = self.screen(name)
            dash = screen["dash"] or ""
            d = self.checked_in(name, volts, dash)
            v = self.view(dash, d["low"], screen)
            wait = self.chart_wait(screen, self.sleep_seconds(name, 1) or self.check_minutes(name) * 60)
            self.expect_back(name, wait)
            if d.get("shown", (None, 0))[0] != v["version"]:
                d["shown"] = (v["version"], int(time.time()))      # the file name changes only with the picture
            filename = "screen-%s-%d" % (name[-6:], d["shown"][1])
        return dict(status=0, image_url="http://%s/trmnl/%s/%s.png" % (host, name, filename), filename=filename,
                    refresh_rate=int(wait), reset_firmware=False, update_firmware=False, firmware_url=None,
                    special_function="none")

    def counts(self, dash=""):
        v = self.view(dash)
        tiers = [tier_of(r["date"], v["today"], v["week_days"], v["next_days"], v["tomorrow"]) for r in v["rows"]]
        overdue = sum(1 for r in v["rows"] if r["date"] < v["today"])
        return dict(live=len(v["rows"]), overdue=overdue, today=tiers.count("today") - overdue,
                    tomorrow=tiers.count("tomorrow"), this_week=tiers.count("week"),
                    next_week=tiers.count("next"), pages=len(v["pages"]))


# ---------------------------------------------------------------------- Excel
def import_workbook(board, user, data, filename):
    """Add the rows of an uploaded workbook. Returns (worked, message).

    Importing only adds: nothing already in the list is changed or removed, so an
    old copy of the workbook can never undo a later change made on the page.
    """
    from openpyxl import load_workbook
    store = board.store
    try:
        wb = load_workbook(io.BytesIO(data), data_only=True, read_only=True)
    except Exception:
        return False, ("That file could not be read. Choose an Excel workbook (.xlsx) laid out like the blank "
                       "workbook on this page.")
    try:
        if "Deadlines" not in wb.sheetnames:
            return False, "That workbook has no sheet called Deadlines, so nothing was imported."
        with store.lock:
            names = set(store.type_names())
            alias = {k: v for k, v in (store.data.get("renamed") or {}).items() if v in names}
            if "Types" in wb.sheetnames:
                # Since 1.4 the sheet has Background and Outline columns. Before, it had one Screen colour.
                sheet = list(wb["Types"].iter_rows(min_row=1, max_col=5, values_only=True))
                two = any(str(c or "").strip().lower() == "background" for c in (sheet[0] if sheet else ()))
                for row in sheet[1:]:
                    cells = [str(c).strip() if c is not None else "" for c in (list(row) + [None] * 5)[:5]]
                    if two:
                        name, family, label = cells[0][:40], cells[1], cells[4]
                        fill, edge = tag_colours(dict(fill=cells[2].capitalize(), edge=cells[3].capitalize()))
                    else:
                        name, family, label = cells[0][:40], cells[1], cells[3]
                        fill, edge = tag_colours(dict(colour=cells[2]))
                    if name and name not in names and name not in alias:
                        store.data["types"].append(new_type(name, family[:40] or "Other", fill, edge,
                                                            (label or name)[:13]))
                        names.add(name)
            live = [i for i in store.data["items"] if not i.get("done")]
            have = {(i["date"], i["ref"], i["text"], i["type"]) for i in live}
            alike = {(i["ref"].lower(), i["text"].lower()) for i in live}
            added, skipped, trials, bad, other, twins = 0, 0, 0, [], [], []
            for n, cells in enumerate(wb["Deadlines"].iter_rows(min_row=2, max_col=6, values_only=True), start=2):
                cells = (list(cells) + [None] * 6)[:6]
                if all(c is None or str(c).strip() == "" for c in cells):
                    continue
                if str(cells[5] or "").strip().lower() in ("yes", "y", "true", "done", "x"):
                    continue
                date = cells[0].date() if isinstance(cells[0], dt.datetime) else cells[0]
                orig = cells[4].date() if isinstance(cells[4], dt.datetime) else cells[4]
                ref = ("%.3f" % cells[1]) if isinstance(cells[1], float) else str(cells[1] or "").strip()
                ref, text = ref[:20], str(cells[2] or "").strip()[:60]
                type_name = str(cells[3] or "").strip()
                if not isinstance(date, dt.date) or not ref or not text:
                    bad.append(n)
                    continue
                type_name = type_name if type_name in names else alias.get(type_name, type_name)
                if type_name not in names:
                    type_name = "Other" if "Other" in names else store.type_names()[0]
                    other.append(n)
                if (date.isoformat(), ref, text, type_name) in have:
                    skipped += 1
                    continue
                if (ref.lower(), text.lower()) in alike:
                    twins.append("%s %s" % (ref, text))
                store.add(user, date, ref, text, type_name, orig if isinstance(orig, dt.date) else None, quiet=True)
                have.add((date.isoformat(), ref, text, type_name))
                alike.add((ref.lower(), text.lower()))
                added += 1
                trials += 1 if store.trial_type(type_name) else 0

            def rows(numbers):
                return "row%s %s" % ("" if len(numbers) == 1 else "s", ", ".join(map(str, numbers)))

            msg = "Imported %d deadline%s from %s" % (added, "" if added == 1 else "s", filename)
            if skipped:
                msg += ", left out %d already in the list" % skipped
            msg += "."
            if bad:
                msg += " NOT imported, add by hand: workbook %s (a date, case ref or deadline is missing)." % rows(bad)
            if other:
                msg += " Filed under Other because the type is not in the list: workbook %s." % rows(other)
            if twins:
                msg += (" Check for a double entry: the list already held a deadline with the same case ref and "
                        "wording as %s." % "; ".join(twins[:8]))
            if trials:
                msg += " No hearing fee deadlines were added for the %d trial%s imported." % (
                    trials, "" if trials == 1 else "s")
            store.note(user, msg)
            return True, msg
    finally:
        wb.close()


def export_workbook(board, user, blank=False):
    """The list as a workbook in the layout the import reads. Returns (file name, bytes)."""
    import workbook
    store = board.store

    def d(text):
        return dt.date.fromisoformat(text) if text else None

    with store.lock:
        types = [dict(t) for t in store.data["types"]]
        now = dt.datetime.now()
        # what the workbook needs to find the next working day for itself, as the screens do
        more = dict(next_days=board.days("next_week_days"), office_days=sorted(working_days(board.opt.get("office_days"))),
                    holidays=bank_holidays(now.year))
        if blank:
            return "Deadlines blank.xlsx", workbook.build(types, board.days("this_week_days"), **more)
        live = [dict(date=d(i["date"]), ref=i["ref"], text=i["text"], type=i["type"], orig=d(i.get("orig")))
                for i in store.live()]
        done = [(d(i["date"]), i["ref"], i["text"], i["type"], d(i.get("orig")),
                 (i.get("done_at") or "").replace("T", " "), i.get("done_by"))
                for i in sorted((i for i in store.data["items"] if i.get("done")),
                                key=lambda i: i.get("done_at") or "", reverse=True)]
        name = "Deadlines %s.xlsx" % now.strftime("%Y-%m-%d %H%M")
        data = workbook.build(types, board.days("this_week_days"), live, done, now, **more)
        store.note(user, "Downloaded the list as %s (%d live, %d completed)" % (name, len(live), len(done)))
    return name, data


# ------------------------------------------------------- Home Assistant status
LINK = dict(ok=None, lock=threading.Lock())
NOTICES = {}                 # notice key -> (message, when sent) while showing, False once cleared
SENT = set()                 # the entities Home Assistant has been given since the app started
SQUARE = {"red": "\U0001F7E5", "black": "⬛", "blue": "\U0001F7E6", "green": "\U0001F7E9",
          "yellow": "\U0001F7E8", "paper": "⬜",
          # mixed colours: the square nearest to them, as the card has only these few
          "gold": "\U0001F7E8", "amber": "\U0001F7E7", "orange": "\U0001F7E7", "pink": "\U0001F7E5",
          "purple": "\U0001F7EA", "light blue": "\U0001F7E6",
          "light green": "\U0001F7E9", "lime": "\U0001F7E9", "teal": "\U0001F7E6", "grey": "▩",
          "brown": "\U0001F7EB", "maroon": "\U0001F7EB", "navy": "\U0001F7E6", "dark green": "\U0001F7E9",
          "olive": "\U0001F7EB", "cream": "\U0001F7E8"}
CARD_ROWS = 30


def ha_call(method, path, payload=None):
    req = urllib.request.Request(
        HA_URL + path, method=method, data=None if payload is None else json.dumps(payload).encode(),
        headers={"Authorization": "Bearer " + container_env("SUPERVISOR_TOKEN"), "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=5) as resp:
        resp.read()


def ha_post(path, payload):
    ha_call("POST", path, payload)


def ha_forget(entity):
    try:
        ha_call("DELETE", "/states/" + entity)
    except urllib.error.HTTPError as exc:
        if exc.code != 404:
            raise


def set_notice(key, message, repeat):
    """Show, repeat or clear a notice in Home Assistant's Notifications."""
    notice_id = "deadline_board_" + key
    last = NOTICES.get(key)
    now = time.monotonic()
    if message:
        if not last or last[0] != message or now - last[1] >= repeat:
            ha_post("/services/persistent_notification/create",
                    dict(notification_id=notice_id, title="Deadline display", message=message))
            NOTICES[key] = (message, now)
            LOG.warning("notice: %s", message)
    elif last is not False:
        ha_post("/services/persistent_notification/dismiss", dict(notification_id=notice_id))
        NOTICES[key] = False


def display_slug(name):
    """The start of a display's entity names. The first display keeps the names it has always had."""
    s = slug(name, 40)
    return s if s.startswith("deadline_display") else "deadline_display_" + s


def md(text):
    """Text made safe to sit in a cell of a Markdown table."""
    out = str(text or "").replace("\\", "\\\\")
    for ch in "|*_`[]~#":
        out = out.replace(ch, "\\" + ch)
    return out.replace("<", "&lt;").replace(">", "&gt;").replace("\n", " ")


def card_markdown(view):
    """One screen's deadlines as a table for a Markdown card on a Home Assistant dashboard."""
    if view["missing"]:
        return "This dashboard is no longer in the Deadline board app."
    rows, today = view["rows"], view["today"]
    tabs = view.get("tabs") or {band: ink_of(colour) for band, colour in TAB_DEFAULTS.items()}
    if not rows:
        return "No deadlines of these types." if view["title"] else "No deadlines in the list."
    lines = ["| | Date | Case ref | Deadline | Type |", "|:-:|:--|:--|:--|:--|"]
    for r in rows[:CARD_ROWS]:
        tier = tier_of(r["date"], today, view["week_days"], view.get("next_days", 0), view.get("tomorrow"))
        late = r["date"] < today
        date = "Today" if r["date"] == today else r["date"].strftime("%a %d.%m.%y") + (" overdue" if late else "")
        text = md(r["text"])
        cells = [date, md(r["ref"]), text]
        if tier in ("today", "tomorrow"):
            cells = ["**%s**" % c for c in cells]
        if r["orig"]:
            cells[2] += " *(was %s)*" % r["orig"].strftime("%d.%m.%y")
        fill, edge = view["types"].get(r["type"], ("paper", "black", ""))[:2]
        # one square for the tag's background, and a second for its outline where that is a different colour
        squares = SQUARE[fill] + (SQUARE[edge] if edge != fill and (fill, edge) != ("paper", "black") else "")
        lines.append("| %s | %s | %s %s |" % (
            SQUARE.get(tabs.get(tier), ""), " | ".join(cells), squares, md(r["type"])))
    if len(rows) > CARD_ROWS:
        lines.append("| | | | *and %d more on the Deadlines page* | |" % (len(rows) - CARD_ROWS))
    return "\n".join(lines)


def gather_states(board):
    """Everything Home Assistant is told: entity -> (state, attributes), and notice key -> (message, repeat)."""
    states, notices = {}, {}
    with board.store.lock:
        c = board.counts()
        states["sensor.deadline_board_live_deadlines"] = (c["live"], dict(
            friendly_name="Deadline board live deadlines", overdue=c["overdue"], due_today=c["today"],
            next_working_day=c["tomorrow"], this_week=c["this_week"], next_week=c["next_week"],
            icon="mdi:calendar-clock", card=card_markdown(board.view())))
        states["sensor.deadline_board_overdue"] = (c["overdue"], dict(
            friendly_name="Deadline board overdue", icon="mdi:calendar-alert"))
        for dash in board.store.data["dashboards"]:
            c = board.counts(dash["key"])
            states["sensor.deadline_dashboard_" + dash["key"]] = (c["live"], dict(
                friendly_name="Deadlines: " + dash["name"], overdue=c["overdue"], due_today=c["today"],
                next_working_day=c["tomorrow"], this_week=c["this_week"], next_week=c["next_week"],
                types=", ".join(dash["types"]), icon="mdi:calendar-filter",
                card=card_markdown(board.view(dash["key"]))))
        for name in sorted(board.displays):
            d = board.displays[name]
            entity = display_slug(name)
            label = "Deadline display" if name == MAIN_DISPLAY else "Deadline display " + name
            quiet = board.quiet_message(name)
            states["sensor.%s_battery" % entity] = (
                d["battery"] if d["battery"] is not None else "unknown",
                dict(friendly_name=label + " battery", unit_of_measurement="V", device_class="voltage"))
            states["binary_sensor.%s_battery_low" % entity] = (
                "on" if d["low"] else "off", dict(friendly_name=label + " battery low", device_class="battery"))
            states["binary_sensor.%s_plugged_in" % entity] = (
                {"usb": "on", "battery": "off"}.get(d["power"], "unknown"),
                dict(friendly_name=label + " plugged in", device_class="plug"))
            states["binary_sensor.%s_quiet" % entity] = (
                "on" if quiet else "off",
                dict(friendly_name=label + " has stopped checking in", device_class="problem"))
            states["sensor.%s_last_check" % entity] = (
                d["seen"].astimezone().isoformat() if d["seen"] else "unknown",
                dict(friendly_name=label + " last check", device_class="timestamp"))
            suffix = "" if name == MAIN_DISPLAY else "_" + entity
            notices["quiet" + suffix] = (quiet, 1800)
            notices["battery" + suffix] = (board.battery_message(name), 86400)
    return states, notices


def push_states(board):
    """Publish status entities and notices to Home Assistant (best effort)."""
    global SENT
    if not container_env("SUPERVISOR_TOKEN"):
        if LINK["ok"] is None:
            LINK["ok"] = False
            LOG.warning("no link to Home Assistant: status entities and notices are switched off")
        return
    with LINK["lock"]:
        try:
            states, notices = gather_states(board)
            for entity, (state, attrs) in states.items():
                ha_post("/states/" + entity, dict(state=state, attributes=attrs))
            for entity in SENT - set(states):           # a dashboard or display that has since been removed
                ha_forget(entity)
            SENT = set(states)
            for key, (message, repeat) in notices.items():
                set_notice(key, message, repeat)
            for key in [k for k in NOTICES if k not in notices]:
                set_notice(key, "", 0)
                del NOTICES[key]
            if LINK["ok"] is not True:
                LINK["ok"] = True
                LOG.info("status entities and notices are being sent to Home Assistant")
        except Exception as exc:
            if LINK["ok"] is not False:
                LINK["ok"] = False
                LOG.warning("could not reach Home Assistant, will keep trying: %s", exc)


def push_soon(board):
    threading.Thread(target=push_states, args=(board,), daemon=True).start()


def push_forever(board):
    stop = threading.Event()
    while not stop.wait(60):
        push_states(board)


# ------------------------------------------------------------ display address
TV_PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title>
<style>
html,body{height:100%;margin:0}
body{background:#edede8;color:#1c1c1c;font-family:Arial,Helvetica,sans-serif;font-weight:bold;overflow:hidden}
#bar{position:absolute;left:0;right:0;top:0;height:8vh;background:#1c1c1c;color:#fff;line-height:8vh;
 white-space:nowrap;overflow:hidden}
#date{position:absolute;left:2vw;font-size:4.6vh}
#name{position:absolute;left:34vw;right:22vw;text-align:center;font-size:4vh;overflow:hidden;text-overflow:ellipsis}
#clock{position:absolute;right:2vw;font-size:3.4vh}
#lost{position:absolute;left:0;right:0;top:8vh;z-index:2;display:none;background:#b4281e;color:#fff;
 font-size:3.6vh;line-height:7vh;text-align:center}
#list{position:absolute;left:0;right:0;top:8vh;bottom:5vh;overflow:hidden}
#foot{position:absolute;left:0;right:0;bottom:0;height:5vh;line-height:4.6vh;font-size:2.6vh;
 border-top:0.4vh solid #1c1c1c;padding:0 2vw;box-sizing:border-box;text-align:right;background:#edede8}
.row{position:relative;display:-webkit-flex;display:flex;-webkit-align-items:center;align-items:center;
 border-bottom:1px dotted #1c1c1c;white-space:nowrap;box-sizing:border-box;padding:0 1.2vw 0 2.6vw}
.row span{display:block;overflow:hidden;text-overflow:ellipsis}
.tab{position:absolute;left:0;top:0;bottom:0;width:1.3vw}
.today,.tomorrow{font-size:5.2vh;height:9.6vh}.week{font-size:4.1vh;height:7.6vh}
.next,.later{font-size:3.5vh;height:6.4vh}.tomorrow .d{font-size:.8em}
.d{-webkit-flex:0 0 13.5vw;flex:0 0 13.5vw}.r{-webkit-flex:0 0 17vw;flex:0 0 17vw}
.d{flex-basis:max(13.5vw,22vh)}.r{flex-basis:max(17vw,30vh)}
.t{-webkit-flex:1 1 auto;flex:1 1 auto;min-width:0}
.w{-webkit-flex:0 0 auto;flex:0 0 auto;font-size:.7em;padding:0 1.2vw}
.g{-webkit-flex:0 0 15vw;flex:0 0 15vw;text-align:center;font-size:.7em;line-height:1.9em;
 border:.35vh solid #1c1c1c;box-sizing:border-box}
.late{color:#b4281e}
.say{position:absolute;left:0;right:0;top:36%;text-align:center;font-size:5vh}
</style></head><body>
<div id="bar"><span id="date"></span><span id="name"></span><span id="clock"></span></div>
<div id="lost"></div><div id="list"><div class="say">This page needs JavaScript to be switched on.</div></div>
<div id="foot"></div>
<script>
(function () {
  // lead: the seconds the first page stays. turn: the seconds each page after it stays.
  // follow: take both from the app as they are set there. hold: see onward.
  var first = __DATA__, source = "__SOURCE__", every = __EVERY__, turn = __TURN__, lead = __LEAD__;
  var follow = __FOLLOW__, hold = __HOLD__;
  var list = document.getElementById("list"), opened = new Date().getTime();
  var page = 0, pages = 1, count = 0, fails = 0, lastTime = first.time, updated = first.updated;
  var INK = __INKS__;

  function put(id, text) {
    var e = document.getElementById(id);
    while (e.firstChild) { e.removeChild(e.firstChild); }
    e.appendChild(document.createTextNode(text));
  }
  function el(cls, text) {
    var e = document.createElement(cls === "row" ? "div" : "span");
    e.className = cls;
    if (text !== undefined) { e.appendChild(document.createTextNode(text)); }
    return e;
  }
  function say(text) {
    var e = document.createElement("div");
    e.className = "say";
    e.appendChild(document.createTextNode(text));
    list.appendChild(e);
  }
  function draw(data) {
    var i, r, row, tab, tag;
    put("date", data.date);
    put("name", data.title ? data.title + " only" : "");
    put("clock", data.time);
    lastTime = data.time;
    updated = data.updated;
    count = data.rows.length;
    while (list.firstChild) { list.removeChild(list.firstChild); }
    if (data.missing) { say("This screen is set to a dashboard that is not in the app: " + data.dash); }
    else if (!count) { say(data.title ? "No deadlines of these types" : "No deadlines in the list"); }
    for (i = 0; i < count; i++) {
      r = data.rows[i];
      row = el("row");
      row.className = "row " + r.tier;
      if (data.tabs && data.tabs[r.tier]) {
        tab = el("tab");
        tab.style.background = INK[data.tabs[r.tier]] || INK.red;
        row.appendChild(tab);
      }
      row.appendChild(el("d" + (r.late ? " late" : ""), r.date));
      row.appendChild(el("r", r.ref));
      row.appendChild(el("t", r.text));
      if (r.was) { row.appendChild(el("w", r.was)); }
      tag = el("g", r.label);
      tag.style.background = INK[r.fill] || INK.paper;
      tag.style.borderColor = INK[r.edge] || INK.black;
      tag.style.color = r.white ? INK.paper : INK.black;
      row.appendChild(tag);
      list.appendChild(row);
    }
    layout();
  }
  function layout() {
    var rows = list.children, room = list.clientHeight, used = 0, p = 0, i, h;
    for (i = 0; i < rows.length; i++) { rows[i].style.display = ""; }
    for (i = 0; i < rows.length; i++) {
      h = rows[i].offsetHeight;
      if (used + h > room && used > 0) { p++; used = 0; }
      rows[i].setAttribute("data-page", p);
      used += h;
    }
    pages = p + 1;
    if (page >= pages) { page = 0; }
    show();
    if (window.parent && window.parent !== window) {
      // shown inside a rotating screen: say how many pages there are, so that all of them get their turn
      try { window.parent.postMessage({deadlineBoard: 1, pages: pages}, "*"); } catch (e) { }
    }
  }
  function show() {
    var rows = list.children, i, words;
    for (i = 0; i < rows.length; i++) {
      rows[i].style.display = (pages === 1 || String(page) === rows[i].getAttribute("data-page")) ? "" : "none";
    }
    words = count + (count === 1 ? " deadline" : " deadlines") + ".  List last changed " + updated + ".";
    if (pages > 1) { words = "Page " + (page + 1) + " of " + pages + ".  " + words; }
    put("foot", words);
  }
  function lost(on) {
    var e = document.getElementById("lost");
    if (on) { put("lost", "NO CONTACT WITH HOME ASSISTANT since " + lastTime + ". This list may be out of date."); }
    if ((e.style.display === "block") === on) { return; }
    e.style.display = on ? "block" : "none";
    list.style.top = on ? "15vh" : "8vh";
    layout();
  }
  function failed() {
    fails++;
    if (fails >= 3) { lost(true); }
  }
  function load() {
    var x = new XMLHttpRequest(), done = false;
    x.open("GET", source + "t=" + new Date().getTime(), true);
    x.timeout = 20000;
    x.onreadystatechange = function () {
      var data;
      if (x.readyState !== 4 || done) { return; }
      done = true;
      if (x.status !== 200) { failed(); return; }
      try { data = JSON.parse(x.responseText); } catch (e) { failed(); return; }
      fails = 0;
      lost(false);
      if (new Date().getTime() - opened > 6 * 3600 * 1000 || data.app !== first.app) {
        window.location.reload();          // a fresh page every six hours, and at once after the app is updated
        return;
      }
      if (follow && data.times) {          // the times set on the Screens page, from the next page on
        lead = data.times[0];
        turn = data.times[1];
      }
      draw(data);
    };
    x.send();
  }
  function wait() {
    // the page now on the screen stays for its time: the first page has a time of its own
    setTimeout(function () { onward(false); }, (page === 0 ? lead : turn) * 1000);
  }
  function onward(anyway) {
    if (pages > 1) {
      if (hold && !anyway && page === pages - 1) {
        // Inside a rotating screen the last page stays up until the next screen takes over, so that
        // the first page does not come back for a moment. If nothing takes over, the pages go round.
        setTimeout(function () { onward(true); }, 15000);
        return;
      }
      page = (page + 1) % pages;
      show();
    }
    wait();
  }
  draw(first);
  window.onresize = layout;
  setInterval(load, every * 1000);
  wait();
}());
</script></body></html>
"""


SHOW_PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Deadline board</title>
<style>
html,body{height:100%;margin:0;background:#edede8;overflow:hidden}
iframe{position:absolute;left:0;top:0;width:100%;height:100%;border:0}
#say{position:absolute;left:0;right:0;top:40%;text-align:center;font:bold 5vh Arial,Helvetica,sans-serif;color:#1c1c1c}
</style></head><body>
<div id="say">Loading the screens</div>
<iframe id="a" title="screen"></iframe><iframe id="b" title="screen" style="visibility:hidden"></iframe>
<script>
(function () {
  var plan = __PLAN__, source = "__SOURCE__";
  var at = -1, front = "", frontAt = 0, since = 0, timer = null, stay = plan.seconds, pagesOf = {};

  function frame(id) { return document.getElementById(id); }
  function later(fn, seconds) { clearTimeout(timer); timer = setTimeout(fn, seconds * 1000); }
  function whole(id) {
    // How long the screen now in front stays. The first page of the first screen has a time of its
    // own; every page after it, of a long list or of another screen, has the other.
    return (frontAt === 0 ? (plan.first || plan.seconds) : plan.seconds) + ((pagesOf[id] || 1) - 1) * plan.seconds;
  }
  function show(id) {
    var other = id === "a" ? "b" : "a";
    if (front === id) { return; }
    frame(id).style.visibility = "visible";
    frame(other).style.visibility = "hidden";
    front = id;
    frontAt = at;
    since = new Date().getTime();
    document.getElementById("say").style.display = "none";
    stay = whole(id);
    later(next, stay);
  }
  function next() {
    var back = front === "a" ? "b" : "a", url;
    at = (at + 1) % plan.items.length;
    url = plan.items[at];
    if (plan.items.length === 1 && front && frame(front).getAttribute("data-url") === url) {
      later(next, plan.seconds);               // one screen only: it keeps itself fresh
      return;
    }
    pagesOf[back] = 1;
    frame(back).setAttribute("data-url", url);
    frame(back).onload = function () { show(back); };
    frame(back).src = url + (url.indexOf("?") < 0 ? "?" : "&") + "frame=1&t=" + new Date().getTime();
    later(function () { show(back); }, 8);     // shown anyway if it is slow to load
  }
  window.onmessage = function (e) {
    // a long list says how many pages it has, and is given the time to show them all
    var id = e.source === frame("a").contentWindow ? "a" : (e.source === frame("b").contentWindow ? "b" : "");
    var d = e.data;
    if (!id || !d || !d.deadlineBoard) { return; }
    pagesOf[id] = d.pages > 1 ? d.pages : 1;
    if (id === front && whole(id) > stay) {
      // more pages than it had when it came to the front: it is given the time for them, counted
      // from when it came to the front, so that its last page still has its own time and no more
      stay = whole(id);
      later(next, Math.max(1, stay - (new Date().getTime() - since) / 1000));
    }
  };
  function refresh() {
    var x = new XMLHttpRequest();
    x.open("GET", source + "t=" + new Date().getTime(), true);
    x.timeout = 20000;
    x.onreadystatechange = function () {
      var data;
      if (x.readyState !== 4 || x.status !== 200) { return; }
      try { data = JSON.parse(x.responseText); } catch (e) { return; }
      if (data.app !== plan.app) { window.location.reload(); return; }
      if (JSON.stringify(data.items) !== JSON.stringify(plan.items) || data.seconds !== plan.seconds
          || data.first !== plan.first) {
        plan = data;
        at = -1;
        next();
      }
    };
    x.send();
  }
  next();
  setInterval(refresh, 60000);
}());
</script></body></html>
"""
PAGE_SHELL = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title>
<style>
html,body{height:100%;margin:0}
body{background:#edede8;color:#1c1c1c;font-family:Arial,Helvetica,sans-serif;font-size:4vh;line-height:1.3;
 box-sizing:border-box;padding:4vh 4vw;overflow:hidden}
h1{font-size:8vh;margin:0 0 3vh}h2{font-size:6vh;margin:0 0 2vh}p{margin:0 0 2.5vh}
.warning{background:#b4281e;color:#fff;padding:2vh 2vw;margin:0 0 2vh;font-weight:bold}
.notice{background:#e2c200;padding:2vh 2vw;margin:0 0 2vh;font-weight:bold}
.big{font-size:12vh;font-weight:bold;line-height:1.1}.red{color:#b4281e}.centre{text-align:center}
table{border-collapse:collapse;width:100%}td,th{padding:1vh 1vw;border-bottom:1px dotted #1c1c1c;text-align:left}
</style></head><body>
__BODY__
<script>setTimeout(function () { window.location.reload(); }, 60000);</script>
</body></html>
"""
PAGE_WORDS = re.compile(r"\{\{\s*([a-z]+)(?::([a-z0-9_]*))?\s*\}\}")
PAGE_HELP = [("{{date}}", "today's date, for example Friday 4 December 2026"), ("{{time}}", "the time, for example 17:52"),
             ("{{live}}", "how many live deadlines there are"), ("{{overdue}}", "how many are overdue"),
             ("{{today}}", "how many are due today"),
             ("{{nextday}}", "how many are due on the next working day, or before it"),
             ("{{week}}", "how many are due this week, after the next working day"),
             ("{{nextweek}}", "how many are due next week"),
             ("{{next}}", "the next deadline, as one line"),
             ("{{deadlines}}", "the first twelve deadlines, as a table"),
             ("{{warnings}}", "a red box for each warning: an overdue deadline, a display that has stopped "
                              "checking in, a low battery. Nothing at all when there is none")]
PAGE_WHEN = [("always", "Always"), ("warnings", "Only while there is a warning"),
             ("overdue", "Only while a deadline is overdue")]
PAGE_EXAMPLE = ("<h1>Notice</h1>\n<p>Write the notice here. Today is {{date}}.</p>\n"
                "<p class=\"big\">{{overdue}} overdue, {{today}} due today</p>\n{{warnings}}\n")
WARNINGS_PAGE = dict(key="-warnings", name="Warnings", when="warnings", html="<h1>Warnings</h1>\n{{warnings}}")
PAGE_LIMIT = 20000


def render_page(board, page):
    """A custom page as a whole web page, with its {{words}} filled in from the list."""
    now = board.now()

    def fill(found):
        word, key = found.group(1), found.group(2) or ""
        if word == "date":
            return html.escape("%s %d %s" % (now.strftime("%A"), now.day, now.strftime("%B %Y")))
        if word == "time":
            return now.strftime("%H:%M")
        if word in ("live", "overdue", "today", "nextday", "week", "nextweek"):
            return str(board.counts(key)[{"nextday": "tomorrow", "week": "this_week",
                                          "nextweek": "next_week"}.get(word, word)])
        if word == "warnings":
            return "".join('<p class="warning">%s</p>' % html.escape(w) for w in board.warnings())
        if word in ("deadlines", "next"):
            v = board.view(key)
            rows = v["rows"][:1 if word == "next" else 12]
            if word == "next":
                return html.escape("  ".join("%s  %s  %s" % (date_label(r["date"], v["today"]), r["ref"], r["text"])
                                             for r in rows) or "No deadlines")
            return "<table>%s</table>" % "".join(
                "<tr><td%s>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>" % (
                    ' class="red"' if r["date"] < v["today"] else "", html.escape(date_label(r["date"], v["today"])),
                    html.escape(r["ref"]), html.escape(r["text"]),
                    html.escape(v["types"].get(r["type"], ("", "", r["type"]))[2])) for r in rows)
        return found.group(0)

    body = PAGE_WORDS.sub(fill, page.get("html") or "")
    return PAGE_SHELL.replace("__TITLE__", html.escape(page.get("name") or "Page")).replace("__BODY__", body)


def show_plan(board, name):
    """What a web screen rotates between at this moment, as its page reads it."""
    screen = board.screen(name)
    with board.store.lock:
        pages = {p["key"]: p for p in board.store.data.get("pages") or []}
        boards = {d["key"] for d in board.store.data["dashboards"]}
    shown = []
    for item in screen["items"] or ["list:"]:
        kind, _, key = item.partition(":")
        if kind == "list" and (not key or key in boards):
            shown.append(("list", key or "all"))
        elif kind == "page" and key in pages and board.page_due(pages[key]):
            shown.append(("page", "/page/" + key))
        elif kind == "warnings" and board.warnings():
            shown.append(("page", "/page/-warnings"))
    shown = shown or [("list", "all")]
    seconds, lead = screen["seconds"], screen["first_seconds"]
    items = []
    for n, (kind, what) in enumerate(shown):
        if kind == "list":
            # A list turns its own pages: its first page has the first page's time only where the list
            # is the first screen. With other screens to follow, it holds its last page until they do.
            items.append("/tv/%s?turn=%d&first=%d%s" % (what, seconds, lead if n == 0 else seconds,
                                                         "&hold=1" if len(shown) > 1 else ""))
        else:
            items.append(what)
    return dict(app=VERSION, seconds=seconds, first=lead, items=items)


def display_file(kind, name, dash, address):
    """The ESPHome file for one display, with its name, its dashboard and Home Assistant's address filled in."""
    if KINDS.get(kind, {}).get("how") != "esphome":
        return None
    try:
        with open(os.path.join(HERE, "display", "reterminal-e1002.yaml"), encoding="utf-8") as f:
            text = f.read()
    except OSError:
        return None
    for key, value in (("board_url", address), ("display_name", name), ("dashboard", dash or "")):
        text = re.sub(r'(?m)^  %s: ".*"$' % key, lambda found, k=key, v=value: '  %s: "%s"' % (k, v), text, count=1)
    if kind == "e1001":
        # the same board with a black-and-white panel: only the panel's model differs
        text = text.replace("model: Seeed-reTerminal-E1002", "model: seeed-reterminal-e1001")
        text = text.replace("# Deadline display: Seeed reTerminal E1002.",
                            "# Deadline display: Seeed reTerminal E1001 (black and white). Not yet tried on a real E1001.")
    return text


def clean_display(text):
    return re.sub(r"[^a-z0-9_-]", "", (text or "").lower())[:40] or MAIN_DISPLAY


def tv_data(board, dash):
    """One screen's deadlines for the television page."""
    v = board.view(dash)
    now = board.now()
    rows = []
    for r in v["rows"]:
        fill, edge, label = v["types"].get(r["type"], ("paper", "black", r["type"] or "Other"))
        # "colour" is for a page opened before the app was updated to 1.4, until it reloads itself
        rows.append(dict(tier=tier_of(r["date"], v["today"], v["week_days"], v["next_days"], v["tomorrow"]),
                         late=r["date"] < v["today"],
                         date=date_label(r["date"], v["today"]), ref=r["ref"], text=r["text"],
                         was=("was " + r["orig"].strftime("%d.%m.%y")) if r["orig"] else "",
                         label=label, fill=fill, edge=edge, white=dark(fill),
                         colour="outline" if fill == "paper" else fill))
    return dict(date="%s %d %s" % (now.strftime("%a"), now.day, now.strftime("%B %Y")), time=now.strftime("%H:%M"),
                app=VERSION, tabs=v["tabs"], times=list(board.store.tv_times()),
                title=v["title"], dash=dash, missing=v["missing"], updated=v["updated"].strftime("%a %H:%M"),
                rows=rows)


def tv_page(board, dash, q):
    def number(name, default, low, high):
        try:
            return max(low, min(high, int(q.get(name, [default])[0])))
        except ValueError:
            return default

    data = tv_data(board, dash)
    title = "Deadlines" + (": " + data["title"] if data["title"] else "")
    # How long a page stays. The address can say: turn, and first for the first page. A rotating screen
    # says both for the lists it shows, and an address with turn alone keeps every page the same, as it
    # always did. An address that says neither follows the two numbers set on the Screens page.
    turn = number("turn", data["times"][1], *SECONDS)
    lead = number("first", turn if "turn" in q else data["times"][0], *SECONDS)
    values = dict(TITLE=html.escape(title), DATA=json.dumps(data).replace("</", "<\\/"),
                  INKS=json.dumps({ink_of(name): colour for name, colour in WEB_INK.items()}),
                  SOURCE="/tv/%s?data=1&" % (dash or "all"), EVERY=str(number("refresh", 60, 15, 3600)),
                  TURN=str(turn), LEAD=str(lead), FOLLOW="false" if "turn" in q or "first" in q else "true",
                  HOLD="true" if q.get("hold") else "false")
    # one pass over the page itself, so that nothing in the list's own wording is taken for a marker
    return re.sub(r"__([A-Z]+)__", lambda found: values.get(found.group(1), found.group(0)), TV_PAGE)


class DisplayHandler(BaseHTTPRequestHandler):
    board = None

    def trmnl(self, path):
        """A TRMNL device asking to be set up, or asking what to show."""
        b, head = self.board, self.headers

        def number(name):
            try:
                return int(float(head.get(name, "")))
            except ValueError:
                return None

        host = (head.get("Host") or "").strip() or "%s:%d" % (self.connection.getsockname()[0], DISPLAY_PORT)
        name = b.trmnl_screen(head.get("ID"), head.get("Model"), number("Width"), number("Height"))
        if not name:
            LOG.info("a TRMNL request with no usable ID from %s", self.address_string())
            return self.send(json.dumps(dict(status=202 if path == "/api/display" else 404,
                                             message="No device ID was sent")), "application/json")
        if path == "/api/setup":
            with b.store.lock:
                key = b.store.data["screens"][name].get("key") or ""
            LOG.info("TRMNL %s asked to be set up (%s)", name, self.address_string())
            return self.send(json.dumps(dict(status=200, api_key=key, friendly_id=name[-6:].upper(),
                                             image_url="http://%s/trmnl/%s/welcome.png" % (host, name),
                                             message="Registered with Deadline board")), "application/json")
        volts = None
        try:
            reading = float(head.get("Battery-Voltage", ""))
            if 2.0 < reading < 5.0:
                volts = reading
        except ValueError:
            pass
        answer = b.trmnl_answer(name, volts, host)
        LOG.info("TRMNL %s asked (%s): battery %s V, firmware %s: %s, again in %d s", name, self.address_string(),
                 volts, head.get("FW-Version", "not said"), answer["filename"], answer["refresh_rate"])
        self.send(json.dumps(answer), "application/json")
        push_soon(b)

    def do_POST(self):
        """A TRMNL device sending its log lines. They go into the app's own log."""
        try:
            body = self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 65536))
            if urlparse(self.path).path == "/api/log":
                LOG.info("TRMNL log from %s: %s", self.address_string(), body.decode("utf-8", "replace")[:1500])
                return self.send(json.dumps(dict(status=200)), "application/json")
            self.send("not found\n", "text/plain", 404)
        except Exception:
            LOG.exception("display request failed: %s", self.path)
            self.send("error\n", "text/plain", 500)

    def log_message(self, fmt, *args):
        LOG.debug("%s %s", self.address_string(), fmt % args)

    def send(self, body, kind, code=200):
        if isinstance(body, str):
            body = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        url = urlparse(self.path)
        q = parse_qs(url.query)

        def arg(name, default=""):
            return q.get(name, [default])[0]

        def number(name, low, high):
            """A whole number a display sent, or None if it sent none or one out of range."""
            try:
                n = int(arg(name))
            except ValueError:
                return None
            return n if low <= n <= high else None

        try:
            page = int(arg("page", "1"))
        except ValueError:
            page = 1
        b = self.board
        name = clean_display(arg("id"))
        # what it shows is chosen on the Screens page, or else asked for by the display itself; empty: every deadline
        screen = b.screen(name, slug(arg("view")))
        dash = screen["shows"]
        try:
            if url.path in ("/api/setup", "/api/display"):
                return self.trmnl(url.path)
            if url.path.startswith("/trmnl/"):
                name = clean_display(url.path.split("/")[2] if url.path.count("/") >= 3 else "")
                screen = b.screen(name)
                if screen["how"] != "trmnl":
                    return self.send("not found\n", "text/plain", 404)
                low = b.displays.get(name, {}).get("low", False)
                return self.send(b.png(1, "device", screen["dash"] or "", low, False, screen, "none", bits=1), "image/png")
            if url.path == "/check":
                volts = None
                try:
                    reading = float(arg("battery"))
                    if 2.0 < reading < 5.0:
                        volts = reading
                except ValueError:
                    pass
                st, bus, wake = number("st", 0, 255), number("bus", 0, 255), number("wake", 0, 6)
                fw, keys = number("fw", 1, 999), number("keys", 0, 1)
                # its display software's version, for the log: 1.3 did not send one
                software = arg("sw") if re.fullmatch(r"[0-9]{1,3}(\.[0-9]{1,3}){1,2}", arg("sw")) else (
                    "%d.%d" % divmod(fw, 10) if fw else "before 1.3")
                had, turn = number("had", 0, 0xFFFFFFFF), number("turn", -99, 99) or 0
                d = b.checked_in(name, volts, dash, st, bus, wake, fw, None if keys is None else bool(keys))
                v = b.view(dash, d["low"], screen)
                show = b.page_to_show(len(v["pages"]), v["version"], page, had, turn, wake)
                wait = b.chart_wait(screen, b.sleep_seconds(name, show))
                b.expect_back(name, wait)
                # version, seconds to sleep, pages, page to show (display software before 1.3 reads three)
                line = "%d %d %d %d\n" % (v["version"], wait, len(v["pages"]), show)
                LOG.info("%s asked (%s): software %s, woken by %s, battery %s V, power %s (charger %s %s), "
                         "showing %s, on page %d, turn %+d: %s", name, self.address_string(),
                         software, WAKES.get(wake, "not said"),
                         d["battery"], d["power"] or "not said", "--" if st is None else "%02X" % st,
                         "--" if bus is None else "%02X" % bus,
                         "the colour chart" if v.get("chart") else dash or "every deadline", page, turn, line.strip())
                self.send(line, "text/plain")
                push_soon(b)
            elif url.path in ("/panel.png", "/preview.png"):
                low = b.displays.get(name, {}).get("low", False)
                self.send(b.png(page, "device" if url.path == "/panel.png" else "preview", dash, low,
                                b.green_pages(name), screen, b.turns(name)), "image/png")
            elif url.path.startswith("/show/"):
                shown = clean_display(url.path[6:])
                if arg("data"):
                    self.send(json.dumps(show_plan(b, shown)), "application/json")
                else:
                    self.send(SHOW_PAGE.replace("__PLAN__", json.dumps(show_plan(b, shown)).replace("</", "<\\/"))
                              .replace("__SOURCE__", "/show/%s?data=1&" % shown), "text/html; charset=utf-8")
            elif url.path.startswith("/page/"):
                key = url.path[6:]
                with b.store.lock:
                    found = [p for p in b.store.data.get("pages") or [] if p["key"] == key]
                if key == WARNINGS_PAGE["key"]:
                    found = [WARNINGS_PAGE]
                if not found:
                    return self.send("not found\n", "text/plain", 404)
                self.send(render_page(b, found[0]), "text/html; charset=utf-8")
            elif url.path == "/tv" or url.path.startswith("/tv/"):
                key = slug(url.path[4:])
                key = "" if key == "all" else key
                if arg("data"):
                    self.send(json.dumps(tv_data(b, key)), "application/json")
                else:
                    self.send(tv_page(b, key, q), "text/html; charset=utf-8")
            elif url.path == "/":
                with b.store.lock:
                    screens = [("", "Every deadline")] + [(d["key"], d["name"]) for d in b.store.data["dashboards"]]
                items = "".join('<li>%s: <a href="/tv/%s">TV page</a>, <a href="/preview.png?view=%s">picture</a></li>'
                                % (html.escape(n), k or "all", k) for k, n in screens)
                with b.store.lock:
                    web = sorted(k for k, v in (b.store.data.get("screens") or {}).items() if v.get("kind") == "web")
                    own = [(p["key"], p["name"]) for p in b.store.data.get("pages") or []]
                items += "".join('<li>Rotating screen <a href="/show/%s">%s</a></li>' % (k, k) for k in web)
                items += "".join('<li>Page <a href="/page/%s">%s</a></li>' % (k, html.escape(nm)) for k, nm in own)
                self.send("<!doctype html><title>Deadline board</title><h1>Deadline board screens</h1><ul>%s</ul>"
                          % items, "text/html; charset=utf-8")
            else:
                self.send("not found\n", "text/plain", 404)
        except Exception:
            LOG.exception("display request failed: %s", self.path)
            self.send("error\n", "text/plain", 500)


# ------------------------------------------------------------ the Deadlines page
CSS = """
body{font-family:Arial,Helvetica,sans-serif;margin:0;background:#f4f4f1;color:#1c1c1c;font-size:15px}
main{max-width:1060px;margin:0 auto;padding:16px 20px 48px}
nav{background:#1c1c1c;padding:10px 20px;position:sticky;top:0;z-index:30;display:flex;align-items:baseline;white-space:nowrap;overflow-x:auto;scrollbar-width:thin}
nav a{color:#fff;text-decoration:none;margin-right:20px;font-weight:bold}
nav a.on{border-bottom:3px solid #e2c200;padding-bottom:4px}nav span{color:#cfcfcf;margin-left:auto;padding-left:12px;font-size:13px}
html{scroll-padding-top:64px}
table.long thead th{position:sticky;top:var(--bar,39px);z-index:5;box-shadow:0 1px 0 #d6d6d0}
th button.sort{background:none;border:0;border-radius:0;padding:0;margin:0;color:#1c1c1c;font:inherit;font-weight:bold;cursor:pointer;text-align:left}
th button.sort::after{content:" \\2195";color:#9a9a94}th[aria-sort=ascending] button.sort::after{content:" \\25B2";color:#1c1c1c}
th[aria-sort=descending] button.sort::after{content:" \\25BC";color:#1c1c1c}
form.filter{padding-bottom:4px}form.filter .note{display:inline-block;margin:0 0 8px}
dialog{border:1px solid #1c1c1c;border-radius:4px;padding:16px 18px 0;width:750px;max-width:calc(100vw - 24px);max-height:calc(100vh - 24px);box-sizing:border-box;overflow:auto;color:#1c1c1c;background:#fff}
dialog::backdrop{background:rgba(28,28,28,.55)}dialog h2{margin-top:0}dialog{scroll-padding-bottom:76px}
table.plain td{vertical-align:top}table.plain .why{font-size:13px;padding-top:3px}table.plain .why:empty{display:none}
dialog .actions{position:sticky;bottom:0;background:#fff;margin:0;padding:10px 0 14px;border-top:1px solid #d6d6d0}
dialog[open]:not(.modal){position:static;margin:0 0 16px;width:auto;max-width:none;max-height:none;border-color:#d6d6d0;border-radius:0}
a.button.quiet{background:#fff;color:#1c1c1c}
@media (max-width:760px){table.plain,table.plain tbody,table.plain tr,table.plain td{display:block}table.plain thead{display:none}
table.plain tr{border-top:1px solid #d6d6d0;padding:8px 0 2px}table.plain td{padding-right:0}
table.plain input,table.plain select,table.plain input[type=text].wide{width:100%;box-sizing:border-box}}
@media (min-width:761px){table.plain input::placeholder{color:transparent}}
table.plain{width:auto;background:none;margin:0 0 10px}table.plain th,table.plain td{border:0;padding:0 10px 6px 0;background:none}
table.plain input,table.plain select{margin-top:0;max-width:none}table.plain tr.bad input,table.plain tr.bad select{border-color:#b4281e}
@media print{nav{position:static}table.long thead th{position:static}}
h1{font-size:22px;margin:16px 0 12px}h2{font-size:17px;margin:24px 0 8px}
table{border-collapse:collapse;width:100%;background:#fff}th,td{border:1px solid #d6d6d0;padding:6px 8px;text-align:left}
th{background:#ecece7;font-size:13px}td.tab{width:6px;padding:0}
.tag{display:inline-block;min-width:104px;text-align:center;padding:3px 6px;font-weight:bold;font-size:13px;border:2px solid #1c1c1c}
form.inline{display:inline}form.card,div.card{background:#fff;border:1px solid #d6d6d0;padding:12px 14px;margin:0 0 16px}
[hidden]{display:none !important}
.swatch{display:inline-block;width:10px;height:13px;margin-right:6px;vertical-align:-2px;border:1px solid #9a9a94}
@media (min-width:900px){#list[data-first=date] td:nth-child(2),#list[data-first=date] td:nth-child(8){white-space:nowrap}}
form.offer{border:2px solid #1f4e9e}.card h2{margin-top:0}
label{display:inline-block;margin:0 12px 8px 0;font-size:13px;font-weight:bold}
input,select{display:block;margin-top:3px;padding:6px;font-size:15px;border:1px solid #9a9a94;border-radius:3px;background:#fff}
input[type=checkbox]{display:inline;margin:0 6px 0 0;padding:0;vertical-align:middle}
.ticks label{width:230px;font-weight:normal;font-size:14px;margin:0 8px 6px 0}
input[type=text].wide{width:300px}button{padding:7px 12px;font-size:14px;border:1px solid #1c1c1c;background:#1c1c1c;color:#fff;border-radius:3px;cursor:pointer}
button.quiet{background:#fff;color:#1c1c1c}button.danger{background:#b4281e;border-color:#b4281e}
a.button{display:inline-block;padding:7px 12px;font-size:14px;border:1px solid #1c1c1c;background:#1c1c1c;color:#fff;border-radius:3px;text-decoration:none}
.msg{background:#fff7d6;border:1px solid #e2c200;padding:8px 12px;margin:0 0 12px}.msg:empty{display:none}.err{background:#fde9e7;border-color:#b4281e}
.late{color:#b4281e;font-weight:bold}.note{color:#555;font-size:13px}img.screen{display:block;border:1px solid #9a9a94;margin:0 0 12px;max-width:100%}
.chips{margin:0 0 6px}.chips a{display:inline-block;padding:5px 12px;margin:0 6px 8px 0;border:1px solid #1c1c1c;border-radius:14px;text-decoration:none;color:#1c1c1c;background:#fff;font-weight:bold;font-size:13px}
.chips a.on{background:#1c1c1c;color:#fff}
.ticks p{margin:10px 0 4px;font-weight:bold;font-size:13px;color:#555}.ticks p:first-child{margin-top:0}
.foot{margin:28px 0 0;color:#666;font-size:12px}.foot a{color:#666}
textarea{display:block;width:100%;box-sizing:border-box;margin-top:3px;padding:6px;font-family:Consolas,Menlo,monospace;font-size:13px;border:1px solid #9a9a94;border-radius:3px}
label.block{display:block;margin-right:0}input.small{width:70px}details{margin:0 0 10px}summary{cursor:pointer;font-weight:bold}
code{background:#ecece7;padding:2px 5px;border-radius:3px;font-size:13px;-webkit-user-select:all;user-select:all}
td select{max-width:124px}td input[type=text]{max-width:100%;box-sizing:border-box}
table.where{margin-top:12px}table.where th{width:230px;vertical-align:top}table.where td{line-height:1.5}
"""


# The header bar stays at the top of the window while a page scrolls. This tells the styles how tall
# it is, so that a long table's column headings can stay in view just beneath it, and brings the
# current page's link into view where the bar is too narrow to show every link.
BAR_JS = """
(function () {
  var bar = document.querySelector("nav");
  if (!bar) { return; }
  function fit() {
    // two pixels less than its height, so that no sliver of the page shows between the bar and the headings
    document.documentElement.style.setProperty("--bar", (Math.floor(bar.getBoundingClientRect().height) - 2) + "px");
  }
  fit();
  window.addEventListener("resize", fit);
  var on = bar.querySelector("a.on");
  if (on && on.offsetLeft + on.offsetWidth > bar.clientWidth) { bar.scrollLeft = on.offsetLeft - 20; }
})();
"""
# Sorting and filtering a list in the browser. The table has one row per deadline, each carrying
# what it holds as data- attributes; the form above it has the filter boxes. What is chosen is
# remembered for half an hour after it was last used, or until the browser tab is closed, and the
# page always says when a filter hides rows.
LIST_JS = """
(function () {
  var table = document.getElementById("list"), form = document.getElementById("filter");
  if (!table || !form || !table.tBodies.length) { return; }
  var body = table.tBodies[0], rows = Array.prototype.slice.call(body.rows);
  var count = document.getElementById("count"), notice = document.getElementById("filtered");
  var said = document.getElementById("filtered-words");
  var noun = table.getAttribute("data-noun") || "deadline";
  var first = table.getAttribute("data-first") || "date", firstDown = table.getAttribute("data-first-down") === "1";
  var key = "deadline-board:list:" + (table.getAttribute("data-key") || "");
  var fields = ["ref", "text", "type", "from", "to"], state = {f: {}, sort: "", desc: false}, i;
  var lasts = (+table.getAttribute("data-minutes") || 30) * 60000;

  try {
    var kept = JSON.parse(window.sessionStorage.getItem(key) || "null");
    // a filter left on is forgotten after half an hour without use, so that it cannot hide deadlines for long
    if (kept && typeof kept === "object" && new Date().getTime() - (+kept.at || 0) < lasts) {
      state.f = kept.f || {};
      state.sort = kept.sort || "";
      state.desc = !!kept.desc;
    }
  } catch (e) {}
  for (i = 0; i < fields.length; i++) {
    var box = form.elements[fields[i]], value = String(state.f[fields[i]] || "");
    if (box) {
      box.value = value;
      if (box.value !== value) { box.value = ""; }      // a type that is no longer in the list
    }
  }

  function many(number) { return number + " " + noun + (number === 1 ? "" : "s"); }

  function compare(a, b) {
    var k = state.sort, x, y, r = 0;
    if (k) {
      x = a.getAttribute("data-" + k) || "";
      y = b.getAttribute("data-" + k) || "";
      if (x === "" || y === "") {
        r = x === y ? 0 : (x === "" ? 1 : -1);          // rows with nothing there go last, either way up
      } else {
        if (k === "n") {
          r = (+x) - (+y);
        } else if (k === "ref" || k === "text" || k === "by") {
          r = x.localeCompare(y, undefined, {numeric: true, sensitivity: "base"});
        } else {
          r = x < y ? -1 : (x > y ? 1 : 0);
        }
        if (state.desc) { r = -r; }
      }
    }
    return r || (+a.getAttribute("data-i")) - (+b.getAttribute("data-i"));
  }

  function apply() {
    var f = {}, shown = 0, urgent = 0, j;
    for (j = 0; j < fields.length; j++) {
      f[fields[j]] = form.elements[fields[j]] ? form.elements[fields[j]].value.replace(/^\\s+|\\s+$/g, "") : "";
    }
    var ref = f.ref.toLowerCase(), need = f.text.toLowerCase().split(/\\s+/);
    var active = !!(f.ref || f.text || f.type || f.from || f.to);
    rows.forEach(function (row) {
      var date = row.getAttribute("data-date") || "", text = (row.getAttribute("data-text") || "").toLowerCase();
      var keep = (!ref || (row.getAttribute("data-ref") || "").toLowerCase().indexOf(ref) >= 0)
        && need.every(function (word) { return text.indexOf(word) >= 0; })
        && (!f.type || row.getAttribute("data-type") === f.type)
        && (!f.from || date >= f.from) && (!f.to || date <= f.to);
      row.hidden = !keep;
      if (keep) { shown += 1; } else if (row.getAttribute("data-urgent")) { urgent += 1; }
    });
    rows.slice().sort(compare).forEach(function (row) { body.appendChild(row); });
    var heads = table.tHead ? table.tHead.querySelectorAll("button.sort") : [], by = "";
    for (j = 0; j < heads.length; j++) {
      var name = heads[j].getAttribute("data-sort"), cell = heads[j].parentNode;
      var on = state.sort ? name === state.sort : name === first, down = state.sort ? state.desc : firstDown;
      if (on) { cell.setAttribute("aria-sort", down ? "descending" : "ascending"); } else { cell.removeAttribute("aria-sort"); }
      if (state.sort && on) { by = ", in " + (down ? "reverse order of " : "order of ") + heads[j].textContent.toLowerCase(); }
    }
    if (count) { count.textContent = (active ? shown + " of " + many(rows.length) + " shown" : many(rows.length)) + by; }
    if (notice) {
      notice.hidden = !active;
      if (said) {
        said.textContent = "A filter is on: " + shown + " of " + many(rows.length) + (shown === 1 ? " is" : " are") + " shown."
          + (urgent ? " " + urgent + " that " + (urgent === 1 ? "is" : "are") + " overdue or due today " + (urgent === 1 ? "is" : "are") + " hidden." : "");
      }
    }
    try {
      window.sessionStorage.setItem(key, JSON.stringify({f: f, sort: state.sort, desc: state.desc, at: new Date().getTime()}));
    } catch (e) {}
  }

  form.addEventListener("input", apply);
  form.addEventListener("change", apply);
  form.addEventListener("submit", function (event) { event.preventDefault(); });
  var clear = document.querySelectorAll("button.showall");
  for (i = 0; i < clear.length; i++) {
    clear[i].addEventListener("click", function () {
      for (var j = 0; j < fields.length; j++) { if (form.elements[fields[j]]) { form.elements[fields[j]].value = ""; } }
      apply();
    });
  }
  var sorts = table.tHead ? table.tHead.querySelectorAll("button.sort") : [];
  for (i = 0; i < sorts.length; i++) {
    sorts[i].addEventListener("click", function () {
      var name = this.getAttribute("data-sort");
      var now = state.sort || first, down = state.sort ? state.desc : firstDown;
      down = name === now ? !down : false;
      if (name === first && down === firstDown) { state.sort = ""; state.desc = false; } else { state.sort = name; state.desc = down; }
      apply();
    });
  }
  form.hidden = false;
  apply();
})();
"""
# The window that adds several deadlines for one case. The button under Add a deadline opens it
# over the page; Cancel or the Esc key closes it, keeping what was typed until the page is left.
# After a form that could not be accepted it opens by itself. With scripts off, the button is an
# ordinary link to the same page with the form drawn in it.
SEVERAL_JS = """
(function () {
  var box = document.getElementById("several"), opener = document.getElementById("several-open");
  var closer = document.getElementById("several-close");
  if (!box) { return; }
  function show() {
    if (typeof box.showModal !== "function") { return false; }
    box.removeAttribute("open");
    box.className = "modal";
    box.showModal();
    return true;
  }
  if (opener) { opener.addEventListener("click", function (event) { if (show()) { event.preventDefault(); } }); }
  if (closer) {
    closer.addEventListener("click", function (event) {
      if (box.className === "modal") { event.preventDefault(); box.close(); }
    });
  }
  box.addEventListener("close", function () { box.className = ""; });
  if (box.getAttribute("data-open")) { show(); }
  var form = box.querySelector("form"), send = form ? form.querySelector("button:not([type=button])") : null;
  if (send) {
    // a second click while the form is on its way must not send it again
    form.addEventListener("submit", function () { window.setTimeout(function () { send.disabled = true; }, 0); });
    window.addEventListener("pageshow", function () { send.disabled = false; });
  }
  var more = document.getElementById("another"), grid = document.getElementById("rows");
  if (!more || !grid || !grid.tBodies.length) { return; }
  var lines = grid.tBodies[0], limit = +grid.getAttribute("data-max") || 30;
  more.hidden = lines.rows.length >= limit;
  more.addEventListener("click", function () {
    var next = lines.rows[lines.rows.length - 1].cloneNode(true), inputs = next.querySelectorAll("input, select"), j;
    var number = lines.rows.length + 1, why = next.querySelector(".why");
    for (j = 0; j < inputs.length; j++) {
      inputs[j].value = "";
      inputs[j].setAttribute("aria-label", (inputs[j].getAttribute("aria-label") || "").replace(/row \\d+$/, "row " + number));
    }
    next.className = "";
    if (why) { why.textContent = ""; }
    lines.appendChild(next);
    inputs[0].focus();
    if (next.scrollIntoView) { next.scrollIntoView({block: "center"}); }
    more.hidden = lines.rows.length >= limit;
  });
})();
"""


def tag_style(fill, edge):
    """The colours of a type tag on a web page: its background, its lettering and its outline."""
    return "background:%s;color:%s;border-color:%s" % (WEB_INK[fill], "#fff" if dark(fill) else "#1c1c1c",
                                                        WEB_INK[edge])


def changes_html(text):
    """The changelog as simple HTML: its headings, bullets and paragraphs, with **bold** and `code`."""
    def words(s):
        s = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", esc(s))
        return re.sub(r"`(.+?)`", r"<code>\1</code>", s)

    out, in_list = [], False
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("- "):
            out.append(("" if in_list else "<ul>") + "<li>%s</li>" % words(line[2:]))
            in_list = True
            continue
        if in_list:
            out.append("</ul>")
            in_list = False
        if line.startswith("## "):
            out.append("<h2>%s</h2>" % words(line[3:]))
        elif line and not line.startswith("#"):
            out.append("<p>%s</p>" % words(line))
    return "".join(out) + ("</ul>" if in_list else "")


def read_changes():
    """The text of CHANGELOG.md, which the Dockerfile copies in beside this file."""
    here = os.path.dirname(os.path.abspath(__file__))
    for folder in (here, os.path.dirname(here)):
        try:
            with open(os.path.join(folder, "CHANGELOG.md"), encoding="utf-8") as f:
                return f.read()
        except OSError:
            continue
    return ""
NAV = [("", "Deadlines"), ("dashboards", "Dashboards"), ("displays", "Screens"), ("pages", "Pages"),
       ("completed", "Completed"), ("types", "Types"), ("history", "History"), ("excel", "Excel and backup")]
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
UPLOAD_LIMIT = 8 * 1024 * 1024
UNKNOWN_HOST = "HOME-ASSISTANT-IP"     # shown in red when the page cannot tell Home Assistant's address


def esc(v):
    return html.escape("" if v is None else str(v), quote=True)


def uk(text):
    return dt.date.fromisoformat(text).strftime("%a %d.%m.%y") if text else ""


def long_date(day):
    """A date in words, for example Mon 11 January 2027."""
    return "%s %d %s" % (day.strftime("%a"), day.day, day.strftime("%B %Y"))


# The Edit or extend page offers to fill in the new date due this many days after the date now due.
EXTEND_DAYS = (7, 14, 21, 28)
# The offers are links, so that they also work with scripts off (the page comes back with the date filled
# in). With scripts on, this fills the date in on the spot. Either way nothing is recorded until Extend is
# selected. A date then typed by hand takes the note away, because it no longer describes the date.
EXTEND_JS = """
(function () {
  var form = document.getElementById("extend"), says = document.getElementById("extend-says"), date, links, i;
  if (!form || !says || !form.querySelectorAll) { return; }
  date = form.elements.date;
  links = form.querySelectorAll("a[data-date]");
  function fill(link) {
    return function (e) {
      if (e && e.preventDefault) { e.preventDefault(); }
      date.value = link.getAttribute("data-date");
      while (says.firstChild) { says.removeChild(says.firstChild); }
      says.appendChild(document.createTextNode(link.getAttribute("data-says")));
      return false;
    };
  }
  for (i = 0; i < links.length; i++) { links[i].onclick = fill(links[i]); }
  date.oninput = date.onchange = function () { while (says.firstChild) { says.removeChild(says.firstChild); } };
}());
"""


def uploaded_file(content_type, body):
    """The file in a submitted upload form: (file name, bytes), or (None, None)."""
    found = re.search(r'boundary="?([^";]+)"?', content_type or "")
    if not found:
        return None, None
    for part in body.split(b"--" + found.group(1).encode()):
        head, gap, data = part.partition(b"\r\n\r\n")
        if not gap or b'name="file"' not in head:
            continue
        name = re.search(rb'filename="([^"]*)"', head)
        if data.endswith(b"\r\n"):
            data = data[:-2]
        return (name.group(1).decode("utf-8", "replace") if name else ""), data
    return None, None


class PageHandler(BaseHTTPRequestHandler):
    board = None

    def log_message(self, fmt, *args):
        LOG.debug("%s %s", self.address_string(), fmt % args)

    # ---- plumbing
    def setup_request(self):
        self.base = self.headers.get("X-Ingress-Path", "").rstrip("/")
        self.user = (self.headers.get("X-Remote-User-Display-Name") or self.headers.get("X-Remote-User-Name")
                     or "unknown user")
        self.login = self.headers.get("X-Remote-User-Name") or ""
        self.editor = self.board.can_edit(self.login)
        return ANY_CLIENT or self.client_address[0] == INGRESS_GATEWAY

    def send(self, body, kind="text/html; charset=utf-8", code=200, filename=None, shut_off=False):
        if isinstance(body, str):
            body = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if shut_off:
            # A page of someone's own HTML: the browser treats it as coming from nowhere, so a script
            # in it cannot reach Home Assistant with the signed-in person's rights.
            self.send_header("Content-Security-Policy", "sandbox allow-scripts")
        if filename:
            self.send_header("Content-Disposition", 'attachment; filename="%s"' % filename)
        self.end_headers()
        self.wfile.write(body)

    def go(self, where="", msg="", err=""):
        target = "%s/%s" % (self.base, where)
        if msg or err:
            target += ("&" if "?" in target else "?") + ("err=" if err else "msg=") + quote(err or msg)
        self.send_response(303)
        self.send_header("Location", target)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def page(self, current, title, body, q=None):
        q = q or {}
        note = ""
        if q.get("msg"):
            note = '<p class="msg">%s</p>' % esc(q["msg"][0])
        if q.get("err"):
            note = '<p class="msg err">%s</p>' % esc(q["err"][0])
        links = "".join('<a href="%s/%s"%s>%s</a>' % (self.base, path, ' class="on"' if path == current else "", name)
                        for path, name in NAV)
        who = esc(self.user) + ("" if self.editor else " (view only)")
        self.send('<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" '
                  'content="width=device-width, initial-scale=1"><title>%s</title><style>%s</style></head><body>'
                  '<nav>%s<span>Signed in as %s</span></nav><main><h1>%s</h1>%s%s<p class="foot">Deadline board %s. '
                  '<a href="%s/changes">What changed in each version</a></p></main><script>%s</script></body></html>'
                  % (esc(title), CSS, links, who, esc(title), note, body, VERSION, self.base, BAR_JS))

    def screen_address(self):
        """The start of the addresses on the open port, as seen from the office network."""
        host = (self.headers.get("X-Forwarded-Host") or self.headers.get("Host") or "").split(",")[0].strip()
        if host.count(":") == 1:
            host = host.split(":")[0]
        local = (re.fullmatch(r"(10|192\.168|172\.(1[6-9]|2\d|3[01]))(\.\d{1,3}){2,3}", host)
                 or re.fullmatch(r"[a-z0-9-]+(\.(local|lan|home|internal))?", host, re.I))
        return "http://%s:%d" % (host if local else UNKNOWN_HOST, DISPLAY_PORT)

    def type_select(self, chosen="", required=True, label=""):
        opts = "".join('<optgroup label="%s">%s</optgroup>' % (esc(family), "".join(
            '<option%s>%s</option>' % (" selected" if n == chosen else "", esc(n)) for n in names))
            for family, names in self.families())
        return '<select name="type"%s%s><option value="">Choose…</option>%s</select>' % (
            " required" if required else "", (' aria-label="%s"' % esc(label)) if label else "", opts)

    def list_tools(self, used, noun="deadline"):
        """The filter boxes above a list, and the line that says when a filter hides rows.

        used: the type names in the list, which are the ones the type filter offers.
        """
        groups = [(family, [name for name in names if name in used]) for family, names in self.families()]
        known = {name for _, names in groups for name in names}
        groups.append(("Not on the Types page", sorted(set(used) - known)))
        opts = "".join('<optgroup label="%s">%s</optgroup>' % (esc(family), "".join(
            "<option>%s</option>" % esc(name) for name in names)) for family, names in groups if names)
        return ('<form class="card filter" id="filter" hidden><h2>Filter the list</h2>'
                '<label>Case ref<input type="search" name="ref" size="12" autocomplete="off"></label>'
                '<label>Words in the deadline<input type="search" name="text" size="24" autocomplete="off"></label>'
                '<label>Type<select name="type"><option value="">Every type</option>%s</select></label>'
                '<label>Due from<input type="date" name="from"></label><label>Due to<input type="date" name="to"></label>'
                '<button type="button" class="quiet showall">Reset</button> '
                '<p class="note"><span id="count"></span>. Select a column heading to sort by it. Filters and sorting '
                'change this page only, not the displays.</p></form>'
                '<p class="msg" id="filtered" hidden><span id="filtered-words"></span> '
                '<button type="button" class="quiet showall">Reset</button></p>' % opts)

    def several_dialog(self, keep, draft=None, show=False, problem=""):
        """The window that adds several deadlines for one case in one go, for someone who may change the list.

        The button under Add a deadline opens it over the page. draft: what was typed into it when it
        could not be accepted, with the reason beside each row at fault: it then opens by itself, with
        the problem at its head. show: draw it open in the page itself, for a browser with scripts off.
        """
        draft = draft or {}
        rows = list(draft.get("rows") or [])
        rows += [("", "", "")] * max(0, SEVERAL_ROWS - len(rows))
        errors = draft.get("errors") or {}
        lines = "".join(
            '<tr%s><td><input type="date" name="date" value="%s" aria-label="Date due, row %d"></td>'
            '<td><input class="wide" type="text" name="text" value="%s" maxlength="60" placeholder="Deadline" '
            'aria-label="Deadline, row %d"><div class="late why">%s</div></td><td>%s</td></tr>'
            % (' class="bad"' if k in errors else "", esc(date), k + 1, esc(text), k + 1, esc(errors.get(k, "")),
               self.type_select(kind, required=False, label="Type, row %d" % (k + 1)))
            for k, (date, text, kind) in enumerate(rows))
        back = "%s/%s" % (self.base, ("?d=" + self.dash) if self.dash else "")
        return ('<dialog id="several"%s aria-labelledby="several-title"><form method="post" action="%s/add-several">%s'
                '<input type="hidden" name="once" value="%s">'
                '<h2 id="several-title">Add several deadlines for one case</h2>%s'
                '<label>Case ref<input type="text" name="ref" value="%s" maxlength="20" size="12" required autofocus>'
                '</label><table class="plain" id="rows" data-max="%d"><thead><tr><th>Date due</th><th>Deadline</th>'
                '<th>Type</th></tr></thead><tbody>%s</tbody></table>'
                '<p class="note">Every row is added to the case above. A row left empty is ignored. If a row cannot be '
                'accepted, nothing is added and what you typed stays here to correct. About 35 characters of a '
                'deadline fit on the small screen.</p>'
                '<p class="actions"><button>Add these deadlines</button> '
                '<button type="button" class="quiet" id="another" hidden>Another row</button> '
                '<a class="button quiet" id="several-close" href="%s">Cancel</a></p></form></dialog>'
                % (' open data-open="1"' if draft or show else "", self.base, keep, secrets.token_urlsafe(9),
                   ('<p class="msg err">%s</p>' % esc(problem)) if draft and problem else "",
                   esc(draft.get("ref", "")), SEVERAL_MAX, lines, back))

    def families(self):
        """The types in list order, gathered by family: [(family, [type names])]."""
        groups = {}
        for t in self.board.store.data["types"]:
            groups.setdefault(t["family"], []).append(t["name"])
        return list(groups.items())

    def type_ticks(self, chosen=()):
        return '<div class="ticks">%s</div>' % "".join(
            '<p>%s</p>%s' % (esc(family), "".join(
                '<label><input type="checkbox" name="types" value="%s"%s>%s</label>'
                % (esc(n), " checked" if n in chosen else "", esc(n)) for n in names))
            for family, names in self.families())

    def tag(self, type_name):
        types = {t["name"]: t for t in self.board.store.data["types"]}
        fill, edge = tag_colours(types[type_name]) if type_name in types else ("White", "Black")
        return '<span class="tag" style="%s">%s</span>' % (tag_style(fill, edge), esc(type_name))

    def fields(self, it=None):
        it = it or {}
        return ('<label>Date due<input type="date" name="date" value="%s" required></label>'
                '<label>Case ref<input type="text" name="ref" value="%s" maxlength="20" size="12" required></label>'
                '<label>Deadline<input class="wide" type="text" name="text" value="%s" maxlength="60" required></label>'
                '<label>Type%s</label>'
                '<label>Original date (if extended)<input type="date" name="orig" value="%s"></label>'
                % (esc(it.get("date")), esc(it.get("ref")), esc(it.get("text")), self.type_select(it.get("type", "")),
                   esc(it.get("orig"))))

    def fee_offer(self, trial, keep):
        """After a trial is added: a ready-filled hearing fee deadline to accept, change or decline."""
        store = self.board.store
        days = int(self.board.opt.get("hearing_fee_days") or 0)
        if not trial or trial.get("done") or not store.trial_type(trial["type"]) or days <= 0 or not self.editor:
            return ""
        try:
            due = dt.date.fromisoformat(trial["date"]) - dt.timedelta(days=days)
        except OverflowError:
            # A trial typed with the year 1 by mistake: there is no date that many days earlier, so there is
            # nothing to offer. The page must still open, so that the date can be seen and put right.
            return ""
        fees = [i for i in store.live() if i["ref"] == trial["ref"] and "fee" in (i["type"] + " " + i["text"]).lower()]
        extra = ""
        if due.weekday() >= 5 or bank_holiday(due):
            extra += " That is %s, so you may prefer an earlier date." % (
                ("a " + due.strftime("%A")) if due.weekday() >= 5 else bank_holiday(due))
        if fees:
            extra += " This case already has a fee deadline on %s." % ", ".join(uk(i["date"]) for i in fees)
        fee = dict(date=due.isoformat(), ref=trial["ref"], text="Hearing fee + Readiness checks", type=store.fee_type())
        return ('<form class="card offer" method="post" action="%s/add">%s<h2>Add the hearing fee deadline too?</h2>'
                '<p>The trial for <b>%s</b> is on <b>%s</b>. %d days earlier is <b>%s</b>.%s</p>%s'
                '<button>Add hearing fee deadline</button> &nbsp; <a href="%s/%s">No thanks</a></form>'
                % (self.base, keep, esc(trial["ref"]), uk(trial["date"]), days, uk(fee["date"]), esc(extra),
                   self.fields(fee), self.base, ("?d=" + self.dash) if self.dash else ""))

    def chart_note(self, name):
        """A line for a display that is showing the colour chart in place of its list."""
        until = self.board.chart_until(name)
        if not until:
            return ""
        return ('<p class="msg">%s is set to show the colour chart in place of its list until %s. '
                '<a href="%s/types">Types page</a></p>'
                % (esc(self.board.display_label(name)), until.strftime("%H:%M"), self.base))

    def chart_card(self):
        """The card on the Types page that puts the colour chart on a display, for someone who may change the list."""
        b = self.board
        names = b.e_paper()
        if not self.editor or not names:
            return ""
        on = "".join(
            '<form method="post" action="%s/types"><input type="hidden" name="display" value="%s"><p class="msg">'
            '%s is set to show the colour chart until %s. It appears at the display\'s next check: on a reTerminal, '
            'press the green button to see it at once. <button class="quiet" name="chart" value="off">Back to the '
            'list</button></p></form>'
            % (self.base, esc(n), esc(b.display_label(n)), until.strftime("%H:%M"))
            for n, until in ((n, b.chart_until(n)) for n in names) if until)
        pick = ('<input type="hidden" name="display" value="%s">' % esc(names[0]) if len(names) == 1 else
                '<label>Display<select name="display">%s</select></label>' % "".join(
                    '<option value="%s">%s</option>' % (esc(n), esc(n)) for n in names))
        return ('<form class="card" method="post" action="%s/types"><h2>See the colours on a display</h2>'
                '<p class="note">This page shows each colour as a monitor blends it. The inks of a display look '
                'different, so the app can put a chart of every colour on a display, in place of its list, for %d '
                'minutes. The chart appears at the display\'s next check: on a reTerminal, press the green button '
                'to see it at once. When the time is up the display fetches its list again by itself.</p>%s'
                '<button name="chart" value="on">Show the colour chart</button></form>%s'
                % (self.base, CHART_MINUTES, pick, on))

    def displays_note(self):
        b = self.board
        notes = "".join('<p class="msg err">%s</p>' % esc(n) for name in sorted(b.displays)
                        for n in b.display_notes(name))
        notes += "".join(self.chart_note(name) for name in b.e_paper())
        if len(b.displays) == 1:
            name = MAIN_DISPLAY if MAIN_DISPLAY in b.displays else list(b.displays)[0]
            d = b.displays[name]
            seen = d["seen"].strftime("%a %d.%m.%y %H:%M") if d["seen"] else "not yet"
            if d["seen"] and d["wake"] in WAKES:
                seen += ", woken by " + WAKES[d["wake"]]
            batt = ("%.2f V" % d["battery"]) if d["battery"] is not None else "not yet reported"
            return '<p class="note">Display last checked in: %s. Battery: %s. Power: %s.</p>%s' % (
                esc(seen), batt, esc(b.power_words(name)), notes)
        rows = ""
        for name in sorted(b.displays):
            d = b.displays[name]
            board = b.store.dashboard(d["view"]) if d["view"] else None
            shows = "Every deadline" if not d["view"] else (board["name"] if board else "A dashboard that is not in the app")
            forget = ""
            if self.editor:
                forget = ('<form class="inline" method="post" action="%s/display-forget"><input type="hidden" '
                          'name="name" value="%s"><button class="quiet">Forget</button></form>' % (self.base, esc(name)))
            rows += "<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>" % (
                esc(name), esc(shows), d["seen"].strftime("%a %d.%m.%y %H:%M") if d["seen"] else "not yet",
                esc(WAKES.get(d["wake"], "") if d["seen"] else ""),
                ("%.2f V" % d["battery"]) if d["battery"] is not None else "not yet reported",
                esc(b.power_words(name)), forget)
        return ('<table><tr><th>Display</th><th>Shows</th><th>Last checked in</th><th>Woken by</th><th>Battery</th>'
                '<th>Power</th><th></th></tr>%s</table>%s<p class="note">Forget removes a '
                'display that is no longer in use, so that it is not reported as missing.</p>' % (rows, notes))

    def where_rows(self, key, name):
        """How one dashboard (or, with an empty key, the whole list) can be put on a screen."""
        entity = "sensor.deadline_dashboard_" + key if key else "sensor.deadline_board_live_deadlines"
        address = self.screen_address()
        return ('<table class="where">'
                '<tr><th>In Home Assistant</th><td><a href="%s/%s">Open %s</a></td></tr>'
                '<tr><th>TV or wall screen</th><td>Open <code>%s/tv/%s</code> in the screen\'s browser. The page '
                'refreshes itself every minute and turns its own pages. How long each page stays is set on the '
                '<a href="%s/displays">Screens page</a>.%s</td></tr>'
                '<tr><th>Card on a Home Assistant dashboard</th><td>Add a <b>Markdown</b> card and paste this as its '
                'content:<br><code>{{ state_attr(\'%s\', \'card\') }}</code></td></tr>'
                '<tr><th>reTerminal, TRMNL or another screen</th><td>On the <a href="%s/displays">Screens page</a>, '
                'choose %s for the screen.</td></tr></table>'
                % (self.base, ("?d=" + key) if key else "", esc(name),
                   address.replace(UNKNOWN_HOST, '<b style="color:#b4281e">%s</b>' % UNKNOWN_HOST), key or "all",
                   self.base,
                   (' <b style="color:#b4281e">Put Home Assistant\'s own address in place of %s.</b>' % UNKNOWN_HOST)
                   if UNKNOWN_HOST in address else "", entity, self.base,
                   "this dashboard" if key else "<b>Every deadline</b>"))

    def screens_body(self):
        """The Screens page: every display and web screen, what it shows and how it is connected."""
        b, store = self.board, self.board.store
        address = self.screen_address()
        shown = address.replace(UNKNOWN_HOST, '<b style="color:#b4281e">%s</b>' % UNKNOWN_HOST)
        fill_in = (' <b style="color:#b4281e">Put Home Assistant\'s own address in place of %s.</b>' % UNKNOWN_HOST
                   if UNKNOWN_HOST in address else "")
        with store.lock:
            settings = dict(store.data.get("screens") or {})
            boards = [(d["key"], d["name"]) for d in store.data["dashboards"]]
            pages = [(p["key"], p["name"]) for p in store.data.get("pages") or []]

        def options(pairs, chosen):
            return "".join('<option value="%s"%s>%s</option>' % (esc(str(v)), " selected" if v == chosen else "", esc(t))
                           for v, t in pairs)

        cards = ""
        for name in sorted(set(b.displays) | set(settings), key=lambda x: (x != MAIN_DISPLAY, x)):
            sc, d = b.screen(name), b.displays.get(name) or {}
            how = sc["how"]
            status = ""
            if how != "web":
                seen = d["seen"].strftime("%a %d.%m.%y %H:%M") if d.get("seen") else "not yet"
                batt = ("%.2f V" % d["battery"]) if d.get("battery") is not None else "not reported"
                status = '<p class="note">Last checked in: %s. Battery: %s.%s</p>' % (
                    esc(seen), batt, (" Power: %s." % esc(b.power_words(name))) if how == "esphome" else "")
            status += "".join('<p class="msg err">%s</p>' % esc(x) for x in b.display_notes(name))
            status += self.chart_note(name)
            if how == "web":
                board_names = dict(boards)
                board_names[""] = "Every deadline"
                chosen = list(sc["items"])
                offered = ["list:"] + ["list:" + k for k, _ in boards] + ["page:" + k for k, _ in pages] + ["warnings"]
                rows = ""
                for i, item in enumerate(chosen + [x for x in offered if x not in chosen]):
                    kind, _, key = item.partition(":")
                    if kind == "list" and key in board_names:
                        label = "List: " + board_names[key]
                    elif kind == "page" and key in dict(pages):
                        label = "Page: " + dict(pages)[key]
                    elif kind == "warnings":
                        label = "Warnings (shown only while there is one)"
                    else:
                        continue
                    rows += ('<tr><td><input class="small" type="number" min="1" max="99" name="order_%d" value="%s">'
                             '<input type="hidden" name="item_%d" value="%s"></td><td>%s</td></tr>'
                             % (i, chosen.index(item) + 1 if item in chosen else "", i, esc(item), esc(label)))
                fields = ('<table style="width:auto"><tr><th>Order</th><th>Screen</th></tr>%s</table><p class="note">Number '
                          'the screens to show, in the order to show them. One left without a number is not shown. With '
                          'none numbered, the whole list is shown.</p><label>Seconds on the first page<input class="small" '
                          'type="number" name="first_seconds" min="%d" max="%d" value="%d"></label><label>Seconds on each '
                          'page after it<input class="small" type="number" name="seconds" min="%d" max="%d" value="%d">'
                          '</label><p class="note">The first page is the first page of the first screen in the order: '
                          'for a list, the page with its most urgent deadlines. Every page after it stays for the second '
                          'number: the later pages of a long list, and each of the other screens.</p>'
                          % ((rows,) + SECONDS + (sc["first_seconds"],) + SECONDS + (sc["seconds"],)))
                connect = ('<p>Open <code>%s/show/%s</code> in the screen\'s browser.%s The page fits itself to any '
                           'resolution and keeps itself up to date.</p>' % (shown, esc(name), fill_in))
                picture = ""
            else:
                pairs = ([("-", "Whatever its own display file asks for")] if how == "esphome" else []) + \
                    [("", "Every deadline")] + boards
                fields = '<label>Shows<select name="dash">%s</select></label>' % options(
                    pairs, "-" if sc["dash"] is None and how == "esphome" else (sc["dash"] or ""))
                fields += ('<label>Name shown on the screen<input type="text" name="label" value="%s" maxlength="30" '
                           'size="22"></label>' % esc(sc["title"]))
                fields += '<label>Size of lettering<select name="scale">%s</select></label>' % options(
                    list(SIZES.items()), sc["scale"])
                if how == "picture":
                    fields += '<label>Picture turned<select name="turn">%s</select></label>' % options(
                        [(0, "Not turned"), (90, "A quarter turn clockwise"), (180, "Upside down"),
                         (270, "A quarter turn anticlockwise")], sc["turn"])
                if sc["kind"] == "epaper":
                    fields += ('<label>Width in pixels<input class="small" type="number" name="w" min="%d" max="4000" '
                               'value="%d"></label><label>Height in pixels<input class="small" type="number" name="h" '
                               'min="%d" max="4000" value="%d"></label><label>Colours<select name="inks">%s</select></label>'
                               % (MIN_W, sc["w"], MIN_H, sc["h"], options(list(INK_SETS.items()), sc["inks"])))
                if how == "esphome":
                    connect = ('<p><a class="button" href="%s/display-file?name=%s" download>Download its display file'
                               '</a></p><p class="note">The file already holds this screen\'s name and Home Assistant\'s '
                               'address (%s).%s Load it onto the display with the ESPHome builder; the Wi-Fi name and '
                               'password stay in the builder\'s Secrets. A display already running display software 1.3 '
                               'or later does not need it again.%s</p>'
                               % (self.base, esc(name), shown, fill_in,
                                  " This file has not yet been tried on a real E1001." if sc["kind"] == "e1001" else ""))
                elif how == "trmnl":
                    connect = ('<p class="note">A TRMNL device asks the app itself. In the device\'s Wi-Fi set-up, choose '
                               'a custom server and enter <code>%s</code>.%s It then appears on this page under a name '
                               'that starts with trmnl, and shows the most urgent page of the list. This has not yet '
                               'been tried on a real TRMNL.</p>' % (shown, fill_in))
                else:
                    connect = ('<p class="note">The picture, at exactly %d by %d pixels: <code>%s/panel.png?id=%s</code>.%s '
                               'To learn whether it has changed without fetching it, ask <code>%s/check?id=%s</code>: the '
                               'answer is four numbers, the picture\'s version, the seconds to wait before asking again, '
                               'the number of pages and the page to show.%s</p>'
                               % (((sc["h"], sc["w"]) if sc["turn"] in (90, 270) else (sc["w"], sc["h"])) + (
                                   shown, esc(name), fill_in, shown, esc(name),
                                   " There is no display file for this model in the app yet. If the device runs "
                                   "TRMNL's own software, choose the TRMNL kind instead."
                                   if sc["kind"] in ("e1003", "e1004") else "")))
                picture = ('<img class="screen" src="%s/preview.png?id=%s&amp;v=%d" alt="What this screen shows">'
                           % (self.base, esc(name), b.view(sc["shows"], False, sc)["version"]))
            form = ""
            if self.editor:
                form = ('<form method="post" action="%s/screen-save"><input type="hidden" name="name" value="%s">'
                        '<label>Kind of screen<select name="kind">%s</select></label>%s<p><button>Save</button> '
                        '<button class="quiet" name="forget" value="1">Forget this screen</button></p></form>'
                        % (self.base, esc(name), options([(k, v["name"]) for k, v in KINDS.items()], sc["kind"]), fields))
            heading = esc(name)
            if how != "web" and sc["title"] not in ("", name):
                # the name people see, with the name the device itself goes by beside it
                heading = '%s <span class="note">%s</span>' % (esc(sc["title"]), esc(name))
            cards += '<div class="card"><h2>%s</h2><p class="note">%s</p>%s%s%s%s</div>' % (
                heading, esc(sc["name"]), status, form, connect, picture)
        add = ""
        if self.editor:
            add = ('<form class="card" method="post" action="%s/screen-add"><h2>Add a screen</h2><label>Name<input '
                   'type="text" name="name" maxlength="40" required pattern="[A-Za-z0-9_\\-]+" placeholder="reception-tv">'
                   '</label><label>Kind of screen<select name="kind">%s</select></label><button>Add screen</button>'
                   '<p class="note">A name is small letters, digits and hyphens. A display made from a display file adds '
                   'itself here the first time it checks in, and so does a TRMNL device.</p></form>'
                   % (self.base, options([(k, v["name"]) for k, v in KINDS.items()], "web")))
        intro = ('<p>Every screen that shows the list: e-paper displays, and the TVs and monitors that open a web page. '
                 'After changing the kind of a screen, save it, and the settings for that kind appear. The e-paper '
                 'screens are lettered in %s. Each one carries its name in its top bar: change the name here, or '
                 'empty it to show none. The first display is called All deadlines while it shows every deadline.</p>'
                 % esc(STYLES[b.style()]["name"]))
        if not b.terminus and not str(b.opt.get("font") or "").lower().startswith("dejavu"):
            intro += ('<p class="msg err">This system cannot draw Terminus from its own pixel shapes, so the e-paper '
                      'screens are lettered in DejaVu Sans instead. The app\'s log says so when it starts.</p>')
        first_seconds, next_seconds = store.tv_times()
        if self.editor:
            tv = ('<form class="card" method="post" action="%s/tv-times"><h2>A TV that opens a list by its address</h2>'
                  '<label>Seconds on the first page<input class="small" type="number" name="first" min="%d" max="%d" '
                  'value="%d" required></label><label>Seconds on each page after it<input class="small" type="number" '
                  'name="next" min="%d" max="%d" value="%d" required></label><button>Save</button><p class="note">For a '
                  'TV or monitor whose browser opens <code>%s/tv/all</code>, or the address of one dashboard from the '
                  'Dashboards page.%s A list too long for the screen is split into pages, and its first page holds the '
                  'most urgent deadlines. The TV follows a change made here within a minute. A screen added on this '
                  'page has two timings of its own instead.</p></form>'
                  % ((self.base,) + SECONDS + (first_seconds,) + SECONDS + (next_seconds, shown, fill_in)))
        else:
            tv = ('<div class="card"><h2>A TV that opens a list by its address</h2><p class="note">Its first page stays '
                  'for %d seconds, and each page after it for %d.</p></div>' % (first_seconds, next_seconds))
        return intro + cards + tv + add

    def pages_body(self):
        """The Pages page: custom HTML pages for the TVs and monitors."""
        store = self.board.store
        address = self.screen_address().replace(UNKNOWN_HOST, '<b style="color:#b4281e">%s</b>' % UNKNOWN_HOST)
        cards = ""
        for p in store.data.get("pages") or []:
            when = "".join('<option value="%s"%s>%s</option>' % (k, " selected" if k == p.get("when") else "", t)
                           for k, t in PAGE_WHEN)
            if self.editor:
                body = ('<form method="post" action="%s/page-save"><input type="hidden" name="key" value="%s">'
                        '<label>Name<input class="wide" type="text" name="name" value="%s" maxlength="40" required></label>'
                        '<label>On show<select name="when">%s</select></label>'
                        '<label class="block">Content (HTML)<textarea name="html" rows="12" maxlength="%d">%s</textarea>'
                        '</label><p><button>Save</button> <button class="quiet" name="remove" value="1">Remove this page'
                        '</button></p></form>' % (self.base, p["key"], esc(p["name"]), when, PAGE_LIMIT, esc(p["html"])))
            else:
                body = "<pre>%s</pre>" % esc(p["html"])
            cards += ('<div class="card"><h2>%s</h2>%s<p class="note"><a href="%s/page-view?key=%s" target="_blank">See it'
                      '</a>. On its own on a screen: <code>%s/page/%s</code>. To show it in turn with the list, number '
                      'it for a TV on the <a href="%s/displays">Screens page</a>.</p></div>'
                      % (esc(p["name"]), body, self.base, p["key"], address, p["key"], self.base))
        add = ""
        if self.editor:
            add = ('<form class="card" method="post" action="%s/page-add"><h2>Add a page</h2><label>Name<input class="wide" '
                   'type="text" name="name" maxlength="40" required placeholder="For example: Office notices"></label>'
                   '<button>Add page</button><p class="note">It starts with an example to change.</p></form>' % self.base)
        words = "".join("<tr><td><code>%s</code></td><td>%s</td></tr>" % (esc(k), esc(t)) for k, t in PAGE_HELP)
        helps = ('<div class="card"><h2>Words that are filled in</h2><p class="note">Type any of these in a page and '
                 'the app puts the live figure in its place. Add a dashboard\'s short name after a colon to count or list '
                 'that dashboard only, for example <code>{{overdue:hearings}}</code>.</p><table>%s</table>'
                 '<p class="note">Ready-made styles: <code>class="warning"</code> a red box, <code>class="notice"</code> a '
                 'yellow box, <code>class="big"</code> large figures, <code>class="red"</code>, <code>class="centre"'
                 '</code>. A page is ordinary HTML, so it can also carry its own styles and scripts. Pages are shown on '
                 'the TVs and monitors only: an e-paper display shows the list.</p></div>' % words)
        intro = ('<p>A page is a screen of your own wording for the TVs and monitors: a notice, a warning, the day\'s '
                 'figures. It can be shown always, or only while there is something to warn about.</p>')
        return intro + add + cards + helps

    # ---- pages
    def do_GET(self):
        if not self.setup_request():
            return self.send("Open this page from Home Assistant.", code=403)
        url = urlparse(self.path)
        q = parse_qs(url.query)
        path = url.path.strip("/")
        b, store = self.board, self.board.store
        self.dash = slug(q.get("d", [""])[0])
        try:
            if path == "preview.png":
                page = int(q.get("page", ["1"])[0]) if q.get("page", ["1"])[0].isdigit() else 1
                if q.get("id"):
                    name = clean_display(q["id"][0])
                    screen = b.screen(name)
                    low = b.displays.get(name, {}).get("low", False)
                    return self.send(b.png(page, "preview", screen["shows"], low, b.green_pages(name),
                                           screen, b.turns(name)), "image/png")
                # the whole list is shown as on the first display, name and all; a dashboard, as on any display set to it
                first = dict(screen_of(), title="" if self.dash else b.screen(MAIN_DISPLAY)["title"])
                return self.send(b.png(page, "preview", self.dash, green_pages=b.green_pages(), screen=first),
                                 "image/png")
            if path == "display-file":
                name = clean_display(q.get("name", [""])[0])
                screen = b.screen(name)
                text = display_file(screen["kind"], name, screen["dash"], self.screen_address())
                if text is None:
                    return self.go("displays", err="There is no display file for that kind of screen.")
                return self.send(text, "text/yaml; charset=utf-8", filename=name + ".yaml")
            if path == "page-view":
                found = [p for p in store.data.get("pages") or [] if p["key"] == q.get("key", [""])[0]]
                if not found:
                    return self.go("pages", err="That page was not found.")
                return self.send(render_page(b, found[0]), shut_off=True)
            if path == "displays":
                return self.page("displays", "Screens", self.screens_body(), q)
            if path == "pages":
                return self.page("pages", "Pages", self.pages_body(), q)
            if path == "backup.json":
                if not self.editor:
                    return self.go("excel", err="Your account can view the list but not download a backup.")
                with store.lock:
                    whole = json.dumps(store.data, indent=1)
                return self.send(whole, "application/json",
                                 filename="deadline-board-backup-%s.json" % b.now().strftime("%Y-%m-%d"))
            if path in ("export.xlsx", "blank.xlsx"):
                name, data = export_workbook(b, self.user, blank=(path == "blank.xlsx"))
                return self.send(data, XLSX, filename=name)
            if path == "":
                board = store.dashboard(self.dash)
                if self.dash and not board:
                    return self.go("", err="That dashboard is not in the list.")
                v = b.view(self.dash)
                keep = '<input type="hidden" name="d" value="%s">' % self.dash if self.dash else ""
                order = {t["name"]: k for k, t in enumerate(store.data["types"])}
                rows = ""
                tabs = store.tabs()
                for i, r in enumerate(v["rows"]):
                    tier = tier_of(r["date"], v["today"], v["week_days"], v["next_days"], v["tomorrow"])
                    late = r["date"] < v["today"]
                    colour, shows = WEB_INK[tabs[tier]] if tier in tabs else "#fff", BAND_NAMES[tier]
                    acts = ""
                    if self.editor:
                        acts = ('<form class="inline" method="post" action="%s/complete">%s<input type="hidden" name="id" '
                                'value="%d"><button>Completed</button></form> <a href="%s/edit?id=%d">Edit or extend</a>'
                                % (self.base, keep, r["id"], self.base, r["id"]))
                    rows += ('<tr data-i="%d" data-date="%s" data-ref="%s" data-text="%s" data-type="%s" data-n="%d" '
                             'data-orig="%s"%s><td class="tab" style="background:%s"></td><td%s>%s</td><td>%s</td><td>%s</td>'
                             '<td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>'
                             % (i, r["date"].isoformat(), esc(r["ref"]), esc(r["text"]), esc(r["type"]),
                                order.get(r["type"], len(order)), r["orig"].isoformat() if r["orig"] else "",
                                ' data-urgent="1"' if tier == "today" else "",
                                colour, ' class="late"' if late else "", r["date"].strftime("%a %d.%m.%y"), esc(r["ref"]),
                                esc(r["text"]), self.tag(r["type"]), r["orig"].strftime("%d.%m.%y") if r["orig"] else "",
                                "Overdue" if late else shows, acts))
                chips = ""
                if store.data["dashboards"]:
                    chips = '<p class="chips"><a href="%s/"%s>Every deadline</a>%s</p>' % (
                        self.base, "" if self.dash else ' class="on"',
                        "".join('<a href="%s/?d=%s"%s>%s</a>' % (self.base, d["key"],
                                                                 ' class="on"' if d["key"] == self.dash else "",
                                                                 esc(d["name"])) for d in store.data["dashboards"]))
                offer = ""
                if q.get("offer", [""])[0].isdigit():
                    offer = self.fee_offer(store.find(int(q["offer"][0])), keep)
                add = ""
                if self.editor:
                    add = ('<form class="card" method="post" action="%s/add">%s<h2>Add a deadline</h2>'
                           '%s<button>Add</button><p class="note">About 35 characters of the deadline fit on the '
                           'small screen.</p><p><a class="button quiet" id="several-open" href="%s/?several=1%s#several">'
                           'Add several deadlines for one case</a></p></form>'
                           % (self.base, keep, self.fields(), self.base, ("&amp;d=" + self.dash) if self.dash else ""))
                    add += self.several_dialog(keep, b.draft(q.get("again", [""])[0]), bool(q.get("several")),
                                               q.get("err", [""])[0])
                none = "No live deadlines of these types." if board else "No live deadlines."

                def head(name, words):
                    return '<th><button type="button" class="sort" data-sort="%s">%s</button></th>' % (name, words)

                table = (self.list_tools({r["type"] for r in v["rows"]})
                         + '<table class="long" id="list" data-key="live:%s" data-first="date"><thead><tr><th></th>%s%s%s%s%s'
                         '<th>Shows as</th><th></th></tr></thead><tbody>%s</tbody></table><script>%s</script>'
                         % (esc(self.dash), head("date", "Date due"), head("ref", "Case ref"), head("text", "Deadline"),
                            head("n", "Type"), head("orig", "Original date"), rows, LIST_JS)) if rows else \
                    "<p>%s</p>" % none
                if self.editor:
                    table += "<script>%s</script>" % SEVERAL_JS
                screens = "".join('<img class="screen" src="%s/preview.png?page=%d&amp;d=%s&amp;v=%d" width="800" '
                                  'height="480" alt="Display page %d">' % (self.base, n, self.dash, v["version"], n)
                                  for n in range(1, len(v["pages"]) + 1))
                if board:
                    below = ('<h2>On a display set to this dashboard</h2><p class="note">Types shown: %s. '
                             '<a href="%s/dashboards">Change them, or see how to put this dashboard on a TV, a card or '
                             'an extra reTerminal</a>.</p>' % (esc(", ".join(board["types"])), self.base)) + screens
                else:
                    below = "<h2>On the display</h2>" + self.displays_note() + screens
                alerts = "".join('<p class="msg err">%s</p>' % esc(m) for m in b.alerts())
                title = "Deadlines: " + board["name"] if board else "Deadlines"
                return self.page("", title, alerts + chips + offer + add + table + below, q)
            if path == "dashboards":
                cards = ""
                for d in store.data["dashboards"]:
                    form = ""
                    if self.editor:
                        form = ('<form method="post" action="%s/dash-save"><input type="hidden" name="key" value="%s">'
                                '<label>Name<input class="wide" type="text" name="name" value="%s" maxlength="40" '
                                'required></label>%s<button>Save</button> '
                                '<button class="quiet" name="remove" value="1">Remove this dashboard</button></form>'
                                % (self.base, d["key"], esc(d["name"]), self.type_ticks(d["types"])))
                    else:
                        form = '<p>Types: %s</p>' % esc(", ".join(d["types"]))
                    cards += '<div class="card"><h2>%s</h2>%s%s</div>' % (esc(d["name"]), form,
                                                                         self.where_rows(d["key"], d["name"]))
                add = ""
                if self.editor:
                    add = ('<form class="card" method="post" action="%s/dash-add"><h2>Add a dashboard</h2>'
                           '<label>Name<input class="wide" type="text" name="name" maxlength="40" required '
                           'placeholder="For example: Trials and hearings"></label>'
                           '<p class="note" style="margin:0 0 6px">Tick the types it should show.</p>%s'
                           '<button>Add dashboard</button></form>' % (self.base, self.type_ticks()))
                intro = ('<p>A dashboard is a named selection of deadline types. Each one can be opened here, shown on '
                         'a TV, added as a card to a Home Assistant dashboard, or given to an extra reTerminal. The '
                         'first display is not affected: it goes on showing every deadline.</p>')
                whole = ('<div class="card"><h2>Every deadline</h2><p class="note">The whole list can be put on the '
                         'same kinds of screen.</p>%s</div>' % self.where_rows("", "the whole list"))
                return self.page("dashboards", "Dashboards", intro + add + cards + whole, q)
            if path == "edit":
                it = store.find(int(q.get("id", ["0"])[0] or 0))
                if not it or it.get("done") or not self.editor:
                    return self.go("", err="That deadline is not available to edit.")
                # An agreed extension is usually so many days from the date now due: four links fill that date in.
                due = dt.date.fromisoformat(it["date"])
                try:
                    by = int(q.get("by", ["0"])[0])
                except ValueError:
                    by = 0
                offers, filled, said = "", "", ""
                for days in EXTEND_DAYS:
                    try:
                        day = due + dt.timedelta(days=days)
                    except OverflowError:
                        # A date typed with the year 9999 by mistake: there is no date that many days later, so
                        # there is no link for it. The page must still open, because it is where the date is put right.
                        continue
                    odd = ("a " + day.strftime("%A")) if day.weekday() >= 5 else bank_holiday(day)
                    words = "Filled in %s, which is %d days after the date now due.%s Select Extend to record it." % (
                        long_date(day), days, (" That is %s." % odd) if odd else "")
                    offers += (' <a class="button quiet" href="%s/edit?id=%d&amp;by=%d" data-date="%s" data-says="%s">'
                               '%d days</a>' % (self.base, it["id"], days, day.isoformat(), esc(words), days))
                    if days == by:
                        filled, said = day.isoformat(), words
                choose = ('<p>Extend by%s</p><p class="note">Each fills in the date that many days after the date now '
                          'due, %s. Nothing is recorded until you select Extend.</p>'
                          % (offers, long_date(due))) if offers else ""
                body = ('<form class="card" method="post" action="%s/edit"><input type="hidden" name="id" value="%d">'
                        '<h2>Correct the details</h2>%s<button>Save changes</button></form>'
                        '<form class="card" id="extend" method="post" action="%s/extend"><input type="hidden" name="id" '
                        'value="%d"><h2>Record an agreed extension</h2><label>New date due'
                        '<input type="date" name="date" value="%s" required></label><button>Extend</button>%s'
                        '<p class="msg" id="extend-says" aria-live="polite">%s</p>'
                        '<p class="note">The current date is kept as the original date.</p></form><script>%s</script>'
                        '<form class="card" method="post" action="%s/delete" onsubmit="return confirm(\'Delete this '
                        'deadline? Use Completed instead if it has been dealt with.\')"><input type="hidden" name="id" '
                        'value="%d"><h2>Entered by mistake?</h2><button class="danger">Delete'
                        '</button></form><p><a href="%s/">Back to the list</a></p>'
                        % (self.base, it["id"], self.fields(it), self.base, it["id"], filled, choose,
                           esc(said), EXTEND_JS, self.base, it["id"], self.base))
                return self.page("", "Edit deadline", body, q)
            if path == "completed":
                done = sorted((i for i in store.data["items"] if i.get("done")),
                              key=lambda i: i.get("done_at") or "", reverse=True)[:300]
                order = {t["name"]: k for k, t in enumerate(store.data["types"])}
                rows = ""
                for k, i in enumerate(done):
                    act = ""
                    if self.editor:
                        act = ('<form class="inline" method="post" action="%s/restore"><input type="hidden" name="id" '
                               'value="%d"><button class="quiet">Restore</button></form>' % (self.base, i["id"]))
                    rows += ('<tr data-i="%d" data-date="%s" data-ref="%s" data-text="%s" data-type="%s" data-n="%d" '
                             'data-done="%s" data-by="%s"><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td>'
                             '<td>%s</td></tr>' % (
                                 k, esc(i["date"]), esc(i["ref"]), esc(i["text"]), esc(i["type"]),
                                 order.get(i["type"], len(order)), esc(i.get("done_at") or ""), esc(i.get("done_by") or ""),
                                 uk(i["date"]), esc(i["ref"]), esc(i["text"]), self.tag(i["type"]),
                                 esc((i.get("done_at") or "").replace("T", " ")), esc(i.get("done_by")), act))

                def head(name, words):
                    return '<th><button type="button" class="sort" data-sort="%s">%s</button></th>' % (name, words)

                body = (self.list_tools({i["type"] for i in done}, "completed deadline")
                        + '<table class="long" id="list" data-key="done" data-noun="completed deadline" '
                        'data-first="done" data-first-down="1"><thead><tr>%s%s%s%s%s%s<th></th></tr></thead>'
                        '<tbody>%s</tbody></table><script>%s</script>'
                        % (head("date", "Date due"), head("ref", "Case ref"), head("text", "Deadline"), head("n", "Type"),
                           head("done", "Completed"), head("by", "By"), rows, LIST_JS)) if rows else \
                    "<p>Nothing completed yet.</p>"
                return self.page("completed", "Completed deadlines", body, q)
            if path == "types":
                used = {i["type"] for i in store.data["items"]}
                rows = ""
                def choices(chosen):
                    def pick(names):
                        return "".join('<option%s>%s</option>' % (" selected" if c == chosen else "", c) for c in names)
                    return pick(PLAIN_COLOURS) + '<optgroup label="Mixed from two inks">%s</optgroup>' % pick(MIXES)

                known = '<datalist id="families">%s</datalist>' % "".join(
                    '<option value="%s">' % esc(family) for family, _ in self.families())
                for n, t in enumerate(store.data["types"]):
                    fill, edge = tag_colours(t)
                    if self.editor:
                        rows += ('<tr><form method="post" action="%s/types"><input type="hidden" name="n" value="%d">'
                                 '<td>%s</td><td><input type="text" name="rename" value="%s" maxlength="40" size="17" '
                                 'required></td><td><input type="text" name="family" value="%s" maxlength="40" '
                                 'size="16" list="families"></td><td><select name="fill">%s</select></td>'
                                 '<td><select name="edge">%s</select></td><td><input type="text" name="label" value="%s" '
                                 'maxlength="13" size="13"></td><td><button class="quiet">Save</button> %s</td></form></tr>'
                                 % (self.base, n, self.tag(t["name"]), esc(t["name"]), esc(t["family"]), choices(fill),
                                    choices(edge),
                                    esc(t["label"]), "" if t["name"] in used else
                                    '<button class="quiet" name="remove" value="1">Remove</button>'))
                    else:
                        rows += "<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td></td></tr>" % (
                            self.tag(t["name"]), esc(t["name"]), esc(t["family"]), fill, edge, esc(t["label"]))
                add = ""
                if self.editor:
                    add = ('<form class="card" method="post" action="%s/types"><h2>Add a type</h2>'
                           '<label>Type<input type="text" name="name" maxlength="40" required></label>'
                           '<label>Family<input type="text" name="family" maxlength="40" value="Other" list="families">'
                           '</label><label>Background<select name="fill">%s</select></label>'
                           '<label>Outline<select name="edge">%s</select></label>'
                           '<label>Short label (13 characters)<input type="text" name="label" maxlength="13" required>'
                           '</label><button>Add type</button></form>' % (self.base, choices("White"), choices("Black")))
                tab = ""
                if self.editor:
                    tabs = store.tabs()

                    def days(key):
                        n = b.days(key)
                        return "%d day%s" % (n, "" if n == 1 else "s")

                    nwd = next_working_day(b.now().date(), b.opt.get("office_days"))
                    bands = (("today", "Today, and overdue"),
                             ("tomorrow", "Next working day: now %s" % nwd.strftime("%a %d.%m")),
                             ("week", "This week: the %s after it" % days("this_week_days")),
                             ("next", "Next week: the %s after those" % days("next_week_days")))
                    picks = "".join(
                        '<label><span class="swatch" style="background:%s"></span>%s<select name="tab_%s">%s</select>'
                        '</label>' % (WEB_INK[tabs[band]], esc(words), band,
                                      choices(tabs[band]).replace("<option>White</option>", ""))
                        for band, words in bands)
                    tab = ('<form class="card" method="post" action="%s/types"><h2>Tabs for deadlines due soon</h2>%s'
                           '<p><button>Save</button> <button class="quiet" name="standard" value="1">Back to the '
                           'starting colours</button></p><p class="note">The tab at the left of a deadline, on every '
                           'screen. A deadline due today or on the next working day, or overdue, is also in the largest '
                           'lettering. The starting colours are %s.</p><p class="note">The next working day is the '
                           'first day after today that is one of the Office days and not a bank holiday: on a Friday '
                           'that is Monday, or Tuesday after a bank holiday Monday. A deadline dated on the days in '
                           'between has the same tab. The bank holidays are the standard ones in England and Wales.'
                           '</p><p class="note">Office days, and the number of days counted as this week and as next '
                           'week, are set in the app\'s Configuration tab. A screen without the inks of a colour shows '
                           'a black tab for today and the next working day, and a striped tab for the two weeks.</p>'
                           '</form>'
                           % (self.base, picks, ", ".join(TAB_DEFAULTS[band].lower() for band in BANDS)))
                body = add + tab + self.chart_card() + known + (
                    '<table class="long"><thead><tr><th>Tag</th><th>Type</th><th>Family</th><th>Background</th><th>Outline</th>'
                    '<th>Short label on the display</th><th></th></tr></thead><tbody>%s</tbody></table>'
                    '<p class="note">Each type\'s tag has a '
                    'background and an outline, so two types can share one and differ in the other. Choose the same '
                    'colour for both to get a solid tag. The first six colours are the display\'s own inks. The others '
                    'are mixed: two of the inks side by side, pixel by pixel, which the eye blends into one colour at '
                    'reading distance. This page shows the blend. The lettering is black on a light colour and white '
                    'on a dark one, and on a mixed colour it has a thin edge to keep it clear. A screen with fewer inks '
                    'draws a mixed colour from the inks it has.</p><p class="note">Types with the same family are '
                    'listed together when a deadline is added and on the Dashboards page. A type in use cannot be '
                    'removed. Changing a type\'s name carries its deadlines, completed records and dashboards over to '
                    'the new name. The types are kept in this '
                    'installation\'s own list: updating the app never removes or resets them.</p>' % rows)
                return self.page("types", "Deadline types", body, q)
            if path == "changes":
                return self.page("changes", "What changed in each version",
                                 changes_html(read_changes()) or "<p>The list of changes was not found.</p>", q)
            if path == "history":
                rows = "".join("<tr><td>%s</td><td>%s</td><td>%s</td></tr>" % (
                    esc(h["at"].replace("T", " ")), esc(h["by"]), esc(h["what"]))
                    for h in reversed(store.data["history"][-300:]))
                body = ('<table class="long"><thead><tr><th>When</th><th>Who</th><th>What</th></tr></thead>'
                        '<tbody>%s</tbody></table>' % rows) if rows else \
                    "<p>No changes recorded yet.</p>"
                return self.page("history", "History of changes", body, q)
            if path == "excel":
                body = ('<div class="card"><h2>Export</h2><p>Downloads the list as an Excel workbook: the live '
                        'deadlines on the Deadlines sheet, with a record of the completed ones. It has the same layout '
                        'as the import workbook, so it can be imported again, here or into a new installation.</p>'
                        '<a class="button" href="%s/export.xlsx" download>Export to Excel</a></div>' % self.base)
                if self.editor:
                    body += ('<form class="card" method="post" action="%s/import" enctype="multipart/form-data">'
                             '<h2>Import</h2><p>Adds the rows of a workbook to the list. Importing only adds: rows '
                             'already in the list and rows marked Completed are left out, and nothing in the list is '
                             'changed or removed.</p><label>Workbook (.xlsx)<input type="file" name="file" '
                             'accept=".xlsx" required></label><button>Import</button>'
                             '<p class="note">Start from a <a href="%s/blank.xlsx" download>blank workbook</a>, which '
                             'already holds the current types. To change a deadline that is in the list, use the '
                             'Deadlines page.</p></form>' % (self.base, self.base))
                    body += ('<div class="card"><h2>Backup of everything</h2><p>One file holding the whole of this '
                             'installation\'s list: live and completed deadlines, types, dashboards, screens, pages and '
                             'history. Download one before a big change, or to move everything to another installation. '
                             'Excel carries the deadlines and types only.</p>'
                             '<a class="button" href="%s/backup.json" download>Download a backup</a></div>'
                             '<form class="card" method="post" action="%s/restore-backup" enctype="multipart/form-data" '
                             'onsubmit="return confirm(\'Replace everything in this installation with the content of the '
                             'backup file?\')"><h2>Restore from a backup</h2><p>Replaces everything here with the content '
                             'of a backup file. The list as it is now is set aside in the app\'s data folder first.</p>'
                             '<label>Backup file (.json)<input type="file" name="file" accept=".json" required></label>'
                             '<button class="danger">Restore</button></form>' % (self.base, self.base))
                return self.page("excel", "Excel and backup", body, q)
            return self.send("Not found", code=404)
        except Exception:
            LOG.exception("page failed: %s", self.path)
            return self.send("Something went wrong. See the app's log.", code=500)

    # ---- changes
    def do_POST(self):
        if not self.setup_request():
            return self.send("Open this page from Home Assistant.", code=403)
        path = urlparse(self.path).path.strip("/")
        length = int(self.headers.get("Content-Length") or 0)
        if length > UPLOAD_LIMIT:
            return self.go("excel" if path in ("import", "restore-backup") else "", err="That is too large to accept.")
        body = self.rfile.read(length)
        kind = self.headers.get("Content-Type", "")
        upload = kind.startswith("multipart/form-data")
        many = {} if upload else parse_qs(body.decode("utf-8", "replace"), keep_blank_values=True)
        form = {k: v[0] for k, v in many.items()}
        b, store = self.board, self.board.store
        if not self.editor:
            return self.go("", err="Your account can view the list but not change it.")
        self.dash = slug(form.get("d", ""))
        home = ("?d=" + self.dash) if self.dash and store.dashboard(self.dash) else ""
        try:
            with store.lock:
                if path == "add":
                    vals, err = check_fields(store, form)
                    if err:
                        return self.go(home, err=err)
                    it = store.add(self.user, vals["date"], vals["ref"], vals["text"], vals["type"], vals["orig"])
                    if store.trial_type(it["type"]) and int(b.opt.get("hearing_fee_days") or 0) > 0:
                        return self.go(home + ("&" if home else "?") + "offer=%d" % it["id"], msg="Added.")
                    return self.go(home, msg="Added.")
                if path == "add-several":
                    once = form.get("once", "")[:40]
                    if b.accepted(once):
                        return self.go(home, msg="Those deadlines are already in the list: the form was sent twice, "
                                       "and was added once.")
                    ref = (form.get("ref") or "").strip()
                    typed = [many.get(name, []) for name in ("date", "text", "type")]
                    rows, errors, good = [], {}, []
                    for k in range(max(len(column) for column in typed)):
                        date, text, kind = [(column[k] if k < len(column) else "").strip() for column in typed]
                        if not date and not text:
                            continue                  # a row left empty; a type chosen alone does not count
                        vals, err = check_fields(store, dict(date=date, ref="-", text=text, type=kind))      # the case is checked below
                        if err:
                            errors[len(rows)] = err
                        else:
                            good.append(vals)
                        rows.append((date, text, kind))
                    problem = ""
                    if not ref or len(ref) > 20:
                        problem = "Enter a case reference of up to 20 characters. Nothing was added."
                    elif len(rows) > SEVERAL_MAX:
                        problem = "At most %d deadlines can be added in one go. Nothing was added." % SEVERAL_MAX
                    elif errors:
                        problem = "Nothing was added: %s. See the note beside %s." % (
                            "one row cannot be accepted" if len(errors) == 1 else "%d rows cannot be accepted" % len(errors),
                            "it" if len(errors) == 1 else "each")
                    elif not good:
                        problem = "Fill in at least one row: the date due, the deadline and its type. Nothing was added."
                    if problem:
                        again = "again=" + b.keep_draft(dict(ref=ref[:20], rows=rows[:SEVERAL_MAX], errors=errors))
                        return self.go(home + ("&" if home else "?") + again, err=problem)
                    added = [store.add(self.user, v["date"], ref, v["text"], v["type"]) for v in good]
                    b.accepted(once, now_too=True)
                    done = "Added %d deadline%s for %s." % (len(added), "" if len(added) == 1 else "s", ref)
                    trial = next((it for it in added if store.trial_type(it["type"])), None)
                    if trial and int(b.opt.get("hearing_fee_days") or 0) > 0:
                        return self.go(home + ("&" if home else "?") + "offer=%d" % trial["id"], msg=done)
                    return self.go(home, msg=done)
                if path == "import":
                    name, data = uploaded_file(kind, body) if upload else (None, None)
                    if not data:
                        return self.go("excel", err="Choose a workbook to import first.")
                    worked, message = import_workbook(b, self.user, data, name or "the workbook")
                    return self.go("excel", **({"msg": message} if worked else {"err": message}))
                if path == "restore-backup":          # "restore" is a completed deadline, further down
                    name, data = uploaded_file(kind, body) if upload else (None, None)
                    if not data:
                        return self.go("excel", err="Choose a backup file first.")
                    problem = store.restore(data, self.user, name or "a backup file")
                    if problem:
                        return self.go("excel", err=problem)
                    b.changed.clear()
                    return self.go("excel", msg="Restored: the list now holds %d live deadlines and %d types."
                                   % (len(store.live()), len(store.data["types"])))
                if path in ("dash-add", "dash-save"):
                    name = form.get("name", "").strip()[:40]
                    types = [t for t in many.get("types", []) if t in store.type_names()]
                    if path == "dash-save":
                        d = store.dashboard(form.get("key", ""))
                        if not d:
                            return self.go("dashboards", err="That dashboard was not found.")
                        if form.get("remove"):
                            store.data["dashboards"].remove(d)
                            store.note(self.user, "Removed the dashboard " + d["name"])
                            return self.go("dashboards", msg="Dashboard removed.")
                    if not name or not types:
                        return self.go("dashboards", err="Give the dashboard a name and tick at least one type.")
                    if path == "dash-add":
                        key = stem = slug(name) or "dashboard"
                        n = 1
                        while key == "all" or store.dashboard(key):
                            n += 1
                            key = "%s_%d" % (stem[:26], n)
                        store.data["dashboards"].append(dict(key=key, name=name, types=types))
                        store.note(self.user, "Added the dashboard %s (%s)" % (name, ", ".join(types)))
                        return self.go("dashboards", msg="Dashboard added.")
                    d.update(name=name, types=types)
                    store.note(self.user, "Changed the dashboard %s (%s)" % (name, ", ".join(types)))
                    return self.go("dashboards", msg="Dashboard saved.")
                if path == "tv-times":
                    values = [form.get(key, "").strip() for key in ("first", "next")]
                    if not all(re.fullmatch(r"[0-9]{1,5}", v) and SECONDS[0] <= int(v) <= SECONDS[1] for v in values):
                        return self.go("displays", err="Enter a whole number of seconds from %d to %d for each." % SECONDS)
                    times = (int(values[0]), int(values[1]))
                    if times != store.tv_times():
                        store.data["tv"] = dict(first=times[0], next=times[1])
                        store.note(self.user, "Set a TV that opens a list by its address to stay %d seconds on its "
                                   "first page and %d on each page after it" % times)
                    return self.go("displays", msg="TV timings saved.")
                if path in ("screen-add", "screen-save"):
                    name = re.sub(r"[^a-z0-9_-]", "", (form.get("name") or "").strip().lower())[:40]
                    screens = store.data.setdefault("screens", {})
                    known = name in screens or name in b.displays
                    if not name or (path == "screen-add") == known:
                        return self.go("displays", err="There is already a screen with that name." if name and known
                                       else "Give the screen a name of small letters, digits and hyphens.")
                    if form.get("forget"):
                        b.forget_display(name)
                        store.note(self.user, "Forgot the screen " + name)
                        return self.go("displays", msg="Screen forgotten. A display is listed again if it checks in.")
                    mine = dict(screens.get(name) or {})
                    kind = form.get("kind") if form.get("kind") in KINDS else "e1002"
                    if kind != mine.get("kind", "e1002"):
                        # another kind of screen: its own settings start afresh
                        mine = {k: v for k, v in mine.items() if k in ("key", "mac", "label")}
                        form = {k: v for k, v in form.items() if k in ("name", "kind")}
                    mine["kind"] = kind
                    how = KINDS[kind]["how"]
                    dash = form.get("dash", "-" if how == "esphome" else "")
                    mine["dash"] = None if dash == "-" else (slug(dash) if store.dashboard(slug(dash)) else "")
                    for key, low, high in (("scale", 1, 4), ("turn", 0, 270), ("w", MIN_W, 4000), ("h", MIN_H, 4000),
                                           ("seconds",) + SECONDS, ("first_seconds",) + SECONDS):
                        value = form.get(key, "").strip()
                        if value.isdigit() and low <= int(value) <= high:
                            mine[key] = int(value)
                    if form.get("inks") in INK_SETS:
                        mine["inks"] = form["inks"]
                    if "label" in form:
                        # The name in the picture's top bar. The name the screen has anyway is not kept as
                        # a choice, so that it can still follow what the screen shows.
                        label = form["label"].strip()[:30]
                        if label == default_title(name, b.screen(name)["shows"]):
                            mine.pop("label", None)
                        else:
                            mine["label"] = label
                    if how == "web":
                        order = sorted((int(v), form.get("item_" + k[6:], "")) for k, v in form.items()
                                       if k.startswith("order_") and v.strip().isdigit())
                        mine["items"] = [item for _, item in order if item][:30]
                    screens[name] = mine
                    sc = screen_of(mine)
                    store.note(self.user, "%s the screen %s: %s" % ("Added" if path == "screen-add" else "Set up", name,
                                                                    sc["name"]))
                    return self.go("displays", msg="Screen added." if path == "screen-add" else "Screen saved.")
                if path in ("page-add", "page-save"):
                    pages = store.data.setdefault("pages", [])
                    name = (form.get("name") or "").strip()[:40]
                    if path == "page-add":
                        key = slug(name)
                        if not key or key in [p["key"] for p in pages] or len(pages) >= 30:
                            return self.go("pages", err="Give the page a name that is not already in use.")
                        pages.append(dict(key=key, name=name, when="always", html=PAGE_EXAMPLE))
                        store.note(self.user, "Added the page " + name)
                        return self.go("pages", msg="Page added. Change its content below.")
                    found = [p for p in pages if p["key"] == form.get("key")]
                    if not found:
                        return self.go("pages", err="That page was not found.")
                    page = found[0]
                    if form.get("remove"):
                        pages.remove(page)
                        for mine in (store.data.get("screens") or {}).values():
                            if mine.get("items"):
                                mine["items"] = [i for i in mine["items"] if i != "page:" + page["key"]]
                        store.note(self.user, "Removed the page " + page["name"])
                        return self.go("pages", msg="Page removed.")
                    page.update(name=name or page["name"], html=form.get("html", "")[:PAGE_LIMIT],
                                when=form.get("when") if form.get("when") in dict(PAGE_WHEN) else "always")
                    store.note(self.user, "Changed the page " + page["name"])
                    return self.go("pages", msg="Page saved.")
                if path == "display-forget":
                    name = clean_display(form.get("name"))
                    if name not in b.displays:
                        return self.go("", err="That display was not found.")
                    b.forget_display(name)
                    store.note(self.user, "Forgot the display " + name)
                    return self.go("", msg="Display forgotten. It will be listed again if it checks in.")
                if path == "types":
                    if "week_tab" in form:
                        form.setdefault("tab_week", form["week_tab"])      # the form of versions 1.6 and 1.7
                    if form.get("standard") or any("tab_" + band in form for band in BANDS):
                        tabs = store.tabs()
                        wanted = dict(TAB_DEFAULTS) if form.get("standard") else {
                            band: form.get("tab_" + band, tabs[band]) for band in BANDS}
                        if any(colour not in TAG_COLOURS or colour == "White" for colour in wanted.values()):
                            return self.go("types", err="Choose one of the colours in the list.")
                        changed = [band for band in BANDS if wanted[band] != tabs[band]]
                        if changed:
                            store.data["tabs"] = {band: colour for band, colour in wanted.items()
                                                  if colour != TAB_DEFAULTS[band]}
                            store.note(self.user, "Changed the tab for deadlines due " + "; ".join(
                                "%s to %s" % (BAND_DUE[band], wanted[band]) for band in changed))
                        return self.go("types", msg="The tabs are back to their starting colours."
                                       if form.get("standard") else "Tab colours saved.")
                    if form.get("chart"):
                        name = clean_display(form.get("display", ""))
                        if name not in b.e_paper():
                            return self.go("types", err="That display was not found.")
                        if form["chart"] == "on":
                            until = b.show_chart(name)
                            store.note(self.user, "Put the colour chart on the display %s until %s"
                                       % (name, until.strftime("%H:%M")))
                            return self.go("types", msg="The colour chart is set until %s. It appears at the display's "
                                           "next check: on a reTerminal, press the green button to see it at once."
                                           % until.strftime("%H:%M"))
                        b.show_chart(name, False)
                        store.note(self.user, "Took the colour chart off the display " + name)
                        return self.go("types", msg="The colour chart is off. The display fetches its list at its next "
                                       "check: on a reTerminal, press the green button to bring the list back at once.")
                    if "name" in form:
                        name = form["name"].strip()
                        if not name or name in store.type_names():
                            return self.go("types", err="Enter a type name that is not already in the list.")
                        fill = form.get("fill") if form.get("fill") in TAG_COLOURS else "White"
                        fill, edge = tag_colours(dict(fill=fill, edge=form.get("edge") or "Black"))
                        store.data["types"].append(new_type(name, form.get("family", "Other").strip()[:40] or "Other",
                                                            fill, edge, form.get("label", name).strip()[:13] or name[:13]))
                        store.note(self.user, "Added type %s (%s background, %s outline)" % (name, fill, edge))
                        return self.go("types", msg="Type added.")
                    n = int(form.get("n", "-1"))
                    if not 0 <= n < len(store.data["types"]):
                        return self.go("types", err="That type was not found.")
                    t = store.data["types"][n]
                    if form.get("remove"):
                        if any(i["type"] == t["name"] for i in store.data["items"]):
                            return self.go("types", err="That type is in use and cannot be removed.")
                        store.data["types"].pop(n)
                        for d in store.data["dashboards"]:
                            d["types"] = [x for x in d["types"] if x != t["name"]]
                        store.note(self.user, "Removed type " + t["name"])
                        return self.go("types", msg="Type removed.")
                    wanted = form.get("rename", t["name"]).strip()
                    if wanted != t["name"]:
                        problem = store.rename_type(t["name"], wanted, self.user)
                        if problem:
                            return self.go("types", err=problem)
                    fill, edge = tag_colours(t)                  # a colour the screen does not have changes nothing
                    fill = form.get("fill") if form.get("fill") in TAG_COLOURS else fill
                    edge = form.get("edge") if form.get("edge") in TAG_COLOURS else edge
                    fill, edge = tag_colours(dict(fill=fill, edge=edge))
                    t.update(new_type(t["name"], form.get("family", t["family"]).strip()[:40] or t["family"], fill, edge,
                                      form.get("label", t["label"]).strip()[:13] or t["label"]))
                    store.note(self.user, "Changed type %s (family %s, %s background, %s outline, label %s)"
                               % (t["name"], t["family"], fill, edge, t["label"]))
                    return self.go("types", msg="Type saved.")
                it = store.find(int(form.get("id", "0") or 0))
                if not it:
                    return self.go(home, err="That deadline was not found.")
                if path == "edit":
                    vals, err = check_fields(store, form)
                    if err:
                        return self.go("edit?id=%d" % it["id"], err=err)
                    before = store.describe(it)
                    it.update(date=vals["date"].isoformat(), ref=vals["ref"], text=vals["text"], type=vals["type"],
                              orig=vals["orig"].isoformat() if vals["orig"] else None)
                    store.note(self.user, "Changed %s to %s" % (before, store.describe(it)))
                    return self.go("", msg="Saved.")
                if path == "extend":
                    new = parse_date(form.get("date"))
                    if new is None:
                        return self.go("edit?id=%d" % it["id"], err="Enter the new date due.")
                    old = it["date"]
                    if not it.get("orig"):
                        it["orig"] = old
                    it["date"] = new.isoformat()
                    store.note(self.user, "Extended %s %s from %s to %s" % (it["ref"], it["text"], uk(old), uk(it["date"])))
                    return self.go("", msg="Extension recorded.")
                if path == "complete":
                    it.update(done=True, done_by=self.user, done_at=dt.datetime.now().isoformat(timespec="seconds"))
                    store.note(self.user, "Completed " + store.describe(it))
                    return self.go(home, msg="Marked as completed. It can be restored from the Completed page.")
                if path == "restore":
                    it.update(done=False, done_by=None, done_at=None)
                    store.note(self.user, "Restored " + store.describe(it))
                    return self.go("completed", msg="Restored to the live list.")
                if path == "delete":
                    store.data["items"].remove(it)
                    store.note(self.user, "Deleted " + store.describe(it))
                    return self.go("", msg="Deleted.")
            return self.send("Not found", code=404)
        except Exception:
            LOG.exception("change failed: %s", self.path)
            return self.go("", err="Something went wrong and nothing was changed. See the app's log.")
        finally:
            push_soon(b)


def set_time_zone():
    """Home Assistant hands its time zone to apps as TZ. If it is missing, ask for it."""
    if os.environ.get("TZ"):
        return
    zone, token = container_env("TZ"), container_env("SUPERVISOR_TOKEN")
    try:
        if not zone and token:
            req = urllib.request.Request(HA_URL + "/config", headers={"Authorization": "Bearer " + token})
            with urllib.request.urlopen(req, timeout=5) as resp:
                zone = json.load(resp).get("time_zone")
    except Exception as exc:
        LOG.warning("could not read Home Assistant's time zone: %s", exc)
    if zone:
        os.environ["TZ"] = zone
        time.tzset()


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    LOG.info("Deadline board %s starting", VERSION)
    set_time_zone()
    options = {}
    opt_path = os.path.join(DATA_DIR, "options.json")
    if os.path.exists(opt_path):
        with open(opt_path, encoding="utf-8") as f:
            options = json.load(f)
    today = os.environ.get("BOARD_TODAY")
    board = Board(Store(os.path.join(DATA_DIR, "deadlines.json")), options,
                  dt.date.fromisoformat(today) if today else None,
                  status_path=os.path.join(DATA_DIR, "displays.json"))
    DisplayHandler.board = PageHandler.board = board
    display = ThreadingHTTPServer(("0.0.0.0", DISPLAY_PORT), DisplayHandler)
    threading.Thread(target=display.serve_forever, daemon=True).start()
    LOG.info("deadline board: the time here is %s", dt.datetime.now().astimezone().strftime("%a %d.%m.%Y %H:%M %Z"))
    LOG.info("deadline board: page on %d, display addresses on %d, %d live deadlines",
             PAGE_PORT, DISPLAY_PORT, len(board.store.live()))
    threading.Thread(target=push_forever, args=(board,), daemon=True).start()
    push_soon(board)
    ThreadingHTTPServer(("0.0.0.0", PAGE_PORT), PageHandler).serve_forever()


if __name__ == "__main__":
    main()
