"""What every test needs: where the repository is, which copy of the app is under test, a scratch folder,
the earlier versions of the app (updates are tested from them), and a browser.

Nothing here touches a real deadline list. Every list a test uses is made up by the test itself.
"""
import os
import re
import shutil
import sys
import time
import zipfile

# Every test runs between 12:00 and 13:00 on today's date, whatever the real time, by way of a made-up time zone that
# the apps it starts take over. A display is told to sleep an hour only while there is an hour of the day left: run
# after 11 in the evening, the tests of that used to fail with nothing wrong in the app.
os.environ["TZ"] = "TEST%+d" % (time.gmtime().tm_hour - 12)
time.tzset()

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TESTS = os.path.join(ROOT, "tests")
# The app under test. TEST_APP names another copy of the app folder, for example one with a fault planted
# in it (tests/mutate.py), or the copy unzipped from a finished pack.
APP = os.path.abspath(os.environ.get("TEST_APP") or os.path.join(ROOT, "deadline_board", "app"))
# Scratch space, emptied by whichever test uses it. TEST_WORK moves it, so two runs can go on side by side.
WORK = os.path.abspath(os.environ.get("TEST_WORK") or os.path.join(TESTS, ".work"))
OLD_VERSIONS = os.path.join(TESTS, "old_versions")
# The version under test, as its config.yaml gives it. Tests name it through this, so that a new version
# does not mean editing every test: FOOT is at the foot of every page, STARTING in the app's log.
with open(os.path.join(APP, "..", "config.yaml"), encoding="utf-8") as _f:
    VERSION = re.search(r'^version:\s*"?([0-9][0-9.]*)"?\s*$', _f.read(), re.M).group(1)
FOOT = "Deadline board %s." % VERSION
STARTING = "Deadline board %s starting" % VERSION
FIXTURES = os.path.join(TESTS, "fixtures")
FONTS = ("DejaVuSansCondensed-Bold.ttf", "TerminusTTF-Bold-4.49.3.ttf")


def display_file_unchanged(app, old):
    """True where the display's file in the folder app is the one in the folder old, whatever its number.

    1.10.1 renumbered the display software from 1.3 to 1.10.1 at the owner's wish, in the two places given
    here, and changed nothing else in it. Anything else that differs would mean loading every display again.
    """
    def read(folder):
        with open(os.path.join(folder, "display", "reterminal-e1002.yaml"), encoding="utf-8") as f:
            text = f.read()
        return (text.replace("Display software 1.10.1, for app 1.10.1.", "Display software 1.3, for app 1.3.", 1)
                .replace("&fw=13&sw=1.10.1&page=", "&fw=13&page=", 1))
    return read(app) == read(old)


def work(name):
    """A fresh, empty scratch folder of this name."""
    path = os.path.join(WORK, name)
    shutil.rmtree(path, ignore_errors=True)
    os.makedirs(path)
    return path


def old_app(version):
    """The app folder of an earlier version, for example old_app("1.8.0"), unpacked into the scratch space.

    The earlier versions are kept as zip files in tests/old_versions, without the two font files, which
    have not changed and are copied in from the app as it is now. They are zipped so that Home Assistant,
    which looks through a repository for apps, does not take them for apps.
    """
    packed = os.path.join(OLD_VERSIONS, "deadline_board-%s.zip" % version)
    if not os.path.exists(packed):
        raise SystemExit("No earlier version %s in tests/old_versions" % version)
    home = os.path.join(WORK, "old", version)
    app = os.path.join(home, "deadline_board", "app")
    stamp = os.path.join(home, "unpacked-from")
    mark = "%d %d" % (os.path.getsize(packed), os.path.getmtime(packed))
    if not (os.path.exists(stamp) and open(stamp).read() == mark):
        shutil.rmtree(home, ignore_errors=True)
        os.makedirs(home)
        with zipfile.ZipFile(packed) as z:
            z.extractall(home)
        os.makedirs(os.path.join(app, "fonts"), exist_ok=True)
        for font in FONTS:
            mine = os.path.join(app, "fonts", font)
            if not os.path.exists(mine):
                shutil.copy(os.path.join(ROOT, "deadline_board", "app", "fonts", font), mine)
        with open(stamp, "w") as f:
            f.write(mark)
    return app


def launch(playwright, **more):
    """A headless browser: Google Chrome where it is installed, otherwise Playwright's own Chromium."""
    args = ["--no-sandbox"] + list(more.pop("args", []))
    try:
        return playwright.chromium.launch(channel="chrome", headless=True, args=args, **more)
    except Exception:
        return playwright.chromium.launch(headless=True, args=args, **more)


class Checks:
    """Counts what passed and failed, and prints each as it goes.

    TEST_STOP=1 stops at the first failure, which saves waiting when a fault has been planted on purpose.
    """

    def __init__(self):
        self.passed, self.failed = [], []

    def ok(self, label, cond, detail=""):
        (self.passed if cond else self.failed).append(label)
        print(("  ok    " if cond else "  FAIL  ") + label
              + ((" -> " + str(detail)[:900]) if detail and not cond else ""), flush=True)
        if not cond and os.environ.get("TEST_STOP"):
            raise SystemExit(1)                       # the tests' finally blocks still stop the app

    def finish(self):
        print("\n%d passed, %d failed%s" % (len(self.passed), len(self.failed),
                                           (": " + "; ".join(self.failed)) if self.failed else ""), flush=True)
        sys.exit(1 if self.failed else 0)
