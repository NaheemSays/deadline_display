"""Watch what a TV shows and for how long: the pages of a list, and the screens of a rotating screen.

watch_list(page, seconds) and watch_show(page, seconds) return [(what was on the screen, seconds it stayed), ...]
with the state still on the screen at the end left out, since its time is not yet known.
"""
import time

LIST_JS = """(function () {
  var foot = document.getElementById("foot");
  var text = foot ? foot.textContent : "";
  var m = /^Page (\\d+) of (\\d+)/.exec(text);
  return m ? "page " + m[1] + " of " + m[2] : "one page";
})()"""


def watch_list(page, seconds, step=0.05):
    """The page of a list (/tv/...) that is on the screen, sampled until the time is up."""
    seen, start = [], time.monotonic()
    while time.monotonic() - start < seconds:
        now = time.monotonic()
        state = page.evaluate(LIST_JS)
        if not seen or seen[-1][0] != state:
            seen.append([state, now])
        time.sleep(step)
    return [(seen[i][0], round(seen[i + 1][1] - seen[i][1], 2)) for i in range(len(seen) - 1)]


def state_of_show(page):
    """What a rotating screen (/show/NAME) has in front: the address in its visible frame and, for a list, its page."""
    front = page.evaluate("""(function () {
      var ids = ["a", "b"], i, f;
      for (i = 0; i < 2; i++) { f = document.getElementById(ids[i]);
        if (f.style.visibility !== "hidden" && f.getAttribute("data-url")) { return [ids[i], f.getAttribute("data-url")]; } }
      return null; })()""")
    if not front:
        return "nothing yet"
    name = front[1].split("?")[0]
    if name.startswith("/tv/"):
        frame = page.frame_locator("#" + front[0])
        try:
            text = frame.locator("#foot").text_content(timeout=500) or ""
        except Exception:
            text = ""
        if text.startswith("Page "):
            words = text.split()
            return "%s page %s of %s" % (name, words[1], words[3].rstrip("."))
        return name + " one page"
    return name


def watch_show(page, seconds, step=0.05):
    seen, start = [], time.monotonic()
    while time.monotonic() - start < seconds:
        now = time.monotonic()
        state = state_of_show(page)
        if not seen or seen[-1][0] != state:
            seen.append([state, now])
        time.sleep(step)
    return [(seen[i][0], round(seen[i + 1][1] - seen[i][1], 2)) for i in range(len(seen) - 1)]
