# Deadline board

A Home Assistant app that keeps a list of court and work deadlines for a solicitors' office and shows it on e-paper displays (Seeed reTerminal E1002 first), TVs and Home Assistant dashboards. Staff change the list on pages in the Home Assistant sidebar, signed in with their own accounts.

People rely on this list for dates that must not be missed. A wrong date, a lost list or a display that quietly stops updating is a serious fault. Treat every change with that in mind.

The project was built in a long Claude chat, one numbered pack at a time (1.0 to 1.10), and moved here on 28 December 2026. The owner installs it, runs it and decides what it should do.

## Layout

| Path | What it is |
|---|---|
| `deadline_board/` | The app, as Home Assistant builds and runs it. Its slug `deadline_board` must never change: Home Assistant ties the saved list, the sensors and the displays' addresses to it. |
| `deadline_board/app/board.py` | Nearly all of the app, in one file: the list (`Store`), what each screen shows (`Board`), the drawing, the pages and both web servers. |
| `deadline_board/app/colours.py` | The six inks of the display and the sixteen colours mixed from pairs of them. |
| `deadline_board/app/workbook.py` | The Excel export and import. |
| `deadline_board/app/starter.json` | The deadline types a brand-new installation starts with, and the one-off changes applied to older lists. |
| `deadline_board/app/display/reterminal-e1002.yaml` | The display's ESPHome file ("display software 1.10.1", which does what 1.3 did: only its number changed). |
| `deadline_board/CHANGELOG.md` | What changed in each version, in the owner's words. The app shows it on its What changed page. |
| `deadline_board/DOCS.md`, `README.md` | The app's documentation. The two files must be identical. |
| `LICENSE`, `deadline_board/LICENSE` | The Apache License 2.0. The two files must be identical. |
| `repository.yaml`, `README.md` | Make this a Home Assistant app repository, and its front page. |
| `tests/` | The test suites. `python3 tests/run_all.py` runs them all. |
| `tools/` | `release_notes.py` writes the text of a GitHub release. `keep_version.py` keeps a released version for the tests. `make_pack.sh` builds a zip for installing from a copy, which nobody needs now. |
| `.github/workflows/release.yml` | Runs the quick tests on every pull request into main and after each merge, and releases a version on main that has no tag yet. |

## How the app works

- Two web servers. Port 8099 serves the pages, reached only through Home Assistant, which names the signed-in user in `X-Remote-User-Name` and gives the path prefix in `X-Ingress-Path`. Port 8080 serves read-only addresses to screens that cannot sign in: `/check` and `/panel.png` for an e-paper display, `/tv` and `/tv/NAME` for a list on a TV, `/show/NAME` for a rotating screen, `/page/NAME` for a custom page, `/api/...` for TRMNL devices.
- Port 8080 needs no sign-in, by design. Never add anything there that changes the list, and never widen what it shows without saying so plainly to the owner.
- The list is one JSON file, `/data/deadlines.json`, with a History of every change and who made it. The first time a new version opens a list it keeps a copy beside it, `deadlines.json.before-<version>`.
- An e-paper display fetches a picture drawn for its exact pixels, each pixel one of its inks. The picture carries a version made from what it shows, and the display redraws only when that changes. An unintended change to the picture makes every display redraw, which costs battery: the tests compare the pictures with the last version's.
- Deadlines are in bands by how soon they are due: today (with anything overdue), the next working day, this week, next week, later. "The next working day" skips weekends and the standard England and Wales bank holidays.
- The TV pages run on whatever old browser a TV has. Their scripts are written in old JavaScript on purpose: `var` and `function` only, `XMLHttpRequest`, no arrow functions, `let`, `const`, template strings or `fetch`, and no CSS custom properties.

## Rules

