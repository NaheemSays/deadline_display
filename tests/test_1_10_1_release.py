"""Tests for app 1.10.1: the display software renumbered to 1.10.1, and an update from 1.10.0.

The other two changes in 1.10.1 are tested where the rest of their page is: the Reset button in
test_1_7_page.py, and the words of the hearing fee deadline in test_1_10_extend.py.

Run:  python3 tests/test_1_10_1_release.py
"""
import datetime as dt
import json
import os
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request

import kit

APP = kit.APP
V110 = kit.old_app("1.10.0")
WORK = kit.work("mutant-1-10-1" if os.environ.get("TEST_APP") else "test-1-10-1")
os.makedirs(WORK + "/first")
os.environ["BOARD_DATA"] = WORK + "/first"
sys.path.insert(0, APP)
import yaml                                           # noqa: E402
import board                                          # noqa: E402

checks = kit.Checks()
ok = checks.ok

# =====================================================================================================
print("PART 1: the version, and the display's file")
config = yaml.safe_load(open(APP + "/../config.yaml", encoding="utf-8"))
old_config = yaml.safe_load(open(V110 + "/../config.yaml", encoding="utf-8"))
ok("the settings on the Configuration tab are those of 1.10.0", config["options"] == old_config["options"]
   and config["schema"] == old_config["schema"] and config["slug"] == old_config["slug"] == "deadline_board"
   and config["version"] == kit.VERSION == board.VERSION)
entries = board.read_changes().split("## ")[1:]
at = [e.split(" ")[0] for e in entries].index("1.10.1")
ok("the list of changes has 1.10.1, dated 30 December 2026, and 1.10.0 after it",
   entries[at].startswith("1.10.1 (30 December 2026)") and entries[at + 1].startswith("1.10.0 (28 December 2026)")
   and all(words in entries[at] for words in ("now says Reset", "Hearing fee + Readiness checks", "does not need loading again")))
licence = open(APP + "/../LICENSE", encoding="utf-8").read()
ok("the app's folder holds the licence, Apache 2.0 in full, the same as the repository's",
   licence == open(kit.ROOT + "/LICENSE", encoding="utf-8").read() and licence.split("\n")[0].strip() == "Apache License"
   and "Version 2.0, January 2004" in licence and "END OF TERMS AND CONDITIONS" in licence)
file = open(APP + "/display/reterminal-e1002.yaml", encoding="utf-8").read()
ok("the display's file says it is display software 1.10.1, and sends that number with each check",
   file.startswith("# Deadline display: Seeed reTerminal E1002. Display software 1.10.1, for app 1.10.1.\n")
   and file.count("&fw=13&sw=1.10.1&page=%d&had=%lu&turn=%d&wake=%d") == 1)
ok("nothing else in the display's file has changed", kit.display_file_unchanged(APP, V110)
   and file != open(V110 + "/display/reterminal-e1002.yaml", encoding="utf-8").read())

# =====================================================================================================
print("PART 2: updating a list made by version 1.10.0")
MAKE = '''
import board, datetime as dt, os
s = board.Store(os.path.join(os.environ["BOARD_DATA"], "deadlines.json"))
day = dt.date(2026, 12, 14)
for n, ref, text, kind in [(0, "123401.001", "Trial (1 day)", "Trial"), (1, "123402.001", "Pay hearing fee", "Court fee"),
                           (9, "123404.001", "Stage 2 pack", "Portal deadline")]:
    s.add("nico", day + dt.timedelta(days=n), ref, text, kind)
s.find(3).update(orig="2026-12-04")
s.save()
print(board.VERSION)
'''
folder = WORK + "/live"
os.makedirs(folder)
made = subprocess.run([sys.executable, "-c", MAKE], env=dict(os.environ, BOARD_DATA=folder, PYTHONPATH=V110), capture_output=True, text=True)
path = folder + "/deadlines.json"
raw = open(path, "rb").read()
before = json.loads(raw)
board.Store(path)
after = json.load(open(path))
ok("a list made by 1.10.0 opens with nothing changed but the version, Pay hearing fee included, and a copy of it as it was is kept",
   made.stdout.strip() == "1.10.0" and after["app"] == kit.VERSION and open(path + ".before-" + kit.VERSION, "rb").read() == raw
   and [i["text"] for i in after["items"]] == ["Trial (1 day)", "Pay hearing fee", "Stage 2 pack"]
   and {k: v for k, v in after.items() if k != "app"} == {k: v for k, v in before.items() if k != "app"}, made.stderr[-300:])

