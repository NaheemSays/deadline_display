"""Tests for app 1.7: the header bar that stays in place, sorting and filtering, several deadlines for one case.

Part 1 talks to the running app as a browser's forms would. Part 2 drives a real browser.
Run:  python3 tests/test_1_7_page.py
"""
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

import kit
import rig_8dec as rig

DATA = kit.work("test-1-7") + "/data"
DISPLAY, PAGE = 18480, 18499
PASS, FAIL = [], []
URL = "http://127.0.0.1:%d" % PAGE


def ok(label, cond, detail=""):
    (PASS if cond else FAIL).append(label)
    print(("  ok    " if cond else "  FAIL  ") + label + ((" -> " + str(detail)[:500]) if detail and not cond else ""))


def get(path, user="nico"):
    req = urllib.request.Request(URL + path, headers={"X-Remote-User-Name": user})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read().decode()


def post(path, fields, user="nico"):
    """Send a form (a list of pairs, so that a name can repeat). Returns (address arrived at, the page there)."""
    req = urllib.request.Request(URL + path, method="POST", data=urllib.parse.urlencode(fields).encode(),
                                 headers={"X-Remote-User-Name": user, "Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return urllib.parse.unquote(r.geturl()), r.read().decode()


def saved():
    return json.load(open(DATA + "/deadlines.json"))


def live(ref=None):
    return [i for i in saved()["items"] if not i.get("done") and (ref is None or i["ref"] == ref)]


def several(ref, rows, user="nico", **extra):
    fields = [("ref", ref)] + list(extra.items())
    for date, text, kind in rows:
        fields += [("date", date), ("text", text), ("type", kind)]
    return post("/add-several", fields, user)


board = rig.make(DATA, editors=("nico",))
app = rig.start(DATA, DISPLAY, PAGE)
try:
    print("PART 1: the pages and the form, as sent and received")
    home = get("/")
    ok("the app is the version under test", board.VERSION == kit.VERSION and kit.FOOT in home)
    ok("the header bar is set to stay at the top of the window, on one line",
       "nav{background:#1c1c1c;padding:10px 20px;position:sticky;top:0;" in home and "white-space:nowrap;overflow-x:auto" in home
       and '<nav><a href="/" class="on">Deadlines</a>' in home and "Signed in as nico</span></nav>" in home)
    ok("... and the column headings of a long table beneath it", "table.long thead th{position:sticky;top:var(--bar,39px)" in home
       and 'setProperty("--bar"' in home and "@media print{nav{position:static}" in home)
    for path in ("/completed", "/types", "/history", "/dashboards", "/displays", "/pages", "/excel", "/changes"):
        text = get(path)
        if "position:sticky" not in text or 'setProperty("--bar"' not in text:
            break
    ok("every page of the app has the same bar", "position:sticky" in text and 'setProperty("--bar"' in text, path)
    ok("the Types and History tables have headings that stay in view",
       '<table class="long"><thead><tr><th>Tag</th>' in get("/types") and '<table class="long"><thead><tr><th>When</th>' in get("/history"))
    rows = re.findall(r"<tr data-i=[^>]*>", home)
    ok("the Deadlines table carries what each row holds, for sorting and filtering",
       len(rows) == 32 and '<table class="long" id="list" data-key="live:" data-first="date"><thead>' in home
       and rows[0] == '<tr data-i="0" data-date="2026-12-04" data-ref="123404.001" data-text="File directions questionnaire" '
                      'data-type="Directions Questionnaire" data-n="5" data-orig="" data-urgent="1">'
       and sum('data-urgent="1"' in r for r in rows) == 3, rows[:2])
    ok("each sortable column heading is a button", all(
        '<th><button type="button" class="sort" data-sort="%s">%s</button></th>' % pair in home
        for pair in (("date", "Date due"), ("ref", "Case ref"), ("text", "Deadline"), ("n", "Type"), ("orig", "Original date"))))
    tools = re.search(r'<form class="card filter" id="filter" hidden>.*?</form>', home, re.S).group(0)
    ok("the filter has a box for the case, for words, for the type and for two dates",
       all(('name="%s"' % name) in tools for name in ("ref", "text", "type", "from", "to"))
       and 'id="filtered" hidden' in home)
    # Until December 2026 these two buttons said "Show all". The owner asked for "Reset".
    ok("the button that clears the filter says Reset, in the filter and in the yellow line",
       '<button type="button" class="quiet showall">Reset</button>' in tools
       and home.count('class="quiet showall">Reset</button>') == 2 and "Show all" not in home)
    ok("the type filter offers the types in the list, by family, and no others",
       '<optgroup label="Experts"><option>Medical</option><option>Expert report</option>' in tools
       and "CCMC hearing" not in tools and tools.count("<option>") == len({i["type"] for i in live()}))
    card = re.search(r'<dialog id="several".*?</dialog>', home, re.S).group(0)
    ok("a button under Add a deadline opens the window for several deadlines of one case",
       '<a class="button quiet" id="several-open" href="/?several=1#several">Add several deadlines for one case</a>' in home
       and home.index('id="several-open"') < home.index("<dialog") < home.index('id="filter"'))
    ok("the window is in the page, closed, with the case box and five empty rows",
       card.startswith('<dialog id="several" aria-labelledby="several-title"><form method="post" action="/add-several">')
       and '<h2 id="several-title">Add several deadlines for one case</h2>' in card
       and card.count('<input type="date" name="date" value=""') == 5 and card.count('name="text" value=""') == 5
       and card.count('<select name="type" aria-label=') == 5 and 'data-max="30"' in card
       and 'name="ref" value="" maxlength="20" size="12" required autofocus' in card
       and "required" not in card.split("<table")[1] and '<a class="button quiet" id="several-close" href="/">Cancel</a>' in card)
    shown_in_page = re.search(r'<dialog id="several".*?</dialog>', get("/?several=1"), re.S).group(0)
    ok("for a browser with scripts off, the button's own address draws the window open in the page",
       shown_in_page.startswith('<dialog id="several" open data-open="1" aria-labelledby') and "dialog[open]:not(.modal){position:static" in home)
    board_page = get("/?d=hearings")
    ok("on a dashboard's page the button and Cancel keep to that dashboard",
       'href="/?several=1&amp;d=hearings#several"' in board_page and 'id="several-close" href="/?d=hearings"' in board_page
       and '<input type="hidden" name="d" value="hearings">' in re.search(r'<dialog id="several".*?</dialog>', board_page, re.S).group(0))
    ok("the single form is as it was", '<form class="card" method="post" action="/add"><h2>Add a deadline</h2>' in home
       and '<select name="type" required><option value="">Choose…</option>' in home)
    trainee = get("/", "trainee")
    ok("a view-only user can sort and filter but has no form to add with",
       'id="filter"' in trainee and 'class="sort"' in trainee and "<dialog" not in trainee and 'id="several-open"' not in trainee
       and "Add a deadline" not in trainee
       and "(view only)" in trainee)

    before = len(saved()["items"])
    where, page = several("123420.001", [("2026-12-15", "Serve list of documents", "Disclosure"), ("", "", ""),
                                         ("2026-12-22", " Exchange statements ", "Witness statements"), ("", "", "Trial"),
                                         ("2027-01-20", "Expert report: engineer", "Expert report")])
    new = live("123420.001")
    ok("three rows filled in, two left empty: three deadlines are added to the one case",
       where.endswith("/?msg=Added 3 deadlines for 123420.001.") and len(saved()["items"]) == before + 3
       and [(i["date"], i["text"], i["type"], i["added_by"], i["orig"]) for i in new]
       == [("2026-12-15", "Serve list of documents", "Disclosure", "nico", None),
           ("2026-12-22", "Exchange statements", "Witness statements", "nico", None),
           ("2027-01-20", "Expert report: engineer", "Expert report", "nico", None)], (where, new))
    ok("the page says so, and lists them", '<p class="msg">Added 3 deadlines for 123420.001.</p>' in page
       and page.count('data-ref="123420.001"') == 3)
    history = get("/history")
    ok("History has a line for each", history.count("<td>nico</td><td>Added 123420.001 ") == 3
       and "Added 123420.001 Serve list of documents (Disclosure, due 15.12.26)" in history, history[:300])
    where, page = several("123421.001", [("2027-03-01", "Trial (1 day)", "Trial"), ("2027-02-01", "Pay hearing fee", "Court fee")])
    trial = [i for i in live("123421.001") if i["type"] == "Trial"][0]
    ok("a trial among them brings the hearing fee offer, which knows of the fee just added",
       ("offer=%d" % trial["id"]) in where and "msg=Added 2 deadlines for 123421.001." in where
       and "Add the hearing fee deadline too?" in page and "This case already has a fee deadline on" in page, where)
    where, page = several("123422.001", [("2027-04-01", "One only", "Other")])
    ok("one row is one deadline", where.endswith("msg=Added 1 deadline for 123422.001.") and len(live("123422.001")) == 1)
    where, page = several("123423.001", [("2027-04-02", "For the hearings board", "Stage 3 hearing")], d="hearings")
    ok("added from a dashboard's page, it returns to that page", "/?d=hearings&msg=Added 1 deadline for 123423.001." in where
       and "Deadlines: Hearings" in page)

    count = len(saved()["items"])
    where, page = several("123430.001", [("2027-05-01", "Good row", "Disclosure"), ("", "No date on this one", "Medical"),
                                         ("2027-05-03", "Another good row", "Other")])
    card = re.search(r'<dialog id="several".*?</dialog>', page, re.S).group(0)
    ok("a row that cannot be accepted: nothing at all is added",
       len(saved()["items"]) == count and "again=" in where
       and "err=Nothing was added: one row cannot be accepted. See the note beside it." in where, where)
    ok("... the window comes back open with the reason at its head and everything that was typed",
       card.startswith('<dialog id="several" open data-open="1"') and 'name="ref" value="123430.001"' in card
       and '<p class="msg err">Nothing was added: one row cannot be accepted. See the note beside it.</p>' in card
       and 'name="date" value="2027-05-01"' in card and 'name="text" value="Good row"' in card
       and 'name="text" value="No date on this one"' in card and 'name="text" value="Another good row"' in card
       and card.count("<option selected>") == 3 and "<option selected>Medical</option>" in card)
    bad = re.findall(r'<tr class="bad">.*?</tr>', card, re.S)
    ok("... and the row at fault is marked, with the reason beside it",
       len(bad) == 1 and "No date on this one" in bad[0] and '<div class="late why">Enter the date due.</div>' in bad[0]
       and card.count('<div class="late why"></div>') == 4, bad)
    ok("... which the page also says at the top", '<p class="msg err">Nothing was added: one row cannot be accepted. '
       'See the note beside it.</p>' in page)
    where, page = several("123430.001", [("2027-05-01", "", "Disclosure"), ("2026-13-45", "A date that is no date", "Medical"),
                                         ("2027-05-03", "x" * 61, "Other"), ("2027-05-04", "A type that is not one", "Magic"),
                                         ("2027-05-05", "The one good row", "Other")])
    card = re.search(r'<dialog id="several".*?</dialog>', page, re.S).group(0)
    whys = re.findall(r'<div class="late why">(.*?)</div>', card)
    ok("each kind of mistake is named beside its own row",
       whys == ["Enter the deadline in up to 60 characters.", "Enter the date due.", "Enter the deadline in up to 60 characters.",
                "Choose a type from the list.", ""] and "err=Nothing was added: 4 rows cannot be accepted. See the note beside each."
       in where and len(saved()["items"]) == count, whys)
    where, page = several("", [("2027-05-01", "Good row", "Disclosure")])
    card = re.search(r'<dialog id="several".*?</dialog>', page, re.S).group(0)
    ok("no case reference: nothing is added and the row is kept, unmarked",
       "err=Enter a case reference of up to 20 characters. Nothing was added." in where and len(saved()["items"]) == count
       and 'name="text" value="Good row"' in card and 'class="bad"' not in card)
    where, page = several("X" * 21, [("2027-05-01", "Good row", "Disclosure")])
    ok("a case reference that is too long is refused the same way",
       "err=Enter a case reference of up to 20 characters." in where and len(saved()["items"]) == count and 'class="bad"' not in page)
    where, page = several("123430.001", [("", "", ""), ("", "", "Trial"), ("", "", "")])
    ok("nothing filled in is refused", "err=Fill in at least one row" in where and len(saved()["items"]) == count)
    where, page = post("/add-several", [("ref", "123430.001")])
    ok("... also when no rows are sent at all", "err=Fill in at least one row" in where and len(saved()["items"]) == count)
    where, page = several("123430.001", [("2027-06-%02d" % (n % 28 + 1), "Row %d" % n, "Other") for n in range(31)])
    ok("more than 30 at once is refused, not cut short", "err=At most 30 deadlines can be added in one go." in where
       and len(saved()["items"]) == count)
    where, page = several("123431.001", [("2027-06-%02d" % (n % 28 + 1), "Row %d" % n, "Other") for n in range(30)])
    ok("30 at once is accepted", "msg=Added 30 deadlines for 123431.001." in where and len(live("123431.001")) == 30)
    count = len(saved()["items"])
    nasty = '"><script>alert(1)</script>'
    where, page = several("123432.001", [("", nasty, "Other"), ("2027-07-01", nasty[:60], "Other")])
    ok("what is typed is shown again as text, never run", "<script>alert(1)</script>" not in page
       and "&quot;&gt;&lt;script&gt;alert(1)&lt;/script&gt;" in page and len(saved()["items"]) == count)
    where, page = several('12"><b>.001', [("2027-07-01", nasty, "Other")])
    ok("... also once it is a deadline in the list", "msg=Added 1 deadline for" in where and "<script>alert(1)</script>" not in page
       and 'data-text="&quot;&gt;&lt;script&gt;alert(1)&lt;/script&gt;"' in page and 'data-ref="12&quot;&gt;&lt;b&gt;.001"' in page)
    for token in ("nothing-like-a-key", "", "../../etc", "%00", "x" * 500):
        page = get("/?again=" + urllib.parse.quote(token))
        card = re.search(r'<dialog id="several".*?</dialog>', page, re.S).group(0)
        if " open" in card.split(">")[0] or card.count('name="text" value=""') != 5:
            break
    ok("a key that is not known gives the empty window, closed", " open" not in card.split(">")[0]
       and card.count('name="text" value=""') == 5, token)
    count = len(saved()["items"])
    where, page = several("123433.001", [("2027-08-01", "Not allowed", "Other")], user="trainee")
    ok("a view-only user cannot add several either", "err=Your account can view the list but not change it." in where
       and len(saved()["items"]) == count)
    ok("nothing typed into a refused form is kept in the list's file", "drafts" not in saved() and "No date on this one" not in
       open(DATA + "/deadlines.json").read())
    mark = re.search(r'<input type="hidden" name="once" value="([A-Za-z0-9_-]{8,})">', get("/")).group(1)
    other_mark = re.search(r'name="once" value="([^"]+)"', get("/")).group(1)
    first_go = several("123435.001", [("2027-08-02", "Sent twice", "Other"), ("2027-08-03", "Sent twice too", "Other")], once=mark)
    again_go = several("123435.001", [("2027-08-02", "Sent twice", "Other"), ("2027-08-03", "Sent twice too", "Other")], once=mark)
    ok("every form has a mark of its own, and the same form sent twice adds its deadlines once",
       mark != other_mark and "msg=Added 2 deadlines for 123435.001." in first_go[0] and len(live("123435.001")) == 2
       and "msg=Those deadlines are already in the list: the form was sent twice, and was added once." in again_go[0], again_go[0])
    third_go = several("123435.001", [("2027-08-04", "A new form", "Other")], once=other_mark)
    ok("... while the next form adds as usual", "msg=Added 1 deadline for 123435.001." in third_go[0] and len(live("123435.001")) == 3)
    refused = several("123436.001", [("", "No date", "Other")], once="mark-of-a-refused-form")
    fixed = several("123436.001", [("2027-08-05", "Now with a date", "Other")], once="mark-of-a-refused-form")
    ok("a form that was refused can be corrected and sent again", "err=Nothing was added" in refused[0]
       and "msg=Added 1 deadline for 123436.001." in fixed[0] and len(live("123436.001")) == 1)
    where, page = post("/add", [("date", "2027-09-01"), ("ref", "123434.001"), ("text", "Single, as before"), ("type", "Other"),
                                ("orig", "")])
    ok("the single form still adds one", where.endswith("/?msg=Added.") and len(live("123434.001")) == 1)

    done = get("/completed")
    ok("the Completed page can be sorted and filtered too",
       '<table class="long" id="list" data-key="done" data-noun="completed deadline" data-first="done" data-first-down="1">' in done
       and 'data-done="2026-11-27T10:15:00" data-by="Nico"' in done and 'id="filter"' in done
       and '<button type="button" class="sort" data-sort="done">Completed</button>' in done
       and done.index("Allocation hearing") < done.index("Serve claim form"))
    post("/dash-add", [("name", "Nothing yet"), ("types", "CCMC hearing")])
    empty = get("/?d=nothing_yet")
    ok("a list with nothing in it has no table and no filter, and still the forms",
       "No live deadlines of these types." in empty and 'id="filter"' not in empty and 'id="list"' not in empty
       and 'id="several-open"' in empty and '<dialog id="several"' in empty)
finally:
    pass

print("PART 2: in a browser")
from playwright.sync_api import sync_playwright          # noqa: E402

ORDER = "Array.prototype.slice.call(document.querySelectorAll('#list tbody tr')).filter(function(r){return !r.hidden})"
try:
    with sync_playwright() as p:
        browser = kit.launch(p)
        errors = []

        def window(width=1280, height=800, user="nico", **more):
            ctx = browser.new_context(viewport={"width": width, "height": height}, locale="en-GB",
                                      extra_http_headers={"X-Remote-User-Name": user}, **more)
            page = ctx.new_page()
            page.on("pageerror", lambda e: errors.append(str(e)))
            return page

        def shown(page, what="ref"):
            return page.evaluate(ORDER + ".map(function(r){return r.getAttribute('data-%s')})" % what)

        def words(page, selector):
            return page.evaluate("document.querySelector(%s).textContent" % json.dumps(selector))

        # the test list: the made-up rows of the rig that are still live, by date
        page = window()
        page.goto(URL + "/")
        total = len(live())
        base = shown(page, "date")
        ok("to begin with every deadline is shown, soonest first", len(base) == total and base == sorted(base)
           and words(page, "#count") == "%d deadlines" % total and not page.is_visible("#filtered")
           and page.is_visible("#filter") and page.get_attribute("#list thead th:nth-child(2)", "aria-sort") == "ascending")

        # ---- the header bar
        page.evaluate("window.scrollTo(0, 1500)")
        page.wait_for_timeout(150)
        bar = page.evaluate("(function(){var r=document.querySelector('nav').getBoundingClientRect();return [r.top,r.bottom,r.width]})()")
        head = page.evaluate("(function(){var r=document.querySelector('#list thead th:nth-child(2)').getBoundingClientRect();return [r.top,r.bottom]})()")
        ok("scrolled a long way down, the header bar is still at the top of the window, full width",
           bar[0] == 0 and 38 <= bar[1] <= 50 and bar[2] == page.evaluate("document.documentElement.clientWidth"), bar)
        ok("... and the column headings sit directly beneath it, with no gap", bar[1] - 3 <= head[0] <= bar[1] and head[1] > bar[1] + 15,
           (bar, head))
        ok("... with the bar in front", page.evaluate("document.elementFromPoint(300, 10).closest('nav') !== null")
           and page.evaluate("document.elementFromPoint(300, %d).closest('thead') !== null" % int(bar[1] + 8)))
        page.evaluate("window.scrollTo(0, 0)")
        for path in ("/history", "/types", "/completed"):
            page.goto(URL + path)
            page.evaluate("window.scrollTo(0, 600)")
            page.wait_for_timeout(100)
            top = page.evaluate("document.querySelector('nav').getBoundingClientRect().top")
            if top != 0:
                break
        ok("the bar stays on the other pages as well", top == 0, path)
        page.goto(URL + "/history")
        page.evaluate("window.scrollTo(0, 900)")
        page.wait_for_timeout(100)
        gap = page.evaluate("document.querySelector('table.long thead th').getBoundingClientRect().top - "
                            "document.querySelector('nav').getBoundingClientRect().bottom")
        ok("the History table's headings stay under it", -3 <= gap <= 0, gap)
        phone = window(390, 760)
        phone.goto(URL + "/types")
        phone.evaluate("window.scrollTo(0, 700)")
        phone.wait_for_timeout(100)
        nav = phone.evaluate("(function(){var n=document.querySelector('nav'),r=n.getBoundingClientRect(),a=n.querySelector('a.on').getBoundingClientRect();"
                             "return [r.top,r.height,n.scrollWidth>n.clientWidth,a.left,a.right,window.innerWidth]})()")
        ok("on a phone the bar stays one line high, scrolls sideways and shows the current page's link",
           nav[0] == 0 and nav[1] < 56 and nav[2] is True and 0 <= nav[3] and nav[4] <= nav[5], nav)
        page.emulate_media(media="print")
        ok("on paper the bar is not repeated down the page", page.evaluate("getComputedStyle(document.querySelector('nav')).position") == "static")
        page.emulate_media(media="screen")

        # ---- sorting
        page.goto(URL + "/")
        page.click("button.sort[data-sort=ref]")
        refs, dates = shown(page), shown(page, "date")
        pairs = list(zip(refs, dates))
        ok("select Case ref: in order of case, each case's deadlines soonest first",
           pairs == sorted(pairs, key=lambda x: ([int(n) if n.isdigit() else n.lower() for n in re.split(r"(\d+)", x[0])], x[1]))
           and page.get_attribute("#list thead th:nth-child(3)", "aria-sort") == "ascending"
           and page.get_attribute("#list thead th:nth-child(2)", "aria-sort") is None
           and words(page, "#count") == "%d deadlines, in order of case ref" % total, pairs[:6])
        page.click("button.sort[data-sort=ref]")
        back = list(zip(shown(page), shown(page, "date")))
        ok("select it again: the cases in reverse, each case's deadlines still soonest first",
           [r for r, _ in back] == sorted(refs, key=lambda r: [int(n) if n.isdigit() else n.lower() for n in re.split(r"(\d+)", r)], reverse=True)
           and all(a[1] <= b[1] for a, b in zip(back, back[1:]) if a[0] == b[0])
           and page.get_attribute("#list thead th:nth-child(3)", "aria-sort") == "descending"
           and words(page, "#count").endswith("in reverse order of case ref"), back[:5])
        page.click("button.sort[data-sort=n]")
        kinds = shown(page, "type")
        names = [t["name"] for t in saved()["types"]]
        ok("select Type: in the order of the Types page, which keeps each family together",
           kinds == sorted(kinds, key=names.index) and len(set(kinds)) > 10, kinds[:8])
        page.click("button.sort[data-sort=text]")
        texts = shown(page, "text")
        letters = [t[0].lower() for t in texts if t[0].isalpha()]
        ok("select Deadline: alphabetical, whatever the capitals, with Row 2 before Row 10",
           letters == sorted(letters) and len(set(letters)) > 8 and texts.index("Row 2") < texts.index("Row 10") < texts.index("Row 29")
           and texts.index("costs budget" if "costs budget" in texts else "Costs budget") < texts.index("Defence due"), texts[:6])
        target = [i for i in live() if i["text"] == "Costs budget"][0]
        post("/extend", [("id", str(target["id"])), ("date", "2027-01-18")])
        page.goto(URL + "/")
        page.click("button.sort[data-sort=orig]")
        first = shown(page, "text")[0]
        page.click("button.sort[data-sort=orig]")
        ok("select Original date: the extended deadline comes first either way up, the rest stay in date order",
           first == "Costs budget" == shown(page, "text")[0] and shown(page, "date")[1:] == sorted(shown(page, "date")[1:]))
        page.click("button.sort[data-sort=date]")
        page.click("button.sort[data-sort=date]")
        ok("select Date due twice: latest first", shown(page, "date") == sorted(shown(page, "date"), reverse=True)
           and page.get_attribute("#list thead th:nth-child(2)", "aria-sort") == "descending")
        page.click("button.sort[data-sort=date]")
        ok("... and once more: back to soonest first, with nothing said about the order",
           shown(page, "date") == sorted(shown(page, "date")) and words(page, "#count") == "%d deadlines" % total)

        # ---- filtering
        page.fill("#filter input[name=ref]", "123402")
        ok("filter by case: only that case's deadlines", set(shown(page)) == {"123402.001"} and len(shown(page)) == 3
           and words(page, "#count") == "3 of %d deadlines shown" % total)
        ok("... a yellow line says a filter is on, and how many urgent ones it hides", page.is_visible("#filtered")
           and words(page, "#filtered-words") == "A filter is on: 3 of %d deadlines are shown. 3 that are overdue or due today are hidden." % total,
           words(page, "#filtered-words"))
        page.fill("#filter input[name=ref]", "401.0")
        ok("part of a case reference is enough", set(shown(page)) == {"123401.001"}
           and "2 that are overdue or due today are hidden." in words(page, "#filtered-words"))
        page.click("#filtered button.showall")
        ok("Reset brings everything back", len(shown(page)) == total and not page.is_visible("#filtered")
           and page.input_value("#filter input[name=ref]") == "")
        page.fill("#filter input[name=text]", "REPORT  medical")
        ok("filter by words: every word must be there, in any order, whatever the capitals",
           sorted(shown(page, "text")) == ["Medical: psychology report", "Serve medical report"], shown(page, "text"))
        page.fill("#filter input[name=text]", "isclos")
        ok("letters from the middle of a word are enough",
           sorted(shown(page, "text")) == ["Disclosure: specific", "Standard disclosure by list"], shown(page, "text"))
        page.fill("#filter input[name=text]", "")
        page.select_option("#filter select[name=type]", "Court deadline")
        ok("filter by type", set(shown(page, "type")) == {"Court deadline"} and len(shown(page)) == 3, shown(page, "text"))
        page.fill("#filter input[name=ref]", "123403")
        ok("two filters together", shown(page, "text") == ["Unless order: serve schedule", "Pre-trial checklist"], shown(page, "text"))
        page.click("#filter button.showall")
        page.fill("#filter input[name=from]", "2026-12-15")
        page.fill("#filter input[name=to]", "2026-12-22")
        got = shown(page, "date")
        want = sorted(i["date"] for i in live() if "2026-12-15" <= i["date"] <= "2026-12-22")
        ok("filter by date: from and to, both days included", got == want and "2026-12-15" in got and "2026-12-22" in got and len(got) >= 6, got)
        page.fill("#filter input[name=to]", "")
        ok("from a date onwards", shown(page, "date") == sorted(i["date"] for i in live() if i["date"] >= "2026-12-15"))
        page.fill("#filter input[name=from]", "")
        page.fill("#filter input[name=to]", "2026-12-08")
        ok("up to a date: the overdue and today's", len(shown(page)) == 3 and "hidden" not in words(page, "#filtered-words").split("shown.")[1])
        page.fill("#filter input[name=to]", "")
        page.fill("#filter input[name=text]", "no such words anywhere")
        ok("nothing matches: an empty list, plainly said", shown(page) == []
           and words(page, "#filtered-words").startswith("A filter is on: 0 of %d deadlines are shown." % total))
        page.click("#filter button.showall")

        # ---- what is remembered
        page.fill("#filter input[name=ref]", "123402")
        page.click("button.sort[data-sort=text]")
        page.reload()
        ok("the filter and the order are still there after the page is loaded again",
           page.input_value("#filter input[name=ref]") == "123402" and len(shown(page)) == 3 and page.is_visible("#filtered")
           and [t[0].lower() for t in shown(page, "text")] == sorted(t[0].lower() for t in shown(page, "text"))
           and page.get_attribute("#list thead th:nth-child(4)", "aria-sort") == "ascending")
        page.evaluate("""(function(){var k="deadline-board:list:live:",v=JSON.parse(sessionStorage.getItem(k));
                         v.at=new Date().getTime()-29*60000;sessionStorage.setItem(k,JSON.stringify(v))})()""")
        page.reload()
        still = len(shown(page))
        page.evaluate("""(function(){var k="deadline-board:list:live:",v=JSON.parse(sessionStorage.getItem(k));
                         v.at=new Date().getTime()-31*60000;sessionStorage.setItem(k,JSON.stringify(v))})()""")
        page.reload()
        ok("left unused for half an hour, the filter and the order lapse: everything is shown again, soonest first",
           still == 3 and len(shown(page)) == total and not page.is_visible("#filtered") and page.input_value("#filter input[name=ref]") == ""
           and shown(page, "date") == sorted(shown(page, "date")) and words(page, "#count") == "%d deadlines" % total, still)
        page.fill("#filter input[name=ref]", "123402")
        page.click("button.sort[data-sort=text]")
        with page.expect_navigation():
            page.click("#list tbody tr:not([hidden]) button:has-text('Completed')")
        ok("... and after a deadline is marked as completed", "msg=Marked" in page.url and len(shown(page)) == 2
           and words(page, "#count") == "2 of %d deadlines shown, in order of deadline" % (total - 1), page.url)
        total -= 1
        page.goto(URL + "/?d=hearings")
        hearings = len([i for i in live() if i["type"] in ("Trial", "Stage 3 hearing", "OIC hearing")])
        ok("a dashboard's page keeps its own filter: none yet", len(shown(page)) == hearings and not page.is_visible("#filtered")
           and page.input_value("#filter input[name=ref]") == "")
        page.goto(URL + "/completed")
        ok("the Completed page keeps its own too, latest completion first",
           page.input_value("#filter input[name=ref]") == "" and shown(page, "done") == sorted(shown(page, "done"), reverse=True)
           and len(shown(page)) == 3 and page.get_attribute("#list thead th:nth-child(5)", "aria-sort") == "descending"
           and words(page, "#count") == "3 completed deadlines")
        page.fill("#filter input[name=ref]", "123401")
        ok("... and filters the same way", shown(page, "text") == ["Allocation hearing"]
           and words(page, "#filtered-words") == "A filter is on: 1 of 3 completed deadlines is shown.")
        page.click("button.sort[data-sort=by]")
        ok("... and sorts by who completed", shown(page, "by") == ["Nico"])
        other = window()
        other.goto(URL + "/")
        ok("another browser window starts with no filter", len(shown(other)) == total and not other.is_visible("#filtered"))
        other.select_option("#filter select[name=type]", "OIC hearing")
        only = other.evaluate(ORDER + ".length")
        with other.expect_navigation():
            other.click("#list tbody tr:not([hidden]) button:has-text('Completed')")
        total -= 1
        ok("a filter on a type that has left the list is dropped, not left hiding everything",
           only == 1 and len(shown(other)) == total and not other.is_visible("#filtered")
           and other.input_value("#filter select[name=type]") == "")

        # ---- several deadlines for one case, in a window over the page
        STATE = ("(function(){var d=document.getElementById('several');return [d.open, d.open && d.matches(':modal'), "
                 "document.activeElement ? document.activeElement.name || document.activeElement.id : '']})()")
        page.goto(URL + "/")
        page.click("#filter button.showall")
        ok("the window for several deadlines starts closed", page.evaluate(STATE)[:2] == [False, False]
           and not page.is_visible("#several") and page.is_visible("#several-open"))
        page.click("#several-open")
        ok("the button opens it over the page, without leaving the page, ready to type the case",
           page.evaluate(STATE) == [True, True, "ref"] and page.url == URL + "/" and page.is_visible("#several input[name=ref]"))
        box = page.evaluate("(function(){var r=document.getElementById('several').getBoundingClientRect();"
                            "return [r.left,r.top,r.right,r.bottom,window.innerWidth,window.innerHeight]})()")
        ok("it sits inside the browser window, in front of everything, and the page behind cannot be used",
           box[0] > 0 and box[1] >= 0 and box[2] < box[4] and box[3] <= box[5]
           and page.evaluate("document.elementFromPoint(640, %d).closest('dialog') !== null" % int(box[1] + 20))
           and page.evaluate("(function(){var e=document.elementFromPoint(60, 20);return !e || !e.closest('nav')})()"), box)
        ok("it has the case box, five rows and a button for more",
           page.locator("#rows tbody tr").count() == 5 and page.is_visible("#another") and page.is_visible("#several-close"))
        page.fill("#several input[name=ref]", "123440.001")
        page.fill("#rows tbody tr:nth-child(1) input[name=text]", "Typed, then the window is closed")
        page.keyboard.press("Escape")
        ok("the Esc key closes it", page.evaluate(STATE)[:2] == [False, False] and page.url == URL + "/")
        page.click("#several-open")
        ok("opened again, what was typed is still there", page.input_value("#several input[name=ref]") == "123440.001"
           and page.input_value("#rows tbody tr:nth-child(1) input[name=text]") == "Typed, then the window is closed")
        page.click("#several-close")
        ok("Cancel closes it too, and stays on the page", page.evaluate(STATE)[:2] == [False, False] and page.url == URL + "/"
           and len(live("123440.001")) == 0)
        page.click("#several-open")
        for _ in range(25):
            page.click("#another")
        page.wait_for_timeout(200)
        rect = page.evaluate("(function(){var d=document.getElementById('several').getBoundingClientRect(),"
                             "b=document.querySelector('#several .actions button').getBoundingClientRect(),"
                             "r=document.querySelector('#rows tbody tr:last-child input').getBoundingClientRect();"
                             "return [d.top,d.bottom,window.innerHeight,b.top,b.bottom,r.top,r.bottom]})()")
        ok("rows can be added up to 30, and then the button goes", page.locator("#rows tbody tr").count() == 30
           and not page.is_visible("#another")
           and page.get_attribute("#rows tbody tr:nth-child(30) input[name=text]", "aria-label") == "Deadline, row 30")
        ok("with 30 rows the window still fits, scrolls inside itself, and keeps its buttons and the new row in view",
           rect[0] >= 0 and rect[1] <= rect[2] and rect[3] > rect[0] and rect[4] <= rect[1] and rect[5] >= rect[0] and rect[6] <= rect[3]
           and page.evaluate("(function(){var d=document.getElementById('several');return d.scrollHeight > d.clientHeight})()"), rect)
        for n, (date, text, kind) in enumerate([("2027-02-01", "Serve witness statements", "Witness statements"),
                                                ("2027-02-15", "Expert report: care", "Expert report"),
                                                ("2027-03-10", "Pre-trial checklist", "Court deadline")], start=1):
            row = "#rows tbody tr:nth-child(%d) " % (n if n < 3 else 28)          # the third one far down, in an added row
            page.fill(row + "input[name=date]", date)
            page.fill(row + "input[name=text]", text)
            page.select_option(row + "select[name=type]", kind)
        with page.expect_navigation():
            page.click("#several button:has-text('Add these deadlines')")
        total += 3
        ok("three rows filled in, one of them in an added row: all three are in the list",
           "msg=Added 3 deadlines for 123440.001." in urllib.parse.unquote(page.url) and shown(page).count("123440.001") == 3
           and len(shown(page)) == total, page.url)
        ok("after adding, the window is closed, and empty when next opened", page.evaluate(STATE)[:2] == [False, False]
           and page.evaluate("document.querySelector('#several input[name=ref]').value") == ""
           and page.locator("#rows tbody tr").count() == 5)
        page.click("#several-open")
        page.fill("#several input[name=ref]", "123441.001")
        page.fill("#rows tbody tr:nth-child(1) input[name=date]", "2027-04-01")
        page.fill("#rows tbody tr:nth-child(1) input[name=text]", "A row that is complete")
        page.select_option("#rows tbody tr:nth-child(1) select[name=type]", "Other")
        page.fill("#rows tbody tr:nth-child(2) input[name=text]", "A row with no date")
        page.select_option("#rows tbody tr:nth-child(2) select[name=type]", "Medical")
        with page.expect_navigation():
            page.click("#several button:has-text('Add these deadlines')")
        ok("a row with no date: nothing is added and the window opens again by itself",
           len(live("123441.001")) == 0 and page.evaluate(STATE)[:2] == [True, True])
        ok("... with the reason at its head, both rows as typed, and a note under the second",
           words(page, "#several p.msg.err") == "Nothing was added: one row cannot be accepted. See the note beside it."
           and page.input_value("#several input[name=ref]") == "123441.001"
           and page.input_value("#rows tbody tr:nth-child(1) input[name=text]") == "A row that is complete"
           and page.input_value("#rows tbody tr:nth-child(1) select[name=type]") == "Other"
           and page.input_value("#rows tbody tr:nth-child(2) input[name=text]") == "A row with no date"
           and page.input_value("#rows tbody tr:nth-child(2) select[name=type]") == "Medical"
           and words(page, "#rows tbody tr:nth-child(2) .why") == "Enter the date due."
           and page.is_visible("#rows tbody tr:nth-child(2) .why") and not page.is_visible("#rows tbody tr:nth-child(1) .why")
           and page.get_attribute("#rows tbody tr:nth-child(2)", "class") == "bad")
        page.click("#another")
        ok("a row added after that is clean", page.get_attribute("#rows tbody tr:nth-child(6)", "class") == ""
           and words(page, "#rows tbody tr:nth-child(6) .why") == "" and page.input_value("#rows tbody tr:nth-child(6) input[name=text]") == "")
        page.fill("#rows tbody tr:nth-child(2) input[name=date]", "2027-04-09")
        with page.expect_navigation():
            page.click("#several button:has-text('Add these deadlines')")
        total += 2
        ok("corrected and sent again, both are added and the window is closed", len(live("123441.001")) == 2
           and "msg=Added 2 deadlines for 123441.001." in urllib.parse.unquote(page.url) and page.evaluate(STATE)[:2] == [False, False])
        page.fill("#filter input[name=ref]", "123402")
        page.click("#several-open")
        page.fill("#several input[name=ref]", "123443.001")
        page.fill("#rows tbody tr:nth-child(1) input[name=date]", "2027-06-01")
        page.fill("#rows tbody tr:nth-child(1) input[name=text]", "Added while a filter is on")
        page.select_option("#rows tbody tr:nth-child(1) select[name=type]", "Other")
        with page.expect_navigation():
            page.click("#several button:has-text('Add these deadlines')")
        total += 1
        ok("added while a filter is on: the page says it was added, and that the filter is still hiding rows",
           len(live("123443.001")) == 1 and words(page, "main > p.msg") == "Added 1 deadline for 123443.001."
           and page.is_visible("#filtered") and "123443.001" not in shown(page))
        page.click("#filter button.showall")
        small = window(390, 760)
        small.goto(URL + "/")
        small.click("#several-open")
        fit = small.evaluate("(function(){var d=document.getElementById('several'),r=d.getBoundingClientRect(),"
                             "i=d.querySelector('#rows input[name=text]').getBoundingClientRect();"
                             "return [r.left,r.right,window.innerWidth,d.scrollWidth<=d.clientWidth+1,i.left>=r.left,i.right<=r.right]})()")
        ok("on a phone the window fits the screen, its rows stacked, with nothing to scroll sideways",
           fit[0] >= 0 and fit[1] <= fit[2] and fit[3] and fit[4] and fit[5], fit)

        # ---- without scripts
        plain = window(java_script_enabled=False)
        plain.goto(URL + "/")
        ok("with scripts off the whole list is shown, and the filter that could not work is not offered",
           plain.locator("#list tbody tr").count() == total and not plain.is_visible("#filter") and not plain.is_visible("#filtered")
           and not plain.is_visible("#several"))
        with plain.expect_navigation():
            plain.click("#several-open")
        ok("... the button is then a link that draws the window's form in the page itself",
           "several=1" in plain.url and plain.is_visible("#several input[name=ref]")
           and plain.evaluate("getComputedStyle(document.getElementById('several')).position") == "static")
        plain.fill("#several input[name=ref]", "123442.001")
        plain.fill("#rows tbody tr:nth-child(1) input[name=date]", "2027-05-05")
        plain.fill("#rows tbody tr:nth-child(1) input[name=text]", "Added with scripts off")
        plain.select_option("#rows tbody tr:nth-child(1) select[name=type]", "Other")
        five = plain.locator("#rows tbody tr").count()
        with plain.expect_navigation():
            plain.click("#several button:has-text('Add these deadlines')")
        total += 1
        ok("... and several deadlines can still be added, five rows at a time", len(live("123442.001")) == 1 and five == 5
           and not plain.is_visible("#several"))
        with plain.expect_navigation():
            plain.click("#several-open")
        with plain.expect_navigation():
            plain.click("#several-close")
        ok("... and Cancel is a link back to the list", plain.url == URL + "/" and not plain.is_visible("#several"))

        viewer = window(user="trainee")
        viewer.goto(URL + "/")
        viewer.fill("#filter input[name=ref]", "123440")
        ok("a view-only user filters and sorts like anyone else, and has no button to add with",
           len(shown(viewer)) == 3 and viewer.locator("#several").count() == 0 and viewer.locator("#several-open").count() == 0)
        for path in ("/", "/completed", "/types", "/history", "/dashboards", "/displays", "/pages", "/excel", "/changes", "/?d=hearings",
                     "/?d=nothing_yet", "/edit?id=%d" % live()[0]["id"]):
            page.goto(URL + path)
            page.wait_for_timeout(50)
        ok("no page raised a script error", not errors, errors[:3])
        browser.close()
finally:
    app.terminate()
    app.wait()
text = open(DATA + "/app.log").read()
ok("the app's log has no errors", kit.STARTING in text and "Traceback" not in text, text[-600:])
print("\n%d passed, %d failed%s" % (len(PASS), len(FAIL), (": " + "; ".join(FAIL)) if FAIL else ""))
sys.exit(1 if FAIL else 0)
