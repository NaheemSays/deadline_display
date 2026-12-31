"""Tests for app 1.10.2: Restore on the Completed page puts the deadline back on the list.

From 1.5.0 to 1.10.1 that button and Restore from a backup went to the same address, so the button asked for a
backup file and the deadline stayed completed. No test pressed it. These press both, in a browser, as staff do.

Run:  python3 tests/test_1_10_2_restore.py
"""
import json
import os
import re
import subprocess
import sys
import time
import urllib.request

import kit

APP = kit.APP
V1101 = kit.old_app("1.10.1")
WORK = kit.work("mutant-1-10-2" if os.environ.get("TEST_APP") else "test-1-10-2")
DATA = WORK + "/data"
os.makedirs(DATA)
sys.path.insert(0, APP)
os.environ["BOARD_DATA"] = WORK
import board                                          # noqa: E402

checks = kit.Checks()
ok = checks.ok
DISPLAY, PAGE = 19380, 19399
URL = "http://127.0.0.1:%d" % PAGE

entries = board.read_changes().split("## ")[1:]
at = [e.split(" ")[0] for e in entries].index("1.10.2")
ok("the list of changes has 1.10.2, dated 31 December 2026, and 1.10.1 after it",
   entries[at].startswith("1.10.2 (31 December 2026)") and entries[at + 1].startswith("1.10.1 (30 December 2026)"))
ok("the display's file is the one that came with 1.10.1", open(APP + "/display/reterminal-e1002.yaml").read()
   == open(V1101 + "/display/reterminal-e1002.yaml").read())
source = open(APP + "/board.py", encoding="utf-8").read()
changes = source[source.index("    def do_POST(self):\n        if not self.setup_request()"):]
taken = re.findall(r'\n                if path == "([\w-]+)":', changes)
ok("no two buttons share an address", len(taken) > 8 and "restore" in taken and len(taken) == len(set(taken)), sorted(taken))

# A list made by 1.10.1, in which a deadline that had been extended was marked as completed by accident.
MAKE = '''
import board, datetime as dt, os
s = board.Store(os.path.join(os.environ["BOARD_DATA"], "deadlines.json"))
day = dt.date(2026, 12, 14)
for n, ref, text, kind in [(0, "123401.001", "Trial (1 day)", "Trial"), (3, "123402.001", "Serve medical report", "Medical"),
                           (9, "123403.001", "Stage 2 pack", "Portal deadline")]:
    s.add("nico", day + dt.timedelta(days=n), ref, text, kind)
s.find(2).update(orig="2026-12-04", done=True, done_by="Abby", done_at="2026-12-14T09:15:00")
s.save()
print(board.VERSION)
'''
made = subprocess.run([sys.executable, "-c", MAKE], env=dict(os.environ, BOARD_DATA=DATA, PYTHONPATH=V1101), capture_output=True, text=True)
ok("the list was made by 1.10.1", made.stdout.strip() == "1.10.1", made.stderr[-300:])
json.dump(dict(editors=["nico", "Abby"]), open(DATA + "/options.json", "w"))


def saved():
    return json.load(open(DATA + "/deadlines.json"))


log = open(DATA + "/app.log", "w")
app = subprocess.Popen([sys.executable, "-u", APP + "/board.py"], stdout=log, stderr=log,
                       env=dict(os.environ, BOARD_DATA=DATA, BOARD_DISPLAY_PORT=str(DISPLAY), BOARD_PAGE_PORT=str(PAGE),
                                BOARD_ALLOW_ANY="1", BOARD_TODAY="2026-12-14"))
