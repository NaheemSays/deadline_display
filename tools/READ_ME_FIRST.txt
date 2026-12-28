DEADLINE DISPLAY PACK 1.10
==========================
Monday 28 December 2026. It can be installed over pack 1.9 or any earlier pack, and
includes everything that came with them.

Follow the guide "Deadline display: deployment guide". This pack holds the files it refers to.

  deadline_board\      The Home Assistant app. Copy this whole folder into Home Assistant's
                       "addons" share (guide, Part 1), replacing the one that is there.

The project is now also kept on GitHub, with its tests:
  https://github.com/NaheemSays/deadline_display
The README and repository.yaml that earlier packs carried are kept there, so they are no
longer in the pack.

The display's settings file is inside the app:
  deadline_board\app\display\reterminal-e1002.yaml
The app's Screens page hands it out with the screen's name and Home Assistant's address
already filled in. It is unchanged since pack 1.3, so a display that already runs display
software 1.3 needs nothing doing.

This pack changes one page of the app, Edit or extend, and what follows when a trial is
entered with a mistyped year. Coming from pack 1.8 or 1.9, the picture sent to the
e-paper displays is the same, and no display redraws because of the update. Coming from pack 1.7 or earlier, the picture changes as pack 1.8 changed it (the
four bands and their tabs), and the display redraws at its next check.

NEW IN 1.10
  - Extension buttons. On the Edit or extend page, under "Record an agreed extension",
    four buttons fill in the new date due: 7 days, 14 days, 21 days or 28 days after
    the date now due.
  - The page then says which day that is, and says so when it is a Saturday, a Sunday
    or a bank holiday.
  - Nothing is recorded until Extend is selected. A date can still be typed by hand.
  - A date typed with the wrong year. A trial entered with a date in the first weeks of
    the year 1 made the page that followed fail. That page now opens, and offers no
    hearing fee deadline. A deadline entered with the year 9999 has only the buttons
    whose dates exist.
  - Full list: deadline_board\CHANGELOG.md, or the link at the foot of every page.

UPDATING FROM AN EARLIER PACK
  1. Copy the folder deadline_board from this pack into the "addons" share, replacing the
     existing folder.
  2. In Home Assistant: Settings, Apps, the app store, the three-dot menu, Check for updates.
  3. Open Deadline board and press Update.
     Do not uninstall the app: that deletes the deadline list.
  4. Open Deadlines in the sidebar. The foot of the page should say Deadline board 1.10.0.
  5. If the page still looks as it did, reload it: Ctrl+F5 on a PC, or close and reopen
     the Home Assistant app on a phone.
  6. Displays and TVs need nothing doing.

USING THE BUTTONS
  1. Open Deadlines and select "Edit or extend" beside the deadline.
  2. Under "Record an agreed extension", select 7 days, 14 days, 21 days or 28 days.
  3. Check the date that appears in "New date due" and the line beneath it.
  4. Select Extend.

AFTER UPDATING, CHECK
  1. The foot of the Deadlines page says Deadline board 1.10.0.
  2. "Edit or extend" beside any deadline shows the four buttons.

GOOD TO KNOW
  - The days are counted from the date the deadline is now due, not from today. For a
    deadline that has already been extended, that is its extended date.
  - They are calendar days. The page says when the date is a Saturday, a Sunday or a
    standard England and Wales bank holiday, but it does not move the date. Change it
    by hand if the extension runs to another day.
  - The app does not know about one-off bank holidays.
  - The TV pages and pictures on port 8080 need no sign-in, as before. Anyone on the
    office network who has the address can read them.

VALUES YOU MUST FILL IN (NONE IS NEW IN 1.10)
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
  The buttons were tried here in the Chrome browser, at the size of a PC screen and of a
  phone, with scripts on and with scripts off. They were not tried inside your Home
  Assistant or its phone app.
  Still untried from earlier packs: the TV timings on a real TV, how the red, amber and
  gold tabs look in the display's own inks, the reTerminal E1001 display file, and TRMNL
  devices.
  Home Assistant should drop the old setting "week_days" by itself when updating from
  pack 1.7 or earlier, with a warning in its log. That is how its software is written,
  and it was not tried here. If the app will not start after the update and the log
  mentions week_days: open the app's Configuration tab, select Save, then start the app.
