# Deadline board

A Home Assistant app that keeps a list of deadlines and shows it on e-paper displays, TVs and Home Assistant dashboards. Staff change the list on a page in the Home Assistant sidebar, signed in with their own accounts.

## What is in this repository

| Path | What it is |
|---|---|
| `deadline_board/` | The app. Home Assistant builds and runs it. |
| `deadline_board/app/display/reterminal-e1002.yaml` | The display's ESPHome file. The app's Screens page hands it out with the values filled in. |
| `deadline_board/app/starter.json` | The deadline types a brand-new installation starts with. |
| `deadline_board/CHANGELOG.md` | What changed in each version. |
| `LICENSE` | The licence, Apache 2.0. The app's folder holds a copy, so that it goes with the pack. |
| `repository.yaml` | Lets Home Assistant add this repository as an app repository. |
| `tests/` | The test suites. `python3 tests/run_all.py` runs them all. Every case reference and name in them is invented. |
| `tools/` | `make_pack.sh` builds the zip pack for installing from a copy of the files. |
| `CLAUDE.md` | Notes for working on the project with Claude Code: how it fits together, its rules, how to test and release. |

## Installing

From this repository. Home Assistant fetches it without signing in, so this needs the repository to be public:

1. In Home Assistant, open the app store's menu, choose Repositories and add `https://github.com/NaheemSays/deadline_display`.
2. Install **Deadline board**, start it, and open **Deadlines** in the sidebar.
3. Open the **Screens** page and connect a screen as it describes.

From a copy of the files, which also works while the repository is private: download the pack from the latest release on GitHub, unzip it, and copy its `deadline_board` folder into Home Assistant's `addons` share, then install it from the app store's Local apps.

## Moving an installation from a local copy to this repository

Home Assistant treats the local copy and the copy from a repository as two different apps, each with its own data. The list does not move by itself.

1. In the old app, open **Excel and backup** and choose **Download a backup**.
2. Install and start the app from the repository.
3. In the new app, open **Excel and backup** and restore the backup file.
4. Check the list, then stop the old app. Change each display to the new app only if its address changed.

## Screens

| Screen | How it connects | State |
|---|---|---|
| Seeed reTerminal E1002, 7.3 inch, six colours | ESPHome file from the Screens page | Display software 1.10.1. A display running 1.3 does not need it: only the number has changed |
| Seeed reTerminal E1001, 7.5 inch, black and white | ESPHome file from the Screens page | Passes ESPHome's checks; not yet tried on a real E1001 |
| TRMNL and TRMNL X | The device is given the app as its server | Written from TRMNL's published description of its server; not yet tried on a real device |
| Seeed reTerminal E1003 and E1004, other e-paper screens | Any software that fetches `/panel.png?id=NAME` | The app draws the picture; no display file yet |
| TV, monitor, tablet | A browser opens `/show/NAME` | Fits any resolution |

The pages and pictures on port 8080 need no sign-in. Anyone on the same network can open them.

## The starter deadline types

`deadline_board/app/starter.json` holds the deadline types of the firm the app was written for. A brand-new installation starts with them. For a copy that starts with the single type Other instead, copy `deadline_board/app/starter.barebones.json` over it. An installation that already has a list keeps all its types either way: the starter file is only read to start a new list.

## Licence

Apache License 2.0, the licence Home Assistant itself uses: see `LICENSE`. The two fonts have licences of their own.

## Fonts

The app includes DejaVu Sans Condensed Bold and Terminus (TTF) Bold. Their licences are in `deadline_board/app/fonts`.