try:
    for _ in range(50):
        try:
            urllib.request.urlopen("http://127.0.0.1:%d/" % DISPLAY, timeout=5)
            break
        except OSError:
            time.sleep(0.2)
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = kit.launch(p)
        page = browser.new_context(extra_http_headers={"X-Remote-User-Name": "nico"}).new_page()
        page.on("dialog", lambda d: d.accept())
        before = next(i for i in saved()["items"] if i["id"] == 2)

        page.goto(URL + "/completed")
        page.click("tr:has-text('123402.001') button:has-text('Restore')")
        page.wait_for_load_state()
        ok("Restore stays on the Completed page and says the deadline is back", "/completed" in page.url
           and page.inner_text("p.msg:visible") == "Restored to the live list." and page.locator("tr:has-text('123402.001')").count() == 0, page.url)
        after = next(i for i in saved()["items"] if i["id"] == 2)
        ok("the deadline is live again, with the date, original date, words and type it had", after["done"] is False
           and (after["date"], after["orig"], after["ref"], after["text"], after["type"])
           == ("2026-12-17", "2026-12-04", "123402.001", "Serve medical report", "Medical")
           and {k: v for k, v in after.items() if not k.startswith("done")} == {k: v for k, v in before.items() if not k.startswith("done")}, after)
        page.goto(URL + "/")
        row = page.locator("#list tr:has-text('123402.001')")
        ok("it is on the Deadlines page", row.count() == 1 and "Serve medical report" in row.inner_text())
        with urllib.request.urlopen("http://127.0.0.1:%d/tv/all?data=1" % DISPLAY, timeout=5) as r:
            ok("... and on the screens", "123402.001" in [x["ref"] for x in json.load(r)["rows"]])
        ok("History says who restored it", saved()["history"][-1]["by"] == "nico"
           and saved()["history"][-1]["what"].startswith("Restored 123402.001 Serve medical report"), saved()["history"][-1])

        # the way it happened: Completed selected by accident on the Deadlines page, then put right
        page.click("#list tr:has-text('123403.001') button:has-text('Completed')")
        page.wait_for_load_state()
        gone = page.locator("#list tr:has-text('123403.001')").count() == 0
        page.goto(URL + "/completed")
        page.click("tr:has-text('123403.001') button:has-text('Restore')")
        page.wait_for_load_state()
        ok("a deadline marked as completed by accident can be put back straight away", gone
           and [i["done"] for i in saved()["items"]] == [False, False, False] and "/completed" in page.url, page.url)

        # the other Restore, for a whole backup, still does its own work
        page.goto(URL + "/excel")
        # fetched, not clicked: Chrome leaves this test's sign-in header off a download. In Home Assistant the
        # header is added on the way to the app, whatever the browser sends.
        got = page.request.get(URL + "/" + page.get_attribute("a:has-text('Download a backup')", "href").lstrip("/"))
        backup = WORK + "/backup.json"
        open(backup, "wb").write(got.body())
        ok("the button for a backup gives the whole list", len(got.json()["items"]) == 3 and got.json()["app"] == kit.VERSION)
        page.goto(URL + "/")
        page.click("#list tr:has-text('123401.001') button:has-text('Completed')")
        page.wait_for_load_state()
        page.goto(URL + "/excel")
        page.set_input_files("input[type=file][accept='.json']", backup)
        page.click("form:has(h2:has-text('Restore from a backup')) button")
        page.wait_for_load_state()
        ok("Restore from a backup puts the whole list back", "/excel" in page.url
           and "Restored: the list now holds 3 live deadlines" in page.inner_text("p.msg:visible") and not any(i["done"] for i in saved()["items"]), page.url)

        page.goto(URL + "/")
        page.click("#list tr:has-text('123401.001') button:has-text('Completed')")
        page.wait_for_load_state()
        looker = browser.new_context(extra_http_headers={"X-Remote-User-Name": "someone else"}).new_page()
        looker.goto(URL + "/completed")
        seen = looker.locator("tr:has-text('123401.001')").count(), looker.locator("tr button:has-text('Restore')").count()
        looker.request.post(URL + "/restore", form={"id": "1"})
        ok("someone who may only view the list has no Restore button and cannot restore", seen == (1, 0)
           and next(i for i in saved()["items"] if i["id"] == 1)["done"] is True, seen)
        browser.close()
finally:
    app.terminate()
    app.wait()
text = open(DATA + "/app.log").read()
ok("the app's log has no errors", kit.STARTING in text and "Traceback" not in text, text[-600:])
checks.finish()