# =====================================================================================================
print("PART 3: displays on 1.3 and on 1.10.1 ask the app")
REST = "&page=1&had=0&turn=0&wake=1&battery=4.02&st=20&bus=128&keys=1"


def ask(app, data, display, page, names):
    """Start this app on this list, let each display check in, and return the answers, the Screens page and the log."""
    env = dict(os.environ, BOARD_DATA=data, BOARD_DISPLAY_PORT=str(display), BOARD_PAGE_PORT=str(page), BOARD_ALLOW_ANY="1",
               BOARD_TODAY="2026-12-14")
    json.dump(dict(office_days=["mon", "tue", "wed", "thu", "fri", "sat", "sun"], office_start="00:00", office_end="23:59"),
              open(data + "/options.json", "w"))

    def get(port, where):
        with urllib.request.urlopen("http://127.0.0.1:%d%s" % (port, where), timeout=10) as r:
            return r.read().decode()

    with open(data + "/app.log", "w") as log:
        running = subprocess.Popen([sys.executable, "-u", app + "/board.py"], env=env, stdout=log, stderr=log)
        try:
            for _ in range(50):
                try:
                    get(display, "/")
                    break
                except OSError:
                    time.sleep(0.2)
            answers = {name: get(display, "/check?id=%s&view=&%s%s" % (name, sent, REST)) for name, sent in names.items()}
            # one display, before and after 1.10.1 is loaded onto it: what the app answers depends on its name too
            answers["same"] = [get(display, "/check?id=one-display&view=&%s%s" % (sent, REST)) for sent in ("fw=13", "fw=13&sw=1.10.1")]
            screens = get(page, "/displays")
        finally:
            running.terminate()
            running.wait()
    return answers, screens, open(data + "/app.log").read()


def software(log, name):
    return re.findall(r"%s asked \([^)]*\): software (.*?), woken by" % name, log, re.S)


SENT = {"on-old": "fw=13", "on-new": "fw=13&sw=1.10.1", "on-none": "",
        "on-odd": "fw=13&sw=" + urllib.parse.quote("9.9\nmade up line"), "on-long": "fw=13&sw=" + "1" * 200}
answers, screens, log = ask(APP, folder, 19280, 19299, SENT)
ok("a display is given the same answer on 1.3 and on 1.10.1, so loading 1.10.1 onto it changes nothing",
   answers["same"][0] == answers["same"][1] and len(answers["same"][1].split()) == 4, answers)
ok("neither is said to need its software loading again; one from before 1.3 still is",
   re.findall(r"The display &quot;([\w-]+)&quot; is running display software from before pack 1\.3", screens) == ["on-none"],
   re.findall(r".{60}display software from before.{20}", screens))
ok("the log says which software each runs", software(log, "on-old") == ["1.3"] and software(log, "on-new") == ["1.10.1"]
   and software(log, "on-none") == ["before 1.3"], re.findall("software [^,]*", log))
ok("a number that is not one is left out of the log", software(log, "on-odd") == ["1.3"] == software(log, "on-long")
   and "made up line" not in log.replace("made%20up%20line", ""), re.findall("software [^,]*", log))
ok("the app's log has no errors", kit.STARTING in log and "Traceback" not in log, log[-600:])
earlier = WORK + "/earlier"
os.makedirs(earlier)
open(earlier + "/deadlines.json", "wb").write(raw)
back, screens, log = ask(V110, earlier, 19280, 19299, {k: SENT[k] for k in ("on-old", "on-new")})
ok("a display on 1.10.1 also works with app 1.10.0, should the app ever be put back",
   back["same"][0] == back["same"][1] == answers["same"][1] and "software from before" not in screens
   and "Traceback" not in log, back)
checks.finish()
