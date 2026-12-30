DEADLINE DISPLAY PACK 1.10.1
============================
Wednesday 30 December 2026. It can be installed over pack 1.10 or any earlier pack, and
includes everything that came with them.

Follow the guide "Deadline display: deployment guide". This pack holds the files it refers to.

  deadline_board\      The Home Assistant app. Copy this whole folder into Home Assistant's
                       "addons" share (guide, Part 1), replacing the one that is there.

The project is kept on GitHub, with its tests, and this is the first version released there:
  https://github.com/NaheemSays/deadline_display

The display's settings file is inside the app:
  deadline_board\app\display\reterminal-e1002.yaml
The app's Screens page hands it out with the screen's name and Home Assistant's address
already filled in.

DISPLAYS DO NOT NEED LOADING AGAIN. The display software is now numbered 1.10.1, to match
the app. Only its number has changed. A display that already runs display software 1.3 works
as before.

Coming from pack 1.8, 1.9 or 1.10, the picture sent to the e-paper displays is the same, and
no display redraws because of the update. Coming from pack 1.7 or earlier, the picture
changes as pack 1.8 changed it (the four bands and their tabs), and the display redraws at
its next check.

NEW IN 1.10.1
  - Reset. The button that clears the filter above the list now says Reset. It said Show
    all. It does what it did before.
  - Hearing fee and readiness checks. When a trial is added, the deadline offered with it
    is filled in as "Hearing fee + Readiness checks". It said "Pay hearing fee". Hearing
    fee deadlines already in the list keep the words they have.
  - The display software is numbered 1.10.1. The app's log says which software each
    display runs.
  - The app now has a licence, the Apache License 2.0, which Home Assistant itself uses:
    deadline_board\LICENSE. The two fonts keep their own licences.
  - Full list: deadline_board\CHANGELOG.md, or the link at the foot of every page.

UPDATING FROM AN EARLIER PACK
  1. Copy the folder deadline_board from this pack into the "addons" share, replacing the
     existing folder.
  2. In Home Assistant: Settings, Apps, the app store, the three-dot menu, Check for updates.
  3. Open Deadline board and press Update.
     Do not uninstall the app: that deletes the deadline list.
  4. Open Deadlines in the sidebar. The foot of the page should say Deadline board 1.10.1.
  5. If the page still looks as it did, reload it: Ctrl+F5 on a PC, or close and reopen
     the Home Assistant app on a phone.
  6. Displays and TVs need nothing doing.

AFTER UPDATING, CHECK
  1. The foot of the Deadlines page says Deadline board 1.10.1.
  2. The filter above the list has a button that says Reset.

GOOD TO KNOW
  - Reset clears the filter only. A list sorted by a column stays in that order.
  - On the e-paper display, "Hearing fee + Readiness checks" fits on its row. If that
    deadline is extended, its row also shows the old date, and while it is in the This
    week band the last word is cut off.
  - The TV pages and pictures on port 8080 need no sign-in, as before. Anyone on the
    office network who has the address can read them.

VALUES YOU MUST FILL IN (NONE IS NEW IN 1.10.1)
  1. wifi_ssid           in the ESPHome builder's Secrets (your 2.4 GHz Wi-Fi name),
                         only when display software is loaded onto a display
  2. wifi_password       in the ESPHome builder's Secrets, likewise
  3. HOME-ASSISTANT-IP   ONLY if a downloaded display file still shows these words: the
                         Screens page then says so in red. Put Home Assistant's address
                         in their place.
  4. People who may change the list (optional), in the app's Configuration tab

ONLY IF THE WHITE BUTTONS TURN THE PAGES THE WRONG WAY ROUND
  5. white_buttons_swapped   in the display file: change "false" to "true"

NOT YET TRIED ON REAL DEVICES
  This version was tried here in the Chrome browser, not inside your Home Assistant or its
  phone app. Display software 1.10.1 passes ESPHome's checks of its settings, but it was
  not built into software or loaded onto a real display.
  Still untried from earlier packs: the TV timings on a real TV, how the red, amber and
  gold tabs look in the display's own inks, the reTerminal E1001 display file, and TRMNL
  devices.
  Home Assistant should drop the old setting "week_days" by itself when updating from
  pack 1.7 or earlier, with a warning in its log. That is how its software is written,
  and it was not tried here. If the app will not start after the update and the log
  mentions week_days: open the app's Configuration tab, select Save, then start the app.