1. **No real client data, anywhere.** Never put a real case reference, a client's or colleague's name, or the firm's details in code, tests, fixtures, pictures, documentation or commit messages. Test data uses invented references in the form `1234NN.001` and the invented users `nico` and `Abby`.
2. **Check every date.** Before writing a date with its weekday anywhere (changelog, READ ME, tests, replies), work the weekday out. Dates are written the British way.
3. **Do not lose the list.** Home Assistant deletes an app's data when the app is uninstalled, so instructions always say to update, never to uninstall. A change to how the list is stored must open every earlier list unharmed: the tests update lists made by the versions in `tests/old_versions`.
4. **Do not change the display's file without need.** Changing `reterminal-e1002.yaml` means the owner must load software onto every display again. If it must change, say so prominently.
5. **Do not rename or remove settings casually.** The settings on Home Assistant's Configuration tab are in `config.yaml` (`options` and `schema`) with their names and descriptions in `translations/en.yaml`. That file must stay valid YAML (quote any description that contains a colon followed by a space) and must describe every setting.
6. **Write for the office.** Pages, notes, the changelog and replies to the owner are in plain English: short sentences, the everyday word, steps as numbered lists. Say what was tested and what was not.
7. **Every change gets a test, and the test must be able to fail.** Add the test with the change. Then plant faults with `tests/mutate.py` and check that the test notices them.

## Running the app here

```
mkdir -p /tmp/board && BOARD_DATA=/tmp/board BOARD_DISPLAY_PORT=8080 BOARD_PAGE_PORT=8099 BOARD_ALLOW_ANY=1 \
  python3 deadline_board/app/board.py
```

Then open `http://127.0.0.1:8099/` for the pages and `http://127.0.0.1:8080/preview.png` for the picture. `BOARD_ALLOW_ANY=1` is for testing only: it lets the pages be opened without Home Assistant in front. Send the header `X-Remote-User-Name` to be someone. `BOARD_TODAY=2026-12-14` fixes the date. Settings are read from `options.json` in the data folder. `tests/rig.py` makes a long made-up list and starts the app on it.

The app needs Python 3 with Pillow and openpyxl. The tests also need PyYAML and Playwright with Chrome or Chromium.

## Tests

```
python3 tests/run_all.py          # everything, about twelve minutes
python3 tests/run_all.py quick    # without the two long stopwatch suites, about two minutes
python3 tests/test_1_10_extend.py # one suite
python3 tests/mutate.py 1_10      # plant faults and check the tests notice
```

- Each suite is a plain script that prints `ok` or `FAIL` for every check and ends with a count. There is one suite for each version's work, named after it.
- Run suites one at a time. Several of them time what a browser shows to within a second, and two at once on a small machine throw the timings off.
- `tests/kit.py` gives every suite the repository's path, the version under test (read from `config.yaml`, so a new version does not mean editing old suites), a scratch folder (`tests/.work`, ignored by git) and the earlier versions of the app.
- `TEST_APP=/path/to/app` tests another copy of the app folder, for example the one unzipped from a finished pack.
- When a check in an old suite fails because the design has changed on purpose, change the check to say what is now intended, and say why in a comment. Do not delete it.

## Changing main

The owner wants main changed only by pull request, and only when the check `test` has passed. Never push to main directly, even if GitHub would let you.

## Releasing a version

1. Set the new version in `deadline_board/config.yaml` and in `VERSION` in `board.py`. Home Assistant offers an update only when this number changes.
2. Add an entry at the top of `CHANGELOG.md`: the version, the date, and what changed, in the owner's words. Keep `DOCS.md` and the app's `README.md` identical.
3. Write the tests, run `python3 tests/run_all.py`, and plant faults for the new tests.
4. Open a pull request into main, wait for its check `test` to pass, and merge it once the owner agrees. Home Assistant offers the update from that moment: it does not wait for the release.
5. GitHub then runs the quick tests and publishes the release by itself, with the changelog entry as its text. Check that it did. If its tests fail there is no release, but Home Assistant still offers the update, so put it right at once.
6. Once the version is released, run `python3 tools/keep_version.py`, so that the next version's tests can update from it.

Since 30 December 2026 the owner installs from this repository, which has to stay public for that, and presses Update in Home Assistant. No zip pack is needed. If one is ever wanted, rewrite `tools/READ_ME_FIRST.txt` for the version, listing every value the owner must fill in, and run `sh tools/make_pack.sh`.

The owner keeps a step-by-step deployment guide outside this repository: when behaviour changes, say what the guide needs to say.
