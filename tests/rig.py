"""A made-up list long enough to need three pages on a TV, dated from Monday 14 December 2026, and the app
started on it. Every case reference and name in it is invented."""
import datetime as dt
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request

import kit

ROOT = kit.ROOT
# RIG_APP: make or start the list with another copy of the app, for example an earlier version
APP = os.environ.get("RIG_APP") or kit.APP
TODAY = dt.date(2026, 12, 14)                     # Monday 14 December 2026
# days from today, case ref, deadline, type: every one falls on a weekday. With the settings as they start,
# 0 is today, 1 the next working day, 2 to 6 this week, 7 to 13 next week, anything further on is later.
ROWS = [(-4, '123404.001', 'File directions questionnaire', 'Directions Questionnaire'),
        (0, '123401.001', 'Trial (1 day)', 'Trial'),
        (0, '123407.001', 'Stage 2 pack: response due', 'Portal deadline'),
        (1, '123402.001', 'Serve medical report', 'Medical'),
        (1, '123403.001', 'Unless order: serve schedule', 'Court deadline'),
        (2, '123405.001', 'Pay hearing fee', 'Court fee'),
        (3, '123406.001', 'Joint statement of experts', 'Joint report'),
        (4, '123401.001', 'Exchange witness statements', 'Witness statements'),
        (7, '123408.001', 'Liability decision due', 'Liability decision time'),
        (8, '123402.001', 'Standard disclosure by list', 'Disclosure'),
        (9, '123409.001', 'Limitation expires', 'Limitation'),
        (10, '123410.001', 'Questions to the engineer', 'Questions to experts'),
        (15, '123403.001', 'Reply to defence', 'Defence'),
        (16, '123411.001', 'Stage 3 hearing', 'Stage 3 hearing'),
        (17, '123405.001', 'Trial bundle to court', 'Court deadline'),
        (21, '123412.001', 'OIC hearing', 'OIC hearing'),
        (22, '123406.001', 'Vehicle damage: hire ends', 'VD/Hire'),
        (23, '123402.001', 'Expert report: orthopaedic', 'Expert report'),
        (24, '123407.001', 'Agree locus plans', 'Agree locus plans'),
        (25, '123401.001', 'Updated schedule of loss', 'Updated schedule'),
        (28, '123409.001', 'Responses from engineer', 'Responses from experts'),
        (29, '123410.001', 'Costs budget', 'Other'),
        (30, '123403.001', 'Pre-trial checklist', 'Court deadline'),
        (35, '123404.001', 'Medical: psychology report', 'Medical'),
        (36, '123408.001', 'Portal: stage 2 settlement pack', 'Portal deadline'),
        (38, '123411.001', 'Pay trial fee', 'Court fee'),
        (42, '123412.001', 'Witness summaries', 'Witness statements'),
        (44, '123405.001', 'Trial (2 days)', 'Trial'),
        (49, '123406.001', 'Disclosure: specific', 'Disclosure'),
        (52, '123407.001', 'Defence due', 'Defence'),
        (63, '123409.001', 'Joint report: care', 'Joint report'),
        (77, '123410.001', 'Limitation: protective issue', 'Limitation')]


def make(data, editors=()):
    shutil.rmtree(data, ignore_errors=True)
    os.makedirs(data)
    os.environ["BOARD_DATA"] = data
    sys.path.insert(0, APP)
    import board
    store = board.Store(os.path.join(data, "deadlines.json"))
    names = store.type_names()
    for days, ref, text, kind in ROWS:
        assert kind in names, kind
        store.add("Nico", TODAY + dt.timedelta(days=days), ref, text, kind)
    done = store.add("Nico", TODAY - dt.timedelta(days=10), "123401.001", "Allocation hearing", "Court deadline")
    done.update(done=True, done_by="Nico", done_at="2026-11-27T10:15:00")
    other = store.add("Nico", TODAY - dt.timedelta(days=20), "123402.001", "Serve claim form", "Court deadline")
    other.update(done=True, done_by="Abby", done_at="2026-11-17T16:40:00")
    store.data["dashboards"] = [dict(key="hearings", name="Hearings", types=["Trial", "Stage 3 hearing", "OIC hearing"])]
    store.save()
    json.dump(dict(office_days=["mon", "tue", "wed", "thu", "fri", "sat", "sun"], office_start="00:00", office_end="23:59",
                   battery_minutes=60, plugged_minutes=10, this_week_days=5, next_week_days=7, hearing_fee_days=28, low_battery_volts=3.5,
                   editors=list(editors), keep_display_awake=False), open(os.path.join(data, "options.json"), "w"))
    return board


def start(data, display=18380, page=18399):
    env = dict(os.environ, BOARD_DATA=data, BOARD_DISPLAY_PORT=str(display), BOARD_PAGE_PORT=str(page), BOARD_ALLOW_ANY="1",
               BOARD_TODAY=TODAY.isoformat())
    env.pop("SUPERVISOR_TOKEN", None)
    log = open(os.path.join(data, "app.log"), "w")
    app = subprocess.Popen([sys.executable, "-u", APP + "/board.py"], env=env, stdout=log, stderr=log)
    for _ in range(80):
        try:
            urllib.request.urlopen("http://127.0.0.1:%d/" % display, timeout=2)
            break
        except Exception:
            time.sleep(0.2)
    return app
