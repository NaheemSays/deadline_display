"""Smoke test (run:  python3 tests/smoke.py): a brand-new installation (full starter list, then barebones), every page opened, and a view-only user."""
import json, os, shutil, subprocess, sys, time, urllib.error, urllib.parse, urllib.request
import kit
WORK = kit.work("smoke")
bad = []


def run(app_dir, data, options, checks):
    os.makedirs(data)
    json.dump(options, open(data + "/options.json", "w"))
    env = dict(os.environ, BOARD_DATA=data, BOARD_DISPLAY_PORT="18380", BOARD_PAGE_PORT="18399", BOARD_ALLOW_ANY="1")
    env.pop("SUPERVISOR_TOKEN", None)
    log = open(data + "/app.log", "w")
    app = subprocess.Popen([sys.executable, "-u", app_dir + "/board.py"], env=env, stdout=log, stderr=log)
    try:
        for _ in range(60):
            try:
                urllib.request.urlopen("http://127.0.0.1:18380/", timeout=2); break
            except Exception:
                time.sleep(0.2)
        checks()
    finally:
        app.terminate(); app.wait()
    text = open(data + "/app.log").read()
    if "Traceback" in text:
        bad.append("traceback in " + data)
    return text


def get(port, path, user="nico"):
    req = urllib.request.Request("http://127.0.0.1:%d%s" % (port, path), headers={"X-Remote-User-Name": user})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read()


def post(path, user="nico", **fields):
    req = urllib.request.Request("http://127.0.0.1:18399" + path, method="POST", data=urllib.parse.urlencode(fields).encode(),
                                 headers={"X-Remote-User-Name": user, "Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return urllib.parse.unquote(r.geturl())


def need(label, cond):
    print(("  ok    " if cond else "  FAIL  ") + label)
    if not cond:
        bad.append(label)


def new_full():
    for path in ("/", "/dashboards", "/displays", "/pages", "/completed", "/types", "/history", "/excel", "/changes"):
        need("new installation: page %s opens" % path, kit.FOOT.encode() in get(18399, path))
    types = get(18399, "/types").decode()
    need("new installation starts with the 24 starter types, VD/Hire among them", types.count('name="rename"') == 24 and 'value="VD/Hire"' in types)
    need("adding a deadline works", "msg=Added" in post("/add", date="2026-12-24", ref="123401.001", text="First deadline", type="VD/Hire"))
    for path in ("/", "/check?id=deadline-display&fw=13", "/panel.png?id=deadline-display", "/preview.png", "/tv", "/tv/all?data=1",
                 "/show/anything", "/show/anything?data=1", "/page/-warnings"):
        need("new installation: open address %s answers" % path, len(get(18380, path)) > 5)
    need("the 1.5.0 changes are listed", b"Terminus lettering" in get(18399, "/changes"))
    saved = json.load(open(WORK + "/full/deadlines.json"))
    need("the saved list holds its types and says which version wrote it", len(saved["types"]) == 24 and saved["app"] == kit.VERSION
         and len(saved["changes_done"]) == 4)


def new_bare():
    types = get(18399, "/types").decode()
    need("barebones: a new installation has the single type Other", types.count('name="rename"') == 1 and 'value="Other"' in types)
    need("barebones: a type can be added and used", "msg=Type added" in post("/types", name="Hearing", family="Court", fill="Black", edge="Black", label="Hearing")
         and "msg=Added" in post("/add", date="2026-12-24", ref="123401.001", text="A hearing", type="Hearing"))
    need("barebones: the picture draws", get(18380, "/panel.png")[:4] == b"\x89PNG")


def view_only():
    page = get(18399, "/displays", "trainee").decode()
    need("a view-only user sees the Screens page without forms", "view only" in page and "screen-save" not in page and "screen-add" not in page)
    page = get(18399, "/pages", "trainee").decode()
    need("a view-only user sees the Pages page without forms", "page-add" not in page)
    need("a view-only user cannot change a screen", "err=Your account can view" in post("/screen-add", "trainee", name="x", kind="web"))
    need("a view-only user cannot download a backup", b'"items"' not in get(18399, "/backup.json", "trainee"))
    need("an editor still can", b'"items"' in get(18399, "/backup.json", "nico"))


opts = dict(office_days=["mon", "tue", "wed", "thu", "fri", "sat", "sun"], office_start="00:00", office_end="23:59")
log = run(kit.APP, WORK + "/full", opts, new_full)
need("the log says Terminus is drawn properly (no fallback warning)", "does not draw Terminus" not in log and kit.STARTING in log)
bare = WORK + "/bare_app"
shutil.copytree(kit.APP, bare, ignore=shutil.ignore_patterns("__pycache__"))
shutil.copyfile(bare + "/starter.barebones.json", bare + "/starter.json")
run(bare, WORK + "/bare", opts, new_bare)
run(kit.APP, WORK + "/editors", dict(opts, editors=["nico"]), view_only)
print("\nSMOKE:", "all good" if not bad else "PROBLEMS: %s" % bad)
sys.exit(1 if bad else 0)
